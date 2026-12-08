#!/usr/bin/env python3
"""Fix is_bottleneck flags to match the true convergence points of the graph.

A bottleneck, per the Branch & Bottleneck spec, is a node where branches
converge (multiple incoming edges). The current plan wrongly flags the branch
*source* events (6, 14, 16) instead of the merge targets (7, 15, 17).

This rewrites arc_plan.json so:
  - is_bottleneck=true exactly on nodes with >1 incoming edges (convergence),
  - the top-level "bottlenecks" list matches those indices.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
plan_path = ROOT / "out" / "data" / "arc_plan.json"
plan = json.load(open(plan_path, encoding="utf-8"))
events = plan["events"]

incoming = {}
for e in events:
    nxt = next((x for x in events if x["index"] == e["index"] + 1), None)
    if nxt:
        incoming.setdefault(nxt["id"], []).append(e["id"])
    for b in (e.get("branches") or []):
        incoming.setdefault(b["merges_to"], []).append(e["id"])

new_bottlenecks = []
for e in sorted(events, key=lambda x: x["index"]):
    inc = incoming.get(e["id"], [])
    # A convergence point (more than one incoming edge) is a bottleneck.
    # The final event is its own category; keep it out of the bottleneck list
    # but mark it as a bottleneck too only if it is a convergence point.
    is_conv = len(inc) > 1
    e["is_bottleneck"] = is_conv
    if is_conv and not e.get("is_final"):
        new_bottlenecks.append(e["index"])

plan["bottlenecks"] = sorted(new_bottlenecks)

with open(plan_path, "w", encoding="utf-8") as f:
    json.dump(plan, f, ensure_ascii=False, indent=2)
    f.write("\n")

print("Updated bottleneck flags.")
print("New bottlenecks (convergence, non-final):", new_bottlenecks)
print("Final:", [e["id"] for e in events if e.get("is_final")])
