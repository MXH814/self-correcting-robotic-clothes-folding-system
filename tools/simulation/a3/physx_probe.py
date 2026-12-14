"""CPU PhysX, actual UR10e + Shadow assets. No viewport, cloth or policy."""
import hashlib
import json
import os
from pathlib import Path
import sys
from time import perf_counter as now, sleep

started = now()
out = Path(sys.argv[1])
sys.argv = sys.argv[:1]
import isaacsim
import carb
import omni.kit.app

kit = Path(os.environ["CARB_APP_PATH"])
framework = carb.get_framework()
framework.load_plugins(loaded_file_wildcards=["omni.kit.app.plugin"],
                       search_paths=[str(kit / "kernel/plugins")])
app = omni.kit.app.get_app()
args = [__file__, str(kit / "apps/omni.app.empty.kit"), "--portable", "--no-window",
        "--/app/fastShutdown=true", "--/app/enableStdoutOutput=true",
        "--/plugins/carb.tasking.plugin/threadCount=3", "--/app/extensions/registryEnabled=false"]
for folder in ("exts", "extscache", "extsPhysics"):
    args.extend(["--ext-folder", str(kit.parent / folder)])
app.startup("kit", str(kit), args + ["--enable", "omni.physx.tensors"])
app.update()


def probe():
    import numpy as np
    import omni.physx
    import omni.physics.tensors as tensors
    from pxr import Gf, Usd, UsdGeom, UsdPhysics, UsdUtils

    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageMetersPerUnit(stage, 1.)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdPhysics.Scene.Define(stage, "/physics").CreateGravityMagnitudeAttr(0.)
    assets = {}
    for side, x in (("left", -.8), ("right", .8)):
        path = Path("Assets/Robots/assembly/ur10e_shadow") / ("ur10e_shadow_" + side + "_hand_glb.usd")
        assets[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        prim = stage.DefinePrim("/Arm_" + side, "Xform")
        prim.GetReferences().AddReference(str(path.resolve()))
        UsdGeom.Xformable(prim).ClearXformOpOrder()
        UsdGeom.Xformable(prim).AddTranslateOp(opSuffix="probe").Set(Gf.Vec3d(x, 0, .5))
    roots = [str(p.GetPath()) for p in stage.Traverse() if p.HasAPI(UsdPhysics.ArticulationRootAPI)]
    print("ROOTS", roots, flush=True)
    sid = UsdUtils.StageCache.Get().Insert(stage).ToLongInt()
    sim = omni.physx.get_physx_simulation_interface()
    sim.attach_stage(sid)
    step, dt = 0, 1/120

    def tick():
        nonlocal step
        sim.simulate(dt, step * dt)
        sim.fetch_results()
        step += 1

    tick()
    view = tensors.create_simulation_view("numpy", sid)
    arms = [view.create_articulation_view("/Arm_" + side + "/root_joint") for side in ("left", "right")]
    print("ARMS", [a.count for a in arms], flush=True)
    assert [a.count for a in arms] == [1, 1]
    names = [list(a.shared_metatype.dof_names) for a in arms]
    index = names[0].index("shoulder_pan_joint")
    for _ in range(24):
        tick()
    q0 = arms[0].get_dof_positions().copy()
    runs = []
    init = now() - started
    for i in range(6):
        # Issue the same small relative change. Compare return after one or twenty paced steps.
        long_call = i in (0, 3, 4)
        q = arms[0].get_dof_positions().copy()
        target = arms[0].get_dof_position_targets().copy()
        target[0, index] = q[0, index] + (.03 if i % 2 == 0 else -.03)
        row = dict(command_id="cpu-"+str(i), mode="sync20" if long_call else "single",
                   received=now(), sim_start_s=step*dt, start_rad=float(q[0,index]),
                   target_rad=float(target[0,index]), samples=[])
        row["dispatch"] = now()
        arms[0].set_dof_position_targets(target, np.array([0], dtype=np.uint32))
        row["halt"] = now()
        row["stop_request_id"] = "halt-"+str(i)
        row["stop_scope"] = "no further targets, not an actuator brake"
        # Lock out new targets only. Keep integrating residual motion.
        for _ in range(20 if long_call else 1):
            tick()
            sleep(dt)
        row["returned"] = now()
        while now() - row["halt"] < 1.05:
            tick()
            v = np.concatenate([a.get_dof_velocities().ravel() for a in arms])
            row["samples"].append(dict(wall_s=now(), sim_s=step*dt, max_abs_rad_s=float(abs(v).max()),
                                       left_rad=float(arms[0].get_dof_positions()[0,index]), q_rad_s=v.tolist()))
            sleep(dt)
        row.update(queue_empty=None, gripper_m_s=None, confirmed=False)
        runs.append(row)
    (out / "stop.json").write_text(json.dumps(runs, allow_nan=False), encoding="utf8")
    (out / "profile.json").write_text(json.dumps(dict(source="simulation", mode="CPU zero gravity, no cloth",
        init_s=init, dt_s=dt, hashes=assets, joints=names, initial=q0.tolist(),
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())), encoding="utf8")
    sim.detach_stage()


try:
    probe()
    (out / "complete.json").write_text(json.dumps(dict(elapsed_before_close_s=now()-started)))
except Exception:
    import traceback
    traceback.print_exc()
    raise
finally:
    app.shutdown()


