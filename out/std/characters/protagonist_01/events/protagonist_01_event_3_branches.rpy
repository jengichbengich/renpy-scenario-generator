label protagonist_01_event_3_branch_branch_apologize:
    python:
        eve.set_decision("branch_apologize", True)
    "The choice of character offers a sincere apology settles over them."
    jump protagonist_01_event_4

label protagonist_01_event_3_branch_branch_double_down:
    python:
        eve.set_decision("branch_double_down", True)
    "The choice of character doubles down on their stance settles over them."
    jump protagonist_01_event_4
