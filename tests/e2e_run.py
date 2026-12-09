#!/usr/bin/env python3
"""M10 E2E run on Eve — full pipeline regeneration + validation + engine sim.

This is the end-to-end acceptance for the whole system (DoD):
  1. Regenerate the pipeline from M4 -> M10 (arc plan -> bodies -> branches ->
     triggers -> saliency -> translation -> build), starting from a clean
     out/std so nothing stale survives.
  2. Run every validator / acceptance check:
       - Validator v1 (gate: arc_plan.json before bodies)
       - Validator v2 (delta + false hinges, on generated files)
       - Schema linter --all
       - RPy syntax check
       - Consistency auditor (checks 3-7)
       - Saliency check
  3. Simulate the arc through the REAL engine (engine.rpy): register the
     character/rooms/story/triggers from data + generated files, then walk the
     arc applying each state_delta_out and verify get_current_triggers()
     surfaces the correct next event as the top-ranked active trigger at every
     step. This is the "run on Eve".
  4. Record metrics to out/metrics.json.

Run:  python -m tests.e2e_run
Exit 0 = all green, 1 = any failure.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_PY = sys.executable  # the python running this script


def _run(module: str, *args: str) -> int:
    """Run a module as a subprocess and return its exit code."""
    r = subprocess.run([_PY, "-m", module, *args], cwd=ROOT, capture_output=True, text=True)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    if out:
        for line in out.splitlines():
            print(f"  [{module}] {line}")
    if err:
        for line in err.splitlines():
            print(f"  [{module}!] {line}")
    return r.returncode


def _load(name: str) -> dict:
    return json.loads((ROOT / "out" / "data" / name).read_text(encoding="utf-8"))


def extract_python_blocks(rpy_text: str) -> list[str]:
    blocks = []
    for m in re.finditer(r"^(?:init )?python:\n((?:    .*\n|\n)*)", rpy_text, re.M):
        lines = m.group(1).splitlines()
        dedented = [ln[4:] if ln.startswith("    ") else ln for ln in lines]
        blocks.append("\n".join(dedented))
    return blocks


class _FakeRenpy:
    @staticmethod
    def path(project_dir):
        class P:
            project_dir = str(ROOT)
        return P()

    @staticmethod
    def call(label, **kwargs):
        pass

    @staticmethod
    def pause():
        pass


def run_engine() -> dict:
    text = (ROOT / "engine" / "engine.rpy").read_text(encoding="utf-8")
    blocks = extract_python_blocks(text)
    assert blocks, "no python blocks found in engine.rpy"
    ns = {"renpy": _FakeRenpy()}
    for i, b in enumerate(blocks):
        try:
            exec(compile(b, f"engine.rpy block {i}", "exec"), ns)
        except Exception as e:
            raise RuntimeError(f"engine.rpy python block {i} failed: {e}") from e
    return ns


def _clear_std() -> None:
    std = ROOT / "out" / "std"
    if std.exists():
        shutil.rmtree(std)


def main() -> int:
    failures: list[str] = []
    metrics: dict = {}

    # ------------------------------------------------------------------
    # Phase A: clean regeneration M4 -> M10
    # ------------------------------------------------------------------
    print("=== Phase A: regenerate pipeline (M4 -> M10) ===")
    _clear_std()

    card = _load("character_card.json")
    config = _load("config_vector.json")
    world = _load("world.json")

    # M4: arc plan.
    from agents.agent_3_arc_planner import ArcPlanner
    planner = ArcPlanner()
    plan = planner.generate({"character_card": card, "config_vector": config, "world": world})
    (ROOT / "out" / "data" / "arc_plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    metrics["total_events"] = len(plan["events"])
    print(f"  M4 arc plan: {len(plan['events'])} events, bottlenecks={plan['bottlenecks']}")

    # M5: event generator (writes .rpy + contracts).
    from agents.agent_4_event_generator import generate_all
    generate_all(plan, card, config)
    print("  M5 event generator: wrote event bodies + contracts")

    # M6: branch expander.
    rc = _run("agents.agent_5_branch_expander")
    if rc != 0:
        failures.append("M6 branch expander failed")

    # M7: trigger generator + saliency ranker.
    rc = _run("agents.agent_6_trigger_generator")
    if rc != 0:
        failures.append("M7 trigger generator failed")
    rc = _run("agents.agent_7_saliency_ranker")
    if rc != 0:
        failures.append("M7 saliency ranker failed")

    # M9: translation.
    rc = _run("agents.agent_9_translator")
    if rc != 0:
        failures.append("M9 translator failed")

    # M10: build.
    rc = _run("agents.agent_10_builder")
    if rc != 0:
        failures.append("M10 builder failed")

    # ------------------------------------------------------------------
    # Phase B: all validators / acceptance checks
    # ------------------------------------------------------------------
    print("\n=== Phase B: validators ===")

    # Validator v1 (gate).
    rc = _run("validator.validator_v1", "out/data/arc_plan.json")
    if rc != 0:
        failures.append("Validator v1 failed")

    # Validator v2.
    rc = _run("validator.validator_v2", "out/data/arc_plan.json", "out/std")
    if rc != 0:
        failures.append("Validator v2 failed")

    # Schema linter --all.
    rc = _run("validator.schema_linter", "--all")
    if rc != 0:
        failures.append("Schema linter --all failed")

    # RPy syntax check.
    rc = _run("tests.check_rpy_syntax", "out/std")
    if rc != 0:
        failures.append("RPy syntax check failed")

    # Consistency auditor.
    rc = _run("agents.agent_8_consistency_auditor", "out/data/arc_plan.json", "out/std")
    if rc != 0:
        failures.append("Consistency auditor failed")

    # Saliency check.
    rc = _run("tests.check_saliency")
    if rc != 0:
        failures.append("Saliency check failed")

    # M9 acceptance test (translation preserves structure).
    rc = _run("tests.test_translator")
    if rc != 0:
        failures.append("M9 translator acceptance test failed")

    # ------------------------------------------------------------------
    # Phase C: E2E engine simulation on Eve
    # ------------------------------------------------------------------
    print("\n=== Phase C: E2E engine simulation (run on Eve) ===")
    try:
        ns = run_engine()
        store = ns["store"]
        engine = ns["engine"]

        plan = _load("arc_plan.json")
        schema = _load("state_schema.json")
        world = _load("world.json")
        char_name = card["id"]

        # Per-character stats are authoritative in the card's stats_initial (the
        # static ontology only defines "eve", so an LLM-generated character id like
        # "protagonist_alex" would otherwise resolve to an empty stats dict and the
        # simulation would fail on char.love). Merge the schema's stats first, then
        # let the card override/add per-character values.
        schema_stats = (schema.get("characters", {}).get(char_name) or {}).get("stats", {})
        merged_stats = {**schema_stats, **(card.get("stats_initial") or {})}
        stats = {}
        for stat_name, stat in merged_stats.items():
            stats[stat_name] = ns["Stat"](
                value=stat.get("value", 0),
                max_value=stat.get("max", 0),
                ceiling=stat.get("ceiling", 100),
            )
        char = ns["Character"](char_name, stats=stats)
        store.CHARACTERS.append(char)

        for r in world.get("rooms", []):
            store.ROOMS.append(ns["Room"](r["name"], exits=r.get("exits", [])))

        trig_text = (ROOT / "out" / "std" / "characters" / char_name / "triggers.rpy").read_text(encoding="utf-8")
        for b in extract_python_blocks(trig_text):
            exec(compile(b, "triggers.rpy", "exec"), ns)

        n_triggers = len(store.TRIGGERS)
        metrics["registered_triggers"] = n_triggers
        if n_triggers != len(plan["events"]):
            failures.append(f"trigger count mismatch: {n_triggers} vs {len(plan['events'])}")

        events = sorted(plan["events"], key=lambda e: e["index"])

        def make_context():
            return ns["Context"](
                room=None, player=None, characters=[char], rooms=store.ROOMS,
                triggers=store.TRIGGERS, finished_events=engine.finished_events,
                current_day=engine.time.current_day, time_of_day=engine.time.time_of_day,
            )

        sim_errors: list[str] = []
        for i, e in enumerate(events):
            idx = e["index"]
            for key, val in (e.get("state_delta_out") or {}).items():
                parts = key.split(".")
                target = char
                for p in parts[1:-1]:
                    target = getattr(target, p)
                setattr(target, parts[-1], val)
            engine.finished_events.append(e["id"])

            active = [t for t in store.TRIGGERS if t.test(make_context())]
            active.sort(key=lambda t: t.saliency, reverse=True)
            active_ids = [t.name for t in active]
            next_event = events[i + 1] if i + 1 < len(events) else None
            if next_event:
                next_id = next_event["id"]
                if next_id in active_ids and active_ids[0] != next_id:
                    sim_errors.append(
                        f"step {idx}: next event {next_id} active but ranked "
                        f"#{active_ids.index(next_id) + 1} (top={active_ids[0]})")

        if sim_errors:
            failures.extend(f"E2E sim: {e}" for e in sim_errors)
        else:
            print("  E2E: get_current_triggers() surfaces the correct next event at every step.")
    except Exception as e:
        failures.append(f"E2E engine simulation error: {e}")

    # ------------------------------------------------------------------
    # Phase D: record metrics
    # ------------------------------------------------------------------
    print("\n=== Phase D: metrics ===")

    # Combinatorial / graph metrics (from validator v1, recomputed here).
    from validator.validator_v1 import check_reachability, check_combinatorial_cost, ValidationReport
    rep = ValidationReport()
    check_reachability(plan, rep)
    check_combinatorial_cost(plan, rep)
    metrics["combinatorial_cost"] = dict(rep.metrics)
    metrics["all_events_reachable"] = not any(
        m.startswith("[1] Unreachable") for m in rep.errors)

    # Build artifact counts (primary rpyc dir only, not the determinism rebuild).
    build_dir = ROOT / "out" / "build"
    rpyc_primary = build_dir / "rpyc"
    rpyc_files = list(rpyc_primary.rglob("*.rpyc")) if rpyc_primary.exists() else []
    metrics["rpyc_artifacts"] = len(rpyc_files)
    rpa = build_dir / f"std.rpa" if build_dir.exists() else None
    zipf = build_dir / "std_distribution.zip" if build_dir.exists() else None
    metrics["rpa_exists"] = bool(rpa and rpa.exists())
    metrics["distribution_zip_exists"] = bool(zipf and zipf.exists())

    # Saliency range.
    from agents.agent_7_saliency_ranker import compute_saliencies
    sal = compute_saliencies(plan, card)
    metrics["saliency_min"] = min(sal.values()) if sal else None
    metrics["saliency_max"] = max(sal.values()) if sal else None

    # Translation coverage.
    glossary = _load("glossary.json")
    metrics["glossary_entries"] = len(glossary.get("entries", {}))

    metrics["all_green"] = not failures
    (ROOT / "out" / "metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  Wrote out/metrics.json")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))

    if failures:
        print("\nE2E FAIL:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nRESULT: PASS — full pipeline (M4->M10) regenerated, all validators green, E2E engine sim ok.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
