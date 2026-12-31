"""Bounded table-frame IK paths for the two-pad TCLC_018 simulator only."""
from dataclasses import dataclass
from math import ceil

import numpy as np

from a3.adapter.ipc import require
from a3.adapter.rest import SIDES
from .pads import PICK, SLEEVES, STANDOFF

ORIENTATIONS = (np.array([.579, -.579, -.406, .406]), np.array([.406, -.406, -.579, .579]))
HZ = 60
SETTLE_TICKS = 3*HZ
SPEED = np.array([2.5]*6 + [6.]*24)
HOVER = (PICK[0], PICK[1], .210)
# Allow for sleeve recoil during release and the subsequent hem turn.
RELEASE = ((.196, 1.002, .052), (-.210, 1.010, .050))
# Support the middle of the hem and lower it onto the upper panel before
# opening. The outermost corners stay free during the turn.
HEM_ROUTE = (("hem", .154, .518, .021), ("lift_hem", .174, .600, .195),
             ("arc", .187, .809, .250), ("turn", .195, 1.073, .098),
             ("place", .179, 1.029, .061))


@dataclass(frozen=True)
class Leg:
    stage: str
    name: str
    targets: dict
    hold: bool = False
    hand: str = ""
    dwell: int = 8

    @property
    def sides(self):
        return (0, 1) if self.stage == "FINISH" else (int(self.stage == "RIGHT"),)


def mirror(point):
    return (-point[0], *point[1:])


def sequence(regrasp_dx=None, *, docked_cuff=None):
    for i, stage in enumerate(("LEFT", "RIGHT")):
        transfer, lower = SLEEVES[i][0], RELEASE[i]
        if i == 0 and docked_cuff is not None and regrasp_dx is None:
            # A farther-out cuff leaves more material beyond the fixed pinch.
            # Allow for its recoil without changing the inspection target.
            offset = min(.025, max(0., (-.475 - docked_cuff[0])*3.))
            lower = (lower[0]+offset, lower[1]+.006, lower[2])
        if i == 0 and regrasp_dx is not None:
            # Compensate for an inboard pinch using the measured two pad
            # positions. Constrain the adjustment to the local grasp region.
            require(np.isfinite(regrasp_dx), "RETRY_OFFSET")
            lower = (.211 + min(.014, max(0., regrasp_dx)), 1.005, .050)
        yield Leg(stage, "approach", {i: mirror(PICK) if i else PICK})
        yield Leg(stage, "grasp", {}, hand="close")
        yield Leg(stage, "lift", {i: mirror(HOVER) if i else HOVER}, dwell=40 if i == 0 else 22)
        yield Leg(stage, "transfer", {i: transfer}, hold=True)
        yield Leg(stage, "lower", {i: lower}, hold=True)
        yield Leg(stage, "release", {}, hold=True, hand="open", dwell=12)
        yield Leg(stage, "clear", {i: (.60 if i else -.60, .80, .50)})
    for name, x, y, z in HEM_ROUTE:
        yield Leg("FINISH", name, {0: (-x, y, z), 1: (x, y, z)}, hold=name in ("arc", "turn", "place"))
        if name == "hem":
            yield Leg("FINISH", "grasp", {}, hand="close")
    yield Leg("FINISH", "release", {}, hold=True, hand="open", dwell=24)
    # Clear both wrists and hold the targets fixed while unsupported corners
    # settle. This interval is interruptible, before the first goal check.
    yield Leg("FINISH", "clear", {0: (-.42, .94, .45-STANDOFF), 1: (.42, .94, .45-STANDOFF)},
              dwell=SETTLE_TICKS)


def check_path(start, rows, limits):
    require(rows.ndim == 3 and rows.shape[1:] == (2, 30) and 0 < len(rows) <= HZ, "PATH_LENGTH")
    require(np.isfinite(rows).all() and np.all(rows >= limits[:, :, 0]-1e-5)
            and np.all(rows <= limits[:, :, 1]+1e-5), "JOINT_BOUNDS")
    change = np.diff(np.concatenate((start[None], rows)), axis=0)
    require(np.all(np.abs(change)*HZ <= SPEED), "JOINT_RATE")


def faster_path(start, rows):
    """Retime the same IK polyline for the simulated cell, capped by each joint."""
    path = np.concatenate((start[None], rows))
    # Spend at least the time needed for the limiting axis for each interval.
    minimum = np.max(np.abs(np.diff(path, axis=0)) / SPEED, axis=(1, 2))*HZ*1.01
    clock = np.r_[0., np.cumsum(np.maximum(minimum, 1/1.45))]
    count = ceil(clock[-1])
    if count >= len(rows):
        return rows
    samples = np.linspace(0., clock[-1], count+1)[1:]
    upper = np.searchsorted(clock, samples)
    lower = upper-1
    alpha = ((samples-clock[lower]) / (clock[upper]-clock[lower]))[:, None, None]
    result = (path[lower] + alpha*(path[upper]-path[lower])).astype(rows.dtype)
    result[-1] = rows[-1]
    return result


class Motion:
    """Make proposals from the last read-back targets. No SDK writes in planning."""

    def __init__(self, arms, phys, templates):
        self.arms = arms
        self.limits = np.stack([phys[s].get_dof_limits().reshape(30, 2) for s in SIDES])
        self.postures = {k: np.stack([v[s] for s in SIDES]) for k, v in templates.items()}
        for posture in self.postures.values():
            posture[:, 6:] = np.clip(posture[:, 6:], self.limits[:, 6:, 0]+.001, self.limits[:, 6:, 1]-.001)
        require(all(list(a.arm_dof_indices) == list(range(6)) for a in arms), "ARM_LAYOUT")

    def _move(self, start, targets, spacing=.010):
        from Env_Config.Utils_Project.Transforms import Rotation, get_pose_relat
        from isaacsim.core.utils.rotations import quat_to_rot_matrix, rot_matrix_to_quat

        paths = {}
        n = 1
        for i, point in targets.items():
            a = self.arms[i]
            base, orientation = a.get_world_pose()
            offset = Rotation(ORIENTATIONS[i], np.array([-.37, -.025, (-1)**i*.025]))
            dest = np.array(point) + [0., 0., STANDOFF] + offset
            origin = a.end_effector.get_world_pose()[0]
            n = max(n, ceil(np.linalg.norm(dest-origin) / spacing))
            paths[i] = (origin, dest-origin, base, quat_to_rot_matrix(orientation),
                        quat_to_rot_matrix(ORIENTATIONS[i]), a.ki_solver.get_kinematics_solver())
        require(n <= 150, "WORKSPACE")
        q = start.copy()
        rows = []
        for k in range(1, n+1):
            goal = q.copy()
            for i, (origin, delta, base, rotation, desired, solver) in paths.items():
                pos, rot = get_pose_relat(origin + delta*k/n, desired, base, rotation)
                angles, ok = solver.compute_inverse_kinematics(
                    "ee_link", pos, rot_matrix_to_quat(rot), q[i, :6].copy(), .004, None)
                require(ok and np.isfinite(angles).all(), "UNREACHABLE_%d_%d" % (i, k))
                goal[i, :6] = angles
            ticks = max(1, ceil(float(np.max(np.abs(goal-q) / SPEED))*HZ*1.01))
            require(ticks <= 20, "IK_DISCONTINUITY")
            rows.extend(np.linspace(q, goal, ticks+1, dtype=q.dtype)[1:])
            q = goal
        return np.stack(rows)

    def _fingers(self, start, sides, hand, ticks=18):
        end = start.copy()
        for i in sides:
            end[i, 6:] = self.postures[hand][i, 6:]
        return np.linspace(start, end, ticks+1, dtype=start.dtype)[1:]

    def plan(self, start, leg, *, fast=False):
        rows = (self._fingers(start, leg.sides, leg.hand) if leg.hand
                else self._move(start, leg.targets))
        # Keep the calibrated cloth-bearing path and its observation points.
        # Only free-space approaches and retractions can use the faster timing.
        if fast and leg.name in ("approach", "hem", "clear"):
            rows = faster_path(start, rows)
        return np.concatenate((rows, np.repeat(rows[-1:], leg.dwell, axis=0)))

    def retry(self, start, patch):
        # A single authorised path. Open on descent, recapture the local patch,
        # and lift before the core requests independent hold observations.
        n = 18
        # The tool only travels 0.2 m vertically. Intermediate Cartesian IK
        # solves near the folded elbow can jump between redundant solutions.
        # Use a direct joint-space descent to the verified endpoint instead.
        require(np.isfinite(patch).all() and np.linalg.norm(patch[:2]-PICK[:2]) <= .075
                and 0. <= patch[2] <= .055, "RETRY_OUTSIDE_PATCH")
        goal = self._move(start, {0: (patch[0]+.004, patch[1], .018)})[-1]
        down = np.linspace(start, goal, n+1, dtype=start.dtype)[1:]
        down[:, 0, 6:] = self._fingers(start, (0,), "open", n)[:, 0, 6:]
        close = self._fingers(down[-1], (0,), "close", 16)
        up = down[::-1].copy()
        up[:, 0, 6:] = close[-1, 0, 6:]
        top = start.copy()
        top[0, 6:] = close[-1, 0, 6:]
        rows = np.concatenate((down, np.repeat(down[-1:], 2, axis=0), close, up,
                               np.repeat(top[None], 5, axis=0)))
        check_path(start, rows, self.limits)
        return rows, n+10
