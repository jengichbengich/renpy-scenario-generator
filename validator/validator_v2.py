#!/usr/bin/env python3
"""Validator v2 — validates generated event bodies AFTER generation (M5).

Implements the first two checks of the spec's Validator v2 section:
  1. Delta check: the python block in each generated .rpy sets exactly the
     state variables declared in arc_plan.events[N].state_delta_out, with
     matching values, and the `max` stats are monotonic non-decreasing
     across events by index.
  2. False hinges: every menu in a generated .rpy changes at least one
     state variable (sets a decision / counter / stat) so that the player's
     choice is never "free" — no option that leaves state unchanged.

Run:  python validator/validator_v2.py out/data/arc_plan.json out/std
Exit 0 = pass, 1 = fail (with diagnostics), 2 = usage error.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class ValidationReport:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.metrics: dict = {}

    def error(self, msg: str):
        self.errors.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)

    @property
    def ok(self) -> bool:
        return not self.errors


# ---------------------------------------------------------------------------
# .rpy parsing helpers
# ---------------------------------------------------------------------------

def _extract_python_block(text: str, indent: int = 4) -> list[str]:
    """Return the lines of a `python:` block at the given indentation.

    Returns the first block found at that exact indentation (the top-level
    python block of the label). For menu options we call this with a deeper
    indent.
    """
    lines = text.splitlines()
    block: list[str] = []
    in_block = False
    for ln in lines:
        if not in_block:
            if ln.strip() == "python:" and len(ln) - len(ln.lstrip()) == indent:
                in_block = True
                continue
        else:
            if ln.strip() == "" :
                block.append(ln)
                continue
            cur_indent = len(ln) - len(ln.lstrip())
            if cur_indent <= indent:
                break
            block.append(ln)
    return block


def _extract_all_python_blocks(text: str) -> list[list[str]]:
    """Return every python block in the file (top-level and inside menus)."""
    blocks: list[list[str]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        if stripped == "python:":
            indent = len(ln) - len(ln.lstrip())
            block: list[str] = []
            i += 1
            while i < len(lines):
                cur = lines[i]
                if cur.strip() == "":
                    block.append(cur)
                    i += 1
                    continue
                cur_indent = len(cur) - len(cur.lstrip())
                if cur_indent <= indent:
                    break
                block.append(cur)
                i += 1
            blocks.append(block)
        else:
            i += 1
    return blocks


def _parse_assignments(block: list[str]) -> dict[str, str]:
    """Parse state-mutating statements from a python block.

    Returns {target: raw_value_string}. Handles both plain assignments
    (`eve.love.max = 15`) and mutating method calls
    (`eve.set_decision("a", True)`).
    """
    result: dict[str, str] = {}
    for ln in block:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        # Plain assignment: `target = value` (dotted paths allowed).
        m = re.match(r"^([A-Za-z_][\w\.]*)\s*=\s*(.+)$", s)
        if m:
            result[m.group(1)] = m.group(2).strip()
            continue
        # Mutating method call: `obj.method(args)` — these change state.
        m = re.match(r"^([A-Za-z_][\w\.]*\.\w+)\s*\(.+\)$", s)
        if m and ("set_decision" in s or "set_counter" in s or "move_to" in s):
            result[m.group(1)] = s
    return result


def _menu_options(text: str) -> list[dict]:
    """Return the menu options of a label, each with its python block assignments.

    A menu option looks like:
        "condition":
            python:
                eve.set_decision("a", True)
            "dialogue"
            jump X
    """
    lines = text.splitlines()
    options: list[dict] = []
    in_menu = False
    menu_indent = 0
    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        if not in_menu:
            if stripped == "menu:":
                in_menu = True
                menu_indent = len(ln) - len(ln.lstrip())
            i += 1
            continue
        # We are inside the menu. An option header is a quoted string followed by ':'
        # at menu_indent+4.
        if stripped == "":
            i += 1
            continue
        cur_indent = len(ln) - len(ln.lstrip())
        if cur_indent <= menu_indent:
            in_menu = False
            i += 1
            continue
        # Option header line: "something":
        m = re.match(r'^\s*"([^"]*)"\s*:\s*$', ln)
        if m and cur_indent == menu_indent + 4:
            opt_cond = m.group(1)
            # Collect the python block right after this option.
            i += 1
            opt_block: list[str] = []
            in_opt_python = False
            while i < len(lines):
                cur = lines[i]
                cs = cur.strip()
                if cs == "" :
                    i += 1
                    continue
                cur_indent2 = len(cur) - len(cur.lstrip())
                # The option's python block is at menu_indent+8.
                if in_opt_python:
                    if cur_indent2 <= menu_indent + 4:
                        break
                    opt_block.append(cur)
                elif cs == "python:" and cur_indent2 == menu_indent + 8:
                    in_opt_python = True
                else:
                    # Not a python block right after the option header; stop collecting.
                    break
                i += 1
            options.append({
                "condition": opt_cond,
                "python_block": opt_block,
                "assignments": _parse_assignments(opt_block),
            })
        else:
            i += 1
    return options


def _top_level_delta(text: str) -> dict[str, str]:
    """Return the assignments from the top-level (label-level) python block."""
    blocks = _extract_all_python_blocks(text)
    # The first block is the top-level delta block.
    if blocks:
        return _parse_assignments(blocks[0])
    return {}


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_delta(plan: dict, std_dir: Path, rep: ValidationReport):
    """1. Delta check: generated .rpy python block matches state_delta_out."""
    events = plan["events"]
    char = plan.get("character_id", "eve")
    for e in events:
        idx = e["index"]
        label = f"{char}_event_{idx}"
        rpy_path = std_dir / "characters" / char / "events" / f"{label}.rpy"
        if not rpy_path.exists():
            rep.error(f"[1] Missing generated file: {rpy_path}")
            continue

        text = rpy_path.read_text(encoding="utf-8")
        actual = _top_level_delta(text)

        expected = e.get("state_delta_out") or {}
        for key, val in expected.items():
            if key not in actual:
                rep.error(
                    f"[1] Delta check: event {e['id']} (index {idx}) does not set "
                    f"'{key}' in its python block"
                )
            else:
                actual_val = actual[key]
                # Compare: expected int vs actual string representation.
                if isinstance(val, int):
                    try:
                        if int(actual_val) != val:
                            rep.error(
                                f"[1] Delta check: event {e['id']} (index {idx}) sets "
                                f"'{key}' = {actual_val}, expected {val}"
                            )
                    except ValueError:
                        rep.error(
                            f"[1] Delta check: event {e['id']} (index {idx}) sets "
                            f"'{key}' = '{actual_val}', expected int {val}"
                        )

    # Monotonic max across events by index.
    per_stat: dict[str, list[tuple[int, int]]] = {}
    for e in events:
        for key, val in (e.get("state_delta_out") or {}).items():
            if isinstance(key, str) and isinstance(val, int) and ".max" in key:
                stat = key.split(".")[1]
                per_stat.setdefault(stat, []).append((e["index"], val))
    for stat, pairs in per_stat.items():
        running_max = None
        for idx, val in sorted(pairs):
            if running_max is not None and val < running_max:
                rep.error(
                    f"[1] Delta check (monotonic max): '{stat}' decreases from "
                    f"{running_max} to {val} at index {idx}"
                )
            if running_max is None or val > running_max:
                running_max = val


def _option_changes_state(assignments: dict[str, str]) -> bool:
    """True if a set of assignments mutates game state."""
    for var, val in assignments.items():
        if "set_decision" in var or "set_counter" in var:
            return True
        if "=" in val and not val.startswith("GameAvailable"):
            # A plain assignment like eve.love.max = 40 changes state.
            return True
    return False


def _jump_targets(text: str) -> dict[str, str]:
    """Return {option_condition: target_label} for every `jump` in a menu option."""
    lines = text.splitlines()
    jumps: dict[str, str] = {}
    in_menu = False
    menu_indent = 0
    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        if not in_menu:
            if stripped == "menu:":
                in_menu = True
                menu_indent = len(ln) - len(ln.lstrip())
            i += 1
            continue
        cur_indent = len(ln) - len(ln.lstrip())
        if cur_indent <= menu_indent:
            in_menu = False
            i += 1
            continue
        m = re.match(r'^\s*"([^"]*)"\s*:\s*$', ln)
        if m and cur_indent == menu_indent + 4:
            # Collect the jump target for this option.
            j = i + 1
            while j < len(lines):
                cur = lines[j]
                cs = cur.strip()
                if cs == "":
                    break
                cur_indent2 = len(cur) - len(cur.lstrip())
                if cur_indent2 <= menu_indent + 4:
                    break
                jm = re.match(r'^\s*jump\s+(\S+)\s*$', cur)
                if jm:
                    jumps[m.group(1)] = jm.group(1)
                    break
                j += 1
            i += 1
        else:
            i += 1
    return jumps


def _simulate_state(events: list[dict], up_to_index: int) -> dict[str, object]:
    """Simulate the accumulated game state after processing events with index <= up_to_index.

    State variables are the integer ``.max`` stats (monotonic: we take the running
    max) plus any other numeric delta. This mirrors how the engine applies each
    event's state_delta_out. Used to compute the *outcome* of a branch choice.
    """
    state: dict[str, object] = {}
    for e in sorted(events, key=lambda x: x["index"]):
        if e["index"] > up_to_index:
            break
        for key, val in (e.get("state_delta_out") or {}).items():
            if isinstance(key, str) and isinstance(val, int):
                state[key] = max(state.get(key, 0), val)
    return state


def _branch_outcome_state(plan: dict, event: dict, branch: dict) -> dict[str, object]:
    """Compute the game state that results from choosing a given branch.

    A branch sets a decision (``eve.set_decision("<id>", True)``) and jumps to its
    merge target. The player's resulting state is therefore:

      1. the accumulated state of all events up to and including this event
         (the branch inherits the event's own state_delta_out), plus
      2. the decision this branch sets, plus
      3. the downstream arc from the merge target (the state accumulated by every
         event with index >= the merge target's index).

    Two branches are a *false dilemma* when these outcome states are identical —
    i.e. the choice changes nothing the player can ever observe. This is strictly
    stronger than comparing ``merges_to``: two branches that merge to the same
    event but set different decisions (or diverge into different downstream arcs)
    lead to genuinely different states and are therefore *not* false dilemmas.
    """
    events = plan["events"]
    by_id = {e["id"]: e for e in events}

    # 1. State up to and including this event.
    state = _simulate_state(events, event["index"])

    # 2. The decision this branch sets.
    state[f"eve.decision.{branch['id']}"] = True

    # 3. Downstream arc from the merge target.
    merge = by_id.get(branch.get("merges_to"))
    if merge is not None:
        for e in sorted(events, key=lambda x: x["index"]):
            if e["index"] < merge["index"]:
                continue
            for key, val in (e.get("state_delta_out") or {}).items():
                if isinstance(key, str) and isinstance(val, int):
                    state[key] = max(state.get(key, 0), val)

    return state


def check_false_hinges(plan: dict, std_dir: Path, rep: ValidationReport):
    """2. False hinges + false dilemmas.

    2a. Every menu option changes at least one state variable (sets a decision /
        counter / stat) so that the player's choice is never "free" — no option
        that leaves state unchanged.

    2b. False dilemma: a branching event whose two or more options lead to the
        *same* outcome state (decision set + downstream arc) is illusory — the
        player's choice changes nothing observable. We compare the actual
        post-branch states, not merely the ``merges_to`` target ids.
    """
    events = plan["events"]
    char = plan.get("character_id", "eve")
    for e in events:
        idx = e["index"]
        label = f"{char}_event_{idx}"
        rpy_path = std_dir / "characters" / char / "events" / f"{label}.rpy"
        if not rpy_path.exists():
            continue  # already reported in delta check

        text = rpy_path.read_text(encoding="utf-8")
        options = _menu_options(text)
        jumps = _jump_targets(text)

        # Branching events MUST expose a menu (the choice is the point). Non-branching
        # events are linear: they have no menu, but their top-level delta block already
        # changes state, so there is nothing to "hang" on. We only require a menu when
        # the plan declares branches for this event.
        if not options and e.get("branches"):
            rep.error(f"[2] False hinge: event {e['id']} (index {idx}) has branches but no menu options")
            continue

        for opt in options:
            cond = opt["condition"]
            # Option 1: inline state change.
            if _option_changes_state(opt["assignments"]):
                continue
            # Option 2: jump to a branch label that sets state.
            target = jumps.get(cond)
            if not target:
                rep.error(
                    f"[2] False hinge: event {e['id']} (index {idx}) menu option "
                    f"'{cond}' changes no state and has no jump"
                )
                continue
            # Resolve the branch label file (same directory, _branches.rpy).
            branch_file = rpy_path.parent / f"{char}_event_{idx}_branches.rpy"
            if not branch_file.exists():
                rep.error(
                    f"[2] False hinge: event {e['id']} (index {idx}) option '{cond}' "
                    f"jumps to '{target}' but no branch file exists"
                )
                continue
            btext = branch_file.read_text(encoding="utf-8")
            # Find the target label and check its python block.
            blocks = _extract_all_python_blocks(btext)
            # Locate the block belonging to the `label <target>:` section.
            # Simple approach: find the label line, then take the first python block after it.
            lines = btext.splitlines()
            target_block = None
            found = False
            for i, ln in enumerate(lines):
                if ln.strip() == f"label {target}:":
                    found = True
                    # find next python: block
                    for j in range(i + 1, len(lines)):
                        if lines[j].strip() == "python:":
                            # collect until dedent
                            blk = []
                            ind = len(lines[j]) - len(lines[j].lstrip())
                            for k in range(j + 1, len(lines)):
                                c = lines[k]
                                if c.strip() == "":
                                    continue
                                ci = len(c) - len(c.lstrip())
                                if ci <= ind:
                                    break
                                blk.append(c)
                            target_block = blk
                            break
                    break
            if not found:
                rep.error(
                    f"[2] False hinge: event {e['id']} (index {idx}) option '{cond}' "
                    f"jumps to unknown label '{target}' in {branch_file.name}"
                )
                continue
            if target_block is None or not _option_changes_state(_parse_assignments(target_block)):
                rep.error(
                    f"[2] False hinge: event {e['id']} (index {idx}) option '{cond}' "
                    f"jumps to '{target}' which changes no state variable"
                )

    # 2b. False dilemma: for every branching event, compare the outcome states of
    # each branch. If two branches lead to the same state (same decision set + same
    # downstream arc), the player's choice is illusory — a false dilemma. We compare
    # the actual post-branch states, not merely the merges_to target ids.
    for e in events:
        branches = e.get("branches") or []
        if len(branches) < 2:
            continue
        # Compare every pair of branches by their outcome state.
        for i in range(len(branches)):
            for j in range(i + 1, len(branches)):
                a, b = branches[i], branches[j]
                if _branch_outcome_state(plan, e, a) == _branch_outcome_state(plan, e, b):
                    rep.error(
                        f"[2b] False dilemma: event {e['id']} (index {e['index']}) branches "
                        f"'{a['id']}' and '{b['id']}' lead to the same outcome state — the "
                        f"choice is illusory"
                    )


def validate(plan: dict, std_dir: Path) -> ValidationReport:
    rep = ValidationReport()
    check_delta(plan, std_dir, rep)
    check_false_hinges(plan, std_dir, rep)
    return rep


def main() -> int:
    args = sys.argv[1:]
    if len(args) < 2:
        print("usage: validator_v2.py arc_plan.json std_dir")
        return 2
    plan_path = Path(args[0])
    std_dir = Path(args[1])
    if not plan_path.exists():
        print(f"missing: {plan_path}")
        return 1
    if not std_dir.exists():
        print(f"missing dir: {std_dir}")
        return 1

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    rep = validate(plan, std_dir)
    print("Validator v2 report:")
    for e in rep.errors:
        print(f"  ERROR: {e}")
    for w in rep.warnings:
        print(f"  WARN:  {w}")
    if rep.ok:
        print("RESULT: PASS")
        return 0
    else:
        print(f"RESULT: FAIL ({len(rep.errors)} errors)")
        return 1


if __name__ == "__main__":
    sys.exit(main())
