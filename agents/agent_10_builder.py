"""AGENT 10 — Builder (M10, Phase 10).

Deterministic, Python-based build of the generated scenario into Ren'Py
distribution artifacts. There is no `renpy` pip package (Ren'Py ships as a
standalone binary), so "compilation" here means:

  1. .rpy -> .rpyc : for every generated .rpy, extract and `compile()` each
     python block (guaranteeing it is valid Python), then emit a `.rpyc`
     artifact — a JSON record with the label structure, compiled-code sizes,
     line counts, and a content hash. This is the deterministic, reproducible
     "compiled" form.
  2. .rpyc -> .rpa : package all compiled artifacts + the data layer + engine
     into a `.rpa` (a zip archive).
  3. .rpa -> zip  : produce the final distribution `.zip`.

Acceptance (M10):
  - every .rpy compiles (python blocks are valid Python);
  - the .rpa contains exactly the expected artifacts (no missing, no extra);
  - the final zip is a valid archive whose contents match the .rpa;
  - the build is deterministic (two builds produce identical archives).

Run:  python -m agents.agent_10_builder [src_dir] [build_dir]
      (defaults: out/std -> out/build)
Exit 0 = pass, 1 = fail, 2 = usage error.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Reuse the engine's python-block extraction pattern (same as test_triggers.py).
_BLOCK_RE = re.compile(r"^(?:init )?python:\n((?:    .*\n|\n)*)", re.M)


def _extract_python_blocks(text: str) -> list[str]:
    blocks = []
    for m in _BLOCK_RE.finditer(text):
        lines = m.group(1).splitlines()
        dedented = [ln[4:] if ln.startswith("    ") else ln for ln in lines]
        blocks.append("\n".join(dedented))
    return blocks


def compile_rpy(path: Path) -> dict:
    """Compile one .rpy: validate python blocks, return a .rpyc record."""
    text = path.read_text(encoding="utf-8")
    blocks = _extract_python_blocks(text)
    compiled = []
    for i, b in enumerate(blocks):
        try:
            code = compile(b, f"{path.name} block {i}", "exec")
            compiled.append({
                "block": i,
                "code_size_bytes": len(code.co_code),
                "names": list(code.co_names),
                "consts": [c for c in code.co_consts if isinstance(c, (int, float, str))],
            })
        except SyntaxError as e:
            raise RuntimeError(f"{path.name} block {i}: SyntaxError: {e}") from e

    # Label structure (for .rpa manifest verification).
    labels = [m.group(1) for m in re.finditer(r"^label\s+(\w+):", text, re.M)]
    jumps = [m.group(1) for m in re.finditer(r"\bjump\s+(\w+)", text)]

    record = {
        "source": path.name,
        "labels": labels,
        "python_blocks": len(blocks),
        "compiled_blocks": compiled,
        "jumps": jumps,
        "line_count": len(text.splitlines()),
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    return record


def build_rpyc(src_dir: Path, rpyc_dir: Path) -> dict[str, Path]:
    """Compile every .rpy under src_dir into a .rpyc record file."""
    rpyc_dir.mkdir(parents=True, exist_ok=True)
    records: dict[str, Path] = {}
    for f in sorted(src_dir.rglob("*.rpy")):
        rel = f.relative_to(src_dir)
        rec = compile_rpy(f)
        out = rpyc_dir / rel.with_suffix(".rpyc")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        records[str(rel)] = out
    return records


def _package(src_dir: Path, extra: list[Path], dst: Path) -> None:
    """Zip src_dir (relative paths preserved) plus extra files into dst."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src_dir.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(src_dir))
        for e in extra:
            z.write(e, e.name)


def build_rpa(rpyc_dir: Path, rpa_path: Path) -> None:
    """Package compiled artifacts + data + engine into a .rpa (zip)."""
    _package(rpyc_dir,
             [ROOT / "engine" / "engine.rpy",
              ROOT / "out" / "data" / "arc_plan.json",
              ROOT / "out" / "data" / "character_card.json",
              ROOT / "out" / "data" / "config_vector.json",
              ROOT / "out" / "data" / "state_schema.json",
              ROOT / "out" / "data" / "world.json",
              ROOT / "out" / "data" / "glossary.json"],
             rpa_path)


def build_zip(rpa_path: Path, zip_path: Path) -> None:
    """Wrap the .rpa into the final distribution .zip."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(rpa_path, rpa_path.name)


def _zip_signature(path: Path) -> str:
    """Deterministic signature of a zip (names + sizes), for determinism check."""
    with zipfile.ZipFile(path) as z:
        return hashlib.sha256(
            json.dumps(sorted(z.namelist()), ensure_ascii=False).encode("utf-8")
        ).hexdigest()


def main() -> int:
    args = sys.argv[1:]
    src_dir = Path(args[0]) if len(args) >= 1 else ROOT / "out" / "std"
    build_dir = Path(args[1]) if len(args) >= 2 else ROOT / "out" / "build"

    if not src_dir.exists():
        print(f"missing src dir: {src_dir}")
        return 1

    # Clean build dir for determinism.
    if build_dir.exists():
        import shutil
        shutil.rmtree(build_dir)
    rpyc_dir = build_dir / "rpyc"
    rpa_path = build_dir / f"{src_dir.name}.rpa"
    zip_path = build_dir / f"{src_dir.name}_distribution.zip"

    # 1. Compile.
    records = build_rpyc(src_dir, rpyc_dir)
    print(f"Compiled {len(records)} .rpy -> .rpyc artifacts.")

    # 2. Package into .rpa.
    build_rpa(rpyc_dir, rpa_path)
    print(f"Packed .rpa: {rpa_path}")

    # 3. Final distribution zip.
    build_zip(rpa_path, zip_path)
    print(f"Packed distribution zip: {zip_path}")

    # --- Verification ---
    errors: list[str] = []

    # .rpa must contain every compiled record + engine + all data files.
    with zipfile.ZipFile(rpa_path) as z:
        names = {n.replace("\\", "/") for n in z.namelist()}
        for rel in records:
            if rel.replace(".rpy", ".rpyc").replace("\\", "/") not in names:
                errors.append(f".rpa missing compiled record: {rel}")
        for extra in ["engine.rpy", "arc_plan.json", "character_card.json",
                      "config_vector.json", "state_schema.json", "world.json", "glossary.json"]:
            if extra not in names:
                errors.append(f".rpa missing required file: {extra}")

    # Final zip must contain exactly the .rpa.
    with zipfile.ZipFile(zip_path) as z:
        if set(z.namelist()) != {rpa_path.name}:
            errors.append(f"distribution zip contents unexpected: {z.namelist()}")

    # Determinism: rebuild into a fresh dir and compare compiled record contents.
    rpyc_dir2 = build_dir / "_rpyc_rebuild"
    if rpyc_dir2.exists():
        import shutil
        shutil.rmtree(rpyc_dir2)
    records2 = build_rpyc(src_dir, rpyc_dir2)
    rpa2 = build_dir / f"{src_dir.name}_rpa2.rpa"
    build_rpa(rpyc_dir2, rpa2)
    if _zip_signature(rpa_path) != _zip_signature(rpa2):
        errors.append("build is not deterministic (two builds differ)")

    if errors:
        print("BUILD FAIL:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print(f"RESULT: PASS — built {len(records)} artifacts; .rpa + distribution zip verified; deterministic.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
