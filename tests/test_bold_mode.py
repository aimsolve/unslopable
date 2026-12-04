"""Tests of the GATES.md line `bold:` and the gate `bold-emphasis` (a script gate, no judge).

`bold: skim` — the text explains and is read by skimming: key words in bold are welcome, the gate is silent.
`bold: none` — the text tells and is read through: no emphasis bold (`**x**` or `__x__`) in a paragraph, a list item,
a table cell, a callout, a yes/no block, a pull quote, the body of a tile, the body of a step, a FAQ answer, or the
rest of a definition or stat sentence. Each such block fails; the failure says `TEXT.md line N` (the block's line) and
quotes the bolded phrase. Bold the form requires stays allowed: a tile's title, a step's title, a FAQ question, the
term that opens a definition, the number that opens a stat. Italics are always fine.
No `bold:` line behaves as `skim`. Any other value is a `config` failure that names `bold`.

`term-marked` under `bold: none`: an explain term marked only in bold at its first use fails; italics pass. Under
`skim` (or no line) bold or italics both pass, as before.

  python3 -m unittest tests.test_bold_mode -v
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
import run_scripts  # noqa: E402
import term_marked  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "doc"
GATE = "bold-emphasis"


def _be():
    """The gate module; imported per test so a missing module fails each test, not the whole file."""
    import bold_emphasis
    return bold_emphasis


def polish_brief() -> str:
    """The fixture brief in Polish: the spaCy compound gate then does not run, so run_text needs no uv."""
    return (FIXTURE / "BRIEF.md").read_text(encoding="utf-8").replace("English.", "Polish.")


def gates_md(bold: str | None) -> str:
    """The fixture GATES.md, with a `bold:` line when `bold` is given."""
    body = (FIXTURE / "GATES.md").read_text(encoding="utf-8").rstrip("\n") + "\n"
    return body + (f"bold: {bold}\n" if bold is not None else "")


def text_doc(text: str, folder: Path, bold: str | None, kinds: dict[str, str] | None = None) -> docs.Doc:
    """A Doc holding only TEXT.md (no plan) and GATES.md with the given `bold:` line; `kinds` ({element id: kind})
    makes a list under a `tiles` element a tiles block, as the plan would."""
    text = textwrap.dedent(text).lstrip("\n")
    g = gates_md(bold)
    (folder / "TEXT.md").write_text(text, encoding="utf-8")
    (folder / "BRIEF.md").write_text(polish_brief(), encoding="utf-8")
    (folder / "GATES.md").write_text(g, encoding="utf-8")
    return docs.Doc(folder, polish_brief(), docs.read_config(g), {}, {1: [], 2: [], 3: []}, [],
                    docs.read_text(text, kinds or {}))


_LINE = re.compile(r"TEXT\.md line (\d+)\b")


def line_of(f) -> int:
    m = _LINE.search(f.where)
    assert m, f"a bold-emphasis failure says where as `TEXT.md line N …`, got {f.where!r}"
    return int(m.group(1))


def said(f) -> str:
    return f"{f.quote} {f.why}"


def block_line(doc: docs.Doc, element: str) -> int:
    """The line the parser gives the block of `element` (the line a failure on it points at)."""
    for b in doc.text.blocks:
        if b.element == element:
            return b.line_no
    raise AssertionError(f"no block for {element}")


class FixtureDoc:
    """A copy of the fixture document (Polish brief) with GATES.md given a `bold:` line and TEXT.md edited by
    `replace` ({old: new}, each old string must be in the fixture text)."""

    def __init__(self, bold: str | None, replace: dict[str, str] | None = None):
        self.tmp = tempfile.mkdtemp()
        self.path = Path(self.tmp) / "doc"
        shutil.copytree(FIXTURE, self.path, ignore=shutil.ignore_patterns(".*"))
        (self.path / "BRIEF.md").write_text(polish_brief(), encoding="utf-8")
        (self.path / "GATES.md").write_text(gates_md(bold), encoding="utf-8")
        text = (self.path / "TEXT.md").read_text(encoding="utf-8")
        for old, new in (replace or {}).items():
            assert old in text, old
            text = text.replace(old, new)
        (self.path / "TEXT.md").write_text(text, encoding="utf-8")

    def doc(self):
        return docs.load(self.path)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ================================================================ the gate on its own

class BoldEmphasisGate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self, text: str, bold: str | None = "none", kinds: dict[str, str] | None = None):
        doc = text_doc(text, self.tmp, bold, kinds)
        fails = _be().gate_bold_emphasis(doc)
        for f in fails:
            self.assertEqual(f.gate, GATE, f.line())
        return doc, fails

    def assertOneAt(self, fails, line: int, phrase: str):
        self.assertEqual([line_of(f) for f in fails], [line], [f.line() for f in fails])
        self.assertIn(phrase, said(fails[0]), fails[0].line())

    # --- under `bold: none`, emphasis bold fails where it stands

    def test_none_bold_in_paragraph_fails_with_line_and_phrase(self):
        _, fails = self.check("""
            <!-- S1.e1 -->
            A family opens a tap.

            <!-- S1.e2 -->
            The pump has a **pressure switch** that starts it.
            """)
        self.assertOneAt(fails, 5, "pressure switch")

    def test_none_underscore_bold_fails_too(self):
        _, fails = self.check("""
            <!-- S1.e1 -->
            The pump has a __pressure switch__ that starts it.
            """)
        self.assertOneAt(fails, 2, "pressure switch")

    def test_none_bold_in_list_item_fails(self):
        _, fails = self.check("""
            <!-- S1.e1 -->
            The pump feeds three places.

            <!-- S1.e2 -->
            - The kitchen tap.
            - The **garden hose** outside.
            - The shower upstairs.
            """)
        self.assertOneAt(fails, 5, "garden hose")

    def test_none_bold_in_table_cell_fails(self):
        doc, fails = self.check("""
            <!-- S1.e1 -->
            | Part | What it does |
            | --- | --- |
            | Switch | It **starts the pump** at low pressure. |
            | Valve | It keeps the pipe full. |
            """)
        self.assertOneAt(fails, block_line(doc, "S1.e1"), "starts the pump")

    def test_none_bold_in_callout_fails(self):
        doc, fails = self.check("""
            <!-- S1.e1 -->
            ::: callout
            Turn the power **off at the wall** before you open the cap.
            :::
            """)
        self.assertOneAt(fails, block_line(doc, "S1.e1"), "off at the wall")

    def test_none_bold_in_yes_no_and_pull_quote_fails(self):
        cases = {
            "yes-no": """
                <!-- S1.e1 -->
                ::: yes-no
                - ✓ The pump fills the **pressure tank**.
                - ✗ The pump does not heat the water.
                :::
                """,
            "pull-quote": """
                <!-- S1.e1 -->
                ::: pull-quote
                The pump ran **for ten years** without a stop.
                — A well owner
                :::
                """,
        }
        phrases = {"yes-no": "pressure tank", "pull-quote": "for ten years"}
        for kind, text in cases.items():
            with self.subTest(kind):
                doc, fails = self.check(text)
                self.assertOneAt(fails, block_line(doc, "S1.e1"), phrases[kind])

    def test_none_italics_pass(self):
        _, fails = self.check("""
            <!-- S1.e1 -->
            The pump has a *pressure switch* that starts it, and the _check valve_ keeps it primed.
            """)
        self.assertEqual([f.line() for f in fails], [])

    # --- bold the form requires is allowed under `none`; bold in the body of the same forms is not

    TILES = {"S1.e1": "tiles"}

    def test_none_structural_bold_passes(self):
        cases = {
            "tiles": ("""
                <!-- S1.e1 -->
                - ![a hose over a bed](figures/S1.e1.t1.svg) **Hose:** water the beds by hand in the evening.
                - ![a drip line along a bed](figures/S1.e1.t2.svg) **Drip line:** water the roots slowly all night.
                """, self.TILES),
            "steps": ("""
                <!-- S1.e1 -->
                ::: steps vertical
                1. **Open the cap:** turn the brass cap on top of the pump to the left.
                2. **Fill the body:** pour water in until it reaches the rim.
                :::
                """, None),
            "faq": ("""
                <!-- S1.e1 -->
                ::: faq
                **Can the pump run dry?**
                No. A float switch stops it when the water in the well runs low.

                **Can it lift water from a pond?**
                Only clean water. Sand in the water wears the seal in a few weeks.
                :::
                """, None),
            "definition": ("""
                <!-- S1.e1 -->
                ::: definition
                **Check valve** — a valve that lets water flow one way only. It keeps the pipe full.
                :::
                """, None),
            "stat": ("""
                <!-- S1.e1 -->
                ::: stat
                **40%** of the apples on one tree fall before they ripen.
                :::
                """, None),
        }
        for kind, (text, kinds) in cases.items():
            with self.subTest(kind):
                doc, fails = self.check(text, kinds=kinds)
                if kind == "tiles":
                    self.assertEqual(doc.text.blocks[0].kind, "tiles", "the fixture must parse as tiles")
                self.assertEqual([f.line() for f in fails], [])

    def test_none_bold_in_body_of_form_fails(self):
        cases = {
            "tile body": ("""
                <!-- S1.e1 -->
                - ![a hose over a bed](figures/S1.e1.t1.svg) **Hose:** water the beds **by hand** in the evening.
                - ![a drip line along a bed](figures/S1.e1.t2.svg) **Drip line:** water the roots slowly all night.
                """, self.TILES, "by hand"),
            "step body": ("""
                <!-- S1.e1 -->
                ::: steps vertical
                1. **Open the cap:** turn the brass cap on top of the pump to the left.
                2. **Fill the body:** pour water in until it reaches **the rim**.
                :::
                """, None, "the rim"),
            "faq answer": ("""
                <!-- S1.e1 -->
                ::: faq
                **Can the pump run dry?**
                No. A **float switch** stops it when the water in the well runs low.
                :::
                """, None, "float switch"),
            "definition rest": ("""
                <!-- S1.e1 -->
                ::: definition
                **Check valve** — a valve that lets water flow **one way only**. It keeps the pipe full.
                :::
                """, None, "one way only"),
            "stat rest": ("""
                <!-- S1.e1 -->
                ::: stat
                **40%** of the apples on one tree fall **before they ripen**.
                :::
                """, None, "before they ripen"),
        }
        for kind, (text, kinds, phrase) in cases.items():
            with self.subTest(kind):
                doc, fails = self.check(text, kinds=kinds)
                self.assertOneAt(fails, block_line(doc, "S1.e1"), phrase)

    # --- several blocks with bold: each is reported

    def test_none_each_bold_block_reported(self):
        doc, fails = self.check("""
            <!-- S1.e1 -->
            The pump has a **pressure switch** that starts it.

            <!-- S1.e2 -->
            The tank holds the water under pressure.

            <!-- S1.e3 -->
            - The kitchen tap.
            - The **garden hose** outside.

            <!-- S1.e4 -->
            ::: callout
            Turn the power **off at the wall** first.
            :::
            """)
        want = sorted([block_line(doc, "S1.e1"), block_line(doc, "S1.e3"), block_line(doc, "S1.e4")])
        self.assertEqual(sorted(set(line_of(f) for f in fails)), want, [f.line() for f in fails])
        all_said = " ".join(said(f) for f in fails)
        for phrase in ("pressure switch", "garden hose", "off at the wall"):
            self.assertIn(phrase, all_said)

    # --- `skim` and no line: the gate is silent

    BOLD_PARAGRAPH = """
        <!-- S1.e1 -->
        The pump has a **pressure switch** that starts it.

        <!-- S1.e2 -->
        - The kitchen tap.
        - The **garden hose** outside.
        """

    def test_skim_bold_passes(self):
        _, fails = self.check(self.BOLD_PARAGRAPH, bold="skim")
        self.assertEqual([f.line() for f in fails], [])

    def test_no_bold_line_behaves_as_skim(self):
        _, fails = self.check(self.BOLD_PARAGRAPH, bold=None)
        self.assertEqual([f.line() for f in fails], [])


# ================================================================ GATES.md value and run_text wiring

class BoldConfigAndWiring(unittest.TestCase):
    def run_text(self, bold, replace=None):
        f = FixtureDoc(bold, replace)
        try:
            doc = f.doc()
            fails, _ = run_scripts.run_text(doc, [])
            return doc, fails
        finally:
            f.close()

    BOLD_S1E3 = {"keeps it primed.": "keeps it **primed**."}

    def test_bad_value_is_config_failure_naming_bold(self):
        _, fails = self.run_text("sometimes")
        config = [f for f in fails if f.gate == "config" and "bold" in f"{f.where} {f.quote} {f.why}"]
        self.assertTrue(config, [f.line() for f in fails])

    def test_good_values_are_no_config_failure(self):
        for value in ("skim", "none"):
            with self.subTest(value):
                _, fails = self.run_text(value)
                self.assertEqual([f.line() for f in fails if f.gate == "config"], [])
        # guard: the bad value must be told apart from the good ones (see test_bad_value_is_config_failure_naming_bold)

    def test_run_text_reports_bold_emphasis_under_none(self):
        doc, fails = self.run_text("none", self.BOLD_S1E3)
        be = [f for f in fails if f.gate == GATE]
        self.assertEqual([line_of(f) for f in be], [block_line(doc, "S1.e3")], [f.line() for f in fails])
        self.assertIn("primed", said(be[0]))

    def test_run_text_silent_under_skim_and_no_line(self):
        for bold in ("skim", None):
            with self.subTest(bold=bold):
                _, fails = self.run_text(bold, self.BOLD_S1E3)
                self.assertEqual([f.line() for f in fails if f.gate == GATE], [])


# ================================================================ term-marked under `bold:`

class TermMarkedBoldMode(unittest.TestCase):
    """The fixture text marks the explain term «pressure switch» in italics at its first use (S1.e1)."""

    ITALIC = "*pressure switch*"
    BOLD = "**pressure switch**"

    def term_fails(self, bold, mark):
        f = FixtureDoc(bold, {self.ITALIC: mark})
        try:
            return [x for x in term_marked.gate_term_marked(f.doc()) if x.gate == "term-marked"]
        finally:
            f.close()

    def test_none_bold_only_fails(self):
        fails = self.term_fails("none", self.BOLD)
        self.assertEqual(len(fails), 1, [f.line() for f in fails])
        self.assertIn("pressure switch", said(fails[0]))

    def test_none_italics_pass(self):
        self.assertEqual([f.line() for f in self.term_fails("none", self.ITALIC)], [])

    def test_skim_and_no_line_bold_pass(self):
        for bold in ("skim", None):
            with self.subTest(bold=bold):
                self.assertEqual([f.line() for f in self.term_fails(bold, self.BOLD)], [])


# ================================================================ forms with italics inside, an explain term in the
# bold a form requires, code spans, word-inner marks, headings, the value's spelling, a bad value at the plan stage

def terms_doc(text: str, folder: Path, bold: str | None, terms: dict[str, str],
              kinds: dict[str, str] | None = None) -> docs.Doc:
    d = text_doc(text, folder, bold, kinds)
    d.terms = terms
    return d


class ReviewFindings(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_explain_term_opening_a_definition_passes_under_none(self):
        d = terms_doc("""
            <!-- S1.e1 -->
            Some pumps lose their water when they stop.

            <!-- S1.e2 -->
            ::: definition
            **Check valve** — a valve that lets water flow one way only.
            :::
            """, self.tmp, "none", {"check valve": "explain"})
        self.assertEqual(d.text.problems, [])
        self.assertEqual([f.line() for f in term_marked.gate_term_marked(d)], [])
        self.assertEqual([f.line() for f in _be().gate_bold_emphasis(d)], [])

    def test_italics_inside_required_bold_passes_under_none(self):
        cases = {
            "faq": ("""
                <!-- S1.e1 -->
                ::: faq
                **What does a *check valve* do?**
                It keeps the water in the pipe.
                :::
                """, None),
            "steps": ("""
                <!-- S1.e1 -->
                ::: steps vertical
                1. **Fit the *check valve*:** screw it on the pipe.
                2. **Open the tap:** let the water run.
                :::
                """, None),
            "tiles": ("""
                <!-- S1.e1 -->
                - **The *drip line*:** waters each plant at its root.
                - **The _hose_:** reaches every bed.
                """, {"S1.e1": "tiles"}),
        }
        for name, (text, kinds) in cases.items():
            with self.subTest(form=name):
                d = text_doc(text, self.tmp, "none", kinds)
                self.assertEqual([f.line() for f in _be().gate_bold_emphasis(d)], [])

    def test_explain_term_in_a_tile_title_or_faq_question_passes_term_marked_under_none(self):
        for name, text, kinds in (
                ("tiles", "<!-- S1.e1 -->\n- **Drip line:** waters each plant at its root.\n- **Hose:** reaches "
                          "every bed.\n", {"S1.e1": "tiles"}),
                ("faq", "<!-- S1.e1 -->\n::: faq\n**Is a drip line worth it?**\nYes, in a dry summer.\n:::\n", None)):
            with self.subTest(form=name):
                d = terms_doc(text, self.tmp, "none", {"drip line": "explain"}, kinds)
                self.assertEqual([f.line() for f in term_marked.gate_term_marked(d)], [])
                self.assertEqual([f.line() for f in _be().gate_bold_emphasis(d)], [])

    def test_bold_italics_term_is_italics_for_term_marked_and_bold_for_the_gate(self):
        d = terms_doc("<!-- S1.e1 -->\nA ***check valve*** holds the water.\n", self.tmp, "none",
                      {"check valve": "explain"})
        self.assertEqual([f.line() for f in term_marked.gate_term_marked(d)], [])
        self.assertEqual([f.gate for f in _be().gate_bold_emphasis(d)], [GATE])

    def test_marks_inside_words_are_not_bold(self):
        d = text_doc("<!-- S1.e1 -->\nIt is 2**10 or 3**2 bytes, in my__long__name.\n", self.tmp, "none")
        self.assertEqual([f.line() for f in _be().gate_bold_emphasis(d)], [])

    def test_a_bold_line_inside_a_faq_answer_fails(self):
        d = text_doc("""
            <!-- S1.e1 -->
            ::: faq
            **Can it run dry?**
            No.
            **Really?**
            :::
            """, self.tmp, "none")
        fails = _be().gate_bold_emphasis(d)
        self.assertEqual(len(fails), 1, [f.line() for f in fails])
        self.assertIn("Really?", said(fails[0]))
        self.assertNotIn("Can it run dry", said(fails[0]))

    def test_bold_in_a_heading_fails_under_none(self):
        d = text_doc("A lead opens the text.\n\n## The **pump** at night\n\n<!-- S1.e1 -->\nIt runs.\n",
                     self.tmp, "none")
        fails = _be().gate_bold_emphasis(d)
        self.assertEqual([line_of(f) for f in fails], [3], [f.line() for f in fails])
        self.assertIn("pump", said(fails[0]))
        d = text_doc("A lead opens the text.\n\n## The **pump** at night\n", self.tmp, "skim")
        self.assertEqual(_be().gate_bold_emphasis(d), [])

    def test_a_block_with_no_marker_is_named_so(self):
        d = text_doc("A **bold** lead.\n", self.tmp, "none")
        self.assertIn("no marker", _be().gate_bold_emphasis(d)[0].where)

    def test_bold_inside_code_is_not_bold(self):
        d = text_doc("""
            <!-- S1.e1 -->
            Call `f(**kwargs)` and `g(**x)` to start it.
            """, self.tmp, "none")
        self.assertEqual([f.line() for f in _be().gate_bold_emphasis(d)], [])

    def test_value_spelling(self):
        for value in ("`none`", "None", " none "):
            with self.subTest(value=value):
                d = text_doc("<!-- S1.e1 -->\nA **bold** word.\n", self.tmp, value)
                self.assertEqual([f.gate for f in _be().gate_bold_emphasis(d)], [GATE])

    def test_bad_value_leaves_term_marked_on_its_default(self):
        f = FixtureDoc("sometimes", {"*pressure switch*": "**pressure switch**"})
        try:
            self.assertEqual([x.line() for x in term_marked.gate_term_marked(f.doc())], [])
        finally:
            f.close()

    def test_run_plan_reports_a_bad_value(self):
        f = FixtureDoc("sometimes")
        try:
            fails = run_scripts.run_plan(f.doc(), 3)
            self.assertIn("config", [x.gate for x in fails])
            self.assertTrue(any("bold" in x.why for x in fails if x.gate == "config"))
        finally:
            f.close()
        f = FixtureDoc("none")
        try:
            self.assertEqual([x.line() for x in run_scripts.run_plan(f.doc(), 3)], [])
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
