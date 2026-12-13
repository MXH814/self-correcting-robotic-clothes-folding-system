"""Read-only T10 inventory of the seven reviewed development trials used for P2."""
import argparse
import hashlib
import json
from pathlib import Path

from .approval import audit_splits
from .assembly import PINNED
from .replay import read, require, unique_trial


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def inventory(original, assets):
    inputs = [original/("normal-%02d" % i) for i in (1, 2, 3)]
    inputs += [assets/"normal-calibration-v2"/("normal-%02d" % i) for i in (1, 2)]
    inputs += sorted(assets.glob("official-*"))
    known = {r["sha256"]: r for r in read(PINNED)["sources"]}
    rows, audit = [], []
    for root in inputs:
        trial = unique_trial(root)
        reference = known.pop(digest(trial / "manifest.json"))
        m = read(trial / "manifest.json")
        files = {f["file"]: f["sha256"] for f in m["files"]}
        for name in ("full-fold-recovery.json", "observation-trace.json", "pre-demo-events.jsonl"):
            require(files[name] == digest(trial / name), "changed source metadata")
        record = read(trial / "full-fold-recovery.json")
        trace = read(trial / "observation-trace.json")
        require(reference["trial_id"] == record["trial_id"] == trace["trial_id"],
                "trial mismatch")
        row = dict(trial_id=trace["trial_id"], garment=record["garment"],
                   use=reference["use"], trajectory_sha256=files["observation-trace.json"],
                   lineage=trace.get("lineage_group", record.get("lineage_group")))
        if row["lineage"] is None:
            events = (trial / "pre-demo-events.jsonl").read_text(encoding="utf-8").splitlines()
            groups = {(json.loads(line).get("observation") or {}).get("lineage_group")
                      for line in events if "lineage_group" in line}
            if len(groups) == 1:
                row["lineage"] = groups.pop()
        rows.append(row)
        # Probe the development allocation against formal requirements. A/B
        # have already been read, so neither is ever assigned sealed_test.
        if row["use"] in ("fit", "calibration"):
            audit.append(dict(row, split="train" if row["use"] == "fit" else "validation",
                              tuning=row["use"] == "calibration"))
    require(not known, "not all reviewed sources found")
    return dict(schema="a3-t10-inventory/1", scope="P2 only, no sealed trial labels opened",
                trials=rows, unique_instances=sorted(set(r["garment"] for r in rows)),
                eligibility_issues=audit_splits(audit), sealed_test_trials=0,
                activation_eligible=False, development_only=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("original", "assets", "out"):
        p.add_argument("--"+key, type=Path, required=True)
    args = p.parse_args()
    report = inventory(args.original, args.assets)
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    print(report["unique_instances"], report["eligibility_issues"])
