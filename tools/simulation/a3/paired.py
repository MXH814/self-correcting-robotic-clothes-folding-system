"""Workstation-only P4 pilot. No production permission or quality label."""
from hashlib import sha256
import json
from pathlib import Path
import random
import sys
from time import perf_counter as clock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
if not __package__:  # Isaac loads this file as a top-level module.
    sys.path.insert(0, str(ROOT))
from a3.core.detectors import identity, number
from a3.core.study import validate_plan


RELEASES = {"release_0": "left", "release_1": "right", "release_hem": "hem"}


def completed_stages(events):
    """Preserve log order and multiplicity, including in failed trials."""
    return [RELEASES[e["action"]] for e in events
            if e.get("action") in RELEASES and "end" in e and "end_sim_s" in e]


def check_sequence(events, required, outcome):
    """Both clocks must advance in log order. Help may leave a valid prefix."""
    wall = sim = 0
    finished = False
    for event in events:
        action = "action" in event
        if action == ("frame" in event):
            raise ValueError("invalid event")
        if not action and event["frame"].startswith("end_"):
            finished = True
        if action and finished:
            raise ValueError("action after endpoint")
        if action and event["action"].startswith("release_") and event["action"] not in RELEASES:
            raise ValueError("unknown release")
        start = event.get("start" if action else "at")
        sim_start = event.get("sim_s")
        if not (number(start) and number(sim_start) and wall <= start and sim <= sim_start):
            raise ValueError("event order")
        wall, sim = start, sim_start
        if action:
            if outcome == "FAILED" and "end" not in event and "end_sim_s" not in event:
                finished = True
                continue
            wall, sim = event.get("end"), event.get("end_sim_s")
            if not (number(wall) and number(sim) and start < wall and sim_start < sim):
                raise ValueError("action interval")
    stages = completed_stages(events)
    if stages != required[:len(stages)]:
        raise ValueError("release order")
    if outcome == "COMPLETED" and stages != required:
        raise ValueError("incomplete script")
    return stages


def save(path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, allow_nan=False, indent=2)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def choose(delta, valid, method):
    if not valid:
        return "MISSING"
    if delta < .20:
        return "REGRASP" if method == "fixed" else "HELP"
    return "CONTINUE"


def collect(env, robot, cloth, cam, vertices, origin, zeros, out, plan, use_pads=False):
    import imageio.v2 as imageio
    import numpy as np
    from landmarks import landmarks, reference
    from a3.adapter.rest import TIPS, SIDES, measured
    from pxr import UsdGeom, Vt
    from isaacsim.core.utils.types import ArticulationAction

    arms = [robot.dexleft, robot.dexright]
    world = env.world
    sim = lambda: float(world.current_time)
    original_step = world.step
    # Do not pay for image rendering on every IK or settling step.
    pads = None

    def step(render=True):
        if pads is not None:
            pads.follow()
        original_step(render=False)

    world.step = step

    def advance(n):
        for _ in range(n):
            world.step()

    mesh = UsdGeom.Mesh(cloth.garment_mesh.prim)
    robot.set_both_hand_state("open", "open")
    advance(100)
    # The CPU readback backend exposes USD, not a live PhysX cloth setter.
    # Freeze pre-drop inputs, then record the actual settled mesh independently.
    home = np.array([a.get_joint_positions() for a in arms])
    targets = np.array([a._articulation_view._physics_view.get_dof_position_targets().ravel() for a in arms])
    world.stop()
    authored = np.asarray(mesh.GetPointsAttr().Get()).copy()
    if authored.shape != (9844, 3) or not np.isfinite(authored).all():
        raise RuntimeError("INVALID_USD_INPUT")

    def restore(data):
        world.stop()
        if pads is not None:
            pads.park()
        mesh.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(data["points"]))
        mesh.GetVelocitiesAttr().Set(Vt.Vec3fArray.FromNumpy(data["velocity"]))
        errors = dict(points=float(np.abs(np.asarray(mesh.GetPointsAttr().Get())-data["points"]).max()),
                      velocity=float(np.abs(np.asarray(mesh.GetVelocitiesAttr().Get())-data["velocity"]).max()))
        # World.reset rebuilds the cloth transform. Apply the drop position
        # after reset, as in the original left-sleeve scene.
        env.reset()
        cloth.set_pose(pos=data["origin"], ori=zeros)
        errors["origin"] = float(np.abs(cloth.garment_mesh.get_world_pose()[0]-data["origin"]).max())
        for i, arm in enumerate(arms):
            arm.set_joint_positions(data["home"][i])
            arm.set_joint_velocities(np.zeros_like(data["home"][i]))
            arm.apply_action(ArticulationAction(joint_positions=data["targets"][i]))
            q = arm.get_joint_positions()
            target = arm._articulation_view._physics_view.get_dof_position_targets().ravel()
            errors["q%d"%i] = float(np.abs(q-data["home"][i]).max())
            errors["dq%d"%i] = float(np.abs(arm.get_joint_velocities()).max())
            errors["target%d"%i] = float(np.abs(target-data["targets"][i]).max())
        return errors

    orientations = [np.array([.579, -.579, -.406, .406]), np.array([.406, -.406, -.579, .579])]
    if use_pads:
        from pads import Pads, PICK, RETRY, HEM, SLEEVES, STANDOFF, MODEL, AFTER_RETRY
        pads = Pads(world, arms, orientations, mesh)

    schedule = json.loads(plan.read_text(encoding="utf8"))
    for seed in sorted({b["seed"] for b in schedule["blocks"]}):
        path = out / ("seed-%d.npz" % seed)
        offset = np.random.default_rng(seed).uniform(-.003,.003,size=2)
        np.savez(path, points=authored, velocity=np.zeros_like(authored),
                 origin=origin+np.r_[offset,0.], home=home, targets=targets)
        for b in schedule["blocks"]:
            if b["seed"] == seed:
                b["snapshot_sha256"] = digest(path)
    script = Path(__file__)
    schedule["landmarks_sha256"] = digest(script.with_name("landmarks.py"))
    schedule["window"] = dict(samples=25, stride_physics_steps=5, rest_steps=8, max_wait_steps=240)
    schedule.update(frozen=True, profile_sha256=digest(out/"profile.json"), controller_sha256=digest(script),
                    detector_sha256=digest(script), protocol_sha256=digest(ROOT/"docs/assignment-3/validation.md"))
    if use_pads:
        schedule.update(grasp_model=MODEL, pad_sha256=digest(script.with_name("pads.py")))
    validate_plan(schedule)
    save(out/"plan.json", schedule)
    hands = robot.set_both_hand_state
    pick = np.array(PICK if use_pads else [-.4600427, .6103945, .02])
    lift = pick.copy()
    lift[2] = .21 if use_pads else .30
    across = np.array([.160156, 1.0065818, .30])
    mirror = np.array([-1, 1, 1])

    def trial(block, method):
        start = clock()
        tid = uuid4().hex
        folder = out/tid
        folder.mkdir()
        random.seed(block["seed"])
        np.random.seed(block["seed"])
        path = out/("seed-%d.npz" % block["seed"])
        if digest(path) != block["snapshot_sha256"]:
            raise RuntimeError("CHANGED_SNAPSHOT")
        with np.load(path) as data:
            errors = restore(data)
        print("RESTORE", block["block_id"], method, errors, flush=True)
        if max(errors.values()) > 1e-6:
            raise RuntimeError("RESET_MISMATCH")
        advance(120)
        settled = vertices()
        np.save(folder/"settled.npy", settled)
        distances = [float(np.linalg.norm(settled-t,axis=1).min()) for t in (pick, pick*mirror)]
        print("PICK_DISTANCES", distances, flush=True)
        if not np.isfinite(settled).all() or max(distances) > .04:
            raise RuntimeError("GARMENT_OUTSIDE_PICK_REGION")
        quality = reference(settled)
        save(folder/"reference.json", quality)
        t0 = sim()
        baseline = arms[0].get_joint_positions()[list(arms[0].hand_dof_indices)]
        events = []
        record = dict(source="simulation", trial_id=tid, operator="Zhang Mingbo", method=method,
                      plan_sha256=identity(schedule), mode="isolated_diagnostic", start_wall_s=start,
                      reset_wall_s=clock()-start, initial_max_abs=errors, pick_distances_m=distances, cost_usd=0., manual=False,
                      attempts=0, help=False, method_failure=False, physical_anomaly=False,
                      pre_injection_failure=False, local_recovery="NOT_APPLICABLE", action_started=False,
                      stop_confirmed=False, quality="NOT_ASSESSED", events=events,
                      **{k:block[k] for k in ("block_id", "seed", "garment", "condition", "snapshot_sha256")})

        def snapshot(name):
            # Offline diagnostics only. These arrays never feed choose() or IK.
            if use_pads:
                np.save(folder/(name+".npy"), vertices())

        def frame(name):
            for _ in range(3):
                original_step(render=True)
            image = cam.get_rgb_graph()
            valid = image is not None and image.shape == (180,240,3) and np.std(image)>1
            if valid:
                imageio.imwrite(folder/(name+".png"), image)
            q = arms[0].get_joint_positions()[list(arms[0].hand_dof_indices)]
            delta = float(np.max(abs(q-baseline)))
            events.append(dict(frame=name, at=clock(), sim_s=sim(), valid=bool(valid), open_delta_rad=delta))
            return choose(delta, valid, method)

        def action(name, func, *args):
            entry = dict(action=name, start=clock(), sim_s=sim())
            events.append(entry)
            record["action_started"] = True
            if use_pads and func == hands:
                entry["pads"] = [pads.command(i, state) for i, state in enumerate(args) if state != "None"]
            value = func(*args)
            if use_pads and func != hands:
                advance(10)
            entry.update(end=clock(), end_sim_s=sim())
            if value is not None and not value:
                raise RuntimeError("IK_FAILED_"+name)

        def move(i, name, target):
            if use_pads:
                target = target + np.array([0, 0, STANDOFF])
            action(name, arms[i].dense_step_action, target, orientations[i])

        def settle(n):
            if use_pads:
                advance(n)
                return
            cloth.particle_material.set_gravity_scale(10.)
            try:
                advance(n)
            finally:
                cloth.particle_material.set_gravity_scale(1.)

        def finish_sleeve(i):
            if use_pads:
                route = AFTER_RETRY if i == 0 and record["attempts"] else SLEEVES[i]
                for phase, xyz in zip(("transfer", "lower"), route):
                    move(i, "%s_%d" % (phase, i), np.array(xyz))
                    advance(6)
            else:
                move(i, "transfer_%d"%i, across if i==0 else across*mirror)
            snapshot("transfer_%d"%i)
            action("release_%d"%i, hands, *(("open","None") if i==0 else ("None","open")))
            settle(15 if use_pads else 200)
            move(i, "clear_%d"%i, np.array([-.6 if i==0 else .6,.8,.5]))
            frame("sleeve_%d"%i)
            snapshot("clear_%d"%i)

        def fold():
            move(0, "approach", pick)
            action("close", hands, "close")
            move(0, "lift", lift)
            advance(24)
            frame("before")
            np.save(folder/"lifted.npy", vertices())
            if block["condition"] == "left_release":
                action("inject", hands, "open")
            advance(24)
            decision = frame("hold")
            record["decision"] = decision
            np.save(folder/"hold.npy", vertices())
            if decision == "REGRASP":
                if frame("preflight") != "REGRASP":
                    return "PREFLIGHT_REFUSED"
                record["attempts"] = 1
                record["local_recovery"] = "UNCONFIRMED"
                move(0, "retreat", lift+np.array([0, -.065 if use_pads else -.15, .05]))
                advance(45)
                move(0, "retry", np.array(RETRY) if use_pads else pick)
                action("reclose", hands, "close")
                move(0, "relift", lift)
                advance(24)
                snapshot("relifted")
                if frame("verify") != "CONTINUE":
                    return "OPEN_OR_MISSING"
                # Continue the isolated controller to inspect the endpoint.
                # Finger closure alone never establishes a successful recovery.
            elif decision != "CONTINUE":
                return decision
            finish_sleeve(0)
            move(1, "approach_right", pick*mirror)
            action("close_right", hands, "None", "close")
            move(1, "lift_right", lift*mirror)
            finish_sleeve(1)
            hem_path = HEM if use_pads else (
                ("hem",.177,.524,.0), ("lift_hem",.177,.524,.24), ("turn",.160,1.107,.20))
            for name, x, y, z in hem_path:
                if use_pads:
                    z += STANDOFF
                action(name, robot.dense_move_both_ik, np.array([-x,y,z]), orientations[0],
                       np.array([x,y,z]), orientations[1])
                if use_pads:
                    advance(5)
                if name == "hem":
                    action("grasp_hem", hands, "close", "close")
            snapshot("turn")
            action("release_hem", hands, "open", "open")
            settle(30 if use_pads else 100)
            action("clear_hem", robot.dense_move_both_ik, np.array([-.42,.94,.45]), orientations[0],
                   np.array([.42,.94,.45]), orientations[1])
            return "SCRIPT_END"

        try:
            reason = fold()
            record.update(reason=reason, outcome="COMPLETED" if reason=="SCRIPT_END" else "TERMINATED",
                          help=reason!="SCRIPT_END")
        except RuntimeError as exc:
            record.update(outcome="FAILED", reason=str(exc), method_failure=True,
                          pre_injection_failure=block["condition"]=="left_release" and
                          not any(e.get("action")=="inject" for e in events))
        # Passive recording only, including on help/abort. No motion after a refusal.
        advance(300 if use_pads else 60)
        names = [list(a.dof_names) for a in arms]
        links = [[a._articulation_view.body_names.index(n) for n in TIPS] for a in arms]
        speed_rows, history, samples = [], [], []
        stable = 0
        # Passive rest of the simulated arms, in physics time. This does not
        # establish the timed IPC HALT contract, which is tested separately.
        for _ in range(240):
            advance(1)
            reading = dict(sim_s=sim(), step=int(world.current_time_step_index))
            for side, arm, ids in zip(SIDES, arms, links):
                phys = arm._articulation_view._physics_view
                reading[side] = dict(q_rad_s=phys.get_dof_velocities().ravel().tolist(),
                                     tips_m=phys.get_link_transforms().reshape(-1,7)[ids,:3].tolist())
            reading["wall_s"] = clock()
            if speed_rows:
                speed = measured(speed_rows[-1], reading, names)
                good = all(abs(v) <= (.005 if k.endswith("_opening") else .01) for k,v in speed.items())
                stable = stable+1 if good else 0
            speed_rows.append(reading)
            if stable >= 8:
                break
        save(folder/"passive.json", speed_rows)
        quality["rest_sim_s"] = sim() if stable >= 8 else None
        for j in range(25):
            if j:
                advance(2)
            frame("end_%02d"%j)
            history.append(vertices())
            samples.append(dict(sim_s=sim(),positions_m=landmarks(history[-1])))
        try:
            stages = check_sequence(events, quality["required_stages"], record["outcome"])
        except ValueError as exc:
            stages = completed_stages(events)
            record.update(outcome="FAILED", reason=str(exc), method_failure=True)
        quality.update(completed_stages=stages, samples=samples)
        quality["physical_anomaly"] = bool(not np.isfinite(history).all() or np.max(np.abs(history)) > 5)
        save(folder/"quality-input.json", quality)
        points = np.array(history)
        np.save(folder/"endpoint.npy", points)
        record.update(active_sim_s=sim()-t0,wall_s=clock()-start,
                      last_drift_m=float(np.linalg.norm(points[-1]-points[0],axis=1).max()),
                      physical_anomaly=bool(not np.isfinite(points).all() or np.abs(points).max()>5),
                      files={p.name:digest(p) for p in sorted(folder.iterdir())})
        save(folder/"trial.json", record)
        print("P4", block["block_id"], method, record["reason"], record["wall_s"], flush=True)

    for block in schedule["blocks"]:
        for method in block["order"]:
            trial(block, method)
