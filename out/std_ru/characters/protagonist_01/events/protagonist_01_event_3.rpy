label protagonist_01_event_3:
    python:
        eve.love.max = 30
        trust = 0
        conflict = 2
    "Протагонист_01: «Я больше не могу притворяться, что всё в порядке»."
    "Протагонист_01: «Каждый новый день приближает нас к краю»."
    "Протагонист_01: «Но именно сейчас мы должны принять решение»."
    "Протагонист_01: «Если мы не действуем, всё потеряно»."
    "Протагонист_01: «Поэтому я выбираю смелость вместо страха»."
    "Протагонист_01: «Это будет переломный момент для всех нас»."
    "Протагонист_01: «Ставки растут с каждым шагом»."
    "Протагонист_01: «Мы должны быть готовы к последствиям»."
    "Протагонист_01: «Но именно так мы обретём свободу»."
    "Протагонист_01: «Время пришло для решающего шага»."
    "Протагонист_01: «Давайте начнём этот счёт»."
    menu:
        "character offers a sincere apology":
            jump protagonist_01_event_3_branch_branch_apologize
        "character doubles down on their stance":
            jump protagonist_01_event_3_branch_branch_double_down
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_4
    return
