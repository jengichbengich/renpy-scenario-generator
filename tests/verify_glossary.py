"""Verify every dialogue line in generated .rpy has an exact glossary match."""
import json
import re
from pathlib import Path

d = Path(r"C:\atonar\out/std/characters/eve/events")
glossary = json.loads(Path(r"C:\atonar\out/data/glossary.json").read_text(encoding="utf-8"))
entries = glossary["entries"]

seen: set[str] = set()
for f in d.glob("*.rpy"):
    for ln in f.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        m = re.match(r'^"([^"]+)"$', s)
        if m:
            seen.add(m.group(1))

missing = [s for s in seen if s not in entries]
print("unique dialogue lines:", len(seen))
print("glossary entries:", len(entries))
print("MISSING from glossary:")
for s in sorted(missing):
    print(f"  - {s!r}")
if missing:
    print("RESULT: FAIL")
else:
    print("RESULT: PASS (all lines covered)")
