"""Reuse Isaac's loaded scene. Run a fresh, independently stopped episode per selection."""

import json
import os
import re
import sys
from multiprocessing.connection import Listener
from uuid import uuid4

# workstation.py assigns the running SimulationApp only in visible mode.
app = None


def configure():
    global control_address, shared, visible, home
    data = json.loads(sys.stdin.readline())
    control_address = data["address"]
    shared = bytes.fromhex(data["key"])
    visible = data.get("visible") is True
    home = data.get("home", "")
    if visible and not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", home):
        raise ValueError("Invalid local home address")


def attach_window(world, out):
    global window
    from studio_view import PresentationView

    window = PresentationView(app, world, out, home)


def episodes(root):
    from a3.adapter.sleeve import read, write

    global control
    with Listener(control_address, family="AF_PIPE", authkey=shared) as listener:  # noqa: SIM117
        with listener.accept() as control:
            write(control, {"status": "ready", "pid": os.getpid(), "visible": visible})
            try:
                while True:
                    cmd = read(control, 1800)
                    if cmd == {"stop": True}:
                        return
                    name, run = cmd.get("case"), cmd.get("run")
                    if name not in ("A", "B", "C") or not re.fullmatch("[a-f0-9]{32}", run):
                        raise ValueError("Invalid scene")
                    parent = root / run
                    parent.mkdir()
                    yield name, parent / name
                    write(control, {"done": run})
            except EOFError:
                return


def serve(scene, faults):
    from a3.adapter.sleeve import write
    from tools.simulation.a3.rest_scene import save

    addr = r"\\.\pipe\fold-episode-" + uuid4().hex
    scene.aborted = False
    if visible:
        scene.display = window
        window.show(scene)
    try:
        with Listener(addr, family="AF_PIPE", authkey=shared) as listener:
            write(control, {"channel": addr})
            with listener.accept() as pipe:
                scene.loop(pipe, faults)
    finally:
        if scene.p.active or not scene.p.locked:
            scene.emergency()
        save(
            scene.out / "device.json",
            {
                "trial": scene.permit.trial,
                "task": scene.permit.task,
                "dispatches": scene.p.dispatches,
                "trace": scene.trace,
                "stops": scene.stops,
            },
        )
