"""Join the published revision of PR #42 to the private P3 key and both P4 batches."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

from .verify_rest import check, load

REVIEW = "50550c4d9c35e822586ce66b80dd4a0ef60b268c"
RECHECK = "8124e324a096ea13daf49a631e6acf72a30ff9d3"
FILE = "docs/assignment-3/evidence/hu/review-1216/README.md"
BASE = Path(__file__).resolve().parents[3]/"docs/assignment-3/evidence/zhang"


def review_notes(text):
    """Read the closing table independently of the body's 看图判断 fields."""
    _, heading, tail = text.partition("\n## 核对记录")
    check(heading, "missing P3 cross-check table")
    notes = {}
    for code, alias, action, comment in re.findall(
            r"^\| \[(W\d+)\]\(#[^)]+\) \| (\w+) \| ([^|]+) \| [^|]+ \| ([^|]+) \|$", tail, re.M):
        check(code not in notes and action in ("计划松手", "应当持有"), "invalid cross-check "+code)
        notes[code] = (alias, action == "计划松手", comment.strip())
    return notes


def expected_summary(rows):
    expected = [r for r in rows if not r["planned_release"]]
    # Only the explicit uncertainty flags are counted in the closing table.
    # Its free text is not an author-confirmed second set of labels.
    uncertain = [r for r in expected if r["closing_note"].startswith("不确定")]
    return dict(denominator=len(expected), body_counts=dict(Counter(r["first"] for r in expected)),
                closing_uncertain=[r["window"] for r in uncertain],
                body_held_closing_uncertain=[r["window"] for r in uncertain if r["first"]=="持有"])


def recheck_summary(text, initial):
    """Join Hu's separate revision table without rewriting the first reading."""
    table = text.partition("### 逐窗复算")[2].partition("### 判读来源与限制")[0]
    source = {r["window"]:r for r in initial["p3"]}
    rows = {}
    for code, action, first, final in re.findall(
            r"^\| \[(W\d+)\]\(#[^)]+\) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$", table, re.M):
        check(code in source and code not in rows, "unexpected recheck "+code)
        old = source[code]
        check(first == old["first"] and action == ("计划松手" if old["planned_release"] else "应当持有"),
              "recheck baseline "+code)
        check(final == "单列" if old["planned_release"] else final in ("持有","未持有","不确定"),
              "recheck label "+code)
        rows[code] = final
    check(rows.keys()==source.keys() and len(rows)==52, "recheck coverage")
    expected = {k:v for k,v in rows.items() if not source[k]["planned_release"]}
    check(len(expected)==45, "recheck denominator")
    return dict(initial_review=REVIEW, review=RECHECK,
                scope="post-unblinding comparison, mixed provenance",
                denominator=len(expected), planned_release=[k for k in rows if k not in expected],
                initial_counts=dict(Counter(source[k]["first"] for k in expected)),
                reviewed_counts=dict(Counter(expected.values())),
                changed=[k for k in expected if source[k]["first"]!=expected[k]],
                reviewed=expected)


def reconcile(text, key, archive, direct, pad):
    packet = load(BASE/"handoff-1216.json")["files"]
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    check(digest == next(v["sha256"] for k,v in packet.items() if k.startswith("01_")), "wrong 01")
    with zipfile.ZipFile(archive) as z:
        raw = list(csv.DictReader(io.StringIO(z.read("observations.csv").decode("utf-8-sig"))))
    check(len(raw)==416 and len(key)==52, "P3 coverage")
    windows = {(t["trial_id"],w["phase"]):w for t in load(BASE/"combined-trials.json") for w in t["windows"]
               if w["phase"] != "closed"}
    notes = review_notes(text)
    check(notes.keys()==key.keys(), "P3 cross-check coverage")
    p3, seen, aliases = [], set(), {}
    for code, body in re.findall(r"^### (W\d+)\s+(.*?)(?=^##)", text, re.M|re.S):
        k = key[code]
        pair = k["trial_id"], k["phase"]
        w = windows[pair]
        check(pair not in seen and k["ids"]==w["ids"] and len(w["ids"])==8, "private join")
        seen.add(pair)
        planned = k["phase"] == "legal_release"
        alias, planned_in_table, comment = notes[code]
        check(planned_in_table==planned, "release mismatch "+code)
        rows = [r for r in raw if r["window"]==code]
        check([r["frame"] for r in rows]==list("12345678") and all(
            r["trial_alias"] == alias and r["expected_hold"] == str(not planned)
            and r["legal_release"] == str(planned) for r in rows), "01 aliases "+code)
        check(aliases.setdefault(pair[0],alias)==alias, "trial alias")
        first = re.search(r"判断【(.*?)】", body)[1].strip()
        check(first in ("持有","未持有","不确定"), "invalid judgment")
        visible = re.search(r"看不清的帧【(.*?)】", body)[1].strip()
        # A geometric proxy is never substituted for a personal judgment.
        conflict = ((first=="持有" and w["reference"]=="OUTSIDE") or
                    (first=="未持有" and w["reference"]=="HELD"))
        p3.append(dict(window=code, first=first, obscured=visible, closing_note=comment, planned_release=planned,
                       geometry=w["reference"], observable=w["observable"], disagreement=conflict))
    check(seen == windows.keys() and len(set(aliases.values()))==len(aliases)==15, "unmatched P3")
    p4 = []
    packages = {"01":digest}
    for group, directory, zip_path in (("02", BASE, direct), ("06", BASE/"pad", pad)):
        expected = packet if group=="02" else load(BASE/"pad/downloads.json")
        packages[group] = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        check(packages[group]==next(v["sha256"] for k,v in expected.items() if k.startswith(group)),
              "wrong endpoint archive")
        with zipfile.ZipFile(zip_path) as z:
            table=list(csv.DictReader(io.StringIO(z.read("review.csv").decode("utf-8-sig"))))
        check(len(table)==12, "endpoint coverage")
        runs = load(directory/"p4-runs.json")
        inputs = load(directory/"p4-precheck.json")["rows"]
        used = set()
        for code, body in re.findall(r"^### ("+group+r"-\d+)\s+(.*?)(?=^##)", text, re.M|re.S):
            short, block = re.search(r"试次 `([a-f0-9]+)`.*?(P\d+)", body).groups()
            run, = [r for r in runs if r["trial_id"].startswith(short)]
            tid = run["trial_id"]
            row, = [r for r in inputs if r["trial_id"]==tid]
            entry, = [r for r in table if r["trial_id"]==tid]
            check(entry["run_sha256"]==run["run_sha256"] and entry["block_id"]==block,
                  "endpoint hash or block")
            check(tid not in used and row["block_id"]==run["block_id"]==block, "P4 binding")
            used.add(tid)
            personal = re.search(r"我的评价【(.*?)】", body)
            quality = re.search(r"折叠质量【(.*?)】", body)[1].strip()
            check(quality in ("合格","不合格"), "invalid quality")
            pre = row["precheck"]["quality"]
            p4.append(dict(code=code, trial_id=tid, block=block, run_sha256=run["run_sha256"],
                           appearance=personal[1].strip() if personal else None,
                           reported=quality, precheck=pre, disagreement=(quality=="合格")!=(pre=="PASS")))
        check(len(used)==len(runs)==12, "P4 coverage")
    return dict(review=REVIEW, package_sha256=packages, scope="comparison only, mixed provenance",
                first_source="50550c4 正文看图判断（全部 52 窗，含计划松手）",
                first_counts=dict(Counter(row["first"] for row in p3)),
                expected_hold=expected_summary(p3),
                geometry_disagreements=[r["window"] for r in p3 if r["disagreement"]],
                p4_disagreements=[r["code"] for r in p4 if r["disagreement"]], p3=p3, p4=p4)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key",type=Path)
    parser.add_argument("archive",type=Path)
    parser.add_argument("direct",type=Path)
    parser.add_argument("pad",type=Path)
    parser.add_argument("--out",type=Path)
    parser.add_argument("--compare",type=Path)
    parser.add_argument("--recheck", action="store_true", help="compare the follow-up P3 labels with the frozen join")
    args=parser.parse_args()
    blob=subprocess.check_output(["git","show",REVIEW+":"+FILE])
    result=reconcile(blob.decode("utf-8"),load(args.key),args.archive,args.direct,args.pad)
    result["review_sha256"]=hashlib.sha256(blob).hexdigest()
    if args.recheck:
        check(result == load(BASE/"reconciled-1217.json"), "changed initial comparison")
        updated = subprocess.check_output(["git","show",RECHECK+":"+FILE])
        result = recheck_summary(updated.decode("utf-8"), result)
        result["review_sha256"] = hashlib.sha256(updated).hexdigest()
    if args.compare:
        check(result==load(args.compare), "changed reconciliation")
    if args.out:
        with args.out.open("x",encoding="utf8",newline="\n") as f:
            json.dump(result,f,ensure_ascii=False,indent=2)
            f.write("\n")
    if args.recheck:
        print(result["initial_counts"], result["reviewed_counts"], result["changed"])
    else:
        print(len(result["p3"]),len(result["p4"]),result["geometry_disagreements"],result["p4_disagreements"])
