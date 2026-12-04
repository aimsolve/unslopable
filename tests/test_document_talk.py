"""Tests of the gate `no-document-talk` judging every element of the text, in any language.

The gate (library row `no-document-talk`, off by default) is switched on by `gates_on: no-document-talk` in the
document's GATES.md or in the project's `.unslopable/GATES.md`. Once on, every element of TEXT.md that has text gets
exactly one judge `unslopable:gate-no-document-talk`, holding all the element's blocks; the English word list of
`gates/scripts/no_document_talk.py` only marks, in that judge's input, the sentences it found. The gate `no-announcing`
keeps its behaviour (one judge per flagged paragraph); it is tested in tests/test_gates.py, DocumentTalkAndAnnouncing.

Everything is driven from the outside, as in tests/test_project_gates.py and tests/test_token_settings.py: the gate
hook `hooks/gate_run.py` fed a recorded PostToolUse Write (its state in `<doc>/.gates/`: requests.json, due.json,
inputs/), the gate runner's script `hooks/collect_judges.py next`, and the plugin's request code
`judge_gates.text_requests` for the English documents (their hook run would need the spaCy parse through uv).

A judge belongs to the element its unit names (`... S1.e1 ...`), as every element-level judge's unit does today.

  SKIP_SPACY=1 python3 -m unittest tests.test_document_talk -v

The cases, by the "done when" condition they serve:
  1. PolishDocument     a Polish document with the gate on: after a write of TEXT.md a no-document-talk judge is due
                        whose input file holds the paragraph «Artykuł idzie w kolejności…»; JudgePrompt: the judge's
                        rule tells it to decide in the text's language
  2. EveryElement       one judge per element with text, never one per paragraph; it holds every block of its element
                        (paragraphs, a list, a table and its note, tiles, a definition, a stat, a pull quote, steps, a
                        FAQ); an element with no text yet has none; switched on by the project's .unslopable/GATES.md
                        too; Unchanged: a later write leaves the judge of an unchanged element alone, its verdict
                        stands, even when the lines above it moved; Panels: with `judges: panel` the runner's script
                        hands these judges out inside panels, with the gate's rule and the member's input
  3. FlaggedSentences   the sentences the English script finds are marked «…» in the input of their element's judge,
                        the other sentences of the element are there unmarked
  4. GateOff            off (the default): no no-document-talk judge reaches the runner; switching the gate on adds
                        one judge per element and changes no other judge (gate, unit, id)
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import json
import re
import unittest
from pathlib import Path

try:
    from tests.test_gates import (FIXTURE, ROOT, TILES_PLAN_KIND, TILES_TEXT, Folder, bakery, jg, pass_every_judge,
                                  polish_brief, with_gates_on)
    from tests.test_project_gates import Project, hook
    from tests.test_token_settings import (PANEL_AGENT, blocks, full_round, input_lines, members_in, rule_lines,
                                           write_project_gates)
    from tests import test_elements as kinds
except ImportError:
    from test_gates import (FIXTURE, ROOT, TILES_PLAN_KIND, TILES_TEXT, Folder, bakery, jg,  # noqa: F401
                            pass_every_judge, polish_brief, with_gates_on)
    from test_project_gates import Project, hook
    from test_token_settings import (PANEL_AGENT, blocks, full_round, input_lines, members_in, rule_lines,
                                     write_project_gates)
    import test_elements as kinds

GATE = "no-document-talk"
AGENT = "unslopable:gate-no-document-talk"
JUDGE_FILE = ROOT / "gates" / "judges" / "gate-no-document-talk.md"
ELEMENT_ID = re.compile(r"\bS\d+(?:\.\d+)*\.e\d+\b")

# ================================================================ the Polish document
# An article for a concert organiser. S0.e1 is the paragraph that passed the gate in a real Polish article: it talks
# about the article itself, with no English word the script knows. S2.e2 leads in a table by saying what it holds.

ARTICLE_TALK = ("Artykuł idzie w kolejności, w jakiej sprawy pojawiają się przed organizatorem. Najpierw sprawdzasz, "
                "co robi z koncertu imprezę masową, potem ochronę i pomoc medyczną, na końcu papiery z terminami "
                "liczonymi od daty koncertu.")
TABLE_LEAD_IN = "Oba minima zestawia tabela:"

PL_PLAN = """
Approved sections by plan-approver for Test Author, 2026-11-19

Approved elements by plan-approver for Test Author, 2026-11-19

# Plan

- S0 · **Wstęp** · co organizator sprawdza przed koncertem · heading: none · 2 lines
  - S0.e1 · paragraph · kolejność spraw organizatora · 2 lines
- S1 · **Impreza masowa** · kiedy koncert staje się imprezą masową · 4 lines
  - S1.e1 · paragraph · liczba miejsc decyduje o zgodzie · 2 lines
  - S1.e2 · list · co trzeba złożyć w urzędzie · 2 lines
- S2 · **Ochrona i pomoc medyczna** · kto pilnuje widzów · 6 lines
  - S2.e1 · paragraph · ustawa wyznacza dwa minima · 2 lines
  - S2.e2 · paragraph · minima ochrony i ratowników w tabeli · 4 lines
"""

PL_PARAS = {
    "S0.e1": ARTICLE_TALK,
    "S1.e1": "Koncert w hali na ponad tysiąc miejsc jest imprezą masową. Na taki koncert wójt wydaje zgodę.",
    "S1.e2": "- Wniosek o zgodę składasz w urzędzie gminy.\n- Do wniosku dołączasz opinię policji.",
    "S2.e1": "Ustawa wyznacza dwa minima dla koncertu: liczbę pracowników ochrony i liczbę ratowników.",
    "S2.e2": (TABLE_LEAD_IN + "\n\n| Widzowie | Pracownicy ochrony | Ratownicy |\n| --- | --- | --- |\n"
              "| do 1000 | 10 | 2 |\n| ponad 1000 | 1 na 100 widzów | 1 na 500 widzów |"),
}
PL_ELEMENTS = sorted(PL_PARAS)
PL_HEADINGS = {"S1": "Impreza masowa", "S2": "Ochrona i pomoc medyczna"}

# the fixture GATES.md, loosened so the Polish text passes every script gate and the hook reaches the judges
PL_GATES = ((FIXTURE / "GATES.md").read_text(encoding="utf-8")
            .replace("sentence_max_words: 20", "sentence_max_words: 30")
            .replace("total_lines: 20", "total_lines: 14")
            .replace("length_tolerance_pct: 20", "length_tolerance_pct: 5000"))
assert "sentence_max_words: 30" in PL_GATES and "length_tolerance_pct: 5000" in PL_GATES


def pl_text(paras: dict | None = None) -> str:
    """TEXT.md of the concert article: the lead, then one `## heading` per section, each element under its marker."""
    paras = dict(PL_PARAS, **(paras or {}))
    out, sec = ["# Koncert w hali sportowej", ""], None
    for el, body in paras.items():
        s = el.split(".")[0]
        if s != sec and s in PL_HEADINGS:
            out += [f"## {PL_HEADINGS[s]}", ""]
        sec = s
        out += [f"<!-- {el} -->", body, ""]
    return "\n".join(out)


def pl_gates(*extra: str) -> str:
    return PL_GATES.rstrip("\n") + "\n" + "".join(e + "\n" for e in extra)


def polish_doc(*gates_extra: str, paras: dict | None = None) -> Folder:
    """The concert article with a Polish brief; `gates_extra` lines are added to its GATES.md."""
    return Folder(PLAN=PL_PLAN, **{"BRIEF.md": polish_brief(), "TEXT.md": pl_text(paras), "TERMS.md": "# Terms\n",
                                   "GATES.md": pl_gates(*gates_extra)})


# ================================================================ helpers

def element_of(unit: str) -> str | None:
    found = set(ELEMENT_ID.findall(unit))
    return found.pop() if len(found) == 1 else None


def talk_requests(doc) -> list:
    return [r for r in jg.text_requests(doc, []) if r.gate == GATE]


def by_element(units: list[str]) -> dict[str | None, int]:
    """How many judges name each element in their unit (None: a unit naming no element, or several)."""
    out: dict[str | None, int] = {}
    for u in units:
        out[element_of(u)] = out.get(element_of(u), 0) + 1
    return out


def state(folder: Path, name: str) -> dict:
    return json.loads((folder / ".gates" / name).read_text(encoding="utf-8"))


def run_of(folder: Path) -> tuple[list[str], list[str], dict]:
    """The last hook run on TEXT.md: (every judge, the judges due now, the request index)."""
    run = state(folder, "due.json")["TEXT.md"]
    return run["all"], run["due"], state(folder, "requests.json")


def talk_ids(folder: Path, which: str = "all") -> dict[str, list[str]]:
    """The no-document-talk judges of the last hook run (`all` or `due`), by the element their unit names."""
    every, due, index = run_of(folder)
    out: dict[str, list[str]] = {}
    for j in (every if which == "all" else due):
        if index[j]["gate"] == GATE:
            out.setdefault(element_of(index[j]["unit"]), []).append(j)
    return out


def input_file(folder: Path, jid: str) -> str:
    return (folder / ".gates" / "inputs" / f"{jid}.md").read_text(encoding="utf-8")


def gate_rule() -> str:
    text = JUDGE_FILE.read_text(encoding="utf-8")
    assert "\n## The gate" in text, JUDGE_FILE
    return text.split("\n## The gate", 1)[1]


# ================================================================ 1. the Polish document

class PolishDocument(unittest.TestCase):
    def test_the_paragraph_about_the_article_gets_a_judge_after_a_write(self):
        f = polish_doc("gates_on: no-document-talk")
        try:
            ctx = hook(f.path / "TEXT.md")
            self.assertIn("START ONE AGENT NOW", ctx, ctx[:800])  # script gates passed: the judges are due
            due = talk_ids(f.path, "due")
            holding = [j for ids in due.values() for j in ids if ARTICLE_TALK in input_file(f.path, j)]
            self.assertEqual(len(holding), 1, f"no-document-talk judges due: {due}")
            _, _, index = run_of(f.path)
            self.assertEqual(index[holding[0]]["agent"], AGENT)
            self.assertEqual(element_of(index[holding[0]]["unit"]), "S0.e1", index[holding[0]]["unit"])
        finally:
            f.close()

    def test_every_element_of_the_polish_text_gets_its_judge(self):
        f = polish_doc("gates_on: no-document-talk")
        try:
            hook(f.path / "TEXT.md")
            due = talk_ids(f.path, "due")
            self.assertEqual(sorted(due), PL_ELEMENTS, due)
            self.assertTrue(all(len(ids) == 1 for ids in due.values()), due)
            self.assertIn(TABLE_LEAD_IN, input_file(f.path, due["S2.e2"][0]))
        finally:
            f.close()


class JudgePrompt(unittest.TestCase):
    def test_the_rule_tells_the_judge_to_decide_in_the_texts_language(self):
        rule = gate_rule()
        self.assertRegex(rule, re.compile(r"\b(?:whatever|any) language\b", re.I),
                         "the rule of gate-no-document-talk.md says nothing about the language of the text: a judge "
                         "reading it decides on English wording only")


# ================================================================ 2. one judge per element

class EveryElement(unittest.TestCase):
    def test_one_judge_per_element_not_per_paragraph(self):
        # S1.e1 holds two paragraphs, each with a sentence the English script flags: still one judge for S1.e1
        two = "This report covers the bakery's morning. The ovens start early.\n\nThis document also describes the shop."
        f = bakery({"S1.e1": two}, **{"GATES.md": with_gates_on("no-document-talk")})
        try:
            reqs = talk_requests(f.doc())
            self.assertEqual(by_element([r.unit for r in reqs]),
                             {"S1.e1": 1, "S1.e2": 1, "S2.e1": 1, "S2.e2": 1, "S3.e1": 1})
            (s1,) = [r for r in reqs if element_of(r.unit) == "S1.e1"]
            self.assertIn("The ovens start early.", s1.input)
            self.assertIn("This document also describes the shop.", s1.input)
            self.assertEqual(len({r.id for r in reqs}), len(reqs), "two elements share one judge id")
        finally:
            f.close()

    def test_an_element_with_no_text_yet_has_no_judge(self):
        f = bakery(drop=("S2.e2", "S3.e1"), **{"GATES.md": with_gates_on("no-document-talk")})
        try:
            self.assertEqual(by_element([r.unit for r in talk_requests(f.doc())]),
                             {"S1.e1": 1, "S1.e2": 1, "S2.e1": 1})
        finally:
            f.close()

    def test_the_judge_holds_a_paragraph_its_table_its_note_and_tiles(self):
        f = Folder(PLAN=(FIXTURE / "PLAN.md").read_text(encoding="utf-8").replace(*TILES_PLAN_KIND),
                   **{"TEXT.md": TILES_TEXT, "BRIEF.md": polish_brief(), "GATES.md": with_gates_on("no-document-talk")})
        try:
            reqs = talk_requests(f.doc())
            self.assertEqual(by_element([r.unit for r in reqs]), {"S2.1.e1": 1, "S2.2.e0": 1, "S2.2.e1": 1})
            got = {element_of(r.unit): r.input for r in reqs}
            for words in ("A team picks one of two plans before it starts.", "Basic", "5 EUR", "Pro", "20 EUR",
                          "Seats", "Prices exclude VAT."):
                self.assertIn(words, got["S2.1.e1"], words)
            for words in ("Monthly", "the team pays each month and can stop at any time", "Yearly",
                          "the team pays once a year at a lower price"):
                self.assertIn(words, got["S2.2.e1"], words)
            self.assertNotIn("A team chooses how it pays", got["S2.2.e1"])  # S2.2.e0 is another element
        finally:
            f.close()

    def test_the_judge_holds_a_definition_a_stat_a_quote_steps_and_a_faq(self):
        f = Folder(PLAN=kinds.PLAN, **{"TEXT.md": kinds.TEXT, "TERMS.md": kinds.TERMS, "BRIEF.md": polish_brief(),
                                       "GATES.md": kinds.GATES.rstrip("\n") + "\ngates_on: no-document-talk\n"})
        try:
            reqs = talk_requests(f.doc())
            elements = ["S0.e1", "S1.e1", "S1.e2", "S1.e3", "S1.e4", "S1.e5", "S2.e0", "S2.e1", "S2.e2"]
            self.assertEqual(by_element([r.unit for r in reqs]), {e: 1 for e in elements})
            got = {element_of(r.unit): r.input for r in reqs}
            expect = {
                "S1.e2": ("Check valve", "It keeps the pipe full when the pump stops."),
                "S1.e3": ("900 litres", "of water reach the tank in one hour."),
                "S1.e4": ("A full tank in May means a quiet summer.",),
                "S2.e1": ("Open the cap", "turn the brass cap on top of the pump to the left", "Fill the body",
                          "Close the cap", "Switch on", "the pump draws water from the well within a minute"),
                "S2.e2": ("Can the pump run dry?", "No. A float switch stops it when the well runs low.",
                          "Can it lift water from a pond?", "Only clean water. Sand wears the seal in a few weeks."),
            }
            for el, words in expect.items():
                for w in words:
                    self.assertIn(w, got[el], (el, w))
        finally:
            f.close()

    def test_switched_on_by_the_projects_gates_md(self):
        p = Project(**{"PLAN.md": PL_PLAN.lstrip("\n"), "TEXT.md": pl_text(), "TERMS.md": "# Terms\n",
                       "GATES.md": pl_gates()})
        try:
            write_project_gates(p.root, "gates_on: no-document-talk\n")
            hook(p.doc / "TEXT.md")
            due = talk_ids(p.doc, "due")
            self.assertEqual(sorted(due), PL_ELEMENTS, due)
            self.assertTrue(all(len(ids) == 1 for ids in due.values()), due)
        finally:
            p.close()


class Unchanged(unittest.TestCase):
    """A judge's verdict stands while its element's text stays the same (the judge id follows its input)."""

    def test_a_later_write_makes_due_only_the_changed_elements_judge(self):
        f = polish_doc("gates_on: no-document-talk")
        t = f.path / "TEXT.md"
        try:
            hook(t)
            first = talk_ids(f.path, "due")
            self.assertEqual(sorted(first), PL_ELEMENTS, first)
            pass_every_judge(f.path)

            # the same text again: nothing of this gate is due (with nothing due the hook leaves due.json as it was,
            # so ask the hook's context and the runner)
            self.assertNotIn("START ONE AGENT", hook(t))
            self.assertNotIn(AGENT, full_round(f.path))

            # S1.e1 changes and grows by a line, so every element below it moves down: only S1.e1's judge is due
            new = "Koncert w hali na ponad tysiąc miejsc jest imprezą masową.\nNa taki koncert zgodę wydaje wójt gminy."
            t.write_text(pl_text({"S1.e1": new}), encoding="utf-8")
            ctx = hook(t)
            self.assertIn("START ONE AGENT NOW", ctx, ctx[:800])
            due = talk_ids(f.path, "due")
            self.assertEqual(sorted(due), ["S1.e1"], due)
            self.assertIn("zgodę wydaje wójt gminy", input_file(f.path, due["S1.e1"][0]))
            after = talk_ids(f.path, "all")
            for el in PL_ELEMENTS:
                if el != "S1.e1":
                    self.assertEqual(after.get(el), first[el], el)
        finally:
            f.close()


class Panels(unittest.TestCase):
    def test_the_runner_hands_these_judges_out_in_panels(self):
        f = polish_doc("gates_on: no-document-talk", "judges: panel")
        try:
            hook(f.path / "TEXT.md")
            talk = [j for ids in talk_ids(f.path, "due").values() for j in ids]
            self.assertEqual(len(talk), len(PL_ELEMENTS), talk)
            out = full_round(f.path)
            bl = blocks(out)
            alone = [jid for a, jid, _ in bl if a != PANEL_AGENT]
            panels = [inp for a, _, inp in bl if a == PANEL_AGENT]
            self.assertTrue(panels, out[:800])
            rule = rule_lines(AGENT)
            for j in talk:
                self.assertNotIn(j, alone, "a no-document-talk judge handed out alone")
                holding = [inp for inp in panels if j in members_in(f.path, inp)]
                self.assertEqual(len(holding), 1, (j, "panels holding it"))
                text = Path(holding[0]).read_text(encoding="utf-8")
                for ln in rule:
                    self.assertIn(ln, text, (j, "a line of the gate's rule"))
                for ln in input_lines(f.path, j):
                    self.assertIn(ln, text, (j, "a line of the member's input"))
        finally:
            f.close()


# ================================================================ 3. the English script's sentences stay marked

class FlaggedSentences(unittest.TestCase):
    TALK = {"S1.e1": "The ovens start before dawn. This report covers the bakery's morning.\n\n"
                     "The first loaves come out at six. This document also describes the shop."}

    def test_flagged_sentences_are_marked_in_their_elements_judge(self):
        f = bakery(self.TALK, **{"GATES.md": with_gates_on("no-document-talk")})
        try:
            reqs = talk_requests(f.doc())
            s1 = [r for r in reqs if element_of(r.unit) == "S1.e1"]
            self.assertEqual(len(s1), 1, [r.unit for r in s1])
            inp = s1[0].input
            self.assertIn("«This report covers the bakery's morning.»", inp)
            self.assertIn("«This document also describes the shop.»", inp)
            for plain in ("The ovens start before dawn.", "The first loaves come out at six."):
                self.assertIn(plain, inp)
                self.assertNotIn(f"«{plain}»", inp)
            (s2,) = [r for r in reqs if element_of(r.unit) == "S2.e1"]
            self.assertIn("The shop opens at seven.", s2.input)
            self.assertNotIn("«The shop opens at seven.»", s2.input)
        finally:
            f.close()

    def test_a_flagged_tile_is_marked_in_the_tiles_judge(self):
        text = TILES_TEXT.replace("at a lower price.", "at a lower price, a testament to this document's tapestry.")
        f = Folder(PLAN=(FIXTURE / "PLAN.md").read_text(encoding="utf-8").replace(*TILES_PLAN_KIND),
                   **{"TEXT.md": text, "BRIEF.md": polish_brief(), "GATES.md": with_gates_on("no-document-talk")})
        try:
            reqs = talk_requests(f.doc())
            self.assertEqual(by_element([r.unit for r in reqs]), {"S2.1.e1": 1, "S2.2.e0": 1, "S2.2.e1": 1})
            (tiles,) = [r for r in reqs if element_of(r.unit) == "S2.2.e1"]
            self.assertIn("a testament to this document's tapestry.»", tiles.input)
            self.assertIn("the team pays each month and can stop at any time", tiles.input)
        finally:
            f.close()


# ================================================================ 4. off: nothing of this gate, every other judge as before

def _hook_rows(f: Folder) -> list[list[str]]:
    hook(f.path / "TEXT.md")
    every, _, index = run_of(f.path)
    return sorted([index[j]["gate"], index[j]["unit"], j] for j in every)


class GateOff(unittest.TestCase):
    def test_off_no_judge_reaches_the_runner(self):
        f = polish_doc()
        try:
            hook(f.path / "TEXT.md")
            _, due, index = run_of(f.path)
            self.assertTrue(due)
            self.assertNotIn(AGENT, {index[j]["agent"] for j in due})
            self.assertNotIn(AGENT, full_round(f.path))
        finally:
            f.close()

    def test_switching_the_gate_on_changes_no_other_judge(self):
        off, on = polish_doc(), polish_doc("gates_on: no-document-talk")
        try:
            rows_off = _hook_rows(off)
            rows_on = _hook_rows(on)
            self.assertEqual(len([r for r in rows_on if r[0] == GATE]), len(PL_ELEMENTS))
            self.assertEqual([r for r in rows_on if r[0] != GATE], rows_off)
        finally:
            off.close()
            on.close()


if __name__ == "__main__":
    unittest.main()
