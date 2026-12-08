"""Collect all unique dialogue strings from generated .rpy files (M9 prep)."""
import re
from pathlib import Path

d = Path(r"C:\atonar\out/std/characters/eve/events")
seen: dict[str, int] = {}
for f in sorted(d.glob("*.rpy")):
    for ln in f.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        m = re.match(r'^"([^"]+)"$', s)
        if m:
            seen.setdefault(m.group(1), 0)
            seen[m.group(1)] += 1
for s, c in sorted(seen.items()):
    print(f"{c:3d}  {s}")
print("TOTAL UNIQUE:", len(seen))
