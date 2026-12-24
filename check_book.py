"""Checks the book source, the rendered site and, with --pdf, the built PDF.

Usage:
    python check_book.py
    python check_book.py --pdf _book/Thinking-in-R.pdf

Prints one line per finding. Exits 1 if there is a FAIL, 0 otherwise.
"""
import argparse
import glob
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Element used early -> chapter that introduces it and the section to point to.
# An earlier chapter may use it if it links to that section.
INTRODUCED = {
    "|>": (15, "sec-pipes-and-composition"),
}

# Packages that come with R or with a listed package, and names in example code.
NOT_TO_INSTALL = {
    "base", "compiler", "datasets", "graphics", "grDevices", "grid", "methods",
    "parallel", "splines", "stats", "stats4", "tools", "utils",
    "DBI", "scales",
    "arma", "std", "Rcpp11", "mypackage",
}

# From these chapters on, packages are named where they are used.
PACKAGES_NAMED_IN_TEXT_FROM = 28

TIDYVERSE = set(
    "broom conflicted cli dbplyr dplyr dtplyr forcats ggplot2 googledrive "
    "googlesheets4 haven hms httr jsonlite lubridate magrittr modelr pillar "
    "purrr ragg readr readxl reprex rlang rstudioapi rvest stringr tibble "
    "tidyr xml2 tidyverse".split()
)

BRITISH = re.compile(
    r"\b(?:\w*(?:analys|catalys|paralys)(?:e|ed|es|ing)|"
    r"(?:behavi|col|fav|flav|hon|hum|lab|neighb|rum|harb)our\w*|"
    r"(?:cancel|model|signal|label|travel|level|channel|tunnel)l(?:ed|ing)|"
    r"(?:recogn|summar|organ|general|special|optim|minim|maxim|normal|"
    r"initial|visual|formal|serial|parallel|vector|memo|real|util|custom|"
    r"character|emphas|standard|categor|priorit)is(?:e|ed|es|ing|ation)|"
    r"cent(?:re|red|res)|theatre|defence|offence|programme|catalogue|grey|"
    r"whilst|artefacts?|judgement|fulfil|sceptic\w*)\b",
    re.I,
)
# "analyses" is also the American plural noun.
SPELLING_OK = {"analyses"}

FENCE = re.compile(r"^(\s*)(`{3,})(.*)$")
OVERRUN_NOTE, OVERRUN_FAIL = 3, 10  # points past the text block


class Report:
    def __init__(self):
        self.failed = 0

    def add(self, level, where, text):
        self.failed += level == "FAIL"
        print(f"{level}  {where}  {text}")


def chapter_number(path):
    m = re.match(r"ch(\d+)", path.name)
    return int(m[1]) if m else None


def split_source(path):
    """Return prose lines [(n, text)] and code blocks [(n, info, code)]."""
    prose, blocks = [], []
    fence = info = start = None
    code = []
    for n, line in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        m = FENCE.match(line)
        if fence is None:
            if m:
                fence, info, start, code = m[2], m[3].strip(), n, []
            else:
                prose.append((n, line))
        elif m and len(m[2]) >= len(fence) and not m[3].strip():
            blocks.append((start, info, "\n".join(code)))
            fence = None
        else:
            code.append(line)
    if fence is not None:
        blocks.append((start, info, "\n".join(code)))
    return prose, blocks


def plain(text):
    """Prose without inline code, links, labels and HTML tags."""
    for pattern in (r"`[^`]*`", r"\]\([^)]*\)", r"<[^>]+>", r"\{[^}]*\}", r"https?://\S+"):
        text = re.sub(pattern, " ", text)
    return text


def is_r(info):
    return bool(re.match(r"(\{r[\s,}]|r$)", info))


def check_packages(report, sources):
    index = next(s for p, *s in sources if p.name == "index.qmd")
    listed = set(TIDYVERSE)
    for _, _, code in index[1]:
        if "install.packages" in code:
            listed |= set(re.findall(r'"([\w.]+)"', code))
    use = re.compile(r"(?:library|require|requireNamespace)\(\"?([A-Za-z][\w.]*)|\b([A-Za-z][\w.]+):::?\w")
    for path, _, blocks in sources:
        number = chapter_number(path)
        if number is None or number >= PACKAGES_NAMED_IN_TEXT_FROM:
            continue
        seen = set()
        for start, info, code in blocks:
            if not is_r(info) or re.search(r"#\|\s*(include|echo):\s*false", code):
                continue
            for line in code.splitlines():
                for m in use.finditer(line.split("#")[0]):
                    pkg = m[1] or m[2]
                    if pkg not in listed | NOT_TO_INSTALL | seen:
                        seen.add(pkg)
                        report.add("FAIL", f"{path.name}:{start}", f"package '{pkg}' is not on the start page")


def check_r_blocks(report, sources):
    """Every block labelled as R must parse as R."""
    with tempfile.TemporaryDirectory() as tmp:
        where = {}
        for path, _, blocks in sources:
            for start, info, code in blocks:
                if is_r(info):
                    name = f"{len(where):05d}.R"
                    Path(tmp, name).write_text(code + "\n", encoding="utf8")
                    where[name] = (f"{path.name}:{start}", code)
        script = Path(tmp, "parse_all.r")
        script.write_text(
            "d <- commandArgs(TRUE)[1]\n"
            "for (f in list.files(d, '[.]R$')) {\n"
            "  e <- tryCatch({parse(file.path(d, f), encoding = 'UTF-8'); NULL}, error = conditionMessage)\n"
            "  if (!is.null(e)) cat(f, gsub('[\\r\\n]+', ' ', e), sep = '\\t', fill = FALSE)\n"
            "  if (!is.null(e)) cat('\\n')\n"
            "}\ncat('done\\n')\n",
            encoding="utf8",
        )
        run = subprocess.run(["Rscript", "--vanilla", str(script), tmp], capture_output=True, text=True, encoding="utf8", errors="replace")
        if "done" not in run.stdout:
            report.add("FAIL", "Rscript", "parse check did not finish: " + run.stderr.strip()[:200])
        for line in run.stdout.splitlines():
            if "\t" in line:
                name, message = line.split("\t", 1)
                place, code = where[name]
                if not re.search(r"#\|\s*error:\s*true", code):
                    message = re.sub(r"^.*?\.R:", "line ", message)
                    report.add("FAIL", place, "labelled as R but does not parse: " + message[:110])


def check_wording(report, sources):
    for path, prose, blocks in sources:
        for n, line in prose:
            for m in BRITISH.finditer(plain(line)):
                if m[0].lower() not in SPELLING_OK:
                    report.add("FAIL", f"{path.name}:{n}", f"British spelling '{m[0]}'")
        for n, line in prose + [(s, c) for s, _, c in blocks]:
            if "\u2014" in line:
                report.add("FAIL", f"{path.name}:{n}", "em-dash")
    for path in sorted((ROOT / "images").glob("*.svg")):
        text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf8"), flags=re.S)
        if re.search("\u2014|&#8212;|&#x2014;|&mdash;", text, re.I):
            report.add("FAIL", path.name, "em-dash in the figure")


def check_introduced(report, sources):
    for path, prose, blocks in sources:
        number = chapter_number(path)
        if number is None:
            continue
        text = "\n".join(line for _, line in prose)
        for term, (chapter, section) in INTRODUCED.items():
            if number >= chapter or f"@{section}" in text:
                continue
            uses = [s for s, _, code in blocks if term in code] + [n for n, line in prose if term in line]
            if uses:
                report.add("FAIL", f"{path.name}:{min(uses)}", f"'{term}' used before chapter {chapter}, without a link to @{section}")


def check_references(report, sources):
    defined, used = {}, []
    kinds = r"(?:sec|fig|tbl|eq|lst)-[\w-]+"
    for path, prose, blocks in sources:
        labels = [(n, m) for n, line in prose for m in re.findall(rf"\{{#({kinds})", line)]
        labels += [(s, m) for s, _, code in blocks for m in re.findall(rf"#\|\s*label:\s*({kinds})", code)]
        for n, label in labels:
            if label in defined:
                report.add("FAIL", f"{path.name}:{n}", f"label {label} also defined in {defined[label]}")
            defined[label] = f"{path.name}:{n}"
        for n, line in prose:
            used += [(f"{path.name}:{n}", m) for m in re.findall(rf"@({kinds})", re.sub(r"`[^`]*`", "", line))]
    for place, label in used:
        if label not in defined:
            report.add("FAIL", place, f"@{label} is not defined")


def check_site(report, sources):
    for path, *_ in sources:
        page = ROOT / "docs" / path.relative_to(ROOT).with_suffix(".html")
        if not page.exists():
            report.add("FAIL", path.name, "no rendered page in docs/")
        elif "?@" in page.read_text(encoding="utf8"):
            report.add("FAIL", page.name, "unresolved reference on the rendered page")


def find_poppler():
    pattern = str(Path.home() / "AppData/Local/Microsoft/WinGet/Packages/*Poppler*/*/Library/bin/pdftotext.exe")
    for exe in [shutil.which("pdftotext"), *glob.glob(pattern)]:
        if exe:
            run = subprocess.run([exe, "-h"], capture_output=True, text=True, errors="replace")
            if "-bbox-layout" in run.stdout + run.stderr:
                return exe
    return None


def check_pdf(report, sources, pdf):
    pdf = Path(pdf).resolve()
    if not pdf.exists():
        report.add("FAIL", str(pdf), "file not found")
        return
    newer = [p.name for p, *_ in sources if p.stat().st_mtime > pdf.stat().st_mtime]
    if newer:
        report.add("FAIL", pdf.name, f"older than {len(newer)} source files, e.g. {newer[0]}")
    exe = find_poppler()
    if exe is None:
        report.add("FAIL", "pdftotext", "no Poppler version with -bbox-layout found")
        return
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "layout.html")
        subprocess.run([exe, "-bbox-layout", str(pdf), str(out)], check=True, capture_output=True)
        pages = out.read_text(encoding="utf8", errors="replace").split("<page ")[1:]
    for number, page in enumerate(pages, 1):
        width = float(re.search(r'width="([\d.]+)"', page)[1])
        # Two-sided layout: outer margin 0.5 in, inner margin 0.75 in.
        limit = width - (36 if number % 2 else 54)
        for m in re.finditer(r'<line [^>]*xMax="([\d.]+)"[^>]*>(.*?)</line>', page, re.S):
            text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m[2])).split())
            over = float(m[1]) - limit
            if over > OVERRUN_NOTE:
                level = "FAIL" if over > OVERRUN_FAIL else "note"
                report.add(level, f"PDF p. {number}", f"{over:.0f} pt into the margin: {text[:60]}")
            if "to be assigned" in text:
                report.add("FAIL", f"PDF p. {number}", text)
            if "??" in text or "?@" in text:
                report.add("FAIL", f"PDF p. {number}", f"unresolved reference: {text[:60]}")
    print(f"PDF: {len(pages)} pages")


def main():
    sys.stdout.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf")
    args = parser.parse_args()

    config = (ROOT / "_quarto.yml").read_text(encoding="utf8")
    files = re.findall(r"^\s*-\s+([\w/-]+\.qmd)\s*$", config, re.M)
    sources = [(ROOT / f, *split_source(ROOT / f)) for f in files]

    report = Report()
    for check in (check_packages, check_r_blocks, check_wording, check_introduced, check_references, check_site):
        check(report, sources)
    if args.pdf:
        check_pdf(report, sources, args.pdf)
    print(f"{len(files)} files checked, {report.failed} to fix")
    sys.exit(report.failed > 0)


if __name__ == "__main__":
    main()
