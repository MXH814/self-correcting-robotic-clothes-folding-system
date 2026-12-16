"""Run the extracted Group 3 classroom kit on loopback. Only synthetic devices are created."""
import argparse
import hashlib
import json
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import ExitStack
from pathlib import Path
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parent
CONTRACT = "docs/assignment-3/evidence/ma/check_contract.py"


def verify():
    if not (ROOT / "manifest.json").is_file():
        raise ValueError("Extract the full classroom ZIP, then run start.py in its root.")
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    if manifest["source"] != "synthetic" or manifest["evaluation_eligible"] is not False:
        raise ValueError("Expected the software classroom kit.")
    for name, expected in manifest["files"].items():
        target = (ROOT / name).resolve()
        if not target.is_relative_to(ROOT) or not target.is_file():
            raise ValueError("Missing package file: " + name)
        if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise ValueError("Changed package file: " + name)
    return manifest["revision"]


def open_case(stack, folder, case):
    """Use the synthetic assembly of a3.run, keeping both terminals free of credentials."""
    from a3.adapter import create_adapter
    from a3.core import Engine
    from a3.core.fixtures import FakeAdapter
    from a3.gateway.server import Gateway
    from a3.run import SYNTHETIC_ADAPTER_PROFILE

    if case not in ("C", "D"):
        raise ValueError("Choose C or D.")
    clock = time.perf_counter
    adapter = create_adapter({"mode": "synthetic", "clock": clock, "sink": FakeAdapter(clock, case)})
    if callable(getattr(adapter, "close", None)):
        stack.callback(adapter.close)
    engine = stack.enter_context(Engine(adapter, db=folder / (case + ".sqlite3"), source="synthetic",
                                       clock=clock, isolate=True, profile=SYNTHETIC_ADAPTER_PROFILE))
    engine.start(.05)
    gateway = stack.enter_context(Gateway(engine, "127.0.0.1", 0))
    server = threading.Thread(target=gateway.serve_forever, kwargs={"poll_interval": .1}, daemon=True)
    server.start()
    stack.callback(server.join)
    stack.callback(gateway.shutdown)
    key = next(k for k, (role, _) in gateway.keys.items() if role == "HOUSEHOLD")
    return gateway.origin + "/#" + key


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="Check files, scripted cases and HTTP without a browser")
    cli.add_argument("--case", choices=["C", "D"], help="Open only this case")
    args = cli.parse_args()
    revision = verify()
    print("Group 3  |  software only  |  " + revision[:7], flush=True)
    if args.check:
        for command in (["-m", "a3.run"], [CONTRACT]):
            subprocess.run([sys.executable, "-B", "-S", *command], cwd=ROOT, check=True)
        print("Offline checks passed.")
        return

    # A fresh directory prevents a rehearsal from consuming the next first-return rejection.
    (ROOT / "runs").mkdir(exist_ok=True)
    folder = Path(mkdtemp(prefix="demo-", dir=ROOT / "runs"))
    with ExitStack() as stack:
        for case in (args.case or "DC"):  # Leave C in front for the first demonstration.
            if not webbrowser.open_new_tab(open_case(stack, folder, case)):
                raise OSError("No default browser. See the manual launch instructions.")
            print("Opened " + case + "  |  household session")
        print("Keep this window open. Press Enter here after the demo to stop the service.")
        try:
            input()
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
