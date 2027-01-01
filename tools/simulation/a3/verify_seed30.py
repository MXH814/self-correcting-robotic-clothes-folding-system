"""Check the published batches, optionally against their offline Studio directories."""
import argparse
import csv
import math
from pathlib import Path
import re

from .batch_line import ORIGINAL_PLAN_SHA256, PLAN_SHA256, placement
from .verify_fold import digest, verify_execution
from .verify_live import read_ledger
from .verify_rest import check, load

DATA = Path(__file__).resolve().parents[3] / "docs/assignment-3/evidence/zhang/station-line/seed30"


def check_rows(rows, plan, count=30):
    check(len(rows) == len(plan) == count, "unexpected sample count")
    for field in ("种子", "任务号", "试次号", "录像SHA256"):
        check(len({r[field] for r in rows}) == count, "duplicate " + field)
    positions = set()
    for i, (r, item) in enumerate(zip(rows, plan)):
        group, piece = i // 10 + 1, i % 10 + 1
        seed, xy = placement(group, piece)
        check(item == dict(group=group, piece=piece, seed=seed, dx_m=xy[0], dy_m=xy[1]), "plan")
        check([int(r[k]) for k in ("总序号", "组号", "组内编号", "种子")] ==
              [i+1, group, piece, seed], "order or seed")
        mm = [x * 1000 for x in xy]
        actual = tuple(float(r[k]) for k in ("回读横向_mm", "回读纵向_mm"))
        positions.add(actual)
        check([float(r[k]) for k in ("计划横向_mm", "计划纵向_mm")] ==
              [round(x, 5) for x in mm] and math.dist(mm, actual) <= .003, "placement")
        check(r["停稳"] == "CONFIRMED" and r["算法终态"] == "COMPLETED"
              and int(r["质检样本数"]) == 25, "stop or samples")
        accepted = r["质检"] == "PASS"
        slip = float(r["出料最大滑移_mm"]) if r["出料最大滑移_mm"] else None
        check(accepted == (slip is not None) and (slip is None or math.isfinite(slip) and slip >= 0),
              "outfeed measurement")
        sent = accepted and slip <= 35
        check(r["质检"] in ("PASS", "FAIL") and r["送达"] == ("是" if sent else "否")
              and r["移出记录"] == ("否" if sent else "是"), "disposition")
        check(not accepted or float(r["最大袖口偏差_%"]) <= 8, "over-limit delivery")
        check(r["曾用于调整参数"] == ("是" if i < 6 else "否"), "split")
    check(len(positions) == count, "duplicate placement")


def check_failed_handoff(base, gap):
    """Retain a recorded failure in the experiment. Never grant a continuity pass."""
    shared = load(base / "handoff.json")["rows"][-1]
    dock = load(base / "infeed.json")["rows"][0]
    maximum, point, axis = max(
        (abs(a - b) * 1000, point, axis)
        for point, (start, end) in enumerate(zip(shared["landmarks_m"], dock["landmarks_m"], strict=True), 1)
        for axis, a, b in zip("XYZ", start, end, strict=True))
    check(maximum > 3 and math.isclose(maximum, gap["maximum_mm"], abs_tol=1e-8)
          and gap["limit_mm"] == 3 and (gap["landmark"], gap["axis"]) == (point, axis)
          and (gap["shared_end"], gap["dock_start"]) == (shared["step"], dock["step"]), "handoff evidence")


def check_raw(root, batch, rows, revision):
    from . import verify_studio as studio
    from .studio import read_batch

    check(re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}", batch["run"]), "run name")
    folder = root / batch["run"]
    raw = (folder / "batch.json").read_bytes()
    pid = load(folder / "batch.json")["pid"]
    items, loaded, fingerprint = read_batch(raw, pid)
    check(fingerprint == batch["batch_sha256"] and load(folder / "complete.json")["elapsed_before_close_s"] > 0,
          "batch manifest or closure")
    sources = studio.SOURCES + studio.EXTRA_FILES + (studio.SOURCE, "tools/simulation/a3/batch_line.py")
    expected = studio.revision_sources(revision, sources)
    runs = sorted(((load(f), f.parent) for f in folder.glob("*/line/profile.json")), key=lambda x: x[0]["piece"])
    prior = None
    for n, ((profile, base), item, row, hashes) in enumerate(zip(runs, items, rows, batch["files"], strict=True), 1):
        check(profile["commit"] == revision and profile["pid"] == pid and profile["coupled"]
              and profile["batch_sha256"] == fingerprint and profile["piece"] == n
              and profile["placement_group"] == batch["group"] and profile["seed"] == int(row["种子"]),
              "source or placement")
        check(set(profile["source_sha256"]) == set(expected)
              and all(profile["source_sha256"][k] in expected[k] for k in expected), "source files")
        xyz = profile["initial_world_m"]
        offset = ((xyz[0] - item["start_x_m"]) * 1000, (xyz[1] - .8) * 1000)
        check(abs(xyz[2] - .2) <= .000003 and all(round(v, 5) == float(row[k])
              for v, k in zip(offset, ("回读横向_mm", "回读纵向_mm"))), "measured placement")
        check(profile["first_step"] == (loaded if n == 1 else profile["previous_step"] + 1), "step")
        for name, value in hashes.items():
            check(re.fullmatch(r"[a-z][a-z0-9.-]+", name) and digest(base / name) == value, "file " + name)
        ledger = read_ledger(base)
        task = ledger["task"]
        check(task == row["任务号"] and profile["trial_id"] == row["试次号"], "task or trial")
        blocked = row["质检"] == "PASS" and row["送达"] == "否"
        gap = batch.get("handoff_failures", {}).get(str(n))
        try:
            proof, _, final = verify_execution(base, profile, ledger, load(base / "device.json"),
                                               batch_item=item, expect_drift=blocked)
        except ValueError as error:
            if gap is None or str(error) != "garment changed between handoff and docking":
                raise
            check(not blocked and row["送达"] == "是" and profile["dock_only"], "unexpected gap")
            check_failed_handoff(base, gap)
            check((base / "released").read_text("ascii") == task
                  and digest(base / "media" / task / "replay.mp4") == row["录像SHA256"], "recorded delivery")
            m = load(base / "item.json")["record"]["view"]["fold_metrics"]
            print(f'FAIL handoff #{row["总序号"]}: {gap["maximum_mm"]:.3f} mm > 3 mm')
        else:
            check(gap is None, "recorded handoff failure not reproduced")
            m = proof["metrics"]
            check(final.task == task and proof["video_sha256"] == row["录像SHA256"]
                  and proof["frames"] + 20 == int(row["录像帧数"]), "replay")
        check(ledger["view"]["result"]["quality"] == row["质检"]
              and round(m["worst"]["sleeve"] * 100, 5) == float(row["最大袖口偏差_%"])
              and round(m["iou"] * 100, 5) == float(row["轮廓重合度_%"]), "quality")
        advanced = row["质检"] == "PASS"
        if blocked:
            slip = proof["transfer"]["blocked_slip_m"]
            check(round(slip * 1000, 5) == float(row["出料最大滑移_mm"]), "blocked slip")
        elif advanced:
            studio.check_archive(base, task, n, m)
        else:
            check((base / "removed").read_text("ascii") == task
                  and not any((base / k).exists() for k in ("release.json", "released", "outfeed.json")),
                  "reject was not isolated")
        current = dict(task_id=task, trial_id=profile["trial_id"], mesh=profile["mesh"], piece=n,
                       advanced=advanced, handoff={}, sha256={})
        check(profile["dock_only"] == bool(prior and prior["advanced"]), "handoff mode")
        if profile["dock_only"]:
            previous = runs[n-2][1]
            check(load(previous / "outfeed.json")["rows"][-1]["step"] == profile["previous_step"], "handoff step")
            studio.verify_handoff(previous, base, prior, current)
        else:
            check(not (base / "handoff.json").exists(), "unexpected shared feed")
        prior = current


def verify(runs=None):
    index = load(DATA / "index.json")
    check(digest(DATA / "plan.json") == ORIGINAL_PLAN_SHA256, "original plan bytes")
    for name in ("items.csv", "repeat-six.csv", "summary.csv", "sleeves.svg"):
        check(digest(DATA / name) == index["sha256"][name], name)
    with (DATA / "items.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    check_rows(rows, load(DATA / "plan.json")["items"])
    for g, batch in zip(range(1, 4), index["batches"], strict=True):
        subset = rows[10*(g-1):10*g]
        check(g == batch["group"] and len(batch["files"]) == 10
              and all(r["批次"] == batch["run"] for r in subset), "batch")
        for row, hashes in zip(subset, batch["files"]):
            check(("released" in hashes) == (row["送达"] == "是")
                  and ("removed" in hashes) == (row["移出记录"] == "是"), "receipt index")
        if runs:
            check_raw(runs, batch, subset, index["revision"])
    return sum(r["送达"] == "是" for r in rows)


def verify_all(first=None, extra=None):
    """Preserve the original receipt and verify only the new three batches against the extended plan."""
    verify(first)
    folder = DATA.with_name("seed60")
    index = load(folder / "index.json")
    check(digest(folder / "plan.json") == PLAN_SHA256, "extended plan bytes")
    for name in ("items.csv", "summary.csv", "sleeves.svg"):
        check(digest(folder / name) == index["sha256"][name], name)
    with (folder / "items.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    with (DATA / "items.csv").open(encoding="utf-8-sig", newline="") as f:
        check(rows[:30] == list(csv.DictReader(f)), "changed original observations")
    check_rows(rows, load(folder / "plan.json")["items"], 60)
    failures = 0
    for g, batch in zip(range(4, 7), index["batches"], strict=True):
        subset = rows[10*(g-1):10*g]
        check(g == batch["group"] and len(batch["files"]) == 10
              and all(r["批次"] == batch["run"] for r in subset), "batch")
        gaps = batch["handoff_failures"]
        check(set(gaps) == {r["组内编号"] for r in subset if r["结果"] == "合格送达，交接复核失败"},
              "handoff failures")
        failures += len(gaps)
        for row, hashes in zip(subset, batch["files"]):
            check(("released" in hashes) == (row["送达"] == "是")
                  and ("removed" in hashes) == (row["移出记录"] == "是")
                  and ("delivery-failed" in hashes) == (row["质检"] == "PASS" and row["送达"] == "否"),
                  "transfer index")
        if extra:
            check_raw(extra, batch, subset, index["revision"])
    delivered = sum(r["送达"] == "是" for r in rows)
    return sum(r["质检"] == "PASS" for r in rows), delivered, delivered - failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, help="also verify the three original batch folders under this directory")
    parser.add_argument("--all", action="store_true", help="include batches 4-6")
    parser.add_argument("--extra-runs", type=Path, help="parent of batches 4-6")
    args = parser.parse_args()
    if args.extra_runs and not args.all or args.all and bool(args.runs) != bool(args.extra_runs):
        parser.error("use --all alone or --all --runs FIRST --extra-runs SECOND")
    if args.all:
        passed, sent, verified = verify_all(args.runs, args.extra_runs)
        print(f'{passed}/60 passed, {sent}/60 delivered, {verified}/60 with continuity, {"raw records" if args.runs else "index only"}')
    else:
        print(f'{verify(args.runs)}/30 delivered, {"raw records" if args.runs else "index only"}')
