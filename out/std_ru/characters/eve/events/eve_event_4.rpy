label eve_event_4:
    python:
        eve.love.max = 40
        eve.sub.max = 40
        eve.dom.max = 40
    "Ева смотрит на игрока с едва уловимой улыбкой."
    "She considers the moment: кризис: сомнение в контроле vs доверие (жанр: Love Status)."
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
            jump eve_event_4_branch_4a
        "decision_b":
            jump eve_event_4_branch_4b
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_5
    return
