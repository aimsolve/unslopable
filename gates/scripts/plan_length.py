"""plan-length (script): the sizes of the plan add up to the brief's length, per section and for the document, in
lines or, with GATES.md `size_unit: words`, in words; every size is written in that unit."""
from __future__ import annotations

from docs import Doc, PLAN_FILE
from common import SIZE_UNITS, Failure, _miss, _num, _tol, leaves, raw_size_unit, size_floor, size_unit


def _units(doc: Doc, level: int, unit: str) -> list[Failure]:
    """A size written in the other unit (`4 lines` where GATES.md says words, or the other way round)."""
    out = []
    for r in doc.plans.get(level, []):
        for x in [r] + (r.tiles if level == 3 else []):
            if x.unit and x.unit != unit:
                out.append(Failure("length", f"{PLAN_FILE} {x.id}", x.get("lines"),
                                   f"the size is in {x.unit}, and GATES.md `size_unit` says {unit}: write it in "
                                   f"{unit}"))
    return out


def gate_plan_length(doc: Doc, level: int) -> list[Failure]:
    out: list[Failure] = []
    raw = raw_size_unit(doc)
    if raw not in SIZE_UNITS:
        out.append(Failure("config", "GATES.md", f"size_unit: {raw}", "is `lines` or `words`"))
    unit = size_unit(doc)
    out += _units(doc, level, unit)
    pct = _tol(doc, out)
    floor = size_floor(doc, out)
    if pct is None:
        return out
    if level == 1:
        key = f"total_{unit}"
        total = _num(doc, key, "length", out)
        if total is not None:
            s = sum(r.lines or 0 for r in doc.plans.get(1, []))
            if _miss(s, total, pct, floor):
                out.append(Failure("length", f"{PLAN_FILE}, all sections", f"{s:g} {unit}",
                                   f"the sections add up to {s:g} {unit}; the document is {total:g} {unit} "
                                   f"(GATES.md {key}) ± {pct:g}%"))
        return out
    if level == 2:
        ids1 = {r.id: r for r in doc.plans.get(1, [])}
        sums: dict[str, float] = {}
        for r in doc.plans.get(2, []):
            p = r.get("parent")
            sums[p] = sums.get(p, 0) + (r.lines or 0)
        for p, s in sums.items():
            want = ids1[p].lines or 0
            if _miss(s, want, pct, floor):
                out.append(Failure("length", f"{PLAN_FILE}, subsections of {p}", f"{s:g} {unit}",
                                   f"they add up to {s:g} {unit}; {p} is {want:g} {unit} ± {pct:g}%"))
        return out
    lv = leaves(doc)
    sums = {p: 0.0 for p in lv}  # a part with no elements adds up to 0 and fails
    for r in doc.plans.get(3, []):
        p = r.get("parent")
        if p in lv:  # an element under a divided section is a format problem of the file
            sums[p] = sums.get(p, 0) + (r.lines or 0)
    for p, s in sums.items():
        want = lv[p].lines or 0
        if s == 0 and want > 0:
            out.append(Failure("length", f"{PLAN_FILE}, elements of {p}", f"0 {unit}",
                               f"{p} has no elements; it is {want:g} {unit} in the level above"))
        elif _miss(s, want, pct, floor):
            out.append(Failure("length", f"{PLAN_FILE}, elements of {p}", f"{s:g} {unit}",
                               f"they add up to {s:g} {unit}; {p} is {want:g} {unit} ± {pct:g}%"))
    return out
