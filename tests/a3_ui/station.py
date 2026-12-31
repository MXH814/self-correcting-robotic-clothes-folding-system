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


def running_layout(browser, folder, running):
    # Resize a copy of the actual D snapshot on a separate page. No live
    # controller is waiting for this viewport sweep to finish before PAUSE.
    with station(browser, "D") as (p, _, _, traffic, *_):
        p.set_viewport_size({"width": 1366, "height": 768})
        slot = p.locator("#START").bounding_box()
        packet = dict(view=running, events=[], cursor=0, reset=True, camera=False)
        p.route("**/api/v1/snapshot*", lambda r: r.fulfill(json=packet))
        p.route("**/api/v1/heartbeat", lambda r: r.fulfill(json={"ok": True}))
        button(p, "PAUSE")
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
        assert p.evaluate("view.task_id") == running["task_id"]
        assert p.evaluate("view.state") == "RUNNING"
        assert not any(url.endswith("/intents") for _, url in traffic)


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
        running = p.evaluate("view")
        assert running["state"] == "RUNNING"
        current = running["task_id"]
        p.reload()
        button(p, "PAUSE")
        assert current and p.evaluate("view.task_id") == current
        assert sum(url.endswith("/intents") for _, url in traffic) == 1
        stop_slot = p.locator("#TERMINATE").bounding_box()
        click(p, "home")
        click(p, "PAUSE")
        button(p, "RESUME")
        click(p, "enter")
        state(p, "作业已暂停")
        assert "设备已停稳" in p.inner_text(".focus")
        assert "复查" in p.inner_text("#hint") and p.is_hidden("#waitForRest")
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
    running_layout(browser, folder, running)
    print("D: fixed running layouts, single start, reload, home controls, history and 409/404 OK")


def preview_gate(browser, folder):
    """Inject media in Edge only. No intent is forwarded to a controller."""
    with station(browser, "D") as (p, _, _, traffic, server, keys):
        p.set_viewport_size({"width": 1366, "height": 768})
        # An existing Z3 example frame is a decode fixture, not workstation evidence.
        p.wait_for_function("()=>document.querySelector('#example').readyState >= 2")
        image = p.locator(".exampleCrop").screenshot()
        v = dict(p.evaluate("view"), source="simulation", task_scope="whole_garment",
                 task_id=None, profile_version="shirt-1", state="READY", stop="CONFIRMED", allowed=["START"])
        # Stop the demo poll before installing routes for a new workstation session.
        p.goto("about:blank")
        packet = dict(view=v, events=[], cursor=0, reset=True, camera=True)
        response = {"status": 204}
        sent = []

        def intercept(route):
            sent.append(route.request.post_data_json)
            route.fulfill(json={"ok": True, "disposition": "QUEUED"})

        def frame(task, data, index="0"):
            return dict(status=200, headers={"X-Task": task, "X-Frame": index},
                        content_type="image/png", body=data)

        def wait_reads():
            for _ in range(2):
                p.wait_for_event("response", predicate=lambda r: r.url.endswith("/camera/latest"))

        def preview_alpha():
            return p.evaluate("document.querySelector('#camera').getContext('2d').getImageData(5,5,1,1).data[3]")

        def blocked():
            assert p.is_disabled("#prepared") and not p.is_checked("#prepared")
            assert p.is_disabled("#START")
            # A stale enabled DOM control must not bypass the send-time guard.
            p.evaluate("""()=>{
              const b=document.querySelector('#START'), c=document.querySelector('#prepared');
              b.disabled=false; c.checked=true; b.click(); c.checked=false; b.disabled=true;
            }""")
            assert not sent

        p.route("**/api/v1/snapshot*", lambda r: r.fulfill(json=packet))
        p.route("**/api/v1/camera/latest", lambda r: r.fulfill(**response))
        p.route("**/api/v1/intents", intercept)
        p.goto(server.origin+"/#"+keys[0])
        p.wait_for_selector("#enter:visible")
        click(p, "enter")
        state(p, "等待准备画面")
        wait_reads()
        blocked()
        capture(p, folder, "preview-wait")
        for response in (frame("old-task", image), frame("preview", b"bad image"), frame("preview", image, "")):
            wait_reads()
            blocked()
        response = frame("preview", image)
        button(p, "prepared")
        assert preview_alpha() == 255
        assert p.is_disabled("#START") and not p.is_checked("#prepared")
        capture(p, folder, "preview-ready")
        p.check("#prepared")
        button(p, "START")
        response = {"status": 204}
        wait_reads()
        assert p.is_checked("#prepared") and p.is_enabled("#START")

        # Hold the next decode open so a previous confirmation cannot win a race with frame 1.
        p.evaluate("""()=>{
          const decode = window.createImageBitmap;
          window.createImageBitmap = async (...args)=>{
            window.createImageBitmap = decode;
            await new Promise(resolve=>{ window.releasePreview = resolve; });
            return decode(...args);
          };
        }""")
        response = frame("preview", image, "1")
        p.wait_for_function("()=>typeof window.releasePreview === 'function'")
        response = {"status": 204}
        try:
            blocked()
            assert preview_alpha() == 0
        finally:
            p.evaluate("()=>{ window.releasePreview(); delete window.releasePreview; }")
        button(p, "prepared")
        assert preview_alpha() == 255 and not p.is_checked("#prepared") and p.is_disabled("#START")
        p.check("#prepared")
        button(p, "START")

        response = frame("old-task", image)
        wait_reads()
        blocked()
        response = frame("preview", image)
        button(p, "prepared")
        p.check("#prepared")
        response = frame("preview", b"bad image")
        wait_reads()
        blocked()
        packet["camera"] = False
        p.wait_for_selector("#cameraPanel", state="hidden")
        blocked()
        packet["camera"] = True
        response = frame("preview", image)
        button(p, "prepared")
        assert not p.is_checked("#prepared")
        p.check("#prepared")
        v.update(allowed=[])
        p.wait_for_selector("#START", state="hidden")
        assert not p.is_checked("#prepared")
        v.update(allowed=["START"])
        button(p, "prepared")
        assert p.is_disabled("#START")
        p.check("#prepared")
        button(p, "START")

        # The new profile can reuse frame number 0, but never the previous confirmation.
        response = {"status": 204}
        v.update(profile_version="shirt-2")
        p.wait_for_function("()=>view.profile_version === 'shirt-2'")
        wait_reads()
        blocked()
        assert preview_alpha() == 0
        response = frame("preview", image)
        button(p, "prepared")
        assert preview_alpha() == 255 and not p.is_checked("#prepared") and p.is_disabled("#START")
        p.check("#prepared")
        click(p, "START")
        p.wait_for_function("()=>!busy")
        assert len(sent) == 1 and sent[0]["action"] == "START"
        assert sent[0]["payload"] == {"prepared": True, "profile_version": "shirt-2"}
        assert sum(url.endswith("/intents") for _, url in traffic) == 1
    print("Preview: missing, stale, invalid, static 204, delayed decode, profile switch, "
          "re-confirmation, permission and single start OK")


def overview_results(browser, folder):
    """Stay on the overview through sampling, grading, and an interrupted run."""
    with station(browser, "D") as (p, _, _, traffic, *_):
        p.set_viewport_size({"width": 1366, "height": 768})
        p.wait_for_function("()=>document.querySelector('#example').readyState >= 2")
        image = p.locator(".exampleCrop").screenshot()
        v = dict(p.evaluate("view"), source="simulation", task_scope="whole_garment",
                 task_id="a"*32, state="RUNNING", stage="LEFT", authority="AUTO",
                 stop="CONFIRMED", allowed=["PAUSE", "TERMINATE"], pending_stop=False)
        packet = dict(view=v, events=[], cursor=0, reset=True, camera=True)
        p.route("**/api/v1/snapshot*", lambda r: r.fulfill(json=packet))
        p.route("**/api/v1/heartbeat", lambda r: r.fulfill(json={"ok": True}))
        p.route("**/api/v1/camera/latest", lambda r: r.fulfill(status=200, content_type="image/png",
                headers={"X-Task": v["task_id"], "X-Frame": "1"}, body=image))
        p.wait_for_selector("#cameraState:text('实时')")
        click(p, "home")
        fit(p, "#homeTask #PAUSE", "#homeTask #TERMINATE")
        for grade, title, note in (("PASS", "质检合格，可交包装", "请将本件交给包装工序"),
                                   ("FAIL", "质检未通过，禁止交包装", "袖口偏差"),
                                   ("NOT_ASSESSED", "质量未确认，暂缓交包装", "未取得")):
            with TemporaryDirectory() as root:
                archive, measurement = fixture(Path(root), grade)
            v.update(archive.view, task_scope="whole_garment", fold_metrics=None, fold_sampling=True,
                     result=dict(archive.view["result"], quality="NOT_ASSESSED", quality_reason="NO_REVIEW"))
            state(p, "折叠完成，正在检查成品")
            assert p.is_visible("#homeTask #state") and "可交包装" not in p.inner_text("#homeTask")
            v.update(fold_sampling=False, result=archive.view["result"],
                     fold_metrics=measurement.values if grade != "NOT_ASSESSED" else None)
            state(p, title)
            assert note in p.inner_text("#homeTask") and p.inner_text("#enter") == "查看作业结果"
            assert p.is_hidden("#infeed") and "整件质量" in p.text_content("#homeResult")
            if grade != "PASS":
                assert "人工复核" in p.inner_text("#hint") and "可交包装" not in p.inner_text("#homeTask")
            fit(p, "#homeTask #state", "#homeTask #hint", "#enter")
            capture(p, folder, "overview-"+grade.lower())
        v.update(state="FAILED", reason_code="PROCESS_INTERRUPTED", fold_metrics=None,
                 result=dict(v["result"], outcome="FAILED", terminal_reason="PROCESS_INTERRUPTED"))
        state(p, "作业未完成")
        assert "运行中断" in p.inner_text("#homeTask") and p.is_hidden("#START")
        capture(p, folder, "overview-interrupt")
        click(p, "showGuide")
        assert p.is_visible("#placement") and p.is_visible("#homeTask #state")
        click(p, "backToIntro")
        click(p, "enter")
        assert p.is_visible("#control #state") and "运行中断" in p.inner_text("#hint")
        assert not any(url.endswith("/intents") for _, url in traffic)
    print("Overview: sampling, pass, fail, unassessed and interrupted without new intents OK")


def conveyor_status(browser, folder):
    """The arms may already be stationary while the pallet is in motion."""
    with station(browser, "D") as (p, _, _, traffic, *_):
        with TemporaryDirectory() as root:
            archive, measurement = fixture(Path(root), "PASS")
        v = dict(p.evaluate("view"), **archive.view)
        v.update(task_scope="whole_garment", transfer="OUTFEED", fold_metrics=measurement.values)
        event = dict(event="REST_CONFIRMED", event_cursor=1, sequence_no=1, task_id=v["task_id"],
                     utc="2026-12-31T09:20:40+00:00")
        packet = dict(view=v, events=[event], cursor=1, reset=True, camera=True)
        p.route("**/api/v1/snapshot*", lambda r: r.fulfill(json=packet))
        p.route("**/api/v1/camera/latest", lambda r: r.fulfill(status=204))

        def transporting():
            state(p, "正在送往包装工位")
            for target in ("#facts", "#events", "#homeTask", "#control"):
                text = p.text_content(target)
                assert not any(s in text for s in ("设备已停稳", "已确认停稳", "可交包装", "允许取件")), text
            assert "双臂已停稳，载板输送中" in p.text_content("#facts")
            assert p.is_hidden("#cameraStop") and p.is_disabled("#inspect") and p.is_disabled("#past")

        transporting()
        click(p, "home")
        p.wait_for_selector("#homeResult")
        transporting()
        assert "双臂已停稳，载板输送中" in p.inner_text("#homeFacts")
        capture(p, folder, "overview-outfeed")
        click(p, "enter")
        p.wait_for_selector("#control #state")
        transporting()
        v.update(transfer="DELIVERED")
        state(p, "已送至包装工位")
        assert p.inner_text("#cameraStop") == "设备已停稳" and p.is_enabled("#inspect")
        click(p, "home")
        assert "已确认停稳" in p.inner_text("#homeFacts")
        click(p, "enter")
        passed = v["result"]
        v.update(transfer="INSPECTING", review_pending=True, fold_metrics=None,
                 result=dict(passed, quality="NOT_ASSESSED", quality_reason="NO_REVIEW"))
        state(p, "折叠完成，正在检查成品")
        assert p.is_disabled("#inspect") and p.is_disabled("#past")
        assert "请等待测量结果" in p.inner_text("#hint")
        assert "正在等待测量结果" in p.text_content("#foldSummary")
        assert "等待测量结果" in p.text_content("#summary")
        assert "人工复核" not in p.text_content("#control")
        v.update(fold_sampling=True)
        p.locator("#foldSummary").filter(has_text="正在采集").wait_for(state="attached")
        assert "请等待测量结果" in p.inner_text("#hint")
        v.update(transfer="OUTFEED", review_pending=False, fold_sampling=False,
                 result=passed, fold_metrics=measurement.values)
        transporting()
        assert "25 次采样" in p.text_content("#foldSummary")
        v.update(transfer=None, fold_metrics=None,
                 result=dict(passed, quality="NOT_ASSESSED", quality_reason="NO_REVIEW"))
        state(p, "质量未确认，暂缓交包装")
        assert "请交人工复核" in p.inner_text("#hint")
        assert "未评估" in p.text_content("#foldSummary")
        assert p.is_enabled("#inspect") and p.is_enabled("#past")
        # Repainting the generic stepper must preserve automatic docking.
        assert p.evaluate("""() => {
          const first = document.querySelector('[data-step="shirt"] span');
          window.autoFold = {};
          paintFold({...view, state:'READY', task_id:null});
          const auto = first.textContent;
          delete window.autoFold;
          paintFold(view);
          return [auto, first.textContent];
        }""") == ["进料停靠", "来料确认"]
        assert not any(url.endswith("/intents") for _, url in traffic)
    print("Conveyor: moving pallet, overview, delivery and unassessed replay OK")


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
        def event(n, kind, task=None, state="RUNNING"):
            return dict(task_id=task or v["task_id"], event_cursor=n, event=kind,
                        utc="2026-12-31T00:00:00Z", state=state)

        # C: the first RUNNING / LEFT snapshot precedes any movement.
        state(p, "正在核对抓持信号")
        assert p.is_enabled("#PAUSE") and p.is_enabled("#TERMINATE")
        assert "尚未派发折叠动作" in p.text_content("#facts")
        fit(p, "#state", "#source", "#PAUSE", "#TERMINATE")
        capture(p, folder, "pre-dispatch")
        v.update(state="WAITING_ASSISTANCE", reason_code="GRASP_SENSOR_UNAVAILABLE",
                 allowed=["TERMINATE"], pending_stop=True, stop="REQUEST_ACCEPTED")
        state(p, "已请求停止")
        v.update(stop="STOPPING")
        state(p, "正在确认停稳")
        v.update(stop="CONFIRMED", pending_stop=False)
        state(p, "需要协助")
        assert "缺少抓持检测输入" in p.inner_text("#hint") and p.is_hidden("#TAKE_CONTROL")
        assert p.inner_text("#foldSteps [aria-current=step]") == "核对抓持信号"
        capture(p, folder, "missing-signal")

        v.update(task_id="c"*32, state="RUNNING", reason_code=None, allowed=["PAUSE", "TERMINATE"])
        packet.update(events=[event(1, "ORDER_ACCEPTED"), event(2, "DISPATCH_PREPARED"),
                              event(3, "ORDER_SENT", state="ASSISTING")], cursor=3, reset=False)
        state(p, "正在核对抓持信号")
        assert p.inner_text("#foldSteps [aria-current=step]") == "核对抓持信号"
        # The first order may already be outside the five visible event rows.
        packet.update(events=[event(4, "ORDER_SENT")]+[event(i, "OBSERVATION") for i in range(5, 11)],
                      cursor=10)
        state(p, "正在折入左袖")
        assert p.inner_text("#foldSteps [aria-current=step]") == "折入左袖"
        packet.update(events=[])
        assert p.is_hidden("#cameraStop")

        v.update(state="PAUSED", reason_code="USER_PAUSE", stop="STOPPING",
                 pending_stop=True, allowed=["TERMINATE"])
        state(p, "已收到暂停请求，正在确认停稳")
        assert p.is_disabled("#waitForRest") and p.is_hidden("#RESUME")
        fit(p, "#waitForRest", "#TERMINATE", "#hint")
        capture(p, folder, "pausing")
        v.update(stop="CONFIRMED", pending_stop=False, allowed=["TERMINATE","RESUME"])
        state(p, "作业已暂停")
        assert p.is_hidden("#waitForRest") and p.is_enabled("#RESUME")
        assert "仿真不支持人工调整" in p.inner_text("#hint")
        v.update(state="RUNNING", reason_code=None, allowed=["PAUSE","TERMINATE"])
        state(p, "正在折入左袖")

        def send(task, frame):
            response.update(status=200, headers={"X-Task": task, "X-Frame": frame},
                            content_type="image/png", body=pattern)

        send(v["task_id"], "1")
        p.wait_for_selector("#cameraState:text('实时')")
        response = {"status": 204}
        p.wait_for_selector("#cameraState:text('画面暂未更新')")
        assert p.is_enabled("#PAUSE") and p.is_enabled("#TERMINATE")
        assert "1" in p.text_content("#cameraFrame") and p.is_hidden("#examplePanel")
        old = v["task_id"]
        v.update(task_id="b"*32, stage="RIGHT")
        packet.update(events=[event(11, "ORDER_SENT", old)], cursor=11)
        state(p, "正在核对抓持信号")
        # A reload with a long task history returns a cursor reset and no events.
        def record(route):
            packet.update(reset=False)
            route.fulfill(json=dict(view=v, read_only=True, events=[event(12, "ORDER_SENT")]))
        p.route("**/api/v1/tasks/*/record", record)
        packet.update(events=[], cursor=300, reset=True)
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
        assert "不支持人工调整" in p.inner_text("#hint")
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
        assert "可交包装" not in p.inner_text(".focus") and p.is_disabled("#past")
        v.update(fold_sampling=False)
        state(p, "质量未确认，暂缓交包装")
        assert "未取得" in p.inner_text("#hint") and p.is_hidden("#measurePlot")
        v["result"].update(quality="FAIL", quality_reason="SIMULATION_L01_L08")
        state(p, "质检未通过，禁止交包装")
        assert "人工复核" in p.inner_text("#hint") and "明细暂不可用" in p.inner_text("#hint")
        assert p.is_hidden("#measurePlot")
        v["result"].update(quality="PASS")
        v.update(pending_stop=True)
        state(p, "正在确认停稳")
        capture(p, folder, "stop")
        assert "可交包装" not in p.inner_text(".focus")
        v.update(pending_stop=False, stop="NOT_REQUESTED")
        state(p, "质检合格，等待停稳确认")
        assert "交给包装" not in p.inner_text("#hint")
        v.update(stop="CONFIRMED")
        state(p, "质检合格，可交包装")
        assert "可交包装" in p.inner_text(".focus")
        # Matched grade and metrics from temporary SQLite fixtures. No camera footage.
        for grade, title in (("PASS", "质检合格，可交包装"), ("FAIL", "质检未通过，禁止交包装")):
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
                    assert "9.00%，上限 8%，超出 1 个百分点" in p.inner_text("#foldSummary")
                    assert p.locator('#bars [data-fail="true"] span').all_text_contents() == [
                        "袖口偏差", "9.00%", "8%", "1 个百分点"]
                    assert "袖口偏差" in p.inner_text("#hint") and "可交包装" not in p.inner_text(".focus")
                fit(p, "#source", "#state", "#inspect", "#bars")
                assert p.evaluate("excess(.08001,.08)") == "不足 0.01 个百分点"
                capture(p, folder, "quality" if grade == "PASS" else "review")

        metrics = v["fold_metrics"]
        metrics.update(reasons=["step"], worst=dict(metrics["worst"], sleeve=.06, step=.0101))
        for measured, label in ((.0101, "0.01"), (.01009, "不足 0.01")):
            metrics["worst"]["step"] = measured
            p.wait_for_function("s=>document.querySelector('#foldSummary').textContent.includes(s)",
                                arg=f"相邻帧位移 1.01%，上限 1%，超出 {label} 个百分点")
            assert p.locator('#bars [data-fail="true"] span').all_text_contents() == [
                "相邻帧位移", "1.01%", "1%", label+" 个百分点"]
            assert "禁止交包装" in p.inner_text("#state")
            if measured == .0101:
                capture(p, folder, "threshold")
        assert p.evaluate("""Object.values(limits).every(limit=>{
            const boundary=Number((limit+.0001).toFixed(4));
            return excess(boundary,limit)==="0.01 个百分点" &&
                   excess(boundary-1e-12,limit)==="不足 0.01 个百分点";
        })""")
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
        preview_gate(edge, args.out)
        overview_results(edge, args.out)
        conveyor_status(edge, args.out)
        signals(edge, args.out)
        edge.close()
