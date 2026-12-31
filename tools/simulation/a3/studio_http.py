"""Continuous local workcell. Only the local household app can submit requests."""

import argparse
import json
import re
from urllib.parse import parse_qs, urlsplit
import signal
import threading
import time

from a3.gateway.server import STATIC, Handler

from .studio import ROOT, Studio

PUBLIC = ROOT / "prototypes/a3"
RESOURCES = {
    **STATIC,
    "/studio.css": ("studio.css", "text/css"),
    "/line.jpg": ("line.jpg", "image/jpeg"),
    "/studio.js": ("studio.js", "text/javascript"),
}


def studio_page():
    template = (PUBLIC / "index.html").read_text(encoding="utf8")
    return (template.replace("<!-- scene-picker -->", (PUBLIC / "studio.html").read_text(encoding="utf8"))
            .replace('<!-- scene-toggle -->', '<div id="lineBar" hidden>'
                     '<span id="lineCount"></span><span id="lineStatus" role="status"></span>'
                     '<button id="drain" type="button">本件后停线</button>'
                     '<button id="resumeLine" type="button" class="primary" hidden>继续进料</button>'
                     '<button id="stopStudio" type="button" hidden>关闭仿真</button></div>')
            .replace('<script src="/app.js"', '<link rel="stylesheet" href="/studio.css">\n'
                     '<script src="/studio.js" defer></script>\n<script src="/app.js"')
            .replace('src="/cell.png"', 'src="/line.jpg"')
            .replace("两侧机械臂对准工作台上平铺的单件上衣", "传送带同侧的两只机械臂和工作区内的上衣")
            .replace("工位示意图", "仿真示意图").replace("单件上衣 · 固定台面", "连续进料 · 同侧双臂")).encode("utf8")


class StudioHandler(Handler):
    def session_id(self):
        auth = self.headers.get("Authorization", "")
        identity = self.server.principal(auth[7:]) if auth.startswith("Bearer ") else None
        return identity and identity["session_id"]

    def reply(self, code, body, mime="application/json", headers=None):
        if (
            isinstance(body, dict)
            and "view" in body
            and self.path.startswith("/api/v1/snapshot")
            and not body.get("read_only")
        ):
            v = body["view"]
            # Report the decision made under the same gate as garment changes. A terminal
            # state can arrive just before the simulator publishes its sampling marker.
            body = {
                **body,
                "view": {
                    **v,
                    "line": self.server.line_state(v, self.session_id()),
                    "review_pending": v["state"] == "COMPLETED" and not self.server.measured,
                },
            }
        super().reply(code, body, mime, headers)
        if (code == 200 and self.path == "/api/v1/camera/latest" and headers
                and headers.get("X-Task") == "preview" and str(headers.get("X-Frame")) == "0"
                and self.server.owner and self.session_id() == self.server.owner):
            self.server.dock_seen = True

    def body(self):
        data = super().body()
        if self.path == "/api/v1/intents":
            if data.get("action") == "START":
                payload = data.get("payload")
                if (not isinstance(payload, dict) or payload.get("prepared") is not True
                        or not self.server.consume_start(self.session_id())):
                    raise ValueError("INVALID_START")
            self.server.last_intent = self.server.last_touch = time.monotonic()
        return data

    def arrival(self):
        # Only the ticket holder may watch a *preparing* garment. The preview
        # used for START still comes from the normal authenticated camera API.
        s = self.server
        with s.gate:
            if (s.phase != "resetting" or not s.ticket or self.headers.get("X-Ticket") != s.ticket
                    or self.headers.get("X-Version") != s.version):
                return self.reply(204, b"")
            raw = self.headers.get("X-Index", "")
            if not re.fullmatch("[0-9]{1,4}", raw):
                raise ValueError
            index = int(raw)
            photo = s.output / s.version / "line" / "media/infeed" / f"{index:04d}.jpg"
            if not photo.is_file():
                return self.reply(204, b"")
            return self.reply(200, photo.read_bytes(), "image/jpeg",
                              {"X-Frame": f"in{index}", "X-Version": s.version})

    def past(self, url):
        s = self.server
        auth = self.headers.get("Authorization", "")
        principal = s.principal(auth[7:]) if auth.startswith("Bearer ") else None
        if not principal or principal["role"] != "HOUSEHOLD":
            return super().handle_api()
        if url.path == "/api/v1/tasks":
            args = parse_qs(url.query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
            if set(args) - {"before", "outcome"} or any(len(v) != 1 for v in args.values()):
                raise ValueError
            before = args.get("before", [None])[0]
            if before is not None and not re.fullmatch("[1-9][0-9]{0,18}", before):
                raise ValueError
            return self.reply(200, s.history(principal, args.get("outcome", [None])[0],
                                             int(before) if before else None))
        m = re.fullmatch("/api/v1/tasks/([a-f0-9]{32})/(record|export|video)", url.path)
        if not m or url.query or m[1] not in s.archive:
            return super().handle_api()
        row, media = s.archive[m[1]]
        if row["task_id"] != m[1]:
            raise PermissionError("TASK_NOT_VISIBLE")
        if m[2] == "video":
            clip = media.video(m[1])
            if not clip:
                return self.error(404, "NO_TASK_VIDEO")
            path, count, motion = clip
            return self.reply(200, path.read_bytes(), "video/mp4",
                              {"X-Task": m[1], "X-Frames": count, "X-Motion": int(motion)})
        packet = json.loads((media.root.parent / "item.json").read_bytes())
        if packet["record"]["view"]["task_id"] != m[1]:
            raise PermissionError("TASK_NOT_VISIBLE")
        return self.reply(200, packet[m[2]])

    def handle_api(self):
        s = self.server
        post = self.command == "POST"
        if (
            "http://" + self.headers.get("Host", "") != s.origin
            or self.headers.get("Origin", s.origin) != s.origin
            or self.headers.get("Sec-Fetch-Site") == "cross-site"
            and (post or self.path != "/")
        ):
            return self.error(403, "LOCAL_ORIGIN_REQUIRED")
        if not post and self.path in RESOURCES:
            name, kind = RESOURCES[self.path]
            return self.reply(
                200, studio_page() if name == "index.html" else (PUBLIC / name).read_bytes(), kind
            )
        if not post and self.path == "/favicon.ico":
            return self.reply(204, b"", "image/x-icon")
        if self.path == "/studio" and not post:
            return self.reply(200, s.overview())
        if self.path == "/studio/arrival" and not post:
            return self.arrival()
        if self.path in ("/studio/start", "/studio/join", "/studio/next", "/studio/drain",
                         "/studio/resume", "/studio/off") and post:
            obj = super().body()
            if self.headers.get("Origin") != s.origin or obj.get("nonce") != s.nonce:
                return self.error(403, "REFRESH")
            if "case" in obj:
                return self.error(422, "NO_SCENE_SELECTION")
            with s.gate:
                if s.version != obj.get("version"):
                    return self.error(409, "ITEM_CHANGED")
                if self.path == "/studio/join":
                    if s.phase != "active":
                        return self.error(409, "NOT_READY")
                    current = self.headers.get("Authorization", "")
                    identity = s.principal(current[7:]) if current.startswith("Bearer ") else None
                    if identity and identity["role"] == "HOUSEHOLD":
                        session = {"role": identity["role"]}
                    else:
                        key = next(k for k, person in s.keys.items() if person[0] == "HOUSEHOLD")
                        session = s.login(key)
                    s.last_touch = time.monotonic()
                    identity = identity or s.principal(session["token"])
                    armed = s.claim(obj.get("ticket"), identity["session_id"])
                    return self.reply(200, dict(**session, version=s.version, armed=armed))
                session_id = self.session_id()
                version = obj["version"]
                if self.path == "/studio/drain":
                    if not session_id and not (s.ticket and obj.get("ticket") == s.ticket):
                        return self.error(403, "SESSION_REQUIRED")
                    if not s.drain(version):
                        return self.error(409, "ITEM_CHANGED")
                    return self.reply(200, s.overview())
                if self.path == "/studio/next":
                    ok = s.advance(version, session_id, obj.get("task"), obj.get("frame"))
                elif self.path == "/studio/start":
                    ok = s.phase in ("idle", "error") and s.select("line", version)
                elif self.path == "/studio/resume":
                    ok = False
                    if session_id and s.phase == "active" and s.switchable():
                        v = s.view()
                        if v["state"] == "READY":
                            # A refresh does not itself restart a stationary item.
                            s.owner = s.driver = session_id
                            s.dock_seen = False
                            s.ticket = None
                            s.feeding = True
                            return self.reply(200, dict(s.overview(), armed=True))
                        if obj.get("task") == v["task_id"] and (
                                s.media.transfer(v) == "DELIVERED" or obj.get("remove") is True):
                            ok = s.select("line", version)
                else:
                    ok = bool(session_id) and s.select("off", version)
                if not ok:
                    return self.error(409, "LINE_LOCKED")
                return self.reply(202, dict(s.overview(), ticket=s.ticket))
        if not self.path.startswith("/api/v1/") or self.path.split("?")[0] == "/api/v1/session":
            return self.error(404, "NOT_FOUND")
        with s.gate:
            if s.phase != "active" or not s.engine:
                return self.error(409, "ITEM_CHANGED")
            if not post and self.path.startswith("/api/v1/tasks"):
                return self.past(urlsplit(self.path))
            if post and self.path == "/api/v1/disconnect" and s.driver and self.session_id() == s.driver:
                s.drain(s.version)
                s.owner = s.driver = None
            return super().handle_api()


def main(port):
    with Studio(port) as s:
        s.RequestHandlerClass = StudioHandler

        def exit_requested(*_):
            threading.Thread(target=s.shutdown, daemon=True).start()

        signal.signal(signal.SIGINT, exit_requested)
        signal.signal(signal.SIGTERM, exit_requested)
        print(f"叠好 · 连续折叠流水线    {s.origin}/", flush=True)
        try:
            s.serve_forever(0.25)
        finally:
            s.finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8030)
    main(parser.parse_args().port)
