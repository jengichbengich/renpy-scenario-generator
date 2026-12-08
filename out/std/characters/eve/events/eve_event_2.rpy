label eve_event_2:
    python:
        eve.love.max = 25
        eve.sub.max = 25
        eve.dom.max = 25
    "Eve looks at the player with a faint smile."
    "She considers the moment: обсудить прошлый опыт; выбор близости (жанр: Love Status)."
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
            jump eve_event_2_branch_2a
        "decision_b":
            jump eve_event_2_branch_2b
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_3
    return
