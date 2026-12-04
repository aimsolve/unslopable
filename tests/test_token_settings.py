"""Tests of the token settings of the judge gates: settings in GATES.md (and project-wide defaults for them) that cut
what the judges cost — judges packed into panels, the model of the judges and of the gate runner, the project's own
judges held back until the text is complete.

Everything is driven from the outside, as in tests/test_project_gates.py: `docs.load` for the config, the gate hook
`hooks/gate_run.py` fed a recorded PostToolUse Write, and the gate runner's script `hooks/collect_judges.py`
(next / record / report) fed fake judge transcripts.

The documents are copies of the fixture `tests/fixtures/doc` with a Polish brief (the English-only spaCy gates do not
run, so no uv is needed). DATED_TEXT is the fixture text with one date in it: its run has one `gate-date-weekday`
judge, whose agent has the tools Read and Bash, so it may never sit in a panel. CLAUDE_PROJECT_DIR is removed from
every run, so the developer's own environment never leaks a project setting in.

  SKIP_SPACY=1 python3 -m unittest tests.test_token_settings -v

The cases, by the "done when" condition they serve:
  1. ProjectDefaults   `.unslopable/GATES.md` in the document folder or above (nearest wins) gives defaults for
                       doc.config; the document's GATES.md wins key by key; no such file, no change; the defaults
                       reach the hook and the runner
  2. Panels            `judges: panel`: `next` lists panels of at most 8 members (one `unslopable:gate-panel` line,
                       its own input with every member's id, gate, rule and input); a judge with tools other than
                       Read stays alone; `--max` caps the agents of a round; without the key, `next` is as today
  3. PanelRecord       `record` on a panel's transcript records each member's verdict under the member's id, the
                       report lists a failed member under its own gate and unit, a member missing from the answer is
                       served again (two tries per run), counts are per member
  4. PanelAgent        gates/judges/gate-panel.md (name gate-panel, tools Read) is in the plugin's agents
  5. JudgeModel        `judge_model:` adds `model "<m>"` to every agent line of `next`; absent, no model
  6. RunnerModel       `runner_model:` adds `model "<m>"` to the hook's START ONE AGENT NOW block; absent, as today
  7. ProjectJudgesAtEnd `project_judges: at_end`: no judge of the project library or of the document's own gates is
                       due while the text is not complete (their scripts still run); due once it is
  8. UnknownValues     an unknown value of any of these keys is a `config` script failure naming the key and the
                       allowed values
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    from tests.test_gates import COLLECT, ROOT, Folder, fake_transcript, fixture_plan, polish_brief, svg, up_to
    from tests.test_project_gates import (FIXTURE_GATES, FIXTURE_TEXT, JUDGE_BLOCK, KITCHEN_TEXT, Project,
                                          config_lines, hook, row, run_collect)
except ImportError:
    from test_gates import COLLECT, ROOT, Folder, fake_transcript, fixture_plan, polish_brief, svg, up_to
    from test_project_gates import (FIXTURE_GATES, FIXTURE_TEXT, JUDGE_BLOCK, KITCHEN_TEXT, Project,  # noqa: F401
                                    config_lines, hook, row, run_collect)

import docs  # noqa: E402  (gates/lib is on sys.path through test_gates)

PANEL_AGENT = "unslopable:gate-panel"
WEEKDAY_AGENT = "unslopable:gate-date-weekday"
PROJECT_AGENT = "unslopable:gate-project"
CUSTOM_AGENT = "unslopable:gate-custom"
PANEL_ID = re.compile(r"panel-[0-9a-f]{12}")
MODELS = ("opus", "sonnet", "haiku")

# the fixture text with one date: its run has exactly one judge whose agent has a tool besides Read
NO_DATE = "Some settings keep the pump safe from damage."
DATED = "Since 2 March 2026 some settings keep the pump safe."
assert NO_DATE in FIXTURE_TEXT
DATED_TEXT = FIXTURE_TEXT.replace(NO_DATE, DATED)


# ================================================================ helpers

def gates_md(*extra: str) -> str:
    """The fixture GATES.md with `extra` lines added at the end."""
    return FIXTURE_GATES.rstrip("\n") + "\n" + "".join(e + "\n" for e in extra)


def set_gates(folder: Path, *extra: str) -> None:
    (folder / "GATES.md").write_text(gates_md(*extra), encoding="utf-8")


def dated_folder(*extra: str) -> Folder:
    """The fixture document with a Polish brief, DATED_TEXT and the fixture GATES.md plus `extra` lines."""
    return Folder(**{"BRIEF.md": polish_brief(), "TEXT.md": DATED_TEXT, "GATES.md": gates_md(*extra)})


def state(folder: Path, name: str) -> dict:
    p = folder / ".gates" / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def due_ids(folder: Path, name: str = "TEXT.md") -> list[str]:
    """The judges the last hook run on `name` made due now."""
    return state(folder, "due.json")[name]["due"]


def all_ids(folder: Path, name: str = "TEXT.md") -> list[str]:
    """Every judge of the last hook run on `name`."""
    return state(folder, "due.json")[name]["all"]


def due_agents(folder: Path, name: str = "TEXT.md") -> list[str]:
    index = state(folder, "requests.json")
    return sorted(index[j]["agent"] for j in due_ids(folder, name))


def full_round(folder: Path, name: str = "TEXT.md") -> str:
    """One round of `next` with no cap that matters: every open judge is in it."""
    return run_collect("next", folder, name, "--max", "500")


def agent_lines(out: str) -> list[str]:
    """The lines of a round that name an agent to start."""
    return [ln for ln in out.splitlines() if 'subagent_type "' in ln]


def blocks(out: str) -> list[tuple[str, str, str]]:
    """Every agent of a round: (subagent_type, judge_id, input path)."""
    return JUDGE_BLOCK.findall(out)


def members_in(folder: Path, panel_input: str, name: str = "TEXT.md") -> list[str]:
    """The judges of the last run on `name` whose id the panel's input file names: the panel's members."""
    text = Path(panel_input).read_text(encoding="utf-8")
    return [j for j in all_ids(folder, name) if j in text]


def served(folder: Path, out: str, name: str = "TEXT.md") -> list[str]:
    """Every judge a round hands out: the lone judges and the members of every panel (duplicates kept)."""
    ids = []
    for agent, jid, inp in blocks(out):
        ids += members_in(folder, inp, name) if agent == PANEL_AGENT else [jid]
    return ids


def rule_lines(agent: str) -> list[str]:
    """The rule of a judge: the non-empty lines of its agent file after `## The gate`."""
    text = (ROOT / "gates" / "judges" / (agent.split(":", 1)[1] + ".md")).read_text(encoding="utf-8")
    assert "\n## The gate" in text, agent
    return [ln.strip() for ln in text.split("\n## The gate", 1)[1].splitlines()[1:] if ln.strip()]


def input_lines(folder: Path, jid: str) -> list[str]:
    """A lone judge's own input: the non-empty, non-heading lines of `.gates/inputs/<id>.md`."""
    text = (folder / ".gates" / "inputs" / f"{jid}.md").read_text(encoding="utf-8")
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def runner_block(ctx: str) -> str:
    """The hook's START ONE AGENT NOW block, up to the report step that follows it."""
    assert "START ONE AGENT NOW" in ctx, ctx[:600]
    block = ctx[ctx.index("START ONE AGENT NOW"):]
    return block.split("On NOT PASSED, read the report", 1)[0]


def no_project_dir():
    """os.environ without CLAUDE_PROJECT_DIR, for in-process docs.load."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    return mock.patch.dict(os.environ, env, clear=True)


def write_project_gates(where: Path, body: str) -> Path:
    p = where / ".unslopable" / "GATES.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")
    return p


# ================================================================ 1. project-wide defaults

class ProjectDefaults(unittest.TestCase):
    def setUp(self):
        self.p = Project()  # the document at <root>/articles/doc

    def tearDown(self):
        self.p.close()

    def config(self) -> dict:
        with no_project_dir():
            return docs.load(self.p.doc).config

    def test_no_project_file_leaves_the_config_as_it_was(self):
        self.assertEqual(self.config(), docs.read_config(FIXTURE_GATES))
        # with one, the same document gets its defaults
        write_project_gates(self.p.root, "# Project defaults\njudges: panel\n")
        self.assertEqual(self.config().get("judges"), "panel")

    def test_the_documents_gates_md_wins_key_by_key(self):
        write_project_gates(self.p.root, "sentence_max_words: 99\njudges: panel\nheading_max_words: 3\n")
        cfg = self.config()
        own = docs.read_config(FIXTURE_GATES)
        self.assertEqual(cfg.get("judges"), "panel")                  # only the project file has it
        self.assertEqual(cfg.get("sentence_max_words"), own["sentence_max_words"])  # both have it: the document's
        self.assertEqual(cfg.get("heading_max_words"), own["heading_max_words"])
        for k, v in own.items():
            self.assertEqual(cfg.get(k), v, k)

    def test_a_document_with_no_gates_md_gets_the_defaults(self):
        (self.p.doc / "GATES.md").unlink()
        write_project_gates(self.p.root, "judges: panel\njudge_model: opus\n")
        cfg = self.config()
        self.assertEqual(cfg.get("judges"), "panel")
        self.assertEqual(cfg.get("judge_model"), "opus")

    def test_the_nearest_project_file_wins(self):
        write_project_gates(self.p.root, "judge_model: opus\n")
        self.assertEqual(self.config().get("judge_model"), "opus")
        write_project_gates(self.p.root / "articles", "judge_model: sonnet\n")
        self.assertEqual(self.config().get("judge_model"), "sonnet")
        write_project_gates(self.p.doc, "judge_model: haiku\n")  # the document folder itself counts
        self.assertEqual(self.config().get("judge_model"), "haiku")

    def test_a_dot_unslopable_folder_without_gates_md_is_passed_over(self):
        # a gate library nearer to the document, with no GATES.md of its own: the defaults come from further up
        lib = self.p.root / "articles" / ".unslopable" / "gates"
        lib.mkdir(parents=True)
        (lib / "library.md").write_text("# Gate library\n", encoding="utf-8")
        write_project_gates(self.p.root, "judge_model: opus\n")
        self.assertEqual(self.config().get("judge_model"), "opus")

    def test_the_defaults_reach_the_hook_and_the_runner(self):
        write_project_gates(self.p.root, "judges: panel\njudge_model: opus\nrunner_model: sonnet\n")
        self.p.write("GATES.md", gates_md("judge_model: haiku"))  # the document's own value wins
        ctx = hook(self.p.doc / "TEXT.md")
        self.assertEqual(config_lines(ctx), [])
        self.assertTrue('model "sonnet"' in runner_block(ctx), "runner_model of the project file did not reach the hook")
        out = full_round(self.p.doc)
        self.assertIn(PANEL_AGENT, [a for a, _, _ in blocks(out)], out[:600])  # judges: panel from the project file
        for ln in agent_lines(out):
            self.assertIn('model "haiku"', ln)
        self.assertNotIn('model "opus"', out)


# ================================================================ 2. panels

class Panels(unittest.TestCase):
    def test_without_the_key_next_is_as_today_and_with_it_the_judges_go_in_panels(self):
        f = dated_folder()
        try:
            # control: no `judges:` key, the round is exactly today's
            hook(f.path / "TEXT.md")
            due = due_ids(f.path)
            index = state(f.path, "requests.json")
            out = full_round(f.path)
            inputs = f.path / ".gates" / "inputs"
            expected = (f"ROUND: {len(due)} judges. Start them all in one message:\n" + "".join(
                f"{k}. subagent_type \"{index[j]['agent']}\", description \"gate {index[j]['gate']}\", prompt (these "
                f"two lines):\n   judge_id: {j}\n   input: {inputs / (j + '.md')}\n" for k, j in enumerate(due, 1)))
            self.assertEqual(out, expected.strip())

            # judges: panel
            set_gates(f.path, "judges: panel")
            ctx = hook(f.path / "TEXT.md")
            self.assertEqual(config_lines(ctx), [])
            due = due_ids(f.path)
            index = state(f.path, "requests.json")
            self.assertIn(WEEKDAY_AGENT, [index[j]["agent"] for j in due])  # the date gives a Bash judge
            out = full_round(f.path)
            lines, bl = agent_lines(out), blocks(out)
            self.assertEqual(len(lines), len(bl), out)  # every agent line is followed by its two prompt lines
            panels = [(jid, inp) for a, jid, inp in bl if a == PANEL_AGENT]
            self.assertTrue(panels, out[:800])
            self.assertLess(len(lines), len(due), "the judges were not packed: as many agents as judges")
            self.assertEqual(len({jid for jid, _ in panels}), len(panels), "a panel listed twice")

            in_panels = []
            for pid, inp in panels:
                self.assertRegex(pid, rf"^{PANEL_ID.pattern}$")
                self.assertEqual(os.path.realpath(inp),
                                 os.path.realpath(f.path / ".gates" / "inputs" / f"{pid}.md"))
                self.assertTrue(Path(inp).is_file(), inp)
                members = members_in(f.path, inp)
                self.assertGreaterEqual(len(members), 1, pid)
                self.assertLessEqual(len(members), 8, (pid, len(members)))
                in_panels += members
            self.assertTrue(any(len(members_in(f.path, inp)) > 1 for _, inp in panels), "no panel has two members")

            # the Bash judge stands alone, listed as today
            alone = [(a, jid, inp) for a, jid, inp in bl if a != PANEL_AGENT]
            weekday = [j for j in due if index[j]["agent"] == WEEKDAY_AGENT]
            self.assertEqual([(jid, os.path.realpath(inp)) for a, jid, inp in alone if a == WEEKDAY_AGENT],
                             [(weekday[0], os.path.realpath(f.path / ".gates" / "inputs" / f"{weekday[0]}.md"))])
            self.assertTrue(any(WEEKDAY_AGENT in ln and 'description "gate date-weekday"' in ln for ln in lines))
            self.assertNotIn(weekday[0], in_panels)
            for _, inp in panels:
                self.assertNotIn(weekday[0], Path(inp).read_text(encoding="utf-8"))

            # every due judge is handed out exactly once: alone or in one panel
            self.assertEqual(sorted(in_panels + [jid for _, jid, _ in alone]), sorted(due))
        finally:
            f.close()

    def test_a_panel_input_holds_each_members_id_gate_rule_and_input(self):
        f = dated_folder("judges: panel")
        try:
            hook(f.path / "TEXT.md")
            index = state(f.path, "requests.json")
            panels = [(jid, inp) for a, jid, inp in blocks(full_round(f.path)) if a == PANEL_AGENT]
            self.assertTrue(panels)
            checked = 0
            for pid, inp in panels:
                text = Path(inp).read_text(encoding="utf-8")
                members = members_in(f.path, inp)
                without_ids = text
                for m in members:
                    without_ids = without_ids.replace(m, "")
                for m in members:
                    meta = index[m]
                    self.assertIn(meta["gate"], without_ids, (pid, m, "the member's gate name"))
                    for ln in rule_lines(meta["agent"]):
                        self.assertIn(ln, text, (pid, m, "a line of the gate's rule"))
                    for ln in input_lines(f.path, m):
                        self.assertIn(ln, text, (pid, m, "a line of the member's input"))
                    checked += 1
            self.assertGreater(checked, 1)
        finally:
            f.close()

    def test_max_caps_the_agents_of_a_round(self):
        f = dated_folder("judges: panel")
        try:
            hook(f.path / "TEXT.md")
            due = set(due_ids(f.path))
            first = run_collect("next", f.path, "TEXT.md", "--max", "3")
            self.assertEqual(len(agent_lines(first)), 3, first)
            self.assertIn(PANEL_AGENT, [a for a, _, _ in blocks(first)])
            seen: list[str] = []
            out, rounds = first, 0
            while out != "NONE" and rounds < 40:
                self.assertLessEqual(len(agent_lines(out)), 3, out)
                got = served(f.path, out)
                seen += got
                # the runner records the round's verdicts before it asks for the next round
                v = state(f.path, "verdicts.json")
                v.update({j: {"verdict": "PASSED", "text": "PASSED"} for j in got})
                (f.path / ".gates" / "verdicts.json").write_text(json.dumps(v), encoding="utf-8")
                out = run_collect("next", f.path, "TEXT.md", "--max", "3")
                rounds += 1
            self.assertEqual(out, "NONE")
            self.assertEqual(sorted(seen), sorted(due))  # each judge once, over the rounds
        finally:
            f.close()


# ================================================================ 3. recording a panel's answer

class PanelRecord(unittest.TestCase):
    def setUp(self):
        self.f = dated_folder("judges: panel")
        self.addCleanup(self.f.close)

    def first_round(self) -> None:
        """The hook runs, the runner takes one round; the largest panel of it is the one the judge answers for."""
        hook(self.f.path / "TEXT.md")
        self.index = state(self.f.path, "requests.json")
        self.out = full_round(self.f.path)
        panels = [(jid, inp, members_in(self.f.path, inp)) for a, jid, inp in blocks(self.out) if a == PANEL_AGENT]
        self.assertTrue(panels, "no panel in the round:\n" + self.out[:800])
        self.pid, self.pinput, self.members = max(panels, key=lambda p: len(p[2]))
        self.assertGreaterEqual(len(self.members), 2, "no panel with two members to record")

    def answer(self, members: list[str], failing: str | None = None) -> str:
        """A panel's answer: one block per member, `## <member judge_id>` then its verdict."""
        return "\n".join(f"## {m}\n" + ("NOT PASSED\n- «at once» — S1.e1 — PANEL-POINT-ONE\n" if m == failing
                                        else "PASSED\n") for m in members)

    def test_each_member_is_recorded_and_reported_as_a_lone_judge(self):
        self.first_round()
        folder, members, k = self.f.path, self.members, len(self.members)
        failing = members[1]
        weekday = [(jid, inp) for a, jid, inp in blocks(self.out) if a == WEEKDAY_AGENT]
        self.assertEqual(len(weekday), 1)
        t = Path(self.f.tmp)
        fake_transcript(t / "panel.jsonl", f"judge_id: {self.pid}\ninput: {self.pinput}",
                        self.answer(members, failing))
        fake_transcript(t / "weekday.jsonl", f"judge_id: {weekday[0][0]}\ninput: {weekday[0][1]}", "PASSED")
        out = run_collect("record", folder, t / "panel.jsonl", t / "weekday.jsonl", "--timeout", "3")
        self.assertEqual(out, f"recorded {k + 1} of {k + 1}: NOT PASSED 1, PASSED {k}")

        v = state(folder, "verdicts.json")
        for m in members:
            self.assertIn(m, v, m)
            self.assertEqual(v[m]["verdict"], "NOT PASSED" if m == failing else "PASSED", m)
            self.assertEqual(v[m]["gate"], self.index[m]["gate"], m)
            self.assertEqual(v[m]["unit"], self.index[m]["unit"], m)
        self.assertIn("PANEL-POINT-ONE", v[failing]["text"])
        for m in members:
            self.assertNotIn(m, v[failing]["text"])  # its own block only, as a lone judge's answer
        self.assertEqual(v[weekday[0][0]]["verdict"], "PASSED")

        # every other judge passes: the report has the one failed member, under its own gate and unit
        ids = all_ids(folder)
        v.update({j: {"verdict": "PASSED", "text": "PASSED"} for j in ids if j not in v})
        (folder / ".gates" / "verdicts.json").write_text(json.dumps(v), encoding="utf-8")
        line = run_collect("report", folder, "TEXT.md")
        self.assertTrue(line.startswith("NOT PASSED — 1 place, details in "), line)
        rep = Path(line.split("details in ", 1)[1]).read_text(encoding="utf-8")
        n = len(ids)
        self.assertIn(f"NOT PASSED — 1 place ({n} judges: {n - 1} passed, 1 not passed, 0 with no verdict)", rep)
        self.assertIn(f"## 1. {self.index[failing]['gate']} · {self.index[failing]['unit']}", rep)
        self.assertIn("- «at once» — S1.e1 — PANEL-POINT-ONE", rep)
        for m in members + [self.pid]:
            self.assertNotIn(m, rep)

    def test_a_member_missing_from_the_answer_is_served_again_twice_per_run(self):
        self.first_round()
        folder, members, k = self.f.path, self.members, len(self.members)
        missing = members[-1]
        t = Path(self.f.tmp)
        fake_transcript(t / "panel.jsonl", f"judge_id: {self.pid}\ninput: {self.pinput}", self.answer(members[:-1]))
        out = run_collect("record", folder, t / "panel.jsonl", "--timeout", "3")
        self.assertTrue(out.startswith(f"recorded {k - 1} of {k}: "), out)
        counts = [part.rsplit(" ", 1) for part in out.split(": ", 1)[1].split(", ")]
        self.assertTrue(all(len(c) == 2 and c[1].isdigit() for c in counts), out)
        self.assertEqual(sum(int(c[1]) for c in counts), k, out)  # one count per member
        v = state(folder, "verdicts.json")
        self.assertNotIn(missing, v)
        for m in members[:-1]:
            self.assertEqual(v[m]["verdict"], "PASSED", m)
        # the second round serves the missing member again, never a recorded one
        again = served(folder, full_round(folder))
        self.assertIn(missing, again)
        for m in members[:-1]:
            self.assertNotIn(m, again)
        # two tries per run: then nothing more
        self.assertEqual(full_round(folder), "NONE")


# ================================================================ 4. the panel's agent

class PanelAgent(unittest.TestCase):
    def test_gate_panel_agent_file_and_plugin_manifest(self):
        path = ROOT / "gates" / "judges" / "gate-panel.md"
        self.assertTrue(path.is_file(), path)
        m = re.match(r"\A---\s*\n(.*?)\n---\s*\n", path.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(m, "gate-panel.md has no frontmatter")
        front = {k.strip(): v.strip() for k, v in
                 (ln.split(":", 1) for ln in m.group(1).splitlines() if ":" in ln)}
        self.assertEqual(front.get("name"), "gate-panel")
        self.assertEqual(front.get("tools"), "Read")
        agents = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["agents"]
        self.assertIn("./gates/judges/gate-panel.md", agents)


# ================================================================ 5. the judges' model

class JudgeModel(unittest.TestCase):
    def test_every_lone_judge_line_carries_the_model(self):
        f = dated_folder()
        try:
            hook(f.path / "TEXT.md")
            self.assertNotIn('model "', full_round(f.path))  # absent: no model, as today
            for model in MODELS:
                with self.subTest(model=model):
                    set_gates(f.path, f"judge_model: {model}")
                    ctx = hook(f.path / "TEXT.md")
                    self.assertEqual(config_lines(ctx), [])
                    out = full_round(f.path)
                    lines = agent_lines(out)
                    self.assertEqual(len(lines), len(due_ids(f.path)))
                    for ln in lines:
                        self.assertIn(f'model "{model}"', ln)
                    self.assertEqual(len(blocks(out)), len(lines))  # the prompt lines stay as they were
        finally:
            f.close()

    def test_panel_lines_and_lone_lines_carry_the_model(self):
        f = dated_folder("judges: panel")
        try:
            hook(f.path / "TEXT.md")
            self.assertNotIn('model "', full_round(f.path))  # panels without a model: none printed
            set_gates(f.path, "judges: panel", "judge_model: opus")
            hook(f.path / "TEXT.md")
            out = full_round(f.path)
            lines = agent_lines(out)
            self.assertTrue(any(PANEL_AGENT in ln for ln in lines), out[:800])
            self.assertTrue(any(WEEKDAY_AGENT in ln for ln in lines), out[:800])
            for ln in lines:
                self.assertIn('model "opus"', ln)
        finally:
            f.close()


# ================================================================ 6. the runner's model

class RunnerModel(unittest.TestCase):
    def check(self, f: Folder, name: str) -> None:
        path = f.path / name
        ctx = hook(path)
        self.assertNotIn('model "', ctx)  # absent: as today
        set_gates(f.path, "judge_model: opus")  # the judges' model is not the runner's
        self.assertNotIn('model "', hook(path))
        set_gates(f.path, "runner_model: sonnet")
        ctx = hook(path)
        self.assertEqual(config_lines(ctx), [])
        self.assertEqual(ctx.count("START ONE AGENT NOW"), 1)
        self.assertEqual(ctx.count("subagent_type"), 1)
        self.assertIn('subagent_type "unslopable:gate-runner"', ctx)
        self.assertTrue('model "sonnet"' in runner_block(ctx), "the START ONE AGENT NOW block has no model \"sonnet\"")
        # the runner's three prompt lines stay exactly as they were
        self.assertIn(f"   folder: {os.path.realpath(f.path)}\n   file: {name}\n   script: {COLLECT}\n", ctx)

    def test_runner_model_on_the_text(self):
        f = dated_folder()
        try:
            self.check(f, "TEXT.md")
        finally:
            f.close()

    def test_runner_model_on_the_plan(self):
        f = Folder(PLAN=fixture_plan("sections"), **{"BRIEF.md": polish_brief()})
        try:
            self.check(f, "PLAN.md")
        finally:
            f.close()


# ================================================================ 7. the project's judges at the end

PUMP_CLAIMS_PY = """# TEXT.md: claims about how fast the pump reacts
import sys
from pathlib import Path
text = (Path(sys.argv[1]) / "TEXT.md").read_text(encoding="utf-8")
print("CHECK: S1.e1 — «come at once»: does the pump really react at once?")
if "kitchen" in text:
    print("S1.e1 — «kitchen»: PROJECT-SCRIPT-RAN, this project names no room of the house")
"""

VALVE_CLAIMS_PY = """# TEXT.md: claims about the valve are backed
import sys
from pathlib import Path
text = (Path(sys.argv[1]) / "TEXT.md").read_text(encoding="utf-8")
print("CHECK: S1.e3 — «holds the water»: is the claim backed?")
if "kitchen" in text:
    print("S1.e1 — «kitchen»: CUSTOM-SCRIPT-RAN, the document names no room")
"""


class ProjectJudgesAtEnd(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.addCleanup(self.p.close)
        self.p.library({"Text": [row("pump-claims", "Claims about how fast the pump reacts hold.", "on",
                                     script="scripts/pump_claims.py", judge="judges/gate-pump-claims.md")]},
                       {"scripts/pump_claims.py": PUMP_CLAIMS_PY,
                        "judges/gate-pump-claims.md": "Decide for each place whether the words overstate the pump.\n"})
        self.p.write(".gates/custom/valve_claims.py", VALVE_CLAIMS_PY)
        self.p.write(".gates/custom/valve_claims.md", "A claim about the valve is backed by a fact.\n")
        self.text = self.p.doc / "TEXT.md"
        self.partial = up_to(FIXTURE_TEXT, "S1.e3")  # S2's four elements are not written yet
        assert self.partial != FIXTURE_TEXT

    def test_project_and_custom_judges_wait_for_the_complete_text_their_scripts_do_not(self):
        # control: without the key, the project's and the document's judges are due on a partial text, as today
        self.p.write("TEXT.md", self.partial)
        ctx = hook(self.text)
        self.assertIn("START ONE AGENT NOW", ctx)
        before = due_agents(self.p.doc)
        self.assertIn(PROJECT_AGENT, before)
        self.assertIn(CUSTOM_AGENT, before)

        # project_judges: at_end, the text partial: none of them is due; the plugin's own judges are as before
        self.p.write("GATES.md", gates_md("project_judges: at_end"))
        ctx = hook(self.text)
        self.assertEqual(config_lines(ctx), [])
        self.assertIn("START ONE AGENT NOW", ctx)
        now = due_agents(self.p.doc)
        self.assertNotIn(PROJECT_AGENT, now)
        self.assertNotIn(CUSTOM_AGENT, now)
        self.assertEqual(now, [a for a in before if a not in (PROJECT_AGENT, CUSTOM_AGENT)])

        # their scripts still run on the partial text: a plain failure line is a script failure, as always
        self.p.write("TEXT.md", up_to(KITCHEN_TEXT, "S1.e3"))
        ctx = hook(self.text)
        self.assertIn("SCRIPT GATES — NOT PASSED", ctx)
        self.assertIn("[pump-claims]", ctx)
        self.assertIn("PROJECT-SCRIPT-RAN", ctx)
        self.assertIn("[custom:valve_claims]", ctx)
        self.assertIn("CUSTOM-SCRIPT-RAN", ctx)
        self.assertEqual(config_lines(ctx), [])
        self.assertNotIn("START ONE AGENT", ctx)

        # the whole text written: they are due like any other judge
        self.p.write("TEXT.md", FIXTURE_TEXT)
        ctx = hook(self.text)
        self.assertIn("START ONE AGENT NOW", ctx)
        done = due_agents(self.p.doc)
        self.assertIn(PROJECT_AGENT, done)
        self.assertIn(CUSTOM_AGENT, done)


# ================================================================ 8. unknown values

BAD = (("judges", "pannel", ("panel",)),
       ("judge_model", "gpt", MODELS),
       ("runner_model", "gpt", MODELS),
       ("project_judges", "later", ("at_end",)))
GOOD = ("judges: panel", "judge_model: opus", "runner_model: sonnet", "project_judges: at_end")


class UnknownValues(unittest.TestCase):
    def check(self, f: Folder, name: str) -> None:
        set_gates(f.path, *GOOD)  # control: every allowed value, no config failure
        ctx = hook(f.path / name)
        self.assertEqual(config_lines(ctx), [], name)
        for key, bad, allowed in BAD:
            with self.subTest(file=name, key=key):
                set_gates(f.path, f"{key}: {bad}")
                ctx = hook(f.path / name)
                self.assertTrue("SCRIPT GATES — NOT PASSED" in ctx, f"`{key}: {bad}` in GATES.md is no script failure")
                self.assertNotIn("START ONE AGENT", ctx)
                lines = [ln for ln in config_lines(ctx) if key in ln]
                self.assertTrue(lines, f"no [config] line names `{key}`:\n" + "\n".join(config_lines(ctx)))
                for ln in lines:
                    for value in allowed:
                        self.assertIn(value, ln, (key, value))

    def test_on_the_text(self):
        f = dated_folder()
        try:
            self.check(f, "TEXT.md")
        finally:
            f.close()

    def test_on_the_plan(self):
        f = Folder(PLAN=fixture_plan("sections"), **{"BRIEF.md": polish_brief()})
        try:
            self.check(f, "PLAN.md")
        finally:
            f.close()


# ================================================================ after the review: cap, answer shapes, fallbacks

def _collect():
    sys.path.insert(0, str(ROOT / "hooks"))
    import collect_judges
    return collect_judges


class PanelLimits(unittest.TestCase):
    """A panel holds at most PANEL_CHARS characters of its members' inputs (characters, not bytes: Polish letters
    take two bytes); a judge whose input alone is longer runs alone."""

    def test_characters_not_bytes_and_a_long_input_alone(self):
        cj = _collect()
        tmp = Path(tempfile.mkdtemp())
        try:
            state_dir = tmp / ".gates"
            (state_dir / "inputs").mkdir(parents=True)
            third = cj.PANEL_CHARS // 3 - 10
            sizes = {"cliche-000000000001": third, "cliche-000000000002": third, "cliche-000000000003": third,
                     "cliche-000000000004": cj.PANEL_CHARS + 1, "cliche-000000000005": third}
            for j, n in sizes.items():
                (state_dir / "inputs" / f"{j}.md").write_text("ż" * n, encoding="utf-8")  # 2 bytes a character
            index = {j: {"agent": "unslopable:gate-cliche", "gate": "cliche", "unit": j} for j in sizes}
            groups = cj.pack(state_dir, list(sizes), index)
            self.assertIn(["cliche-000000000004"], groups)
            self.assertIn(["cliche-000000000001", "cliche-000000000002", "cliche-000000000003"], groups)
            for g in groups:
                if len(g) > 1:
                    self.assertLessEqual(sum(sizes[j] for j in g), cj.PANEL_CHARS, g)
            self.assertEqual(sorted(j for g in groups for j in g), sorted(sizes))
        finally:
            shutil.rmtree(tmp)


class PanelAnswerShapes(unittest.TestCase):
    def test_a_members_block_is_found_under_other_heading_dresses(self):
        cj = _collect()
        members = ["cliche-0123456789ab", "tone-abcdefabcdef", "custom-aaaaaaaaaaaa", "flow-sections-bbbbbbbbbbbb"]
        text = ("```\n## cliche-0123456789ab\nPASSED\n\n**tone-abcdefabcdef**\nNOT PASSED\n- «x» — S1 — why\n\n"
                "### 3. judge_id: `custom-aaaaaaaaaaaa`\nPASSED\n\n## gate flow-sections · flow-sections-bbbbbbbbbbbb\n"
                "PASSED\n```")
        got = {k: cj.verdict(v) for k, v in cj.panel_answers(text, members).items()}
        self.assertEqual(got, {"cliche-0123456789ab": "PASSED", "tone-abcdefabcdef": "NOT PASSED",
                               "custom-aaaaaaaaaaaa": "PASSED", "flow-sections-bbbbbbbbbbbb": "PASSED"})
        # a point line that names an id is no heading: it stays in its member's block
        got = cj.panel_answers("## cliche-0123456789ab\nNOT PASSED\n- «x» — as tone-abcdefabcdef says — why\n", members)
        self.assertEqual(cj.verdict(got["cliche-0123456789ab"]), "NOT PASSED")
        self.assertNotIn("tone-abcdefabcdef", got)
        self.assertEqual(cj.panel_answers("## cliche-0123456789ab\nPASSED\n## cliche-ffffffffffff\nNOT PASSED",
                                          members[:1]), {"cliche-0123456789ab": "PASSED"})


class ProjectDirFallback(unittest.TestCase):
    def test_claude_project_dir_gives_the_defaults_when_no_folder_above_has_them(self):
        doc_root = Path(tempfile.mkdtemp())
        proj = Path(tempfile.mkdtemp())
        try:
            doc = doc_root / "doc"
            doc.mkdir()
            write_project_gates(proj, "judges: panel\njudge_model: opus\n")
            with no_project_dir():
                self.assertEqual(docs.config(doc), {})
            with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(proj)}):
                self.assertEqual(docs.config(doc), {"judges": "panel", "judge_model": "opus"})
                write_project_gates(doc_root, "judge_model: sonnet\n")  # a folder above the document wins
                self.assertEqual(docs.config(doc), {"judge_model": "sonnet"})
        finally:
            shutil.rmtree(doc_root)
            shutil.rmtree(proj)


class FigureRuns(unittest.TestCase):
    def test_a_wrong_value_fails_a_figure_write_and_the_runner_model_reaches_a_figure_run(self):
        f = dated_folder("judges: pannel")
        try:
            fig = f.path / "figures" / "S1.e2.svg"
            fig.parent.mkdir(exist_ok=True)
            fig.write_text(svg("pressure switch"), encoding="utf-8")
            ctx = hook(fig)
            self.assertTrue(any("judges" in ln and "panel" in ln for ln in config_lines(ctx)), ctx[:1500])
            self.assertNotIn("Judges due now", ctx)
            set_gates(f.path, "runner_model: sonnet")
            fig.write_text(svg("pressure switch", "valve"), encoding="utf-8")
            ctx = hook(fig)
            self.assertIn('subagent_type "unslopable:gate-runner", model "sonnet"', runner_block(ctx))
        finally:
            f.close()


class AfterSecondReview(unittest.TestCase):
    def test_a_document_turns_a_projects_switches_off(self):
        root = Path(tempfile.mkdtemp())
        try:
            doc = root / "doc"
            doc.mkdir()
            write_project_gates(root, "judges: panel\nproject_judges: at_end\n")
            (doc / "GATES.md").write_text("judges: single\nproject_judges: on_write\n", encoding="utf-8")
            import judge_settings
            with no_project_dir():
                cfg = docs.config(doc)
            self.assertEqual(judge_settings.run_settings(cfg), {"judges": "single"})
            self.assertEqual(judge_settings.setting(cfg, "project_judges"), "on_write")
            self.assertEqual(judge_settings.problems(cfg), [])
        finally:
            shutil.rmtree(root)

    def test_eight_judges_a_panel_at_most_and_an_unknown_agent_alone(self):
        cj = _collect()
        tmp = Path(tempfile.mkdtemp())
        try:
            st = tmp / ".gates"
            (st / "inputs").mkdir(parents=True)
            ids = [f"cliche-{k:012x}" for k in range(9)] + ["mystery-00000000000a"]
            for j in ids:
                (st / "inputs" / f"{j}.md").write_text("short", encoding="utf-8")
            index = {j: {"agent": "unslopable:gate-cliche", "gate": "cliche", "unit": j} for j in ids}
            index["mystery-00000000000a"]["agent"] = "unslopable:gate-no-such-judge"  # no definition file
            self.assertEqual(cj.pack(st, ids, index), [ids[:8], ["mystery-00000000000a"], [ids[8]]])
        finally:
            shutil.rmtree(tmp)

    def test_panels_that_are_done_leave_panels_json(self):
        cj = _collect()
        tmp = Path(tempfile.mkdtemp())
        try:
            st = tmp / ".gates"
            (st / "inputs").mkdir(parents=True)
            a, b, c, d = (f"cliche-{k:012x}" for k in range(4))
            for j in (a, b, c, d):
                (st / "inputs" / f"{j}.md").write_text("x", encoding="utf-8")
            index = {j: {"agent": "unslopable:gate-cliche", "gate": "cliche", "unit": j} for j in (a, b, c, d)}
            (st / "due.json").write_text(json.dumps({"TEXT.md": {"all": [a, b, c, d], "due": [a, b, c, d]}}))
            first = cj.write_panel(st, [a, b], index)
            (st / "verdicts.json").write_text(json.dumps({a: {"verdict": "PASSED"}, b: {"verdict": "PASSED"}}))
            second = cj.write_panel(st, [c, d], index)
            self.assertEqual(state(tmp, "panels.json"), {second: [c, d]})
            (st / "due.json").write_text(json.dumps({"TEXT.md": {"all": [a], "due": [a]}}))  # a later run
            third = cj.write_panel(st, [a, b], index)
            self.assertNotIn(second, state(tmp, "panels.json"))
            self.assertIn(third, state(tmp, "panels.json"))
            self.assertNotEqual(first, second)
        finally:
            shutil.rmtree(tmp)

    def test_a_heading_that_echoes_the_input_header(self):
        cj = _collect()
        members = ["cliche-0123456789ab", "tone-abcdefabcdef"]
        text = ("## judge_id: cliche-0123456789ab · gate cliche · element S1.e1\nNOT PASSED\n- «x» — S1.e1 — why\n\n"
                "## judge_id: tone-abcdefabcdef · gate tone\nPASSED\n")
        got = cj.panel_answers(text, members)
        self.assertEqual({k: cj.verdict(v) for k, v in got.items()},
                         {"cliche-0123456789ab": "NOT PASSED", "tone-abcdefabcdef": "PASSED"})
        self.assertNotIn("tone", got["cliche-0123456789ab"])

    def test_a_wrong_value_in_the_project_file_names_that_file(self):
        f = dated_folder()
        try:
            proj = write_project_gates(f.path.parent, "judges: pannel\n")
            try:
                ctx = hook(f.path / "TEXT.md")
                lines = [ln for ln in config_lines(ctx) if "judges" in ln]
                self.assertTrue(lines, ctx[:1200])
                self.assertTrue(all(os.path.realpath(str(proj)) in ln or str(proj) in ln for ln in lines), lines)
            finally:
                shutil.rmtree(proj.parent)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
