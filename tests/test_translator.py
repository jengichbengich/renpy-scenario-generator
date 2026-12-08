"""M9 acceptance test: Translator (AGENT 9) preserves structure.

Acceptance criteria:
  1. Every dialogue line with a glossary entry is translated to the exact
     glossary value in the output tree.
  2. Every non-dialogue line is byte-identical between src and dst.
  3. The file sets of src and dst match exactly.
  4. The translated tree passes the same validators as the original:
     - Validator v2 (delta check + false hinges);
     - Consistency auditor (checks 3–7).

Run:  python -m tests.test_translator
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

from agent_9_translator import translate_tree, verify_structure  # noqa: E402
import validator_v2 as v2  # noqa: E402
from agent_8_consistency_auditor import audit  # noqa: E402


def _load_plan() -> dict:
    return json.loads((ROOT / "out" / "data" / "arc_plan.json").read_text(encoding="utf-8"))


def main() -> int:
    failures: list[str] = []
    plan = _load_plan()
    glossary = json.loads((ROOT / "out" / "data" / "glossary.json").read_text(encoding="utf-8"))
    entries = glossary["entries"]

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        src = tmp / "std"
        dst = tmp / "std_ru"
        shutil.copytree(ROOT / "out" / "std", src, dirs_exist_ok=True)
        dst.mkdir(parents=True, exist_ok=True)

        counts = translate_tree(src, dst, entries)
        total = sum(counts.values())
        print(f"Translated {total} dialogue lines across "
              f"{sum(1 for c in counts.values() if c > 0)} files.")

        # --- Check 1–3: structure preservation (verify_structure) ---
        errors = verify_structure(src, dst, entries)
        if errors:
            failures.append("structure preservation failed:")
            for e in errors:
                failures.append(f"  - {e}")

        # --- Check 4a: translated tree passes Validator v2 (same as original) ---
        rep_v2 = v2.validate(plan, dst)
        if not rep_v2.ok:
            failures.append("translated tree failed Validator v2:")
            for err in rep_v2.errors:
                failures.append(f"  - {err}")

        # --- Check 4b: translated tree passes the consistency auditor ---
        rep = audit(plan, dst)
        if not rep.ok:
            failures.append("translated tree failed consistency auditor:")
            for f in rep.findings:
                failures.append(f"  - [{f['check']}] {f['event']}: {f['message']}")

    if failures:
        print("FAIL:")
        for f in failures:
            print(f"  {f}")
        return 1
    print("ALL TRANSLATOR TESTS PASSED — translation preserves structure "
          "(translated tree passes Validator v2 + auditor)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
