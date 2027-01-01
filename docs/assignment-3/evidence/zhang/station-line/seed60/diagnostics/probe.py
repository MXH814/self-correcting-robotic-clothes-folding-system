"""Headless component tests only. Run with Isaac Python from DexGarmentLab."""
import csv
import json
from pathlib import Path
import sys

repo, first, extra, output = map(Path, sys.argv[1:5])
short = Path(sys.argv[5]) if len(sys.argv) == 6 else None
sys.argv = sys.argv[:1]
sys.path.insert(0, str(repo.resolve()))
from isaacsim import SimulationApp

app = SimulationApp(dict(headless=True, width=320, height=240, multi_gpu=False,
    anti_aliasing=0, extra_args=["--/app/vulkan=false",
    "--/plugins/carb.tasking.plugin/threadCount=4",
    "--/plugins/omni.tbb.globalcontrol/maxThreadCount=4",
    "--/persistent/physics/numThreads=4"]))

import numpy as np
from pxr import Gf, Usd, UsdGeom, Vt
from Env_StandAlone.BaseEnv import BaseEnv
from Env_Config.Room.Real_Ground import Real_Ground
from Env_Config.Garment.Particle_Garment import Particle_Garment
from tools.simulation.a3 import conveyor
from tools.simulation.a3.pads import MATERIAL
from tools.simulation.a3.batch_line import vertices, Pallet, placement
from tools.simulation.a3.landmarks import landmarks

with (repo/"docs/assignment-3/evidence/zhang/station-line/seed60/items.csv").open(
        encoding="utf-8-sig") as f:
    records = list(csv.DictReader(f))


def source(n):
    if n == "short":
        return next(p.parent for p in short.glob("*/line/profile.json")
                    if json.loads(p.read_bytes())["piece"] == 1)
    return (first if n <= 30 else extra)/records[n-1]["相对录像路径"].split("/media/")[0]


def mark():
    return np.array(landmarks(vertices(cloth))) * 1000


def sample(**data):
    print("PROBE", data, flush=True)
    with output.open("a", encoding="utf8") as f:
        print(json.dumps(data, allow_nan=False), file=f)


def reset(pos, plate):
    w.stop()
    mesh.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(points))
    mesh.GetVelocitiesAttr().Set(Vt.Vec3fArray.FromNumpy(np.zeros_like(points)))
    tray.Set(Gf.Vec3d(*plate))
    env.reset()
    cloth.set_pose(pos=pos, ori=np.zeros(3))


def wake(rep):
    slot = Pallet(2, cloth, tray)
    pos = np.array([slot.start_x, .8, .2])
    pos[:2] += placement(6, 3)[1]
    reset(pos, [slot.start_x, .8, conveyor.LOAD-conveyor.HALF])
    for _ in range(180):
        w.step(render=False)
    slot.secure()
    for x in (2.4, 1.2, 0.):
        slot.move(x)
        w.step(render=False)
    ref = mark()
    slot.enabled.Set(True)
    for t in range(1, 306):
        w.step(render=False)
        if t in (1, 24, 30, 85, 165, 245, 305):
            d = mark()-ref
            sample(n=53, rep=rep, t=t, max_axis=abs(d).max(), hem_x=d[3, 0])


def restore(target):
    reset(np.array([0., .8, .2]), conveyor.pose(0, True, steady=True))
    for _ in range(180):
        w.step(render=False)
    mat = np.asarray(UsdGeom.Xformable(mesh.GetPrim()).ComputeLocalToWorldTransform(
        Usd.TimeCode.Default()))
    local = (target-mat[3, :3]) @ np.linalg.inv(mat[:3, :3])
    mesh.GetPointsAttr().Set(Vt.Vec3fArray.FromNumpy(local.astype(np.float32)))
    mesh.GetVelocitiesAttr().Set(Vt.Vec3fArray.FromNumpy(np.zeros_like(points)))
    if np.max(abs(vertices(cloth)-target)) > 1e-5:
        raise RuntimeError("position restore")


def outfeed(rep, mode):
    target = np.load(source(52)/"endpoint.npy", allow_pickle=False)[-1]
    restore(target)
    ref = mark()
    history = []
    for t in range(1, 343):
        x, y, z = conveyor.pose(t, True, steady=True)
        if mode == "lift":
            x = 0.
        if mode == "still":
            x, y, z = conveyor.pose(0, True, steady=True)
        tray.Set(Gf.Vec3d(x, y, z))
        w.step(render=False)
        d = mark()[:, :2]-ref[:, :2]-[1000*x, 0.]
        history.append(np.linalg.norm(d, axis=1))
    h = np.array(history)
    sample(n=52, rep=rep, mode=mode, first=h[0].max(), peak=h.max(),
           hem=h[:, 3].max(), collar=h[:, 4].max(), end=h[-1].max())


def relax(n, rep):
    f = source(n)
    trace = json.loads((f/"device.json").read_text(encoding="utf8"))["trace"]
    release = next(r for r in trace if r.get("pad", {}).get("command") == "open")
    obs = next(r for r in trace if r.get("observation") and r["leg"] == "release"
               and abs(r["sim_s"]-release["sim_s"]) < 1e-5)
    restore(np.load(f/(obs["observation"]+".npy"), allow_pickle=False))
    goal = np.asarray(json.loads((f/"quality-input.json").read_text(
        encoding="utf8"))["targets_m"][6])*1000
    ticks = (0, 1, 31, 133, 568) if short else (0, 1, 30, 120, 240, 420)
    for t in range(ticks[-1]+1):
        if t:
            w.step(render=False)
        if t in ticks:
            e = mark()[6]-goal
            sample(n=n, rep=rep, t=t, xyz=e.tolist(), norm=float(np.linalg.norm(e)))


try:
    if output.exists():
        raise FileExistsError(output)
    env = BaseEnv()
    env.physics.set_gpu_max_rigid_contact_count(262144)
    env.physics.set_gpu_max_rigid_patch_count(262144)
    Real_Ground(env.scene)
    w = env.world
    conveyor.build(w.stage, through=True, batch=True)
    tray = conveyor.carrier(w.stage, name="Carrier01", deck=True)
    asset = Path("Assets/Garment/Tops/Collar_Lsleeve_FrontClose/TCLC_018/TCLC_018_obj.usd")
    cloth = Particle_Garment(w, pos=np.array([0., .8, .2]), ori=np.zeros(3),
        usd_path=str(asset.resolve()), contact_offset=.012, rest_offset=.010,
        solver_position_iteration_count=16, **MATERIAL)
    mesh = UsdGeom.Mesh(cloth.garment_mesh.prim)
    env.reset()
    points = np.asarray(mesh.GetPointsAttr().Get()).copy()
    for rep in range(1, 4):
        if short:
            for n in ("short", 1, 31):
                relax(n, rep)
            continue
        wake(rep)
        for mode in ("motion", "lift", "still"):
            outfeed(rep, mode)
        for n in (1, 31, 11, 41):
            relax(n, rep)
    print("PROBE COMPLETE", flush=True)
finally:
    app.close()
