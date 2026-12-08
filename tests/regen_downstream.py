#!/usr/bin/env python3
"""One-off: regenerate M5 (event bodies) through M10 (build) so the
committed artifacts stay consistent with the current agents.

Run:  python tests/regen_downstream.py
"""
from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load(name):
    with open(ROOT / "out" / "data" / name, encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    plan = _load("arc_plan.json")
    card = _load("character_card.json")
    config = _load("config_vector.json")

    # M5 — event bodies (in-process, like the console).
    from agents.agent_4_event_generator import generate_all
    contracts = generate_all(plan, card, config)
    print(f"M5: regenerated {len(contracts)} event bodies")

    # M6..M10 — subprocess agents, same as console regenerate_phase.
    for module in [
        "agents.agent_5_branch_expander",
        "agents.agent_6_trigger_generator",
        "agents.agent_7_saliency_ranker",
        "agents.agent_9_translator",
        "agents.agent_10_builder",
    ]:
        r = subprocess.run(
            [sys.executable, "-m", module],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        last = (out.splitlines()[-1] if out else "") or (err.splitlines()[-1] if err else "no output")
        print(f"{module}: {'OK' if r.returncode == 0 else 'FAIL'} — {last}")
        if r.returncode != 0:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
