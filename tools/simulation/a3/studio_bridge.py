"""Reuse Isaac's loaded scene. Run a fresh, independently stopped episode per garment."""

import json
import os
import re
import sys
from multiprocessing.connection import Listener
from uuid import uuid4


def configure():
    global control_address, shared
    data = json.loads(sys.stdin.readline())
    control_address = data["address"]
    shared = bytes.fromhex(data["key"])


def episodes(root, world):
    from a3.adapter.sleeve import read, write

    global control
    with Listener(control_address, family="AF_PIPE", authkey=shared) as listener:  # noqa: SIM117
        with listener.accept() as control:
            write(control, {"status": "ready", "pid": os.getpid()})
            try:
                while True:
                    cmd = read(control, 1800)
                    if cmd == {"stop": True}:
                        return
                    name, run = cmd.get("case"), cmd.get("run")
                    if name != "line" or not re.fullmatch("[a-f0-9]{32}", run):
                        raise ValueError("Invalid line item")
                    parent = root / run
                    parent.mkdir()
                    yield name, parent / name, cmd.get("remove") is True
                    write(control, {"done": run, "last_step": int(world.current_time_step_index)})
            except EOFError:
                return


def serve(scene, faults):
    from a3.adapter.sleeve import write
    from tools.simulation.a3.rest_scene import save

    addr = r"\\.\pipe\fold-episode-" + uuid4().hex
    scene.aborted = False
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
