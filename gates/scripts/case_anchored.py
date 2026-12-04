"""case-anchored (script): every fact placed as an example — a fact about one place, organization or event — names
its place, its city when given is on a source page of that place, and it stands under a general fact of the same
topic or under the question it illustrates; a fact about one place, organization or event stands as general only
when the brief names it or its city. `research.py place` refuses anything else; this gate catches a placement
written into `research/facts.json` some other way."""
from __future__ import annotations

from pathlib import Path

from common import Failure
from facts import BASE, BaseUnreadable, FactBase


def gate_case_anchored(folder: Path) -> list[Failure]:
    try:
        base = FactBase(Path(folder)).load()
    except BaseUnreadable:
        return []  # fact-quoted reports it
    return [Failure("case-anchored", f"{BASE} {f.get('id')} ({f.get('entity', '')})", str(f.get("value", ""))[:120],
                    f"{why}; a fact is placed only through `research.py place`")
            for f, why in base.placement_errors()]
