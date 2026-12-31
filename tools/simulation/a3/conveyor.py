"""Optional Isaac set dressing. SI metres, table at z=0, feed along -Y.

The camera, ground plane, collision material and both robot mounts stay in
their original frames. No image-space overlays or edits to the cloth.
"""

PATH = "/World/Infeed"
SOURCE = "tools/simulation/a3/conveyor.py"


def build(stage):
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
