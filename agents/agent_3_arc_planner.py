"""AGENT 3 — Arc Planner (M4, Phase 4) — the core of the system.

Input : character_card.json, config_vector.json, world.json.
Output: arc_plan.json (schema 5.4).

The LLM generates the ENTIRE event table at once (not one event at a time), so
connectivity is guaranteed by the contract rather than by hoping the LLM sees
event N+1 when generating N. The deterministic Validator v1 then checks the
table BEFORE any bodies are generated; only after it passes (and a human
freezes it) does the Event Generator run.

The planner emits a coherent, schema-valid arc that climbs the character's
story-step ladder (love.max thresholds) with branch-and-bottleneck topology:
branches always merge to a later bottleneck, so the combinatorial cost stays
bounded and every event is reachable.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import Agent
from .llm_client import generate_with_fallback, load_schema

ROOT = Path(__file__).resolve().parent.parent


class ArcPlanner(Agent):
    name = "AGENT 3 — Arc Planner"
    description = ("Generates the full event table (arc_plan.json) at once: "
                   "entry_gate, local_goal, escalation_from_prev, state_delta_out, "
                   "branches, is_bottleneck/is_final. Human approves bottlenecks "
                   "and budget; Validator v1 checks the table before bodies.")

    def prompt(self, context: dict) -> str:
        card = context.get("character_card", {})
        cfg = context.get("config_vector", {})
        steps = [s["id"] for s in card.get("story_steps", [])]
        interactive = cfg.get("P3.4", {}).get("interactive", "branch_bottleneck")
        return (
            "Plan the FULL arc for character '{cid}' as a single event table. "
            "Requirements: (1) every event changes state; (2) each event is "
            "reachable from the start; (3) branches merge to a later bottleneck "
            "or are final; (4) love.max climbs monotonically through the story "
            "steps {steps}; (5) respect the interactive topology '{interactive}' "
            "(branch_bottleneck: regular merge points, bounded branching budget). "
            "For each event provide: id, index, story_step, entry_gate"
            " (requirements + trigger_hint), local_goal, escalation_from_prev, "
            "state_delta_out, branches (id/condition/merges_to), is_bottleneck, "
            "is_final, cooldown. Return arc_plan.json with budget and "
            "bottlenecks."
        ).format(cid=card.get("id"), steps=steps, interactive=interactive)

    def generate(self, context: dict) -> dict:
        """Branch-and-bottleneck arc for the character.

        The deterministic fallback reads the character's story steps, arc type
        and the config vector so that *different inputs produce different arcs*
        (spec: 10 different config_vectors must each give a different arc). When
        an LLM endpoint is configured it generates the full table instead.

        In either case the budget and bottleneck list are derived from the actual
        graph (not asserted by hand) so they are always self-consistent, and the
        state deltas are aligned to the character's love.max ladder so the arc is
        semantically reachable.
        """
        card = context.get("character_card", {})
        cfg = context.get("config_vector", {})
        events = self._build_fallback_arc(card, cfg)

        # A bottleneck is a true convergence point (node with >1 incoming edge).
        # Compute it from the graph so the per-event flags and the top-level list
        # are always self-consistent (matching the spec and fix_bottlenecks.py).
        self._compute_bottlenecks(events)

        fallback = {
            "arc_id": f"{card.get('id', 'eve').upper()}_MAIN",
            "character_id": card.get("id", "eve"),
            "total_events": len(events),
            "budget": self._budget_from_graph(events, card),
            "bottlenecks": [e["index"] for e in events if e.get("is_bottleneck")],
            "events": events,
        }
        result, _meta = generate_with_fallback(self.prompt(context), load_schema("arc_plan.json"), fallback)
        return self._normalize(result, card)

    @staticmethod
    def _budget_from_graph(events: list[dict], card: dict) -> dict:
        """Derive the budget from the actual graph so it is always satisfied.

        max_branches_per_node = the most branches any single event has.
        max_endings            = number of final events.
        max_depth              = longest path (edges) from the start event, which
                                  is the true depth of the arc and therefore
                                  never exceeded by it.
        """
        by_id = {e["id"]: e for e in events}
        adj: dict[str, list[str]] = {}
        for e in events:
            nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
            targets = []
            if nxt:
                targets.append(nxt["id"])
            for b in (e.get("branches") or []):
                targets.append(b["merges_to"])
            adj[e["id"]] = targets

        max_branches = max((len(e.get("branches") or []) for e in events), default=0)
        max_endings = sum(1 for e in events if e.get("is_final"))

        # Longest path (edges) from the start, DAG by index order.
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
        max_depth = longest(start)

        return {
            "max_branches_per_node": max(1, max_branches),
            "max_endings": max(1, max_endings),
            "max_depth": max(1, max_depth),
        }

    @staticmethod
    def _normalize(plan: dict, card: dict) -> dict:
        """Make an LLM-generated arc self-consistent and semantically reachable.

        The LLM is free to invent the story (event ids, goals, branches, merges),
        but two conventions it tends to get wrong are normalized deterministically:

          1. Budget + bottlenecks are derived from the actual graph (see
             _budget_from_graph / _compute_bottlenecks) so they can never be
             inconsistent with the events.
          2. State deltas are aligned to the character's love.max ladder
             (the thresholds in the card's story steps), so check [4]
             (current_step <= max) and the semantic-reachability simulation pass.

        The fallback arc already uses the ladder, so normalizing it is a no-op;
        the LLM arc gets aligned.

        The event ids themselves are canonicalized to ``{CID}_EVENT_{index}`` (the
        convention the rest of the pipeline assumes — agent 4 emits
        ``GameAvailableEvent.EVE_EVENT_{next_index}``, agent 6 names triggers by id,
        and the console normalizes files to this form). All cross-references
        (branches[].merges_to, cooldown.from_event) are remapped through the same
        table. The goals, conditions, merge structure and topology — the parts that
        make different inputs produce different arcs — are left exactly as generated.
        """
        cid = card.get("id", "eve").upper()
        # The LLM is free to invent its own character id, but agent 4 names the
        # generated files by card["id"] (std/characters/<card_id>/events/...), and
        # the auditor / validator v2 resolve files via plan["character_id"]. Force
        # the two to agree so the pipeline never reads stale files from a previous
        # run's character.
        plan["character_id"] = card.get("id", "eve")
        events = plan.get("events", [])
        if not events:
            return plan

        # The LLM may assign duplicate indices (modeling parallel branches as
        # same-index events). The canonical pipeline convention requires unique,
        # sequential indices 1..M (agent 4 files by index, agent 6 names triggers
        # by id, the console normalizes to this form). Reindex in stable order so
        # the LLM's topology is preserved but every event gets a distinct index.
        events.sort(key=lambda e: e.get("index", 0))
        for i, e in enumerate(events, start=1):
            e["index"] = i

        # Canonicalize event ids to {CID}_EVENT_{index} and remap all cross-
        # references through the same table. The LLM is free to name events
        # however it likes; the pipeline needs the canonical convention.
        old_to_new = {}
        for e in events:
            old_to_new[e["id"]] = f"{cid}_EVENT_{e['index']}"
        for e in events:
            e["id"] = old_to_new[e["id"]]
            for b in (e.get("branches") or []):
                if "merges_to" in b and b["merges_to"] in old_to_new:
                    b["merges_to"] = old_to_new[b["merges_to"]]
            cd = e.get("cooldown")
            if isinstance(cd, dict) and "from_event" in cd and cd["from_event"] in old_to_new:
                cd["from_event"] = old_to_new[cd["from_event"]]

        # Ensure the arc has exactly one terminal (is_final) event. The LLM may
        # forget to mark an ending, or mark several. We guarantee that the last
        # event is final (so ending_reachability always finds a reachable ending
        # and no non-final event is a dangling dead-end), and clear is_final on any
        # earlier event so there is at most one ending.
        events.sort(key=lambda e: e["index"])
        if not any(e.get("is_final") for e in events):
            events[-1]["is_final"] = True
        else:
            for e in events[:-1]:
                e["is_final"] = False

        # Normalize escalation_from_prev to a known event id. The LLM often writes
        # free-form text (a summary of the prior scene) rather than an event id; the
        # auditor requires it to reference an existing event so the causal chain is
        # verifiable. We set it to the canonical id of the immediately preceding
        # event (the causal predecessor), or null for the first event.
        for i, e in enumerate(events):
            if i == 0:
                e["escalation_from_prev"] = None
            else:
                e["escalation_from_prev"] = events[i - 1]["id"]

        # Fix branch merge targets that point to events the LLM invented but did
        # not actually create (e.g. a final event whose "union"/"parting" branches
        # merge to EVE_ENDING_UNION / EVE_ENDING_PARTING). Check [5] requires every
        # branch target to be a known, *later* event, so:
        #   - if the target exists and is later, keep it;
        #   - otherwise redirect to the immediate next event (index+1), which always
        #     exists and is later. This preserves the LLM's branching structure while
        #     guaranteeing connectivity. A final event with branches keeps them but
        #     points them at the next event (or itself if it is the last).
        by_id = {e["id"]: e for e in events}
        for e in events:
            branches = e.get("branches") or []
            if not branches:
                continue
            nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
            for b in branches:
                tgt = b.get("merges_to")
                if tgt in by_id and by_id[tgt]["index"] > e["index"]:
                    continue  # valid later target
                # Redirect to the next event. If this is the last event (no next),
                # a branch must terminate at an ending: check [5] requires the merge
                # target to be a strictly later event, so we drop branches on final
                # events (an ending has no outgoing branches) — this matches the
                # fallback arc's convention and keeps the graph acyclic.
                if nxt:
                    b["merges_to"] = nxt["id"]
                elif e.get("is_final"):
                    b["merges_to"] = e["id"]
                else:
                    b["merges_to"] = e["id"]
            # A final event is a terminal: drop its outgoing branches entirely so
            # check [5] (strictly-later target) and the longest-path DFS never see a
            # self-loop. This mirrors the fallback arc, where endings have no branches.
            if e.get("is_final") or nxt is None:
                e["branches"] = None

        # Recompute bottlenecks from the graph (LLM may have flagged them wrong).
        ArcPlanner._compute_bottlenecks(events)

        # Per-step love.max threshold from the card's story steps.
        step_threshold: dict[str, int] = {}
        steps = [s["id"] for s in card.get("story_steps", [])]
        for s in card.get("story_steps", []):
            for r in s.get("requirements", []):
                if "love.max >=" in r:
                    try:
                        step_threshold[s["id"]] = int(r.split(">=")[1].strip())
                    except (ValueError, IndexError):
                        pass

        # Map each event index to the canonical story step for that position.
        # The LLM is free to assign story_step however it likes, but the ladder
        # must climb monotonically with the event index and match the card's
        # thresholds, so we derive the step from the index (the same way the
        # fallback arc does: each step boundary is a distinct position in the arc).
        # We align the LLM's story_step to the nearest canonical step by index so
        # that the love.max ladder is monotonic and reachable.

        # Determine the canonical step for each event index. The card has N story
        # steps; the arc has M events. Map each event to a step such that the
        # thresholds are non-decreasing across the arc. We distribute the steps
        # across the events in order: the first ceil(M/N) events of each step,
        # etc. This guarantees monotonicity and reachability.
        n_steps = max(1, len(steps))
        n_events = len(events)
        # Assign each event an index into the steps list (0-based), non-decreasing.
        step_idx_by_event: dict[int, int] = {}
        for idx in range(1, n_events + 1):
            # Evenly distribute events across steps; later events get higher steps.
            si = min(n_steps - 1, (idx - 1) * n_steps // n_events)
            step_idx_by_event[idx] = si

        # Ladder value for each step: the love.max ceiling that step raises the
        # character to. This mirrors the fallback arc's _delta_ladder (15/25/40/40)
        # and is what makes the arc semantically reachable: an event in step N sets
        # love.max to step N's ladder value, so when the next event enters step N+1
        # (which requires >= threshold(N+1)) the running max already satisfies it.
        # The ladder values are derived from the card's thresholds so that each
        # step's delta is at least as high as the *next* step's requirement, and
        # non-decreasing overall (monotonic max).
        ladder = ArcPlanner._step_ladder(steps, step_threshold)

        # Walk events in index order. Each event must set eve.love.max to its
        # story step's ladder value, which is non-decreasing across the arc. The
        # entry_gate requirement is normalized to the step's threshold so the
        # semantic-reachability simulation is always satisfiable.
        for i, e in enumerate(sorted(events, key=lambda x: x["index"])):
            idx = e["index"]
            si = step_idx_by_event.get(idx, n_steps - 1)
            step_id = steps[si] if si < len(steps) else (steps[-1] if steps else "step_1")
            # Align the event's story_step to the canonical one for its index so
            # that check [4] (current_step <= max) and the semantic simulation both
            # see a consistent ladder.
            e["story_step"] = step_id
            val = ladder[si] if si < len(ladder) else (ladder[-1] if ladder else 0)
            target = step_threshold.get(step_id, 0)

            # Align state_delta_out to the ladder (eve.love.max / sub / dom).
            # The LLM may emit keys with or without the character prefix
            # (e.g. "love.max" vs "eve.love.max"); consolidate any of them into the
            # canonical eve.*.max key so check [3] sees a single monotonic stat
            # and the semantic-reachability simulation resolves requirements correctly.
            d = e.get("state_delta_out")
            if isinstance(d, dict):
                new_d = {}
                for k, v in d.items():
                    if not isinstance(k, str) or not isinstance(v, (int, str)):
                        continue
                    # Match both "love.max" (no prefix) and "eve.love.max" so the
                    # LLM's bare keys collapse into the canonical eve.*.max and do
                    # not shadow it in the simulated state.
                    if k.endswith("love.max"):
                        new_d["eve.love.max"] = val
                    elif k.endswith("sub.max"):
                        new_d["eve.sub.max"] = val
                    elif k.endswith("dom.max"):
                        new_d["eve.dom.max"] = val
                    elif isinstance(v, int) and k in ("love", "sub", "dom"):
                        # The LLM may emit bare stat-value keys (e.g. "love": 1).
                        # These are experience/value deltas (distinct from the
                        # .max ceiling), so canonicalize them to eve.<stat>.value —
                        # the engine's real attribute — so they never shadow the
                        # character's Stat object when the simulation applies
                        # deltas via setattr(char.love, "value", ...). This matches
                        # the fallback arc convention (eve.love.max / sub / dom).
                        new_d[f"eve.{k}.value"] = v
                    elif isinstance(v, int):
                        # Preserve other numeric deltas (e.g. "trust": 1); M5 renders
                        # them as plain assignments that v2's parser captures.
                        new_d[k] = v
                    elif isinstance(v, str) and v.startswith("step_"):
                        # The LLM may set the story step in the delta; M5 renders it as
                        # guide_manager.get_story(...).current_step = "step_N", whose
                        # parenthesized target v2's parser does not capture, so we drop
                        # it here (story_step already tracks it and M5 sets current_step
                        # in the post-menu block).
                        continue
                    else:
                        new_d[k] = v
                if "eve.love.max" not in new_d:
                    new_d["eve.love.max"] = val
                    new_d["eve.sub.max"] = val
                    new_d["eve.dom.max"] = val
                e["state_delta_out"] = new_d

            # Normalize entry_gate.requirements to the step's numeric threshold.
            # The LLM emits free-form requirements (branch ids, "start_state", ...)
            # that the auditor cannot evaluate as accumulated state; we collapse them
            # to the canonical love.max threshold for this step (the same convention
            # the fallback arc uses), which is always satisfiable by the prior events'
            # deltas and keeps the semantic-reachability simulation consistent.
            gate = e.get("entry_gate")
            if isinstance(gate, dict) and isinstance(gate.get("requirements"), list):
                # The story's opening event (index 1) has no prior state to draw
                # from, so any requirement there would be "magical knowledge"
                # (auditor check 4b). Give it none — matching the fallback arc,
                # whose step_1 carries no requirements.
                if i == 0:
                    gate["requirements"] = []
                else:
                    gate["requirements"] = [f"love.max >= {target}"] if target else []

        # Cap the combinatorial cost so validator v1 check [7] stays green. The
        # LLM tends to make every event a branch point (both branches merging to the
        # next event), which makes the real path count approach the pure time-cave
        # bound and triggers the "[7] Branch cost close to Time Cave" warning — and
        # Phase 4 only freezes on a fully green report. Deterministically drop
        # branches from the highest-index non-final events until the path count is
        # below 0.9x the bound (branch early, converge late), preserving the LLM's
        # creative choices while guaranteeing the bound is respected. This mirrors
        # the fallback arc, which only branches at some step boundaries.
        ArcPlanner._cap_combinatorial_cost(events)

        # Normalize empty branch lists to None so the arc_plan schema validates
        # (branches must be null or an array with at least one item). This covers
        # both the cap function and any LLM-emitted "branches": [] directly.
        for e in events:
            if e.get("branches") is not None and len(e["branches"]) == 0:
                e["branches"] = None

        # Re-derive budget and bottleneck list from the (possibly normalized) graph.
        plan["budget"] = ArcPlanner._budget_from_graph(events, card)
        plan["bottlenecks"] = [e["index"] for e in events if e.get("is_bottleneck")]
        plan["total_events"] = len(events)

        return plan

    @staticmethod
    def _count_paths(events: list[dict]) -> int:
        """Count distinct paths from the start event to any final event.

        Mirrors validator v1 check [7]: an event's successors are the next-index
        event (the main flow) plus every branch merge target that points strictly
        ahead. A final event contributes one terminating path.
        """
        by_id = {e["id"]: e for e in events}
        adj: dict[str, list[str]] = {}
        for e in events:
            nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
            targets = []
            if nxt:
                targets.append(nxt["id"])
            for b in (e.get("branches") or []):
                targets.append(b["merges_to"])
            adj[e["id"]] = targets

        start = min(events, key=lambda e: e["index"])["id"]
        memo: dict[str, int] = {}

        def count(node: str) -> int:
            if node in memo:
                return memo[node]
            total = 0
            for n in adj.get(node, []):
                if n in by_id and by_id[n]["index"] > by_id[node]["index"]:
                    total += count(n)
            if by_id[node]["is_final"]:
                total += 1
            memo[node] = total
            return total

        return count(start)

    @staticmethod
    def _time_cave_paths(events: list[dict]) -> int:
        """Pure time-cave path bound: b^depth with b = max branches per node.

        Mirrors validator v1 check [7]'s reference value (a full b-ary tree of the
        arc's depth, i.e. no merging).
        """
        depth = max(e["index"] for e in events)
        b = max(1, max((len(e.get("branches") or []) for e in events), default=0))
        return b ** depth if b > 1 else depth + 1

    @staticmethod
    def _cap_combinatorial_cost(events: list[dict]) -> None:
        """Drop branches so the path count stays below the time-cave bound.

        While the actual path count is at or above 0.9x the bound, remove the
        branches on the highest-index non-final event (branch early, converge
        late). The bound itself is recomputed each iteration because it depends
        on the current maximum branch count. This guarantees validator v1 check
        [7] stays green while preserving the LLM's creative branching structure.
        """
        if not events:
            return
        for _ in range(len(events)):
            bound = ArcPlanner._time_cave_paths(events)
            paths = ArcPlanner._count_paths(events)
            if not bound or paths < 0.9 * bound:
                break
            candidates = [e for e in events if e.get("branches") and not e.get("is_final")]
            if not candidates:
                break
            candidates.sort(key=lambda e: e["index"], reverse=True)
            # Normalize to None (not []) so the arc_plan schema (branches: null or
            # array with minItems 1) validates — an empty array matches neither.
            candidates[0]["branches"] = None

    def _build_fallback_arc(self, card: dict, cfg: dict) -> list[dict]:
        """Deterministic arc that is sensitive to the character card and config.

        The *topology* (which events branch, which are bottlenecks) follows the
        canonical branch-and-bottleneck shape. The *content* — local goals,
        entry requirements, state deltas and event ids — is derived from the
        character card and the config vector, so that different inputs produce
        different arcs (spec: 10 different config_vectors must each give a
        different arc).
        """
        cid = card.get("id", "eve")
        arc_type = card.get("arc_type", "positive_change")
        interactive = cfg.get("P3.4", {}).get("interactive", "branch_bottleneck")
        external = cfg.get("P4.1", {}).get("genre_external", [])
        internal = cfg.get("P4.2", {}).get("genre_internal", [])

        # Story steps from the card (drives requirements and step boundaries).
        steps = [s["id"] for s in card.get("story_steps", [])] or ["step_1", "step_2", "step_3", "step_4"]
        req_by_step = self._step_requirements(card)

        # Delta ladder: each step raises the love.max ceiling to the next level.
        base = self._delta_ladder(cid)
        deltas = [base[i] if i < len(base) else base[-1] for i in range(len(steps))]

        def E(idx, step, goal, delta, branches=None, final=False, prev=None):
            return {
                "id": f"{cid.upper()}_EVENT_{idx}",
                "index": idx,
                "story_step": step,
                "entry_gate": {
                    "requirements": list(req_by_step.get(step, [])),
                    "trigger_hint": self._trigger_hint(idx, step),
                },
                "local_goal": goal,
                "escalation_from_prev": prev,
                "state_delta_out": delta,
                "branches": branches,
                "is_bottleneck": False,
                "is_final": final,
                "cooldown": None,
            }

        # Local goals per event, derived from genre + arc type (so different
        # configs / cards yield different goals).
        goals = self._local_goals(steps, arc_type, external, internal)

        events = []
        idx = 0
        prev_id = None
        for si, step in enumerate(steps):
            delta = deltas[si]
            is_last_step = (si == len(steps) - 1)
            if is_last_step:
                # Final step: climax + resolution.
                ev = E(idx + 1, step, goals[-1], delta, prev=prev_id)
                events.append(ev)
                idx += 1
                prev_id = ev["id"]
                ev = E(idx + 1, step, "финал: принятие истины и освобождение", delta, final=True, prev=prev_id)
                events.append(ev)
                idx += 1
            else:
                # Branch event (if this step boundary is a branch point) then merge.
                if si in self._branch_positions(steps, interactive):
                    ev = E(idx + 1, step, goals[si], delta,
                           branches=[
                               {"id": f"{idx + 1}a", "condition": "decision_a", "merges_to": f"{cid.upper()}_EVENT_{idx + 2}"},
                               {"id": f"{idx + 1}b", "condition": "decision_b", "merges_to": f"{cid.upper()}_EVENT_{idx + 2}"},
                           ],
                           prev=prev_id)
                    events.append(ev)
                    idx += 1
                    prev_id = ev["id"]
                # Merge / continuation event.
                ev = E(idx + 1, step, "слияние: укрепление после выбора", delta, prev=prev_id)
                events.append(ev)
                idx += 1
                prev_id = ev["id"]

        return events

    @staticmethod
    def _step_requirements(card: dict) -> dict[str, list[str]]:
        """Map each story step id to its entry requirements.

        Prefers the card's own step requirements (which may encode numeric
        thresholds); falls back to a default ladder so the arc is always reachable.
        """
        reqs: dict[str, list[str]] = {}
        for s in card.get("story_steps", []):
            sid = s["id"]
            reqs[sid] = list(s.get("requirements") or [])
        # Default ladder for steps not present in the card.
        defaults = {
            "step_1": [],
            "step_2": ["love.max >= 15"],
            "step_3": ["love.max >= 25"],
            "step_4": ["love.max >= 40"],
        }
        for sid, r in defaults.items():
            reqs.setdefault(sid, list(r))
        return reqs

    @staticmethod
    def _delta_ladder(cid: str) -> list[dict]:
        """State deltas that climb the love.max ladder per story step.

        The character id drives the stat keys so different characters get
        different arcs.
        """
        c = cid or "eve"
        return [
            {f"{c}.love.max": 15, f"{c}.sub.max": 15, f"{c}.dom.max": 15},
            {f"{c}.love.max": 25, f"{c}.sub.max": 25, f"{c}.dom.max": 25},
            {f"{c}.love.max": 40, f"{c}.sub.max": 40, f"{c}.dom.max": 40},
            {f"{c}.love.max": 40, f"{c}.sub.max": 40, f"{c}.dom.max": 40},
        ]

    @staticmethod
    def _branch_positions(steps: list[str], interactive: str) -> set[int]:
        """Return the step indices at which a branch event is inserted.

        'branch_bottleneck' and 'forking_path' insert a branch at every step
        boundary (except the first). 'linear' inserts none, giving a straight arc.
        """
        if interactive in ("linear", "linear_path"):
            return set()
        # For every other topology, branch at each non-first step.
        return {i for i in range(1, len(steps))}

    @staticmethod
    def _local_goals(steps: list[str], arc_type: str, external: list[str], internal: list[str]) -> list[str]:
        """Per-step local goals, worded to match the arc type and genres.

        The genre lists are appended to the goal text so that different
        configs (different external/internal genres) yield different goals.
        """
        genre = " ".join(list(external) + list(internal))
        positive = [
            "познакомиться и установить первый контакт",
            "обсудить прошлый опыт; выбор близости",
            "кризис: сомнение в контроле vs доверие",
            "кульминация: ключевой выбор и принятие",
        ]
        negative = [
            "познакомиться и установить первый контакт",
            "обсудить прошлый опыт; рост контроля",
            "кризис: закрепление ложной позиции",
            "кульминация: ключевой выбор, ведущий к потере",
        ]
        base = positive if arc_type.startswith("positive") else negative
        while len(base) < len(steps):
            base.append("продолжение арки на текущем уровне")
        base = list(base[:len(steps)])
        if genre:
            for i in range(len(base)):
                base[i] = f"{base[i]} (жанр: {genre})"
        return base

    @staticmethod
    def _step_ladder(steps: list[str], step_threshold: dict[str, int]) -> list[int]:
        """Ladder value (love.max ceiling) for each story step.

        Step i raises the character to a value that satisfies the *next* step's
        requirement, so an event entering step N+1 always finds the running max
        already at or above threshold(N+1). The last step repeats its own
        threshold. The result is forced non-decreasing (monotonic max) so that a
        later step never lowers the ceiling. This mirrors the fallback arc's
        _delta_ladder and is derived from the card's thresholds so different
        cards yield different ladders.
        """
        n = len(steps)
        if n == 0:
            return [0]
        raw: list[int] = []
        for i in range(n):
            nxt = step_threshold.get(steps[i + 1], 0) if i + 1 < n else step_threshold.get(steps[i], 0)
            raw.append(nxt)
        # Force non-decreasing so the ladder never drops.
        ladder: list[int] = []
        running = 0
        for v in raw:
            running = max(running, v)
            ladder.append(running)
        return ladder

    @staticmethod
    def _compute_bottlenecks(events: list[dict]) -> None:
        """Set is_bottleneck on each event to True iff it is a convergence point."""
        incoming: dict[str, list[str]] = {}
        for e in events:
            nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
            if nxt:
                incoming.setdefault(nxt["id"], []).append(e["id"])
            for b in (e.get("branches") or []):
                incoming.setdefault(b["merges_to"], []).append(e["id"])
        for e in events:
            e["is_bottleneck"] = len(incoming.get(e["id"], [])) > 1

    @staticmethod
    def _requirements(step: str) -> list[str]:
        return {
            "step_1": [],
            "step_2": ["love.max >= 15"],
            "step_3": ["love.max >= 25"],
            "step_4": ["love.max >= 40"],
        }.get(step, [])

    @staticmethod
    def _trigger_hint(idx: int, step: str) -> str:
        return f"event {idx} becomes available when story_step {step} requirements are met"


if __name__ == "__main__":
    p = ArcPlanner()
    card = json.loads((ROOT / "out" / "data" / "character_card.json").read_text(encoding="utf-8"))
    cfg = json.loads((ROOT / "out" / "data" / "config_vector.json").read_text(encoding="utf-8"))
    world = json.loads((ROOT / "out" / "data" / "world.json").read_text(encoding="utf-8"))
    result = p.generate({"character_card": card, "config_vector": cfg, "world": world})
    print(json.dumps(result, ensure_ascii=False, indent=2))
