label protagonist_01_event_1:
    python:
        eve.love.max = 20
        trust = 0
        conflict = 1
    "Протагонист_01: «Доброе утро. Кажется, мы наконец-то встретились.»"
    "Протагонист_01: «Я заметил, что ты всегда опаздываешь на наши встречи.»"
    "Протагонист_01: «Это немного раздражает, но я понимаю, что у тебя свои дела.»"
    "Протагонист_01: «Сегодня у меня есть немного свободного времени, поэтому я решил заглянуть.»"
    "Протагонист_01: «Как ты себя чувствуешь после вчерашнего события?»"
    "Протагонист_01: «Мне кажется, что между нами есть некоторая напряжённость.»"
    "Протагонист_01: «Но я готов к тому, чтобы мы обсудили это открыто.»"
    "Протагонист_01: «Ты не против, если я буду более прямым в общении?»"
    "Протагонист_01: «Иногда мне нужно быть более прямым, чтобы лучше понимать тебя.»"
    "Протагонист_01: «Давай попробуем начать с этого нового подхода.»"
    "Протагонист_01: «Я думаю, что это может помочь нам сближиться.»"
    menu:
        "player chooses cooperative dialogue":
            jump protagonist_01_event_1_branch_branch_cooperative
        "player chooses confrontational dialogue":
            jump protagonist_01_event_1_branch_branch_confrontational
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_2
    return
