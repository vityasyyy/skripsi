"""Report-only style, translationese, and structure audit for the thesis and deck.

The audit never fails a build. It prints counts and ``file:line`` locations for
banned claim phrases, translationese patterns, orphan subsections (a section
with only one subsection), Latin abbreviations in Indonesian prose, and double
spaces.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THESIS_FILES = [
    ROOT / "content/skripsi/main.tex",
    *sorted((ROOT / "content/skripsi/chapters").glob("*.tex")),
    *sorted((ROOT / "content/skripsi/lampiran").glob("*.tex")),
    *sorted((ROOT / "content/skripsi/diagrams").glob("*.tex")),
]
DECK_AND_DEFENSE_FILES = [
    ROOT / "presentation/skripsi/contents/slides.tex",
    ROOT / "presentation/skripsi/contents/script.md",
    ROOT / "docs/defense/defense-master-guide.md",
    ROOT / "docs/defense/qa.md",
    ROOT / "experiments/README.md",
]
FILES = [*THESIS_FILES, *DECK_AND_DEFENSE_FILES]
ALLOW_MARKER = "style-allow: proposal-history"

BANNED = [
    ("menolak hipotesis nol", re.compile(r"menolak\s+hipotesis\s+nol", re.IGNORECASE)),
    ("dua belas", re.compile(r"\bdua\s+belas\b", re.IGNORECASE)),
    ("kedua mode mencapai", re.compile(r"kedua\s+mode\s+mencapai", re.IGNORECASE)),
]
UNQUALIFIED_FASTER = re.compile(r"gitops\s+lebih\s+cepat", re.IGNORECASE)
NEGATED_FASTER = re.compile(r"(bukan|tidak)\s+bahwa\s+gitops\s+lebih\s+cepat", re.IGNORECASE)
QUALIFIERS = ("sinyal yang teramati", "selang pengamatan", "di bawah selang")

TRANSLATIONESE = [
    ("berbasis dorong/tarik", re.compile(r"berbasis\s+(dorong|tarik)", re.IGNORECASE)),
    ("tarik Git", re.compile(r"\btarik\s+Git\b", re.IGNORECASE)),
    ("tulis perbaikan", re.compile(r"tulis\s+perbaikan", re.IGNORECASE)),
    ("jeda batas waktu", re.compile(r"jeda\s+batas\s+waktu", re.IGNORECASE)),
    ("tersebut", re.compile(r"\btersebut\b", re.IGNORECASE)),
    ("hal ini", re.compile(r"\bhal\s+ini\b", re.IGNORECASE)),
    ("dengan demikian", re.compile(r"\bdengan\s+demikian\b", re.IGNORECASE)),
    ("sebagaimana", re.compile(r"\bsebagaimana\b", re.IGNORECASE)),
    ("adapun", re.compile(r"\badapun\b", re.IGNORECASE)),
    ("terdapat", re.compile(r"\bterdapat\b", re.IGNORECASE)),
    ("dikarenakan", re.compile(r"\bdikarenakan\b", re.IGNORECASE)),
    ("di mana / yang mana", re.compile(r"\b(di|yang)\s+mana\b", re.IGNORECASE)),
    ("merupakan", re.compile(r"\bmerupakan\b", re.IGNORECASE)),
    ("memiliki kemampuan", re.compile(r"memiliki\s+kemampuan", re.IGNORECASE)),
    ("dapat dilihat bahwa", re.compile(r"dapat\s+dilihat\s+bahwa", re.IGNORECASE)),
    (
        "melakukan pengujian/pengukuran",
        re.compile(r"melakukan\s+(pengujian|pengukuran|pengecekan)", re.IGNORECASE),
    ),
    ("pseudo-Indo: apparatus", re.compile(r"\bapparatus\b", re.IGNORECASE)),
    (
        "pseudo-Indo: kadence/atribusi/predikat/estimand",
        re.compile(r"\b(kadence|atribusi|predikat|estimand|penantian)\b", re.IGNORECASE),
    ),
    ("em-dash in prose", re.compile(r"—")),
]

LATIN = re.compile(r"\b(e\.g\.|i\.e\.|etc\.)")
DOUBLE_SPACE = re.compile(r" {2,}")
TEXTTT = re.compile(r"\\texttt\{[^{}]*\}")
BACKTICK = re.compile(r"`[^`]*`")
PATH = re.compile(r"\\(?:path|url|seqsplit)\{[^{}]*\}")
HEADING = re.compile(r"\\(chapter|section|subsection|subsubsection)(?:\[[^\]]*\])?\{")


def _strip_inline_code(line: str) -> str:
    previous = None
    current = line
    while previous != current:
        previous = current
        current = TEXTTT.sub("", current)
        current = PATH.sub("", current)
        current = BACKTICK.sub("", current)
    return current


def _iter_lines(path: Path) -> Iterator[tuple[int, str]]:
    try:
        text = path.read_text()
    except OSError as error:
        print(f"WARN: cannot read {path}: {error}", file=sys.stderr)
        return
    in_listing = False
    in_fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if "\\begin{lstlisting}" in line:
            in_listing = True
            continue
        if "\\end{lstlisting}" in line:
            in_listing = False
            continue
        if line.lstrip().startswith("```"):
            in_fenced = not in_fenced
            continue
        if in_listing or in_fenced:
            continue
        yield number, line


def _extract_braced(line: str, start: int) -> str:
    depth = 0
    for idx in range(start, len(line)):
        char = line[idx]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return line[start + 1 : idx]
    return line[start + 1 :]


def _check_orphan_headings_in_file(path: Path) -> list[tuple[Path, int, str]]:
    if path.suffix != ".tex" or not path.exists():
        return []
    orphans: list[tuple[Path, int, str]] = []
    current_chapter: tuple[int, str] | None = None
    chapter_subs: list[tuple[int, str]] = []
    current_sec: tuple[int, str] | None = None
    subs: list[tuple[int, str]] = []
    current_sub: tuple[int, str] | None = None
    subsubs: list[tuple[int, str]] = []

    def flush_sub() -> None:
        if current_sub is not None and len(subsubs) == 1:
            orphans.append(
                (
                    path,
                    subsubs[0][0],
                    f"orphan subsubsection '{subsubs[0][1]}' under '{current_sub[1]}'",
                )
            )

    def flush_sec() -> None:
        flush_sub()
        if current_sec is not None and len(subs) == 1:
            orphans.append(
                (
                    path,
                    subs[0][0],
                    f"orphan subsection '{subs[0][1]}' under '{current_sec[1]}'",
                )
            )

    def flush_chapter() -> None:
        flush_sec()
        if current_chapter is not None and len(chapter_subs) == 1:
            orphans.append(
                (
                    path,
                    chapter_subs[0][0],
                    f"orphan subsection '{chapter_subs[0][1]}' under '{current_chapter[1]}'",
                )
            )

    for number, line in _iter_lines(path):
        if line.lstrip().startswith("%"):
            continue
        match = HEADING.search(line)
        if not match:
            continue
        level = match.group(1)
        title = _extract_braced(line, match.end() - 1)
        if level == "chapter":
            flush_chapter()
            current_chapter = (number, title)
            chapter_subs = []
            current_sec = None
            subs = []
            current_sub = None
            subsubs = []
        elif level == "section":
            flush_sec()
            current_sec = (number, title)
            subs = []
            current_sub = None
            subsubs = []
        elif level == "subsection":
            flush_sub()
            if current_sec is None:
                chapter_subs.append((number, title))
            else:
                subs.append((number, title))
            current_sub = (number, title)
            subsubs = []
        elif level == "subsubsection":
            subsubs.append((number, title))
    flush_chapter()
    return orphans


def _check_orphan_headings(paths: list[Path]) -> list[tuple[Path, int, str]]:
    orphans: list[tuple[Path, int, str]] = []
    for path in paths:
        orphans.extend(_check_orphan_headings_in_file(path))
    return orphans


def _report(title: str, hits: list[tuple[Path, int, str]]) -> int:
    print(f"{title}: {len(hits)}")
    for path, number, detail in hits:
        print(f"  {path.relative_to(ROOT)}:{number}: {detail}")
    return len(hits)


def main() -> int:
    print("Thesis & deck style, translationese, and structure audit")
    print(f"Files: {len(FILES)}")
    banned: list[tuple[Path, int, str]] = []
    translationese: list[tuple[Path, int, str]] = []
    latin: list[tuple[Path, int, str]] = []
    double_spaces: list[tuple[Path, int, str]] = []
    for path in FILES:
        if not path.exists():
            continue
        in_english_abstract = False
        for number, line in _iter_lines(path):
            if "\\abstracteng" in line:
                in_english_abstract = True
            if "\\endabstracteng" in line:
                in_english_abstract = False
            if in_english_abstract or ALLOW_MARKER in line:
                continue
            if line.lstrip().startswith("%") or "keywords=" in line:
                continue
            body = _strip_inline_code(line).lstrip()
            raw_body = line.lstrip()
            for label, pattern in BANNED:
                if pattern.search(body):
                    banned.append((path, number, f"{label} -> {line.strip()[:100]}"))
            if (
                UNQUALIFIED_FASTER.search(body)
                and not NEGATED_FASTER.search(body)
                and not any(qualifier in body.lower() for qualifier in QUALIFIERS)
            ):
                banned.append(
                    (
                        path,
                        number,
                        f"GitOps lebih cepat tanpa kualifikasi -> {line.strip()[:80]}",
                    )
                )
            for label, pattern in TRANSLATIONESE:
                if pattern.search(body):
                    # Allow em-dash inside markdown table empty cells "| — |"
                    if label == "em-dash in prose" and re.fullmatch(
                        r"\|.*\|\s*—\s*\|", line.strip()
                    ):
                        continue
                    translationese.append((path, number, f"{label} -> {line.strip()[:100]}"))
            if LATIN.search(body):
                latin.append((path, number, line.strip()[:100]))
            if (
                "&" not in raw_body
                and "|" not in raw_body
                and not raw_body.startswith("\\")
                and DOUBLE_SPACE.search(raw_body)
            ):
                double_spaces.append((path, number, repr(raw_body[:100])))
    orphans = _check_orphan_headings(THESIS_FILES)
    total = 0
    total += _report("Banned phrases", banned)
    total += _report("Translationese / pseudo-Indonesian", translationese)
    total += _report("Orphan subsections", orphans)
    total += _report("Latin abbreviations in prose", latin)
    total += _report("Prose double spaces", double_spaces)
    print(f"Total findings: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
