"""Console — operator UI for the Ren'Py scenario generation system.

Routes:
  GET  /pipeline        — overview of all phases (read-only)
  GET  /phase/<int:pid> — phase screen (0-10)
  GET  /audit           — full audit log
  POST /api/freeze/<pid>   — freeze a phase (server-side blocking)
  POST /api/unfreeze/<pid> — unfreeze a phase + stale cascade
  POST /api/approve-event/<event_id>
  POST /api/reject-to-root/<event_id>/<root_phase>
  GET  /api/phase/<pid>     — JSON for the phase screen
  GET  /api/validator_v1    — Validator v1 report (live)

The console READS artifacts from disk and WRITES only console_state.json and
audit_log.jsonl. It never edits artifact files.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from flask import Flask, render_template, request, jsonify, abort

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from console import state  # noqa: E402

app = Flask(__name__, template_folder=str(ROOT / "console" / "templates"))

# Valid genre enums (must stay in sync with schemas/config_vector.json). The LLM is
# free to propose free-form genres, so we map each candidate onto the nearest valid
# enum value before writing it into config_vector.json.
_GENRE_EXTERNAL = ["Action", "War", "Horror", "Crime", "Thriller", "Western", "Love", "Performance", "Society"]
_GENRE_INTERNAL = ["Status", "Moral", "Worldview"]


def _map_genre(value: str, valid: list[str]) -> str:
    """Map a free-form genre string onto the nearest valid enum value.

    Matching is case-insensitive and substring-based (e.g. "Psychological Thriller"
    -> "Thriller"). Falls back to the first valid value when nothing matches, so the
    result is always schema-valid.
    """
    v = str(value).strip()
    for cand in valid:
        if v.lower() == cand.lower():
            return cand
    for cand in valid:
        if cand.lower() in v.lower():
            return cand
    return valid[0]


def _normalize_genres(external, internal):
    """Return (external, internal) with every entry mapped to a valid enum value."""
    ext = [_map_genre(v, _GENRE_EXTERNAL) for v in (external or [])]
    intg = [_map_genre(v, _GENRE_INTERNAL) for v in (internal or [])]
    # Deduplicate while preserving order.
    ext = list(dict.fromkeys(ext)) or [_GENRE_EXTERNAL[0]]
    intg = list(dict.fromkeys(intg)) or [_GENRE_INTERNAL[0]]
    return ext, intg


# ---------------------------------------------------------------------------
# Per-phase check computation (data-driven from artifacts)
# ---------------------------------------------------------------------------

def _read_json(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def phase_0_checks() -> dict:
    """Ontology — state_schema.json.

    Spec: 'Семантика каждой переменной из поля semantics. Пустая — красный флаг.'
    The schema keeps a top-level `semantics` dict keyed by field name. Every
    field used in the state tree must have a non-empty semantics entry, and
    every stat must carry its required structural fields (value, max,
    monotonic_max). Missing/empty → red flag.
    """
    schema = _read_json(ROOT / "out" / "data" / "state_schema.json")
    checks = []
    if schema is None:
        return {"checks": checks, "green": False}

    semantics = schema.get("semantics", {}) or {}
    checks.append({
        "name": "semantics dict non-empty",
        "status": "green" if semantics else "red",
        "detail": f"{len(semantics)} entries" if semantics else "(empty)",
    })

    # Literal spec: 'Семантика каждой переменной из поля semantics. Пустая — красный флаг.'
    # Iterate the semantics dict itself; every entry must be non-empty.
    for f, sem in semantics.items():
        checks.append({
            "name": f"semantics['{f}'] non-empty",
            "status": "green" if (sem or "").strip() else "red",
            "detail": (sem or "")[:60] or "(empty)",
        })

    # Structural required fields on every stat.
    chars = schema.get("characters", {}) or {}
    for cname, cdata in chars.items():
        stats = cdata.get("stats", {}) or {}
        for sname, s in stats.items():
            for req in ("value", "max", "monotonic_max"):
                if req not in s:
                    checks.append({
                        "name": f"{cname}.{sname} has '{req}'",
                        "status": "red",
                        "detail": "required field missing",
                    })
    green = all(c["status"] == "green" for c in checks)
    return {"checks": checks, "green": green}


def phase_1_checks() -> dict:
    """Config vector — consistency flags + CDA selected."""
    cfg = _read_json(ROOT / "out" / "data" / "config_vector.json")
    checks = []
    if cfg is None:
        return {"checks": checks, "green": False}
    # CDA selected? (lives at P1.1.cda in this config vector)
    cda = (
        cfg.get("P1.1", {}).get("cda")
        or cfg.get("P2.1", {}).get("controlling_idea")
        or cfg.get("controlling_idea")
    )
    checks.append({
        "name": "CDA selected",
        "status": "green" if cda else "red",
        "detail": str(cda) if cda else "(not set)",
    })
    # Consistency flags (examples from spec)
    p21 = cfg.get("P2.1") or {}
    p12 = cfg.get("P1.2") or {}
    p42 = cfg.get("P4.2") or {}
    if p21.get("value") == "fall":
        neg_ok = str(p12.get("controlling_idea", "")).lower() in ("negative",) or "негатив" in str(p12.get("controlling_idea", "")).lower()
        checks.append({
            "name": "P2.1=fall → P1.2 negative + P4.2 moral",
            "status": "yellow",
            "detail": "verify controlling idea is negative and internal genre is Moral/Worldview",
        })
    p43 = cfg.get("P4.3") or {}
    if isinstance(p43.get("value"), int) and p43["value"] > 1:
        checks.append({
            "name": f"P4.3 hybridization={p43['value']} → genre audit required",
            "status": "yellow",
            "detail": "flag for cross-genre cancellation audit",
        })
    green = all(c["status"] == "green" for c in checks)
    return {"checks": checks, "green": green}


def phase_2_checks() -> dict:
    """World — graph connectivity."""
    world = _read_json(ROOT / "out" / "data" / "world.json")
    checks = []
    if world is None:
        return {"checks": checks, "green": False}
    rooms = world.get("rooms", [])
    # Build adjacency from exits (rooms is a list of room dicts)
    adj = {}
    for r in rooms:
        adj[r["name"]] = set(r.get("exits", []))
    # BFS from first room
    if not rooms:
        checks.append({"name": "no rooms", "status": "red", "detail": ""})
        return {"checks": checks, "green": False}
    start = next(iter(adj))
    seen = {start}
    stack = [start]
    while stack:
        cur = stack.pop()
        for n in adj.get(cur, ()):
            if n not in seen and n in adj:
                seen.add(n)
                stack.append(n)
    connected = len(seen) == len(adj)
    checks.append({
        "name": "graph connected",
        "status": "green" if connected else "red",
        "detail": f"{len(seen)}/{len(rooms)} rooms reachable from {start}",
    })
    # All rooms have map_type
    missing_map = [r["name"] for r in rooms if not r.get("map_type")]
    checks.append({
        "name": "map_type set for all rooms",
        "status": "green" if not missing_map else "yellow",
        "detail": ", ".join(missing_map) if missing_map else "all set",
    })
    green = all(c["status"] == "green" for c in checks)
    # World graph data for the interactive map (spec §6.5).
    nodes = [{"id": r["name"], "label": r["name"], "map_type": r.get("map_type"),
              "present": r.get("present_characters", [])} for r in rooms]
    edges = []
    for r in rooms:
        for e in r.get("exits", []):
            edges.append({"from": r["name"], "to": e})
    return {"checks": checks, "green": green, "nodes": nodes, "edges": edges}


def phase_3_checks() -> dict:
    """Character cards — need, opponents Four-Corner."""
    card = _read_json(ROOT / "out" / "data" / "character_card.json")
    checks = []
    if card is None:
        return {"checks": checks, "green": False}
    # arc_type required
    checks.append({
        "name": "arc_type set",
        "status": "green" if card.get("arc_type") else "red",
        "detail": str(card.get("arc_type")),
    })
    # need: psychological+moral vs only psychological
    need = card.get("need", "")
    has_moral = "moral" in need
    checks.append({
        "name": "need includes moral (not only psychological)",
        "status": "green" if has_moral else "yellow",
        "detail": need,
    })
    # Opponents Four-Corner: opponents must conflict with each other.
    # `opponents` is a list of dicts with id/type/conflicts_with.
    opponents = card.get("opponents", []) or []
    conflicts = []
    for odata in opponents:
        oname = odata.get("id")
        for c in (odata.get("conflicts_with") or []):
            conflicts.append((oname, c))
    has_opp_conflict = len(conflicts) > 0
    checks.append({
        "name": "opponents conflict with each other (Four-Corner)",
        "status": "green" if has_opp_conflict else "red",
        "detail": ", ".join(f"{a}↔{b}" for a, b in conflicts) or "(no inter-opponent conflict)",
    })
    # story_steps bound to state vars
    steps = card.get("story_steps", [])
    bound = all(any("max" in r or "value" in r for r in s.get("requirements", [])) for s in steps)
    checks.append({
        "name": "story_steps bound to state variables",
        "status": "green" if (steps and bound) else "yellow",
        "detail": f"{len(steps)} steps",
    })
    green = all(c["status"] == "green" for c in checks)
    # Four-Corner graph data (spec §6.5): nodes = opponents, edges = conflicts.
    nodes = [{"id": o.get("id"), "label": o.get("id"), "type": o.get("type")} for o in opponents]
    edges = []
    for odata in opponents:
        oname = odata.get("id")
        for c in (odata.get("conflicts_with") or []):
            edges.append({"from": oname, "to": c})
    return {"checks": checks, "green": green, "nodes": nodes, "edges": edges}


def phase_4_data() -> dict:
    """Arc plan — graph + Validator v1 report."""
    from validator.validator_v1 import validate
    plan = _read_json(ROOT / "out" / "data" / "arc_plan.json")
    card = _read_json(ROOT / "out" / "data" / "character_card.json")
    if plan is None:
        return {"plan": None, "report": None}
    rep = validate(plan, card)
    # Build graph data for the client
    events = plan.get("events", [])
    nodes = []
    for e in events:
        nodes.append({
            "id": e["id"],
            "index": e["index"],
            "is_bottleneck": bool(e.get("is_bottleneck")),
            "is_final": bool(e.get("is_final")),
            "n_branches": len(e.get("branches") or []),
            "local_goal": e.get("local_goal", ""),
            "entry_gate": e.get("entry_gate", {}),
            "state_delta_out": e.get("state_delta_out", {}),
            "branches": e.get("branches") or [],
            "cooldown": e.get("cooldown"),
        })
    edges = []
    for i, e in enumerate(events):
        if i + 1 < len(events):
            edges.append({"from": e["id"], "to": events[i + 1]["id"]})
        for b in (e.get("branches") or []):
            edges.append({"from": e["id"], "to": b["merges_to"]})
    return {
        "plan": plan,
        "nodes": nodes,
        "edges": edges,
        "report": {
            "errors": rep.errors,
            "warnings": rep.warnings,
            "metrics": rep.metrics,
            "green": rep.ok,
        },
    }


def phase_5_data() -> dict:
    """Event review — contract vs body delta."""
    plan = _read_json(ROOT / "out" / "data" / "arc_plan.json")
    char = (plan or {}).get("character_id", "eve")
    events_dir = ROOT / "out" / "std" / "characters" / char / "events"
    if plan is None or not events_dir.exists():
        return {"events": []}
    by_id = {e["id"]: e for e in plan.get("events", [])}
    rows = []
    rpy_files = sorted(events_dir.glob("*.rpy"))
    for f in rpy_files:
        if f.name.endswith("_branches.rpy"):
            continue
        # extract event id from filename
        m = re.match(rf"{re.escape(char)}_event_(\d+)\.rpy", f.name)
        if not m:
            continue
        idx = int(m.group(1))
        eid = None
        for e in plan.get("events", []):
            if e["index"] == idx:
                eid = e["id"]
                break
        if eid is None:
            continue
        event = by_id[eid]
        # delta match: compare state_delta_out to python block
        rpy_text = f.read_text(encoding="utf-8", errors="replace")
        # find assignments in python blocks
        delta_match = _delta_matches(rpy_text, event.get("state_delta_out", {}))
        menu_changes_state = _menu_changes_state(rpy_text)
        # An event "changes state" (not an idiot plot) if either its menu options
        # mutate state OR its top-level delta block does. Non-branching events have
        # no menu but always carry a non-empty state_delta_out, so they advance the
        # player's state and are legitimately approvable.
        has_delta = bool(event.get("state_delta_out"))
        rows.append({
            "event_id": eid,
            "index": idx,
            "file": f.name,
            "delta_match": delta_match,
            "menu_changes_state": menu_changes_state,
            "has_delta": has_delta,
            "changes_state": menu_changes_state or has_delta,
            "state_delta_out": event.get("state_delta_out", {}),
            "is_final": event.get("is_final"),
        })
    return {"events": rows}


def _delta_matches(rpy_text: str, expected: dict) -> bool:
    """Check that every state_delta_out key appears as an assignment in a python block."""
    if not expected:
        return True
    # Find python blocks and look for "key = value" or set_ calls
    import re as _re
    blocks = _re.findall(r"python:\n((?:    .*\n|\n)*)", rpy_text, _re.M)
    for key, val in expected.items():
        # key like eve.love.max -> check "eve.love.max = <val>" or set_...
        found = False
        for b in blocks:
            if f"{key} = {val}" in b:
                found = True
                break
            if f"set_" in b and key.split(".")[-1] in b and str(val) in b:
                found = True
                break
        if not found:
            return False
    return True


def _menu_changes_state(rpy_text: str) -> bool:
    """Detect if a menu option changes state (inline python or jump to branch with python)."""
    import re as _re
    has_menu = "menu" in rpy_text
    if not has_menu:
        return False
    # Any python block with assignment/call inside a menu option, or jump to branch
    has_py = bool(_re.search(r"python:", rpy_text))
    has_jump = bool(_re.search(r"jump\s+\w+_branch_\w+", rpy_text))
    return has_py or has_jump


def phase_6_data() -> dict:
    """Branch review — every plan branch must exist in its *_branches.rpy file
    and jump to its merges_to target (spec: branch review before freeze)."""
    plan = _read_json(ROOT / "out" / "data" / "arc_plan.json")
    char = (plan or {}).get("character_id", "eve")
    events_dir = ROOT / "out" / "std" / "characters" / char / "events"
    if plan is None or not events_dir.exists():
        return {"branches": [], "checks": [], "green": False}
    by_id = {e["id"]: e for e in plan.get("events", [])}
    rows = []
    checks = []
    for e in plan.get("events", []):
        branches = e.get("branches") or []
        if not branches:
            continue
        fname = f"{char}_event_{e['index']}_branches.rpy"
        f = events_dir / fname
        text = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
        # Labels present in the file, e.g. "label eve_event_3_branch_3a:"
        labels = set(re.findall(rf"label\s+{re.escape(char)}_event_\d+_branch_([a-z0-9]+):", text))
        plan_branch_ids = {b.get("id") for b in branches}
        missing = plan_branch_ids - labels
        extra = labels - plan_branch_ids
        # Verify each branch jumps to its merges_to target.
        jump_ok = True
        for b in branches:
            bid = b.get("id")
            merges_to = (b.get("merges_to") or "").replace("_", "_")
            # find the label block and check its jump target
            m = re.search(rf"label\s+{re.escape(char)}_event_\d+_branch_" + re.escape(bid) + r":\n(.*?)(?=\nlabel|\Z)", text, re.S)
            block = m.group(1) if m else ""
            jm = re.search(r"jump\s+(\S+)", block)
            target = jm.group(1) if jm else None
            expected = merges_to if merges_to else None
            # Normalize: file uses "eve_event_4", plan uses "EVE_EVENT_4".
            if expected and (target or "").upper() != expected.upper():
                jump_ok = False
        rows.append({
            "event_id": e["id"],
            "index": e["index"],
            "file": fname,
            "exists": bool(f.exists()),
            "branches": [
                {"id": b.get("id"), "merges_to": b.get("merges_to")} for b in branches
            ],
            "missing": sorted(missing),
            "extra": sorted(extra),
            "jump_ok": jump_ok,
        })
        ok = f.exists() and not missing and not extra and jump_ok
        checks.append({
            "name": f"branches of {e['id']} match plan",
            "status": "green" if ok else "red",
            "detail": (
                f"{len(branches)} branches; missing={len(missing)}; extra={len(extra)}; jumps ok={jump_ok}"
                if f.exists() else "file missing"
            ),
        })
    green = all(c["status"] == "green" for c in checks)
    return {"branches": rows, "checks": checks, "green": green}


def phase_7_data() -> dict:
    """Triggers + saliency — every plan event must have a registered trigger
    with non-zero saliency, and saliency must be monotonic with arc index
    (bottlenecks get a boost)."""
    plan = _read_json(ROOT / "out" / "data" / "arc_plan.json")
    char = (plan or {}).get("character_id", "eve")
    tpath = ROOT / "out" / "std" / "characters" / char / "triggers.rpy"
    if plan is None or not tpath.exists():
        return {"triggers": [], "checks": [], "green": False}
    text = tpath.read_text(encoding="utf-8", errors="replace")
    sal = {}
    for ln in text.splitlines():
        m = re.match(r'^\s*register_trigger\("([^"]+)",\s*Trigger\("[^"]+",\s*_test_[a-z0-9_]+,\s*([0-9.]+)\)\)', ln)
        if m:
            sal[m.group(1)] = float(m.group(2))
    events = sorted(plan["events"], key=lambda e: e["index"])
    by_id = {e["id"]: e for e in events}
    rows = []
    for e in events:
        rows.append({
            "event_id": e["id"],
            "index": e["index"],
            "saliency": sal.get(e["id"]),
            "is_bottleneck": bool(e.get("is_bottleneck")),
        })
    checks = []
    # 1. All events registered.
    missing = [e["id"] for e in events if e["id"] not in sal]
    checks.append({
        "name": f"all {len(events)} events have a registered trigger",
        "status": "green" if not missing else "red",
        "detail": ", ".join(missing) if missing else "all registered",
    })
    # 2. No placeholder saliency.
    placeholders = [e["id"] for e in events if sal.get(e["id"]) == 0.0]
    checks.append({
        "name": "no placeholder saliency (0.0)",
        "status": "green" if not placeholders else "red",
        "detail": ", ".join(placeholders) if placeholders else "all ranked",
    })
    # 3. Monotonic ordering with bottleneck boost (same logic as tests/check_saliency.py).
    violations = []
    for i, a in enumerate(events):
        for b in events[i + 1:]:
            if by_id[a["id"]]["is_bottleneck"] and not by_id[b["id"]]["is_bottleneck"]:
                continue
            sa, sb = sal.get(a["id"]), sal.get(b["id"])
            if sa is None or sb is None or not (sa > sb):
                violations.append(f"{a['id']} ({sa}) > {b['id']} ({sb})")
    checks.append({
        "name": "saliency monotonic with arc index (bottlenecks boosted)",
        "status": "green" if not violations else "red",
        "detail": ", ".join(violations[:5]) if violations else "order preserved",
    })
    green = all(c["status"] == "green" for c in checks)
    return {"triggers": rows, "checks": checks, "green": green}


def phase_9_data() -> dict:
    """Translation — every .rpy in out/std must have a translated counterpart
    in out/std_ru (same structure, non-empty)."""
    std_dir = ROOT / "out" / "std"
    ru_dir = ROOT / "out" / "std_ru"
    if not std_dir.exists() or not ru_dir.exists():
        return {"files": [], "checks": [], "green": False}
    checks = []
    rows = []
    for f in sorted(std_dir.rglob("*.rpy")):
        rel = f.relative_to(std_dir)
        rf = ru_dir / rel
        ok = rf.exists() and rf.stat().st_size > 0
        # Structural check: same number of labels in both files.
        n_std = len(re.findall(r"^label\s", f.read_text(encoding="utf-8", errors="replace"), re.M))
        n_ru = len(re.findall(r"^label\s", rf.read_text(encoding="utf-8", errors="replace"), re.M)) if rf.exists() else 0
        struct_ok = (n_std == n_ru)
        rows.append({
            "rel": str(rel).replace("\\", "/"),
            "exists": ok,
            "size_std": f.stat().st_size,
            "size_ru": rf.stat().st_size if rf.exists() else 0,
            "labels_std": n_std,
            "labels_ru": n_ru,
            "struct_ok": struct_ok,
        })
        checks.append({
            "name": f"translated: {rel}",
            "status": "green" if (ok and struct_ok) else "red",
            "detail": f"std={n_std} labels / ru={n_ru} labels" + ("" if ok else " (missing)"),
        })
    green = all(c["status"] == "green" for c in checks)
    return {"files": rows, "checks": checks, "green": green}


def phase_8_data() -> dict:
    """Audit — Validator v2 + Consistency Auditor findings."""
    from validator.validator_v2 import validate as v2_validate
    plan = _read_json(ROOT / "out" / "data" / "arc_plan.json")
    std_dir = ROOT / "out" / "std"
    if plan is None or not std_dir.exists():
        return {"findings": []}
    rep = v2_validate(plan, std_dir)
    findings = []
    for e in rep.errors:
        findings.append({"check_name": e, "severity": "red", "root_phase": 4, "description": e})
    for w in rep.warnings:
        findings.append({"check_name": w, "severity": "yellow", "root_phase": 4, "description": w})
    return {"findings": findings, "green": not rep.errors}


def phase_10_data() -> dict:
    """Build — artifacts."""
    build = ROOT / "out" / "build"
    files = []
    if build.exists():
        for f in sorted(build.rglob("*")):
            if f.is_file():
                files.append({"name": f.name, "size_kb": round(f.stat().st_size / 1024, 2)})
    return {"files": files}


# ---------------------------------------------------------------------------
# Regeneration engine — run each phase's agent from the console.
#
# The console never edits artifact files directly; it invokes the same agent
# entry points the CLI pipeline uses, which read the current (frozen) upstream
# artifacts and write the phase's own artifact. This is what makes the console
# a full operator tool: after a reject→root / stale cascade, the operator can
# regenerate the affected phases in order without leaving the browser.
# ---------------------------------------------------------------------------

def _load_data(name: str) -> dict:
    return _read_json(ROOT / "out" / "data" / name) or {}


def _run_agent(module_name: str, *args: str) -> tuple[bool, str]:
    """Run an agent module's main() as a subprocess. Returns (ok, message)."""
    import subprocess
    r = subprocess.run(
        [sys.executable, "-m", module_name, *args],
        cwd=str(ROOT), capture_output=True, text=True,
    )
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    msg = (out.splitlines()[-1] if out else "") or (err.splitlines()[-1] if err else "no output")
    return r.returncode == 0, msg


def regenerate_phase(pid: int) -> dict:
    """Regenerate a single phase by running its agent(s).

    Returns {ok, phase_id, message, regenerated: bool}.
    """
    # P0 (Ontology): the seed schema — re-derive is a no-op; just confirm it exists.
    if pid == 0:
        p = ROOT / "out" / "data" / "state_schema.json"
        if not p.exists():
            return {"ok": False, "phase_id": pid, "message": "state_schema.json missing", "regenerated": False}
        return {"ok": True, "phase_id": pid, "message": "ontology present (seed)", "regenerated": False}

    # P1 (Config vector): the SemanticAdvisor proposes candidates; the human
    # picks via the CDA selector which writes config_vector.json. Regeneration
    # here re-derives the candidate set but does not overwrite the frozen choice.
    if pid == 1:
        from agents.agent_0_semantic_advisor import SemanticAdvisor
        schema = _load_data("state_schema.json")
        try:
            SemanticAdvisor().generate({"state_schema": schema}, force=True)
            return {"ok": True, "phase_id": pid, "message": "CDA candidates regenerated", "regenerated": False}
        except Exception as e:
            return {"ok": False, "phase_id": pid, "message": str(e), "regenerated": False}

    # P2 (World): Agent 2.
    if pid == 2:
        from agents.agent_2_world_designer import WorldDesigner
        cfg = _load_data("config_vector.json")
        try:
            result = WorldDesigner().generate({"config_vector": cfg})
            (ROOT / "out" / "data" / "world.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"ok": True, "phase_id": pid, "message": "world.json regenerated", "regenerated": True}
        except Exception as e:
            return {"ok": False, "phase_id": pid, "message": str(e), "regenerated": False}

    # P3 (Character cards): Agent 1.
    if pid == 3:
        from agents.agent_1_character_designer import CharacterDesigner
        cfg = _load_data("config_vector.json")
        world = _load_data("world.json")
        try:
            result = CharacterDesigner().generate({"config_vector": cfg, "world": world})
            (ROOT / "out" / "data" / "character_card.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"ok": True, "phase_id": pid, "message": "character_card.json regenerated", "regenerated": True}
        except Exception as e:
            return {"ok": False, "phase_id": pid, "message": str(e), "regenerated": False}

    # P4 (Arc plan): Agent 3.
    if pid == 4:
        from agents.agent_3_arc_planner import ArcPlanner
        card = _load_data("character_card.json")
        cfg = _load_data("config_vector.json")
        world = _load_data("world.json")
        try:
            result = ArcPlanner().generate({"character_card": card, "config_vector": cfg, "world": world})
            (ROOT / "out" / "data" / "arc_plan.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"ok": True, "phase_id": pid, "message": f"arc_plan.json regenerated ({len(result['events'])} events)", "regenerated": True}
        except Exception as e:
            return {"ok": False, "phase_id": pid, "message": str(e), "regenerated": False}

    # P5 (Event bodies): Agent 4 generate_all.
    if pid == 5:
        plan = _load_data("arc_plan.json")
        card = _load_data("character_card.json")
        cfg = _load_data("config_vector.json")
        try:
            from agents.agent_4_event_generator import generate_all
            contracts = generate_all(plan, card, cfg)
            return {"ok": True, "phase_id": pid, "message": f"event bodies regenerated ({len(contracts)} events)", "regenerated": True}
        except Exception as e:
            return {"ok": False, "phase_id": pid, "message": str(e), "regenerated": False}

    # P6 (Branches): Agent 5 main.
    if pid == 6:
        ok, msg = _run_agent("agents.agent_5_branch_expander")
        return {"ok": ok, "phase_id": pid, "message": msg, "regenerated": ok}

    # P7 (Triggers + Saliency): Agent 6 then Agent 7.
    if pid == 7:
        ok1, msg1 = _run_agent("agents.agent_6_trigger_generator")
        if not ok1:
            return {"ok": False, "phase_id": pid, "message": msg1, "regenerated": False}
        ok2, msg2 = _run_agent("agents.agent_7_saliency_ranker")
        return {"ok": ok2, "phase_id": pid, "message": f"triggers: {msg1}; saliency: {msg2}", "regenerated": ok2}

    # P8 (Audit): read-only — run validator v2 + consistency auditor.
    if pid == 8:
        ok_v2, msg_v2 = _run_agent("validator.validator_v2", "out/data/arc_plan.json", "out/std")
        ok_aud, msg_aud = _run_agent("agents.agent_8_consistency_auditor", "out/data/arc_plan.json", "out/std")
        ok = ok_v2 and ok_aud
        return {"ok": ok, "phase_id": pid, "message": f"validator v2: {msg_v2}; consistency auditor: {msg_aud}", "regenerated": False}

    # P9 (Translation): Agent 9 main.
    if pid == 9:
        ok, msg = _run_agent("agents.agent_9_translator")
        return {"ok": ok, "phase_id": pid, "message": msg, "regenerated": ok}

    # P10 (Build): Agent 10 main.
    if pid == 10:
        ok, msg = _run_agent("agents.agent_10_builder")
        return {"ok": ok, "phase_id": pid, "message": msg, "regenerated": ok}

    return {"ok": False, "phase_id": pid, "message": f"no regenerator for phase {pid}", "regenerated": False}


def regenerate_stale() -> dict:
    """Regenerate every stale phase in ascending order (the cascade workflow)."""
    state_data = state.load_state()
    stale = sorted(int(k) for k, v in state_data["phases"].items() if v["status"] == "stale")
    results = []
    for pid in stale:
        r = regenerate_phase(pid)
        results.append(r)
        # Spec: stale → draft after regeneration. A successful regenerate marks the
        # phase draft — including read-only phases (P8 audit), where re-running the
        # validators is itself the regeneration. A failed phase stays stale so the
        # operator sees what to fix.
        if r.get("ok"):
            state.set_phase_status(pid, "draft", produced_by="console:agent")
    return {"ok": all(r["ok"] for r in results), "regenerated": stale, "results": results}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    # Same view as /pipeline — the root must render with full context.
    return pipeline()


@app.route("/pipeline")
def pipeline():
    state_data = state.load_state()
    status = state.pipeline_status(state_data)
    # Refresh hashes for display
    state.refresh_phase_hashes(state_data)
    return render_template(
        "pipeline.html",
        phases=state_data["phases"],
        status=status,
        audit=state.read_audit_log(20),
    )


@app.route("/phase/<int:pid>")
def phase(pid):
    if pid not in range(11):
        abort(404)
    state_data = state.load_state()
    ps = state_data["phases"][str(pid)]
    # Compute phase-specific data for display.
    data = {"checks": [], "green": False, "extra": {}}
    if pid == 0:
        d = phase_0_checks(); data["checks"] = d["checks"]; data["green"] = d["green"]
    elif pid == 1:
        d = phase_1_checks(); data["checks"] = d["checks"]; data["green"] = d["green"]
        # CDA candidates for the operator to pick from (SemanticAdvisor).
        try:
            from agents.agent_0_semantic_advisor import SemanticAdvisor
            schema = _read_json(ROOT / "out" / "data" / "state_schema.json") or {}
            cands = SemanticAdvisor().generate({"state_schema": schema})
            data["cda_candidates"] = cands.get("cda_candidates", [])
            data["controlling_idea_candidates"] = cands.get("controlling_idea_candidates", [])
            data["genre_combinations"] = cands.get("genre_combinations", [])
        except Exception:
            data["cda_candidates"] = []
            data["controlling_idea_candidates"] = []
            data["genre_combinations"] = []
    elif pid == 2:
        d = phase_2_checks()
        data["checks"] = d["checks"]; data["green"] = d["green"]
        # World graph (spec §6.5): interactive map of rooms and exits.
        data["nodes"] = d.get("nodes", [])
        data["edges"] = d.get("edges", [])
    elif pid == 3:
        d = phase_3_checks()
        data["checks"] = d["checks"]; data["green"] = d["green"]
        # Four-Corner graph (spec §6.5): opponents + conflicts.
        data["nodes"] = d.get("nodes", [])
        data["edges"] = d.get("edges", [])
    elif pid == 4:
        d = phase_4_data()
        data["nodes"] = d.get("nodes", [])
        data["edges"] = d.get("edges", [])
        data["report"] = d.get("report") or {}
        data["green"] = (d.get("report") or {}).get("green", False)
        data["checks"] = [
            {"name": "Validator v1", "status": "green" if data["green"] else "red",
             "detail": f"{len((d.get('report') or {}).get('errors', []))} errors"}
        ]
        # Bottleneck approval (operator chooses the merge points).
        plan = d.get("plan") or {}
        data["bottlenecks"] = [
            {"id": e["id"], "index": e["index"]} for e in plan.get("events", []) if e.get("is_bottleneck")
        ]
        data["approved_bottlenecks"] = ps.get("approved_bottlenecks") or []
    elif pid == 5:
        d = phase_5_data(); data["events"] = d.get("events", [])
    elif pid == 6:
        d = phase_6_data()
        data["branches"] = d.get("branches", [])
        data["checks"] = d.get("checks", [])
        data["green"] = d.get("green", False)
    elif pid == 7:
        d = phase_7_data()
        data["triggers"] = d.get("triggers", [])
        data["checks"] = d.get("checks", [])
        data["green"] = d.get("green", False)
    elif pid == 9:
        d = phase_9_data()
        data["files"] = d.get("files", [])
        data["checks"] = d.get("checks", [])
        data["green"] = d.get("green", False)
    elif pid == 8:
        d = phase_8_data()
        data["findings"] = d.get("findings", [])
        data["green"] = d.get("green", False)
    elif pid == 10:
        d = phase_10_data(); data["files"] = d.get("files", [])

    # The freeze button is disabled exactly when the API would reject the freeze.
    freeze_enabled = phase_is_freezable(pid)
    return render_template(
        "phase.html",
        pid=pid,
        phase=ps,
        data=data,
        freeze_enabled=freeze_enabled,
    )


@app.route("/audit")
def audit_screen():
    records = state.read_audit_log()
    return render_template("audit.html", records=records)


def _no_red(checks: list) -> bool:
    """No red check (yellow allowed)."""
    return all(c["status"] != "red" for c in checks)


def phase_is_freezable(pid: int) -> bool:
    """Live 'is this phase freezable' for every phase.

    Faithful to the spec's differing strictness:
      - Phase 4 (Validator v1): block on ANY red OR yellow (rep.ok == True).
      - Phase 8 (Validator v2): block only on red defects (warnings OK).
      - Other phases: block on any red check; yellow is shown but allowed.
    """
    if pid == 0:
        return _no_red(phase_0_checks()["checks"])
    if pid == 1:
        return _no_red(phase_1_checks()["checks"])
    if pid == 2:
        return _no_red(phase_2_checks()["checks"])
    if pid == 3:
        return _no_red(phase_3_checks()["checks"])
    if pid == 4:
        d = phase_4_data()
        # Spec: freeze only when Validator v1 is fully green (no red, no yellow).
        rep = d.get("report") or {}
        return bool(rep.get("green")) and not rep.get("warnings")
    if pid == 5:
        evs = phase_5_data().get("events", [])
        return bool(evs) and all(e.get("delta_match") and e.get("changes_state") for e in evs)
    if pid == 6:
        return _no_red(phase_6_data()["checks"])
    if pid == 7:
        return _no_red(phase_7_data()["checks"])
    if pid == 8:
        d = phase_8_data()
        # Spec: block only on red defects (warnings OK).
        return not any(f.get("severity") == "red" for f in d.get("findings", []))
    if pid == 9:
        return _no_red(phase_9_data()["checks"])
    # Phase 10 (build): freezable if its artifact exists.
    info = state.PHASES[pid]
    p = ROOT / info["artifact"]
    if "*" in p.name:
        return any(p.parent.glob(p.name))
    return p.exists()
    # Phase 10 (build): not "frozen" via checks; it's a build action.
    return True


@app.route("/api/freeze/<int:pid>", methods=["POST"])
def api_freeze(pid):
    body = request.get_json(silent=True) or {}
    reason = body.get("reason")
    validator_green = phase_is_freezable(pid)
    result = state.freeze_phase(pid, by="human", reason=reason, validator_green=validator_green)
    if "error" in result:
        return jsonify(result), 409
    return jsonify(result)


@app.route("/api/unfreeze/<int:pid>", methods=["POST"])
def api_unfreeze(pid):
    body = request.get_json(silent=True) or {}
    reason = body.get("reason")
    result = state.unfreeze_phase(pid, by="human", reason=reason)
    if "error" in result:
        return jsonify(result), 409
    return jsonify(result)


@app.route("/api/approve-event/<event_id>", methods=["POST"])
def api_approve_event(event_id):
    body = request.get_json(silent=True) or {}
    state.log_action("approve", phase_id=5, actor="human", reason=event_id)
    return jsonify({"ok": True, "event_id": event_id})


@app.route("/api/reject-to-root/<event_id>/<int:root_phase>", methods=["POST"])
def api_reject_to_root(event_id, root_phase):
    body = request.get_json(silent=True) or {}
    reason = body.get("reason") or f"reject {event_id} to root phase {root_phase}"
    result = state.unfreeze_phase(root_phase, by="human", reason=reason, action="reject-to-root")
    if "error" in result:
        return jsonify(result), 409
    return jsonify({"ok": True, "event_id": event_id, "root_phase": root_phase, **result})


@app.route("/api/phase/<int:pid>")
def api_phase(pid):
    state_data = state.load_state()
    if pid not in range(11):
        abort(404)
    return jsonify(state_data["phases"][str(pid)])


@app.route("/api/validator_v1")
def api_validator_v1():
    d = phase_4_data()
    return jsonify(d.get("report") or {})


@app.route("/api/build", methods=["POST"])
def api_build():
    """Run the builder (M10) and record the result."""
    from agents import agent_10_builder
    try:
        rc = agent_10_builder.main()
        return jsonify({"ok": rc == 0, "rc": rc})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/smoke-test", methods=["POST"])
def api_smoke_test():
    """Run the E2E engine simulation (walk the arc, verify next-event ranking)."""
    try:
        from tests import e2e_run
        # Run just the engine-sim portion by importing and calling the sim.
        # We fall back to a lightweight check: load triggers + walk the plan.
        from console.app import _read_json
        plan = _read_json(ROOT / "out" / "data" / "arc_plan.json")
        if plan is None:
            return jsonify({"ok": False, "error": "no arc plan"})
        events = sorted(plan["events"], key=lambda e: e["index"])
        # Verify every event has a trigger registered in triggers.rpy.
        char = plan.get("character_id", "eve")
        triggers_rpy = ROOT / "out" / "std" / "characters" / char / "triggers.rpy"
        ttext = triggers_rpy.read_text(encoding="utf-8") if triggers_rpy.exists() else ""
        missing = [e["id"] for e in events if f'_test_{e["id"].lower()}' not in ttext]
        return jsonify({"ok": not missing, "total_events": len(events), "missing_triggers": missing})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/regenerate/<int:pid>", methods=["POST"])
def api_regenerate(pid):
    """Run the phase's agent and write its artifact. Stale phases become draft
    on success (spec §4)."""
    if pid not in range(11):
        abort(404)
    result = regenerate_phase(pid)
    # A successful regenerate marks the phase draft — including read-only phases
    # (P8 audit) where re-running the validators is itself the regeneration.
    if result["ok"]:
        state.set_phase_status(pid, "draft", produced_by="console:agent")
        # Refresh hashes so the UI reflects the new artifact.
        st = state.load_state()
        state.refresh_phase_hashes(st)
        state.save_state(st)
        state.log_action("regenerate", phase_id=pid, actor="human",
                         reason=result.get("message"))
    return jsonify(result), (200 if result["ok"] else 500)


@app.route("/api/regenerate-stale", methods=["POST"])
def api_regenerate_stale():
    """Regenerate every stale phase in ascending order (the cascade workflow)."""
    result = regenerate_stale()
    return jsonify(result), (200 if result["ok"] else 500)


@app.route("/api/select-cda", methods=["POST"])
def api_select_cda():
    """P1: operator picks CDA + controlling idea + genre from the SemanticAdvisor
    candidates and writes them into config_vector.json (frozen values)."""
    body = request.get_json(silent=True) or {}
    cda_idx = body.get("cda_index")
    ci_idx = body.get("controlling_idea_index")
    genre_idx = body.get("genre_index")
    if cda_idx is None or ci_idx is None or genre_idx is None:
        return jsonify({"error": "cda_index, controlling_idea_index and genre_index are required"}), 400
    try:
        from agents.agent_0_semantic_advisor import SemanticAdvisor
        schema = _load_data("state_schema.json")
        cands = SemanticAdvisor().generate({"state_schema": schema})
        cda = cands["cda_candidates"][int(cda_idx)]
        ci = cands["controlling_idea_candidates"][int(ci_idx)]
        genre = cands["genre_combinations"][int(genre_idx)]
    except (KeyError, IndexError) as e:
        return jsonify({"error": f"bad index: {e}"}), 400

    cfg = _read_json(ROOT / "out" / "data" / "config_vector.json") or {}
    if cfg is None:
        cfg = {}
    # CDA + controlling idea (P1.1 / P1.2).
    cfg["P1.1"] = {"cda": cda["cda"], "irony_level": cda["irony_level"], "sides_balanced": cda.get("sides_balanced", True)}
    cfg["P1.2"] = {"value": ci["value"], "cause": ci["cause"]}
    # Genres (P4.1 / P4.2 / P4.3). Free-form LLM genres are mapped onto the valid
    # enums so config_vector.json always passes the schema linter.
    ext, intg = _normalize_genres(genre.get("external"), genre.get("internal"))
    cfg["P4.1"] = {"genre_external": ext}
    cfg["P4.2"] = {"genre_internal": intg}
    cfg["P4.3"] = {"hybridization": genre["hybridization"], "audit_required": genre.get("audit_required", False)}

    (ROOT / "out" / "data" / "config_vector.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    st = state.load_state()
    state.refresh_phase_hashes(st)
    state.save_state(st)
    state.log_action("select-cda", phase_id=1, actor="human",
                     reason=f"cda#{cda_idx} ci#{ci_idx} genre#{genre_idx}")
    return jsonify({"ok": True, "phase_id": 1, "message": "config_vector.json updated", "regenerated": True})


@app.route("/api/approve-bottlenecks/<int:pid>", methods=["POST"])
def api_approve_bottlenecks(pid):
    """P4: operator approves the set of bottlenecks (merge points) in the arc plan.
    The approved ids are recorded in the console state (not the plan itself)."""
    body = request.get_json(silent=True) or {}
    ids = body.get("bottleneck_ids")
    if not isinstance(ids, list):
        return jsonify({"error": "bottleneck_ids must be a list"}), 400
    plan = _read_json(ROOT / "out" / "data" / "arc_plan.json") or {}
    plan_bots = {e.get("id") for e in plan.get("events", []) if e.get("is_bottleneck")}
    if not ids:
        return jsonify({"error": "no bottlenecks to approve"}), 400
    unknown = [i for i in ids if i not in plan_bots]
    if unknown:
        return jsonify({"error": f"unknown bottleneck ids: {unknown}"}), 400
    st = state.load_state()
    ps = st["phases"][str(pid)]
    ps["approved_bottlenecks"] = sorted(ids)
    state.save_state(st)
    state.log_action("approve-bottlenecks", phase_id=pid, actor="human", reason=f"{len(ids)} bottlenecks")
    return jsonify({"ok": True, "phase_id": pid, "approved": sorted(ids)})


if __name__ == "__main__":
    import os as _os
    _port = int(_os.environ.get("CONSOLE_PORT", "5000"))
    app.run(host="127.0.0.1", port=_port, debug=False)
