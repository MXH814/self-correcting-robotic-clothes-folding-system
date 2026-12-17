"""Compare browser requests and read-only replays with the controller ledger (software cases)."""
import hashlib
import json
from time import monotonic
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from tests.a3_ui.browser import click, start, state, station


def run(browser, case):
    with station(browser, case) as (page, adapter, engine, traffic, server, _):
        responses = []
        page.on("response", lambda r: responses.append(r) if r.url.endswith("/intents") else None)
        began = monotonic()
        start(page)
        if case == "C":
            state(page, "等待协助")
            assert page.is_disabled("#TAKE_CONTROL")
            state(page, "任务失败")
            assert "超时" in page.inner_text("#hint") and not adapter.executed
        else:
            if case == "D":
                click(page, "PAUSE")
                click(page, "ASK_HELP")
                for _ in range(2):
                    for action in ("TAKE_CONTROL", "ADJUST", "RETURN"):
                        click(page, action)
                assert adapter.adjustments == 2
            if case == "B":
                state(page, "正在尝试恢复")
            state(page, "折叠流程已完成")
        task = page.evaluate("view.task_id")
        with page.expect_response(f"**/tasks/{task}/record") as loaded:
            click(page, "inspect")
        page.wait_for_selector("#record:visible")
        record = loaded.value.json()
        principal = next(iter(server.sessions.values()))[1]
        ledger = engine.record(principal, task)
        events = ledger["events"]
        assert record["result"] == ledger["result"]
        assert len(events) == len(record["events"]) == page.locator("#jump option").count()
        fields = ("task_id", "sequence_no", "utc", "event", "request_id", "state", "stop", "authority")
        for web, db in zip(record["events"], events):
            assert web["task_id"] == task and all(web.get(k) == db.get(k) for k in fields)
        requests = []
        for response in responses:
            sent, receipt = response.request.post_data_json, response.json()
            rid = sent["request_id"]
            assert response.ok and rid == receipt["request_id"]
            matches = [e for e in events if e.get("request_id") == rid]
            assert matches, sent["action"]
            requests.append([sent["action"], rid[:8], matches[0]["sequence_no"], matches[0]["utc"]])
        assert len(requests) == (9 if case == "D" else 1)
        assert len({row[1] for row in requests}) == len(requests)
        scores = page.locator("#scores dd").all_inner_texts()
        assert scores == [
            "任务失败" if case == "C" else "折叠流程已完成",
            "重新夹稳" if case == "B" else "无结论",
            "是" if case in "CD" else "否", "是" if case == "D" else "否",
            "未评估", "否" if case in "CD" else "待验证",
        ]
        before = len(traffic)
        page.locator("#seek").press("End")
        page.select_option("#jump", "1")
        page.wait_for_timeout(1100)
        assert not any(urlsplit(url).path.endswith("/intents") for _, url in traffic[before:])
        rows = [[e.get(k) for k in fields] for e in events]
        digest = hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
        return dict(case=case, task=task[:8], requests=requests, events=len(events), sha256=digest,
                    scores=scores,
                    elapsed_s=round(monotonic() - began, 2))


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        print(json.dumps(dict(browser=browser.version, cases=[run(browser, c) for c in "ACBD"]),
                         indent=2, ensure_ascii=False))
        browser.close()
