label eve_event_4_branch_4a:
    python:
        eve.set_decision("4a", True)
    "The choice of decision_a settles over them."
    jump eve_event_5

label eve_event_4_branch_4b:
    python:
        eve.set_decision("4b", True)
    "The choice of decision_b settles over them."
    jump eve_event_5
