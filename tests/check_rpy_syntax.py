#!/usr/bin/env python3
"""Sanity-check that every generated .rpy file's python blocks compile,
and that each label has exactly one top-level `return` or final jump structure.

This is a lightweight structural linter (not full Ren'Py parsing). Run:
    python tests/check_rpy_syntax.py <dir>
"""
from __future__ import annotations
import re
import sys
from pathlib import Path


def extract_python_blocks(text: str) -> list[str]:
    """Extract python block bodies (column-0 `init python:` or indented `python:`)."""
    blocks = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^(\s*)(?:init )?python:\s*$", ln)
        if m:
            indent = len(m.group(1))
            body: list[str] = []
            i += 1
            while i < len(lines):
                cur = lines[i]
                if cur.strip() == "":
                    body.append(cur)
                    i += 1
                    continue
                cur_indent = len(cur) - len(cur.lstrip())
                if cur_indent <= indent:
                    break
                body.append(cur)
                i += 1
            # De-indent the body by its minimum leading whitespace so it compiles.
            nonempty = [l for l in body if l.strip() != ""]
            min_indent = min((len(l) - len(l.lstrip()) for l in nonempty), default=0)
            dedented = [l[min_indent:] if l.strip() != "" else l for l in body]
            blocks.append("\n".join(dedented))
        else:
            i += 1
    return blocks


def check_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    problems = []

    has_label = bool(re.search(r"^label\s+\w+:\s*$", text, re.M))
    has_init_python = bool(re.search(r"^init python:\s*$", text, re.M))

    # Two file kinds:
    #   - label files (event / branch): must have a label and terminate with
    #     a top-level return or jump.
    #   - init-python files (triggers.rpy): one init python block; no label,
    #     so skip the label/terminator checks and only verify the block compiles.
    if has_label:
        for i, b in enumerate(extract_python_blocks(text)):
            try:
                compile(b, f"{path.name} block {i}", "exec")
            except SyntaxError as e:
                problems.append(f"python block {i} syntax error: {e}")
        # The label must terminate: either a top-level `return` (back to the
        # game loop) or a top-level `jump <label>` (transfer to the merge
        # target). Check that the LAST non-empty line is one of these two.
        last_nonempty = next(
            (ln for ln in reversed(text.splitlines()) if ln.strip() != ""),
            None,
        )
        if last_nonempty is None:
            problems.append("file is empty")
        elif not (
            re.match(r"^    return\s*$", last_nonempty)
            or re.match(r"^    jump\s+\w+\s*$", last_nonempty)
        ):
            problems.append(f"last statement is not a valid terminator: {last_nonempty.strip()!r}")
    elif has_init_python:
        for i, b in enumerate(extract_python_blocks(text)):
            try:
                compile(b, f"{path.name} block {i}", "exec")
            except SyntaxError as e:
                problems.append(f"python block {i} syntax error: {e}")
    else:
        problems.append("no label found and no init python: block")
    return problems


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("out/std")
    total = 0
    for p in sorted(root.rglob("*.rpy")):
        probs = check_file(p)
        total += 1
        if probs:
            print(f"PROBLEM {p}:")
            for q in probs:
                print(f"   {q}")
        else:
            print(f"OK {p}")
    print(f"\nchecked {total} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
