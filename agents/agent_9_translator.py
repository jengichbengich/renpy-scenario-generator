"""AGENT 9 — Translator (M9, Phase 9).

Data-driven translation of the generated scenario. Only *pure dialogue* lines
(a whole line that is a single double-quoted string) are replaced, via exact
match against the frozen glossary (out/data/glossary.json). All other lines —
labels, python blocks, menus, jumps, indentation — are preserved byte-for-byte.

The translated tree is written to a parallel location (out/std_ru) so the
original out/std stays intact for the validators, and structure preservation
can be verified by comparing the two trees line-by-line.

Acceptance (M9):
  - every dialogue line that has a glossary entry is translated;
  - every non-dialogue line is byte-identical between src and dst;
  - no dialogue line is left untranslated when a glossary entry exists;
  - the output tree mirrors the input tree exactly (same files, same count).

Run:  python -m agents.agent_9_translator [src_dir] [dst_dir] [glossary.json]
      (defaults: out/std -> out/std_ru, out/data/glossary.json)
Exit 0 = pass, 1 = fail, 2 = usage error.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_DIALOGUE_RE = re.compile(r'^\s*"([^"]+)"\s*$')


def _is_dialogue(line: str) -> bool:
    """True if the line is a pure dialogue line (a single quoted string)."""
    return _DIALOGUE_RE.match(line) is not None


def translate_line(line: str, entries: dict[str, str]) -> tuple[str, bool]:
    """Replace a dialogue line via glossary. Returns (new_line, translated)."""
    m = _DIALOGUE_RE.match(line)
    if not m:
        return line, False
    text = m.group(1)
    if text in entries:
        # Preserve the original leading indentation and trailing whitespace.
        indent = line[: len(line) - len(line.lstrip())]
        return f'{indent}"{entries[text]}"', True
    return line, False


def translate_file(text: str, entries: dict[str, str]) -> tuple[str, int]:
    """Translate all dialogue lines in a file's text. Returns (text, n_replaced)."""
    out_lines: list[str] = []
    replaced = 0
    for ln in text.splitlines():
        new_ln, was = translate_line(ln, entries)
        out_lines.append(new_ln)
        if was:
            replaced += 1
    # Preserve the trailing-newline convention of the source.
    joined = "\n".join(out_lines)
    if text.endswith("\n") and not joined.endswith("\n"):
        joined += "\n"
    return joined, replaced


def translate_tree(src_dir: Path, dst_dir: Path, entries: dict[str, str]) -> dict[str, int]:
    """Walk src_dir, write translated .rpy to dst_dir. Returns {file: n_replaced}."""
    counts: dict[str, int] = {}
    total_replaced = 0
    for f in sorted(src_dir.rglob("*.rpy")):
        rel = f.relative_to(src_dir)
        dst = dst_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        text = f.read_text(encoding="utf-8")
        new_text, n = translate_file(text, entries)
        dst.write_text(new_text, encoding="utf-8")
        counts[str(rel)] = n
        total_replaced += n
    return counts


def _dialogue_lines(text: str) -> list[str]:
    return [
        m.group(1)
        for ln in text.splitlines()
        if (m := _DIALOGUE_RE.match(ln)) is not None
    ]


def verify_structure(src_dir: Path, dst_dir: Path, entries: dict[str, str]) -> list[str]:
    """Compare src and dst trees. Returns a list of error strings (empty = pass).

    Checks:
      1. File sets match exactly (no missing / extra files).
      2. Every non-dialogue line is byte-identical.
      3. Every dialogue line present in the glossary was translated to the
         exact glossary value.
      4. No dialogue line that has a glossary entry remains untranslated.
    """
    errors: list[str] = []

    src_files = {f.relative_to(src_dir) for f in src_dir.rglob("*.rpy")}
    dst_files = {f.relative_to(dst_dir) for f in dst_dir.rglob("*.rpy") if dst_dir.exists()}
    if src_files != dst_files:
        errors.append(f"file set mismatch: only_in_src={sorted(src_files - dst_files)} "
                      f"only_in_dst={sorted(dst_files - src_files)}")

    for rel in sorted(src_files & dst_files):
        src_text = (src_dir / rel).read_text(encoding="utf-8")
        dst_text = (dst_dir / rel).read_text(encoding="utf-8")
        src_lines = src_text.splitlines()
        dst_lines = dst_text.splitlines()
        if len(src_lines) != len(dst_lines):
            errors.append(f"{rel}: line count differs ({len(src_lines)} vs {len(dst_lines)})")
            continue
        for i, (s, d) in enumerate(zip(src_lines, dst_lines)):
            s_diag = _is_dialogue(s)
            d_diag = _is_dialogue(d)
            # Non-dialogue lines must be byte-identical.
            if not s_diag and not d_diag:
                if s != d:
                    errors.append(f"{rel}: line {i + 1} structure changed:\n"
                                  f"  src: {s!r}\n  dst: {d!r}")
                continue
            # If it's a dialogue line in the source, it must be translated to
            # the exact glossary value (or identical if already translated).
            if s_diag:
                text = _DIALOGUE_RE.match(s).group(1)
                if text in entries:
                    # Compare just the quoted content.
                    d_text = _DIALOGUE_RE.match(d)
                    d_val = d_text.group(1) if d_text else None
                    if d_val != entries[text]:
                        errors.append(f"{rel}: line {i + 1} dialogue not translated to glossary: "
                                      f"src={text!r} dst={d_val!r} expected={entries[text]!r}")
                # If not in glossary, it may be left as-is (no entry) — allowed.

    return errors


def main() -> int:
    args = sys.argv[1:]
    src_dir = Path(args[0]) if len(args) >= 1 else ROOT / "out" / "std"
    dst_dir = Path(args[1]) if len(args) >= 2 else ROOT / "out" / "std_ru"
    glossary_path = Path(args[2]) if len(args) >= 3 else ROOT / "out" / "data" / "glossary.json"

    if not src_dir.exists():
        print(f"missing src dir: {src_dir}")
        return 1
    if not glossary_path.exists():
        print(f"missing glossary: {glossary_path}")
        return 1

    glossary = json.loads(glossary_path.read_text(encoding="utf-8"))
    entries = glossary.get("entries", {})
    lang = glossary.get("language", "ru")
    print(f"Translating -> {lang} using glossary with {len(entries)} entries.")

    # Clean dst dir if it exists, to avoid stale files.
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)

    counts = translate_tree(src_dir, dst_dir, entries)
    total = sum(counts.values())
    print(f"Translated {total} dialogue lines across "
          f"{sum(1 for c in counts.values() if c > 0)} files.")

    errors = verify_structure(src_dir, dst_dir, entries)
    if errors:
        print("STRUCTURE-PRESERVATION FAIL:")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("RESULT: PASS — translation preserves structure (non-dialogue lines byte-identical)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
