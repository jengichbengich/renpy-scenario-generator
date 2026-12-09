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
    char = plan.get("character_id", "eve")
    events = plan["events"]
    by_id = {e["id"]: e for e in events}

    # --- Baseline: clean copy must pass ---
    with tempfile.TemporaryDirectory() as td:
        rep = _run(_copy_std(Path(td)))
        if not rep.ok:
            failures.append(f"baseline: expected PASS, got {len(rep.findings)} findings: {rep.findings}")

    # --- Check 3 (merge points): branch jumps to wrong merge target ---
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        # Pick the first event whose branches all merge to a non-final event,
        # so the final event's label is guaranteed to differ from every jump.
        target = None
        for e in events:
            if not e.get("branches"):
                continue
            merges = {b["merges_to"] for b in e["branches"]}
            final_ids = {x["id"] for x in events if x.get("is_final")}
            if merges and not (merges & final_ids):
                target = e
                break
        if target is None:
            failures.append("merge_points: no branching event with non-final merge targets")
        else:
            idx = target["index"]
            p = std / "characters" / char / "events" / f"{char}_event_{idx}_branches.rpy"
            text = p.read_text(encoding="utf-8")
            final_event = next(x for x in events if x.get("is_final"))
            new_label = f"{char}_event_{final_event['index']}"
            old_label = next(
                b["merges_to"] for b in target["branches"]
            )
            old_label = f"{char}_event_{by_id[old_label]['index']}"
            assert old_label != new_label, "corruption target equals original"
            text = text.replace(f"jump {old_label}", f"jump {new_label}")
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
        # Pick any event whose main file contains a top-level delta block.
        p = None
        for e in events:
            idx = e["index"]
            fp = std / "characters" / char / "events" / f"{char}_event_{idx}.rpy"
            if not fp.exists():
                continue
            text = fp.read_text(encoding="utf-8")
            if any(
                ln.strip().startswith(("eve.love.max", "eve.sub.max", "eve.dom.max"))
                for ln in text.splitlines()
            ):
                p = fp
                break
        if p is None:
            failures.append("idiot_plot: no event file with a top-level delta block")
        else:
            text = p.read_text(encoding="utf-8")
            # Remove every statement from the first (top-level delta) python
            # block so the event no longer changes any state variable. The
            # post-menu block (current_step / move_to) is left alone; the
            # auditor's 4a only considers the top-level delta block and menu
            # options, so this makes the event an "idiot plot".
            lines = text.splitlines()
            out_lines: list[str] = []
            i = 0
            first_block_done = False
            while i < len(lines):
                ln = lines[i]
                stripped = ln.strip()
                if not first_block_done and stripped == "python:":
                    block_indent = len(ln) - len(ln.lstrip())
                    out_lines.append(ln)
                    i += 1
                    # Drop all indented lines of this block.
                    while i < len(lines):
                        cur = lines[i]
                        if cur.strip() == "":
                            i += 1
                            continue
                        cur_indent = len(cur) - len(cur.lstrip())
                        if cur_indent <= block_indent:
                            break
                        i += 1
                    first_block_done = True
                    continue
                out_lines.append(ln)
                i += 1
            p.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
            rep = _run(std)
            checks = {f["check"] for f in rep.findings}
            if "idiot_plot" not in checks:
                failures.append(f"idiot_plot corruption not detected: {rep.findings}")
            else:
                phase = next(f["phase"] for f in rep.findings if f["check"] == "idiot_plot")
                if "M5" not in phase:
                    failures.append(f"idiot_plot wrong phase: {phase}")

    # --- Check 5 (no_poetomu): drop the causal link of a later event ---
    # The check is plan-based (escalation_from_prev), so mutate the plan.
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        plan2 = json.loads(json.dumps(plan))
        ordered = sorted(plan2["events"], key=lambda e: e["index"])
        if len(ordered) < 2:
            failures.append("no_poetomu: arc has fewer than 2 events")
        else:
            # Remove escalation_from_prev of the second event.
            ordered[1]["escalation_from_prev"] = None
            rep = audit(plan2, std)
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
        # Pick the first event with exactly two branches.
        target = next((e for e in events if len(e.get("branches") or []) == 2), None)
        if target is None:
            failures.append("false_dilemma: no event with exactly two branches")
        else:
            idx = target["index"]
            p = std / "characters" / char / "events" / f"{char}_event_{idx}_branches.rpy"
            text = p.read_text(encoding="utf-8")
            b1, b2 = target["branches"][0]["id"], target["branches"][1]["id"]
            # Make branch 2 set the same decision as branch 1 (merge targets
            # already converge in the normalized arc, so signatures become equal).
            text = text.replace(f'eve.set_decision("{b2}", True)', f'eve.set_decision("{b1}", True)')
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
    # last non-final event a self-merging branch, creating a cycle that makes
    # the final event unreachable.
    with tempfile.TemporaryDirectory() as td:
        std = _copy_std(Path(td))
        plan2 = json.loads(json.dumps(plan))
        non_final = [e for e in plan2["events"] if not e.get("is_final")]
        last_non_final = max(non_final, key=lambda e: e["index"])
        last_non_final["branches"] = [{"id": "last_a", "condition": "c", "merges_to": last_non_final["id"]}]
        rep = audit(plan2, std)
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
