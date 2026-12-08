label eve_event_12_branch_12a:
    python:
        eve.set_decision("12a", True)
    "Выбор «decision_a» нависает над ними."
    jump eve_event_13

label eve_event_12_branch_12b:
    python:
        eve.set_decision("12b", True)
    "Выбор «decision_b» нависает над ними."
    jump eve_event_13
