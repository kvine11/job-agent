#!/bin/bash
# Invoked by launchd (~/Library/LaunchAgents/com.<you>.jobagent.refresh.plist) every day at 11:00.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs
# Use the claude.ai login, not an API key from the environment.
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
echo "[$(date '+%Y-%m-%dT%H:%M:%S')] ===== daily run start =====" >> logs/refresh.log
export REFRESH_LABEL="daily refresh (launchd)"
claude -p "$(cat pipeline/daily_prompt.md)" \
  --strict-mcp-config --mcp-config '{"mcpServers":{}}' \
  --allowedTools "Bash(./pipeline/refresh.sh)" "Bash(python3 pipeline/*)" "Bash(cat *)" "Bash(date*)" "Read" "Write" "Edit" "Glob" "Grep" \
  --disallowedTools "WebFetch" "WebSearch" \
  >> logs/claude-daily.log 2>&1
rc=$?
if [ $rc -ne 0 ]; then
  echo "[$(date '+%Y-%m-%dT%H:%M:%S')] claude -p exited $rc; running refresh.sh directly as fallback" >> logs/refresh.log
  REFRESH_LABEL="daily refresh (fallback, no hand-scoring/tailoring)" ./pipeline/refresh.sh >> logs/refresh.log 2>&1
fi
echo "[$(date '+%Y-%m-%dT%H:%M:%S')] ===== daily run end (claude rc=$rc) =====" >> logs/refresh.log
