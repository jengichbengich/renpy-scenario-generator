label eve_event_12_branch_12a:
    python:
        eve.set_decision("12a", True)
    "The choice of decision_a settles over them."
    jump eve_event_13

label eve_event_12_branch_12b:
    python:
        eve.set_decision("12b", True)
    "The choice of decision_b settles over them."
    jump eve_event_13
