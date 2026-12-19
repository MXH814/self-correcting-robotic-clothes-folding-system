"""Run with python -m tests.a3_ui.fold_history. SQLite to Edge, no control endpoint or SDK."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from a3.core.guards import SCHEMA
from a3.core.ledger import Ledger, read_record
from a3.core.state import Task
from a3.gateway.server import Gateway
from tools.simulation.a3.check_t08 import ArchivedTask
from tools.simulation.a3.fold_quality import restore_measurements
from tools.simulation.a3.live_media import FoldMeasurements, TaskMedia
from tools.simulation.a3.verify_rest import check


class Archive(ArchivedTask):
    def __init__(self, db, task):
        record = read_record(db, "local-home", task)
        super().__init__(dict(record, task=task))
        self.db = db

    def history(self, principal, **params):
        with closing(Ledger(self.db)) as journal:
            return journal.history(principal["user_id"], **params)


def fixture(folder, grade):
    task = "a"*32
    db = folder/"archive.sqlite3"
    t = Task(task_id=task, state="COMPLETED", terminal_reason="DR03_AND_REST")
    view = dict(schema_version=SCHEMA, task_id=task, state=t.state, sequence_no=1, request_id="r",
                source="simulation", authority="NONE", reason_code=t.terminal_reason, stop="CONFIRMED",
                control_generation=2, pending_stop=False, stage="FINISH", attempts=0, remaining=None,
                allowed=[], result=t.result(), evaluation_eligible=False,
                method="equivalent-contact/2", task_scope="whole_garment")
    # Also exercise a record written before task_scope was introduced.
    if grade == "PASS":
        del view["task_scope"]
        view["method"] = "pad-contact/1"
    ref = sha256(grade.encode()).hexdigest()
    with closing(Ledger(db)) as journal:
        journal.append("local-home", view, "REST_CONFIRMED", 1.,
                       dict(evidence=dict(task_id=task, stop_request_id="proof")))
        if grade != "NOT_ASSESSED":
            journal.evaluate(task, grade, "SIMULATION_L01_L08", ref, "fixture", 2.)
    values = dict(iou=.91, centroid_error_w0=.038, thickness_mm=20., hem_skew_mm=4.,
                  worst=dict(mean=.04, peak=.1, sleeve=.09 if grade == "FAIL" else .06,
                             step=.007, span=.018), reasons=["sleeve"] if grade == "FAIL" else [])
    return Archive(db, task), FoldMeasurements(task, "proof", ref, grade, values)


def exercise(browser, archive, root, item, mode, long_wait=False, expected=None):
    task = archive.view["task_id"]
    grade = archive.view["result"]["quality"]
    media = None if mode == "absent" else TaskMedia(root/"media", None)
    if media is not None and item is not None:
        changes = {"foreign":dict(task="e"*32), "stale":dict(stop="old"), "mismatch":dict(evidence="f"*64)}
        if mode != "rebuilt":
            media.metrics = item._replace(**changes.get(mode, {}))
    traffic, errors = [], []
    with Gateway(archive, media=media) as server, browser.new_page(viewport={"width":1366, "height":768}) as page:
        worker = Thread(target=server.serve_forever, args=(.05,), daemon=True)
        worker.start()
        try:
            page.set_default_timeout(7000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda req: traffic.append(req.method) if req.method != "GET"
                    and urlsplit(req.url).path != "/api/v1/session" else None)
            key = next(k for k, v in server.keys.items() if v[0] == "HOUSEHOLD")
            page.goto(server.origin + "/#" + key)
            page.wait_for_function("()=>typeof view !== 'undefined' && !!view")
            if page.is_visible("#enter"):
                page.click("#enter")
            if archive.view["state"] == "WAITING_ASSISTANCE":
                hint = page.inner_text("#hint")
                check(expected in hint and not page.is_visible("#TAKE_CONTROL")
                      and not errors and not traffic, "wrong help message or premature takeover")
                return hint
            page.click("#outcomeDetails summary")
            page.wait_for_selector("#foldSummary:visible")
            label = dict(PASS="合格", FAIL="不合格", NOT_ASSESSED="未评估")[grade]
            six = page.locator("#summary dd").all_inner_texts()
            message = page.inner_text("#foldSummary")
            detail = mode == "matched" and grade in ("PASS", "FAIL")
            check(six[1] == label and len(six) == 6 and ("25 次采样" in message) == detail, "grade or details")
            if grade == "PASS":
                check(six[-1] == "本次不评价", "autonomy overstated")
            if grade != "NOT_ASSESSED":
                check("未评估" not in message and ("测量明细暂不可用" in message) == (not detail),
                      "inconsistent assessment")
            else:
                check("整件质量未评估" in message, "missing evidence graded")
            check("正在采集" not in message and "正在测量" not in page.inner_text("#hint"), "spurious progress")
            check("实时仿真 · 整件折叠" in page.text_content("#source"), "wrong task scope")
            history = replay = None
            if expected:
                check(expected in message and expected in page.inner_text("#hint"), "terminal cause")
            page.click("#inspect")
            for entry in ("current", "history"):
                page.wait_for_selector("#record:visible")
                page.click("#reviewDetails summary")
                page.wait_for_selector("#foldReplay:visible")
                if entry == "history" and long_wait:
                    page.wait_for_timeout(11000)
                check(page.evaluate("recording.read_only && recording.view.task_id") == task
                      and page.locator("#scores dd").all_inner_texts() == six
                      and page.inner_text("#foldReplay") == message
                      and "正在采集" not in page.inner_text("#record"), "replay mismatch")
                if expected:
                    replay = page.inner_text("#foldReplay")
                    check(expected in replay and expected in page.inner_text("#record")
                          and archive.view["help_observation_id"] in page.text_content("#qualityNote"),
                          "lost help reason on replay")
                if entry == "current":
                    page.click("#backToList")
                    page.wait_for_selector("#rows button")
                    check("折叠效果"+label in page.inner_text("#rows"), "history mismatch")
                    if expected:
                        history = page.inner_text("#rows .assistance")
                        check(expected in history, "missing history reason")
                    page.click("#rows button")
            page.click("#live")
            page.wait_for_selector("#control:visible")
            check(not errors and not traffic, "page error or control attempted")
            return dict(task=task, grade=grade, media=mode, details=detail, display=six,
                        note=message.splitlines()[0], read_only=True, controls=len(traffic),
                        reopened=True, waited_s=11 if long_wait else 0,
                        **(dict(history=history, replay=replay) if expected else {}))
        finally:
            server.shutdown()
            worker.join()


def help_cases(browser, root):
    """Inspect captured help, then reopen the terminated SQLite task in a new Gateway."""
    expected = {"OUTSIDE_CUFF": "无法确认夹住的是原袖口",
                "MISSING_MATERIAL_POINTS": "缺少追踪衣料位置所需的材料点",
                "MISSING_SENSOR": "缺少抓持检测输入"}
    rows = json.loads((root/"cases.json").read_bytes())["assistance"]
    check(sorted(item["fault"] for item in rows) == sorted(expected), "case inventory")
    result = []
    for row in rows:
        fault, task = row["fault"], row["task"]
        db = root/(fault+".sqlite3")
        archive = Archive(db, task)
        before = sha256(db.read_bytes()).hexdigest()
        archive.view = row["waiting"]
        archive.events = archive.events[:archive.view["sequence_no"]]
        check(archive.view["task_id"] == task and archive.view["state"] == "WAITING_ASSISTANCE"
              and archive.events[-1]["reason_code"] == row["reason"] == archive.view["reason_code"]
              and archive.view["help_observation_id"] == row["observation"], "waiting snapshot")
        hint = exercise(browser, archive, root, None, "absent", expected=expected[fault])
        terminal = exercise(browser, Archive(db, task), root, None, "absent", expected=expected[fault])
        check(before == sha256(db.read_bytes()).hexdigest(), "modified database")
        result.append(dict(terminal, fault=fault, reason=row["reason"], observation=row["observation"], hint=hint))
    return result


def run(browser, cases):
    result = dict(edge=browser.version, temporary_sqlite=[], workstation=[])
    for grade in ("PASS", "FAIL", "NOT_ASSESSED"):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive, item = fixture(root, grade)
            for mode in ("matched", "rebuilt", "absent", "foreign", "stale", "mismatch"):
                result["temporary_sqlite"].append(exercise(browser, archive, root, item, mode,
                    long_wait=grade == "NOT_ASSESSED" and mode == "rebuilt"))
    for case in cases:
        view = json.loads((case/"browser.json").read_bytes())["last"]
        db = case/"events.sqlite3"
        before = sha256(db.read_bytes()).hexdigest()
        with TemporaryDirectory() as tmp:
            # Keep the workstation database untouched; only open a local copy for listing.
            copied = Path(tmp)/"copy.sqlite3"
            copied.write_bytes(db.read_bytes())
            archive = Archive(copied, view["task_id"])
            item = restore_measurements(case, archive.record(None, view["task_id"]))
            check((item.values if item else None) == view.get("fold_metrics"), "failed to restore measurements")
            for mode in ("matched", "rebuilt", "absent"):
                result["workstation"].append(exercise(browser, archive, case, item, mode))
            check(before == sha256(db.read_bytes()).hexdigest(), "changed original")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, nargs="*", default=[])
    parser.add_argument("--out", type=Path)
    parser.add_argument("--help-cases", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        edge = pw.chromium.launch(channel="msedge")
        report = run(edge, args.cases)
        if args.help_cases:
            report["assistance"] = help_cases(edge, args.help_cases)
        edge.close()
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    print("SQLite / Edge OK:", len(report["temporary_sqlite"]), "fixtures,", len(report["workstation"]), "archive views")
