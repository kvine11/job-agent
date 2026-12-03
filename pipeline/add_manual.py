#!/usr/bin/env python3
"""Merge hand-collected postings (LinkedIn / Handshake, gathered in Chrome by Claude)
from a JSON list file into jobs.json. Usage: python3 pipeline/add_manual.py data/linkedin_jobs.json
Each item: company, title, location, link, date_posted, deadline?, description, source."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_jobs, save_jobs, slug, today, log
from find import norm_key, norm_link, dealbreaker

items = json.load(open(sys.argv[1]))
db = load_jobs()
keys = {j["key"] for j in db["jobs"]}
links = {norm_link(j["link"]) for j in db["jobs"]}
added = 0
for it in items:
    k = norm_key(it["company"], it["title"])
    if k in keys or norm_link(it["link"]) in links:
        continue
    why = dealbreaker(it.get("description", ""))
    if why:
        log("SKIP manual (dealbreaker '%s'): %s | %s" % (why, it["company"], it["title"]))
        continue
    jid = slug(it["company"]) + "-" + slug(it["title"])[:40]
    while any(j["id"] == jid for j in db["jobs"]):
        jid += "-2"
    db["jobs"].append(dict(key=k, id=jid, company=it["company"], title=it["title"], link=it["link"],
        location=it["location"], locations=[it["location"]], source=it.get("source", "LinkedIn"),
        category=None, sponsorship=None, date_posted=it["date_posted"],
        deadline=it.get("deadline") or "Rolling / not listed", expires=None,
        description=it.get("description", ""), jd_error=it.get("jd_note"),
        status="Found", first_seen=today(), last_seen=today(), new_today=True,
        score=None, score_reason=None, missing=[], score_source=None, materials=None,
        **{k: it[k] for k in ("yc_batch", "team_size", "yc_fit", "yc_stage") if k in it}))
    keys.add(k); links.add(norm_link(it["link"])); added += 1
save_jobs(db)
log("ADD_MANUAL: +%d from %s" % (added, sys.argv[1]))
