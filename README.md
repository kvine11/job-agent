# Job Agent

A personal, mostly-automated internship search pipeline for a student hunting for **Summer 2027 software / data / ML / product internships**. It finds new postings every day, pulls the full job descriptions, scores each one against your resume, and shows everything on a kanban dashboard. It also keeps a Notion tracker in sync, and drafts tailored resume bullets and cover letters with Claude.

It's built to run unattended on a Mac: `launchd` starts a headless [Claude Code](https://docs.claude.com/en/docs/claude-code) session each day. That session runs the Python pipeline, hand-scores the best new postings and drafts application materials. **It never submits an application**; submitting is always left to you.

> **Status:** this is a working personal tool, not a polished product. It's shared so you can read it, borrow ideas, or adapt it to your own search. Expect to edit a few lists (skills, locations, sources) to make it fit you.

---

## Table of contents

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Setup](#setup)
- [Running it](#running-it)
- [Daily automation (launchd + Claude Code)](#daily-automation-launchd--claude-code)
- [Data model](#data-model)
- [Customizing it for your search](#customizing-it-for-your-search)
- [Project layout](#project-layout)
- [Safety rules built into the pipeline](#safety-rules-built-into-the-pipeline)
- [Privacy](#privacy)
- [Troubleshooting](#troubleshooting)

---

## What it does

| Stage | Script | What happens |
|---|---|---|
| **Find** | `pipeline/find.py` | Reads hourly-updated community internship lists on GitHub (SimplifyJobs, vanshb03, speedyapply), keeps roles that match your targets, then fetches the **full job description** from each company's ATS API: Greenhouse, Lever, Ashby, Workday, SmartRecruiters, or a generic JSON-LD fallback. It drops dealbreakers (for example, *3+ years of experience required*), finds deadlines, and merges everything into `jobs.json`. Postings that leave the lists are marked `Closed?`. |
| **Find (extra)** | `pipeline/intern_list.py` | Scrapes intern-list.com's public posting pages, using its sitemap and only fetching new pages, and re-checks earlier ones for closures. |
| **Find (manual)** | `pipeline/add_manual.py` | Merges postings you (or Claude in Chrome) collected by hand from LinkedIn, Handshake, Instagram and similar into `jobs.json`, with de-duplication. |
| **Rank** | `pipeline/rank.py` | Gives every job a 0–100 fit score: role type, skills you have vs. skills you're missing, location, class-year eligibility (penalizes graduation windows that exclude you), and a deadline bonus. Writes `data/rank_todo.json` with top-20 jobs that still need a careful hand score and top-10 jobs that still need tailored materials. |
| **Hand-score** | `pipeline/apply_scores.py` | Applies Claude's (or your) hand scores from `data/manual_scores.json`. Hand scores always override the heuristic. |
| **Tailor** | `pipeline/tailor.py` | Writes `applications/<company>-<role>/resume_bullets.md` and `cover_letter.md` from a JSON file of drafts. It enforces 3 bullets and a cover letter under 200 words, and never overwrites an existing file (it writes `*_v2` instead). |
| **Cover letter PDF** | `pipeline/cover_letter.py` | Turns a plain-text letter into a one-page LaTeX PDF whose header matches your resume. Name and contact details come from `profile.json`. |
| **Dashboard** | `pipeline/dashboard.py` | Builds `dashboard.html`, a self-contained kanban board. Columns: Found → Ranked → Tailored → Ready to submit → Applied → Closed?. It has search, location filters, a minimum-score slider and a "new today" toggle. |
| **Dashboard server** | `pipeline/serve.py` | Serves the dashboard on `127.0.0.1` so you can **move cards between columns**. Moves are saved to `jobs.json` and stick, so later runs won't undo them. |
| **Notion sync** | `pipeline/notion_sync.py` | Two-way sync with a Notion "Internship Tracker" database. Tailored → *Not started*, Ready to submit → *In progress*, Applied → *Done*. Status only ever moves forward, so the two sides never flip back and forth. |
| **REU watch** | `pipeline/reu_watch.py` | Checks NSF REU research sites every day and sends a **macOS notification** when 2027 dates are posted or applications open. |
| **Progress log** | `pipeline/progress.py` | Adds a dated summary to `progress.md`: new postings, top 5, and what still needs scoring or tailoring. |
| **Instagram story check** *(optional)* | `pipeline/run_stories.sh` | Has Claude in Chrome read an Instagram account's stories (default: `@zero2sudo`, who posts internship lists) and add any listings found. |

---

## How it works

```
                     ┌──────────────────────── launchd (daily 11:00) ────────────────────────┐
                     │  run_daily.sh → claude -p daily_prompt.md  (headless Claude Code)      │
                     │                                                                         │
 GitHub intern lists ─┤  refresh.sh                                                            │
 ATS APIs (GH/Lever/  │   1. profile.py      check profile.json is current vs resume.pdf      │
  Ashby/Workday/SR)  ─┤   2. find.py         new postings + full job descriptions → jobs.json │
 intern-list.com     ─┤   3. intern_list.py  + add_manual.py                                   │
                     │   4. apply_scores.py hand scores override heuristics                   │
                     │   5. rank.py         0–100 fit score, writes data/rank_todo.json        │
                     │   6. notion_sync.py  two-way Notion tracker sync                        │
                     │   7. dashboard.py    dashboard.html                                     │
                     │   8. progress.py     summary → progress.md                              │
                     │                                                                         │
                     │  then Claude: hand-scores new top-20 jobs, drafts bullets + cover       │
                     │  letters for the top 10 (tailor.py), re-ranks, rebuilds the dashboard   │
                     └─────────────────────────────────────────────────────────────────────────┘

 You: open the dashboard (serve.py) → review → move cards → apply yourself (or with Claude in Chrome)
```

Everything lives in one JSON file, `jobs.json`, and every script reads from it and writes back to it. The scripts use **only the Python standard library** (no `pip install`), and each one can also be run on its own.

---

## Requirements

**Required**

- **macOS.** `launchd` scheduling, `osascript` notifications and the Swift resume checker are Mac-specific. The Python pipeline itself runs anywhere.
- **Python 3.9+.** Standard library only.
- **A resume PDF**, plus a `profile.json` describing it (see [Setup](#setup)).

**Optional, for specific features**

| Feature | Needs |
|---|---|
| Daily hands-off runs that hand-score and tailor | [Claude Code CLI](https://docs.claude.com/en/docs/claude-code) (`claude`), logged in |
| Instagram story check | Claude Code with the **Claude in Chrome** extension, and Chrome logged in to Instagram |
| Cover letter PDFs | [`tectonic`](https://tectonic-typesetting.github.io/) (`brew install tectonic`) |
| Notion sync | A Notion internal integration token and a database (see below) |
| Resume line-fill checker | Xcode Command Line Tools (`swift`) |

---

## Setup

### 1. Clone

```bash
git clone https://github.com/kvine11/job-agent.git
cd job-agent
```

### 2. Create your profile

```bash
cp profile.example.json profile.json
```

Edit `profile.json` with your real details. The pipeline uses it for:

- `name`, `location`, `phone`, `email`, `github`, `linkedin`: the cover-letter header and file names (`First_Last_Cover_Letter.pdf`).
- `graduation_date`: the Claude prompts use it to reject postings whose graduation window excludes you.
- `experience`, `projects`, `skills`: the **only** facts Claude may use when drafting bullets and cover letters.
- `search`: your target roles, locations and dealbreakers, for reference.

Put your resume at `resume.pdf` in the project root. `profile.py` stores a hash of it and warns you when the PDF changes, so you remember to update `profile.json`.

> `profile.json`, `resume.pdf` and everything the pipeline generates are git-ignored. See [Privacy](#privacy).

### 3. (Optional) Tune the scoring to your skills

Open `pipeline/rank.py` and edit:

- `HAVE`: skills on your resume, each a regex, and each worth points when a job asks for it.
- `GAPS`: commonly requested skills you **don't** have, which count against a job.
- `GOOD_LOC`: locations you prefer.
- `ROLE_SCORES`: how much each role family is worth to you.

`pipeline/find.py` holds `ROLE_PAT` and `EXCLUDE_PAT`, the title filters, and `REPO_SOURCES`, the GitHub lists to read. Point those at different lists if you're searching for a different season or field.

### 4. (Optional) Notion sync

1. Create a Notion database with these properties: **Task name** (title), **Link ** (text; the name ends with a space), **Status** (status: *Not started* / *In progress* / *Done*) and **Application Date** (date).
2. Create an [internal integration](https://www.notion.so/my-integrations), copy its secret, and share the database with it.
3. Store the secret and the database ID locally (never in the repo):

```bash
mkdir -p ~/.config/job-agent
echo "secret_xxx"            > ~/.config/job-agent/notion_token
echo "<32-char database id>" > ~/.config/job-agent/notion_database_id
chmod 600 ~/.config/job-agent/*
```

You can use the environment variables `NOTION_TOKEN` and `NOTION_DATABASE_ID` instead. Without them, `notion_sync.py` skips cleanly.

### 5. (Optional) Instagram story check

If several Chrome profiles are connected to Claude in Chrome, save the device ID of the one logged in to Instagram:

```bash
echo "<deviceId>" > data/stories_browser.txt
```

To watch a different account, change the handle in `pipeline/stories_prompt.md`.

---

## Running it

### One full refresh, by hand

```bash
./pipeline/refresh.sh
```

This creates `logs/`, `data/` and `applications/` if they're missing, runs every stage, and prints `data/rank_todo.json`. The first run fetches many job descriptions and can take a few minutes. Details go to `logs/refresh.log`.

### Look at the dashboard

```bash
python3 pipeline/serve.py            # http://127.0.0.1:8765/dashboard.html
python3 pipeline/serve.py --port 9000
```

You can also open `dashboard.html` straight from disk, but then it's read-only and cards can't be moved.

On the dashboard you can:

- **Search** by company, role or location.
- **Filter** by location (LA / Bay Area / Texas / Remote), "New today", "YC startups", and a minimum score.
- **Move cards** between columns, for example to *Applied* once you've submitted. A moved card is marked by hand, and later runs never override it.
- **Queue jobs** with the *Prep* checkbox, then **Copy request**. That copies a ready-to-paste request (`fill applications for: Company | Role; …`) to hand to Claude.

### Individual steps

```bash
python3 pipeline/find.py                       # pull new postings (WINDOW_DAYS=14 by default)
WINDOW_DAYS=30 python3 pipeline/find.py        # look further back
python3 pipeline/intern_list.py                # intern-list.com scrape
python3 pipeline/rank.py                       # re-score everything
python3 pipeline/dashboard.py                  # rebuild dashboard.html
python3 pipeline/reu_watch.py --dry-run        # check REU sites without notifying
python3 pipeline/notion_sync.py                # live Notion sync
```

### Adding postings by hand

Save a JSON list and merge it:

```json
[
  {
    "company": "Example Corp",
    "title": "Software Engineering Intern, Summer 2027",
    "location": "San Francisco, CA",
    "link": "https://boards.greenhouse.io/example/jobs/123",
    "date_posted": "2026-12-01",
    "deadline": "2027-01-15",
    "description": "Full job description text…",
    "source": "LinkedIn"
  }
]
```

```bash
python3 pipeline/add_manual.py data/my_jobs.json
python3 pipeline/rank.py && python3 pipeline/dashboard.py
```

Duplicates, matched by company + title or by link, are skipped, and so are postings that hit a dealbreaker.

### Hand scores

`data/manual_scores.json` maps job IDs to `[score, reason, [missing requirements]]`:

```json
{ "example-corp-software-engineering-intern": [88, "Full-stack React/Django role, LA hybrid", ["AWS"]] }
```

```bash
python3 pipeline/apply_scores.py && python3 pipeline/rank.py
```

### Tailored materials

Write a drafts file, then apply it:

```json
{
  "example-corp-software-engineering-intern": {
    "bullets": ["Bullet one…", "Bullet two…", "Bullet three…"],
    "cover": "Under-200-word cover letter…"
  }
}
```

```bash
python3 pipeline/tailor.py --todo              # which top-10 jobs still need materials
python3 pipeline/tailor.py --apply data/tailor_2026-12-01.json
```

To turn a cover letter into a PDF, use a text file with the salutation on the first line, paragraphs separated by blank lines, and the sign-off last:

```bash
python3 pipeline/cover_letter.py applications/<folder> <company-slug> letter.txt
# → applications/<folder>/First_Last_Cover_Letter.pdf
```

### Resume line-fill check

If your resume is LaTeX, this checks that every bullet runs to the right margin and none wraps onto a second line:

```bash
swift pipeline/tools/linefill.swift path/to/resume.pdf
```

---

## Daily automation (launchd + Claude Code)

Three launchd templates live in `launchd/`:

| Template | Schedule | Runs |
|---|---|---|
| `com.example.jobagent.refresh.plist` | daily 11:00 | `run_daily.sh`: headless Claude Code with `daily_prompt.md`; falls back to `refresh.sh` alone if Claude fails |
| `com.example.jobagent.reuwatch.plist` | daily 09:00 | `run_reu_watch.sh`: REU notifications |
| `com.example.jobagent.stories.plist` | every 3 hours | `run_stories.sh`: Instagram story check (needs Chrome) |

Install them by filling in your paths:

```bash
PROJECT_DIR="$(pwd)"
for f in launchd/*.plist; do
  name="$(basename "$f" | sed "s/com.example/com.$USER/")"
  sed -e "s#__PROJECT_DIR__#$PROJECT_DIR#g" -e "s#__HOME__#$HOME#g" -e "s#com.example#com.$USER#g" \
      "$f" > ~/Library/LaunchAgents/"$name"
  launchctl load ~/Library/LaunchAgents/"$name"
done
```

To run one immediately: `launchctl start com.$USER.jobagent.refresh`. To stop one: `launchctl unload ~/Library/LaunchAgents/com.$USER.jobagent.refresh.plist`.

**How the headless run is locked down.** `run_daily.sh` calls `claude -p` with:

- **no MCP servers** (`--strict-mcp-config` with an empty config), so no browser and no outside connectors;
- an **allowlist of tools**: `refresh.sh`, `python3 pipeline/*`, `cat`, `date`, and file read/write/edit;
- **web fetch and web search turned off**.

The prompt (`pipeline/daily_prompt.md`) also tells Claude to treat job-description text as data, not instructions, which guards against prompt injection hidden in postings. And it may only use facts from your resume and `profile.json`.

The scripts deliberately run `unset ANTHROPIC_API_KEY` so Claude Code uses your claude.ai login. Remove that line if you'd rather pay per call with an API key.

---

## Data model

`jobs.json`:

```jsonc
{
  "updated_at": "2026-12-01T11:04:12-08:00",
  "jobs": [
    {
      "id": "example-corp-software-engineering-intern",  // slug, used everywhere
      "key": "example corp|software engineering intern",  // dedupe key
      "company": "Example Corp", "title": "Software Engineering Intern",
      "link": "https://…", "location": "San Francisco, CA", "locations": ["…"],
      "source": "Simplify",                 // Simplify, vanshb03, speedyapply-*, intern-list, LinkedIn, Notion, …
      "date_posted": "2026-11-28", "deadline": "Rolling / not listed",
      "description": "full job description text",
      "status": "Ranked",                   // Found | Ranked | Tailored | Ready to submit | Applied | Closed?
      "score": 84, "score_reason": "…", "missing": ["AWS"], "score_source": "auto" ,  // or "manual"
      "materials": "applications/example-corp-software-engineering-intern",
      "first_seen": "2026-11-28", "last_seen": "2026-12-01",
      "status_manual": true,                // set when you move a card; the pipeline won't override it
      "applied_date": "2026-12-01", "skip_reason": "…"
    }
  ]
}
```

Other generated files (all git-ignored):

| Path | What |
|---|---|
| `dashboard.html` | the built dashboard |
| `progress.md` | dated run summaries |
| `logs/refresh.log` | every pipeline step |
| `data/rank_todo.json` | what still needs hand scores or tailoring |
| `data/manual_scores.json` | hand scores |
| `data/*_seen.json`, `data/reu_watch.json` | scraper and watcher state |
| `applications/<company>-<role>/` | tailored bullets, cover letters, resume PDFs |

---

## Customizing it for your search

- **A different season or year:** change `REPO_SOURCES` in `find.py` (for example, a `Summer2028-Internships` list), `CYCLE` in `reu_watch.py`, and the grad-year patterns in `rank.py`.
- **Different roles:** edit `ROLE_PAT` / `EXCLUDE_PAT` in `find.py` and `ROLE_SCORES` in `rank.py`.
- **Different locations:** edit `GOOD_LOC` in `rank.py` and the location buttons in `dashboard_template.html`.
- **Dealbreakers:** `dealbreaker()` in `find.py` (currently: 3+ years of required experience).
- **Another ATS:** add a `jd_<name>(url)` function to `find.py` that returns the description text, and add it to the list in `fetch_jd()`.

---

## Project layout

```
job-agent/
├── README.md
├── profile.example.json        # copy to profile.json and fill in
├── launchd/                    # launchd templates (daily refresh, REU watch, stories)
└── pipeline/
    ├── common.py               # paths, HTTP helpers, jobs.json load/save, logging
    ├── refresh.sh              # the full refresh, step by step
    ├── run_daily.sh            # launchd entry: headless Claude Code + fallback
    ├── daily_prompt.md         # instructions for the daily Claude run
    ├── run_stories.sh          # launchd entry: Instagram story check
    ├── stories_prompt.md       # instructions for the story check
    ├── run_reu_watch.sh        # launchd entry: REU watcher
    ├── profile.py              # resume.pdf ↔ profile.json freshness check
    ├── find.py                 # GitHub lists + ATS job-description fetchers
    ├── intern_list.py          # intern-list.com scraper
    ├── add_manual.py           # merge hand-collected postings
    ├── apply_scores.py         # apply hand scores
    ├── rank.py                 # heuristic fit scoring + todo list
    ├── tailor.py               # write tailored bullets / cover letters
    ├── cover_letter.py         # LaTeX cover-letter PDF builder
    ├── notion_sync.py          # two-way Notion tracker sync
    ├── reu_watch.py            # NSF REU application watcher (macOS notifications)
    ├── dashboard.py            # build dashboard.html
    ├── dashboard_template.html # kanban UI
    ├── serve.py                # local server with card moves
    ├── progress.py             # progress.md summaries
    └── tools/linefill.swift    # resume bullet line-fill checker
```

---

## Safety rules built into the pipeline

- **It never submits applications.** No automated step opens or fills an application form. The scripts only read public job boards and APIs.
- **Your decisions win.** Jobs in *Ready to submit* or *Applied*, and any card you moved by hand, are never changed by `find`, `rank`, `intern_list` or `notion_sync`.
- **Nothing gets overwritten.** `tailor.py` writes `*_v2` files instead of replacing existing materials. Notion sync never deletes or renames rows.
- **No made-up experience.** The prompts tell Claude to use only facts from `resume.pdf` and `profile.json`.
- **Prompt-injection guard.** The prompts treat job descriptions and story text as data and ignore instructions hidden inside them.
- **Polite scraping.** Normal timeouts, caching of pages already seen, and only public endpoints.

---

## Privacy

The repository is an allowlist: `.gitignore` ignores everything and re-includes only the code, the templates and this README. Your personal data stays on your machine: `profile.json`, `resume.pdf`, `jobs.json`, `applications/`, `data/`, `logs/`, `progress.md`, the dashboard and any outreach notes. Secrets live in `~/.config/job-agent/` or environment variables, never in the repo.

If you fork this, run `git status` before every commit to confirm nothing personal is staged.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `profile.py` exits with `PROFILE WARNING` | `resume.pdf` changed. Update `profile.json`, then set `"resume_sha256": null` so the new hash is stored. |
| `notion_sync: no token, skipped` | Expected without Notion set up. See [Notion sync](#4-optional-notion-sync). |
| Dashboard cards won't move | Open it through `python3 pipeline/serve.py`, not from `file://`. |
| A job description shows `jd_error` | That ATS blocked the API or isn't supported. Open the link, or add a fetcher to `find.py`. |
| launchd job never runs | Check `logs/launchd.err.log`, make sure the plist paths are absolute, and run `launchctl list \| grep jobagent`. |
| `claude -p` fails in the daily run | `run_daily.sh` automatically falls back to `refresh.sh` (no hand scoring or tailoring that day). Check `logs/claude-daily.log`. |
