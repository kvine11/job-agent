#!/usr/bin/env python3
"""DASHBOARD: render dashboard.html from jobs.json (data is embedded so the page
works when opened straight from disk via file://)."""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, load_jobs, log, today

OUT = os.path.join(ROOT, "dashboard.html")


def main():
    db = load_jobs()
    cards = []
    for j in db["jobs"]:
        mat = j.get("materials")
        cards.append(dict(
            id=j["id"], company=j["company"], title=j["title"], location=j.get("location", ""),
            score=j.get("score"), reason=j.get("score_reason") or "", missing=j.get("missing") or [],
            deadline=j.get("deadline") or "Rolling / not listed", deadline_note=j.get("deadline_note"),
            posted=j.get("date_posted"), link=j["link"], source=j.get("source"),
            status=j["status"], new=j.get("first_seen") == today(), manual=j.get("score_source") == "manual",
            cover=(mat + "/cover_letter.md") if mat else None, bullets=(mat + "/resume_bullets.md") if mat else None,
            maybe_closed=j.get("maybe_closed", False),
            moved=bool(j.get("status_manual")), applied_date=j.get("applied_date"),
            yc=j.get("yc_batch"), team=j.get("team_size"), ycfit=j.get("yc_fit"), ycstage=j.get("yc_stage"),
        ))
    updated = db.get("updated_at") or dt.datetime.now().isoformat()
    html = TEMPLATE.replace("__DATA__", json.dumps(cards, ensure_ascii=False).replace("</", "<\\/")) \
                   .replace("__UPDATED__", json.dumps(updated))
    with open(OUT, "w") as f:
        f.write(html)
    log("DASHBOARD: wrote dashboard.html (%d cards)" % len(cards))


TEMPLATE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard_template.html")).read()


if __name__ == "__main__":
    main()
