"""Ten real TCLC_018 meshes on one indexed line in a single Isaac world.

Upstream and downstream pallets secure their loads. Only their transforms
move while the particle solver sleeps. No mesh is cloned, replaced, flattened
or given a new pose during changeover. The current load alone is free cloth.
"""
from hashlib import sha256
import json
import os
from pathlib import Path

from . import conveyor
from .pads import MATERIAL

SOURCE = "tools/simulation/a3/batch_line.py"


def slot_x(index, active, incoming_x):
    """A fixed pitch keeps the two neighbours alongside the folding pallet."""
    return incoming_x + conveyor.DISTANCE * (index-active)


def vertices(garment):
    import numpy as np
    from pxr import Usd, UsdGeom

    mesh = garment.garment_mesh
    matrix = np.asarray(UsdGeom.Xformable(mesh.prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()))
    points = np.asarray(mesh._get_points_pose())
    xyz = points @ matrix[:3, :3] + matrix[3, :3]
    if xyz.shape != (9844, 3) or not np.isfinite(xyz).all():
        raise RuntimeError("BATCH_GARMENT")
    return xyz


# Frozen before the first run. Each seed selects a single independent XY offset.
SEEDS = (
    1082203879, 1554827536, 470354874, 1434343211, 1816866828,
    1145791834, 12412447, 1645930306, 1886243944, 1847484884,
    233544095, 783096541, 1472648061, 1679148163, 1281732829,
    798721729, 1102156562, 962208375, 1260324458, 1320253231,
    223290049, 1804890833, 657081232, 1820331325, 842051067,
    1170401578, 1401935113, 1465147456, 653728105, 222450457,
    2030911751, 2120607100, 301343494, 1491128138, 498415185,
    2074154296, 470370898, 1519905802, 1993061295, 1278863482,
    142478776, 8326903, 451534122, 733166769, 2128041342,
    1503078205, 90741024, 1714673240, 348427883, 920929402,
    1020538896, 2096692746, 1485322593, 1618708091, 1476677809,
    2057506229, 267003780, 2049898546, 1848038607, 1825650644,
)
PLAN_SHA256 = "72de56786c80fb487d9238f13e4919003c35f0be32ccfa4482d25e3cb8f3a463"
ORIGINAL_PLAN_SHA256 = "d4cef485915d11b67401df5cb6e323360bd526df67ae30edf68f838be8ecd8cb"


def plan_digest(group):
    # Groups 1-3 were loaded before the additional conditions were frozen.
    return ORIGINAL_PLAN_SHA256 if group <= 3 else PLAN_SHA256


def placement(group, piece):
    import numpy as np
    if not (1 <= group <= 6 and 1 <= piece <= 10):
        raise ValueError("experiment index")
    seed = SEEDS[(group-1)*10+piece-1]
    return seed, np.random.default_rng(seed).uniform(-.003, .003, 2).tolist()


class Pallet:
    def __init__(self, index, garment, tray):
        self.index, self.garment, self.tray = index, garment, tray
        self.start_x = (index+1)*conveyor.DISTANCE
        self.root = garment.garment.prim.GetAttribute("xformOp:translate")
        self.enabled = garment.particle_system.prim.GetAttribute("particleSystemEnabled")
        self.mesh = garment.garment_mesh.prim.GetPath()
        self.anchor = self.approach = None
        self.removed = False
        self.placement = {}

    def describe(self):
        return dict(piece=self.index+1, mesh=str(self.mesh),
                    particle_system=self.garment.particle_system_path,
                    carrier=str(self.tray.GetAttr().GetPrim().GetPath()), start_x_m=self.start_x,
                    fabric="pumpkin", **self.placement)

    def secure(self):
        self.anchor = self.root.Get()
        self.anchor_x = self.tray.Get()[0]
        if not self.enabled.Set(False):
            raise RuntimeError("BATCH_HOLD")

    def move(self, x):
        from pxr import Gf
        if self.removed:
            return
        p = self.anchor
        offset = type(p)(p[0]+x-self.anchor_x, p[1], p[2])
        if not self.root.Set(offset) or not self.tray.Set(Gf.Vec3d(x, .8, conveyor.LOAD-conveyor.HALF)):
            raise RuntimeError("QUEUE_MOTION")


class Batch:
    def __init__(self, world, first, origin):
        from Env_Config.Garment.Particle_Garment import Particle_Garment
        import numpy as np
        from pxr import Gf

        self.world, self.origin = world, origin
        self.slots = []
        self.completed = 0
        self.previous = None
        self.templates = None
        for i in range(conveyor.BATCH_SIZE):
            x = (i+1)*conveyor.DISTANCE
            if i == 0:
                cloth = first
            else:
                cloth = Particle_Garment(world, pos=origin + [x, 0., 0.], ori=np.zeros(3),
                            usd_path=first.usd_path, contact_offset=.012, rest_offset=.010,
                            solver_position_iteration_count=16,
                            visual_material_usd=first.visual_material_usd, **MATERIAL)
            tray = conveyor.carrier(world.stage, name=f"Carrier{i+1:02d}", deck=True)
            tray.Set(Gf.Vec3d(x, .8, conveyor.LOAD-conveyor.HALF))
            self.slots.append(Pallet(i, cloth, tray))

    def load(self, out, zeros):
        # Called ONCE before the first request. Let gravity drape all ten
        # loads on their own colliders before the upstream retainers close.
        import numpy as np
        for slot in self.slots:
            pos = self.origin + [slot.start_x, 0., 0.]
            group = os.environ.get("A3_RANDOM_GROUP")
            if group:
                seed, offset = placement(int(group), slot.index+1)
                pos[:2] += offset
            slot.garment.set_pose(pos=pos, ori=zeros)
            if group:
                actual = np.asarray(slot.garment.garment_mesh.get_world_pose()[0], dtype=float)
                if not np.allclose(pos, actual, rtol=0, atol=3e-6):
                    raise RuntimeError("INITIAL_POSE_MISMATCH")
                slot.placement = dict(placement_group=int(group), placement_seed=seed,
                                      placement_xy_m=offset, plan_sha256=plan_digest(int(group)),
                                      initial_world_m=actual.tolist())
        for _ in range(180):
            self.world.step(render=False)
        for slot in self.slots:
            xyz = vertices(slot.garment)
            if (np.max(np.abs(xyz[:, 0]-slot.start_x)) >= .59
                    or np.max(np.abs(xyz[:, 1]-.8)) >= .486
                    or xyz[:, 2].min() < 0 or xyz[:, 2].max() > .09):
                raise RuntimeError("GARMENT_OFF_TRAY")
            slot.flat = xyz
            if slot.placement:
                slot.placement["loaded_centroid_m"] = xyz.mean(axis=0).tolist()
            if slot.index:
                slot.secure()
        self.world.step(render=False)
        self.loaded = int(self.world.current_time_step_index)
        manifest = dict(pid=os.getpid(), loaded_step=self.loaded,
                        items=[x.describe() for x in self.slots])
        raw = json.dumps(manifest, allow_nan=False).encode()
        (out/"batch.json").write_bytes(raw)
        self.digest = sha256(raw).hexdigest()
        print("BATCH_LOADED", len(self.slots), self.loaded, self.digest, flush=True)

    def take(self, number, pads):
        import numpy as np
        if number != self.completed+1 or not 1 <= number <= len(self.slots):
            raise RuntimeError("BATCH_ORDER")
        slot = self.slots[number-1]
        step = int(self.world.current_time_step_index)
        expected = self.loaded if self.previous is None else self.previous+1
        if step != expected:
            raise RuntimeError("BATCH_CLOCK_DISCONTINUITY")
        arrival_x = 0. if slot.approach else conveyor.DISTANCE
        if abs(slot.tray.Get()[0]-arrival_x) > 1e-5:
            raise RuntimeError("MISSING_PALLET")
        if slot.index:
            offset = [slot.start_x-arrival_x, 0., 0.]
            drift = vertices(slot.garment)-slot.flat + offset
            if np.max(np.abs(drift)) > .0001 or slot.enabled.Get():
                raise RuntimeError("QUEUE_DRIFT")
            if not slot.enabled.Set(True):
                raise RuntimeError("BATCH_RELEASE")
            # Wake the cloth while the entire train is stopped.
            for i in range(24):
                self.world.step(render=False)
                if i in (0, 2, 5, 11, 23):
                    current = vertices(slot.garment)
                    error = np.max(np.abs(current-slot.flat+offset))
                    print("UNCLAMP", number, i+1, float(error), flush=True)
                    if error > .06:
                        raise RuntimeError("BATCH_RELEASE_DRIFT")
        pads.mesh = slot.mesh
        return BatchTransfer(self, slot, step)

    def move_queue(self, current, x):
        for slot in self.slots:
            if slot is not current:
                slot.move(slot_x(slot.index, current.index, x))

    def finish(self, scene):
        # Do not clear a failed item implicitly. The operator must request
        # removal before any successor may be admitted.
        p = scene.p
        if not p.locked or not p.confirmed or p.active or p.queue:
            raise RuntimeError("BATCH_NOT_STOPPED")
        self.previous = int(self.world.current_time_step_index)
        self.completed += 1
        return scene

    def secure_previous(self, previous, remove):
        from pxr import Gf, UsdGeom
        slot = previous.transfer.slot
        receipt = previous.out/"released"
        delivered = receipt.exists() and receipt.read_text(encoding="ascii") == previous.permit.task
        if delivered:
            if remove or previous.transfer.index != conveyor.END or any(previous.attached(i) for i in (0, 1)):
                raise RuntimeError("INCOMPLETE_DELIVERY")
            slot.secure()
        elif remove:
            for i in (0, 1):
                previous.pads.command(i, "open")
            slot.secure()
            slot.removed = True
            UsdGeom.Imageable(slot.garment.garment.prim).MakeInvisible()
            UsdGeom.Imageable(slot.tray.GetAttr().GetPrim()).MakeInvisible()
            if not slot.tray.Set(Gf.Vec3d(0., .8, -.3)):
                raise RuntimeError("CARRIER_REMOVAL")
            # Explicit removal authorizes open-handed repositioning above an
            # empty cell. Restore stiffness on the measured rest targets first.
            previous.restore_drive()
            (previous.out/"removed").write_text(previous.permit.task, encoding="ascii")
        else:
            raise RuntimeError("NO_DOWNSTREAM_RECEIPT")

    def close(self):
        # PhysX expects every buffer to be registered on scene teardown.
        for slot in self.slots:
            slot.enabled.Set(True)
        self.world.step(render=False)


class BatchTransfer(conveyor.Transfer):
    def __init__(self, batch, slot, start):
        self.batch, self.slot, self.start = batch, slot, start
        self.following = batch.slots[slot.index+1] if slot.index+1 < len(batch.slots) else None
        self.next_rows = []
        super().__init__(slot.tray, fast=True, steady_outfeed=True, dock_only=slot.approach is not None)

    def _move(self, tick, outgoing):
        super()._move(tick, outgoing)
        # The first approach (or replacing an item removed in place) indexes
        # the train. Thereafter outfeed alone advances it by one pitch.
        if outgoing or not self.dock_only:
            self.batch.move_queue(self.slot, self.op.Get()[0])

    def _record(self, scene, tick, outgoing):
        from .landmarks import landmarks
        row = super()._record(scene, tick, outgoing)
        if outgoing and self.following:
            slot = self.following
            if slot.enabled.Get():
                raise RuntimeError("UNSECURED_SUCCESSOR")
            incoming = dict(step=row["step"], sim_s=row["sim_s"], carrier_m=list(slot.tray.Get()),
                            landmarks_m=landmarks(vertices(slot.garment)))
            if "frame" in row:
                incoming["frame"] = row["frame"]
            self.next_rows.append(incoming)
        return row

    def _save(self, scene, rows, outgoing):
        if outgoing and self.following:
            # Keep the same camera exposures and physics ticks for both loads.
            # The successor remains pinned until the separate admission check.
            conveyor.validate_stroke(self.next_rows, False, queued=True)
            self.following.approach = (scene.out, dict(
                prior_task=scene.permit.task, prior_trial=scene.profile["trial_id"],
                piece=self.following.index+1, mesh=str(self.following.mesh), rows=self.next_rows))
        super()._save(scene, rows, outgoing)

    def deliver(self, scene):
        if self.dock_only:
            from shutil import copyfile
            prior, approach = self.slot.approach
            shared = scene.out/"media"/"handoff"
            shared.mkdir()
            for i, row in enumerate(approach["rows"][::conveyor.STRIDE]):
                source = prior/"media"/approach["prior_task"]/f'{row["frame"]:08d}-outfeed.jpg'
                copyfile(source, shared/f"{i:04d}.jpg")
            (scene.out/"handoff.json").write_text(json.dumps(
                dict(approach, trial=scene.profile["trial_id"]), allow_nan=False), encoding="utf8")
        super().deliver(scene)

    def metadata(self):
        return dict(**self.slot.describe(), batch_sha256=self.batch.digest, steady_outfeed=self.steady_outfeed,
                    batch_size=len(self.batch.slots), loaded_step=self.batch.loaded, coupled=True,
                    dock_only=self.dock_only, first_step=self.start, previous_step=self.batch.previous)


def run(env, robot, first, camera, origin, zeros, out, pads, home, drives):
    """Initialize physics once, then exchange only per-item control leases."""
    import numpy as np
    import studio_bridge
    from isaacsim.core.utils.types import ArticulationAction
    from .rest_scene import measure
    from .whole_scene import Whole

    world = env.world
    batch = Batch(world, first, origin)
    pads.park()
    env.reset()
    for arm, (positions, targets), gains in zip((robot.dexleft, robot.dexright), home, drives):
        arm.set_solver_position_iteration_count(5)
        arm.set_solver_velocity_iteration_count(1)
        arm.set_joint_positions(positions)
        arm.set_joint_velocities(np.zeros_like(positions))
        arm.apply_action(ArticulationAction(joint_positions=targets))
        arm._articulation_view.set_gains(*gains, save_to_usd=False)
    previous = None
    try:
        batch.load(out, zeros)
        for number, (_, directory, remove) in enumerate(studio_bridge.episodes(out, world), 1):
            directory.mkdir()
            if previous:
                batch.secure_previous(previous, remove)
                # Finish retiring the previous particle buffer before activating
                # another one. The stationary robots retain the brake targets.
                world.step(render=False)
            transfer = batch.take(number, pads)
            print("INDEX", number, transfer.slot.mesh, transfer.start, flush=True)

            def sample_mesh():
                return vertices(transfer.slot.garment)

            def start(*args):
                nonlocal previous
                scene = Whole(*args, camera, sample_mesh, world, robot, directory,
                              pads=pads, transfer=transfer)
                scene.profile.update(station="line", **transfer.metadata())
                for path in (SOURCE, conveyor.SOURCE):
                    scene.profile["source_sha256"][path] = sha256(
                        Path(__file__).with_name(Path(path).name).read_bytes()).hexdigest()
                if previous:
                    # Brake mode persists until a newly authorized motion.
                    scene.drives = drives
                batch.templates = scene.templates
                scene.prepare(False, indexed=bool(previous and not remove))
                scene.sensor_available = True
                studio_bridge.serve(scene, ())
                previous = batch.finish(scene)

            measure(env, robot, directory, live=start, before_step=pads.follow,
                    cached_templates=batch.templates if not remove else None)
    finally:
        batch.close()
