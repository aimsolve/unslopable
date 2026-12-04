"""Live test of the judge `unslopable:gate-no-document-talk`: its verdicts on a Polish document.

A sentence that leads in a table, a list or a figure by saying what it holds is no talk about the document and passes
(the gate `list-lead-in` asks for such lead-ins); a sentence about the article itself (its order, plan, contents or
purpose) fails. A verdict comes from a model, so this module runs the real judge once per case:

  - the system prompt is the judge's prompt file, gates/judges/gate-no-document-talk.md, its body after the frontmatter;
  - the prompt is the judge's two lines, `judge_id:` and `input:`, the input file written by the plugin's own gate hook
    for the concert article of tests/test_document_talk.py (Polish brief, `gates_on: no-document-talk`);
  - the only tool is Read; the model is opus; the run goes through the `claude` CLI (`claude -p … --model opus`), in
    the document folder, without the user's settings (no user hooks or plugins reach the judge).

It never runs in the normal suite: it is skipped unless UNSLOPABLE_LIVE_JUDGES=1 is set and `claude` is on PATH, and
skipped when that `claude` has no `--system-prompt` or `--tools` option (an old CLI; put a newer one first on PATH).

  UNSLOPABLE_LIVE_JUDGES=1 SKIP_SPACY=1 python3 -m unittest tests.test_document_talk_live -v

The cases (none of their wording is an example in the judge's prompt):
  - S2.e2, the paragraph «Oba minima zestawia tabela:» followed by a table: the answer's first line is PASSED
  - S1.e1 and S2.e1, ordinary paragraphs about the subject: PASSED
  - S0.e1, the paragraph «Artykuł idzie w kolejności, w jakiej sprawy pojawiają się przed organizatorem…»: the answer's
    first line is NOT PASSED, and the answer quotes that sentence
  - a second version of the article: S1.e1 ends with a lead-in to the list of S1.e2 («Do wniosku o zgodę potrzebujesz
    dwóch dokumentów:»): PASSED; S2.e1 opens with what the guide is for («Ten poradnik ma pomóc organizatorowi…»):
    NOT PASSED, quoting it
The judge runs alone, on opus; a document with `judge_model: sonnet|haiku` or `judges: panel` reaches it another way,
which this module does not run.
"""
from __future__ import annotations

try:  # first: the plugin's cache goes to a temp folder (tests/isolate.py)
    from tests import isolate  # noqa: F401
except ImportError:
    import isolate  # noqa: F401

import os
import re
import shutil
import subprocess
import unittest

try:
    from tests.test_document_talk import JUDGE_FILE, PL_PARAS, polish_doc, talk_ids
    from tests.test_project_gates import hook
except ImportError:
    from test_document_talk import JUDGE_FILE, PL_PARAS, polish_doc, talk_ids
    from test_project_gates import hook

LIVE = os.environ.get("UNSLOPABLE_LIVE_JUDGES") == "1"
# the second version of the concert article: a list lead-in, and a sentence on what the guide is for
SECOND = {
    "S1.e1": PL_PARAS["S1.e1"] + " Do wniosku o zgodę potrzebujesz dwóch dokumentów:",
    "S2.e1": "Ten poradnik ma pomóc organizatorowi policzyć, ilu ludzi zatrudnić na koncert. " + PL_PARAS["S2.e1"],
}
CLAUDE = shutil.which("claude")
TIMEOUT = 900  # seconds for one judge run


def judge_system_prompt() -> str:
    """The judge's prompt file without its frontmatter."""
    text = JUDGE_FILE.read_text(encoding="utf-8")
    m = re.match(r"\A---\n.*?\n---\n", text, re.S)
    assert m, f"{JUDGE_FILE} has no frontmatter"
    return text[m.end():].strip() + "\n"


def first_line(answer: str) -> str:
    """The answer's first line, past a code fence the model may wrap the answer in, without bold marks."""
    for ln in answer.splitlines():
        s = ln.strip()
        if not s or s.startswith("```"):
            continue
        return s.strip("*").strip()
    return ""


def has_option(help_text: str, option: str) -> bool:
    return re.search(rf"(^|[\s,]){re.escape(option)}\b", help_text, re.M) is not None


@unittest.skipUnless(LIVE, "set UNSLOPABLE_LIVE_JUDGES=1 to run the live judge (it costs model calls)")
@unittest.skipUnless(CLAUDE, "no `claude` on PATH")
class LiveJudge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        help_text = subprocess.run([CLAUDE, "--help"], capture_output=True, text=True, timeout=60).stdout
        missing = [o for o in ("--system-prompt", "--tools") if not has_option(help_text, o)]
        if missing:
            version = subprocess.run([CLAUDE, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
            raise unittest.SkipTest(f"{CLAUDE} ({version}) has no {', '.join(missing)}: put a newer claude first on PATH")
        cls.extra = []
        if has_option(help_text, "--setting-sources"):
            cls.extra += ["--setting-sources", "project"]  # the document folder has no settings: none of the user's
        for o in ("--no-session-persistence", "--disable-slash-commands"):
            if has_option(help_text, o):
                cls.extra.append(o)
        cls.system = judge_system_prompt()
        cls.docs = {}
        for name, paras in (("article", None), ("second", SECOND)):
            f = polish_doc("gates_on: no-document-talk", paras=paras)
            cls.addClassCleanup(f.close)
            hook(f.path / "TEXT.md")
            cls.docs[name] = f

    def judge(self, element: str, doc: str = "article") -> str:
        """Runs the element's no-document-talk judge as the gate runner would start it; returns its answer."""
        f = self.docs[doc]
        folder = os.path.realpath(f.path)
        ids = talk_ids(f.path, "all").get(element)
        self.assertTrue(ids and len(ids) == 1, f"one no-document-talk judge for {element} expected, got {ids}")
        jid = ids[0]
        inp = os.path.join(folder, ".gates", "inputs", f"{jid}.md")
        self.assertTrue(os.path.isfile(inp), inp)
        prompt = f"judge_id: {jid}\ninput: {inp}"
        cmd = [CLAUDE, "-p", prompt, "--model", "opus", "--system-prompt", self.system, "--tools", "Read",
               "--allowedTools", "Read", "--output-format", "text"] + self.extra
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_PROJECT_DIR")}
        r = subprocess.run(cmd, cwd=folder, env=env, capture_output=True, text=True, timeout=TIMEOUT)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return r.stdout

    def test_a_sentence_leading_in_a_table_passes(self):
        answer = self.judge("S2.e2")  # «Oba minima zestawia tabela:» and the table
        self.assertEqual(first_line(answer), "PASSED", answer)

    def test_a_paragraph_about_the_articles_own_order_fails(self):
        answer = self.judge("S0.e1")  # «Artykuł idzie w kolejności, w jakiej sprawy pojawiają się…»
        self.assertEqual(first_line(answer), "NOT PASSED", answer)
        self.assertIn("Artykuł idzie w kolejności", answer)

    def test_ordinary_paragraphs_about_the_subject_pass(self):
        for element in ("S1.e1", "S2.e1"):
            with self.subTest(element=element):
                answer = self.judge(element)
                self.assertEqual(first_line(answer), "PASSED", answer)

    def test_a_sentence_leading_in_a_list_passes(self):
        answer = self.judge("S1.e1", "second")  # ends with «Do wniosku o zgodę potrzebujesz dwóch dokumentów:»
        self.assertEqual(first_line(answer), "PASSED", answer)

    def test_a_sentence_about_what_the_guide_is_for_fails(self):
        answer = self.judge("S2.e1", "second")  # opens with «Ten poradnik ma pomóc organizatorowi…»
        self.assertEqual(first_line(answer), "NOT PASSED", answer)
        self.assertIn("Ten poradnik ma pomóc", answer)


if __name__ == "__main__":
    unittest.main()
