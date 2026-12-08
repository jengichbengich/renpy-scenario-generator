label eve_event_3_branch_3a:
    python:
        eve.set_decision("3a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_4

label eve_event_3_branch_3b:
    python:
        eve.set_decision("3b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_4
