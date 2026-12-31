"""Isaac conveyor. Static layout along -Y, through-feed along -X, table at z=0.

The camera, ground plane, collision material and both robot mounts stay in
their original frames. No image-space overlays or edits to the cloth.
"""

PATH = "/World/Infeed"
SOURCE = "tools/simulation/a3/conveyor.py"


def build(stage, through=False, *, batch=False):
    """Render fixed references around the calibrated work surface."""
    from pxr import Gf, Sdf, UsdGeom, UsdShade

    UsdGeom.Xform.Define(stage, PATH)

    def material(name, rgb, metal=0., rough=.75):
        path = PATH + "/" + name
        mat = UsdShade.Material.Define(stage, path)
        shader = UsdShade.Shader.Define(stage, path + "/Surface")
        shader.CreateIdAttr("UsdPreviewSurface")
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*rgb))
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metal)
        mat.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
        return mat

    floor = material("Base", (.095, .12, .145))
    belt = material("Matte", (.112, .205, .235))
    dark = material("Gasket", (.024, .038, .05))
    steel = material("Aluminium", (.44, .5, .54), .38, .36)
    edge = material("Frame", (.15, .19, .235), .23, .5)
    line = material("Paint", (.82, .86, .78))
    guide = material("Guide", (.095, .63, .52))

    def part(shape, pos, coat):
        shape.AddTranslateOp().Set(Gf.Vec3d(*pos))
        UsdShade.MaterialBindingAPI.Apply(shape.GetPrim()).Bind(coat)

    def box(name, pos, size, coat, yaw=0.):
        shape = UsdGeom.Cube.Define(stage, PATH + "/" + name)
        shape.CreateSizeAttr(1.)
        part(shape, pos, coat)
        if yaw:
            shape.AddRotateZOp().Set(yaw)
        shape.AddScaleOp().Set(Gf.Vec3f(*size))

    def cylinder(name, pos, axis, radius, length, coat):
        shape = UsdGeom.Cylinder.Define(stage, PATH + "/" + name)
        shape.CreateAxisAttr(axis)
        shape.CreateRadiusAttr(radius)
        shape.CreateHeightAttr(length)
        part(shape, pos, coat)

    if through:
        # Screen left is +X. Both bases are behind the rear rail at Y=0.
        if batch:
            length = (BATCH_SIZE+1)*DISTANCE-2.27
            for side in (-1, 1):
                x = side*(2.27 + .5*length)
                tag = "Input" if side > 0 else "Output"
                box(tag+"Channel", (x,.8,-.026), (length,1.18,.054), dark)
                box(tag+"Belt", (x,.8,-.008), (length,1.04,.020), belt)
                for k,y in enumerate((.24,1.36)):
                    box(tag+"Rail"+str(k), (x,y,.022), (length,.076,.044), edge)
        box("Deck", (0, .6, -.0494), (6., 5., .10), floor)
        box("Channel", (0, .8, -.026), (4.64, 1.18, .054), dark)
        box("Belt", (0, .8, -.008), (4.54, 1.04, .020), belt)
        for i, sign in enumerate((-1, 1)):
            x, y = sign*.80, .8 + sign*.56
            cylinder("Foot%d" % i, (x, 0, .022), "Z", .164, .044, dark)
            cylinder("Post%d" % i, (x, 0, .25), "Z", .118, .456, edge)
            cylinder("Flange%d" % i, (x, 0, .479), "Z", .144, .042, steel)
            box("Rail%d" % i, (0, y, .022), (4.60, .076, .044), edge)
            box("Lip%d" % i, (0, y-sign*.025, .045), (4.6, .015, .009), steel)
            box("Groove%d" % i, (0, y+sign*.014, .045), (4.58, .008, .003), dark)
            for j in range(15):
                cylinder("Fastener%d_%d" % (i,j), ((j-7)*.30, y, .046), "Z", .009, .006, steel)
            for j, side in enumerate((-1, 1)):
                tag = "%d_%d" % (i, j)
                box("Index"+tag, (side*.62, y, .052), (.038, .08, .008), guide)
                box("Stop"+tag, (side*.62, .80+sign*.462, .003), (.015, .10, .001), line)
                box("Base"+tag, (side*.566, .80+sign*.505, .003), (.12, .014, .001), line)
                # Direction indicators on the fixed rail stay visible as the pallet passes.
                for n in range(3):
                    for k, tip in enumerate((-1, 1)):
                        box("Chevron%s_%d_%d" % (tag,n,k),
                            (side*1.19+.078*n, y+tip*.015, .054),
                            (.052, .014, .004), guide, tip*43.)
        # Each handoff bay has fixed rails and a pair of photo-eye housings.
        amber = material("Amber", (.94, .45, .08))
        for i, sign in enumerate((1, -1)):
            x = sign*1.61
            accent = amber if i == 0 else guide
            for j, y in enumerate((.18, 1.42)):
                name = "%d_%d" % (i,j)
                box("Foot"+name, (x,y,.019), (.15,.112,.038), dark)
                box("Column"+name, (x,y,.115), (.085,.080,.20), edge)
                box("Band"+name, (x,y,.198), (.089,.084,.025), accent)
                box("Cap"+name, (x,y,.226), (.096,.086,.032), steel)
                cylinder("Sensor"+name, (x,y+(.043 if j == 0 else -.043),.14), "Y", .026,.023,dark)
                for k in range(2):
                    box("Bay%s_%d" % (name,k), (sign*(1.42+k*.04), .24 if j == 0 else 1.36, .054),
                        (.02,.08,.004), accent)
        for j, x in enumerate((-1.86, 1.86)):
            for i in range(6):
                cylinder("Roller%d_%d" % (j,i), (x+(.07*i-.175), .8, -.022), "Y", .026, 1.03, steel)
        return

    # Thin non-colliding skins just above the old grid, well below the 10 mm
    # particle rest offset. The material contact surface is still z=0.
    box("Deck", (0, .6, -.0496), (5., 4., .10), floor)
    box("Channel", (0, .93, -.009), (1.51, 1.74, .020), dark)
    box("Belt", (0, .91, -.008), (1.34, 1.64, .020), belt)
    for j, y in enumerate((.11, 1.58)):
        cylinder("Drum%d" % j, (0, y, -.008), "X", .043, 1.35, steel)
    for i, sign in enumerate((-1, 1)):
        # Pedestal skins finish directly beneath the existing UR10e base links.
        mount = sign * .80
        cylinder("Foot%d" % i, (mount, 0, .022), "Z", .164, .044, dark)
        cylinder("Post%d" % i, (mount, 0, .25), "Z", .118, .456, edge)
        cylinder("Flange%d" % i, (mount, 0, .479), "Z", .144, .042, steel)
        x = sign * .713
        box("Rail%d" % i, (x, .85, .022), (.070, 1.56, .044), edge)
        box("Lip%d" % i, (x - sign*.021, .85, .048), (.022, 1.56, .012), steel)
        box("Groove%d" % i, (x + sign*.008, .85, .044), (.009, 1.54, .003), dark)
        for j, y in enumerate((.11, 1.58)):
            cylinder("End%d%d" % (i, j), (x, y, .003), "X", .065, .092, dark)
            cylinder("Hub%d%d" % (i, j), (x + sign*.061, y, .003), "X", .039, .035, steel)
        for j, y in enumerate((.20, .55, .93, 1.27, 1.47)):
            cylinder("Bolt%d%d" % (i, j), (x + sign*.009, y, .046), "Z", .011, .006, steel)
        # Fixed registration marks flank the parked garment.
        box("Stop%d" % i, (sign*.565, .388, .003), (.198, .018, .001), line)
        box("Corner%d" % i, (sign*.624, .452, .003), (.013, .138, .001), line)
        box("Gauge%d" % i, (sign*.616, 1.201, .003), (.088, .015, .001), line)
        box("Index%d" % i, (x, .388, .056), (.076, .041, .004), guide)
        for j, y in enumerate((1.325, 1.435)):
            for k, tilt in enumerate((-1, 1)):
                box("Arrow%d%d%d" % (i, j, k), (sign*.629 + tilt*.017, y, .003),
                    (.048, .016, .001), guide, tilt*43.)

# The horizontal carrier has two strokes separated by a passive docking interval.
# The fixed ground plane supports the cloth while the pallet is below the belt.
BATCH_SIZE = 10
DISTANCE = 1.20
TRAVEL = 240
VERTICAL = 48
SETTLE = 54
END = TRAVEL + VERTICAL + SETTLE
FAST_TRAVEL = 198
FAST_END = FAST_TRAVEL + VERTICAL + SETTLE
STRIDE = 6
PARK = -.024
LOAD = .009
HALF = .018


def _steady(tick, travel):
    """Cosine ramps for the first and last quarter with a constant-speed middle.

    A multi-layer bundle slips near top speed. Cover 1.2 m in the same
    four seconds, peaking at 0.4 m/s instead of 0.5625 m/s, without jumps
    in speed or acceleration at the joins.
    """
    from math import pi, sin
    u = max(0., min(1., tick/travel))
    t = min(u, 1.-u)
    distance = (t - sin(4*pi*t)/(4*pi)) / 1.5 if t < .25 else (t-.125)/.75
    return distance if u <= .5 else 1.-distance


def pose(tick, outgoing, *, fast=False, steady=False):
    travel = FAST_TRAVEL if fast else TRAVEL
    if type(tick) is not int or not 0 <= tick <= travel + VERTICAL + SETTLE:
        raise ValueError("CARRIER_TICK")

    def ramp(i, length):
        u = max(0., min(1., i/length))
        return u*u*u*(10. + u*(-15. + u*6.))

    if outgoing:
        x = -DISTANCE * (_steady if steady else ramp)(tick - VERTICAL, travel)
        z = PARK + (LOAD-PARK)*ramp(tick, VERTICAL)
    else:
        x = DISTANCE * (1. - ramp(tick, travel))
        z = LOAD + (PARK-LOAD)*ramp(tick - travel, VERTICAL)
    return x, .8, z-HALF


class DeckDrive:
    """Move a visible deck with its kinematic lift, even when the lift retracts."""

    def __init__(self, stage, name, lift):
        from pxr import Gf, UsdGeom, UsdShade

        self.lift = lift
        path = PATH+"/"+name+"Deck"
        self.deck = UsdGeom.Xform.Define(stage, path).AddTranslateOp()

        def panel(label, size, pos, color):
            cube = UsdGeom.Cube.Define(stage, path+"/"+label)
            cube.CreateSizeAttr(1.)
            cube.AddTranslateOp().Set(Gf.Vec3d(*pos))
            cube.AddScaleOp().Set(Gf.Vec3f(*size))
            UsdShade.MaterialBindingAPI.Apply(cube.GetPrim()).Bind(UsdShade.Material.Get(stage, PATH+"/"+color))

        # The top remains flush with the fixed work surface during folding.
        # Only the original kinematic lift participates in PhysX contacts.
        panel("Plate", (1.18, .972, .018), (0., 0., -.009), "Frame")
        for n, sign in enumerate((-1, 1)):
            panel(f"Edge{n}", (.012, .935, .001), (.575*sign, 0., .0005), "Aluminium")
            panel(f"Mark{n}", (.09, .012, .001), (.516*sign, -.463, .0005), "Guide")
        self.Set(lift.Get())

    def Get(self):
        return self.lift.Get()

    def GetAttr(self):
        return self.lift.GetAttr()

    def Set(self, pose_m):
        from pxr import Gf
        x, y, z = pose_m
        top = max(.005, z+HALF) if z >= PARK-HALF else z+HALF
        return self.lift.Set(pose_m) and self.deck.Set(Gf.Vec3d(x, y, top))


def dock_pose(tick):
    return pose(FAST_TRAVEL+tick, False, fast=True)


def queued_pose(tick):
    # The queued garment stays secured at loading height while its neighbour
    # lifts, travels one pitch and settles at the downstream sensor.
    x, y, _ = pose(tick, True, steady=True)
    return x+DISTANCE, y, LOAD-HALF


def carrier(stage, *, name="Carrier", deck=False):
    from pxr import Gf, UsdGeom, UsdPhysics, UsdShade
    tray = UsdGeom.Cube.Define(stage, PATH+"/"+name)
    tray.CreateSizeAttr(1.)
    op = tray.AddTranslateOp()
    op.Set(Gf.Vec3d(*pose(0, False)))
    tray.AddScaleOp().Set(Gf.Vec3f(1.18, .972, 2*HALF))
    prim = tray.GetPrim()
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(UsdShade.Material.Get(stage, PATH+"/Frame"))
    UsdPhysics.CollisionAPI.Apply(prim)
    UsdPhysics.RigidBodyAPI.Apply(prim).CreateKinematicEnabledAttr(True)
    if deck:
        tray.MakeInvisible()
        return DeckDrive(stage, name, op)
    return op


def validate_stroke(rows, outgoing, *, fast=False, steady=False, dock_only=False, queued=False):
    """Reject missing physics ticks, wrong-way travel and an empty moving pallet."""
    import numpy as np
    if dock_only or queued:
        if outgoing or (dock_only and queued):
            raise ValueError("CARRIER_MODE")
        end = VERTICAL + SETTLE if dock_only else END
        expected = dock_pose if dock_only else queued_pose
    else:
        end = FAST_END if fast else END

        def expected(tick):
            return pose(tick, outgoing, fast=fast, steady=steady)
    if len(rows) != end+1:
        raise ValueError("CARRIER_LENGTH")
    steps = np.asarray([r["step"] for r in rows])
    times = np.asarray([r["sim_s"] for r in rows])
    carrier_m = np.asarray([r["carrier_m"] for r in rows])
    cloth = np.asarray([r["landmarks_m"] for r in rows])
    if (steps.dtype.kind not in "iu" or not np.all(np.diff(steps) == 1)
            or not np.allclose(np.diff(times), 1/60, atol=1e-7, rtol=0)
            or not np.allclose(steps/60, times, atol=.0001, rtol=0)):
        raise ValueError("CARRIER_CLOCK")
    if carrier_m.shape != (end+1, 3) or not np.allclose(
            carrier_m, [expected(i) for i in range(end+1)], atol=1e-6, rtol=0):
        raise ValueError("CARRIER_PATH")
    if cloth.shape != (end+1, 8, 3) or not np.isfinite(cloth).all():
        raise ValueError("CARRIER_CLOTH")
    delta = cloth[:, :, :2] - cloth[0, :, :2]
    drift = np.linalg.norm(delta - (carrier_m[:, None, :2]-carrier_m[0, :2]), axis=2)
    if drift.max() > .035:
        raise ValueError("CARRIER_DRIFT")
    return dict(travel_m=float(-delta[-1, :, 0].mean()), max_slip_m=float(drift.max()),
                last_12_span_m=float(np.linalg.norm(cloth[-12:]-cloth[-1], axis=2).max()))


class Transfer:
    def __init__(self, op, *, fast=False, steady_outfeed=False, dock_only=False):
        self.fast = fast
        self.dock_only = dock_only
        self.steady_outfeed = steady_outfeed
        # A folded bundle shears more easily than a flat shirt. Keep the
        # fast approach, but carry the stack at the calibrated 4 s travel.
        self.end_tick = END
        self.op = op
        self.outgoing = None
        self.index = 0
        self._move(0, False)

    def _move(self, tick, outgoing):
        from pxr import Gf
        position = dock_pose(tick) if self.dock_only and not outgoing else pose(
            tick, outgoing, fast=self.fast and not outgoing, steady=self.steady_outfeed)
        if not self.op.Set(Gf.Vec3d(*position)):
            raise RuntimeError("CARRIER_WRITE")

    def _record(self, scene, tick, outgoing):
        from .landmarks import landmarks
        import numpy as np
        from PIL import Image
        xyz = scene.vertices()
        if xyz.shape != (9844, 3) or not np.isfinite(xyz).all():
            raise RuntimeError("CARRIER_CLOTH")
        row = dict(step=int(scene.world.current_time_step_index), sim_s=float(scene.world.current_time),
                   carrier_m=list(self.op.Get()), landmarks_m=landmarks(xyz))
        if tick % STRIDE == 0:
            rgb = scene.camera.get_rgb_graph()
            if rgb is None or rgb.shape != (480,640,3) or np.std(rgb) < 1.:
                raise RuntimeError("CARRIER_CAMERA")
            if outgoing:
                scene.video.capture(rgb, scene.permit.task, kind="outfeed")
                row["frame"] = scene.video.index
            else:
                row["frame"] = tick//STRIDE
                photo = scene.out/"media"/"infeed"/("%04d.jpg" % row["frame"])
                tmp = photo.with_suffix(".part")
                Image.fromarray(rgb).save(tmp, format="JPEG", quality=91)
                tmp.replace(photo)
        return row

    def _save(self, scene, rows, outgoing):
        import json
        name = "outfeed" if outgoing else "infeed"
        data = dict(trial=scene.profile["trial_id"], mesh=str(scene.pads.mesh), rows=rows)
        if outgoing:
            data.update(task=scene.permit.task, stop=scene.final_proof)
        path = scene.out/(name+".json")
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps(data, allow_nan=False), encoding="utf8")
        tmp.replace(path)
        stroke = validate_stroke(rows, outgoing, fast=self.fast and not outgoing, steady=self.steady_outfeed,
                                 dock_only=self.dock_only and not outgoing)
        if not outgoing:
            self.dock_span = stroke["last_12_span_m"]
        print(name, stroke, flush=True)

    def deliver(self, scene):
        (scene.out/"media"/"infeed").mkdir()
        for _ in range(6):
            scene.step(render=True)
        rows = [self._record(scene, 0, False)]
        end = VERTICAL + SETTLE if self.dock_only else FAST_END if self.fast else END
        for tick in range(1, end+1):
            self._move(tick, False)
            scene.step(render=tick % STRIDE == 0)
            rows.append(self._record(scene, tick, False))
        self._save(scene, rows, False)

    def advance(self, scene):
        # One step per gateway polling cycle, after the supervisor's PASS decision.
        import json
        if self.index >= self.end_tick:
            return
        p = scene.p
        if self.outgoing is None:
            grant = scene.out/"release.json"
            if not grant.is_file():
                return
            if json.loads(grant.read_bytes()) != dict(task=scene.permit.task, stop=scene.final_proof):
                raise RuntimeError("CARRIER_RELEASE")
            self.outgoing = []
        if (not p.locked or p.confirmed != scene.final_proof or p.active or p.queue or
                not scene.matches(scene.expected) or any(scene.attached(i) for i in (0, 1))):
            raise RuntimeError("CARRIER_INTERLOCK")
        if not self.outgoing:
            self.outgoing.append(self._record(scene, 0, True))
        self.index += 1
        self._move(self.index, True)
        scene.step(render=self.index % STRIDE == 0)
        self.outgoing.append(self._record(scene, self.index, True))
        if self.index == self.end_tick:
            try:
                self._save(scene, self.outgoing, True)
            except ValueError as exc:
                # The last stroke has ended. Preserve the trajectory and video
                # for inspection but never issue the downstream receipt.
                if str(exc) != "CARRIER_DRIFT":
                    raise
                print("CARRIER_DRIFT", flush=True)
                marker = scene.out/"delivery-failed"
            else:
                marker = scene.out/"released"
            tmp = marker.with_suffix(".part")
            tmp.write_text(scene.permit.task, encoding="ascii")
            tmp.replace(marker)
