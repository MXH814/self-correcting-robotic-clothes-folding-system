"""One local Isaac process; one controller, ledger, carrier and recording per garment."""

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
from a3.gateway.server import Gateway, export, project, with_camera
from tools.simulation.a3.conveyor import BATCH_SIZE, DISTANCE
from tools.simulation.a3.fold_quality import publish
from tools.simulation.a3.live_media import TaskMedia, encoder_path
from tools.simulation.a3.live_web import close_link, release_transfer, save

ROOT = Path(__file__).resolve().parents[3]
ROOT_SIM = Path(__file__).resolve().parent
WORK = Path(os.environ.get("A3_STUDIO_HOME", ROOT / "runs/fold-studio")).resolve()
ROBOT = Path(os.environ.get("ROBOTICS_ROOT", "E:/Robotics")).resolve()
SUPERVISOR = {"role": "HOUSEHOLD", "user_id": "local-home", "session_id": "supervisor"}
FINALS = {"COMPLETED", "TERMINATED", "FAILED"}
IDLE_S = 20 * 60
# Max movement of any tracked cloth point over the last 12 infeed ticks, in metres.
DOCK_SPAN_M = .002


def read_batch(raw, pid):
    """Keep one immutable identity for each load, from boot until shutdown."""
    batch = json.loads(raw)
    items = batch["items"]
    loaded = batch["loaded_step"]
    if (batch["pid"] != pid or type(loaded) is not int or loaded < 1
            or len(items) != BATCH_SIZE
            or any(r["piece"] != i or r["start_x_m"] != i*DISTANCE
                   for i, r in enumerate(items, 1))):
        raise RuntimeError("BAD_PREPARATION")
    for key in ("carrier", "mesh", "particle_system"):
        paths = {r[key] for r in items}
        if len(paths) != BATCH_SIZE or not all(p.startswith("/World/") for p in paths):
            raise RuntimeError("BAD_PREPARATION")
    return items, loaded, sha256(raw).hexdigest()


def matches_load(profile, number, items, loaded, digest, last_step):
    previous = last_step if number > 1 else None
    return (1 <= number <= BATCH_SIZE and profile.get("batch_size") == BATCH_SIZE
            and profile.get("batch_sha256") == digest and profile.get("loaded_step") == loaded
            and profile.get("previous_step") == previous
            and profile.get("first_step") == (loaded if previous is None else previous+1)
            and all(profile.get(k) == value for k, value in items[number-1].items()))


class Studio(Gateway):
    def __init__(self, port):
        super().__init__(None, port=port)
        self.gate = threading.RLock()
        self.nonce = secrets.token_urlsafe(32)
        self.requests = Queue()
        self.phase = "idle"
        self.ticket = self.owner = self.driver = None
        self.feeding = self.remove_previous = False
        self.piece = self.sent = 0
        self.archive = {}
        self.encoder_thread = None
        self.dock_seen = False
        self.choice = None
        self.process = self.control = self.output = self.path = None
        self.version = uuid4().hex
        self.last_intent = 0
        self.transition = time.monotonic()
        self.measured = self.initialized = False
        self.last_touch = time.monotonic()
        self.problem = ""
        self.closing = False
        self.episode_cursor = 0
        self.dispatcher = threading.Thread(target=self.worker, daemon=True)
        self.dispatcher.start()

    def view(self):
        packet = self.engine.snapshot(SUPERVISOR, after=self.episode_cursor)
        self.episode_cursor = packet["cursor"]
        return packet["view"]

    def starting_ok(self, v):
        return bool(
            self.initialized
            and self.phase == "active"
            and not v.get("task_id")
            and v["state"] == "READY"
            and v["stop"] == "CONFIRMED"
            and not v.get("pending_stop")
            and v.get("profile_version") == PROFILE.version
            and "START" in v["allowed"]
            and (self.path / "media/preview.jpg").is_file()
            and self.media.infeed
        )

    def claim(self, ticket, session):
        # Only the initiating page may claim this item, once. No ticket on reload.
        if not ticket or self.ticket != ticket or self.phase != "active":
            return False
        self.ticket = None
        self.owner = self.driver = session
        return True

    def consume_start(self, session):
        if not session or session != self.owner or not self.dock_seen:
            return False
        self.owner = None
        return (self.starting_ok(self.view())
                and self.preview_digest == sha256((self.path / "media/preview.jpg").read_bytes()).digest())

    def switchable(self, view=None):
        if self.closing:
            return False
        if self.phase in ("idle", "error"):
            return self.process is None or self.process.poll() is not None
        if self.phase != "active" or time.monotonic() - self.last_intent < 0.8:
            return False
        v = self.view() if view is None else view
        if v.get("pending_stop") or v["stop"] != "CONFIRMED":
            return False
        if v["state"] == "READY":
            return not v["task_id"] and "START" in v["allowed"]
        if v["state"] not in FINALS:
            return False
        if v["state"] == "COMPLETED":
            if not self.measured:
                return False
            if v["result"].get("quality") == "PASS":
                return self.media.transfer(v) in ("DELIVERED", "BLOCKED")
        return True

    def line_state(self, v, session=None):
        stage = self.media.transfer(v) if v else None
        available = self.switchable(v)
        held = bool(v and available and v["state"] in FINALS and stage != "DELIVERED")
        finished = bool(self.piece == BATCH_SIZE and v and available and v["state"] in FINALS)
        return dict(piece=self.piece, total=BATCH_SIZE, finished=finished,
                    sent=self.sent + int(stage == "DELIVERED"),
                    feeding=self.feeding and not held and not finished, held=held, available=available,
                    operator=bool(session and session == self.driver))

    def advance(self, version, session, task, frame):
        """One authenticated, idempotently versioned downstream handoff."""
        with self.gate:
            if (self.phase != "active" or version != self.version or not self.feeding
                    or self.piece >= BATCH_SIZE or not session or session != self.driver or not task):
                return False
            v = self.view()
            if (v["task_id"] != task or v["state"] != "COMPLETED" or not self.switchable(v)
                    or v["result"].get("quality") != "PASS"
                    or self.media.transfer(v) != "DELIVERED" or not self.media.metrics
                    or not self.media.metrics.matches(self.engine.record(SUPERVISOR, task))):
                return False
            latest = self.media.latest(task)
            if not latest or str(latest[0]) != frame:
                return False
            return self.select("line", version)

    def drain(self, version):
        """Latch immediately under the same lock as advance; never interrupt a fold."""
        with self.gate:
            if version != self.version or self.phase not in ("active", "warming", "resetting"):
                return False
            self.feeding = False
            return True

    def remember(self, folder, media, engine, number, task):
        # Keep only the index and the media reader in memory. Never merge the
        # previous garment's events, camera or controller into the next engine.
        record = engine.record(SUPERVISOR, task)
        row, = engine.history(SUPERVISOR)["items"]
        if row["task_id"] != task or record["view"]["task_id"] != task:
            raise RuntimeError("LINE_RECORD_MISMATCH")
        row.update(piece=number, transfer=media.transfer(record["view"]))
        save(folder/"item.json", dict(row=row, record=project(with_camera(record, media)),
                                     export=export(record)))
        self.archive[task] = (row, media)
        # The immutable frames and ledger are complete. Encode this item's
        # MP4 alongside preparation of the next one. TaskMedia serializes
        # concurrent replay requests and atomically publishes the result.
        self.finish_encoding()
        self.encoder_thread = threading.Thread(target=self.encode_replay, args=(media, task), daemon=True)
        self.encoder_thread.start()

    @staticmethod
    def encode_replay(media, task):
        try:
            media.video(task)
        except (OSError, RuntimeError):
            print("REPLAY_UNAVAILABLE", flush=True)

    def finish_encoding(self):
        if self.encoder_thread is not None:
            self.encoder_thread.join()
            self.encoder_thread = None

    def history(self, principal, outcome, before):
        # Engine validates both filters. Its private row ids start at 1 on
        # every item; use stable production numbers for across-item pagination.
        current = self.engine.history(principal, outcome=outcome, before=before)
        items = []
        if current["items"] and (before is None or self.piece < before):
            row, = current["items"]
            items.append(dict(row, piece=self.piece, transfer=self.media.transfer(self.view())))
        for row, _ in reversed(self.archive.values()):
            if ((before is None or row["piece"] < before)
                    and (outcome is None or row["outcome"] == outcome)):
                items.append(row)
                if len(items) > 12:
                    break
        return dict(read_only=True, items=items[:12],
                    next_before=items[11]["piece"] if len(items) > 12 else None)

    def overview(self):
        with self.gate:
            v = self.view() if self.phase == "active" else None
            data = {
                "station": "line",
                "continuous": True,
                "phase": self.phase,
                "current": self.choice,
                "version": self.version,
                **self.line_state(v),
                "message": self.problem,
                "warm": self.process is not None
                and self.process.poll() is None
                and self.control is not None,
                "elapsed": round(time.monotonic() - self.transition),
                "nonce": self.nonce,
            }
            if v is not None:
                data.update(state=v["state"], prepared=self.starting_ok(v), arrivals=len(self.media.infeed),
                            dock_only=bool(self.path and (self.path / "handoff.json").is_file()))
            return data

    def select(self, name, version, *, remove=False):
        with self.gate:
            if (
                self.closing
                or version != self.version
                or not self.switchable()
                or name not in ("line", "off")
            ):
                return False
            if name == "line":
                if self.phase == "active":
                    v = self.view()
                    if self.piece >= BATCH_SIZE or v["state"] not in FINALS or not v["task_id"]:
                        return False
                    held = self.media.transfer(v) != "DELIVERED"
                    if remove != held:
                        return False
                elif remove:
                    return False
                if WORK.exists() and shutil.disk_usage(WORK).free < 2 * 1024**3:
                    self.feeding = False
                    self.problem = "磁盘可用空间不足 2 GB，已停止进料。"
                    return False
                if self.phase in ("idle", "error"):
                    self.piece = self.sent = 0
                    self.archive.clear()
                elif not remove:
                    self.sent += 1
                self.piece += 1
            self.feeding = name == "line"
            self.remove_previous = remove
            self.driver = None
            self.problem = ""
            self.version = uuid4().hex
            self.transition = self.last_touch = time.monotonic()
            reusable = self.control is not None
            self.phase = "stopping" if name == "off" else ("resetting" if reusable else "warming")
            self.choice = name if name != "off" else None
            self.ticket = secrets.token_urlsafe(32) if self.choice else None
            self.owner, self.dock_seen = None, False
            self.requests.put((name, self.version))
            return True

    def boot(self):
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
            "line",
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
        self.sim_pid = ack["pid"]
        raw = (self.output/"batch.json").read_bytes()
        self.manifest, self.loaded, self.batch_digest = read_batch(raw, self.sim_pid)
        self.last_step = self.loaded
        print("ISAAC_READY", self.sim_pid, flush=True)

    def shutdown_kit(self):
        self.finish_encoding()
        proc, channel = self.process, self.control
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

    def review_tick(self, deadline):
        """Advance the current review under gate. Once closed, ignore late files."""
        if self.measured:
            return None
        v = self.view()
        if v["state"] != "COMPLETED" or v["stop"] != "CONFIRMED" or v.get("pending_stop"):
            return deadline
        now = time.monotonic()
        if deadline is None:
            deadline = now + 30
        if now >= deadline:
            self.media.metrics = None
            print("QUALITY_UNAVAILABLE: timed out awaiting evidence", flush=True)
        elif not publish(self.engine, self.path, self.media, self.fingerprint):
            return deadline
        elif self.media.metrics is not None:
            release_transfer(self.engine, self.path, self.media)
        # Both the snapshot and the authenticated video route read this same
        # completion state. Invalid or missing data can never unlock outfeed.
        self.media.collecting = None
        self.media.review_done = self.measured = True
        return None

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
                    review_deadline = self.review_tick(review_deadline)
                    if time.monotonic() - self.last_touch > IDLE_S and self.switchable():
                        self.select("off", self.version)

    def play(self, name, run):
        self.boot()
        number = self.piece
        with self.gate:
            self.phase = "resetting"
            self.transition = time.monotonic()
        write(self.control, {"case": name, "run": run, "remove": self.remove_previous})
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
                or profile["early_open"]
                or not matches_load(profile, number, self.manifest, self.loaded, self.batch_digest, self.last_step)
                or profile.get("station") != "line"
                or not 0 <= profile.get("dock_span_m", float("inf")) <= DOCK_SPAN_M
                or not (folder / "infeed.json").is_file()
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
            if not media.infeed:
                raise RuntimeError("BAD_PREPARATION")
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
                    self.preview_digest = sha256((folder / "media/preview.jpg").read_bytes()).digest()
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
                        self.remember(folder, media, engine, number, v["task_id"])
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
        ack = read(self.control, 15)
        if (ack.get("done") != run or type(ack.get("last_step")) is not int
                or ack["last_step"] <= profile["first_step"]):
            raise RuntimeError("RESET_FAILED")
        self.last_step = ack["last_step"]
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
                        self.piece = self.sent = 0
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
                    self.feeding = False
                    self.engine = self.media = None
                    self.problem = {
                        "NO_ISAAC": "请在 Windows 工作站配置 ROBOTICS_ROOT 和 Isaac Sim 4.5.0。",
                        "BUSY": "检测到其他 Isaac 进程。请结束原仿真后重试。",
                        "SPACE": "剩余空间不足，请先为本次仿真预留 2 GB。",
                        "BAD_PREPARATION": "未收到完整的准备记录，请检查工位后重新启动流水线。",
                        "WARMUP_TIMEOUT": "预热超时，请重新进入。",
                    }.get(reason, "仿真连接中断，已停止接收操作。请检查工位后重新启动流水线。")

    def finish(self):
        with self.gate:
            self.closing = True
            self.requests.put(("quit", None))
        self.dispatcher.join(45)
