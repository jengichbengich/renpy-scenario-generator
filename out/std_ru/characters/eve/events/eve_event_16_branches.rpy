label eve_event_16_branch_16a:
    python:
        eve.set_decision("16a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_17

label eve_event_16_branch_16b:
    python:
        eve.set_decision("16b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_17
