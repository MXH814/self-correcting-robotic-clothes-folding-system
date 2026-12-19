"""Render a verified Isaac archive in Edge. No simulator, device link or new user trials."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit
from zipfile import ZipFile

from a3.gateway.server import Gateway, ROOT, project
from .review_live import review
from .verify_live import revision_sources
from .verify_rest import check, load


class ArchivedTask:
    """Serve only the recorded last frame and read-only events through the normal Gateway."""
    def __init__(self, ledger):
        self.view = ledger["view"]
        self.events = [e for e in ledger["events"] if e["task_id"] == ledger["task"]]

    def snapshot(self, principal, task_id=None, after=0):
        return dict(view=self.view, cursor=len(self.events), reset=False, read_only=True,
                    events=[dict(e, event_cursor=e["sequence_no"]) for e in self.events[after:]])

    def record(self, principal, task_id):
        check(task_id == self.view["task_id"], "unexpected task")
        return dict(view=self.view, result=self.view["result"], events=self.events,
                    source="replay", read_only=True, assets=[])

    def submit(self, *args):
        raise PermissionError("READ_ONLY")


def check_case(browser, row, ledger):
    task = ArchivedTask(ledger)
    result = task.view["result"]
    check(result["quality"] == "NOT_ASSESSED" and result["quality_reason"] == "NO_REVIEW"
          and result["autonomous_success"] is False, "unexpected quality evidence")
    expected = [
        {"TERMINATED": "任务已终止", "FAILED": "任务失败"}[result["outcome"]],
        {None: "无结论", "HELD": "重新夹稳", "UNCONFIRMED": "未证实"}[result["local_recovery"]],
        "是" if result["help_requested"] else "否", "否", "未评估", "否",
    ]
    labels = ["流程结局", "局部恢复", "曾求助", "人工参与", "整件质量", "自主成功"]
    with Gateway(task) as server, browser.new_page() as page:
        thread = Thread(target=server.serve_forever, args=(.05,), daemon=True)
        thread.start()
        try:
            page.set_default_timeout(8000)
            errors, intents = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda r: intents.append(r.method)
                    if urlsplit(r.url).path.endswith("/intents") else None)
            key = next(k for k, v in server.keys.items() if v[0] == "HOUSEHOLD")
            page.goto(server.origin + "/#" + key)
            page.wait_for_selector("#results:visible")
            check(page.evaluate("view.task_id") == row["task"], "terminal task")
            check("几何诊断" in page.inner_text("#source"), "unexpected source")
            summary = page.locator("#summary dd").all_inner_texts()
            check(page.locator("#summary dt").all_inner_texts() == labels and summary == expected,
                  "incorrect terminal labels")
            with page.expect_response("**/tasks/" + row["task"] + "/record") as response:
                page.click("#inspect")
            page.wait_for_selector("#record:visible")
            packet = response.value.json()
            check(packet == project(task.record(None, row["task"])), "replay contents")
            scores = page.locator("#scores dd").all_inner_texts()
            check(page.locator("#scores dt").all_inner_texts() == labels and scores == summary,
                  "incorrect replay labels")
            check(page.locator("#jump option").count() == row["replay_events"], "replay count")
            page.select_option("#jump", str(len(task.events) - 1))
            check(page.inner_text("#frame").startswith("#" + str(len(task.events)) + "　"), "last event")
            page.click("#live")
            page.wait_for_selector("#control:visible")
            check(not intents and not errors, "unexpected control request or page error")
            return dict(case=row["case"], task=row["task"], events=len(task.events),
                        quality=result["quality"], reason=result["quality_reason"],
                        summary=summary, replay=scores, control_requests=len(intents))
        finally:
            server.shutdown()
            thread.join()


def run(index_path, archive_path, revision):
    from playwright.sync_api import sync_playwright

    index = load(index_path)
    review(archive_path, index, revision)
    app = sha256((ROOT / "prototypes/a3/app.js").read_bytes()).hexdigest()
    # review() validated the captured bytes. Allow an LF or CRLF local Git checkout.
    check(app in revision_sources(revision)["prototypes/a3/app.js"], "page revision mismatch")
    with ZipFile(archive_path) as files, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        try:
            cases = [check_case(browser, row, json.loads(files.read(row["case"] + "/ledger.json")))
                     for row in index["rows"]]
            return dict(scope="offline rendering of recorded results", revision=revision,
                        batch=index["launch"]["batch"], edge=browser.version, app_sha256=app,
                        index_sha256=sha256(index_path.read_bytes()).hexdigest(),
                        archive_sha256=sha256(archive_path.read_bytes()).hexdigest(), cases=cases)
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.index, args.archive, args.revision), ensure_ascii=False, indent=2))
