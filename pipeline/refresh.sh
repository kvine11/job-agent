#!/bin/bash
# Daily refresh: PROFILE check -> FIND (GitHub repos + ATS APIs; no Chrome) -> INTERN-LIST.COM -> hand scores -> RANK -> NOTION SYNC -> DASHBOARD -> progress entry.
# Never opens or fills applications. Never deletes tailored materials. Never changes "Ready to submit"/"Applied".
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs data applications
LOG=logs/refresh.log
FAILED=()
run() {
  echo "[$(date '+%Y-%m-%dT%H:%M:%S')] >> $*" >> "$LOG"
  if ! "$@" >> "$LOG" 2>&1; then
    echo "[$(date '+%Y-%m-%dT%H:%M:%S')] FAILED: $*" >> "$LOG"
    FAILED+=("$(basename "${2:-$1}")")
  fi
}
run python3 pipeline/profile.py
run python3 pipeline/find.py
run python3 pipeline/intern_list.py
run python3 pipeline/add_manual.py data/intern_list_jobs.json
run python3 pipeline/apply_scores.py
run python3 pipeline/rank.py
run python3 pipeline/notion_sync.py
run python3 pipeline/dashboard.py
python3 pipeline/progress.py "${REFRESH_LABEL:-refresh.sh}" "${FAILED[*]:-}" >> "$LOG" 2>&1
echo "refresh.sh done; failures: ${FAILED[*]:-none}"
cat data/rank_todo.json
[ ${#FAILED[@]} -eq 0 ]
