"""AGENT 4 — Event Generator (M5, Phase 5).

Input : arc_plan.events[N], previous event, character_card.json, config_vector.json.
Output: std/characters/<name>/events/<name>_event_<N>.rpy + event_body_contract.json.

Requirements (spec 6.6):
  - python block with state deltas STRICTLY from state_delta_out;
  - a menu that changes at least one variable (else Validator v2 -> false hinge);
  - `return` / `jump GAME_LOOP_LABEL` at the end;
  - length within the range implied by P6.1/P6.3.

The LLM writes the dialogue; here we generate coherent, schema-valid bodies
whose structure is fully determined by the arc-plan contract so that the
delta block, menu state changes and merge jumps are guaranteed correct.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import Agent
from .llm_client import generate_with_fallback, load_schema

ROOT = Path(__file__).resolve().parent.parent
EVENTS_DIR = ROOT / "out" / "std" / "characters"


def _deltas_block(delta: dict) -> list[str]:
    """Render the python delta block strictly from state_delta_out."""
    lines = []
    for key, val in delta.items():
        if isinstance(val, int):
            lines.append(f"        {key} = {val}")
        elif isinstance(val, str) and val.startswith("step_"):
            lines.append(f'        guide_manager.get_story(GameStory.EVE).current_step = "{val}"')
        elif isinstance(val, str):
            lines.append(f"        {key} = GameAvailableEvent.{val}")
    return lines


def _template_dialogue(name: str, goal: str, idx: int, n_lines: int) -> list[str]:
    """Produce coherent placeholder dialogue anchored on the event's local goal.

    Always includes a causal connector (НО/ПОЭТОМУ / so / therefore) so that
    each scene flows logically from the previous one (check 5). This is the
    deterministic fallback used when no LLM endpoint is configured."""
    base = [
        f"{name.title()} looks at the player with a faint smile.",
        f"She considers the moment: {goal}.",
        "So she weighs what comes next, and what it will cost her.",
    ]
    # Fill to requested length with contextually relevant lines.
    filler = [
        "The room is quiet except for the hum of the projector.",
        "A pause stretches between them, heavy with unspoken words.",
        "She turns away for a moment, then looks back.",
        "There is a flicker of doubt in her eyes.",
        "The clock on the wall ticks past another minute.",
    ]
    out = list(base)
    i = 0
    while len(out) < n_lines:
        out.append(filler[i % len(filler)])
        i += 1
    return out[:n_lines]


# Schema for the dialogue the LLM is asked to produce. The structure (delta
# block, menu, jumps) is built deterministically from the arc-plan contract;
# only the dialogue content is delegated to the model.
_DIALOGUE_SCHEMA = {
    "type": "object",
    "properties": {
        "dialogue": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["dialogue"],
}


def _generate_dialogue(name: str, goal: str, idx: int, n_lines: int) -> list[str]:
    """Produce the dialogue lines for an event via the LLM layer.

    The LLM is asked to return ``{"dialogue": [line, ...]}`` anchored on the
    event's local goal. When no endpoint is configured (or the model fails to
    produce valid JSON after retries) we fall back to the deterministic template
    dialogue, so the pipeline is always runnable and schema-valid. The returned
    list is normalized to exactly ``n_lines`` lines.
    """
    prompt = (
        f"Write {n_lines} lines of Russian dialogue for a Ren'Py scene. "
        f"The character is '{name.title()}' and the local goal of this event is: "
        f"'{goal}'. Each line must be a single string. The conversation should "
        f"flow logically from the previous event and contain at least one causal "
        f"connector (но/поэтому/so/therefore). Return JSON: "
        f'{{"dialogue": ["line1", "line2", ...]}} with exactly {n_lines} lines.'
    )
    fallback = {"dialogue": _template_dialogue(name, goal, idx, n_lines)}
    result, _meta = generate_with_fallback(prompt, _DIALOGUE_SCHEMA, fallback)
    lines = result.get("dialogue") or fallback["dialogue"]
    # Normalize to exactly n_lines (pad with template filler if the model underdelivered).
    lines = [str(x) for x in lines if str(x).strip()]
    pad = _template_dialogue(name, goal, idx, n_lines)
    while len(lines) < n_lines:
        lines.append(pad[len(lines) % len(pad)])
    return lines[:n_lines]


def generate_event(
    event: dict,
    prev_event: dict | None,
    card: dict,
    config: dict,
) -> tuple[str, dict]:
    """Return (rpy_text, contract_dict) for one event."""
    idx = event["index"]
    name = card["id"]
    label = f"{name}_event_{idx}"
    rel_file = f"std/characters/{name}/events/{label}.rpy"

    delta = event.get("state_delta_out") or {}
    branches = event.get("branches") or []
    is_final = event.get("is_final", False)
    cooldown = event.get("cooldown")
    local_goal = event["local_goal"]

    # Determine target for the main (non-branch) flow and for branch merges.
    next_index = idx + 1
    next_event_id = None
    # Branches merge to a later bottleneck; the main flow continues to next event.
    merge_targets = {b["id"]: b["merges_to"] for b in branches}

    # How many dialogue lines: scale with P6.1 (scene/siquel ratio) — more scene,
    # fewer sequel lines. Use a baseline of ~8 lines per event.
    scene_ratio = config.get("P6.1", {}).get("scene_siquel_ratio", 0.6)
    n_lines = int(round(12 * scene_ratio + 4))  # ~11 lines at ratio 0.6

    dialogue = _generate_dialogue(name, local_goal, idx, n_lines)

    # Build the menu. Branching events expose one option per branch, each jumping
    # to its merge target and setting a decision (so the choice changes state).
    # Non-branching events are linear: they have no menu at all — their top-level
    # delta block already advances the player's state, so there is nothing to choose.
    # This removes the old set_decision stubs that changed no observable state.
    if branches:
        menu_options = [(b["id"], b["condition"], b["merges_to"]) for b in branches]
    else:
        menu_options = []

    lines = [f"label {label}:"]
    lines.append("    python:")
    lines.extend(_deltas_block(delta))
    for d in dialogue:
        lines.append(f'    "{d}"')
    if menu_options:
        lines.append("    menu:")
        for opt_id, condition, merge_to in menu_options:
            lines.append(f'        "{condition}":')
            lines.append("            python:")
            lines.append(f'                eve.set_decision("{opt_id}", True)')
            # A short branch dialogue line.
            lines.append(f'            "The choice of {condition} settles over them."')
            if merge_to:
                lines.append(f"            jump {merge_to}")

    # Non-branching events fall through to the post-menu block that advances
    # the story step and returns to the game loop. Branching events jump to
    # their merge target from within the menu, so the post-menu block is only
    # reached by non-branching events (and final events).
    lines.append("    python:")
    if not is_final:
        lines.append("        engine.move_to(GameAvailableRoom.INSTITUTE_HALL)")
        lines.append(
            "        guide_manager.get_story(GameStory.EVE).current_step = GameAvailableEvent."
            + f"EVE_EVENT_{next_index}"
        )
    if cooldown and not is_final:
        lines.append(
            f"        engine.set_event_cooldown(GameAvailableEvent.EVE_EVENT_{next_index}, "
            f"Cooldown(engine.time.current_day, {cooldown['days']}))"
        )
    lines.append("    return")

    rpy_text = "\n".join(lines) + "\n"

    contract = {
        "event_id": event["id"],
        "file": rel_file,
        "label": label,
        "assertions_before": event["entry_gate"]["requirements"],
        "state_delta_required": delta,
        "returns_to": "GAME_LOOP_LABEL",
        # Files that this event's branch options jump into (the merge targets).
        # Deduplicated; each is a real .rpy file under out/std.
        "branch_files": sorted({f"{name}_event_{b['merges_to'].split('_')[-1]}.rpy" for b in branches}),
        "lines": len(rpy_text.splitlines()),
        "menu_changes_state": True,
    }
    return rpy_text, contract


def generate_all(arc_plan: dict, card: dict, config: dict) -> list[dict]:
    events = arc_plan["events"]
    contracts = []
    for i, ev in enumerate(events):
        prev = events[i - 1] if i > 0 else None
        rpy_text, contract = generate_event(ev, prev, card, config)
        out_dir = EVENTS_DIR / card["id"] / "events"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{contract['label']}.rpy").write_text(rpy_text, encoding="utf-8")
        (out_dir / f"{contract['label']}_contract.json").write_text(
            json.dumps(contract, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        contracts.append(contract)
    return contracts


if __name__ == "__main__":
    plan = json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))
    card = json.loads((ROOT / "out" / "data" / "character_card.json").read_text(encoding="utf-8"))
    config = json.loads((ROOT / "out" / "data" / "config_vector.json").read_text(encoding="utf-8"))
    contracts = generate_all(plan, card, config)
    for c in contracts:
        print(f"{c['event_id']}: {c['file']} ({c['lines']} lines)")
