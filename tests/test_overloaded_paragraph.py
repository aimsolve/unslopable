"""Tests of the judge gate `overloaded-paragraph`: a paragraph that names too many separate things for its length goes
to a model judge.

The parse (gates/lib/cohesion_en.py, through cohesion.parse_cohesion) gives each paragraph `things` (every distinct
thing, in order of first appearance, each {"text", "s"}) and `words`. gates/scripts/overloaded_paragraph.py
`overloaded(doc, cohesion)` flags a paragraph with at least 8 things and more than GATES.md
`paragraph_max_things_per_line` (3 when absent) things per line, a line being GATES.md `words_per_line` words (16
when absent). judge_gates.text_requests emits one `overloaded-paragraph` judge per flagged paragraph.

  python3 -m unittest tests.test_overloaded_paragraph -v
  SKIP_SPACY=1 …  skips them all (every case needs the spaCy parse)
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gates" / "scripts"))
sys.path.insert(0, str(ROOT / "gates" / "lib"))

import cohesion  # noqa: E402
import docs  # noqa: E402
import judge_gates as jg  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "doc"
HOOK = ROOT / "hooks" / "gate_run.py"
RECORDED = ROOT / "tests" / "fixtures" / "hook_posttooluse_write.json"
NO_SPACY = os.environ.get("SKIP_SPACY") == "1"
GATE = "overloaded-paragraph"

# Done when 1: a real paragraph of a client note that a reviewer found unreadable.
CLIENT = ("In Claude, an administrator gives group access to each plugin, never to a skill or a whole marketplace. "
          "A plugin keeps that group when its marketplace changes. Sync from GitHub makes such a change on every push "
          "to main of the R&D repository. A new plugin from that push gets only the marketplace's Default access, "
          "here Not available, with no group option. An administrator sees this in the Inventory, the list of "
          "plugins with the members who can use each. There the new plugin shows as «No one yet».")

# Done when 2: plain paragraphs of similar length, few actors that keep coming back.
PUMP = ("The pump fills the tank every morning. When the tank is full, the float rises and stops the pump. "
        "The workers check the float once a week, because a float can stick. If the float sticks, the pump keeps "
        "running and the tank overflows. Then the workers clean the float and start the pump again. After that, "
        "the pump fills the tank as before and stops on time.")
ADMIN = ("An administrator opens the plugin and picks the groups that may use it. She adds the support group first, "
         "since the support team asked for the plugin. Then she adds the sales group as well. The plugin now shows "
         "both groups. When a new colleague joins the support group, the colleague gets the plugin with the group. "
         "Once a month the administrator checks the groups again.")

# A plain paragraph that comes back to its things under shorter names («staging server», then «server»; «database
# team», then «team»): a returning thing is one thing (code review 30.11).
MIGRATION = ("Before the migration, the database team copies the production data to a staging server. On that server "
             "they run the new schema scripts and compare the row counts of every table with the original. If a count "
             "differs, they stop, fix the script and start again from a fresh copy. Only when every count matches does "
             "the team schedule the migration window with the product owners. During the window, the application "
             "shows a maintenance page and accepts no orders.")
# A word spaCy splits in two («id») stays whole in a thing's text.
API = "The API returns the user's id and name. The client caches them for five minutes."
# An enumeration of three things, for inline-list alone.
TREES = "The park has oak, ash and birch. The city keeps the old trees."

# Dense but short: six things in sixteen words is far over 3 per line, yet under the floor of 8 things.
SHORT = "The pump and the tank sit in the shed. The owner checks the valve and the pipe."

TEXT = (f"<!-- S1.e1 -->\n{CLIENT}\n\n<!-- S1.e3 -->\n{PUMP}\n\n<!-- S2.1.e1 -->\n{ADMIN}\n\n"
        f"<!-- S2.2.e0 -->\n{SHORT}\n\n<!-- S2.2.e1 -->\n{MIGRATION}\n\n<!-- S1.e2 -->\n{API}\n")

FIXTURE_GATES = (FIXTURE / "GATES.md").read_text(encoding="utf-8")
# The defaults under test: no `words_per_line` (16 when absent), no `paragraph_max_things_per_line` (3 when absent).
BASE_GATES = "".join(line for line in FIXTURE_GATES.splitlines(keepends=True)
                     if not line.startswith("words_per_line:"))


def overloaded_module(test: unittest.TestCase):
    try:
        import overloaded_paragraph
    except ImportError as e:
        test.fail(f"gates/scripts/overloaded_paragraph.py cannot be imported: {e}")
    return overloaded_paragraph


@unittest.skipIf(NO_SPACY, "SKIP_SPACY=1")
class OverloadedParagraph(unittest.TestCase):
    """One parse of six paragraphs (spaCy under uv is slow); each test reloads the document with its own GATES.md."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.path = Path(cls.tmp) / "doc"
        shutil.copytree(FIXTURE, cls.path, ignore=shutil.ignore_patterns(".*"))
        (cls.path / "TEXT.md").write_text(TEXT, encoding="utf-8")
        (cls.path / "GATES.md").write_text(BASE_GATES, encoding="utf-8")
        doc = docs.load(cls.path)
        cls.at = {b.element: i for i, b in enumerate(doc.text.blocks) if b.element}
        notes: list = []
        cls.coh = cohesion.gate_cohesion(doc, notes)
        cls.notes = notes

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def doc(self, extra_gates: str = ""):
        (self.path / "GATES.md").write_text(BASE_GATES + extra_gates, encoding="utf-8")
        return docs.load(self.path)

    def test_setup_parsed_every_paragraph(self):
        self.assertEqual(self.notes, [])
        for el in ("S1.e1", "S1.e3", "S2.1.e1", "S2.2.e0"):
            self.assertIn(self.at[el], self.coh, el)

    # ---------------------------------------------------------------- done when 4: the parse gives things and words

    def test_parse_gives_things_in_order_with_sentence_index(self):
        p = self.coh[self.at["S1.e1"]]
        self.assertIn("things", p, "the parse of a paragraph has no `things`")
        self.assertIn("words", p, "the parse of a paragraph has no `words`")
        self.assertIsInstance(p["words"], int)
        self.assertTrue(80 <= p["words"] <= 95, p["words"])  # the client paragraph has 89 words
        things = p["things"]
        self.assertGreaterEqual(len(things), 8, things)
        for t in things:
            self.assertEqual(set(t), {"text", "s"}, t)
            self.assertIsInstance(t["text"], str)
            self.assertTrue(t["text"].strip(), t)
            self.assertIn(t["s"], range(6), t)  # six sentences
        self.assertEqual([t["s"] for t in things], sorted(t["s"] for t in things), "not in order of first appearance")
        texts = [t["text"].lower() for t in things]
        self.assertEqual(len(texts), len(set(texts)), f"a thing is listed twice: {texts}")
        self.assertEqual(things[0]["s"], 0)
        self.assertTrue(any("claude" in x for x in texts[:2]), texts)  # «In Claude, an administrator …» comes first

    def test_parse_keeps_a_quoted_label_as_one_thing(self):
        things = self.coh[self.at["S1.e1"]].get("things")
        self.assertIsNotNone(things, "the parse of a paragraph has no `things`")
        quoted = [t for t in things if "No one yet" in t["text"]]
        self.assertEqual(len(quoted), 1, things)
        self.assertEqual(quoted[0]["s"], 5)
        for t in things:  # no piece of the label stands as a thing of its own
            self.assertNotIn(t["text"].strip("«» ").lower(), {"no", "one", "yet", "no one"}, things)

    def test_parse_gives_things_for_a_plain_paragraph_too(self):
        p = self.coh[self.at["S1.e3"]]
        self.assertIn("things", p)
        texts = " ".join(t["text"].lower() for t in p["things"])
        for word in ("pump", "tank", "float", "worker"):
            self.assertIn(word, texts)
        self.assertTrue(60 <= p.get("words", 0) <= 75, p.get("words"))  # 68 words

    # ---------------------------------------------------------------- done when 1: the client paragraph is flagged

    def test_client_paragraph_is_flagged(self):
        op = overloaded_module(self)
        flagged = dict(op.overloaded(self.doc(), self.coh))
        i = self.at["S1.e1"]
        self.assertIn(i, flagged, flagged)
        m = flagged[i]
        self.assertIsInstance(m["things"], list)
        self.assertTrue(all(isinstance(x, str) for x in m["things"]), m["things"])
        self.assertGreaterEqual(len(m["things"]), 8)
        self.assertTrue(any("No one yet" in x for x in m["things"]), m["things"])
        words = self.coh[i]["words"]
        self.assertAlmostEqual(m["lines"], words / 16, delta=0.15)  # `words_per_line` absent: 16
        self.assertAlmostEqual(m["per_line"], len(m["things"]) / m["lines"], delta=0.05)
        self.assertGreater(m["per_line"], 3)  # `paragraph_max_things_per_line` absent: 3

    def test_words_per_line_comes_from_gates_md(self):
        op = overloaded_module(self)
        i = self.at["S1.e1"]
        flagged = dict(op.overloaded(self.doc("words_per_line: 24\n"), self.coh))  # ~3.7 lines: denser still
        self.assertIn(i, flagged)
        self.assertAlmostEqual(flagged[i]["lines"], self.coh[i]["words"] / 24, delta=0.15)
        # 8 words a line: ~11 lines, under 3 things a line unless the parse found over 33 things
        self.assertNotIn(i, dict(op.overloaded(self.doc("words_per_line: 8\n"), self.coh)))

    def test_client_paragraph_gets_one_judge_with_text_and_things(self):
        op = overloaded_module(self)
        doc = self.doc()
        m = dict(op.overloaded(doc, self.coh))[self.at["S1.e1"]]
        reqs = [r for r in jg.text_requests(doc, [], self.coh) if r.gate == GATE]
        self.assertEqual(len(reqs), 1, [r.unit for r in reqs])
        r = reqs[0]
        self.assertIn("S1.e1", r.unit)
        self.assertIn("Sync from GitHub makes such a change on every push", r.input)
        self.assertIn("There the new plugin shows as", r.input)
        for thing in m["things"]:
            self.assertIn(thing, r.input)

    # ---------------------------------------------------------------- done when 2: plain paragraphs are not flagged

    def test_plain_paragraphs_are_not_flagged(self):
        op = overloaded_module(self)
        doc = self.doc()
        flagged = dict(op.overloaded(doc, self.coh))
        for el in ("S1.e3", "S2.1.e1", "S2.2.e1"):
            self.assertNotIn(self.at[el], flagged, (el, flagged.get(self.at[el])))
        units = [r.unit for r in jg.text_requests(doc, [], self.coh) if r.gate == GATE]
        self.assertFalse([u for u in units if "S1.e3" in u or "S2.1.e1" in u], units)

    def test_a_thing_named_again_under_a_shorter_name_is_one_thing(self):
        texts = [t["text"] for t in self.coh[self.at["S2.2.e1"]]["things"]]
        self.assertIn("staging server", texts)
        self.assertNotIn("server", texts)
        self.assertEqual(sum(1 for t in texts if t.endswith("team")), 1, texts)

    def test_a_thing_keeps_its_words_whole(self):
        texts = [t["text"] for t in self.coh[self.at["S1.e2"]]["things"]]
        self.assertIn("id", texts)
        self.assertNotIn("i d", texts)

    def test_dense_short_paragraph_under_eight_things_is_not_flagged(self):
        op = overloaded_module(self)
        self.assertNotIn(self.at["S2.2.e0"], dict(op.overloaded(self.doc(), self.coh)))

    # ---------------------------------------------------------------- done when 3: GATES.md moves or stops the gate

    def test_higher_max_things_per_line_stops_the_flag(self):
        op = overloaded_module(self)
        doc = self.doc("paragraph_max_things_per_line: 6\n")
        self.assertEqual(op.overloaded(doc, self.coh), [])
        self.assertEqual([r for r in jg.text_requests(doc, [], self.coh) if r.gate == GATE], [])

    def test_gates_off_stops_the_gate(self):
        op = overloaded_module(self)
        doc = self.doc("gates_off: overloaded-paragraph (the brief asks for dense reference notes)\n")
        self.assertEqual(op.overloaded(doc, self.coh), [])
        self.assertEqual([r for r in jg.text_requests(doc, [], self.coh) if r.gate == GATE], [])


@unittest.skipIf(NO_SPACY, "SKIP_SPACY=1")
class OverloadedParagraphHook(unittest.TestCase):
    """hooks/gate_run.py parses the paragraphs when overloaded-paragraph is on, even with fact-soup and inline-list
    off, and when inline-list alone is on."""

    def due(self, paragraph: str, off: str) -> set:
        """The gates whose judges the hook makes due on the fixture with S1.e1 replaced by `paragraph`."""
        tmp = tempfile.mkdtemp()
        try:
            path = Path(tmp) / "doc"
            shutil.copytree(FIXTURE, path, ignore=shutil.ignore_patterns(".*"))
            text = (FIXTURE / "TEXT.md").read_text(encoding="utf-8")
            old = text.split("<!-- S1.e1 -->\n", 1)[1].split("\n", 1)[0]
            (path / "TEXT.md").write_text(text.replace(old, paragraph), encoding="utf-8")
            gates = (FIXTURE_GATES.replace("length_tolerance_pct: 20", "length_tolerance_pct: 5000")
                     .replace("words_per_line: 10", "words_per_line: 16")
                     + f"gates_off: {off}\n")
            (path / "GATES.md").write_text(gates, encoding="utf-8")
            payload = json.loads(RECORDED.read_text())
            payload["tool_name"] = "Write"
            payload["tool_input"]["file_path"] = str(path / "TEXT.md")
            r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True,
                               text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stderr)
            ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
            self.assertNotIn("SCRIPT GATES", ctx)
            reqs = json.loads((path / ".gates" / "requests.json").read_text())
            return {v["gate"] for v in reqs.values()}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_hook_asks_the_judge_with_fact_soup_and_inline_list_off(self):
        gates_due = self.due(CLIENT, "fact-soup (test); inline-list (test)")
        self.assertNotIn("fact-soup", gates_due)
        self.assertIn(GATE, gates_due, sorted(gates_due))

    def test_hook_runs_inline_list_alone(self):
        gates_due = self.due(TREES, "fact-soup (test); overloaded-paragraph (test)")
        self.assertIn("inline-list", gates_due, sorted(gates_due))
        self.assertNotIn("fact-soup", gates_due)

if __name__ == "__main__":
    unittest.main()
