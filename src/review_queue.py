#!/usr/bin/env python3
"""Generate REVIEW.md — the single place listing everything that needs human
intervention or review. DERIVED, never hand-edited: every entry is computed from
ground truth already in the repo (frontmatter fields, body markers, catalog
statuses), so regenerating after any change keeps it complete and current.

  python3 src/review_queue.py           # regenerate REVIEW.md
  python3 src/review_queue.py --check   # exit 1 if committed REVIEW.md is stale (CI)
  python3 src/review_queue.py --selftest  # every rule, watched failing
"""
import re
import sys
from pathlib import Path

import yaml

# The three catalog keys a Bulletin-set legal status is written under, IMPORTED rather than
# respelled here. `legal_status.py` is their one writer (ADR 0006) and a second spelling of
# a key is how a reader silently stops finding what the writer writes -- the arrangement
# `CADENCES`/`recheck` and `CURATED_KEYS`/`FIELDS` already use in this repo.
from catalog_oar import CLAIMED_ELSEWHERE_DIVISION_MARK, CONFIRMED_EMPTY_DIVISION_MARK, display_note
from legal_status import (ACTION_KEY, CATALOG_KEY, END_KEY, NOTICE_KEY, catalog_rules, held_as, history_line,
                          sunset_records)
from repo_lib import REPO_ROOT, Checks, content_files, parse_frontmatter
# THE INGEST-STATUS WORDS THIS QUEUE MUST SURFACE, IMPORTED RATHER THAN RESPELLED (#336):
# `("renumbered", "not_served", "not_sliceable")` used to be this module's own literal,
# missing `needs_registry` with nothing gating the omission -- a row an agency-registry
# quarantine is blocking never reached the one place ADR 0006 says it needs to (a person
# who can fix the registry). ingest_status.py declares the partition once and this reads it.
import ingest_status  # noqa: E402
# The toolkit's render-and-compare: missing, unreadable, stale and current kept apart,
# and never raising (corpus-toolkit repo.check_generated). Replaces a hand-rolled compare
# that 22 scripts each carried (card 3 of the 2026-09-02 review).
from corpus_toolkit.repo import check_generated as _tk_check_generated  # noqa: E402

OUT = REPO_ROOT / "REVIEW.md"
TODO_MARK = "TODO: human verification required"

# doc_types where a rule/policy/procedure/standard with zero graph edges is a red
# flag: link_graph.py should have found an authority citation (or a naming-pair,
# for procedures) for every one of these. An unlinked doc usually means the
# citation text didn't match the extractor's patterns and needs a human look.
LINKABLE_DOC_TYPES = {"rule", "policy", "procedure", "standard"}
REL_KEYS = ["implements", "implemented_by", "references_external", "related", "supersedes"]


def eo_date_sequence_breaks():
    """Executive orders whose signature date contradicts their own order number.

    Numbers are assigned sequentially within a year, so a higher number carrying an
    earlier date means at least one of the two dates was misread. This is INDEPENDENT
    of how any date was parsed, which is the point: `parse_signed_date` cross-checks a
    date against the YEAR in its own id, so it cannot notice a wrong day. This check
    can, and it is what surfaced the OCR day-truncation bug ("3I day of October" read
    as the 3rd rather than the 31st).

    It is a SIGNAL, not an oracle — orders do occasionally get signed out of numeric
    order. Companion documents (eo-YY-NN-amended and friends) legitimately post-date
    the order they amend, so only plain eo-YY-NN orders are compared.
    """
    dated = {}
    for path in sorted((REPO_ROOT / "executive-orders").glob("eo-*.md")):
        m = re.fullmatch(r"eo-(\d{2})-(\d+)", path.stem)
        if not m:
            continue                       # companion/amended doc — not in the sequence
        fm, _ = parse_frontmatter(path)
        if fm.get("effective_date"):
            dated.setdefault(m.group(1), []).append(
                (int(m.group(2)), path.stem, str(fm["effective_date"])))

    breaks = []
    for yy in sorted(dated):
        seq = sorted(dated[yy])
        for (_, id1, d1), (_, id2, d2) in zip(seq, seq[1:]):
            if d2 < d1:
                breaks.append((id2, f"signed {d2}, but the preceding order `{id1}` is "
                                    f"dated {d1} — order numbers are sequential, so one "
                                    f"of the two dates is misread; check both signature "
                                    f"blocks against the source PDFs"))
    return breaks


# `needs_registry` is pulled out of the shared partition into its own review-queue section
# (see `scan()`/`render()` below): it is a quarantine RESOLVED BY A PERSON FIXING THE AGENCY
# REGISTRY, a different remedy from "OARD served a different rule number, verify the
# mapping" -- the remedy the "renumbered" section's own heading and prose name, and the only
# one true of `renumbered`/`not_served`/`not_sliceable`. Lumping a fourth status with a
# materially different fix into that section would name the wrong remedy for the one reader
# who can act on it.
_REGISTRY_STATUSES = ("needs_registry",)


def oar_review_items(oar: dict, statuses=None) -> list:
    """(label, note) for every OAR catalog rule whose ingest status is in `statuses` --
    `ingest_status.REVIEW_QUEUE_INGEST_STATUSES` (#336) by default, read rather than
    restated, so a status that partition adds reaches REVIEW.md the same run it reaches
    every other reader, instead of needing a matching edit here that nothing would enforce.
    `scan()` calls this twice, once per statuses subset, so `needs_registry` (a different
    remedy -- see `_REGISTRY_STATUSES` above) lands in its own section rather than the
    renumbered/not_served/not_sliceable one."""
    if statuses is None:
        statuses = ingest_status.REVIEW_QUEUE_INGEST_STATUSES
    out = []
    for c in oar["chapters"]:
        for d in c["divisions"]:
            rules = d.get("rules")
            if not isinstance(rules, list):
                continue
            for r in rules:
                if r.get("status") in statuses and not r.get("versions"):
                    # a row that lists `versions` (#439) is a number several rules share, each
                    # mirrored as its own document: resolved, nothing for a person to verify.
                    # display_note() drops merge_divisions's carry-forward history suffix
                    # (#270 follow-up) -- redundant here, since a renumbered/not_served/
                    # not_sliceable/needs_registry row's own note already says why it's
                    # absent from OARD's current listing under this number, and the
                    # truncation below was pushing THAT fact out to make room to say it twice.
                    out.append((f"OAR {r['number']}",
                                f"{r['status']}: {display_note(r.get('note', ''))[:90]}"))
    return out


def force_items(oar: dict) -> list:
    """(label, note) for every rule the Bulletin took out of force.

    A CLAIM ABOUT LEGAL FORCE REACHES A PERSON (ADR 0006, #229). An amendment is a text refresh
    the provenance chain verifies and it re-ingests on its own; a repeal or a suspension is a
    statement about Oregon law, so it is listed here rather than applied silently. READ off the
    catalog row, never re-derived: `src/legal_status.py` is the one writer, and a second module
    deciding what a filed action means is the drift its gate exists to refuse."""
    return [(f"OAR {held_as(r)}",
             f"{r.get(ACTION_KEY)}{f' through {r[END_KEY]}' if r.get(END_KEY) else ''} — the document is "
             f"stamped `status: {r[CATALOG_KEY]}` and stays retrievable; filed in {r.get(NOTICE_KEY)}")
            for r in catalog_rules(oar) if r.get(CATALOG_KEY) is not None]


def undecided_sunset_item(body: str):
    """The review line for a rule whose History prints a sunset that the History does not
    place (`legal_status.sunset_records()` kind `undecided`, #444), or None. READ off the
    History through the one classifier, never a second reading of it. Such a sunset is not
    counted, so the rule keeps the status it had; a person decides whether it is the rule's."""
    line = history_line(body) or ""
    if not any(k == "undecided" for _, k in sunset_records(line)):
        return None
    return ("History prints a sunset it does not place (a `Renumbered from` above it, no "
            "bracketed old record and no repeat of the old document after it), so the sunset is "
            "NOT counted and the status is unchanged; confirm or repeal. History: "
            + line.strip())


def scan():
    q = {
        "exception": [],   # content_exception docs — zero machine verification
        "todo": [],        # explicit TODO markers in bodies/frontmatter
        "pending": [],     # status proposed/draft docs
        "migration": [],   # migration_pending
        "discrepancy": [], # curator-noted source/listing discrepancies
        "unlinked": [],    # rule/policy/procedure/standard with zero graph edges
        "eo_sequence": [], # EO signature dates that contradict their own numbering
        "sunset": [],      # rules whose History prints a sunset it does not place (#444)
    }
    # OAR rules that are CORRECT non-links (chapter-level or not-ingested authority)
    # are aggregated per chapter — at mass-import scale, thousands of itemized
    # correct non-links would drown the real linker gaps this section exists to
    # surface. {chapter: [chapter_level_count, not_in_corpus_count]}
    rule_nonlink = {}
    body_counts = {}
    for path in content_files():
        rel = str(path.relative_to(REPO_ROOT))
        fm, body = parse_frontmatter(path)
        top = rel.split("/")[0] if "/" not in rel.split("/", 2)[0] else rel
        body_key = "/".join(rel.split("/")[:-1])
        body_counts[body_key] = body_counts.get(body_key, 0) + 1
        if fm.get("content_exception"):
            q["exception"].append((rel, fm["content_exception"]))
        if fm.get("migration_pending"):
            q["migration"].append((rel, "legacy mixed-mode content awaiting full-text migration"))
        raw = path.read_text()
        if TODO_MARK in raw:
            for line in raw.splitlines():
                if TODO_MARK in line:
                    q["todo"].append((rel, line.strip()[:140]))
                    break
        if fm.get("status") in ("proposed", "draft"):
            q["pending"].append((rel, f"status: {fm['status']} — {fm.get('source_version', '')[:80]}"))
        if fm.get("doc_type") == "rule" and "Sunset on" in body:
            note = undecided_sunset_item(body)
            if note:
                q["sunset"].append((rel, note))
        if "Date discrepancy" in body:
            q["discrepancy"].append((rel, "document's printed date differs from the listing of record (see Curator notes)"))
        if fm.get("doc_type") in LINKABLE_DOC_TYPES:
            rels = fm.get("relationships") or {}
            if not any(rels.get(k) for k in REL_KEYS):
                # A rule whose own legal_authority cites only chapter-level or
                # not-ingested statutes is a correct non-link — say so, instead of
                # implying a linker gap that needs manual fixing.
                auth = fm.get("legal_authority") or []
                sectionless = [a for a in auth
                               if re.fullmatch(r"ORS \d{1,3}[A-Z]?", a)]
                if auth and fm["doc_type"] == "rule":
                    ch = fm["id"].split("-")[1]
                    counts = rule_nonlink.setdefault(ch, [0, 0])
                    if sectionless and len(sectionless) == len(auth):
                        counts[0] += 1
                    else:
                        counts[1] += 1
                else:
                    why = (f"{fm['doc_type']} has zero relationship edges — "
                           "link_graph.py found no authority citation "
                           "(or naming pair) to resolve; add/verify one manually")
                    q["unlinked"].append((rel, why))

    q["eo_sequence"] = eo_date_sequence_breaks()

    # catalog-derived items
    cat_items = {"not_sliceable": [], "renumbered": [], "registry": [], "gaps": [], "eo": [],
                 "force": []}
    eo_path = REPO_ROOT / "_meta/catalog/eo.yml"
    if eo_path.exists():
        eo = yaml.safe_load(eo_path.read_text())
        for o in eo.get("orders", []):
            if "human review" in str(o.get("duplicate_note", "")):
                cat_items["eo"].append(
                    (o["id"], f"two listing rows with different bytes "
                              f"({o['file_ref']} vs {', '.join(o.get('duplicate_file_refs', []))}) "
                              f"— confirm which file is the order of record"))
            if o.get("status") in ("fetch_failed", "not_pdf"):
                cat_items["eo"].append((o["id"], f"{o['status']}: {o.get('note', '')[:90]}"))
            if o.get("listing_metadata_mismatch"):
                cat_items["eo"].append((o["id"], o["listing_metadata_mismatch"][:130]))
    ors = yaml.safe_load((REPO_ROOT / "_meta/catalog/ors.yml").read_text())
    for c in ors["chapters"]:
        for s in c["sections"]:
            if s.get("status") == "not_sliceable":
                cat_items["not_sliceable"].append((f"ORS {s['number']}", s.get("note", "")[:100]))
    oar = yaml.safe_load((REPO_ROOT / "_meta/catalog/oar.yml").read_text())
    _non_registry = tuple(s for s in ingest_status.REVIEW_QUEUE_INGEST_STATUSES
                          if s not in _REGISTRY_STATUSES)
    cat_items["renumbered"].extend(oar_review_items(oar, _non_registry))
    cat_items["registry"].extend(oar_review_items(oar, _REGISTRY_STATUSES))
    cat_items["force"] = force_items(oar)
    for c in oar["chapters"]:
        for d in c["divisions"]:
            rules = d.get("rules")
            if isinstance(rules, list):
                if not rules and d.get("status") == "not_ingested":
                    # #270: discovery reads OARD directly now, not oregon.public.law, and
                    # merge_divisions() marks the two ways it mechanically confirms a
                    # division holds zero rows of its OWN -- already claimed under
                    # another row (chapter or division), or OARD's own page saying so.
                    # Both are resolved, not a gap; only an unmarked empty division (a
                    # row some OTHER writer left this way, never touched by discovery)
                    # still means "could not enumerate mechanically."
                    note = d.get("note") or ""
                    if CLAIMED_ELSEWHERE_DIVISION_MARK in note or CONFIRMED_EMPTY_DIVISION_MARK in note:
                        continue
                    cat_items["gaps"].append(
                        (f"OAR chapter {c['chapter']} division {d['division']} ({d['title'][:50]})",
                         "no rules enumerated under this division by any discovery pass "
                         "— needs a human look directly at the OARD chapter page "
                         "(secure.sos.state.or.us/oard)"))
            elif d.get("status") == "not_ingested":
                cat_items["gaps"].append(
                    (f"OAR chapter {c['chapter']} division {d['division']} ({d['title'][:50]})",
                     "division never enumerated"))

    # aggregate the correct-non-link rules per chapter (see rule_nonlink above)
    for ch in sorted(rule_nonlink):
        cl, nc = rule_nonlink[ch]
        parts = []
        if cl:
            parts.append(f"{cl} cite only chapter-level authority (no section to link to)")
        if nc:
            parts.append(f"{nc} cite authority not in the corpus (repealed or un-ingested chapter)")
        q["unlinked"].append((f"rules/{ch}/ ({cl + nc} rules)",
                              "correct non-links — " + "; ".join(parts) +
                              "; per-rule detail in each file's legal_authority"))
    return q, cat_items, body_counts


def render(q, cat_items, body_counts):
    L = ["# Review queue — items needing human intervention",
         "",
         "**Generated by `src/review_queue.py` — do not edit by hand.** Every entry is",
         "derived from ground truth in the repo (frontmatter, body markers, catalogs);",
         "resolve an item at its source and regenerate. CI fails if this file is stale.",
         ""]

    def section(title, why, items, fmt=lambda a, b: f"- `{a}` — {b}"):
        L.append(f"## {title} ({len(items)})")
        L.append("")
        L.append(why)
        L.append("")
        for a, b in sorted(items):
            L.append(fmt(a, b))
        if not items:
            L.append("_(none)_")
        L.append("")

    # Executive orders are aggregated: hundreds of pre-digital orders are image-only
    # scans by nature; itemizing each would drown the section. The catalog carries the
    # per-order detail (text_layer field).
    eo_exc = [x for x in q["exception"] if x[0].startswith("executive-orders/")]
    other_exc = [x for x in q["exception"] if not x[0].startswith("executive-orders/")]
    if eo_exc:
        other_exc.append(
            (f"executive-orders/ ({len(eo_exc)} documents)",
             "image-only scans or unusable OCR layers — metadata stubs only; resolvable "
             "only by an OCR + human-verification pass; per-order detail in "
             "`_meta/catalog/eo.yml` (`text_layer` field)"))
    section("Documents with NO machine verification — highest review priority",
            "These carry `content_exception`: their sources are image-only scans or binary "
            "forms, so nothing diffs them against a snapshot. A human must check each "
            "against its `source_url`. Resolve by OCR + full-text migration, or confirm "
            "the summary and record review in the file.",
            other_exc)

    section("Explicit TODO markers",
            f"Files containing `{TODO_MARK}` — usually inserted by a source refresh: "
            "effective/version dates must be re-transcribed by a human from the changed "
            "source (HC-1 forbids assuming them). Resolve by editing the file and removing "
            "the marker.",
            q["todo"])

    section("Pending drafts — not current policy",
            "Documents whose own source (or the listing of record) marks them "
            "draft/proposed. No action needed until the upstream finalizes them "
            "(`/check-updates` will notice); review only if you need to know what's coming.",
            q["pending"])

    section("Rules whose sunset the History does not place",
            "Under the owner's 2026-12-11 decision (#444) a sunset counts only in the rule's "
            "OWN record. These Histories print one that is neither in a bracketed old record "
            "nor the repeated History of a predecessor document, yet follow a `Renumbered "
            "from`, so the text does not say whose it is. The sunset is not counted and the "
            "rule keeps the status it had; the supervisor's ruling is reversible. Confirm "
            "against the Oregon Bulletin or OARD, then say so on #478 (the issue filed for 150-309-0260).",
            q["sunset"])

    section("Source/listing discrepancies",
            "The document prints a different date than its listing of record (known site "
            "typos). This repo records what the document prints; each file's Curator notes "
            "explain. Review once; no fix needed unless upstream corrects itself.",
            q["discrepancy"])

    section("Unlinked rules/policies/procedures/standards — no graph edges",
            "`src/link_graph.py` found no authority citation (or, for procedures, no "
            "`_PR` naming match) connecting this document to anything else in the "
            "corpus. Itemized entries usually mean the source's authority text doesn't "
            "match the extractor's citation patterns — check the source and either fix "
            "the citation text or add a hand-authored relationship. Per-chapter "
            "aggregate entries are rules whose own cited authority is chapter-level or "
            "not in the corpus — correct non-links, nothing to fix.",
            q["unlinked"])

    section("Executive-order dates that contradict their own numbering",
            "Order numbers are assigned sequentially within a year, so a higher number "
            "carrying an earlier signature date means one of the two dates was misread — "
            "usually OCR damage to the signature block, which is the least reliable part "
            "of a scanned order. This check is independent of the parser (which validates "
            "a date against the YEAR in its id and therefore cannot see a wrong day), and "
            "it is what surfaced the day-truncation bug. Not every entry is an error: "
            "orders are occasionally signed out of numeric order. Resolve by reading both "
            "signature blocks against the source PDFs and correcting or nulling the wrong "
            "one; `python3 src/recheck_eo_signed_dates.py` re-derives dates from the "
            "committed extractions.",
            q["eo_sequence"])

    section("Catalog: sections with no sliceable body",
            "ORS catalog entries whose section text couldn't be found in the chapter HTML "
            "(likely renumbered/repealed or TOC noise). Verify against the printed ORS if "
            "any of these numbers matter; otherwise they stay intentionally not ingested.",
            cat_items["not_sliceable"])

    section("Rules the Oregon Bulletin took out of force — verify each",
            "The Bulletin is the official monthly digest of rule filings, and these are the "
            "rules it repealed or suspended that this corpus holds. Per ADR 0006 the "
            "document is MARKED and KEPT: every citation pointing at it still resolves, and "
            "its `status` frontmatter now says it is not current text. An amendment is a "
            "text refresh that re-ingests on its own; a claim about legal FORCE is not "
            "applied silently, which is why these are listed here. A SUSPENSION IS NOT A "
            "REPEAL — a line names its last day where the filing states one, and "
            "`python3 src/legal_status.py --mark` takes the mark back once a Bulletin is "
            "read after that day. Derived from "
            "`_meta/catalog/oar.yml` (`legal_status`), written by "
            "`python3 src/legal_status.py --mark`; verify each against the bulletin named "
            "beside it and record the review in the file.",
            cat_items["force"])

    section("Catalog: renumbered / repealed rules (auto-resolved — verify mappings)",
            "OARD served a different rule number than requested; documents were filed "
            "under the served number and the mapping recorded. Spot-check that the "
            "mappings look right.",
            cat_items["renumbered"])

    section("Catalog: rules quarantined by an agency-registry gap",
            "Ingest withdrew these documents rather than write them: enrichment could not "
            "resolve the rule's chapter to an agency registry row (or the row it found "
            "carries no `oar_name`), so nothing is served under this number yet. Unlike the "
            "section above, the fix here is not verifying a mapping OARD already served --"
            " it's fixing `_meta/catalog/agencies.yml` (run `python3 src/catalog_agencies.py "
            "--refresh`, or add the missing `oar_name`) and then re-running "
            "`python3 src/ingest_oar.py` so the quarantine clears.",
            cat_items["registry"])

    section("Known enumeration gaps",
            "Corpus areas we know exist upstream but could not enumerate mechanically.",
            cat_items["gaps"])

    section("Executive-order catalog anomalies",
            "Oddities in the /gov/eo listing of record recorded by `src/ingest_eo.py` "
            "(duplicate rows with different file bytes, rows whose printed Year/Number "
            "metadata contradicts the filename, fetch failures). The repo trusts the "
            "filename (descriptions agree with it); spot-check each once against the "
            "official page.",
            cat_items["eo"])

    # Agency-profile curation debt: agencies whose data is in-repo but whose context
    # (governance class / publication status) is still a stub.
    prof_items = []
    prof_path = REPO_ROOT / "_meta/agency-profiles.yml"
    if prof_path.exists():
        profiles = (yaml.safe_load(prof_path.read_text()) or {}).get("profiles", {})
        content_agencies = set()
        for path in content_files():
            try:
                fm, _ = parse_frontmatter(path)
            except ValueError:
                continue
            if fm.get("agency") in profiles:
                content_agencies.add(fm["agency"])
        for a in sorted(content_agencies):
            p = profiles.get(a, {})
            gaps = []
            if p.get("governance") == "unclassified":
                gaps.append("governance unclassified (needs a class + citation basis)")
            if p.get("policies_published") == "unknown":
                gaps.append("policies_published unknown (where does this agency publish?)")
            if gaps:
                prof_items.append((f"_meta/agency-profiles.yml ({a})", "; ".join(gaps)))
    section("Agency profiles needing curation",
            "These agencies have in-repo content but their profile "
            "(`_meta/agency-profiles.yml`) still carries stub values — the model gets "
            "their data without its context until a human fills governance (with a "
            "citation) and publication status.",
            prof_items)

    if q["migration"]:
        section("Legacy migration pending", "Mixed-mode content awaiting full-text migration.",
                q["migration"])

    L += ["## Standing item: human verification stamps",
          "",
          "`verified_by`/`last_verified` are written empty at ingestion time (AGENTS.md:",
          "never a stamp nobody earned) and stay that way until a human reads the document",
          "against its official source. When you review a file, update its `last_verified`",
          "to that date — that is the attestation the review gates call for. Corpus size",
          "by directory:",
          ""]
    for k in sorted(body_counts):
        L.append(f"- `{k}/`: {body_counts[k]} documents")
    L.append("")
    return "\n".join(L)


def cmd_selftest() -> int:
    """Proof that `oar_review_items` reads the shared partition rather than restating it
    (#336), and the concrete finding it was filed over: a `needs_registry` row reaches
    REVIEW.md today. Uses `repo_lib.Checks` -- the shared selftest scaffolding every other
    `--selftest` in this repo prints its PASS/FAIL lines and tallies through, rather than a
    hand-rolled fails-list whose printed verdict can drift from what was actually asserted."""
    check = Checks()
    fixture = {"chapters": [{"chapter": "1", "divisions": [{"division": "1", "rules": [
        {"number": "1-1-0001", "status": "needs_registry", "note": "registry gap"},
        {"number": "1-1-0002", "status": "ingested", "note": "in force"},
    ]}]}]}
    got = {label for label, _ in oar_review_items(fixture)}
    check("a needs_registry row must reach the review queue (#336's concrete finding)",
          "OAR 1-1-0001" in got)
    check("an ingested (held, in-force) row must not",
          "OAR 1-1-0002" not in got)

    # A word ADDED to the shared partition must change this function's answer on its own --
    # a hardcoded tuple here could not, no matter what ingest_status declares.
    orig = ingest_status.REVIEW_QUEUE_INGEST_STATUSES
    ingest_status.REVIEW_QUEUE_INGEST_STATUSES = orig + ("ingested",)
    try:
        widened = {label for label, _ in oar_review_items(fixture)}
    finally:
        ingest_status.REVIEW_QUEUE_INGEST_STATUSES = orig
    check("oar_review_items must read ingest_status.REVIEW_QUEUE_INGEST_STATUSES rather "
          "than restate it -- widening it must change the answer",
          "OAR 1-1-0002" in widened)

    # A registry quarantine gets its OWN section rather than being lumped into the
    # renumbered/not_served/not_sliceable one, which names a different remedy (a mapping
    # to spot-check, not a registry to fix) -- see `_REGISTRY_STATUSES` above.
    non_registry = tuple(s for s in ingest_status.REVIEW_QUEUE_INGEST_STATUSES
                         if s not in _REGISTRY_STATUSES)
    registry_only = {label for label, _ in oar_review_items(fixture, _REGISTRY_STATUSES)}
    renumbered_only = {label for label, _ in oar_review_items(fixture, non_registry)}
    check("a needs_registry row lands in the registry-quarantine bucket",
          "OAR 1-1-0001" in registry_only)
    check("...and not in the renumbered/not_served/not_sliceable bucket",
          "OAR 1-1-0001" not in renumbered_only)

    # #439: a number several different rules share is `not_sliceable` BECAUSE each rule is its own
    # versioned document (resolved, nothing for a person to verify); one with no versions is not.
    shared = {"chapters": [{"chapter": "1", "divisions": [{"division": "1", "rules": [
        {"number": "1-1-0003", "status": "not_sliceable", "note": "search page"},
        {"number": "1-1-0004", "status": "not_sliceable", "note": "shared",
         "versions": [{"id": "oar-1-1-0004-v1", "rsn": "1", "path": "p"}]},
    ]}]}]}
    got = {label for label, _ in oar_review_items(shared)}
    check("a not_sliceable row with no versioned document is still queued",
          "OAR 1-1-0003" in got)
    check("...one whose rules are each mirrored as a versioned document is resolved, not queued",
          "OAR 1-1-0004" not in got)

    # #444 (owner, 2026-12-11): a sunset the History does not place is not counted, so a person
    # is shown each one. VERBATIM oar-150-309-0260 (undecided) and oar-808-005-0010 (own: it is
    # the rule's whole record, so it is NOT listed).
    undecided = ("History: REV 41-2024, minor correction filed 06/25/2024, effective 06/25/2024 "
                 "Renumbered from 150-309.360, REV 26-2016, f. 8-12-16, cert. ef. 9-1-16 RD 9-1997, "
                 "f. & cert. ef. 12-31-97 RD 8-1991, f. 12-30-91, cert. ef. 12-31-91 Sunset on "
                 "09-28-2017 Reverted to Sunset on 09-28-2017 TC 3-1980(Temp), f. & cert. ef. "
                 "5-20-80 150-310(Note) \n")
    own = ("History: Sunset on 09-28-2017 LCB 1-2000, f. & cert. ef. 2-1-00 LSCB 2-1995, f. 8-8-95, "
           "cert. ef. 8-15-95 LCB 2-1990, f. 7-27-90, cert. ef. 8-1-90 LCB 1-1988, f. 1-26-88, "
           "cert. ef. 2-1-88 \n")
    hit = undecided_sunset_item("## Full text\n\nText.\n\n" + undecided)
    check("a sunset the History does not place is listed, with the History quoted",
          hit is not None and "Sunset on 09-28-2017" in hit and "150-309.360" in hit)
    check("an own-record sunset is not listed",
          undecided_sunset_item("## Full text\n\nText.\n\n" + own) is None)
    check("the History is the last line that begins so: a rule's own text may hold one too",
          undecided_sunset_item("## Full text\n\nHistory: of the program.\n\n" + undecided) is not None)
    check("a body with no History is not listed", undecided_sunset_item("## Full text\n") is None)

    # LEGAL STATUS - NOT-A-RULE: two made-up marked rows
    marked = {CATALOG_KEY: "superseded", ACTION_KEY: "suspend", NOTICE_KEY: "B"}
    two = {"chapters": [{"divisions": [{"rules": [
        {"number": "1-1-0005", **marked, END_KEY: "2027-03-19"}, {"number": "1-1-0006", **marked},
        {"number": "1-1-0007"}]}]}]}
    stamped = " — the document is stamped `status: superseded` and stays retrievable; filed in B"
    check("a marked rule is listed, a suspension that ends by itself with its last day",
          force_items(two) == [("OAR 1-1-0005", "suspend through 2027-03-19" + stamped),
                               ("OAR 1-1-0006", "suspend" + stamped)])
    two["chapters"][0]["divisions"][0]["rules"][0]["served_as"] = "1-1-0008"
    check("...and one the state serves under another number, under that one",
          force_items(two)[0][0] == "OAR 1-1-0008")

    return check.report()


def main():
    if "--selftest" in sys.argv:
        sys.exit(cmd_selftest())
    q, cat_items, body_counts = scan()
    text = render(q, cat_items, body_counts)
    if "--check" in sys.argv:
        if not _tk_check_generated(OUT, text)[0]:
            print("REVIEW.md is stale — run: python3 src/review_queue.py")
            sys.exit(1)
        print("REVIEW.md is current.")
        return
    OUT.write_text(text)
    total = sum(len(v) for v in q.values()) + sum(len(v) for v in cat_items.values())
    print(f"REVIEW.md regenerated: {total} item(s) across "
          f"{sum(1 for v in list(q.values()) + list(cat_items.values()) if v)} active section(s)")


if __name__ == "__main__":
    main()
