"""AGENT 5 — Branch Expander (M6, Phase 6).

Splits each branch option of a branching event into its own label in a
separate file, so that:
  - the main event file stays short (dialogue + menu);
  - each branch's logic (decision set + merge jump) is isolated;
  - merge points can be validated independently.

For every branching event N with branches [b1, b2, ...], this agent writes:
    out/std/characters/<name>/events/<name>_event_<N>_branches.rpy
containing one label per branch: <name>_event_<N>_branch_<id>
Each branch label sets the decision and jumps to the merge target.

The main event file is rewritten so that each menu option becomes a
`jump` to its branch label instead of inlining the python block.

Acceptance (M6):
  - every branch option is in its own label in a _branches.rpy file;
  - every branch label jumps to an existing merge-target .rpy;
  - merge targets are bottlenecks or final per the arc plan;
  - the main event file's menu options each jump to a real branch label.

Run:  python -m agents.agent_5_branch_expander
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVENTS_DIR = ROOT / "out" / "std" / "characters"


def _branch_label(name: str, idx: int, branch_id: str) -> str:
    return f"{name}_event_{idx}_branch_{branch_id}"


def expand_event(
    event: dict, name: str, rpy_text: str, id_to_label: dict[str, str]
) -> tuple[str, str]:
    """Rewrite rpy_text so each menu option jumps to a branch label.

    Returns (new_main_text, branches_text).
    """
    idx = event["index"]
    branches = event.get("branches") or []
    if not branches:
        return rpy_text, ""

    # Build the branch file content: one label per branch.
    branch_labels: list[str] = []
    for b in branches:
        bid = b["id"]
        cond = b["condition"]
        merge = b["merges_to"]
        merge_label = id_to_label.get(merge, merge)  # event id -> actual label
        label = _branch_label(name, idx, bid)
        branch_labels.append(f"label {label}:")
        branch_labels.append("    python:")
        branch_labels.append(f'        eve.set_decision("{bid}", True)')
        branch_labels.append(f'    "The choice of {cond} settles over them."')
        branch_labels.append(f"    jump {merge_label}")
        branch_labels.append("")

    branches_text = "\n".join(branch_labels).rstrip() + "\n" if branch_labels else ""

    # Rewrite the main file: replace each inline menu option block with a jump.
    lines = rpy_text.splitlines()
    out_lines: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        stripped = ln.strip()
        # Match an option header: `        "condition":`
        m = re.match(r'^(\s*)"([^"]*)"\s*:\s*$', ln)
        if m:
            indent = m.group(1)
            out_lines.append(ln)
            i += 1
            # The next lines are the inline python block + dialogue + jump.
            # We replace them with a jump to the branch label.
            # Determine the branch id from the condition (decision_a/decision_b).
            # Map condition -> branch id via the event's branches.
            cond = m.group(2)
            bid = None
            for b in branches:
                if b["condition"] == cond:
                    bid = b["id"]
                    break
            label = _branch_label(name, idx, bid) if bid else f"{name}_event_{idx}_branch_{cond}"
            out_lines.append(f"{indent}    jump {label}")
            # Skip the inline block lines (python:, set_decision, dialogue, jump).
            # The option header is at `indent`; its contents are indented deeper
            # by 4 (option body) — so we skip every line indented more than the
            # option header itself.
            while i < len(lines):
                cur = lines[i]
                if cur.strip() == "":
                    break
                cur_indent = len(cur) - len(cur.lstrip())
                if cur_indent <= len(indent):
                    break
                i += 1
            continue
        out_lines.append(ln)
        i += 1

    new_main_text = "\n".join(out_lines) + "\n"
    return new_main_text, branches_text


def main() -> int:
    plan = json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))
    card = json.loads((ROOT / "out" / "data" / "character_card.json").read_text(encoding="utf-8"))
    name = card["id"]

    events = plan["events"]
    by_id = {e["id"]: e for e in events}
    # Map event id -> its actual .rpy label (lowercase snake_case).
    id_to_label = {e["id"]: f"{name}_event_{e['index']}" for e in events}
    bottleneck_ids = {e["id"] for e in events if e.get("is_bottleneck")}
    final_ids = {e["id"] for e in events if e.get("is_final")}

    expanded = 0
    errors: list[str] = []

    for e in events:
        idx = e["index"]
        branches = e.get("branches") or []
        label = f"{name}_event_{idx}"
        rpy_path = EVENTS_DIR / name / "events" / f"{label}.rpy"
        if not rpy_path.exists():
            errors.append(f"missing main file: {rpy_path}")
            continue

        rpy_text = rpy_path.read_text(encoding="utf-8")
        new_main, branches_text = expand_event(e, name, rpy_text, id_to_label)

        # Write the branch file only if there are branches.
        if branches:
            branch_file = EVENTS_DIR / name / "events" / f"{name}_event_{idx}_branches.rpy"
            branch_file.write_text(branches_text, encoding="utf-8")
            expanded += 1

        # Rewrite the main file.
        rpy_path.write_text(new_main, encoding="utf-8")

        # Validate merge points: each branch must jump to an existing target.
        for b in branches:
            merge = b["merges_to"]
            if merge not in by_id:
                errors.append(f"branch {b['id']} of {e['id']} merges to unknown {merge}")
            else:
                tgt = by_id[merge]
                # Merge target must be a bottleneck or final.
                if merge not in bottleneck_ids and merge not in final_ids:
                    errors.append(
                        f"branch {b['id']} of {e['id']} merges to {merge}, "
                        f"which is neither a bottleneck nor final"
                    )

    # Validate that every jump target across all event files resolves to a
    # real label in some .rpy file (catches dangling jumps).
    import glob

    events_dir = EVENTS_DIR / name / "events"
    labels: set[str] = set()
    for f in events_dir.glob("*.rpy"):
        for m in re.finditer(r"^label\s+(\w+):", f.read_text(encoding="utf-8"), re.M):
            labels.add(m.group(1))
    for f in events_dir.glob("*.rpy"):
        for m in re.finditer(r"\bjump\s+(\w+)", f.read_text(encoding="utf-8")):
            tgt = m.group(1)
            if tgt not in labels:
                errors.append(f"dangling jump {tgt!r} in {f.name}")

    print(f"Expanded {expanded} branching events into _branches.rpy files.")
    for err in errors:
        print(f"  ERROR: {err}")
    if errors:
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
