#!/usr/bin/env bash
# One-command local run: checks the environment, runs the pipeline, then the tests.
# Usage: ./scripts/run_pipeline.sh [full|sample]
set -euo pipefail

SOURCE="${1:-full}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src"

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found on PATH" >&2
  exit 1
fi

say "Python $(python3 -V 2>&1 | cut -d' ' -f2)"

if ! python3 -c "import pandas, duckdb" >/dev/null 2>&1; then
  say "Installing dependencies"
  python3 -m pip install -q -r requirements.txt
fi

DB="data/retail_dwh.duckdb"
if [ "$SOURCE" = "sample" ]; then
  DB="data/retail_dwh_sample.duckdb"
fi

say "Running pipeline (source=$SOURCE, db=$DB)"
python3 -m retail_dwh.pipeline --source "$SOURCE" --db "$DB"

say "Running tests"
python3 -m pytest

say "Done. Database: $DB   Reports: reports/"
