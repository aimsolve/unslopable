"""Tests of the questions and replies in the document timeline (viewer/timeline.py, viewer/reasons.asks): every
AskUserQuestion a session of the document asked, with its options and the answer it got, and every reply the author
typed into a session after its first message (an approval of a plan level), with the end of what was shown before.

  SKIP_SPACY=1 python3 -m unittest tests.test_viewer_asks -v
"""
from __future__ import annotations

try:
    from tests.test_viewer_reasons import ConfigCase, Session, D, SID, BRIEF_PL, TEXT_A, timeline_of
except ImportError:
    from test_viewer_reasons import ConfigCase, Session, D, SID, BRIEF_PL, TEXT_A, timeline_of

import unittest

Q = "The plan gives S1.e1 two lines and the length gate accepts at most one. What should change?"
OPTIONS = [{"label": "Raise to 3 lines", "description": "S1.e1 becomes 3 lines."},
           {"label": "Cut the example", "description": "Keep 2 lines."}]
SHOWN = "Level 3 of the plan is written.\n\nDo you approve the elements?"
REPLY = "Approved, level 3 (elements). S1.e1 keeps its example."


def asks(tl: dict) -> list[dict]:
    return [e for e in tl["events"] if e["kind"] == "ask"]


class Questions(ConfigCase):
    def scenario(self):
        doc = self.doc([("BRIEF.md", f"{D} 09:00:00", BRIEF_PL, "Write"), ("TEXT.md", f"{D} 10:02:00", TEXT_A, "Write")])
        s = Session(SID, doc.path)
        s.user(f"{D} 10:00:00", f"Invoke the skill `unslopable:writer` for the document in the folder {doc.path}.")
        s.tool(f"{D} 10:01:00", "AskUserQuestion", {"questions": [{"question": Q, "header": "S1.e1 size",
                                                                   "multiSelect": False, "options": OPTIONS}]},
               f"{D} 10:01:20", f'Your questions have been answered: "{Q}"="Cut the example".',
               {"questions": [{"question": Q, "options": OPTIONS}], "answers": {Q: "Cut the example"}})
        s.write(f"{D} 10:02:00", doc.path / "TEXT.md", TEXT_A, None)
        s.say(f"{D} 10:03:00", SHOWN)
        s.user(f"{D} 10:04:00", REPLY)
        s.user(f"{D} 10:04:30", "[Request interrupted by user]")
        s.save(self.config, doc.path)
        return timeline_of(self, doc.path)

    def test_a_question_comes_with_its_options_stage_and_answer(self):
        q = [e for e in asks(self.scenario()) if e["ask"] == "question"]
        self.assertEqual(len(q), 1)
        e = q[0]
        self.assertEqual(e["time"], f"{D} 10:01:00")
        self.assertEqual(e["stage"], "writer")
        self.assertEqual(e["questions"][0]["question"], Q)
        self.assertEqual([o["label"] for o in e["questions"][0]["options"]], ["Raise to 3 lines", "Cut the example"])
        self.assertEqual(e["questions"][0]["answer"], "Cut the example")
        self.assertIn("text:S1.e1", e["units"])

    def test_the_authors_reply_comes_with_what_was_shown_before(self):
        r = [e for e in asks(self.scenario()) if e["ask"] == "reply"]
        self.assertEqual([e["reply"] for e in r], [REPLY], "the first message and an interruption are no replies")
        self.assertEqual(r[0]["shown"], SHOWN)
        self.assertEqual(r[0]["stage"], "writer")
        self.assertEqual(r[0]["time"], f"{D} 10:04:00")

    def test_asks_sit_in_time_order_between_the_writes(self):
        kinds = [(e["kind"], e.get("ask")) for e in self.scenario()["events"] if e["kind"] in ("ask", "write")]
        self.assertEqual(kinds, [("write", None), ("ask", "question"), ("write", None), ("ask", "reply")])

    def test_no_transcript_no_asks(self):
        doc = self.doc([("TEXT.md", f"{D} 10:02:00", TEXT_A, "Write")])
        self.assertEqual(asks(timeline_of(self, doc.path)), [])


if __name__ == "__main__":
    unittest.main()
