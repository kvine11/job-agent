#!/usr/bin/env python3
"""Scrape intern-list.com (public Webflow pages, not the Airtable embeds) for postings that match the profile.

Flow: sitemap.xml -> posting pages in the SWE / Data Analysis / Data Science & ML / PM lists ->
fetch only slugs not seen before (cached in data/intern_list_seen.json) -> keep postings that are
open, posted within WINDOW_DAYS, pass find.role_ok(), and aren't grad-degree-only ->
write data/intern_list_jobs.json -> merge with add_manual.py (dedupes against jobs.json and applies
the 3+-years dealbreaker). Also re-checks previously added intern-list jobs and marks closed ones
"Closed?" (never touching Ready to submit / Applied).

The "Apply Now" button on intern-list goes to jobright.ai, so `link` is the intern-list posting page
and `apply_link` keeps the jobright URL.
"""
import datetime as dt
import html
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA_DIR, LOCKED, http_get, load_jobs, log, save_jobs  # noqa: E402
from find import WINDOW_DAYS, find_deadline, role_ok  # noqa: E402

BASE = "https://www.intern-list.com"
SECTIONS = {  # sitemap path -> category label
    "swe-intern-list": "Software Engineering",
    "da-intern-list": "Data Analysis",
    "data-science-internships": "Data Science / ML",
    "pm-intern-list": "Product Management",
}
SEEN_PATH = os.path.join(DATA_DIR, "intern_list_seen.json")
OUT_PATH = os.path.join(DATA_DIR, "intern_list_jobs.json")
DELAY = 0.4  # seconds between requests


def text_of(fragment):
    t = re.sub(r"(?is)<(script|style|svg)[^>]*>.*?</\1>", " ", fragment)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", t)
    t = re.sub(r"(?i)<li[^>]*>", "\n• ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def parse_posting(url, s):
    m = re.search(r"<title>(.*?)</title>", s, re.S)
    head = html.unescape(m.group(1)).strip() if m else ""
    title, company, location = head, "", ""
    hm = re.match(r"^(.*) at (.*?)(?: \| (.*))?$", head)
    if hm:
        title, company, location = hm.group(1).strip(), hm.group(2).strip(), (hm.group(3) or "").strip()
    # closed banner is rendered but hidden (w-condition-invisible) while the job is open
    i = s.find("This job has closed")
    divs = re.findall(r'<div class="([^"]*)"', s[max(0, i - 4000):i]) if i >= 0 else []
    banner = next((c for c in reversed(divs) if "div-block-147" in c), None)
    closed = i >= 0 and (banner is None or "w-condition-invisible" not in banner)
    body = text_of(s)
    dm = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December) "
                   r"\d{1,2}, 20\d\d", body)
    posted = dt.datetime.strptime(dm.group(0), "%B %d, %Y").date().isoformat() if dm else None
    attrs = [html.unescape(a).strip() for a in re.findall(r'class="text-block-47">([^<]+)<', s)]
    am = re.search(r'href="(https://jobright\.ai/jobs/info/[^"?]+)', s)
    start = body.find(" is hiring a")
    start = body.rfind("\n", 0, max(start, 0)) if start > 0 else body.find(title)
    desc = body[max(start, 0):][:6000]
    k = re.search(r"\n\s*(Intern list|intern-list\.com|Explore More)\s*\n", desc, re.I)
    if k:
        desc = desc[:k.start()]
    return dict(company=company, title=title, location=location or "United States", link=url,
                apply_link=am.group(1) if am else None, date_posted=posted, closed=closed,
                attrs=attrs, description=desc)


def main():
    seen = json.load(open(SEEN_PATH)) if os.path.exists(SEEN_PATH) else {}
    sm, _ = http_get(BASE + "/sitemap.xml", timeout=30)
    urls = [u for u in re.findall(r"<loc>([^<]+)</loc>", sm)
            if re.match(r"%s/(%s)/[^/]+$" % (re.escape(BASE), "|".join(SECTIONS)), u)]
    cutoff = (dt.date.today() - dt.timedelta(days=WINDOW_DAYS)).isoformat()
    new = [u for u in urls if u not in seen]
    keep, fetched, errors = [], 0, 0
    for u in new:
        try:
            s, _ = http_get(u, timeout=20)
        except Exception as e:  # noqa: BLE001
            errors += 1
            log("INTERN_LIST fetch failed %s: %s" % (u, e))
            continue
        fetched += 1
        time.sleep(DELAY)
        p = parse_posting(u, s)
        reason = None
        if p["closed"]:
            reason = "closed"
        elif not p["date_posted"] or p["date_posted"] < cutoff:
            reason = "older than %dd" % WINDOW_DAYS
        elif not role_ok(p["title"]):
            reason = "role"
        elif re.search(r"\bph\.?d\b|currently pursuing (?:a )?(?:master|doctor)", p["description"][:800], re.I) and \
                not re.search(r"bachelor|undergrad", p["description"], re.I):
            reason = "grad-only"
        # remember old/closed/off-role pages for good; recent keepers are re-evaluated by add_manual
        seen[u] = reason or "kept"
        if reason:
            continue
        section = u.split("/")[3]
        p["source"] = "intern-list"
        p["category"] = SECTIONS[section]
        p["deadline"] = find_deadline(p["description"]) or "Rolling / not listed"
        p["jd_note"] = "Scraped from intern-list.com (%s)" % ", ".join(p["attrs"])
        keep.append(p)
    with open(OUT_PATH, "w") as f:
        json.dump(keep, f, indent=2, ensure_ascii=False)
    with open(SEEN_PATH, "w") as f:
        json.dump(seen, f, indent=0)
    log("INTERN_LIST: %d posting pages in sitemap, %d new fetched (%d errors), %d kept -> %s"
        % (len(urls), fetched, errors, len(keep), os.path.basename(OUT_PATH)))

    # close previously added intern-list jobs whose page now shows the closed banner
    db = load_jobs()
    closed = 0
    for j in db["jobs"]:
        if (j.get("source") != "intern-list" or j["status"] in LOCKED or j["status"] == "Closed?"
                or j.get("status_manual")):
            continue
        try:
            s, _ = http_get(j["link"], timeout=20)
            time.sleep(DELAY)
        except Exception:  # noqa: BLE001
            continue
        if parse_posting(j["link"], s)["closed"]:
            j["status_before_closed"], j["status"] = j["status"], "Closed?"
            closed += 1
    if closed:
        save_jobs(db)
    log("INTERN_LIST: %d previously added postings now closed" % closed)
    print("intern_list: kept %d new candidates, closed %d" % (len(keep), closed))


if __name__ == "__main__":
    main()
