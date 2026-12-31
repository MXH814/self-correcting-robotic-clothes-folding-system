"""Single physics owner for the isolated sleeve and whole-garment exercises."""
from hashlib import sha256
import json
from multiprocessing.connection import Listener
import os
from pathlib import Path
import secrets
import subprocess
from queue import Queue, Empty
from threading import Thread
from time import perf_counter as clock
from uuid import uuid4

if __package__:
    from .rest_scene import measure, save, ROOT
else:  # Isaac launches workstation.py directly.
    from rest_scene import measure, save, ROOT
from a3.adapter.ipc import require
from a3.adapter.rest import SIDES
from a3.adapter.sleeve import (ASSETS, JOINTS, PROFILE, TIME_MARGIN_S, Permit, capabilities, read, write,
                               sleeve_detector)
from a3.core.assembly import capability_id
from tools.simulation.a3.live_media import FrameWriter, RESOLUTION, encoder_path

# Faults belong to the rig. The device receives measurements, never case labels.
CASES = {
    "A": (), "C": ("missing",), "B": ("release",),
    "timeout": ("missing", "ack_only"), "interrupt": ("release",),
    "disconnect": ("cut",), "pause": (), "deadline": (),
}


def accept_peer(listener, proc):
    """A failed core startup or recheck cannot leave the simulator waiting forever."""
    connected = Queue(1)
    def wait():
        try:
            connected.put(listener.accept())
        except (OSError, EOFError) as exc:
            connected.put(exc)
    Thread(target=wait, daemon=True).start()
    deadline = clock()+15
    while proc.poll() is None and clock() < deadline:
        try:
            pipe = connected.get(timeout=.1)
        except Empty:
            continue
        if isinstance(pipe, Exception):
            raise pipe
        return pipe
    raise TimeoutError("GATEWAY_UNAVAILABLE")


def run_live(env, robot, cloth, camera, vertices, origin, zeros, out, batch, *, station="original"):
    import numpy as np
    from pxr import UsdGeom, Vt
    from omni.kit.viewport.utility import get_active_viewport
    from isaacsim.core.utils.types import ArticulationAction
    world = env.world
    viewport = get_active_viewport()
    if viewport:
        viewport.updates_enabled = False  # only render the recording camera
    mesh = UsdGeom.Mesh(cloth.garment_mesh.prim)
    folding = batch.startswith("fold-")
    pinned = ASSETS
    if folding:
        from a3.adapter.fold import RIG_FILES
        from tools.simulation.a3.whole_scene import Whole, make_pads
        pinned = RIG_FILES
    assets = {k:sha256(Path(k).read_bytes()).hexdigest() for k in pinned}
    require(assets == pinned and abs(world.get_physics_dt()-1/60) < 1e-7, "SCENE_CHANGED")
    # Restore the same authored cloth and articulation state before each new process.
    robot.set_both_hand_state("open", "open")
    for _ in range(60):
        world.step(render=False)
    arms = (robot.dexleft, robot.dexright)
    drives = [tuple(x.copy() for x in arm._articulation_view.get_gains()) for arm in arms]
    home = [(a.get_joint_positions().copy(),
             a._articulation_view._physics_view.get_dof_position_targets().ravel().copy()) for a in arms]
    world.stop()
    points = np.asarray(mesh.GetPointsAttr().Get()).copy()
    velocity = np.asarray(mesh.GetVelocitiesAttr().Get()).copy()
    require(points.shape == (9844,3), "GARMENT")
    pads = make_pads(world, arms, mesh) if folding else None
    if folding:
        offset = np.random.default_rng(PROFILE.seed).uniform(-.003, .003, size=2)
        origin = origin + np.r_[offset, 0.]
        velocity = np.zeros_like(points)
    tray = None
    if station == "line":
        from tools.simulation.a3 import conveyor
        tray = conveyor.carrier(world.stage)
        origin = origin + np.array([conveyor.DISTANCE, 0., 0.])
    failures = []
    studio = batch == "fold-studio"
    if studio:
        import studio_bridge
    names = {"fold-studio": (), "web": ("manual",), "web-check": tuple(CASES), "web-joint": ("A", "C", "B"),
             "fold-smoke": ("A",), "fold-check": ("A", "C", "B"), "fold-joint": ("A", "C", "B"),
             "fold-retry": ("B",), "fold-a-joint": ("A",),
             "fold-b-joint": ("B",), "fold-c-joint": ("C",),
             "fold-stress": ("interrupt", "timeout", "disconnect", "pause", "deadline")}[batch]
    episodes = studio_bridge.episodes(out) if studio else ((key, out/key) for key in names)
    finishes = []
    for number, (name, directory) in enumerate(episodes, 1):
        directory.mkdir()
        world.stop()
        if studio:
            # Two reusable visual bindings, not two physics recipes. The
            # particle material, loaded garment mesh and grasp points stay put.
            from pxr import UsdShade
            if not finishes:
                finishes.append(cloth.material_prim)
            elif len(finishes) == 1:
                cloth.apply_visual_material("Assets/Material/Garment/linen_Blue.usd")
                finishes.append(cloth.material_prim)
            else:
                coat = UsdShade.Material(finishes[(number-1) % 2])
                for prim in [cloth.garment_mesh_prim, *cloth.garment_submesh]:
                    UsdShade.MaterialBindingAPI.Apply(prim).Bind(coat)
        if pads:
            pads.park()
        transfer = conveyor.Transfer(tray, fast=studio) if station == "line" else None
        mesh.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(points))
        mesh.GetVelocitiesAttr().Set(Vt.Vec3fArray.FromNumpy(velocity))
        env.reset()
        cloth.set_pose(pos=origin, ori=zeros)
        for arm, (positions, targets) in zip(arms, home):
            arm.set_solver_position_iteration_count(5)
            arm.set_solver_velocity_iteration_count(1)
            arm.set_joint_positions(positions)
            arm.set_joint_velocities(np.zeros_like(positions))
            arm.apply_action(ArticulationAction(joint_positions=targets))
        for arm, drive in zip(arms if folding else arms[:1], drives):
            arm._articulation_view.set_gains(*drive, save_to_usd=False)
        faults = CASES.get(name, ())
        print("PREPARING", name, flush=True)

        def start(*args):
            args = (*args, camera, vertices, world, robot, directory)
            scene = Whole(*args, pads=pads, transfer=transfer) if folding else Sleeve(*args)
            if folding:
                scene.profile["station"] = station
                if studio:
                    scene.profile.update(piece=number, fabric="pumpkin" if number % 2 else "blue")
                if station != "original":
                    from tools.simulation.a3.conveyor import SOURCE
                    scene.profile["source_sha256"][SOURCE] = sha256((ROOT/SOURCE).read_bytes()).hexdigest()
            scene.prepare("release" in faults)
            scene.sensor_available = "missing" not in faults
            if studio:
                return studio_bridge.serve(scene, faults)
            label = "fold-"+name if folding else name
            scene.serve("joint-"+label if batch.endswith("-joint") else label, faults)

        try:
            measure(env, robot, directory, live=start, before_step=pads.follow if pads else None)
        except (ValueError, BrokenPipeError, EOFError) as exc:
            if batch not in ("web-check", "fold-check", "fold-stress") or (
                    isinstance(exc, ValueError) and str(exc)!="GATEWAY_FAILED"):
                raise
            failures.append(name)
    require(not failures,"Incomplete browser trials: "+str(failures))


class Sleeve:
    def __init__(self, port, profile, sample, step, expected, matches, arms, phys, templates,
                 camera, vertices, world, robot, out):
        self.p, self.profile, self.sample, self.step = port, profile, sample, step
        self.expected, self.matches, self.templates = expected, matches, templates
        self.world, self.robot, self.left = world, robot, arms["left"]
        self.camera, self.vertices, self.phys, self.out = camera, vertices, phys, out
        self.permit = Permit(port)
        self.video = FrameWriter(out/"media")
        self.trace, self.stops = [], []
        self.at_pick = True
        self.camera_stamp = None
        self.position_hold = port.stop_drive
        port.stop_drive = self.brake
        self.drive = tuple(x.copy() for x in self.left._articulation_view.get_gains())
        require(profile["joint_names"] == [JOINTS, JOINTS], "JOINTS")
        port.caps = capabilities(port.caps["device_session"])
        profile.pop("plan")  # the fixed-pose stop-only experiment does not run here
        for rel in ("a3/adapter/sleeve.py", "a3/core/engine.py", "a3/core/assembly.py",
                    "tools/simulation/a3/live_scene.py", "tools/simulation/a3/live_web.py",
                    "tests/a3_adapter/stalled_scorer.py", "tests/a3_adapter/live_browser.cjs",
                    "prototypes/a3/app.js"):
            profile["source_sha256"][rel] = sha256((ROOT/rel).read_bytes()).hexdigest()
        # Record each scene independently of launch.json. A checkout change
        # between resets must invalidate the run even if source bytes match.
        profile["commit"] = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--verify", "HEAD"], text=True).strip()
        profile.update(caps=port.caps, capabilities_sha256=capability_id(port.caps),
                       trial_id=self.permit.trial, pid=os.getpid())

    def brake(self, order):
        # Velocity-mode damping on the moving articulation. Never write actual
        # joint velocities or poses. Keep the idle arm in position control.
        import numpy as np
        if self.p.last is None:
            return self.position_hold(order)
        view = self.left._articulation_view
        view.set_gains(kps=np.zeros_like(self.drive[0]), kds=self.drive[1].copy(), save_to_usd=False)
        view.set_joint_velocity_targets(np.zeros_like(self.drive[1]))
        result = self.position_hold(order)
        kps, kds = view.get_gains()
        targets = self.phys["left"].get_dof_velocity_targets()
        require(not np.any(kps) and not np.any(targets) and np.all(kds>0), "BRAKE_MODE")
        result.update(velocity_targets=targets.ravel().tolist(), damping=kds.ravel().tolist())
        return result

    def prepare(self, early_open):
        import numpy as np
        from Env_Config.Utils_Project.Transforms import Rotation, get_pose_relat
        from isaacsim.core.utils.rotations import quat_to_rot_matrix, rot_matrix_to_quat
        left = self.left
        self.fingers = list(left.hand_dof_indices)
        self.baseline = left.get_joint_positions()[self.fingers].copy()
        pick = np.array([-.4600427, .6103945, .02])
        mesh = self.vertices()
        distances = np.linalg.norm(mesh-pick,axis=1)
        require(np.isfinite(mesh).all() and distances.min() <= .04, "PICK_REGION")
        self.patch = np.argsort(distances)[:12]
        # The initial pose is prepared before any Engine or HTTP credentials exist.
        original_step = self.world.step
        self.world.step = lambda render=True: original_step(render=False)
        try:
            require(left.dense_step_action(pick, np.array([.579,-.579,-.406,.406])), "APPROACH")
            self.robot.set_both_hand_state("close")
            if early_open:
                self.robot.set_both_hand_state("open")
        finally:
            self.world.step = original_step
        for _ in range(90):
            self.step()
        # Rebase the idle hand's motor targets before boot. Repeated resets can
        # otherwise leave a small joint pushing against a hard stop. Never edit
        # velocity or position samples to make a window pass.
        from isaacsim.core.utils.types import ArticulationAction
        self.robot.dexright.apply_action(ArticulationAction(
            joint_positions=self.phys["right"].get_dof_positions().ravel().copy()))
        for _ in range(50):
            self.step()
        for side in SIDES:
            self.expected[side] = self.phys[side].get_dof_position_targets().ravel().copy()
        ori = np.array([.579,-.579,-.406,.406])
        wrist = pick + Rotation(ori, np.array([-.37,-.025,.025]))
        base, rotation = left.get_world_pose()
        xyz, rot = get_pose_relat(wrist + np.array([0., 0., .22]), quat_to_rot_matrix(ori),
                                  base, quat_to_rot_matrix(rotation))
        action, ok = left.ki_solver.compute_inverse_kinematics(
            xyz, rot_matrix_to_quat(rot), position_tolerance=.01)
        require(ok and list(action.joint_indices) == list(left.arm_dof_indices), "LIFT_IK")
        self.lift = action.joint_positions.copy()
        self.profile.update(pick_m=pick.tolist(), patch=self.patch.tolist(), baseline=self.baseline.tolist(),
                            damping=left._articulation_view.get_gains()[1].ravel().tolist(),
                            solver=[int(left.get_solver_position_iteration_count()),
                                    int(left.get_solver_velocity_iteration_count())],
                            lift=self.lift.tolist(), early_open=early_open, prepared=clock())
        save(self.out/"profile.json", self.profile)
        for _ in range(6):
            original_step(render=True)
        self.video.capture(self.camera.get_rgb_graph())

    def path(self, recovery):
        import numpy as np
        arm = list(self.left.arm_dof_indices)
        start = self.expected["left"].copy()
        grasp = start.copy()
        target = start.copy()
        if self.at_pick:
            if recovery:
                grasp[self.fingers] = self.templates["close"]["left"][self.fingers]
            target = grasp.copy()
            target[arm] = self.lift
            rows = np.vstack((np.linspace(start, grasp, 20), np.linspace(grasp, target, 38)))
        else:
            target[self.fingers] = self.templates["open"]["left"][self.fingers]
            t = np.linspace(0.,1.,26)[:,None]
            rows = np.vstack((start+(target-start)*(3*t**2-2*t**3),np.repeat(target[None,:],32,axis=0)))
        # Check every waypoint, including joint travel per 1/60 s controller tick.
        limits = self.phys["left"].get_dof_limits().reshape(-1, 2)
        require(np.isfinite(rows).all() and np.all(rows >= limits[:,0]-1e-5)
                and np.all(rows <= limits[:,1]+1e-5), "JOINT_BOUNDS")
        speeds = np.abs(np.diff(rows, axis=0))*60
        require(speeds[:,arm].max() <= 2.5 and speeds[:,self.fingers].max() <= 6.,
                "JOINT_RATE %.4f %.4f" % (speeds[:,arm].max(), speeds[:,self.fingers].max()))
        return rows.astype(start.dtype)

    def acquire_frame(self, key):
        """One RGB per observation. Rendering, readback and both writes spend its lease."""
        import numpy as np
        from PIL import Image
        self.camera_stamp = clock()
        self.step(render=True)
        rendered = clock()
        frame = self.camera.get_rgb_graph()
        readback = clock()
        valid = bool(frame is not None and frame.shape == (*RESOLUTION[::-1], 3) and np.std(frame) > 1.)
        if valid:
            Image.fromarray(frame).save(self.out/(key+".png"), compress_level=0)
        saved = clock()
        if valid and self.permit.task:
            self.video.capture(frame, self.permit.task)
        self.trace.append(dict(rgb=key, camera_start=self.camera_stamp, rendered_at=rendered,
                               readback_at=readback, saved_at=saved, video_at=clock()))
        return valid

    def observe(self, order):
        import numpy as np
        p = self.p
        next_frame = p.order["operation"] == "OBSERVE"
        p.order = order
        for _ in range(5 if next_frame else 0):
            self.step()
        key = uuid4().hex
        valid = self.acquire_frame(key)
        sim = p.sim_clock()
        q = self.left.get_joint_positions()
        encoder_at = clock()
        delta = float(np.max(np.abs(q[self.fingers]-self.baseline)))
        sensor = sleeve_detector()
        validating = order["purpose"] in ("START", "RESUME")
        # No expected hold at validation. A missing model is reported at the first hold check.
        phase = "OTHER" if validating else "LEFT_HOLD"
        anomaly = delta < .20
        obs = dict(observation_id=key, frame_id=key, phase=phase, expected_hold=not validating,
                   stage="LEFT", profile_version=PROFILE.version, garment=PROFILE.garment, goal=PROFILE.goal,
                   clock_domain=p.caps["clock_domain"], sim_time_s=sim, read_sim_time_s=p.sim_clock(),
                   capture_wall_monotonic_s=self.camera_stamp, camera_ref=key+".png", joint_ref=key,
                   encoder_reference=sensor.encoder, context_reference=sensor.context,
                   ready=bool(valid), confidence=1. if valid else 0., calibrated=bool(valid),
                   inside_workspace=bool(np.linalg.norm(self.left.get_cur_ee_pos()[0]) < 2.),
                   pose_valid=self.matches(self.expected), joints_finite=bool(np.isfinite(q).all()),
                   queue_empty=not p.queue, segment_active=p.active is not None,
                   deviation_clear=validating or not anomaly)
        self.permit.offer = None
        if not validating and not self.sensor_available:
            obs["input_error"] = "MISSING_SENSOR"
        elif not validating:
            obs["embedding"] = [delta]
            if not self.at_pick:
                point = self.vertices()[self.patch].mean(axis=0)
                view = self.left._articulation_view
                tip = self.phys["left"].get_link_transforms().reshape(-1,7)[
                    [view.body_names.index(k) for k in ("thtip","fftip")],:3].mean(axis=0)
                distance = float(np.linalg.norm(point-tip))
                held = point[2] >= .15 and distance <= .12
                obs["hold"] = dict(observation_id=key, evidence_ref=key, source="geometry_diagnostic",
                                   status="HELD" if held else "NOT_HELD")
                self.trace.append(dict(geometry=key, patch_m=point.tolist(), tip_m=tip.tolist()))
            recovery = anomaly and self.at_pick and order["purpose"] == "PREFLIGHT"
            if not anomaly or recovery:
                self.rows = self.path(recovery)
                obs["proposal"] = dict(profile_version=PROFILE.version, proposal_ref=uuid4().hex,
                    observation_id=key, operation="RECOVERY" if recovery else "NORMAL",
                    duration_sim_s=len(self.rows)/60, max_wall_s=3., bounds_checked=True, path_checked=True,
                    speed_checked=True, preconditions_met=True)
                self.permit.offer = obs
        self.trace.append(dict(observation=key, q=q.tolist(), delta=delta, purpose=order["purpose"],
                               camera=obs["camera_ref"], camera_start=self.camera_stamp, encoder_at=encoder_at))
        p.emit("OBSERVATION", observation=obs)

    def halt(self, order):
        p = self.p
        interrupted = p.active
        p.active = None
        self.permit.offer = None
        p.send(order)
        self.stops.append(dict(order=order, brake=p.brake, rows=p.rows, interrupted=interrupted))
        if interrupted:
            self.aborted = True

    def reject_expired(self, now, first_until):
        self.emergency("dispatch-expired")
        grant = self.p.order.get("authorization_id")
        if isinstance(grant, str):
            self.permit.grants.add(grant)
        self.trace.append(dict(rejected=self.p.order["command_id"], wall_s=now,
                               reason="DISPATCH_EXPIRED", first_until=first_until))
        self.p.emit("REJECTED", reason_code="DISPATCH_EXPIRED")

    def motion_step(self, render):
        started = clock()
        self.step(render=render)
        require(self.matches(self.expected), "TARGET_READBACK")
        self.index += 1
        if render:
            rendered = clock()
            frame = self.camera.get_rgb_graph()
            readback = clock()
            self.video.capture(frame, self.permit.task, moving=True)
            return dict(start=started, rendered_at=rendered, readback_at=readback, video_at=clock())

    def advance(self, first_until=None):
        import numpy as np
        from isaacsim.core.utils.types import ArticulationAction
        p = self.p
        target = self.rows[self.index]
        expected = target.copy()
        action = ArticulationAction(joint_positions=target.copy())
        # Gain restoration and SDK action construction may consume the remaining
        # lease. Only the first write needs that lease. Later ticks use the path limit.
        now = clock()
        if first_until is not None:
            if not (now <= first_until and now < self.deadline):
                return self.reject_expired(now, first_until)
            require(not p.locked and self.index == 0 and p.active is None, "DISPATCH_BLOCKED")
            p.active = p.last = p.order["command_id"]
            p.dispatches.append(p.last)
        else:
            require(now < self.deadline and not p.locked and p.active and self.index > 0, "PATH_EXPIRED")
        self.left.apply_action(action)
        self.expected["left"] = expected
        if first_until is not None:
            self.trace.append(dict(dispatch=now, command=p.last, task=self.permit.task,
                                   operation=p.order["operation"], generation=p.generation))
        render = (self.index+1) % 4 == 0 or self.index+1 == len(self.rows)
        video = self.motion_step(render)
        self.trace.append(dict(step=self.index, command=p.active, wall_s=clock(), sim_s=p.sim_clock(), video=video,
                               target=target.tolist(), peak_rad_s=float(np.abs(
                                   self.phys["left"].get_dof_velocities()).max())))
        if self.index == len(self.rows):
            released = not self.at_pick
            self.at_pick = False
            p.active = None
            p.emit("SEGMENT_FINISHED", queue_empty=True, segment_active=False, stage="LEFT",
                   stage_complete=released, evidence_ref=p.last)

    def command(self, order):
        p = self.p
        op = order["operation"]
        self.trace.append(dict(order=order, received=clock()))
        self.permit.accept(order)
        if op == "HALT":
            self.halt(order)
        elif op == "OBSERVE":
            if self.aborted:
                p.order = order
                p.emit("REJECTED", reason_code="REPREPARE_SCENE")
            else:
                self.observe(order)
        else:
            require(not self.aborted, "REPREPARE_SCENE")
            now = clock()
            p.order = order
            first_until = self.permit.first_deadline(order, self.camera_stamp)
            if now > first_until:
                return self.reject_expired(now, first_until)
            require(now >= self.camera_stamp, "STALE_CAMERA")
            self.permit.authorize(order, now)
            self.restore_drive()
            self.deadline, self.index = now+order["max_wall_s"], 0
            self.advance(first_until)

    def restore_drive(self):
        self.left._articulation_view.set_gains(*self.drive, save_to_usd=False)

    def passive_work(self):
        return False

    def idle(self):
        """Hook for passive measurements. No motor commands here."""

    def loop(self, pipe, faults):
        p = self.p
        write(pipe, dict(caps=p.caps))
        for _ in range(12):
            require(read(pipe).get("ping") is True, "SYNC")
            write(pipe, dict(stamp=clock()))
        heartbeat = clock()
        while True:
            settling = (p.locked and p.order and p.order["operation"] == "HALT" and not p.confirmed
                        and clock()-p.order["accepted_at"] < 1.)
            advancing = (p.locked and p.confirmed and self.passive_work())
            if pipe.poll(0 if settling or p.active or advancing else .008):
                order = read(pipe)
                if "close" in order:
                    session = p.caps["device_session"]
                    require(order.get("close") is True and set(order) == {"close", "device_session"}
                            and order.get("device_session") == session, "INVALID_CLOSE")
                    if p.active or not p.locked:
                        self.emergency()
                    # Transport teardown only. Never publish this as HALT_ACK or rest.
                    write(pipe, dict(closed=session))
                    return
                self.command(order)
            elif p.active:
                if "cut" in faults and self.index == 30:
                    return "cut"
                self.advance()
            elif settling:
                p.observe(self.sample())
            elif p.locked and p.confirmed:
                self.idle()
            if p.order and clock()-heartbeat >= .10:
                p.emit("HEARTBEAT")
                heartbeat = clock()
            for msg in p.poll():
                if msg["event"] == "REST_SAMPLES" and "ack_only" in faults and self.permit.task:
                    self.trace.append(dict(withheld=msg["stop_request_id"]))
                    continue
                write(pipe, msg)
                if msg["event"] == "HEARTBEAT":
                    self.trace.append(dict(heartbeat_sent=clock(), sequence_no=msg["sequence_no"]))

    def serve(self, name, faults):
        self.aborted = False
        p = self.p
        address = r"\\.\pipe\folding-" + uuid4().hex
        secret = secrets.token_bytes(32)
        # Pass the private connection details over inherited stdin. Never in a URL or log.
        with Listener(address, family="AF_PIPE", authkey=secret) as listener:
            entry = (ROOT/"tests/a3_adapter/stalled_scorer.py" if name in ("deadline", "fold-deadline") else
                     Path(__file__).with_name("live_web.py"))
            proc = subprocess.Popen([os.environ["A3_CORE_PYTHON"], "-I", "-S",
                    str(entry), str(self.out), name],
                    cwd=ROOT, stdin=subprocess.PIPE, env=dict(os.environ, A3_VIDEO_ENCODER=encoder_path()))
            proc.stdin.write((json.dumps([address,secret.hex()])+"\n").encode())
            proc.stdin.close()
            try:
                with accept_peer(listener, proc) as pipe:
                    result = self.loop(pipe, faults)
                if result == "cut":
                    self.emergency()
                    self.trace.append(dict(disconnected=clock()))
                    with accept_peer(listener, proc) as pipe:
                        self.loop(pipe, ())
                require(proc.wait(timeout=10)==0, "GATEWAY_FAILED")
            finally:
                if p.active or not p.locked:
                    self.emergency()
                save(self.out/"device.json", dict(trial=self.permit.trial, task=self.permit.task,
                    dispatches=p.dispatches, trace=self.trace, stops=self.stops))
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=8)

    def emergency(self, reason="local-disconnect"):
        p = self.p
        p.locked, p.active, p.confirmed = True, None, None
        p.queue.clear()
        self.permit.offer = None
        self.aborted = True
        p.stop_drive(dict(stop_request_id=reason))
