"""Build a one-page cover letter PDF matching the resume header style.

The header (name, location, phone, email, GitHub, LinkedIn) comes from profile.json.

Usage: python3 pipeline/cover_letter.py <job_folder> <company_slug> <letter.txt>

letter.txt layout: first line is the salutation, last line is the sign-off
("Sincerely,"), and paragraphs are separated by blank lines.
Outputs <job_folder>/cover_letter_<slug>.tex and <First>_<Last>_Cover_Letter.pdf (only one PDF is kept).
"""
import datetime, json, os, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE = json.load(open(os.path.join(ROOT, "profile.json")))
NAME = PROFILE["name"]
FILE_PREFIX = NAME.replace(" ", "_")


def _bare(url):
    return url.split("://", 1)[-1].removeprefix("www.").rstrip("/")


def contact_block(p):
    parts = [p["location"], p["phone"], r"\href{mailto:%s}{%s}" % (p["email"], p["email"])]
    links = [r"\href{%s}{%s}" % (p[k], _bare(p[k])) for k in ("github", "linkedin") if p.get(k)]
    return (r"{\Huge \scshape %s} \\ \vspace{3pt}" % NAME + "\n\\small " + " $|$ ".join(parts) +
            (" $|$\n" + " $|$ ".join(links) if links else "") + "\n")

HEADER = r"""\documentclass[letterpaper,11pt]{article}
\usepackage[empty]{fullpage}
\usepackage[hidelinks]{hyperref}
\usepackage[margin=1in]{geometry}
\ifdefined\pdfgentounicode \input{glyphtounicode}\pdfgentounicode=1 \fi
\setlength{\parindent}{0pt}
\setlength{\parskip}{9pt}
\begin{document}
\begin{center}
__CONTACT__
\end{center}
\vspace{6pt}
"""
HEADER = HEADER.replace("__CONTACT__\n", contact_block(PROFILE))


def esc(s):
    for a, b in [("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"),
                 ("#", r"\#"), ("_", r"\_"), ("{", r"\{"), ("}", r"\}")]:
        s = s.replace(a, b)
    return s.replace("’", "'")


def statement(folder, slug, paras):
    """--statement mode: first paragraph is a centered bold title, no date/salutation/sign-off."""
    tex = HEADER + r"\begin{center}\textbf{" + esc(paras[0]) + r"}\end{center}" + "\n\n" + \
        "\n\n".join(esc(p) for p in paras[1:]) + "\n\\end{document}\n"
    name = f"research_statement_{slug}"
    open(os.path.join(folder, name + ".tex"), "w").write(tex)
    subprocess.run(["tectonic", name + ".tex"], cwd=folder, check=True, capture_output=True)
    os.replace(os.path.join(folder, name + ".pdf"), os.path.join(folder, FILE_PREFIX + "_Research_Statement.pdf"))
    print("built", os.path.join(folder, FILE_PREFIX + "_Research_Statement.pdf"))


def main():
    folder, slug, src = sys.argv[1:4]
    paras = [p.strip().replace("\n", " ") for p in open(src).read().strip().split("\n\n")]
    if "--statement" in sys.argv:
        return statement(folder, slug, paras)
    date = datetime.date.today().strftime("%B %-d, %Y")
    body = [esc(date), esc(paras[0])] + [esc(p) for p in paras[1:-1]]
    tex = HEADER + "\n\n".join(body) + "\n\n" + esc(paras[-1]) + r" \\[18pt] " + NAME + "\n\\end{document}\n"
    name = f"cover_letter_{slug}"
    open(os.path.join(folder, name + ".tex"), "w").write(tex)
    subprocess.run(["tectonic", name + ".tex"], cwd=folder, check=True, capture_output=True)
    os.replace(os.path.join(folder, name + ".pdf"), os.path.join(folder, FILE_PREFIX + "_Cover_Letter.pdf"))
    print("built", os.path.join(folder, FILE_PREFIX + "_Cover_Letter.pdf"))


if __name__ == "__main__":
    main()
