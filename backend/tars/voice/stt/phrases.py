"""Text rules for spoken input: wake phrase, spoken confirm/cancel, and
Whisper's known hallucinations on near-silence.

All pure functions so they're easy to test.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

# Greetings that may come before the wake word ("hey TARS", "ok TARS").
_LEADERS = {"hey", "hi", "hello", "ok", "okay", "yo", "a", "hay", "eh"}

# How Whisper tends to spell "TARS" when it isn't sure.
_TARS_SPELLINGS = {"tars", "tarz", "tarts", "tar's", "tarsh", "taurus", "tahrs", "tarrs"}

# Whisper's stock output for silence, breathing or fan noise.
_HALLUCINATIONS = {
    "", "you", "thank you", "thanks", "thank you very much", "thanks for watching",
    "thank you for watching", "bye", "okay", "ok", "so", "uh", "um", "hmm", "mm",
    "blank audio", "music", "silence", "applause", "laughter", "inaudible",
}

_APPROVE = {"confirm", "confirmed", "yes", "yeah", "yep", "yup", "affirmative", "approve", "approved",
            "do it", "go ahead", "proceed", "execute", "yes confirm", "confirm it", "yes do it"}
_DENY = {"cancel", "cancelled", "canceled", "no", "nope", "negative", "abort", "deny", "denied",
         "stop", "dont", "don't", "no cancel", "cancel it", "do not"}

_WORD = re.compile(r"[a-z0-9']+")


def normalize(text: str) -> str:
    """Lowercase, drop punctuation and bracketed tags like [BLANK_AUDIO]."""
    text = re.sub(r"[\[(][^\])]*[\])]", " ", text.lower())
    return " ".join(_WORD.findall(text))


def is_noise(text: str) -> bool:
    return normalize(text) in _HALLUCINATIONS


def _is_wake_word(token: str, wake_words: list[str]) -> bool:
    token = token.strip("'")
    for w in wake_words:
        w = normalize(w)
        if not w:
            continue
        if token == w:
            return True
        if w == "tars" and token in _TARS_SPELLINGS:
            return True
        if len(token) >= 3 and SequenceMatcher(None, token, w).ratio() >= 0.8:
            return True
    return False


def strip_wake(text: str, wake_words: list[str]) -> str | None:
    """If ``text`` starts with the wake phrase, return what follows it
    ("" if nothing did). Return None when there's no wake phrase.

    Accepts "TARS ...", "Hey TARS ...", "OK, TARS, ..." in the first three words.
    Multi-word wake words ("hey jarvis") are matched as a whole phrase.
    """
    tokens = normalize(text).split()
    if not tokens:
        return None
    for w in wake_words:
        wt = normalize(w).split()
        if len(wt) > 1 and tokens[:len(wt)] == wt:
            return " ".join(tokens[len(wt):])
    i = 0
    while i < len(tokens) and i < 2 and tokens[i] in _LEADERS:
        i += 1
    if i < len(tokens) and _is_wake_word(tokens[i], wake_words):
        return _rest_of_original(text, i + 1)
    return None


def _rest_of_original(text: str, skip_words: int) -> str:
    """Return ``text`` after its first ``skip_words`` words, keeping the
    original casing and punctuation so the brain gets a natural sentence."""
    matches = list(re.finditer(r"[A-Za-z0-9']+", text))
    if skip_words >= len(matches):
        return ""
    rest = text[matches[skip_words].start():]
    return rest.lstrip(" ,.;:!-").rstrip()


def parse_confirm(text: str) -> bool | None:
    """True = approve, False = cancel, None = not a short yes/no answer."""
    t = normalize(text)
    if not t or len(t.split()) > 4:
        return None
    t = re.sub(r"^(tars|hey tars|ok tars)\s+", "", t)
    t = re.sub(r"\s+(tars|please|now)$", "", t)
    if t in _APPROVE:
        return True
    if t in _DENY:
        return False
    return None
