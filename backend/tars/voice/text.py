"""Turning a token stream into speakable sentences.

``SentenceChunker`` receives LLM tokens as they stream and emits complete
sentences as soon as they close, so TTS can start on sentence one while the
model is still writing sentence two. Code fences are swallowed (shown on
screen, not read aloud). ``clean_for_speech`` strips markdown, URLs and symbols.
"""
from __future__ import annotations

import re

_ABBREV = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "e.g", "i.e", "approx",
    "inc", "ltd", "co", "fig", "no", "vol", "min", "max", "u.s", "a.m", "p.m",
}

_BOUNDARY = re.compile(r'([.!?…]+)(["\'”’)\]]*)(\s+)')
_FENCE = "```"


class SentenceChunker:
    def __init__(self, min_chars: int = 8, max_chars: int = 280):
        self.buf = ""
        self.min_chars = min_chars
        self.max_chars = max_chars
        self.in_code = False
        self._announced_code = False

    def feed(self, text: str) -> list[str]:
        self.buf += text
        out: list[str] = []
        while True:
            if self.in_code:
                end = self.buf.find(_FENCE)
                if end == -1:
                    # keep a tail in case the closing fence is split across tokens
                    self.buf = self.buf[-2:]
                    return out
                self.buf = self.buf[end + 3:]
                self.in_code = False
                continue

            fence = self.buf.find(_FENCE)
            scan = self.buf if fence == -1 else self.buf[:fence]
            sentence, rest = self._split_one(scan)
            if sentence is not None:
                out.append(sentence)
                self.buf = rest + (self.buf[fence:] if fence != -1 else "")
                continue
            if fence != -1:
                pre = scan.strip()
                if pre:
                    out.append(pre)
                if not self._announced_code:
                    out.append("I've put the code on screen.")
                    self._announced_code = True
                self.buf = self.buf[fence + 3:]
                self.in_code = True
                continue
            # partial fence at the very end ("``")? wait for more
            if len(self.buf) > self.max_chars and "`" not in self.buf[-2:]:
                cut = self.buf.rfind(" ", 0, self.max_chars)
                cut = cut if cut > self.min_chars else self.max_chars
                out.append(self.buf[:cut].strip())
                self.buf = self.buf[cut:]
                continue
            return [s for s in out if s.strip()]

    def _split_one(self, s: str) -> tuple[str | None, str]:
        # paragraph break is always a boundary
        nl = s.find("\n\n")
        for m in _BOUNDARY.finditer(s):
            if nl != -1 and nl < m.start():
                break
            end = m.end(2)
            candidate = s[:end].strip()
            if len(candidate) < self.min_chars:
                continue
            if m.group(1) == ".":
                word = re.split(r"\s", s[:m.start()].rstrip())[-1].lower().strip("(\"'")
                if word in _ABBREV:
                    continue
                if len(word) == 1 and word.isalpha():   # initials: "J. Smith"
                    continue
            return candidate, s[m.end():]
        if nl != -1 and len(s[:nl].strip()) >= 1:
            return s[:nl].strip(), s[nl + 2:]
        return None, s

    def flush(self) -> list[str]:
        if self.in_code:
            self.buf = ""
            return []
        rest = self.buf.strip()
        self.buf = ""
        return [rest] if rest else []


# ─────────────────────────── speech cleanup ───────────────────────────

_SUBS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"!\[[^\]]*\]\([^)]*\)"), ""),                   # images
    (re.compile(r"\[([^\]]+)\]\((?:[^)]+)\)"), r"\1"),           # [text](url) -> text
    (re.compile(r"https?://\S+|www\.\S+"), "the link on screen"),
    (re.compile(r"`([^`]*)`"), r"\1"),                           # inline code
    (re.compile(r"^\s{0,3}#{1,6}\s*", re.M), ""),                # headers
    (re.compile(r"^\s*>\s?", re.M), ""),                         # blockquotes
    (re.compile(r"^\s*[-*+•]\s+", re.M), ""),                    # bullets
    (re.compile(r"^\s*\d+[.)]\s+", re.M), ""),                   # numbered lists
    (re.compile(r"^\s*\|.*\|\s*$", re.M), ""),                   # table rows
    (re.compile(r"^\s*[-=_*]{3,}\s*$", re.M), ""),               # rules
    (re.compile(r"(\*\*|__)(.+?)\1"), r"\2"),                    # bold
    (re.compile(r"(?<![\w*])[*_](?!\s)(.+?)(?<!\s)[*_](?![\w*])"), r"\1"),  # italics
    (re.compile(r"~~(.+?)~~"), r"\1"),
    (re.compile(r"\s*->\s*|\s*→\s*"), " to "),
    (re.compile(r"\s*&\s*"), " and "),
    (re.compile(r"(\d)\s*%"), r"\1 percent"),
    (re.compile(r"(\d)\s*°C"), r"\1 degrees Celsius"),
    (re.compile(r"(\d)\s*°F"), r"\1 degrees Fahrenheit"),
    (re.compile(r"[*#|<>{}\[\]^~=\\]"), " "),
    (re.compile(r"\s+"), " "),
]


def clean_for_speech(text: str) -> str:
    for pat, rep in _SUBS:
        text = pat.sub(rep, text)
    return text.strip()
