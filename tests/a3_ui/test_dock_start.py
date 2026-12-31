from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from a3.adapter.sleeve import PROFILE
from tools.simulation.a3.live_media import TaskMedia
from tools.simulation.a3.studio import Studio


class DockGate(unittest.TestCase):
    def setUp(self):
        self.s = s = Studio.__new__(Studio)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        s.path = Path(temp.name)
        folder = s.path / "media"
        (folder / "infeed").mkdir(parents=True)
        (folder / "infeed/0000.jpg").write_bytes(b"arrival")
        self.preview = folder / "preview.jpg"
        self.preview.write_bytes(b"docked")
        s.preview_digest = sha256(self.preview.read_bytes()).digest()
        s.media = TaskMedia(folder, "")
        s.ticket, s.owner, s.dock_seen = "episode", None, False
        s.phase, s.initialized = "active", True
        self.v = dict(state="READY", stop="CONFIRMED", pending_stop=False,
                      allowed=["START"], profile_version=PROFILE.version)
        s.view = lambda: self.v

    def test_only_selector_can_start_once_after_preview(self):
        s = self.s
        self.assertFalse(s.claim(None, "viewer"))
        self.assertFalse(s.claim("expired", "viewer"))
        self.assertTrue(s.claim("episode", "selector"))
        self.assertFalse(s.claim("episode", "viewer"))
        self.assertFalse(s.consume_start("selector"))
        s.dock_seen = True
        self.assertFalse(s.consume_start("viewer"))
        self.assertTrue(s.consume_start("selector"))
        self.assertFalse(s.consume_start("selector"))

    def test_invalid_or_replaced_preview_is_not_consent(self):
        s = self.s
        s.claim("episode", "selector")
        s.dock_seen = True
        self.preview.write_bytes(b"another episode")
        self.assertFalse(s.consume_start("selector"))
        self.preview.unlink()
        self.assertFalse(s.starting_ok(self.v))

    def test_reject_pending_stop_or_stale_scene(self):
        s = self.s
        for change in (dict(stop="UNCONFIRMED"), dict(pending_stop=True), dict(task_id="old"),
                       dict(state="PAUSED"), dict(allowed=[]), dict(profile_version="old")):
            self.assertFalse(s.starting_ok(dict(self.v, **change)))
        s.phase = "resetting"
        self.assertFalse(s.starting_ok(self.v))
