label eve_event_2_branch_2a:
    python:
        eve.set_decision("2a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_3

label eve_event_2_branch_2b:
    python:
        eve.set_decision("2b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_3
