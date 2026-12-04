"""Tests of 1.9.0: the gate `paragraph-min-sentences` (a paragraph element has at least `paragraph_min_sentences`
sentences, 2 when absent), the gate `element-own-form` (no prose under the marker of a non-paragraph element), the
`paragraph`-element lead-in of `list-lead-in`, and the sentence splitter on Polish.

  python3 -m unittest tests.test_paragraph_min_sentences -v
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import shutil
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gates" / "scripts"))
sys.path.insert(0, str(ROOT / "gates" / "lib"))

import docs  # noqa: E402
import element_own_form as eof  # noqa: E402
import list_lead_in  # noqa: E402
import paragraph_min_sentences as pms  # noqa: E402
import run_scripts  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "doc"

GATES = """# Gates
sentence_max_words: 20
heading_max_words: 8
terms_before_first_figure: 3
new_terms_per_unit: 2
total_lines: 16
words_per_line: 10
length_tolerance_pct: 50
out_of_scope_terms: Bluebird
"""

# A Polish article: the lead, a paragraph of one sentence, a definition, a list led in by a paragraph, a FAQ.
PLAN = """# Plan

- S0 · **Lead** · kiedy są andrzejki · heading: none · 2 lines
  - S0.e1 · paragraph · andrzejki wypadają w nocy z 29 na 30 listopada · 2 lines
- S1 · **Skąd się wzięły** · dawne wróżby · 14 lines
  - S1.e1 · paragraph · chłopcy wróżyli w osobny wieczór · 2 lines
  - S1.e2 · definition · katarzynki; explains: katarzynki · 2 lines
  - S1.e3 · paragraph · co robią dziś grupy przyjaciół · 2 lines
  - S1.e4 · bulleted_list · zabawy · 3 lines
  - S1.e5 · faq · czy andrzejki są świętem · 3 lines
  - S1.e6 · summary · co zostało z dawnych wróżb · 2 lines
"""

TEXT = """<!-- S0.e1 -->
Andrzejki 2026 wypadają w nocy z niedzieli 29 na poniedziałek 30 listopada. Żaden klub nie gra wtedy do rana.

## Skąd się wzięły

<!-- S1.e1 -->
Chłopcy wróżyli w osobny wieczór, o własnej nazwie.

<!-- S1.e2 -->
::: definition
**Katarzynki** — wieczór wróżb kawalerów w nocy z 24 na 25 listopada.
:::

<!-- S1.e3 -->
Dziś wróży się w gronie przyjaciół, np. przy stole w domu. Grupa wybiera zwykle dwie zabawy:

<!-- S1.e4 -->
- Lanie wosku przez klucz.
- Ustawianie butów do drzwi.
- Losowanie karteczek z imionami.

<!-- S1.e5 -->
::: faq
**Czy andrzejki są świętem?**
Nie.
:::

<!-- S1.e6 -->
Z dawnych wróżb zostały zabawy.
"""

CHLOPCY = "Chłopcy wróżyli w osobny wieczór, o własnej nazwie."


class Doc:
    """A copy of the fixture document in a temp dir with a Polish brief and the given files."""

    def __init__(self, plan: str = PLAN, text: str = TEXT, gates: str = GATES):
        self.tmp = tempfile.mkdtemp()
        self.path = Path(self.tmp) / "doc"
        shutil.copytree(FIXTURE, self.path, ignore=shutil.ignore_patterns(".*"))
        brief = (FIXTURE / "BRIEF.md").read_text(encoding="utf-8").replace("English.", "Polish.")
        for name, body in (("BRIEF.md", brief), ("PLAN.md", plan), ("TEXT.md", text), ("GATES.md", gates),
                           ("TERMS.md", "# Terms\n\n## Explain\n\n- katarzynki — wieczór wróżb kawalerów\n")):
            (self.path / name).write_text(textwrap.dedent(body), encoding="utf-8")

    def load(self):
        return docs.load(self.path)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Splitter(unittest.TestCase):
    def test_polish_capitals_open_a_sentence(self):
        self.assertEqual(docs.split_sentences("Kot śpi. Żaden pies nie szczeka. Łąka jest mokra."),
                         ["Kot śpi.", "Żaden pies nie szczeka.", "Łąka jest mokra."])

    def test_polish_abbreviations_and_numbers_do_not_end_a_sentence(self):
        self.assertEqual(docs.split_sentences("Bilet kosztuje ok. 50 zł. Klub jest przy ul. Św. Marcin 80, m.in. "
                                              "dla studentów. (Np. Ola.) Koniec w 2026 r. Potem cisza."),
                         ["Bilet kosztuje ok. 50 zł.", "Klub jest przy ul. Św. Marcin 80, m.in. dla studentów.",
                          "(Np. Ola.)", "Koniec w 2026 r.", "Potem cisza."])

    def test_english_abbreviations(self):
        self.assertEqual(docs.split_sentences("Mr. Smith came, e.g. at noon. He left."),
                         ["Mr. Smith came, e.g. at noon.", "He left."])

    def test_english_sentence_ends_that_look_like_polish_abbreviations(self):
        for t in ("It was OK. Then we left.", "He works for Acme Co. They pay well.", "Smith et al. Then more."):
            self.assertEqual(len(docs.split_sentences(t)), 2, t)

    def test_a_lower_case_word_after_a_full_stop_does_not_open_a_sentence(self):
        self.assertEqual(len(docs.split_sentences("Wersja 2.0. jest nowa.")), 1)


class TextGate(unittest.TestCase):
    def test_default_is_two_and_the_one_sentence_polish_paragraph_fails(self):
        with Doc() as d:
            fs = pms.gate_paragraph_min_sentences(d.load())
            self.assertEqual([f.where for f in fs], ["TEXT.md line 7 (S1.e1)"])
            self.assertEqual(fs[0].gate, "paragraph-min-sentences")
            self.assertEqual(fs[0].quote, CHLOPCY)
            self.assertIn("1 sentence, at least 2", fs[0].why)
            self.assertIn("Join it with the next thought", fs[0].why)
            self.assertIn("develop", fs[0].why)

    def test_only_paragraph_elements_count(self):
        # the definition, the list items, the FAQ answer «Nie.» and the summary are one sentence each: no failure
        with Doc(text=TEXT.replace(CHLOPCY, CHLOPCY + " Nazywano go katarzynkami.")) as d:
            self.assertEqual(pms.gate_paragraph_min_sentences(d.load()), [])

    def test_an_abbreviation_does_not_make_two_sentences(self):
        with Doc(text=TEXT.replace(CHLOPCY, "Chłopcy wróżyli m.in. w osobny wieczór, ok. 24 listopada.")) as d:
            self.assertEqual(len(pms.gate_paragraph_min_sentences(d.load())), 1)

    def test_the_setting(self):
        with Doc(gates=GATES + "paragraph_min_sentences: 1\n") as d:
            self.assertEqual(pms.gate_paragraph_min_sentences(d.load()), [])
        with Doc(gates=GATES + "paragraph_min_sentences: 3\n") as d:
            got = {f.where.split("(")[1].rstrip(")") for f in pms.gate_paragraph_min_sentences(d.load())}
            self.assertEqual(got, {"S0.e1", "S1.e1", "S1.e3"})
        for bad in ("two", "0"):
            with Doc(gates=GATES + f"paragraph_min_sentences: {bad}\n") as d:
                fs = pms.gate_paragraph_min_sentences(d.load())
                self.assertEqual([f.gate for f in fs], ["config"])

    def test_run_text_reports_it(self):
        with Doc() as d:
            gates = {f.gate for f in run_scripts.run_text(d.load(), [])[0]}
            self.assertIn("paragraph-min-sentences", gates)

    def test_gates_off_switches_it_off(self):
        with Doc(gates=GATES + "gates_off: paragraph-min-sentences (the brief asks for one-line paragraphs)\n") as d:
            gates = {f.gate for f in run_scripts.run_text(d.load(), [])[0]}
            self.assertNotIn("paragraph-min-sentences", gates)


class PlanGate(unittest.TestCase):
    def test_a_size_too_small_for_the_minimum_fails(self):
        # 2 sentences × 20 words / 3 = 13.3 words, over 10 words a line: 2 lines at least
        with Doc(plan=PLAN.replace("chłopcy wróżyli w osobny wieczór · 2 lines",
                                   "chłopcy wróżyli w osobny wieczór · 1 line")) as d:
            fs = pms.gate_paragraph_min_sentences_plan(d.load())
            self.assertEqual([(f.gate, f.where) for f in fs], [("paragraph-min-sentences", "PLAN.md S1.e1")])
            self.assertIn("at least 2 lines", fs[0].why)
            self.assertIn("paragraph-min-sentences", {f.gate for f in run_scripts.run_plan(d.load(), 3)})

    def test_two_lines_pass_and_other_kinds_are_not_sized(self):
        with Doc(plan=PLAN.replace("faq · czy andrzejki są świętem · 3 lines", "faq · czy andrzejki są świętem · 1 line")) as d:
            self.assertEqual(pms.gate_paragraph_min_sentences_plan(d.load()), [])

    def test_a_minimum_that_breaks_plain_text_max_lines_fails_as_config(self):
        with Doc(gates=GATES + "paragraph_min_sentences: 4\nplain_text_max_lines: 2\n") as d:
            fs = pms.gate_paragraph_min_sentences_plan(d.load())
            self.assertEqual([f.gate for f in fs], ["config"])
            self.assertIn("plain_text_max_lines", fs[0].why)


class ElementOwnForm(unittest.TestCase):
    STRAY = TEXT.replace("<!-- S1.e1 -->\n" + CHLOPCY + "\n\n<!-- S1.e2 -->\n",
                         "<!-- S1.e2 -->\n" + CHLOPCY + "\n\n")
    STRAY_PLAN = PLAN.replace("  - S1.e1 · paragraph · chłopcy wróżyli w osobny wieczór · 2 lines\n", "")

    def test_a_sentence_above_a_definition_under_its_marker_fails(self):
        with Doc(plan=self.STRAY_PLAN, text=self.STRAY) as d:
            fs = eof.gate_element_own_form(d.load())
            self.assertEqual([(f.gate, f.where, f.quote) for f in fs],
                             [("element-own-form", "TEXT.md line 7 (S1.e2)", CHLOPCY)])
            self.assertIn("«definition»", fs[0].why)
            self.assertIn("`paragraph` element", fs[0].why)
            self.assertIn("element-own-form", {f.gate for f in run_scripts.run_text(d.load(), [])[0]})

    def test_a_lead_in_under_a_list_marker_fails_both_gates(self):
        text = TEXT.replace("Grupa wybiera zwykle dwie zabawy:\n\n<!-- S1.e4 -->\n",
                            "\n\n<!-- S1.e4 -->\nGrupa wybiera zwykle dwie zabawy:\n\n").replace(
            " \n\n\n<!-- S1.e4 -->", "\n\n<!-- S1.e4 -->")
        with Doc(text=text) as d:
            doc = d.load()
            self.assertEqual([f.where for f in eof.gate_element_own_form(doc)], ["TEXT.md line 18 (S1.e4)"])
            self.assertEqual(len(list_lead_in.gate_list_lead_in(doc)), 1)

    def test_paragraph_summary_and_unknown_kinds_may_be_prose(self):
        plan = PLAN.replace("S1.e6 · summary", "S1.e6 · closing thought")
        for p in (PLAN, plan):
            with Doc(plan=p) as d:
                self.assertEqual(eof.gate_element_own_form(d.load()), [])
        for kind in ("bulleted_list", "numbered list", "table", "tiles", "yes_no", "steps vertical", "callout",
                     "stat", "pull_quote", "faq", "definition", "diagram", "screenshot", "chart", "generated_image"):
            self.assertTrue(eof.has_own_form(kind), kind)


class ProseKindsAgree(unittest.TestCase):
    """A `summary` or a kind outside the library may hold a paragraph and a list under one marker: element-own-form
    and list-lead-in agree on it, in the plan and in the text."""

    def test_summary_and_unknown_kind_with_a_paragraph_and_a_list(self):
        text = TEXT.replace("<!-- S1.e6 -->\nZ dawnych wróżb zostały zabawy.\n",
                            "<!-- S1.e6 -->\nZ dawnych wróżb zostały zabawy. Trzy przetrwały do dziś:\n\n"
                            "- Lanie wosku.\n- Buty do drzwi.\n- Karteczki.\n")
        for kind in ("summary", "checklist"):
            with Doc(plan=PLAN.replace("S1.e6 · summary", f"S1.e6 · {kind}"), text=text) as d:
                doc = d.load()
                self.assertEqual(eof.gate_element_own_form(doc), [], kind)
                self.assertEqual(list_lead_in.gate_list_lead_in(doc), [], kind)
                self.assertEqual(list_lead_in.gate_list_lead_in_plan(doc), [], kind)

    def test_a_note_under_a_table_fails_and_says_where_it_goes(self):
        plan = PLAN.replace("S1.e4 · bulleted_list · zabawy", "S1.e4 · table · zabawy")
        text = TEXT.replace("- Lanie wosku przez klucz.\n- Ustawianie butów do drzwi.\n- Losowanie karteczek z imionami.\n",
                            "| Zabawa | Czas |\n| --- | --- |\n| Wosk | 10 min |\n\nCeny bez VAT.\n")
        with Doc(plan=plan, text=text) as d:
            fs = eof.gate_element_own_form(d.load())
            self.assertEqual([f.quote for f in fs], ["Ceny bez VAT."])
            self.assertIn("A note after the block", fs[0].why)


class LeadInIsAParagraphElement(unittest.TestCase):
    def test_text_list_after_its_paragraph_element_passes(self):
        with Doc() as d:
            self.assertEqual(list_lead_in.gate_list_lead_in(d.load()), [])

    def test_plan_list_right_after_a_non_paragraph_fails(self):
        plan = PLAN.replace("  - S1.e3 · paragraph · co robią dziś grupy przyjaciół · 2 lines\n", "")
        with Doc(plan=plan) as d:
            fs = list_lead_in.gate_list_lead_in_plan(d.load())
            self.assertEqual([(f.gate, f.where) for f in fs], [("list-lead-in", "PLAN.md S1.e4")])
            self.assertIn("S1.e2", fs[0].why)
        with Doc() as d:
            self.assertEqual(list_lead_in.gate_list_lead_in_plan(d.load()), [])

    def test_plan_steps_and_yes_no_after_a_non_paragraph_fail_and_a_first_element_is_left_to_paragraph_first(self):
        for kind in ("steps vertical", "yes_no"):
            plan = PLAN.replace("  - S1.e3 · paragraph · co robią dziś grupy przyjaciół · 2 lines\n", "") \
                .replace("S1.e4 · bulleted_list", f"S1.e4 · {kind}")
            with Doc(plan=plan) as d:
                self.assertEqual([f.where for f in list_lead_in.gate_list_lead_in_plan(d.load())], ["PLAN.md S1.e4"])
        plan = PLAN.replace("  - S1.e1 · paragraph · chłopcy wróżyli w osobny wieczór · 2 lines\n"
                            "  - S1.e2 · definition · katarzynki; explains: katarzynki · 2 lines\n"
                            "  - S1.e3 · paragraph · co robią dziś grupy przyjaciół · 2 lines\n", "")
        with Doc(plan=plan) as d:
            self.assertEqual(list_lead_in.gate_list_lead_in_plan(d.load()), [])


if __name__ == "__main__":
    unittest.main()
