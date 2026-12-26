"""Display the controller's existing stage in Isaac Sim. No actuator callbacks."""

import json
import os
import time

from isaacsim.core.utils.viewports import set_camera_view
from omni import ui
from omni.kit.viewport.utility import capture_viewport_to_file, get_active_viewport

NAMES = {"A": "Normal fold", "B": "Slip and regrasp", "C": "Missing input"}


class PresentationView:
    def __init__(self, app, world, root, home):
        self.app, self.world, self.root = app, world, root
        self.home = home + "/"
        self.next_refresh = 0.0
        self.snapshot = None
        self.ready = False
        self.scenario = None
        self.shown = None
        self.panel = ui.Window(
            "Dual-arm folding",
            width=268,
            height=158,
            visible=True,
            flags=ui.WINDOW_FLAGS_NO_COLLAPSE | ui.WINDOW_FLAGS_NO_CLOSE,
        )
        self.panel.position_x = 1065
        self.panel.position_y = 130
        with self.panel.frame:  # noqa: SIM117 - preserve the native UI layout hierarchy
            with ui.VStack(spacing=5, style={"margin": 3}):
                self.title = ui.Label(
                    "  Preparing the garment", height=22, style={"font_size": 17, "color": 0xFF99DEED}
                )
                self.detail = ui.Label("  Control from the home app", height=19)
                self.open = ui.Button(
                    "Open Home",
                    enabled=False,
                    height=35,
                    clicked_fn=self.open_home,
                    style={
                        "Button": {"background_color": 0xFF665329},
                        "Button.Label": {"font_size": 16, "color": 0xFFE8FFF9},
                    },
                )
                with ui.HStack(height=26, spacing=6):
                    ui.Button("Overview", clicked_fn=lambda: self.camera(False))
                    ui.Button("Top view", clicked_fn=lambda: self.camera(True))
        self.camera(False)

    def camera(self, top):
        viewport = get_active_viewport()
        if viewport:
            viewport.updates_enabled = True
            viewport.camera_path = "/OmniverseKit_Persp"
        set_camera_view(
            eye=[0.0, 0.83, 3.18] if top else [0.12, 2.80, 2.03],
            target=[0.0, 0.62, 0.16],
            camera_prim_path="/OmniverseKit_Persp",
        )

    def open_home(self):
        # This button opens the selector. Only an explicit web START can fold.
        if not self.ready:
            return
        try:
            os.startfile(self.home)
        except OSError:
            self.detail.text = "  " + self.home

    def preparing(self, case):
        self.scenario = case
        self.open.enabled = self.ready = False
        self.title.text = "  " + case + "  |  " + NAMES[case]
        self.detail.text = "  Preparing the garment..."
        self.shown = None

    def show(self, scene):
        self.camera(False)
        for _ in range(6):
            self.world.render()
        self.next_refresh = 0.0
        self.shown = scene.out

    def refresh(self, scene):
        if not self.app.is_running():
            raise EOFError("Isaac window closed")
        now = time.perf_counter()
        if now < self.next_refresh:
            return
        self.next_refresh = now + 0.045
        if not self.ready and scene.p.confirmed and self.shown == scene.out:
            self.open.enabled = self.ready = True
            self.detail.text = "  Control from the home app"
            status = {
                "pid": os.getpid(),
                "case": self.scenario,
                "visible": bool(self.panel.visible),
                "episode": scene.out.parent.name,
                "home": self.home,
                "task": scene.permit.task,
            }
            (scene.out / "window.json").write_text(json.dumps(status), encoding="utf8")
            print("ISAAC_VIEW_READY", self.scenario, os.getpid(), flush=True)
            vp = get_active_viewport()
            if vp:
                try:
                    self.snapshot = capture_viewport_to_file(vp, file_path=str(scene.out / "viewport.png"))
                except (RuntimeError, OSError, ValueError) as exc:
                    print("VIEWPORT_SNAPSHOT_UNAVAILABLE", type(exc).__name__, flush=True)
        # World.render updates Kit UI without advancing the cloth or the arms.
        # On motion ticks, normal scene rendering already updates the viewport.
        self.world.render()
