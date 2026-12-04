"""overloaded-paragraph (text): the spaCy parse of the cohesion gates counts the distinct things a paragraph names
(the head of each noun or proper noun with its compound words, a quoted label as one); a paragraph with at least
MIN_THINGS of them and more than GATES.md `paragraph_max_things_per_line` (3 when absent) per printed line, a line
being `words_per_line` words (16 when absent), goes to the judge. Fails nothing by itself.

Runs on every prose block a cohesion parse marks (a paragraph, a callout, a pull quote, a stat, a definition), as
fact-soup does. Measured 30.11 at 16 words a line: plain prose about one or two actors names 1.5–2.5 things a line;
the paragraph a reader found unreadable named 18 things in 89 words, 3.3 a line."""
from __future__ import annotations

from docs import Doc
from common import _num, gate_is_on

GATE = "overloaded-paragraph"
MAX_PER_LINE = 3.0
WORDS_PER_LINE = 16.0
# fewer things than this fit a reader's working memory, however short the paragraph
MIN_THINGS = 8


def overloaded(doc: Doc, cohesion: dict[int, dict]) -> list[tuple[int, dict]]:
    """[(block index, {"things", "lines", "per_line"})] of every paragraph the parse marked whose things per line
    pass the limit; [] when the gate is off."""
    if not cohesion or not gate_is_on(doc, GATE):
        return []
    limit = _num(doc, "paragraph_max_things_per_line", GATE, [], MAX_PER_LINE)
    per = _num(doc, "words_per_line", GATE, [], WORDS_PER_LINE) or WORDS_PER_LINE
    out = []
    for i, coh in sorted(cohesion.items()):
        things = [t["text"] for t in coh.get("things", [])]
        lines = max(coh.get("words", 0) / per, 1.0)
        if len(things) >= MIN_THINGS and len(things) / lines > limit:
            out.append((i, {"things": things, "lines": round(lines, 1), "per_line": round(len(things) / lines, 1)}))
    return out
