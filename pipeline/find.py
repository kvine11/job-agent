#!/usr/bin/env python3
"""FIND: pull Summer 2027 internship postings from hourly-updated GitHub repos,
fetch full job descriptions from ATS APIs (Greenhouse, Lever, Ashby, Workday,
SmartRecruiters, generic JSON-LD), drop dealbreakers, merge into jobs.json.

Chrome-only sources (LinkedIn, Handshake) are NOT touched here; jobs added from
them by hand have source "LinkedIn"/"Handshake" and are never marked Closed?.
"""
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (DATA_DIR, LOCKED, http_get, http_json, load_jobs, log,
                    now_iso, save_jobs, slug, strip_html, today)

WINDOW_DAYS = int(os.environ.get("WINDOW_DAYS", "14"))
REPO_SOURCES = {
    "Simplify": "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json",
    "vanshb03": "https://raw.githubusercontent.com/vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json",
    "speedyapply-swe": "https://raw.githubusercontent.com/speedyapply/2027-SWE-College-Jobs/main/README.md",
    "speedyapply-ai": "https://raw.githubusercontent.com/speedyapply/2027-AI-College-Jobs/main/README.md",
}
REPO_SOURCE_NAMES = set(REPO_SOURCES)

# ---- role filter -----------------------------------------------------------
ROLE_PAT = re.compile(
    r"software|swe\b|developer|full[- ]?stack|front[- ]?end|back[- ]?end|web|mobile|ios|android|"
    r"platform|infrastructure|devops|cloud|data|analyst|analytics|business intelligence|"
    r"product manag|\bpm\b|\bapm\b|product intern|machine learning|\bml\b|\bai\b|artificial intelligence|"
    r"\bllm|deep learning|computer vision|nlp|applied scien|research engineer|forward deployed|"
    r"engineer(ing)? intern|technology intern|tech intern|\bsde\b|programmer|automation", re.I)
EXCLUDE_PAT = re.compile(
    r"\bph\.?d\b|doctoral|master'?s|\bmba\b|mechanical|electrical|hardware|firmware|asic|fpga|rf\b|"
    r"analog|silicon|semiconductor|manufactur|civil|chemical|process engineer|materials|"
    r"mechatronic|structural|aerospace|propulsion|optical|photonic|sales|marketing|account(ing|ant)|"
    r"\bhr\b|human resources|legal|attorney|supply chain|procurement|recruit|talent|facilities|"
    r"construction|environmental|nurse|clinical|pharma|tax\b|audit|actuar|underwrit|"
    r"graphic design|ux design|ui design|product design|industrial design|co-?op\b|\bpey\b|fall 202|spring 202|winter 202|"
    r"senior|staff|principal|\blead\b|manager(?! intern)|new grad|full[- ]time", re.I)
SIMPLIFY_CATS = {"Software", "Software Engineering", "AI/ML/Data",
                 "Data Science, AI & Machine Learning", "Product", "Product Management"}


def role_ok(title, category=None):
    if category and category not in SIMPLIFY_CATS:
        return False
    if EXCLUDE_PAT.search(title):
        return False
    if category in SIMPLIFY_CATS:
        return True
    return bool(ROLE_PAT.search(title))


# ---- repo readers ----------------------------------------------------------
def read_simplify(raw):
    out = []
    for j in json.loads(raw):
        if not (j.get("active") and j.get("is_visible", True)):
            continue
        if not any("2027" in t for t in j.get("terms", [])) or not any("Summer" in t for t in j.get("terms", [])):
            continue
        out.append(dict(company=j["company_name"], title=j["title"], locations=j.get("locations", []),
                        link=j["url"], posted_ts=j.get("date_posted"), category=j.get("category"),
                        repo_id=j["id"], source="Simplify", sponsorship=j.get("sponsorship")))
    return out


def read_vansh(raw):
    out = []
    for j in json.loads(raw):
        if not (j.get("active") and j.get("is_visible", True)) or j.get("season") != "Summer":
            continue
        out.append(dict(company=j["company_name"], title=j["title"], locations=j.get("locations", []),
                        link=j["url"], posted_ts=j.get("date_posted"), category=None,
                        repo_id=j["id"], source="vanshb03", sponsorship=j.get("sponsorship")))
    return out


def read_speedy(raw, source):
    out = []
    now = time.time()
    for line in raw.splitlines():
        if not line.startswith("| <a") and not line.startswith("| **"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6:
            continue
        comp = re.sub(r"<[^>]+>|\*", "", cells[0]).strip()
        m = re.search(r'href="([^"]+)"', cells[4])
        age = re.match(r"(\d+)d", cells[-1])
        if not (comp and m and age):
            continue
        out.append(dict(company=comp, title=re.sub(r"<[^>]+>", "", cells[1]).strip(),
                        locations=[l.strip() for l in re.split(r"<br\s*/?>|;", cells[2]) if l.strip()],
                        link=m.group(1), posted_ts=int(now - int(age.group(1)) * 86400),
                        category=None, repo_id=None, source=source, sponsorship=None))
    return out


# ---- job-description fetchers ---------------------------------------------
def jd_greenhouse(url):
    m = re.search(r"greenhouse\.io/(?:embed/job_app\?for=)?([\w-]+)/jobs/(\d+)", url) or \
        re.search(r"for=([\w-]+).*?token=(\d+)", url)
    if not m:
        return None
    d = http_json("https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s" % m.groups())
    return strip_html(d.get("content", "")), d.get("updated_at")


def jd_lever(url):
    m = re.search(r"jobs\.lever\.co/([\w.-]+)/([0-9a-f-]{36})", url)
    if not m:
        return None
    d = http_json("https://api.lever.co/v0/postings/%s/%s" % m.groups())
    parts = [d.get("descriptionPlain", "")]
    for l in d.get("lists", []):
        parts.append(l.get("text", "") + "\n" + strip_html(l.get("content", "")))
    parts.append(d.get("additionalPlain", ""))
    return "\n".join(p for p in parts if p), None


_ashby_cache = {}


def jd_ashby(url):
    m = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", url)
    if not m:
        return None
    org, jid = m.groups()
    if org not in _ashby_cache:
        _ashby_cache[org] = http_json("https://api.ashbyhq.com/posting-api/job-board/%s" % org).get("jobs", [])
    for j in _ashby_cache[org]:
        if j.get("id") == jid:
            return j.get("descriptionPlain") or strip_html(j.get("descriptionHtml", "")), j.get("publishedAt")
    return None


def jd_workday(url):
    m = re.search(r"https://([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)/(job/.+?)(?:\?|$)", url)
    if not m:
        return None
    tenant, wd, site, path = m.groups()
    api = "https://%s.%s.myworkdayjobs.com/wday/cxs/%s/%s/%s" % (tenant, wd, tenant, site, path)
    d = http_json(api)
    info = d.get("jobPostingInfo", {})
    return strip_html(info.get("jobDescription", "")), info.get("startDate")


def jd_smartrecruiters(url):
    m = re.search(r"smartrecruiters\.com/([\w-]+)/(\d+)", url)
    if not m:
        return None
    d = http_json("https://api.smartrecruiters.com/v1/companies/%s/postings/%s" % m.groups())
    secs = d.get("jobAd", {}).get("sections", {})
    return "\n".join(strip_html(v.get("text", "")) for v in secs.values() if isinstance(v, dict)), None


def jd_generic(url):
    text, _ = http_get(url, accept="text/html")
    for blob in re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', text):
        try:
            d = json.loads(blob.strip())
        except Exception:
            continue
        for item in (d if isinstance(d, list) else [d]):
            if isinstance(item, dict) and item.get("@type") == "JobPosting" and item.get("description"):
                return strip_html(item["description"]), item.get("validThrough")
    body = strip_html(text)
    return (body if len(body) > 800 else ""), None


def fetch_jd(url):
    """Returns (description, extra_date_or_deadline, final_url, error)."""
    final = url
    try:
        if "go.vansh.nyc" in url or "simplify.jobs/p/" in url:
            _, final = http_get(url, timeout=15)
        for fn in (jd_greenhouse, jd_lever, jd_ashby, jd_workday, jd_smartrecruiters):
            r = fn(final)
            if r:
                return r[0], r[1], final, None
        d, extra = jd_generic(final)
        return d, extra, final, None if d else "JS-rendered page; description not retrievable without a browser"
    except Exception as e:  # noqa
        return "", None, final, "%s: %s" % (type(e).__name__, str(e)[:120])


# ---- filters ----------------------------------------------------------------
YEARS_PAT = re.compile(
    r"(?:minimum of |at least |min\.? )?(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:or more )?years?(?:'|’)?\s+"
    r"(?:of\s+)?(?:[\w/&,\-]+\s+){0,6}?(?:experience|exp\b)", re.I)


def dealbreaker(desc):
    """3+ years of required experience."""
    for m in YEARS_PAT.finditer(desc or ""):
        n = int(m.group(1))
        ctx = desc[max(0, m.start() - 80):m.end()].lower()
        if 3 <= n <= 15 and not re.search(r"\b(we|our|company|firm|has|have)\b[^.]{0,40}$", ctx[:80]):
            return m.group(0).strip()
    return None


DEADLINE_PAT = re.compile(
    r"(?:deadline|apply by|applications? (?:close|due|will close|must be submitted)|closing date|"
    r"accepting applications until|accepted (?:through|until)|apply by|posting (?:will )?close|close[sd]? on)[^.\n]{0,40}?"
    r"(?:[a-z]+day,? )?((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?,? 20\d\d|\d{1,2}/\d{1,2}/20\d\d|20\d\d-\d\d-\d\d)", re.I)


def find_deadline(desc):
    m = DEADLINE_PAT.search(desc or "")
    if not m:
        return None
    s = re.sub(r"(\d)(st|nd|rd|th)", r"\1", m.group(1).replace(",", "").replace(".", ""))
    for fmt in ("%B %d %Y", "%b %d %Y", "%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return s


COMPANY_ALIASES = {"US Internships Public Careers Site": "Sony Interactive Entertainment (PlayStation)"}


def norm_link(u):
    u = (u or "").split("?")[0].split("#")[0].rstrip("/")
    u = re.sub(r"/(apply|application)$", "", u)
    return re.sub(r"^https?://(www\.)?", "", u).lower()


def norm_key(company, title):
    t = re.sub(r"\b(summer|2027|intern(ship)?|-|–|\(|\))\b", " ", title.lower())
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    c = re.sub(r"[^a-z0-9]+", "", company.lower())
    return c + "|" + t


# ---- main ---------------------------------------------------------------------
def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    cutoff = time.time() - WINDOW_DAYS * 86400
    raw_items, ok_sources = [], set()
    for name, url in REPO_SOURCES.items():
        try:
            raw, _ = http_get(url, timeout=60)
            with open(os.path.join(DATA_DIR, "%s.raw" % name), "w") as f:
                f.write(raw)
            items = read_simplify(raw) if name == "Simplify" else read_vansh(raw) if name == "vanshb03" else read_speedy(raw, name)
            ok_sources.add(name)
            log("FIND %s: %d active Summer-2027 listings" % (name, len(items)))
            raw_items += items
        except Exception as e:
            log("FIND ERROR source %s: %s" % (name, e))

    for i in raw_items:
        i["company"] = COMPANY_ALIASES.get(i["company"], i["company"])

    # all currently-listed keys (any age) -> used for Closed? detection
    listed_keys = {norm_key(i["company"], i["title"]) for i in raw_items}
    listed_links = {i["link"] for i in raw_items}

    # recent + role filter + dedupe (first source wins: Simplify > vansh > speedyapply)
    cand, seen = [], set()
    for i in raw_items:
        if not i.get("posted_ts") or i["posted_ts"] < cutoff or not role_ok(i["title"], i.get("category")):
            continue
        k = norm_key(i["company"], i["title"])
        if k in seen:
            continue
        seen.add(k)
        i["key"] = k
        cand.append(i)
    log("FIND: %d recent role-matching unique postings (last %d days)" % (len(cand), WINDOW_DAYS))

    db = load_jobs()
    by_key = {j["key"]: j for j in db["jobs"]}
    new = [c for c in cand if c["key"] not in by_key]
    log("FIND: %d not yet in jobs.json; fetching descriptions" % len(new))

    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(lambda c: fetch_jd(c["link"]), new))

    added = skipped = 0
    known_links = {norm_link(j.get("link")) for j in db["jobs"]}
    for c, (desc, extra, final, err) in zip(new, results):
        nl = norm_link(final if final and "go.vansh.nyc" not in final else c["link"])
        if nl in known_links:
            continue  # same posting listed under a different company/title name
        known_links.add(nl)
        db_entry_base = dict(key=c["key"], company=c["company"], title=c["title"])
        db_entry_base["link"] = final if "go.vansh.nyc" in c["link"] else c["link"]
        if final and "go.vansh.nyc" not in final:
            db_entry_base["link"] = final
        db_entry_base["link"] = db_entry_base["link"].split("?utm_source")[0].replace("&utm_source=Simplify&ref=Simplify", "")
        if re.search(r"\bph\.?d\b|currently pursuing (?:a )?(?:master|doctor)", (desc or "")[:600], re.I) and \
                not re.search(r"bachelor|undergrad", desc or "", re.I):
            log("SKIP (grad-degree only): %s | %s" % (c["company"], c["title"]))
            skipped += 1
            continue
        why = dealbreaker(desc)
        if why:
            log("SKIP (dealbreaker '%s'): %s | %s" % (why, c["company"], c["title"]))
            skipped += 1
            continue
        if err:
            log("JD WARN %s | %s: %s" % (c["company"], c["title"], err))
        job = dict(db_entry_base,
                   id=slug(c["company"]) + "-" + slug(c["title"])[:40],
                   location="; ".join(c["locations"]) or "Not listed",
                   locations=c["locations"], source=c["source"], category=c.get("category"),
                   sponsorship=c.get("sponsorship"),
                   date_posted=dt.date.fromtimestamp(c["posted_ts"]).isoformat(),
                   deadline=find_deadline(desc) or "Rolling / not listed",
                   expires=(extra[:10] if isinstance(extra, str) and re.match(r"20\d\d-\d\d-\d\d", extra)
                            and extra[:10] > today() else None),
                   description=desc or "", jd_error=err,
                   status="Found", first_seen=today(), last_seen=today(),
                   score=None, score_reason=None, missing=[], score_source=None, materials=None)
        # unique id
        base, n = job["id"], 2
        while any(j["id"] == job["id"] for j in db["jobs"]):
            job["id"] = "%s-%d" % (base, n)
            n += 1
        db["jobs"].append(job)
        by_key[job["key"]] = job
        added += 1

    # last_seen / Closed? handling for repo-sourced jobs
    closed = reopened = 0
    for j in db["jobs"]:
        if j.get("source") not in REPO_SOURCE_NAMES or j["source"] not in ok_sources:
            continue
        present = j["key"] in listed_keys or j.get("link") in listed_links
        if j.get("status_manual"):  # placed by hand on the dashboard: only flag it
            if present:
                j["last_seen"] = today()
            j["maybe_closed"] = not present
            continue
        if present:
            j["last_seen"] = today()
            if j["status"] == "Closed?":
                j["status"] = j.get("status_before_closed") or "Found"
                reopened += 1
        elif j["status"] not in LOCKED and j["status"] != "Closed?":
            j["status_before_closed"] = j["status"]
            j["status"] = "Closed?"
            closed += 1
        elif j["status"] in LOCKED:
            j["maybe_closed"] = not present

    for j in db["jobs"]:
        j["new_today"] = j.get("first_seen") == today()
    save_jobs(db)
    log("FIND done: +%d new, %d skipped (dealbreaker/grad-only), %d marked Closed?, %d reopened, total %d"
        % (added, skipped, closed, reopened, len(db["jobs"])))


if __name__ == "__main__":
    main()
