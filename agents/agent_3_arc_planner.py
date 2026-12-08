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
            "budget": {
                "max_branches_per_node": 2,
                "max_endings": 1,
                "max_depth": len(events),
            },
            "bottlenecks": [e["index"] for e in events if e.get("is_bottleneck")],
            "events": events,
        }
        result, _meta = generate_with_fallback(self.prompt(context), load_schema("arc_plan.json"), fallback)
        return result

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
