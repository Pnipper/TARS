"""Pipeline state machine shown on the HUD:

STANDBY → LISTENING → THINKING [ONLINE/LOCAL] → SPEAKING → STANDBY
MUTED is reported whenever the mic kill-switch is on and nothing else is active.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from .bus import Hub
from .config import Brain, Settings

State = Literal["STANDBY", "LISTENING", "THINKING", "SPEAKING", "MUTED"]


class Pipeline:
    def __init__(self, hub: Hub, settings: Callable[[], Settings]):
        self.hub = hub
        self._settings = settings
        self.state: State = "STANDBY"
        self.brain: Brain | None = None

    def snapshot(self) -> dict:
        return {"state": self.state, "brain": self.brain}

    def set(self, state: State, brain: Brain | None = None) -> None:
        if state == "STANDBY" and self._settings().mic_muted:
            state = "MUTED"
        if state == self.state and brain == self.brain:
            return
        self.state, self.brain = state, brain
        self.hub.emit("pipeline", **self.snapshot())

    def idle(self) -> None:
        self.set("STANDBY")

    def listening(self, on: bool) -> None:
        """Voice input is capturing a command. Never overrides THINKING/SPEAKING."""
        if on and self.state in ("STANDBY", "MUTED"):
            self.set("LISTENING")
        elif not on and self.state == "LISTENING":
            self.idle()

    def thinking(self, brain: Brain) -> None:
        self.set("THINKING", brain)

    def speaking(self) -> None:
        if self.state != "SPEAKING":
            self.set("SPEAKING", self.brain)
