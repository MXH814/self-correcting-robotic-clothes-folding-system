"""One prepared Isaac scene. No media passes through the control pipe."""
import re
from shutil import which
import subprocess
from threading import Lock
from typing import NamedTuple

RESOLUTION = (640, 480)


def encoder_path():
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError, OSError):
        # Keep the camera and stop controls available without MP4 support.
        return which("ffmpeg") or ""


def task_folder(root, task):
    # Only engine-generated UUIDs, never paths supplied by a browser.
    if not isinstance(task, str) or not re.fullmatch("[0-9a-f]{32}", task):
        raise ValueError("INVALID_MEDIA_TASK")
    return root / task


class FrameWriter:
    """Publish only complete, immutable frames. The scene owns this fresh directory."""

    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.index = 0

    def capture(self, rgb, task=None, moving=False, *, kind=None):
        from PIL import Image
        if rgb is None or rgb.shape != (*RESOLUTION[::-1], 3):
            return
        try:
            if task is None:
                path = self.root / "preview.jpg"
            else:
                self.index += 1
                folder = task_folder(self.root, task)
                folder.mkdir(exist_ok=True)
                kind = kind or ("motion" if moving else "observation")
                path = folder / f"{self.index:08d}-{kind}.jpg"
            tmp = path.with_suffix(".part")
            Image.fromarray(rgb).save(tmp, format="JPEG", quality=90)
            tmp.replace(path)
        except (OSError, ValueError) as exc:
            # A failed preview must never grant, extend or interrupt a motion.
            print("CAMERA_FRAME_SKIPPED", type(exc).__name__, flush=True)


class FoldMeasurements(NamedTuple):
    task: str
    stop: str
    evidence: str
    quality: str
    values: dict

    def matches(self, record):
        """The last review and the last rest proof must still describe these values."""
        view = record["view"]
        result = view.get("result", {})
        if (not self.task or not self.stop or not self.evidence or self.task != view.get("task_id")
                or view.get("state") != "COMPLETED" or view.get("stop") != "CONFIRMED"
                or view.get("pending_stop") or self.quality not in ("PASS", "FAIL")
                or self.quality != result.get("quality") or result.get("quality_reason") != "SIMULATION_L01_L08"):
            return False
        review = None
        for event in reversed(record.get("events", ())):
            if event.get("task_id") != self.task:
                continue
            if event["event"] == "EVALUATION" and review is None:
                review = event["details"]
            if event["event"] == "REST_CONFIRMED":
                proof = event["details"].get("evidence") or {}
                return (review is not None and proof.get("stop_request_id") == self.stop
                        and proof.get("task_id") == self.task and event["state"] == "COMPLETED"
                        and review.get("evidence_ref") == self.evidence and review.get("quality") == self.quality
                        and review.get("reason") == result["quality_reason"])
        return False


class TaskMedia:
    """Read-only view of the local recorder, used by the household gateway."""

    def __init__(self, root, encoder):
        self.root, self.encoder = root, encoder
        self.metrics = self.collecting = None
        self.lock = Lock()
        self.infeed = sorted((root / "infeed").glob("????.jpg"))
        self.release = None
        self.review_done = False

    def arrival(self, previous):
        """Each viewer steps through this trial's Isaac arrival before frame zero."""
        if not self.infeed:
            return None
        match = re.fullmatch(r"in([0-9]{1,4})", previous or "")
        index = int(match[1])+1 if match else 0
        if previous == "0" or index >= len(self.infeed):
            return None
        return "in"+str(index), self.infeed[index]

    def transfer(self, view):
        if not self.infeed or view.get("state") != "COMPLETED":
            return None
        if view.get("pending_stop") or view.get("stop") != "CONFIRMED":
            return None
        result = view["result"]
        if result.get("quality_reason") == "NO_REVIEW":
            return None if self.review_done else "INSPECTING"
        if result.get("quality") != "PASS":
            return None
        if not self.release or self.release != view["task_id"]:
            return "WAITING"
        failure = self.root.parent/"delivery-failed"
        if failure.is_file() and failure.read_text(encoding="ascii") == self.release:
            return "BLOCKED"
        marker = self.root.parent/"released"
        if marker.is_file() and marker.read_text(encoding="ascii") == self.release:
            return "DELIVERED"
        return "OUTFEED"

    def latest(self, task):
        if task is None:
            path = self.root / "preview.jpg"
            return (0, path) if path.is_file() else None
        frame = max(task_folder(self.root, task).glob("????????-*.jpg"), default=None)
        if frame:
            return int(frame.name[:8]), frame

    def video(self, task):
        folder = task_folder(self.root, task)
        with self.lock:
            frames = sorted(folder.glob("????????-*.jpg"))
            if not frames:
                return None
            # A no-motion diagnostic retains its single observation. Infeed is
            # a separate preview until this task actually starts a fold.
            if self.infeed and any(f.name.endswith("-motion.jpg") for f in frames):
                # Replay the shared transfer once for this item. The live
                # operator already watched it during the preceding outfeed.
                frames = sorted((self.root/"handoff").glob("????.jpg")) + self.infeed + frames
            dest = folder / "replay.mp4"
            if not dest.is_file():
                self._encode(frames, dest)
            return dest, len(frames), any(f.name.endswith("-motion.jpg") for f in frames)

    def _encode(self, frames, dest):
        if not self.encoder:
            raise RuntimeError("VIDEO_ENCODER_UNAVAILABLE")
        # Fixed cadence gives a readable action review, omitting idle wall time.
        # Hold the endpoints. Never interpolate motion or import an archive.
        tmp = dest.with_suffix(".part.mp4")
        command = [self.encoder, "-nostdin", "-loglevel", "error", "-y",
                   "-f", "image2pipe", "-framerate", "10", "-vcodec", "mjpeg", "-i", "pipe:0",
                   "-vf", "tpad=start_mode=clone:start=5:stop_mode=clone:stop=15",
                   "-an", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
                   "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp)]
        try:
            subprocess.run(command, input=b"".join(f.read_bytes() for f in frames),
                           timeout=8, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            tmp.replace(dest)
        except subprocess.SubprocessError as exc:
            raise RuntimeError("VIDEO_ENCODING_FAILED") from exc
        finally:
            tmp.unlink(missing_ok=True)
