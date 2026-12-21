"""Headless smoke test for the optional studio. The device is a test double."""

import argparse
import tempfile
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

from a3.adapter.sleeve import PROFILE
from a3.core.guards import SCHEMA
from tools.simulation.a3.studio import ROOT, Studio
from tools.simulation.a3.studio_http import StudioHandler


def check(browser, site, directory):
    image = ROOT / "prototypes/a3/shirt-home.png"
    preview = directory / "media/preview.jpg"
    preview.parent.mkdir()
    preview.write_bytes(image.read_bytes())
    v = {
        "schema_version": SCHEMA,
        "source": "simulation",
        "method": "pad-contact/1",
        "state": "READY",
        "task_id": None,
        "stop": "CONFIRMED",
        "pending_stop": False,
        "profile_version": PROFILE.version,
        "allowed": ["START"],
        "sequence_no": 0,
        "authority": "NONE",
        "control_generation": 0,
        "result": {"quality": "NOT_ASSESSED"},
    }
    with site.gate:
        site.path, site.phase, site.choice, site.initialized = directory, "active", "B", True
        site.recordings = {}
        site.engine = Mock()
        site.engine.snapshot.return_value = {"view": v, "cursor": 0, "events": []}
        site.engine.submit.return_value = {"disposition": "QUEUED"}
        site.media = Mock(collecting=None, metrics=None)
        site.media.latest.return_value = (1, preview)
    page = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(5500)
    try:
        page.goto(site.origin + "/")
        page.wait_for_selector("#enter:enabled")
        assert page.is_hidden("#homeMenu") and not page.locator(".entry input, .entry select").count()
        for width, height in [(1366, 768), (1024, 560), (560, 320), (390, 844), (320, 568)]:
            page.set_viewport_size({"width": width, "height": height})
            page.click("#moreOptions")
            assert page.is_hidden("#preview")
            assert page.locator("#homeMenu input:enabled").count() == 3
            assert page.evaluate("""() => {
              const r = document.querySelector('#homeMenu').getBoundingClientRect();
              return r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight &&
                document.documentElement.scrollWidth <= innerWidth;
            }""")
            page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1366, "height": 768})
        for name in "ACB":
            page.click("#moreOptions")
            page.click(f'#sceneList input[value="{name}"]')
            assert page.is_hidden("#homeMenu")
            assert page.locator("#sceneList :checked").input_value() == name
        assert site.requests.empty()
        site.engine.submit.assert_not_called()
        page.click("#enter")
        page.wait_for_url("**/task")
        page.wait_for_selector("#START:enabled")
        assert "B · 滑脱重抓" not in page.inner_text("body") and "B · 滑脱重抓" not in page.title()
        assert page.inner_text("#state") == "准备就绪"
        assert page.is_visible("#cameraStop") and page.inner_text("#cameraStop") == "设备已停稳"
        assert page.is_hidden("#hint") and page.text_content("#hint") == ""
        home = page.get_by_role("button", name="返回首页", exact=True)
        assert home.is_visible() and home.locator("svg").is_visible()
        assert not home.inner_text().strip() and home.get_attribute("title") == "返回首页"
        assert page.is_hidden("#prep") and page.is_visible("#camera")
        for width, height in [(1366, 768), (1024, 560), (720, 400), (390, 844), (320, 568)]:
            page.set_viewport_size({"width": width, "height": height})
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            assert home.evaluate("""button => {
              const box = button.getBoundingClientRect();
              const logo = document.querySelector('#home').getBoundingClientRect();
              return box.left > innerWidth * .65 && box.right <= innerWidth &&
                     Math.abs(box.top + box.bottom - logo.top - logo.bottom) < 4;
            }"""), width
        page.set_viewport_size({"width": 1366, "height": 768})
        page.click("#expandCamera")
        page.wait_for_selector('#expandCamera[aria-pressed="true"]')
        assert page.is_visible("#START")
        site.engine.submit.assert_not_called()
        with page.expect_response("**/api/v1/intents") as response:
            page.click("#START")
        assert response.value.status == 202
        intent = site.engine.submit.call_args.args[0]
        assert intent["action"] == "START" and intent["payload"]["prepared"] is True
        with site.gate:
            v.update(
                task_id="a" * 32,
                request_id=intent["request_id"],
                state="RECOVERING",
                allowed=["TERMINATE"],
                stage="LEFT",
                sequence_no=1,
                authority="AUTO",
            )
            site.engine.heartbeat.return_value = {"ok": True}
        page.wait_for_selector("#state:text('正在重新抓取衣袖')")
        assert page.is_disabled("#chooseScene") and page.is_disabled("#home")
        assert page.get_attribute("#expandCamera", "aria-pressed") == "true"
        assert page.is_visible("#TERMINATE")
        page.click("#expandCamera")
        page.wait_for_selector('#expandCamera[aria-pressed="false"]')
        with site.gate:
            v.update(
                state="COMPLETED",
                sequence_no=2,
                allowed=[],
                authority="NONE",
                result={
                    "outcome": "COMPLETED",
                    "quality": "NOT_ASSESSED",
                    "quality_reason": "NO_REVIEW",
                    "local_recovery": "HELD",
                },
            )
        page.wait_for_selector("#hint:text('正在等待整件检查结果')")
        assert page.is_disabled("#chooseScene") and page.is_disabled("#inspect")
        with site.gate:
            site.measured = True
        page.wait_for_selector("#chooseScene:enabled")
        page.click("#outcomeDetails summary")
        assert "未评估" in page.inner_text("#outcomeDetails")
        home.click()
        page.wait_for_url(site.origin + "/")
        page.wait_for_selector("#enter:enabled")
        page.click("#moreOptions")
        assert page.locator("#sceneList :checked").input_value() == "B"
        assert site.engine.submit.call_count == 1
        assert not errors, errors
        print("Studio menu, camera, control lock and missing quality evidence OK")
    except Exception:
        print("Page errors:", errors)
        print(page.locator("body").inner_text()[:380])
        raise
    finally:
        page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as folder:
        browser = pw.chromium.launch(channel=args.channel)
        with patch.object(Studio, "worker", lambda self: None), Studio(0) as server:
            server.RequestHandlerClass = StudioHandler
            thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            try:
                check(browser, server, Path(folder))
            finally:
                server.shutdown()
                server.finish()
                browser.close()
