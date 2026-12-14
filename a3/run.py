"""One composition root for A3. Use python -m a3.run --help from the repository root."""
import argparse
import importlib
import json
import time
from contextlib import ExitStack
from pathlib import Path

from .core import Engine
from .core.assembly import simulation_options
from .core.demo import run_case, summary
from .core.fixtures import FakeAdapter, HOUSEHOLD
from .core.guards import Profile
from .core.ledger import read_record
from .core.replay import read


# The current joined software gate admits only the first fixed recovery.
# Do not offer or spend a second attempt when a pause cancels the first.
SYNTHETIC_ADAPTER_PROFILE = Profile(attempts=1)


def entry(package, name):
    try:
        plugin = importlib.import_module("a3." + package)
    except ModuleNotFoundError as exc:
        if exc.name != "a3." + package:
            raise
        raise ValueError(f"MISSING_{package.upper()}: a3.{package}.{name} is required") from exc
    function = getattr(plugin, name, None)
    if not callable(function):
        raise ValueError(f"MISSING_ENTRYPOINT: a3.{package}.{name}")
    return function


def serve(args):
    """No HTTP or simulation code in the core. No automatic fallback across sources."""
    if args.source == "simulation":
        factory = entry("adapter", "create_adapter")
        if not args.config:
            raise ValueError("SIMULATION_CONFIG_REQUIRED")
        config = read(args.config)
        options = simulation_options(config)
    else:
        options = dict(source="synthetic", clock=time.perf_counter, isolate=True)
        if args.with_adapter:
            factory = entry("adapter", "create_adapter")
            options["profile"] = SYNTHETIC_ADAPTER_PROFILE
    gateway = entry("gateway", "serve")
    with ExitStack() as stack:
        if args.source == "simulation":
            adapter = factory(config["adapter"])
        else:
            adapter = FakeAdapter(options["clock"], args.case or "A")
            if args.with_adapter:
                adapter = factory({"mode": "synthetic", "clock": options["clock"], "sink": adapter})
        close = getattr(adapter, "close", None)
        if callable(close):
            stack.callback(close)
        args.db.parent.mkdir(parents=True, exist_ok=True)
        engine = stack.enter_context(Engine(adapter, db=args.db, **options))
        engine.start(.05 if args.source == "synthetic" else .01)
        return gateway(engine, "127.0.0.1", args.port)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", choices=("synthetic", "simulation"), default="synthetic")
    p.add_argument("--case", choices=tuple("ABCDEF"), help="Script one software case, default A-F")
    p.add_argument("--serve", action="store_true", help="Requires a3.gateway.serve")
    p.add_argument("--with-adapter", action="store_true",
                   help="Also route the synthetic web demo through a3.adapter.create_adapter")
    p.add_argument("--port", type=int, default=8030)
    p.add_argument("--config", type=Path, help="Local isolated simulator configuration")
    p.add_argument("--db", type=Path, help="SQLite file in a private directory")
    p.add_argument("--out", type=Path, help="New directory for the scripted JSON traces")
    p.add_argument("--record", help="Read a fixture task from --db, offline and read-only")
    args = p.parse_args(argv)
    if args.with_adapter and (not args.serve or args.source != "synthetic"):
        p.error("--with-adapter requires --serve in synthetic mode")
    if args.source == "simulation" and (not args.serve or args.case or args.record):
        p.error("simulation requires --serve and never accepts scripted fixture cases")
    if args.config and args.source != "simulation":
        p.error("--config is for simulation only")
    if args.serve and (not 1 <= args.port <= 65535 or args.record or args.out):
        p.error("use a valid local port and no offline options with --serve")
    if args.record and (not args.db or args.case or args.out):
        p.error("--record requires --db only")
    if args.db and not (args.serve or args.record or args.case):
        p.error("--db in scripted mode requires a single --case")
    try:
        if args.record:
            if not args.db.is_file():
                p.error("fixture database missing")
            print(json.dumps(read_record(args.db, HOUSEHOLD["user_id"], args.record)))
        elif args.serve:
            if not args.db:
                p.error("use --db runs/<private-file>.sqlite3 with --serve")
            serve(args)
        else:
            if args.out:
                args.out.mkdir(parents=True, exist_ok=False)
            for case in args.case or "ABCDEF":
                trace = run_case(case, db=args.db or ":memory:")
                if args.out:
                    with (args.out / (case + ".json")).open("x", encoding="utf-8") as out:
                        json.dump(trace, out, indent=2, allow_nan=False)
                        out.write("\n")
                print(json.dumps(summary(trace), allow_nan=False))
    except (ValueError, OSError, ImportError, KeyError, PermissionError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
