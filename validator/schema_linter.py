#!/usr/bin/env python3
"""Schema linter: validates JSON artifacts against the schemas in ./schemas.

Usage:
    python schema_linter.py [file.json] [file.json ...]
    python schema_linter.py --all        # validate every artifact under out/data

Exit code 0 = all valid, 1 = at least one violation.
"""
import json
import sys
from pathlib import Path

try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover
    print("jsonschema not installed; run: pip install jsonschema")
    sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = ROOT / "schemas"
OUT_DATA = ROOT / "out" / "data"


def load_schema(name: str):
    path = SCHEMAS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"schema not found: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# Map artifact filename -> schema file
ARTIFACTS = {
    "state_schema.json": "state_schema.json",
    "config_vector.json": "config_vector.json",
    "character_card.json": "character_card.json",
    "arc_plan.json": "arc_plan.json",
    "event_body_contract.json": "event_body_contract.json",
    "world.json": "world.json",
}


def validate_file(path: Path, schema_name: str) -> list[str]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    schema = load_schema(schema_name)
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    out = []
    for e in errors:
        loc = ".".join(str(p) for p in e.absolute_path) or "<root>"
        out.append(f"  {loc}: {e.message}")
    return out


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print("usage: schema_linter.py [file.json ...] | --all")
        return 2

    if args[0] == "--all":
        files = sorted(OUT_DATA.rglob("*.json")) if OUT_DATA.exists() else []
        pairs = [(f, ARTIFACTS[f.name]) for f in files if f.name in ARTIFACTS]
        if not pairs:
            print(f"no artifacts found under {OUT_DATA}")
            return 0
    else:
        pairs = []
        for a in args:
            p = Path(a)
            if not p.exists():
                print(f"MISSING: {p}")
                return 1
            schema_name = ARTIFACTS.get(p.name)
            if schema_name is None:
                print(f"unknown artifact name: {p.name} (known: {list(ARTIFACTS)})")
                return 1
            pairs.append((p, schema_name))

    failed = False
    for path, schema_name in pairs:
        errors = validate_file(path, schema_name)
        if errors:
            failed = True
            print(f"INVALID: {path} (schema {schema_name})")
            for line in errors:
                print(line)
        else:
            print(f"OK:     {path} (schema {schema_name})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
