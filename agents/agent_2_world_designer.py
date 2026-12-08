"""AGENT 2 — World Designer (M3, Phase 2).

Input : config_vector.json, world ontology.
Output: world.json (rooms + exits + map_type) — a connected graph.

The LLM proposes rooms and their connections; the human verifies the room
graph is connected (deterministic check in validator).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import Agent
from .llm_client import generate_with_fallback, load_schema

ROOT = Path(__file__).resolve().parent.parent


class WorldDesigner(Agent):
    name = "AGENT 2 — World Designer"
    description = ("Generates rooms, their exits and map_type. Human verifies "
                   "the room graph is connected.")

    def prompt(self, context: dict) -> str:
        cfg = context.get("config_vector", {})
        setting = cfg.get("P4.4", {}).get("setting", "realism")
        return (
            "Design the world for an interactive novel with setting={setting}. "
            "Produce a set of rooms that form a CONNECTED graph. Each room must "
            "have: name (UPPER_SNAKE), exits (list of other room names), "
            "map_type (REAL_LIFE / VIRTUAL_REALITY), present_characters, "
            "sublocations. The hub room should be reachable from every other "
            "room and every room must have at least one exit back to the hub."
        ).format(setting=setting)

    def generate(self, context: dict) -> dict:
        """Connected room graph for the Eve arc — LLM-backed when configured, deterministic fallback otherwise."""
        fallback = {
            "version": "1.0",
            "rooms": [
                {
                    "name": "INSTITUTE_HALL",
                    "exits": ["LIBRARY", "MC_ROOM", "STREET"],
                    "map_type": "REAL_LIFE",
                    "present_characters": ["eve"],
                    "sublocations": [],
                },
                {
                    "name": "LIBRARY",
                    "exits": ["INSTITUTE_HALL"],
                    "map_type": "REAL_LIFE",
                    "present_characters": ["eve"],
                    "sublocations": [],
                },
                {
                    "name": "MC_ROOM",
                    "exits": ["INSTITUTE_HALL"],
                    "map_type": "REAL_LIFE",
                    "present_characters": ["eve", "lucy"],
                    "sublocations": [],
                },
                {
                    "name": "STREET",
                    "exits": ["INSTITUTE_HALL"],
                    "map_type": "REAL_LIFE",
                    "present_characters": [],
                    "sublocations": [],
                },
            ],
        }
        result, _meta = generate_with_fallback(self.prompt(context), load_schema("world.json"), fallback)
        return result


if __name__ == "__main__":
    w = WorldDesigner()
    cfg = json.loads((ROOT / "out" / "data" / "config_vector.json").read_text(encoding="utf-8"))
    result = w.generate({"config_vector": cfg})
    print(json.dumps(result, ensure_ascii=False, indent=2))
