#!/usr/bin/env python3
"""TAILOR: write tailored materials into applications/<company>-<role>/.

  python3 pipeline/tailor.py --todo            list top-10 jobs that still need materials
  python3 pipeline/tailor.py --apply FILE.json write materials from {job_id: {bullets:[3], cover:str}}

The content itself is written by Claude, using ONLY facts from resume.pdf / profile.json.
This script never overwrites or deletes an existing folder's files (it writes *_v2 instead),
enforces 3 bullets and a <200-word cover letter, and marks jobs 'Tailored'
(never touching 'Ready to submit' / 'Applied')."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import APPS_DIR, DATA_DIR, LOCKED, ROOT, load_jobs, log, save_jobs, slug


def folder_for(j):
    return os.path.join(APPS_DIR, "%s-%s" % (slug(j["company"])[:30], slug(j["title"])[:50]))


def write_once(path, text):
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = "%s_v%d%s" % (base, n, ext)
        n += 1
    with open(path, "w") as f:
        f.write(text)
    return path


def apply(fp):
    content = json.load(open(fp))
    db = load_jobs()
    by_id = {j["id"]: j for j in db["jobs"]}
    for jid, c in content.items():
        j = by_id.get(jid)
        if not j:
            log("TAILOR WARN unknown job id %s" % jid)
            continue
        words = len(re.findall(r"\b[\w'’.-]+\b", c["cover"]))
        if len(c["bullets"]) != 3 or words >= 200:
            log("TAILOR ERROR %s: %d bullets, %d-word cover (need 3 and <200)" % (jid, len(c["bullets"]), words))
            continue
        d = folder_for(j)
        os.makedirs(d, exist_ok=True)
        header = "# %s — %s\n\nPosting: %s\nFit score: %s — %s\n\n" % (j["company"], j["title"], j["link"], j["score"], j.get("score_reason", ""))
        write_once(os.path.join(d, "resume_bullets.md"), header + "## Tailored resume bullets\n\n" + "\n".join("- " + b for b in c["bullets"]) + "\n")
        write_once(os.path.join(d, "cover_letter.md"), c["cover"].strip() + "\n")
        j["materials"] = os.path.relpath(d, ROOT)
        if j["status"] not in LOCKED and j["status"] != "Closed?":
            j["status"] = "Tailored"
        log("TAILOR wrote %s (%d-word cover)" % (j["materials"], words))
    save_jobs(db)


def todo():
    db = load_jobs()
    active = sorted([j for j in db["jobs"] if j["status"] != "Closed?" and j.get("score") is not None], key=lambda j: -j["score"])
    need = [j for j in active[:10] if not j.get("materials")]
    for j in need:
        print(j["id"], "|", j["company"], "|", j["title"], "|", j["score"])
    return need


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--apply":
        apply(sys.argv[2])
    else:
        todo()
