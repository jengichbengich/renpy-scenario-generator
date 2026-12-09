label protagonist_01_event_4_branch_branch_accept:
    python:
        eve.set_decision("branch_accept", True)
    "The choice of character accepts the new reality settles over them."
    jump protagonist_01_event_5

label protagonist_01_event_4_branch_branch_resist:
    python:
        eve.set_decision("branch_resist", True)
    "The choice of character resists the change settles over them."
    jump protagonist_01_event_6
