label eve_event_6_branch_6a:
    python:
        eve.set_decision("6a", True)
    "The choice of decision_a settles over them."
    jump eve_event_7

label eve_event_6_branch_6b:
    python:
        eve.set_decision("6b", True)
    "The choice of decision_b settles over them."
    jump eve_event_7
