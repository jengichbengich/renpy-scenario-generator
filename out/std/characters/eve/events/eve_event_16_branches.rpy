label eve_event_16_branch_16a:
    python:
        eve.set_decision("16a", True)
    "The choice of decision_a settles over them."
    jump eve_event_17

label eve_event_16_branch_16b:
    python:
        eve.set_decision("16b", True)
    "The choice of decision_b settles over them."
    jump eve_event_17
