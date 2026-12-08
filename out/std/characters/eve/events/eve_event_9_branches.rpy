label eve_event_9_branch_9a:
    python:
        eve.set_decision("9a", True)
    "The choice of decision_a settles over them."
    jump eve_event_10

label eve_event_9_branch_9b:
    python:
        eve.set_decision("9b", True)
    "The choice of decision_b settles over them."
    jump eve_event_10
