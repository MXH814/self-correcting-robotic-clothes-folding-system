"""Edge station checks. Use --out runs/... to capture the operator's view without IDs."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from .browser import button, click, state, station
from .fold_history import fixture

SIZES = [(1366, 768), (1920, 1080), (1280, 720), (390, 844)]


def fit(page, *controls):
    for w, h in SIZES:
        page.set_viewport_size({"width": w, "height": h})
        page.evaluate("scrollTo(0,0)")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (w, h)
        for selector in controls:
            assert page.locator(selector).evaluate("""el=>{
              const box=el.getBoundingClientRect();
              return box.height>0 && box.top>=0 && box.bottom<=innerHeight &&
                el.contains(document.elementFromPoint(box.x+box.width/2, box.y+box.height/2));
            }"""), (selector, w, h)
    page.set_viewport_size({"width": 1366, "height": 768})


def capture(page, folder, name):
    if folder:
        page.screenshot(path=folder/(name+".png"))


def operator(browser, folder):
    with station(browser, "D") as (p, _, _, traffic, *_):
        click(p, "home")
        fit(p, "#enter", "#homeSource")
        capture(p, folder, "entry")
        click(p, "enter")
        fit(p, "#source", "#state", "#START")
        slot = p.locator("#START").bounding_box()
        assert "示例录像" in p.inner_text("#exampleLabel")
        assert p.locator("#foldSteps [aria-current=step]").inner_text() == "来料确认"
        p.check("#prepared")
        p.dblclick("#START")
        button(p, "PAUSE")
        current = p.evaluate("view.task_id")
        p.reload()
        button(p, "PAUSE")
        assert current and p.evaluate("view.task_id") == current
        assert sum(url.endswith("/intents") for _, url in traffic) == 1
        fit(p, "#source", "#state", "#PAUSE", "#TERMINATE", "#consequence")
        assert p.locator("#PAUSE").bounding_box() == slot
        stop_slot = p.locator("#TERMINATE").bounding_box()
        assert stop_slot["x"]+stop_slot["width"] < slot["x"]
        assert p.locator("#feed").bounding_box()["width"] > p.locator("#inspector").bounding_box()["width"]
        assert p.locator("#foldSteps [aria-current=step]").count() == 1
        assert p.inner_text("#attemptCount") == str(p.evaluate("view.attempts"))
        capture(p, folder, "running")
        click(p, "home")
        fit(p, "#homeSource", "#state", "#PAUSE", "#TERMINATE", "#consequence")
        click(p, "PAUSE")
        button(p, "RESUME")
        click(p, "enter")
        state(p, "作业已暂停")
        assert "设备已停稳" in p.inner_text(".focus")
        assert p.locator("#RESUME").bounding_box() == slot
        assert p.locator("#TERMINATE").bounding_box() == stop_slot
        p.click("#technical summary")
        p.click("#parameters summary")
        assert p.locator("#TERMINATE").bounding_box() == stop_slot
        p.click("#technical summary")
        capture(p, folder, "paused")
        click(p, "ASK_HELP")
        button(p, "TAKE_CONTROL")
        fit(p, "#state", "#TAKE_CONTROL", "#TERMINATE")
        capture(p, folder, "help")
        click(p, "TERMINATE")
        button(p, "START")
        before = len(traffic)

        # The software gateway has no per-task camera; exercise both media responses
        # against a copy of this task's real event stream in the browser only.
        def archived(route):
            response = route.fetch()
            data = response.json()
            data["camera"] = True
            data["view"]["source"] = "simulation"
            route.fulfill(response=response, json=data)

        p.route("**/tasks/*/record", archived)
        code = 409
        p.route("**/tasks/*/video", lambda r: r.fulfill(status=code, json={}))
        click(p, "past")
        p.wait_for_selector(".pastTask")
        fit(p, "#source", ".pastTask")
        p.click(".pastTask")
        p.wait_for_selector("#clipNote:text('录像准备中')")
        code = 404
        click(p, "retryClip")
        p.wait_for_selector("#clipNote:text('本次无录像')")
        fit(p, "#seek", "#jump")
        p.click("#reviewDetails summary")
        assert p.locator("#scores dt:visible").all_inner_texts() == ["作业结果", "是否求助"]
        assert p.locator("#scores dd:visible").all_inner_texts() == ["作业已终止", "是"]
        p.click("#reviewDetails .expandResults")
        assert p.locator("#scores dd:visible").count() == 6
        pos = p.locator("#seek").bounding_box()
        p.mouse.move(pos["x"]+5, pos["y"]+pos["height"]/2)
        p.mouse.down()
        p.mouse.move(pos["x"]+pos["width"]*.75, pos["y"]+pos["height"]/2, steps=8)
        p.mouse.up()
        assert int(p.input_value("#seek")) > 0 and p.input_value("#seek") == p.input_value("#jump")
        assert p.evaluate("recording.view.task_id") == current
        assert not any(method == "POST" for method, _ in traffic[before:])
    print("D: layouts, single start, reload, home controls, history and 409/404 OK")


def preview_gate(browser, folder):
    with station(browser, "D") as (p, _, _, traffic, *_):
        # A decodable test pattern and simulated gateway. Never send a device order.
        pattern = p.locator("#home").screenshot()
        v = dict(p.evaluate("view"), source="simulation", task_scope="whole_garment",
                 task_id=None, state="READY", stop="CONFIRMED", pending_stop=False, allowed=["START"])
        packet = dict(view=v, events=[], cursor=0, reset=True, camera=True)
        response = {"status": 204}
        sent = []

        def intercept(route):
            sent.append(route.request.post_data_json)
            route.fulfill(json={"disposition": "QUEUED", "request_id": sent[-1]["request_id"]})

        p.route("**/api/v1/snapshot*", lambda r: r.fulfill(json=packet))
        p.route("**/api/v1/camera/latest", lambda r: r.fulfill(**response))
        p.route("**/api/v1/intents", intercept)

        def wait_camera():
            # Ensure the response was processed, including asynchronous image decoding.
            for _ in range(2):
                p.wait_for_event("response", predicate=lambda r: r.url.endswith("/camera/latest"))

        def blocked():
            assert p.is_disabled("#prepared") and not p.is_checked("#prepared")
            assert p.is_disabled("#START") or p.is_hidden("#START")
            p.evaluate("""()=>{
              const box = document.querySelector("#prepared"), start = document.querySelector("#START")
              box.disabled = start.disabled = start.hidden = false
              box.checked = true
              start.click()
              box.checked = false
              paint()
            }""")
            assert not sent and not any(u.endswith("/intents") for _, u in traffic)

        def image(task="preview", frame="0", body=pattern):
            return dict(status=200, content_type="image/png", body=body,
                        headers={"X-Task":task, "X-Frame":frame})

        p.reload()
        p.wait_for_selector("#landing #cameraState:text('等待画面')")
        click(p, "enter")
        p.wait_for_selector("#control #cameraState:text('等待画面')")
        wait_camera()
        blocked()
        fit(p, "#state", "#hint", "#prepared", "#START")
        capture(p, folder, "preview-wait")
        click(p, "home")
        fit(p, "#enter", "#cameraState")
        click(p, "enter")
        for response in (image("b"*32), image(frame=""), image(body=b"corrupt")):
            wait_camera()
            blocked()
        response = image()
        p.wait_for_selector("#cameraState:text('准备画面')")
        button(p, "prepared")
        assert p.is_disabled("#START") and not p.is_checked("#prepared")
        p.check("#prepared")
        button(p, "START")
        response = {"status": 204}
        wait_camera()
        assert p.is_checked("#prepared") and p.is_enabled("#START")
        response = image(frame="1")
        wait_camera()
        assert not p.is_checked("#prepared") and p.is_disabled("#START")
        p.check("#prepared")
        response = image(frame="2", body=b"invalid replacement")
        wait_camera()
        blocked()
        packet["camera"] = False
        p.wait_for_selector("#cameraPanel", state="hidden")
        blocked()
        packet["camera"] = True
        response = image()
        button(p, "prepared")
        assert not p.is_checked("#prepared")
        p.check("#prepared")
        v["allowed"] = []
        p.wait_for_selector("#START", state="hidden")
        blocked()
        v["allowed"] = ["START"]
        button(p, "prepared")
        assert not p.is_checked("#prepared")
        p.check("#prepared")
        with p.expect_request("**/api/v1/intents"):
            p.dblclick("#START")
        assert len(sent) == 1 and sent[0]["action"] == "START"
        assert sent[0]["payload"] == {"prepared": True, "profile_version": v["profile_version"]}
    print("Whole start: preview identity, decode, no change, consent and permission OK")


def home_results(browser, folder):
    with station(browser, "D") as (p, _, _, traffic, *_):
        # Stay on the overview for each transition. Use a real fixture for the
        # terminal measurements, without giving the UI any device connection.
        v = dict(p.evaluate("view"), source="simulation", task_scope="whole_garment",
                 task_id="a"*32, state="RUNNING", stage="LEFT", stop="CONFIRMED",
                 authority="AUTO", allowed=["PAUSE","TERMINATE"], pending_stop=False)
        packet = dict(view=v, events=[], cursor=0, reset=True, camera=False)
        p.route("**/api/v1/snapshot*", lambda r: r.fulfill(json=packet))
        p.route("**/api/v1/heartbeat", lambda r: r.fulfill(json={"ok": True}))
        pattern = p.locator("#home").screenshot()
        p.route("**/api/v1/camera/latest", lambda r: r.fulfill(
            status=200, content_type="image/png", body=pattern, headers={"X-Task":v["task_id"],"X-Frame":"1"}))
        packet["camera"] = True
        state(p, "正在折入左袖")
        p.wait_for_selector("#cameraState:text('实时')")
        click(p, "home")
        fit(p, "#state", "#PAUSE", "#TERMINATE")

        def visible(title, advice):
            state(p, title)
            p.wait_for_selector("#homeTask #state")
            assert advice in p.inner_text("#homeTask") and p.is_visible("#hint")
            assert p.is_hidden("#START") and p.is_hidden("#PAUSE") and p.is_hidden("#TERMINATE")
            assert ("可交接包装" in p.inner_text("#homeTask")) == (title == "整件检查合格")

        for grade, title, hint in (("FAIL", "整件检查未通过", "人工复核"), ("PASS", "整件检查合格", "可交接包装"),
                                   ("NOT_ASSESSED", "整件质量未评估", "未取得")):
            with TemporaryDirectory() as tmp:
                archive, measurement = fixture(Path(tmp), grade)
                result = archive.view["result"]
                v.update(archive.view, task_scope="whole_garment", fold_sampling=True, fold_metrics=None,
                         result=dict(result, quality_reason="NO_REVIEW", quality="NOT_ASSESSED"))
                visible("折叠完成，正在检查成品", "等待测量")
                v.update(fold_sampling=False, result=result,
                         fold_metrics=None if grade == "NOT_ASSESSED" else measurement.values)
                visible(title, hint)
                if grade == "FAIL":
                    assert "袖口偏差" in p.inner_text("#homeTask")
                    p.wait_for_selector("#overview #cameraState:text('最后画面')")
                    fit(p, "#homeTask #state", "#hint", "#enter")
                    # The test image is a UI crop. Never publish it as live imagery.
                    packet["camera"] = False
                    p.wait_for_selector("#cameraPanel", state="hidden")
                fit(p, "#homeTask #state", "#hint", "#enter")
                capture(p, folder, "home-"+grade.lower())
        for outcome, title in (("TERMINATED","作业已终止"), ("FAILED","作业未完成")):
            v.update(state=outcome, reason_code="USER_TERMINATED" if outcome=="TERMINATED" else "TIME_EXHAUSTED",
                     result=dict(v["result"], outcome=outcome))
            visible(title, "整件质量未评估")
            assert "作业记录" in p.inner_text("#hint")
        v.update(stop="UNCONFIRMED", reason_code="REST_TIMEOUT")
        visible("尚未确认停稳，请勿触碰衣物", "停稳确认超时")
        click(p, "enter")
        assert p.is_visible("#control #state") and p.is_hidden("#landing")
        assert not any(url.endswith("/intents") for _, url in traffic)
    print("Overview: sampling, pass, fail, no assessment, abort and unconfirmed stop OK")


def signals(browser, folder):
    with station(browser, "D") as (p, _, _, traffic, *_):
        # A tiny UI crop serves as a test pattern, never as a production frame.
        pattern = p.locator("#home").screenshot()
        v = dict(p.evaluate("view"), source="simulation", task_scope="whole_garment",
                 task_id="a"*32, state="RUNNING", stage="LEFT", stop="CONFIRMED",
                 authority="AUTO", allowed=["PAUSE", "TERMINATE"], pending_stop=False)
        packet = dict(view=v, events=[], cursor=0, reset=True, camera=True)
        p.route("**/api/v1/snapshot*", lambda r: r.fulfill(json=packet))
        p.route("**/api/v1/heartbeat", lambda r: r.fulfill(json={"ok": True}))
        response = {"status": 204}
        p.route("**/api/v1/camera/latest", lambda r: r.fulfill(**response))
        p.wait_for_selector("#cameraState:text('等待画面')")
        fit(p, "#state", "#source", "#PAUSE", "#TERMINATE")
        state(p, "正在折入左袖")
        assert p.is_hidden("#cameraStop")

        def send(task, frame):
            response.update(status=200, headers={"X-Task": task, "X-Frame": frame},
                            content_type="image/png", body=pattern)

        send(v["task_id"], "1")
        p.wait_for_selector("#cameraState:text('实时')")
        response = {"status": 204}
        p.wait_for_selector("#cameraState:text('画面暂未更新')")
        assert "1" in p.text_content("#cameraFrame") and p.is_hidden("#examplePanel")
        assert p.is_enabled("#PAUSE") and p.is_enabled("#TERMINATE")
        old = v["task_id"]
        v.update(task_id="b"*32, stage="RIGHT")
        state(p, "正在折入右袖")
        send(old, "2")
        for _ in range(2):
            p.wait_for_event("response", predicate=lambda r: r.url.endswith("camera/latest") and r.status == 200)
        assert p.text_content("#cameraFrame") == "" and p.inner_text("#cameraState") == "等待画面"
        send(v["task_id"], "3")
        p.wait_for_selector("#cameraState:text('实时')")
        assert "3" in p.text_content("#cameraFrame")
        v.update(state="RECOVERING")
        for cause, title in (("RECOVERY_ACCEPTED", "正在检查抓持情况"),
                             ("EXECUTING_RECOVERY", "正在重新抓取衣袖"),
                             ("HOLD_CHECK_PENDING", "正在复查抓持")):
            v.update(reason_code=cause)
            state(p, title)
            assert "已重新夹稳" not in p.inner_text("#hint")
        v.update(state="WAITING_ASSISTANCE", reason_code="GRASP_SENSOR_UNAVAILABLE",
                 allowed=["TERMINATE"], stop="STOPPING", pending_stop=True)
        state(p, "正在确认停稳")
        assert p.is_hidden("#TAKE_CONTROL")
        v.update(stop="CONFIRMED", pending_stop=False)
        state(p, "需要协助")
        assert "缺少抓持检测输入" in p.inner_text("#hint") and p.is_hidden("#TAKE_CONTROL")
        fit(p, "#state", "#TERMINATE")
        v.update(reason_code="ADAPTER_DISCONNECTED", stop="UNCONFIRMED")
        state(p, "设备连接中断")
        assert p.is_hidden("#TERMINATE")
        packet["camera"] = False
        v.update(state="COMPLETED", stage="FINISH", reason_code="DR03_AND_REST",
                 stop="CONFIRMED", allowed=[], fold_sampling=True, authority="NONE",
                 result=dict(outcome="COMPLETED", quality_reason="NO_REVIEW", quality="NOT_ASSESSED",
                             local_recovery=None, help_requested=False, manual=False))
        state(p, "折叠完成，正在检查成品")
        assert "可交接包装" not in p.inner_text(".focus") and p.is_disabled("#past")
        v.update(fold_sampling=False)
        state(p, "整件质量未评估")
        assert "未取得" in p.inner_text("#hint") and p.is_hidden("#measurePlot")
        v["result"].update(quality="FAIL", quality_reason="SIMULATION_L01_L08")
        state(p, "整件检查未通过")
        assert "人工复核" in p.inner_text("#hint") and "明细暂不可用" in p.inner_text("#hint")
        assert p.is_hidden("#measurePlot")
        v["result"].update(quality="PASS")
        v.update(pending_stop=True)
        state(p, "正在确认停稳")
        capture(p, folder, "stop")
        assert "可交接包装" not in p.inner_text(".focus")
        v.update(pending_stop=False)
        state(p, "整件检查合格")
        assert "可交接包装" in p.inner_text(".focus")
        # Matched grade and metrics from temporary SQLite fixtures. No camera footage.
        for grade, title in (("PASS", "整件检查合格"), ("FAIL", "整件检查未通过")):
            with TemporaryDirectory() as folder_path:
                archive, measurement = fixture(Path(folder_path), grade)
                v.update(archive.view, task_scope="whole_garment", fold_metrics=measurement.values)
                state(p, title)
                p.wait_for_function("()=>document.querySelector('#foldSummary').textContent.includes('25 次采样')")
                assert p.is_visible("#measurePlot") and p.locator("#bars .track").count() == 5
                assert p.locator('#bars [data-fail="true"]').count() == (grade == "FAIL")
                if grade == "PASS":
                    p.click("#outcomeDetails summary")
                else:
                    assert "袖口偏差" in p.inner_text("#hint") and "可交接包装" not in p.inner_text(".focus")
                fit(p, "#source", "#state", "#inspect")
                capture(p, folder, "quality" if grade == "PASS" else "review")
        assert not any(url.endswith("/intents") for _, url in traffic)
    print("Frames: first, gap, stale, restored. Recovery, assistance, disconnect, quality gates OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as pw:
        edge = pw.chromium.launch(channel="msedge")
        print("Edge", edge.version)
        operator(edge, args.out)
        signals(edge, args.out)
        preview_gate(edge, args.out)
        home_results(edge, args.out)
        edge.close()
