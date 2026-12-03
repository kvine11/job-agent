#!/usr/bin/env python3
"""PROFILE: profile.json is extracted from resume.pdf (by Claude, since no PDF library
is installed). This script checks that profile.json exists and warns if resume.pdf
changed since profile.json was last written, so a refresh run knows to re-extract."""
import hashlib, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ROOT, PROFILE_PATH, log

pdf = os.path.join(ROOT, "resume.pdf")
h = hashlib.sha256(open(pdf, "rb").read()).hexdigest()
p = json.load(open(PROFILE_PATH))
if p.get("resume_sha256") is None:
    p["resume_sha256"] = h
    json.dump(p, open(PROFILE_PATH, "w"), indent=2, ensure_ascii=False)
elif p["resume_sha256"] != h:
    log("PROFILE WARNING: resume.pdf changed since profile.json was built — re-extract profile.json from the new resume.")
    sys.exit(2)
log("PROFILE ok: %s, grad %s" % (p["name"], p["graduation_date"]))
