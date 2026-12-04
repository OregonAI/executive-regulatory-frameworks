#!/usr/bin/env python3
"""Whole-chapter ORS ingestion pipeline (full-text-first, HC-1 safe).

  python3 src/ingest_ors.py 183 [184 ...]
  python3 src/ingest_ors.py --from-snapshots [chapter ...]   OFFLINE: re-derive from committed snapshots

Per chapter: fetch the chapter HTML -> snapshot ors-chapter-<ch>.html/.txt ->
for every section in _meta/catalog/ors.yml: slice its text via
repo_lib.snapshot_slice (the same function verify_provenance uses) and emit a
full-text document. Sections whose slice is missing/tiny or fails a
title-anchoring sanity check are SKIPPED and marked not_sliceable in the
catalog (renumbered/repealed/TOC-noise entries) — nothing is ever fabricated.
Also updates the catalog, the ors source group, statutes/_index.md, and prints
a terse per-chapter summary."""
import re
from collections import Counter
import sys
import tempfile
from datetime import date
from pathlib import Path

import yaml

from html_to_text import html_to_text
from ingest_lib import ORS_CONVERSION_NOTES, fetch
from repo_lib import (REPO_ROOT, SNAPSHOT_DIR, content_hash, hash_snapshot,
                      normalize_ws, ors_paragraphs, ors_print_kind, snapshot_slice, snapshot_slice_paragraphs,
                      snapshot_text, ws_only, lost_notes)

CATALOG = REPO_ROOT / "_meta/catalog/ors.yml"
GROUP = REPO_ROOT / "_meta/sources/ors.yml"
OUT = REPO_ROOT / "statutes"
TODAY = date.today().isoformat()
EDITION = "2025 Edition"

CHAPTER_TITLES = {}  # filled from catalog


# ORS itself delimits a section's catchline: every section is printed as
# "NUMBER CATCHLINE. body...", the catchline running from right after the number to the
# period that ends it (a closing quote may sit between the period and the following
# whitespace, e.g. `indorsement "not a true bill." (1) When...`).
_CATCHLINE_END_RE = re.compile(r"\.[”’\"']*(?:\s|$)")


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z]+", s.lower())


# Measured, not guessed: searching every currently-ingested section (37,534) for
# _CATCHLINE_END_RE's ending period past the section number, the longest real ORS
# catchline is 372 characters (656.245) and every single section finds its period within
# that -- none needed the search widened past 3000 characters to find one at all. 600 is
# that measured ceiling (372) plus a bit better than 1.6x headroom, not an arbitrary round
# number. If some future section's catchline still runs past this window,
# _CATCHLINE_END_RE finds no period inside it and _catchline_words silently falls back to
# treating the whole 600-character window as the catchline -- comparing the catalog title
# against catchline words plus a slice of body prose, which can only make anchor_ok MORE
# likely to refuse a genuine match (never less: extra body words can only break the
# position-by-position comparison, not manufacture a false agreement), so the failure
# mode this window's exhaustion produces is a false refusal caught by
# _proof_real_anchors_still_pass's spread of real rows, not a false admission.
_CATCHLINE_WINDOW = 600


# The Death with Dignity Act prints its own section label before each catchline.
_ACT_LABEL_RE = re.compile(r"\s*§\s*\d+\.\d+\.\s")


def _catchline_words(slice_text: str, sec: str) -> list[str]:
    body = slice_text[len(sec):len(sec) + _CATCHLINE_WINDOW]
    label = _ACT_LABEL_RE.match(body)
    if label:
        body = body[label.end():]
    m = _CATCHLINE_END_RE.search(body)
    return _words(body[:m.start()] if m else body)


def has_body(slice_text: str, sec: str) -> bool:
    """True when the slice is a section and not a bare heading. The slicer already starts a
    slice at a body paragraph that opens with this section's number (`snapshot_slice`), so
    the one thing left to refuse is a heading with nothing under it: ORS's own catchline
    terminator after the number, then text after it. LENGTH IS NOT EVIDENCE. This once took
    any slice of 120 characters or more as a section and refused every shorter one ('Short
    title.' sections, #448) and a long run of words was accepted with no catchline at all."""
    if not slice_text.startswith(sec):
        return False
    rest = slice_text[len(sec):]
    label = _ACT_LABEL_RE.match(rest)
    if label:
        rest = rest[label.end():]
    m = _CATCHLINE_END_RE.search(rest)
    return bool(m and rest[m.end():].strip())


def anchor_ok(slice_text: str, sec: str, title: str) -> bool:
    """Anchoring evidence: the slice must start with the section number, and the
    catalog title must agree, WORD FOR WORD IN ORDER FROM THE FRONT, with the text ORS
    itself prints as this section's own catchline -- not merely share a word with it
    (#201). A slice that begins with the wrong sentence is refused even when that
    sentence later happens to use one of the title's words, because this checks
    POSITION -- the one thing ORS's own convention (number, catchline, period, body)
    gives us to check against -- rather than vocabulary. A bag-of-words check has no
    such anchor: for a short catchline ("Purpose", "Definitions", "Scope") almost any
    single shared word clears it, which is the defect this replaces.

    A per-word mismatch is tolerated as a one-sided prefix at ANY position
    (`inspection` vs. `inspections`), not only the last -- a plural, or a truncated
    word, means the same thing wherever it falls in the catchline, and gating the
    tolerance to the final word only (an earlier version of this function did) refused
    correctly-anchored sections over nothing but that position, which is exactly the
    "silent gap" #201 itself warned a stricter rule must not trade a wrong answer for.
    Comparison then runs only through the SHORTER of the two word lists, because
    `catalog_ors.py`'s TOC parser truncates a title at 160 characters (sometimes
    mid-word), and a title cut short there must not be refused for lacking words the
    cut removed.

    Neither tolerance is a proof that every divergence beyond it is harmless --
    measured against every currently-ingested section (37,534, against the committed
    chapter snapshots), 21 titles diverged from their own printed catchline in ways
    this function still correctly refuses, catalogued in full at
    OregonAI/executive-regulatory-frameworks#286: a word missing from the catalog
    title that the printed catchline carries, words reordered, a catalog title itself
    shorter than the real catchline it truncated nothing from, and two `catalog_ors.py`
    parser bugs (a bare TOC heading fragment captured in place of the real catchline;
    an in-catchline "ORS N.NNN to N.NNN" cross-reference mistaken for a TOC-entry
    boundary, truncating the entry that names it). 18 of the 21 are now corrected by
    hand in `_meta/catalog/ors.yml` (`src/backfill_ors_286_titles.py`, run once) --
    verified against the section's own printed catchline exactly as this function
    checks it, not tuned away here. THREE are left AS-IS, all for the same reason: the
    catalog title is already correct and the printed SOURCE carries the defect --
    341.305's catalog title reads "tax levy" against the chapter-341 snapshot's own
    typo ("tex levy"); 315.123 and 470.540 read "recordkeeping"/"timetable" against a
    mid-word hyphen the source's own line-wrapped PDF-to-text extraction introduced
    ("record- keeping"/"time- table") where that same chapter's TOC prints the word
    cleanly. A fact about the source, never laundered into the catalog to make this
    check pass (CONTEXT.md's Access-failure/Upstream-drift split). A missing word, a
    reorder, or a genuinely different word at a shared position is never a one-sided
    prefix of the other, so none of these were ever let through by the tolerance
    above -- only inflection and truncation are.
    """
    if not slice_text.startswith(sec):
        return False
    title_words = _words(title)
    if not title_words:
        return False
    catchline_words = _catchline_words(slice_text, sec)
    n = min(len(title_words), len(catchline_words))
    if n == 0:
        return False
    for i in range(n):
        a, b = title_words[i], catchline_words[i]
        if a == b:
            continue
        if a and b and (a.startswith(b) or b.startswith(a)):
            continue
        return False
    return True


# LEGAL STATUS - NOT-A-RULE: an ORS section, not an OAR rule. ADR 0006 gives a RULE's legal
# status one writer, the Oregon Bulletin, which does not publish statutes -- a section's
# repeal is recorded in `_meta/catalog/ors-disposition.yml` from the chapter's own brackets.
# The `status: current` in the template below is this pipeline's, not that one's.
def doc_body(sec, title, ch, ch_title, snap_id, sha, url, slice_text, retrieved=None):
    """`slice_text` is `snapshot_slice_paragraphs`' text: the publisher's paragraphs, a blank
    line between them. `retrieved` is the date the chapter snapshot was fetched (default
    today, for a document made from a page fetched today)."""
    ft = slice_text
    retrieved = retrieved or TODAY
    # The three platform fields must lead the frontmatter and match every other document in
    # the corpus; they were added by the multi-corpus work after this template was written,
    # so docs generated here silently lacked them.
    return f"""---
schema_version: 1
corpus: "executive-regulatory-frameworks"
jurisdiction: "oregon"
id: ors-{sec.lower()}
title: "{title.replace(chr(34), chr(39))}"
doc_type: statute
citation: "ORS {sec}"
authority_level: statute
issuing_body: "Oregon Legislative Assembly; published by the Legislative Counsel Committee"
agency: statewide
legal_authority: []
source_url: "{url}"
source_format: html
retrieved: "{retrieved}"
source_sha256: "{sha}"
snapshot_id: {snap_id}
effective_date: null
last_reviewed: null
source_version: "{EDITION}"
status: current
supersedes: null
content_mode: verbatim
conversion_notes: "{ORS_CONVERSION_NOTES}"
last_verified: ""
verified_by: ""
maintainer: "@morficflux"
relationships:
  implements: []
  implemented_by: []
  references_external: []
  related: []
  supersedes: []
tags: ["ors", "chapter-{ch.lower()}"]
---

> **NON-AUTHORITATIVE — AI-friendly reference only.** The official ORS text is the printed
> published copy of the Oregon Revised Statutes. Verify against the official source:
> <{url}> (retrieved {retrieved}, {EDITION}).

# {title} (ORS {sec})

## At a glance

ORS {sec} — {title}. Chapter {ch} ({ch_title}), {EDITION}.

## Full text

{ft}

## Provenance & change history

- Source: <{url}> · retrieved {retrieved} · sha256 `{sha}`
  (chapter snapshot `_meta/snapshots/{snap_id}.html`)
- See [CHANGELOG](./CHANGELOG.md).
"""


_FT_BLOCK_RE = re.compile(r"(## Full text\n\n)(.*?)(\n\n## )", re.S)
_CONVERSION_NOTES_RE = re.compile(r"^conversion_notes: .*(?:\n[ \t]+\S.*)*$", re.M)


def _no_section_note(kind: str, sl: str) -> str:
    """Why a row is withheld, in words that are TRUE of that row (#448). The page prints
    either a section in force under the number (then the slice was empty of text), a stub, or
    nothing that opens with the number."""
    if kind == "stub":
        return ("the chapter page prints this number only as the bracket stub of a repealed or "
                "renumbered section; no section in force is printed under it; not ingested")
    if kind == "heading":
        return ("the chapter page prints a heading for this number but no text after its "
                "catchline; not ingested")
    return ("no section in force and no repealed-section stub is printed under this number: no "
            "paragraph of the chapter page opens with it, so it occurs only in the table of "
            "contents or inside other text; not ingested")


_SIBLING_CACHE: dict = {}


def sibling_retrieved(snap_id: str, sha: str):
    """The `retrieved` date the existing documents sliced from this chapter snapshot (same
    file, same hash) carry: the most common one, the earliest on a tie. None when no document
    of the snapshot exists. `_meta/sources/ors.yml`'s `last_checked` is a drift check's date,
    not the date the snapshot was fetched, and is not used."""
    if OUT not in _SIBLING_CACHE:
        by = {}
        for p in OUT.glob("ors-*.md"):
            head = p.read_text(encoding="utf-8")[:3000]
            m = re.search(r'^snapshot_id: (\S+)$', head, re.M)
            r = re.search(r'^retrieved: "([^"]*)"$', head, re.M)
            h = re.search(r'^source_sha256: "([^"]*)"$', head, re.M)
            if m and r and h:
                by.setdefault((m.group(1), h.group(1)), Counter())[r.group(1)] += 1
        _SIBLING_CACHE[OUT] = by
    counts = _SIBLING_CACHE[OUT].get((snap_id, sha))
    if not counts:
        return None
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def ingest_chapter(ch, cat_chapter, from_snapshots=False, report=None, check_only=False):
    """One chapter's sections: new documents for sections the page prints in force, and the
    catalog row of every section it does not.

    `from_snapshots=True` is the OFFLINE mode: nothing is fetched (a chapter whose snapshot
    is not committed is an error), the date its sibling documents carry (`sibling_retrieved`) is the new document's
    `retrieved`, and every EXISTING document is re-derived from its snapshot -- its
    `## Full text` and `conversion_notes` replaced, nothing else touched. An existing document
    is never deleted and never blanked: a slice that is empty, or neither the old text, a
    truncation of it nor an extension of it, is reported in `report['problems']` and the
    document is left as it is; a trim that would remove a Legislative Counsel note found in
    no other document of the chapter is reported in `report['held']` and not applied."""
    ch_l = ch.lower()
    snap_id = f"ors-chapter-{ch_l}"
    url = cat_chapter["url"]
    html_path = SNAPSHOT_DIR / f"{snap_id}.html"
    if not html_path.exists():
        if from_snapshots:
            raise RuntimeError(f"{snap_id}: no committed snapshot; --from-snapshots never fetches")
        raw = fetch(url)
        html_path.write_bytes(raw)
        (SNAPSHOT_DIR / f"{snap_id}.txt").write_text(snapshot_text(raw), encoding="utf-8")
    sha = hash_snapshot(snap_id, "html")
    raw_txt = (SNAPSHOT_DIR / f"{snap_id}.txt").read_text(encoding="utf-8", errors="replace")
    ch_title = cat_chapter["title"]
    if not any(lead for _, lead in ors_paragraphs(raw_txt)):
        raise RuntimeError(f"{snap_id}: no paragraph of the chapter text opens with five no-break "
                           "spaces, which is how the slicer tells a section from a table row; "
                           "the text conversion changed. No document or catalog row of this chapter was touched.")
    rep = report if report is not None else {}
    for k in ("rewritten", "unchanged", "held", "held_noted", "created", "problems", "extended", "trimmed"):
        rep.setdefault(k, [])
    retrieved = sibling_retrieved(snap_id, sha) if from_snapshots else None

    def refuse(s, note):
        """The one shape a section takes when it is withheld rather than published:
        marked `not_sliceable`, its stale `path` dropped, and a note a human auditing
        the catalog can read. Both refusal sites below share this shape and must keep
        sharing it -- the reason the second exists at all is that its note stay
        distinguishable from the first's (#201)."""
        s["status"] = "not_sliceable"
        s["note"] = note
        s.pop("path", None)

    # Pass 1: every section's slice, so the notes a trim would drop can be looked for in the
    # NEW text of the other sections of the chapter.
    plan = []
    for s in cat_chapter["sections"]:
        sec = s["number"]
        doc_id = f"ors-{sec.lower()}"
        sl = snapshot_slice(doc_id, snap_id, raw_txt)
        plan.append((s, sec, doc_id, sl))
    new_flat = {doc_id: sl for _, _, doc_id, sl in plan if sl}

    made = skipped = kept = 0
    for s, sec, doc_id, sl in plan:
        title = s["title"]
        out = OUT / f"{doc_id}.md"
        exists = s.get("status") == "ingested" and out.exists()
        if exists and not from_snapshots:
            kept += 1
            continue
        if exists:
            kept += 1
            old_text = out.read_text(encoding="utf-8")
            m = _FT_BLOCK_RE.search(old_text)
            if not m or not sl.startswith(sec) or not has_body(sl, sec):
                rep["problems"].append((doc_id, "the section's slice is empty or has no body, or the "
                                                "document has no '## Full text' block; left as it is"))
                continue
            old_flat = ws_only(m.group(2))
            if old_flat == sl:
                kind = "same"
            elif old_flat.startswith(sl):
                kind = "trimmed"
                lost = lost_notes(old_flat[len(sl):],
                                  {k: v for k, v in new_flat.items() if k != doc_id})
                if lost:
                    rep["held"].append((doc_id, lost[0]))
                    # The text stays, but the document says what it still holds: the sections
                    # that are published separately now (a held document duplicates them).
                    tail = old_flat[len(sl):]
                    dup = sorted((k for k, v in new_flat.items()
                                  if k != doc_id and len(v) > 40 and v in tail),
                                 key=lambda k: (len(k), k))
                    kept_note = _CONVERSION_NOTES_RE.search(old_text).group(0)[len('conversion_notes: "'):-1]
                    kept_note = kept_note.split(" HELD:")[0]
                    held_note = kept_note + (
                        " HELD: the text after this section's own, up to the next section of the "
                        "chapter, is still here because it holds a Legislative Counsel note found "
                        "in no other document"
                        + (("; it also holds, and so duplicates, the text of "
                            + ", ".join("ORS " + k.replace("ors-", "") for k in dup)
                            + ", which are published as documents of their own") if dup else "")
                        + ".")
                    held_text = _CONVERSION_NOTES_RE.sub(
                        lambda _m: f'conversion_notes: "{held_note}"', old_text, count=1)
                    if held_text != old_text:
                        if not check_only:
                            out.write_text(held_text, encoding="utf-8")
                        rep["held_noted"].append(doc_id)
                    continue
            elif sl.startswith(old_flat):
                kind = "extended"
            else:
                rep["problems"].append((doc_id, "the new slice is neither the old text, a truncation "
                                                "of it nor an extension of it; left as it is"))
                continue
            new_ft = snapshot_slice_paragraphs(doc_id, snap_id, raw_txt)
            new_text = old_text[:m.start(2)] + new_ft + old_text[m.end(2):]
            new_text = _CONVERSION_NOTES_RE.sub(
                lambda _m: f'conversion_notes: "{ORS_CONVERSION_NOTES}"', new_text, count=1)
            if new_text == old_text:
                rep["unchanged"].append(doc_id)
                continue
            if not check_only:
                out.write_text(new_text, encoding="utf-8")
            rep["rewritten"].append(doc_id)
            if kind != "same":
                rep[kind].append(doc_id)
            continue
        if not has_body(sl, sec):
            refuse(s, _no_section_note(ors_print_kind(sec, raw_txt), sl))
            skipped += 1
            continue
        if not anchor_ok(sl, sec, title):
            # A body-length slice was found at the section number, but it does not
            # start with this section's own catchline (#201) -- distinct from the
            # "nothing there at all" case above, and reported as such rather than
            # folded into the same note, so a human auditing not_sliceable rows can
            # tell a renumbered/repealed section from a title that needs re-checking
            # against the source (see OregonAI/executive-regulatory-frameworks#286
            # for a catalog of the latter already found and not yet corrected).
            found = " ".join(_catchline_words(sl, sec)) or "(none)"
            refuse(s, "catalog title does not match this section's own printed "
                      "catchline at the anchor point; not ingested (verify the "
                      "catalog title against the source before re-running). "
                      f"Catalog title: {title!r}. Catchline words found at the "
                      f"anchor: {found!r}.")
            skipped += 1
            continue
        if from_snapshots and not retrieved:
            raise RuntimeError(f"{snap_id}: no document of this snapshot records a retrieval date "
                               f"to copy; a new document would have to invent one")
        if not check_only:
            out.write_text(doc_body(sec, title, ch, ch_title, snap_id, sha, url,
                                    snapshot_slice_paragraphs(doc_id, snap_id, raw_txt), retrieved))
        rep["created"].append(doc_id)
        s["status"] = "ingested"
        s["path"] = f"statutes/{doc_id}.md"
        s.pop("note", None)
        made += 1
    return made, skipped, kept, sha, url


def _check_exit(report, chapters=None) -> int:
    """Print what `--from-snapshots` would change (it was run with `check_only`) and return the
    exit status: 1 when any document differs from what the slicer produces, would be made, or
    could not be re-derived."""
    would = {"rewritten": "would be rewritten", "held_noted": "is held and its conversion_notes differ",
             "created": "would be made (no document)",
             "catalog": "would change (a section's status, path or note)"}
    n = 0
    for key, why in would.items():
        for doc_id in report.get(key, []):
            print(f"DIFFERS {doc_id}: {why}")
            n += 1
    for doc_id, why in report.get("problems", []):
        print(f"PROBLEM {doc_id}: {why}")
        n += 1
    if n:
        print(f"FAILED: {n} ORS document(s) differ from what the slicer produces from the committed "
              "snapshots -- run: python3 src/ingest_ors.py --from-snapshots")
        return 1
    print(f"OK: every ORS document is what the slicer produces from its committed snapshot "
          f"({len(report.get('unchanged', []))} compared, {len(report.get('held', []))} held, "
          f"{chapters if chapters else 'all'} chapter(s)).")
    return 0


def main():
    args = sys.argv[1:]
    from_snapshots = "--from-snapshots" in args
    check_only = "--check" in args
    if check_only and not from_snapshots:
        print("--check needs --from-snapshots: it compares the documents with what the slicer "
              "makes of the committed snapshots; it fetches nothing")
        sys.exit(2)
    chapters = [a for a in args if not a.startswith("--")]
    cat = yaml.safe_load(CATALOG.read_text())
    by_num = {c["chapter"]: c for c in cat["chapters"]}
    if from_snapshots and not chapters:
        chapters = [c["chapter"] for c in cat["chapters"]]
    if not chapters:
        print("usage: ingest_ors.py [--from-snapshots] <chapter> [<chapter> ...]\n"
              "       --from-snapshots: offline; every chapter when none is named")
        sys.exit(2)
    group = yaml.safe_load(GROUP.read_text())
    gsrc = {s["id"]: s for s in group["sources"]}
    report = {}

    for ch in chapters:
        if ch not in by_num:
            print(f"{ch}: not in catalog")
            continue
        made, skipped, kept, sha, url = ingest_chapter(ch, by_num[ch], from_snapshots, report, check_only)
        if not check_only:
            print(f"chapter {ch}: made {made}, skipped(not_sliceable) {skipped}, kept {kept}")
        snap_id = f"ors-chapter-{ch.lower()}"
        if not from_snapshots:
            gsrc[snap_id] = {"id": snap_id, "url": url, "sha256": sha,
                             "last_checked": TODAY,
                             "notes": f"ORS chapter {ch} ({by_num[ch]['title']}), {EDITION}"}

    if check_only:
        if cat != yaml.safe_load(CATALOG.read_text()):
            report.setdefault("catalog", []).append("_meta/catalog/ors.yml")
        sys.exit(_check_exit(report, len(chapters)))
    if not from_snapshots:
        group["sources"] = sorted(gsrc.values(), key=lambda s: s["id"])
        GROUP.write_text(yaml.safe_dump(group, sort_keys=False, allow_unicode=True, width=110))
    CATALOG.write_text(yaml.safe_dump(cat, sort_keys=False, allow_unicode=True, width=100))

    # regenerate statutes/_index.md from the catalog
    lines = ["# Statutes (ORS) — index", "",
             "Oregon Revised Statutes for DAS/executive-branch administration, full text per",
             f"section, sliced from the Legislature's chapter HTML ({EDITION}).",
             "**Non-authoritative copies** — the official text is the printed published ORS.", "",
             "| Chapter | Title | Sections listed | Ingested |", "|---|---|---|---|"]
    tot = [0, 0]
    for c in cat["chapters"]:
        n = len(c["sections"])
        i = sum(1 for s in c["sections"] if s.get("status") == "ingested")
        tot[0] += n; tot[1] += i
        lines.append(f"| {c['chapter']} | {c['title']} | {n} | {i} |")
    lines += [f"| **all** | | **{tot[0]}** | **{tot[1]}** |", "",
              "Per-section numbers/titles/paths: [`_meta/catalog/ors.yml`](../_meta/catalog/ors.yml).",
              "Sections marked `not_sliceable` there are not ingested; each row's `note` says what",
              "the chapter page prints under that number (a repealed-section stub, nothing at all,",
              "or a title that disagrees with the printed catchline).", ""]
    (OUT / "_index.md").write_text("\n".join(lines))
    if from_snapshots:
        print(f"re-derived from the committed snapshots: rewritten {len(report['rewritten'])} "
              f"(text trimmed {len(report['trimmed'])}, extended {len(report['extended'])}, "
              f"only the paragraphing changed in the rest), already current "
              f"{len(report['unchanged'])}, held for a note found nowhere else "
              f"{len(report['held'])}, problems {len(report['problems'])}")
        for doc_id, why in report["held"]:
            print(f"HELD {doc_id}: trimming would delete a note found in no other document: {why!r}")
        for doc_id, why in report["problems"]:
            print(f"PROBLEM {doc_id}: {why}")
        if report["problems"]:
            sys.exit(1)


def _catalog_titles() -> dict[str, str]:
    """{section: title}, read straight from `_meta/catalog/ors.yml` -- the file
    `ingest_chapter` itself reads. The proofs below look a title up here rather than
    hand-typing it, so each one asserts about the row the corpus actually contains: a
    hand-typed stand-in can drift from the catalog (1.194's title was typed here once as
    "Definitions for ORS 1.194 to 1.200"; the catalog has held "Definitions for ORS"
    since before this fix, found in review of this ticket's own commit) or freeze a
    known-bad row's title as a literal, which keeps a residual-defect check green forever
    even after the row is corrected -- see _proof_a_measured_residual_is_named_not_absorbed."""
    cat = yaml.safe_load(CATALOG.read_text())
    return {s["number"]: s["title"] for c in cat["chapters"] for s in c["sections"]}


def _pre_fix_anchor_ok(slice_text: str, sec: str, title: str) -> bool:
    """A kept, unmodified copy of `anchor_ok` as it stood before #201: a bag-of-words
    check requiring the slice to start with the section number and share ONE word (4+
    letters, up to six considered) with the catalog title, admitted at
    `hits >= max(1, len(words) // 2)`, searched anywhere in the slice's first 160
    characters. Never called by `ingest_chapter` -- kept only so
    `_proof_the_one_shared_word_defect_is_refused` exercises the actual defective logic
    the ticket describes, rather than a string-containment check on a literal that
    touches no function and cannot fail by construction (the defect this replaces,
    found in review of this ticket's own first attempt at this proof)."""
    if not slice_text.startswith(sec):
        return False
    head = normalize_ws(slice_text[:160]).lower()
    words = [w for w in re.findall(r"[a-z]{4,}", title.lower())][:6]
    if not words:
        return True
    hits = sum(1 for w in words if w in head)
    return hits >= max(1, len(words) // 2)


def _proof_the_one_shared_word_defect_is_refused(ck):
    """CRITERION 1 OF #201: "A slice whose only catchline overlap is one common word is
    refused — watched failing, with a real ORS section as the fixture rather than a
    synthetic one."

    The number and title are real, current catalog rows (`ors.yml`'s chapter 12,
    section 12.420, "Purpose", read via `_catalog_titles()`), and the wrong body is
    12.020's own real printed text, read at runtime from the committed chapter-12
    snapshot with `snapshot_slice` -- the same function the pipeline itself calls, not a
    hand-typed approximation of it -- with only its leading section number swapped for
    12.420's. That is the shape a genuine mis-anchor actually takes: the right number,
    followed by a different section's real catchline and body, which happens to use the
    word "purpose" too (12.020's own sentence: "...for the purpose of determining
    whether an action has been commenced..." -- not at the front, mid-sentence, the way
    #201 describes).

    The red half calls `_pre_fix_anchor_ok`, above -- a kept copy of the actual reverted
    logic -- against this fixture and asserts it WOULD admit it, so this half is
    demonstrated against real code that can fail (reverting `anchor_ok`'s body to
    `_pre_fix_anchor_ok`'s makes the SECOND check below fail for real; this was watched
    directly, not inferred). The green half asserts the real, current `anchor_ok`
    refuses it."""
    titles = _catalog_titles()
    sec, title = "12.420", titles["12.420"]
    raw_txt = (SNAPSHOT_DIR / "ors-chapter-12.txt").read_text(encoding="utf-8", errors="replace")
    real_12_020 = snapshot_slice("ors-12.020", "ors-chapter-12", raw_txt)
    wrong_slice = sec + real_12_020[len("12.020"):]
    ck("pre-fix anchor_ok (kept copy of the reverted logic) WOULD admit this: a title "
       "word appearing anywhere in the slice's opening 160 characters was enough",
       _pre_fix_anchor_ok(wrong_slice, sec, title))
    ck("the real anchor_ok refuses it: 'purpose' is not where this section's own "
       "catchline is printed", not anchor_ok(wrong_slice, sec, title))


def _proof_real_anchors_still_pass(ck):
    """CRITERION 2 OF #201: currently-ingested, correctly-anchored sections must still
    pass. Runs the real slicer against committed chapter snapshots (no network) for a
    spread of real catalog rows (titles read via `_catalog_titles()`, not hand-typed),
    including 12.420's OWN real slice (the section the refusal proof above impersonates).

    476.290 used to anchor a "tolerates a known, separate catalog defect" claim here: it
    was one of #411's own 5 named still-glued rows (a `Note ...` marginalia sitting
    between a glued heading and the next real section, past what an exact-suffix strip
    could reach), re-anchored onto this row (2026-09-12) after the #397 backfill cleaned
    1.860, the row this proof cited before that. #411 AND #412 are now BOTH fixed (this
    same session, `catalog_ors.py`'s `_toc_heading_phrases` gained `Note`-paragraph
    recognition) -- 476.290's own title is clean now ("...action for recovery of cost",
    no trailing heading or Note), and a corpus-wide re-measurement of every currently-
    ingested row against `anchor_ok` found ZERO rows refused for glued-heading/Note noise
    (three refusals remain, all pre-existing and unrelated: 341.305, 315.123, 470.540 --
    see `_proof_a_measured_residual_is_named_not_absorbed`, a genuine source typo and two
    source line-wrap hyphenations, never a glued heading). There is no still-glued row
    left in the corpus to re-anchor this claim on, so it is DROPPED rather than pinned to
    a row that would make it false the moment anyone looked. 476.290 stays in `cases`
    below as an ordinary anchor check -- nothing left distinguishes it from 1.001 or
    12.420 now.

    1.194 keeps the OTHER half of this proof's original point alive on its own: it is
    #348's dangling in-catchline cross-reference (a different, still-open, still
    out-of-scope defect -- see `catalog_ors._selftest`'s own pinned "1.194 ... is
    unchanged" assertion), so `anchor_ok` still has to tolerate a genuinely truncated
    catalog title here ("Definitions for ORS", missing its own range) rather than refuse
    the section outright -- the proof this function exists for is not vacuous just
    because #411/#412's OWN defect shape no longer has a live example."""
    titles = _catalog_titles()
    cases = [
        ("ors-chapter-1", "1.001"),
        ("ors-chapter-1", "1.194"),
        ("ors-chapter-476", "476.290"),
        ("ors-chapter-12", "12.420"),
    ]
    for snap_id, sec in cases:
        title = titles[sec]
        raw_txt = (SNAPSHOT_DIR / f"{snap_id}.txt").read_text(encoding="utf-8", errors="replace")
        sl = snapshot_slice(f"ors-{sec.lower()}", snap_id, raw_txt)
        ck(f"{sec}: real slice found in {snap_id}", len(sl) > 0)
        ck(f"{sec}: real slice anchors against its own catalog title ({title!r})",
           anchor_ok(sl, sec, title))


def _proof_a_measured_residual_is_named_not_absorbed(ck):
    """CRITERION 4 (rule rationale) and the ticket's "measure before you tighten"
    instruction: a tightened rule that happens to swallow every pre-existing catalog
    defect would be indistinguishable from one that checks nothing. Measured against
    the full currently-ingested corpus (37,534 sections, `_meta/catalog/ors.yml` +
    every committed `_meta/snapshots/ors-chapter-*.txt`): 37,510 pass (99.94%); 3 have
    no section-length slice at all and never reach `anchor_ok`; 21 titles diverged from
    the section's own printed catchline by more than this function's inflection/
    truncation tolerance -- filed as OregonAI/executive-regulatory-frameworks#286
    rather than silently patched here (6 of #286's original 27 -- 137.593, 197A.302,
    249.850, 480.560, 673.370, 708A.475 -- turn out to be nothing but a plural or
    similar inflection at a non-final word, and now pass under this function's
    any-position prefix tolerance rather than sit in that list marked correctly-
    anchored-but-refused). 18 of the remaining 21 are now hand-corrected
    (`src/backfill_ors_286_titles.py`); THREE -- 341.305, 315.123, 470.540 -- are
    deliberately left diverging, all for the same reason: the catalog title is already
    right and the printed SOURCE carries the defect (341.305: a typo, "tex levy" for
    "tax levy"; 315.123/470.540: a mid-word hyphen from the source's own line-wrapped
    PDF-to-text extraction, "record- keeping"/"time- table" where the chapter's own TOC
    prints "recordkeeping"/"timetable" cleanly), so correcting the CATALOG to match
    would mean writing the source's own error into a curated field, the opposite of
    what this function exists to catch. An earlier version of the 315.123/470.540
    backfill got this backwards -- writing the hyphenated artifact INTO the catalog and
    the ingested files -- caught in code review and reverted before landing, on exactly
    the reasoning #286's own follow-up comment already applied to 341.305. Re-running
    that full scan on every selftest would cost the better part of a minute for no new
    information (the residual is now a fixed, permanent list of exactly these three
    rows), so this proof instead pins all three as a fast regression check that the
    refusal for a genuinely-diverging title still fires, for both of the two distinct
    reasons a printed source can diverge from a correct catalog.

    Every title is read from `_catalog_titles()`, not pinned as a string literal: this
    proof starts failing the moment either side of any comparison changes (a catalog
    title drifting, or oregonlegislature.gov correcting its own upstream defect), which
    is the signal a human should re-examine these pins rather than a silent stale
    pass."""
    titles = _catalog_titles()
    cases = [
        ("341", "341.305", "a typo -- 'tex levy' for 'tax levy'"),
        ("315", "315.123", "a line-wrap hyphenation artifact -- 'record- keeping' where "
                            "the chapter's own TOC prints 'recordkeeping'"),
        ("470", "470.540", "a line-wrap hyphenation artifact -- 'time- table' where the "
                            "chapter's own TOC prints 'timetable'"),
    ]
    for ch, sec, why in cases:
        raw_txt = (SNAPSHOT_DIR / f"ors-chapter-{ch}.txt").read_text(encoding="utf-8",
                                                                       errors="replace")
        sl = snapshot_slice(f"ors-{sec}", f"ors-chapter-{ch}", raw_txt)
        ck(f"{sec}: real slice found", len(sl) > 0)
        ck(f"{sec}: refused — catalog title {titles[sec]!r} does not word-for-word match "
           f"this section's own printed catchline (#286: the PRINTED SOURCE carries "
           f"{why} -- the catalog is right and must not be changed to match it)",
           not anchor_ok(sl, sec, titles[sec]))


def _proof_a_refusal_never_publishes_through_the_real_consumer(ck):
    """CRITERION 3 OF #201: "A refusal is recorded as unsliceable and reported, never
    published." The proofs above test `anchor_ok` directly; `ingest_chapter` is its
    only caller (`grep -rn anchor_ok src/` confirms), but a False verdict only means
    what #201 requires if the wiring around it actually withholds the document -- so
    this proof calls `ingest_chapter` itself, the real consumer, rather than trust that
    by reading the code alone.

    Real chapter (12, already-committed snapshot, no network) and a real section number
    (12.420) paired with a title ("VECTOR") anchor_ok is known to refuse, in a synthetic
    `cat_chapter` dict of one section so this doesn't attempt every real row in the
    chapter. `OUT` is monkeypatched to a throwaway temp directory for the call and
    restored after, so a refusal that (contrary to what this proof checks) DID write a
    file would land there and never touch the real `statutes/` tree."""
    tmpdir = Path(tempfile.mkdtemp(prefix="ingest-ors-selftest-"))
    orig_out = globals()["OUT"]
    globals()["OUT"] = tmpdir
    try:
        cat_chapter = {
            "url": "https://www.oregonlegislature.gov/bills_laws/ors/ors012.html",
            "title": "Limitations",
            "sections": [{"number": "12.420", "title": "VECTOR", "status": "not_ingested"}],
        }
        made, skipped, kept, sha, url = ingest_chapter("12", cat_chapter)
        s = cat_chapter["sections"][0]
        ck("ingest_chapter reports the refusal in its own tally (made=0, skipped=1)",
           made == 0 and skipped == 1)
        ck("the catalog row is marked not_sliceable, not left as-is or as ingested",
           s.get("status") == "not_sliceable")
        ck("the refusal note names the anchor mismatch, not the separate no-body-found "
           "reason", "catchline" in s.get("note", ""))
        ck("no path is recorded on the refused row", "path" not in s)
        ck("no document file was written for the refused section",
           not (tmpdir / "ors-12.420.md").exists() and not any(tmpdir.iterdir()))
    finally:
        globals()["OUT"] = orig_out


def _proof_a_short_complete_section_is_not_mistaken_for_no_body(ck):
    """A section can be genuinely short: 24.335 ("Short title. ORS 24.260 to 24.335 may be
    cited as the Uniform Foreign-Money Claims Act. [1991 c.202 §16]") is 111 characters and
    587.010 (a one-sentence definition) 102 -- both under the old flat 120-character floor,
    so the batch that ingested chapters 24 and 587 refused them as "no section body found"
    although the page prints a complete section for each. What 'no body' means is that the
    slice is a TOC line: a number and a catchline with NOTHING after it. So a short slice is
    accepted only when ORS's own catchline terminator is there AND text follows it; a bare
    TOC row, a catchline with no period, and a number with nothing after it stay refused."""
    from repo_lib import ws_only
    for ch, sec, title in (("24", "24.335", "Short title"), ("587", "587.010", "Definitions")):
        raw = (SNAPSHOT_DIR / f"ors-chapter-{ch}.txt").read_text(encoding="utf-8", errors="replace")
        sl = snapshot_slice(f"ors-{sec}", f"ors-chapter-{ch}", raw)
        ck(f"{sec}: the real slice is short ({len(sl)} chars) and starts at its own number",
           0 < len(sl) < 120 and sl.startswith(sec))
        ck(f"{sec}: the real slice has a body (catchline terminator, then text)", has_body(sl, sec))
        ck(f"{sec}: the real slice passes the anchor check", anchor_ok(sl, sec, title))
    ck("a TOC row ('24.335 Short title') has no body", not has_body("24.335 Short title", "24.335"))
    ck("a TOC row whose catchline ends in a period still has no body",
       not has_body("24.335 Short title. ", "24.335"))
    ck("a bare number has no body", not has_body("24.335", "24.335"))
    ck("empty slice has no body", not has_body("", "24.335"))
    ck("a long slice with a catchline and text has a body",
       has_body("1.001 Title. " + "word " * 40, "1.001"))
    ck("length alone is no evidence: a long run of words with no catchline terminator is not a body",
       not has_body("1.001 Title " + "word " * 40, "1.001"))
    for sec, ch in (("279A.005", "279a"), ("100.010", "100"), ("110.500", "110"), ("133.410", "133"),
                    ("181A.970", "181a")):
        sl = _real_slice(sec)
        ck(f"{sec}: the whole short-title section ({len(sl)} chars) has a body", 0 < len(sl) < 250 and has_body(sl, sec))


def _proof_a_cross_reference_is_not_a_section_start(ck):
    """snapshot_slice anchors a section on the LAST place its number is followed by a capital
    letter. Where a later section cites it ('ORS 74A.1030 "Receiving bank"' in 74A.1040's
    definition table; 'filed under ORS 31.262 Act may enter into mediation' in 31.268) the
    last place is the citation, and the slice began mid-sentence: the anchor check refused
    74A.1030, 74A.1040 and 31.262 as 'title does not match' though their titles are right.
    A number preceded by 'ORS', 'and', 'to', 'or', 'section(s)' or a comma is a citation, not
    a heading; it is skipped unless NOTHING else matches (then the old answer stands). Measured
    against all 39,003 catalog rows with a snapshot: the slice of no already-ingested section
    changes. Real snapshots, no network."""
    for ch, sec, title in (("74A", "74A.1030", "Payment order; definitions"),
                           ("74A", "74A.1040", "Funds transfer; definitions"),
                           ("31", "31.262", "Notice of adverse health care incident")):
        raw = (SNAPSHOT_DIR / f"ors-chapter-{ch.lower()}.txt").read_text(
            encoding="utf-8", errors="replace")
        sl = snapshot_slice(f"ors-{sec.lower()}", f"ors-chapter-{ch.lower()}", raw)
        ck(f"{sec}: the slice starts at the section's own heading, not at a citation of it",
           sl.startswith(f"{sec} {title.split(';')[0]}"))
        ck(f"{sec}: the slice passes the anchor check", anchor_ok(sl, sec, title))
    from repo_lib import snapshot_slice as ss
    only_cite = _page("9.050 Other. See ORS 9.100 Something else. [1] and nothing more")
    ck("a number cited and never printed as a heading has no slice at all",
       ss("ors-9.100", "ors-chapter-9", only_cite) == "")
    ck("a later section that cites this one does not move the start",
       ss("ors-9.100", "ors-chapter-9",
          _page("9.100 Real title. Body. [1990 c.1]", "9.200 Other. See ORS 9.100 Cited here."))
       == "9.100 Real title. Body. [1990 c.1]")


def _proof_a_section_ends_at_the_next_one_in_any_width_chapter(ck):
    """snapshot_slice ended a section at the next section's number, but only recognised a
    three-digit chapter, so in a chapter numbered below 100 (24, 74A is lettered) a slice ran
    on to the next part heading or the end of the page: 24.330 carried all of 24.335, 24.260
    carried 24.265 through 24.335, 74A.1020 carried 74A.1030 through 74A.1080. Real
    snapshots, no network."""
    for ch, sec, nxt_heading in (("24", "24.330", "24.335 Short title"),
                                 ("24", "24.260", "24.265 "),
                                 ("74A", "74A.1020", "74A.1030 Payment order"),
                                 ("1", "1.001", "1.002 ")):
        raw = (SNAPSHOT_DIR / f"ors-chapter-{ch.lower()}.txt").read_text(
            encoding="utf-8", errors="replace")
        sl = snapshot_slice(f"ors-{sec.lower()}", f"ors-chapter-{ch.lower()}", raw)
        ck(f"{sec}: the slice starts at its own heading", sl.startswith(sec + " "))
        ck(f"{sec}: the slice stops before {nxt_heading.strip()}", nxt_heading not in sl)
    from repo_lib import snapshot_slice as ss
    ck("a citation range inside a catchline does not end the section",
       "24.400: (1) x." in ss("ors-24.350", "ors-chapter-24",
                              _page("24.350 Definitions for ORS 24.350 to 24.400. As used in "
                                    "ORS 24.350 to 24.400: (1) x. [1991 c.1]", "24.360 Next. Body.")))
    ck("a lowercase word after a number is not a heading",
       "may be cited" in ss("ors-24.330", "ors-chapter-24",
                            _page("24.330 Sev. Body. See 24.335 may be cited. [1]", "24.335 Short. X")))


def _proof_an_anchor_refusal_records_what_it_found(ck):
    """A refusal a person will audit later must carry the evidence, not only the verdict.
    A refusal's note quotes the title and the catchline words the anchor produced, so a
    title that really diverges (67.042 'non- waivable' against the printed 'nonwaivable',
    67.600 missing 'a') can be audited later. (31.262 once showed this too, until the
    citation anchor was fixed; see the proof above.) Real chapter 67 snapshot, no network."""
    tmpdir = Path(tempfile.mkdtemp(prefix="ingest-ors-selftest-"))
    orig_out = globals()["OUT"]
    globals()["OUT"] = tmpdir
    try:
        cat_chapter = {
            "url": "https://www.oregonlegislature.gov/bills_laws/ors/ors067.html",
            "title": "Partnerships",
            "sections": [{"number": "67.042", "title": "Effect of partnership agreement; non- waivable provisions",
                          "status": "not_ingested"}],
        }
        ingest_chapter("67", cat_chapter)
        s = cat_chapter["sections"][0]
        note = s.get("note", "")
        ck("67.042 is still refused (nothing published)", s.get("status") == "not_sliceable"
           and not any(tmpdir.iterdir()))
        ck("the note quotes the catalog title", "non- waivable" in note)
        ck("the note quotes the catchline the anchor actually found",
           "effect of partnership agreement nonwaivable provisions" in note.lower())
        ck("the note keeps the 'catchline' wording the refusal proof relies on", "catchline" in note)
    finally:
        globals()["OUT"] = orig_out


def _proof_a_stub_and_a_closing_rule_end_a_section(ck):
    """A repealed/renumbered section is printed as a number and a bracket ('171.020 [Repealed
    by 1955 c.211 §7]'), with no catchline, and the chapter page closes with a rule of
    fifteen underscores. Neither is part of the section before it (#446 cause 2, #449): the
    slice used to run on through every stub to the next section in force, and through the
    rule to the end of the page. Real snapshots, no network, plus synthetic text for the
    shapes the snapshots do not hold together."""
    from repo_lib import snapshot_slice as ss
    sl = ss("ors-171.015", "ors-chapter-171", (SNAPSHOT_DIR / "ors-chapter-171.txt").read_text(
        encoding="utf-8", errors="replace"))
    ck("171.015 stops before the stub 171.020", "171.020" not in sl and "Repealed" not in sl)
    ck("171.015 keeps its own history bracket", sl.rstrip().endswith("[1977 c.689 §1]"))
    sl = ss("ors-1.050", "ors-chapter-1", (SNAPSHOT_DIR / "ors-chapter-1.txt").read_text(
        encoding="utf-8", errors="replace"))
    ck("1.050 stops before the stub 1.055", "1.055" not in sl and sl.rstrip().endswith("§17]"))
    sl = ss("ors-1.860", "ors-chapter-1", (SNAPSHOT_DIR / "ors-chapter-1.txt").read_text(
        encoding="utf-8", errors="replace"))
    ck("1.860 does not end in the closing rule", "____" not in sl)
    ck("1.860 keeps its own history bracket", sl.rstrip().endswith("[2012 c.107 §86]"))
    rule = "_" * 15
    sl9 = lambda *paras: ss("ors-9.100", "ors-chapter-9", _page(*paras))  # noqa: E731
    ck("a range stub is a boundary",
       sl9("9.100 Real. Body. [1990 c.1]", "9.110 to 9.130 [Repealed by 1991 c.2]",
           "9.140 Next. Body.") == "9.100 Real. Body. [1990 c.1]")
    ck("a comma list stub is a boundary",
       sl9("9.100 Real. Body. [1990 c.1]", "9.110, 9.120 [Repealed by 1991 c.2]",
           "9.140 Next. Body.") == "9.100 Real. Body. [1990 c.1]")
    ck("a stub with a period after the number is a boundary",
       sl9("9.100 Real. Body. [1990 c.1]", "9.110. [Renumbered 9.120 in 2017]") == "9.100 Real. Body. [1990 c.1]")
    ck("a stub with a '(Original)' qualifier is a boundary",
       sl9("9.100 Real. Body. [1990 c.1]", "9.110 (Original) [Amended by 1975 c.2]")
       == "9.100 Real. Body. [1990 c.1]")
    ck("a stub that is not at the start of a paragraph ('see ORS 9.110 [Repealed') is not a boundary",
       "Repealed" in sl9("9.100 Real. See ORS 9.110 [Repealed by 1991 c.2] for more. [1990 c.1]"))
    ck("a rule of underscores inside a section (a form) stays",
       "_" * 78 in sl9("9.100 Real. Form: " + "_" * 78 + " I swear. [1990 c.1] " + rule))
    ck("the closing rule after the bracket is dropped",
       sl9("9.100 Real. Body. [1990 c.1]", "~" + rule, "~Chapter 9") == "9.100 Real. Body. [1990 c.1]")
    ck("a rule after a Legislative Counsel note is page furniture too (the note stays)",
       sl9("9.100 Real. Body. [1990 c.1]", "Note: See x.", "~" + rule) .endswith("Note: See x."))
    ck("a part heading right after the history bracket ends the section",
       sl9("9.100 Real. Body. [1990 c.1]", "~TREATMENT OF PRISONERS", "9.110 Next. B")
       == "9.100 Real. Body. [1990 c.1]")
    ck("a word in capitals after a bracket that is not a history bracket does not",
       "TO COMPLY WITH ORS" in sl9("9.100 Real. Form:", "AMENDMENT OF [DECLARATION/BYLAWS]",
                                    "~TO COMPLY WITH ORS 9.100", "Signed. [1990 c.1]"))
    ck("a table row that opens with a section number, with no lead, is not a heading",
       "9.200 RESIDENT SENIOR" in sl9("9.100 Real. Fees:", "~9.200 RESIDENT SENIOR $5", "[1990 c.1]"))
    ck("'CHAPTERS 9 TO 11 [Reserved for expansion]' is furniture, not section text",
       sl9("9.100 Real. Body. [1990 c.1]", "~CHAPTERS 9 TO 11 [Reserved for expansion]")
       == "9.100 Real. Body. [1990 c.1]")
    ck("the amended text printed with a period after its number stays inside the section",
       "9.100. (1) Later." in sl9("9.100 Real. Body. [1990 c.1]", "9.100. (1) Later. [1991 c.2]"))
    ck("the section is printed twice: the slice is the LAST print (the text set forth)",
       sl9("9.100 [Repealed by 1991 c.2]", "9.100 Real. Set forth. [1990 c.1]")
       == "9.100 Real. Set forth. [1990 c.1]")


def _page(*paragraphs: str) -> str:
    """A chapter snapshot's text as the page prints it, for a synthetic case: each paragraph
    opens with five no-break spaces (a body paragraph); one that starts with '~' has no lead
    (a part heading, a table cell). Blank lines between, as in the committed snapshots."""
    return "\n\n \xa0 \n\n".join(
        p[1:] if p.startswith("~") else " \xa0\xa0\xa0\xa0\xa0 " + p for p in paragraphs)


def _real_slice(sec: str) -> str:
    """The slice of a real section out of its committed chapter snapshot (no network)."""
    ch = re.match(r"\d+[A-Z]?", sec).group(0).lower()
    raw = (SNAPSHOT_DIR / f"ors-chapter-{ch}.txt").read_text(encoding="utf-8", errors="replace")
    return snapshot_slice(f"ors-{sec.lower()}", f"ors-chapter-{ch}", raw)


def _proof_the_page_structure_ends_a_section(ck):
    """#446/#448: a section's text ends where the page's own structure says the next
    section (or a repealed-section stub) begins. The page prints every body paragraph after
    five no-break spaces and every section or stub as a paragraph that opens with its number;
    the old slicer looked for 'number, space, capital letter' and so missed a catchline that
    opens with a section sign or a digit, a stub with '(Original)', and a table row that
    merely starts with a number. Every case below is a real section of a committed chapter
    snapshot, hand-checked against the paragraph the page prints."""
    sl = _real_slice("127.892")
    ck("127.892 stops before 127.895 (a catchline that opens with a section sign)",
       "127.895" not in sl and sl.rstrip().endswith("[1999 c.423 §5a] (Severability) (Section 5)"))
    sl = _real_slice("127.895")
    ck("127.895 starts at its own heading and holds its own text",
       sl.startswith("127.895 §5.01. Severability.") and "127.897 Form" not in sl
       and "§6.01" not in sl.replace("[1995 c.3 §5.01]", "") and len(sl) > 100)
    sl = _real_slice("403.110")
    ck("403.110 stops before 403.115 (a catchline that opens with a digit)",
       "403.115" not in sl and sl.rstrip().endswith("2021 c.617 §6]"))
    ck("403.115 has its own slice", _real_slice("403.115").startswith("403.115 9-1-1 as primary"))
    ck("310.204 stops before 310.206", "310.206" not in _real_slice("310.204"))
    ck("310.206 has its own slice", _real_slice("310.206").startswith("310.206 "))
    sl = _real_slice("407.087")
    ck("407.087 stops before the stubs '407.090 (Original) [' and '407.090 (Reassigned) ['",
       "407.090 (Original)" not in sl and "407.090 (Reassigned) [" not in sl
       and sl.rstrip().endswith("[Formerly 407.090 (Reassigned); 2019 c.223 §4]"))
    sl = _real_slice("497.032")
    ck("497.032 is anchored at its heading, not at a fee-table row that cites its number",
       sl.startswith("497.032 Duplicate licenses, tags and permits; fees."))
    sl = _real_slice("497.061")
    ck("497.061 keeps its whole fee table (a statutory-reference column is not a heading)",
       len(sl) > 3000 and "497.102 RESIDENT SENIOR" in sl)
    sl = _real_slice("93.271")
    ck("93.271 keeps its printed form (a bracketed word in capitals is not a part heading)",
       "AMENDMENT OF [DECLARATION/BYLAWS] TO COMPLY WITH ORS" in sl and len(sl) > 2500)
    sl = _real_slice("540.545")
    ck("540.545 stops before the stub '540.550. [Renumbered 540.589 in 2017]'",
       "540.550" not in sl and sl.rstrip().endswith("[Formerly 540.540; 1991 c.957 §8]"))
    sl = _real_slice("742.508")
    ck("742.508 keeps its own note although the note cites '742.508 and 742.510 [formerly'",
       "Note: 742.508 and 742.510 [formerly 743.796 and 743.797] were added" in sl
       and "742.510 Property damage" not in sl)
    sl = _real_slice("105.124")
    ck("105.124 keeps its printed notice table (a row '90.405 or 90.427 (2).' is not a heading)",
       "90.405 or 90.427 (2)." in sl and len(sl) > 3000)
    sl = _real_slice("459A.754")
    ck("459A.754 ends at its bracket: the part heading after a stray ']' is not its text",
       sl.rstrip().endswith("[Formerly 459A.744]"))
    sl = _real_slice("838.075")
    ck("838.075 does not end in 'CHAPTERS 839 et seq. [Reserved for expansion]'",
       "Reserved for expansion" not in sl)
    sl = _real_slice("5.125")
    ck("5.125 does not end in the rule and 'CHAPTER 6 [Reserved for expansion]'",
       "Reserved for expansion" not in sl and "____" not in sl)
    sl = _real_slice("279C.800")
    ck("279C.800 keeps the publisher's misnumbered '279C.805.' print inside its own note",
       "279C.805. As used in ORS 279C.800 to 279C.870" in sl)


def _proof_a_bills_deletion_bracket_is_not_a_stub(ck):
    """A stub is a number and a HISTORY bracket. A chapter page that prints an enrolled bill
    after a section (ORS 801.610 prints House Bill 3991, 2025 s.s.) prints the bill's deleted
    text as '184.665. [ (1) The Oregon Transportation Commission shall ... ]': a number, a
    period and a bracket that opens with a space. Read as a stub it ended 801.610 inside the
    bill (after 'SECTION 5. ORS 184.665 is amended to read:'). Measured over all 616 chapter
    snapshots: 30,781 paragraphs match the old stub pattern; the 4 whose bracket opens with a
    space are the four deletions of that one bill (184.665, 319.390, 825.480, 825.492), and
    none of the 30,777 others changes."""
    from repo_lib import snapshot_slice as ss
    sl9 = lambda *paras: ss("ors-9.100", "ors-chapter-9", _page(*paras))  # noqa: E731
    ck("a bill's deleted text '9.110. [ (1) Old. ]' is not a boundary",
       "9.110. [ (1) Old. ]" in sl9("9.100 Real. Body. [1990 c.1]", "9.110. [ (1) Old. ]", "(2) New. [1991 c.2]"))
    ck("a history bracket still is ('9.110. [Renumbered 9.120 in 2017]')",
       sl9("9.100 Real. Body. [1990 c.1]", "9.110. [Renumbered 9.120 in 2017]") == "9.100 Real. Body. [1990 c.1]")
    sl = _real_slice("801.610")
    ck("801.610 runs through the whole enrolled bill the page prints after it: Section 5 and Section 102",
       "SECTION 5. ORS 184.665 is amended to read:" in sl and "[ (1) The Oregon Transportation Commission" in sl
       and "SECTION 102. This 2025 special session Act takes effect" in sl)


def _proof_a_trailing_part_heading_is_not_the_sections_text(ck):
    """A part heading printed between two sections ('WILDFLOWERS', 'ARCHITECTURAL, ENGINEERING,
    ... SERVICES') is the next group's, not the section's. The rule fired only on a heading of
    letters, spaces and hyphens printed right after a HISTORY bracket, so two new documents
    ended in one: 279C.010 (the heading has commas) and 564.010 (the section prints no bracket)
    (review F12). A heading is also recognised when the paragraph after it opens a section in
    force; a Legislative Counsel note before it keeps the heading in the section, as before."""
    from repo_lib import snapshot_slice as ss
    sl9 = lambda *paras: ss("ors-9.100", "ors-chapter-9", _page(*paras))  # noqa: E731
    own = "9.100 Real. Body. [1990 c.1]"
    ck("a part heading with commas after the bracket ends the section",
       sl9(own, "~ARCHITECTURAL, ENGINEERING AND RELATED SERVICES", "9.110 Next. B") == own)
    ck("a part heading after a section that prints no bracket ends the section when a section follows",
       sl9("9.100 Real. Body.", "~WILDFLOWERS", "9.110 Next. B") == "9.100 Real. Body.")
    ck("...and when the page ends",
       sl9("9.100 Real. Body.", "~WILDFLOWERS") == "9.100 Real. Body.")
    ck("capitals inside a section are not a part heading when the next paragraph is more of it",
       "RESIDENT SENIOR" in sl9("9.100 Real. Fees:", "~RESIDENT SENIOR", "$5 more text", "[1990 c.1]"))
    ck("a heading after a Legislative Counsel note stays with the section (the design of #459)",
       "TREATMENT OF PRISONERS" in sl9(own, "Note: See x.", "~TREATMENT OF PRISONERS", "9.110 Next. B"))
    sl = _real_slice("279C.010")
    ck("279C.010 ends at its own bracket", sl.rstrip().endswith("[2003 c.794 §88a; 2005 c.103 §9]"))
    sl = _real_slice("564.010")
    ck("564.010 ends at its own sentence", sl.rstrip().endswith("“State Department of Agriculture.”")
       and "WILDFLOWERS" not in sl)


def _proof_a_chapter_text_without_the_page_structure_stops_the_ingest(ck):
    """The slicer reads the page's structure: a body paragraph opens with five no-break spaces.
    A chapter text that lost them (a changed html_to_text, #450) has no section to find, and
    the ingest would have written a refusal note on every row saying that 'no paragraph of the
    chapter page opens with' the number, which is false of the page and true only of the text
    (review F11). It stops with an error naming the chapter instead, and writes nothing."""
    import shutil
    tmp_snap = Path(tempfile.mkdtemp(prefix="ingest-ors-snap-"))
    shutil.copy(SNAPSHOT_DIR / "ors-chapter-12.html", tmp_snap)
    raw = (SNAPSHOT_DIR / "ors-chapter-12.txt").read_text(encoding="utf-8", errors="replace")
    (tmp_snap / "ors-chapter-12.txt").write_text(raw.replace("\xa0", " "), encoding="utf-8")
    row = {"number": "12.010", "title": "Application of chapter", "status": "not_ingested"}
    orig = globals()["SNAPSHOT_DIR"]

    def run(tmp):
        globals()["SNAPSHOT_DIR"] = tmp_snap
        try:
            ingest_chapter("12", {"url": "https://example.invalid/12", "title": "t", "sections": [row]})
            return None
        except RuntimeError as e:
            return str(e)
        finally:
            globals()["SNAPSHOT_DIR"] = orig
    msg = _with_out(run)
    ck("a chapter text with no no-break-space lead stops the ingest with an error naming the chapter",
       msg is not None and "ors-chapter-12" in msg and "no-break" in msg)
    ck("...and the row is not refused with a note about the page", row["status"] == "not_ingested" and "note" not in row)


def _proof_a_new_document_carries_its_siblings_retrieval_date(ck):
    """A new document sliced from a chapter snapshot says when THAT snapshot was fetched. Its
    siblings, sliced from the same file with the same hash, already say so; `ors.yml`'s
    `last_checked` is the date of a drift check, not of a fetch, and was written into 128 new
    documents the snapshot (committed 2026-07-20) does not support (review F2). Throwaway
    documents of a real chapter; the real row of 12.010 is the one made."""
    sha = hash_snapshot("ors-chapter-12", "html")

    def sibling(n, date, snap="ors-chapter-12", h=sha):
        return (f'---\nid: ors-12.{n}\nretrieved: "{date}"\nsource_sha256: "{h}"\n'
                f'snapshot_id: {snap}\n---\n\n## Full text\n\nx\n\n## Provenance\n')

    def made(tmp, siblings):
        for n, date, snap, h in siblings:
            (tmp / f"ors-12.{n}.md").write_text(sibling(n, date, snap, h), encoding="utf-8")
        row = {"number": "12.010", "title": "Time of commencing actions", "status": "not_ingested"}
        report = {}
        try:
            ingest_chapter("12", {"url": "https://www.oregonlegislature.gov/bills_laws/ors/ors012.html",
                                  "title": "t", "sections": [row]}, True, report)
        except RuntimeError as e:
            return str(e)
        return (tmp / "ors-12.010.md").read_text(encoding="utf-8")
    text = _with_out(lambda t: made(t, [("901", "2026-07-20", "ors-chapter-12", sha),
                                        ("902", "2026-07-20", "ors-chapter-12", sha),
                                        ("903", "2026-07-26", "ors-chapter-12", sha),
                                        ("904", "2026-01-01", "ors-chapter-13", sha)]))
    ck("the new document says what most of its siblings say, not the drift check's date",
       'retrieved: "2026-07-20"' in text and "retrieved 2026-07-20" in text and "2026-07-26" not in text)
    err = _with_out(lambda t: made(t, [("904", "2026-01-01", "ors-chapter-13", sha)]))
    ck("with no sibling from the same snapshot there is no date to copy: it stops and says so",
       "retrieval date" in err and "ors-chapter-12" in err)


def _proof_the_check_mode_reports_what_it_would_change_and_writes_nothing(ck):
    """`--from-snapshots --check` (review F6): the committed documents are compared with what
    the slicer produces from the committed snapshots; each one that differs is listed, and
    nothing is written. Without it nothing ever noticed a document drifting from its slicer
    (#446 item 4: 145 documents were stale against main's own slicer)."""
    repo_docs = REPO_ROOT / "statutes"
    cat = yaml.safe_load(CATALOG.read_text())
    ch = next(c for c in cat["chapters"] if c["chapter"] == "403")

    def run(tmp, overrun=False, missing=False):
        for sec in ("403.110", "403.115"):
            text = (repo_docs / f"ors-{sec}.md").read_text(encoding="utf-8")
            if overrun and sec == "403.110":
                m = _FT_BLOCK_RE.search(text)
                text = text[:m.end(2)] + " " + _real_slice("403.115") + text[m.end(2):]
            if not (missing and sec == "403.115"):
                (tmp / f"ors-{sec}.md").write_text(text, encoding="utf-8")
        rows = [dict(r) for r in ch["sections"] if r["number"] in ("403.110", "403.115")]
        before = {p.name: p.read_text(encoding="utf-8") for p in tmp.glob("*.md")}
        rep = {}
        ingest_chapter("403", {"url": ch["url"], "title": ch["title"], "sections": rows}, True, rep,
                       check_only=True)
        after = {p.name: p.read_text(encoding="utf-8") for p in tmp.glob("*.md")}
        return rep, before == after
    rep, same = _with_out(lambda t: run(t))
    ck("documents that are what the slicer produces: nothing listed, nothing written",
       not (rep["rewritten"] or rep["created"] or rep["problems"]) and same and _check_exit(rep) == 0)
    rep, same = _with_out(lambda t: run(t, overrun=True))
    ck("a document that differs from the slicer's text is listed, and the file is not touched",
       rep["rewritten"] == ["ors-403.110"] and same and _check_exit(rep) == 1)
    rep, same = _with_out(lambda t: run(t, missing=True))
    ck("a section the slicer would publish that has no document is listed, and none is written",
       rep["created"] == ["ors-403.115"] and same and _check_exit(rep) == 1)


def _proof_the_page_layouts_wraps_are_joined_and_complete_paragraphs_are_not(ck):
    """The page's source layout breaks one paragraph over a plain blank line ('SELLER'S
    PROPERTY' / blank line / 'DISCLOSURE STATEMENT'); `ors_paragraphs` joins the chunks. A
    paragraph that is complete, which is to say ends in its history bracket, is never joined to
    a part heading printed the same way ('[...; 1993 c.741 §39]' / blank line / 'FREIGHT ADVISORY
    COMMITTEE'). Disabling the join rewrote 421 documents behind green selftests (review F7).
    Real snapshots, and the synthetic shape."""
    from repo_lib import ors_paragraphs, ors_print_kind
    lead = " \xa0\xa0\xa0\xa0\xa0 "
    paras = [q for q, _ in ors_paragraphs(
        (SNAPSHOT_DIR / "ors-chapter-105.txt").read_text(encoding="utf-8", errors="replace"))]
    ck("a heading the page wraps over a plain blank line is ONE paragraph (ORS 105)",
       "SELLER’S PROPERTY DISCLOSURE STATEMENT" in paras and "SELLER’S PROPERTY" not in paras)
    paras = ors_paragraphs((SNAPSHOT_DIR / "ors-chapter-366.txt").read_text(encoding="utf-8", errors="replace"))
    ck("a part heading after a complete paragraph is its own paragraph (ORS 366)",
       any(paras[i] == ("FREIGHT ADVISORY COMMITTEE", False) and paras[i - 1][0].endswith("§39]")
           for i in range(1, len(paras))))
    got = ors_paragraphs(f"\n\n{lead}9.100 Real. The exceptions;\n\npenalty applies.\n\n{lead}(2) Next.")
    ck("synthetic: 'exceptions;' / blank line / 'penalty' is one paragraph; a lead starts the next",
       [q for q, _ in got] == ["9.100 Real. The exceptions; penalty applies.", "(2) Next."])
    ck("a repealed stub with the '(Original)' qualifier is a stub, not a section in force",
       ors_print_kind("9.110", _page("9.100 Real. [1]", "9.110 (Original) [Amended by 1975 c.2]")) == "stub"
       and ors_print_kind("407.090", (SNAPSHOT_DIR / "ors-chapter-407.txt").read_text(
           encoding="utf-8", errors="replace")) == "stub")


def _proof_each_boundary_rule_is_needed_by_a_case_only_it_covers(ck):
    """Three rules the earlier proofs covered twice over, so that removing one changed nothing a
    proof could see (review F7): the slice starts at the LAST of two heading prints, a
    'CHAPTERS n TO m [Reserved for expansion]' paragraph ends a section that closes with a Note
    (no history bracket before it, no rule), and an Act's section label is not catchline."""
    from repo_lib import snapshot_slice as ss
    sl9 = lambda *paras: ss("ors-9.100", "ors-chapter-9", _page(*paras))  # noqa: E731
    ck("a section printed in force twice: the slice is the second print, not the first",
       sl9("9.100 Old. First print. [1989 c.1]", "9.200 Other. X. [1989 c.2]",
           "9.100 Real. Second print. [1990 c.1]") == "9.100 Real. Second print. [1990 c.1]")
    ck("'[Reserved for expansion]' furniture ends a section that closes with a Note",
       sl9("9.100 Real. Body. [1990 c.1]", "Note: See x.", "~CHAPTERS 9 TO 11 [Reserved for expansion]")
       == "9.100 Real. Body. [1990 c.1] Note: See x.")
    ck("a heading with only the Act's label and a catchline has no body",
       not has_body("127.800 §1.01. Definitions.", "127.800")
       and has_body("127.800 §1.01. Definitions. As used, x.", "127.800"))


def _proof_a_numbered_subsection_the_page_prints_as_its_own_paragraph_is_not_joined(ck):
    """Review F9: of 2,085 places where a paragraph of the model joins several of the page's own
    <p> elements, 28 swallow a paragraph that opens with '(x)'. 23 are a section heading and its
    '(1)' (the page prints '(1)' inside the heading's paragraph for most sections, so the model
    does too), the rest are form and table cells and a sentence the page wrapped. One is a real
    lost break: the page prints Section 2's '(2) The term of an emeritus board member ...' (ORS
    677.235's Note) as a paragraph of its own, with no lead. A chunk that opens with '(2)' or a
    higher number after a blank line is a new paragraph; measured over all 616 chapters, five
    chunks match that (677 once, 818 four times, each a <p> of the page) and nothing else."""
    from repo_lib import ors_paragraphs
    paras = [q for q, _ in ors_paragraphs(
        (SNAPSHOT_DIR / "ors-chapter-677.txt").read_text(encoding="utf-8", errors="replace"))]
    ck("677: '(2) The term of an emeritus board member' opens its own paragraph, after '(1)'",
       any(q.startswith("(2) The term of an emeritus board member expires") for q in paras)
       and not any("Act. (2) The term of an emeritus" in q for q in paras))
    lead = " \xa0\xa0\xa0\xa0\xa0 "
    got = [q for q, _ in ors_paragraphs(f"\n\n{lead}Sec. 2. (1)\nExcept as provided.\n\n(2) The term ends.\n\n{lead}Sec. 3. X.")]
    ck("synthetic: a '(2)' after a blank line is a new paragraph", got == ["Sec. 2. (1) Except as provided.", "(2) The term ends.", "Sec. 3. X."])
    got = [q for q, _ in ors_paragraphs(f"\n\n{lead}9.100 Real. Body of the\n\n(1) subsection continues.")]
    ck("...but a '(1)' after a blank line is still the rest of the paragraph (printed inside the heading's <p>)",
       got == ["9.100 Real. Body of the (1) subsection continues."])


def _proof_the_acts_own_section_label_is_not_part_of_the_catchline(ck):
    """The Death with Dignity Act (ORS 127.800 to 127.897) prints each catchline after the Act's
    own section label ('127.800 §1.01. Definitions.', '127.805 §2.01. Who may initiate ...'),
    which the table of contents leaves out. The anchor check compared the catalog title with
    the words up to the FIRST period, which is the label's, found no words, and refused all
    twenty sections (#448). The label is not part of the catchline; the words after it are."""
    titles = _catalog_titles()
    for sec in ("127.800", "127.805", "127.810", "127.885", "127.895", "127.897"):
        sl = _real_slice(sec)
        ck(f"{sec}: starts at its heading and the catalog title {titles[sec]!r} anchors to the "
           "printed catchline after the Act's label", sl.startswith(sec + " §") and anchor_ok(sl, sec, titles[sec]))
    ck("a label that is not a section sign is part of the catchline",
       _catchline_words("9.100 Rule 601. General rule", "9.100") == ["rule"])


def _with_out(fn):
    """Run `fn(tmpdir)` with `OUT` pointed at a throwaway directory (the real `statutes/` tree
    is never written by a proof), and restore it."""
    tmpdir = Path(tempfile.mkdtemp(prefix="ingest-ors-selftest-"))
    orig_out = globals()["OUT"]
    globals()["OUT"] = tmpdir
    try:
        return fn(tmpdir)
    finally:
        globals()["OUT"] = orig_out


def _real_row(sec: str) -> dict:
    cat = yaml.safe_load(CATALOG.read_text())
    return next(dict(s) for c in cat["chapters"] for s in c["sections"] if s["number"] == sec)


def _proof_a_refusal_note_says_what_the_page_prints(ck):
    """#448: a refused row's note was 'likely renumbered/repealed' for every refusal, including
    sections the page prints in force. A note must be TRUE of its row. Real rows of the
    catalog, real chapter snapshots, no network."""
    def run(tmp):
        out = {}
        for sec, ch, title in (("237.007", "237", "and amending"), ("569.150", "569", "and"),
                               ("127.800", "127", "Definitions")):
            row = {"number": sec, "title": title, "status": "not_ingested"}
            cat_chapter = {"url": f"https://www.oregonlegislature.gov/bills_laws/ors/ors{ch.zfill(3)}.html",
                           "title": "t", "sections": [row]}
            ingest_chapter(ch, cat_chapter)
            out[sec] = row
        return out
    rows = _with_out(run)
    ck("237.007 (printed only as a repealed-section stub) says so, and not 'likely'",
       rows["237.007"]["status"] == "not_sliceable" and "stub" in rows["237.007"]["note"]
       and "likely" not in rows["237.007"]["note"])
    ck("569.150 (named only inside another paragraph) says no paragraph opens with it",
       rows["569.150"]["status"] == "not_sliceable" and "no section in force" in rows["569.150"]["note"]
       and "likely" not in rows["569.150"]["note"])
    ck("127.800 (a section in force with the Act's label) is published, not refused",
       rows["127.800"]["status"] == "ingested" and "note" not in rows["127.800"])


def _proof_a_document_keeps_the_publishers_paragraphs(ck):
    """#463: the ingest broke a blank line before EVERY '(n) ' it met, so a cross-reference
    ('described in subsection (3) of this section') started a false subsection, and the real
    paragraphs the publisher prints for (a) and (b) were folded into one. The snapshot keeps
    the publisher's paragraphs; the document follows them. ORS 327.372, real snapshot."""
    def run(tmp):
        row = {"number": "327.372", "title": "Funding for activities related to science, technology, "
               "engineering and mathematics education and to career and technical education; report",
               "status": "not_ingested"}
        ingest_chapter("327", {"url": "https://www.oregonlegislature.gov/bills_laws/ors/ors327.html",
                               "title": "t", "sections": [row]})
        return (tmp / "ors-327.372.md").read_text(encoding="utf-8")
    text = _with_out(run)
    ft = text.split("## Full text\n\n", 1)[1].split("\n\n## Provenance", 1)[0]
    ck("a cross-reference is not split: 'subsection (3) of this section' is on one line",
       "described in subsection (3) of this section." in ft and "subsection\n" not in ft)
    ck("(a) and (b) of subsection (2) are the paragraphs the page prints",
       "\n\n(a) Forty percent" in ft and "\n\n(b) Sixty percent" in ft)
    ck("the page prints '(1)' inside the heading's own paragraph, so no break is invented there",
       ft.startswith("327.372 Funding for activities") and "\n\n(1) Activities" not in ft
       and "\n\n(2) The Department of Education" in ft)
    ck("only whitespace differs from the slice", re.sub(r"\s+", " ", ft) == _real_slice("327.372"))
    ck("the conversion note no longer claims breaks at subsection markers",
       "subsection markers" not in text and "publisher" in text)


def _proof_the_offline_mode_rederives_a_document_and_never_loses_text(ck):
    """`--from-snapshots` (#446, #463): an existing document is re-derived from its committed
    snapshot, with nothing fetched. Copies of REAL documents in a throwaway tree."""
    import shutil
    repo_docs = REPO_ROOT / "statutes"
    cat = yaml.safe_load(CATALOG.read_text())

    def chapter_of(sec):
        return next(c for c in cat["chapters"] if any(r["number"] == sec for r in c["sections"]))

    def run(tmp, secs, overrun=None):
        """Copies of the real documents; `overrun={sec: other}` appends section `other`'s slice
        to `sec`'s Full text first, the shape the documents had before they were regenerated."""
        for sec in secs:
            text = (repo_docs / f"ors-{sec.lower()}.md").read_text(encoding="utf-8")
            if overrun and sec in overrun:
                m = _FT_BLOCK_RE.search(text)
                text = text[:m.end(2)] + " " + _real_slice(overrun[sec]) + text[m.end(2):]
            (tmp / f"ors-{sec.lower()}.md").write_text(text, encoding="utf-8")
        ch = chapter_of(secs[0])
        rows = [dict(r) for r in ch["sections"] if r["number"] in secs]
        report = {}
        ingest_chapter(ch["chapter"], {"url": ch["url"], "title": ch["title"], "sections": rows},
                       True, report)
        return report, {sec: (tmp / f"ors-{sec.lower()}.md").read_text(encoding="utf-8") for sec in secs}, \
            {sec: (repo_docs / f"ors-{sec.lower()}.md").read_text(encoding="utf-8") for sec in secs}
    # 1. a document that ran into the next section is trimmed to its own text (403.110 + 403.115)
    report, new, old = _with_out(lambda t: run(t, ["403.110"], {"403.110": "403.115"}))
    ft = lambda text: text.split("## Full text\n\n", 1)[1].split("\n\n## ", 1)[0]  # noqa: E731
    ck("403.110 is re-derived: it no longer holds 403.115", "403.115" not in ft(new["403.110"])
       and ft(new["403.110"]) == ft(old["403.110"]) and report["trimmed"] == ["ors-403.110"])
    ck("only the Full text and conversion_notes changed (title, ids, dates, hash untouched)",
       [l for l in old["403.110"].splitlines() if l.startswith(("title:", "id:", "retrieved:", "source_sha256:"))]
       == [l for l in new["403.110"].splitlines() if l.startswith(("title:", "id:", "retrieved:", "source_sha256:"))]
       and "paragraph breaks are the publisher's own" in new["403.110"])
    # 2. a trim that would drop a note found in no other document is held, not applied (339.005)
    report, new, old = _with_out(lambda t: run(t, ["339.005"]))
    ck("339.005 would lose a Legislative Counsel note found nowhere else: held, its text unchanged",
       [h[0] for h in report["held"]] == ["ors-339.005"] and ft(new["339.005"]) == ft(old["339.005"]))
    # 2b. a held document still holds sections that are published separately: it says so in its
    #     conversion_notes, naming them, and keeps its text (127.765 runs through 127.800-127.890)
    def whole_chapter(tmp):
        """127.765's real document and EVERY row of chapter 127 (the other sections are made)."""
        ch = chapter_of("127.765")
        (tmp / "ors-127.765.md").write_text((repo_docs / "ors-127.765.md").read_text(encoding="utf-8"),
                                            encoding="utf-8")
        rep = {}
        ingest_chapter(ch["chapter"], {"url": ch["url"], "title": ch["title"],
                                       "sections": [dict(r) for r in ch["sections"]]}, True, rep)
        return rep, {"127.765": (tmp / "ors-127.765.md").read_text(encoding="utf-8")}, \
            {"127.765": (repo_docs / "ors-127.765.md").read_text(encoding="utf-8")}
    report, new, old = _with_out(whole_chapter)
    note = re.search(r'^conversion_notes: "(.*)"$', new["127.765"], re.M).group(1)
    ck("127.765 stays held with its text unchanged", "ors-127.765" in [h[0] for h in report["held"]]
       and ft(new["127.765"]) == ft(old["127.765"]))
    ck("...and it does not claim the publisher's paragraphing for the old text it keeps",
       "publisher" not in note and "subsection markers" in note)
    ck("its conversion_notes say it is held, and name the sections it duplicates",
       "HELD" in note and "ORS 127.800" in note and "ORS 127.890" in note and "ORS 127.892" not in note
       and "found in no other document" in note)
    ck("a document that is not held carries the ordinary conversion note",
       "HELD" not in re.search(r'^conversion_notes: "(.*)"$', _with_out(
           lambda t: run(t, ["403.110"])[1]["403.110"]), re.M).group(1))
    # 3. a document whose text is neither the new slice, a truncation of it nor an extension
    #    of it is reported and left as it is, never blanked or overwritten
    def edited(tmp):
        text = (repo_docs / "ors-403.110.md").read_text(encoding="utf-8")
        text = text.replace("A provider", "Some provider", 1)
        (tmp / "ors-403.110.md").write_text(text, encoding="utf-8")
        ch = chapter_of("403.110")
        rep = {}
        ingest_chapter(ch["chapter"], {"url": ch["url"], "title": ch["title"], "sections": [
            dict(r) for r in ch["sections"] if r["number"] == "403.110"]}, True, rep)
        return rep, text, (tmp / "ors-403.110.md").read_text(encoding="utf-8")
    rep, before, after = _with_out(edited)
    ck("a document that is not a prefix, extension or copy of its slice is a problem and untouched",
       [p[0] for p in rep["problems"]] == ["ors-403.110"] and before == after)
    # 4. nothing is fetched: a chapter with no committed snapshot is an error
    try:
        ingest_chapter("99999", {"url": "https://example.invalid/x", "title": "t", "sections": []}, True, {})
        raised = False
    except RuntimeError:
        raised = True
    ck("--from-snapshots never fetches: a chapter with no committed snapshot raises", raised)


def _selftest() -> int:
    from repo_lib import Checks
    ck = Checks()
    _proof_the_one_shared_word_defect_is_refused(ck)
    _proof_real_anchors_still_pass(ck)
    _proof_a_measured_residual_is_named_not_absorbed(ck)
    _proof_a_refusal_never_publishes_through_the_real_consumer(ck)
    _proof_a_short_complete_section_is_not_mistaken_for_no_body(ck)
    _proof_a_cross_reference_is_not_a_section_start(ck)
    _proof_a_section_ends_at_the_next_one_in_any_width_chapter(ck)
    _proof_an_anchor_refusal_records_what_it_found(ck)
    _proof_a_stub_and_a_closing_rule_end_a_section(ck)
    _proof_the_page_structure_ends_a_section(ck)
    _proof_a_bills_deletion_bracket_is_not_a_stub(ck)
    _proof_a_numbered_subsection_the_page_prints_as_its_own_paragraph_is_not_joined(ck)
    _proof_the_page_layouts_wraps_are_joined_and_complete_paragraphs_are_not(ck)
    _proof_each_boundary_rule_is_needed_by_a_case_only_it_covers(ck)
    _proof_the_check_mode_reports_what_it_would_change_and_writes_nothing(ck)
    _proof_a_new_document_carries_its_siblings_retrieval_date(ck)
    _proof_a_chapter_text_without_the_page_structure_stops_the_ingest(ck)
    _proof_a_trailing_part_heading_is_not_the_sections_text(ck)
    _proof_the_acts_own_section_label_is_not_part_of_the_catchline(ck)
    _proof_a_refusal_note_says_what_the_page_prints(ck)
    _proof_a_document_keeps_the_publishers_paragraphs(ck)
    _proof_the_offline_mode_rederives_a_document_and_never_loses_text(ck)
    return ck.report("ingest-ors selftest")


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    main()
