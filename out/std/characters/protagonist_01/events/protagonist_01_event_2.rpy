label protagonist_01_event_2:
    python:
        eve.love.max = 20
        trust = 1
        conflict = 1
    "Протагонист_01: Я замечал, что ты часто молчишь, когда мы вместе."
    "Протагонист_01: Сегодня я решил поделиться одной своей слабостью."
    "Протагонист_01: Иногда мне кажется, что я не справляюсь с ответственностью."
    "Протагонист_01: Но именно в эти моменты я ценю твоё присутствие."
    "Протагонист_01: Поэтому я чувствую, что могу доверять тебе больше."
    "Протагонист_01: А ты, как думаешь, что помогает нам сближаться?"
    "Протагонист_01: Мне нравится, когда мы говорим правду друг другу."
    "Протагонист_01: Это создаёт прочную основу для наших отношений."
    "Протагонист_01: Я рад, что мы можем быть открытыми друг к другу."
    "Протагонист_01: Впереди будет много вызовов, но вместе мы справимся."
    "Протагонист_01: Спасибо, что принимаешь меня таким, какой я есть."
    menu:
        "character remains loyal to the group":
            jump protagonist_01_event_2_branch_branch_loyal
        "character begins to doubt the group":
            jump protagonist_01_event_2_branch_branch_doubt
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_3
    return
