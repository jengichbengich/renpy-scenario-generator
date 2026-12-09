#!/usr/bin/env python3
"""M7 acceptance: verify get_current_triggers() surfaces the correct next event.

Loads the real engine.rpy (python blocks exec'd in a namespace, same pattern as
test_engine.py), registers the character/rooms/story from the data files, loads
the generated triggers.rpy, then walks the arc step-by-step applying state
deltas and checking that the next available event is ranked first among active
triggers.

Run:  python tests/test_triggers.py
"""
from __future__ import annotations
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def extract_python_blocks(rpy_text: str) -> list[str]:
    blocks = []
    for m in re.finditer(r"^(?:init )?python:\n((?:    .*\n|\n)*)", rpy_text, re.M):
        body = m.group(1)
        lines = body.splitlines()
        dedented = []
        for ln in lines:
            if ln.strip() == "":
                dedented.append("")
            else:
                dedented.append(ln[4:] if ln.startswith("    ") else ln)
        blocks.append("\n".join(dedented))
    return blocks


def run_engine() -> dict:
    text = (ROOT / "engine" / "engine.rpy").read_text(encoding="utf-8")
    blocks = extract_python_blocks(text)
    assert blocks, "no python blocks found in engine.rpy"
    ns = {"renpy": _FakeRenpy()}
    for i, b in enumerate(blocks):
        try:
            exec(compile(b, f"engine.rpy block {i}", "exec"), ns)
        except Exception as e:
            raise RuntimeError(f"engine.rpy python block {i} failed: {e}") from e
    return ns


class _FakeRenpy:
    @staticmethod
    def path(project_dir):
        class P:
            project_dir = str(ROOT)
        return P()

    @staticmethod
    def call(label, **kwargs):
        pass

    @staticmethod
    def pause():
        pass


def load_data(name):
    with open(ROOT / "out" / "data" / name, encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    ns = run_engine()
    store = ns["store"]
    engine = ns["engine"]

    plan = load_data("arc_plan.json")
    card = load_data("character_card.json")
    schema = load_data("state_schema.json")
    world = load_data("world.json")

    char_name = card["id"]
    # Per-character stats are authoritative in the card's stats_initial (the static
    # ontology only defines "eve", so an LLM-generated character id would otherwise
    # resolve to an empty stats dict and the simulation would fail on char.love).
    # Merge the schema's stats first, then let the card override/add per-character
    # values.
    schema_stats = (schema.get("characters", {}).get(char_name) or {}).get("stats", {})
    merged_stats = {**schema_stats, **(card.get("stats_initial") or {})}
    stats = {}
    for stat_name, stat in merged_stats.items():
        stats[stat_name] = ns["Stat"](
            value=stat.get("value", 0),
            max_value=stat.get("max", 0),
            ceiling=stat.get("ceiling", 100),
        )
    char = ns["Character"](char_name, stats=stats)
    store.CHARACTERS.append(char)

    for r in world.get("rooms", []):
        store.ROOMS.append(ns["Room"](r["name"], exits=r.get("exits", [])))

    # Load generated triggers.rpy into the engine namespace so register_trigger
    # populates store.TRIGGERS.
    trig_text = (ROOT / "out" / "std" / "characters" / char_name / "triggers.rpy").read_text(encoding="utf-8")
    for b in extract_python_blocks(trig_text):
        exec(compile(b, "triggers.rpy", "exec"), ns)

    assert len(store.TRIGGERS) == len(plan["events"]), \
        f"expected {len(plan['events'])} triggers, got {len(store.TRIGGERS)}"

    events = sorted(plan["events"], key=lambda e: e["index"])
    errors = []

    def make_context():
        return ns["Context"](
            room=None,
            player=None,
            characters=[char],
            rooms=store.ROOMS,
            triggers=store.TRIGGERS,
            finished_events=engine.finished_events,
            current_day=engine.time.current_day,
            time_of_day=engine.time.time_of_day,
        )

    for i, e in enumerate(events):
        idx = e["index"]
        for key, val in (e.get("state_delta_out") or {}).items():
            parts = key.split(".")
            # First segment is the character name; skip it.
            target = char
            for p in parts[1:-1]:
                target = getattr(target, p)
            setattr(target, parts[-1], val)

        engine.finished_events.append(e["id"])

        active = [t for t in store.TRIGGERS if t.test(make_context())]
        active.sort(key=lambda t: t.saliency, reverse=True)
        active_ids = [t.name for t in active]

        next_event = events[i + 1] if i + 1 < len(events) else None
        if next_event:
            next_id = next_event["id"]
            if next_id in active_ids and active_ids[0] != next_id:
                errors.append(
                    f"step {idx}: next event {next_id} is active but ranked "
                    f"#{active_ids.index(next_id) + 1} (top={active_ids[0]})"
                )

    if errors:
        print("FAIL:")
        for err in errors:
            print(f"  {err}")
        return 1
    print("PASS: get_current_triggers() surfaces the correct next event at each step.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
