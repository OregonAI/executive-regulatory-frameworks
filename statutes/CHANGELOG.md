# Changelog — Statutes (ORS)

All notable changes to the curated copies in this directory. Format based on
[Keep a Changelog](https://keepachangelog.com/); change types: Added, Source-Updated,
Superseded, Repealed, Removed, Verified, Fixed, Security. This repo is non-authoritative;
dates below are repo-curation dates, not official effective dates (those live in each
file's frontmatter).

## [Unreleased]

### Added

- 48 more ORS chapters, full text per section, via `src/catalog_ors.py` + `src/ingest_ors.py`:
  1,468 new `statutes/ors-*.md` documents (statute total 39,002). By chapter, sections ingested:
  2 (20), 14 (16), 24 (39), 28 (27), 31 (54, all), 37 (41), 42 (18), 52 (57), 53 (33), 54 (15),
  55 (27), 67 (84 of 86), 70 (83), 72A (80), 74A (38, all), 81 (18), 99 (6), 105 (1: 105.462),
  112 (80), 117 (10), 119 (17), 129 (33), 131A (52), 142 (7), 224 (31), 263 (8), 264 (62),
  265 (13), 266 (28), 272 (12), 369 (2), 398 (22), 436 (15), 523 (47), 550 (32), 551 (18),
  555 (37), 558 (39), 567 (28), 587 (15), 649 (7), 661 (13), 698 (3), 711 (90), 725A (39),
  748 (42), 751 (3), 752 (6). Two sections are refused and stay `not_sliceable`: 67.042
  ("non- waivable" against the printed "nonwaivable") and 67.600 (catalog title lacks "a"); each
  row's `note` quotes the catchline found. 74A.1030, 74A.1040 and 31.262 were held for the
  slicing defect below and are ingested now that it is fixed.

### Fixed

- **ORS sections end where the chapter page says they end, every section the page prints in force has a document, titles carry the whole catchline, and paragraphs are the publisher's (#446, #447, #448, #463).**
  `ingest_ors.py --from-snapshots` re-derived every existing document offline from the committed chapter snapshots (nothing fetched): of the 39,002 documents on main, 24 were HELD and their text left as it was (the 23 in `_meta/ors-section-bounds-held.txt` and 339.005; only their `conversion_notes` now say so), and 38,978 were re-derived. The slicer reads the page's own structure: a body paragraph (five no-break spaces) that opens with a section number is a heading, a paragraph that opens with a number and a history bracket is a stub (a bracket that opens on a space, as in the deleted text of the enrolled bill printed after 801.610, is not), a number inside a paragraph is never a boundary. `ingest_ors.py --from-snapshots --check` (gated) lists any document that differs from what the slicer produces and writes nothing.
  - Boundaries: 266 existing documents were trimmed, every one to a prefix of its old text (whitespace removed): 8 that ran into a following section (127.892, 310.204, 310.240, 403.110, 403.120, 430.620, 407.087, 540.545), 221 trailing part headings plus 1 stray `]` (459A.754), and 36 `[Reserved for expansion]` tails with their closing rule. 497.061 and 93.271 got back 10,798 and 2,105 characters of their own text (whitespace collapsed). No section's own words and no Legislative Counsel note was removed; the only text with no other home is part headings, page furniture, and two repealed-section stubs (407.090 Original/Reassigned, 540.550). Residual with the #446 issue's methods: its heading pattern still matches 2 documents, both false positives (93.040 prints a notice that cites "AND 195.305 TO 195.336" in capitals; 497.061's fee table has `497.102 RESIDENT SENIOR ...` rows), and the structural reader finds 0 outside the held list; its stub pattern (`NNN.NNN [`) matches 53 documents: 22 held, 30 that cite a stub inside a note (e.g. 742.508's "742.508 and 742.510 [formerly 743.796 ...]"), and 801.610, whose bill prints `ORS 319.885 [ and 319.890 (3) ]` deletions. `check_ors_section_bounds.py` now reads the in-force headings of the chapter snapshots, so an overrun into a section that has no document is a finding, and a held document tolerates only the overrun recorded for it in `_meta/ors-section-bounds-held.txt` (a new foreign heading or stub fails).
  - Held documents that duplicate published ones: 127.765 still contains 127.800-127.890 (18 sections, published separately since this change) because it also holds the Legislative Counsel note "The division headings, subdivision headings and leadlines for 127.800 to 127.890 ..." found in no other document. Its `conversion_notes` name the 18 sections. The text stays until that note has a home of its own.
  - Missing sections: 218 new documents (39,220 in all), including the 20 Death with Dignity sections (127.800-127.897), 6 digit-led catchlines (310.206, 310.208, 310.242, 403.115, 403.130, 430.624), 497.032, 67.042 and 67.600. 801.610 holds the whole enrolled bill (House Bill 3991, 2025 s.s.) the page prints after it (166 KB). A new document carries the `retrieved` date of the existing documents of the same snapshot (2026-07-20 for chapter 127), not `_meta/sources/ors.yml`'s drift-check date. The 120-character rule is gone (`has_body` asks for a catchline and text after it); the Act's own `§1.01.` label is not part of the catchline. 4 catalog rows stay `not_sliceable` (237.007, 237.201, 569.150, 701.900, parser artifacts with titles such as `and`); each note says what the page prints under the number. In-force headings without a document: 224 before, 6 after (358.511, 358.540, 358.541, 430.234, 430.235, 430.236: second prints of repealed sections, no catalog row). The 2 new documents that ended in a bare part heading (279C.010, whose heading has commas, and 564.010, which prints no history bracket) are trimmed, and so are 94 existing documents of the same two shapes (a review of the first pass found them): in all 96 part-heading trims after the first pass, 35 of them headings with commas after a bracket and 61 after a section that prints no bracket (a heading is recognised there only when the next paragraph opens a section in force, a stub or the page end, and never after a Legislative Counsel note).
  - Titles: 44 titles cut at a section number and 2 glued ones (171.315, 171.325) are fixed, plus 315.068 and 496.254 (glued headings): a TOC entry is a paragraph that opens with its number. `check_ors_titles.py` fails when a title is a strict prefix of the catchline printed in the document's own text (44 before, 0 after).
  - Paragraphs (#463): no blank line is inserted before every `(n)` any more. By the issue's own pattern (a blank line between a reference word and a `(x)` token followed by of/and/or/to/through/comma, case-sensitive) main has 21,119 matches in 9,825 documents and this change 47 in 14. By a narrower pattern of mine (only subsection/section/paragraph/subparagraph, any case) main has 21,155 in 9,871 and this change 47 in 14. Of the 14, 12 are held documents, which keep their old text and paragraphing; the other 2 (137.700, 480.595) are not false breaks: the page prints each line of a table (a sentencing table, a boiler fee table) as a `<p>` of its own. A `(2)` or higher that the page prints as its own paragraph after a blank line is its own paragraph (677.235's Note, 4 table cells of 818); a `(1)` is printed inside its heading's paragraph and stays with it. Median `## Full text`: 1,033 / 1,042 characters (chapters 1-99 / 100+) before, 1,032 / 1,038 after.
  - Relationships: the 881 rule, executive-order and agency documents that changed gained `implements` edges (883 in all, every one to one of 50 new documents, none removed); the 50 new documents gained the matching `implemented_by`. `_meta/freshness.json` also changed for documents this change did not touch (agency names and statute years, stale since #454), and `mechanical-findings.yml` follows from it and from the 218 new documents.

- **ORS section text no longer runs into the stubs and the closing rule that follow it (#446, #449).**
  `repo_lib.snapshot_slice` now ends a section at a repealed/renumbered section's bracket stub
  (`171.020 [Repealed by ...]`, also a list or range of numbers) and drops the chapter page's
  closing rule (fifteen underscores before the end of the page or the next page furniture).
  Re-measured over all 39,002 `statutes/ors-*.md` documents on `50f77ca4b4`, by direct count:

  | | issue (at `6fe545cfb2`, 37,534 docs) | `50f77ca4b4` | this change |
  |---|---|---|---|
  | text contains another section's heading, where that section has its own document | 3,641 | **0** (fixed by #454's any-width pattern; documents already regenerated) | 0 |
  | text contains another section's bracket stub | 9,755 | **8,435** (767 in chapters 1 to 99, 7,668 in 100 and up) | **23** (all held, see below; 28 more matches by the raw pattern are citations with an editorial bracket such as `ORS 196.905 [renumbered 196.921]`) |
  | text ends in six or more underscores | 1,052 | **525** | **6** (5 end in the seventy-eight underscore rule that brackets a quoted compact or table inside the section, left on purpose; 1 is a held document) |

  8,774 documents changed (8,797 were trimmed in the first pass; 23 were restored, see below). In
  every one the new `## Full text` is a strict prefix of the old one (checked for all 8,774;
  1,563,453 characters removed in all), and everything outside the Full text block is
  byte-identical in the trim commit. 6,642 of them, and 3,737 further documents whose derived
  years were already stale, then had `enacted` and `last_amended` re-derived by
  `enrich_statutes.py` (derived from the history brackets).

  What the trim removed besides stubs and the closing rule, stated plainly: the tail after a
  section's own text is cut wherever the next stub begins, so 547 documents (by the pattern
  "tail ends in a parenthesised capitalised heading", e.g. `ors-109.119`
  "(Adjudications of Parentage)", `ors-133.539` "(Search and Seizure Pursuant to Warrant)")
  no longer carry the parenthesised subheading of the group that follows them, and 8 trimmed
  tails began with a part heading or a `CHAPTERS n TO m [Reserved for expansion]` line. Those
  headings belong to the next section or group, not to the section they were glued to; the
  slicer code for them did not change, but the documents are shorter where a stub preceded them.

  HELD, not trimmed: 23 documents whose overrun carries 25 Legislative Counsel `Note:` blocks
  (verbatim session-law text) that exist in no other document: `ors-127.765`, `137.286`,
  `188.125`, `188.140`, `195.125`, `222.183`, `238a.475`, `284.720`, `311.701`, `314.140`,
  `319.420`, `358.509`, `358.528`, `430.233`, `454.380`, `459.350`, `469.619`, `469b.403`,
  `476.290`, `498.504`, `675.063`, `676.760`, `679.525`. Trimming them would delete the notes
  from the corpus, so they stay as on `50f77ca4b4` (listed in
  `_meta/ors-section-bounds-held.txt`; the gate reports them as held and fails on a stale
  entry, the backfill refuses any trim that removes a note found nowhere else). Until such notes
  have a home, regenerating one of these documents with the fixed `snapshot_slice` would drop
  its notes. Not changed on purpose: Legislative Counsel notes, second prints of a section
  operative later, and the seventy-eight underscore rule inside a section.
  New independent gate `src/check_ors_section_bounds.py --check` (and `--selftest`, in
  `tests/gates.py`, PR tier) reads only the committed documents, not `snapshot_slice`, so it
  can see what the generator and `verify_provenance` agree on by construction.
  `src/backfill_ors_section_bounds.py` is the one-off that re-sliced the documents.

- `repo_lib.snapshot_slice` now ends a section at the next section in ANY chapter. The
  next-section pattern required a three-digit chapter and a three-digit tail, so in every
  chapter below 100 (and 72A/74A) a slice ran on to the next part heading or the end of the
  page: 24.330 carried all of 24.335, 24.260 carried 24.265 through 24.335. Re-sliced from the
  cached snapshots (no network) with `src/backfill_ors_slice_end.py`: 4,334 documents lose
  later sections' text (585 of them new in this change, 3,749 already on main). A number that is itself cited
  ("ORS 195.300, 195.305 Foo") no longer ends a section either; that had cut 93.040, 105.464,
  243.144 and 657.435 short, and they are extended. 290 three-digit-chapter documents that
  carry only a trailing part heading are a separate, older defect and are not touched here.
- `src/catalog_ors.py` `XREF_RE` masks a catchline cross-reference to a chapter of any width.
  In a chapter below 100, "Definitions for ORS 24.350 to 24.400." was cut at "ORS", and a
  cross-chapter citation to such a chapter cut the title likewise (133.721 "Definitions for
  ORS 41.910 and"). 210 titles in 54 chapters are corrected in the catalog and in 209 documents
  (`src/backfill_ors_titles.py`), including 1.194, which `catalog_ors --selftest` had pinned
  at the truncated "Definitions for ORS". Titles ending in "or" before the next number
  (307.155, 90.720, 707.020 and 34 more) are the same shape with a different join word and are
  not changed here.
- `src/link_graph.py` no longer reads a dotted policy number as an ORS citation: DAS policies
  70.005.02 and 70.005.05 gained a false "implements ORS 70.005" edge (limited-partnership
  definitions) once chapter 70 was mirrored, and 13 other policies and EO 19-03 carry the same
  shape (40.010.02, 105.040.001). A bare number followed by ".<digit>" is skipped; a
  prefixed "ORS" citation resolves as before. 16 documents lose one false edge each.

- `repo_lib.snapshot_slice` no longer anchors an ORS section on a later citation of it: a number
  right after "ORS", "and", "to", "or", "section(s)" or a comma is skipped as a heading
  candidate (74A.1030, 74A.1040, 31.262 and 105.462 were anchored on a citation and refused or
  mis-sliced). Measured against all 39,224 catalog rows: the slice of no already-ingested
  section changes. 105.462 is ingested. 74A.1030, 74A.1040 and 31.262 stay not ingested on
  purpose, for a different reason now recorded in their `note`: `snapshot_slice` does not end
  a section at the next one in a chapter numbered below 100 (and, in the UCC chapters, for
  four-digit section numbers), so their slices carry 8, 5 and 4 later sections' text. The
  same defect is already in the committed text of other documents in those chapters.
- `src/catalog_ors.py`: a section-group heading printed with a colon ("PERFORMANCE OF LEASE
  CONTRACT: REPUDIATED, SUBSTITUTED AND EXCUSED") was not recognized as a heading and was glued
  onto the preceding title. 72A.3100 and five chapter 77 titles are corrected in the catalog and
  in their documents (`src/backfill_ors_titles.py`). Admitting ":" changes exactly those six
  titles across all committed chapter snapshots; chapters 74A and 131A carry no such text.

- `src/ingest_ors.py` no longer refuses a short, complete section as "no section body found":
  24.335 (111 characters) and 587.010 (102) were withheld by a flat 120-character floor and
  are now ingested. A short slice is accepted only when ORS's catchline terminator and text
  after it are present; a TOC row stays refused. Refusals by the anchor check now quote the
  catalog title and the catchline words the anchor found (31.262, 67.042 and 67.600 stay
  refused; see their `note` in `_meta/catalog/ors.yml`).

- Catalog `title` divergences from their own printed catchline (#286): the TOC parser's
  `XREF_RE` widened to also mask "to"-joined section ranges, not just "and"-joined lists,
  fixing the truncation/heading-theft bug at its cause (`src/catalog_ors.py`). Of the 27
  already-ingested sections whose catalog title diverged from `anchor_ok`'s word-for-word
  check, 6 resolved by widening that check's own inflection tolerance and 18 more are
  hand-corrected here against each section's own body catchline
  (`src/backfill_ors_286_titles.py`), updating `title`, the `# {title}` heading, and the
  "At a glance" line in each affected `statutes/ors-*.md`. Three rows (341.305, 315.123,
  470.540) are deliberately left diverging: the printed source itself carries the defect
  (a typo; a line-wrap hyphenation artifact) and the catalog title was already correct —
  writing the source's own artifact into a curated field to make a mechanical check pass
  would be the fabrication this corpus's Access-failure/Upstream-drift split exists to
  prevent.

## [2026-07-18] (3)

### Added

- 9 more DAS-associated ORS chapters, full text per section, via the new
  `src/catalog_ors.py` (TOC discovery) + existing `src/ingest_ors.py` pipeline: 240
  (State Personnel Relations, 64), 276 (Public Facilities, 99), 278 (Insurance for
  Public Bodies, 22), 279A (Public Contracting — General Provisions, 51), 279B (Public
  Procurements, 46), 279C (Public Improvements, 104), 282 (Public Printing, 16), 283
  (Interagency Services, 45), 292 (Salaries and Expenses of State Officers and
  Employees, 54) — 501 sections. 10 further catalog entries marked `not_sliceable`
  (no section body in the chapter text). Corpus now spans every ORS chapter the
  Department of Administrative Services derives authority from or administers policy
  under. Verified-by @morficflux (machine verification; human review pending).

## [2026-07-18] (2)

### Added

- Whole-chapter ingestion via the new `src/ingest_ors.py` pipeline: 567 section
  documents across chapters 183 (48), 184 (114), 192 (126), 291 (86), 293 (157), and
  the remainder of 276A (36) — full text per section, sliced from the Legislature's
  chapter HTML (2025 Edition) with the same shared slicing the verifier uses. 5 catalog
  entries marked `not_sliceable` (no section body in the chapter text — renumbered/
  repealed or TOC-noise entries) and intentionally not ingested. Verified-by
  @morficflux (machine verification; human review pending).

## [2026-07-18] — full-text-first migration

### Changed

- All state-authored documents in this knowledge body migrated to the full-text-first
  content policy: complete verbatim source text now lives under each file's
  `## Full text` section (generated from the committed source snapshots; page furniture
  stripped and recorded in `conversion_notes`); inline [VERBATIM]/[SUMMARY] tags retired;
  curator content confined to At a glance / Curator notes / Cross-references;
  `content_mode: verbatim`. Source hashes unchanged (snapshots were fetched 2026-07-17/18;
  not re-fetched). CI now verifies every full-text line against the snapshot in order,
  plus a completeness coverage check.

## [2026-07-17]

### Added

- ors-276a.300, ors-276a.303, ors-276a.306 (2025 Edition): initial ingest from the
  chapter 276A HTML (shared snapshot ors-chapter-276a.html, sha256 b4adecc9…).
  Verified-by @morficflux.
