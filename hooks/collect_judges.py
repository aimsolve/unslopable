#!/usr/bin/env python3
"""The gate runner's tool: hands out the judges due on one gated file, records their verdicts, writes the report.

  collect_judges.py next   <document folder> <file> [--max 20]
  collect_judges.py record <document folder> <agentId|transcript> [<agentId|transcript> …] [--timeout 120]
  collect_judges.py report <document folder> <file>

<file> is the gated file as the gate hook names it (`TEXT.md`, `PLAN.md`, `figures/x.svg`). The hook writes the
judges of each run to `.gates/due.json` (per file: every judge of the run and the ones due now), their inputs to
`.gates/inputs/` and their index to `.gates/requests.json`, then asks the writing stage to start one subagent,
`unslopable:gate-runner` (agents/gate-runner.md). The runner loops:

- `next` prints the next round of due judges (at most --max, default 20) with each one's subagent_type and prompt, or
  NONE. A judge with no verdict is served again, twice at most per run (attempts in `.gates/runner.json`).
- The runner starts them, then `record` gets each judge's transcript, from the path an Agent result gives, or from
  the agentId it gives (the transcript `<config>/projects/*/*/subagents/agent-<agentId>.jsonl`), reads the judge_id
  from the judge's prompt and the verdict from its last answer (PASSED / NOT PASSED for a gate judge, APPROVED / NOT
  APPROVED for the plan-approval judge), and records it in `.gates/verdicts.json`, where gate_run.py finds it, so a
  judge whose input did not change is not run again. It prints counts only, never an answer.
- `report` writes `.gates/report-<file>.md` (every NOT PASSED of the run with the judge's quotes and reasons, and
  the judges with no verdict) and prints one line, the runner's whole answer: `PASSED`, or
  `NOT PASSED — N places, details in <report>`.

With `judges: panel` in the document's GATES.md (or its project's `.unslopable/GATES.md`; the hook records the run's
settings in `.gates/due.json`, and `next` goes by them), `next` packs the round's judges into panels: one subagent
`unslopable:gate-panel` judges up to PANEL_MAX of them, each against its own gate's rule, from one input file `.gates/inputs/panel-<hash>.md` (members in `.gates/panels.json`). A judge whose agent may
use more than Read (the weekday judge runs a tool) is never in a panel. `record` splits a panel's answer, one block
per member, and records each member's verdict under the member's own id, so the cache, the tries and the report are
the same as for lone judges. With `judge_model: <model>`, every agent of a round is listed with that model.

Exit 0 always.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(PLUGIN / "gates" / "lib"))
import state as gstate  # noqa: E402
from judge_settings import model_part  # noqa: E402
from wait_critic import final_text  # noqa: E402

USAGE = ("usage: collect_judges.py next <folder> <file> [--max N] | record <folder> <agentId|transcript> … "
         "[--timeout S] | report <folder> <file>")
ROUND = 20  # judges (or panels) in one round of the runner
TRIES = 2  # rounds a judge with no verdict is served in one run
PANEL_AGENT = "unslopable:gate-panel"
PANEL_MAX = 8  # judges in one panel
PANEL_CHARS = 24000  # characters of the members' inputs of one panel; a judge whose input alone is longer runs alone
_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


# ---------------------------------------------------------------- reading a judge's transcript

def judge_id(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("type") != "user":
                    continue
                c = (d.get("message") or {}).get("content")
                if isinstance(c, list):
                    c = " ".join(b.get("text", "") for b in c if isinstance(b, dict))
                m = re.search(r"judge_id:\s*(\S+)", c or "")
                return m.group(1) if m else None
    except OSError:
        return None
    return None


def verdict(text: str) -> str:
    """The verdict word of the first lines that hold text: code fences, bold and a «Verdict:» label are skipped."""
    lines = [ln.strip().strip("*`#>_ ").strip() for ln in text.splitlines()]
    lines = [re.sub(r"^verdict\s*[:\-–—]\s*", "", ln, flags=re.I).strip("*_ ") for ln in lines if ln]
    for ln in lines[:3]:
        up = ln.upper()
        for v in ("NOT PASSED", "PASSED", "NOT APPROVED", "APPROVED"):
            if up.startswith(v):
                return v
    return "UNCLEAR"


def _config_dirs() -> list[Path]:
    dirs = [Path(os.environ["CLAUDE_CONFIG_DIR"]).expanduser()] if os.environ.get("CLAUDE_CONFIG_DIR") else []
    return dirs + [Path.home() / ".claude"]


def transcript(ref: str, near: list[Path]) -> Path | None:
    """A judge's transcript: `ref` itself when it is a file (an Agent result's output_file), else the transcript of
    the subagent whose agentId `ref` is. `near` holds folders where earlier transcripts were found; looked in first."""
    p = Path(ref).expanduser()
    if p.is_file():
        return p
    aid = ref.strip().removeprefix("agent-")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", aid):
        return None
    name = f"agent-{aid}.jsonl"
    for d in near:
        if (d / name).is_file():
            return d / name
    for base in _config_dirs():
        for pattern in ("projects/*/*/subagents/", "projects/*/*/subagents/*/"):
            hits = sorted(glob.glob(str(base / pattern / name)), key=os.path.getmtime)
            if hits:
                near.insert(0, Path(hits[-1]).parent)
                return Path(hits[-1])
    return None


# ---------------------------------------------------------------- next round

def agent_line(k: int, agent: str, model: str, description: str, jid: str, path: Path) -> str:
    return (f"{k}. subagent_type \"{agent}\"{model_part(model)}, description \"{description}\", prompt (these two "
            f"lines):\n   judge_id: {jid}\n   input: {path}\n")


def next_round(folder: Path, name: str, most: int = ROUND) -> str:
    state = folder / ".gates"
    run = gstate.read(state / "due.json").get(name)
    if not run:
        return f"NONE (no gate run on {name} in {state / 'due.json'})"
    verdicts = gstate.read(state / "verdicts.json")
    index = gstate.read(state / "requests.json")
    tries = gstate.read(state / "runner.json")
    open_ = [j for j in run.get("due", []) if j not in verdicts and j in index and tries.get(j, 0) < TRIES]
    if not open_:
        return "NONE"
    settings = run.get("settings", {})  # GATES.md `judges`, `judge_model`, as the hook found them for this run
    model = settings.get("judge_model", "")
    panelled = settings.get("judges") == "panel"
    groups = pack(state, open_, index) if panelled else [[j] for j in open_]
    batch = groups[:most]
    members = [j for g in batch for j in g]
    gstate.update(state / "runner.json", lambda d: d.update({j: d.get(j, 0) + 1 for j in members}))
    lines = []
    for k, g in enumerate(batch, 1):
        if len(g) == 1:
            m = index[g[0]]
            lines.append(agent_line(k, m["agent"], model, f"gate {m['gate']}", g[0], state / "inputs" / f"{g[0]}.md"))
        else:
            pid = write_panel(state, g, index)
            lines.append(agent_line(k, PANEL_AGENT, model, f"gate panel of {len(g)}", pid,
                                    state / "inputs" / f"{pid}.md"))
    more = len(open_) - len(members)
    if panelled:
        head = f"ROUND: {len(batch)} agents for {len(members)} judges" + (f" ({more} more judges after these)"
                                                                          if more else "")
    else:
        head = f"ROUND: {len(batch)} judges" + (f" ({more} more after these)" if more else "")
    return head + ". Start them all in one message:\n" + "".join(lines)


# ---------------------------------------------------------------- panels

def judge_file(agent: str) -> Path | None:
    """The file that defines a judge agent of the plugin (`unslopable:gate-x` -> gates/judges/gate-x.md)."""
    name = agent.split(":", 1)[-1]
    for p in (PLUGIN / "gates" / "judges" / f"{name}.md", PLUGIN / "agents" / f"{name}.md"):
        if p.is_file():
            return p
    return None


def _definition(agent: str) -> tuple[str, str]:
    """(the agent's `tools:` line, its prompt after the frontmatter); ('', '') when the file is not found."""
    p = judge_file(agent)
    text = p.read_text(encoding="utf-8") if p else ""
    m = _FRONTMATTER.match(text)
    if not m:
        return "", text
    tools = re.search(r"^tools:\s*(.+)$", m.group(1), re.M)
    return (tools.group(1).strip() if tools else ""), text[m.end():]


def can_panel(agent: str) -> bool:
    """A panel judge reads files only: a judge whose agent may use another tool runs alone."""
    tools, _ = _definition(agent)
    return [t.strip() for t in tools.split(",")] == ["Read"]


def gate_rule(agent: str) -> str:
    """A judge agent's own rule: its prompt from the heading `## The gate` on ('' when it has none; the panel then
    says the rule is in the judge's input)."""
    _, body = _definition(agent)
    k = body.find("## The gate")
    return body[k:].strip() if k >= 0 else ""


def pack(state: Path, open_: list[str], index: dict) -> list[list[str]]:
    """The open judges in the run's order, in panels of at most PANEL_MAX judges and PANEL_CHARS of input; a judge
    that cannot be in a panel, or whose input alone is longer, is a group of its own."""
    out, cur, size = [], [], 0
    for j in open_:
        p = state / "inputs" / f"{j}.md"
        n = len(p.read_text(encoding="utf-8")) if p.exists() else 0
        if not can_panel(index[j]["agent"]) or n > PANEL_CHARS:
            out.append([j])
            continue
        if cur and (len(cur) == PANEL_MAX or size + n > PANEL_CHARS):
            out.append(cur)
            cur, size = [], 0
        cur.append(j)
        size += n
    return out + ([cur] if cur else [])


def write_panel(state: Path, members: list[str], index: dict) -> str:
    """Writes the panel's input and its members, returns its id. Panels that are done leave `.gates/panels.json`."""
    pid = "panel-" + hashlib.sha1("\n".join(members).encode("utf-8")).hexdigest()[:12]
    parts = [f"# Judge panel · {len(members)} judges\n"]
    for k, j in enumerate(members, 1):
        m = index[j]
        rule = gate_rule(m["agent"]) or "(this gate's rule is in the judge's input below)"
        inp = state / "inputs" / f"{j}.md"
        parts.append(f"===== judge {k} of {len(members)} · judge_id: {j} · gate {m['gate']} · {m.get('unit', '')} "
                     f"=====\n\n----- the rule of its gate -----\n\n{rule}\n\n----- its input -----\n\n"
                     f"{inp.read_text(encoding='utf-8') if inp.exists() else '(its input file is missing)'}\n")
    (state / "inputs" / f"{pid}.md").write_text("\n".join(parts), encoding="utf-8")
    verdicts = gstate.read(state / "verdicts.json")
    live = {j for run in gstate.read(state / "due.json").values() for j in run.get("all", [])}

    def keep(d: dict) -> None:  # a panel all of whose members have verdicts, or one left by a later run, is done
        for done in [k for k, ms in d.items() if all(m in verdicts for m in ms) or not set(ms) <= live]:
            del d[done]
        d[pid] = members
    gstate.update(state / "panels.json", keep)
    return pid


_JUDGE_ID = re.compile(r"[a-z0-9:-]+-[0-9a-f]{12}")
_HEADING = re.compile(r"^\s*(?:#{1,6}|\*\*|__)")  # a Markdown heading or a line that opens in bold
# what a judge's heading line may hold besides its id: markup, a number, punctuation, the words «judge» and «id»
_HEAD_MARKUP = re.compile(r"(?i)judge_id|judge|\bid\b|[#*_`>|\s\d.:()\[\]—–-]")


def panel_answers(text: str, members: list[str]) -> dict[str, str]:
    """{member id: its block of the panel's answer}: the lines under the line that names the member, up to the next
    such line. The line is `## <id>` as gate-panel.md asks, or the same in another dress (`**<id>**`,
    `## judge_id: <id> · gate cliche`, `### 2. <id>`): a heading or a bold line with one judge id, or a line of one judge
    id and markup only."""
    heads, pos = [], 0  # a heading line of any judge id ends the block before it; only members' blocks are kept
    for line in text.splitlines(keepends=True):
        ids = _JUDGE_ID.findall(line)
        if len(ids) == 1 and (_HEADING.match(line) or not _HEAD_MARKUP.sub("", line.replace(ids[0], ""))):
            heads.append((pos, pos + len(line), ids[0]))
        pos += len(line)
    out = {}
    for k, (_, end, jid) in enumerate(heads):
        stop = heads[k + 1][0] if k + 1 < len(heads) else len(text)
        if jid in members:
            out.setdefault(jid, text[end:stop].strip())
    return out


# ---------------------------------------------------------------- record

def record(folder: Path, refs: list[str], timeout: float = 120.0) -> str:
    state = folder / ".gates"
    near: list[Path] = []
    paths = {ref: transcript(ref, near) for ref in refs}
    deadline = time.time() + timeout
    done: dict[str, str] = {}
    while True:
        for ref, p in paths.items():
            if p and ref not in done:
                t = final_text(str(p))
                if t is not None:
                    done[ref] = t
        if len(done) == sum(1 for p in paths.values() if p) or time.time() >= deadline:
            break
        time.sleep(2)
    index = gstate.read(state / "requests.json")
    panels = gstate.read(state / "panels.json")
    verdicts, counts = {}, {}

    def take(jid: str | None, text: str) -> str:
        v = verdict(text)
        if v == "UNCLEAR":
            return "no verdict"
        if jid not in index:
            return "unknown judge_id"
        meta = index[jid]
        verdicts[jid] = {"verdict": "PASSED" if v == "APPROVED" else ("NOT PASSED" if v == "NOT APPROVED" else v),
                         "answer": v, "text": text, "gate": meta.get("gate"), "unit": meta.get("unit"),
                         "time": time.strftime("%Y-%m-%d %H:%M:%S")}
        return v

    judged = 0  # judges, a panel's members each counted (a panel with no transcript counts once: its id is unknown)
    for ref, p in paths.items():
        jid = judge_id(str(p)) if p else None
        members = panels.get(jid, []) if jid else []
        if p is None or ref not in done:
            keys = ["no transcript" if p is None else "not finished"] * max(len(members), 1)
        elif members:
            answers = panel_answers(done[ref].strip(), members)
            keys = [take(m, answers.get(m, "")) for m in members]
        else:
            keys = [take(jid, done[ref].strip())]
        judged += len(keys)
        for key in keys:
            counts[key] = counts.get(key, 0) + 1
    try:
        gstate.update(state / "verdicts.json", lambda d: d.update(verdicts))
    except OSError as e:
        return f"could not record the verdicts in {state / 'verdicts.json'}: {e}"
    return f"recorded {len(verdicts)} of {judged}: " + ", ".join(f"{k} {n}" for k, n in sorted(counts.items()))


# ---------------------------------------------------------------- report

def report_path(folder: Path, name: str) -> Path:
    return folder / ".gates" / f"report-{re.sub(r'[^A-Za-z0-9.]+', '_', name)}.md"


def _points(text: str) -> tuple[str, int]:
    """A NOT PASSED answer without its verdict line and code fences, and the number of places it lists."""
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("```")]
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and verdict(lines[0]) in ("NOT PASSED", "NOT APPROVED"):
        lines.pop(0)
    body = "\n".join(lines).strip()
    return body, max(1, sum(1 for ln in lines if re.match(r"\s*[-*•]\s|\s*\d+[.)]\s", ln)))


def report(folder: Path, name: str) -> str:
    """Write the report of the last gate run on `name` and return the runner's one-line answer."""
    state = folder / ".gates"
    run = gstate.read(state / "due.json").get(name) or {}
    verdicts = gstate.read(state / "verdicts.json")
    index = gstate.read(state / "requests.json")
    ids = run.get("all", [])
    failed = [j for j in ids if verdicts.get(j, {}).get("verdict") == "NOT PASSED"]
    undecided = [j for j in ids if j not in verdicts]
    path = report_path(folder, name)
    if not failed and not undecided:
        line = "PASSED"
        body = f"# Gate report · {name}\n\nPASSED: every one of the {len(ids)} judges of this run passed.\n"
    else:
        blocks, places = [], 0
        for k, j in enumerate(failed, 1):
            v = verdicts[j]
            text, n = _points(v.get("text", ""))
            places += n
            blocks.append(f"## {k}. {v.get('gate') or index.get(j, {}).get('gate', '?')} · "
                          f"{v.get('unit') or index.get(j, {}).get('unit', '')}\n\n{text}\n")
        if undecided:
            places += len(undecided)
            blocks.append(f"## No verdict ({len(undecided)})\n\nThese judges gave no verdict: nothing to fix for "
                          "them in the file. They run again on the next write of the file.\n\n" +
                          "".join(f"- {index.get(j, {}).get('gate', '?')} · {index.get(j, {}).get('unit', '')}\n"
                                  for j in undecided))
        line = f"NOT PASSED — {places} place{'' if places == 1 else 's'}, details in {path}"
        passed = len(ids) - len(failed) - len(undecided)
        body = (f"# Gate report · {name}\n\n{line.split(', details')[0]} ({len(ids)} judges: {passed} passed, "
                f"{len(failed)} not passed, {len(undecided)} with no verdict).\n\n"
                "Fix the file at each place below, point by point. Do not argue with a judge and do not edit another "
                "stage's file. Then write the file again: the gates run again, and only the judges whose input "
                "changed run again.\n\n" + "\n".join(blocks))
    try:
        path.write_text(body, encoding="utf-8")
    except OSError as e:
        return f"NOT PASSED — the report could not be written ({e})"
    return line


# ---------------------------------------------------------------- main

def _opt(argv: list[str], flag: str, default: float) -> tuple[list[str], float | None]:
    if flag not in argv:
        return argv, default
    k = argv.index(flag)
    try:
        return argv[:k] + argv[k + 2:], float(argv[k + 1])
    except (IndexError, ValueError):
        return argv, None


def main(argv: list[str]) -> int:
    cmd, args = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "next":
        args, most = _opt(args, "--max", ROUND)
        if len(args) != 2 or not most:
            print(USAGE)
            return 0
        print(next_round(Path(args[0]), args[1], int(most)))
    elif cmd == "record":
        args, timeout = _opt(args, "--timeout", 120.0)
        if len(args) < 2 or timeout is None:
            print(USAGE)
            return 0
        print(record(Path(args[0]), args[1:], timeout))
    elif cmd == "report":
        if len(args) != 2:
            print(USAGE)
            return 0
        print(report(Path(args[0]), args[1]))
    else:
        print(USAGE)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:  # noqa: BLE001 — the runner must see it, and the exit stays 0
        print(f"collect_judges failed: {e!r}")
        sys.exit(0)
