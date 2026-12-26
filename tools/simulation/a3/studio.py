"""One local Isaac process; one fresh controller, ledger and camera per selected scene."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from hashlib import sha256
from multiprocessing.connection import Client
from pathlib import Path
from queue import Empty, Queue
from uuid import uuid4

from a3.adapter import create_adapter, fold
from a3.adapter.sleeve import PROFILE, read, write
from a3.core.engine import Engine
from a3.gateway.server import Gateway
from tools.simulation.a3.fold_quality import publish
from tools.simulation.a3.live_media import TaskMedia, encoder_path
from tools.simulation.a3.live_web import close_link, save

ROOT = Path(__file__).resolve().parents[3]
ROOT_SIM = Path(__file__).resolve().parent
WORK = Path(os.environ.get("A3_STUDIO_HOME", ROOT / "runs/fold-studio")).resolve()
ROBOT = Path(os.environ.get("ROBOTICS_ROOT", "E:/Robotics")).resolve()
SUPERVISOR = {"role": "HOUSEHOLD", "user_id": "local-home", "session_id": "supervisor"}
SCENES = {"A": "正常折叠", "B": "滑脱重抓", "C": "输入缺失"}
FINALS = {"COMPLETED", "TERMINATED", "FAILED"}
IDLE_S = 20 * 60


class Studio(Gateway):
    def __init__(self, port):
        super().__init__(None, port=port)
        self.gate = threading.RLock()
        self.nonce = secrets.token_urlsafe(32)
        self.requests = Queue()
        self.phase = "idle"
        self.choice = None
        self.process = self.control = self.output = self.path = None
        self.version = uuid4().hex
        self.last_intent = 0
        self.transition = time.monotonic()
        self.measured = self.initialized = False
        self.last_touch = time.monotonic()
        self.problem = ""
        self.closing = False
        self.window = False
        self.request_window = False
        self.episode_cursor = 0
        self.recordings = {key: WORK / "recordings" / (key + ".webm") for key in SCENES}
        self.dispatcher = threading.Thread(target=self.worker, daemon=True)
        self.dispatcher.start()

    def view(self):
        packet = self.engine.snapshot(SUPERVISOR, after=self.episode_cursor)
        self.episode_cursor = packet["cursor"]
        return packet["view"]

    def starting_ok(self, v):
        return bool(
            self.initialized
            and not v.get("task_id")
            and v["state"] == "READY"
            and v["stop"] == "CONFIRMED"
            and not v.get("pending_stop")
            and v.get("profile_version") == PROFILE.version
            and "START" in v["allowed"]
            and (self.path / "media/preview.jpg").is_file()
        )

    def switchable(self, view=None):
        if self.phase in ("idle", "error"):
            return self.process is None or self.process.poll() is not None
        if self.closing or self.phase != "active" or time.monotonic() - self.last_intent < 0.8:
            return False
        v = self.view() if view is None else view
        if v.get("pending_stop") or v["stop"] != "CONFIRMED":
            return False
        if v["state"] == "READY":
            return not v["task_id"] and "START" in v["allowed"]
        if v["state"] not in FINALS:
            return False
        return v["state"] != "COMPLETED" or self.measured

    def overview(self):
        with self.gate:
            v = self.view() if self.phase == "active" else None
            data = {
                "recordings": [k for k, p in self.recordings.items() if p.is_file()],
                "phase": self.phase,
                "current": self.choice,
                "version": self.version,
                "linked": self.window or self.request_window,
                "available": self.switchable(v),
                "message": self.problem,
                "warm": self.process is not None
                and self.process.poll() is None
                and self.control is not None,
                "elapsed": round(time.monotonic() - self.transition),
                "nonce": self.nonce,
            }
            if v is not None:
                data.update(state=v["state"], prepared=self.starting_ok(v))
            return data

    def select(self, name, version, *, present=False):
        with self.gate:
            if (
                self.closing
                or version != self.version
                or not self.switchable()
                or (name not in SCENES and name != "off")
            ):
                return False
            if present and name != "B":
                return False
            self.request_window = name != "off" and (present or self.window)
            self.problem = ""
            self.version = uuid4().hex
            self.transition = self.last_touch = time.monotonic()
            reusable = self.control and (not self.request_window or self.window)
            self.phase = "stopping" if name == "off" else ("resetting" if reusable else "warming")
            self.choice = name if name != "off" else None
            self.requests.put((name, self.version))
            return True

    def boot(self):
        # An existing visible Kit serves both views. Only upgrading a hidden
        # session to a visible one needs a new process, after a safe switch.
        if self.request_window and self.control and not self.window:
            self.shutdown_kit()
        if self.process is not None and self.process.poll() is None:
            if self.control is None:
                raise RuntimeError("BUSY")
            return
        if sys.platform != "win32" or not (ROBOT / "isaacsim-4.5.0/python.bat").is_file():
            raise RuntimeError("NO_ISAAC")
        WORK.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(WORK).free < 2 * 1024**3:
            raise RuntimeError("SPACE")
        existing = subprocess.run(
            ["tasklist.exe", "/FI", "IMAGENAME eq kit.exe", "/FO", "CSV", "/NH"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=10,
            check=True,
        )
        if b'"kit.exe"' in existing.stdout.lower():
            raise RuntimeError("BUSY")
        directory = WORK / "runs" / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8])
        directory.mkdir(parents=True, exist_ok=False)
        self.output = directory
        env = dict(
            os.environ,
            ROBOTICS_ROOT=str(ROBOT),
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONUTF8="1",
            MKL_CBWR="COMPATIBLE",
            MKL_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
            NUMEXPR_NUM_THREADS="1",
            A3_CORE_PYTHON=sys.executable,
            PYTHONPATH=os.pathsep.join([str(ROBOT / "python-deps"), str(ROBOT / "DexGarmentLab")]),
        )
        address = r"\\.\pipe\studio-" + uuid4().hex
        self.auth = secrets.token_bytes(32)
        command = [
            str(ROBOT / "isaacsim-4.5.0/python.bat"),
            "-u",
            str(ROOT_SIM / "workstation.py"),
            str(directory),
            "fold-studio",
        ]
        with (directory / "isaac.log").open("wb") as log:
            self.process = proc = subprocess.Popen(
                command,
                cwd=ROBOT / "DexGarmentLab",
                env=env,
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        proc.stdin.write(
            (
                json.dumps(
                    {
                        "address": address,
                        "key": self.auth.hex(),
                        "visible": self.request_window,
                        "home": self.origin,
                    }
                )
                + "\n"
            ).encode("ascii")
        )
        proc.stdin.close()
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError("WARMUP_FAILED")
            try:
                self.control = Client(address, family="AF_PIPE", authkey=self.auth)
                break
            except FileNotFoundError:
                time.sleep(0.25)
        if self.control is None:
            raise TimeoutError("WARMUP_TIMEOUT")
        ack = read(self.control, 5)
        if ack.get("status") != "ready":
            raise RuntimeError("RESET_FAILED")
        if ack.get("visible") is not self.request_window:
            raise RuntimeError("VIEW_NOT_READY")
        self.window = self.request_window
        self.sim_pid = ack["pid"]
        print("ISAAC_READY", self.sim_pid, flush=True)

    def shutdown_kit(self):
        proc, channel = self.process, self.control
        self.window = False
        self.control = None
        if channel:
            try:
                write(channel, {"stop": True})
            except (OSError, EOFError):
                pass
            channel.close()
        if proc:
            try:
                proc.wait(timeout=25)
            except subprocess.TimeoutExpired:
                print("WAITING_FOR_ISAAC_EXIT", flush=True)
                if not self.closing:
                    raise RuntimeError("BUSY")
        if proc is None or proc.poll() is not None:
            self.process = None

    def next_job(self):
        review_deadline = None
        while True:
            try:
                return self.requests.get(timeout=0.09)
            except Empty:
                pass
            if self.process and self.process.poll() is not None:
                raise RuntimeError("CONNECTION_LOST")
            if self.phase == "active":
                with self.gate:
                    if self.phase != "active":
                        continue
                    if not self.measured:
                        v = self.view()
                        if (
                            v["state"] == "COMPLETED"
                            and v["stop"] == "CONFIRMED"
                            and not v.get("pending_stop")
                        ):
                            if review_deadline is None:
                                review_deadline = time.monotonic() + 30
                            if publish(self.engine, self.path, self.media, self.fingerprint):
                                self.measured = True
                            elif time.monotonic() >= review_deadline:
                                # Unavailable evidence stays unassessed; never invent a grade.
                                self.media.collecting = None
                                self.measured = True
                                print("QUALITY_UNAVAILABLE: timed out awaiting evidence", flush=True)
                    # The interactive window remains available for a live presentation.
                    if (
                        not self.window
                        and time.monotonic() - self.last_touch > IDLE_S
                        and self.switchable()
                    ):
                        self.select("off", self.version)

    def play(self, name, run):
        self.boot()
        with self.gate:
            self.phase = "resetting"
            self.transition = time.monotonic()
        write(self.control, {"case": name, "run": run})
        msg = read(self.control, 60)
        if not msg.get("channel", "").startswith("\\\\.\\pipe\\fold-episode-"):
            raise RuntimeError("RESET_FAILED")
        folder = self.output / run / name
        pipe = Client(msg["channel"], family="AF_PIPE", authkey=self.auth)
        link = create_adapter({"mode": "isolated_simulation", "transport": fold.VERSION, "pipe": pipe})
        try:
            data = (folder / "profile.json").read_bytes()
            profile = json.loads(data)
            if (
                profile["pid"] != self.sim_pid
                or profile["early_open"] != (name == "B")
                or not profile.get("prepared")
                or not profile.get("reference")
                or not (folder / "media/preview.jpg").is_file()
            ):
                raise RuntimeError("BAD_PREPARATION")
            digest = sha256(data).hexdigest()
            encoder = next(
                (ROBOT / "python-deps/imageio_ffmpeg/binaries").glob("ffmpeg*.exe"), encoder_path()
            )
            media = TaskMedia(folder / "media", str(encoder))
            with Engine(
                link,
                db=folder / "events.sqlite3",
                clock=time.perf_counter,
                profile=PROFILE,
                source="simulation",
                detector=fold.fold_detector(),
                expected_capabilities=fold.CAPABILITIES_SHA256,
            ) as engine:
                engine.start(0.008)
                limit = time.monotonic() + 10
                while "START" not in engine.snapshot(SUPERVISOR)["view"]["allowed"]:
                    if time.monotonic() > limit:
                        raise RuntimeError("NOT_READY")
                    time.sleep(0.05)
                with self.gate:
                    with self.lock:
                        self.sessions.clear()
                    self.engine, self.path, self.media = engine, folder, media
                    self.fingerprint = digest
                    self.episode_cursor = 0
                    self.last_intent = 0
                    self.media_cursor, self.source = 0, None
                    self.measured, self.initialized = False, True
                    self.last_touch = time.monotonic()
                    self.phase = "active"
                print("STAGE_READY", name, run[:8], self.sim_pid, flush=True)
                try:
                    following = self.next_job()
                    v = self.view()
                    if v["state"] in FINALS and v["task_id"]:
                        try:
                            media.video(v["task_id"])
                        except (OSError, RuntimeError):
                            print("REPLAY_UNAVAILABLE", flush=True)
                finally:
                    with self.gate:
                        if self.phase == "active":
                            self.phase = "stopping"
                        self.initialized = False
                        self.engine = None
                        self.media = None
                        with self.lock:
                            self.sessions.clear()
        finally:
            try:
                save(folder / "transport.json", {"pid": os.getpid(), "trace": link.trace})
            finally:
                close_link(link)
        if read(self.control, 15) != {"done": run}:
            raise RuntimeError("RESET_FAILED")
        return following

    def worker(self):
        job = None
        while True:
            try:
                name, run = job or self.requests.get()
                job = None
                if name in ("off", "quit"):
                    self.shutdown_kit()
                    with self.gate:
                        self.phase = "idle"
                        self.choice = None
                    if name == "quit":
                        return
                    continue
                job = self.play(name, run)
            except Exception as exc:  # noqa: BLE001 - isolate the worker and disable task endpoints
                reason = str(exc)
                traceback.print_exc()
                with self.gate:
                    self.phase = "stopping"
                try:
                    self.shutdown_kit()
                except RuntimeError as shutdown_error:
                    reason = str(shutdown_error)
                with self.gate:
                    self.phase = "error"
                    self.request_window = False
                    self.engine = self.media = None
                    self.problem = {
                        "NO_ISAAC": "请在 Windows 工作站配置 ROBOTICS_ROOT 和 Isaac Sim 4.5.0。",
                        "BUSY": "检测到其他 Isaac 进程。请在结束原任务后从联动入口启动。",
                        "VIEW_NOT_READY": "未接通 Isaac 窗口，请重新打开联动演示。",
                        "SPACE": "剩余空间不足，请先为本次仿真预留 2 GB。",
                        "BAD_PREPARATION": "未收到完整的准备记录，请重新选择场景。",
                        "WARMUP_TIMEOUT": "预热超时，请重新进入。",
                    }.get(reason, "仿真连接中断，已停止接收操作。请重新选择场景。")

    def finish(self):
        with self.gate:
            self.closing = True
            self.requests.put(("quit", None))
        self.dispatcher.join(45)
