label eve_event_7:
    python:
        eve.love.max = 40
        eve.sub.max = 40
        eve.dom.max = 40
    "Eve looks at the player with a faint smile."
    "She considers the moment: слияние после кризиса; новый уровень близости."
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
            python:
                eve.set_decision("a", True)
            "The choice of decision_a settles over them."
        "decision_b":
            python:
                eve.set_decision("b", True)
            "The choice of decision_b settles over them."
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_8
    return
