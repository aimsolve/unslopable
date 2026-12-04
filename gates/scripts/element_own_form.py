"""element-own-form (script): under the marker of an element of the library that is not prose (a list, a table,
tiles, a yes/no block, steps, a callout, a stat, a pull quote, a FAQ, a definition, a figure), TEXT.md holds only that
element's own form: no paragraph of free prose. Text that introduces a block is a `paragraph` element of its own in
the plan, right before the block. A `paragraph`, a `summary` and a kind the library does not have may be prose."""
from __future__ import annotations

import re

from docs import Doc, FENCED_KINDS, canon_kind, fenced_kind, is_figure_kind
from common import Failure, _cut

GATE = "element-own-form"
# library kinds written as a markdown list, a table or tiles (fenced kinds and pictures are found by their own test)
_FORM_KIND = re.compile(r"\b(?:lists?|tables?|tiles)\b")


def has_own_form(kind: str) -> bool:
    """The plan kind is an element of the library with a form of its own, never a paragraph of prose."""
    k = canon_kind(kind)
    if k in ("paragraph", "summary") or not k:
        return False
    return fenced_kind(kind)[0] in FENCED_KINDS or is_figure_kind(kind) or bool(_FORM_KIND.search(k))


def gate_element_own_form(doc: Doc) -> list[Failure]:
    out: list[Failure] = []
    if doc.text is None:
        return out
    for b in doc.text.blocks:
        if b.kind != "paragraph" or not b.element:
            continue
        r = doc.plan_row(b.element)
        if r is None or r.level != 3 or not has_own_form(r.get("kind")):
            continue
        kind = r.get("kind").strip()
        out.append(Failure(
            GATE, f"TEXT.md line {b.line_no} ({b.element})", _cut(b.text),
            f"a paragraph of prose under {b.element}, which the plan makes «{kind}»: under its marker the element "
            f"holds only its own form, the {kind} itself. Prose that introduces it is a `paragraph` element of its "
            f"own, right before {b.element} in the plan: write it there when the plan has one (the paragraph before "
            "may end with the sentence that leads in), else the fix goes back to the plan: tell the author, the "
            f"planner adds a `paragraph` element before {b.element}. A note after the block goes into the block "
            "itself (a cell, a column, an item) or into the `paragraph` element after it"))
    return out
