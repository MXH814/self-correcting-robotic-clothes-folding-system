"""Smoke the actual composition root and retain only publishable A3 synthetic data."""
import json
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright


def run(out):
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            port = sock.getsockname()[1]
        db = str(Path(tmp)/"trace.sqlite3")
        proc = subprocess.Popen([sys.executable,"-m","a3.run","--serve","--case","B",
                                 "--port",str(port),"--db",db],stdout=subprocess.PIPE,
                                text=True)
        try:
            link = proc.stdout.readline().strip().split()[-1]
            browser = pw.chromium.launch(channel="msedge")
            page = browser.new_page()
            page.set_default_timeout(12000)
            attempts = []
            page.on("request",lambda r: attempts.append(r.post_data_json)
                    if r.url.endswith("/intents") else None)
            page.goto(link)
            page.click("#enter")
            assert not attempts
            for first in (True,False):
                if not first:
                    page.check("#prepared")
                page.click("#START")
                if first:
                    page.wait_for_selector("#hint:text('准备检查未通过')")
                    denied = page.evaluate("view")
                    assert not denied["task_id"] and denied["request_id"] == attempts[0]["request_id"]
                else:
                    page.wait_for_selector("#state:text('折叠步骤已完成')")
            current = page.evaluate("view")
            page.click("#inspect")
            page.wait_for_selector("#record:visible")
            record = page.evaluate("recording")
            assert current["task_id"] == record["view"]["task_id"]
            assert attempts[1]["request_id"] == record["events"][0]["request_id"]
            assert all(e["task_id"]==current["task_id"] for e in record["events"])
            assert current["result"]["local_recovery"] == "HELD"
            assert len(attempts)==2
            events = [e for e in record["events"] if e["event"] in
                      ("VALIDATION_ACCEPTED","HALT_REQUESTED","HALT_ACK","REST_CONFIRMED",
                       "ORDER_ACCEPTED","DISPATCH_PREPARED","ORDER_SENT","RECOVERY_VERIFIED")]
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(json.dumps(dict(browser=browser.version,source="synthetic",
                evaluation_eligible=False,requests=attempts,refused_view=denied,final_view=current,
                record_events=len(record["events"]),selected_events=events),indent=2)+"\n",encoding="utf8")
            print("combined B",current["task_id"],len(record["events"]))
            browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__=="__main__":
    run(Path(sys.argv[1]))
