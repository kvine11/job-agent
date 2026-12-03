#!/usr/bin/env python3
"""RANK: heuristic 0-100 fit score for every job vs profile.json.

Jobs with score_source == "manual" (hand-scored by Claude) keep their score.
Prints the top 20 and writes data/rank_todo.json listing top-20 jobs that still
need a hand score and top-10 jobs that still need tailored materials.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA_DIR, LOCKED, PROFILE_PATH, load_jobs, log, save_jobs

# skill -> regex. "have" = on resume, "gap" = commonly requested but not on resume
HAVE = {
    "Python": r"\bpython\b", "Java": r"\bjava\b(?!script)", "JavaScript": r"javascript|\bjs\b",
    "React": r"\breact\b", "Django": r"django", "Spring Boot": r"spring", "SQL": r"\bsql\b|postgres|mysql",
    "PostgreSQL": r"postgres", "REST APIs": r"\brest(ful)?\b|\bapis?\b", "Git": r"\bgit(hub)?\b",
    "HTML/CSS": r"\bhtml|\bcss\b", "Excel": r"\bexcel\b", "Machine learning": r"machine learning|\bml\b",
    "Deep learning/LSTM": r"deep learning|neural|lstm|time[- ]series", "LLMs/AI APIs": r"\bllms?\b|generative ai|genai|claude|large language",
    "Testing/CI": r"\btest(ing|s)?\b|\bci\b|ci/cd", "Data structures & algorithms": r"algorithm|data structure",
    "Full-stack web": r"full[- ]stack|web application|frontend|backend", "Leadership/teamwork": r"\blead|collaborat|team",
}
GAPS = {
    "C++": r"c\+\+", "C#": r"c#|\.net\b", "Go": r"\bgolang\b|\bgo\b(?= |,|/)(?!.*\bto\b)", "Rust": r"\brust\b",
    "TypeScript": r"typescript", "Node.js": r"node\.?js", "AWS": r"\baws\b|amazon web services", "GCP/Azure": r"\bgcp\b|google cloud|azure",
    "Docker/Kubernetes": r"docker|kubernetes|\bk8s\b", "PyTorch/TensorFlow": r"pytorch|tensorflow|\bjax\b",
    "Spark/big data": r"\bspark\b|hadoop|databricks|snowflake", "Tableau/Power BI": r"tableau|power ?bi|looker",
    "R": r"\bR\b(?: programming|,| or | and )", "Scala": r"\bscala\b", "Kotlin/Swift": r"kotlin|\bswift\b",
    "Linux": r"\blinux|unix", "Statistics": r"statistic", "Distributed systems": r"distributed system",
}
ROLE_SCORES = [
    (r"software|swe\b|developer|full[- ]?stack|back[- ]?end|front[- ]?end|\bsde\b|web|platform|forward deployed", 30, "SWE"),
    (r"machine learning|\bml\b|\bai\b|artificial intelligence|\bllm|applied scien", 30, "ML/AI"),
    (r"product manag|\bapm\b|\bpm\b|product intern|technical program", 26, "PM"),
    (r"data (analyst|analytics|science|scientist|engineer)|analytics|business intelligence|data", 26, "Data"),
    (r"engineer", 20, "Engineering"),
    (r"grad(uate)? intern", -10, "Grad"),
]
GOOD_LOC = re.compile(r"los angeles|santa monica|irvine|pasadena|culver|burbank|el segundo|playa|long beach|"
                      r"san francisco|bay area|san jose|palo alto|mountain view|menlo park|sunnyvale|santa clara|"
                      r"oakland|redwood|cupertino|san mateo|fremont|foster city|south san francisco|"
                      r"\btx\b|texas|austin|dallas|houston|plano|irving|frisco|san antonio|richardson|remote", re.I)
UNDERCLASS = re.compile(r"freshm[ae]n|sophomore|first[- ]year|second[- ]year|rising (sophomore|junior)|"
                        r"underclass|early[- ]career program|explore program|\bstep\b intern|1st or 2nd year", re.I)
UPPER_ONLY = re.compile(r"rising senior|final[- ]year|senior year|graduating (in|by) (december|may|june|spring|fall)? ?(2026|2027)", re.I)
GRAD_YEARS = re.compile(r"(?:graduat\w*|class of|degree)[^.\n]{0,80}?\b(202[6-9]|2030)\b(?:[^.\n]{0,40}?\b(202[6-9]|2030)\b)?", re.I)


def score_job(j):
    title = j["title"]
    desc = j.get("description") or ""
    text = title + "\n" + desc
    low = text.lower()
    reasons, missing = [], []

    role_pts, role = 12, "other"
    for pat, pts, name in ROLE_SCORES:
        if re.search(pat, title, re.I):
            role_pts, role = pts, name
            break
    s = role_pts

    if desc:
        have = [k for k, p in HAVE.items() if re.search(p, low if k != "Java" else text, re.I)]
        s += min(30, 3 * len(have))
        # gaps: only count those in requirement-ish sections
        req = desc
        m = re.search(r"(?is)(qualifications|requirements|what you.ll need|you have|we.re looking for|who you are|about you).*", desc)
        if m:
            req = m.group(0)[:3500]
        gaps = [k for k, p in GAPS.items() if re.search(p, req, re.I if k != "R" else 0)]
        missing += gaps[:6]
        s -= min(12, 2 * len(gaps))
    else:
        have = []
        s += 10
        missing.append("Full JD not retrieved (JS-only page) — verify requirements")

    # class-year eligibility (grad June 2029, rising 2nd-year in Summer 2027)
    years = set()
    for m in GRAD_YEARS.finditer(desc):
        years.update(y for y in m.groups() if y)
    if UNDERCLASS.search(desc) or UNDERCLASS.search(title):
        s += 15
        reasons.append("explicitly open to first/second-years")
    elif years and "2029" not in years and "2030" not in years and max(years) <= "2028":
        s -= 22
        missing.append("Graduation %s required (you graduate 2029)" % "/".join(sorted(years)))
    elif "2029" in years:
        s += 10
        reasons.append("2029 grads eligible")
    if UPPER_ONLY.search(desc):
        s -= 10
        if not any("Graduation" in x for x in missing):
            missing.append("Targets rising seniors / earlier grad years")
    if re.search(r"\bgpa\b[^.\n]{0,30}3\.[0-9]", desc, re.I):
        missing.append("GPA requirement (no college GPA yet on resume)")

    if re.search(r"(enrolled|pursuing)[^.\n]{0,25}(master|ph\.?d|graduate (degree|program))", desc, re.I) and \
            (not re.search(r"(pursuing|enrolled|studying)[^.\n]{0,40}(bachelor|undergrad|\bbs\b|b\.s\.)|undergraduate (student|intern)", desc, re.I)
             or re.search(r"(graduated|completed) (with )?a bachelor|grad(uate)? intern\b", desc, re.I)):
        s -= 40
        missing.append("Master's/PhD students only")
    if re.search(r"co-?op program|enrolled in (a|the) co-?op", desc, re.I):
        s -= 25
        missing.append("Requires enrollment in a university co-op program")

    loc = j.get("location", "")
    if re.search(r"canada|\bon\b,|ontario|quebec|montreal|toronto|vancouver|united kingdom|london|india|"
                 r"germany|france|singapore|china|japan|israel|ireland|mexico|brazil|poland|netherlands", loc, re.I) \
            and not re.search(r"\b[A-Z]{2}\b(?<!ON)(?<!BC)(?<!QC)|remote in usa|united states", loc):
        s -= 20
        missing.append("Non-US location")
    if GOOD_LOC.search(loc):
        s += 12
        reasons.append("preferred location")
    else:
        s += 5

    s += {"SWE": 6, "ML/AI": 6, "Data": 3, "PM": 2}.get(role, 0)
    s = max(0, min(100, s))
    skills_str = ", ".join(have[:5]) if have else "title only"
    reason = "%s internship matching your %s background (%s)%s." % (
        role if role != "other" else "Tech", "full-stack/ML" if role in ("SWE", "ML/AI") else "technical",
        skills_str, ("; " + "; ".join(reasons)) if reasons else "")
    return s, reason, missing


def main():
    db = load_jobs()
    n = 0
    for j in db["jobs"]:
        if j.get("score_source") in ("manual", "notion"):
            continue
        j["score"], j["score_reason"], j["missing"] = score_job(j)
        j["score_source"] = "auto"
        if j["status"] == "Found" and not j.get("status_manual"):
            j["status"] = "Ranked"
        n += 1
    save_jobs(db)

    active = [j for j in db["jobs"] if j["status"] != "Closed?" and j.get("score") is not None]
    active.sort(key=lambda j: -j["score"])
    top20, top10 = active[:20], active[:10]
    todo = {
        "needs_hand_score": [j["id"] for j in top20 if j.get("score_source") != "manual"],
        "needs_tailoring": [j["id"] for j in top10 if not j.get("materials")],
    }
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(os.path.join(DATA_DIR, "rank_todo.json"), "w") as f:
        json.dump(todo, f, indent=2)
    log("RANK: scored %d jobs (auto); top-20 needing hand score: %d; top-10 needing tailoring: %d"
        % (n, len(todo["needs_hand_score"]), len(todo["needs_tailoring"])))
    for j in top20:
        print("%3d  %-6s %-28s %s" % (j["score"], j.get("score_source"), j["company"][:28], j["title"][:70]))


if __name__ == "__main__":
    main()
