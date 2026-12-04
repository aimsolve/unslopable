"""Tests of a figure's alt text and its visible caption, read as two separate things.

In TEXT.md a picture is an image line `![alt text](figures/<id>.png)`. On the very next line (same block, no blank
line between) it may have one caption line written wholly in italics, `*Caption sentence.*` or `_Caption sentence._`.
No such line means the picture has no caption, which is valid. Any other line right under the image is a problem the
writer must fix.

  SKIP_SPACY=1 python3 -m unittest tests.test_figure_caption -v

The cases, by "done when" condition:
  1. ReadText           the image line and its caption line are one figure block with `alt` and `caption`
  2. ReadText           an image line alone is a figure with caption '' and no problem
  3. CaptionForm        a line under the image that is not one italic caption line is a problem naming the form
  4. FigureMarksInput   the figure-marks judge input shows the caption and the alt text apart, labelled
  5. TransitionExcerpt  a transition judge's excerpt of a figure has its caption and its alt text
  6. ViewerTimeline     the run viewer builds the timeline of a document with a captioned figure
Out of scope: tiles' graphics (alt only), a project's own caption rules, slop/cliché gates on caption text.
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
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "gates" / "scripts"))
sys.path.insert(0, str(ROOT / "gates" / "lib"))

import docs  # noqa: E402
import figure_files  # noqa: E402
import judge_gates  # noqa: E402

MISSING = object()
ALT = "A cabin under snow"
CAP = "Built in 1932 by the first ranger."
IMAGE = f"![{ALT}](figures/S1.e2.png)"
KINDS = {"S1.e1": "paragraph", "S1.e2": "figure", "S1.e3": "paragraph"}
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))


def text_of(figure_lines: str) -> str:
    """A TEXT.md with a paragraph, the figure element S1.e2 given as its lines, and a paragraph after it."""
    return ("# The ranger station\n\n## The cabin\n\n"
            "<!-- S1.e1 -->\nThe station began as one small cabin in the woods.\n\n"
            f"<!-- S1.e2 -->\n{figure_lines}\n\n"
            "<!-- S1.e3 -->\nThe ranger lived there for twelve winters.\n")


def read(figure_lines: str):
    return docs.read_text(text_of(figure_lines), KINDS)


def blocks_of(t, element: str) -> list:
    return [b for b in t.blocks if b.element == element]


def figure_of(test: unittest.TestCase, t):
    figs = [b for b in t.blocks if b.kind == "figure" and b.element == "S1.e2"]
    test.assertEqual(len(figs), 1, [(b.kind, b.element, b.text) for b in t.blocks])
    return figs[0]


def caption_problems(t) -> list[str]:
    """Problems of TEXT.md that name the caption form: the word caption and the `*` of the italic line."""
    return [what for _, what in t.problems if "caption" in what.lower() and "*" in what]


# ================================================================ 1, 2. read_text

class ReadText(unittest.TestCase):
    """Done when 1 and 2: the figure block carries `alt` and `caption`; the caption line is no block of its own."""

    def test_an_image_with_an_italic_caption_line_is_one_figure_with_alt_and_caption(self):
        t = read(f"{IMAGE}\n*{CAP}*")
        b = figure_of(self, t)
        self.assertEqual(getattr(b, "alt", MISSING), ALT)
        self.assertEqual(getattr(b, "caption", MISSING), CAP)
        self.assertEqual([x.kind for x in blocks_of(t, "S1.e2")], ["figure"],
                         "the caption line must not become a paragraph block of its own")
        self.assertFalse([x for x in t.blocks if x.kind == "paragraph" and "1932" in x.text],
                         "the caption line was read as a paragraph")

    def test_an_underscore_caption_line_is_a_caption_too(self):
        t = read(f"{IMAGE}\n_{CAP}_")
        b = figure_of(self, t)
        self.assertEqual(getattr(b, "alt", MISSING), ALT)
        self.assertEqual(getattr(b, "caption", MISSING), CAP)
        self.assertEqual(caption_problems(t), [])

    def test_an_image_line_alone_is_a_figure_with_no_caption_and_no_problem(self):
        t = read(IMAGE)
        b = figure_of(self, t)
        self.assertEqual(getattr(b, "alt", MISSING), ALT)
        self.assertEqual(getattr(b, "caption", MISSING), "")
        self.assertEqual(t.problems, [])

    def test_an_italic_line_after_a_blank_line_is_no_caption(self):
        t = read(f"{IMAGE}\n\n*{CAP}*")
        b = figure_of(self, t)
        self.assertEqual(getattr(b, "caption", MISSING), "",
                         "a caption is only the line right under the image, in the same block")


# ================================================================ 3. the caption form

class CaptionForm(unittest.TestCase):
    """Done when 3: a line right under the image that is not one italic caption line is a problem that names the
    caption form; the italic caption adds none."""

    def assert_caption_problem(self, figure_lines: str) -> None:
        t = read(figure_lines)
        self.assertTrue(caption_problems(t),
                        f"no problem naming the `*` caption under the image; problems were {t.problems}")

    def test_the_italic_caption_adds_no_problem(self):
        t = read(f"{IMAGE}\n*{CAP}*")
        self.assertEqual(t.problems, [])
        self.assertEqual(getattr(figure_of(self, t), "caption", MISSING), CAP)

    def test_plain_prose_under_the_image_is_a_problem(self):
        self.assert_caption_problem(f"{IMAGE}\n{CAP}")

    def test_two_italic_lines_under_the_image_are_a_problem(self):
        self.assert_caption_problem(f"{IMAGE}\n*{CAP}*\n*It still stands.*")

    def test_a_line_only_partly_in_italics_is_a_problem(self):
        self.assert_caption_problem(f"{IMAGE}\n*Built* in 1932 by the first ranger.")


# ================================================================ 4. the figure-marks judge input

class DocFolder:
    """A document folder in a temp dir: BRIEF.md, PLAN.md, TEXT.md and the figure file figures/S1.e2.png."""

    PLAN = ("# Plan\n\n- S1 · **The cabin** · where the station began · 6 lines\n"
            "  - S1.e1 · paragraph · the station began as a cabin · 1 line\n"
            "  - S1.e2 · figure · the cabin in winter · 4 lines\n"
            "  - S1.e3 · paragraph · the ranger lived there · 1 line\n")

    def __init__(self, figure_lines: str):
        self.tmp = tempfile.mkdtemp(prefix="figure-caption-")
        self.path = Path(self.tmp) / "doc"
        (self.path / "figures").mkdir(parents=True)
        (self.path / "BRIEF.md").write_text("# Brief\n\n## Language\n\nEnglish.\n", encoding="utf-8")
        (self.path / "PLAN.md").write_text(self.PLAN, encoding="utf-8")
        (self.path / "TEXT.md").write_text(text_of(figure_lines), encoding="utf-8")
        (self.path / "figures" / "S1.e2.png").write_bytes(PNG)

    def doc(self):
        return docs.load(self.path)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def labelled(out: str, value: str, label: str) -> bool:
    """`value` is in `out`, and its own line (before it) or the nearest non-empty line above names `label`."""
    lines = out.splitlines()
    for i, ln in enumerate(lines):
        if value not in ln:
            continue
        near = [ln.split(value, 1)[0]]
        above = [x for x in lines[:i] if x.strip()]
        if above:
            near.append(above[-1])
        if any(re.search(rf"\b{label}\b", x, re.I) for x in near):
            return True
    return False


class FigureMarksInput(unittest.TestCase):
    """Done when 4: `figure_files.caption(doc, rel)` shows the visible caption and the alt text as separate,
    labelled things, and says there is no caption when there is none."""

    def caption_of(self, figure_lines: str) -> str:
        f = DocFolder(figure_lines)
        try:
            return figure_files.caption(f.doc(), "figures/S1.e2.png")
        finally:
            f.close()

    def test_the_caption_and_the_alt_text_are_shown_apart_and_labelled(self):
        out = self.caption_of(f"{IMAGE}\n*{CAP}*")
        self.assertIn(CAP, out)
        self.assertIn(ALT, out)
        self.assertTrue(labelled(out, CAP, "caption"), f"the caption is not labelled as the caption:\n{out}")
        self.assertTrue(labelled(out, ALT, "alt"), f"the alt text is not labelled as the alt text:\n{out}")
        self.assertFalse(any(CAP in ln and ALT in ln for ln in out.splitlines()),
                         f"the caption and the alt text are run together on one line:\n{out}")

    def test_a_figure_with_no_caption_says_so_and_still_shows_its_alt_text(self):
        out = self.caption_of(IMAGE)
        self.assertIn(ALT, out)
        self.assertTrue(labelled(out, ALT, "alt"), f"the alt text is not labelled as the alt text:\n{out}")
        self.assertRegex(out, re.compile(r"\bno\b[^\n]*\bcaption|\bcaption\b[^\n]*\b(none|no)\b", re.I),
                         "the input does not say the figure has no caption")


# ================================================================ 5. the transition judge's excerpt

class TransitionExcerpt(unittest.TestCase):
    """Done when 5: `judge_gates._excerpt(block, end)` of a captioned figure has its caption and its alt text."""

    def test_the_excerpt_of_a_captioned_figure_has_the_caption_and_the_alt_text(self):
        b = figure_of(self, read(f"{IMAGE}\n*{CAP}*"))
        for end in (True, False):
            what, text = judge_gates._excerpt(b, end)
            self.assertIn(CAP, text, f"end={end}: the caption is missing from the excerpt ({what})")
            self.assertIn(ALT, text, f"end={end}: the alt text is missing from the excerpt ({what})")


# ================================================================ 6. the run viewer

class ViewerTimeline(unittest.TestCase):
    """Done when 6: the run viewer builds the timeline of a document whose TEXT.md has a captioned figure, and the
    figure's element appears (driven as tests/test_viewer.py drives it: a kept history, then read_timeline)."""

    def test_the_timeline_of_a_document_with_a_captioned_figure(self):
        import test_viewer as tv
        caption = "*Water climbs from the well to the tank.*"
        text = tv.TEXT_A.replace("![The path of the water](figures/S1.e2.png)",
                                 f"![The path of the water](figures/S1.e2.png)\n{caption}")
        self.assertIn(caption, text, "the fixture text no longer has the figure line this test edits")
        doc = tv.Doc()
        try:
            doc.write("figures/S1.e2.png", tv.PNG, f"{tv.D} 10:00:00")
            doc.write("TEXT.md", text, f"{tv.D} 10:00:00")
            tv.keep_by_hand(doc, [("TEXT.md", f"{tv.D} 10:00:00", text, "Write", [], [])])
            tl = tv.read_timeline(self, doc.path)
            self.assertIn("text:S1.e2", {u["key"] for u in tl["units"]})
            w = tv.writes(tl, "TEXT.md")
            self.assertEqual(len(w), 1)
            p = tv.piece(w[0], "text:S1.e2")
            self.assertIn("The path of the water", p["text"])
            self.assertIn("Water climbs from the well to the tank.", p["text"])
        finally:
            doc.close()


if __name__ == "__main__":
    unittest.main()
