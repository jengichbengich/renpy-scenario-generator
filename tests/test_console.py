#!/usr/bin/env python3
"""Console acceptance tests (MC0–MC2 + E2E).

Faithful to the spec E2E:
  phases 0→4, freeze, unfreeze phase 1 -> stale cascade, reject->root from phase 8.

Also verifies routing, audit log, blocking at API level, and that no .rpy
editor appears on any screen.

Run: python tests/test_console.py   (server must be running on 127.0.0.1:5000)
"""
from __future__ import annotations
import json
import sys
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:5000"


def get(path):
    try:
        r = urllib.request.urlopen(BASE + path, timeout=10)
        return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def post(path, payload=None):
    data = json.dumps(payload or {}).encode()
    try:
        r = urllib.request.urlopen(
            urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"}),
            timeout=10,
        )
        return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def reset_state():
    sp = ROOT / "out" / "console_state.json"
    ap = ROOT / "out" / "audit_log.jsonl"
    if sp.exists():
        sp.unlink()
    if ap.exists():
        ap.unlink()


def main() -> int:
    failures = []

    def check(name, cond, detail=""):
        status = "PASS" if cond else "FAIL"
        print(f"[{status}] {name}")
        if not cond:
            failures.append(name)
            if detail:
                print(f"       {detail}")

    reset_state()

    # --- MC0: routing (all screens render) ---
    s, b = get("/pipeline")
    check("GET /pipeline returns 200", s == 200, f"status={s}")
    for pid in range(11):
        s, b = get(f"/phase/{pid}")
        check(f"GET /phase/{pid} returns 200", s == 200, f"status={s}")
    s, b = get("/audit")
    check("GET /audit returns 200", s == 200, f"status={s}")

    # --- E2E: freeze phases 0-4 (all green) ---
    for pid in range(5):
        s, b = post(f"/api/freeze/{pid}", {})
        d = json.loads(b)
        check(f"freeze phase {pid} succeeds", s == 200 and "error" not in d, f"status={s} body={b[:100]}")

    # --- MC2: unfreeze requires reason (phase 1 is now frozen) ---
    s, b = post("/api/unfreeze/1")
    d = json.loads(b)
    check("unfreeze without reason rejected (409)", s == 409 and "reason" in d.get("error", ""), f"status={s} body={b[:100]}")

    # --- MC2: stale cascade (unfreeze phase 1 -> phases 2-10 stale) ---
    s, b = post("/api/unfreeze/1", {"reason": "CDA слишком плоский"})
    d = json.loads(b)
    check("unfreeze phase 1 succeeds", s == 200 and "error" not in d, f"status={s} body={b[:100]}")
    check("stale cascade marked phases 2-10", d.get("stale_marked") == [2, 3, 4, 5, 6, 7, 8, 9, 10], f"stale_marked={d.get('stale_marked')}")

    sp = ROOT / "out" / "console_state.json"
    state = json.loads(sp.read_text(encoding="utf-8"))
    stale = sorted(int(k) for k, v in state["phases"].items() if v["status"] == "stale")
    check("state file has phases 2-10 stale", stale == [2, 3, 4, 5, 6, 7, 8, 9, 10], f"stale={stale}")
    check("phase 1 is draft after unfreeze", state["phases"]["1"]["status"] == "draft")

    # --- MC2: freeze blocked when stale (phase 2 now stale) ---
    s, b = post("/api/freeze/2")
    d = json.loads(b)
    check("freeze phase 2 (stale) blocked", s == 409 and "stale" in d.get("error", ""), f"status={s} body={b[:100]}")

    # --- MC5: phase 4 graph ---
    s, b = get("/phase/4")
    check("phase 4 page has arc graph", "arcSvg" in b and "NODES" in b)
    check("phase 4 shows validator v1 panel", "Validator v1" in b)
    check("phase 4 has freeze button", "Заморозить" in b)

    # --- G6: no .rpy editor anywhere (no textarea on any screen) ---
    for pid in range(11):
        s, b = get(f"/phase/{pid}")
        check(f"phase {pid} has no textarea (no .rpy editor)", "textarea" not in b, f"found textarea on phase {pid}")

    # --- Phase 5 event review ---
    s, b = get("/phase/5")
    check("phase 5 shows event list", "approve" in b and "reject → P4" in b)

    # --- Phase 8 audit screen ---
    s, b = get("/phase/8")
    check("phase 8 shows audit findings", "Аудит зелёный" in b or "Отчёт аудита" in b)

    # --- MC3: phase 2 world graph (interactive, zoom/pan) ---
    s, b = get("/phase/2")
    check("phase 2 page has world graph", "worldSvg" in b and "WNODES" in b)
    check("phase 2 graph has zoom handler", "wheel" in b and "mousedown" in b)

    # --- MC4: phase 3 four-corner graph (interactive, zoom/pan) ---
    s, b = get("/phase/3")
    check("phase 3 page has four-corner graph", "cornerSvg" in b and "CNODES" in b)
    check("phase 3 graph has zoom handler", "wheel" in b and "mousedown" in b)

    # --- MC6: phase 6 branch review ---
    # Assert that at least one branch-bearing event from the plan is shown on
    # the page (robust to the exact arc shape / which events branch).
    s, b = get("/phase/6")
    plan = json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))
    branch_event_ids = [e["id"] for e in plan.get("events", []) if e.get("branches")]
    check(
        "phase 6 shows branch review",
        "Branch review" in b and any(eid in b for eid in branch_event_ids),
        f"branch_events={branch_event_ids}",
    )

    # --- MC7: phase 7 triggers + saliency ---
    s, b = get("/phase/7")
    check("phase 7 shows triggers + saliency", "Triggers + saliency" in b and "EVE_EVENT_1" in b)

    # --- MC8: phase 9 translation ---
    s, b = get("/phase/9")
    check("phase 9 shows translation diff", "Перевод (std → std_ru)" in b and "eve_event_1.rpy" in b)

    # --- E2E: reject->root from phase 8 ---
    # A phase-8 finding points at a root_phase; the reject-to-root action must
    # unfreeze that root phase (not edit text). Use root_phase=4 (a common audit root).
    s, b = post("/api/reject-to-root/EVE_EVENT_18/4", {"reason": "bad state delta"})
    d = json.loads(b)
    check("reject->root from phase 8 succeeds", s == 200 and "error" not in d, f"status={s} body={b[:100]}")
    # The root phase (4) should now be unfrozen (draft/stale), not text-edited.
    state = json.loads(sp.read_text(encoding="utf-8"))
    check("reject->root unfroze root phase 4", state["phases"]["4"]["status"] in ("draft", "stale"), f"phase4={state['phases']['4']['status']}")

    # --- Audit log records the reject action ---
    ap = ROOT / "out" / "audit_log.jsonl"
    lines = [json.loads(l) for l in ap.read_text(encoding="utf-8").strip().splitlines()]
    check("audit log has reject-to-root entry", any(r.get("action") == "reject-to-root" for r in lines))

    # --- Operator controls: regenerate / CDA select / bottleneck approve / cascade ---
    # Every phase screen must expose a "regenerate" button.
    for pid in range(11):
        s, b = get(f"/phase/{pid}")
        check(f"phase {pid} has regenerate button", "doRegenerate(" in b, f"status={s}")

    # Regenerate a phase via the API (P5 event generator) — must succeed and mark draft.
    s, b = post("/api/regenerate/5", {})
    d = json.loads(b)
    check("regenerate phase 5 succeeds", s == 200 and d.get("ok") is True, f"status={s} body={b[:100]}")
    state = json.loads(sp.read_text(encoding="utf-8"))
    check("regenerated phase 5 is draft", state["phases"]["5"]["status"] == "draft",
          f"phase5={state['phases']['5']['status']}")

    # CDA selection (P1): pick index 0 for all three.
    s, b = post("/api/select-cda", {"cda_index": 0, "controlling_idea_index": 0, "genre_index": 0})
    d = json.loads(b)
    check("select-cda succeeds", s == 200 and d.get("ok") is True, f"status={s} body={b[:100]}")
    cfg = json.loads((ROOT / "out" / "data" / "config_vector.json").read_text(encoding="utf-8"))
    check("select-cda wrote config_vector", cfg.get("P1.1", {}).get("cda") and cfg.get("P4.1", {}).get("genre_external"),
          f"P1.1={cfg.get('P1.1')} P4.1={cfg.get('P4.1')}")

    # Bottleneck approval (P4): approve the plan's bottleneck ids.
    plan = json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))
    bots = [e["id"] for e in plan["events"] if e.get("is_bottleneck")]
    s, b = post("/api/approve-bottlenecks/4", {"bottleneck_ids": bots})
    d = json.loads(b)
    check("approve-bottlenecks succeeds", s == 200 and d.get("ok") is True and len(d.get("approved", [])) == len(bots),
          f"status={s} body={b[:100]}")

    # Cascade: reset, freeze 0-4, then unfreeze P1 (marks 2-10 stale) and regenerate all stale.
    reset_state()
    for pid in range(5):
        post(f"/api/freeze/{pid}", {})
    s, b = post("/api/unfreeze/1", {"reason": "cascade test"})
    d = json.loads(b)
    check("unfreeze phase 1 for cascade", s == 200 and d.get("stale_marked") == [2, 3, 4, 5, 6, 7, 8, 9, 10],
          f"stale_marked={d.get('stale_marked')}")
    s, b = post("/api/regenerate-stale", {})
    d = json.loads(b)
    check("regenerate-stale succeeds for all stale phases", s == 200 and d.get("ok") is True, f"status={s} body={b[:150]}")
    state = json.loads(sp.read_text(encoding="utf-8"))
    # After cascade regeneration, no phase should remain stale.
    remaining_stale = sorted(int(k) for k, v in state["phases"].items() if v["status"] == "stale")
    check("no phases remain stale after cascade regenerate", remaining_stale == [], f"remaining_stale={remaining_stale}")

    print()
    if failures:
        print(f"RESULT: FAIL ({len(failures)} failures)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("RESULT: PASS — all console acceptance tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
