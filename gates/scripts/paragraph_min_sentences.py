"""paragraph-min-sentences (script): a paragraph has at least `paragraph_min_sentences` sentences (2 when absent).

Only elements of kind `paragraph` of the plan: an FAQ answer, a list item, a table cell, a definition, a tile, a step,
a stat, a callout and a caption are not paragraphs. In TEXT.md every paragraph block of such an element is counted
with the plugin's sentence splitter (`docs.split_sentences`). On plan level 3 an element's size must have room for the
minimum: a sentence is counted at a third of `sentence_max_words` words, so a paragraph of k sentences needs
ceil(k × sentence_max_words / 3 / words_per_line) lines. GATES.md must also hold together: the minimum fits in
`plain_text_max_lines` (10 when absent). With GATES.md `size_unit: words` the sizes are words: ceil(k ×
sentence_max_words / 3) words, within `plain_text_max_words` (100 when absent)."""
from __future__ import annotations

import math
import re

from docs import Doc, PLAN_FILE, canon_kind, split_sentences
from common import Failure, _cut, own_size, size_unit

GATE = "paragraph-min-sentences"
KEY = "paragraph_min_sentences"
DEFAULT = 2
PLAIN_TEXT_MAX_LINES = 10  # plan_wall's default
PLAIN_TEXT_MAX_WORDS = 100  # plan_wall's default with sizes in words


def min_sentences(doc: Doc, out: list[Failure]) -> int | None:
    """The minimum from GATES.md, DEFAULT when the line is missing; None (and a `config` failure) when it is not a
    whole number of at least 1."""
    raw = doc.config.get(KEY)
    if raw is None:
        return DEFAULT
    m = re.match(r"\s*(\d+)\s*(?:$|[(#—–-])", raw)
    if not m or int(m.group(1)) < 1:
        out.append(Failure("config", "GATES.md", f"{KEY}: {raw}",
                           f"is not a whole number of at least 1, so gate {GATE} cannot run: write the least number of "
                           f"sentences a paragraph has, or remove the line for the default {DEFAULT}"))
        return None
    return int(m.group(1))


def _number(doc: Doc, key: str) -> float | None:
    m = re.search(r"\d+(?:\.\d+)?", doc.config.get(key) or "")
    return float(m.group(0)) if m else None


def plan_min_lines(doc: Doc, k: int) -> int | None:
    """The fewest lines a paragraph of k sentences takes, or None when GATES.md lacks the numbers to say."""
    smw = _number(doc, "sentence_max_words")
    wpl = _number(doc, "words_per_line") if size_unit(doc) == "lines" else 1
    if not smw or not wpl:
        return None
    return max(1, math.ceil(k * smw / 3 / wpl))


def gate_paragraph_min_sentences(doc: Doc) -> list[Failure]:
    """TEXT.md: every paragraph block of a `paragraph` element of the plan has at least the minimum of sentences."""
    out: list[Failure] = []
    k = min_sentences(doc, out)
    if k is None or doc.text is None:
        return out
    if k == 1:
        return out
    for b in doc.text.blocks:
        if b.kind != "paragraph" or not b.element:
            continue
        r = doc.plan_row(b.element)
        if r is None or r.level != 3 or canon_kind(r.get("kind")) != "paragraph":
            continue
        n = len(split_sentences(b.text))
        if n < k:
            out.append(Failure(
                GATE, f"TEXT.md line {b.line_no} ({b.element})", _cut(b.text),
                f"a paragraph of {n} sentence{'s' if n != 1 else ''}, at least {k} (GATES.md {KEY}, {DEFAULT} when "
                f"absent): a paragraph carries one thought through more than one sentence. Join it with the next "
                f"thought (write the paragraph of {b.element} together with what comes next in the plan, when the "
                f"plan allows), or develop the thought: say why it matters, what follows from it or an example, from "
                f"the element's material. When the plan gives this element too little to say, the fix goes back "
                f"to the plan: tell the author"))
    return out


def gate_paragraph_min_sentences_plan(doc: Doc) -> list[Failure]:
    """Plan level 3: a `paragraph` element's size has room for the minimum; GATES.md's numbers hold together."""
    out: list[Failure] = []
    k = min_sentences(doc, out)
    if k is None or k == 1:
        return out
    need = plan_min_lines(doc, k)
    if need is None:
        return out
    unit = size_unit(doc)
    wall_key = f"plain_text_max_{unit}"
    wall = _number(doc, wall_key) or (PLAIN_TEXT_MAX_LINES if unit == "lines" else PLAIN_TEXT_MAX_WORDS)
    if need > wall:
        how = "over words_per_line" if unit == "lines" else "in words"
        out.append(Failure("config", "GATES.md", f"{KEY}: {k}",
                           f"{k} sentences take about {need} {unit} (a sentence counted at a third of "
                           f"sentence_max_words, {how}), more than {wall_key} {wall:g}: every "
                           "paragraph alone would make a wall. Lower paragraph_min_sentences or raise "
                           f"{wall_key}, by the brief"))
        return out
    for r in doc.plans.get(3, []):
        if canon_kind(r.get("kind")) != "paragraph" or own_size(doc, r) is None:
            continue
        if r.lines < need:
            out.append(Failure(
                GATE, f"{PLAN_FILE} {r.id}", f"{r.lines:g} {unit[:-1]}{'s' if r.lines != 1 else ''}",
                f"a paragraph has at least {k} sentences (GATES.md {KEY}), which take at least {need} {unit}: give "
                f"{r.id} {need} {unit} or more, with enough to say for them, or join it with the paragraph next to "
                "it (keep the sizes of the subsection adding up)"))
    return out
