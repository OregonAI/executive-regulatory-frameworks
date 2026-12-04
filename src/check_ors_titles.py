#!/usr/bin/env python3
"""Independent check that no ORS section document's `title` stops short of the catchline its
own text prints (#447).

  python3 src/check_ors_titles.py --check      every statutes/ors-*.md
  python3 src/check_ors_titles.py --selftest   every rule, watched failing

WHY THIS EXISTS. `ingest_ors.anchor_ok` compares a catalog title with the catchline the slice
prints and tolerates a title that is a prefix of it ("`catalog_ors.py`'s TOC parser truncates a
title at 160 characters ... a title cut short there must not be refused"), and the catalog's own
check (`backfill_ors_titles.py --check`) compares the catalog with a re-parse of the same table
of contents, so a title the parser cut ('Definitions for', 'ORS', 'Violation of ORS 707.005 or')
agrees with itself everywhere. 230 of them reached the catalog and 44 were still there when this
was written. Neither check can see a title that is a strict prefix of the catchline printed in
the document's own text; this one reads that and nothing else. No network, no slicer, no
catalog.

The catchline is the text between the document's own number and the first period that is
followed by whitespace (a closing quotation mark may sit between). A title longer than that, or
different from it, is not this check's business (`anchor_ok` and #286 own that); only a title
that is a STRICT prefix of the catchline fails, after folding curly quotes and whitespace.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from repo_lib import REPO_ROOT, Checks  # noqa: E402

FT_RE = re.compile(r"## Full text\n\n(.*?)\n\n## ", re.S)
TITLE_RE = re.compile(r'^title: "(.*)"$', re.M)
CATCHLINE_END_RE = re.compile(r"\.[”’\"']*(?:\s|$)")
_FOLD = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


def _fold(s: str) -> str:
    return re.sub(r"\s+", " ", s.translate(_FOLD)).strip()


def printed_catchline(doc_id: str, full_text: str) -> str:
    """The catchline the document's own text prints, '' when the text does not open with the
    document's own number."""
    own = doc_id.replace("ors-", "").upper()
    flat = re.sub(r"\s+", " ", full_text.replace("\xa0", " ")).strip()
    if not flat.upper().startswith(own + " "):
        return ""
    body = flat[len(own):].lstrip()
    # The Death with Dignity Act prints its own section label first ('§1.01. Definitions.').
    label = re.match(r"§\s*\d+\.\d+\.\s", body)
    if label:
        body = body[label.end():]
    m = CATCHLINE_END_RE.search(body)
    return body[:m.start()] if m else body


def finding(doc_id: str, title: str, full_text: str) -> str:
    """'' when the title is not a strict prefix of the printed catchline."""
    catchline = _fold(printed_catchline(doc_id, full_text))
    t = _fold(title.replace("\\\\", "\\"))
    if t and catchline.startswith(t) and len(catchline) > len(t):
        return f"title {title!r} stops short of the printed catchline {catchline!r}"
    return ""


def check(root: Path = REPO_ROOT) -> int:
    paths = sorted((root / "statutes").glob("ors-*.md"))
    bad, unreadable = [], []
    for p in paths:
        text = p.read_text(encoding="utf-8")
        ft, tm = FT_RE.search(text), TITLE_RE.search(text)
        if not ft or not tm:
            unreadable.append(p.name)
            continue
        f = finding(p.stem, tm.group(1), ft.group(1))
        if f:
            bad.append((p.name, f))
    for name, f in bad[:25]:
        print(f"FAIL {name}: {f}")
    for name in unreadable[:25]:
        print(f"UNREADABLE {name}: no title or no '## Full text' block; not checked")
    if bad or unreadable:
        print(f"FAILED: {len(bad)} of {len(paths)} ORS section titles stop short of their own "
              f"printed catchline, {len(unreadable)} could not be read -- run: "
              "python3 src/backfill_ors_titles.py")
        return 1
    print(f"OK: none of {len(paths)} ORS section titles stops short of the catchline its own text prints.")
    return 0


def _selftest() -> int:
    ck = Checks()
    ft = "9.100 Definitions for ORS 9.100 to 9.120. As used in ORS 9.100 to 9.120: (1) x. [1990 c.1]"
    ck("a title cut where a section number begins is found",
       "stops short" in finding("ors-9.100", "Definitions for", ft))
    ck("a title cut at 'ORS' is found", "stops short" in finding("ors-9.100", "Definitions for ORS", ft))
    ck("the whole catchline passes", not finding("ors-9.100", "Definitions for ORS 9.100 to 9.120", ft))
    ck("curly quotes and whitespace are folded",
       not finding("ors-9.100", "\u201cPerson\u201d  defined", '9.100 "Person"\n defined. Body. [1]'))
    ck("a title longer than the catchline is not this check's business",
       not finding("ors-9.100", "Rule 601. General rule", "9.100 Rule 601. General rule of competency. Body."))
    ck("a title that differs from the catchline is not this check's business (anchor_ok's)",
       not finding("ors-9.100", "Something else", ft))
    ck("a closing quotation mark may follow the period that ends the catchline",
       not finding("ors-9.100", "“Hospital facility” defined", "9.100 “Hospital facility” defined. Body"))
    ck("a text that does not open with its own number has no catchline and is not a finding",
       not finding("ors-9.100", "Definitions for", "9.200 Definitions for ORS 9.100 to 9.120. x"))
    ck("the Act's own section label is not part of the catchline",
       "stops short" in finding("ors-127.800", "Definitions", "127.800 §1.01. Definitions (Written Request). The words"))
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "statutes").mkdir()

        def doc(n, title, body):
            (root / "statutes" / f"ors-{n}.md").write_text(
                f'---\nid: ors-{n}\ntitle: "{title}"\n---\n\n## Full text\n\n{body}\n\n'
                "## Provenance & change history\n")
        doc("9.100", "Definitions for ORS 9.100 to 9.120", ft)
        ck("a clean throwaway tree passes", check(root) == 0)
        doc("9.100", "Definitions for", ft)
        ck("a planted cut title fails the gate", check(root) == 1)
        doc("9.100", "Definitions for ORS 9.100 to 9.120", ft)
        (root / "statutes" / "ors-9.300.md").write_text("no title, no full text\n")
        ck("an unreadable document fails the gate, it is not counted clean", check(root) == 1)
    return ck.report("check-ors-titles selftest")


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    if "--check" in sys.argv[1:]:
        sys.exit(check())
    print("usage: check_ors_titles.py --check | --selftest")
    sys.exit(2)
