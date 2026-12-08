#!/usr/bin/env python3
"""Probe the green/freezable status of every phase (no server needed)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from console import app as A  # noqa: E402

CHECK_FNS = {0: "phase_0_checks", 1: "phase_1_checks", 2: "phase_2_checks", 3: "phase_3_checks"}

for pid in range(11):
    detail = ""
    if pid in CHECK_FNS:
        d = getattr(A, CHECK_FNS[pid])()
        reds = [c["name"] for c in d["checks"] if c["status"] == "red"]
        yellows = [c["name"] for c in d["checks"] if c["status"] == "yellow"]
        detail = f" reds={reds} yellows={yellows}"
    elif pid == 4:
        d = A.phase_4_data()
        rep = d.get("report") or {}
        detail = f" v1_errors={len(rep.get('errors', []))} v1_warnings={len(rep.get('warnings', []))}"
    elif pid == 5:
        d = A.phase_5_data()
        evs = d.get("events", [])
        ok = all(e.get("delta_match") and e.get("menu_changes_state") for e in evs)
        detail = f" events={len(evs)} all_approvable={ok}"
    elif pid == 8:
        d = A.phase_8_data()
        reds = [f["check_name"] for f in d.get("findings", []) if f.get("severity") == "red"]
        yellows = [f["check_name"] for f in d.get("findings", []) if f.get("severity") == "yellow"]
        detail = f" red={reds} yellow={yellows}"
    try:
        fz = A.phase_is_freezable(pid)
        print(f"P{pid}: phase_is_freezable={fz}{detail}")
    except Exception as e:
        print(f"P{pid}: phase_is_freezable ERROR: {e}{detail}")
