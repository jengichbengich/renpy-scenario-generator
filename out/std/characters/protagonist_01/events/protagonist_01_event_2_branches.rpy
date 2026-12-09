label protagonist_01_event_2_branch_branch_loyal:
    python:
        eve.set_decision("branch_loyal", True)
    "The choice of character remains loyal to the group settles over them."
    jump protagonist_01_event_4

label protagonist_01_event_2_branch_branch_doubt:
    python:
        eve.set_decision("branch_doubt", True)
    "The choice of character begins to doubt the group settles over them."
    jump protagonist_01_event_4
