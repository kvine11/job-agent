#!/usr/bin/env python3
"""Append a dated summary entry to progress.md. Usage: progress.py "<label>" "<failed steps>"."""
import datetime as dt, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA_DIR, PROGRESS_PATH, load_jobs, today
label = sys.argv[1] if len(sys.argv) > 1 else "refresh"
failed = sys.argv[2] if len(sys.argv) > 2 else ""
db = load_jobs(); jobs = db["jobs"]
new = [j for j in jobs if j.get("first_seen") == today()]
closed = [j for j in jobs if j["status"] == "Closed?"]
todo = json.load(open(os.path.join(DATA_DIR, "rank_todo.json"))) if os.path.exists(os.path.join(DATA_DIR, "rank_todo.json")) else {}
active = sorted([j for j in jobs if j["status"] != "Closed?" and j.get("score") is not None], key=lambda j: -j["score"])
lines = ["", "## %s — %s (%s)" % (today(), label, dt.datetime.now().strftime("%H:%M")),
         "- %d active postings, %d new today, %d marked Closed?" % (len(jobs) - len(closed), len(new), len(closed)),
         "- Top-20 needing hand score: %d; top-10 needing tailoring: %d" % (len(todo.get("needs_hand_score", [])), len(todo.get("needs_tailoring", []))),
         "- Top 5: " + "; ".join("%s | %s (%s)" % (j["company"], j["title"], j["score"]) for j in active[:5])]
if new:
    lines.append("- New today (best 5): " + "; ".join("%s | %s (%s)" % (j["company"], j["title"], j.get("score")) for j in sorted(new, key=lambda j: -(j.get("score") or 0))[:5]))
lines.append("- Failures: " + (failed if failed.strip() else "none (see logs/refresh.log)"))
with open(PROGRESS_PATH, "a") as f:
    f.write("\n".join(lines) + "\n")
print("\n".join(lines))
