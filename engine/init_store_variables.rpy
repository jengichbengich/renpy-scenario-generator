# -*- coding: utf-8 -*-
# init_store_variables.rpy — initialise runtime state from the frozen schema (M1).
#
# This file is loaded at game start. It reads out/data/state_schema.json and
# materialises the in-memory objects (characters, stats, decisions, counters,
# engine time, stories). The schema is FROZEN after M1; changing it requires a
# migration (see validator/schema_linter.py for the contract).

init python:
    import json
    from pathlib import Path

    # ------------------------------------------------------------------
    # Load the frozen state schema
    # ------------------------------------------------------------------
    _schema = load_state_schema()

    # ------------------------------------------------------------------
    # Characters + stats
    # ------------------------------------------------------------------
    for char_id, char_data in _schema["characters"].items():
        stats = {}
        for stat_name, s in char_data["stats"].items():
            stats[stat_name] = Stat(
                value=s["value"],
                max_value=s["max"],
                ceiling=s["ceiling"],
            )
        character = Character(
            name=char_id,
            stats=stats,
            decisions=dict(char_data.get("decisions", {})),
            counters=dict(char_data.get("counters", {})),
        )
        register_character(char_id, character)

    # ------------------------------------------------------------------
    # Player
    # ------------------------------------------------------------------
    _player = Character(
        name="player",
        stats={},
        decisions=dict(_schema.get("player", {}).get("decisions", {})),
        counters=dict(_schema.get("player", {}).get("counters", {})),
    )

    # Bind each character to a module-level global so generated event code can
    # reference it directly (e.g. `eve.love.max = 40` in an event .rpy).
    for _char in store.CHARACTERS:
        globals()[_char.name] = _char

    # ------------------------------------------------------------------
    # Engine time / cooldowns / finished events
    # ------------------------------------------------------------------
    _eng = _schema.get("engine", {})
    engine.time.current_day = _eng.get("time", {}).get("current_day", 0)
    engine.time.time_of_day = _eng.get("time", {}).get("time_of_day", "MORNING")
    for event_id, c in _eng.get("cooldowns", {}).items():
        engine.set_event_cooldown(event_id, Cooldown(c["until_day"], c["days"]))
    for event_id in _eng.get("finished_events", []):
        engine.mark_finished(event_id)

    # ------------------------------------------------------------------
    # Stories (current_step) — steps themselves are registered by each
    # character's story data at M3/M4; here we only seed the current_step.
    # ------------------------------------------------------------------
    for story_id, s in _schema.get("stories", {}).items():
        guide_manager.register_story(story_id, {})
        guide_manager.get_story(story_id).current_step = s.get("current_step")
