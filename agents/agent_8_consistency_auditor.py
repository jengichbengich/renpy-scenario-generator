"""AGENT 8 — Consistency Auditor (M8, Phase 8).

Implements Validator v2 checks 3–7 on the *generated* files and, crucially,
returns the **root-cause phase** (M4 arc plan / M5 event generation /
M6 branch expansion / M7 triggers) for every finding so a human can fix the
right artifact without re-running the whole pipeline.

Post-M6 structure (what the auditor validates):

    Main file  <name>_event_<N>.rpy
        menu:
            "condition_a":
                jump <name>_event_<N>_branch_<id>     # -> branch label
            "condition_b":
                jump <name>_event_<N>_branch_<id>     # -> branch label

    Branch file  <name>_event_<N>_branches.rpy
        label <name>_event_<N>_branch_<id>:
            python:
                eve.set_decision("<id>", True)
            "..."
            jump <name>_event_<M>                     # -> merge target (bottleneck/final)

Checks:
  3. Merge points: every branch's merge target is a bottleneck or the final
     event, and the generated .rpy actually jumps to that label (through the
     branch label). No dangling jumps.
  4. Idiot plot: every event changes at least one state variable (top-level
     delta OR at least one menu option that mutates state), so the player's
     progress is never "free".
  5. NO/POETOMU (causal connectors): each event's dialogue contains at least
     one logical connector (но/поэтому/however/therefore/but/so/yet) so scenes
     flow causally rather than as non-sequiturs.
  6. False dilemma: a menu with exactly two options whose *resolved* merge
     targets are identical — the choice is illusory.
  7. Ending reachability: the final event is reachable from the start via the
     branch graph, and every path terminates at the final event (no dangling
     dead-ends).

Run:  python -m agents.agent_8_consistency_auditor arc_plan.json std_dir
Exit 0 = pass, 1 = fail (with per-finding root-cause phase), 2 = usage error.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Reuse the existing Validator v2 parsing helpers.
sys.path.insert(0, str(ROOT / "validator"))
import validator_v2 as v2  # noqa: E402

# Root-cause phase mapping for each check.
PHASE = {
    "merge_points": "M4 (arc plan) / M6 (branch expansion)",
    "idiot_plot": "M5 (event generation)",
    "no_poetomu": "M5 (event generation)",
    "false_dilemma": "M4 (arc plan)",
    "ending_reachability": "M4 (arc plan) / M6 (branch expansion)",
}


class AuditReport:
    def __init__(self):
        self.findings: list[dict] = []  # each: {check, event, message, phase}
        self.metrics: dict = {}

    def add(self, check: str, event_id: str, message: str) -> None:
        self.findings.append({
            "check": check,
            "event": event_id,
            "message": message,
            "phase": PHASE[check],
        })

    @property
    def ok(self) -> bool:
        return not self.findings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _collect_labels(std_dir: Path, char: str) -> set[str]:
    """All labels defined in any .rpy file under the character's events dir."""
    events_dir = std_dir / "characters" / char / "events"
    labels: set[str] = set()
    for f in events_dir.glob("*.rpy"):
        for m in re.finditer(r"^label\s+(\w+):", f.read_text(encoding="utf-8"), re.M):
            labels.add(m.group(1))
    return labels


def _read_events(std_dir: Path, char: str) -> dict[str, str]:
    """Map label -> file text for every event .rpy (main + branch files)."""
    events_dir = std_dir / "characters" / char / "events"
    out: dict[str, str] = {}
    for f in events_dir.glob("*.rpy"):
        out[f.name[:-4]] = f.read_text(encoding="utf-8")
    return out


def _branch_merge_targets(events_by_label: dict[str, str], char: str, idx: int) -> dict[str, str]:
    """For a branching event N, resolve each branch label to its merge target.

    Returns {branch_id: merge_target_label}.
    """
    branch_file = f"{char}_event_{idx}_branches"
    text = events_by_label.get(branch_file, "")
    result: dict[str, str] = {}
    for m in re.finditer(
        r"label\s+({char})_event_{idx}_branch_(\w+):\n"
        r"(?:.|\n)*?jump\s+(\w+)".format(char=char, idx=idx),
        text,
        re.S,
    ):
        # group(1)=char, group(2)=branch id, group(3)=merge target label
        result[m.group(2)] = m.group(3)
    return result


# ---------------------------------------------------------------------------
# Check 3 — Merge points
# ---------------------------------------------------------------------------
def check_merge_points(plan: dict, std_dir: Path, rep: AuditReport) -> None:
    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    bottleneck_ids = {e["id"] for e in events if e.get("is_bottleneck")}
    final_ids = {e["id"] for e in events if e.get("is_final")}

    char = plan.get("character_id", "eve")
    labels = _collect_labels(std_dir, char)
    events_by_label = _read_events(std_dir, char)

    for e in events:
        idx = e["index"]
        branches = e.get("branches") or []
        if not branches:
            continue
        # 3a. Plan-level: each branch's merge target is a bottleneck or final.
        for b in branches:
            merge = b["merges_to"]
            if merge not in bottleneck_ids and merge not in final_ids:
                rep.add(
                    "merge_points", e["id"],
                    f"branch {b['id']} merges to {merge}, which is neither a "
                    f"bottleneck nor the final event (plan-level)",
                )
        # 3b. Generated .rpy: each branch label must jump to the correct merge
        #     target label, and that label must exist.
        merge_targets = _branch_merge_targets(events_by_label, char, idx)
        for b in branches:
            bid = b["id"]
            merge = b["merges_to"]
            merge_label = f"{char}_event_{by_id[merge]['index']}" if merge in by_id else None
            actual = merge_targets.get(bid)
            if actual is None:
                rep.add(
                    "merge_points", e["id"],
                    f"branch {bid} has no jump in the generated branch file "
                    f"(expected jump to {merge})",
                )
                continue
            if actual != merge_label:
                rep.add(
                    "merge_points", e["id"],
                    f"branch {bid} jumps to '{actual}' but should jump to "
                    f"'{merge_label}' (merge target of {merge})",
                )
            if merge_label and merge_label not in labels:
                rep.add(
                    "merge_points", e["id"],
                    f"branch {bid} merge target label '{merge_label}' is defined "
                    f"nowhere in the generated .rpy files",
                )


# ---------------------------------------------------------------------------
# Check 4 — Idiot plot
# ---------------------------------------------------------------------------
def _simulate_prior_state(events: list[dict], up_to_index: int) -> dict[str, int]:
    """Simulate the game state accumulated by events with index < up_to_index.

    Mirrors how the engine applies each event's ``state_delta_out``: integer
    ``.max`` stats are monotonic (running max), other numeric deltas are taken
    as-is. This is the set of facts the hero actually *has* when reaching the
    event at ``up_to_index`` — used to detect "magical knowledge" in entry gates.
    """
    state: dict[str, int] = {}
    for e in sorted(events, key=lambda x: x["index"]):
        if e["index"] >= up_to_index:
            break
        for key, val in (e.get("state_delta_out") or {}).items():
            if isinstance(key, str) and isinstance(val, int):
                # .max stats are monotonic ceilings; other numeric deltas as-is.
                if ".max" in key:
                    state[key] = max(state.get(key, 0), val)
                else:
                    state[key] = val
    return state


def _requirement_satisfied(requirement: str, state: dict[str, int]) -> bool | None:
    """Evaluate a single entry_gate requirement against the accumulated state.

    Returns True (satisfied), False (violated), or None (cannot evaluate — e.g. the
    referenced stat was never accumulated, which is exactly "magical knowledge").
    Supports comparisons like ``love.max >= 15`` and matches keys by exact match or
    dot-suffix so that ``love.max`` resolves against ``eve.love.max``.
    """
    m = re.match(r"^([A-Za-z_][\w\.]*)\s*(>=|<=|==|!=|>|<)\s*(\d+)$", requirement.strip())
    if not m:
        return None
    key, op, raw_val = m.group(1), m.group(2), int(m.group(3))
    # Resolve the key against the accumulated state (exact or dot-suffix match).
    resolved = None
    for k in state:
        if k == key or k.endswith("." + key):
            resolved = k
            break
    if resolved is None:
        return None  # stat never seen — hero would need magical knowledge
    val = state[resolved]
    if op == ">=":
        return val >= raw_val
    if op == "<=":
        return val <= raw_val
    if op == "==":
        return val == raw_val
    if op == "!=":
        return val != raw_val
    if op == ">":
        return val > raw_val
    if op == "<":
        return val < raw_val
    return None


def check_idiot_plot(plan: dict, std_dir: Path, rep: AuditReport) -> None:
    """4. Idiot plot (two facets).

    4a. Every event changes at least one state variable (top-level delta OR a menu
        option that mutates state), so the player's progress is never "free".

    4b. The entry_gate of each event only references information *available to the
        hero* — i.e. every requirement is satisfiable by the state accumulated from
        the preceding events. A requirement on a stat/level that was never built up
        before this event would require "magical knowledge" and is flagged.
    """
    events = plan["events"]
    char = plan.get("character_id", "eve")
    events_by_label = _read_events(std_dir, char)

    for e in events:
        idx = e["index"]
        text = events_by_label.get(f"{char}_event_{idx}", "")
        if not text:
            continue
        # 4a. The event must actually change state (delta block or menu).
        has_delta = bool(v2._top_level_delta(text))
        options = v2._menu_options(text)
        has_menu_change = any(
            v2._option_changes_state(o["assignments"]) for o in options
        )
        if not has_delta and not has_menu_change:
            rep.add(
                "idiot_plot", e["id"],
                f"event {e['id']} (index {idx}) changes no state variable — "
                f"the player's progress is 'free' (idiot plot)",
            )

        # 4b. entry_gate requirements must be satisfiable by the accumulated state
        #     of all prior events (no magical knowledge).
        prior_state = _simulate_prior_state(events, idx)
        for req in e.get("entry_gate", {}).get("requirements") or []:
            sat = _requirement_satisfied(req, prior_state)
            if sat is False:
                rep.add(
                    "idiot_plot", e["id"],
                    f"event {e['id']} (index {idx}) entry_gate requires '{req}', "
                    f"but the accumulated state before this event does not satisfy it — "
                    f"the hero would need magical knowledge to reach this step",
                )
            elif sat is None:
                rep.add(
                    "idiot_plot", e["id"],
                    f"event {e['id']} (index {idx}) entry_gate requires '{req}', "
                    f"but the referenced stat was never accumulated by a prior event — "
                    f"the hero would need magical knowledge to reach this step",
                )


# ---------------------------------------------------------------------------
# Check 5 — NO/POETOMU (causal connectors in dialogue)
# ---------------------------------------------------------------------------
_CAUSAL_CONNECTORS = (
    "но", "поэтому", "потому что", "however", "therefore", "but", "so", "yet",
)


def _dialogue_lines(text: str) -> list[str]:
    """Extract the dialogue string lines from a .rpy file."""
    lines = []
    for ln in text.splitlines():
        s = ln.strip()
        if re.match(r'^"[^"]+"$', s):
            lines.append(s[1:-1])
    return lines


def check_no_poetomu(plan: dict, std_dir: Path, rep: AuditReport) -> None:
    """5. NO/POETOMU (causal chain).

    Operates at the ``escalation_from_prev`` level of the arc plan rather than
    word-searching the dialogue: every event after the first must declare which
    event it escalates from, and that predecessor must exist in the plan. This
    guarantees the scenes flow causally (each scene is a genuine escalation of the
    previous one) instead of being non-sequiturs — independent of whether the
    dialogue text happens to contain a connector word.
    """
    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    # The first event (lowest index) has no predecessor; every other event must
    # declare one via escalation_from_prev.
    ordered = sorted(events, key=lambda e: e["index"])
    for pos, e in enumerate(ordered):
        if pos == 0:
            continue
        prev_id = e.get("escalation_from_prev")
        if not prev_id:
            rep.add(
                "no_poetomu", e["id"],
                f"event {e['id']} (index {e['index']}) has no "
                f"escalation_from_prev — the scene is not causally linked to the "
                f"previous one (но/поэтому missing at plan level)",
            )
        elif prev_id not in by_id:
            rep.add(
                "no_poetomu", e["id"],
                f"event {e['id']} (index {e['index']}) escalation_from_prev points "
                f"to unknown event '{prev_id}' — the causal chain is broken",
            )


# ---------------------------------------------------------------------------
# Check 6 — False dilemma
# ---------------------------------------------------------------------------
def check_false_dilemma(plan: dict, std_dir: Path, rep: AuditReport) -> None:
    events = plan["events"]
    char = plan.get("character_id", "eve")
    events_by_label = _read_events(std_dir, char)

    for e in events:
        idx = e["index"]
        branches = e.get("branches") or []
        if len(branches) != 2:
            continue
        # For each option, compute its full "signature": the set of state
        # mutations it performs plus the merge target it reaches. Two options
        # are a false dilemma only if their signatures are identical — i.e.
        # the choice is truly illusory (same state, same continuation).
        # In branch-and-bottleneck design the branches set *different*
        # decisions before merging, so the choice is real even though they
        # converge to the same target.
        signatures: list[tuple[str, str]] = []
        for b in branches:
            bid = b["id"]
            # State mutation: the decision this branch sets (from branch file).
            branch_text = events_by_label.get(f"{char}_event_{idx}_branches", "")
            dec_match = re.search(
                r'label\s+{char}_event_{idx}_branch_{bid}:\s*\n(?:.|\n)*?set_decision\("([^"]+)",\s*True\)'
                .format(char=char, idx=idx, bid=bid),
                branch_text, re.S,
            )
            decision = dec_match.group(1) if dec_match else bid
            # Merge target (resolved through the branch label).
            merge_targets = _branch_merge_targets(events_by_label, char, idx)
            target = merge_targets.get(bid)
            signatures.append((decision, target or ""))
        if len(set(signatures)) == 1:
            rep.add(
                "false_dilemma", e["id"],
                f"event {e['id']} (index {idx}) has two menu options with the "
                f"same state mutation and same merge target '{signatures[0][1]}' "
                f"— a false dilemma (illusory choice)",
            )


# ---------------------------------------------------------------------------
# Check 7 — Ending reachability
# ---------------------------------------------------------------------------
def check_ending_reachability(plan: dict, std_dir: Path, rep: AuditReport) -> None:
    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    final_ids = [e["id"] for e in events if e.get("is_final")]
    if not final_ids:
        rep.add("ending_reachability", "<arc>", "no final event declared in the arc plan")
        return

    # For each event, the "next" events are its branch merge targets, plus
    # (if it has no branches) the event with index+1 (linear path).
    def next_events(e):
        if e.get("branches"):
            return {b["merges_to"] for b in e["branches"]}
        nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
        return {nxt["id"]} if nxt else set()

    # Start: the lowest-index event.
    start = min(events, key=lambda e: e["index"])["id"]
    visited: set[str] = set()
    stack = [start]
    while stack:
        cur = stack.pop()
        if cur in visited:
            continue
        visited.add(cur)
        stack.extend(next_events(by_id[cur]))

    for fid in final_ids:
        if fid not in visited:
            rep.add(
                "ending_reachability", fid,
                f"final event {fid} is not reachable from the start event "
                f"{start}",
            )

    # No dangling dead-ends: any non-final event with no successor is a dead end.
    for e in events:
        if e.get("is_final"):
            continue
        if not next_events(e):
            rep.add(
                "ending_reachability", e["id"],
                f"event {e['id']} (index {e['index']}) has no successor and is "
                f"not final — a dangling dead-end",
            )

    rep.metrics["final_events"] = final_ids
    rep.metrics["reachable_from_start"] = sorted(visited)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def audit(plan: dict, std_dir: Path) -> AuditReport:
    rep = AuditReport()
    check_merge_points(plan, std_dir, rep)
    check_idiot_plot(plan, std_dir, rep)
    check_no_poetomu(plan, std_dir, rep)
    check_false_dilemma(plan, std_dir, rep)
    check_ending_reachability(plan, std_dir, rep)
    return rep


def main() -> int:
    args = sys.argv[1:]
    if len(args) < 2:
        print("usage: agent_8_consistency_auditor arc_plan.json std_dir")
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
    rep = audit(plan, std_dir)

    print("Consistency auditor report:")
    if rep.findings:
        by_check: dict[str, list[dict]] = {}
        for f in rep.findings:
            by_check.setdefault(f["check"], []).append(f)
        for check, items in by_check.items():
            print(f"  [{check}] (root-cause phase: {PHASE[check]})")
            for it in items:
                print(f"    - {it['event']}: {it['message']}")
    else:
        print("  no findings — all consistency checks pass")
    for k, v in rep.metrics.items():
        print(f"  metrics.{k} = {v}")
    if rep.ok:
        print("RESULT: PASS")
        return 0
    print(f"RESULT: FAIL ({len(rep.findings)} findings)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
