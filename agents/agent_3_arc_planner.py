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
        """Deterministic branch-and-bottleneck arc for Eve.

        Structure (18 events):
          Events 1-2   : step_1 (no req)      -> love.max = 15
          Events 3-4   : step_2 (req >=15)    -> love.max = 25
          Events 5-6   : step_3 (req >=25)    -> love.max = 40
          Events 7-18  : step_4 (req >=40)    -> climax, crisis, resolution

        Branches appear at events 3, 6, 9, 13, 15 and always merge to the
        next bottleneck (events 4, 6, 10, 14, 16). Bottlenecks are at
        indices 4, 6, 10, 14, 18. The final event (18) is is_final.
        """
        E = lambda idx, step, goal, delta, branches=None, bottleneck=False, \
               final=False, cooldown=None, prev=None: {
            "id": f"EVE_EVENT_{idx}",
            "index": idx,
            "story_step": step,
            "entry_gate": {
                "requirements": self._requirements(step),
                "trigger_hint": self._trigger_hint(idx, step),
            },
            "local_goal": goal,
            "escalation_from_prev": prev,
            "state_delta_out": delta,
            "branches": branches,
            "is_bottleneck": bottleneck,
            "is_final": final,
            "cooldown": cooldown,
        }

        # state deltas: love.max climbs the ladder; sub/dom advance in step
        d15 = {"eve.love.max": 15, "eve.sub.max": 15, "eve.dom.max": 15}
        d25 = {"eve.love.max": 25, "eve.sub.max": 25, "eve.dom.max": 25}
        d40 = {"eve.love.max": 40, "eve.sub.max": 40, "eve.dom.max": 40}

        events = [
            # ---- step_1: meeting / first trust (no requirements) ----
            E(1, "step_1",
              "познакомиться и установить первый контакт",
              d15,
              prev=None),
            E(2, "step_1",
              "первый совместный урок; лёгкое доверие",
              d15,
              prev="EVE_EVENT_1"),

            # ---- step_2: trust grows (req love.max >= 15) ----
            E(3, "step_2",
              "обсудить прошлый опыт; выбор близости",
              d25,
              branches=[
                  {"id": "3a", "condition": "decision_a", "merges_to": "EVE_EVENT_4"},
                  {"id": "3b", "condition": "decision_b", "merges_to": "EVE_EVENT_4"},
              ],
              prev="EVE_EVENT_2"),
            E(4, "step_2",
              "слияние: укрепление доверия после выбора",
              d25,
              bottleneck=True,
              prev="EVE_EVENT_3"),

            # ---- step_3: intimacy (req love.max >= 25) ----
            E(5, "step_3",
              "первая интимная сцена; глубина отношения",
              d40,
              prev="EVE_EVENT_4"),
            E(6, "step_3",
              "кризис: сомнение в контроле vs доверие",
              d40,
              branches=[
                  {"id": "6a", "condition": "decision_a", "merges_to": "EVE_EVENT_7"},
                  {"id": "6b", "condition": "decision_b", "merges_to": "EVE_EVENT_7"},
              ],
              bottleneck=True,
              prev="EVE_EVENT_5"),

            # ---- step_4: climax / resolution (req love.max >= 40) ----
            E(7, "step_4",
              "слияние после кризиса; новый уровень близости",
              d40,
              prev="EVE_EVENT_6"),
            E(8, "step_4",
              "внешний конфликт с оппонентом (lucy)",
              d40,
              prev="EVE_EVENT_7"),
            E(9, "step_4",
              "статусная игра: выбор позиции",
              d40,
              branches=[
                  {"id": "9a", "condition": "decision_a", "merges_to": "EVE_EVENT_10"},
                  {"id": "9b", "condition": "decision_b", "merges_to": "EVE_EVENT_10"},
              ],
              prev="EVE_EVENT_8"),
            E(10, "step_4",
              "слияние: перелом в статусе",
              d40,
              bottleneck=True,
              prev="EVE_EVENT_9"),
            E(11, "step_4",
              "эмоциональное раскрытие (self-disclosure)",
              d40,
              prev="EVE_EVENT_10"),
            E(12, "step_4",
              "испытание: ложь vs истина",
              d40,
              branches=[
                  {"id": "12a", "condition": "decision_a", "merges_to": "EVE_EVENT_13"},
                  {"id": "12b", "condition": "decision_b", "merges_to": "EVE_EVENT_13"},
              ],
              prev="EVE_EVENT_11"),
            E(13, "step_4",
              "слияние: принятие или отторжение",
              d40,
              bottleneck=True,
              prev="EVE_EVENT_12"),
            E(14, "step_4",
              "кульминация: ключевой выбор",
              d40,
              branches=[
                  {"id": "14a", "condition": "decision_a", "merges_to": "EVE_EVENT_15"},
                  {"id": "14b", "condition": "decision_b", "merges_to": "EVE_EVENT_15"},
              ],
              bottleneck=True,
              prev="EVE_EVENT_13"),
            E(15, "step_4",
              "слияние: последствия выбора",
              d40,
              prev="EVE_EVENT_14"),
            E(16, "step_4",
              "развязка: решение по контролирующей идее",
              d40,
              branches=[
                  {"id": "16a", "condition": "decision_a", "merges_to": "EVE_EVENT_17"},
                  {"id": "16b", "condition": "decision_b", "merges_to": "EVE_EVENT_17"},
              ],
              bottleneck=True,
              prev="EVE_EVENT_15"),
            E(17, "step_4",
              "эпилог: новый статус доверия",
              d40,
              prev="EVE_EVENT_16"),
            E(18, "step_4",
              "финал: принятие истины и освобождение",
              d40,
              final=True,
              bottleneck=True,
              prev="EVE_EVENT_17"),
        ]

        # A bottleneck is a true convergence point (node with >1 incoming edge).
        # Compute it from the graph so the per-event flags and the top-level list
        # are always self-consistent (matching the spec and fix_bottlenecks.py).
        self._compute_bottlenecks(events)

        return {
            "arc_id": "EVE_MAIN",
            "character_id": "eve",
            "total_events": len(events),
            "budget": {
                "max_branches_per_node": 2,
                "max_endings": 1,
                "max_depth": 18,
            },
            "bottlenecks": [e["index"] for e in events if e.get("is_bottleneck")],
            "events": events,
        }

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
