#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/Users/simba/quant"
cd "$PROJECT_DIR"

mkdir -p "$PROJECT_DIR/logs"
exec >> "$PROJECT_DIR/logs/hs300_incremental_sync.log" 2>&1

echo "[$(date '+%Y-%m-%d %H:%M:%S %z')] starting HS300 incremental sync"

if [[ -f "$PROJECT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$PROJECT_DIR/.env"
  set +a
fi

if [[ -z "${TUSHARE_TOKEN:-}" ]] && command -v security >/dev/null 2>&1; then
  KEYCHAIN_TOKEN="$(security find-generic-password -w -s quant_research_tushare_token -a simba 2>/dev/null || true)"
  if [[ -n "$KEYCHAIN_TOKEN" ]]; then
    export TUSHARE_TOKEN="$KEYCHAIN_TOKEN"
  fi
fi

if [[ -z "${TUSHARE_TOKEN:-}" ]]; then
  echo "TUSHARE_TOKEN is required. Set it in the environment, project .env, or macOS Keychain service quant_research_tushare_token."
  exit 2
fi

export QUANT_DATABASE_URL="${QUANT_DATABASE_URL:-postgresql://simba@localhost:5432/quant_research}"
export PYTHONPATH="$PROJECT_DIR/src${PYTHONPATH:+:$PYTHONPATH}"

"$PROJECT_DIR/.venv/bin/python" -m quant_research.ingest_hs300_incremental \
  --sleep-seconds "${HS300_SYNC_SLEEP_SECONDS:-0.2}"

echo "[$(date '+%Y-%m-%d %H:%M:%S %z')] finished HS300 incremental sync"
