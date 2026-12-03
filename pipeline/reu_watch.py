#!/usr/bin/env python3
"""Daily watch for NSF REU sites (source == "NSF REU search" in jobs.json).

Fetches each site's page and looks for signs that its Summer 2027 application
has opened: "2027" near application/deadline/apply wording, or "applications
are now open". When a site newly looks open it:
  - sends a macOS notification,
  - records the deadline and stage on the job (deadline, reu_stage, reu_note),
  - appends to logs/refresh.log and progress.md,
  - rebuilds the dashboard.
Stages: announced (2027 dates posted) -> open. Notifies once per stage; state in data/reu_watch.json.

Usage: python3 pipeline/reu_watch.py [--dry-run]
"""
import html, json, os, re, subprocess, sys, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import load_jobs, save_jobs, log, today, ROOT

STATE = os.path.join(ROOT, "data", "reu_watch.json")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
CYCLE = "2027"
MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
D = rf"(?:{MON}\s+\d{{1,2}},?\s+20(?:26|27)|\d{{1,2}}/\d{{1,2}}/20(?:26|27))"
DATE = re.compile(D, re.I)
OPEN_PHRASE = re.compile(r"(applications? (are|is) (now )?open|now accepting applications|application (portal )?is (now )?open|apply now)", re.I)
WILL_OPEN = re.compile(r"(applications?|portal)[^.]{0,60}?will (open|be available|go live)[^.]{0,60}", re.I)
DEADLINE = re.compile(rf"(application deadline|deadline|due( date)?|apply by|applications? (close|due))[^.]{{0,40}}?(?P<d>{D})", re.I)
RANGE = re.compile(rf"applications?[^.]{{0,30}}?[:\s]({D})\s*(?:[-\u2013\u2014]|to|through)\s*({D})", re.I)


def page_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    raw = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
    raw = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def parse_date(s):
    import datetime
    s = s.replace(".", "").replace(",", "")
    for fmt in ("%B %d %Y", "%b %d %Y", "%m/%d/%Y"):
        try:
            return datetime.datetime.strptime(s.replace("Sept", "Sep"), fmt).date()
        except ValueError:
            pass
    return None


def signals(text):
    """Return (stage, deadline, opens, snippet). stage: None | 'announced' | 'open'."""
    import datetime
    if CYCLE not in text:
        return None, None, None, ""
    now = datetime.date.today()
    deadline = opens = None
    r = RANGE.search(text)
    if r:
        opens, deadline = r.group(1), r.group(2)
    m = DEADLINE.search(text)
    if m and "2027" in m.group("d"):
        deadline = m.group("d")
    # an "open" phrase only counts if the 2027 cycle is mentioned right around it
    o = next((x for x in OPEN_PHRASE.finditer(text) if CYCLE in text[max(0, x.start() - 300): x.end() + 300]), None)
    w = next((x for x in WILL_OPEN.finditer(text) if CYCLE in text[max(0, x.start() - 200): x.end() + 200]), None)
    snip_src = o or r or m or w
    snippet = text[max(0, snip_src.start() - 100): snip_src.end() + 140].strip() if snip_src else ""
    od = parse_date(opens) if opens else None
    if o and not (od and od > now):
        return "open", deadline, opens, snippet
    if od and od <= now:
        return "open", deadline, opens, snippet
    if od or w or (deadline and "2027" in deadline):
        return "announced", deadline, opens or (w.group(0).strip() if w else None), snippet
    return None, None, None, ""


def notify(title, msg):
    t = title.replace('"', "'")[:80]
    m = msg.replace('"', "'")[:180]
    subprocess.run(["osascript", "-e", f'display notification "{m}" with title "{t}" sound name "Glass"'],
                   capture_output=True)


def main():
    dry = "--dry-run" in sys.argv
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    db = load_jobs()
    jobs = [j for j in db["jobs"] if j.get("source") == "NSF REU search"]
    newly, errors = [], []
    for j in jobs:
        st = state.setdefault(j["id"], {})
        try:
            sig = signals(page_text(j["link"]))
        except Exception as e:  # site down / blocked — try again tomorrow
            errors.append(f"{j['company']}: {type(e).__name__}")
            st["last_error"] = f"{today()} {type(e).__name__}"
            continue
        st["last_checked"] = today()
        stage, dl, opens, snip = sig
        rank = {None: 0, "announced": 1, "open": 2}
        if stage and rank[stage] > rank[st.get("stage")]:
            newly.append((j, stage, dl, opens, snip))
            if not dry:
                st.update(stage=stage, **{stage + "_on": today()}, snippet=snip[:300])
                if dl:
                    j["deadline"] = dl
                elif stage == "open":
                    j["deadline"] = "Open now — see site"
                j["reu_stage"] = stage
                j["reu_note"] = snip[:300]
    def line(j, stage, dl, opens):
        if stage == "open":
            return f"{j['company']}: applications OPEN" + (f", due {dl}" if dl else "")
        return f"{j['company']}: 2027 dates posted" + (f", opens {opens}" if opens else "") + (f", due {dl}" if dl else "")
    if dry:
        for j, stage, dl, opens, snip in newly:
            print(line(j, stage, dl, opens), "||", snip[:160])
        print("errors:", errors)
        return
    json.dump(state, open(STATE, "w"), indent=1)
    if newly:
        save_jobs(db)
        log("REU_WATCH: " + "; ".join(line(j, s_, d, o) for j, s_, d, o, _ in newly))
        with open(os.path.join(ROOT, "progress.md"), "a") as f:
            f.write(f"\n## {today()} — REU watch updates\n" +
                    "".join(f"- {line(j, s_, d, o)} — {j['link']}\n" for j, s_, d, o, _ in newly))
        opened = [x for x in newly if x[1] == "open"]
        for j, s_, d, o, _ in (opened + [x for x in newly if x[1] != "open"])[:5]:
            notify(("REU OPEN: " if s_ == "open" else "REU dates posted: ") + j["company"], line(j, s_, d, o))
        if len(newly) > 5:
            notify("REU watch", f"{len(newly) - 5} more REU updates — see dashboard / progress.md")
        subprocess.run([sys.executable, os.path.join(ROOT, "pipeline", "dashboard.py")], capture_output=True)
    else:
        log(f"REU_WATCH: checked {len(jobs)} sites, no changes" + (f" ({len(errors)} fetch errors)" if errors else ""))


if __name__ == "__main__":
    main()
