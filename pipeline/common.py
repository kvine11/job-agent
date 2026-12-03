"""Shared helpers for the job-search pipeline (stdlib only, Python 3.9+)."""
import datetime as dt
import html
import json
import os
import re
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_PATH = os.path.join(ROOT, "jobs.json")
PROFILE_PATH = os.path.join(ROOT, "profile.json")
PROGRESS_PATH = os.path.join(ROOT, "progress.md")
LOG_PATH = os.path.join(ROOT, "logs", "refresh.log")
APPS_DIR = os.path.join(ROOT, "applications")
DATA_DIR = os.path.join(ROOT, "data")

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"

# Statuses the pipeline must never change once the user has set them.
LOCKED = {"Ready to submit", "Applied"}
STATUS_ORDER = ["Found", "Ranked", "Tailored", "Ready to submit", "Applied", "Closed?"]


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def today():
    return dt.date.today().isoformat()


def http_get(url, timeout=20, accept="*/*", data=None, headers=None):
    h = {"User-Agent": UA, "Accept": accept}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        final = r.geturl()
    return raw.decode("utf-8", "replace"), final


def http_json(url, **kw):
    text, _ = http_get(url, accept="application/json", **kw)
    return json.loads(text)


def strip_html(s):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>|</div>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "\n• ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:60].strip("-")


def load_jobs():
    if not os.path.exists(JOBS_PATH):
        return {"updated_at": None, "jobs": []}
    with open(JOBS_PATH) as f:
        return json.load(f)


def save_jobs(db):
    db["updated_at"] = now_iso()
    tmp = JOBS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)
    os.replace(tmp, JOBS_PATH)


def log(msg):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    line = "[%s] %s" % (now_iso(), msg)
    print(line)
    with open(LOG_PATH, "a") as f:
        f.write(line + "\n")
