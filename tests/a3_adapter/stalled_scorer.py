"""Fault injection confined to the scorer process of a single web-check case."""
from pathlib import Path
import sys
from time import sleep
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from a3.core.isolated import _child
from tools.simulation.a3.live_web import run


def slow_child(pipe, scorer):
    def delayed(phase, values):
        sleep(4)
        return scorer(phase, values)
    _child(pipe, delayed)


if __name__ == "__main__":
    if sys.argv[2] not in ("deadline", "fold-deadline"):
        raise ValueError("test use only")
    with patch("a3.core.isolated._child",slow_child):
        run(Path(sys.argv[1]),sys.argv[2])
