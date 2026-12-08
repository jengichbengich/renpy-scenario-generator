label eve_event_18:
    python:
        eve.love.max = 40
        eve.sub.max = 40
        eve.dom.max = 40
    "Eve looks at the player with a faint smile."
    "She considers the moment: финал: принятие истины и освобождение."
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
    return
