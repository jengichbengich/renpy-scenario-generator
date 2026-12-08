"""Console phase-state model and audit log.

Per spec §4.1–§4.2:
  - phase_state: status, artifact_path, artifact_hash, produced_by, produced_at,
    validator_result, frozen_at, frozen_by, stale_reason, stale_since.
  - audit_log.jsonl: one JSON line per human action.

The console only READS artifacts and WRITES console_state.json + audit_log.jsonl.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONSOLE_STATE_PATH = ROOT / "out" / "console_state.json"
AUDIT_LOG_PATH = ROOT / "out" / "audit_log.jsonl"

PHASES: dict[int, dict] = {
    0: {"name": "Ontology", "artifact": "out/data/state_schema.json"},
    1: {"name": "Config vector", "artifact": "out/data/config_vector.json"},
    2: {"name": "World", "artifact": "out/data/world.json"},
    3: {"name": "Character cards", "artifact": "out/data/character_card.json"},
    4: {"name": "Arc plan + Validator v1", "artifact": "out/data/arc_plan.json"},
    5: {"name": "Event review", "artifact": "out/std/characters/eve/events/"},
    6: {"name": "Branch review", "artifact": "out/std/characters/eve/events/*_branches.rpy"},
    7: {"name": "Triggers + Saliency", "artifact": "out/std/characters/eve/triggers.rpy"},
    8: {"name": "Audit (Validator v2 + Consistency Auditor)", "artifact": "out/std/"},
    9: {"name": "Translation", "artifact": "out/std_ru/"},
    10: {"name": "Build", "artifact": "out/build/"},
}

VALIDATOR_PHASES = {4, 8}  # phases that have a dedicated validator


def _sha256(path: Path) -> str | None:
    if not path.exists():
        return None
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def load_state() -> dict:
    """Load console_state.json. Returns default structure if missing."""
    if CONSOLE_STATE_PATH.exists():
        try:
            return json.loads(CONSOLE_STATE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return _default_state()


def _default_state() -> dict:
    phases = {}
    for pid in range(11):
        phases[str(pid)] = {
            "phase_id": pid,
            "phase_name": PHASES[pid]["name"],
            "status": "draft",
            "artifact_path": PHASES[pid]["artifact"],
            "artifact_hash": None,
            "produced_by": None,
            "produced_at": None,
            "validator_result": None,
            "frozen_at": None,
            "frozen_by": None,
            "stale_reason": None,
            "stale_since": None,
        }
    return {"phases": phases, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def save_state(state: dict) -> None:
    CONSOLE_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    CONSOLE_STATE_PATH.write_text(
        json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def log_action(action: str, phase_id: int, actor: str = "human",
               reason: str | None = None, artifact_hash: str | None = None,
               stale_marked: list[int] | None = None) -> dict:
    """Append one line to audit_log.jsonl and return the record."""
    rec = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "actor": actor,
        "action": action,
        "phase_id": phase_id,
        "artifact_hash": artifact_hash,
        "reason": reason,
    }
    if stale_marked is not None:
        rec["stale_marked"] = stale_marked
    with open(AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_audit_log(limit: int | None = None) -> list[dict]:
    """Read audit_log.jsonl. Returns last `limit` records (or all)."""
    if not AUDIT_LOG_PATH.exists():
        return []
    lines = AUDIT_LOG_PATH.read_text(encoding="utf-8").strip().splitlines()
    records = []
    for ln in lines:
        try:
            records.append(json.loads(ln))
        except json.JSONDecodeError:
            pass
    if limit:
        return records[-limit:]
    return records


def refresh_phase_hashes(state: dict) -> dict:
    """Recompute artifact hashes for all phases whose file exists."""
    for pid, info in PHASES.items():
        ps = state["phases"][str(pid)]
        art_path = Path(ROOT) / info["artifact"]
        if art_path.is_file():
            ps["artifact_hash"] = _sha256(art_path)
        elif art_path.is_dir():
            # For directory artifacts, hash the concatenation of all files.
            files = sorted(art_path.rglob("*"))
            files = [f for f in files if f.is_file()]
            if files:
                h = hashlib.sha256()
                for f in files:
                    h.update(f.read_bytes())
                ps["artifact_hash"] = "sha256:" + h.hexdigest()
    return state


def set_phase_status(pid: int, status: str, **kwargs) -> dict:
    """Set a phase's status and optional fields. Returns updated phase dict."""
    state = load_state()
    ps = state["phases"][str(pid)]
    ps["status"] = status
    for k, v in kwargs.items():
        if v is not None:
            ps[k] = v
    save_state(state)
    return ps


def freeze_phase(pid: int, by: str = "human", reason: str | None = None,
                 validator_green: bool | None = None) -> dict:
    """Freeze a phase. Returns the phase dict or an error dict.

    `validator_green` is the live validator status for validator phases (4, 8);
    when provided, freeze is blocked if it is False. This enforces the spec rule
    that freeze is only possible with a green validator — computed at request
    time, not from stale stored state.
    """
    state = load_state()
    ps = state["phases"][str(pid)]

    # Server-side blocking: only freeze if the phase's validator/checks are green.
    # `validator_green` is the live status computed by the API for every phase.
    if validator_green is not None and not validator_green:
        return {"error": f"Phase {pid} checks are not all green — cannot freeze"}

    # Stale phases can't be frozen.
    if ps["status"] == "stale":
        return {"error": f"Phase {pid} is stale; regenerate first (stale → draft)"}

    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    ps["status"] = "frozen"
    ps["frozen_at"] = ts
    ps["frozen_by"] = by
    ps["stale_reason"] = None
    ps["stale_since"] = None
    save_state(state)

    log_action(
        "freeze", phase_id=pid, actor=by, reason=reason, artifact_hash=ps.get("artifact_hash")
    )
    return ps


def unfreeze_phase(pid: int, by: str = "human", reason: str | None = None,
                   action: str = "unfreeze") -> dict:
    """Unfreeze a phase and mark all M > N as stale.

    Returns the phase dict augmented with `stale_marked` (list of phase ids
    newly marked stale) so the API can report the cascade to the caller.
    """
    if not reason:
        return {"error": "reason is required for unfreeze"}

    state = load_state()
    ps = state["phases"][str(pid)]
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    # Mark all higher phases as stale.
    stale_marked = []
    for mpid in range(pid + 1, 11):
        mps = state["phases"][str(mpid)]
        if mps["status"] != "stale":
            mps["status"] = "stale"
            mps["stale_reason"] = f"unfrozen phase {pid} at {ts}"
            mps["stale_since"] = ts
            stale_marked.append(mpid)

    ps["status"] = "draft"
    ps["frozen_at"] = None
    ps["frozen_by"] = None
    ps["stale_reason"] = None
    ps["stale_since"] = None
    save_state(state)

    log_action(
        action, phase_id=pid, actor=by, reason=reason, stale_marked=stale_marked
    )
    return {**ps, "stale_marked": stale_marked}


def pipeline_status(state: dict) -> dict:
    """Compute the 'stack valid' indicator and stale cascade info."""
    # Find the first problematic phase (not frozen and not draft).
    first_problem = None
    for pid in range(11):
        ps = state["phases"][str(pid)]
        if ps["status"] not in ("draft", "frozen"):
            first_problem = pid
            break

    stale_phases = [
        int(k) for k, v in state["phases"].items()
        if v["status"] == "stale"
    ]
    stale_info = []
    for sp in stale_phases:
        ps = state["phases"][str(sp)]
        stale_info.append({
            "phase_id": sp,
            "reason": ps.get("stale_reason"),
            "since": ps.get("stale_since"),
        })

    return {
        "stack_valid": first_problem is None,
        "first_problem_phase": first_problem,
        "stale_phases": stale_info,
    }
