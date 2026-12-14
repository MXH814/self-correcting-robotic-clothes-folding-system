"""Describe the unfrozen first-sleeve batch separately from P4 and T17 scoring."""
import argparse
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

from .detectors import identity, number
from .guards import text_id
from .replay import read, require
from .study import pilot_draft


def validate(row):
    require(isinstance(row, dict) and text_id(row.get("trial_id")), "missing trial ID")
    require(row.get("source") == "simulation" and row.get("scope") == "first_sleeve_diagnostic"
            and row.get("quality") == "NOT_ASSESSED" and row.get("eligible") is False, "wrong scope")
    require(type(row.get("seed")) is int, "invalid seed")
    require(row.get("outcome") in ("HELP", "SEGMENT_ONLY", "RECHECK_REQUIRES_REVIEW", "ABORT"),
            "unrecognized local endpoint")
    first, total, extra = (row.get(k) for k in ("dispatch_count_at_check", "dispatch_count", "after_check"))
    require(all(type(v) is int and v >= 0 for v in (first, total, extra))
            and extra == total - first, "dispatch counts disagree")
    require(row["outcome"] != "HELP" or extra == 0, "dispatch after help")
    ready, end = row.get("ready"), row.get("end")
    require(isinstance(ready, dict) and isinstance(end, dict), "missing clocks")
    for name, before, after in (
        ("wall_duration_s", row.get("start_wall_s"), end.get("wall_s")),
        ("reset_settle_s", row.get("start_wall_s"), ready.get("wall_s")),
        ("sim_duration_s", ready.get("sim_s"), end.get("sim_s")),
    ):
        require(all(number(x) and x >= 0 for x in (before, after, row.get(name)))
                and math.isclose(after - before, row[name], rel_tol=0, abs_tol=1e-6), "invalid " + name)
    require(ready["wall_s"] <= end["wall_s"], "end before ready")
    windows = row.get("windows")
    require(isinstance(windows, list) and all(isinstance(w, dict) for w in windows), "invalid windows")
    for phase in ("hold", "verify"):
        matches = [w for w in windows if w.get("phase") == phase]
        expected = phase == "hold" or row["outcome"] == "RECHECK_REQUIRES_REVIEW"
        require(len(matches) == int(expected), "inconsistent " + phase)
        if expected:
            require(all(text_id(matches[0].get(k)) for k in ("reference", "observable")),
                    "missing evidence channel")


def describe(rows):
    def count(phase, channel):
        return dict(Counter(w[channel] for r in rows for w in r["windows"] if w["phase"] == phase))

    return {
        "n": len(rows), "trials": [r["trial_id"] for r in rows],
        "outcomes": dict(Counter(r["outcome"] for r in rows)),
        "after_check": [r["after_check"] for r in rows],
        "medians_s": {k: round(median(r[k] for r in rows), 7)
                      for k in ("wall_duration_s", "sim_duration_s", "reset_settle_s")},
        "hold_reference": count("hold", "reference"), "hold_observable": count("hold", "observable"),
        "verify_reference": count("verify", "reference"), "verify_observable": count("verify", "observable"),
    }


def audit(batch):
    """Check membership and measured order. A shared seed does not establish a shared start."""
    plan = pilot_draft()
    expected = [(b["block_id"], b["seed"], b["condition"], m)
                for b in plan["blocks"] for m in b["order"]]
    require(isinstance(batch, list) and len(batch) == len(expected) + 3, "expected A/B/C and 12 local runs")
    for row in batch:
        validate(row)
    require(len({r["trial_id"] for r in batch}) == len(batch), "duplicate trial ID")
    ordered = sorted(batch, key=lambda r: r["start_wall_s"])
    for i, row in enumerate(ordered[1:]):
        previous = ordered[i]
        require(previous["end"]["wall_s"] <= row["start_wall_s"]
                and previous["start_wall_s"] < row["start_wall_s"], "overlapping trials")
    actual = [(r.get("block_id"), r["seed"], r.get("condition"), r.get("method")) for r in ordered]
    require(actual[:3] == [("A", 17, "normal", "fixed"), ("B", 17, "left_release", "fixed"),
                           ("C", 17, "missing", "fixed")], "unexpected diagnostics")
    require(actual[3:] == expected, "block, seed, condition or order mismatch")
    cells = {}
    for condition in ("normal", "left_release"):
        cells[condition] = {m: describe([r for r in ordered[3:]
                                         if r["condition"] == condition and r["method"] == m])
                            for m in ("none", "fixed")}
    release = cells["left_release"]
    diff = release["fixed"]["medians_s"]["wall_duration_s"] - release["none"]["medians_s"]["wall_duration_s"]
    return {
        "schema": "first-sleeve-audit/1", "source": "simulation", "scope": "first_sleeve_diagnostic",
        "input_json_sha256": identity(batch), "draft_json_sha256": identity(plan), "frozen": False,
        "excluded_diagnostics": [r["trial_id"] for r in ordered[:3]], "order_matches_draft": True,
        "cells": cells, "release_wall_median_gap_s": round(diff, 7),
        "endpoints": "Local stopping points may differ. Wall duration includes reset and settling.",
        "evaluation_eligible": False, "verified_pairs": 0, "quality": "NOT_ASSESSED",
        "whole_task_success": None, "final_help_rate": None, "user_wait_s": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", type=Path, help="Compare the complete audit with the published summary")
    args = parser.parse_args()
    result = audit(read(args.batch))
    if args.check:
        require(result == read(args.check), "audit differs from reference")
    payload = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    if args.out:
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with args.out.open("x", encoding="utf-8") as output:
            output.write(payload + "\n")
    elif not args.check:
        print(payload)
    if args.check:
        print("Verified", result["input_json_sha256"])


if __name__ == "__main__":
    main()
