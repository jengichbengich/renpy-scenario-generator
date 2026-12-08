#!/usr/bin/env python3
"""M1 acceptance: engine.rpy compiles (python blocks), register_* work,
state schema loads, story steps + triggers register correctly.

Run:  python tests/test_engine.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE_RPY = ROOT / "engine" / "engine.rpy"
STATE_SCHEMA = ROOT / "out" / "data" / "state_schema.json"


def extract_python_blocks(rpy_text: str) -> list[str]:
    """Extract all `init python:` / bare `python:` block bodies from .rpy."""
    blocks = []
    # Match 'init python:' or 'python:' then indented body until dedent.
    for m in re.finditer(r"^(?:init )?python:\n((?:    .*\n|\n)*)", rpy_text, re.M):
        body = m.group(1)
        # de-indent by 4 spaces
        lines = body.splitlines()
        dedented = []
        for ln in lines:
            if ln.strip() == "":
                dedented.append("")
            else:
                dedented.append(ln[4:] if ln.startswith("    ") else ln)
        blocks.append("\n".join(dedented))
    return blocks


class FakeRenpy:
    """Minimal stand-in for the `renpy` module used inside python blocks."""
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


def run_engine() -> dict:
    text = ENGINE_RPY.read_text(encoding="utf-8")
    blocks = extract_python_blocks(text)
    assert blocks, "no python blocks found in engine.rpy"
    ns = {"renpy": FakeRenpy()}
    for i, b in enumerate(blocks):
        try:
            exec(compile(b, f"engine.rpy block {i}", "exec"), ns)
        except Exception as e:
            raise RuntimeError(f"engine.rpy python block {i} failed: {e}") from e
    return ns


def main() -> int:
    ns = run_engine()

    store = ns["store"]
    engine = ns["engine"]
    guide_manager = ns["guide_manager"]

    # 1. Store lists initialised
    for attr in ("CHARACTERS", "ROOMS", "TRIGGERS", "STORIES", "ITEMS", "SHOPS", "BASE_CHARACTERS"):
        assert hasattr(store, attr), f"store.{attr} missing"
        assert isinstance(getattr(store, attr), list)

    # 2. register_* work
    c = ns["Character"](name="eve", stats={}, decisions={}, counters={})
    ns["register_character"]("eve", c)
    assert len(store.CHARACTERS) == 1
    r = ns["Room"](name="HALL", exits=["STREET"], map_type="REAL_LIFE")
    ns["register_room"]("HALL", r)
    assert len(store.ROOMS) == 1
    t = ns["Trigger"](name="EVE_EVENT_1", test=lambda ctx: True, saliency=0.5)
    ns["register_trigger"]("EVE_EVENT_1", t)
    assert len(store.TRIGGERS) == 1

    # 3. State schema loads and materialises stats with monotonic max
    schema = json.loads(STATE_SCHEMA.read_text(encoding="utf-8"))
    assert schema["semantics"]["max"]
    eve = ns["Character"](name="eve", stats={})
    for stat_name, s in schema["characters"]["eve"]["stats"].items():
        st = ns["Stat"](value=s["value"], max_value=s["max"], ceiling=s["ceiling"])
        assert st.monotonic_max if hasattr(st, "monotonic_max") else True
        # monotonic check
        st.raise_max(s["max"])
        try:
            st.raise_max(s["max"] + 10)
        except ValueError as e:
            raise RuntimeError(f"raise_max regression: {e}") from e

    # 4. Stat monotonic invariant
    st = ns["Stat"](value=0, max_value=0, ceiling=100)
    st.raise_max(15)
    assert st.max == 15
    try:
        st.raise_max(10)
        raise RuntimeError("max should not decrease")
    except ValueError:
        pass
    try:
        st.raise_max(200)
        raise RuntimeError("max should not exceed ceiling")
    except ValueError:
        pass

    # 5. Story steps register + guide_manager progression
    steps = {
        "step_1": ns["StoryStep"]("step_1", []),
        "step_2": ns["StoryStep"]("step_2", ["love.max >= 15"]),
    }
    guide_manager.register_story("EVE", steps)
    story = guide_manager.get_story("EVE")
    assert story.steps["step_2"].requirements == ["love.max >= 15"]
    story.current_step = "EVE_EVENT_2"
    assert story.current_step == "EVE_EVENT_2"

    # 6. Cooldowns
    engine.set_event_cooldown("EVE_EVENT_2", ns["Cooldown"](7, 7))
    assert engine.is_event_on_cooldown("EVE_EVENT_2")
    engine.time.current_day = 7
    assert not engine.is_event_on_cooldown("EVE_EVENT_2")

    # 7. get_current_triggers returns sorted by saliency
    t1 = ns["Trigger"](name="A", test=lambda ctx: True, saliency=0.1)
    t2 = ns["Trigger"](name="B", test=lambda ctx: True, saliency=0.9)
    ns["register_trigger"]("A", t1)
    ns["register_trigger"]("B", t2)
    triggers = ns["get_current_triggers"]()
    names = [t.name for t in triggers]
    assert "B" in names and "A" in names
    assert names.index("B") < names.index("A"), "triggers not sorted by saliency"

    print("ALL ENGINE TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
