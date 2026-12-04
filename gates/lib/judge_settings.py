"""How a document's judges are run, by GATES.md keys; a project sets its defaults in `.unslopable/GATES.md`
(docs.project_config), and a key of the document's own GATES.md wins. Every key is off when its line is absent, so
the judges run as they always did; the second value of each switch (`single`, `on_write`) turns it off in a document
whose project turns it on:

    judges: panel|single        the gate runner starts the judges of a round in panels, one subagent for several
                                judges (collect_judges.py), instead of one subagent per judge
    judge_model: <model>        the model every judge (and panel) is started with; absent: the gate runner's own
    runner_model: <model>       the model the gate runner is started with; absent: the model of the session that
                                starts it
    project_judges: at_end|on_write
                                on TEXT.md, the judges of the project's library and of the document's own gates
                                start only once every element of the plan has text; their scripts still run on every
                                write
"""
from __future__ import annotations

MODELS = ("opus", "sonnet", "haiku")
SETTINGS = {"judges": ("panel", "single"), "judge_model": MODELS, "runner_model": MODELS,
            "project_judges": ("at_end", "on_write")}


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
