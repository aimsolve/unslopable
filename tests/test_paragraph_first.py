"""Tests of the gate `paragraph-first` (a script gate, no judge, on by default).

The text: TEXT.md opens with a paragraph (the lead) before its first heading, or right under its H1 when it has one;
right under every heading the first element is a paragraph that opens the section. A heading that is the last thing
in TEXT.md (nothing written under it yet) is no failure.

The plan: a section or subsection item may carry `heading: none` before its size (no heading line in the text). Only
the first section (the lead) and the first subsection of a section (its intro) may carry it. Level 1: the first
section is the lead. Level 2: every section with subsections opens with an intro subsection. Level 3: the first
element of every leaf is a paragraph. The heading gates and judges skip a headless item.

  python3 -m unittest tests.test_paragraph_first -v
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import re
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
import judge_gates as jg  # noqa: E402
import run_scripts  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "doc"
HERE = ROOT / "tests" / "fixtures" / "paragraph_first"
GATE = "paragraph-first"


def _pf():
    """The gate module; imported per test so a missing module fails each test, not the whole file."""
    import paragraph_first
    return paragraph_first


def polish_brief() -> str:
    """The fixture brief in Polish: the spaCy compound gate then does not run, so run_text needs no uv."""
    return (FIXTURE / "BRIEF.md").read_text(encoding="utf-8").replace("English.", "Polish.")


class TempDoc:
    """A copy of the fixture document in a temp dir with a Polish brief and the given files (bodies dedented)."""

    def __init__(self, **files: str):
        self.tmp = tempfile.mkdtemp()
        self.path = Path(self.tmp) / "doc"
        shutil.copytree(FIXTURE, self.path, ignore=shutil.ignore_patterns(".*"))
        (self.path / "BRIEF.md").write_text(polish_brief(), encoding="utf-8")
        for name, body in files.items():
            fname = {"PLAN": "PLAN.md", "TEXT": "TEXT.md"}.get(name, name)
            (self.path / fname).write_text(textwrap.dedent(body).lstrip("\n"), encoding="utf-8")

    def doc(self):
        return docs.load(self.path)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def text_doc(text: str, folder: Path) -> docs.Doc:
    """A Doc holding only TEXT.md (no plan), so the text gate is tested on its own. TEXT.md is written to `folder`."""
    (folder / "TEXT.md").write_text(text, encoding="utf-8")
    (folder / "BRIEF.md").write_text(polish_brief(), encoding="utf-8")
    gates_md = (FIXTURE / "GATES.md").read_text(encoding="utf-8")
    (folder / "GATES.md").write_text(gates_md, encoding="utf-8")
    return docs.Doc(folder, polish_brief(), docs.read_config(gates_md), {}, {1: [], 2: [], 3: []}, [],
                    docs.read_text(text))


def lines_of(fails) -> list[int]:
    """The TEXT.md line numbers the failures point at."""
    out = []
    for f in fails:
        m = re.fullmatch(r"TEXT\.md line (\d+)", f.where)
        assert m, f"a paragraph-first failure on TEXT.md says where as `TEXT.md line N`, got {f.where!r}"
        out.append(int(m.group(1)))
    return sorted(out)


def said(f) -> str:
    return f"{f.quote} {f.why}"


# ================================================================ TEXT.md

class TextGate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self, text: str):
        fails = _pf().gate_paragraph_first(text_doc(textwrap.dedent(text).lstrip("\n"), self.tmp))
        for f in fails:
            self.assertEqual(f.gate, GATE, f.line())
        return fails

    # --- the start of the document

    def test_starts_with_h2_fails_at_line_1(self):
        fails = self.check("""
            ## When the pump runs

            The pump starts when a tap opens.
            """)
        self.assertEqual(lines_of(fails), [1], [f.line() for f in fails])
        self.assertIn("When the pump runs", said(fails[0]))
        self.assertIn("paragraph", fails[0].why.lower())

    def test_starts_with_list_or_table_fails_at_line_1(self):
        starts = {
            "list": "- Owners change the settings.\n- Plumbers fit parts.\n",
            "table": "| Part | Job |\n|---|---|\n| Switch | starts the pump |\n",
        }
        for kind, block in starts.items():
            with self.subTest(kind=kind):
                fails = self.check(block + "\nThe pump starts when a tap opens.\n\n## Settings\n\nThe cutoff "
                                           "stops the pump on a low well.\n")
                self.assertEqual(lines_of(fails), [1], [f.line() for f in fails])
                self.assertIn("paragraph", fails[0].why.lower())

    def test_starts_with_paragraph_passes(self):
        fails = self.check("""
            <!-- S1.e1 -->
            A family opens a tap and wants water at once.

            ## When the pump runs

            <!-- S2.e1 -->
            The pump starts when the pressure drops.

            ### Low water cutoff

            <!-- S2.1.e1 -->
            The cutoff stops the pump on a low well.
            """)
        self.assertEqual(fails, [])

    def test_empty_text_passes(self):
        self.assertEqual(self.check(""), [])

    def test_h1_then_h2_at_once_fails_at_the_h1(self):
        fails = self.check("""
            # A well pump in your house

            ## When the pump runs

            The pump starts when the pressure drops.
            """)
        self.assertEqual(lines_of(fails), [1], [f.line() for f in fails])
        self.assertIn("A well pump in your house", said(fails[0]))
        self.assertIn("lead", fails[0].why)          # under the title the lead is missing, not an intro
        self.assertNotIn("intro", fails[0].why)

    def test_empty_subsection_before_the_next_section_asks_for_its_paragraph(self):
        fails = self.check("""
            A lead paragraph opens the text.

            ## First

            A paragraph opens this part.

            ### Sub

            ## Second

            A paragraph opens this part.
            """)
        self.assertEqual(lines_of(fails), [7], [f.line() for f in fails])
        self.assertIn("empty", fails[0].why)         # a sibling or parent comes next: no intro to plan
        self.assertNotIn("intro", fails[0].why)

    def test_h1_then_paragraph_passes(self):
        fails = self.check("""
            # A well pump in your house

            A family opens a tap and wants water at once.

            ## When the pump runs

            The pump starts when the pressure drops.
            """)
        self.assertEqual(fails, [])

    # --- right under a heading

    def test_h2_then_h3_fails_at_the_h2_only(self):
        fails = self.check("""
            A family opens a tap and wants water at once.

            ## Settings that protect the pump

            ### Low water cutoff

            The cutoff stops the pump on a low well.
            """)
        self.assertEqual(lines_of(fails), [3], [f.line() for f in fails])
        self.assertIn("Settings that protect the pump", said(fails[0]))
        self.assertIn("paragraph", fails[0].why.lower())

    def test_h3_then_table_fails(self):
        fails = self.check("""
            A family opens a tap and wants water at once.

            ## Settings

            The settings keep the pump from harm.

            ### Pressure limits

            | Limit | Value |
            |---|---|
            | Low | 2 bar |
            """)
        self.assertEqual(lines_of(fails), [7], [f.line() for f in fails])
        self.assertIn("Pressure limits", said(fails[0]))

    def test_h2_then_callout_fails(self):
        fails = self.check("""
            A family opens a tap and wants water at once.

            ## When the pump runs

            ::: callout
            Turn the power off before you open the pump.
            :::

            The pump starts when the pressure drops.
            """)
        self.assertEqual(lines_of(fails), [3], [f.line() for f in fails])
        self.assertIn("When the pump runs", said(fails[0]))

    def test_any_non_paragraph_block_under_a_heading_fails(self):
        blocks = {
            "list": "- Owners change the settings.\n- Plumbers fit parts.",
            "figure": "![The path of the water](fig1.png)",
            "faq": "::: faq\n**Can the pump run dry?**\nNo, the cutoff stops it.\n:::",
            "steps": "::: steps vertical\n1. **Open:** open the tap.\n2. **Wait:** the pump starts.\n:::",
        }
        for kind, block in blocks.items():
            with self.subTest(kind=kind):
                fails = self.check("A family opens a tap and wants water at once.\n\n## The pump\n\n"
                                   + block + "\n\nThe pump starts when the pressure drops.\n")
                self.assertEqual(lines_of(fails), [3], [f.line() for f in fails])
                self.assertIn("The pump", said(fails[0]))

    def test_heading_with_marker_then_paragraph_passes(self):
        # an element marker is no block: the paragraph after it is still the first element under the heading
        fails = self.check("""
            <!-- S1.e1 -->
            A family opens a tap and wants water at once.

            ## When the pump runs

            <!-- S2.e1 -->
            The pump starts when the pressure drops.
            """)
        self.assertEqual(fails, [])

    def test_heading_last_in_the_file_passes(self):
        fails = self.check("""
            A family opens a tap and wants water at once.

            ## When the pump runs
            """)
        self.assertEqual(fails, [])

    def test_several_failures_each_at_its_heading(self):
        fails = self.check("""
            ## First

            ## Second

            - an item

            ### Third

            A paragraph opens this part.
            """)
        self.assertEqual(sorted(set(lines_of(fails))), [1, 3], [f.line() for f in fails])
        self.assertTrue(any("First" in said(f) for f in fails))
        self.assertTrue(any("Second" in said(f) for f in fails))

    # --- the real article that showed both faults (a Polish article on mass events, 26.11)

    def test_real_article_fails_at_lines_1_and_9_only(self):
        text = (HERE / "article.md").read_text(encoding="utf-8")
        fails = _pf().gate_paragraph_first(text_doc(text, self.tmp))
        self.assertEqual(lines_of(fails), [1, 9], [f.line() for f in fails])
        by_line = {int(f.where.split()[-1]): f for f in fails}
        self.assertIn("Kiedy wydarzenie podlega ustawie", said(by_line[1]))
        self.assertIn("Progi w plenerze i pod dachem", said(by_line[9]))

    def test_real_article_fixed_passes(self):
        text = (HERE / "article_fixed.md").read_text(encoding="utf-8")
        self.assertEqual(_pf().gate_paragraph_first(text_doc(text, self.tmp)), [])


class TextGateWiredIn(unittest.TestCase):
    """run_text runs the gate: it is on by default."""

    def run_text(self, text: str):
        d = TempDoc(TEXT=text)
        try:
            fails, _ = run_scripts.run_text(d.doc(), [])
            return [f for f in fails if f.gate == GATE]
        finally:
            d.close()

    def test_run_text_reports_a_heading_without_a_paragraph(self):
        fails = self.run_text("""
            ## When the pump runs

            <!-- S1.e1 -->
            A family opens a tap and wants the water to come at once.
            """)
        self.assertEqual(lines_of(fails), [1], [f.line() for f in fails])

    def test_run_text_passes_a_text_that_opens_with_paragraphs(self):
        fails = self.run_text("""
            <!-- S1.e1 -->
            A family opens a tap and wants the water to come at once.

            ## Settings that protect the pump

            The settings keep the pump from harm.

            ### Low water cutoff

            <!-- S2.1.e1 -->
            A low water cutoff stops the pump when the well runs low.
            """)
        self.assertEqual(fails, [])


# ================================================================ PLAN.md

GOOD_PLAN = """
    # Plan

    - S1 · **Lead** · why a house needs a well pump · heading: none · 4 lines
      - S1.e1 · paragraph · a family wants water at once · facts: F1 · 4 lines
    - S2 · **When the pump runs** · when the pump starts and stops · 8 lines
      - S2.e1 · paragraph · the switch starts and stops the pump · facts: F1 · 4 lines
      - S2.e2 · figure · the path of the water · 4 lines
    - S3 · **Settings that protect the pump** · the settings worth changing · 10 lines
      - S3.1 · **Intro** · what the settings guard · heading: none · 2 lines
        - S3.1.e1 · paragraph · the settings keep the pump from harm · facts: F3 · 2 lines
      - S3.2 · **Low water cutoff** · when to turn it off · 3 lines
        - S3.2.e1 · paragraph · the cutoff stops the pump on a low well · facts: F3 · 3 lines
      - S3.3 · **Pressure limits** · who may change the limits · 5 lines
        - S3.3.e1 · paragraph · four people decide who may change them · facts: F4 · 2 lines
        - S3.3.e2 · list · who can change them · facts: F4 · 3 lines
    """


def plan(body: str):
    return docs.read_plan(textwrap.dedent(body).lstrip("\n"))


class PlanFormat(unittest.TestCase):
    """`heading: none` is read on the first section and the first subsection of a section, and nowhere else."""

    def test_good_plan_has_no_format_problem(self):
        _, problems = plan(GOOD_PLAN)
        self.assertEqual(problems, [])

    def test_heading_none_on_a_later_section_is_a_problem(self):
        body = GOOD_PLAN.replace("· when the pump starts and stops · 8 lines",
                                 "· when the pump starts and stops · heading: none · 8 lines")
        self.assertNotEqual(body, GOOD_PLAN)
        _, problems = plan(body)
        self.assertEqual(len(problems), 1, problems)  # the lead S1 and the intro S3.1 stay valid
        self.assertRegex(problems[0], r"\bS2\b")

    def test_heading_none_on_a_later_subsection_is_a_problem(self):
        body = GOOD_PLAN.replace("· when to turn it off · 3 lines", "· when to turn it off · heading: none · 3 lines")
        self.assertNotEqual(body, GOOD_PLAN)
        _, problems = plan(body)
        self.assertEqual(len(problems), 1, problems)  # the lead S1 and the intro S3.1 stay valid
        self.assertIn("S3.2", problems[0])

    def test_heading_none_in_place_of_covers_is_a_problem(self):
        body = GOOD_PLAN.replace("· why a house needs a well pump · heading: none · 4 lines", "· heading: none · 4 lines")
        self.assertNotEqual(body, GOOD_PLAN)
        _, problems = plan(body)
        self.assertTrue(problems[0].startswith("S1 "), problems)  # then S1.e1 under an item not read
        self.assertIn("what it covers", problems[0])

    def test_a_mark_given_twice_is_a_problem(self):
        body = GOOD_PLAN.replace("· heading: none · 4 lines", "· heading: none · heading: none · 4 lines")
        self.assertNotEqual(body, GOOD_PLAN)
        _, problems = plan(body)
        self.assertTrue(problems[0].startswith("S1 "), problems)  # then S1.e1 under an item not read

    def test_level_text_keeps_the_mark(self):
        rows, _ = plan(GOOD_PLAN)
        self.assertIn("S1 · **Lead** · why a house needs a well pump · heading: none · 4 lines",
                      docs.level_text(rows[1]))
        self.assertIn("· what the settings guard · heading: none · 2 lines", docs.level_text(rows[2]))

    def test_an_intro_does_not_count_as_a_parallel_case(self):
        body = GOOD_PLAN.replace("· the settings worth changing · 10 lines",
                                 "· the settings worth changing · subsections: parallel · 10 lines")
        _, problems = plan(body)
        self.assertEqual(problems, [])               # two cases besides the intro
        body = "\n".join(ln for ln in body.splitlines() if "S3.3" not in ln)
        _, problems = plan(body)
        self.assertEqual(len(problems), 1, problems)  # one case and the intro: not a parallel set
        self.assertIn("S3", problems[0])

    def test_headless_section_with_subsections_is_a_problem(self):
        _, problems = plan("""
            # Plan

            - S1 · **Lead** · why a house needs a well pump · heading: none · 6 lines
              - S1.1 · **Intro** · what the pump does · heading: none · 3 lines
                - S1.1.e1 · paragraph · a family wants water at once · 3 lines
              - S1.2 · **Why now** · why the owner decides now · 3 lines
                - S1.2.e1 · paragraph · the old pump failed · 3 lines
            - S2 · **When the pump runs** · when the pump starts and stops · 4 lines
              - S2.e1 · paragraph · the switch starts and stops the pump · 4 lines
            """)
        self.assertEqual(len(problems), 1, problems)
        self.assertRegex(problems[0], r"\bS1\b(?!\.)")


class PlanGate(unittest.TestCase):
    def setUp(self):
        self.docs: list[TempDoc] = []

    def tearDown(self):
        for d in self.docs:
            d.close()

    def doc(self, body: str):
        d = TempDoc(PLAN=body)
        self.docs.append(d)
        return d.doc()

    def gate(self, body: str, level: int):
        fails = _pf().gate_paragraph_first_plan(self.doc(body), level)
        for f in fails:
            self.assertEqual(f.gate, GATE, f.line())
        return fails

    def via_run_plan(self, body: str, upto: int):
        return [f for f in run_scripts.run_plan(self.doc(body), upto) if f.gate == GATE]

    def test_good_plan_passes_every_level(self):
        for level in (1, 2, 3):
            with self.subTest(level=level):
                self.assertEqual(self.gate(GOOD_PLAN, level), [])
        self.assertEqual(self.via_run_plan(GOOD_PLAN, 3), [])

    def test_sections_only_with_a_lead_pass_level_1(self):
        self.assertEqual(self.gate("""
            # Plan

            - S1 · **Lead** · why a house needs a well pump · heading: none · 4 lines
            - S2 · **When the pump runs** · when the pump starts and stops · 8 lines
            """, 1), [])

    def test_level_1_first_section_without_lead_fails(self):
        body = GOOD_PLAN.replace(" · heading: none · 4 lines", " · 4 lines", 1)
        self.assertNotEqual(body, GOOD_PLAN)
        fails = self.gate(body, 1)
        self.assertEqual([f.where for f in fails], ["PLAN.md S1"], [f.line() for f in fails])
        self.assertIn("lead", fails[0].why.lower())
        self.assertIn(fails[0], [f for f in self.via_run_plan(body, 1)])

    def test_level_2_section_without_intro_subsection_fails(self):
        body = GOOD_PLAN.replace("· what the settings guard · heading: none · 2 lines",
                                 "· what the settings guard · 2 lines")
        self.assertNotEqual(body, GOOD_PLAN)
        fails = self.gate(body, 2)
        self.assertEqual(len(fails), 1, [f.line() for f in fails])
        self.assertTrue(re.search(r"\bS3\b(?!\.)", f"{fails[0].where} {said(fails[0])}"), fails[0].line())
        self.assertTrue(self.via_run_plan(body, 2), "run_plan runs the gate at level 2")

    def test_level_3_leaf_opening_with_non_paragraph_fails(self):
        # S2 is a section with no subsections (a leaf): its first element is a figure
        body = GOOD_PLAN.replace(
            "  - S2.e1 · paragraph · the switch starts and stops the pump · facts: F1 · 4 lines\n"
            "      - S2.e2 · figure · the path of the water · 4 lines",
            "  - S2.e1 · figure · the path of the water · 4 lines\n"
            "      - S2.e2 · paragraph · the switch starts and stops the pump · facts: F1 · 4 lines")
        self.assertNotEqual(body, GOOD_PLAN)
        fails = self.gate(body, 3)
        self.assertEqual(len(fails), 1, [f.line() for f in fails])
        text = f"{fails[0].where} {said(fails[0])}"
        self.assertTrue(re.search(r"\bS2\b", text), text)
        self.assertIn("S2.e1", text)
        self.assertIn("figure", text)
        self.assertTrue(self.via_run_plan(body, 3), "run_plan runs the gate at level 3")

    def test_level_3_headless_subsection_opening_with_table_fails(self):
        body = GOOD_PLAN.replace("- S3.1.e1 · paragraph · the settings keep the pump from harm",
                                 "- S3.1.e1 · table · the settings keep the pump from harm")
        self.assertNotEqual(body, GOOD_PLAN)
        fails = self.gate(body, 3)
        self.assertEqual(len(fails), 1, [f.line() for f in fails])
        text = f"{fails[0].where} {said(fails[0])}"
        self.assertIn("S3.1.e1", text)
        self.assertIn("table", text)

    def test_level_3_list_second_in_a_leaf_passes(self):
        # S3.3 opens with a paragraph, then a list: no failure
        self.assertEqual(self.gate(GOOD_PLAN, 3), [])


class HeadlessItemsSkipHeadingGates(unittest.TestCase):
    """A `heading: none` item has no heading in the text: no heading gate or heading judge looks at its title."""

    BODY = """
        # Plan

        - S1 · **Lead: the opening words of this whole pump guide** · why a house needs a pump · heading: none · 4 lines
          - S1.e1 · paragraph · a family wants water at once · facts: F1 · 4 lines
        - S2 · **Settings: the limits** · the settings worth changing · 6 lines
          - S2.1 · **Intro: what they guard** · what the settings guard · heading: none · 2 lines
            - S2.1.e1 · paragraph · the settings keep the pump from harm · facts: F3 · 2 lines
          - S2.2 · **Low water cutoff** · when to turn it off · 4 lines
            - S2.2.e1 · paragraph · the cutoff stops the pump on a low well · facts: F3 · 4 lines
        """

    def setUp(self):
        self.d = TempDoc(PLAN=self.BODY)

    def tearDown(self):
        self.d.close()

    def test_plan_reads_the_headless_items(self):
        d = self.d.doc()
        self.assertEqual(d.plan_problems, [])
        self.assertEqual([r.id for r in d.plans[1]], ["S1", "S2"])
        self.assertEqual([r.id for r in d.plans[2]], ["S2.1", "S2.2"])

    def test_plan_heading_scripts_skip_headless_items(self):
        self.assertEqual(self.d.doc().plan_problems, [])
        fails = run_scripts.run_plan(self.d.doc(), 2)
        heading = [f for f in fails if f.gate in ("heading-no-colon-dash", "heading-max-words")]
        wheres = {f.where for f in heading}
        self.assertIn("PLAN.md S2", wheres, "control: a section with a heading is still gated")
        self.assertNotIn("PLAN.md S1", wheres, [f.line() for f in heading])
        self.assertNotIn("PLAN.md S2.1", wheres, [f.line() for f in heading])

    def test_heading_judges_skip_headless_items(self):
        d = self.d.doc()
        self.assertEqual(d.plan_problems, [])
        for level, headless, headed in ((1, "S1", "S2"), (2, "S2.1", "S2.2")):
            with self.subTest(level=level):
                reqs = jg.plan_requests(d, level)
                names = [r.unit for r in reqs if r.gate == "heading-names-topic"]
                self.assertIn(f"PLAN.md {headed}", names)
                self.assertNotIn(f"PLAN.md {headless}", names)
                listicle = [r for r in reqs if r.gate == "heading-no-listicle"]
                self.assertEqual(len(listicle), 1)
                self.assertNotRegex(listicle[0].input, rf"(?m)^- {re.escape(headless)}:")
                self.assertRegex(listicle[0].input, rf"(?m)^- {re.escape(headed)}:")


if __name__ == "__main__":
    unittest.main()
