"""Check the redacted package offline with Python 3.10+. No Isaac or network is used."""
import csv
import json
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def verify_manifest(root):
    for row in (root / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines():
        expected, name = row.split("  ", 1)
        path = (root / name).resolve()
        check(path.is_relative_to(root) and path.is_file(), name)
        h = hashlib.sha256()
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                h.update(block)
        check(h.hexdigest() == expected, "digest " + name)


def csv_rows(name):
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def verify(rows):
    expected = {"original": ["A"], "first": list("ACB"), "repeat": list("ACB"),
                "joint": list("ACB"), "gap": ["A"],
                "stress": ["interrupt", "timeout", "disconnect", "pause", "deadline"]}
    check({r["batch"] for r in rows} == set(expected), "batches")
    for batch, names in expected.items():
        check([r["case"] for r in rows if r["batch"] == batch] == names, batch)
    for field in ("task", "trial"):
        check(len({r[field] for r in rows}) == len(rows), field)
    check(len({r["revision"] for r in rows if r["batch"] != "original"}) == 1, "version")
    index = csv_rows("index.csv")
    check(len(index) == len(rows), "index length")
    for i, row in zip(index, rows):
        case, batch = row["case"], row["batch"]
        check(all(i[k] == row[k] for k in ("task", "trial", "video_sha256", "case", "revision",
                                           "quality", "state", "stop", "batch")), "index")
        check(row["read_only"] and row["download_match"] and row["replay_events"] > 0, "replay")
        check(row["motion_commands"] == len(row["moves"]), "motion count")
        check(row["operator_input"] == ("observed" if batch == "joint" else "automated"), "driver")
        check(row["station"] == ("original" if batch == "original" else "static"), "station")
        if batch in ("first", "repeat", "gap"):
            check(row["reopened"], "reopened")
        rest = row["stops"][-1]
        if case == "timeout":
            check(row["stop"] == "UNCONFIRMED" and rest["confirmed_ms"] is None
                  and row["reason"] == "REST_TIMEOUT" and row["state"] == "FAILED", case)
        else:
            check(row["stop"] == "CONFIRMED" and rest["confirmed_ms"] >= 0
                  and rest["samples"] > 0, "rest " + case)
        if case in ("A", "B", "pause"):
            m = row["metrics"]
            check(row["quality"] == "PASS" and row["state"] == "COMPLETED" and
                  not row["help_requested"] and row["quality_samples"] == 25 and
                  m["iou"] >= .85 and m["centroid_error_w0"] <= .05 and not m["reasons"],
                  "quality " + case)
        else:
            check(row["quality"] == "NOT_ASSESSED" and not row["metrics"], "unexpected grade")
        if case == "C":
            check(row["motion_commands"] == 0 and row["missing_sensor"] and row["frames"] == 1
                  and row["state"] == "TERMINATED", case)
        if case == "A":
            check(row["retries"] == 0, case)
        if case == "B":
            checks = row["checks"]
            check(row["retries"] == 1 and row["recovery"] == "HELD" and len(checks) == 3
                  and checks[0]["sim_s"] < checks[1]["sim_s"] < checks[2]["sim_s"]
                  and all(c["local"] and c["held"] for c in checks), case)
        if case == "interrupt":
            check(row["recovery"] == "UNCONFIRMED" and row["state"] == "TERMINATED", case)
        if case == "disconnect":
            check(row["state"] == "FAILED" and row["reason"] == "ADAPTER_DISCONNECTED", case)
        events = [e["event"] for e in row["key_events"]]
        if case == "pause":
            lost = events.index("UI_SESSION_LOST")
            rebound = events.index("UI_REBOUND", lost)
            resumed = events.index("VALIDATION_ACCEPTED", rebound)
            check("ORDER_SENT" not in events[lost:resumed] and "ORDER_SENT" in events[resumed:], case)
            check(row["operator_commands"] == ["START", "PAUSE", "RESUME"], case)
        if case == "deadline":
            check(row["help_requested"] and row["state"] == "TERMINATED"
                  and events.count("DECISION_TIMEOUT") == 3, case)
        if batch == "gap":
            gap = row["gap"]
            check(0 < gap["frozen_frame"] < gap["resumed_frame"] <= row["frames"]
                  and 0 < gap["unique_frames"] <= gap["withheld"], "gap")
    pairs = csv_rows("landmarks.csv")
    check(len(pairs) == 16 and {(x["case"], x["landmark"]) for x in pairs} ==
          {(c, f"L{n:02}") for c in "AB" for n in range(1, 9)}, "pairs")
    for point in pairs:
        delta = abs(float(point["first_max"]) - float(point["repeat_max"]))
        check(delta <= .01 and abs(delta - float(point["delta"])) < 1e-12, point)


if __name__ == "__main__":
    verify_manifest(ROOT)
    if ROOT.name == "核验" and (ROOT.parent / "工位实测.html").is_file():
        verify_manifest(ROOT.parent)
    records = json.loads((ROOT / "evidence.json").read_text(encoding="utf8"))["records"]
    verify(records)
    print(f"OK: {len(records)} separate trials and 16 landmark comparisons")
