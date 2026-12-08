label eve_event_2:
    python:
        eve.love.max = 25
        eve.sub.max = 25
        eve.dom.max = 25
    "Ева смотрит на игрока с едва уловимой улыбкой."
    "She considers the moment: обсудить прошлый опыт; выбор близости (жанр: Love Status)."
    "И она взвешивает, что будет дальше, и какой это будет для неё ценой."
    "В комнате тихо, кроме гудения проектора."
    "Между ними повисла пауза, тяжёлая от невысказанных слов."
    "Она на мгновение отводит взгляд, а затем снова смотрит на него."
    "В её глазах мелькнуло сомнение."
    "На стене часы отбили ещё одну минуту."
    "В комнате тихо, кроме гудения проектора."
    "Между ними повисла пауза, тяжёлая от невысказанных слов."
    "Она на мгновение отводит взгляд, а затем снова смотрит на него."
    menu:
        "decision_a":
            jump eve_event_2_branch_2a
        "decision_b":
            jump eve_event_2_branch_2b
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_3
    return
