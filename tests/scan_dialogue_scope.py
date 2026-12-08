"""Show which .rpy files contain dialogue lines (M9 scope)."""
import re
from pathlib import Path

root = Path(r"C:\atonar\out/std")
for f in sorted(root.glob("**/*.rpy")):
    n = sum(1 for ln in f.read_text(encoding="utf-8").splitlines()
            if re.match(r'^\s*"[^"]+"$', ln.strip()))
    print(f"{n:3d}  {f.relative_to(root)}")
