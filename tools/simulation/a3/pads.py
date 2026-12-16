"""Isolated grasp model for P4. No online device or garment state writes."""

PICK = (-.471, .600, .022)
RETRY = (-.439, .597, .018)
SLEEVES = (((.181, 1.004, .159), (.194, .990, .052)),
           ((-.170, .987, .158), (-.196, .982, .054)))
AFTER_RETRY = ((.190, 1.010, .159), (.208, 1.014, .050))
HEM = (("hem", .188, .510, .021), ("lift_hem", .199, .600, .195),
       ("arc", .212, .809, .250), ("turn", .218, 1.099, .085))
MATERIAL = dict(particle_contact_offset=.006, fluid_rest_offset=.004, solid_rest_offset=.004,
                damping=8., friction=5., adhesion=0., particle_friction_scale=.6)
MODEL = "kinematic-pad/1"
STANDOFF = .12
RADIUS = .010
OVERLAP = .017


class Pads:
    """Two level pads following measured wrists, with local PhysX auto-attachment."""

    def __init__(self, world, arms, orientations, mesh):
        from pxr import UsdGeom, UsdPhysics, Gf
        import numpy as np
        from Env_Config.Utils_Project.Transforms import Rotation

        self.stage = world.stage
        self.mesh = mesh.GetPath()
        self.arms = arms
        self.pads = []
        self.offsets = []
        for i, arm in enumerate(arms):
            # Inverse of the lab's wrist translation at the commanded orientation.
            # Offset includes the tool standoff and the measured UR10e frame bias.
            sign = (-1)**i
            delta = Rotation(orientations[i], np.array([-.37, -.025, sign*.025]))
            self.offsets.append(delta + np.array([sign*.016, .018, .170]))
            pad = UsdGeom.Sphere.Define(self.stage, "/World/Tool%d" % i)
            pad.CreateRadiusAttr(RADIUS)
            pad.AddTranslateOp().Set(Gf.Vec3d(-1+2*i, 0., 1.))
            UsdPhysics.CollisionAPI.Apply(pad.GetPrim())
            UsdPhysics.RigidBodyAPI.Apply(pad.GetPrim()).CreateKinematicEnabledAttr(True)
            self.pads.append(pad.GetPrim().GetAttribute("xformOp:translate"))
            # The upstream dense interpolation hardcodes a 60 mm IK tolerance.
            solver = arm.ki_solver
            original = solver.compute_inverse_kinematics

            def solve(*args, _solve=original, **kwargs):
                kwargs["position_tolerance"] = .004
                return _solve(*args, **kwargs)

            solver.compute_inverse_kinematics = solve

    def park(self):
        """Reset kinematic poses only with the world stopped, before the next drop."""
        from pxr import Gf
        for side, pad in enumerate(self.pads):
            self.command(side, "open")
            pad.Set(Gf.Vec3d(-1+2*side, 0., 1.))

    def follow(self):
        from pxr import Gf
        for arm, offset, pad in zip(self.arms, self.offsets, self.pads):
            pos, _ = arm.end_effector.get_world_pose()
            pad.Set(Gf.Vec3d(*(pos-offset).tolist()))

    def command(self, side, state):
        from pxr import PhysxSchema
        path = self.mesh.AppendChild("grasp%d" % side)
        pad = self.pads[side]
        if state == "close":
            link = PhysxSchema.PhysxPhysicsAttachment.Define(self.stage, path)
            link.GetActor0Rel().SetTargets([self.mesh])
            link.GetActor1Rel().SetTargets([pad.GetPrim().GetPath()])
            api = PhysxSchema.PhysxAutoAttachmentAPI.Apply(link.GetPrim())
            api.CreateDeformableVertexOverlapOffsetAttr(OVERLAP)
        elif state == "open":
            if self.stage.GetPrimAtPath(path):
                self.stage.RemovePrim(path)
        else:
            raise ValueError("invalid pad command")
        present = bool(self.stage.GetPrimAtPath(path))
        if present != (state == "close"):
            raise RuntimeError("PAD_LINK_MISMATCH")
        # Presence of the prim alone says nothing about actual cloth capture.
        return dict(side=side, command=state, centre_m=list(pad.Get()), constraint=present)
