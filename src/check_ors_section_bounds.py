#!/usr/bin/env python3
"""Independent check that no ORS section document's '## Full text' runs past its own section.

  python3 src/check_ors_section_bounds.py --check      every statutes/ors-*.md
  python3 src/check_ors_section_bounds.py --selftest   every rule, watched failing

WHY THIS EXISTS (#446, #449). `repo_lib.snapshot_slice` is called both by the generator that
writes a document and by `verify_provenance` that measures the document's coverage, so the
two agree by construction: a slice that runs on past its section is a document that runs on
past its section, and the provenance gate reports it as fully covered. 8,435 documents
carried a stub and 525 ended in the closing rule behind green gates (0 carried another section's
heading; measured by direct count at 50f77ca4b4; the issue's 3,641 / 9,755 / 1,052 were measured
at 6fe545cfb2).

This module does not call `snapshot_slice`. It reads only the committed DOCUMENTS and asks
three questions of each one's own text, with patterns of its own:

  1. does the text contain the heading of ANOTHER section that has its own document
     ('36.245 Something ...', not preceded by a citation word)?
  2. does it contain the bracket stub of a repealed or renumbered section
     ('171.020 [Repealed by ...]', also a list or a range of numbers)?
  3. does it END in the chapter page's closing rule (fifteen underscores) or in page furniture
     ('CHAPTER 6 [Reserved for expansion]')?

A rule of seventy-eight underscores, blanks inside a printed form, Legislative Counsel
notes, parenthesised subheadings and second prints of a section are NOT findings: whether
they belong to a section is a design choice the slicer makes, not a boundary error.
No network; a document whose '## Full text' block cannot be read is reported by name as
UNREADABLE and fails the run, never counted as clean (AGENTS.md: could not check is never
is not there).
"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from repo_lib import REPO_ROOT, Checks  # noqa: E402

FT_RE = re.compile(r"## Full text\n\n(.*?)\n\n## Provenance", re.S)
NUM = r"\d{1,3}[A-Z]?\.\d{3,4}"
# A heading opens with a capital, a quotation mark, a section sign or a digit, never a lowercase
# letter ('127.895 §5.01. Severability', '403.115 9-1-1 as primary emergency number', #446).
HEADING_RE = re.compile(rf"(?<![\w.])({NUM}) [^\sa-z]")
# A paragraph of a regenerated document that opens with a number: the page prints every section
# and stub as a paragraph of its own, so a foreign section's heading starts one.
PARA_HEADING_RE = re.compile(rf"(?:\A|\n\n)({NUM}) [^\sa-z]")
# A stub: a number (or a list or range of them), an optional '(Original)'/'(Reassigned)', then a
# bracket ('407.090 (Original) [Amended ...]', #446). With a period after the number
# ('540.550. [Renumbered ...]') it is a stub only where it opens a paragraph: inside a
# paragraph the same shape ends a sentence that cites a section before the history bracket
# ('... 42 C.F.R. 483.156. [1993 c.759 §16]'). The bracket of a stub opens on its text: the one a
# chapter page prints around an enrolled bill's deleted text opens on a space ('184.665. [ (1) ...').
STUB_RE = re.compile(
    rf"(?<![\w.])({NUM})(?:(?:,| to| and|, and) {NUM})*(?: \((?:Original|Reassigned)\))? \[(?!\s)")
PARA_STUB_RE = re.compile(
    rf"(?:\A|\n\n)({NUM})(?:(?:,| to| and|, and) {NUM})*\.?(?: \((?:Original|Reassigned)\))? \[(?!\s)")
FURNITURE_END_RE = re.compile(r"\[Reserved for expansion\]\s*$")
CITE_BEFORE_RE = re.compile(r"(?:\bORS|\band|\bto|\bor|\bsections?|,|\d)\s*$", re.I)
# Documents whose overrun carries a Legislative Counsel 'Note:' that exists in no other
# document: trimming them would delete verbatim session-law text, so they are left as they
# are and listed here (one 'ors-N.NNN' per line, '#' comments) until such notes have a home.
HELD_FILE = "ors-section-bounds-held.txt"
END_RULE_RE = re.compile(r"(?<!_)_{14,15}\s*$")


def _title_start(title: str) -> str:
    """The first two words of a section's title, folded, as its heading prints them."""
    return " ".join(re.sub(r"[“”]", '"', title).split()[:2])


def found(doc_id: str, full_text: str, section_ids, titles=None) -> set:
    """The overruns of one document as tokens: 'heading:N', 'stub:N', 'rule', 'furniture'. A
    held document tolerates the tokens recorded for it and no others."""
    """What is wrong with one document's text. `section_ids` is the set of section numbers
    (upper case, as in 'ors-36.110' -> '36.110') that have a document of their own. `titles`
    ({section: title}, optional) confirms an INLINE heading: a number inside a paragraph counts
    only when that section's own title follows it, because a printed table row ('497.102
    RESIDENT SENIOR HUNTING LICENSE $25.00') is not a heading. A heading that opens a paragraph
    needs no confirmation."""
    own = doc_id.replace("ors-", "").upper()
    flat = re.sub(r"\s+", " ", full_text.replace("\xa0", " ")).strip()
    out = set()

    def cited(m):
        return bool(CITE_BEFORE_RE.search(flat[max(0, m.start() - 12):m.start()]))

    def confirmed(m):
        if titles is None or m.group(1) not in titles:
            return True
        after = re.sub(r"^§\s*\d+\.\d+\.\s", "", flat[m.end() - 1:].lstrip())
        return after.startswith(_title_start(titles[m.group(1)]))

    heads = {m.group(1) for m in HEADING_RE.finditer(flat)
             if m.group(1) != own and m.group(1) in section_ids and not cited(m) and confirmed(m)}
    heads |= {m.group(1) for m in PARA_HEADING_RE.finditer(full_text.replace("\xa0", " "))
              if m.group(1) != own and m.group(1) in section_ids}
    out |= {"heading:" + h for h in heads}
    stubs = {m.group(1) for m in STUB_RE.finditer(flat) if m.group(1) != own and not cited(m)}
    stubs |= {m.group(1) for m in PARA_STUB_RE.finditer(full_text.replace("\xa0", " "))
              if m.group(1) != own}
    out |= {"stub:" + st for st in stubs}
    if END_RULE_RE.search(flat):
        out.add("rule")
    if FURNITURE_END_RE.search(flat):
        out.add("furniture")
    return out


def describe(tokens) -> list[str]:
    """`found`'s tokens as the sentences the gate prints."""
    def ids(kind):
        return sorted(t[len(kind) + 1:] for t in tokens if t.startswith(kind + ":"))
    out = []
    if ids("heading"):
        out.append("contains the heading of " + ", ".join(ids("heading")[:3]))
    if ids("stub"):
        out.append("contains the repealed/renumbered stub of " + ", ".join(ids("stub")[:3]))
    if "rule" in tokens:
        out.append("ends in the chapter page's closing rule")
    if "furniture" in tokens:
        out.append("ends in page furniture ('[Reserved for expansion]')")
    return out


def findings(doc_id: str, full_text: str, section_ids, titles=None) -> list[str]:
    """What is wrong with one document's text, as sentences (see `found`)."""
    return describe(found(doc_id, full_text, section_ids, titles))


# A section in force as a chapter page prints it: a body paragraph (five no-break spaces before
# it) that opens with the section's number and then a catchline. A stub ('171.020 [Repealed')
# opens with a bracket and a table row has no lead, so neither matches. This is a pattern of
# this module's own, as the document patterns above are: it does not call the slicer.
# (310.206 prints its number alone on a line, and its catchline on the next.)
PAGE_HEADING_RE = re.compile(
    rf"(?:^|\n)[ \t]*\xa0{{5}}[ \t]*({NUM})(?=[ \t\xa0\r\n])[ \t\xa0\r]*\n?[ \t\xa0\r]*(?!\((?:Original|Reassigned)\))([^\s\[a-z][^\n]*)")
ACT_LABEL_RE = re.compile(r"^§\s*\d+\.\d+\.\s")


def page_headings(root: Path) -> dict:
    """{section number: its printed catchline} for every section in force that a committed
    chapter snapshot prints, whether or not the section has a document. A section is as much
    another section as one that was published (#446: the overrun into 127.895, 403.115,
    310.206 and 430.624 was an overrun before those sections had documents of their own)."""
    out = {}
    for f in sorted((root / "_meta" / "snapshots").glob("ors-chapter-*.txt")):
        raw = f.read_text(encoding="utf-8", errors="replace")
        for m in PAGE_HEADING_RE.finditer(raw):
            out[m.group(1).upper()] = ACT_LABEL_RE.sub("", " ".join(m.group(2).split()))
    return out


def check(root: Path = REPO_ROOT) -> int:
    paths = sorted((root / "statutes").glob("ors-*.md"))
    page = page_headings(root)
    ids = {p.stem[4:].upper() for p in paths} | set(page)
    titles = dict(page)
    for p in paths:
        tm = re.search(r'^title: "(.*)"$', p.read_text(encoding="utf-8"), re.M)
        if tm:
            titles[p.stem[4:].upper()] = tm.group(1)
    bad, unreadable, held_seen = [], [], set()
    hf = root / "_meta" / HELD_FILE
    # 'ors-N.NNN token token ...': the overrun recorded when the document was held. A held
    # document tolerates those tokens and no others (review F3).
    held = {}
    if hf.exists():
        for ln in hf.read_text(encoding="utf-8").splitlines():
            if ln.strip() and not ln.startswith("#"):
                name, *toks = ln.split()
                held[name] = set(toks)
    for p in paths:
        m = FT_RE.search(p.read_text(encoding="utf-8"))
        if not m:
            unreadable.append(p.name)
            continue
        tokens = found(p.stem, m.group(1), ids, titles)
        if tokens and p.stem in held:
            held_seen.add(p.stem)
            new = tokens - held[p.stem]
            if new:
                bad.append((p.name, ["held, and now also: " + "; ".join(describe(new))
                                     + " (beyond what _meta/" + HELD_FILE + " records for it)"]))
        elif tokens:
            bad.append((p.name, describe(tokens)))
    for name, f in bad[:25]:
        print(f"FAIL {name}: " + "; ".join(f))
    for name in unreadable[:25]:
        print(f"UNREADABLE {name}: no '## Full text' block found; not checked")
    stale = sorted(set(held) - held_seen)
    for h in stale[:25]:
        print(f"STALE {h}: listed in _meta/{HELD_FILE} but not flagged (or no document); remove it")
    if bad or unreadable or stale:
        print(f"FAILED: {len(bad)} of {len(paths)} ORS section documents run past their own "
              f"section, {len(unreadable)} could not be read, {len(stale)} stale held entries -- run: "
              "python3 src/ingest_ors.py --from-snapshots")
        return 1
    print(f"OK: none of {len(paths)} ORS section documents contains another section's heading "
          f"or stub, or ends in the closing rule or page furniture ({len(held_seen)} held: "
          "their overrun carries a note found nowhere else).")
    return 0


def _selftest() -> int:
    ck = Checks()
    ids = {"9.100", "9.200", "36.110"}
    ck("a clean section passes", not findings("ors-9.100", "9.100 Real. Body. [1990 c.1]", ids))
    ck("another section's heading is found",
       any("heading of 9.200" in f for f in findings(
           "ors-9.100", "9.100 Real. Body. [1990 c.1] 9.200 Other. More.", ids)))
    ck("a heading with no document of its own is not a finding",
       not findings("ors-9.100", "9.100 Real. [1990 c.1] 9.300 Other. More.", ids))
    ck("a citation is not a heading",
       not findings("ors-9.100", "9.100 Real. See ORS 9.200 Other for more. [1]", ids))
    ck("a repealed stub is found",
       any("stub of 9.150" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] 9.150 [Repealed by 1991 c.2]", ids)))
    ck("a range stub is found",
       any("stub of 9.150" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] 9.150 to 9.160 [Repealed by 1991 c.2]", ids)))
    ck("a cited stub is not a finding",
       not findings("ors-9.100", "9.100 Real. See ORS 9.150 [Repealed by 1991 c.2] now. [1]", ids))
    ck("the closing rule at the end is found",
       any("closing rule" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] " + "_" * 15, ids)))
    ck("a rule inside a form is not a finding",
       not findings("ors-9.100", "9.100 Real. Name: " + "_" * 15 + " Relationship: x [1]", ids))
    ck("a heading whose catchline opens with a section sign is found (#446)",
       any("heading of 9.200" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] 9.200 §1.01. Other. More.", ids)))
    ck("a heading whose catchline opens with a digit is found (#446)",
       any("heading of 9.200" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] 9.200 9-1-1 as primary. More.", ids)))
    ck("a stub with an '(Original)' qualifier is found (#446)",
       any("stub of 9.150" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] 9.150 (Original) [Amended by 1975 c.2]", ids)))
    ck("a stub with a period after the number is found where it opens a paragraph (#446)",
       any("stub of 9.150" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1]\n\n9.150. [Renumbered 9.160 in 2017]", ids)))
    ck("...but not inside a paragraph, where '483.156. [1993 c.759 §16]' ends a sentence",
       not findings("ors-9.100", "9.100 Real. See 42 C.F.R. 9.150. [1990 c.1]", ids))
    ck("a bill's deleted text ('184.665. [ (1) Old. ]', a bracket that opens on a space) is not a stub",
       not findings("ors-9.100", "9.100 Real. [1990 c.1]\n\n9.150. [ (1) Old text. ]\n\n(2) New.", ids)
       and not findings("ors-9.100", "9.100 Real. [1990 c.1] 9.150 [ Old text. ]", ids))
    with tempfile.TemporaryDirectory() as d2:
        (Path(d2) / "_meta" / "snapshots").mkdir(parents=True)
        lead = " \xa0\xa0\xa0\xa0\xa0 "
        (Path(d2) / "_meta" / "snapshots" / "ors-chapter-9.txt").write_text(
            f"\n\n{lead}9.100 Real. Body.\n\n{lead}9.110 (Original) [Amended by 1975 c.2]\n\n"
            f"{lead}9.120 (Reassigned) [Renumbered]\n\n{lead}9.130\nSecond line catchline. B.\n\n"
            f"{lead}9.140 [Repealed by 1991 c.2]\n", encoding="utf-8")
        ck("a chapter page's in-force headings: a stub, even with '(Original)', is not one; a catchline "
           "on the line after its number is",
           sorted(page_headings(Path(d2))) == ["9.100", "9.130"])
    ck("a heading that opens a paragraph is found without any title to confirm it",
       any("heading of 9.200" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1]\n\n9.200 Other. More.", ids, {"9.200": "Different words"})))
    ck("a table row inside a paragraph is not a heading when the other section's title does not follow",
       not findings("ors-9.100", "9.100 Real. Fees: 9.200 RESIDENT SENIOR $5 - 9.200 ELK TAG $9 [1990 c.1]",
                    ids, {"9.200": "Hunting tags; restrictions"}))
    ck("...but is one when the other section's own title does follow its number",
       any("heading of 9.200" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] 9.200 Hunting tags; restrictions. More.", ids,
           {"9.200": "Hunting tags; restrictions"})))
    ck("a text that ends in '[Reserved for expansion]' furniture is found",
       any("furniture" in f for f in findings(
           "ors-9.100", "9.100 Real. [1990 c.1] CHAPTER 10 [Reserved for expansion]", ids)))
    ck("a seventy-eight underscore rule is a design choice, not a finding",
       not findings("ors-9.100", "9.100 Real. [1] " + "_" * 78, ids))
    # The gate over a throwaway tree: it fails on a planted violation and on an unreadable
    # document, and passes on a clean one.
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "statutes").mkdir()

        def doc(n, body):
            (root / "statutes" / f"ors-{n}.md").write_text(
                f"---\nid: ors-{n}\n---\n\n## Full text\n\n{body}\n\n## Provenance & change history\n")
        doc("9.100", "9.100 Real. Body. [1990 c.1]")
        doc("9.200", "9.200 Other. Body. [1990 c.2]")
        ck("a clean throwaway tree passes", check(root) == 0)
        doc("9.100", "9.100 Real. Body. [1990 c.1] 9.200 Other. Body. [1990 c.2]")
        ck("a planted overrun fails the gate", check(root) == 1)
        doc("9.100", "9.100 Real. Body. [1990 c.1]")
        (root / "statutes" / "ors-9.300.md").write_text("no full text block here\n")
        ck("an unreadable document fails the gate, it is not counted clean", check(root) == 1)
        # A HELD document (its overrun carries a Legislative Counsel note that exists nowhere
        # else) is reported, not failed; a held entry that is no longer flagged, or has no
        # document, fails so the list cannot rot.
        (root / "statutes" / "ors-9.300.md").unlink()
        doc("9.100", "9.100 Real. [1990 c.1] 9.150 [Repealed by 1991 c.2] Note: kept.")
        ck("an overrun fails the gate when not held", check(root) == 1)
        (root / "_meta").mkdir(exist_ok=True)
        (root / "_meta" / HELD_FILE).write_text("# why\nors-9.100 stub:9.150\n")
        ck("a held overrun does not fail the gate", check(root) == 0)
        # ... but only the overrun that was recorded when it was held: a held document that
        # now also holds another section's heading, or a new stub, fails (review F3).
        doc("9.200", "9.200 Other. Body. [1990 c.2]")
        doc("9.100", "9.100 Real. [1990 c.1] 9.150 [Repealed by 1991 c.2] Note: kept.\n\n9.200 Other. Body. [1990 c.2]")
        ck("a held document that gains another section's heading fails the gate", check(root) == 1)
        doc("9.100", "9.100 Real. [1990 c.1] 9.150 [Repealed by 1991 c.2] 9.160 [Repealed by 1991 c.3] Note: kept.")
        ck("a held document that gains another stub fails the gate", check(root) == 1)
        (root / "_meta" / HELD_FILE).write_text("# why\nors-9.100\n")
        doc("9.100", "9.100 Real. [1990 c.1] 9.150 [Repealed by 1991 c.2] Note: kept.")
        ck("a held entry that records nothing tolerates nothing", check(root) == 1)
        (root / "_meta" / HELD_FILE).write_text("# why\nors-9.100 stub:9.150\n")
        (root / "statutes" / "ors-9.200.md").unlink()
        doc("9.100", "9.100 Real. Body. [1990 c.1]")
        ck("a held entry that is no longer flagged fails the gate", check(root) == 1)
        (root / "_meta" / HELD_FILE).write_text("ors-9.999\n")
        ck("a held entry with no document fails the gate", check(root) == 1)
        # An overrun into a section that has NO document of its own is still an overrun: the
        # chapter page prints the heading, whether or not anyone published the section (#446
        # named 127.892, 403.110, 310.204 and 430.620 before the sections they ran into had
        # documents; #448 published them). Fixtures built from the real snapshot text.
        import shutil
        from repo_lib import ors_section_paragraphs
        snaps = REPO_ROOT / "_meta" / "snapshots"
        (root / "_meta" / "snapshots").mkdir(parents=True, exist_ok=True)
        (root / "_meta" / HELD_FILE).unlink()
        for p in (root / "statutes").glob("ors-*.md"):
            p.unlink()
        for own, foreign, ch in (("127.892", ("127.895", "127.897"), "127"),
                                 ("403.110", ("403.115",), "403"),
                                 ("310.204", ("310.206", "310.208"), "310"),
                                 ("430.620", ("430.624",), "430")):
            shutil.copy(snaps / f"ors-chapter-{ch}.txt", root / "_meta" / "snapshots")
            raw = (snaps / f"ors-chapter-{ch}.txt").read_text(encoding="utf-8", errors="replace")
            overrun = "\n\n".join("\n\n".join(ors_section_paragraphs(x, raw)) for x in (own,) + foreign)
            doc(own, overrun)
            ck(f"{own} that runs into {', '.join(foreign)} (no document of their own) fails the gate",
               check(root) == 1)
            (root / "statutes" / f"ors-{own}.md").unlink()
            doc(own, "\n\n".join(ors_section_paragraphs(own, raw)))
            ck(f"{own} cut at its own bracket passes", check(root) == 0)
            (root / "statutes" / f"ors-{own}.md").unlink()
    return ck.report("check-ors-section-bounds selftest")


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    if "--check" in sys.argv[1:]:
        sys.exit(check())
    print("usage: check_ors_section_bounds.py --check | --selftest")
    sys.exit(2)
