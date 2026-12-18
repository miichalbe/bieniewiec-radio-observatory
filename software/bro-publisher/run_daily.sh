#!/bin/bash
# Called by the existing noon timer via the analyzer service.
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 GIT_TERMINAL_PROMPT=0
base="$HOME/BRO"
repo="$base/publication"
events="$base/monitoring/events.csv"
log_event() {
    printf '%s,%s,"%s"\n' "$(date -u +%FT%TZ)" "$1" "$2" >> "$events"
}
phase=analyzer
trap 'rc=$?; log_event "${phase}_end" "Daily job finished (exit $rc)"' EXIT
log_event analyzer_start "Daily analysis started"
result=$("$HOME/.venvs/bro-analyzer/bin/python" \
    "$base/software/bro-analyzer/analyze.py" --date yesterday)
printf '%s\n' "$result"
digest="${result#*: }"
[[ "$digest" = "$base"/analysis/*/*/BRO_*_digest.zip && -f "$digest" ]]
log_event analyzer_end "Daily analysis finished (exit 0)"
phase=publisher
log_event publisher_start "Daily publication started"
cd "$repo"
# Protect any uncommitted edits. A failed push is left for the operator to recover.
[[ "$(git branch --show-current)" = main ]]
[[ -z "$(git status --porcelain)" ]]
git pull --ff-only origin main
"$HOME/.venvs/bro-publisher/bin/python" \
    "$base/software/bro-publisher/publish.py" --digest "$digest" \
    --archive "${digest%/*}/spectrum.parquet" --site "$repo/docs"
git add -- docs/observations docs/index.json
if ! git diff --cached --quiet; then
    git commit -m "Publish BRO daily observations"
fi
git push origin main
