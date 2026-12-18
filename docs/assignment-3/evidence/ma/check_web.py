"""Optional local Edge acceptance for the joined gateway, core and software adapter."""
import argparse
import json
import platform
import socket
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def check(condition, label):
    if not condition:
        raise ValueError(label)


def check_transport(bench):
    """Reproduce the exact gap after transport receipt and before the first dispatch."""
    from a3.core.fixtures import intent

    rows = []
    for case in "AB":
        for action in ("PAUSE", "TERMINATE", "UI_LOST", "DEVICE_LOST"):
            with bench(case) as lab:
                lab.start()
                lab.until(lambda _, lab=lab: lab.gate.pending is not None)
                pending = lab.gate.pending
                check(not lab.a.executed, "expected a staged first motion")
                offset = len(lab.record()["events"])
                if action == "UI_LOST":
                    lab.e.disconnect(lab.user)
                    lab.user = dict(lab.user, session_id="reconnected")
                elif action == "DEVICE_LOST":
                    lab.a.connected = False
                else:
                    receipt = lab.submit(intent(lab.view(), action))
                    check(receipt["disposition"] == "QUEUED", "stop not queued")
                lab.step()
                lab.a.connected = True
                lab.step(99)
                events = lab.record()["events"][offset:]
                v = lab.view()
                expected = {"TERMINATE": "TERMINATED", "DEVICE_LOST": "FAILED"}.get(action, "PAUSED")
                check(v["state"] == expected and not lab.a.executed, "outcome or dispatch after stop")
                check(v["attempts"] == int(case == "B"), "recovery attempt was refunded")
                halts = sum(e["event"] == "HALT_REQUESTED" for e in events)
                check(halts == 1, "expected one stop request")
                if action == "DEVICE_LOST":
                    check(v["stop"] == "UNCONFIRMED" and not v["allowed"], "automatic unlock")
                else:
                    proofs = [e["details"]["evidence"] for e in events if e["event"] == "REST_CONFIRMED"]
                    check(v["stop"] == "CONFIRMED" and len(proofs) == 1
                          and proofs[0]["undispatched_command_id"] == pending["command_id"]
                          and proofs[0]["last_command_id"] is None, "unproven cancellation")
                rows.append({"case": case, "control": action, "pending": pending["operation"],
                             "ticks": 100, "new_dispatches": len(lab.a.executed), "halts": halts,
                             "state": v["state"], "stop": v["stop"], "attempts": v["attempts"]})
    return rows


def check_offsets(bench, action):
    """Sweep across the expiry boundary before START and after PAUSE."""
    renewed, cancelled = [], []
    for delay in range(32):
        with bench("A") as lab:
            if action == "RESUME":
                lab.start()
                lab.command("PAUSE")
                lab.wait("PAUSED", "CONFIRMED")
            lab.step(delay)
            if action == "START":
                lab.command(action, profile_version="shirt-1", prepared=True)
            else:
                lab.command(action)
            lab.step(75)
            v = lab.view()
            check(v["state"] == "COMPLETED" and v["stop"] == "CONFIRMED"
                  and not v["result"]["help_requested"] and v["attempts"] == 0, (action, delay, v))
            check([o["stage"] for o in lab.a.executed] == ["LEFT", "RIGHT", "FINISH"],
                  (action, delay, "missing or repeated dispatch"))
            events = lab.record()["events"]
            if any(e["event"] == "HALT_REQUESTED" and e["details"]["reason"] == "RENEW_NORMAL_PROOF"
                   for e in events):
                renewed.append(delay)
            if any(e["event"] == "REST_CONFIRMED" and "undispatched_command_id" in e["details"]["evidence"]
                   for e in events):
                cancelled.append(delay)
    return {"fixture": bench.__name__, "action": action, "step_ms": 50, "offsets": 32,
            "completed": 32, "renewed_normal_at_ticks": renewed, "cancelled_at_ticks": cancelled}


def exercise(page, case):
    def click(name):
        page.locator("#" + name).click()

    def ready(name):
        page.wait_for_selector("#" + name + ":enabled")

    def state(name):
        page.wait_for_function("s => view?.state === s", arg=name)

    click("enter")
    ready("START")
    check(page.evaluate("!view.task_id"), "entering preparation created a task")
    if case == "A":
        click("START")
        page.wait_for_selector("#hint:text('准备检查未通过')")
        check(page.evaluate("!view.task_id"), "rejected start created a task")
    page.check("#prepared")
    click("START")
    if case in "AD":
        def is_pause(response):
            return response.url.endswith("/intents") and response.request.post_data_json["action"] == "PAUSE"

        with page.expect_response(is_pause) as pause:
            click("PAUSE")
        response = pause.value
        check(response.ok and response.json().get("disposition") == "QUEUED",
              ("pause rejected", response.status, response.json().get("reason_code")))
        page.wait_for_function("() => ['PAUSED','WAITING_ASSISTANCE','FAILED','COMPLETED'].includes(view.state)")
        check(page.evaluate("view.state") == "PAUSED", "queued pause lost")
        ready("RESUME")
        if case == "A":
            page.reload()
            ready("RESUME")
            click("TERMINATE")
            state("TERMINATED")
            page.wait_for_function("() => view.stop === 'CONFIRMED'")
        else:
            click("ASK_HELP")
            for attempt in (1, 2):
                click("TAKE_CONTROL")
                ready("ADJUST")
                check(page.evaluate("view.adjustments") == ["realign"], "wrong adjustment options")
                click("ADJUST")
                click("RETURN")
                if attempt == 1:
                    ready("TAKE_CONTROL")
                    check(page.evaluate("view.authority === 'NONE' && !view.adjustments.length"),
                          "manual permission retained after rejected return")
    if case == "C":
        state("WAITING_ASSISTANCE")
        check(page.is_disabled("#TAKE_CONTROL"), "ACK alone opened takeover")
        state("FAILED")
        page.wait_for_timeout(2200)  # two heartbeat deadlines after timeout
        check(page.evaluate("view.stop === 'UNCONFIRMED' && !view.allowed.length"), "C unlocked")
    if case in "BD":
        state("COMPLETED")
    task = page.evaluate("view.task_id")
    click("inspect")
    page.wait_for_selector("#record:visible")
    check(page.evaluate("recording.read_only && recording.view.task_id === view.task_id"
                        " && !recording.view.adjustments.length"), "wrong replay or permissions")
    return task


def interrupted_at_pause(journal, applied, completed):
    """Only classify a dispatched, unfinished segment if the pause proves its identity."""
    missing = [o for o in applied if o["command_id"] not in completed]
    if not missing:
        return None
    check(len(missing) == 1 and missing[0]["operation"] == "NORMAL", "unexpected unfinished orders")
    motion = missing[0]
    pause, = [e for e in journal if e["event"] == "HALT_REQUESTED"
              and e["details"]["reason"] == "USER_PAUSE"]
    halt = pause["details"]["order"]
    proof, = [e for e in journal if e["event"] == "REST_CONFIRMED"
              and e["details"]["evidence"]["stop_request_id"] == halt["stop_request_id"]]
    evidence = proof["details"]["evidence"]
    check(halt["last_command_id"] == motion["command_id"] == evidence["last_command_id"]
          and "undispatched_command_id" not in evidence
          and halt["command_id"] == evidence["command_id"]
          and motion["control_generation"] < halt["control_generation"]
          and evidence["barrier_installed"] and evidence["queue_empty"] and not evidence["segment_active"],
          "unproven interruption")
    sent, = [e for e in journal if e["event"] == "ORDER_SENT" and e["details"]["order"] == motion]
    check(journal.index(sent) < journal.index(pause) < journal.index(proof), "interruption order")
    resumed = [e["details"]["order"] for e in journal[journal.index(proof)+1:]
               if e["event"] == "ORDER_SENT" and e["details"]["order"]["operation"] == "NORMAL"]
    check(resumed and resumed[0]["stage"] == motion["stage"]
          and resumed[0]["control_generation"] > halt["control_generation"]
          and all(resumed[0][key] != motion[key] for key in
                  ("authorization_id", "decision_id", "observation_id", "command_id")), "stale retry")
    return motion["command_id"]


def audit(db, task, case):
    # Dedicated database for this run only. Never include credentials, household IDs or links.
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT task, view FROM tasks").fetchall()
        check(len(rows) == 1 and rows[0][0] == task, "task mismatch")
        v = json.loads(rows[0][1])
        journal = [json.loads(r[0]) for r in conn.execute(
            "SELECT body FROM events WHERE task=? ORDER BY cursor", (task,))]
    finally:
        conn.close()
    check(all(e["task_id"] == task for e in journal), "event mismatch")
    state = {"A": "TERMINATED", "C": "FAILED"}.get(case, "COMPLETED")
    stop = "UNCONFIRMED" if case == "C" else "CONFIRMED"
    check(v["state"] == v["result"]["outcome"] == state and v["stop"] == stop, "persisted outcome mismatch")
    caps = journal[0]["details"]["capabilities"]
    check(caps["source"] == "synthetic" and caps["adapter_version"] != "software-double/1",
          "missing execution adapter")
    orders = [e["details"]["order"] for e in journal if e["event"] == "ORDER_SENT"]
    completed = [e["details"]["command_id"] for e in journal if e["event"] == "SEGMENT_FINISHED"]
    stops = [e["details"]["reason"] for e in journal if e["event"] == "HALT_REQUESTED"]
    if case in "AD":
        check(stops.count("USER_PAUSE") == 1, "pause was not applied exactly once")
    if case == "A":
        check(stops[-1] == "TERMINATED", "termination missing")
    interrupted = None
    if case in "BD":
        # A browser pause may arrive after one normal segment has already
        # completed, during execution, or while transport still holds it.
        cancelled = [e["details"]["evidence"]["undispatched_command_id"] for e in journal
                     if e["event"] == "REST_CONFIRMED" and "undispatched_command_id" in e["details"]["evidence"]]
        applied = [o for o in orders if o["command_id"] not in cancelled]
        check(len({o["command_id"] for o in orders}) == len(orders), "duplicate order")
        if case == "D":
            interrupted = interrupted_at_pause(journal, applied, completed)
            applied = [o for o in applied if o["command_id"] != interrupted]
        check([o["stage"] for o in applied if o["operation"] == "NORMAL"] ==
              ["LEFT", "RIGHT", "FINISH"], "normal stage order")
        ops = [o["operation"] for o in applied]
        if case == "B":
            check(ops == ["RECOVERY"] + ["NORMAL"] * 3, f"unexpected recovery sequence {ops}")
        else:
            check(ops.count("ADJUST") == 2 and ops.count("NORMAL") == 3 and len(ops) == 5
                  and ops[ops.index("ADJUST") + 1] == "ADJUST", f"unexpected adjustment sequence {ops}")
        check([o["command_id"] for o in applied] == completed, f"missing completion for {ops}")
        check(v["stop"] == "CONFIRMED", "completion without rest")
    if case == "C":
        check(stops == ["MODEL_OR_CALIBRATION_UNAVAILABLE"] and not orders, "false link loss or motion")
        check(v["reason_code"] == "REST_TIMEOUT", "lost timeout reason")
    if case == "B":
        check(v["result"]["local_recovery"] == "HELD", "missing local recovery")
        check(v["attempts"] == 1 and v["remaining"]["attempts"] == 0, "unsupported retry offered")
    if case == "D":
        check(v["result"]["manual"] and v["result"]["autonomous_success"] is False, "missing intervention")
        check(stops.count("RETURN") == 2 and stops.count("USER_HELP") == 1, "incomplete takeover")
    check(v["result"]["quality"] == "NOT_ASSESSED" and v["evaluation_eligible"] is False,
          "unwarranted quality or eligibility")
    return {"case": case, "state": v["state"], "stop": v["stop"], "reason": v["reason_code"],
            "adapter": caps["adapter_version"], "events": len(journal), "halt_reasons": stops,
            "attempts": v["attempts"], "attempts_left": v["remaining"]["attempts"],
            "sent": [o["operation"] for o in orders], "finished": len(completed),
            "interrupted_after_dispatch": int(interrupted is not None),
            "cancelled_before_dispatch": sum(e["event"] == "REST_CONFIRMED"
                                             and "undispatched_command_id" in e["details"]["evidence"]
                                             for e in journal), "result": v["result"]}


def run_case(browser, case):
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "private" / "events.sqlite3"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        args = [sys.executable, "-m", "a3.run", "--serve", "--with-adapter",
                "--port", str(port), "--case", case, "--db", str(db)]
        with subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, text=True) as proc:
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(12000)
            try:
                login = proc.stdout.readline().strip().split()
                check(len(login) == 2 and login[0] == "HOUSEHOLD", "local web service failed to start")
                check(login[1].startswith(f"http://127.0.0.1:{port}/#"), "unexpected local endpoint")
                page.goto(login[1])
                try:
                    task = exercise(page, case)
                except Exception:
                    if proc.poll() is None:
                        proc.terminate()
                    proc.wait(timeout=10)
                    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=rw", uri=True)
                    try:
                        receipts = [json.loads(row[0]) for row in conn.execute("SELECT receipt FROM requests")]
                        log = [json.loads(row[0]) for row in conn.execute("SELECT body FROM events ORDER BY cursor")]
                        print("Receipts", [(r["disposition"], r.get("reason_code")) for r in receipts],
                              "HALTs", [e["details"]["reason"] for e in log if e["event"] == "HALT_REQUESTED"])
                    finally:
                        conn.close()
                    print("UI failure", case, page.evaluate("""() => ({
                        state:view?.state, stop:view?.stop, allowed:view?.allowed, reason:view?.reason_code,
                        mode, busy, pending:!!pending, generation:view?.control_generation, events:events.map(e=>e.event)
                    })"""), flush=True)
                    raise
                check(not errors, "browser page error")
            finally:
                page.close()
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=10)
        return audit(db, task, case)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--stops-only", action="store_true", help="Run the adapter checks without Edge")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from a3.core.demo import Lab

    try:
        from tools.simulation.a3.exercise import Bench
    except ModuleNotFoundError as exc:
        parser.error(f"Adapter and test bench required for joint checks. Missing {exc.name}")
    result = {"source": "synthetic", "evaluation_eligible": False, "python": platform.python_version(),
              "transport": check_transport(Bench), "cases": []}
    print("Transport cases:", len(result["transport"]), flush=True)
    result["timing"] = [check_offsets(fixture, action)
                        for fixture in (Lab, Bench) for action in ("START", "RESUME")]
    print("Timing cases:", sum(row["completed"] for row in result["timing"]), flush=True)
    if not args.stops_only:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=args.channel)
            result["browser"] = browser.version
            try:
                for case in "ABCD":
                    row = run_case(browser, case)
                    result["cases"].append(row)
                    print(case, row["state"], row["stop"], row["adapter"], row["events"], flush=True)
            finally:
                browser.close()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")


if __name__ == "__main__":
    main()
