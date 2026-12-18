"""Optional browser acceptance and T13 local-clock measurements. Run from repo root."""
import argparse
import json
import math
import platform
import threading
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright

from a3.core.fixtures import REVIEWER
from a3.gateway.__main__ import FakeEngine
from a3.gateway.server import Gateway



@contextmanager
def station(browser, case):
    with FakeEngine(case) as engine, Gateway(engine) as server:
        adapter = engine.fixture
        engine.start()
        worker = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
        worker.start()
        page = browser.new_page(viewport={"width": 1280, "height": 860})
        errors, traffic = [], []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("request", lambda r: traffic.append((r.method, r.url.split("#")[0])))
        page.set_default_timeout(6500)
        # Observe click, receipt body and the first painted view with the matching request.
        page.add_init_script("""
          window.samples = [];
          let start;
          document.addEventListener('click', e=>{
            if (e.target.closest('#actions button')) start = performance.now();
          },true);
          const original = Response.prototype.json;
          Response.prototype.json = async function() {
            const packet = await original.call(this);
            if (this.url.endsWith('/intents') && packet.disposition === 'QUEUED') {
              samples.push({id:packet.request_id,start,ack_ms:performance.now()-start});
            }
            return packet;
          };
          new MutationObserver(()=>{
            const row = samples.at(-1);
            if (!row || row.seen || !document.querySelector('#ids')?.textContent.includes(row.id)) return;
            row.seen = true;
            row.state = document.querySelector('#state').textContent;
            requestAnimationFrame(()=>requestAnimationFrame(()=>row.visible_ms = performance.now()-row.start));
          }).observe(document,{subtree:true,childList:true});
        """)
        keys = list(server.keys)
        try:
            page.goto(server.origin+"/#"+keys[0])
            page.wait_for_selector("#enter")
            assert page.is_hidden("#START") and page.is_visible("#cover")
            page.click("#enter")
            button(page, "START")
            assert page.is_hidden("#cover") and not page.is_checked("#prepared")
            assert not any(url.endswith("/intents") for _, url in traffic)
            yield page, adapter, engine, traffic, server, keys
            assert not errors, errors
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        except Exception:
            print(page.locator("body").inner_text(), errors)
            raise
        finally:
            page.close()
            server.shutdown()
            worker.join()


def button(p, name):
    p.wait_for_selector("#"+name+":enabled")


def click(p, name):
    button(p, name)
    p.click("#"+name)


def start(p):
    p.check("#prepared")
    click(p, "START")


def state(p, text):
    p.wait_for_function("s=>document.querySelector('#state').textContent===s", arg=text)


def restart_from_completed(p, previous_task):
    """Hold the second START so the previous terminal view is still on screen."""
    button(p, "inspect")
    button(p, "past")
    held = []
    p.route("**/api/v1/intents", lambda route: held.append(route), times=1)
    with p.expect_request("**/api/v1/intents"):
        start(p)
    assert p.is_disabled("#past") and p.is_disabled("#inspect"), "replay enabled during START"
    p.evaluate("document.querySelector('#inspect').click()")
    assert p.is_visible("#control") and not p.is_visible("#history")
    held[0].continue_()
    click(p, "PAUSE")
    button(p, "RESUME")
    assert p.evaluate("view.task_id") != previous_task


def test_adjustment_permissions(browser):
    """Vary only the advertised capabilities. The real controller still accepts realign."""
    for label, adjustments in (("missing", None), ("empty", []), ("other", ["rotate"]),
                               ("malformed", "realign"), ("no_permission", ["realign"])):
        with station(browser, "A") as (p, adapter, engine, traffic, server, keys):
            def restrict_snapshot(route):
                response = route.fetch()
                packet = response.json()
                view = packet["view"]
                if view["state"] == "ASSISTING":
                    if adjustments is None:
                        view.pop("adjustments", None)
                    else:
                        view["adjustments"] = adjustments
                    if label == "no_permission":
                        view["allowed"] = [a for a in view["allowed"] if a != "ADJUST"]
                route.fulfill(response=response, json=packet)

            p.route("**/api/v1/snapshot?*", restrict_snapshot)
            start(p)
            click(p, "PAUSE")
            click(p, "ASK_HELP")
            click(p, "TAKE_CONTROL")
            button(p, "RETURN")
            assert p.is_disabled("#ADJUST"), label
            assert "无法调整" in p.inner_text("#hint"), label
            # Even a stale enabled button must not cause an unauthorized POST.
            before = len(traffic)
            p.evaluate("""async () => {
                const adjust = document.querySelector('#ADJUST');
                adjust.disabled = adjust.hidden = false;
                await act('ADJUST');
            }""")
            click(p, "RETURN")
            state(p, "折叠步骤已完成")
            assert sum(url.endswith("/intents") for _, url in traffic[before:]) == 1, label
            assert adapter.adjustments == 0, label
        print("adjustment", label, "OK")


def test_browser(browser, folder):
    for case in "ABCD":
        with station(browser, case) as (p, a, engine, traffic, server, keys):
            if case == "A":
                p.set_viewport_size({"width":390,"height":844})
                p.wait_for_function("()=>!document.querySelector('#example').paused")
                assert p.is_visible("#examplePanel") and p.is_hidden("#cameraPanel")
                click(p, "toggleExample")
                assert p.evaluate("document.querySelector('#example').paused")
                click(p, "toggleExample")
                assert not any(url.endswith("/intents") for _, url in traffic)
                assert p.evaluate("""()=>{
                  const packet={view,events:[],cursor,reset:false};
                  return !accept({...packet,cursor:cursor-1}) &&
                    accept({...packet,reset:true}) && events.length===0;
                }""")
                click(p, "START")
                p.wait_for_selector("#hint:text('准备检查未通过')")
                p.wait_for_selector("#prepError:visible")
                assert "请先勾选" in p.inner_text("#prepError")
                assert "核对配置" not in p.inner_text("#control")
                assert p.get_attribute("#prepared", "aria-invalid") == "true"
                p.check("#prepared")
                assert p.is_hidden("#prepError")
                assert "已勾选" in p.inner_text("#hint")
                assert p.evaluate("""() => {
                    const start = {...view,validation_origin:'START',stop:'REQUEST_ACCEPTED'};
                    return guidance(start).includes('启动请求') &&
                        !guidance({...start,validation_origin:'RETURN'}).includes('启动请求');
                }""")
                assert "未创建" in p.text_content("#ids")
                assert not a.executed
            start(p)
            if case == "A":
                click(p, "PAUSE")
                button(p, "RESUME")
                assert p.evaluate("document.querySelector('#example').paused")
                assert p.evaluate("""()=>{
                  const old={...view,sequence_no:view.sequence_no-1};
                  return !accept({view:old,events:[],cursor,reset:false});
                }""")
                p.reload()
                button(p, "RESUME")
                click(p, "RESUME")
                click(p, "TERMINATE")
                state(p, "任务已终止")
                assert sum(r[1].endswith("/intents") for r in traffic) == 5
                p.goto(server.origin+"/#"+keys[1])
                p.wait_for_selector("#maint:visible")
                assert not p.is_visible("#console")
                print("browser A OK")
                continue
            if case == "B":
                state(p, "正在重新抓取衣袖")
                if folder:
                    p.screenshot(path=str(folder/"recover.png"))
                state(p, "折叠步骤已完成")
                assert "重新夹稳" in p.inner_text("#resultNote")
                assert "未评估" not in p.inner_text("#control")
                assert p.is_hidden("#summary") and p.is_hidden("#events")
                p.click("#outcomeDetails summary")
                assert "重新夹稳" in p.inner_text("#summary") and "未评估" in p.inner_text("#summary")
                quality = "FAIL"
            if case == "C":
                state(p, "等待帮助")
                assert p.is_disabled("#TAKE_CONTROL")
                if folder:
                    p.screenshot(path=str(folder/"lock.png"))
                state(p, "未能完成折叠")
                assert "超时" in p.inner_text("#hint") and not a.executed
                quality = "PASS"
            if case == "D":
                p.set_viewport_size({"width":1366,"height":768})
                click(p, "PAUSE")
                click(p, "ASK_HELP")
                for i in range(2):
                    click(p, "TAKE_CONTROL")
                    with p.expect_request("**/api/v1/intents") as request:
                        click(p, "ADJUST")
                    assert request.value.post_data_json["payload"] == {"adjustment_id": "realign"}
                    click(p, "RETURN")
                    assert not p.is_visible("#ADJUST") or p.is_disabled("#ADJUST")
                    if i == 0:
                        button(p, "TAKE_CONTROL")
                        assert "重新接管" in p.inner_text("#hint")
                        if folder:
                            p.screenshot(path=str(folder/"return.png"),full_page=True)
                state(p, "折叠步骤已完成")
                assert a.adjustments == 2
                quality = "PASS"
            task = p.evaluate("view.task_id")
            # Offline annotator, deliberately inaccessible to the browser.
            engine.append_evaluation(REVIEWER, task, quality=quality, reason="FIXTURE", evidence_ref="test")
            click(p, "inspect")
            p.wait_for_selector("#record:visible")
            assert p.is_hidden("#scores") and p.is_hidden("#detail")
            assert p.is_hidden("#examplePanel") and p.evaluate("document.querySelector('#example').paused")
            assert ("不合格" if case == "B" else "合格") in p.inner_text("#recordNote")
            p.click("#reviewDetails summary")
            scores = p.inner_text("#scores")
            assert ("不合格" if case == "B" else "合格") in scores
            assert "否" == p.locator("#scores dd").last.inner_text()
            assert ("未能完成折叠" if case == "C" else "折叠步骤已完成") in scores
            before = len(traffic), len(a.sent)
            if case == "D":
                labels = p.locator("#jump option").all_text_contents()
                for text, expected in (("你已接管", 2), ("已收到调整请求", 2),
                                       ("已交还控制，正在检查", 2), ("交还检查未通过", 1),
                                       ("交还检查通过，已恢复自动折叠", 1)):
                    matches = [i for i, label in enumerate(labels) if label.endswith(text)]
                    assert len(matches) == expected, labels
                    p.select_option("#jump", str(matches[-1]))
                    assert text in p.inner_text("#frame")
                assert p.evaluate("eventLabel({event:'INTENT_ACCEPTED'})") == "已收到操作请求"
                p.set_viewport_size({"width":390,"height":844})
                assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            p.locator("#seek").press("End")
            p.select_option("#jump", "1")
            p.wait_for_timeout(1100)
            assert len(traffic) == before[0], traffic[before[0]:]
            # C can independently re-issue HALT after heartbeat expiry, even without HTTP.
            extra = [o["operation"] for o in a.sent[before[1]:]]
            assert not extra or (case == "C" and set(extra) == {"HALT"}), extra
            if extra:
                print("autonomous controller after C", extra)
            if case == "B":
                p.click("#archive summary")
                assert p.is_hidden("#cameraPanel") and p.is_hidden("#taskClip")
                p.wait_for_selector("#video[src^='blob:']")
                p.evaluate("async ()=>{const v=document.querySelector('#video'); v.muted=true; await v.play(); v.currentTime=15.25;}")
                p.wait_for_function("()=>document.querySelector('#video').currentTime>15.5")
                assert abs(p.evaluate("document.querySelector('#video').duration")-50.7)<0.1
                assert not any(m=="POST" for m,_ in traffic[before[0]:])
            with p.expect_download() as handle:
                click(p,"download")
            raw = handle.value.path().read_text()
            assert task not in raw and "request_id" not in raw and "device_session" not in raw
            if case == "D":
                click(p,"live")
                restart_from_completed(p, task)
                p.context.set_offline(True)
                p.wait_for_selector("#banner:text('冻结')")
                assert p.is_disabled("#RESUME")
                p.context.set_offline(False)
                p.wait_for_timeout(5300)
                p.goto(server.origin+"/#"+keys[0])
                click(p,"bind")
                button(p,"RESUME")
                state(p,"任务已暂停")
                click(p,"TERMINATE")
                state(p,"任务已终止")
                latest = p.evaluate("view.task_id")
                click(p, "past")
                p.wait_for_selector(".pastTask")
                rows = p.locator(".pastTask")
                assert rows.count() == 2
                assert "已终止" in rows.first.inner_text()
                assert "已完成" in rows.last.inner_text() and "有人接管" in rows.last.inner_text()
                before = len(traffic)
                p.click('[data-outcome="COMPLETED"]')
                p.wait_for_selector(".pastTask")
                assert rows.count() == 1
                rows.first.click()
                p.wait_for_selector("#record:visible")
                assert p.evaluate("recording.view.task_id") == task
                p.select_option("#jump", "5")
                click(p, "backToList")
                assert p.get_attribute('[data-outcome="COMPLETED"]', "aria-pressed") == "true"
                rows.first.click()
                p.wait_for_selector("#record:visible")
                assert p.input_value("#seek") == "5"
                click(p, "backToList")
                p.click('[data-outcome="FAILED"]')
                p.wait_for_selector("#emptyHistory:visible")
                p.fill("#task", latest)
                p.click("#query button")
                p.wait_for_selector("#record:visible")
                assert p.evaluate("recording.view.task_id") == latest
                assert not any(method == "POST" for method, _ in traffic[before:])
        print("browser",case,"OK")


def timings(browser, n):
    with station(browser,"A") as (p, a, engine, traffic, server, keys):
        labels = []
        for _ in range(n):
            start(p)
            labels.append("START")
            for action in ("PAUSE","ASK_HELP","TAKE_CONTROL","TERMINATE"):
                click(p,action)
                labels.append(action)
            button(p,"START")
            state(p,"任务已终止")
        p.wait_for_function("()=>samples.every(x=>x.visible_ms>0)")
        rows = p.evaluate("samples")
        assert len(rows) == 5*n == len({x["id"] for x in rows})
        expected = {"START":{"正在检查","正在折叠"}, "PAUSE":{"任务已暂停"},
                    "ASK_HELP":{"等待帮助"}, "TAKE_CONTROL":{"你已接管"}, "TERMINATE":{"任务已终止"}}
        data = []
        for action, row in zip(labels,rows):
            assert row["state"] in expected[action], row
            data.append([action,row["state"],round(row["ack_ms"],2),round(row["visible_ms"],2)])
        stats = {name:{str(q):sorted(x[i] for x in data)[math.ceil(len(data)*q/100)-1]
                       for q in (50,95,100)} for i,name in [(2,"ack_ms"),(3,"visible_ms")]}
        return dict(browser=browser.version, python=platform.python_version(),os=platform.system(),
                    source="synthetic",evaluation_eligible=False, n=len(data), stats=stats,
                    columns=["action","display","ack_ms","visible_ms"],rows=data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel",default="msedge")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--trials", type=int, default=20)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        test_browser(browser,args.out)
        test_adjustment_permissions(browser)
        if args.trials:
            results = timings(browser,args.trials)
            print(results["stats"],results["n"])
            if args.out:
                (args.out/"timing.json").write_text(json.dumps(results,ensure_ascii=False),encoding="utf8")
        browser.close()
