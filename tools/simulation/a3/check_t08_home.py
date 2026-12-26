"""T08 for the garment station. Render historical records only, never operate Isaac."""
import argparse
from hashlib import sha256
import json
import re
import subprocess
from threading import Thread
from urllib.parse import urlsplit
from zipfile import ZipFile

from a3.gateway.server import Gateway, ROOT, project
from .check_t08 import ArchivedTask
from .review_live import ROOT as EVIDENCE, review
from .verify_rest import check, load


CAPTURE = "66151f23330bb4c40be9beebc7828d160f9e78f4"
BATCHES = ("joint-66151f2", "precheck-66151f2")
LABELS = ["作业结果", "整件质量", "重抓结果", "是否求助", "是否人工接管", "自主完成评价"]


def page_sources(revision):
    """Bind this render to its own revision, independently of the captured trial."""
    check(re.fullmatch("[0-9a-f]{40}", revision), "invalid page revision")
    hashes = {}
    for name in ("prototypes/a3/index.html", "prototypes/a3/app.js", "prototypes/a3/style.css",
                 "prototypes/a3/fold.js", "prototypes/a3/fold.css", "prototypes/a3/cell.png",
                 "prototypes/a3/shirt.png", "prototypes/a3/shirt-home.png", "a3/gateway/server.py"):
        committed = subprocess.check_output(["git", "cat-file", "blob", revision+"^{commit}:"+name], cwd=ROOT)
        local = (ROOT/name).read_bytes()
        if not name.endswith(".png"):
            committed = committed.replace(b"\r\n", b"\n")
            local = local.replace(b"\r\n", b"\n")
        check(local == committed, "page revision mismatch: "+name)
        hashes[name] = sha256(local).hexdigest()
    return hashes


def verify_archive(folder):
    baseline = load(folder/"t08-edge.json")
    check(baseline["revision"] == CAPTURE, "unexpected capture revision")
    for filename, key in (("index.json", "index_sha256"), ("records.zip", "archive_sha256")):
        check(sha256((folder/filename).read_bytes()).hexdigest() == baseline[key], "changed "+filename)
    index = load(folder/"index.json")
    review(folder/"records.zip", index, CAPTURE)
    return index, baseline


def check_case(browser, row, ledger):
    task = ArchivedTask(ledger)
    result = task.view["result"]
    check(task.view["source"] == "simulation" and task.view["method"] == "left-aperture/1",
          "unexpected original source")
    check(result["quality"] == "NOT_ASSESSED" and result["quality_reason"] == "NO_REVIEW"
          and result["autonomous_success"] is False and result["manual"] is False,
          "unexpected quality evidence")
    expected = [
        {"TERMINATED": "作业已终止", "FAILED": "作业未完成"}[result["outcome"]], "未评估",
        {None: "暂无结论", "HELD": "已重新夹稳", "UNCONFIRMED": "未证实已夹稳"}[result["local_recovery"]],
        "是" if result["help_requested"] else "否", "否", "否",
    ]
    with Gateway(task) as server, browser.new_page() as page:
        thread = Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            page.set_default_timeout(8000)
            errors, writes = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: writes.append(urlsplit(req.url).path)
                    if req.method != "GET" and urlsplit(req.url).path != "/api/v1/session" else None)
            key = next(k for k, v in server.keys.items() if v[0] == "HOUSEHOLD")
            page.goto(server.origin + "/#" + key)
            page.wait_for_selector("#results:visible")
            check(page.evaluate("view.task_id") == row["task"], "terminal task")
            check(page.inner_text("#source") == "实时仿真 · 仅左袖", "unexpected source")
            check(page.is_hidden("#examplePanel") and page.is_hidden("#cameraPanel"), "archive has no feed")
            check(page.is_hidden("#summary"), "details should start collapsed")
            page.click("#outcomeDetails summary")
            summary = page.locator("#summary dd").all_inner_texts()
            check(page.locator("#summary dt").all_inner_texts() == LABELS and summary == expected,
                  "incorrect terminal labels")
            with page.expect_response("**/tasks/" + row["task"] + "/record") as response:
                page.click("#inspect")
            page.wait_for_selector("#record:visible")
            check(response.value.json() == project(task.record(None, row["task"])), "replay contents")
            check(page.inner_text("#recordTitle") == expected[0] and page.is_hidden("#scores"),
                  "unexpected replay summary")
            if result["local_recovery"] == "HELD":
                message = "衣袖已重新夹稳，整件效果还未检查"
                check(message in page.inner_text("#recordNote") and message in page.text_content("#resultNote"),
                      "local recovery presented as whole-garment evidence")
            if row["case"] == "C":
                check("无法判断衣物位置" in page.inner_text("#recordNote"), "missing cause of assistance")
            if result["terminal_reason"] == "REST_TIMEOUT":
                check("停稳超时" in page.inner_text("#recordNote"), "missing timeout cause")
            page.click("#reviewDetails summary")
            scores = page.locator("#scores dd").all_inner_texts()
            check(page.locator("#scores dt").all_inner_texts() == LABELS and scores == summary,
                  "incorrect replay labels")
            total = row["replay_events"]
            check(page.locator("#jump option").count() == total == len(task.events), "replay count")
            page.select_option("#jump", str(total - 1))
            page.click("#eventDetails summary")
            details = dict(zip(page.locator("#detail dt").all_inner_texts(),
                               page.locator("#detail dd").all_inner_texts()))
            check(page.inner_text("#position") == f"{total} / {total}" and
                  details.get("事件序号") == str(task.events[-1]["sequence_no"]) and
                  details.get("事件类型") == task.events[-1]["event"], "last event")
            page.click("#live")
            page.wait_for_selector("#control:visible")
            check(not writes and not errors, "unexpected write or page error")
            return dict(case=row["case"], task=row["task"], events=total, summary=summary,
                        replay=scores, control_requests=len(writes))
        finally:
            server.shutdown()
            thread.join()


def run(batch, page_revision):
    from playwright.sync_api import sync_playwright

    check(batch in BATCHES, "unknown archive")
    folder = EVIDENCE/batch
    index, baseline = verify_archive(folder)
    hashes = page_sources(page_revision)
    with ZipFile(folder/"records.zip") as files, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        try:
            cases = [check_case(browser, row, json.loads(files.read(row["case"]+"/ledger.json")))
                     for row in index["rows"]]
            return dict(scope="offline UI regression only", new_workstation_trials=0,
                        recording_revision=CAPTURE, page_revision=page_revision, page_sha256=hashes,
                        archive_sha256=baseline["archive_sha256"], index_sha256=baseline["index_sha256"],
                        batch=index["launch"]["batch"], edge=browser.version, cases=cases)
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", choices=BATCHES)
    parser.add_argument("--page-revision", default=subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    args = parser.parse_args()
    print(json.dumps([run(batch, args.page_revision) for batch in
                      ([args.batch] if args.batch else BATCHES)], ensure_ascii=False, indent=2))
