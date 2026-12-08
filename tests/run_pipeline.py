#!/usr/bin/env python3
"""Convenience runner: regenerates the full pipeline from M4 onward.

Run:  python tests/run_pipeline.py [event_generator | all]

This is a dev convenience; the real build path is the builder (M10).
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

def _load(name):
    with open(ROOT / "out" / "data" / name, encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    plan = _load("arc_plan.json")
    card = _load("character_card.json")
    config = _load("config_vector.json")

    if mode in ("event_generator", "all"):
        from agents.agent_4_event_generator import generate_all
        contracts = generate_all(plan, card, config)
        for c in contracts:
            print(f"{c['event_id']}: {c['file']} ({c['lines']} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
