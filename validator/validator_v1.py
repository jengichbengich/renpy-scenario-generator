#!/usr/bin/env python3
"""Validator v1 — validates arc_plan.json BEFORE event bodies are generated.

Implements all 8 checks from the spec (section 6.9):
  1. Reachability: BFS from start state — every event reachable.
  2. Dead events: no event without incoming edges and not is_final.
  3. Monotonic max: for each character, `max` never decreases by event index.
  4. current_step <= max: the arc step does not overtake the ceiling.
  5. Bottleneck validity: every branch has a merge point or is_final.
  6. Budget: max_branches_per_node / max_endings / max_depth not exceeded.
  7. Combinatorial cost: number of paths and nodes for the chosen pattern,
     compared against Time Cave / Branch-and-Bottleneck (formulas from HTML).
  8. Cooldown sanity: a cooldown never blocks the only path to the next
     bottleneck.

Run:  python validator/validator_v1.py out/data/arc_plan.json
Exit 0 = pass, 1 = fail (with diagnostics), 2 = usage error.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict, deque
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


def load_plan(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _stat_max(event, stat: str):
    """Return the max value for `stat` set by this event's state_delta_out, or None."""
    for key, val in (event.get("state_delta_out") or {}).items():
        if isinstance(key, str) and key.startswith(f"eve.{stat}.max"):
            return val
    return None


def check_reachability(plan: dict, rep: ValidationReport):
    """1. Reachability — two complementary checks.

    1a. Topological reachability (BFS): every event is reachable from the start
        event via linear N->N+1 edges and branch-merge edges.
    1b. Semantic reachability (state simulation): walking the events in index
        order and applying each event's state_delta_out, every event's
        entry_gate.requirements must be satisfiable by the state accumulated from
        earlier events. This catches the case where an event is topologically
        reachable but its step threshold (e.g. love.max >= 40) has not yet been
        raised by a prior event — i.e. it is unreachable by *state*.
    """
    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    # Build graph: main linear edges (N -> N+1) plus branch edges.
    adj: dict[str, list[str]] = defaultdict(list)
    for e in events:
        nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
        if nxt:
            adj[e["id"]].append(nxt["id"])
        for b in (e.get("branches") or []):
            adj[e["id"]].append(b["merges_to"])
    # Start = lowest index.
    start = min(events, key=lambda e: e["index"])["id"]
    seen = {start}
    q = deque([start])
    while q:
        cur = q.popleft()
        for n in adj[cur]:
            if n not in seen:
                seen.add(n)
                q.append(n)
    for e in events:
        if e["id"] not in seen:
            rep.error(f"[1] Unreachable event: {e['id']} (index {e['index']})")

    # 1b. Semantic reachability: simulate state and check entry_gate requirements.
    _check_semantic_reachability(events, rep)


def _requirement_satisfied(req: str, state: dict[str, int]) -> bool:
    """Return True if a single requirement string is satisfied by the simulated state.

    Supports the form ``<stat>.max >= <n>`` (and ``<char>.<stat>.max == <n>``).
    The requirement key may omit the character prefix (e.g. ``love.max``) while the
    simulated state stores it with the prefix (e.g. ``eve.love.max``); we therefore
    match by exact key first, then by dot-suffix. A requirement we cannot parse
    conservatively returns True (it is not treated as an unsatisfiable gate), so
    that unexpected requirement formats do not produce false positives.
    """
    m = re.match(r"^([A-Za-z_][\w.]*)\s*(>=|==)\s*(\d+)$", req.strip())
    if not m:
        return True
    key, op, val = m.group(1), m.group(2), int(m.group(3))
    # Resolve the requirement key against the simulated state: exact match first,
    # then a dot-suffix match so "love.max" resolves to "eve.love.max".
    cur = None
    if key in state:
        cur = state[key]
    else:
        for k, v in state.items():
            if k == key or k.endswith("." + key):
                cur = v
                break
    if cur is None:
        return False
    if op == ">=":
        return cur >= val
    return cur == val


def _check_semantic_reachability(events: list[dict], rep: ValidationReport) -> None:
    """Simulate state by walking events in index order and verifying that each
    event's entry_gate.requirements are met by the state accumulated from earlier
    events (an event must not unlock its own step)."""
    state: dict[str, int] = {}
    for e in sorted(events, key=lambda x: x["index"]):
        reqs = (e.get("entry_gate") or {}).get("requirements") or []
        for r in reqs:
            if not _requirement_satisfied(r, state):
                rep.error(
                    f"[1b] Semantically unreachable: event {e['id']} (index {e['index']}) "
                    f"requires '{r}' but the state accumulated from earlier events is "
                    f"{ {k: v for k, v in state.items() if k.startswith('eve.')} }"
                )
        # Apply this event's state delta to the simulated state (max stats are
        # monotonic non-decreasing; take the max so a later lower value does not
        # reduce the ceiling).
        for key, val in (e.get("state_delta_out") or {}).items():
            if isinstance(key, str) and isinstance(val, int):
                state[key] = max(state.get(key, 0), val)


def check_dead_events(plan: dict, rep: ValidationReport):
    """2. No event without incoming edges and not is_final."""
    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    incoming: set[str] = set()
    for e in events:
        nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
        if nxt:
            incoming.add(nxt["id"])
        for b in (e.get("branches") or []):
            incoming.add(b["merges_to"])
    # The start event (lowest index) is a root: it has an implicit incoming
    # edge from the game start, so it is not dead.
    start_id = min(events, key=lambda e: e["index"])["id"]
    for e in events:
        if e["id"] != start_id and e["id"] not in incoming and not e["is_final"]:
            rep.error(f"[2] Dead event (no incoming edges, not final): {e['id']} (index {e['index']})")


def check_monotonic_max(plan: dict, rep: ValidationReport):
    """3. For each character, `max` never decreases by event index."""
    events = sorted(plan["events"], key=lambda e: e["index"])
    # Collect (event_index, stat, max) triples.
    per_stat: dict[str, list] = defaultdict(list)
    for e in events:
        for key, val in (e.get("state_delta_out") or {}).items():
            if isinstance(key, str) and isinstance(val, int) and ".max" in key:
                stat = key.split(".")[1]  # e.g. "love"
                per_stat[stat].append((e["index"], val))
    for stat, pairs in per_stat.items():
        running_max = None
        for idx, val in sorted(pairs):
            if running_max is not None and val < running_max:
                rep.error(
                    f"[3] Monotonic max violated for '{stat}': index {idx} sets "
                    f"max={val}, which is lower than the running max {running_max}"
                )
            if running_max is None or val > running_max:
                running_max = val


def check_current_step_vs_max(plan: dict, rep: ValidationReport, character_card: dict | None):
    """4. current_step <= max: the arc step does not overtake the ceiling."""
    events = sorted(plan["events"], key=lambda e: e["index"])
    if character_card is None:
        return
    # Map step id -> required love.max threshold (from story_steps).
    step_reqs: dict[str, int] = {}
    for s in character_card.get("story_steps", []):
        reqs = s.get("requirements", [])
        for r in reqs:
            if "love.max >=" in r:
                try:
                    threshold = int(r.split(">=")[1].strip())
                    step_reqs[s["id"]] = threshold
                except (ValueError, IndexError):
                    pass
    # Track the running max of love.max as we walk events by index.
    # The requirement for event N's story step must be satisfiable by the state
    # accumulated from events BEFORE N (N must not unlock its own step).
    # The character starts with an initial love.max (from the card's
    # stats_initial) — that is part of the prior state and is what the engine
    # simulation uses as its starting point, so seed the running max from it
    # rather than 0. This makes the opening event's step satisfiable by the
    # character's initial state (no "magical knowledge") instead of requiring a
    # prior event to exist.
    init_love_max = (character_card.get("stats_initial") or {}).get("love") or {}
    running_max = int(init_love_max.get("max", 0)) if isinstance(init_love_max, dict) else 0
    for e in events:
        step = e.get("story_step")
        if step in step_reqs:
            threshold = step_reqs[step]
            if running_max < threshold:
                rep.error(
                    f"[4] current_step overtake: event {e['id']} (index {e['index']}) "
                    f"requires story_step {step} (love.max >= {threshold}) but the max "
                    f"accumulated from earlier events is only {running_max}"
                )
        d = e.get("state_delta_out") or {}
        if "eve.love.max" in d and isinstance(d["eve.love.max"], int):
            running_max = max(running_max, d["eve.love.max"])


def check_bottlenecks(plan: dict, rep: ValidationReport):
    """5. Every branch has a merge point or is_final."""
    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    for e in events:
        for b in (e.get("branches") or []):
            target = b["merges_to"]
            if target not in by_id:
                rep.error(f"[5] Branch {b['id']} of event {e['id']} merges to unknown event '{target}'")
            # A branch must merge to a LATER event (no cycles back) or be final.
            if target in by_id:
                tgt = by_id[target]
                if tgt["index"] <= e["index"]:
                    rep.error(f"[5] Branch {b['id']} of {e['id']} merges backwards/sideways to {target} (index {tgt['index']})")


def check_budget(plan: dict, rep: ValidationReport):
    """6. Budgets not exceeded."""
    budget = plan.get("budget", {})
    max_branches = budget.get("max_branches_per_node", 0)
    max_endings = budget.get("max_endings", 1)
    max_depth = budget.get("max_depth", 1)
    events = plan["events"]

    # max_branches_per_node
    for e in events:
        n = len(e.get("branches") or [])
        if n > max_branches:
            rep.error(f"[6] Event {e['id']} has {n} branches, exceeds max_branches_per_node={max_branches}")

    # max_endings
    endings = sum(1 for e in events if e["is_final"])
    if endings > max_endings:
        rep.error(f"[6] {endings} final events, exceeds max_endings={max_endings}")

    # max_depth — longest path length (number of edges) from start.
    by_id = {e["id"]: e for e in events}
    adj: dict[str, list[str]] = defaultdict(list)
    for e in events:
        nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
        if nxt:
            adj[e["id"]].append(nxt["id"])
        for b in (e.get("branches") or []):
            adj[e["id"]].append(b["merges_to"])
    # Longest path via DFS with memoization (graph is a DAG by index order).
    memo: dict[str, int] = {}

    def longest(node: str) -> int:
        if node in memo:
            return memo[node]
        best = 0
        for n in adj.get(node, []):
            if n in by_id and by_id[n]["index"] > by_id[node]["index"]:
                best = max(best, 1 + longest(n))
        memo[node] = best
        return best

    start = min(events, key=lambda e: e["index"])["id"]
    depth = longest(start)
    if depth > max_depth:
        rep.error(f"[6] Longest path depth {depth} exceeds max_depth={max_depth}")


def check_combinatorial_cost(plan: dict, rep: ValidationReport):
    """7. Combinatorial cost vs Time Cave / Branch-and-Bottleneck."""
    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    # Build the DAG and count distinct paths from start to any final node.
    adj: dict[str, list[str]] = defaultdict(list)
    for e in events:
        nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
        if nxt:
            adj[e["id"]].append(nxt["id"])
        for b in (e.get("branches") or []):
            adj[e["id"]].append(b["merges_to"])

    start = min(events, key=lambda e: e["index"])["id"]
    memo: dict[str, int] = {}

    def count_paths(node: str) -> int:
        if node in memo:
            return memo[node]
        total = 0
        for n in adj.get(node, []):
            if n in by_id and by_id[n]["index"] > by_id[node]["index"]:
                total += count_paths(n)
        # A final event contributes a path that ends here.
        if by_id[node]["is_final"]:
            total += 1
        memo[node] = total
        return total

    paths = count_paths(start)
    nodes = len(events)

    # Time Cave reference: full b-ary tree of depth d (no merges).
    # Here we report the actual counts and compare to a pure time-cave bound.
    max_branches = plan.get("budget", {}).get("max_branches_per_node", 0)
    depth = max(e["index"] for e in events)
    # Pure time cave with b branches at each of d decisions: b^d paths, (b^(d+1)-1)/(b-1) nodes.
    b = max(1, max_branches)
    time_cave_paths = b ** depth if b > 1 else depth + 1
    time_cave_nodes = (b ** (depth + 1) - 1) // (b - 1) if b > 1 else depth + 1

    rep.metrics["path_count"] = paths
    rep.metrics["node_count"] = nodes
    rep.metrics["time_cave_paths_at_depth"] = time_cave_paths
    rep.metrics["time_cave_nodes_at_depth"] = time_cave_nodes
    rep.metrics["branch_cost_ratio"] = round(paths / time_cave_paths, 4) if time_cave_paths else 0

    # Warning (not error): if the actual path count approaches the time-cave bound,
    # the "merging" is not saving much.
    if time_cave_paths and paths >= 0.9 * time_cave_paths:
        rep.warn(
            f"[7] Branch cost close to Time Cave: {paths} paths vs "
            f"time-cave bound {time_cave_paths} — merging is not reducing combinatorial cost much"
        )


def check_cooldown_sanity(plan: dict, rep: ValidationReport):
    """8. A cooldown never blocks the only path to the next bottleneck."""
    events = sorted(plan["events"], key=lambda e: e["index"])
    by_id = {e["id"]: e for e in events}
    # Identify bottleneck indices.
    bottleneck_indices = set(plan.get("bottlenecks", []))

    for e in events:
        cd = e.get("cooldown")
        if not cd:
            continue
        # Is this event the ONLY way to reach the next bottleneck?
        # Build adjacency and check if removing e disconnects start from next bottleneck.
        nxt_bottleneck = next(
            (bi for bi in sorted(bottleneck_indices) if bi > e["index"]), None
        )
        if nxt_bottleneck is None:
            continue
        target = next((x for x in events if x["index"] == nxt_bottleneck), None)
        if target is None:
            continue
        # Count distinct paths from start to target that go THROUGH e.
        # If all paths go through e, then a long cooldown on e blocks the only route.
        adj: dict[str, list[str]] = defaultdict(list)
        for ev in events:
            nx = next((x for x in events if x["index"] == ev["index"] + 1), None)
            if nx:
                adj[ev["id"]].append(nx["id"])
            for bb in (ev.get("branches") or []):
                adj[ev["id"]].append(bb["merges_to"])
        start = min(events, key=lambda ev: ev["index"])["id"]

        def count(node: str, via_e: bool) -> int:
            # Count paths from node to target.
            total = 0
            for n in adj.get(node, []):
                if n in by_id and by_id[n]["index"] > by_id[node]["index"]:
                    total += count(n, via_e or (n == e["id"]))
            if n == target["id"]:
                pass
            return total

        # Simpler: total paths start->target, and paths that avoid e.
        def count_all(node: str) -> int:
            if node == target["id"]:
                return 1
            t = 0
            for n in adj.get(node, []):
                if n in by_id and by_id[n]["index"] > by_id[node]["index"]:
                    t += count_all(n)
            return t

        def count_avoid_e(node: str) -> int:
            if node == target["id"]:
                return 1
            t = 0
            for n in adj.get(node, []):
                if n in by_id and by_id[n]["index"] > by_id[node]["index"] and n != e["id"]:
                    t += count_avoid_e(n)
            return t

        total = count_all(start)
        avoid = count_avoid_e(start)
        if total > 0 and avoid == 0:
            rep.error(
                f"[8] Cooldown sanity: event {e['id']} (index {e['index']}) is the ONLY path "
                f"to bottleneck at index {nxt_bottleneck}; its cooldown ({cd['days']} days from {cd['from_event']}) "
                f"can block the only route"
            )


def validate(plan: dict, character_card: dict | None = None) -> ValidationReport:
    rep = ValidationReport()
    check_reachability(plan, rep)
    check_dead_events(plan, rep)
    check_monotonic_max(plan, rep)
    check_current_step_vs_max(plan, rep, character_card)
    check_bottlenecks(plan, rep)
    check_budget(plan, rep)
    check_combinatorial_cost(plan, rep)
    check_cooldown_sanity(plan, rep)
    return rep


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("usage: validator_v1.py arc_plan.json [character_card.json]")
        return 2
    plan_path = Path(args[0])
    if not plan_path.exists():
        print(f"missing: {plan_path}")
        return 1
    plan = load_plan(plan_path)
    card = None
    if len(args) > 1 and Path(args[1]).exists():
        with open(args[1], encoding="utf-8") as f:
            card = json.load(f)

    rep = validate(plan, card)
    print("Validator v1 report:")
    for e in rep.errors:
        print(f"  ERROR: {e}")
    for w in rep.warnings:
        print(f"  WARN:  {w}")
    print("  metrics:", json.dumps(rep.metrics, ensure_ascii=False))
    if rep.ok:
        print("RESULT: PASS")
        return 0
    else:
        print(f"RESULT: FAIL ({len(rep.errors)} errors)")
        return 1


if __name__ == "__main__":
    sys.exit(main())
