"""paragraph-first (script): the document opens with a paragraph, the lead, before its first heading, and right after
every heading the first thing is a paragraph that opens the part, never another heading and never a list, a table,
tiles, a figure or another block. On TEXT.md and on the three plan levels: level 1 has the lead section (the first
section, marked `heading: none`), level 2 an intro subsection (the first, marked `heading: none`) in every section
with subsections, level 3 a paragraph first under every section or subsection."""
from __future__ import annotations

from docs import Doc, PLAN_FILE, Block, canon_kind
from common import Failure, block_name

GATE = "paragraph-first"


def _what(b: Block) -> str:
    return "figure" if b.kind == "figure" else block_name(b)


def _el(b: Block) -> str:
    return f" ({b.element})" if b.element else ""


def gate_paragraph_first(doc: Doc) -> list[Failure]:
    """TEXT.md: the first block before any heading is a paragraph (after a `# title` line, if the text has one), and
    the first thing after every heading is a paragraph. A heading with nothing after it yet is not judged: the writer
    has not reached its first element."""
    t = doc.text
    if t is None:
        return []
    seq = sorted([(ln, "h", (lvl, h)) for lvl, h, ln in t.headings] + [(b.line_no, "b", b) for b in t.blocks],
                 key=lambda x: x[0])
    if not seq:
        return []
    out: list[Failure] = []
    ln, what, x = seq[0]
    if what == "h" and x[0] >= 2:
        out.append(Failure(GATE, f"TEXT.md line {ln}", f"{'#' * x[0]} {x[1]}",
                           f"the text opens with the heading «{x[1]}», so the lead hides under it: the document "
                           "starts with a paragraph, the lead, above its first heading. Write the lead paragraph "
                           f"above «{x[1]}» — the plan's first section is the lead, marked `heading: none`, written "
                           "with no heading line"))
    elif what == "b" and x.kind != "paragraph":
        out.append(Failure(GATE, f"TEXT.md line {ln}", "",
                           f"the text opens with a {_what(x)}{_el(x)}: the document starts with a paragraph, the "
                           f"lead. Write the lead paragraph above the {_what(x)}"))
    for (ln, what, x), (ln2, what2, y) in zip(seq, seq[1:]):
        if what != "h":
            continue
        level, head = x
        if what2 == "h":
            if level == 1:
                fix = f"write the lead paragraph right under the title «{head}», above «{y[1]}» — the plan's first " \
                      "section is the lead, marked `heading: none`, written with no heading line"
            elif y[0] > level:
                fix = f"write a paragraph right under «{head}», above «{y[1]}», that opens «{head}» and leads to " \
                      "its first part — the plan's intro subsection of this section, marked `heading: none`, " \
                      "written with no heading line"
            else:
                fix = f"the part under «{head}» is empty: write its first element, a paragraph, right under it"
            out.append(Failure(GATE, f"TEXT.md line {ln}", f"{'#' * level} {head}",
                               f"the heading «{head}» is followed at once by the heading «{y[1]}» (line {ln2}): "
                               + fix))
        elif y.kind != "paragraph":
            out.append(Failure(GATE, f"TEXT.md line {ln}", f"{'#' * level} {head}",
                               f"the heading «{head}» is followed at once by a {_what(y)}{_el(y)} (line {ln2}): "
                               f"write a paragraph right under «{head}», above the {_what(y)}, that opens the part"))
    for f in out:
        f.why += ". When the plan has no paragraph for this place, the fix goes back to the plan: tell the author"
    return out


def gate_paragraph_first_plan(doc: Doc, level: int) -> list[Failure]:
    """One plan level. 1: the first section is the lead (`heading: none`). 2: every section with subsections opens
    with an intro subsection (its first, `heading: none`). 3: the first element under every section without
    subsections and under every subsection is a `paragraph`."""
    out: list[Failure] = []
    secs, subs, els = doc.plans.get(1, []), doc.plans.get(2, []), doc.plans.get(3, [])
    if level == 1 and secs and not secs[0].get("heading_none"):
        out.append(Failure(GATE, f"{PLAN_FILE} {secs[0].id}", secs[0].get("heading"),
                           f"the document opens with the heading of {secs[0].id}, so its lead would hide under it: "
                           f"add a first section before {secs[0].id} for the lead, the paragraph the reader meets "
                           f"before any heading, marked `heading: none` before its size (`S0 · **Lead** · what the "
                           "lead says · heading: none · N lines`); the writer writes it with no heading line"))
    if level == 2:
        for s in secs:
            kids = [r for r in subs if r.get("parent") == s.id]
            if kids and not kids[0].get("heading_none"):
                out.append(Failure(GATE, f"{PLAN_FILE} {s.id}", s.get("heading"),
                                   f"the heading of {s.id} would be followed at once by the heading of its first "
                                   f"subsection {kids[0].id}: add a first subsection to {s.id}, before {kids[0].id}, "
                                   f"for the paragraph that opens {s.id} and leads to its subsections, marked "
                                   f"`heading: none` before its size (`{s.id}.0 · **Intro** · what it says · heading: "
                                   "none · N lines`); the writer writes it right under the section's heading, with "
                                   "no heading line of its own"))
    if level == 3:
        with_subs = {r.get("parent") for r in subs}
        for p in [s for s in secs if s.id not in with_subs] + subs:
            mine = [r for r in els if r.get("parent") == p.id]
            if mine and canon_kind(mine[0].get("kind")) != "paragraph":
                e = mine[0]
                place = "the start of the document (the lead)" if p.get("heading_none") and p.level == 1 else \
                    f"the heading of {p.get('parent')}" if p.get("heading_none") else f"the heading of {p.id}"
                out.append(Failure(GATE, f"{PLAN_FILE} {e.id}", e.get("kind"),
                                   f"{p.id} opens with {e.id}, a {e.get('kind')}: right after {place} the first "
                                   f"element is a paragraph. Add a `paragraph` element before {e.id}, as the first "
                                   f"element of {p.id}, that opens it (a list, a table or a block after it is led "
                                   "in by that paragraph)"))
    return out
