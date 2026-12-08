label eve_event_11:
    python:
        eve.love.max = 40
        eve.sub.max = 40
        eve.dom.max = 40
    "Ева смотрит на игрока с едва уловимой улыбкой."
    "Она обдумывает момент: эмоциональное раскрытие (self-disclosure)."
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
            python:
                eve.set_decision("a", True)
            "Выбор «decision_a» нависает над ними."
        "decision_b":
            python:
                eve.set_decision("b", True)
            "Выбор «decision_b» нависает над ними."
    python:
        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)
        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent.EVE_EVENT_12
    return
