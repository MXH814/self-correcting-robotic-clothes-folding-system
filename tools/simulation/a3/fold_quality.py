"""Orthographic whole-garment evidence in table coordinates, never used to move cloth."""
from hashlib import sha256
import json
from math import isclose
from time import perf_counter

from a3.core.assembly import WHOLE, task_scope
from .fold_rubric import SAMPLE_COUNT, STAGES, STRIDE, assess, compare_reference
from .landmarks import landmarks, reference
from .live_media import FoldMeasurements

# 2 mm cells. Same fixed field of view for the template and every observation.
ORIGIN = (-.8, .25)
SIZE = (800, 600)
CELL = .002


def sane(x):
    import numpy as np
    return (x.shape == (9844, 3) and np.isfinite(x).all()
            and bool(np.all(x.min(axis=0) >= [-.79, .26, -.01])
                     and np.all(x.max(axis=0) <= [.79, 1.44, .65])))


class Contour:
    """Freeze the intended fold from the pre-motion mesh, independent of the endpoint."""

    def __init__(self, flat, faces):
        import numpy as np
        if (not sane(flat) or faces.ndim != 2 or faces.shape[1] != 3 or not len(faces)
                or not np.issubdtype(faces.dtype, np.integer) or faces.min() < 0 or faces.max() >= len(flat)):
            raise ValueError("MESH_REQUIRED")
        self.faces = faces
        self.ref = reference(flat)
        self.width = (self.ref["shoulder_m"] + self.ref["hem_m"]) / 2
        initial = np.array(self.ref["initial_m"])
        self.center = float(initial[:4, 0].mean())
        self.crease = float((initial[:2, 1].mean()+initial[5, 1])/2)
        if not (.30 <= self.width <= .40 and abs(self.center) <= .03 and .74 <= self.crease <= .81):
            raise ValueError("TABLE_CALIBRATION")
        # Fold sleeves inside the torso (including the side seam allowance),
        # then reflect the lower half around the transverse crease.
        target = flat[:, :2].copy()
        target[:, 0] = np.clip(target[:, 0], self.center-.60*self.width, self.center+.60*self.width)
        target[:, 1] = self.crease + np.abs(target[:, 1]-self.crease)
        self.mask = self.project(target)
        self.centroid = self.centre(self.mask)

    def project(self, xy):
        """Union of projected triangles at cell centres, using 1/16-cell integers.

        General-purpose drawing libraries disagree on edge pixels across
        versions. A fixed winding-independent test gives the verifier identical
        masks in the workstation and the external Python environment.
        """
        import numpy as np
        tri = np.rint((xy-ORIGIN)*(16/CELL)).astype(np.int32)[self.faces]
        lo, hi = (tri.min(axis=1)+7)//16, (tri.max(axis=1)-8)//16
        width, height = (hi-lo+1).T
        sizes = width*height
        count = int(sizes.sum())
        if count <= 0 or count > 3000000:
            raise ValueError("INVALID_TRIANGLE_COVERAGE")
        idx = np.repeat(np.arange(len(tri), dtype=np.int32), sizes)
        local = np.arange(count, dtype=np.int32)-(np.cumsum(sizes, dtype=np.int32)-sizes)[idx]
        y, x = np.divmod(local, width[idx])
        x += lo[idx, 0]
        y += lo[idx, 1]
        px, py = x*16+8, y*16+8
        a, b, c = tri.transpose(1, 2, 0)

        def side(u, v):
            dx, dy = v-u
            return dx[idx]*(py-u[1, idx]) - dy[idx]*(px-u[0, idx])

        ab, bc, ca = side(a, b), side(b, c), side(c, a)
        inside = (((ab >= 0) & (bc >= 0) & (ca >= 0)) | ((ab <= 0) & (bc <= 0) & (ca <= 0)))
        inside &= (ab+bc+ca) != 0
        mask = np.zeros(SIZE[::-1], dtype=bool)
        mask[y[inside], x[inside]] = True
        return mask

    @staticmethod
    def centre(mask):
        import numpy as np
        if not mask.any():
            raise ValueError("EMPTY_MASK")
        return np.array([v.mean() for v in mask.nonzero()]) * CELL

    def compare(self, x):
        import numpy as np
        if not sane(x):
            raise ValueError("GARMENT_OUTSIDE_TABLE")
        mask = self.project(x[:, :2])
        return dict(iou=float((mask & self.mask).sum() / (mask | self.mask).sum()),
                    centroid_error_w0=float(np.linalg.norm(self.centre(mask)-self.centroid)/self.width))


def endpoint(task, proof, rest_sim_s, completed, ref, times, meshes):
    import numpy as np
    samples = [dict(sim_s=t, positions_m=landmarks(x)) for t, x in zip(times, meshes)]
    heights = [np.percentile(x[:, 2], [5, 95]) for x in meshes]
    # These descriptors supplement the frozen eight-point rubric. Do not use
    # them to promote an incomplete or failing review.
    thickness = max(float(b-a)*1000 for a, b in heights)
    alignment = max(abs(s["positions_m"][2][1]-s["positions_m"][3][1])*1000 for s in samples)
    return dict(task_id=task, stop_request_id=proof, rest_sim_s=rest_sim_s,
                **ref, completed_stages=list(completed), samples=samples,
                physical_anomaly=not all(sane(x) for x in meshes),
                thickness_mm=thickness, hem_skew_mm=alignment)


def bind_evaluation(raw, record, frozen, *, profile_intact=True):
    """Review the terminal task only, matched to its final confirmed stop."""
    view = record["view"]
    data = json.loads(raw)
    stops = [e for e in record["events"] if e["event"] == "REST_CONFIRMED"]
    completed = [e["details"]["stage"] for e in record["events"] if e["event"] == "SEGMENT_FINISHED"
                 and e["details"].get("stage_complete") is True]
    proof = stops[-1]["details"]["evidence"] if stops else {}
    if (not stops or view["source"] != "simulation" or view["state"] != "COMPLETED"
            or view["stop"] != "CONFIRMED" or view.get("pending_stop")
            or view["task_id"] != data["task_id"] or task_scope(view) != WHOLE.scope
            or completed != ["LEFT", "RIGHT", "FINISH"] or stops[-1]["state"] != "COMPLETED"
            or proof.get("task_id") != data["task_id"] or proof.get("device_sim_s") != data["rest_sim_s"]
            or not data["stop_request_id"]
            or proof.get("stop_request_id") != data["stop_request_id"]):
        raise ValueError("QUALITY_IDENTITY")
    try:
        compare_reference(frozen, data)
        if not profile_intact:
            raise ValueError("PROFILE_CHANGED")
        result = assess(data)
    except (TypeError, OverflowError):
        result = dict(quality="NOT_ASSESSED", reason="REFERENCE_INVALID")
    except ValueError as exc:
        result = dict(quality="NOT_ASSESSED", reason=str(exc))
    return dict(quality=result["quality"], reason=result.get("reason", "SIMULATION_L01_L08"),
                evidence_ref=sha256(raw).hexdigest()), result


def measurements(data, result, events):
    """Show the same uninterrupted release window the core used to finish."""
    final = [e["details"] for e in events if e["event"] == "OBSERVATION"][-11:]
    if (len(final) != 11 or len({e["observation_id"] for e in final}) != 11
            or not all(e["stage"] == "FINISH" and e["phase"] == "RELEASE"
                       and e["visible_goal"] and e["released"] and e["clear"]
                       and not e["expected_hold"] and .85 <= e["iou"] <= 1.
                       and 0 <= e["centroid_error_w0"] <= .05 for e in final)
            or not all(isclose(b["sim_time_s"]-a["sim_time_s"], .1, abs_tol=1e-6)
                       for a, b in zip(final, final[1:]))
            or final[-1]["sim_time_s"] > data["rest_sim_s"]):
        raise ValueError("MISSING_RELEASE_WINDOW")
    return dict(worst=result["worst"], reasons=result["reasons"],
                thickness_mm=data["thickness_mm"], hem_skew_mm=data["hem_skew_mm"],
                iou=min(e["iou"] for e in final),
                centroid_error_w0=max(e["centroid_error_w0"] for e in final))


def frozen_reference(out, profile_digest):
    try:
        raw = (out/"profile.json").read_bytes()
        ref = json.loads(raw)["reference"]
    except (KeyError, ValueError, OSError, TypeError):
        return None, False
    return ref, profile_digest is None or sha256(raw).hexdigest() == profile_digest


def details(data, result, annotation, record):
    return FoldMeasurements(data["task_id"], data["stop_request_id"], annotation["evidence_ref"],
                            result["quality"], measurements(data, result, record["events"]))


def restore_measurements(out, record):
    """Explicitly restore verified details to a new media reader, never write to the journal."""
    try:
        raw = (out/"quality-input.json").read_bytes()
        annotation, result = bind_evaluation(raw, record, frozen_reference(out, None)[0])
        if result["quality"] in ("PASS", "FAIL"):
            item = details(json.loads(raw), result, annotation, record)
            if item.matches(record):
                return item
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        pass
    return None


def collection_status(engine, principal, out, media):
    # Only the active supervisor reads this marker. Loading a page cannot start a timer.
    if getattr(media, "collecting", None) is not None:
        return
    marker = out/"sampling.json"
    if not marker.is_file():
        return
    try:
        row = json.loads(marker.read_bytes())
        view = engine.snapshot(principal)["view"]
        task = view["task_id"]
        if (task and task == row["task_id"] and view["state"] == "COMPLETED"
                and view["stop"] == "CONFIRMED" and not view["pending_stop"]
                and view["result"]["quality_reason"] == "NO_REVIEW"):
            events = engine.record(principal, task)["events"]
            last = next(e for e in reversed(events) if e["event"] == "REST_CONFIRMED")
            proof = last["details"]["evidence"]
            if (proof["task_id"] == task and proof["stop_request_id"] == row["stop_request_id"]
                    and proof["device_sim_s"] == row["rest_sim_s"] and 0 <= perf_counter()-row["wall_s"] < 10):
                media.collecting = (task, row["wall_s"]+10)
    except (ValueError, KeyError, TypeError, OSError, StopIteration):
        return


def publish(engine, out, media, profile_digest=None):
    principal = dict(role="HOUSEHOLD", user_id="local-home", session_id="supervisor")
    path = out/"quality-input.json"
    if not path.is_file():
        collection_status(engine, principal, out, media)
        return False
    view = engine.snapshot(principal)["view"]
    if view["state"] != "COMPLETED" or view["stop"] != "CONFIRMED" or view.get("pending_stop"):
        return False
    media.collecting = media.metrics = None
    task = view["task_id"]
    try:
        raw = path.read_bytes()
        record = engine.record(principal, task)
        frozen, intact = frozen_reference(out, profile_digest)
        annotation, result = bind_evaluation(raw, record, frozen, profile_intact=intact)
        item = None
        if result["quality"] in ("PASS", "FAIL"):
            item = details(json.loads(raw), result, annotation, record)
            (out/"quality.json").write_text(json.dumps(result, allow_nan=False), encoding="utf8")
        else:
            print("QUALITY_UNAVAILABLE", result["reason"], flush=True)
    except (KeyError, TypeError, ValueError, OSError, OverflowError) as exc:
        # A missing identity must never annotate another task.
        print("QUALITY_UNAVAILABLE", str(exc) if isinstance(exc, ValueError) else type(exc).__name__, flush=True)
        return True
    engine.append_evaluation(dict(role="MAINTAINER", user_id="simulation-rubric",
                                  session_id="local-review"), task, **annotation)
    media.metrics = item
    return True
