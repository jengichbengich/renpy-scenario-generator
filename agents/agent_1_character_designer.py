"""AGENT 1 — Character Designer (M3, Phase 3).

Input : config_vector.json, world.json.
Output: character_card.json (schema 5.3).

The LLM fills opponents (Four-Corner with conflicts between them),
status_markers and a draft of story_steps. The human approves arc_type,
need (moral mandatory), and the key turning points (crisis choice,
self-disclosure).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import Agent
from .llm_client import generate_with_fallback, load_schema

ROOT = Path(__file__).resolve().parent.parent


class CharacterDesigner(Agent):
    name = "AGENT 1 — Character Designer"
    description = ("Fills opponents (Four-Corner), status_markers and a draft "
                   "of story_steps. Human approves arc_type, need (moral "
                   "mandatory) and key turning points.")

    def prompt(self, context: dict) -> str:
        cfg = context.get("config_vector", {})
        world = context.get("world", {})
        rooms = [r["name"] for r in world.get("rooms", [])]
        return (
            "Design the character card for the protagonist. Given the config "
            "vector (arc_type, need, opposition) and the world's rooms {rooms}, "
            "produce a character card with: id, name, role, config_ref, "
            "arc_type, need (psychological + moral), desire, ghost, lie, truth, "
            "stats_initial (love/sub/dom value+max), story_steps (each with id "
            "step_N and requirements referencing stat.max thresholds), opponents "
            "(Four-Corner: at least one true_opponent and one secondary, with "
            "conflicts_with between them), status_markers (high/low).\n"
            "The story_steps must form a strictly increasing ladder of love.max "
            "thresholds that the arc will climb."
        ).format(rooms=rooms)

    def generate(self, context: dict) -> dict:
        """Character card for Eve (positive arc) — LLM-backed when configured, deterministic fallback otherwise."""
        fallback = {
            "id": "eve",
            "name": "Eve",
            "role": "учительница",
            "config_ref": "eve_arc_v1",
            "arc_type": "positive_change",
            "need": {
                "psychological": "научиться доверять без контроля",
                "moral": "выбрать другого, а не себя"
            },
            "desire": "сохранить контроль над отношениями",
            "ghost": "покинувший её партнёр, который ушёл из-за её «надёжности»",
            "lie": "если я буду достаточно предсказуема, меня не бросят",
            "truth": "я люблю, но иногда нужно отпустить",
            "stats_initial": {
                "love": {"value": 0, "max": 0},
                "sub": {"value": 0, "max": 0},
                "dom": {"value": 0, "max": 0}
            },
            "story_steps": [
                {"id": "step_1", "requirements": []},
                {"id": "step_2", "requirements": ["love.max >= 15"]},
                {"id": "step_3", "requirements": ["love.max >= 25"]},
                {"id": "step_4", "requirements": ["love.max >= 40"]},
            ],
            "opponents": [
                {"id": "lucy", "type": "true_opponent", "conflicts_with": ["molly"]},
                {"id": "molly", "type": "secondary", "conflicts_with": ["lucy"]},
            ],
            "status_markers": {
                "high": ["ведёт урок уверенно", "знает всех по именам"],
                "low": ["сомневается в себе после критики"],
            },
        }
        result, _meta = generate_with_fallback(self.prompt(context), load_schema("character_card.json"), fallback)
        return result


if __name__ == "__main__":
    c = CharacterDesigner()
    cfg = json.loads((ROOT / "out" / "data" / "config_vector.json").read_text(encoding="utf-8"))
    world = json.loads((ROOT / "out" / "data" / "world.json").read_text(encoding="utf-8"))
    result = c.generate({"config_vector": cfg, "world": world})
    print(json.dumps(result, ensure_ascii=False, indent=2))
