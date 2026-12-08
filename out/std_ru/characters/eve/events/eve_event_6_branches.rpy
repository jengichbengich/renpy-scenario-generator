label eve_event_6_branch_6a:
    python:
        eve.set_decision("6a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_7

label eve_event_6_branch_6b:
    python:
        eve.set_decision("6b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_7
