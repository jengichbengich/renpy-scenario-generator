label eve_event_2_branch_2a:
    python:
        eve.set_decision("2a", True)
    "The choice of decision_a settles over them."
    jump eve_event_3

label eve_event_2_branch_2b:
    python:
        eve.set_decision("2b", True)
    "The choice of decision_b settles over them."
    jump eve_event_3
