"""Offline P4 mechanical screen. Never creates or substitutes an independent review."""
import argparse
from pathlib import Path
import runpy

from .verify_paired import digest, matches, verify
from .verify_rest import check, load

CALCULATOR = Path(__file__).resolve().parents[3] / "docs/assignment-3/evidence/hu/review.py"


METRICS = {("rows", "precheck", "w0_m")} | {
    ("rows", "precheck", "worst", key) for key in ("mean", "peak", "sleeve", "step", "span")
}


def screen(path, evidence):
    quality = runpy.run_path(str(CALCULATOR))["quality"]
    rows = []
    for r in evidence["runs"]:
        folder = path / r["trial_id"]
        trial = load(folder / "trial.json")
        q = folder / "quality-input.json"
        check(digest(folder / "trial.json") == r["run_sha256"] and
              digest(q) == trial["files"]["quality-input.json"], "changed precheck input")
        result = quality(load(q))
        rows.append(dict(trial_id=r["trial_id"], block_id=r["block_id"], method=r["method"],
                         condition=r["condition"], reason=r["reason"], input_sha256=digest(q),
                         precheck=result))
    return dict(scope="candidate_landmarks_only", calculator_sha256=digest(CALCULATOR),
                plan_sha256=digest(path / "plan.json"), model=evidence["plan"].get("grasp_model", "direct"),
                passed=sum(r["precheck"]["quality"] == "PASS" for r in rows), total=len(rows), rows=rows)


if __name__ == "__main__":
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--compare", type=Path)
    args = parser.parse_args()
    summary = screen(args.path, verify(args.path))
    if args.out:
        with args.out.open("x", encoding="utf8", newline="\n") as stream:
            json.dump(summary, stream, indent=2, allow_nan=False)
            stream.write("\n")
    else:
        check(matches(summary, load(args.compare), METRICS), "precheck mismatch")
    print(summary["model"], summary["passed"], "/", summary["total"], "candidate checks passed.")
