#!/usr/bin/env bash
# CI: schema lint for all artifacts.
set -euo pipefail
cd "$(dirname "$0")/.."
python validator/schema_linter.py --all
