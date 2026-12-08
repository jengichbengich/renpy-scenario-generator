label eve_event_4_branch_4a:
    python:
        eve.set_decision("4a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_5

label eve_event_4_branch_4b:
    python:
        eve.set_decision("4b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_5
