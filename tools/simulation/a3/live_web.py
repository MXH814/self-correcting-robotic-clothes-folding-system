"""Local composition root. Engine owns every order. No Isaac imports in this process."""
from hashlib import sha256
import json
from multiprocessing.connection import Client
import os
from pathlib import Path
import subprocess
import sys
import threading
from time import perf_counter, sleep

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from a3.adapter import create_adapter
from a3.adapter.sleeve import CAPABILITIES_SHA256, PROFILE, VERSION, read, sleeve_detector, write
from a3.core.engine import Engine
from a3.gateway.server import Gateway
from tools.simulation.a3.live_media import TaskMedia


def save(path, row):
    with path.open("x", encoding="utf8") as f:
        json.dump(row, f, allow_nan=False)


def close_link(link):
    """After the engine stops, keep the reader open until the device stops writing."""
    pipe = link.pipe
    try:
        session = link.caps["device_session"]
        write(pipe, dict(close=True, device_session=session))
        deadline = perf_counter() + 2
        while True:
            remaining = deadline - perf_counter()
            if remaining <= 0:
                raise TimeoutError("CLOSE_TIMEOUT")
            message = read(pipe, remaining)
            if message == {"closed": session}:
                return
            # Only a heartbeat can be discarded. Late movement or stop evidence
            # makes the capture incomplete and must not be treated as an ACK.
            if message.get("event") != "HEARTBEAT" or message.get("device_session") != session:
                raise ValueError("UNEXPECTED_FEEDBACK_AT_CLOSE")
    finally:
        pipe.close()


def run(out, name):
    address, key = json.loads(sys.stdin.readline())
    def connect():
        return Client(address, family="AF_PIPE", authkey=bytes.fromhex(key))

    scenario = name.removeprefix("joint-")
    folding = scenario.startswith("fold-")
    version, detector, expected = VERSION, sleeve_detector(), CAPABILITIES_SHA256
    if folding:
        from a3.adapter import fold
        from tools.simulation.a3.fold_quality import publish
        # Before connecting the engine or exposing the household session.
        profile_digest = sha256((out/"profile.json").read_bytes()).hexdigest()
        version, detector, expected = fold.VERSION, fold.fold_detector(), fold.CAPABILITIES_SHA256
    link = create_adapter(dict(mode="isolated_simulation", transport=version, pipe=connect()))
    try:
        with Engine(link, db=out/"events.sqlite3", clock=perf_counter, profile=PROFILE,
                    source="simulation", detector=detector,
                    expected_capabilities=expected) as engine:
            engine.start(.008)
            media = TaskMedia(out/"media", os.environ.get("A3_VIDEO_ENCODER"))
            with Gateway(engine, media=media) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = server.origin+"/#"+next(k for k,v in server.keys.items() if v[0]=="HOUSEHOLD")
                    if name == "manual":
                        # This session bootstrap link must never appear in evidence.
                        (out/"open-local.txt").write_text(url, encoding="ascii")
                        end = perf_counter()+300
                        while perf_counter()<end and not (out/"close").exists():
                            sleep(.2)
                    else:
                        script = ROOT/"tests/a3_adapter/live_browser.cjs"
                        proc = subprocess.Popen(["node", str(script), name, str(out)], stdin=subprocess.PIPE)
                        proc.stdin.write(url.encode("ascii"))
                        proc.stdin.close()
                        try:
                            if scenario.removeprefix("fold-") == "disconnect":
                                end = perf_counter()+35
                                while perf_counter() < end and proc.poll() is None:
                                    packet = engine.snapshot(dict(role="HOUSEHOLD",user_id="local-home",
                                                                  session_id="supervisor"))
                                    if packet["view"]["reason_code"] == "ADAPTER_DISCONNECTED":
                                        link.pipe.close()
                                        link.connect(connect())
                                        engine.recover_device()
                                        break
                                    sleep(.03)
                            if folding:
                                end = perf_counter()+310
                                while proc.poll() is None and perf_counter() < end:
                                    if publish(engine, out, media, profile_digest):
                                        item = media.metrics
                                        if media.infeed and item and item.quality == "PASS":
                                            reviewer = dict(role="HOUSEHOLD", user_id="local-home",
                                                            session_id="supervisor")
                                            if not item.matches(engine.record(reviewer, item.task)):
                                                raise RuntimeError("TRANSFER_REVIEW")
                                            save(out/"release.part", dict(task=item.task, stop=item.stop))
                                            (out/"release.part").replace(out/"release.json")
                                            media.release = item.task
                                        break
                                    sleep(.08)
                            if proc.wait(timeout=320 if name.startswith("joint-") else 50):
                                raise RuntimeError("BROWSER_FAILED")
                        finally:
                            if proc.poll() is None:
                                proc.terminate()
                                proc.wait(timeout=5)
                finally:
                    (out/"open-local.txt").unlink(missing_ok=True)
                    server.shutdown()
                    thread.join(3)
                    # Keep a local replay even when the operator never opened it.
                    view = engine.snapshot(dict(role="HOUSEHOLD", user_id="local-home",
                                                session_id="supervisor"))["view"]
                    if view["task_id"] and view["state"] in ("COMPLETED", "TERMINATED", "FAILED"):
                        try:
                            media.video(view["task_id"])
                        except (OSError, RuntimeError):
                            print("REPLAY_UNAVAILABLE", flush=True)
    finally:
        try:
            save(out/"transport.json", dict(pid=os.getpid(), trace=link.trace))
        finally:
            close_link(link)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
