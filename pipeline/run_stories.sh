#!/bin/bash
# Invoked by launchd (~/Library/LaunchAgents/com.<you>.jobagent.stories.plist) every 3 hours (00:00, 03:00, ... 21:00).
# Checks @zero2sudo's Instagram story for internship listings and adds them to jobs.json + dashboard.
# Needs Chrome running with the Claude in Chrome extension and an Instagram login.
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs
unset ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
echo "[$(date '+%Y-%m-%dT%H:%M:%S')] ===== story check start =====" >> logs/refresh.log
claude -p "$(cat pipeline/stories_prompt.md)" --chrome \
  --allowedTools "mcp__claude-in-chrome__*" "Bash(python3 pipeline/*)" "Bash(date*)" "Bash(cat *)" "Read" "Write" "Edit" "WebFetch" "WebSearch" \
  >> logs/claude-stories.log 2>&1
echo "[$(date '+%Y-%m-%dT%H:%M:%S')] ===== story check end (claude rc=$?) =====" >> logs/refresh.log
