"""Dump local_goal values from arc plan (M9 glossary prep)."""
import json
from pathlib import Path

plan = json.loads(Path(r"C:\atonar\out/data/arc_plan.json").read_text(encoding="utf-8"))
for e in plan["events"]:
    print(f"event {e['index']}: {e['local_goal']!r}")
