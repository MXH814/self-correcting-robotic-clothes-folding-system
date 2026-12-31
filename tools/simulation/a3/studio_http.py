"""Single-origin classroom UI. Only the local household app can submit requests."""

import argparse
import signal
import threading
import time

from a3.gateway.server import STATIC, Handler

from .studio import ROOT, SCENES, Studio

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
            .replace('<!-- scene-toggle -->', '<button type="button" id="sceneToggle" hidden disabled '
                     'aria-label="切换场景" aria-controls="scenePicker" aria-expanded="false">'
                     '<span></span></button>')
            .replace('<script src="/app.js"', '<link rel="stylesheet" href="/studio.css">\n'
                     '<script src="/studio.js" defer></script>\n<script src="/app.js"')
            .replace('src="/cell.png"', 'src="/line.jpg"')
            .replace("两侧机械臂对准工作台上平铺的单件上衣", "传送带同侧的两只机械臂和工作区内的上衣")
            .replace("工位示意图", "仿真示意图").replace("固定台面", "横向输送")).encode("utf8")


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
            # Report the decision made under the same gate as scene changes. A terminal
            # state can arrive just before the simulator publishes its sampling marker.
            body = {
                **body,
                "view": {
                    **v,
                    "studio_switchable": self.server.switchable(v),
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
        if self.path in ("/studio/select", "/studio/join", "/studio/off") and post:
            obj = super().body()
            if self.headers.get("Origin") != s.origin or obj.get("nonce") != s.nonce:
                return self.error(403, "REFRESH")
            with s.gate:
                if s.version != obj.get("version"):
                    return self.error(409, "SCENE_CHANGED")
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
                    return self.reply(200, dict(**session, scene=s.choice, version=s.version, armed=armed))
                name = "off" if self.path.endswith("/off") else obj.get("case")
                if not isinstance(name, str) or name not in SCENES and self.path != "/studio/off":
                    return self.error(422, "INVALID_SCENE")
                if not s.select(name, obj["version"]):
                    return self.error(409, "SCENE_LOCKED")
                return self.reply(202, dict(s.overview(), ticket=s.ticket))
        if not self.path.startswith("/api/v1/") or self.path.split("?")[0] == "/api/v1/session":
            return self.error(404, "NOT_FOUND")
        with s.gate:
            if s.phase != "active" or not s.engine:
                return self.error(409, "SCENE_CHANGED")
            return super().handle_api()


def main(port):
    with Studio(port) as s:
        s.RequestHandlerClass = StudioHandler

        def exit_requested(*_):
            threading.Thread(target=s.shutdown, daemon=True).start()

        signal.signal(signal.SIGINT, exit_requested)
        signal.signal(signal.SIGTERM, exit_requested)
        print(f"叠好 · A / B / C    {s.origin}/", flush=True)
        try:
            s.serve_forever(0.25)
        finally:
            s.finish()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8030)
    main(parser.parse_args().port)
