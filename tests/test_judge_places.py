"""Tests of the GATES.md key `judge_places`: the judges of the project's gate library (`unslopable:gate-project`)
and of a document's own gates (`unslopable:gate-custom`) judged place by place.

A gate's script prints `CHECK: <where> — <words>` lines. Without the key, or with `judge_places: together`, every
CHECK place of one gate in one run goes to one judge request, as it always did. With `judge_places: each` every place
is its own judge request: a write that changes the words of one place makes only that place's judge due again, a
passed place that only moved to another line keeps its verdict, and a place that did not pass is judged again on every
write of its file.

Everything is driven from the outside, as in tests/test_project_gates.py and tests/test_token_settings.py: the gate
hook `hooks/gate_run.py` fed a recorded PostToolUse Write (what it leaves in `.gates/requests.json`, `due.json` and
`inputs/<judge id>.md`), the gate runner's script `hooks/collect_judges.py` (next / record / report) fed fake judge
transcripts, and `judge_settings` for the value check.

The documents are copies of the fixture `tests/fixtures/doc` with a Polish brief at `<project>/articles/doc`. Each has
  - a project gate `pump-claims` and a document gate `custom/valve_claims` on TEXT.md; each script prints one CHECK
    place for the first sentence of S1.e1, S1.e3, S2.1.e1 and S2.2.e0, with its line: `TEXT.md line 9 (S1.e1) — «…»`
  - a project gate `plan-heads` and a document gate `custom/plan_words` on PLAN.md: one CHECK place per top-level
    section S0, S1, S2, with its line
CLAUDE_PROJECT_DIR is removed from every run, so the developer's environment never leaks a setting in.

  SKIP_SPACY=1 python3 -m unittest tests.test_judge_places -v

The cases, by the "done when" condition they serve:
  1. OnePerPlace        `judge_places: each` in the document's GATES.md: one judge request per place for the project
                        gate and the document gate, on TEXT.md and on PLAN.md; in the project's `.unslopable/GATES.md`
                        the same, and the document's `together` wins over it; absent or `together`: one request per
                        gate holding every place, the same requests with and without `together`; two places with the
                        same words in two elements are two judges; with `project_judges: at_end` the per-place judges
                        still wait for the complete text (a guard, the hold-back itself is out of scope)
  2. OnlyTheChangedPlace  a place that only moved down two lines keeps its verdict and is not due; END TO END: the hook,
                        a full round through next / record / report, the hook again on a text where one place changed
                        its words and every place moved: only that place's judge is due, per gate, and its input shows
                        the place at its current line
  3. InputOfAPlace      a per-place input of a project gate holds the gate's judge prompt (frontmatter stripped,
                        {folder} and {library} filled in), where things are, the file checked and its one place; of a
                        document gate: the rule, the file checked and its one place
  4. UnknownValue       any other value fails the write (TEXT.md and PLAN.md) as a `config` script failure naming
                        `judge_places`, both allowed values and the file it came from (the document's GATES.md or the
                        project's `.unslopable/GATES.md`); judge_settings knows the key
  5. JudgeLoop          per-place judges are handed out by `next` as lone judges of their agent, recorded by
                        `record`, reported by `report` under their gate; with `judges: panel` a panel holds several
                        places of one gate and each member's verdict is recorded under its own id; a later write of
                        the text judges the place that did not pass again, and only it
  6. PlaceEdgeCases     the same words at three lines are three judges; a document's own gate and a project gate on a
                        figure, through the figure hook, judge each place; a failing place that only moved is judged
                        again at its current line; without the key a failing gate whose input did not change stands,
                        and the judges' inputs are byte for byte the ones before the key
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import os
import unittest
from pathlib import Path

try:
    from tests.test_gates import fake_transcript, pass_every_judge, svg, up_to
    from tests.test_project_gates import FIXTURE_TEXT, Project, config_lines, hook, row, run_collect, variants
    from tests.test_token_settings import PANEL_AGENT, blocks, gates_md, members_in, state, write_project_gates
except ImportError:
    from test_gates import fake_transcript, pass_every_judge, svg, up_to
    from test_project_gates import FIXTURE_TEXT, Project, config_lines, hook, row, run_collect, variants
    from test_token_settings import PANEL_AGENT, blocks, gates_md, members_in, state, write_project_gates

import judge_settings  # noqa: E402  (gates/lib is on sys.path through test_gates)

PROJECT_AGENT = "unslopable:gate-project"
CUSTOM_AGENT = "unslopable:gate-custom"
OURS = (PROJECT_AGENT, CUSTOM_AGENT)


# ================================================================ the gates and the texts

# A TEXT.md gate script: one CHECK place for the first sentence of each element in ELEMENTS, with its line number.
TEXT_SCRIPT = '''# TEXT.md: WHAT
import sys
from pathlib import Path
lines = (Path(sys.argv[1]) / "TEXT.md").read_text(encoding="utf-8").splitlines()
element = None
for n, line in enumerate(lines, 1):
    if line.startswith("<!-- ") and line.endswith(" -->"):
        element = line[5:-4]
    elif element in ELEMENTS and line.strip():
        print("CHECK: TEXT.md line %d (%s) — «%s»: QUESTION" % (n, element, line.split(".")[0]))
        element = None
'''

# A PLAN.md gate script: one CHECK place per top-level section of the plan, with its line number.
PLAN_SCRIPT = '''# PLAN.md: WHAT
import re
import sys
from pathlib import Path
for n, line in enumerate((Path(sys.argv[1]) / "PLAN.md").read_text(encoding="utf-8").splitlines(), 1):
    m = re.match(r"- (S[0-9]+) · \\*\\*(.+?)\\*\\*", line)
    if m:
        print("CHECK: PLAN.md line %d (%s) — «%s»: QUESTION" % (n, m.group(1), m.group(2)))
'''

ELEMENTS = ("S1.e1", "S1.e3", "S2.1.e1", "S2.2.e0")

# A figure gate script with two CHECK places, for a project gate and a document gate alike.
FIGURE_PLACES_PY = ("# figures/*.svg: labels are large enough\n"
                    "print('CHECK: the legend — may be too small')\n"
                    "print('CHECK: the title — may be too small')\n")


def text_script(what: str, question: str, elements: tuple = ELEMENTS) -> str:
    return TEXT_SCRIPT.replace("WHAT", what).replace("ELEMENTS", repr(tuple(elements))).replace("QUESTION", question)


def plan_script(what: str, question: str) -> str:
    return PLAN_SCRIPT.replace("WHAT", what).replace("QUESTION", question)


PUMP_JUDGE = """
    ---
    name: gate-pump-claims
    description: FRONTMATTER-MUST-BE-STRIPPED
    ---
    PUMP-JUDGE-PROMPT: decide whether the text backs the claim about the pump at each place.
    The document is in {folder}; the project's notes on pumps are in {library}/data.
    """
PLAN_JUDGE = "PLAN-JUDGE-PROMPT: decide whether each heading names its section's topic.\n"
VALVE_RULE = "VALVE-RULE: a claim about the valve or the pump is backed by a fact of the document.\n"
PLAN_RULE = "PLAN-RULE: a section heading is a plain noun phrase.\n"

# The places of the TEXT.md gates on the fixture text: element -> (line, words). Every gate on TEXT.md finds them.
PLACES = {"S1.e1": (9, "A family opens a tap and wants the water to come at once"),
          "S1.e3": (15, "The pump must not lose its water when it stops"),
          "S2.1.e1": (25, "A low water cutoff stops the pump when the well runs low"),
          "S2.2.e0": (30, "The limits keep the pressure of the pump in a safe range")}
# The places of the PLAN.md gates on the fixture plan (every level approved).
PLAN_PLACES = {"S0": (9, "Lead"), "S1": (11, "When the pump runs"), "S2": (15, "Settings that protect the pump")}


def place(file: str, line: int, where: str, words: str) -> str:
    """A place as the script prints it, without its question: `TEXT.md line 9 (S1.e1) — «…»`."""
    return f"{file} line {line} ({where}) — «{words}»"


TEXT_PLACES = [place("TEXT.md", n, el, w) for el, (n, w) in PLACES.items()]
PLAN_PLACE_LINES = [place("PLAN.md", n, s, w) for s, (n, w) in PLAN_PLACES.items()]

# The fixture text with two blank lines under the title: every place moves down two lines, no word changes.
TITLE = "# A well pump in your house\n"
assert FIXTURE_TEXT.startswith(TITLE)
SHIFTED_TEXT = FIXTURE_TEXT.replace(TITLE, TITLE + "\n\n", 1)
# ... and one place (S2.1.e1) changes its words as well.
RUNS_LOW, GETS_LOW = "when the well runs low", "when the well gets low"
assert FIXTURE_TEXT.count(RUNS_LOW) == 1
CHANGED_TEXT = SHIFTED_TEXT.replace(RUNS_LOW, GETS_LOW)
MOVED_CHANGED = place("TEXT.md", 27, "S2.1.e1", "A low water cutoff stops the pump when the well gets low")
MOVED_UNCHANGED = [place("TEXT.md", n + 2, el, w) for el, (n, w) in PLACES.items() if el != "S2.1.e1"]


def judged_project(*gates_lines: str) -> Project:
    """The fixture document in a temp project with the four judge gates of the module docstring and the fixture
    GATES.md plus `gates_lines`."""
    p = Project()
    p.library({"Text": [row("pump-claims", "Claims about the pump are backed.", "on",
                            script="scripts/pump_claims.py", judge="judges/gate-pump-claims.md")],
               "Plan": [row("plan-heads", "Each section heading names its topic.", "on",
                            script="scripts/plan_heads.py", judge="judges/gate-plan-heads.md")]},
              {"scripts/pump_claims.py": text_script("claims about the pump are backed", "does the text back it?"),
               "judges/gate-pump-claims.md": PUMP_JUDGE,
               "scripts/plan_heads.py": plan_script("section headings name their topic", "does it name the topic?"),
               "judges/gate-plan-heads.md": PLAN_JUDGE})
    p.write(".gates/custom/valve_claims.py",
            text_script("claims about the valve are backed", "is it backed by a fact?"))
    p.write(".gates/custom/valve_claims.md", VALVE_RULE)
    p.write(".gates/custom/plan_words.py", plan_script("section headings are plain", "is it a plain noun phrase?"))
    p.write(".gates/custom/plan_words.md", PLAN_RULE)
    p.write("GATES.md", gates_md(*gates_lines))
    return p


# ================================================================ helpers

def run_of(folder: Path, name: str = "TEXT.md") -> dict:
    """The last hook run on `name`: {"all": [every judge id], "due": [ids due now], …}."""
    return state(folder, "due.json")[name]


def of_agent(folder: Path, ids: list[str], agent: str) -> list[str]:
    index = state(folder, "requests.json")
    return [j for j in ids if index[j]["agent"] == agent]


def judge_input(folder: Path, jid: str) -> str:
    return (folder / ".gates" / "inputs" / f"{jid}.md").read_text(encoding="utf-8")


def places_in(text: str, places: list[str]) -> list[str]:
    return [pl for pl in places if pl in text]


def answer_round(folder: Path, out: str, tmp: Path, failing: str = "", complaint: str = "") -> str:
    """Every judge and panel of a round answers, through fake transcripts the runner's `record` reads: the judge (or
    the panel member) `failing` NOT PASSED with `complaint`, every other PASSED. Returns record's line."""
    tmp.mkdir(parents=True, exist_ok=True)
    paths = []
    for k, (agent, jid, inp) in enumerate(blocks(out)):
        if agent == PANEL_AGENT:
            answer = "\n".join(f"## {m}\n" + (f"NOT PASSED\n{complaint}\n" if m == failing else "PASSED\n")
                               for m in members_in(folder, inp))
        else:
            answer = f"NOT PASSED\n{complaint}" if jid == failing else "PASSED"
        path = tmp / f"judge-{k}.jsonl"
        fake_transcript(path, f"judge_id: {jid}\ninput: {inp}", answer)
        paths.append(path)
    return run_collect("record", folder, *paths, "--timeout", "3")


def full_round(folder: Path, name: str = "TEXT.md") -> str:
    out = run_collect("next", folder, name, "--max", "500")
    assert "more after these" not in out, out.splitlines()[0]
    return out


# ================================================================ 1. one judge request per place

class OnePerPlace(unittest.TestCase):
    def check_each(self, p: Project, name: str, places: list[str]) -> None:
        """Every gate of ours on `name` has one request per place, each due, each input holding exactly one place."""
        doc = p.doc
        run = run_of(doc, name)
        for agent in OURS:
            ids = of_agent(doc, run["all"], agent)
            self.assertEqual(len(ids), len(places),
                             f"{agent} on {name}: {len(ids)} judge request(s) for {len(places)} CHECK places")
            self.assertEqual(len(set(ids)), len(places), f"{agent} on {name}: two places share one judge id")
            for j in ids:
                self.assertIn(j, run["due"], f"{agent} on {name}: a place's judge is not due on the first run")
            found = [places_in(judge_input(doc, j), places) for j in ids]
            for j, got in zip(ids, found):
                self.assertEqual(len(got), 1, f"{agent} {j}: places in its input: {got}")
            self.assertEqual(sorted(g[0] for g in found), sorted(places), f"{agent} on {name}: a place has no judge")

    def test_each_in_the_documents_gates_md_on_the_text(self):
        p = judged_project("judge_places: each")
        self.addCleanup(p.close)
        ctx = hook(p.doc / "TEXT.md")
        self.assertEqual(config_lines(ctx), [])
        self.assertIn("Script gates passed", ctx)
        self.check_each(p, "TEXT.md", TEXT_PLACES)

    def test_each_in_the_documents_gates_md_on_the_plan(self):
        p = judged_project("judge_places: each")
        self.addCleanup(p.close)
        ctx = hook(p.doc / "PLAN.md")
        self.assertEqual(config_lines(ctx), [])
        self.assertIn("Script gates passed", ctx)
        self.check_each(p, "PLAN.md", PLAN_PLACE_LINES)
        # each input names the file checked: PLAN.md
        for j in of_agent(p.doc, run_of(p.doc, "PLAN.md")["all"], PROJECT_AGENT) + \
                of_agent(p.doc, run_of(p.doc, "PLAN.md")["all"], CUSTOM_AGENT):
            inp = judge_input(p.doc, j)
            self.assertTrue(any(str(Path(v) / "PLAN.md") in inp for v in variants(p.doc)), inp)

    def test_each_in_the_projects_gates_md_and_the_documents_together_wins(self):
        p = judged_project()  # the document's GATES.md has no judge_places
        self.addCleanup(p.close)
        write_project_gates(p.root, "# Project defaults\njudge_places: each\n")
        ctx = hook(p.doc / "TEXT.md")
        self.assertEqual(config_lines(ctx), [])
        self.check_each(p, "TEXT.md", TEXT_PLACES)
        # the document's own `together` wins key by key: one judge per gate again
        p.write("GATES.md", gates_md("judge_places: together"))
        ctx = hook(p.doc / "TEXT.md")
        self.assertEqual(config_lines(ctx), [])
        for agent in OURS:
            self.assertEqual(len(of_agent(p.doc, run_of(p.doc)["all"], agent)), 1, agent)

    def test_absent_and_together_are_one_judge_per_gate_as_before_each_splits(self):
        p = judged_project()  # no key: as today
        self.addCleanup(p.close)
        for name, places in (("TEXT.md", TEXT_PLACES), ("PLAN.md", PLAN_PLACE_LINES)):
            with self.subTest(file=name):
                p.write("GATES.md", gates_md())
                hook(p.doc / name)
                absent = {}
                for agent in OURS:
                    ids = of_agent(p.doc, run_of(p.doc, name)["all"], agent)
                    self.assertEqual(len(ids), 1, f"{agent} on {name} without the key")
                    self.assertEqual(places_in(judge_input(p.doc, ids[0]), places), places,
                                     f"{agent} on {name}: the one judge does not hold every place")
                    absent[agent] = ids
                # `together`: exactly the requests of no key
                p.write("GATES.md", gates_md("judge_places: together"))
                ctx = hook(p.doc / name)
                self.assertEqual(config_lines(ctx), [])
                for agent in OURS:
                    self.assertEqual(of_agent(p.doc, run_of(p.doc, name)["all"], agent), absent[agent], agent)
                # `each`: one per place
                p.write("GATES.md", gates_md("judge_places: each"))
                hook(p.doc / name)
                for agent in OURS:
                    self.assertEqual(len(of_agent(p.doc, run_of(p.doc, name)["all"], agent)), len(places),
                                     f"{agent} on {name} with judge_places: each")

    def test_the_same_words_in_two_elements_are_two_places(self):
        p = judged_project("judge_places: each")
        self.addCleanup(p.close)
        p.write(".gates/custom/twice.py", "# TEXT.md: the pump is named the same way twice\n"
                                          "print('CHECK: TEXT.md line 9 (S1.e1) — «the pump»: named the same way?')\n"
                                          "print('CHECK: TEXT.md line 15 (S1.e3) — «the pump»: named the same way?')\n")
        p.write(".gates/custom/twice.md", "TWICE-RULE: the pump is named the same way everywhere.\n")
        hook(p.doc / "TEXT.md")
        twice = [j for j in of_agent(p.doc, run_of(p.doc)["all"], CUSTOM_AGENT)
                 if "TWICE-RULE" in judge_input(p.doc, j)]
        self.assertEqual(len(twice), 2, "two places with the same words in S1.e1 and S1.e3 are not two judges")
        self.assertEqual(sorted("(S1.e1)" in judge_input(p.doc, j) for j in twice), [False, True])

    def test_project_judges_at_end_still_holds_the_places_back(self):
        # a guard: the hold-back is out of scope, but it must keep working with judge_places: each
        p = judged_project("judge_places: each", "project_judges: at_end")
        self.addCleanup(p.close)
        p.write("TEXT.md", up_to(FIXTURE_TEXT, "S1.e3"))  # S2 not written yet
        ctx = hook(p.doc / "TEXT.md")
        self.assertEqual(config_lines(ctx), [])
        self.assertEqual(of_agent(p.doc, run_of(p.doc)["due"], PROJECT_AGENT), [])
        self.assertEqual(of_agent(p.doc, run_of(p.doc)["due"], CUSTOM_AGENT), [])
        p.write("TEXT.md", FIXTURE_TEXT)
        hook(p.doc / "TEXT.md")
        for agent in OURS:
            self.assertEqual(len(of_agent(p.doc, run_of(p.doc)["due"], agent)), len(PLACES), agent)


# ================================================================ 2. only the changed place is judged again

class OnlyTheChangedPlace(unittest.TestCase):
    def test_a_place_that_only_moved_keeps_its_verdict(self):
        p = judged_project("judge_places: each")
        self.addCleanup(p.close)
        hook(p.doc / "TEXT.md")
        pass_every_judge(p.doc)  # every judge of the first run answered PASSED
        p.write("TEXT.md", SHIFTED_TEXT)
        ctx = hook(p.doc / "TEXT.md")
        self.assertIn("Script gates passed", ctx)
        # the runner hands out no judge of ours (due.json is left as it was when nothing is due, so ask the runner)
        handed = [(a, j) for a, j, _ in blocks(full_round(p.doc)) if a in OURS]
        self.assertEqual(handed, [], "a place that only moved down two lines is judged again")
        run, verdicts = run_of(p.doc), state(p.doc, "verdicts.json")
        for agent in OURS:
            ids = of_agent(p.doc, run["all"], agent)
            self.assertEqual(len(ids), len(PLACES), f"{agent}: {len(ids)} judge(s) for {len(PLACES)} places")
            for j in ids:
                self.assertEqual(verdicts.get(j, {}).get("verdict"), "PASSED", f"{agent} {j} lost its verdict")

    def test_end_to_end_only_the_changed_place_is_judged_again_at_its_current_line(self):
        p = judged_project("judge_places: each")
        self.addCleanup(p.close)
        doc, text = p.doc, p.doc / "TEXT.md"

        # first write: every place of both gates is its own judge, all due; the runner hands them all out
        ctx = hook(text)
        self.assertIn("START ONE AGENT NOW", ctx)
        out = full_round(doc)
        handed = [(a, j) for a, j, _ in blocks(out)]
        for agent in OURS:
            self.assertEqual(len([j for a, j in handed if a == agent]), len(PLACES), f"{agent} in the first round")
        n = len(handed)
        self.assertEqual(answer_round(doc, out, p.root / "round-1"), f"recorded {n} of {n}: PASSED {n}")
        self.assertEqual(run_collect("report", doc, "TEXT.md"), "PASSED")

        # the same text again: nothing is due
        self.assertNotIn("START ONE AGENT", hook(text))

        # second write: every place moved two lines down, S2.1.e1 also changed its words
        p.write("TEXT.md", CHANGED_TEXT)
        ctx = hook(text)
        self.assertIn("Script gates passed", ctx)
        self.assertIn("START ONE AGENT NOW", ctx)
        run, verdicts = run_of(doc), state(doc, "verdicts.json")
        for agent in OURS:
            due = of_agent(doc, run["due"], agent)
            self.assertEqual(len(due), 1, f"{agent}: {len(due)} place judge(s) due after one place changed")
            inp = judge_input(doc, due[0])
            self.assertIn(MOVED_CHANGED, inp, f"{agent}: the due judge's input does not show the changed place "
                                              "at its current line")
            self.assertNotIn("line 25 (S2.1.e1)", inp)
            self.assertEqual(places_in(inp, MOVED_UNCHANGED), [], f"{agent}: the due judge holds other places")
            rest = [j for j in of_agent(doc, run["all"], agent) if j != due[0]]
            self.assertEqual(len(rest), len(PLACES) - 1, agent)
            for j in rest:
                self.assertEqual(verdicts.get(j, {}).get("verdict"), "PASSED", f"{agent} {j}: a moved place lost "
                                                                                "its verdict")

        # the runner's next round hands out those two place judges and no other judge of ours
        out = full_round(doc)
        ours = sorted(j for a, j, _ in blocks(out) if a in OURS)
        self.assertEqual(ours, sorted(j for agent in OURS for j in of_agent(doc, run["due"], agent)))


# ================================================================ 3. what a place's judge gets

class InputOfAPlace(unittest.TestCase):
    def setUp(self):
        self.p = judged_project("judge_places: each")
        self.addCleanup(self.p.close)
        hook(self.p.doc / "TEXT.md")
        self.run = run_of(self.p.doc)

    def one_place(self, inp: str) -> None:
        got = places_in(inp, TEXT_PLACES)
        self.assertEqual(len(got), 1, f"places in one input: {got}")

    def test_a_project_gates_place_has_its_prompt_where_things_are_the_file_and_its_place(self):
        doc = self.p.doc
        lib = self.p.root / ".unslopable" / "gates"
        ids = of_agent(doc, self.run["all"], PROJECT_AGENT)
        self.assertEqual(len(ids), len(PLACES))
        for j in ids:
            inp = judge_input(doc, j)
            self.assertIn("PUMP-JUDGE-PROMPT: decide whether the text backs the claim about the pump", inp)
            self.assertNotIn("FRONTMATTER-MUST-BE-STRIPPED", inp)
            self.assertNotIn("{folder}", inp)
            self.assertNotIn("{library}", inp)
            self.assertTrue(any(f"The document is in {v};" in inp for v in variants(doc)), inp)
            self.assertTrue(any(f"notes on pumps are in {v}/data" in inp for v in variants(lib)), inp)
            # where things are, besides what the prompt itself says: the document folder and the library
            rest = "\n".join(ln for ln in inp.splitlines() if "The document is in" not in ln)
            self.assertTrue(any(v in rest for v in variants(lib)), "no library path outside the prompt: " + inp)
            self.assertTrue(any(v in rest for v in variants(doc)), "no document folder outside the prompt: " + inp)
            self.assertTrue(any(str(Path(v) / "TEXT.md") in inp for v in variants(doc)), "no file checked: " + inp)
            self.one_place(inp)

    def test_a_document_gates_place_has_its_rule_the_file_and_its_place(self):
        doc = self.p.doc
        ids = of_agent(doc, self.run["all"], CUSTOM_AGENT)
        self.assertEqual(len(ids), len(PLACES))
        for j in ids:
            inp = judge_input(doc, j)
            self.assertIn("VALVE-RULE: a claim about the valve or the pump is backed", inp)
            self.assertTrue(any(str(Path(v) / "TEXT.md") in inp for v in variants(doc)), "no file checked: " + inp)
            self.assertIn("is it backed by a fact?", inp)  # the place's question, as the script printed it
            self.one_place(inp)


# ================================================================ 4. an unknown value

class UnknownValue(unittest.TestCase):
    def bad_value_fails(self, p: Project, name: str, source_ok) -> None:
        ctx = hook(p.doc / name)
        self.assertTrue("SCRIPT GATES — NOT PASSED" in ctx, f"`judge_places: sometimes` is no script failure on {name}")
        self.assertTrue("START ONE AGENT" not in ctx, f"judges started on {name} despite `judge_places: sometimes`")
        lines = [ln for ln in config_lines(ctx) if "judge_places" in ln]
        self.assertTrue(lines, f"no [config] line names `judge_places` on {name}:\n" + "\n".join(config_lines(ctx)))
        for ln in lines:
            self.assertIn("each", ln)
            self.assertIn("together", ln)
            self.assertTrue(source_ok(ln), f"the line does not name the file the value came from: {ln}")

    def test_in_the_documents_gates_md_on_the_text_and_the_plan(self):
        p = judged_project()
        self.addCleanup(p.close)
        for good in ("judge_places: each", "judge_places: together"):  # control: both values are fine
            p.write("GATES.md", gates_md(good))
            self.assertEqual(config_lines(hook(p.doc / "TEXT.md")), [], good)
        p.write("GATES.md", gates_md("judge_places: sometimes"))
        for name in ("TEXT.md", "PLAN.md"):
            with self.subTest(file=name):
                self.bad_value_fails(p, name, lambda ln: "GATES.md" in ln and ".unslopable" not in ln)

    def test_in_the_projects_gates_md_names_that_file(self):
        p = judged_project()
        self.addCleanup(p.close)
        proj = write_project_gates(p.root, "judge_places: sometimes\n")
        for name in ("TEXT.md", "PLAN.md"):
            with self.subTest(file=name):
                self.bad_value_fails(p, name, lambda ln: any(v in ln for v in variants(proj)))

    def test_judge_settings_knows_the_key(self):
        self.assertEqual(judge_settings.problems({"judge_places": "each"}), [])
        self.assertEqual(judge_settings.problems({"judge_places": "together"}), [])
        probs = judge_settings.problems({"judge_places": "sometimes"})
        self.assertEqual([k for k, _ in probs], ["judge_places"])
        self.assertIn("each", probs[0][1])
        self.assertIn("together", probs[0][1])
        self.assertEqual(judge_settings.setting({"judge_places": "each"}, "judge_places"), "each")
        self.assertEqual(judge_settings.setting({"judge_places": "together"}, "judge_places"), "together")
        self.assertEqual(judge_settings.setting({}, "judge_places"), "")


# ================================================================ 5. the judge loop

COMPLAINT = "- «The pump must not lose its water» — S1.e3 — PLACE-POINT: no fact backs this claim"


class JudgeLoop(unittest.TestCase):
    def test_next_record_report_with_one_failed_place(self):
        p = judged_project("judge_places: each")
        self.addCleanup(p.close)
        doc = p.doc
        hook(doc / "TEXT.md")
        out = full_round(doc)
        bl = blocks(out)
        inputs = doc / ".gates" / "inputs"
        mine = {agent: [(j, i) for a, j, i in bl if a == agent] for agent in OURS}
        for agent in OURS:
            self.assertEqual(len(mine[agent]), len(PLACES), f"{agent}: place judges handed out by next")
            for j, i in mine[agent]:
                self.assertEqual(os.path.realpath(i), os.path.realpath(inputs / f"{j}.md"))
        # the project gate's S1.e3 place fails, everything else passes
        failing = [j for j, _ in mine[PROJECT_AGENT] if PLACES["S1.e3"][1] in judge_input(doc, j)]
        self.assertEqual(len(failing), 1)
        n = len(bl)
        self.assertEqual(answer_round(doc, out, p.root / "round", failing[0], COMPLAINT),
                         f"recorded {n} of {n}: NOT PASSED 1, PASSED {n - 1}")
        v = state(doc, "verdicts.json")
        self.assertEqual(v[failing[0]]["verdict"], "NOT PASSED")
        for j, _ in mine[PROJECT_AGENT] + mine[CUSTOM_AGENT]:
            if j != failing[0]:
                self.assertEqual(v[j]["verdict"], "PASSED", j)
        line = run_collect("report", doc, "TEXT.md")
        self.assertTrue(line.startswith("NOT PASSED — 1 place, details in "), line)
        rep = Path(line.split("details in ", 1)[1]).read_text(encoding="utf-8")
        self.assertIn("PLACE-POINT: no fact backs this claim", rep)
        self.assertIn("pump-claims", rep)
        # a later write of the text judges the failing place again, and only it: its judge reads the file around it
        ctx = hook(doc / "TEXT.md")
        self.assertIn("START ONE AGENT", ctx)
        self.assertEqual(run_of(doc)["due"], failing)

    def test_a_panel_holds_several_places_of_one_gate_and_records_each(self):
        p = judged_project("judges: panel", "judge_places: each")
        self.addCleanup(p.close)
        doc = p.doc
        ctx = hook(doc / "TEXT.md")
        self.assertEqual(config_lines(ctx), [])
        index = state(doc, "requests.json")
        due = run_of(doc)["due"]
        mine = [j for j in due if index[j]["agent"] in OURS]
        self.assertEqual(len(mine), 2 * len(PLACES), "place judges due")
        out = full_round(doc)
        panels = [(pid, inp, members_in(doc, inp)) for a, pid, inp in blocks(out) if a == PANEL_AGENT]
        self.assertTrue(panels, out[:800])
        # every place judge is handed out exactly once, alone or in one panel
        served = [j for _, _, ms in panels for j in ms] + [j for a, j, _ in blocks(out) if a != PANEL_AGENT]
        self.assertEqual(sorted(j for j in served if j in mine), sorted(mine))
        # a panel with two places of the same gate
        pairs = []
        for _, _, ms in panels:
            for agent in OURS:
                same = [m for m in ms if index[m]["agent"] == agent]
                if len(same) >= 2:
                    pairs.append(same[:2])
        self.assertTrue(pairs, "no panel holds two places of one gate")
        failing, sibling = pairs[0]
        n = len(due)
        self.assertEqual(answer_round(doc, out, p.root / "round", failing, COMPLAINT),
                         f"recorded {n} of {n}: NOT PASSED 1, PASSED {n - 1}")
        v = state(doc, "verdicts.json")
        self.assertEqual(v[failing]["verdict"], "NOT PASSED")
        self.assertIn("PLACE-POINT", v[failing]["text"])
        self.assertEqual(v[sibling]["verdict"], "PASSED")
        self.assertNotIn("PLACE-POINT", v[sibling]["text"])
        line = run_collect("report", doc, "TEXT.md")
        self.assertTrue(line.startswith("NOT PASSED — 1 place, details in "), line)


# ================================================================ 6. edge cases

class PlaceEdgeCases(unittest.TestCase):
    """Places with the same words told apart by their line, figures, a place that did not pass, and the judges'
    ids without the key."""

    def test_the_same_words_at_two_lines_with_no_element_are_two_judges(self):
        import judge_gates
        places = ["TEXT.md line 12 — «Pompa Ciepła»: is the name written right here?",
                  "TEXT.md line 40 — «Pompa Ciepła»: is the name written right here?",
                  "TEXT.md line 77 — «Pompa Ciepła»: is the name written right here?"]
        reqs = judge_settings.place_requests({"judge_places": "each"}, judge_gates.JudgeRequest, "custom",
                                             "TEXT.md · names", "## The rule\n\nR\n\n", places + places[:1])
        self.assertEqual(len(reqs), 3, "each line is its own place; only a line printed twice is one judge")
        for pl, r in zip(places, reqs):
            self.assertIn(pl, r.input)
        # a lone place is still kept by its words: moved, it keeps its id
        one = judge_settings.place_requests({"judge_places": "each"}, judge_gates.JudgeRequest, "custom", "u", "h\n",
                                            ["TEXT.md line 12 (S1.e1) — «x»"])[0]
        moved = judge_settings.place_requests({"judge_places": "each"}, judge_gates.JudgeRequest, "custom", "u",
                                              "h\n", ["TEXT.md line 19 (S1.e1) — «x»"])[0]
        self.assertEqual(one.id, moved.id)

    def test_a_documents_own_figure_gate_judges_each_place(self):
        import tempfile
        import figure_gates
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            c = folder / ".gates" / "custom"
            c.mkdir(parents=True)
            (c / "legend.py").write_text("# figures/*.svg: the legend is readable\n"
                                         "print('CHECK: the legend — may be too small')\n"
                                         "print('CHECK: the title — may be too small')\n", encoding="utf-8")
            (c / "legend.md").write_text("Text in a figure is readable as printed.", encoding="utf-8")
            _, together = figure_gates.custom_figure_gates(folder, "figures/a.svg")
            _, again = figure_gates.custom_figure_gates(folder, "figures/a.svg", {"judge_places": "together"})
            _, each = figure_gates.custom_figure_gates(folder, "figures/a.svg", {"judge_places": "each"})
        self.assertEqual(len(together), 1)
        self.assertEqual([r.id for r in again], [r.id for r in together])
        self.assertEqual(len(each), 2)
        self.assertEqual([("- the legend —" in r.input, "- the title —" in r.input) for r in each],
                         [(True, False), (False, True)])

    def test_a_failing_place_that_only_moved_is_judged_again_at_its_current_line(self):
        p = judged_project("judge_places: each")
        self.addCleanup(p.close)
        doc, text = p.doc, p.doc / "TEXT.md"
        hook(text)
        out = full_round(doc)
        failing = next(j for a, j, inp in blocks(out) if a == CUSTOM_AGENT and "(S1.e3)" in judge_input(doc, j))
        answer_round(doc, out, p.root / "round-1", failing=failing, complaint="- «The pump» — S1.e3 — not backed")
        p.write("TEXT.md", SHIFTED_TEXT)
        self.assertIn("START ONE AGENT", hook(text))
        self.assertEqual(run_of(doc)["due"], [failing])
        self.assertIn("line 17 (S1.e3)", judge_input(doc, failing))
        self.assertIn("line 17 (S1.e3)", state(doc, "requests.json")[failing]["unit"])
        out = full_round(doc)
        self.assertEqual([j for _, j, _ in blocks(out)], [failing])
        answer_round(doc, out, p.root / "round-2", failing=failing, complaint="- «The pump» — S1.e3 — not backed")
        report = run_collect("report", doc, "TEXT.md")
        body = Path(report.rsplit("details in ", 1)[1]).read_text(encoding="utf-8")
        self.assertIn("line 17 (S1.e3)", body)
        self.assertNotIn("line 15 (S1.e3)", body)

    def test_without_the_key_a_failing_gate_with_the_same_input_stands_as_before(self):
        p = judged_project()
        self.addCleanup(p.close)
        doc, text = p.doc, p.doc / "TEXT.md"
        hook(text)
        out = full_round(doc)
        failing = next(j for a, j, _ in blocks(out) if a == PROJECT_AGENT)
        answer_round(doc, out, p.root / "round-1", failing=failing, complaint=COMPLAINT)
        before = judge_input(doc, failing)
        ctx = hook(text)
        self.assertNotIn("START ONE AGENT", ctx)
        self.assertIn("JUDGE GATES — NOT PASSED", ctx)
        self.assertEqual(state(doc, "verdicts.json")[failing]["verdict"], "NOT PASSED")
        self.assertEqual(judge_input(doc, failing), before)

    def test_without_the_key_the_judge_ids_are_the_ones_before_it(self):
        """Without the key, a gate's one judge has, byte for byte, the input it had before `judge_places` existed, so
        the verdicts recorded before it stay valid."""
        import judge_gates
        from project_gates import judge_prompt
        p = judged_project()
        self.addCleanup(p.close)
        doc, lib = p.doc, p.root / ".unslopable" / "gates"
        hook(doc / "TEXT.md")
        judge, rule = lib / "judges" / "gate-pump-claims.md", doc / ".gates" / "custom" / "valve_claims.md"
        checked = f"## The file checked (read it for the context of each place)\n\n{doc / 'TEXT.md'}\n\n"
        project = judge_gates.JudgeRequest(
            "pump-claims", "TEXT.md · pump-claims",
            f"## The judge's prompt of this gate (from {judge})\n\n{judge_prompt(judge, doc, lib)}\n\n"
            f"## Where things are\n\n- the document folder: {doc}\n- the project's gate library: {lib}\n\n"
            + checked + "## The places a script found\n\n"
            + "".join(f"- {pl}: does the text back it?\n" for pl in TEXT_PLACES), agent_type=PROJECT_AGENT)
        custom = judge_gates.JudgeRequest(
            "custom", "TEXT.md · valve_claims",
            f"## The rule of this gate (from {rule})\n\n{VALVE_RULE.strip()}\n\n" + checked
            + "## The places a script found\n\n" + "".join(f"- {pl}: is it backed by a fact?\n" for pl in TEXT_PLACES))
        index = state(doc, "requests.json")
        self.assertIn(project.id, index)
        self.assertIn(custom.id, index)

    def test_through_the_figure_hook_a_project_and_a_document_gate_judge_each_place(self):
        p = Project()
        self.addCleanup(p.close)
        p.library({"Figures": [row("fig-judged", "Labels in a figure are large enough.", "on",
                                   script="scripts/fig_judged.py", judge="judges/gate-fig-judged.md")]},
                  {"scripts/fig_judged.py": FIGURE_PLACES_PY, "judges/gate-fig-judged.md": "Fail a label too small.\n"})
        p.write(".gates/custom/legend.py", FIGURE_PLACES_PY)
        p.write(".gates/custom/legend.md", "Text in a figure is readable as printed.")
        p.write("GATES.md", gates_md("judge_places: each"))
        fig = p.write("figures/S1.e2.svg", svg("pressure switch"))
        ctx = hook(fig)
        self.assertNotIn("SCRIPT GATES — NOT PASSED", ctx)
        index = state(p.doc, "requests.json")
        due = run_of(p.doc, "figures/S1.e2.svg")["due"]
        for agent in OURS:
            mine = [j for j in due if index[j]["agent"] == agent]
            self.assertEqual(len(mine), 2, f"{agent}: one judge per place of the figure")
            self.assertEqual(sorted(("- the legend —" in judge_input(p.doc, j), "- the title —" in judge_input(p.doc, j))
                                    for j in mine), [(False, True), (True, False)])
            for j in mine:
                self.assertEqual(Path(index[j]["file"]).resolve(), fig.resolve())


if __name__ == "__main__":
    unittest.main()
