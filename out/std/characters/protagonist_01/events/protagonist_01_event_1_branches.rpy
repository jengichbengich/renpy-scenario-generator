label protagonist_01_event_1_branch_branch_cooperative:
    python:
        eve.set_decision("branch_cooperative", True)
    "The choice of player chooses cooperative dialogue settles over them."
    jump protagonist_01_event_2

label protagonist_01_event_1_branch_branch_confrontational:
    python:
        eve.set_decision("branch_confrontational", True)
    "The choice of player chooses confrontational dialogue settles over them."
    jump protagonist_01_event_3
