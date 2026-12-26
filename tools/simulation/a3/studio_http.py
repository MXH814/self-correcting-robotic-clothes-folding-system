"""Single-origin classroom UI. Only the local household app can submit requests."""

import argparse
import re
import signal
import threading
import time

from a3.gateway.server import STATIC, Handler

from .studio import ROOT, SCENES, Studio

PUBLIC = ROOT / "prototypes/a3"
RESOURCES = {
    **STATIC,
    "/task": STATIC["/"],
    "/studio.css": ("studio.css", "text/css"),
    "/choose.js": ("choose.js", "text/javascript"),
    "/studio.js": ("studio.js", "text/javascript"),
}


def studio_page():
    # Both routes use the normal household page. Only this optional gateway
    # installs the scene picker and the link to the already prepared task.
    template = (PUBLIC / "index.html").read_bytes()
    return template.replace(b"<!-- workstation -->", (PUBLIC / "studio.html").read_bytes(), 1)


class StudioHandler(Handler):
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
        return super().reply(code, body, mime, headers)

    def recording(self, file):
        if not file.is_file() or not file.stat().st_size:
            return self.error(404, "RECORDING_UNAVAILABLE")
        size = file.stat().st_size
        start, end = 0, size - 1
        byte_range = self.headers.get("Range")
        if byte_range:
            match = re.fullmatch(r"bytes=([0-9]{0,17})-([0-9]{0,17})", byte_range)
            if match and any(match.groups()):
                first, last = match.groups()
                if first:
                    start = int(first)
                    if last:
                        end = min(int(last), end)
                else:
                    start = max(0, size - int(last))
            else:
                start = size
            if start > end:
                return self.reply(416, b"", "video/webm", {"Content-Range": f"bytes */{size}"})
        self.send_response(206 if byte_range else 200)
        if byte_range:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Type", "video/webm")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Content-Disposition", "inline")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "private, max-age=600")
        self.end_headers()
        with file.open("rb") as clip:
            clip.seek(start)
            remaining = end - start + 1
            while remaining:
                chunk = clip.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def body(self):
        data = super().body()
        if self.path == "/api/v1/intents":
            if data.get("action") == "START":
                payload = data.get("payload")
                if not isinstance(payload, dict) or set(payload) != {"profile_version"}:
                    raise ValueError("INVALID_START")
                # Only the prepared Isaac scene, never a hidden UI choice, supplies readiness.
                payload["prepared"] = self.server.starting_ok(self.server.view())
            self.server.last_intent = self.server.last_touch = time.monotonic()
        return data

    def handle_api(self):
        s = self.server
        post = self.command == "POST"
        if (
            "http://" + self.headers.get("Host", "") != s.origin
            or self.headers.get("Origin", s.origin) != s.origin
            or self.headers.get("Sec-Fetch-Site") == "cross-site"
            and (post or self.path not in ("/", "/task"))
        ):
            return self.error(403, "LOCAL_ORIGIN_REQUIRED")
        if not post and self.path in RESOURCES:
            name, kind = RESOURCES[self.path]
            return self.reply(
                200, studio_page() if name == "index.html" else (PUBLIC / name).read_bytes(), kind
            )
        if not post and re.fullmatch(r"/[ABC]\.webm", self.path):
            return self.recording(s.recordings[self.path[1]])
        if not post and self.path == "/favicon.ico":
            return self.reply(204, b"", "image/x-icon")
        if self.path == "/studio" and not post:
            return self.reply(200, s.overview())
        if self.path in ("/studio/select", "/studio/join", "/studio/off", "/studio/present") and post:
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
                    return self.reply(200, dict(**session, scene=s.choice, version=s.version))
                if self.path == "/studio/present":
                    if s.window and s.phase == "active" and s.choice == "B" and s.starting_ok(s.view()):
                        return self.reply(200, s.overview())
                    if not s.select("B", s.version, present=True):
                        return self.error(409, "SCENE_LOCKED")
                    return self.reply(202, s.overview())
                name = "off" if self.path.endswith("/off") else obj.get("case")
                if not isinstance(name, str) or name not in SCENES and self.path != "/studio/off":
                    return self.error(422, "INVALID_SCENE")
                if not s.select(name, obj["version"]):
                    return self.error(409, "SCENE_LOCKED")
                return self.reply(202, s.overview())
        if not self.path.startswith("/api/v1/") or self.path.split("?")[0] == "/api/v1/session":
            return self.error(404, "NOT_FOUND")
        with s.gate:
            if s.phase != "active" or not s.engine:
                return self.error(409, "SCENE_CHANGED")
            return super().handle_api()


def main(port, *, present=False):
    with Studio(port) as s:
        s.RequestHandlerClass = StudioHandler
        if present:
            s.select("B", s.version, present=True)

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
    parser.add_argument(
        "--present", action="store_true", help="Preload B in a visible, view-only Isaac window"
    )
    opts = parser.parse_args()
    main(opts.port, present=opts.present)
