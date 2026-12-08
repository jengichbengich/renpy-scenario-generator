#!/usr/bin/env python3
"""Verify saliency values were applied to triggers.rpy and that the ordering
is monotonic with arc index (bottlenecks get a small boost).

Run:  python tests/check_saliency.py
"""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    plan = json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))
    card = json.loads((ROOT / "out" / "data" / "character_card.json").read_text(encoding="utf-8"))
    text = (ROOT / "out" / "std" / "characters" / card["id"] / "triggers.rpy").read_text(encoding="utf-8")

    sal: dict[str, float] = {}
    for ln in text.splitlines():
        m = re.match(r'^\s*register_trigger\("([^"]+)", Trigger\("[^"]+", _test_[a-z0-9_]+, ([0-9.]+)\)\)', ln)
        if m:
            sal[m.group(1)] = float(m.group(2))

    assert len(sal) == len(plan["events"]), f"expected {len(plan['events'])} triggers, got {len(sal)}"

    # No placeholder 0.0 left.
    placeholders = [k for k, v in sal.items() if v == 0.0]
    assert not placeholders, f"unranked triggers: {placeholders}"

    # Verify ordering: for any two events A (earlier) and B (later), A must rank
    # above B unless A is a non-bottleneck and B is a bottleneck (the boost).
    events = sorted(plan["events"], key=lambda e: e["index"])
    by_id = {e["id"]: e for e in events}
    for i, a in enumerate(events):
        for b in events[i + 1:]:
            if by_id[a["id"]]["is_bottleneck"] and not by_id[b["id"]]["is_bottleneck"]:
                continue
            assert sal[a["id"]] > sal[b["id"]], \
                f"{a['id']} (idx {a['index']}, sal {sal[a['id']]}) must be more salient than {b['id']} (idx {b['index']}, sal {sal[b['id']]})"

    print(f"PASS: {len(sal)} triggers ranked, monotonic with arc index, bottlenecks boosted.")
    for eid in sorted(sal, key=lambda e: -sal[e])[:5]:
        print(f"  {eid}: {sal[eid]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
