label eve_event_3_branch_3a:
    python:
        eve.set_decision("3a", True)
    "The choice of decision_a settles over them."
    jump eve_event_4

label eve_event_3_branch_3b:
    python:
        eve.set_decision("3b", True)
    "The choice of decision_b settles over them."
    jump eve_event_4
