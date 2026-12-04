"""Tests of sizes in words: the GATES.md key `size_unit` (`lines` or `words`; absent = `lines`, today's behaviour).

With `size_unit: words` a plan item's size is `N words` (`1 word` too), and the gates that measure sizes measure
words instead of lines:

1. the plan parses `N words`; a size in the other unit than `size_unit` is a plan-length failure (both ways);
2. text-length: an element's size in TEXT.md is its word count (paragraph, callout, every list item, every FAQ
   question and answer, every table cell, every tile's body; figures not measured); a miss is
   |got − want| > max(length_tolerance_min_words (5 when absent), want × length_tolerance_pct / 100);
3. plan-length: sections add up to `total_words`, subsections and elements to their parent, same tolerance;
4. plain-text-wall: consecutive paragraph elements add up to at most `plain_text_max_words` (100 when absent);
5. paragraph-min-sentences (plan): a paragraph element has at least
   ceil(paragraph_min_sentences × sentence_max_words / 3) words;
6. tile-length: a tile's planned size and its body in TEXT.md are at most `tile_max_words` (12 when absent) words;
7. without `size_unit` (or with `size_unit: lines`) nothing changes.

Each document is a small one about a well pump, written into a copy of the fixture folder by test_gates.Folder.

  python3 -m pytest tests/test_size_words.py
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_gates import FIXTURE, Folder  # noqa: E402  (test_gates puts gates/lib and gates/scripts on sys.path)
import paragraph_min_sentences as pms  # noqa: E402
import plan_length  # noqa: E402
import plan_wall  # noqa: E402
import text_length  # noqa: E402
import tiles  # noqa: E402


# ---------------------------------------------------------------- building documents

def gates_md(total: int | None = None, unit: str | None = "words", extra: str = "") -> str:
    """GATES.md: the fixture's numbers (pct 20, sentence_max_words 20, words_per_line 10), `size_unit`, a total."""
    body = (FIXTURE / "GATES.md").read_text(encoding="utf-8")
    if unit is not None:
        body += f"size_unit: {unit}\n"
    if total is not None:
        body += f"total_words: {total}\n"
    return body + extra


WORDS = "the pump moves clean water from the well to the house and stops when the tank is full".split()


def text_of(n: int) -> str:
    """Prose of exactly n words (docs.words counts them so), one sentence."""
    ws = [WORDS[i % len(WORDS)] for i in range(n)]
    ws[0] = ws[0].capitalize()
    return " ".join(ws) + "."


def size(n) -> str:
    """A plan size: an int is `n words` (`1 word`), a string is taken as written (e.g. `4 lines`)."""
    if isinstance(n, str):
        return n
    return f"{n} word" if n == 1 else f"{n} words"


def plan_of(*elements: tuple[str, object], section: object = None) -> str:
    """One section S1 with elements (kind, size) S1.e1, S1.e2, …; the section's size is their sum unless given."""
    total = sum(n for _, n in elements if isinstance(n, int))
    out = ["# Plan", "", f"- S1 · **Pumps** · what a pump does · {size(section if section is not None else total)}"]
    for i, (kind, n) in enumerate(elements, 1):
        out.append(f"  - S1.e{i} · {kind} · what it says · {size(n)}")
    return "\n".join(out) + "\n"


def marked(*blocks: str) -> str:
    """TEXT.md under one heading, the k-th block marked as S1.e<k>."""
    out = ["# A well pump", "", "## Pumps", ""]
    for i, b in enumerate(blocks, 1):
        out += [f"<!-- S1.e{i} -->", b, ""]
    return "\n".join(out)


def folder(plan: str, text: str | None = None, gates: str | None = None) -> Folder:
    return Folder(PLAN=plan, **{"TEXT.md": text, "GATES.md": gates if gates is not None else gates_md()})


def said(x) -> str:
    """Everything a failure says."""
    return f"{x.where} {x.quote} {x.why}"


class WordsCase(unittest.TestCase):
    """Loads a document and first checks that its plan in words parsed: no format problem, every item read."""

    def load(self, f: Folder, ids: tuple[str, ...] = ("S1", "S1.e1")):
        doc = f.doc()
        self.assertEqual(doc.plan_problems, [], "a plan with sizes in words must parse with no format problem")
        for rid in ids:
            self.assertIsNotNone(doc.plan_row(rid), f"{rid} (a size in words) was not read as a plan item")
        return doc

    def length_fails(self, plan: str, text: str, element: str = "S1.e1", gates: str | None = None,
                     ids: tuple[str, ...] = ("S1", "S1.e1")):
        f = folder(plan, text, gates)
        try:
            doc = self.load(f, ids)
            return [x for x in text_length.gate_text_length(doc) if element in x.where]
        finally:
            f.close()


# ---------------------------------------------------------------- 1. the plan in words

class PlanInWords(WordsCase):
    def test_sizes_in_words_parse_with_no_format_problem(self):
        plan = ("# Plan\n\n"
                "- S0 · **Lead** · a pump that stops on its own · heading: none · 30 words\n"
                "  - S0.e1 · paragraph · the pump starts and stops by itself · 30 words\n"
                "- S1 · **When the pump runs** · when the pump starts · 41 words\n"
                "  - S1.0 · **Intro** · what starts the pump · heading: none · 1 word\n"
                "    - S1.0.e1 · paragraph · the switch · 1 word\n"
                "  - S1.1 · **Tools** · the ways to start it · 40 words\n"
                "    - S1.1.e1 · paragraph · two ways · facts: F1 · 28 words\n"
                "    - S1.1.e2 · tiles · the ways to start the pump · 12 words\n"
                "      - S1.1.e2.t1 · **Switch** · starts it on pressure · graphic: a round gauge · 6 words\n"
                "      - S1.1.e2.t2 · **Timer** · starts it by the clock · graphic: a clock face · 6 words\n")
        f = folder(plan, gates=gates_md(71))
        try:
            doc = self.load(f, ("S0", "S0.e1", "S1", "S1.0", "S1.0.e1", "S1.1", "S1.1.e1", "S1.1.e2"))
            self.assertEqual([t.id for t in doc.plan_row("S1.1.e2").tiles], ["S1.1.e2.t1", "S1.1.e2.t2"])
        finally:
            f.close()

    def test_in_words_mode_a_size_in_lines_fails_plan_length(self):
        # S1 is 20 words and S1.e1 is 20 words: the sums hold; only S1.e2's unit is wrong
        f = folder(plan_of(("paragraph", 20), ("paragraph", "4 lines"), section=20), gates=gates_md(20))
        try:
            doc = f.doc()
            self.assertIsNotNone(doc.plan_row("S1.e1"), "S1.e1 (20 words) was not read in a plan in words")
            fs = [x for lv in (1, 2, 3) for x in plan_length.gate_plan_length(doc, lv)]
            self.assertTrue(any("S1.e2" in said(x) for x in fs),
                            f"no plan-length failure names S1.e2, whose size is in lines: {fs}")
        finally:
            f.close()

    def test_in_words_mode_a_section_in_lines_fails_plan_length(self):
        # S1 and S1.e1 are 20 words (total 40); S2 is `2 lines` over an element of 20 words
        plan = ("# Plan\n\n- S1 · **Pumps** · a · 20 words\n  - S1.e1 · paragraph · a · 20 words\n"
                "- S2 · **Wells** · b · 2 lines\n  - S2.e1 · paragraph · b · 20 words\n")
        f = folder(plan, gates=gates_md(40))
        try:
            doc = f.doc()
            for rid in ("S1", "S1.e1", "S2.e1"):
                self.assertIsNotNone(doc.plan_row(rid), f"{rid} (a size in words) was not read")
            fs = [x for lv in (1, 2, 3) for x in plan_length.gate_plan_length(doc, lv)]
            self.assertTrue(any("S2" in said(x) and "2 lines" in said(x) for x in fs),
                            f"no plan-length failure names S2 and its size in lines: {fs}")
        finally:
            f.close()

    def test_in_lines_mode_a_size_in_words_fails_plan_length(self):
        # S1 is 4 lines and S1.e1 is 4 lines: the sums hold; only S1.e2's unit is wrong
        plan = plan_of(("paragraph", "4 lines"), ("paragraph", 40), section="4 lines")
        f = folder(plan, gates=gates_md(unit=None).replace("total_lines: 20", "total_lines: 4"))
        try:
            doc = f.doc()
            fs = [x for lv in (1, 2, 3) for x in plan_length.gate_plan_length(doc, lv)]
            self.assertTrue(any("S1.e2" in said(x) for x in fs),
                            f"no plan-length failure names S1.e2, whose size is in words in a plan in lines: {fs}")
        finally:
            f.close()


# ---------------------------------------------------------------- 2. text-length in words

class TextLengthInWords(WordsCase):
    def test_paragraph_40_words_pct_20_passes_32_to_48(self):
        for n in (32, 40, 48):
            self.assertEqual(self.length_fails(plan_of(("paragraph", 40)), marked(text_of(n))), [], f"{n} words")

    def test_paragraph_40_words_pct_20_fails_at_49_and_31(self):
        for n in (49, 31):
            fs = self.length_fails(plan_of(("paragraph", 40)), marked(text_of(n)))
            self.assertEqual(len(fs), 1, f"{n} words: {fs}")

    def test_the_floor_of_5_words_holds_for_a_small_element(self):
        # 10 × 20% = 2 < 5, so the tolerance is 5: 5..15 pass, 4 and 16 fail
        for n in (5, 10, 15):
            self.assertEqual(self.length_fails(plan_of(("paragraph", 10)), marked(text_of(n))), [], f"{n} words")
        for n in (4, 16):
            self.assertEqual(len(self.length_fails(plan_of(("paragraph", 10)), marked(text_of(n)))), 1, f"{n} words")

    def test_the_floor_comes_from_length_tolerance_min_words(self):
        g = gates_md(extra="length_tolerance_min_words: 2\n")
        self.assertEqual(self.length_fails(plan_of(("paragraph", 10)), marked(text_of(12)), gates=g), [])
        self.assertEqual(len(self.length_fails(plan_of(("paragraph", 10)), marked(text_of(13)), gates=g)), 1)

    def test_the_failure_says_words_not_lines(self):
        fs = self.length_fails(plan_of(("paragraph", 40)), marked(text_of(49)))
        self.assertEqual(len(fs), 1, fs)
        self.assertIn("words", f"{fs[0].quote} {fs[0].why}")
        self.assertNotIn("lines", f"{fs[0].quote} {fs[0].why}")
        self.assertIn("49", f"{fs[0].quote} {fs[0].why}")

    def test_a_callout_counts_its_words(self):
        plan = plan_of(("paragraph", 10), ("callout", 40))
        para = text_of(10)
        ok = marked(para, f"::: callout\n{text_of(48)}\n:::")
        bad = marked(para, f"::: callout\n{text_of(49)}\n:::")
        self.assertEqual(self.length_fails(plan, ok, "S1.e2", ids=("S1", "S1.e2")), [])
        self.assertEqual(len(self.length_fails(plan, bad, "S1.e2", ids=("S1", "S1.e2"))), 1)

    def test_a_list_counts_the_words_of_every_item(self):
        plan = plan_of(("paragraph", 10), ("bulleted_list", 10))
        para = text_of(10)
        ok = marked(para, "- " + text_of(5) + "\n- " + text_of(5) + "\n- " + text_of(5))      # 15
        bad = marked(para, "- " + text_of(5) + "\n- " + text_of(5) + "\n- " + text_of(6))     # 16
        self.assertEqual(self.length_fails(plan, ok, "S1.e2", ids=("S1", "S1.e2")), [])
        self.assertEqual(len(self.length_fails(plan, bad, "S1.e2", ids=("S1", "S1.e2"))), 1)

    def test_a_faq_counts_every_question_and_every_answer(self):
        plan = plan_of(("paragraph", 10), ("faq", 10))
        para = text_of(10)
        q = "**Does the pump stop?**"                                                          # 4 words
        ok = marked(para, f"::: faq\n{q}\n{text_of(11)}\n:::")                                 # 15
        bad = marked(para, f"::: faq\n{q}\n{text_of(12)}\n:::")                                # 16
        self.assertEqual(self.length_fails(plan, ok, "S1.e2", ids=("S1", "S1.e2")), [])
        self.assertEqual(len(self.length_fails(plan, bad, "S1.e2", ids=("S1", "S1.e2"))), 1)

    def test_a_table_counts_every_cell_header_included(self):
        # 20 words, pct 20 → 5 (the floor): 15..25 pass. The header «Pump | Use» is 2 words.
        plan = plan_of(("paragraph", 10), ("table", 20))
        para = text_of(10)
        head = "| Pump | Use |\n|---|---|\n"
        six, five = " ".join(WORDS[:6]), " ".join(WORDS[:5])
        ok = marked(para, head + f"| {six} | {six} |\n| {six} | {five} |")      # 2 + 23 = 25
        bad = marked(para, head + f"| {six} | {six} |\n| {six} | {six} |")      # 2 + 24 = 26
        self.assertEqual(self.length_fails(plan, ok, "S1.e2", ids=("S1", "S1.e2")), [])
        self.assertEqual(len(self.length_fails(plan, bad, "S1.e2", ids=("S1", "S1.e2"))), 1)

    def test_tiles_count_only_each_tiles_body(self):
        # the tiles element is 10 words (5..15 pass); titles and the graphics' alt text are not counted
        plan = ("# Plan\n\n- S1 · **Pumps** · what a pump does · 20 words\n"
                "  - S1.e1 · paragraph · two ways · 10 words\n"
                "  - S1.e2 · tiles · the ways to start the pump · 10 words\n"
                "    - S1.e2.t1 · **Pressure switch on the tank** · starts on pressure · graphic: a gauge · 5 words\n"
                "    - S1.e2.t2 · **Timer on the wall** · starts by the clock · graphic: a clock · 5 words\n")

        def tile(n_alt: str, title: str, tid: str, body: int) -> str:
            return f"- ![{n_alt}](figures/{tid}.svg) **{title}:** {text_of(body)}"

        alt = "a round pressure gauge with a needle on a blue tank"
        para = text_of(10)
        ok = marked(para, tile(alt, "Pressure switch on the tank", "S1.e2.t1", 8) + "\n"
                    + tile(alt, "Timer on the wall", "S1.e2.t2", 7))                 # bodies 15
        bad = marked(para, tile(alt, "Pressure switch on the tank", "S1.e2.t1", 8) + "\n"
                     + tile(alt, "Timer on the wall", "S1.e2.t2", 8))                # bodies 16
        self.assertEqual(self.length_fails(plan, ok, "S1.e2", ids=("S1", "S1.e2")), [])
        self.assertEqual(len(self.length_fails(plan, bad, "S1.e2", ids=("S1", "S1.e2"))), 1)

    def test_a_figure_is_not_measured(self):
        plan = plan_of(("paragraph", 10), ("diagram", 40))
        text = marked(text_of(10), "![The path of the water](figures/S1.e2.svg)")
        self.assertEqual(self.length_fails(plan, text, "S1.e2", ids=("S1", "S1.e2")), [])


# ---------------------------------------------------------------- 3. plan-length in words

class PlanLengthInWords(WordsCase):
    def fails(self, plan: str, total: int, level: int, extra: str = ""):
        f = folder(plan, gates=gates_md(total, extra=extra))
        try:
            doc = self.load(f, ("S1",))
            return plan_length.gate_plan_length(doc, level)
        finally:
            f.close()

    @staticmethod
    def two_sections(a: int, b: int) -> str:
        return (f"# Plan\n\n- S1 · **Pumps** · a · {size(a)}\n  - S1.e1 · paragraph · a · {size(a)}\n"
                f"- S2 · **Wells** · b · {size(b)}\n  - S2.e1 · paragraph · b · {size(b)}\n")

    def test_sections_add_up_to_total_words_within_pct(self):
        # total 100, pct 20 → 80..120
        self.assertEqual(self.fails(self.two_sections(60, 60), 100, 1), [])
        self.assertEqual(self.fails(self.two_sections(40, 40), 100, 1), [])
        fs = self.fails(self.two_sections(60, 61), 100, 1)
        self.assertEqual(len(fs), 1, fs)
        self.assertIn("words", fs[0].quote)
        self.assertEqual(len(self.fails(self.two_sections(40, 39), 100, 1)), 1)

    def test_total_words_uses_the_floor_of_min_words(self):
        # total 20, pct 20 → 4 < 5, so 15..25
        self.assertEqual(self.fails(self.two_sections(12, 13), 20, 1), [])
        self.assertEqual(len(self.fails(self.two_sections(13, 13), 20, 1)), 1)
        self.assertEqual(self.fails(self.two_sections(13, 13), 20, 1, "length_tolerance_min_words: 6\n"), [])

    def test_elements_add_up_to_their_part(self):
        # S1 is 40 words: 32..48
        self.assertEqual(self.fails(plan_of(("paragraph", 20), ("paragraph", 28), section=40), 40, 3), [])
        fs = self.fails(plan_of(("paragraph", 20), ("paragraph", 29), section=40), 40, 3)
        self.assertEqual(len(fs), 1, fs)
        self.assertIn("S1", fs[0].where)
        self.assertIn("words", fs[0].quote)

    def test_subsections_add_up_to_their_section(self):
        def plan(a: int, b: int) -> str:
            return ("# Plan\n\n- S1 · **Pumps** · a · 40 words\n"
                    f"  - S1.1 · **Start** · a · {size(a)}\n    - S1.1.e1 · paragraph · a · {size(a)}\n"
                    f"  - S1.2 · **Stop** · b · {size(b)}\n    - S1.2.e1 · paragraph · b · {size(b)}\n")
        self.assertEqual(self.fails(plan(24, 24), 40, 2), [])
        fs = self.fails(plan(24, 25), 40, 2)
        self.assertEqual(len(fs), 1, fs)
        self.assertIn("words", fs[0].quote)


# ---------------------------------------------------------------- 4. plain-text-wall in words

class PlainTextWallInWords(WordsCase):
    def wall(self, plan: str, extra: str = ""):
        f = folder(plan, gates=gates_md(extra=extra))
        try:
            doc = self.load(f)
            return plan_wall.gate_plan_wall(doc)
        finally:
            f.close()

    def ids(self, fs):
        return [x.where.split()[-1] for x in fs]

    def test_paragraphs_over_100_words_in_a_row_fail(self):
        fs = self.wall(plan_of(("paragraph", 60), ("paragraph", 60), ("paragraph", 10)))
        self.assertEqual(self.ids(fs), ["S1.e3"])
        self.assertIn("120 words", fs[0].quote)

    def test_exactly_100_words_is_not_over(self):
        self.assertEqual(self.wall(plan_of(("paragraph", 50), ("paragraph", 50), ("paragraph", 10))), [])

    def test_a_list_breaks_the_run(self):
        self.assertEqual(self.wall(plan_of(("paragraph", 60), ("paragraph", 60), ("bulleted_list", 20),
                                           ("paragraph", 10))), [])

    def test_the_limit_comes_from_plain_text_max_words(self):
        plan = plan_of(("paragraph", 20), ("paragraph", 20), ("paragraph", 10))
        self.assertEqual(self.ids(self.wall(plan, "plain_text_max_words: 30\n")), ["S1.e3"])
        self.assertEqual(self.wall(plan, "plain_text_max_words: 40\n"), [])


# ---------------------------------------------------------------- 5. paragraph-min-sentences in words

class ParagraphMinSentencesInWords(WordsCase):
    def fails(self, plan: str, extra: str = "paragraph_min_sentences: 2\n"):
        # the fixture's GATES.md sets paragraph_min_sentences: 1; a later line wins
        f = folder(plan, gates=gates_md(extra=extra))
        try:
            doc = self.load(f, ("S1", "S1.e1", "S1.e2"))
            return [x for x in pms.gate_paragraph_min_sentences_plan(doc) if x.gate == pms.GATE]
        finally:
            f.close()

    def test_two_sentences_of_20_need_14_words(self):
        # ceil(2 × 20 / 3) = 14: 13 fails, 14 passes
        fs = self.fails(plan_of(("paragraph", 13), ("paragraph", 14)))
        self.assertEqual([x.where.split()[-1] for x in fs], ["S1.e1"])
        self.assertIn("13 words", fs[0].quote)
        self.assertIn("14 words", fs[0].why)

    def test_three_sentences_need_20_words(self):
        fs = self.fails(plan_of(("paragraph", 19), ("paragraph", 20)), "paragraph_min_sentences: 3\n")
        self.assertEqual([x.where.split()[-1] for x in fs], ["S1.e1"])


# ---------------------------------------------------------------- 6. tile-length in words

def tiles_plan(t1: int, t2: int) -> str:
    return ("# Plan\n\n- S1 · **Pumps** · what a pump does · 30 words\n"
            "  - S1.e1 · paragraph · two ways · 10 words\n"
            f"  - S1.e2 · tiles · the ways to start the pump · {t1 + t2} words\n"
            f"    - S1.e2.t1 · **Switch** · starts on pressure · graphic: a gauge · {size(t1)}\n"
            f"    - S1.e2.t2 · **Timer** · starts by the clock · graphic: a clock · {size(t2)}\n")


def tiles_text(b1: int, b2: int) -> str:
    return marked(text_of(10),
                  f"- ![A gauge](figures/S1.e2.t1.svg) **Switch:** {text_of(b1)}\n"
                  f"- ![A clock](figures/S1.e2.t2.svg) **Timer:** {text_of(b2)}")


class TileLengthInWords(WordsCase):
    def plan_fails(self, plan: str, extra: str = ""):
        f = folder(plan, gates=gates_md(extra=extra))
        try:
            doc = self.load(f, ("S1", "S1.e2"))
            return [x for x in tiles.gate_plan_tiles(doc) if x.gate == "tile-length"]
        finally:
            f.close()

    def text_fails(self, text: str, extra: str = ""):
        f = folder(tiles_plan(6, 6), text, gates_md(extra=extra))
        try:
            doc = self.load(f, ("S1", "S1.e2"))
            return [x for x in tiles.gate_text_tiles(doc) if x.gate == "tile-length"]
        finally:
            f.close()

    def test_a_tile_planned_at_more_than_12_words_fails(self):
        self.assertEqual(self.plan_fails(tiles_plan(12, 6)), [])
        fs = self.plan_fails(tiles_plan(13, 6))
        self.assertEqual(len(fs), 1, fs)
        self.assertIn("S1.e2.t1", fs[0].where)
        self.assertIn("words", f"{fs[0].quote} {fs[0].why}")

    def test_the_plan_limit_comes_from_tile_max_words(self):
        self.assertEqual(self.plan_fails(tiles_plan(8, 6), "tile_max_words: 8\n"), [])
        fs = self.plan_fails(tiles_plan(9, 6), "tile_max_words: 8\n")
        self.assertEqual([x.where.split()[-1] for x in fs], ["S1.e2.t1"])

    def test_a_tile_body_in_the_text_over_the_limit_fails(self):
        # tile_max_words 8 differs from the lines budget (2 lines × 6 words = 12)
        self.assertEqual(self.text_fails(tiles_text(8, 6), "tile_max_words: 8\n"), [])
        fs = self.text_fails(tiles_text(9, 6), "tile_max_words: 8\n")
        self.assertEqual(len(fs), 1, fs)
        self.assertIn("S1.e2.t1", fs[0].where)

    def test_a_tile_body_in_the_text_defaults_to_12_words(self):
        self.assertEqual(self.text_fails(tiles_text(12, 6)), [])
        fs = self.text_fails(tiles_text(13, 6))
        self.assertEqual(len(fs), 1, fs)
        self.assertIn("words", f"{fs[0].quote} {fs[0].why}")


# ---------------------------------------------------------------- 7. lines mode unchanged

class LinesModeUnchanged(unittest.TestCase):
    def test_the_fixture_in_lines_behaves_the_same_with_and_without_size_unit_lines(self):
        base = (FIXTURE / "GATES.md").read_text(encoding="utf-8")
        results = []
        for gates in (base, base + "size_unit: lines\n"):
            f = Folder(**{"GATES.md": gates})
            try:
                doc = f.doc()
                self.assertEqual(doc.plan_problems, [])
                results.append((
                    [said(x) for x in text_length.gate_text_length(doc)],
                    [said(x) for lv in (1, 2, 3) for x in plan_length.gate_plan_length(doc, lv)],
                    [said(x) for x in plan_wall.gate_plan_wall(doc)],
                ))
            finally:
                f.close()
        self.assertEqual(results[0], ([], [], []))
        self.assertEqual(results[0], results[1])

    def test_a_miss_in_lines_mode_still_says_lines(self):
        # S0.e1 is 2 lines (20 words at 10 a line, pct 20 → ±1 line); 40 words is 4 lines
        text = (FIXTURE / "TEXT.md").read_text(encoding="utf-8").replace(
            "Every house on a well depends on a pump that its owner should understand.", text_of(40))
        f = Folder(**{"TEXT.md": text})
        try:
            fs = [x for x in text_length.gate_text_length(f.doc()) if "S0.e1" in x.where]
            self.assertEqual(len(fs), 1, fs)
            self.assertIn("4 lines", fs[0].quote)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()


class UnknownSizeUnit(WordsCase):
    def test_an_unknown_size_unit_is_a_config_failure_and_reads_as_lines(self):
        f = folder(plan_of(("paragraph", "4 lines"), section="4 lines"),
                   gates=gates_md(unit="wrods").replace("total_lines: 20", "total_lines: 4"))
        try:
            doc = f.doc()
            fs = plan_length.gate_plan_length(doc, 1)
            self.assertTrue(any(x.gate == "config" and "wrods" in said(x) for x in fs), fs)
            self.assertFalse(any(x.gate == "length" for x in fs), f"the plan in lines should read as lines: {fs}")
        finally:
            f.close()


class OtherUnitOnlyInPlanLength(WordsCase):
    def test_a_lines_document_with_a_size_in_words_fails_plan_length_only(self):
        f = folder(plan_of(("paragraph", "2 lines"), ("paragraph", 120), section="2 lines"),
                   gates=gates_md(unit=None).replace("total_lines: 20", "total_lines: 2"))
        try:
            doc = f.doc()
            self.assertTrue(any("S1.e2" in said(x) for lv in (1, 2, 3) for x in plan_length.gate_plan_length(doc, lv)))
            self.assertEqual(plan_wall.gate_plan_wall(doc), [])
            self.assertEqual([x for x in pms.gate_paragraph_min_sentences_plan(doc) if "S1.e2" in x.where], [])
        finally:
            f.close()


class TileMaxWordsConfig(WordsCase):
    def test_a_bad_tile_max_words_is_one_config_failure(self):
        for bad in ("0", "many"):
            plan = ("# Plan\n\n- S1 · **Tools** · a · 6 words\n  - S1.e1 · tiles · ways · 6 words\n"
                    "    - S1.e1.t1 · **Switch** · starts it · graphic: a gauge · 6 words\n")
            f = folder(plan, gates=gates_md(6, extra=f"tile_max_words: {bad}\n"))
            try:
                fs = tiles.gate_plan_tiles(f.doc())
                self.assertEqual([x.gate for x in fs], ["config"], (bad, fs))
            finally:
                f.close()


class PlainTextMaxWordsConfig(WordsCase):
    def test_a_plain_text_max_words_without_a_number_is_a_config_failure(self):
        f = folder(plan_of(("paragraph", 20)), gates=gates_md(20, extra="plain_text_max_words: lots\n"))
        try:
            fs = plan_wall.gate_plan_wall(f.doc())
            self.assertTrue(fs and fs[0].gate == "config" and "plain_text_max_words" in said(fs[0]), fs)
        finally:
            f.close()
