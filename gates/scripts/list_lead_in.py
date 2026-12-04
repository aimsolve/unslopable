"""list-lead-in (both): a list, tiles, a table, a yes/no block or steps has a `paragraph` element right before it,
in the plan and in the text; the judge decides whether that paragraph says what follows and why. A sentence written
under the block's own marker is no lead-in: it is prose outside any paragraph element (gate element-own-form)."""
from __future__ import annotations

import re

from docs import Doc, PLAN_FILE, canon_kind
from common import ENUMERATION_KINDS, Failure, block_name

# plan kinds of an enumeration: a list, tiles, a table, a yes/no block, steps
_ENUM_KIND = re.compile(r"\b(?:lists?|tables?|tiles|yes-no|steps)\b")


def _may_lead_in(doc: Doc, element: str, block_element: str) -> bool:
    """A paragraph of this element may lead in the block of `block_element`: it is a `paragraph` element, or the
    block's own element when that element may hold prose (a `summary`, a kind outside the library: element-own-form
    lets its paragraph and its list stand together)."""
    from element_own_form import has_own_form
    r = doc.plan_row(element) if element else None
    if r is None:
        return False
    return canon_kind(r.get("kind")) == "paragraph" or (element == block_element and not has_own_form(r.get("kind")))


def list_lead_ins(doc: Doc) -> list[tuple[int, int | None]]:
    """Every list, tiles, table, yes/no block or steps of the text with the paragraph right before it: [(block index,
    paragraph index or None)]. None when no paragraph of a `paragraph` element of the plan stands right before it — a
    heading, a figure, a callout, another enumeration, a sentence under the block's own marker, or nothing."""
    blocks, heads = doc.text.blocks, doc.text.headings
    out = []
    for i, b in enumerate(blocks):
        if b.kind not in ENUMERATION_KINDS or not b.element:
            continue
        prev = i - 1 if i > 0 else None
        if prev is not None:
            between = any(blocks[prev].line_no < ln < b.line_no for _, _, ln in heads)
            if between or blocks[prev].kind != "paragraph" or not _may_lead_in(doc, blocks[prev].element, b.element):
                prev = None
        out.append((i, prev))
    return out


def gate_list_lead_in(doc: Doc) -> list[Failure]:
    """An enumeration (a list, tiles, a table, a yes/no block or steps) is led in: the paragraph of a `paragraph`
    element stands right before it. Whether that paragraph announces what follows and why is the judge's part (`gate-list-lead-in`)."""
    out = []
    for i, prev in list_lead_ins(doc):
        if prev is None:
            b = doc.text.blocks[i]
            what = block_name(b)
            out.append(Failure("list-lead-in", f"TEXT.md line {b.line_no} ({b.element}, {what})", "",
                               f"the {what} starts with no lead-in: the `paragraph` element right before it in the "
                               "plan ends with the sentence that says what follows and why. Write that paragraph "
                               f"above the {what}, under its own marker; never a sentence under the {what}'s marker. "
                               "When the plan has no `paragraph` element right before it, the fix goes back to the "
                               "plan: tell the author"))
    return out


def gate_list_lead_in_plan(doc: Doc) -> list[Failure]:
    """Plan level 3: an enumeration element has a `paragraph` element right before it under the same section or
    subsection. The first element of a part is paragraph-first's, so it is left to that gate."""
    out = []
    prev = None
    for r in doc.plans.get(3, []):
        if prev is not None and prev.get("parent") == r.get("parent") and _ENUM_KIND.search(canon_kind(r.get("kind"))) \
                and canon_kind(prev.get("kind")) != "paragraph":
            out.append(Failure("list-lead-in", f"{PLAN_FILE} {r.id}", r.get("kind").strip(),
                               f"{r.id}, a {r.get('kind').strip()}, follows {prev.id}, a {prev.get('kind').strip()}: "
                               f"an enumeration is led in by a `paragraph` element right before it. Add a "
                               f"`paragraph` element between {prev.id} and {r.id} whose last sentence says what "
                               f"{r.id} holds and why, or move {r.id} after a paragraph"))
        prev = r
    return out
