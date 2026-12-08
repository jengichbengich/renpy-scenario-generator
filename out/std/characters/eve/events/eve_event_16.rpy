label eve_event_16:
    python:
        eve.love.max = 40
        eve.sub.max = 40
        eve.dom.max = 40
    "Eve looks at the player with a faint smile."
    "She considers the moment: развязка: решение по контролирующей идее."
    "So she weighs what comes next, and what it will cost her."
    "The room is quiet except for the hum of the projector."
    "A pause stretches between them, heavy with unspoken words."
    "She turns away for a moment, then looks back."
    "There is a flicker of doubt in her eyes."
    "The clock on the wall ticks past another minute."
    "The room is quiet except for the hum of the projector."
    "A pause stretches between them, heavy with unspoken words."
    "She turns away for a moment, then looks back."
    menu:
        "decision_a":
            jump eve_event_16_branch_16a
        "decision_b":
            jump eve_event_16_branch_16b
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_17
    return
