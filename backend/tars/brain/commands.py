"""Local command parser.

Runs on every utterance (typed now, spoken from Phase 2) BEFORE anything is
sent to a brain, so control phrases like "go local" never leave the machine.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

CommandKind = Literal[
    "set_mode", "override", "stop", "mute", "unmute", "voice_offline", "voice_select",
    "voice_next", "set_dial", "none",
]


@dataclass
class Command:
    kind: CommandKind
    args: dict = field(default_factory=dict)
    remainder: str = ""     # prompt text for "override"


_WAKE = r"^(?:hey\s+)?(?:tars[,:]?\s+)?"
_P = lambda s: re.compile(_WAKE + s + r"[\s.!?]*$", re.I)  # noqa: E731

_MODE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (_P(r"(?:switch to |use |go )?(?:the )?(?:offline|local|uncensored)(?: brain| mode)?"), "LOCAL"),
    (_P(r"go (?:local|offline|dark)"), "LOCAL"),
    (_P(r"(?:switch to |use |go )?(?:the )?(?:online|cloud)(?: brain| mode)?"), "ONLINE"),
    (_P(r"go (?:online|cloud)"), "ONLINE"),
    (_P(r"(?:switch to |use |go )?(?:auto|automatic|hybrid)(?: brain| mode| routing)?"), "AUTO"),
]

_OVERRIDE = re.compile(_WAKE + r"ask (offline|local|cloud|online)\s*[:,]\s*(.+)$", re.I | re.S)
_STOP = _P(r"(?:stop|hold on|wait|shut up|enough|cancel|quiet)")
_MUTE = _P(r"(?:mute(?: the)? mic(?:rophone)?|go quiet|stop listening)")
_UNMUTE = _P(r"(?:unmute(?: the)? mic(?:rophone)?|start listening)")
_VOICE_OFFLINE = _P(r"(?:switch to|use) (?:the )?(?:offline|local) voice")
_VOICE_NEXT = _P(r"change (?:your )?voice")
_VOICE_SELECT = re.compile(_WAKE + r"(?:switch|change) (?:your )?voice to (.+?)[\s.!?]*$|"
                           + _WAKE + r"switch to (?:the )?(.+?) voice[\s.!?]*$", re.I)
_DIAL = re.compile(_WAKE + r"(?:set |make |turn )?(?:your )?(humou?r|honesty|directness|verbosity)"
                   r"(?: setting)?(?: to| at)? (\d{1,3})\s*%?(?: percent)?[\s.!?]*$", re.I)


def parse(text: str) -> Command:
    t = text.strip()
    if not t:
        return Command("none")

    if m := _OVERRIDE.match(t):
        brain = "local" if m.group(1).lower() in ("offline", "local") else "cloud"
        return Command("override", {"brain": brain}, remainder=m.group(2).strip())

    if _STOP.match(t):
        return Command("stop")
    if _MUTE.match(t):
        return Command("mute")
    if _UNMUTE.match(t):
        return Command("unmute")
    if _VOICE_OFFLINE.match(t):
        return Command("voice_offline")
    if _VOICE_NEXT.match(t):
        return Command("voice_next")

    for pat, mode in _MODE_PATTERNS:
        if pat.match(t):
            return Command("set_mode", {"mode": mode})

    if m := _VOICE_SELECT.match(t):
        name = (m.group(1) or m.group(2) or "").strip()
        if name and name.lower() not in ("offline", "local"):
            return Command("voice_select", {"name": name})

    if m := _DIAL.match(t):
        dial = m.group(1).lower()
        dial = {"humour": "humor", "directness": "honesty"}.get(dial, dial)
        return Command("set_dial", {"dial": dial, "value": max(0, min(100, int(m.group(2))))})

    return Command("none")
