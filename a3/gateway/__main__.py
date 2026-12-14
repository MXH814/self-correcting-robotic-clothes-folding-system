"""Paced synthetic lab. Each case runs the same controller as a3.run."""
import argparse

from a3.core import Engine
from a3.core.fixtures import FakeAdapter
from . import serve
import time


class FakeEngine(Engine):
    """Keep all permission logic in the real controller, replace only its ports."""

    def __init__(self, case="D"):
        super().__init__(FakeAdapter(time.monotonic, case), clock=time.monotonic, inline=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8030)
    parser.add_argument("--case", choices=list("ABCD"), default="D")
    args = parser.parse_args()
    with FakeEngine(args.case) as engine:
        engine.start(.18)
        serve(engine, "127.0.0.1", args.port)
