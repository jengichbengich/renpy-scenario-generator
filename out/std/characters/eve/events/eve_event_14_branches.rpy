label eve_event_14_branch_14a:
    python:
        eve.set_decision("14a", True)
    "The choice of decision_a settles over them."
    jump eve_event_15

label eve_event_14_branch_14b:
    python:
        eve.set_decision("14b", True)
    "The choice of decision_b settles over them."
    jump eve_event_15
