"""One table, one task and one immutable goal. Isaac owns all physics and actuator I/O."""
from dataclasses import replace
from hashlib import sha256
from time import perf_counter as clock
from uuid import uuid4

import numpy as np

from a3.adapter.fold import capabilities, fold_detector
from a3.adapter.ipc import require
from a3.adapter.rest import SIDES, measured
from a3.adapter.sleeve import PROFILE
from a3.core.assembly import capability_id
from . import cuff
from .fold_motion import HOVER, ORIENTATIONS, Motion, check_path, left_lower, mirror, sequence
from .fold_quality import Contour, SAMPLE_COUNT, STRIDE, endpoint, sane
from .landmarks import landmarks
from .live_scene import ROOT, Sleeve, save
from .pads import PICK, STANDOFF, Pads

# Previously a 100 ms wall window advanced a load-dependent number of cloth ticks.
# A floor makes normal runs comparable. Slow or interrupted samples still have to
# satisfy the entire measured window, gap, velocity and one-second deadline rules.
REST_STEPS = 22
# Let the released sleeve fall for at least 0.6 simulated seconds before
# locating it again. Rest is still proved independently in wall seconds.
PREFLIGHT_STEPS = 36

EXTRA_FILES = ("a3/adapter/fold.py", "a3/adapter/__init__.py", "a3/adapter/ipc.py",
               "a3/core/detectors.py", "a3/core/worker.py", "a3/core/state.py", "a3/core/ledger.py",
               "a3/core/isolated.py", "a3/gateway/server.py",
               "tools/simulation/a3/whole_scene.py", "tools/simulation/a3/fold_motion.py",
               "tools/simulation/a3/fold_quality.py", "tools/simulation/a3/landmarks.py",
               "tools/simulation/a3/pads.py", "tools/simulation/a3/live_media.py",
               "prototypes/a3/fold.js", "prototypes/a3/fold.css", "prototypes/a3/index.html",
               "prototypes/a3/style.css", "tools/simulation/a3/fold_rubric.py",
               "tools/simulation/a3/cuff.py")


def make_pads(world, arms, mesh):
    return Pads(world, arms, ORIENTATIONS, mesh)


class Whole(Sleeve):
    def __init__(self, *args, pads, transfer=None):
        super().__init__(*args)
        self.pads = pads
        self.transfer = transfer
        self.p.minimum_rest_steps = REST_STEPS
        self.arms = (self.left, self.robot.dexright)
        self.drives = [tuple(x.copy() for x in a._articulation_view.get_gains()) for a in self.arms]
        self.p.caps = capabilities(self.p.caps["device_session"])
        self.profile.update(caps=self.p.caps, capabilities_sha256=capability_id(self.p.caps))
        for path in EXTRA_FILES:
            self.profile["source_sha256"][path] = sha256((ROOT/path).read_bytes()).hexdigest()
        self.motion = Motion(self.arms, self.phys, self.templates)
        self.steps = list(sequence())
        self.follow_cuff = False
        self.left_pinches = []
        self.cursor = 0
        self.pending = None
        self.complete = []
        self.patches = {}
        self.original_cuff = None
        self.goal_count = 0
        self.sample_tick = 0
        self.times, self.meshes = [], []

    def prepare(self, early_open, *, indexed=False):
        from isaacsim.core.utils.types import ArticulationAction
        from pxr import UsdGeom
        self.slip = early_open
        self.baseline = self.positions()
        mesh = UsdGeom.Mesh.Get(self.world.stage, self.pads.mesh)
        counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get())
        require(np.all(counts == 3), "EXPECTED_TRIANGULATED_ASSET")
        faces = np.array(mesh.GetFaceVertexIndicesAttr().Get()).reshape(-1, 3)
        if not indexed:
            # Pre-position OPEN grippers before any order, clear of the cloth.
            original = self.world.step
            self.world.step = lambda render=True: original(render=False)
            try:
                lift = np.array([0., 0., STANDOFF])
                require(self.robot.dense_move_both_ik(np.array(HOVER)+lift, ORIENTATIONS[0],
                        np.array(mirror(HOVER))+lift, ORIENTATIONS[1]), "PREPARE_IK")
            finally:
                self.world.step = original
            for _ in range(80):
                self.step()
            for a, limits in zip(self.arms, self.motion.limits):
                # The open hand can settle a few microradians past a joint stop.
                # Bound the new target only. Never alter the measured state.
                target = np.clip(a.get_joint_positions(), limits[:, 0]+.001, limits[:, 1]-.001)
                a.apply_action(ArticulationAction(joint_positions=target))
            for _ in range(60):
                self.step()
            for s in SIDES:
                self.expected[s] = self.phys[s].get_dof_position_targets().ravel().copy()
        else:
            # Keep both wrists where the preceding task proved rest. The
            # first authorized leg of the new task moves them back to hover.
            require(not any(self.attached(i) for i in (0,1)), "BATCH_ATTACHED")
        if self.transfer:
            self.transfer.deliver(self)
        for _ in range(6):
            self.step(render=True)
        flat = self.vertices()
        require(max(np.linalg.norm(flat-xyz, axis=1).min() for xyz in (PICK, mirror(PICK))) < .04,
                "PICK_REGION")
        self.contour = Contour(flat, faces)
        if self.transfer:
            self.follow_cuff = self.profile.get("coupled") is True
            self.steps = list(sequence(docked_cuff=self.contour.ref["initial_m"][6],
                                       follow_cuff=self.follow_cuff))
            if self.follow_cuff:
                pickup = self.steps[0].targets[0]
                require(np.min(np.linalg.norm(flat-pickup, axis=1)) < .04, "LEFT_PICK_REGION")
                self.profile["left_pick_m"] = list(pickup)
            if indexed:
                from .fold_motion import Leg
                self.steps.insert(0, Leg("LEFT", "approach", {0: HOVER, 1: mirror(HOVER)}))
        self.flat = flat.copy()
        self.flat.setflags(write=False)
        np.save(self.out/"flat.npy", flat)
        np.save(self.out/"faces.npy", faces)
        self.profile.update(reference=self.contour.ref, prepared=clock(), early_open=early_open,
                            minimum_rest_steps=REST_STEPS, preflight_steps=PREFLIGHT_STEPS,
                            limits=self.motion.limits.tolist(), baseline=self.baseline.tolist(),
                            initial_targets=self.targets().tolist(), seed=self.profile.get("placement_seed", PROFILE.seed),
                            flat_sha256=sha256((self.out/"flat.npy").read_bytes()).hexdigest(),
                            faces_sha256=sha256((self.out/"faces.npy").read_bytes()).hexdigest())
        preview = self.camera.get_rgb_graph()
        if self.transfer:
            # A delivered carrier is not proof that the garment has settled.
            self.profile["dock_span_m"] = self.transfer.dock_span
            self.profile["fast_line"] = self.transfer.fast
            self.profile["fast_outfeed"] = False
            require(preview is not None and preview.shape == (480, 640, 3)
                    and np.std(preview) > 1., "CARRIER_PREVIEW")
        save(self.out/"profile.json", self.profile)
        self.video.capture(preview)

    def positions(self):
        return np.stack([a.get_joint_positions() for a in self.arms])

    def targets(self):
        return np.stack([self.expected[s] for s in SIDES])

    def brake(self, order):
        self.pending = None
        if self.p.last is None:
            return self.position_hold(order)
        for arm, (_, kd) in zip(self.arms, self.drives):
            view = arm._articulation_view
            view.set_gains(kps=np.zeros_like(kd), kds=kd.copy(), save_to_usd=False)
            view.set_joint_velocity_targets(np.zeros_like(kd))
        result = self.position_hold(order)
        for s, arm in zip(SIDES, self.arms):
            kp, kd = arm._articulation_view.get_gains()
            targets = self.phys[s].get_dof_velocity_targets()
            require(not np.any(kp) and not np.any(targets) and np.all(kd>0), "BRAKE_MODE")
            result[s] = dict(velocity_targets=targets.ravel().tolist(), damping=kd.ravel().tolist())
        return result

    def restore_drive(self):
        for a, gains in zip(self.arms, self.drives):
            a._articulation_view.set_gains(*gains, save_to_usd=False)

    def attached(self, i):
        return bool(self.world.stage.GetPrimAtPath(self.pads.mesh.AppendChild("grasp%d" % i)))

    def cuff_matches(self):
        original, picked = self.original_cuff, self.patches.get(0)
        return (cuff.indices(original) and cuff.indices(picked) and
                cuff.same_cuff(self.flat[list(original)].tolist(), self.flat[picked].tolist(),
                               self.contour.ref["initial_m"][6]))

    def change_pad(self, i, hand, injected=False):
        row = self.pads.command(i, hand)
        if hand == "close":
            x = self.vertices()
            d = np.linalg.norm(x-row["centre_m"], axis=1)
            picked = np.argsort(d, kind="stable")[:cuff.COUNT].tolist()
            self.patches[i] = picked
            if i == 0 and self.steps[self.cursor].stage == "LEFT":
                if not self.left_pinches:
                    self.original_cuff = tuple(picked)
                self.left_pinches.append(row["centre_m"][0])
                row.update(original_indices=list(self.original_cuff or ()), same_cuff=self.cuff_matches())
                np.save(self.out/(self.p.active+"-close.npy"), x)
            row.update(indices=picked, distance_m=float(d.min()), positions_m=x[picked].tolist())
        self.trace.append(dict(pad=row, injected=injected, command=self.p.active,
                               step=self.index+1, sim_s=self.p.sim_clock()))

    def contact(self, x, q, obs, leg):
        key = obs["observation_id"]
        details = []
        raised = leg.name in ("transfer", "arc")
        for i in leg.sides:
            pad = np.array(self.pads.pads[i].Get()).tolist()
            picked = self.patches.get(i)
            original = self.original_cuff if leg.stage == "LEFT" else picked
            if not cuff.indices(original) or not cuff.indices(picked):
                obs["input_error"] = "MISSING_MATERIAL_POINTS"
                break
            initial = x[list(original)].tolist()
            actual = x[picked].tolist()
            local = leg.stage != "LEFT" or self.cuff_matches()
            try:
                gap, follows = cuff.track(initial, actual, pad, raised=raised)
            except ValueError:
                obs["input_error"] = "MISSING_MATERIAL_POINTS"
                break
            if leg.stage == "LEFT":
                np.save(self.out/(key+".npy"), x)
            delta = float(np.max(np.abs(q[i, 6:]-self.baseline[i, 6:])))
            score = max(0., 1.-gap/.05) if delta >= .20 and local else 0.
            held = local and follows and score >= .20
            details.append(dict(side=i, gap_m=gap, delta_rad=delta, pad_m=pad,
                                indices=picked, positions_m=actual, patch_m=cuff.centre(actual),
                                original_indices=list(original), original_positions_m=initial,
                                original_m=cuff.centre(initial), local=local, held=held, score=score))
            if not local:
                obs["input_error"] = "OUTSIDE_CUFF"
        valid = len(details) == len(leg.sides) and "input_error" not in obs
        score = min(d["score"] for d in details) if valid else 0.
        held = valid and all(d["held"] for d in details)
        obs.update(embedding=[score], deviation_clear=held,
                   hold=dict(observation_id=key, evidence_ref=key, source="geometry_diagnostic",
                             status="HELD" if held else "NOT_HELD"))
        self.trace.append(dict(geometry=key, contacts=details))
        if not held:
            print("CONTACT", leg.name, obs.get("input_error", "NOT_HELD"), key, flush=True)

    def offer(self, obs, leg, recovery, vertices):
        start = self.targets()
        if recovery:
            patch = self.vertices()[list(self.original_cuff)].mean(axis=0)
            self.rows, self.capture_tick = self.motion.retry(start, patch)
            self.pending = None
        else:
            if self.pending is None:
                if (self.follow_cuff and not self.permit.recovered
                        and leg.stage == "LEFT" and leg.name == "lower"):
                    require(obs["hold"]["status"] == "HELD" and self.attached(0), "NO_LEFT_HOLD")
                    pad = list(self.pads.pads[0].Get())
                    marker = landmarks(vertices)[6]
                    lower = left_lower(pad, marker)
                    leg = replace(leg, targets={0: lower})
                    self.trace.append(dict(left_lower_m=list(lower), pad_m=pad, cuff_m=marker,
                                           observed_at=obs["observation_id"]))
                self.pending = self.motion.plan(start, leg, fast=bool(self.transfer and self.transfer.fast))
            self.rows = self.pending[:60]
        check_path(start, self.rows, self.motion.limits)
        obs["proposal"] = dict(profile_version=PROFILE.version, proposal_ref=uuid4().hex,
                observation_id=obs["observation_id"], operation="RECOVERY" if recovery else "NORMAL",
                duration_sim_s=len(self.rows)/60, max_wall_s=3., bounds_checked=True,
                path_checked=True, speed_checked=True, preconditions_met=True)
        self.permit.offer = obs

    def settle_cuff(self, key):
        """Advance passive cloth only. Do not update the proof, target or camera lease."""
        p = self.p
        proof = p.confirmed
        if not proof or not p.rows or not p.window:
            return False
        last = p.rows[-1]
        deadline = p.window[-1]["wall_s"] + 1.
        samples = []
        self.trace.append(dict(settling=key, proof=proof, rest_steps=len(p.rows), passive=samples))
        for _ in range(max(0, PREFLIGHT_STEPS-len(p.rows))):
            if not p.locked or p.confirmed != proof or p.active or p.queue or clock() >= deadline:
                return False
            row = self.sample()
            samples.append(row)
            speeds = measured(last, row, p.names)
            if (not row["targets_match"] or not row["step_fetched"] or row["wall_s"] >= deadline
                    or any(abs(v) > (.01 if p.caps["channels"][k] == "rad/s" else .005)
                           for k, v in speeds.items())):
                return False
            last = row
        return p.locked and p.confirmed == proof and not p.active and not p.queue and clock() < deadline

    def observe(self, order):
        p = self.p
        consecutive = p.order["operation"] == "OBSERVE"
        preflight = p.order["operation"] == "HALT" and order["purpose"] == "PREFLIGHT"
        p.order = order
        self.permit.offer = None
        for _ in range(5 if consecutive else 0):
            self.step()
        key = uuid4().hex
        if preflight and not self.settle_cuff(key):
            p.emit("REJECTED", reason_code="PREFLIGHT_UNCONFIRMED")
            return
        valid = self.acquire_frame(key)
        sim = p.sim_clock()
        q = self.positions()
        encoder_at = clock()
        x = self.vertices()
        validating = order["purpose"] in ("START", "RESUME")
        leg = self.steps[self.cursor] if self.cursor < len(self.steps) else None
        stage = leg.stage if leg else "FINISH"
        phase = stage+"_HOLD" if leg and leg.hold else ("OTHER" if leg else "RELEASE")
        detector = fold_detector()
        obs = dict(observation_id=key, frame_id=key, phase=phase,
                   expected_hold=bool(leg and leg.hold), stage=stage,
                   profile_version=PROFILE.version, garment=PROFILE.garment, goal=PROFILE.goal,
                   clock_domain=p.caps["clock_domain"], sim_time_s=sim, read_sim_time_s=p.sim_clock(),
                   capture_wall_monotonic_s=self.camera_stamp, camera_ref=key+".png", joint_ref=key,
                   encoder_reference=detector.encoder, context_reference=detector.context,
                   ready=valid, confidence=1. if valid else 0., calibrated=valid,
                   inside_workspace=bool(sane(x) and all(np.linalg.norm(a.get_cur_ee_pos()[0]) < 2.
                                                          for a in self.arms)),
                   pose_valid=self.matches(self.expected), joints_finite=bool(np.isfinite(q).all()),
                   queue_empty=not p.queue, segment_active=p.active is not None, deviation_clear=True)
        if not validating and not self.sensor_available:
            obs["input_error"] = "MISSING_SENSOR"
        elif leg is None and obs["inside_workspace"]:
            self.goal_count += 1
            if self.goal_count <= 45:
                released = (not any(self.attached(i) for i in range(2))
                            and np.max(np.abs(q[:, 6:]-self.baseline[:, 6:])) < .20)
                obs.update(goal_visible=True, grippers_released=bool(released), **self.contour.compare(x))
                np.save(self.out/(key+".npy"), x)
                print("GOAL", self.goal_count, obs["iou"], obs["centroid_error_w0"], released, flush=True)
            else:
                obs.update(deviation_clear=False)
        elif leg and obs["inside_workspace"] and valid:
            if leg.stage == "LEFT" and leg.name == "lift":
                if not cuff.indices(self.original_cuff) or not cuff.indices(self.patches.get(0)):
                    obs.update(input_error="MISSING_MATERIAL_POINTS", deviation_clear=False)
                elif not self.cuff_matches():
                    obs.update(input_error="OUTSIDE_CUFF", deviation_clear=False)
            if leg.hold:
                self.contact(x, q, obs, leg)
            retry = (order["purpose"] == "PREFLIGHT" and leg.stage == "LEFT"
                     and leg.name == "transfer" and not self.permit.recovered
                     and obs["hold"]["status"] == "NOT_HELD" and obs["embedding"][0] < .20)
            if not validating and "input_error" not in obs and (obs["deviation_clear"] or retry):
                try:
                    self.offer(obs, leg, retry, x)
                except ValueError as err:
                    print("NO_PATH", leg.stage, leg.name, err, flush=True)
                    self.trace.append(dict(blocked=key, reason=str(err)))
        self.trace.append(dict(observation=key, q=q.tolist(), purpose=order["purpose"],
                               leg=leg.name if leg else "goal", camera=obs["camera_ref"],
                               camera_start=self.camera_stamp, encoder_at=encoder_at, sim_s=sim,
                               landmarks_m=landmarks(x)))
        p.emit("OBSERVATION", observation=obs)

    def advance(self, first_until=None):
        from isaacsim.core.utils.types import ArticulationAction
        p = self.p
        leg = self.steps[self.cursor]
        retry = p.order["operation"] == "RECOVERY"
        target = self.rows[self.index]
        actions = [ArticulationAction(joint_positions=row.copy()) for row in target]
        now = clock()
        if first_until is not None:
            if not (now <= first_until and now < self.deadline):
                return self.reject_expired(now, first_until)
            require(not p.locked and self.index == 0 and p.active is None, "DISPATCH_BLOCKED")
            p.active = p.last = p.order["command_id"]
            p.dispatches.append(p.last)
        else:
            require(now < self.deadline and not p.locked and p.active and self.index > 0, "PATH_EXPIRED")
        for i, s in enumerate(SIDES):
            self.arms[i].apply_action(actions[i])
            self.expected[s] = target[i].copy()
        if first_until is not None:
            name = "retry" if retry else leg.name
            self.trace.append(dict(dispatch=now, command=p.last, task=self.permit.task, leg=name,
                                   stage=leg.stage, operation=p.order["operation"], generation=p.generation))
            print("EXEC", leg.stage, name, len(self.rows), flush=True)
        if retry:
            if self.index == 0 and self.attached(0):
                self.change_pad(0, "open")
            if self.index == self.capture_tick:
                self.change_pad(0, "close")
        elif leg.hand and self.index == (8 if leg.hand == "close" else 0):
            for i in leg.sides:
                self.change_pad(i, leg.hand)
        elif (self.slip and leg.stage == "LEFT" and leg.name == "lift"
              and len(self.pending)-self.index == 24):
            # Release during the elevated dwell, after the arm has finished
            # approaching. Require an actual lifted cuff before fault injection.
            x = self.vertices()
            points = x[list(self.original_cuff)].tolist()
            point = np.array(cuff.centre(points))
            pad = np.array(self.pads.pads[0].Get())
            require(point[2] >= .12 and np.linalg.norm(point-pad) <= .08, "NO_INITIAL_GRASP")
            np.save(self.out/(p.active+"-before-slip.npy"), x)
            self.trace.append(dict(before_slip=point.tolist(), pad_m=pad.tolist(),
                                   original_indices=list(self.original_cuff), original_positions_m=points,
                                   command=p.active, sim_s=p.sim_clock()))
            self.change_pad(0, "open", injected=True)
            self.slip = False
        render = (self.index+1) % 5 == 0 or self.index+1 == len(self.rows)
        video = self.motion_step(render)
        self.trace.append(dict(step=self.index, command=p.active, wall_s=clock(), sim_s=p.sim_clock(), video=video,
                               target=target.tolist(), pads=[list(a.Get()) for a in self.pads.pads],
                               peak_rad_s=max(float(np.abs(v.get_dof_velocities()).max())
                                              for v in self.phys.values())))
        if self.index == len(self.rows):
            stage_complete = False
            if retry:
                first, second = self.left_pinches
                self.steps = list(sequence(second-first))
            elif len(self.pending) > self.index:
                self.pending = self.pending[self.index:]
            else:
                self.pending = None
                self.cursor += 1
                stage_complete = leg.name == "clear"
                if stage_complete:
                    self.complete.append({"LEFT":"left", "RIGHT":"right", "FINISH":"hem"}[leg.stage])
            p.active = None
            p.emit("SEGMENT_FINISHED", queue_empty=True, segment_active=False, stage=leg.stage,
                   stage_complete=stage_complete, evidence_ref=p.last)

    def passive_work(self):
        """Do not spend a blocking IPC wait before each passive physics tick."""
        if not self.transfer or not self.transfer.fast or self.aborted or self.goal_count < 11:
            return False
        return (len(self.times) < SAMPLE_COUNT or
                (self.transfer.outgoing is not None and self.transfer.index < self.transfer.end_tick))

    def idle(self):
        # Collect one passive sample per five physics steps only after measured
        # rest. The conveyor only moves after scoring the complete frozen window.
        p = self.p
        if self.transfer and not self.aborted and len(self.times) == SAMPLE_COUNT:
            self.transfer.advance(self)
            return
        if self.goal_count < 11 or len(self.times) >= SAMPLE_COUNT or self.aborted:
            return
        if not self.sample_tick:
            self.final_proof = p.confirmed
            self.rest_sim_s = p.sim_clock()
            save(self.out/"sampling.json", dict(task_id=self.permit.task, stop_request_id=p.confirmed,
                                                rest_sim_s=self.rest_sim_s, wall_s=clock()))
        if self.final_proof != p.confirmed or not self.matches(self.expected):
            return
        self.step()
        if self.sample_tick % STRIDE == 0:
            self.times.append(p.sim_clock())
            self.meshes.append(self.vertices().copy())
        self.sample_tick += 1
        if len(self.times) == SAMPLE_COUNT:
            np.save(self.out/"endpoint.npy", np.stack(self.meshes))
            data = endpoint(self.permit.task, p.confirmed, self.rest_sim_s, self.complete,
                            self.contour.ref, self.times, self.meshes)
            tmp = self.out/"quality-input.part"
            save(tmp, data)
            tmp.replace(self.out/"quality-input.json")
