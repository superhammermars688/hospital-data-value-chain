"""HL7 version 2 encoding rules (ER7, the "pipe and hat" format) and a small parser.

A message is a list of segments separated by carriage returns. Fields are separated
by `|`, components by `^`, repetitions by `~` and subcomponents by `&`; `\\` is the
escape character (HL7 v2.5.1, chapter 2, "Message construction rules"). Text that
contains a delimiter is escaped: `|` -> `\\F\\`, `^` -> `\\S\\`, `&` -> `\\T\\`,
`~` -> `\\R\\`, `\\` -> `\\E\\`.

The builders in `messages.py` produce whole messages as strings; the integration
engine parses every message it receives with `parse`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

FIELD, COMPONENT, REPETITION, ESCAPE, SUBCOMPONENT = "|", "^", "~", "\\", "&"
ENCODING_CHARACTERS = COMPONENT + REPETITION + ESCAPE + SUBCOMPONENT
SEGMENT_END = "\r"

# MLLP framing used on the wire (HL7 v2.5.1, appendix C): <VT> message <FS><CR>.
MLLP_START, MLLP_END = "\x0b", "\x1c\r"

_ESC = str.maketrans({"\\": "\\E\\", "|": "\\F\\", "^": "\\S\\", "&": "\\T\\", "~": "\\R\\"})
_UNESC = {"E": "\\", "F": "|", "S": "^", "T": "&", "R": "~"}
_UNESC_RE = re.compile(r"\\([EFSTR])\\")
_SEGMENT_ID = re.compile(r"^[A-Z][A-Z0-9]{2}$")


def esc(value) -> str:
    """Escape one text value; missing values become an empty field."""
    if value is None or (isinstance(value, float) and np.isnan(value)) or value is pd.NA:
        return ""
    return str(value).translate(_ESC)


def unesc(value: str) -> str:
    return _UNESC_RE.sub(lambda m: _UNESC[m.group(1)], value)


def seg(name: str, *fields) -> str:
    """One segment; trailing empty fields are dropped, as the standard allows."""
    vals = ["" if f is None else str(f) for f in fields]
    while vals and vals[-1] == "":
        vals.pop()
    return FIELD.join([name, *vals])


def comp(*parts) -> str:
    """Components of one field (already escaped); trailing empty components dropped."""
    vals = ["" if p is None else str(p) for p in parts]
    while vals and vals[-1] == "":
        vals.pop()
    return COMPONENT.join(vals)


def message(segments: list[str]) -> str:
    return SEGMENT_END.join(segments) + SEGMENT_END


# ------------------------------------------------------------------ time stamps (DTM)

def dtm(series: pd.Series, mode: str, timezone: str | None = None) -> pd.Series:
    """Format times as HL7 DTM strings.

    mode "local":  naive local time, no offset (YYYYMMDDHHMMSS), as many systems send it;
    mode "utc":    naive UTC input, sent with the offset +0000;
    mode "offset": naive local input, sent with the local UTC offset (+0100 or +0200).
    """
    s = pd.to_datetime(series)
    if mode == "local":
        out = s.dt.strftime("%Y%m%d%H%M%S")
    elif mode == "utc":
        out = s.dt.strftime("%Y%m%d%H%M%S") + "+0000"
    elif mode == "offset":
        loc = s.dt.tz_localize(timezone, ambiguous=np.zeros(len(s), dtype=bool), nonexistent="shift_forward")
        out = loc.dt.strftime("%Y%m%d%H%M%S%z")
    else:
        raise ValueError(mode)
    return out.where(s.notna(), "")


def date8(series: pd.Series) -> pd.Series:
    s = pd.to_datetime(series)
    return s.dt.strftime("%Y%m%d").where(s.notna(), "")


# ------------------------------------------------------------------ parser

class ParseError(ValueError):
    pass


@dataclass
class Parsed:
    """A parsed message: segments as lists of fields (field 0 is the segment id)."""

    segments: list[list[str]]

    def all(self, name: str) -> list[list[str]]:
        return [s for s in self.segments if s[0] == name]

    def first(self, name: str) -> list[str] | None:
        return next((s for s in self.segments if s[0] == name), None)

    def field(self, name: str, number: int, component: int | None = None) -> str:
        """Field `number` of the first `name` segment (MSH numbering follows the standard)."""
        s = self.first(name)
        if s is None:
            return ""
        # In MSH, MSH-1 is the field separator itself, so MSH-n sits at list index n - 1.
        idx = number - 1 if name == "MSH" else number
        if idx >= len(s):
            return ""
        value = s[idx]
        if component is None:
            return value
        parts = value.split(COMPONENT)
        return parts[component - 1] if component - 1 < len(parts) else ""

    @property
    def message_type(self) -> str:
        return f"{self.field('MSH', 9, 1)}^{self.field('MSH', 9, 2)}"

    @property
    def control_id(self) -> str:
        return self.field("MSH", 10)


def parse(text: str) -> Parsed:
    """Split a message into segments and fields and check the basic structure."""
    if text.startswith(MLLP_START):
        text = text[len(MLLP_START):]
    if text.endswith(MLLP_END):
        text = text[: -len(MLLP_END)]
    raw = [s for s in text.split(SEGMENT_END) if s]
    if not raw or not raw[0].startswith("MSH"):
        raise ParseError("message does not start with MSH")
    if raw[0][3] != FIELD or raw[0][4:8] != ENCODING_CHARACTERS:
        raise ParseError("unexpected delimiters in MSH-1 / MSH-2")
    segments = []
    for r in raw:
        parts = r.split(FIELD)
        if not _SEGMENT_ID.match(parts[0]):
            raise ParseError(f"invalid segment id {parts[0]!r}")
        segments.append(parts)
    p = Parsed(segments)
    if p.field("MSH", 12) != "2.5.1":
        raise ParseError(f"unsupported version {p.field('MSH', 12)!r}")
    if not p.control_id:
        raise ParseError("MSH-10 message control id missing")
    if "^" not in p.field("MSH", 9):
        raise ParseError("MSH-9 message type incomplete")
    return p
