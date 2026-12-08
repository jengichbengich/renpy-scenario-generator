#!/usr/bin/env python3
"""Spec #7 check: 10 different config_vectors must each give a different arc.

Run: python tests/check_input_dependence.py
"""
from __future__ import annotations
import copy
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.agent_3_arc_planner import ArcPlanner  # noqa: E402

card = json.loads((ROOT / "out" / "data" / "character_card.json").read_text(encoding="utf-8"))
base_cfg = json.loads((ROOT / "out" / "data" / "config_vector.json").read_text(encoding="utf-8"))
world = json.loads((ROOT / "out" / "data" / "world.json").read_text(encoding="utf-8"))


def make_cfg(i: int) -> dict:
    cfg = copy.deepcopy(base_cfg)
    inter = ["branch_bottleneck", "linear", "forking_path", "branch_bottleneck", "linear",
             "forking_path", "branch_bottleneck", "linear", "forking_path", "branch_bottleneck"][i]
    ext = [["Action", "Crime"], ["Horror", "Thriller"], ["Western", "Love"], ["Society", "Performance"],
           ["War", "Crime"], ["Action", "Love"], ["Horror", "Society"], ["Thriller", "Western"],
           ["Crime", "Performance"], ["Love", "Action"]][i]
    intg = [["Status"], ["Moral"], ["Worldview"], ["Status"], ["Moral"], ["Worldview"],
            ["Status"], ["Moral"], ["Worldview"], ["Status"]][i]
    cfg["P3.4"] = {"interactive": inter}
    cfg["P4.1"] = {"genre_external": ext}
    cfg["P4.2"] = {"genre_internal": intg}
    cfg["P6.1"] = {"scene_siquel_ratio": round(0.4 + i * 0.03, 2)}
    return cfg


def main() -> int:
    p = ArcPlanner()
    hashes = set()
    ok = True
    for i in range(10):
        cfg = make_cfg(i)
        res = p.generate({"character_card": card, "config_vector": cfg, "world": world})
        h = hashlib.sha256(json.dumps(res, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
        hashes.add(h)
        print(f"cfg {i}: events={len(res['events'])} hash={h}")
    distinct = len(hashes)
    print(f"distinct arcs: {distinct} / 10")
    if distinct < 10:
        ok = False
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
