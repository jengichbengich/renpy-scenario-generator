label eve_event_14_branch_14a:
    python:
        eve.set_decision("14a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_15

label eve_event_14_branch_14b:
    python:
        eve.set_decision("14b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_15
