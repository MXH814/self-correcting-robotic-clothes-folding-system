"""One prepared Isaac scene. No media passes through the control pipe."""
import re
from shutil import which
import subprocess
from threading import Lock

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

    def capture(self, rgb, task=None, moving=False):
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
                kind = "motion" if moving else "observation"
                path = folder / f"{self.index:08d}-{kind}.jpg"
            tmp = path.with_suffix(".part")
            Image.fromarray(rgb).save(tmp, format="JPEG", quality=90)
            tmp.replace(path)
        except (OSError, ValueError) as exc:
            # A failed preview must never grant, extend or interrupt a motion.
            print("CAMERA_FRAME_SKIPPED", type(exc).__name__, flush=True)


class TaskMedia:
    """Read-only view of the local recorder, used by the household gateway."""

    def __init__(self, root, encoder):
        self.root, self.encoder = root, encoder
        self.metrics = None
        self.lock = Lock()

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
