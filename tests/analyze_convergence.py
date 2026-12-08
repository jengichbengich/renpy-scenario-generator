#!/usr/bin/env python3
"""Analyze which nodes are true convergence points (multiple incoming edges)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
plan = json.load(open(ROOT / "out" / "data" / "arc_plan.json", encoding="utf-8"))
events = plan["events"]
by_id = {e["id"]: e for e in events}
incoming = {}
for e in events:
    nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
    if nxt:
        incoming.setdefault(nxt["id"], []).append(e["id"])
    for b in (e.get("branches") or []):
        incoming.setdefault(b["merges_to"], []).append(e["id"])

print("Nodes with MULTIPLE incoming edges (true convergence points):")
for e in sorted(events, key=lambda x: x["index"]):
    inc = incoming.get(e["id"], [])
    if len(inc) > 1:
        print(f"  {e['id']} (idx {e['index']}) <- {inc}   marked_bottleneck={e['is_bottleneck']}")

print()
print("Current is_bottleneck flags:", [e["id"] for e in sorted(events, key=lambda x: x["index"]) if e["is_bottleneck"]])
print("Final events:", [e["id"] for e in events if e["is_final"]])
