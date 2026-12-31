"""Isolated Isaac diagnostic. Never import this in a gateway or advertise verified rest."""
import hashlib
import json
import random
import sys
import time
import uuid
from pathlib import Path

now = time.perf_counter
start = now()
here = Path(__file__).resolve()
out = Path(sys.argv[1])
batch = sys.argv[2]
fold_batch = batch.startswith("fold-")
station = sys.argv[3] if len(sys.argv) > 3 else "original"
if station != "original" and (not fold_batch or station not in ("static", "line")):
    raise ValueError("INVALID_STATION")
web_batch = fold_batch or batch in ("web", "web-check", "web-joint")
plan = here.parents[3] / "docs/assignment-3/evidence/ma/p4-pilot-draft.json"


def save(path, row):
    path.write_text(json.dumps(row, allow_nan=False, indent=2), encoding="utf8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def jobs():
    if batch in ("abc","combined"):
        for name, condition in zip("ABC", ("normal", "left_release", "missing")):
            yield name, 17, condition, "fixed"
    if batch in ("pilot","combined"):
        for b in json.loads(plan.read_text(encoding="utf8"))["blocks"]:
            for method in b["order"]:
                yield b["block_id"], b["seed"], b["condition"], method



def decision(sensor, method):
    # Only current-frame availability and measured finger displacement. No case ID.
    if not sensor["model_ready"] or not sensor["rgb_valid"]:
        return "INPUT_UNAVAILABLE"
    if sensor["open_delta_rad"] < .20:
        return "PREFLIGHT" if method == "fixed" else "HELP"
    return "NO_OPEN_ALERT"


def run():
    import imageio.v2 as imageio
    import numpy as np
    from pxr import Usd, UsdGeom
    from Env_Config.Camera.Recording_Camera import Recording_Camera
    from Env_Config.Garment.Particle_Garment import Particle_Garment
    from Env_Config.Robot.BimanualDex_Ur10e import Bimanual_Ur10e
    from Env_Config.Room.Real_Ground import Real_Ground
    from Env_StandAlone.BaseEnv import BaseEnv

    env = BaseEnv()
    env.physics.set_gpu_max_rigid_contact_count(262144)
    env.physics.set_gpu_max_rigid_patch_count(262144)
    Real_Ground(env.scene)
    if station != "original":
        from conveyor import build
        build(env.world.stage, through=station == "line", batch=batch == "fold-studio")
    origin = np.array([0., .8, .2])
    zeros = np.zeros(3)
    asset = Path("Assets/Garment/Tops/Collar_Lsleeve_FrontClose/TCLC_018/TCLC_018_obj.usd")
    material = dict(particle_contact_offset=.012, fluid_rest_offset=.010, solid_rest_offset=.010)
    profile = {}
    if web_batch:
        material["solver_position_iteration_count"] = 6
        profile["material"] = material
    if batch == "paired-pad" or fold_batch:
        from pads import MATERIAL, MODEL, PICK
        material = MATERIAL.copy()
        if fold_batch:
            material["solver_position_iteration_count"] = 16
        profile = dict(model=MODEL, material=material, pad_sha256=digest(here.with_name("pads.py")))
    if fold_batch:
        profile["station"] = station
    cloth = Particle_Garment(env.world, pos=origin, ori=zeros, usd_path=str(asset.resolve()),
                             contact_offset=.012, rest_offset=.010, **material)
    robot = Bimanual_Ur10e(env.world, np.array([-.8, 0, .5]), zeros, np.array([.8, 0, .5]), zeros)
    left, right = robot.dexleft, robot.dexright
    resolution = (240, 180)
    if web_batch:
        from live_media import RESOLUTION
        resolution = RESOLUTION
    position = [0., 5.27, 7.85] if station == "line" else [0., 4., 6.]
    cam = Recording_Camera(camera_position=np.array(position),
                           camera_orientation=np.array([0, 60, -90.]), resolution=resolution, frequency=30)
    mesh = cloth.garment_mesh
    tips = [env.world.stage.GetPrimAtPath("/World/DexLeft/" + n) for n in ("fftip", "thtip")]
    pick = np.array([-.4600427, .6103945, .02])
    lift = pick.copy()
    lift[2] = .30
    orientation = np.array([.579, -.579, -.406, .406])

    def tick(n):
        for _ in range(n):
            env.step()

    def transform(prim):
        return UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default())

    def vertices():
        points = np.asarray(mesh._get_points_pose())
        return (np.column_stack((points, np.ones(len(points)))) @ np.asarray(transform(mesh.prim)))[:, :3]

    def fingers():
        return left.get_joint_positions()[list(left.hand_dof_indices)].copy()

    def stamp():
        return dict(wall_s=now(), sim_s=float(env.world.current_time))

    env.reset()
    cam.initialize(depth_enable=False)
    cloth.set_pose(pos=origin, ori=zeros)
    tick(30)
    save(out / "profile.json", dict(source="simulation", clock="process perf_counter seconds",
         init_s=now()-start, physics_dt_s=float(env.world.get_physics_dt()), asset=str(asset.as_posix()),
         vertices=len(vertices()), joints=[list(a.dof_names) for a in (left, right)],
         target_source=("fold_motion.py table m" if fold_batch else
                        "pads.py scripted world m" if batch == "paired-pad" else "garment_fault_probe.py scripted world m"),
         pick_m=list(PICK) if batch == "paired-pad" or fold_batch else pick.tolist(), **profile,
         script_sha256=digest(here), hashes={str(p.as_posix()): digest(p) for p in
         [asset, Path("Env_Config/Robot/BimanualDex_Ur10e.py"), Path("Env_StandAlone/BaseEnv.py")]}))
    if batch in ("paired", "paired-pad"):
        from paired import collect
        collect(env, robot, cloth, cam, vertices, origin, zeros, out, plan, use_pads=bool(profile))
        return
    if web_batch:
        from live_scene import run_live
        run_live(env, robot, cloth, cam, vertices, origin, zeros, out, batch, station=station)
        return
    if batch in ("rest", "ipc"):
        from rest_scene import measure
        measure(env, robot, out, ipc=batch == "ipc")
        return
    # The stop probe is a dispatch barrier, with no assumption about the internal SDK queue.
    robot.set_both_hand_state("open", "open")
    tick(30)
    open_pose = fingers()
    probes = []
    for i in range(4):
        ctl = left.get_articulation_controller()
        original = ctl.apply_action
        log = dict(mode="sync20" if i % 2 == 0 else "single", received=stamp(), samples=[])
        probes.append(log)

        def counted(*args, **kwargs):
            if "halt" in log:
                raise RuntimeError("dispatch after stop")
            log["dispatch"] = stamp()
            value = original(*args, **kwargs)
            log["halt"] = stamp()
            return value

        ctl.apply_action = counted
        try:
            if i % 2 == 0:
                robot.set_both_hand_state("close")
            else:
                from isaacsim.core.utils.types import ArticulationAction
                left.apply_action(ArticulationAction(joint_positions=open_pose,
                                                     joint_indices=np.array(left.hand_dof_indices)))
        finally:
            ctl.apply_action = original
        log["returned"] = stamp()
        for _ in range(14):
            env.step()
            q = np.concatenate([a.get_joint_velocities() for a in (left, right)])
            log["samples"].append(dict(**stamp(), max_abs_rad_s=float(np.abs(q).max()), q_rad_s=q.tolist()))
        log.update(queue_empty=None, gripper_m_s=None, confirmed=False)
        save(out / "stop.json", probes)
        print("PROBE", i, flush=True)

    for block, seed, condition, method in jobs():
        random.seed(seed)
        np.random.seed(seed)
        folder = out / (block + "-" + method)
        folder.mkdir()
        record = dict(trial_id=uuid.uuid4().hex, block_id=block, condition=condition, method=method,
                      seed=seed, source="simulation", scope="first_sleeve_diagnostic",
                      quality="NOT_ASSESSED", eligible=False, events=[], start_wall_s=now())
        events = record["events"]
        visible, geo, dispatches = [], [], []
        env.reset()
        cloth.set_pose(pos=origin, ori=zeros)
        robot.set_both_hand_state("open", "open")
        tick(100)
        baseline = fingers()
        root = vertices()
        ids = np.argsort(np.linalg.norm(root[:, :2] - pick[:2], axis=1))[:12]
        np.save(folder / "settled.npy", root)
        record.update(ready=stamp(), patch_ids=ids.tolist())
        ctl = left.get_articulation_controller()
        original = ctl.apply_action

        def traced(*args, **kwargs):
            dispatches.append(dict(**stamp(), phase=events[-1]["phase"]))
            return original(*args, **kwargs)

        def action(phase, target):
            event = dict(phase=phase, receive=stamp(), target=target if isinstance(target, str) else target.tolist())
            events.append(event)
            if isinstance(target, str):
                robot.set_both_hand_state(target)
            elif not left.dense_step_action(target, orientation, dense_sample_scale=.01):
                raise RuntimeError("IK_FAILED")
            event["end"] = stamp()
            tick(12)

        def window(phase, available=True):
            for _ in range(8):
                tick(3)
                frame = cam.get_rgb_graph()
                key = uuid.uuid4().hex
                valid = frame is not None and frame.shape == (180, 240, 3) and np.std(frame) > 1
                q = fingers()
                visible.append(dict(**stamp(), id=key, phase=phase, model_ready=available,
                                    rgb_valid=bool(valid), fingers_rad=q.tolist(),
                                    open_delta_rad=float(np.max(np.abs(q-baseline)))))
                if valid:
                    imageio.imwrite(folder / (key + ".png"), frame)
                point = vertices()[ids].mean(axis=0)
                tip = np.mean([np.asarray(transform(p).ExtractTranslation()) for p in tips], axis=0)
                geo.append(dict(id=key, patch_m=point.tolist(), tip_m=tip.tolist(),
                                distance_m=float(np.linalg.norm(point-tip))))
            return visible[-1]

        ctl.apply_action = traced
        try:
            action("approach", pick)
            action("close", "close")
            window("closed")
            action("lift", lift)
            window("lifted")
            if condition == "left_release":
                action("injection", "open")
            sample = window("hold", condition != "missing")
            record["decision"] = choice = decision(sample, method)
            record["dispatch_count_at_check"] = len(dispatches)
            if choice == "PREFLIGHT":
                check = window("preflight")
                if decision(check, method) == "PREFLIGHT" and now()-check["wall_s"] <= 1:
                    action("retreat", lift + np.array([0, -.15, .05]))
                    tick(45)
                    action("reapproach", pick)
                    action("reclose", "close")
                    action("relift", lift)
                    window("verify")
                    record["outcome"] = "RECHECK_REQUIRES_REVIEW"
                else:
                    record["outcome"] = "PREFLIGHT_REJECTED"
            elif choice == "NO_OPEN_ALERT":
                action("transfer", np.array([.160156, 1.0065818, .30]))
                window("transferred")
                action("release", "open")
                window("legal_release")
                record["outcome"] = "SEGMENT_ONLY"
            else:
                record["outcome"] = "HELP"
        except RuntimeError as exc:
            record.update(outcome="ABORT", error=str(exc))
        finally:
            ctl.apply_action = original
            record.update(end=stamp(), dispatch_count=len(dispatches))
            for name, data in [("visible", visible), ("geometry", geo), ("dispatch", dispatches), ("trial", record)]:
                save(folder / (name+".json"), data)
            print("TRIAL", block, method, record["outcome"], flush=True)


if __name__ == "__main__":
    if batch == "fold-studio":
        import studio_bridge
        studio_bridge.configure()
    sys.argv = sys.argv[:1]
    from isaacsim import SimulationApp
    render_options = dict(anti_aliasing=0) if web_batch else {}
    app = SimulationApp(dict(headless=True, width=320, height=240, multi_gpu=False, **render_options, extra_args=["--/app/vulkan=false",
        "--/plugins/carb.tasking.plugin/threadCount=4", "--/plugins/omni.tbb.globalcontrol/maxThreadCount=4",
        "--/persistent/physics/numThreads=4"]))
    try:
        run()
        save(out / "complete.json", dict(elapsed_before_close_s=now()-start))
    except Exception:
        import traceback
        traceback.print_exc()
        raise
    finally:
        app.close()
