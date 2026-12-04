"""How a document's judges are run, by GATES.md keys; a project sets its defaults in `.unslopable/GATES.md`
(docs.project_config), and a key of the document's own GATES.md wins. Every key is off when its line is absent, so
the judges run as they always did; the second value of each switch (`single`, `on_write`, `together`) turns it off in
a document whose project turns it on:

    judges: panel|single        the gate runner starts the judges of a round in panels, one subagent for several
                                judges (collect_judges.py), instead of one subagent per judge
    judge_model: <model>        the model every judge (and panel) is started with; absent: the gate runner's own
    runner_model: <model>       the model the gate runner is started with; absent: the model of the session that
                                starts it
    project_judges: at_end|on_write
                                on TEXT.md, the judges of the project's library and of the document's own gates
                                start only once every element of the plan has text; their scripts still run on every
                                write
    judge_places: each|together the judges of the project's library and of the document's own gates decide each
                                place a script found apart, one judge per place: a write that changes one place's
                                words judges that place again, not every place of the gate; a passed place that only
                                moved keeps its verdict, a place that did not pass is judged again on every write of
                                its file
"""
from __future__ import annotations

import re
from collections import Counter

MODELS = ("opus", "sonnet", "haiku")
SETTINGS = {"judges": ("panel", "single"), "judge_model": MODELS, "runner_model": MODELS,
            "project_judges": ("at_end", "on_write"), "judge_places": ("each", "together")}


def _value(config: dict[str, str], key: str) -> str:
    return config.get(key, "").strip().strip("`\"«»").lower()


def setting(config: dict[str, str], key: str) -> str:
    """The key's value as GATES.md gives it, '' when absent or not one of its values (problems() reports that)."""
    v = _value(config, key)
    return v if v in SETTINGS[key] else ""


def problems(config: dict[str, str]) -> list[tuple[str, str]]:
    """(key, what is wrong) for every key of SETTINGS whose value is none of its values."""
    return [(key, f"`{key}: {config[key]}` is not a value of `{key}`; write one of: {', '.join(values)}")
            for key, values in SETTINGS.items() if _value(config, key) and _value(config, key) not in values]


def model_part(model: str) -> str:
    """The words a step that starts an agent adds for its model: `, model "opus"`, or '' for the session's own."""
    return f', model "{model}"' if model else ""


RUN_KEYS = ("judges", "judge_model")  # read by the gate runner's script: the hook settles them once per gate run


def run_settings(config: dict[str, str]) -> dict[str, str]:
    """The keys of RUN_KEYS that are set, as the gate hook records them with a gate run (`.gates/due.json`): one
    run, one decision, whatever the runner's own process would find."""
    return {k: v for k in RUN_KEYS if (v := setting(config, k))}


def held_back(doc, kind: str, reqs: list) -> tuple[list, str]:
    """`project_judges: at_end` on the text: while some element of the plan has no text, the judges of the project's
    library and of the document's own gates (`reqs`) wait. Returns (the requests to run now, a note on the ones that
    wait, or '')."""
    if kind != "text" or not reqs or setting(doc.config, "project_judges") != "at_end":
        return reqs, ""
    from judge_gates import text_complete
    if text_complete(doc):
        return reqs, ""
    return [], (f"{len(reqs)} judges of the project's and the document's own gates start once every element of the "
                "plan has text (GATES.md `project_judges: at_end`)")


# Where a place is in the file is not what it is: an edit above it moves its line, not its words.
_LINE = re.compile(r"\b((?:TEXT|PLAN)\.md) line \d+")


def place_requests(config: dict[str, str], judge_cls, gate: str, unit: str, head: str, places: list[str],
                   agent_type: str = "") -> list:
    """The judge requests of one gate's CHECK places, after `head` (its rule or prompt and where things are). One
    request for all the places, as always; with `judge_places: each`, one per place, its verdict kept (`key`) while
    the place's words stay the same, wherever its line moves. Places whose words are the same but at other lines are
    told apart by their lines; only a CHECK line printed twice is one judge."""
    title = "## The places a script found\n\n"
    if setting(config, "judge_places") != "each":
        return [judge_cls(gate, unit, head + title + "".join(f"- {c}\n" for c in places), agent_type=agent_type)]
    moved = {c: _LINE.sub(r"\1", c) for c in places}
    same = Counter(moved[c] for c in dict.fromkeys(places))
    reqs = {}
    for c in places:
        r = judge_cls(gate, f"{unit} · {c.split(' — ', 1)[0]}", head + title + f"- {c}\n", agent_type=agent_type,
                      key=head + title + f"- {moved[c]}\n" if same[moved[c]] == 1 else "")
        reqs.setdefault(r.id, r)
    return list(reqs.values())
