"""Public gateway boundary and serial scheduler for folding-a3/1."""
import copy
import math
import sqlite3
import threading
import time
from contextlib import contextmanager, suppress

from .approval import Catalog
from .detectors import Monitor, Registry, fixture_detector, identity
from .guards import ACTIONS, SCHEMA, STOP_PRIORITY, Profile, capabilities_error, text_id
from .isolated import IsolatedScorer
from .ledger import Ledger
from .maintenance import ReplayRemoval, Settings
from .runtime import Runtime
from .worker import Inline, worker


def principal_fields(principal):
    if not isinstance(principal, dict) or not all(
            text_id(principal.get(k)) for k in ("user_id", "session_id")):
        raise PermissionError("AUTHENTICATION_REQUIRED")
    if principal.get("role") != "HOUSEHOLD":
        raise PermissionError("HOUSEHOLD_ROLE_REQUIRED")
    return principal["user_id"], principal["session_id"]


def maintainer(principal):
    if (not isinstance(principal, dict) or principal.get("role") != "MAINTAINER"
            or not all(text_id(principal.get(k)) for k in ("user_id", "session_id"))):
        raise PermissionError("MAINTAINER_REQUIRED")


def intent_error(intent, source):
    allowed = {"schema_version", "source", "request_id", "idempotency_key", "task_id",
               "control_generation", "action", "payload"}
    if (not isinstance(intent, dict) or not set(intent) <= allowed
            or intent.get("schema_version", SCHEMA) != SCHEMA or intent.get("source", source) != source
            or not all(text_id(intent.get(k)) for k in ("request_id", "idempotency_key"))
            or intent.get("action") not in ACTIONS or not isinstance(intent.get("payload"), dict)):
        return "INVALID_INTENT"
    action, p = intent["action"], intent["payload"]
    if action in ("START", "CANCEL_START"):
        if intent.get("task_id") is not None or intent.get("control_generation") is not None:
            return "INVALID_TASK_IDENTITY"
    elif not text_id(intent.get("task_id")) or type(intent.get("control_generation")) is not int:
        return "INVALID_TASK_IDENTITY"
    if action == "START":
        if (set(p) != {"profile_version", "prepared"} or not text_id(p["profile_version"])
                or type(p["prepared"]) is not bool):
            return "INVALID_PREPARATION"
    elif action in ("CANCEL_START", "ADJUST"):
        field = "request_id" if action == "CANCEL_START" else "adjustment_id"
        if set(p) != {field} or not text_id(p[field]):
            return "INVALID_PAYLOAD"
    elif p:
        return "INVALID_PAYLOAD"
    return None


class Engine:
    """Call tick() on a controlled clock, or start() for the real-time loop.

    A principal must be provided by the authenticated gateway, never by the
    intent body. The fixture adapter and credential-free CLI are local only.
    """

    def __init__(self, adapter, *, db=":memory:", profile=None, detector=None,
                 source="synthetic", clock=time.monotonic, inline=False,
                 expected_capabilities=None, releases=(), isolate=False):
        profile = profile or Profile()
        detector = detector or fixture_detector()
        caps = copy.deepcopy(adapter.capabilities())
        issue = capabilities_error(caps, profile, source)
        if issue:
            raise ValueError(issue)
        policy = None
        if source == "simulation":
            from .assembly import validate_simulation
            policy = validate_simulation(detector, caps, expected_capabilities, profile)
        if inline and (source != "synthetic" or isolate):
            raise ValueError("INLINE_FOR_FIXTURES_ONLY")
        selected = Registry(detector).select(detector.method, calibration=detector.calibration,
                                              context=detector.context, encoder=detector.encoder,
                                              source=source)
        self._lock = threading.RLock()
        self._intents, self._revoked = [], set()
        self._closed = False
        self._thread = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._ledger = Ledger(db)
        self._executor = (IsolatedScorer() if isolate or source == "simulation"
                          else Inline() if inline else worker())
        try:
            self._catalog = Catalog(self._ledger, selected, releases, source)
            self._settings = Settings(self._ledger.db, profile, caps)
            self._removal = ReplayRemoval(self._ledger.db)
            generation = self._ledger.restart(clock())
            self._rt = Runtime(adapter, caps, self._settings.selected, self._catalog.selected(), clock, self._executor,
                               self._ledger, source, generation, policy=policy)
        except BaseException:
            self._executor.shutdown(wait=False, cancel_futures=True)
            self._ledger.close()
            raise

    def _principal(self, principal):
        if self._closed:
            raise RuntimeError("ENGINE_CLOSED")
        user, session = principal_fields(principal)
        if (user, session) in self._revoked:
            raise PermissionError("SESSION_REVOKED")
        return user, session

    def _check(self, intent, user, session):
        r, action = self._rt, intent["action"]
        if r.broken:
            return "LOG_WRITE_FAILED"
        if r.lost:
            return "ADAPTER_DISCONNECTED"
        if (user, session) in self._revoked:
            return "SESSION_REVOKED"
        if action == "CANCEL_START" and any(
                other["action"] == "START" and other["request_id"] == intent["payload"]["request_id"]
                and (u, s) == (user, session) for other, u, s in self._intents):
            return None
        if action != "START":
            if user != r.t.owner or session != r.t.session:
                return "NOT_CONTROLLER"
            if action == "CANCEL_START":
                if intent["payload"]["request_id"] != r.t.request_id:
                    return "UNKNOWN_START_REQUEST"
            elif intent["task_id"] != r.t.task_id or intent["control_generation"] != r.generation:
                return "OLD_GENERATION"
        if action not in r.allowed():
            return "ACTION_NOT_ALLOWED"
        if action == "ADJUST" and intent["payload"]["adjustment_id"] not in r.caps["adjustments"]:
            return "UNSUPPORTED_ADJUSTMENT"
        return None

    def submit(self, intent, principal):
        with self._lock:
            user, session = self._principal(principal)
            r = self._rt
            request_id = intent.get("request_id") if isinstance(intent, dict) else None
            if not text_id(request_id):
                request_id = None
            receipt = dict(request_id=request_id, disposition="REJECTED", reason_code=None)
            error = intent_error(intent, r.source)
            if error or r.broken:
                return dict(receipt, reason_code=error or "LOG_WRITE_FAILED")
            key, digest = intent["idempotency_key"], identity(intent)
            try:
                old = self._ledger.lookup(user, key, request_id, digest)
                if old:
                    return old
                error = self._check(intent, user, session)
                if not error and len(self._intents) >= 64 and intent["action"] not in STOP_PRIORITY:
                    error = "QUEUE_FULL"
                receipt.update(disposition="REJECTED" if error else "QUEUED", reason_code=error)
                self._ledger.register(user, key, digest, receipt)
                if not error:
                    self._intents.append((copy.deepcopy(intent), user, session))
                    self._wake.set()
                return receipt
            except sqlite3.Error:
                r.storage_failed()
                return dict(receipt, disposition="REJECTED", reason_code="LOG_WRITE_FAILED")

    def _stop_before_poll(self):
        """Revoke a staged motion before poll can deliver it to the sink.

        Only the stop barrier is sent here. A device fault returned by this
        same poll must still win over the requested task outcome.
        """
        r = self._rt
        if r.inflight is None:
            return None
        for action in ("TERMINATE", "PAUSE"):
            for intent, user, session in self._intents:
                if intent["action"] == action and not self._check(intent, user, session):
                    r.preempt_motion(intent)
                    return intent
        return None

    def _process_intents(self, preempted=None):
        def priority(item):
            action = item[0]["action"]
            if action == "CANCEL_START" and self._rt.validation != "START":
                return len(STOP_PRIORITY) + 1  # Cancel a just-queued START before any read.
            return STOP_PRIORITY.index(action) if action in STOP_PRIORITY else len(STOP_PRIORITY)

        queue, self._intents = self._intents, []
        for intent, user, session in sorted(queue, key=priority):
            # The barrier advanced the generation for exactly this validated
            # request under the writer lock. All other requests are rechecked.
            halted = intent is preempted and not self._rt.lost
            error = None if halted else self._check(intent, user, session)
            if error:
                with self._ledger.db:
                    self._ledger._finish(user, intent["idempotency_key"], dict(
                        request_id=intent["request_id"], disposition="REJECTED", reason_code=error))
            else:
                if intent["action"] == "START":
                    self._rt.profile = self._settings.selected
                    self._rt.settings_revision = self._settings.version
                    self._rt.detector = self._catalog.selected()
                    self._rt.monitor = Monitor(self._rt.detector)
                    self._rt.release = self._catalog.active
                self._rt.accept_intent(intent, user, session, halted=halted)

    def _poll(self):
        r = self._rt
        if r.lost:
            return []  # Only an explicit supervisor recheck can reopen this link.
        try:
            batch = r.adapter.poll(0)
        except Exception:
            r.fatal("ADAPTER_DISCONNECTED", disconnected=True)
            return []
        if not isinstance(batch, list) or len(batch) > 256:
            r.fatal("INVALID_ADAPTER_BATCH", disconnected=True)
            return []
        return batch

    def tick(self):
        """Advance one nonblocking control iteration. Commit and send span two ticks."""
        with self._lock:
            if self._closed:
                raise RuntimeError("ENGINE_CLOSED")
            r = self._rt
            if r.broken:
                return
            try:
                owner, session = r.t.owner, r.t.session
                self._wake.clear()
                previous_job, previously_accepted = r.pending, r.accepted
                r.watchdog()
                if session and r.t.session != session:
                    self._revoked.add((owner, session))
                preempted = self._stop_before_poll()
                # Drain and reject queued intents even if polling failed.
                batch = self._poll()
                # A link loss outranks UI controls. A pause/terminate outranks
                # completed inference and ordinary feedback in this iteration.
                for msg in batch:
                    if isinstance(msg, dict) and msg.get("event") == "FAULT":
                        r.feedback(msg)
                self._process_intents(preempted)
                for msg in batch:
                    if not isinstance(msg, dict) or msg.get("event") != "FAULT":
                        r.feedback(msg)
                session = r.t.session
                r.watchdog()
                if session and r.t.session != session:
                    self._revoked.add((r.t.owner, session))
                if r.accepted is None or previously_accepted is r.accepted:
                    r.drive()
                if r.pending is not None and r.pending is not previous_job:
                    r.pending["future"].add_done_callback(lambda _: self._wake.set())
                if session and r.t.session != session:
                    self._revoked.add((r.t.owner, session))
            except sqlite3.Error:
                r.storage_failed()
            except (ConnectionError, OSError, TimeoutError):
                try:
                    r.fatal("ADAPTER_DISCONNECTED", disconnected=True)
                except sqlite3.Error:
                    r.storage_failed()

    def snapshot(self, principal, task_id=None, after=0):
        with self._lock:
            user, session = self._principal(principal)
            if type(after) is not int or not 0 <= after < 2**63:
                raise ValueError("INVALID_CURSOR")
            r = self._rt
            if task_id is not None and not text_id(task_id):
                raise ValueError("INVALID_TASK_ID")
            if task_id is not None and task_id != r.t.task_id:
                view = self._ledger.record(user, task_id)["view"]
                view["allowed"] = []
            elif r.t.owner and user != r.t.owner:
                if task_id:
                    raise PermissionError("TASK_NOT_VISIBLE")
                view = dict(schema_version=SCHEMA, source=r.source, task_id=None,
                            control_generation=None, state="READY", stop=r.stop,
                            sequence_no=0, authority="NONE", allowed=["START"] if "START" in
                            r.allowed() else [], reason_code="DEVICE_BUSY" if r.t.live else None,
                            evaluation_eligible=False)
            else:
                view = r.view()
                if (r.t.live or r.validation) and session != r.t.session:
                    view["allowed"] = []
            # Project only after all owner/session restrictions. A device
            # capability is not itself permission to make an adjustment.
            view["adjustments"] = list(r.caps["adjustments"]) if "ADJUST" in view["allowed"] else []
            events, cursor, reset = self._ledger.incremental(user, after, task_id)
            return dict(view=view, events=events, cursor=cursor, reset=reset)

    def heartbeat(self, principal):
        with self._lock:
            user, session = self._principal(principal)
            r = self._rt
            if r.t.owner == user and r.t.session == session:
                if (r.t.live or r.validation) and r.clock() - r.last_ui > 5:
                    self.disconnect(principal)
                    return {"ok": False}
                r.last_ui = r.clock()
                return {"ok": True}
            return {"ok": not r.t.live and not r.validation}

    def disconnect(self, principal):
        with self._lock:
            user, session = self._principal(principal)
            self._revoked.add((user, session))
            self._removal.pending.pop((user, session), None)
            r = self._rt
            if (user, session) == (r.t.owner, r.t.session):
                try:
                    r.ui_lost()
                except sqlite3.Error:
                    r.storage_failed()

    def bind(self, principal, task_id):
        """Rebind a reauthenticated session. Never resume motion on reconnect."""
        with self._lock:
            user, session = self._principal(principal)
            r = self._rt
            if (user != r.t.owner or r.t.session or task_id != r.t.task_id or not r.t.live
                    or r.t.state not in ("PAUSED", "WAITING_ASSISTANCE")):
                raise PermissionError("BIND_NOT_PERMITTED")
            r.t.session, r.last_ui = session, r.clock()
            try:
                r.log("UI_REBOUND")
            except sqlite3.Error:
                r.storage_failed()
                return {"ok": False}
            return {"ok": True}

    def recover_device(self):
        """For the local application supervisor only, never a browser action."""
        with self._lock:
            if self._closed:
                raise RuntimeError("ENGINE_CLOSED")
            try:
                if self._rt.lost and not self._rt.broken:
                    self._process_intents()
                self._rt.recover_device()
            except sqlite3.Error:
                self._rt.storage_failed()

    def history(self, principal, *, outcome=None, before=None):
        with self._lock:
            user, _ = self._principal(principal)
            return self._ledger.history(user, outcome, before)

    def record(self, principal, task_id):
        with self._lock:
            user, _ = self._principal(principal)
            if not text_id(task_id):
                raise ValueError("INVALID_TASK_ID")
            return self._ledger.record(user, task_id)

    @contextmanager
    def _idle_software(self):
        """Called with the writer lock. A pending stop or start wins over administration."""
        r = self._rt
        if self._closed or r.broken or r.source != "synthetic":
            raise RuntimeError("MAINTENANCE_UNAVAILABLE")
        try:
            r.watchdog()
            if r.broken or r.lost or r.halt or r.stop != "CONFIRMED":
                raise ValueError("REST_REQUIRED")
            if r.t.live or r.validation or self._intents or r.inflight or r.accepted:
                raise ValueError("TASK_OR_START_PENDING")
            yield
        except sqlite3.Error:
            r.storage_failed()
            raise

    def settings(self, principal):
        """Return detached fields for the next task, never the mutable running state."""
        with self._lock:
            maintainer(principal)
            if self._closed or self._rt.broken or self._rt.source != "synthetic":
                raise RuntimeError("MAINTENANCE_UNAVAILABLE")
            return self._settings.current()

    def save_settings(self, principal, *, expected_revision, changes):
        with self._lock:
            maintainer(principal)
            with self._idle_software():
                return self._settings.save(principal["user_id"], expected_revision, changes)

    def preview_removal(self, principal, task_id):
        with self._lock:
            owner = self._principal(principal)
            with self._idle_software():
                return self._removal.preview(owner, task_id, self._rt.t.task_id, self._rt.clock())

    def confirm_removal(self, principal, task_id, confirmation):
        with self._lock:
            owner = self._principal(principal)
            with self._idle_software():
                return self._removal.confirm(owner, task_id, self._rt.t.task_id, self._rt.clock(), confirmation)

    def change_model(self, principal, key, *, action="ACTIVATE"):
        """Trusted release ID only. No registration, file loading or scoring under the lock."""
        with self._lock:
            maintainer(principal)
            r = self._rt
            if self._closed or r.broken:
                raise RuntimeError("CATALOG_UNAVAILABLE")
            try:
                r.watchdog()
                blocked = None
                if r.lost or r.halt or r.stop != "CONFIRMED":
                    blocked = "REST_REQUIRED"
                elif r.t.live or r.validation or any(i["action"] == "START" for i, _, _ in self._intents):
                    blocked = "TASK_OR_START_PENDING"
                return self._catalog.decide(principal, key, action, blocked)
            except sqlite3.Error:
                r.storage_failed()
                raise

    def append_evaluation(self, principal, task_id, *, quality, reason, evidence_ref):
        """Append a separate, attributed offline evaluation. Do not reopen a task."""
        with self._lock:
            r = self._rt
            maintainer(principal)
            if (quality not in ("PASS", "FAIL", "NOT_ASSESSED") or not text_id(reason)
                    or not text_id(evidence_ref)):
                raise ValueError("INVALID_REVIEW")
            if self._closed or r.broken or not text_id(task_id):
                raise ValueError("REVIEW_UNAVAILABLE")
            try:
                seq = self._ledger.evaluate(task_id, quality, reason, evidence_ref,
                                            identity(principal["user_id"]), r.clock())
            except sqlite3.Error:
                r.storage_failed()
                raise
            if task_id == r.t.task_id:
                r.t.quality, r.t.quality_reason = quality, reason
                r.t.seq = seq

    def wait_for_work(self, interval):
        """Wait off-lock. Requests and score completion can preempt the polling interval."""
        with self._lock:
            if self._closed or self._stop.is_set() or self._intents:
                return
            r = self._rt
            if r.pending:
                deadline = r.pending["started"] + 2.
                interval = min(interval, max(0., deadline - r.clock()))
        self._wake.wait(interval)

    def start(self, interval=.01):
        if not math.isfinite(interval) or not 0 < interval <= .25:
            raise ValueError("INVALID_INTERVAL")
        with self._lock:
            if self._thread or self._closed:
                raise RuntimeError("ALREADY_STARTED_OR_CLOSED")
            if isinstance(self._executor, IsolatedScorer):
                self._executor.prewarm(self._rt.detector)

            # A real-time user can start near the end of the previous proof's
            # lifetime. Measure before publishing RUNNING so a generation change
            # during the first action does not invalidate the first UI pause.
            self._rt.measure_at_entry = True

            def loop():
                try:
                    while not self._stop.is_set():
                        self.tick()
                        self.wait_for_work(interval)
                except Exception:
                    with self._lock:
                        self._rt.fatal("LOOP_FAILED", disconnected=True)
                    raise

            self._thread = threading.Thread(target=loop, name="folding-control", daemon=True)
            self._thread.start()
            return self

    def close(self):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join()
        with self._lock:
            if self._closed:
                return
            if self._rt.t.live:
                with suppress(sqlite3.Error):
                    self._rt.fatal("APPLICATION_CLOSED", disconnected=True)
            try:
                self._executor.shutdown(wait=False, cancel_futures=True)
            finally:
                self._ledger.close()
                self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
