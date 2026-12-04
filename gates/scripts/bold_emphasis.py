"""bold-emphasis (script): under GATES.md `bold: none` the text has no emphasis bold. A text that tells (a guide, a
story, an event listing) is read through, and bold pulls the eye off the line; only the bold a form requires stays:
a tile's title, a step's title, a FAQ question, the term that opens a definition, the number that opens a stat.
Under `bold: skim` (a text that explains and is read by skimming), or with no `bold:` line, the gate is silent."""
from __future__ import annotations

import re

from docs import Doc, Block, plain
from common import Failure, block_name

GATE = "bold-emphasis"
MODES = ("skim", "none")
DEFAULT = "skim"   # a GATES.md without the line: the writer bolds key words, as before 1.8.0

_BOLD = re.compile(r"(?<![\w*])(\*\*|__)(?=\S)(.+?)(?<=\S)\1(?![\w*])")
_CODE = re.compile(r"`[^`\n]*`")
# the bold a form requires, written as the parser reads it (docs.py `_TILE`, `_QUESTION`, `_BOLD_FIRST`); italics may
# stand inside it (an `explain` term in a tile's title)
_ITEM_HEAD = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(\*\*.+?\*\*)", re.M)        # a tile's or a step's title
_QUESTION_LINE = re.compile(r"(?:\A|\n\s*\n)\s*(\*\*.+?\?\*\*)[ \t]*(?=\n|\Z)")     # a FAQ question: a pair's first line
_OPENING = re.compile(r"^\s*(\*\*.+?\*\*)")                                     # a definition's term, a stat's number


def bold_mode(doc: Doc) -> str:
    """'skim' or 'none' from GATES.md `bold:`; 'skim' when the line is absent; '' for a value that is neither."""
    v = doc.config.get("bold", "").strip().strip("`").lower()
    if not v:
        return DEFAULT
    return v if v in MODES else ""


def _what(b: Block) -> str:
    return {"paragraph": "paragraph", "figure": "figure"}.get(b.kind, block_name(b))


def required_spans(b: Block) -> list[tuple[int, int]]:
    """Where in `b.text` the bold its form requires stands: a tile's or a step's title, a FAQ question, the term
    that opens a definition, the number that opens a stat."""
    if b.kind in ("tiles", "steps"):
        return [m.span(1) for m in _ITEM_HEAD.finditer(b.text)]
    if b.kind == "faq":
        return [m.span(1) for m in _QUESTION_LINE.finditer(b.text)]
    if b.kind in ("definition", "stat"):
        m = _OPENING.match(b.text)
        return [m.span(1)] if m else []
    return []


def emphasis(b: Block) -> list[str]:
    """The emphasis bold phrases of a block: its bold, without the bold its form requires and without code."""
    raw = _CODE.sub(lambda m: " " * len(m.group(0)), b.text)
    for a, z in required_spans(b):
        raw = raw[:a] + " " * (z - a) + raw[z:]
    return [plain(m.group(2)) for m in _BOLD.finditer(raw)]


def bold_config(doc: Doc) -> list[Failure]:
    """A `bold:` value that is neither `skim` nor `none`: on the plan and on the text, so the stage that wrote
    GATES.md hears of it."""
    if bold_mode(doc):
        return []
    return [Failure("config", "GATES.md", doc.config.get("bold", ""),
                    "`bold:` is `skim` (the text explains and is read by skimming: key words in bold) or `none` "
                    "(the text tells and is read through: no emphasis bold)")]


def gate_bold_emphasis(doc: Doc) -> list[Failure]:
    mode = bold_mode(doc)
    if not mode:
        return bold_config(doc)
    if mode != "none" or doc.text is None:
        return []
    out = []
    tp = doc.folder / "TEXT.md"
    lines = tp.read_text(encoding="utf-8").splitlines() if tp.exists() else []
    for _level, _head, ln in doc.text.headings:   # the parser keeps a heading's plain text: read its line
        raw = lines[ln - 1] if ln <= len(lines) else ""
        found = [plain(m.group(2)) for m in _BOLD.finditer(raw)]
        if found:
            out.append(Failure(GATE, f"TEXT.md line {ln} (heading)", "; ".join(f"**{x}**" for x in found),
                               "GATES.md says `bold: none`: no bold in a heading either; write it in plain type"))
    for b in doc.text.blocks:
        found = emphasis(b)
        if not found:
            continue
        el = f"{b.element or 'no marker'}, "
        out.append(Failure(GATE, f"TEXT.md line {b.line_no} ({el}{_what(b)})", "; ".join(f"**{x}**" for x in found),
                           "GATES.md says `bold: none`: this text tells and is read through, so it has no emphasis "
                           "bold. Write " + ", ".join(f"«{x}»" for x in found) + " in plain type; an `explain` term at "
                           "its first use goes in italics (*term*). Only the bold a form requires stays: a tile's or a "
                           "step's title, a FAQ question, a definition's term, a stat's number"))
    return out
