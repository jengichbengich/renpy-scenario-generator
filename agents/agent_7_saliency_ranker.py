"""AGENT 7 — Saliency Ranker (M7, Phase 7).

Assigns a saliency score to every event trigger so that
`get_current_triggers()` (which sorts by saliency descending) surfaces the
event the player should act on next.

Scoring (deterministic, from the frozen arc plan):
  - Base: higher for earlier events in the arc (the story progresses forward,
    so the lowest-index available event must rank first).
  - Boost: bottlenecks (convergence points) get a small bonus, because they
    are key dramatic moments that should not be buried under later noise.

The ranker rewrites out/std/characters/<name>/triggers.rpy, replacing the
placeholder saliency (0.0) in each register_trigger() call with the computed
value.

Run:  python -m agents.agent_7_saliency_ranker
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHAR_DIR = ROOT / "out" / "std" / "characters"

# Saliency constants. Base is large so that index ordering dominates; the
# bottleneck bonus is small enough to never reorder two non-bottleneck events
# but large enough to lift a bottleneck above a later non-bottleneck event.
BASE = 1000.0
INDEX_WEIGHT = 10.0   # each arc index step lowers saliency by this much
BOTTLENECK_BONUS = 5.0


def compute_saliencies(arc_plan: dict, card: dict) -> dict[str, float]:
    events = sorted(arc_plan["events"], key=lambda e: e["index"])
    max_index = max(e["index"] for e in events)
    sal = {}
    for e in events:
        score = BASE - INDEX_WEIGHT * (e["index"] - 1)
        if e.get("is_bottleneck"):
            score += BOTTLENECK_BONUS
        sal[e["id"]] = round(score, 2)
    return sal


def _apply_saliencies(text: str, sal: dict[str, float]) -> str:
    """Replace the saliency value in each register_trigger() call."""
    out_lines: list[str] = []
    for ln in text.splitlines():
        m = re.match(r'^(\s*register_trigger\("([^"]+)", Trigger\("[^"]+", _test_[a-z0-9_]+, )0\.0(\)\))\s*$', ln)
        if m:
            eid = m.group(2)
            if eid in sal:
                ln = f"{m.group(1)}{sal[eid]}{m.group(3)}"
        out_lines.append(ln)
    return "\n".join(out_lines) + ("\n" if text.endswith("\n") else "")


def main() -> int:
    plan = json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))
    card = json.loads((ROOT / "out" / "data" / "character_card.json").read_text(encoding="utf-8"))
    sal = compute_saliencies(plan, card)

    out_file = CHAR_DIR / card["id"] / "triggers.rpy"
    if not out_file.exists():
        print(f"missing {out_file}; run AGENT 6 first.")
        return 1
    text = out_file.read_text(encoding="utf-8")
    new_text = _apply_saliencies(text, sal)
    out_file.write_text(new_text, encoding="utf-8")

    print(f"Ranked {len(sal)} triggers. Saliency (top 5):")
    for eid, s in sorted(sal.items(), key=lambda kv: -kv[1])[:5]:
        print(f"  {eid}: {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
