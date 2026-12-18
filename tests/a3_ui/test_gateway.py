"""HTTP boundary and deterministic A-F regression, no browser dependencies."""
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

from a3.core.demo import Lab, run_case
from a3.core.fixtures import intent
from a3.gateway.server import Gateway, project


class Boundary(unittest.TestCase):
    def setUp(self):
        self.lab = Lab("D")
        self.addCleanup(self.lab.e.close)
        self.server = Gateway(self.lab.e)
        self.addCleanup(self.server.server_close)
        worker = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(self.server.shutdown)
        self.home, self.admin = self.server.keys
        self.token = self.login(self.home)
        self.lab.user = self.server.principal(self.token)

    def api(self, path, payload=None, code=200, token=None, origin=None):
        conn = HTTPConnection(*self.server.server_address, timeout=4)
        headers = {"Content-Type": "application/json", "Origin": origin or self.server.origin}
        if token is None:
            token = self.token
        headers["Authorization"] = "Bearer "+token
        try:
            conn.request("POST" if payload is not None else "GET", "/api/v1/"+path,
                         None if payload is None else json.dumps(payload), headers)
            response = conn.getresponse()
            data = json.loads(response.read())
            self.assertEqual(response.status, code, data)
            return data
        finally:
            conn.close()

    def login(self, key):
        return self.api("session", {"key":key}, token="")["token"]

    def request(self, action, **payload):
        request = intent(self.lab.view(), action, **payload)
        request.pop("schema_version")
        request.pop("source")
        return request

    def send(self, action, **payload):
        request = self.request(action, **payload)
        self.api("intents",request,202)
        self.lab.step()
        return request

    def test_task_history_access_and_filters(self):
        self.api("tasks", code=401, token="")
        self.api("tasks", code=403, token=self.login(self.admin))
        for query in ("outcome=READY", "outcome=", "owner=local-home", "before=-1",
                      "before=0", "before=9223372036854775808", "before=1&before=2"):
            self.api("tasks?"+query, code=422)
        self.lab.start()
        self.assertEqual(self.api("tasks")["items"], [])
        self.lab.command("TERMINATE")
        first = self.lab.wait("TERMINATED", "CONFIRMED")["task_id"]
        self.lab.a.scenario = "B"
        self.lab.start()
        last = self.lab.wait("COMPLETED")["task_id"]
        page = self.api("tasks")
        self.assertTrue(page["read_only"])
        self.assertEqual([row["task_id"] for row in page["items"]], [last, first])
        self.assertEqual(self.api("tasks?outcome=TERMINATED")["items"], page["items"][1:])
        self.assertEqual(self.api("tasks?outcome=COMPLETED")["items"], page["items"][:1])
        self.assertEqual(page["items"][0]["recovery"], "HELD")
        self.assertGreater(page["items"][0]["duration_s"], 0)
        self.assertNotIn("session", json.dumps(page))
        self.assertNotIn("request_id", json.dumps(page))
        other = dict(self.lab.user, user_id="different-home")
        self.assertEqual(self.lab.e.history(other)["items"], [])
        self.api("disconnect", {})
        self.api("tasks", code=401)

    def test_task_history_paging_and_restart(self):
        import sqlite3
        from contextlib import closing
        import tempfile
        from a3.core.fixtures import REVIEWER
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "history.sqlite3"
            with Lab("A") as x:
                ids = []
                for _ in range(13):
                    x.start()
                    ids.append(x.wait("COMPLETED", "CONFIRMED")["task_id"])
                first = x.e.history(x.user)
                self.assertEqual([r["task_id"] for r in first["items"]], ids[:0:-1])
                last = x.e.history(x.user, before=first["next_before"])
                self.assertEqual([r["task_id"] for r in last["items"]], ids[:1])
                self.assertIsNone(last["next_before"])
                x.clock.advance(.1)
                x.e.append_evaluation(REVIEWER, ids[-1], quality="PASS", reason="FIXTURE", evidence_ref="test")
                x.start()
                # Preserve a snapshot mid-task, before Engine.close marks it closed.
                with closing(sqlite3.connect(path)) as saved_db:
                    x.e._ledger.db.backup(saved_db)
            with Lab("A", db=path) as y:
                saved = y.e.history(y.user)
                self.assertTrue(saved["items"][0]["interrupted"])
                self.assertIsNone(saved["items"][0]["duration_s"])
                self.assertEqual(saved["items"][1], dict(first["items"][0], quality="PASS"))

    def test_local_auth_and_invalid_requests(self):
        with self.assertRaises(ValueError):
            Gateway(None, "0.0.0.0")
        self.api("session",{"key":"bad"},401)
        self.api("session",{"key":self.home,"role":"MAINTAINER"},422)
        self.api("snapshot",token="invalid",code=401)
        self.api("heartbeat",{},403,origin="https://example.org")
        for field in ("principal","role","source","schema_version","quality"):
            self.api("intents",dict(self.request("PAUSE"),**{field:"override"}),422)
        self.api("intents",self.request("START",profile_version="shirt-1",prepared=1),422)
        self.api("intents",self.request("SET_MODEL"),422)
        self.api("maintenance",code=403)
        self.api("maintenance/settings",{"version":2},403)
        admin = self.login(self.admin)
        self.assertEqual(self.api("maintenance",token=admin)["capabilities"],[])
        self.api("maintenance/settings",{},403,admin)
        self.api("snapshot",token=admin,code=403)
        self.api("intents",{},403,admin)
        self.api("disconnect",{})
        self.api("heartbeat",{},401)

    def test_snapshot_default_cursor_and_strict_query(self):
        self.lab.start()
        packet = self.api("snapshot")
        self.assertTrue(packet["events"])
        self.assertEqual(packet, self.api("snapshot?after=0"))
        for query in ("after", "after=", "after=-1", "after=bad", "after=1&after=2",
                      "task_id=a&task_id=b", "other=1"):
            with self.subTest(query=query):
                self.api("snapshot?" + query, code=422)

    def test_a_start_duplicate_conflict_and_cursor(self):
        self.send("START",profile_version="shirt-1",prepared=False)
        view = self.api("snapshot")["view"]
        self.assertIsNone(view["task_id"])
        self.assertEqual(view["reason_code"],"PREPARATION_REQUIRED")
        req = self.send("START",profile_version="shirt-1",prepared=True)
        task = self.lab.wait("RUNNING")["task_id"]
        retry = self.api("intents",req)
        self.assertEqual(retry["original"]["task_id"],task)
        req["payload"]["prepared"] = False
        self.assertEqual(self.api("intents",req,409)["reason_code"],"IDEMPOTENCY_CONFLICT")
        packet = self.api("snapshot?task_id="+task)
        self.assertTrue(packet["events"])
        self.assertEqual(self.api("snapshot?after="+str(packet["cursor"]))["events"],[])
        self.assertTrue(self.api("snapshot?after=99999")["reset"])
        self.assertFalse(self.api("heartbeat",{},token=self.login(self.home))["ok"])

    def test_parallel_retry(self):
        req = self.request("START",profile_version="shirt-1",prepared=True)
        replies = []
        def post(_):
            conn = HTTPConnection(*self.server.server_address,timeout=5)
            try:
                conn.request("POST","/api/v1/intents",json.dumps(req),
                             {"Content-Type":"application/json","Authorization":"Bearer "+self.token})
                resp = conn.getresponse()
                return resp.status, json.loads(resp.read())["disposition"]
            finally:
                conn.close()
        with ThreadPoolExecutor(6) as pool:
            replies = list(pool.map(post,range(12)))
        self.assertEqual(replies.count((202,"QUEUED")),1)
        self.assertEqual(replies.count((200,"DUPLICATE")),11)

    def test_b_wire_and_c_timeout(self):
        path = Path("docs/assignment-3/evidence/ma/handoff-B.json")
        b = json.loads(path.read_text(encoding="utf8"))
        req = dict(b["intent"])
        self.assertEqual(req.pop("schema_version"),"folding-a3/1")
        self.assertEqual(req.pop("source"),"synthetic")
        self.lab.a.scenario = "B"
        self.assertEqual(self.api("intents",req,202),b["receipt"])
        view = self.lab.wait("COMPLETED")
        self.assertEqual(view["result"],b["messages"][-1]["message"]["result"])
        self.assertEqual(self.api("intents",req)["disposition"],b["retry"]["disposition"])
        self.lab.a.scenario = "C"
        self.send("START",profile_version="shirt-1",prepared=True)
        self.lab.wait("WAITING_ASSISTANCE","STOPPING")
        count = len(self.lab.a.executed)
        self.api("intents",self.request("TAKE_CONTROL"),403)
        self.lab.wait("FAILED","UNCONFIRMED")
        self.assertEqual(self.api("snapshot")["view"]["allowed"],[])
        self.assertEqual(len(self.lab.a.executed),count)

    def test_c_without_browser(self):
        with Lab("C") as x:
            x.start()
            x.wait("FAILED")
            x.step(26)
            reasons = [e["details"]["reason"] for e in x.record()["events"]
                       if e["event"] == "HALT_REQUESTED"]
            self.assertEqual(reasons[0],"MODEL_OR_CALIBRATION_UNAVAILABLE")
            self.assertTrue(all(r=="ADAPTER_DISCONNECTED" for r in reasons[1:]))
            self.assertFalse(x.a.executed)

    def test_public_events_allowlist_actions_without_internal_details(self):
        events = [dict(event="INTENT_ACCEPTED", details=dict(action="TAKE_CONTROL", secret="x")),
                  dict(event="INTENT_ACCEPTED", details=dict(action="private")),
                  dict(event="OBSERVATION", details=dict(action="ADJUST")),
                  dict(event="VALIDATION_REJECTED"),
                  dict(event="VALIDATION_ACCEPTED", details=dict(origin="private"))]
        public = project(dict(events=events))["events"]
        self.assertEqual(public[0], dict(event="INTENT_ACCEPTED", action="TAKE_CONTROL"))
        for raw, item in zip(events[1:], public[1:]):
            self.assertEqual(item, dict(event=raw["event"]))

    def test_d_adjust_return_reauthorize(self):
        x = self.lab
        x.start()
        x.help()
        self.api("intents",self.request("ADJUST",adjustment_id="realign"),403)
        for i in range(2):
            self.send("TAKE_CONTROL")
            self.send("ADJUST",adjustment_id="realign")
            x.until(lambda v: "RETURN" in v["allowed"])
            old = self.request("ADJUST",adjustment_id="realign")
            self.send("RETURN")
            self.assertEqual(self.api("intents",old,409)["reason_code"],"OLD_GENERATION")
            if i==0:
                v = x.wait("WAITING_ASSISTANCE","CONFIRMED")
                self.assertEqual(v["authority"],"NONE")
                self.assertNotIn("ADJUST",v["allowed"])
        x.wait("COMPLETED")
        path = "tasks/" + x.view()["task_id"]
        for packet in (self.api("snapshot"), self.api(path + "/record")):
            events = packet["events"]
            self.assertFalse(any("details" in e for e in events))
            self.assertEqual([e["action"] for e in events if e["event"] == "INTENT_ACCEPTED"],
                             ["PAUSE", "ASK_HELP", "TAKE_CONTROL", "ADJUST", "TAKE_CONTROL", "ADJUST"])
            self.assertEqual([e["event"] for e in events if e.get("action") == "RETURN"],
                             ["VALIDATION_STARTED", "VALIDATION_REJECTED",
                              "VALIDATION_STARTED", "VALIDATION_ACCEPTED"])
        self.assertFalse(any("action" in e for e in self.api(path + "/export")["events"]))
        seq = [e["event"] for e in x.record()["events"]]
        for i,e in enumerate(x.record()["events"]):
            if e["details"].get("operation")=="ADJUST" and e["event"]=="SEGMENT_FINISHED":
                self.assertLess(seq.index("HALT_REQUESTED",i),seq.index("REST_CONFIRMED",i))
                self.assertLess(seq.index("REST_CONFIRMED",i),
                                next(j for j in range(i,len(seq)) if seq[j] in
                                     ("VALIDATION_REJECTED","VALIDATION_ACCEPTED")))
        self.assertEqual(x.a.adjustments,2)

    def test_reauth_and_task_isolation(self):
        x = self.lab
        x.start()
        task = x.view()["task_id"]
        old = self.request("PAUSE")
        self.api("disconnect",{})
        self.api("intents",old,401)
        self.token = self.login(self.home)
        x.user = self.server.principal(self.token)
        self.assertEqual(self.api("snapshot")["view"]["allowed"],[])
        self.api("bind",{"task_id":"unknown"},403)
        self.api("bind",{"task_id":task})
        x.wait("PAUSED","CONFIRMED")
        self.assertIn("RESUME",self.api("snapshot")["view"]["allowed"])
        self.api("intents",old,409)
        self.send("TERMINATE")
        x.wait("TERMINATED","CONFIRMED")
        x.start()
        old_task = self.request("PAUSE")
        old_task["task_id"] = task
        self.api("intents",old_task,409)
        self.server.keys["guest"] = ("HOUSEHOLD","other-user")
        other = self.login("guest")
        for suffix in ("record","export"):
            self.api("tasks/"+task+"/"+suffix,token=other,code=403)
        self.api("snapshot?task_id="+task,token=other,code=403)
        before = len(x.a.sent)
        record = self.api("tasks/"+task+"/record")
        self.assertTrue(record["read_only"])
        self.assertEqual(record["view"]["allowed"],[])
        summary = json.dumps(self.api("tasks/"+task+"/export"))
        for key in ("task_id", "request_id", "utc", "details", "session", task):
            self.assertNotIn(json.dumps(key),summary)
        self.assertEqual(len(x.a.sent),before)

    def test_e_f_controlled_fixtures(self):
        e = run_case("E")["record"]["result"]
        self.assertEqual((e["local_recovery"],e["quality"],e["autonomous_success"]),
                         ("HELD","NOT_ASSESSED",False))
        f = run_case("F")
        self.assertEqual(f["operations"],["NORMAL"])
        self.assertIn("OLD_GENERATION",[x["event"] for x in f["record"]["events"]])
