#!/usr/bin/env python3
"""Apply hand scores from data/manual_scores.json ({job_id: [score, reason, [missing...]]})
to jobs.json. Never changes a job's status."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA_DIR, load_jobs, log, save_jobs
p = os.path.join(DATA_DIR, "manual_scores.json")
ms = json.load(open(p)) if os.path.exists(p) else {}
db = load_jobs(); n = 0
for j in db["jobs"]:
    if j["id"] in ms:
        s, r, m = ms[j["id"]]
        j.update(score=s, score_reason=r, missing=m, score_source="manual"); n += 1
save_jobs(db)
unknown = set(ms) - {j["id"] for j in db["jobs"]}
log("APPLY_SCORES: %d manual scores applied%s" % (n, ("; unknown ids: %s" % sorted(unknown)) if unknown else ""))
