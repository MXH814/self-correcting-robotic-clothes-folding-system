"""P4/T17 evidence intake. Keep schedules, simulator observations and reviews independent."""
import argparse
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from .approval import sha
from .detectors import identity, number
from .guards import TERMINAL, text_id
from .replay import read, require

DESIGNS = {
    "pilot": (("none", "fixed"), ("normal", "left_release"), 3),
    "formal": (("none", "fixed", "learned"), ("normal", "offset", "slip"), 20),
}


def wilson(k, n):
    if n == 0:
        return None
    z = 1.959963984540054
    p = k / n
    center = (p + z*z/(2*n)) / (1+z*z/n)
    radius = z * math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / (1+z*z/n)
    return [round(max(0, center-radius), 6), round(min(1, center+radius), 6)]


def pilot_draft():
    """A proposed, balanced execution order. It contains no runs or measured evidence."""
    blocks = []
    for i, seed in enumerate((17, 23, 41)):
        for j, condition in enumerate(DESIGNS["pilot"][1]):
            methods = ["none", "fixed"]
            if (i+j) % 2:
                methods.reverse()
            blocks.append(dict(block_id="P%02d" % (len(blocks)+1), seed=seed,
                               garment="TCLC_018", condition=condition, order=methods,
                               snapshot_sha256=None, reserve_for=None))
    return dict(schema="a3-p4-plan/1", study="pilot", frozen=False,
                profile_sha256=None, controller_sha256=None, detector_sha256=None,
                protocol_sha256=None, blocks=blocks)


def validate_plan(plan):
    require(isinstance(plan, dict) and plan.get("schema") == "a3-p4-plan/1"
            and plan.get("study") in DESIGNS, "UNKNOWN_DESIGN")
    kind = plan["study"]
    methods, conditions, n = DESIGNS[kind]
    require(plan.get("frozen") is True, "DRAFT_CANNOT_INGEST")
    for key in ("profile_sha256", "controller_sha256", "detector_sha256", "protocol_sha256"):
        require(sha(plan.get(key)), "MISSING_FREEZE_REFERENCE")
    if kind == "formal":
        require(sha(plan.get("sealed_split_sha256")) and sha(plan.get("learner_sha256")),
                "MISSING_FORMAL_REFERENCES")
    blocks, seeds, counts = {}, set(), Counter()
    for b in plan["blocks"]:
        bid, garment, cond, seed = (b[k] for k in ("block_id", "garment", "condition", "seed"))
        require(text_id(bid) and bid not in blocks and text_id(garment) and cond in conditions
                and type(seed) is int and seed >= 0 and sha(b.get("snapshot_sha256"))
                and isinstance(b["order"], list) and sorted(b["order"]) == sorted(methods),
                "INVALID_PAIRED_BLOCK")
        key = garment, cond, seed
        require(key not in seeds, "DUPLICATE_SEED_BLOCK")
        seeds.add(key)
        if b.get("reserve_for") is not None:
            primary = blocks.get(b["reserve_for"])
            require(primary and primary.get("reserve_for") is None and primary["garment"] == garment
                    and primary["condition"] == cond, "INVALID_RESERVE")
        else:
            counts[garment, cond] += 1
        blocks[bid] = b
    garments = {g for g, _ in counts}
    if kind == "formal":
        require(len(garments) >= 2 and all(counts[g, c] >= 10 for g in garments for c in conditions),
                "FORMAL_INSTANCE_OR_SEED_SHORTFALL")
    else:
        require(all(sum(counts[g, c] for g in garments) >= n for c in conditions),
                "PILOT_BLOCK_SHORTFALL")
    return blocks


def index_by_trial(rows):
    result = {}
    for row in rows:
        tid = row.get("trial_id")
        require(text_id(tid) and tid not in result, "INVALID_OR_DUPLICATE_TRIAL")
        result[tid] = row
    return result


def classify(r, review, study):
    require(r.get("source") == "simulation" and sha(r.get("run_sha256"))
            and text_id(r.get("operator")) and text_id(r.get("reason")), "UNVERIFIED_RUN")
    require(all(type(r.get(k)) is bool for k in ("help", "manual", "method_failure",
            "pre_injection_failure", "physical_anomaly", "action_started")), "MISSING_FLAGS")
    require(all(number(r.get(k)) and r[k] >= 0 for k in ("active_sim_s", "wall_s", "cost_usd"))
            and type(r.get("attempts")) is int and r["attempts"] >= 0, "INVALID_COST_OR_TIME")
    require(r.get("local_recovery") in ("HELD", "UNCONFIRMED", "NOT_APPLICABLE"),
            "INVALID_LOCAL_OUTCOME")
    if review:
        require(text_id(review.get("reviewer")) and review["reviewer"] != r["operator"]
                and sha(review.get("evidence_sha256"))
                and review.get("run_sha256") == r["run_sha256"], "REVIEW_IDENTITY")
    if r.get("exclude_reason"):
        require(review and review.get("confirm_exclusion") is True
                and r["exclude_reason"] in ("asset", "initialization", "corrupt_capture",
                                            "perturbation", "environment")
                and sha(r.get("reproduction_sha256")), "UNREVIEWED_EXCLUSION")
        require(not r["pre_injection_failure"] and not r["method_failure"], "METHOD_FAILURE_RETAINED")
        if r["action_started"] or r["physical_anomaly"]:
            require(sha(review.get("passive_reproduction_sha256"))
                    and text_id(review.get("review_reason")), "MISSING_PASSIVE_REPRODUCTION")
        return dict(r, valid=False, success=False)
    require(r["outcome"] in TERMINAL, "MISSING_TASK_OUTCOME")
    require(not r["pre_injection_failure"] or r["method_failure"], "METHOD_FAILURE_RETAINED")
    quality = review["quality"] if review else "NOT_ASSESSED"
    require(quality in ("PASS", "FAIL", "NOT_ASSESSED"), "UNKNOWN_QUALITY")
    require(r["method"] != "none" or r["attempts"] == 0, "RECOVERY_IN_DISABLED_ARM")
    if study == "formal":
        require(r.get("mode") == "observable_only", "DIAGNOSTIC_IN_FORMAL")
        if r["condition"] != "normal" and not r["pre_injection_failure"]:
            require(sha(r.get("injection_receipt")), "MISSING_INJECTION_RECEIPT")
    success = (r["outcome"] == "COMPLETED" and quality == "PASS"
               and not any(r[k] for k in ("help", "manual", "method_failure", "physical_anomaly"))
               and r["active_sim_s"] <= 300 and r["cost_usd"] <= .25 and r["attempts"] <= 3
               and r.get("stop_confirmed") is True)
    return dict(r, valid=True, quality=quality, success=success, reviewed=bool(review))


def join(plan, runs, reviews):
    blocks = validate_plan(plan)
    digest = identity(plan)
    run_index, review_index = index_by_trial(runs), index_by_trial(reviews)
    require(review_index.keys() <= run_index.keys(), "ORPHAN_REVIEW")
    occupied, result, hashes, orders = set(), [], set(), defaultdict(list)
    for tid, r in run_index.items():
        b = blocks.get(r.get("block_id"))
        require(b and r.get("method") in b["order"] and r.get("plan_sha256") == digest
                and all(r.get(k) == b[k] for k in ("condition", "garment", "snapshot_sha256", "seed")),
                "PLAN_BINDING_MISMATCH")
        slot = r["block_id"], r["method"]
        require(slot not in occupied and r.get("run_sha256") not in hashes, "DUPLICATE_EVIDENCE")
        occupied.add(slot)
        hashes.add(r["run_sha256"])
        orders[r["block_id"]].append(r["method"])
        require(orders[r["block_id"]] == b["order"][:len(orders[r["block_id"]])], "ORDER_MISMATCH")
        row = classify(r, review_index.get(tid), plan["study"])
        row["replacement"] = b.get("reserve_for") is not None
        if row["replacement"]:
            primary = b["reserve_for"]
            prior_blocks = [primary] + [k for k, v in blocks.items()
                                        if v.get("reserve_for") == primary]
            idx = prior_blocks.index(r["block_id"])
            for previous in prior_blocks[:idx]:
                prior = [v for v in result if v["block_id"] == previous]
                require(len(prior) == len(b["order"]) and any(not v["valid"] for v in prior),
                        "UNJUSTIFIED_RESERVE")
        result.append(row)
    return result


def metrics(rows, planned):
    valid = [r for r in rows if r["valid"]]
    n = len(valid)
    successes = sum(r["success"] for r in valid)
    help_count = sum(r["help"] for r in valid)
    return dict(planned=planned, executed=len(rows), eligible=n, excluded=len(rows)-n,
                replacements=sum(r["replacement"] for r in rows), shortfall=max(0, planned-n),
                help=help_count, help_rate=help_count/n if n else None,
                manual=sum(r["manual"] for r in valid),
                held=sum(r["local_recovery"] == "HELD" for r in valid),
                completed=sum(r["outcome"] == "COMPLETED" for r in valid),
                passed_quality=sum(r["quality"] == "PASS" for r in valid),
                not_assessed=sum(r["quality"] == "NOT_ASSESSED" for r in valid),
                unreviewed=sum(not r["reviewed"] for r in valid),
                success=successes, failed=n-successes, success_rate=successes/n if n else None,
                wilson95=wilson(successes, n), failure_reasons=dict(Counter(
                    r["reason"] if r["outcome"] != "COMPLETED" or r["method_failure"]
                    else "ASSISTED" if r["manual"] or r["help"]
                    else "QUALITY_" + r["quality"] if r["quality"] != "PASS"
                    else "LIMIT_OR_PHYSICS" for r in valid if not r["success"])),
                exclusion_reasons=dict(Counter(r["exclude_reason"] for r in rows if not r["valid"])),
                median_wall_s=statistics.median(r["wall_s"] for r in valid) if n else None,
                total_cost_usd=round(sum(r["cost_usd"] for r in rows), 8))


def summarize(study, plan=None, runs=(), reviews=()):
    methods, conditions, target = DESIGNS[study]
    if plan is not None:
        require(study == plan.get("study"), "STUDY_MISMATCH")
        data = join(plan, runs, reviews)
        blocks = [b for b in plan["blocks"] if b.get("reserve_for") is None]
    else:
        require(not runs and not reviews, "NO_FROZEN_PLAN")
        data, blocks = [], []
    table, pairs = [], []
    for c in conditions:
        group = [r for r in data if r["condition"] == c]
        totals = Counter(b["garment"] for b in blocks if b["condition"] == c)
        for method in methods:
            rows = [r for r in group if r["method"] == method]
            table.append(dict(method=method, condition=c, **metrics(rows, sum(totals.values()) or target),
                              by_garment={g: metrics([r for r in rows if r["garment"] == g], n)
                                          for g, n in totals.items()}))
        focus = methods[-1]
        for other in methods[:-1]:
            lookup = {m: {r["block_id"]: r for r in group if r["method"] == m and r["valid"]}
                      for m in (focus, other)}
            common = sorted(set(lookup[focus]) & set(lookup[other]))
            a, b = [lookup[focus][i] for i in common], [lookup[other][i] for i in common]
            comparisons = [x["success"]-y["success"] for x, y in zip(a, b)]
            pairs.append(dict(condition=c, focus=focus, baseline=other, n=len(common),
                              wins=comparisons.count(1), ties=comparisons.count(0),
                              losses=comparisons.count(-1),
                              help_rate_delta=(sum(x["help"]-y["help"] for x, y in zip(a, b))
                                               / len(common) if common else None)))
    complete = bool(plan and all(not c["shortfall"] and not c["unreviewed"] and
                                 not c["not_assessed"] and all(not g["shortfall"]
                                 for g in c["by_garment"].values()) for c in table)
                    and all(p["n"] >= target for p in pairs))
    gates = None
    if complete and study == "formal":
        gates = {c["condition"]: c["success_rate"] >= (.8 if c["condition"] == "normal" else .5)
                 for c in table if c["method"] == "learned"}
    return dict(schema="a3-p4-summary/1", study=study, plan_sha256=identity(plan) if plan else None,
                submitted_runs=len(data), planned=sum(c["planned"] for c in table), cells=table,
                paired=pairs, counts_and_reviews_complete=complete, numerical_gates=gates,
                scope="counting only; protocol, trial provenance and independent review still required")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--study", choices=tuple(DESIGNS), required=True)
    p.add_argument("--plan", type=Path)
    p.add_argument("--runs", type=Path)
    p.add_argument("--reviews", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if (args.runs or args.reviews) and not args.plan:
        p.error("a frozen plan is required for trial evidence")
    report = summarize(args.study, read(args.plan) if args.plan else None,
                       read(args.runs) if args.runs else [], read(args.reviews) if args.reviews else [])
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print(args.study, report["submitted_runs"], "submitted,", report["planned"], "planned")
