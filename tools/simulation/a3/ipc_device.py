"""Run the independent core process against a single Isaac step owner."""
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter as clock

from a3.adapter.ipc import DOMAIN, VERSION, Inbox, ProbeGate, require, send
from a3.core.assembly import capability_id


def run_device(port, profile, out, sample, execute):
    from rest_scene import ROOT, save
    port.caps.update(adapter_version=VERSION, clock_domain=DOMAIN,
                     mode="isolated_stop_lab", operations=["HALT","STEP"],
                     stages=["PROBE"], phase_rules={"PROBE":{"NO_GARMENT_HOLD":False}})
    caps = port.capabilities()
    profile.update(caps=caps, capabilities_sha256=capability_id(caps))
    gate = ProbeGate(port, profile["plan"])
    save(out/"frozen.json", profile)
    # Only the trusted local Python interpreter runs the core, without site packages.
    exe = os.environ["A3_CORE_PYTHON"]
    proc = subprocess.Popen([exe, "-I", "-S", str(Path(__file__).with_name("ipc_core.py")), str(out)],
                            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        inbox = Inbox(proc.stdout)
        send(proc.stdin, dict(caps=caps, pid=os.getpid(), digest=profile["capabilities_sha256"]))
        action = None
        for index in range(len(profile["plan"])+1):
            for _ in range(12):
                require(inbox.get()["type"] == "ping", "EXPECTED_PING")
                send(proc.stdin, dict(stamp=clock()))
            if index:
                packet = inbox.get()
                result = gate.step(packet["first"], execute, packet["follow"])
                action = result["action"]
                send(proc.stdin, result)
            halt = inbox.get(.25)
            if halt["operation"] == "CONTINUE_STEP":
                send(proc.stdin, dict(action=gate.advance(halt, execute)))
                halt = inbox.get(.25)
            received = clock()
            gate.halt(halt)
            record = dict(order=halt, halt_received=received, action=action, brake=port.brake,
                          cancelled=port.cancelled, dispatches_before=len(port.dispatches))
            while True:
                for msg in port.poll():
                    send(proc.stdin, msg)
                if port.confirmed or clock()-received > 1.05:
                    break
                port.observe(sample())
            record.update(rows=port.rows, dispatches_after=len(port.dispatches))
            if not port.confirmed:
                save(out/("failed-%02d.json"%index), record)
                raise RuntimeError("NO_REST_WINDOW")
            if action:
                rejected = [gate.step(inbox.get(), execute) for _ in range(2)]
                send(proc.stdin, dict(rejected=rejected))
                record["rejected"] = rejected
            save(out/("device-%02d.json"%index), record)
        require(inbox.get()["type"] == "done", "MISSING_CLOSE")
        require(proc.wait(timeout=5) == 0, "CORE_FAULT")
        save(out/"link.json", dict(device_pid=os.getpid(), core_pid=proc.pid, trials=gate.trials,
                                   dispatches=port.dispatches))
    finally:
        gate.disconnect()
        proc.stdin.close()
        if proc.poll() is None:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=5)
        proc.stdout.close()
