"""M8 acceptance test: Consistency Auditor (AGENT 8).

Copies the generated out/std tree to a temp dir, introduces one controlled
corruption per check (3–7), and asserts the auditor reports it with the
correct root-cause phase. Also asserts a clean copy passes.

Run:  python -m tests.test_auditor
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
sys.path.insert(0, str(ROOT / "validator"))

from agent_8_consistency_auditor import audit, AuditReport  # noqa: E402


def _load_plan() -> dict:
    return json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))


def _copy_std(tmp: Path) -> Path:
    std = tmp / "std"
    shutil.copytree(ROOT / "out" / "std", std, dirs_exist_ok=True)
    return std


def _run(std_dir: Path) -> AuditReport:
    plan = _load_plan()
    return audit(plan, std_dir)


def main() -> int:
    failures: list[str] = []
    plan = _load_plan()

    # --- Baseline: clean copy must pass ---
    with tempfile.TemporaryDirectory() as td:
        rep = _run(_copy_std(Path(td)))
        if not rep.ok:
            failures.append(f"baseline: expected PASS, got {len(rep.findings)} findings: {rep.findings}")

    # --- Check 3 (merge points): branch jumps to wrong merge target ---
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        p = std / "characters" / "eve" / "events" / "eve_event_3_branches.rpy"
        text = p.read_text(encoding="utf-8")
        # 3a branch should jump to eve_event_4; corrupt to eve_event_5.
        text = text.replace("jump eve_event_4", "jump eve_event_5")
        p.write_text(text, encoding="utf-8")
        rep = _run(std)
        checks = {f["check"] for f in rep.findings}
        if "merge_points" not in checks:
            failures.append(f"merge_points corruption not detected: {rep.findings}")
        else:
            phase = next(f["phase"] for f in rep.findings if f["check"] == "merge_points")
            if "M6" not in phase and "M4" not in phase:
                failures.append(f"merge_points wrong phase: {phase}")

    # --- Check 4 (idiot plot): remove all state changes from an event ---
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        p = std / "characters" / "eve" / "events" / "eve_event_5.rpy"
        text = p.read_text(encoding="utf-8")
        # Strip the top-level delta block lines and menu set_decision calls.
        lines = []
        for ln in text.splitlines():
            if ln.strip().startswith("eve.love.max") or ln.strip().startswith("eve.sub.max") or ln.strip().startswith("eve.dom.max"):
                continue
            if "set_decision" in ln:
                continue
            lines.append(ln)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        rep = _run(std)
        checks = {f["check"] for f in rep.findings}
        if "idiot_plot" not in checks:
            failures.append(f"idiot_plot corruption not detected: {rep.findings}")
        else:
            phase = next(f["phase"] for f in rep.findings if f["check"] == "idiot_plot")
            if "M5" not in phase:
                failures.append(f"idiot_plot wrong phase: {phase}")

    # --- Check 5 (no_poetomu): remove causal connector from dialogue ---
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        p = std / "characters" / "eve" / "events" / "eve_event_2.rpy"
        text = p.read_text(encoding="utf-8")
        text = text.replace('    "So she weighs what comes next, and what it will cost her."', "")
        p.write_text(text, encoding="utf-8")
        rep = _run(std)
        checks = {f["check"] for f in rep.findings}
        if "no_poetomu" not in checks:
            failures.append(f"no_poetomu corruption not detected: {rep.findings}")
        else:
            phase = next(f["phase"] for f in rep.findings if f["check"] == "no_poetomu")
            if "M5" not in phase:
                failures.append(f"no_poetomu wrong phase: {phase}")

    # --- Check 6 (false dilemma): make two branches identical signature ---
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        p = std / "characters" / "eve" / "events" / "eve_event_3_branches.rpy"
        text = p.read_text(encoding="utf-8")
        # Make branch 3b set the same decision as 3a AND jump to same target.
        text = text.replace('eve.set_decision("3b", True)', 'eve.set_decision("3a", True)')
        p.write_text(text, encoding="utf-8")
        rep = _run(std)
        checks = {f["check"] for f in rep.findings}
        if "false_dilemma" not in checks:
            failures.append(f"false_dilemma corruption not detected: {rep.findings}")
        else:
            phase = next(f["phase"] for f in rep.findings if f["check"] == "false_dilemma")
            if "M4" not in phase:
                failures.append(f"false_dilemma wrong phase: {phase}")

    # --- Check 7 (ending reachability): final event unreachable ---
    # The reachability check is plan-based, so we mutate the plan: give the
    # last non-final event (17) a self-merging branch, creating a cycle that
    # makes the final event (18) unreachable.
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        plan2 = json.loads(json.dumps(plan))
        ev17 = next(e for e in plan2["events"] if e["index"] == 17)
        ev17["branches"] = [{"id": "17a", "condition": "c", "merges_to": "EVE_EVENT_17"}]
        plan = plan2
        rep = audit(plan, std)
        checks = {f["check"] for f in rep.findings}
        if "ending_reachability" not in checks:
            failures.append(f"ending_reachability corruption not detected: {rep.findings}")
        else:
            phase = next(f["phase"] for f in rep.findings if f["check"] == "ending_reachability")
            if "M4" not in phase and "M6" not in phase:
                failures.append(f"ending_reachability wrong phase: {phase}")

    if failures:
        print("FAIL:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("ALL AUDITOR TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
