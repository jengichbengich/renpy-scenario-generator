label eve_event_9_branch_9a:
    python:
        eve.set_decision("9a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_10

label eve_event_9_branch_9b:
    python:
        eve.set_decision("9b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_10
