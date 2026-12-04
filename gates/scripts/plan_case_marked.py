"""plan-case-marked (script): on plan level 3, an element whose `facts:` hold a fact the research placed as an
example (a fact about one place, organization or event) says so: its «what it says» names the word «example» and the
example's city, so the writer announces it as an example and never as general knowledge."""
from __future__ import annotations

import re
from pathlib import Path

from common import Failure
from docs import Doc, PLAN_FILE, load, plain
from facts import BASE, BaseUnreadable, FactBase, city_on_page


def gate_plan_case_marked(doc) -> list[Failure]:
    if not isinstance(doc, Doc):
        doc = load(Path(doc))
    if not (doc.folder / BASE).exists():
        return []
    try:
        base = FactBase(doc.folder).load()
    except BaseUnreadable:
        return []
    examples = {f["id"]: f for f in base.facts if f.get("role") == "example"}
    out = []
    for r in doc.plans.get(3, []):
        ids = re.findall(r"\bF\d+\b", plain(r.get("facts")))
        says = plain(r.get("says"))
        for fid in ids:
            f = examples.get(fid)
            if f is None:
                continue
            city = f.get("city") or ""
            if not re.search(r"\bexamples?\b", says, re.I) or (city and not city_on_page(city, says)):
                where = f"{f.get('place')}, {city}" if city else f.get("place")
                out.append(Failure("plan-case-marked", f"{PLAN_FILE} {r.id}", fid,
                                   f"{fid} is an example of the research ({where}): say in the element that it is "
                                   f"an example (the English word «example»){' and name its city as the source spells it' if city else ''}, "
                                   f"e.g. «… as an example: "
                                   f"{where} …»"))
    return out
