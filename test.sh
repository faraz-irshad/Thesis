#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ -n "${PYTHON:-}" ]]; then
  PYTHON_BIN="$PYTHON"
elif [[ -x "$ROOT_DIR/.venv-inference/bin/python" ]]; then
  PYTHON_BIN="$ROOT_DIR/.venv-inference/bin/python"
elif [[ -x "$ROOT_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
else
  PYTHON_BIN="$(command -v python3 || true)"
fi

if [[ -z "$PYTHON_BIN" ]]; then
  printf 'ERROR: Python 3 was not found. Set PYTHON to its executable.\n' >&2
  exit 127
fi
if ! command -v npm >/dev/null 2>&1; then
  printf 'ERROR: npm was not found. Install Node.js and npm first.\n' >&2
  exit 127
fi

TMP_COVERAGE="${TMPDIR:-/tmp}/music-style-transformer-coverage.$$"
trap 'rm -f "$TMP_COVERAGE" "$TMP_COVERAGE".*' EXIT

run_step() {
  local label="$1"
  shift
  printf '\n\n============================================================\n'
  printf 'TESTING: %s\n' "$label"
  printf '============================================================\n'
  if "$@"; then
    printf '\nPASS: %s\n' "$label"
  else
    local result=$?
    printf '\nFAIL: %s (exit %s)\n' "$label" "$result" >&2
    exit "$result"
  fi
}

run_python_tests() {
  cd "$ROOT_DIR"
  COVERAGE_FILE="$TMP_COVERAGE" \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
    "$PYTHON_BIN" -m pytest -p pytest_cov.plugin -q \
      --cov=accompaniment --cov-report=term-missing
}

run_step \
  'Python unit, component, integration, and structure tests with coverage' \
  run_python_tests
run_step \
  'Frontend component tests (Vitest)' \
  npm --prefix "$ROOT_DIR/web" test -- --reporter=verbose
run_step \
  'Frontend TypeScript check and production build' \
  npm --prefix "$ROOT_DIR/web" run build
run_step \
  'Browser end-to-end tests against the local demo API (Playwright)' \
  env PYTHON="$PYTHON_BIN" npm --prefix "$ROOT_DIR/web" run test:e2e

printf '\n\nALL TESTS PASSED\n'