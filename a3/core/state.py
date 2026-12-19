"""Domain state, independent of a browser or any simulator SDK."""
from dataclasses import dataclass, field
from typing import Optional

from .guards import Profile, StableWindow, TERMINAL


@dataclass
class Task:
    owner: str = ""
    session: str = ""
    task_id: Optional[str] = None
    request_id: Optional[str] = None
    state: str = "READY"
    authority: str = "NONE"
    reason: Optional[str] = None
    seq: int = 0
    saved_state: str = "RUNNING"
    stage: Optional[str] = None
    stages: list = field(default_factory=list)
    attempts: int = 0
    unusable: int = 0
    assisted: bool = False
    asked_help: bool = False
    help_reason: Optional[str] = None
    help_observation_id: Optional[str] = None
    recovery: Optional[str] = None
    quality: str = "NOT_ASSESSED"
    quality_reason: str = "NO_REVIEW"
    terminal_reason: Optional[str] = None
    integrity: str = "OK"
    used_sim_s: float = 0.
    last_sim_s: Optional[float] = None
    clear: StableWindow = field(default_factory=StableWindow)
    goal: StableWindow = field(default_factory=StableWindow)

    @property
    def live(self):
        return self.task_id is not None and self.state not in TERMINAL

    def result(self):
        terminal = self.state if self.state in TERMINAL else None
        # Neither fixtures nor diagnostic simulations are eligible for an
        # official success label. A known disqualifier still implies False.
        negative = (self.asked_help or self.assisted or self.quality == "FAIL"
                    or terminal in ("FAILED", "TERMINATED"))
        return dict(outcome=terminal, terminal_reason=self.terminal_reason,
                    local_recovery=self.recovery, help_requested=self.asked_help,
                    manual=self.assisted, quality=self.quality, quality_reason=self.quality_reason,
                    autonomous_success=False if negative else None)


class Budget:
    """One simulated GPU allocation. No provider credentials or paid resource calls."""

    def __init__(self, profile: Profile):
        self.profile = profile
        self.start = self.end = None
        self.outstanding = {}

    def cost(self, now):
        if self.start is None:
            return 0.
        return ((now if self.end is None else self.end) - self.start) * self.profile.hourly_usd / 3600

    def reserve(self, ref, duration_s, now):
        if ref in self.outstanding:
            return False
        expected = duration_s * self.profile.hourly_usd / 3600
        if self.cost(now) + sum(self.outstanding.values()) + expected > self.profile.cap_usd:
            return False
        self.outstanding[ref] = expected
        return True

    def release(self, ref):
        return self.outstanding.pop(ref, None) is not None

    def finish(self, now):
        if self.start is not None and self.end is None:
            self.end = now
            self.outstanding.clear()

    def remaining(self, t, now):
        return dict(attempts=self.profile.attempts - t.attempts,
                    active_sim_s=self.profile.max_active_s - t.used_sim_s,
                    cost_usd=self.profile.cap_usd - self.cost(now),
                    reserved_usd=sum(self.outstanding.values()))
