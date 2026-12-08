# -*- coding: utf-8 -*-
# engine.rpy — data-driven narrative engine (M1, Phase 0)
#
# All entities (characters, rooms, triggers, stories, items, shops) are
# registered as DATA in the store via register_*() functions. Events are
# self-contained .rpy labels that change state and return to the game loop.
#
# Semantics (see out/data/state_schema.json):
#   char.<stat>.max    — ceiling of the relationship; MONOTONIC non-decreasing.
#                        It is the gate for availability of the next arc step.
#   char.<stat>.value  — accumulated experience; can grow AND fall.
#   decisions          — boolean/scalar decisions of character or player.
#   counters           — repetition counters for events.

init python:
    import json
    from pathlib import Path

    # ------------------------------------------------------------------
    # Store: repository manager (single source of registered data)
    # ------------------------------------------------------------------
    class Store:
        def __init__(self):
            self.CHARACTERS = []
            self.ROOMS = []
            self.TRIGGERS = []
            self.STORIES = []
            self.ITEMS = []
            self.SHOPS = []
            self.BASE_CHARACTERS = []

    store = Store()

    # ------------------------------------------------------------------
    # Core domain classes
    # ------------------------------------------------------------------
    class Stat:
        """love / sub / dom — two mechanisms: max (gate) and value (experience)."""
        def __init__(self, value=0, max_value=0, ceiling=100):
            self.value = value
            self.max = max_value
            self.ceiling = ceiling

        def raise_max(self, new_max):
            """Raise the ceiling of the relationship (monotonic)."""
            if new_max < self.max:
                raise ValueError(
                    f"max regression: {self.max} -> {new_max} "
                    "(max must be monotonically non-decreasing)"
                )
            if new_max > self.ceiling:
                raise ValueError(f"max {new_max} exceeds ceiling {self.ceiling}")
            self.max = new_max

        def __repr__(self):
            return f"Stat(value={self.value}, max={self.max}, ceiling={self.ceiling})"

    class Character:
        def __init__(self, name, stats=None, decisions=None, counters=None):
            self.name = name
            self.stats = stats or {}
            # Attach each stat as a direct attribute so generated code can use
            # dotted paths like eve.love.max (assignment to a nested attribute).
            for _stat_name, _stat in self.stats.items():
                setattr(self, _stat_name, _stat)
            self.decisions = decisions or {}
            self.counters = counters or {}
            self.current_location = None

        def set_decision(self, key, value):
            self.decisions[key] = value

        def get_decision(self, key, default=None):
            return self.decisions.get(key, default)

        def increase_counter(self, key):
            self.counters[key] = self.counters.get(key, 0) + 1

        def get_counter(self, key, default=0):
            return self.counters.get(key, default)

        def move(self, room):
            self.current_location = room.name

        def get_current_location(self):
            return self.current_location

    class Room:
        def __init__(self, name, exits=None, map_type="REAL_LIFE",
                     present_characters=None, sublocations=None):
            self.name = name
            self.exits = exits or []
            self.map_type = map_type
            self.present_characters = present_characters or []
            self.sublocations = sublocations or []

        def __repr__(self):
            return f"Room({self.name}, {self.map_type})"

    class Trigger:
        def __init__(self, name, test, saliency=0.0):
            self.name = name
            self.test = test
            self.saliency = saliency

        def __repr__(self):
            return f"Trigger({self.name})"

    class StoryStep:
        def __init__(self, step_id, requirements=None):
            self.step_id = step_id
            self.requirements = requirements or []

        def __repr__(self):
            return f"StoryStep({self.step_id}, {self.requirements})"

    class Story:
        def __init__(self, story_id, steps=None, start_status=None):
            self.story_id = story_id
            self.steps = steps or {}
            self.current_step = None

        def __repr__(self):
            return f"Story({self.story_id}, current_step={self.current_step})"

    class Cooldown:
        def __init__(self, until_day, days):
            self.until_day = until_day
            self.days = days

        def __repr__(self):
            return f"Cooldown(until_day={self.until_day}, days={self.days})"

    class Engine:
        def __init__(self):
            self.time = Time()
            self.cooldowns = {}
            self.finished_events = []
            self.calls_queue = []

        # -- time -------------------------------------------------------
        def move_time(self, offset=1):
            self.time.move_time(offset)

        # -- cooldowns --------------------------------------------------
        def set_event_cooldown(self, event_id, cooldown):
            self.cooldowns[event_id] = cooldown

        def is_event_on_cooldown(self, event_id):
            c = self.cooldowns.get(event_id)
            if c is None:
                return False
            return self.time.current_day < c.until_day

        # -- finished events --------------------------------------------
        def mark_finished(self, event_id):
            if event_id not in self.finished_events:
                self.finished_events.append(event_id)

        # -- game loop ---------------------------------------------------
        def run(self):
            self.manage_state()
            if self.calls_queue:
                game_label = self.calls_queue.popleft()
                renpy.call(game_label.name, **game_label.args)
                self.music_player.play_normal_bgm_loop()
            self.render()
            renpy.pause()

        def manage_state(self):
            # Hook: engine-side invariants (e.g. cooldown expiry)
            for event_id, c in list(self.cooldowns.items()):
                if self.time.current_day >= c.until_day:
                    del self.cooldowns[event_id]

        def render(self):
            pass  # HUD rendered from context by base_hud

        # -- room movement --------------------------------------------------
        def move_to(self, room):
            """Move the player to a room. `room` is a GameAvailableRoom name."""
            global _current_room
            _current_room = room

    class Time:
        def __init__(self):
            self.current_day = 0
            self.time_of_day = "MORNING"
            self.day_of_week = "MONDAY"

        def move_time(self, offset=1):
            self.current_day += offset

    # ------------------------------------------------------------------
    # Guide manager (story step progression)
    # ------------------------------------------------------------------
    class GuideManager:
        def __init__(self):
            self.stories = {}

        def get_story(self, story_id):
            return self.stories[story_id]

        def register_story(self, story_id, steps, start_status=None):
            story = Story(story_id, steps, start_status)
            self.stories[story_id] = story
            store.STORIES.append(story)
            return story

    guide_manager = GuideManager()
    engine = Engine()

    # ------------------------------------------------------------------
    # String-enum constants referenced by generated event code.
    # Ren'Py string enums (GameStory / GameAvailableEvent / GameAvailableRoom)
    # are plain strings at runtime; generated .rpy code uses them as names.
    # ------------------------------------------------------------------
    class GameStory:
        EVE = "EVE"

    class GameAvailableEvent:
        EVE_EVENT_1 = "EVE_EVENT_1"
        EVE_EVENT_2 = "EVE_EVENT_2"
        EVE_EVENT_3 = "EVE_EVENT_3"
        EVE_EVENT_4 = "EVE_EVENT_4"
        EVE_EVENT_5 = "EVE_EVENT_5"
        EVE_EVENT_6 = "EVE_EVENT_6"
        EVE_EVENT_7 = "EVE_EVENT_7"
        EVE_EVENT_8 = "EVE_EVENT_8"
        EVE_EVENT_9 = "EVE_EVENT_9"
        EVE_EVENT_10 = "EVE_EVENT_10"
        EVE_EVENT_11 = "EVE_EVENT_11"
        EVE_EVENT_12 = "EVE_EVENT_12"
        EVE_EVENT_13 = "EVE_EVENT_13"
        EVE_EVENT_14 = "EVE_EVENT_14"
        EVE_EVENT_15 = "EVE_EVENT_15"
        EVE_EVENT_16 = "EVE_EVENT_16"
        EVE_EVENT_17 = "EVE_EVENT_17"
        EVE_EVENT_18 = "EVE_EVENT_18"

    class GameAvailableRoom:
        INSTITUTE_HALL = "INSTITUTE_HALL"
        LIBRARY = "LIBRARY"
        MC_ROOM = "MC_ROOM"
        STREET = "STREET"

    # ------------------------------------------------------------------
    # Game context (passed to triggers)
    # ------------------------------------------------------------------
    class Context:
        def __init__(self, room, player, characters, rooms, triggers,
                     finished_events, current_day, time_of_day):
            self.room = room
            self.player = player
            self.characters = characters
            self.rooms = rooms
            self.triggers = triggers
            self.finished_events = finished_events
            self.current_day = current_day
            self.time_of_day = time_of_day

    def get_game_context():
        """Build the context object passed to trigger.test().

        The active room and player are resolved at runtime by the game loop;
        here we expose the repository contents and engine state.
        """
        return Context(
            room=_current_room,
            player=_player,
            characters=store.CHARACTERS,
            rooms=store.ROOMS,
            triggers=store.TRIGGERS,
            finished_events=engine.finished_events,
            current_day=engine.time.current_day,
            time_of_day=engine.time.time_of_day,
        )

    _current_room = None  # set by engine.move_to() at runtime
    _player = None        # set in init_store_variables.rpy

    # ------------------------------------------------------------------
    # Repository manager: register_* (data, not code)
    # ------------------------------------------------------------------
    def register_character(name, character):
        store.CHARACTERS.append(character)

    def register_room(name, room):
        store.ROOMS.append(room)

    def register_trigger(name, trigger):
        store.TRIGGERS.append(trigger)

    def register_story(story_id, steps, status=None):
        guide_manager.register_story(story_id, steps, status)

    def register_item(name, item):
        store.ITEMS.append(item)

    def register_shop(name, shop):
        store.SHOPS.append(shop)

    def register_base_character(name, character_link):
        store.BASE_CHARACTERS.append((name, character_link))

    # ------------------------------------------------------------------
    # Current triggers (sorted by saliency — see M7)
    # ------------------------------------------------------------------
    def get_current_triggers():
        ctx = get_game_context()
        active = [
            t for t in store.TRIGGERS
            if t.name not in engine.finished_events and t.test(ctx)
        ]
        active.sort(key=lambda t: t.saliency, reverse=True)
        return active

    # ------------------------------------------------------------------
    # Load state schema (frozen at M1; changes only via migration)
    # ------------------------------------------------------------------
    def load_state_schema():
        path = Path(renpy.path.project_dir) / "out" / "data" / "state_schema.json"
        with open(path, encoding="utf-8") as f:
            return json.load(f)
