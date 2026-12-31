"""HTTP transport. Only the Engine can grant actions or modify task state."""
import json
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from a3.core.assembly import WHOLE, task_scope
from a3.core.engine import intent_error
from a3.core.guards import SCHEMA, text_id

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "docs/research/zhangmingbo/pre-abc-evidence-20261109/Z3/Z3_ABC真实检测与恢复.mp4"
STATIC = {
    "/cell.png": ("cell.png", "image/png"),
    "/fold.js": ("fold.js", "text/javascript"),
    "/fold.css": ("fold.css", "text/css"),
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/shirt-home.png": ("shirt-home.png", "image/png"),
    "/shirt.png": ("shirt.png", "image/png"),
    "/style.css": ("style.css", "text/css"),
}
API = "/api/v1/"
PUBLIC_EVENT = ("sequence_no", "event_cursor", "event", "utc", "state", "stop",
                "task_id", "authority", "control_generation", "reason_code", "request_id")
FIELDS = {"request_id", "idempotency_key", "action", "payload", "task_id", "control_generation"}


def project(packet):
    # Do not expose device identifiers, operator metadata, paths or measurement payloads.
    events = []
    for event in packet["events"]:
        public = {k: event[k] for k in PUBLIC_EVENT if k in event}
        details = event.get("details", {})
        kind = event["event"]
        if kind == "INTENT_ACCEPTED" and details.get("action") in (
                "PAUSE", "ASK_HELP", "TAKE_CONTROL", "ADJUST", "TERMINATE", "CANCEL_START"):
            public["action"] = details["action"]
        elif kind in ("VALIDATION_STARTED", "VALIDATION_ACCEPTED", "VALIDATION_REJECTED"):
            # The core records the rejection under action, the other two under origin.
            action = details.get("action" if kind == "VALIDATION_REJECTED" else "origin")
            if action in ("START", "RESUME", "RETURN"):
                public["action"] = action
        events.append(public)
    if "assets" in packet:
        packet = dict(packet, assets=[])
    view = packet.get("view")
    if view and view.get("source") == "simulation":
        packet = dict(packet, view=dict(view, task_scope=task_scope(view)))
    return dict(packet, events=events)


def export(record):
    result = record["result"]
    return dict(source="replay", original_source=record["view"]["source"],
                evaluation_eligible=False, read_only=True,
                result={k: result.get(k) for k in ("outcome", "quality", "manual",
                                                   "local_recovery", "help_requested",
                                                   "autonomous_success")},
                events=[{k: event[k] for k in ("sequence_no", "state", "stop", "authority")}
                        for event in record["events"]])


def with_camera(packet, media, *, read_record=None):
    view = packet["view"].copy()
    view.pop("fold_metrics", None)
    view.pop("fold_sampling", None)
    if task_scope(view) == WHOLE.scope and view["state"] == "COMPLETED":
        task = view.get("task_id")
        metrics = getattr(media, "metrics", None)
        collecting = getattr(media, "collecting", None)
        if (task and getattr(metrics, "task", None) == task
                and view["result"].get("quality") in ("PASS", "FAIL")):
            record = read_record(task) if read_record else packet
            if (record["view"]["result"] == view["result"] and metrics.matches(record)):
                view["fold_metrics"] = metrics.values
        elif (collecting and read_record and not packet.get("read_only") and task == collecting[0]
              and view["stop"] == "CONFIRMED" and not view.get("pending_stop")
              and view["result"].get("quality_reason") == "NO_REVIEW" and time.perf_counter() < collecting[1]):
            view["fold_sampling"] = True
    transfer = getattr(media, "transfer", None)
    if transfer and (stage := transfer(view)):
        view["transfer"] = stage
    return dict(packet, view=view, camera=True)


def status(receipt):
    if receipt["disposition"] == "QUEUED":
        return 202
    if receipt["disposition"] == "DUPLICATE":
        return 200
    code = receipt.get("reason_code") or ""
    if code in ("NOT_CONTROLLER", "SESSION_REVOKED", "ACTION_NOT_ALLOWED"):
        return 403
    if code.startswith(("INVALID_", "UNSUPPORTED_")):
        return 422
    return 409


class Gateway(ThreadingHTTPServer):
    request_queue_size = 32
    allow_reuse_address = False

    def __init__(self, engine, host="127.0.0.1", port=0, *, media=None):
        if host != "127.0.0.1":
            raise ValueError("LOOPBACK_REQUIRED")
        self.engine = engine
        self.media = media
        self.media_cursor = 0
        self.keys = {secrets.token_urlsafe(32): (role, uid) for role, uid in (
            ("HOUSEHOLD", "local-home"), ("MAINTAINER", "local-maintenance"))}
        self.sessions = {}
        self.source = None
        self.lock = threading.Lock()
        super().__init__((host, port), Handler)
        self.origin = f"http://{host}:{self.server_port}"

    def login(self, key):
        if not isinstance(key, str) or key not in self.keys:
            raise PermissionError("BAD_CREDENTIAL")
        role, uid = self.keys[key]
        principal = dict(session_id=secrets.token_hex(16), role=role, user_id=uid)
        if role == "HOUSEHOLD":
            view = self.engine.snapshot(principal)["view"]
            if view["schema_version"] != SCHEMA or view["source"] not in ("synthetic", "simulation"):
                raise PermissionError("INCOMPATIBLE_ENGINE")
            self.source = view["source"]
        token = secrets.token_urlsafe(32)
        with self.lock:
            now = time.monotonic()
            self.sessions = {k: v for k, v in self.sessions.items() if v[0] > now}
            self.sessions[token] = (now + 3600, principal)
        return dict(token=token, role=role)

    def principal(self, token):
        with self.lock:
            expires, principal = self.sessions.get(token, (0, None))
            return principal if expires > time.monotonic() else None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Do not log request targets, identifiers or credentials.

    def setup(self):
        super().setup()
        self.connection.settimeout(4)

    def reply(self, code, body, mime="application/json", headers=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime if mime.startswith(("image/", "video/"))
                         else mime + "; charset=utf-8")
        for key, value in (headers or {}).items():
            self.send_header(key, str(value))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; object-src 'none'; form-action 'none'; media-src blob:")
        self.end_headers()
        self.wfile.write(body)

    def error(self, code, reason):
        return self.reply(code, dict(reason_code=reason))

    def body(self):
        if (self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding")
                or len(self.headers.get_all("Content-Length", [])) != 1):
            raise ValueError
        n = int(self.headers["Content-Length"])
        if not 0 < n <= 4096:
            raise ValueError
        data = json.loads(self.rfile.read(n))
        if not isinstance(data, dict):
            raise ValueError
        return data

    def handle_api(self):
        server = self.server
        post = self.command == "POST"
        # Consume bounded input before an early denial. Unread bytes can reset
        # the socket on Windows before the client receives its 401/403.
        data = self.body() if post else None
        if ("http://" + self.headers.get("Host", "") != server.origin
                or self.headers.get("Origin", server.origin) != server.origin
                or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            return self.error(403, "LOCAL_ORIGIN_REQUIRED")
        url = urlsplit(self.path)
        if not post and url.path in STATIC:
            name, mime = STATIC[url.path]
            return self.reply(200, (ROOT / "prototypes/a3" / name).read_bytes(), mime)
        if not url.path.startswith(API):
            return self.error(404, "NOT_FOUND")
        path = url.path[len(API):]
        if url.query and (post or path not in ("snapshot", "tasks")):
            raise ValueError
        if post and path == "session":
            if set(data) != {"key"}:
                raise ValueError
            return self.reply(200, server.login(data["key"]))
        token = self.headers.get("Authorization", "")
        principal = server.principal(token[7:]) if token.startswith("Bearer ") else None
        if principal is None:
            return self.error(401, "SESSION_REQUIRED")
        engine = server.engine
        if post and path == "disconnect":
            if data:
                raise ValueError
            with server.lock:
                server.sessions.pop(token[7:], None)
            if principal["role"] == "HOUSEHOLD":
                engine.disconnect(principal)
            return self.reply(200, {"ok": True})
        if path.startswith("maintenance"):
            if principal["role"] != "MAINTAINER":
                return self.error(403, "MAINTAINER_REQUIRED")
            if not post and path == "maintenance":
                return self.reply(200, dict(schema_version=SCHEMA, capabilities=[]))
            return self.error(403, "FEATURE_UNAVAILABLE")
        if principal["role"] != "HOUSEHOLD":
            return self.error(403, "HOUSEHOLD_ROLE_REQUIRED")
        if post:
            if path == "heartbeat" and not data:
                return self.reply(200, engine.heartbeat(principal))
            if path == "bind" and set(data) == {"task_id"} and text_id(data["task_id"]):
                return self.reply(200, engine.bind(principal, data["task_id"]))
            if path == "intents":
                if set(data) != FIELDS or intent_error(data, server.source):
                    return self.error(422, "INVALID_INTENT")
                source = server.source
                if source not in ("synthetic", "simulation"):
                    return self.error(403, "READ_ONLY")
                receipt = engine.submit(dict(data, schema_version=SCHEMA, source=source), principal)
                return self.reply(status(receipt), receipt)
            raise ValueError
        if path == "archive/z3":
            if not ARCHIVE.is_file():
                return self.error(404, "ARCHIVE_UNAVAILABLE")
            return self.reply(200, ARCHIVE.read_bytes(), "video/mp4")
        media = server.media if server.source == "simulation" else None
        if path == "camera/latest" and media:
            packet = engine.snapshot(principal, after=server.media_cursor)
            server.media_cursor = packet["cursor"]
            view = packet["view"]
            if view["source"] != "simulation" or view.get("reason_code") == "DEVICE_BUSY":
                return self.error(403, "TASK_NOT_VISIBLE")
            frame = None
            if not view["task_id"] and hasattr(media, "arrival"):
                frame = media.arrival(self.headers.get("X-Frame"))
            if not frame:
                frame = media.latest(view["task_id"])
            if not frame:
                return self.reply(204, b"")
            index, photo = frame
            if self.headers.get("X-Frame") == str(index):
                return self.reply(204, b"")
            return self.reply(200, photo.read_bytes(), "image/jpeg",
                              {"X-Frame": index, "X-Task": view["task_id"] or "preview"})
        video = re.fullmatch(r"tasks/([0-9a-f]{32})/video", path)
        if video and media:
            task = video[1]
            view = engine.record(principal, task)["view"]
            if view["source"] != "simulation" or view["task_id"] != task:
                return self.error(403, "TASK_NOT_VISIBLE")
            if view["state"] not in ("COMPLETED", "TERMINATED", "FAILED") or view.get("pending_stop"):
                return self.error(409, "VIDEO_PENDING")
            if hasattr(media, "transfer") and media.transfer(view) in ("INSPECTING","WAITING","OUTFEED"):
                return self.error(409, "VIDEO_PENDING")
            clip = media.video(task)
            if not clip:
                return self.error(404, "NO_TASK_VIDEO")
            file, count, motion = clip
            return self.reply(200, file.read_bytes(), "video/mp4", {
                "X-Task": task, "X-Frames": count, "X-Motion": int(motion)})
        if path == "snapshot":
            # Python 3.9 treats an empty string as a malformed field in strict mode.
            args = parse_qs(url.query, keep_blank_values=True, strict_parsing=True,
                            max_num_fields=2) if url.query else {}
            if set(args) - {"task_id", "after"} or any(len(v) != 1 for v in args.values()):
                raise ValueError
            after = int(args.get("after", ["0"])[0])
            packet = engine.snapshot(principal, task_id=args.get("task_id", [None])[0], after=after)
            if media:
                packet = with_camera(packet, media, read_record=lambda task: engine.record(principal, task))
            return self.reply(200, project(packet))
        if path == "tasks":
            args = parse_qs(url.query, keep_blank_values=True, strict_parsing=True,
                            max_num_fields=2) if url.query else {}
            if set(args) - {"outcome", "before"} or any(len(v) != 1 for v in args.values()):
                raise ValueError
            before = args.get("before", [None])[0]
            if before is not None and not re.fullmatch(r"[1-9][0-9]{0,18}", before):
                raise ValueError
            return self.reply(200, engine.history(principal, outcome=args.get("outcome", [None])[0],
                                                  before=int(before) if before else None))
        match = re.fullmatch(r"tasks/([A-Za-z0-9_.-]{1,160})/(record|export)", path)
        if match:
            packet = engine.record(principal, match[1])
            if media and match[2] == "record" and packet["view"]["source"] == "simulation":
                packet = with_camera(packet, media)
            return self.reply(200, project(packet) if match[2] == "record" else export(packet))
        return self.error(404, "NOT_FOUND")

    def do_GET(self):
        try:
            self.handle_api()
        except PermissionError as exc:
            reason = str(exc)
            self.error(401 if reason in ("SESSION_REVOKED", "BAD_CREDENTIAL") else 403, reason)
        except (ValueError, RecursionError):
            self.error(422, "INVALID_REQUEST")
        except (TimeoutError, ConnectionError):
            return
        except (OSError, RuntimeError):
            self.error(503, "SERVICE_UNAVAILABLE")

    do_POST = do_GET


def serve(engine, host, port):
    with Gateway(engine, host, port) as server:
        for key, (role, _) in server.keys.items():
            print(f"{role}  {server.origin}/#{key}", flush=True)
        server.serve_forever()
