"""P4 descriptive tables for the two published pilots, with optional human reviews.

The raw traces for each model are separately checked by a3.core.workstation.
This view keeps candidate screens, reviewer decisions and measured stops distinct.
"""

import argparse
import csv
import hashlib
import io
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from .detectors import identity
from .guards import text_id
from .replay import read, require
from .study import index_by_trial, join, summarize
from .workstation import BATCHES, MA, pilot_inputs, publish

COLUMNS = [
    "trial_id",
    "run_sha256",
    "operator",
    "block_id",
    "reviewer",
    "quality",
    "evidence_sha256",
    "notes",
]


def read_reviews(path, rows, checks):
    """Accept the original 02 / 06 review.csv layout. Never infer a human grade."""
    trials = index_by_trial(rows)
    ratings = []
    data = path.read_bytes()
    with io.StringIO(data.decode("utf-8-sig"), newline="") as source:
        reader = csv.DictReader(source)
        require(reader.fieldnames == COLUMNS, "WRONG_REVIEW_HEADER")
        for fields in reader:
            require(None not in fields and None not in fields.values(), "BAD_CSV_ROW")
            tid = fields["trial_id"]
            require(tid in trials, "WRONG_BATCH_OR_TRIAL")
            run = trials[tid]
            require(
                all(fields[k] == run[k] for k in ("operator", "block_id", "run_sha256"))
                and fields["evidence_sha256"] == checks[tid]["input_sha256"],
                "EVIDENCE_BINDING",
            )
            reviewer = fields["reviewer"]
            key = "".join(reviewer.casefold().split())
            require(
                text_id(reviewer)
                and key
                not in {
                    "zhangmingbo",
                    "mingbozhang",
                    "张茗博",
                    "ai",
                    "codex",
                    "chatgpt",
                    "codex-ai-diagnostic",
                },
                "INDEPENDENT_REVIEWER_REQUIRED",
            )
            require(
                fields["quality"] in ("PASS", "FAIL", "NOT_ASSESSED") and fields["notes"].strip(),
                "GRADE_AND_REASON_REQUIRED",
            )
            # Keep free text in the private source file, never in the shared output.
            ratings.append(
                {k: fields[k] for k in ("trial_id", "run_sha256", "reviewer", "quality", "evidence_sha256")}
            )
    require(index_by_trial(ratings).keys() == trials.keys(), "INCOMPLETE_REVIEW_SHEET")
    return ratings, hashlib.sha256(data).hexdigest()


def compare_ai(batch, raw, screens):
    """Cross-check the separately published diagnostics without ingesting them as grades."""
    path = MA.parent / "hu" / "handoff-1216" / (batch + "-ai-reviews.json")
    diagnostic = index_by_trial(read(path))
    require(raw.keys() == diagnostic.keys(), "AI_TRIAL_SET")
    for tid, row in diagnostic.items():
        screen = screens[tid]
        require(
            row["independent_human_review"] is False
            and row["reviewer"] == "Codex-AI-diagnostic"
            and row["run_sha256"] == raw[tid]["run_sha256"]
            and row["block_id"] == raw[tid]["block_id"]
            and row["evidence_sha256"] == screen["input_sha256"]
            and row["quality"] == screen["precheck"]["quality"]
            and row["reasons"] == screen["precheck"]["reasons"],
            "AI_DIAGNOSTIC_MISMATCH",
        )
    return len(diagnostic)


def middle(rows, key):
    return round(median(r[key] for r in rows), 6)


def count(rows, key):
    return dict(sorted(Counter(r[key] for r in rows).items()))


def cell(rows, summary, checks):
    screens = [checks[r["trial_id"]]["precheck"] for r in rows]
    timing = ("wall_s", "active_sim_s", "reset_wall_s")
    return {
        **{
            k: summary[k]
            for k in (
                "condition",
                "method",
                "planned",
                "executed",
                "eligible",
                "excluded",
                "help",
                "manual",
                "completed",
                "unreviewed",
            )
        },
        "retained_reasons": count(rows, "reason"),
        "attempts": sum(r["attempts"] for r in rows),
        "local_recovery": count(rows, "local_recovery"),
        "medians_s": {k: middle(rows, k) for k in timing},
        "same_run_stops": sum(r["stop_confirmed"] for r in rows),
        "independent_quality": count(rows, "quality"),
        "screen": count(screens, "quality"),
        "screen_failures": dict(sorted(Counter(k for s in screens for k in s["reasons"]).items())),
        "billed_usd": summary["total_cost_usd"],
    }


def contrasts(rows, checks):
    """Pair only within the same model, block and condition. Preserve the sign."""
    pairs = defaultdict(dict)
    for row in rows:
        pairs[row["block_id"]][row["method"]] = row
    require(len(pairs) == 3 and all(set(p) == {"none", "fixed"} for p in pairs.values()), "PAIRS_INCOMPLETE")
    differences = []
    for key, pair in sorted(pairs.items()):
        fixed, off = pair["fixed"], pair["none"]
        differences.append(
            {
                "block": key,
                "seed": fixed["seed"],
                "help": int(fixed["help"]) - int(off["help"]),
                "completed": int(fixed["outcome"] == "COMPLETED") - int(off["outcome"] == "COMPLETED"),
                "wall_s": round(fixed["wall_s"] - off["wall_s"], 6),
                "active_sim_s": round(fixed["active_sim_s"] - off["active_sim_s"], 6),
                "screen_pass": int(checks[fixed["trial_id"]]["precheck"]["quality"] == "PASS")
                - int(checks[off["trial_id"]]["precheck"]["quality"] == "PASS"),
            }
        )
    return {
        "n": len(pairs),
        "help_rate_delta": sum(x["help"] for x in differences) / len(pairs),
        "median_paired_wall_delta_s": middle(differences, "wall_s"),
        "per_block": differences,
    }


def batch_report(model, receipt, sheet=None):
    _, batch, folder = BATCHES[model]
    inputs = pilot_inputs(folder)
    plan, runs, screen, checks = (inputs[key] for key in ("plan", "runs", "precheck", "checks"))
    anchor = receipt["pilots"][batch]
    require(identity(inputs) == anchor["published_sha256"], "REVERIFY_RAW_BUNDLE")
    require(
        plan["study"] == "pilot"
        and anchor["mode"] == screen["model"]
        and anchor["raw_plan_file"] == screen["plan_sha256"]
        and screen["scope"] == "candidate_landmarks_only"
        and len(runs) == anchor["runs"] == screen["total"] == 12,
        "PILOT_BOUNDARY",
    )
    screens = index_by_trial(screen["rows"])
    raw = index_by_trial(runs)
    require(
        raw.keys() == screens.keys() == index_by_trial(checks["rows"]).keys()
        and anchor["precheck_pass"]
        == screen["passed"]
        == sum(s["precheck"]["quality"] == "PASS" for s in screens.values()),
        "SCREEN_BINDING",
    )
    for tid, run in raw.items():
        require(
            run["plan_sha256"] == anchor["plan"]
            and run["mode"] == "isolated_diagnostic"
            and run["stop_confirmed"] is False
            and run["quality"] == "NOT_ASSESSED"
            and not run.get("exclude_reason")
            and all(screens[tid][k] == run[k] for k in ("block_id", "method", "condition", "reason")),
            "UNEXPECTED_TRIAL_SCOPE",
        )
    ratings, review_digest = read_reviews(sheet, runs, screens) if sheet else ([], None)
    rows = join(plan, runs, ratings)
    summary = summarize("pilot", plan, runs, ratings)
    require(all(r["valid"] and not r["success"] for r in rows), "NO_SAME_RUN_STOP")
    cells = [
        cell([r for r in rows if (r["condition"], r["method"]) == (s["condition"], s["method"])], s, screens)
        for s in summary["cells"]
    ]
    conditions = sorted({r["condition"] for r in rows})
    paired = {c: contrasts([r for r in rows if r["condition"] == c], screens) for c in conditions}
    return {
        "batch": batch,
        "plan": anchor["plan"],
        "garments": sorted({r["garment"] for r in runs}),
        "script_wall_sum_s": round(sum(r["wall_s"] for r in rows), 6),
        "median_reset_wall_s": middle(rows, "reset_wall_s"),
        "median_wall_s": middle(rows, "wall_s"),
        "launch_wall_s": checks["launch"]["elapsed_s"],
        "cells": cells,
        "paired_fixed_minus_none": paired,
        "autonomous_rate": None,
        "review_csv_sha256": review_digest,
        "matching_ai_diagnostics": compare_ai(batch, raw, screens),
        "reviews_received": len(ratings),
        "human_wait_s": None,
        "trials": [
            {
                "trial_id": r["trial_id"],
                "block_id": r["block_id"],
                "run_sha256": r["run_sha256"],
                "evidence_sha256": screens[r["trial_id"]]["input_sha256"],
                "quality": r["quality"],
                "screen": screens[r["trial_id"]]["precheck"]["quality"],
                "method": r["method"],
            }
            for r in rows
        ],
    }


def report(direct=None, pad=None):
    receipt = read(MA / "workstation.json")
    batches = {
        model: batch_report(model, receipt, sheet) for model, sheet in (("direct", direct), ("pad", pad))
    }
    for key in ("trial_id", "run_sha256"):
        require(len({r[key] for b in batches.values() for r in b["trials"]}) == 24, "BATCH_COLLISION")
    return {
        "schema": "a3-p4-pilots/1",
        "models": batches,
        "formal_trials": 0,
        "note": "Pilot only. Review CSV checks establish consistency, not personal authorship. "
        "No same-run T07 or user waiting measurement. No pooled success rate.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--direct", type=Path, help="Completed CSV from 02")
    parser.add_argument("--pad", type=Path, help="Completed CSV from 06")
    publish(parser, lambda args: report(args.direct, args.pad))
