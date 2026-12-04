"""wiki-placed (script): once the research wiki is written, every fact of the base is placed on one topic and stands
on one page, and the wiki is the one the base renders now (not stale after a later change, not edited by hand). Only
`research.py finish` writes the wiki."""
from __future__ import annotations

import re
from pathlib import Path

from common import Failure
from facts import BASE, WIKI, WIKI_INDEX, BaseUnreadable, FactBase


def gate_wiki_placed(folder: Path) -> list[Failure]:
    folder = Path(folder)
    if not (folder / WIKI_INDEX).exists():
        return []
    if not (folder / BASE).exists():
        return [Failure("wiki-placed", str(WIKI_INDEX), "", f"the wiki exists without a fact base ({BASE}); only "
                        "`research.py finish` writes it")]
    try:
        base = FactBase(folder).load()
    except BaseUnreadable:
        return []  # fact-quoted reports it
    out = [Failure("wiki-placed", f"{BASE} {f.get('id')}", str(f.get("value", ""))[:120],
                   "not placed on a topic; place it with `research.py place` (the ingest agent does) and run "
                   "`research.py finish` again") for f in base.pending()]
    seen: dict[str, list[str]] = {}
    for page in sorted((folder / WIKI).glob("*.md")):
        if page.name == "index.md":
            continue
        for m in re.finditer(r"^\s*- (F\d+)\s", page.read_text(encoding="utf-8"), re.M):
            seen.setdefault(m.group(1), []).append(page.name)
    out += [Failure("wiki-placed", f"{WIKI} {fid}", "", f"stands on {len(pages)} places ({', '.join(pages)}); a "
                    "fact stands on one page once") for fid, pages in sorted(seen.items()) if len(pages) > 1]
    placed = {f.get("id") for f in base.facts if f.get("topic")}
    out += [Failure("wiki-placed", f"{WIKI} {fid}", "", "placed but on no page of the wiki; run `research.py finish` "
                    "again") for fid in sorted(placed - set(seen), key=str)]
    if not out:
        want = base.wiki()
        have = {p.name: p.read_text(encoding="utf-8") for p in (folder / WIKI).glob("*.md")}
        if want != have:
            out.append(Failure("wiki-placed", str(WIKI), "", "the wiki is not the one the fact base renders as it "
                               "stands (facts or placements changed after it was written, or a page was edited by "
                               "hand); run `research.py finish` again"))
    return out
