"""Recompute the shared landmark scores. Does not start Isaac or issue orders."""
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import runpy

BASE = Path(__file__).resolve().parent
CALCULATOR = BASE.parents[1] / "hu" / "review.py"
RELEASES = (
    (BASE, "fac5ef27be6d79b2fb4c974796fc2146eee5aae0", {"abc", "repeat2", "repeat3", "stress"}),
    (BASE / "94b2a6c", "94b2a6c2746377b34a23b2a0b62a503cedf8cad9", {"abc", "stress"}),
    (BASE / "b6ec7f5", "b6ec7f535e1a756b5c4182f9305a9be06dbc5c81", {"abc", "stress", "repeat2"}),
)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def inspect_stops(row):
    timeout = row["case"] == "timeout"
    check(row["rest"] and row["stop"] == ("UNCONFIRMED" if timeout else "CONFIRMED"),
          "wrong final stop")
    for i, stop in enumerate(row["rest"]):
        if timeout and i == len(row["rest"])-1:
            check(row["reason"] == "REST_TIMEOUT" and "confirmed_ms" not in stop and
                  "samples" not in stop and row["commands"] == 0, "acknowledgement counted as rest")
            continue
        check(6 <= stop["samples"] <= 512 and stop["span_ms"] >= 100 and 0 < stop["max_gap_ms"] <= 20
              and 0 <= stop["ack_ms"] <= stop["confirmed_ms"] <= 1000, "incomplete stop window")


def inspect(folder, row, name, quality):
    file = folder / (name + "-" + row["case"] + ".json")
    check(file.name == row["landmarks"] and file.parent == folder, "wrong file")
    raw = file.read_bytes()
    check(sha256(raw).hexdigest() == row["landmarks_sha256"], "different landmark data")
    data = json.loads(raw)
    check(data["task_id"] == row["task"] and data["stop_request_id"] == row["rest"][-1]["request"]
          and row["state"] == "COMPLETED" and row["stop"] == "CONFIRMED"
          and row["reason"] == "DR03_AND_REST", "wrong task or stop")
    check(data["required_stages"] == data["completed_stages"] == ["left", "right", "hem"]
          and len(data["samples"]) == 25 and all(isclose(s["sim_s"]-data["rest_sim_s"],
          (1+5*i)/60, abs_tol=1e-6) for i, s in enumerate(data["samples"])), "incomplete endpoint")
    values = quality(data)
    m = row["metrics"]
    check(values["quality"] == row["quality"] and values["reasons"] == m["reasons"] and
          data["hem_skew_mm"] == m["hem_skew_mm"] and data["thickness_mm"] == m["thickness_mm"] and
          all(isclose(v, m["worst"][k], abs_tol=1e-10) for k, v in values["worst"].items()),
          "quality mismatch")
    times, iou, offset = zip(*row["release_samples"])
    check(len(times) == 11 and times[-1] < data["rest_sim_s"]
          and all(isclose(b-a, .1, abs_tol=1e-6) for a, b in zip(times, times[1:]))
          and .85 <= min(iou) == m["iou"] and max(iou) <= 1
          and 0 <= min(offset) and max(offset) == m["centroid_error_w0"] <= .05,
          "release window summary")


def verify_release(folder, revision, expected, seen):
    report = json.loads((folder/"results.json").read_bytes())
    check(report["revision"] == report["delivery"]["revision"] == revision and
          set(report["batches"]) == expected, "wrong release or missing batch")
    check(sha256(CALCULATOR.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == report["review_sha256"],
          "different calculator")
    quality = runpy.run_path(str(CALCULATOR))["quality"]
    for name, batch in report["batches"].items():
        check(batch["batch"] == ("fold-stress" if name == "stress" else "fold-check"), "wrong batch type")
        cases = (["interrupt", "timeout", "disconnect", "pause", "deadline"] if name == "stress"
                 else ["A", "C", "B"])
        check([r["case"] for r in batch["records"]] == cases, "missing case")
        for row in batch["records"]:
            inspect_stops(row)
            for identifier in [row["task"], row["trial"], *row["request_ids"],
                               *(s["request"] for s in row["rest"])]:
                check(identifier and identifier not in seen, "missing or reused identifier")
                seen.add(identifier)
            check(row["autonomous_success"] is not True and
                  row["recovery_commands"] == int(row["case"] in ("B", "interrupt")), "task scope")
            commands, steps = row["commands"], row["steps"]
            check(type(commands) is int and type(steps) is int
                  and 0 <= row["recovery_commands"] <= commands <= steps <= commands * 60,
                  "invalid action or step counts")
            if row["state"] == "COMPLETED":
                check(commands > row["recovery_commands"], "completion without normal motion")
            if row["case"] == "B":
                low, high = row["cuff_z_m"]
                check(row["local_recovery"] == "HELD" and len(row["pinches_m"]) == 2
                      and row["raised_z_m"] >= .12 and low < .12 <= high, "missing recovery")
            if row["case"] == "C":
                check(row["commands"] == row["steps"] == 0 and row["camera_frames"] == 1
                      and row["assistance"] and row["state"] == "TERMINATED"
                      and row["stop"] == "CONFIRMED", "input failure did not stop")
            if row["case"] in ("A", "B", "pause"):
                inspect(folder, row, name, quality)
            else:
                check(row["quality"] == "NOT_ASSESSED" and row["metrics"] is None
                      and "landmarks" not in row, "missing evidence graded")
            print(revision[:7], name, row["case"], row["task"][:8], row["state"], row["stop"], row["quality"])


def main():
    seen = set()
    for folder, revision, expected in RELEASES:
        verify_release(folder, revision, expected, seen)
    files = sorted((f.relative_to(BASE).as_posix(), f) for f in BASE.rglob("*.json"))
    sums = [sha256(path.read_bytes()).hexdigest() + "  " + name for name, path in files]
    check(sums == (BASE/"SHA256SUMS.txt").read_text(encoding="utf8").splitlines(), "different evidence files")
    print("SHA-256 OK", len(sums), "files")


if __name__ == "__main__":
    main()
