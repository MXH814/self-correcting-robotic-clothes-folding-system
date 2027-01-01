"""Check the published diagnostic tables without a simulator or raw garment meshes."""
import csv
import json
from math import dist, isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def table(name):
    with (HERE/name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def records(filename, expected):
    rows = [json.loads(s) for s in (HERE/filename).read_text(encoding="utf8").splitlines()]
    by_key = {(x["n"], x["rep"], x.get("t", x.get("mode"))): x for x in rows}
    check(len(rows) == len(by_key) and set(by_key) == expected, filename)
    return by_key


def main():
    stages, items = table("stages60.csv"), table("../items.csv")
    check(len(stages) == 61 and len(items) == 60 and stages[-1]["item"] == "short", "count")
    for n, (s, item) in enumerate(zip(stages[:-1], items), 1):
        check(s["item"] == item["总序号"] == str(n), n)
        for field, column in (("limit", "偏差上限_mm"), ("max_err", "左袖最大_mm"),
                              ("over", "左袖超限样本数"), ("peak", "出料最大滑移_mm")):
            check(s[field] == item[column] or (s[field] and item[column] and
                  isclose(float(s[field]), float(item[column]), abs_tol=1e-4)), (n, field))
        check((int(s["over"]) == 25 if n in (1, 31) else int(s["over"]) == 0), n)
        if s["gap"]:
            check(int(s["gap"]) == (306 if n == 53 else 31) and float(s["tray_change"]) == 0
                  and (float(s["continuity"]) > 3) == (n == 53), ("handoff", n))
    check(sum(bool(s["gap"]) for s in stages[:-1]) == 52, "shared arrivals")
    check([s["item"] for s in stages[:-1] if float(s["peak"] or 0) > 35] == ["52"]
          and stages[51]["above"] == "49" and float(stages[51]["final"]) < 35, "outfeed")
    reps = (1, 2, 3)
    base = records("components.jsonl", {
        (n, r, t) for r in reps for n in (1, 11, 31, 41, 52, 53)
        for t in ({52: ("motion", "lift", "still"), 53: (1, 24, 30, 85, 165, 245, 305)}
                  .get(n, (0, 1, 30, 120, 240, 420)))})
    pair = records("matched.jsonl", {(n, r, t) for n in (1, 31, "short") for r in reps
                                    for t in (0, 1, 31, 133, 568)})
    for r in reps:
        check(base[53, r, 30]["max_axis"] < 3 < base[53, r, 305]["max_axis"], ("wait", r))
        check(max(base[52, r, m]["peak"] for m in ("lift", "still")) < 35
              < base[52, r, "motion"]["hem"], ("travel", r))
    for group in (base, pair):
        for (n, r, t), row in group.items():
            if t == 0:
                s = stages[-1 if n == "short" else n-1]
                check(dist(row["xyz"], [float(s["open_"+k]) for k in "xyz"]) < .001, (n, r))
    print("60 items + 1 historical control, 52 shared arrivals, 102 + 45 component rows OK")


if __name__ == "__main__":
    main()
