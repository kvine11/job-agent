#!/bin/bash
# Invoked by launchd (~/Library/LaunchAgents/com.<you>.jobagent.reuwatch.plist) daily at 9:00.
# Checks the NSF REU sites in jobs.json for Summer 2027 applications and sends a macOS notification when one opens.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$(dirname "$0")/.." || exit 1
mkdir -p logs
/usr/bin/python3 pipeline/reu_watch.py >> logs/reu_watch.log 2>&1
