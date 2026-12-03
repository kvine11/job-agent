#!/usr/bin/env python3
"""Two-way sync between jobs.json and the Notion "Internship Tracker" database.

Notion schema (existing board): Task name (title), "Link " (text, note trailing space),
Status (Not started / In progress / Done), Application Date (date), People (person).

Rules
- Local -> Notion: every job whose status is Tailored / Ready to submit / Applied gets a row.
  Tailored -> Not started, Ready to submit -> In progress, Applied -> Done.
- Notion -> local: rows are matched to jobs by stored notion_page_id, then by normalized link.
  Status only moves forward (the further-along side wins), so the two never flap,
  except for jobs moved by hand on the dashboard (status_manual): local always wins.
  Done in Notion marks the job Applied locally and copies Application Date.
- Notion rows with no local match are imported as source "Notion" so the dashboard's
  Applied column shows everything you applied to by hand. They're never scored or closed.
- Never deletes or renames anything in Notion.

Modes
  python3 pipeline/notion_sync.py              live sync via the Notion API (needs a token)
  python3 pipeline/notion_sync.py --plan ROWS  offline: read Notion rows from a JSON file,
                                               update jobs.json, print the Notion writes needed
  python3 pipeline/notion_sync.py --record MAP save {job_id: notion_page_id} after offline creates

Token: env NOTION_TOKEN or ~/.config/job-agent/notion_token (a Notion internal-integration
secret with access to the Internship Tracker database). Without one, live mode logs and exits 0.
Database id: env NOTION_DATABASE_ID or ~/.config/job-agent/notion_database_id.
"""
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_jobs, log, save_jobs, slug, today  # noqa: E402
from find import norm_link  # noqa: E402

DB_ID_FILE = os.path.expanduser("~/.config/job-agent/notion_database_id")
DATABASE_ID = os.environ.get("NOTION_DATABASE_ID") or (
    open(DB_ID_FILE).read().strip() if os.path.exists(DB_ID_FILE) else None)
NOTION_VERSION = "2022-06-28"
TOKEN_FILE = os.path.expanduser("~/.config/job-agent/notion_token")

TO_NOTION = {"Tailored": "Not started", "Ready to submit": "In progress", "Applied": "Done"}
FROM_NOTION = {"Not started": "Tailored", "In progress": "Ready to submit", "Done": "Applied"}
RANK = {"Found": 0, "Ranked": 1, "Tailored": 2, "Ready to submit": 3, "Applied": 4}


def task_name(j):
    return "%s — %s" % (j["company"], j["title"])


def clean_link(s):
    """Notion text may come back as markdown '[url](url)' (MCP) or plain text (API)."""
    s = (s or "").strip()
    m = re.match(r"^\[(.*?)\]\((.*?)\)$", s, re.S)
    if m:
        s = m.group(2)
    return s.replace("\\_", "_").replace("\\*", "*").strip()


def link_key(url):
    url = clean_link(url)
    return norm_link(url) if url.startswith("http") else None


# ---------------------------------------------------------------- core merge

def merge(db, rows):
    """rows: [{id, name, link, status, date}]. Mutates db. Returns (creates, updates)."""
    jobs = db["jobs"]
    by_page = {j["notion_page_id"]: j for j in jobs if j.get("notion_page_id")}
    by_link = {}
    for j in jobs:
        k = link_key(j.get("link"))
        if k:
            by_link.setdefault(k, j)

    seen_pages, updates, pulled, imported = set(), [], 0, 0
    for r in rows:
        pid = r["id"].replace("-", "")
        seen_pages.add(pid)
        j = by_page.get(pid) or by_link.get(link_key(r["link"]) or "\0")
        notion_local = FROM_NOTION.get(r["status"] or "Not started", "Tailored")
        if j is None:  # applied by hand outside the pipeline -> import
            jid = "notion-" + slug(r["name"] or pid)[:40]
            while any(x["id"] == jid for x in jobs):
                jid += "-2"
            jobs.append(dict(
                key="notion|" + pid, id=jid, company=r["name"] or "(untitled)", title=r["name"] or "",
                link=clean_link(r["link"]), location="", locations=[], source="Notion",
                category=None, sponsorship=None, date_posted=r["date"], deadline="Rolling / not listed",
                expires=None, description="", status=notion_local, first_seen=today(), last_seen=today(),
                new_today=False, score=None, score_reason="Logged in Notion", missing=[],
                score_source="notion", materials=None, notion_page_id=pid, applied_date=r["date"]))
            imported += 1
            continue
        j["notion_page_id"] = pid
        if j.get("status_manual"):  # moved by hand on the dashboard -> local wins, push it
            want = TO_NOTION.get(j["status"])
            if want and want != (r["status"] or "Not started"):
                u = {"id": pid, "status": want}
                if want == "Done" and not r["date"]:
                    u["date"] = j.get("applied_date") or today()
                updates.append(u)
            continue
        cur = j["status"] if j["status"] in RANK else "Ranked"
        if RANK[notion_local] > RANK[cur]:  # Notion is further along -> pull
            j["status"] = notion_local
            pulled += 1
        if j["status"] == "Applied" and r["date"] and not j.get("applied_date"):
            j["applied_date"] = r["date"]
        want = TO_NOTION.get(j["status"])
        if want and RANK[FROM_NOTION[want]] > RANK[notion_local]:  # local further along -> push
            u = {"id": pid, "status": want}
            if want == "Done" and not r["date"]:
                u["date"] = j.get("applied_date") or today()
            updates.append(u)

    creates = []
    for j in jobs:
        if j["status"] in TO_NOTION and not j.get("notion_page_id") and j.get("source") != "Notion":
            c = {"job_id": j["id"], "name": task_name(j), "link": j["link"], "status": TO_NOTION[j["status"]]}
            if j["status"] == "Applied":
                c["date"] = j.get("applied_date") or today()
            creates.append(c)
    log("NOTION_SYNC: %d rows read, %d pulled, %d imported, %d to create, %d to update"
        % (len(rows), pulled, imported, len(creates), len(updates)))
    return creates, updates


# ---------------------------------------------------------------- Notion API

def token():
    t = os.environ.get("NOTION_TOKEN")
    if not t and os.path.exists(TOKEN_FILE):
        t = open(TOKEN_FILE).read().strip()
    return t


def api(method, path, body=None, tok=None):
    req = urllib.request.Request(
        "https://api.notion.com/v1" + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + tok, "Notion-Version": NOTION_VERSION,
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def plain(prop):
    if not prop:
        return ""
    items = prop.get(prop["type"]) or []
    return "".join(i.get("plain_text", "") for i in items) if isinstance(items, list) else ""


def fetch_rows(tok):
    rows, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        res = api("POST", "/databases/%s/query" % DATABASE_ID, body, tok)
        for p in res["results"]:
            pr = p["properties"]
            st = (pr.get("Status") or {}).get("status") or {}
            dt = (pr.get("Application Date") or {}).get("date") or {}
            rows.append(dict(id=p["id"], name=plain(pr.get("Task name")), link=plain(pr.get("Link ")),
                             status=st.get("name"), date=dt.get("start")))
        if not res.get("has_more"):
            return rows
        cursor = res["next_cursor"]


def props(c):
    p = {"Status": {"status": {"name": c["status"]}}}
    if "name" in c:
        p["Task name"] = {"title": [{"text": {"content": c["name"]}}]}
    if c.get("link"):
        p["Link "] = {"rich_text": [{"text": {"content": c["link"], "link": {"url": c["link"]}}}]}
    if c.get("date"):
        p["Application Date"] = {"date": {"start": c["date"]}}
    return p


def live():
    tok = token()
    if not tok:
        log("NOTION_SYNC: skipped (no NOTION_TOKEN / %s)" % TOKEN_FILE)
        print("notion_sync: no token, skipped")
        return
    if not DATABASE_ID:
        log("NOTION_SYNC: skipped (no NOTION_DATABASE_ID / %s)" % DB_ID_FILE)
        print("notion_sync: no database id, skipped")
        return
    db = load_jobs()
    creates, updates = merge(db, fetch_rows(tok))
    by_id = {j["id"]: j for j in db["jobs"]}
    for c in creates:
        page = api("POST", "/pages", {"parent": {"database_id": DATABASE_ID}, "properties": props(c)}, tok)
        by_id[c["job_id"]]["notion_page_id"] = page["id"].replace("-", "")
    for u in updates:
        api("PATCH", "/pages/%s" % u["id"], {"properties": props(u)}, tok)
    save_jobs(db)
    print("notion_sync: created %d, updated %d" % (len(creates), len(updates)))


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--plan":
        db = load_jobs()
        creates, updates = merge(db, json.load(open(sys.argv[2])))
        save_jobs(db)
        print(json.dumps({"creates": creates, "updates": updates}, indent=2, ensure_ascii=False))
    elif len(sys.argv) >= 3 and sys.argv[1] == "--record":
        db = load_jobs()
        m = json.load(open(sys.argv[2]))
        for j in db["jobs"]:
            if j["id"] in m:
                j["notion_page_id"] = m[j["id"]].replace("-", "")
        save_jobs(db)
        log("NOTION_SYNC: recorded %d page ids" % len(m))
    else:
        live()


if __name__ == "__main__":
    main()
