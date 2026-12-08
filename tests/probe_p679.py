#!/usr/bin/env python3
"""Probe phase 6/7/9 data functions (no server needed)."""
import sys
sys.path.insert(0, "C:\\atonar")
from console import app

for pid, fn in ((6, app.phase_6_data), (7, app.phase_7_data), (9, app.phase_9_data)):
    d = fn()
    rows = d.get("branches", d.get("triggers", d.get("files", [])))
    print(f"phase {pid}: green={d.get('green')}, checks={len(d.get('checks', []))}, rows={len(rows)}")
    for c in d.get("checks", [])[:5]:
        print("   ", c["status"], "-", c["name"])
    print()
