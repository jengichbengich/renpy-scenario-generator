#!/usr/bin/env python3
"""Debug phase 6 branch matching."""
import json, re
from pathlib import Path
ROOT = Path("C:\\atonar")
plan = json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))
for e in plan["events"]:
    branches = e.get("branches") or []
    if not branches:
        continue
    fname = f"eve_event_{e['index']}_branches.rpy"
    text = (ROOT / "out" / "std" / "characters" / "eve" / "events" / fname).read_text(encoding="utf-8")
    labels = set(re.findall(r"label\s+eve_event_\d+_branch_([a-z0-9]+):", text))
    plan_ids = {b.get("id") for b in branches}
    print(f"event {e['id']} (idx {e['index']}):")
    print(f"   plan branch ids: {plan_ids}")
    print(f"   file labels:     {labels}")
    print(f"   merges_to:       {[b.get('merges_to') for b in branches]}")
