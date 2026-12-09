label protagonist_01_event_5_branch_branch_sacrifice:
    python:
        eve.set_decision("branch_sacrifice", True)
    "The choice of character makes a personal sacrifice settles over them."
    jump protagonist_01_event_7

label protagonist_01_event_5_branch_branch_compromise:
    python:
        eve.set_decision("branch_compromise", True)
    "The choice of character seeks a compromise settles over them."
    jump protagonist_01_event_7
