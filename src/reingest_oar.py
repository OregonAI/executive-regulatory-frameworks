#!/usr/bin/env python3
"""The automatic re-ingest path for the Oregon Bulletin's TEXT actions (#230).

  python3 src/reingest_oar.py             # what this month's bulletin asks for, and why
  python3 src/reingest_oar.py --run       # re-ingest the amended rules, and those waiting
  python3 src/reingest_oar.py --check     # CI: the catalog records what the notice filed
  python3 src/reingest_oar.py --selftest  # CI: every rule --check enforces fires

WHY THIS EXISTS. ADR 0006 splits the Bulletin's filed actions on WHETHER THEY CHANGE TEXT
OR FORCE. An amendment is a text refresh the provenance chain already verifies, so a human
adds nothing by approving each one and it re-ingests here, unattended. A repeal or a
suspension is a claim about Oregon law: `legal_status.py --mark` records it and
`review_queue.py` puts it in front of a person. August 2026 was first read as 418 actions against
rules this corpus holds -- 318 amendments, 66 repeals, 34 suspensions -- and one issue per
rule was rejected against a 25-issue cap.

THE FAILURE THIS PATH IS BUILT NOT TO HAVE. `ingest_oar.py` used to write `status: current`
as a hardcoded literal into every document it created. Run over an amended rule the Bulletin
had also repealed, that literal RESURRECTS THE RULE -- publishing a false statement about
Oregon law under provenance, silently, with a source URL and a hash beside it. #228 moved
the decision into `legal_status.resolve()` and gated it; this module is the caller that
made the gate necessary, and it is built so the resurrection cannot happen by THREE
independent means, each watched failing in `--selftest`:

  1. IT NEVER SELECTS A RULE WHOSE FORCE CHANGED. `TEXT_ACTIONS` and
     `legal_status.FORCE_ACTIONS` partition `check_bulletin.ACTIONS` exactly, and
     `every-filed-action-is-text-or-force` fails on a verb in neither, in both, or in
     nothing -- so a NEW verb added upstream stops this path rather than defaulting into
     it. A rule that one bulletin both amends and takes out of force is refused as well.
  2. IT WRITES NO LEGAL STATUS OF ITS OWN. The status arrives from
     `legal_status.resolve(bulletin=...)`, whose first step returns a Bulletin-set status
     unchanged whatever else the caller supplies. There is no legal-status literal in this
     file, which `legal_status.py --check` enforces against the syntax tree rather than
     taking on trust.
  3. IT REFRESHES TEXT, PROVENANCE AND TITLE AND NOTHING ELSE. A re-ingest REPLACES THE `## Full text`
     SECTION, ITS PROVENANCE AND THE TITLE, leaving every other field the document holds -- relationships,
     upstream tracking, the enricher's derived frontmatter. Regenerating the whole document
     from `ingest_oar.doc_body()` would satisfy "the rule was re-ingested" by DELETING
     what other tools put there -- measured over just the 306 documents this month
     re-ingested: 1,187 authority citations and relationship entries in their frontmatter,
     2,374 edges of `_meta/graph.json`. That is the shape of criterion this repository
     refuses: one you can pass by throwing information away.

WHAT `--check` READS, AND WHY IT IS NOT SATISFIABLE BY DOING NOTHING. Every rule about a
catalog row that EXISTS is satisfied by a corpus that recorded no re-ingest at all. So the
gate reads the NOTICE -- the committed `_meta/bulletin-worklist.yml` -- and asks what the
catalog is missing, in both directions: a text action filed against a held rule and not
recorded is a rule served as though it had not changed, and a row citing this month's
bulletin for a filing the bulletin does not contain is a claim whose citation does not
support it. That is the same shape `legal_status.check_filings()` uses and for the same
reason.

WHAT A ROW RECORDS, AND WHY TWO KEYS. `reingest_action` and `reingest_notice` arrive
together or not at all. The notice alone cannot say WHICH filing was applied, and the
action alone is a fact about no particular month -- and this corpus keeps one month's
worklist at a time, so a row citing an earlier bulletin is one this run has nothing to read
against and is left alone rather than reported. They are deliberately NOT called `status`:
the OAR catalog already has two fields spelled that way and CONTEXT.md keeps two glossary
entries for them.

RE-RUNNING PRODUCES BYTE-IDENTICAL OUTPUT, AND IT IS A GATE RATHER THAN AN OBSERVATION.
`refresh()` is a pure function of (the document, the committed snapshot, the retrieval date,
the page's title): given the same four it returns the same bytes. So
`the-re-ingest-reproduces-its-document` re-runs it over every rule this month re-ingested,
against the SNAPSHOT ALREADY COMMITTED, and fails if the result differs from the committed
document by one byte. A re-run that drifted is caught by CI on the next push rather than by
somebody running the command twice and looking."""
import argparse
import contextlib
import hashlib
import io
import re
import sys
import tempfile
from collections import Counter, namedtuple
from datetime import date
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))

import yaml

import check_bulletin
import ingest_status
import legal_status
import oar_current_version
from oar_watch import CHANGED, Document, Watch, documents, load_texts, texts_taken
from rules_site import Page, RulesSite, SittingOver, WrongPage
# The one writer of a legal status, and the helpers this module would otherwise keep a
# second copy of. `report` says so in its own docstring -- "One printer, because both
# commands print the same shape and a second copy is where the two spellings drift
# apart" -- and the same argument covers `load_worklist` (one reader of one file that
# `check_bulletin.py` alone writes) and `_label` (one spelling of a path in a message).
from legal_status import (CATALOG_KEY, FORCE_ACTIONS, _label, catalog_rules, held_as,
                          load_worklist, report, rows_by_rule_number)
from enrich_oar import apply as enrich_apply
from enrich_oar import derive as enrich_derive
from enrich_oar import load_registry_by_chapter, parse_history
from html_to_text import html_to_text
from ingest_lib import flow_to_lines
from ingest_oar import from_todays_place, prints_no_text
from repo_lib import (REPO_ROOT, SNAPSHOT_DIR, Checks, content_hash, hash_snapshot,
                      normalize_volatile, rule_title_from_html, snapshot_slice, ws_only,
                      snapshot_text)

CATALOG = REPO_ROOT / "_meta/catalog/oar.yml"
# Read through `legal_status.load_worklist()`; named here only for the message
# `the-notice-is-readable` prints.
WORKLIST = legal_status.WORKLIST

# THE BULLETIN ACTIONS THAT CHANGE A RULE'S TEXT, and the whole of this path's mandate.
# ADR 0006: "An amendment is a text refresh the provenance chain already verifies, so it
# re-ingests automatically. A repeal or suspension is a claim about force and goes to a
# human." These three set NO legal status at all (CONTEXT.md, *Filed force action*).
#
# DECLARED, NOT DERIVED BY COMPLEMENT. Writing this as "every verb that is not a force
# action" would make a verb nobody has classified yet re-ingest AUTOMATICALLY on the day
# it is added upstream -- the dangerous default, chosen by omission. Declared, the two
# tables are checked against `check_bulletin.ACTIONS` for an EXACT partition, so a new
# verb stops this path and names itself instead.
TEXT_ACTIONS = ("adopt", "amend", "renumber")

# The one worklist state that means a document exists here to refresh. The other two --
# `missing_from_mirrored_chapter` and `chapter_not_mirrored` -- are a coverage gap and a
# boundary (ADR 0006, #227), and neither is a rule this path can re-ingest: there is
# nothing on disk to refresh and adopting one is a NEW document, which is `ingest_oar.py`'s
# job and not an automatic one.
#
# THIS IS THE FIELD'S VOCABULARY SPELLED A SECOND TIME, and `check_bulletin.py` writes it.
# A rename there would leave `select()` matching nothing, and a selection that matches
# nothing returns the same clean answer as one that matches everything -- the measurement
# error ADR 0006 records itself making, 121 rules wide. So `the-worklist-vocabulary-is-known`
# compares the two, and until it does this constant is not trusted.
HELD = "held"

# The two catalog keys a re-ingested row states, in the order they are written. Both or
# neither -- see the module docstring.
ACTION_KEY = "reingest_action"
NOTICE_KEY = "reingest_notice"
REINGEST_KEYS = (ACTION_KEY, NOTICE_KEY)

# A REFUSAL A ROW CAN CARRY (#245). `reingest_one` refuses for five reasons; one -- OARD
# unreachable -- clears on the next run, and the other four do not. Without somewhere to
# record them, a rule OARD permanently serves under a different number left
# `a-filed-text-action-is-re-ingested` red forever, reporting an UPSTREAM-AVAILABILITY fact
# under a rule that names a RECORDING failure. Two different things reading as one is the
# substitution ADR 0006 exists to refuse.
#
# The vocabulary is the INGEST one ingest_oar already writes -- not_served / renumbered /
# not_sliceable / needs_registry -- rather than a third, and these keys are deliberately NOT
# the re-ingest ones: a refusal that were spellable as a re-ingest would make
# `a-re-ingested-action-changes-text` stop meaning what it says.
#
# IMPORTED, NOT RESTATED (#336): this used to be its own three-word literal, omitting
# `needs_registry` with nothing gating the gap -- a legitimate refusal (the agency registry
# a rule's chapter would join has a gap a human resolves) reported the same way an invented
# word would be. `ingest_status.INGEST_REFUSAL_REASONS` declares once, for this reader and
# `review_queue.py`'s, which not-held-or-renumbered words apply; a word added there reaches
# both the moment it is declared.
#
# READ AT THE USE SITE (`check_recorded()` below), NOT BOUND TO A MODULE-LEVEL ALIAS
# (2026-09 review response): `review_queue.oar_review_items()` reads `ingest_status.X`
# fresh on every call, which is what lets its own selftest
# WIDEN the shared partition and watch the answer change -- a hardcoded tuple could not, no
# matter what `ingest_status` declares. A module-level `REFUSAL_REASONS = ingest_status.
# INGEST_REFUSAL_REASONS` binds the TUPLE OBJECT once, at import time; widening
# `ingest_status.INGEST_REFUSAL_REASONS` afterward rebinds THAT module's attribute and
# leaves this one pointing at the old tuple, so a test proving "this reads the partition,
# not a copy of it" the same way the other reader does could not be written against an
# alias -- it would need `is` identity instead (`legal_status.py`'s own precedent for a
# vocabulary it does NOT re-read per call). Reading `ingest_status.INGEST_REFUSAL_REASONS`
# directly is the one of those two shapes this reader's own selftest already uses.
REFUSED_KEY = "reingest_refused"
REFUSED_NOTICE_KEY = "reingest_refused_notice"
REFUSED_KEYS = (REFUSED_KEY, REFUSED_NOTICE_KEY)

# THE ONE REASON THAT IS NOT AN INGEST STATUS, and `--run` never writes it. Fifteen rules were
# wrongly marked out of force when August 2026 was re-ingested (CHANGELOG 2026-12-24), so this
# path passed them over, and on the day the marks were taken back the source could not be
# read. Entered by hand, for that bulletin and no other. `--check` stays green over these rows;
# the report and `--run` name them, and `--run` fetches them, whichever bulletin the worklist
# holds by then (`waiting()`), until it has read their text or they are out of force.
NOT_FETCHED = "not_fetched"
NOT_FETCHED_NOTICE = "August 2026 (bulltnRsn=1761)"

REGENERATE = "python3 src/reingest_oar.py --run"
TODAY = date.today().isoformat()

_FIRED = set()


class Failure(legal_status.Failure):
    """One rule, the thing it is about, and what is wrong with it.

    Subclassed rather than reused so this module's rule names are counted in ITS OWN
    `_FIRED` set: sharing `legal_status`'s would let a rule that never fired here be
    reported as watched because a rule of the same name fired there."""

    __slots__ = ()

    def __new__(cls, rule, site, detail):
        _FIRED.add(rule)
        return tuple.__new__(cls, (rule, site, detail))


# EVERY RULE THIS MODULE CAN REPORT, each demonstrated failing by a proof below. Compared
# against what the code actually emits, read out of this module's own syntax tree, so the
# declaration cannot drift from it.
CHECK_RULES = (
    # the split ADR 0006 turns on, and the vocabularies it is read through
    "every-filed-action-is-text-or-force", "the-worklist-vocabulary-is-known",
    # the notice, and the half no rule about an existing row can state
    "the-notice-is-readable", "a-filed-text-action-is-re-ingested",
    "a-refusal-is-recorded-in-the-ingest-vocabulary",
    "the-notice-names-the-re-ingest", "the-catalog-names-the-rule",
    # what a re-ingested row says
    "a-re-ingest-cites-its-notice", "a-re-ingested-action-changes-text",
    # what it may never have touched
    "a-force-marked-rule-is-not-re-ingested",
    "a-filing-still-ahead-is-in-the-history",
    # provenance, and the byte-identical re-run
    "a-re-ingested-rule-matches-its-snapshot", "the-re-ingest-reproduces-its-document",
)


# ------------------------------------------------------- the split ADR 0006 turns on


def check_partition(actions, text_actions, force_actions, corpus_states) -> list:
    """Every way the two tables stop covering the Bulletin's verbs exactly once.

    THE SPLIT IS THE SAFETY PROPERTY. `check_bulletin.ACTIONS` is what the bulletin reader
    can produce; this path re-ingests one side of it unattended and a person reviews the
    other. A verb in NEITHER table would be read by nothing; a verb in BOTH would be
    re-ingested and reviewed, and the re-ingest would run first; a table naming a verb the
    reader never emits is a classification of nothing, which reads exactly like one that
    is being enforced.

    Every argument is passed in so `--selftest` can fire this against synthetic tables --
    a rule that can only be run against the committed constants is one nobody can watch
    fail."""
    failures = []
    # AND THE OTHER VOCABULARY THIS PATH READS THE NOTICE THROUGH. `select()` keeps the
    # rows whose `corpus_state` is `held`; if `check_bulletin.py` renames that value this
    # path selects NOTHING, and nothing selected is indistinguishable from a month with
    # nothing filed. Checked here rather than trusted, for the same reason the actions are.
    if HELD not in corpus_states:
        failures.append(Failure(
            "the-worklist-vocabulary-is-known", HELD,
            f"is the worklist state this path re-ingests, and `check_bulletin.py` writes "
            f"{', '.join(corpus_states)}. A selection filtered on a value the notice no "
            "longer uses matches nothing, and matching nothing returns the same clean "
            "answer as matching everything -- which is the measurement error ADR 0006 "
            "records itself making"))
    both = sorted(set(text_actions) & set(force_actions))
    for a in both:
        failures.append(Failure(
            "every-filed-action-is-text-or-force", a,
            f"is classified as changing TEXT and as changing FORCE. ADR 0006 splits the "
            "Bulletin's actions on exactly that, and a verb on both sides is re-ingested "
            "automatically AND sent to a person -- with the re-ingest running first, so "
            "the review arrives after the thing it was meant to gate"))
    for a in sorted(set(actions) - set(text_actions) - set(force_actions)):
        failures.append(Failure(
            "every-filed-action-is-text-or-force", a,
            f"is an action the bulletin reader can report and neither "
            f"`{__name__}.TEXT_ACTIONS` nor `legal_status.FORCE_ACTIONS` classifies. It "
            "changes a rule's text or its force and nothing here says which, so the "
            "filing is read by nothing -- classify it rather than letting the default "
            "decide, which is what a complement would have done silently"))
    for a in sorted((set(text_actions) | set(force_actions)) - set(actions)):
        failures.append(Failure(
            "every-filed-action-is-text-or-force", a,
            "is classified here and `check_bulletin.ACTIONS` never reports it, so the "
            "classification governs no filing. A table naming a verb nothing emits reads "
            "exactly like one that is being enforced"))
    return failures


# ------------------------------------------------------------------- which rules, and why


class Refusal(namedtuple("Refusal", "status action")):
    """Why one rule the bulletin filed a text action against is NOT re-ingested: the legal
    status a bulletin put it in, and the verb that did it.

    A RECORD RATHER THAN A SENTENCE. This was one formatted string, and `_census()` got the
    status back out of it with `why.split(":")[0]` -- a structured fact flattened into prose
    at one end and parsed apart at the other, which is a fact declared twice with the
    formatting as the only thing holding them together."""

    __slots__ = ()

    def __str__(self):
        return (f"{self.status}: a bulletin filed a {self.action} against it, and a "
                "claim about a rule's FORCE reaches a person (ADR 0006). Its text is left "
                "as served rather than refreshed automatically -- it is already listed in "
                "REVIEW.md")


class Candidate(namedtuple("Candidate", "number action row path")):
    """One rule this path will refresh: the number the Bulletin named, the text action it
    filed, the OAR catalog row that carries the record, and the document to rewrite."""

    __slots__ = ()


def select(worklist, catalog) -> tuple:
    """(candidates, {number: why it was refused}, Failures) for one bulletin.

    THE ONE PLACE THIS PATH DECIDES WHAT IT TOUCHES, called by `--run` and by `--check`
    alike. A second copy of this precedence would let the thing that re-ingests and the
    gate that audits it disagree about the same month, which is the one-fact-written-twice
    failure this area exists to refuse.

    A RULE THAT THIS BULLETIN OR AN EARLIER ONE TOOK OUT OF FORCE IS REFUSED, EVEN WHERE THIS
    ONE AMENDED IT. (August 2026 seemed to do that to 15 rules. Those lines ended only a temporary version
    of the rule: CHANGELOG 2026-12-24.) Selecting them would leave the whole safety
    property resting on `resolve()` being handed the right argument one line later; refusing
    them by RULE means an automatic write to a repealed rule's document cannot be reached
    at all, and the refusal is NAMED rather than silent -- the rule is already in front of a
    person, in REVIEW.md, because `legal_status.py --mark` put it there.

    Everything is passed in so `--selftest` can fire the whole decision against synthetic
    worklists -- a selection that can only run against the committed file is one nobody can
    watch refuse."""
    # NOTHING TO CHECK AGAINST IS NOT A CLEAN BILL. A worklist that could not be read names
    # no filings, and no filings is exactly what a month with nothing outstanding looks
    # like -- so this refuses rather than reporting the corpus up to date on the strength
    # of having read nothing (ADR 0006: could not check is never reported as is not there).
    rules = worklist.get("rules") if isinstance(worklist, dict) else None
    if not isinstance(rules, list) or not rules:
        return [], {}, [Failure(
            "the-notice-is-readable", _label(WORKLIST),
            f"holds no rule actions ({rules!r}), so nothing here can say which rules this "
            "month amended. Every bulletin measured has named hundreds; a worklist that "
            "could not be read and a month in which nothing was filed are different "
            "things -- run: python3 src/check_bulletin.py")]

    rows = rows_by_rule_number(catalog)
    # WHAT THE BULLETIN DID TO EACH RULE'S FORCE, read from `legal_status`. Not re-derived
    # here: the action-to-force table is a decision about Oregon law and ADR 0006 allows it
    # one place, so this path asks the one writer rather than keeping a second copy of the
    # two verbs that matter. A mark that an earlier bulletin made counts as well.
    force = {held_as(r): (r[CATALOG_KEY], r.get("legal_status_action"))
             for r in catalog_rules(catalog) if r.get(CATALOG_KEY)}
    force |= legal_status.filed_force_actions(worklist, catalog)
    filed = {}
    for row in rules:
        if not isinstance(row, dict) or row.get("corpus_state") != HELD:
            continue
        if row.get("action") in TEXT_ACTIONS:
            filed.setdefault(row.get("number"), row["action"])

    picked, refused, problems = [], {}, []
    for number, action in sorted(filed.items()):
        row = rows.get(number)
        if number in force:
            status, action_taken = force[number][:2]
            refused[number] = Refusal(status, action_taken)
            continue
        if row is None or not row.get("path"):
            problems.append(Failure(
                "the-catalog-names-the-rule", f"{number}",
                f"the Bulletin filed a {action} against it and this corpus holds the rule, "
                f"and the OAR catalog {'names no such rule' if row is None else 'names no path for it'}. "
                "The catalog is what a citation resolves through and what a re-ingest "
                "records itself on -- a rule reachable from neither is drift, not an "
                "accident"))
            continue
        picked.append(Candidate(number, action, row, REPO_ROOT / row["path"]))
    return picked, refused, problems


def waiting(worklist, catalog, picked) -> list:
    """The rules whose text is to be read although no row of this worklist asks for it, as
    Candidates with no action: the ones recorded `not_fetched` for an earlier bulletin, the
    ones a filing of this bulletin leaves open, whose text may have changed all the same, and the
    ones with a repeal or suspension still ahead, which the state prints in the rule's History.

    NEVER ONE THAT IS OUT OF FORCE, marked on its row or filed as such in this worklist and not
    marked yet: `select()` refuses those by rule, and this may not be the way around it."""
    rows = rows_by_rule_number(catalog)
    unasked = {id(rows[n]) for n in [*legal_status.rules_left_open(worklist),
                                     *legal_status.still_ahead(worklist, catalog)] if n in rows}
    skip = ({id(c.row) for c in picked}
            | {id(rows[n]) for n in legal_status.filed_force_actions(worklist, catalog) if n in rows})
    return [Candidate(held_as(row), None, row, REPO_ROOT / row["path"])
            for row in catalog_rules(catalog)
            if (row.get(REFUSED_KEY) == NOT_FETCHED or id(row) in unasked)
            and row.get("path") and row.get(CATALOG_KEY) is None and id(row) not in skip]


def in_force(worklist, catalog) -> dict:
    """{the number a document is filed under: its Candidate, with no action} for every rule whose
    text this path may touch: NEVER ONE THAT IS OUT OF FORCE, marked on its row or filed as such
    in this worklist and not marked yet."""
    rows = rows_by_rule_number(catalog)
    out_of_force = {id(rows[n]) for n in legal_status.filed_force_actions(worklist, catalog) if n in rows}
    return {n: Candidate(n, None, row, REPO_ROOT / row["path"]) for n, row in rows.items()
            if row.get("path") and n == held_as(row) and row.get(CATALOG_KEY) is None and id(row) not in out_of_force}


def outstanding(worklist, catalog, picked, changed, texts) -> tuple:
    """(the rules whose text is to be read, the ones it need not be read for), as Candidates.

    To read are the ones this bulletin filed against, the ones that wait or were left open
    (`waiting()`), and `changed`, the ones of which the weekly watch says that the state lists another
    version than ours. The others have been compared with the state's page (`texts`,
    `oar_watch.load_texts()`) since the Bulletin came out: it holds only filings made before the first
    of its month. The noted day is one of UTC, which begins the afternoon before in Oregon, so only a
    day after the first counts. A rule in `changed` is read in any case.

    SUCH A TEXT DOES NOT HAVE A FILING THAT TOOK EFFECT AFTER IT WAS COMPARED: the page prints the old
    text until that day. The watch finds the rule when it next reads the chapter's list, and the run after
    that reads it."""
    todo = [c for c in picked
            if tuple(c.row.get(k) for k in REINGEST_KEYS) != (c.action, worklist.get("bulletin"))]
    todo += waiting(worklist, catalog, picked)
    published = check_bulletin.bulletin_date(worklist.get("bulletin"))
    compared = [c for c in todo if published and held_as(c.row) not in changed
                and texts.get(held_as(c.row), ("", ""))[1] > published.isoformat()]
    todo = [c for c in todo if c not in compared]
    named = {c.number for c in todo}
    todo += [c for n, c in sorted(in_force(worklist, catalog).items()) if n in changed and n not in named]
    return todo, compared


def _compared_line(compared) -> str:
    return f"{len(compared)} rule(s) were compared since the Bulletin came out and are not asked for"


def the_watch() -> tuple:
    """The weekly watch's record, the numbers of the rules it found changed, and the noted texts."""
    watch, texts = Watch.load(), load_texts()
    return watch, {n for n, state in watch.states(documents(), texts).items() if state == CHANGED}, texts


def record(candidate, notice) -> None:
    """What a refreshed rule's row says. A rule that re-ingests is not refused, whatever an
    earlier month recorded; and it is recorded for `notice` only where that bulletin filed
    something against it."""
    for key in REFUSED_KEYS:
        candidate.row.pop(key, None)
    if candidate.action is not None:
        for key, value in zip(REINGEST_KEYS, (candidate.action, notice)):
            candidate.row[key] = value


# ------------------------------------------------------- the refresh, and what it leaves

# THE THREE SECTIONS EVERY RULE DOCUMENT HAS, and the split that keeps a rule's own
# verbatim text from being scanned for provenance. All 36,955 of them are written
# `## At a glance` / `## Full text` / `## Provenance & change history`, in that order.
SECTIONS_RE = re.compile(
    r"\A(?P<head>.*?\n## Full text\n\n)(?P<body>.*?)"
    r"(?P<tail>\n\n## Provenance & change history\n.*)\Z", re.S)

# What in the HEAD says when this copy was taken and of what.
FM_RETRIEVED_RE = re.compile(r'^retrieved: "[^"]*"$', re.M)
FM_SHA_RE = re.compile(r'^source_sha256: "[0-9a-f]{64}"$', re.M)
DISCLAIMER_RE = re.compile(r"^(> <[^>]*>) \(retrieved \d{4}-\d{2}-\d{2}\)\.$", re.M)
# The heading says which title the document was made under.
HEADING_RE = re.compile(r"^# (?P<title>.*) \(OAR (?P<number>\d{3}-\d{3}-\d{4})\)$", re.M)
# ...and what says it in the TAIL.
PROVENANCE_RE = re.compile(
    r"^(- Source: <[^>]*> ·) retrieved \d{4}-\d{2}-\d{2} · sha256 `[0-9a-f]{64}`$", re.M)


def retitled(head: str, title: str):
    """The head with the rule named `title` wherever `ingest_oar.doc_body()` printed its name, or None
    where the title or the heading is not found. The sentence of `## At a glance` changes only while it
    still names the old title: a person may have written that section."""
    heading = HEADING_RE.search(head)
    if not heading:
        return None
    old, number = heading.group("title", "number")
    quoted = title.replace('"', "'")
    head, found = re.subn(r'^title: ".*"$', lambda _: f'title: "{quoted}"', head, count=1, flags=re.M)
    head = HEADING_RE.sub(lambda _: f"# {title} (OAR {number})", head, count=1)
    head = re.sub(rf"^{re.escape(f'OAR {number} — {old}.')}", lambda _: f"OAR {number} — {title}.",
                  head, count=1, flags=re.M)
    return head if found else None


def refresh(text: str, full_text: str, sha: str, retrieved: str, source_url: str = None, title: str = None):
    """One rule document with its TEXT, PROVENANCE AND TITLE REPLACED and everything else kept.
    None where the document is not in a shape this can parse.

    A PURE FUNCTION OF ITS ARGUMENTS, which is what makes "re-running produces
    byte-identical output" a gate rather than an observation: `--check` re-runs it over
    every rule this month re-ingested, against the snapshot already committed, and fails
    on a one-byte difference.

    WHAT IT DOES NOT TOUCH, deliberately and by construction:

      the legal status   `enrich_oar.apply()` stamps it from `legal_status.resolve()`,
                         which is the one writer (ADR 0006). THERE IS NO LEGAL-STATUS
                         LITERAL IN THIS MODULE and `legal_status.py --check` reads the
                         syntax tree to make sure it stays that way. A re-ingest that
                         wrote the field here is exactly the resurrection #228 built its
                         gate for.
      relationships      `link_enabling_authority.py` and `link_graph.py` put thousands of
                         edges into these documents. Regenerating from the ingest template
                         would satisfy "the rule was re-ingested" by deleting them.
      `## At a glance`   curator-authored under this repository's content policy; only the generated
                         sentence's title follows the page's.
      the derived        the enricher owns these fields; a second writer of any of them is
      frontmatter        the failure this whole area is built around.

    A DOCUMENT IT CANNOT PARSE COMES BACK None RATHER THAN UNCHANGED. Returning the input
    would make a refresh that found nothing to change indistinguishable from one whose
    markers had moved, and the second is a silent stop."""
    m = SECTIONS_RE.match(text)
    if not m:
        return None
    head, tail = m.group("head"), m.group("tail")
    head, n_ret = FM_RETRIEVED_RE.subn(f'retrieved: "{retrieved}"', head, count=1)
    head, n_sha = FM_SHA_RE.subn(f'source_sha256: "{sha}"', head, count=1)
    head, n_dis = DISCLAIMER_RE.subn(rf"\1 (retrieved {retrieved}).", head, count=1)
    tail, n_prov = PROVENANCE_RE.subn(
        rf"\1 retrieved {retrieved} · sha256 `{sha}`", tail, count=1)
    if source_url:
        # #440: a document pinned to a ruleVrsnRsn whose listing now names a newer record is
        # refreshed FROM that record, so the three places that cite where the text came from
        # must follow it, or the document would claim the old page as its source.
        head, n_src = re.subn(r'^source_url: "[^"]*"$', f'source_url: "{source_url}"', head,
                              count=1, flags=re.M)
        head, n_ban = re.subn(r"^> <[^>]*> \(retrieved", f"> <{source_url}> (retrieved", head,
                              count=1, flags=re.M)
        tail, n_tail = re.subn(r"^- Source: <[^>]*> ·", f"- Source: <{source_url}> ·", tail,
                               count=1, flags=re.M)
        if not (n_src and n_ban and n_tail):
            return None
    if title:       # None where the page's title could not be read: then none is changed
        head = retitled(head, title)
        if head is None:
            return None
    if not (n_ret and n_sha and n_dis and n_prov):
        return None
    return head + full_text + tail


# ------------------------------------------------------------------- what the catalog says


def check_rows(catalog) -> list:
    """Every way a COMMITTED catalog row records a re-ingest wrongly, as Failures.

    Row-local: everything here is decidable from the row alone, without a bulletin. The
    half that needs the notice is `check_recorded()` below, and it is the half that cannot
    be satisfied by having done nothing."""
    failures = []
    for r in catalog_rules(catalog):
        num = r.get("number")
        if r.get(REFUSED_KEY) == NOT_FETCHED and r.get(REFUSED_NOTICE_KEY) != NOT_FETCHED_NOTICE:
            failures.append(Failure(
                "a-refusal-is-recorded-in-the-ingest-vocabulary", f"{num}",
                f"is refused as {NOT_FETCHED!r} for {r.get(REFUSED_NOTICE_KEY)!r}, and that "
                f"reason exists for {NOT_FETCHED_NOTICE!r} alone. For any other bulletin it "
                f"would be a way to pass this gate without reading the rule -- run: {REGENERATE}"))
        present = [k for k in REINGEST_KEYS if r.get(k) is not None]
        if present and len(present) != len(REINGEST_KEYS):
            failures.append(Failure(
                "a-re-ingest-cites-its-notice", f"{num}",
                f"holds {', '.join(present)} and not "
                f"{', '.join(k for k in REINGEST_KEYS if k not in present)}. The two are "
                "one record and arrive together: the notice alone cannot say which filing "
                "was applied, and the action alone is a fact about no particular month -- "
                f"re-derive with: {REGENERATE}"))
            continue
        action = r.get(ACTION_KEY)
        if action is None:
            continue
        if action not in TEXT_ACTIONS:
            failures.append(Failure(
                "a-re-ingested-action-changes-text", f"{num}",
                f"{ACTION_KEY}={action!r} is not one of the actions that change a rule's "
                f"TEXT ({', '.join(TEXT_ACTIONS)}). This path re-ingests without asking "
                "anybody, so the only filings it may record are the ones ADR 0006 says a "
                "human adds nothing to. A repeal or a suspension recorded here is an "
                "automatic write to a rule that lost its force"))
        # MARKED, NEVER RE-INGESTED. Read off the row rather than re-derived: the Bulletin
        # is the one writer of a legal status and this module asks it rather than keeping
        # a second opinion. A row stripped of its `legal_status` to get past this is caught
        # by `legal_status.py --check`, which reads the same notice and demands it back.
        if r.get(CATALOG_KEY) is not None:
            failures.append(Failure(
                "a-force-marked-rule-is-not-re-ingested", f"{num}",
                f"carries {CATALOG_KEY}={r[CATALOG_KEY]!r} filed by "
                f"{r.get('legal_status_notice')!r} AND a record that this path re-ingested "
                f"it for {r.get(NOTICE_KEY)!r}. A rule the Bulletin took out of force is "
                "MARKED AND LEFT (ADR 0006) and reaches a person through REVIEW.md; an "
                "unattended re-ingest of one is how a repealed rule comes back as current "
                "under provenance, which is the failure this whole path is shaped around. If "
                "its text was read first and the rule lost its force afterwards, take "
                f"{', '.join(REINGEST_KEYS)} off its catalog row"))
    return failures


def check_recorded(catalog, worklist) -> list:
    """What the NOTICE says the catalog should hold, and what it holds that the notice does
    not support. The rule that makes every rule in `check_rows` unsatisfiable by inaction.

    SCOPED TO THE BULLETIN THIS WORKLIST HOLDS. This corpus keeps one month's worklist at a
    time, so a row citing an earlier bulletin is one this run has nothing to read against --
    left alone rather than reported, because could not check is never reported as is not
    there."""
    picked, refused, failures = select(worklist, catalog)
    if failures and any(f.rule == "the-notice-is-readable" for f in failures):
        return failures
    notice = worklist.get("bulletin")
    for c in picked:
        held = tuple(c.row.get(k) for k in REINGEST_KEYS)
        if held == (c.action, notice):
            continue
        # REFUSED, AND HERE IS WHY (#245) -- against THIS bulletin, in the ingest
        # vocabulary. An upstream-availability fact recorded as one, rather than a
        # recording failure that can never be cleared.
        reason = c.row.get(REFUSED_KEY)
        if reason and c.row.get(REFUSED_NOTICE_KEY) == notice:
            if reason not in (*ingest_status.INGEST_REFUSAL_REASONS, NOT_FETCHED):
                failures.append(Failure(
                    "a-refusal-is-recorded-in-the-ingest-vocabulary", f"{c.number}",
                    f"is refused as {reason!r}, which is not one of "
                    f"{', '.join(ingest_status.INGEST_REFUSAL_REASONS)}, {NOT_FETCHED}. A reason nothing "
                    f"else in this repository writes is one nobody can act on"))
            continue
        failures.append(Failure(
            "a-filed-text-action-is-re-ingested", f"{c.number}",
            f"{notice} filed a {c.action} against it and this corpus holds the rule, "
            f"and its catalog row says {held!r} rather than {(c.action, notice)!r}. "
            "Until the row says so the document is served as though its text had not "
            f"changed -- run: {REGENERATE}"))
    # THE REVERSE SCAN WALKS ROWS, NOT NAMES. 484 rows are reachable under TWO rule
    # numbers -- the one this corpus asked OARD for and the `served_as` the document is
    # filed under -- so a map keyed by number yields the same row twice, and asking
    # "is this NAME one we re-ingested" reported all 42 of this month's served-as rules as
    # citing a bulletin that had not named them. It had: under their other name. So the row
    # is identified by its OWN `number` -- the catalog's primary key, the one name every
    # row has exactly once -- and not by whichever of its two names the bulletin used.
    wanted = {c.row.get("number") for c in picked}
    for row in catalog_rules(catalog):
        number = row.get("number")
        if row.get(NOTICE_KEY) != notice or number in wanted:
            continue
        why = refused.get(number) or refused.get(row.get("served_as"))
        unread = legal_status.filings_that_may_file(held_as(row), worklist)
        failures.append(Failure(
            "the-notice-names-the-re-ingest", f"{number}",
            f"cites {notice!r} for a {row.get(ACTION_KEY)!r} this path did not re-ingest. "
            + (f"The rule is out of force -- {why}"
               if why else
               legal_status.the_unread_may_hold_it(unread) if unread else
               "That bulletin filed no text action against a rule this corpus holds under "
               "this number. A claim whose citation does not support it is worse than an "
               "uncited one, because it looks checked")))
    return failures


def _slice_and_flow(doc_id: str, text: str) -> str:
    """`snapshot_slice` -> `flow_to_lines`, the half of the pipeline that runs on text
    already put through `snapshot_text` -- shared by `_as_reingest_one_would_compute`
    (which starts from raw bytes) and `check_document` (which already holds the
    committed .txt snapshot and has no raw bytes to start from). #290."""
    return flow_to_lines(snapshot_slice(doc_id, doc_id, text))


def _as_reingest_one_would_compute(raw: bytes, doc_id: str) -> tuple:
    """`snapshot_text` -> `snapshot_slice` -> `flow_to_lines` -> `content_hash`, in that
    order, on freshly fetched bytes -- (full_text, sha). This is what `reingest_one`
    writes to a document when a rule's source has moved, and what "what a re-fetch
    would compute" means everywhere else in this file asks the question. #290: this
    used to be hand-assembled at every call site (`reingest_one` itself, and the proof
    that builds a synthetic re-fetch to compare against); one drifting from another
    silently would make a proof mean something other than its own docstring claims.
    One call site now, so that can't happen without every caller seeing it at once."""
    text = snapshot_text(raw)
    full_text = _slice_and_flow(doc_id, text)
    sha = content_hash(raw, "html")
    return full_text, sha


def check_document(number, text, snapshot, committed_sha, page_html) -> list:
    """PROVENANCE, AND THE BYTE-IDENTICAL RE-RUN, for ONE document -- decided from the
    four strings and nothing else. `page_html` is the committed page, which names the rule's title.

    Two facts about one file, and the second is the one a re-run could break. The hash the
    document publishes must be the hash of the snapshot committed beside it -- that is the
    chain `corpus-verify-provenance` walks, and it is what makes an amendment a text
    refresh nobody has to approve. And `refresh()` run again over that same snapshot must
    return the document BYTE FOR BYTE, which turns "re-running produces byte-identical
    output" from something somebody observed once into something CI fails on.

    NOTHING HERE OPENS A FILE, so `--selftest` can fire both rules by handing it a MUTATED
    COPY of a committed document -- proving them against the corpus they govern without
    writing to the working tree. A selftest that edits a committed file and puts it back
    is one that fails the build for any gate unlucky enough to read it in between, and
    leaves the tree dirty if it dies in the middle."""
    doc_id = f"oar-{number}"
    failures = []
    m = FM_SHA_RE.search(text)
    stated = m.group(0).split('"')[1] if m else None
    if stated != committed_sha:
        return [Failure(
            "a-re-ingested-rule-matches-its-snapshot", f"{number}",
            f"publishes source_sha256 {stated!r} and the snapshot committed beside it "
            f"hashes to {committed_sha!r}. The document's provenance no longer covers the "
            f"text it serves -- run: {REGENERATE}")]
    body = _slice_and_flow(doc_id, snapshot)
    again = refresh(text, body, committed_sha, _retrieved(text), title=rule_title_from_html(page_html, number))
    if again != text:
        # `--run` leaves a title alone where the text has not moved.
        repair = ("python3 src/backfill_oar_titles.py"
                  if refresh(text, body, committed_sha, _retrieved(text)) == text else REGENERATE)
        failures.append(Failure(
            "the-re-ingest-reproduces-its-document", f"{number}",
            "re-running the refresh over the snapshot this document cites does not "
            "reproduce it" + (" -- the document is not in a shape the refresh can parse"
                              if again is None else " byte for byte") +
            f". A re-ingest whose output depends on anything but its source is one nobody "
            f"can re-run to check -- run: {repair}"))
    return failures


def check_ahead(catalog, worklist) -> list:
    """A repeal or suspension still ahead marks no row, and the next worklist no longer names it: the
    rule's own History has to hold it."""
    rows = rows_by_rule_number(catalog)
    return [Failure("a-filing-still-ahead-is-in-the-history", number,
                    f"{worklist.get('bulletin')} files a {action} on {day}, and the History held here does not have "
                    f"it -- run: {REGENERATE}. If the state no longer prints the rule, read this Bulletin again "
                    "(`src/check_bulletin.py --rsn <n>`) and run `src/legal_status.py --mark`")
            for number, (action, day) in sorted(legal_status.still_ahead(worklist, catalog).items())
            if rows.get(number, {}).get("path") and parse_history(legal_status.history_line(
                (REPO_ROOT / rows[number]["path"]).read_text()) or "", date.fromisoformat(day))[1] != day]


def recorded(catalog) -> list:
    """A Candidate for EVERY catalog row that records a re-ingest, whatever bulletin filed it.

    `select()` answers "what does THIS month's notice ask for"; this answers "what has this
    path ever recorded". (A rule read through `waiting()` has no filing to record.) Provenance and the byte-identical re-run are checked over THIS set,
    so the ground they cover only grows -- checking only the current month would shrink the
    guarantee to nothing the day a new bulletin lands, which is a gate that quietly stops
    covering what it already passed.

    Keyed on the number the DOCUMENT is filed under -- `served_as` where the row has one,
    because 484 rows name the number this corpus asked OARD for and not the one it serves."""
    out = []
    for r in catalog_rules(catalog):
        if r.get(NOTICE_KEY) is None or not r.get("path"):
            continue
        out.append(Candidate(held_as(r), r.get(ACTION_KEY), r, REPO_ROOT / r["path"]))
    return out


def check_documents(candidates) -> list:
    """`check_document()` over every rule this path re-ingested, reading each from disk.

    The thin half: this is where a file that cannot be opened at all is reported, because
    a document the catalog names and nothing serves is a finding rather than a skip."""
    failures = []
    for c in candidates:
        doc_id = f"oar-{c.number}"
        try:
            text = c.path.read_text()
            snapshot = (SNAPSHOT_DIR / f"{doc_id}.txt").read_text()
            committed = hash_snapshot(doc_id, "html")
            page_html = (SNAPSHOT_DIR / f"{doc_id}.html").read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            failures.append(Failure(
                "a-re-ingested-rule-matches-its-snapshot", f"{c.number}",
                f"{_label(c.path)} or the snapshot beside it could not be read ({e}). The "
                "catalog names it as a document this path refreshed; a re-ingest that kept "
                "no readable copy of what it fetched publishes a hash nothing can be "
                "checked against"))
            continue
        failures.extend(check_document(c.number, text, snapshot, committed, page_html))
    return failures


def _retrieved(text: str):
    """The retrieval date a document already states. Read rather than assumed: `refresh()`
    is checked as a FIXED POINT here, so the date it is handed has to be the document's own
    or every row would differ on the date alone and the rule would report drift that is not
    there."""
    m = FM_RETRIEVED_RE.search(text)
    return m.group(0).split('"')[1] if m else None


# ------------------------------------------------------------------------------ commands


def _census(catalog, worklist, picked, refused) -> None:
    """The numbers a clean run prints, MEASURED rather than asserted.

    A summary whose interesting figure is the literal `0` says nothing a clean run does not
    already imply. These are on screen so that a run which silently stopped selecting
    anything, or silently started re-ingesting rules the Bulletin took out of force, is
    visible as a number that moved."""
    marked = [r for r in catalog_rules(catalog) if r.get(CATALOG_KEY) is not None]
    reingested = [r for r in catalog_rules(catalog) if r.get(NOTICE_KEY) is not None]
    notice = worklist.get("bulletin")
    done = sum(1 for c in picked
               if tuple(c.row.get(k) for k in REINGEST_KEYS) == (c.action, notice))
    unfetched = [r for r in catalog_rules(catalog) if r.get(REFUSED_KEY) == NOT_FETCHED]
    to_read = {id(c.row) for c in picked + waiting(worklist, catalog, picked)}
    rows = rows_by_rule_number(catalog)
    unserved = Counter(c.row[REFUSED_KEY] for c in picked
                       if c.row.get(REFUSED_NOTICE_KEY) == notice
                       and c.row.get(REFUSED_KEY) not in (None, NOT_FETCHED))
    print(f"{notice}: {done} of {len(picked)} rule(s) re-ingested by this path, "
          f"{len(refused)} refused, {len(unfetched)} not fetched"
          + "".join(f", {n} {why}" for why, n in sorted(unserved.items())))
    for row in unfetched:
        print(f"  NOT FETCHED OAR {held_as(row)} — "
              + (f"filed against in {NOT_FETCHED_NOTICE} and not read since for that filing: the "
                 "text held may be older unless it was compared since the Bulletin came out" if id(row) in to_read else
                 "out of force by now: its text is left as served and a person reviews it "
                 "(REVIEW.md)"))
    filed_now = legal_status.filed_force_actions(worklist, catalog)      # under the documents' numbers
    out_of_force = legal_status.bulletin_status_by_rule(catalog)

    def way_back(number):
        """For a rule an earlier bulletin marked: this one's filing may have put it in force again."""
        keys = ", ".join((*legal_status.MARKED_KEYS, legal_status.END_KEY))
        print(f"    If this Bulletin's filing put the rule back in force, take {keys} off its catalog row "
              f"and run: python3 src/enrich_oar.py oar-{number}")

    for number, filing in sorted(legal_status.rules_left_open(worklist).items()):
        if rows.get(number, {}).get("path"):
            document = held_as(rows[number])
            marked_before = document in out_of_force and document not in filed_now
            print(f"  LEFT OPEN OAR {number} — the action lines of {filing} do not say what is "
                  "in force now: a person reads the filing" + (
                      "; its text is not read, because the rule is out of force here" if marked_before else
                      ", and --run reads the page unless its text was compared since the Bulletin came out"))
            if marked_before:
                way_back(document)
    for number, why in sorted(refused.items()):
        print(f"  REFUSED OAR {number} — a filed {why.action} put it {why.status}; its "
              "text is left as served and a person reviews it (REVIEW.md)")
        if number not in filed_now:
            way_back(number)
    print(f"{len(reingested)} catalog row(s) record a re-ingest, every one for an action "
          f"that changes TEXT ({', '.join(TEXT_ACTIONS)}) and cited to the bulletin that "
          "filed it")
    # THE ONE NUMBER THIS TICKET IS ABOUT. Printed on every run because a guarantee that
    # can only be watched NOT firing is one nobody can tell from a guard that stopped
    # running -- and because it went from 0 to 100 when #229 landed.
    # COUNTED, NOT ASSERTED. Printing the words "none of them is re-ingested" states the
    # safety property in the one mode that has not checked it -- a positive claim from no
    # evidence, in the command a human runs by hand. The number is what `--check` refuses
    # a non-zero value of, under `a-force-marked-rule-is-not-re-ingested`.
    both = sum(1 for r in marked if r.get(NOTICE_KEY) is not None)
    print(f"{len(marked)} catalog row(s) carry a Bulletin-set `{CATALOG_KEY}` — "
          + (", ".join(f"{a} {sum(1 for r in marked if r.get('legal_status_action') == a)}"
                       for a in sorted(FORCE_ACTIONS)) or "none")
          + f"; {both} of them ALSO record a re-ingest by this path, and "
          f"{len(refused)} were amended by this bulletin and refused by name")


def cmd_check() -> int:
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = load_worklist()
    failures = (check_partition(check_bulletin.ACTIONS, TEXT_ACTIONS, FORCE_ACTIONS,
                                check_bulletin.CORPUS_STATES)
                + check_rows(catalog) + check_recorded(catalog, worklist) + check_ahead(catalog, worklist))
    kept = recorded(catalog)
    failures += check_documents(kept)
    picked, refused = [], {}
    if not any(f.rule == "the-notice-is-readable" for f in failures):
        picked, refused, _ = select(worklist, catalog)
    if report(failures):
        print(f"\n{len(failures)} re-ingest violation(s)", file=sys.stderr)
        return 1
    print(f"{len(check_bulletin.ACTIONS)} bulletin action(s), split exactly: "
          f"{', '.join(TEXT_ACTIONS)} change TEXT and re-ingest here without asking; "
          f"{', '.join(sorted(FORCE_ACTIONS))} change FORCE and reach a person")
    _census(catalog, worklist, picked, refused)
    print(f"{len(kept)} document(s) whose row records a re-ingest, for WHICHEVER bulletin, "
          "verified against the snapshot committed beside them and reproduced byte for byte by "
          "re-running the refresh over it")
    return 0


def cmd_report() -> int:
    """What this month's bulletin asks of this path, without touching anything."""
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = load_worklist()
    picked, refused, problems = select(worklist, catalog)
    if report(problems):
        return 1
    _census(catalog, worklist, picked, refused)
    _, changed, texts = the_watch()
    todo, compared = outstanding(worklist, catalog, picked, changed, texts)
    print(_compared_line(compared))
    print(f"{len(changed)} rule(s) are listed by the state with another version than the text held here")
    print(f"{len(todo)} rule(s) outstanding in {len({c.number[:7] for c in todo})} division(s), "
          f"one request for each division — run: {REGENERATE}")
    return 0


# ---------------------------------------------------------------------------- the re-ingest


def _record_refusal(candidate, reason, notice) -> None:
    """Write the refusal onto the row, so `--check` can tell REFUSED, AND HERE IS WHY from
    NOBODY RAN IT. Silent when no notice is in hand -- the selftest calls this path with
    none, and a refusal that cited no bulletin would be a claim about no particular month."""
    if notice is None:
        return
    candidate.row[REFUSED_KEY] = reason
    candidate.row[REFUSED_NOTICE_KEY] = notice


# HOW THE STATE LINKS A RULE'S ATTACHMENT: one way on the rule's own page, another on the page of
# its division. It is the only difference between the two (63 of 63 rules compared, December 2026),
# and it is no change of the rule.
ATTACHMENT_LINK_RE = re.compile(r"click here (?:for PDF copy|to view rule)\.")
# What a document says its text was cut from, and what it says once that is the page of a division.
CUT_FROM = ('^(conversion_notes: "[^"\n]*) from the OARD page \\(', r"\1 from the OARD page of its division (")


def _words(full_text: str) -> str:
    return ws_only(ATTACHMENT_LINK_RE.sub("", full_text))


def _page_of(pages: list, pinned):
    """Which of the pages printed under a number is this document's: the version it is pinned to
    where the state still lists it (#439, #440), otherwise the only one there is."""
    return (next((p for p in pages if p.url == oar_current_version.version_url(pinned)), None)
            or (pages[0] if len(pages) == 1 else None))


def reingest_one(candidate, pages, registry_by_chapter, today, notice=None, taken=None) -> tuple:
    """Refresh ONE rule from `pages`, what the page of its division prints under its number
    (`rules_site.RulesSite.division`). (True if the document changed, Failures).

    `taken` gets the address of the version the document's text now comes from, for the watch
    (`oar_watch.texts_taken`), also when the text turned out the same.

    EVERY REFUSAL BELOW IS A CLAIM ABOUT FORCE WEARING A TEXT ACTION'S CLOTHES. The
    bulletin said this rule's TEXT changed; if its division does not print it any more, or
    prints two rules of that number, or prints it without a body, then what happened upstream
    is not the amendment that was filed -- it is a repeal, a renumber or a fault, and none of
    the three is something this path may apply without asking. So each stops at this rule
    and is reported, rather than being written into a document under provenance.

    A REFUSAL IS WRITTEN ON THE ROW (#245), with the bulletin that asked (`notice`; without one
    nothing is written), so that `--check` can tell REFUSED, AND HERE IS WHY from NOBODY RAN IT.
    A site that cannot be read never gets this far: it says nothing about the rule."""
    number, doc_id = candidate.number, f"oar-{candidate.number}"
    taken = {} if taken is None else taken
    old = candidate.path.read_text()
    pinned = oar_current_version.pinned_rsn(old)

    def refused(reason, why):
        _record_refusal(candidate, reason, notice)
        return False, [Failure("a-filed-text-action-is-re-ingested", f"{number}", why)]

    if not pages:
        return refused("not_served", (
            "the state's page of its division does not print it: most likely the rule is gone, "
            "which is a claim about FORCE and reaches a person (ADR 0006), not an automatic write"))
    page = _page_of(pages, pinned)
    if page is None:
        return refused("not_sliceable", (
            f"the state prints {len(pages)} rules under this number"
            + (f", none of them version {pinned}, which this document is pinned to" if pinned else "")
            + ". Refreshing from one of them would publish a rule nobody chose (#251)"))
    raw = normalize_volatile(page.html.encode("utf-8"))
    text = snapshot_text(raw)
    body = snapshot_slice(doc_id, doc_id, text)
    if len(body) < 100 or prints_no_text(body, rule_title_from_html(page.html, number) or number):
        return refused("not_sliceable", (
            "the page carries no rule body this can slice. An empty refresh would "
            "replace the served text with nothing and call the rule re-ingested"))
    # #290: through the ONE call site every other "what would a re-fetch compute" question in
    # this file also goes through, rather than a second hand-assembly that could drift from it.
    full_text, sha = _as_reingest_one_would_compute(raw, doc_id)
    # THE TEXT HAS NOT MOVED, SO NEITHER DOES THE DOCUMENT. `retrieved` is the date THESE BYTES
    # were taken, not the date somebody last looked -- what the site lists today is the watch's to
    # say (`_meta/oar-watch.tsv`). Stamping today over an unchanged copy would claim a new
    # observation of the same text and make RE-RUNNING THIS COMMAND REWRITE EVERY DOCUMENT IT
    # MEETS. Compared by the rule's own words and not by the page's hash: a division's page
    # hashes differently from the rule's own page although the rule is the same. The words include every
    # filing the page prints: the History is the only place where one that is still ahead is recorded.
    held = SECTIONS_RE.match(old)
    same_source = not pinned or page.url == oar_current_version.version_url(pinned)
    status, day = _doc_status(old), date.fromisoformat(today)     # the day of the reading, not of the clock

    def derived_on(text_day):
        return enrich_derive(full_text, doc_id, registry_by_chapter, candidate.row.get(CATALOG_KEY), status,
                             today=day, taken=text_day)
    derived = derived_on(day)
    # The same words can be another filing's by now: one that was still ahead when they were taken.
    before = derived_on(legal_status.retrieved_as_of(_retrieved(old)))
    same_filing = before["source_version"] == derived["source_version"]
    if held and same_source and same_filing and _words(held.group("body")) == _words(full_text):
        taken[number] = page.url
        return False, []
    if derived["status"] != status:     # not recorded on the row: no word of the ingest vocabulary says this
        return False, [Failure("a-filed-text-action-is-re-ingested", number, (
            f"its History as the state prints it would turn `{status}` into `{derived['status']}`, a claim "
            "about FORCE that reaches a person (ADR 0006). Nothing was written. Read the Bulletin that filed it "
            "(`src/check_bulletin.py`), then run `src/legal_status.py --mark`"))]
    # only a document pinned to a version follows the version listed; the others keep the
    # rule's own address, which always opens the rule in force
    new = refresh(old, full_text, sha, today, page.url if pinned else None,
                  rule_title_from_html(page.html, number))
    if new is None:
        return False, [Failure(
            "the-re-ingest-reproduces-its-document", f"{number}",
            f"{_label(candidate.path)} is not in a shape the refresh can parse, so this "
            "rule's text cannot be replaced without rewriting the parts of the document "
            "other tools own")]
    new = re.sub(*CUT_FROM, new, count=1, flags=re.M)
    (SNAPSHOT_DIR / f"{doc_id}.html").write_bytes(raw)
    (SNAPSHOT_DIR / f"{doc_id}.txt").write_text(text, encoding="utf-8")
    candidate.path.write_text(new)
    # THE LEGAL STATUS IS NOT THIS PATH'S TO DECIDE, and this is where that is cashed in.
    # `enrich_oar` re-derives the frontmatter the amended text changed -- authority,
    # statutes implemented, effective date, the AON source version -- and stamps the status
    # `legal_status.resolve()` returns. The Bulletin-set status is handed over EXPLICITLY
    # even though `select()` has already refused every rule that has one: `resolve()`
    # returns it unchanged whatever else it is given, so the resurrection is unreachable
    # by a second independent means and not merely by this path picking the right rules.
    enrich_apply(candidate.path, derived)
    committed = hash_snapshot(doc_id, "html")
    if committed != sha:
        return True, [Failure(
            "a-re-ingested-rule-matches-its-snapshot", f"{number}",
            f"was written publishing {sha!r} and the snapshot committed beside it hashes "
            f"to {committed!r}")]
    taken[number] = page.url
    return candidate.path.read_text() != old, []


def _doc_status(text: str):
    """What a document's frontmatter already says its legal status is, or None.

    Handed to `legal_status.resolve()` as `existing=` through the enricher -- step 3 of the
    order of authority, the one that keeps a caller who has learned nothing new from
    asserting over what the document holds. Read from the FRONTMATTER BLOCK ONLY: a rule's
    verbatim text can print `status:` at the start of a line."""
    block = legal_status.FRONTMATTER_BLOCK_RE.match(text)
    m = legal_status.DOC_STATUS_RE.search(block.group(1)) if block else None
    return m.group(1) if m else None


def cmd_run() -> int:
    """Refresh every rule whose text may be old (`outstanding()`) from the page of its division.
    No approval asked.

    ONE REQUEST FOR A DIVISION, HOWEVER MANY OF ITS RULES MOVED. Its page prints the neighbours
    too, and each is compared with the text held here. So a division that was read is right as a
    whole, and the watch learns which version every text in it is.

    ONE SITTING AT A TIME. When it ends before the work does (`rules_site.SittingOver`), what was
    read is kept, and the next run goes on with the rest: what has been read is not outstanding.

    A RULE MARKED OR FILED OUT OF FORCE NEVER REACHES THIS FUNCTION -- `select()`,
    `waiting()` and `in_force()` leave it out, and `legal_status.py --mark` puts it in front of a
    person. What this writes is a text refresh whose provenance chain verifies, which is the whole
    of what ADR 0006 says may happen unattended."""
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = load_worklist()
    picked, refused, problems = select(worklist, catalog)
    if report(problems):
        print(f"\n{len(problems)} rule(s) the bulletin named and this path cannot reach",
              file=sys.stderr)
        return 1
    registry, notice = load_registry_by_chapter(), worklist.get("bulletin")
    watch, changed, texts = the_watch()
    todo, held = {}, {}
    for c in in_force(worklist, catalog).values():
        held.setdefault(c.number[:7], {})[c.number] = c
    asked, compared = outstanding(worklist, catalog, picked, changed, texts)
    for c in compared:
        record(c, notice)
    print(_compared_line(compared))
    for c in asked:
        todo.setdefault(c.number[:7], {})[c.number] = c
    site, taken, failures, rewritten = RulesSite(), {}, [], 0
    divisions, unread, why = from_todays_place(sorted(todo), TODAY), [], ""
    try:
        for i, division in enumerate(divisions):
            address = watch.division(division)
            try:
                if not address:
                    raise WrongPage("the weekly reading has met no page of it")
                pages = site.division(division, address)
            except SittingOver as e:
                unread, why = divisions[i:], e
                break
            except WrongPage as e:
                failures.append(Failure(
                    "a-filed-text-action-is-re-ingested", division,
                    f"the page of this division could not be read ({e}), so nothing is recorded for "
                    f"{', '.join(sorted(todo[division]))}. The weekly reading renews its address"))
                continue
            # of the neighbours, those that have a page: nobody asked about the others, so nothing is said
            neighbours = {n: c for n, c in held.get(division, {}).items()
                          if n in pages and _page_of(pages[n], oar_current_version.pinned_rsn(c.path.read_text()))}
            for number, c in sorted({**neighbours, **todo[division]}.items()):
                wrote, problems = reingest_one(
                    c, pages.get(number, []), registry, TODAY, taken=taken,
                    # a refusal is recorded only where this bulletin asked: a rule still waiting that
                    # the state does not print goes on waiting, and every run says so
                    notice=notice if c.action is not None else None)
                if number in taken:     # at once: a killed run must leave no text of an unknown version
                    texts_taken({number: taken[number]})
                failures += problems
                rewritten += bool(wrote)
                if not problems:
                    record(c, notice)
            print(f"  {division}: {len(pages)} rule(s) printed; {rewritten} document(s) rewritten so far", flush=True)
    finally:    # also when the run is broken off: what was read is recorded
        CATALOG.write_text(yaml.safe_dump(catalog, sort_keys=False, allow_unicode=True, width=100))
    report(failures)
    _census(catalog, worklist, picked, refused)
    print(f"{len(taken)} rule(s) read with {site.requests} request(s), {rewritten} document(s) "
          f"rewritten, {len(failures)} refused mid-run")
    if unread:
        print(f"{sum(len(todo[d]) for d in unread)} rule(s) in {len(unread)} division(s) were not read: {why}. "
              "Run this again tomorrow: each day starts at another division")
    print(f"{worklist.get('bulletin_url')}")
    return 1 if failures or unread else 0


# ------------------------------------------------------------------------------ selftest
#
# THE PROOF THAT EVERYTHING ABOVE CAN FAIL. Every fixture below is synthetic except where a
# proof says otherwise -- the two that matter most are fired against COMMITTED data, because
# a rule proved only against a fixture is one nobody has watched work on the corpus it
# governs.


def _proof_the_split_is_exact(check) -> None:
    """THE SPLIT ADR 0006 TURNS ON, fired against synthetic tables and then the real ones.

    A partition rule is the easiest thing in this file to write vacuously: compare two
    tables that were written from each other and it passes forever. So it is fired on all
    three ways the cover can break BEFORE the committed tables are looked at."""
    states = check_bulletin.CORPUS_STATES
    both = check_partition(("amend", "repeal"), ("amend", "repeal"), ("repeal",), states)
    check("a verb classified as changing both text and force is caught",
          any(f.rule == "every-filed-action-is-text-or-force" and f.site == "repeal"
              for f in both))
    neither = check_partition(("amend", "repeal", "recall"), ("amend",), ("repeal",),
                              states)
    check("a verb the reader emits and neither table classifies is caught",
          any(f.site == "recall" for f in neither))
    phantom = check_partition(("amend",), ("amend", "rescind"), (), states)
    check("a verb classified here that the reader never emits is caught",
          any(f.site == "rescind" for f in phantom))
    check("...and the committed tables partition the committed actions exactly",
          not check_partition(check_bulletin.ACTIONS, TEXT_ACTIONS, FORCE_ACTIONS, states))
    check("...over every verb the bulletin reader can report, not a subset",
          set(TEXT_ACTIONS) | set(FORCE_ACTIONS) == set(check_bulletin.ACTIONS))
    # THE OTHER VOCABULARY, fired the same way: renamed upstream, this path selects nothing
    # and a corpus that re-ingested nothing looks exactly like one with nothing to do.
    check("a worklist state this path filters on that the reader no longer writes is caught",
          any(f.rule == "the-worklist-vocabulary-is-known" for f in check_partition(
              check_bulletin.ACTIONS, TEXT_ACTIONS, FORCE_ACTIONS,
              ("in_corpus", "missing_from_mirrored_chapter"))))
    check("...and the committed worklist vocabulary still contains it",
          HELD in check_bulletin.CORPUS_STATES)



FIXTURE_NOTICE = "August 2026 (bulltnRsn=1761)"


def _fixture_catalog(*rules) -> dict:
    """An OAR catalog in the committed file's shape, one division, the rows given."""
    return {"chapters": [{"chapter": "999", "divisions": [
        {"division": "001", "rules": [dict(r) for r in rules]}]}]}


def _fixture_worklist(*actions, bulletin=FIXTURE_NOTICE) -> dict:
    """A bulletin worklist in `check_bulletin.py`'s shape. Each action is
    (number, action, corpus_state)."""
    return {"bulletin": bulletin, "rules": [
        {"number": n, "action": a, "corpus_state": c} for n, a, c in actions]}


def _row(number, **kw) -> dict:
    return dict({"number": number, "status": "ingested",
                 "path": f"rules/999/001/oar-{number}.md"}, **kw)


def _proof_selection(check) -> None:
    """WHICH RULES THIS PATH TOUCHES, and the three ways that question is answered wrongly.

    THE SPLIT IS PROVED BY EXCLUSION, NOT BY ABSENCE. A selection that excluded repeals
    because the fixture contained none would pass this proof and every rule below while
    being a claim from no evidence, so each case puts the rule it is about IN the worklist
    and asserts what came out."""
    cat = _fixture_catalog(_row("999-001-0010"), _row("999-001-0020"),
                           _row("999-001-0030"), _row("999-001-0040"))
    picked, refused, problems = select(
        _fixture_worklist(("999-001-0010", "amend", HELD),
                          ("999-001-0020", "repeal", HELD),
                          ("999-001-0030", "suspend", HELD)), cat)
    check("an amended rule this corpus holds is selected",
          [c.number for c in picked] == ["999-001-0010"])
    check("a repealed rule in the same bulletin is not",
          "999-001-0020" not in {c.number for c in picked})
    check("a suspended rule in the same bulletin is not",
          "999-001-0030" not in {c.number for c in picked})
    check("...and neither is REFUSED either: this bulletin filed no text action against "
          "them, so they were never candidates -- a rule refused and a rule never "
          "considered are different facts", refused == {})
    check("...with nothing to report as a fault", not problems)

    # THE OVERLAP CASE, and the reason this path refuses by RULE rather than by row.
    # Selecting such a rule would leave the whole safety property resting on `resolve()`
    # being called correctly one line later; refusing it means the resurrection cannot be
    # reached at all.
    picked, refused, _ = select(
        _fixture_worklist(("999-001-0010", "amend", HELD),
                          ("999-001-0010", "repeal", HELD)), cat)
    check("a rule amended AND repealed by one bulletin is not re-ingested",
          not picked and "999-001-0010" in refused)
    check("...and the refusal names the force action and the status it produced",
          refused["999-001-0010"] == Refusal("repealed", "repeal"))
    held = _row("999-001-0010", legal_status="superseded",  # LEGAL STATUS - NOT-A-RULE: made-up row
                legal_status_action="suspend", legal_status_notice="July 2026 (bulltnRsn=1741)")
    amended = _fixture_worklist(("999-001-0010", "amend", HELD))
    picked, refused, _ = select(amended, _fixture_catalog(held))
    check("...nor is one that an earlier bulletin marked",
          not picked and refused == {"999-001-0010": Refusal("superseded", "suspend")})
    told = io.StringIO()
    with contextlib.redirect_stdout(told):
        _census(_fixture_catalog(held), amended, picked, refused)
    way = ("take legal_status, legal_status_action, legal_status_notice, legal_status_through off its catalog row "
           "and run: python3 src/enrich_oar.py oar-999-001-0010")
    check("...and a person is told what to do where the amendment ended the suspension early",
          way in told.getvalue())

    for case, row, month in (
            ("an earlier bulletin repealed", dict(held, legal_status="repealed",  # LEGAL STATUS - NOT-A-RULE: made-up
                                                  legal_status_action="repeal"), amended),
            ("a filing of this bulletin leaves open", held, dict(_fixture_worklist(("999-001-0020", "amend", HELD)),
             unread_filings=[{"filing": "TST 9-2027", "reason": "r", "rules": ["999-001-0010"]}]))):
        cat, told = _fixture_catalog(row), io.StringIO()
        picked, refused, _ = select(month, cat)
        with contextlib.redirect_stdout(told):
            _census(cat, month, picked, refused)
        check(f"...also for a marked rule that {case}",
              way in told.getvalue() and "--run reads the page" not in told.getvalue())
    this_month = _fixture_worklist(("999-001-0010", "amend", HELD), ("999-001-0010", "suspend", HELD))
    told = io.StringIO()
    with contextlib.redirect_stdout(told):
        _census(_fixture_catalog(held), this_month, *select(this_month, _fixture_catalog(held))[:2])
    check("...but not where this bulletin files the suspension itself, which `--mark` would write again",
          "REFUSED OAR 999-001-0010" in told.getvalue() and "off its catalog row" not in told.getvalue())
    halved = _row("999-001-0010", legal_status="superseded")  # LEGAL STATUS - NOT-A-RULE: made-up row
    check("a mark taken off only in part still refuses the rule, and the command goes on to the gates",
          list(select(amended, _fixture_catalog(halved))[1]) == ["999-001-0010"])
    served = _fixture_catalog(dict(held, number="999-001-0777", served_as="999-001-0010"))
    check("a mark on a row held under another number refuses the rule",
          list(select(amended, served)[1]) == ["999-001-0010"])

    picked, _, _ = select(
        _fixture_worklist(("999-001-0010", "amend", "missing_from_mirrored_chapter"),
                          ("999-001-0020", "adopt", "chapter_not_mirrored")), cat)
    check("a rule no document here serves is not re-ingested", not picked)

    _, _, problems = select(
        _fixture_worklist(("999-001-0099", "amend", "held")), cat)
    check("a held rule the catalog cannot reach is a fault, not a quiet skip",
          any(f.rule == "the-catalog-names-the-rule" for f in problems))

    for bad in (None, {}, {"rules": []}, {"rules": None}, "not a mapping"):
        picked, _, problems = select(bad, cat)
        check(f"an unreadable notice is refused, not read as a quiet month ({bad!r})",
              any(f.rule == "the-notice-is-readable" for f in problems) and not picked)


def _proof_the_committed_selection(check) -> None:
    """THE SAME QUESTION AGAINST THE COMMITTED BULLETIN, because a selection proved only
    on fixtures is one nobody has watched run on the corpus it governs.

    Every number here is MEASURED from the committed worklist rather than written down, so
    a month that files different filings does not make this proof a lie -- but the SHAPE is
    asserted: the selection is non-empty, and it and the refusals together account for every held
    text action the bulletin filed."""
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = load_worklist()
    picked, refused, problems = select(worklist, catalog)
    filed = {r["number"] for r in (worklist.get("rules") or [])
             if r.get("corpus_state") == HELD and r.get("action") in TEXT_ACTIONS}
    force = set(legal_status.filed_force_actions(worklist, catalog))
    check("the committed bulletin selects rules to re-ingest at all", len(picked) > 0)
    check("...and every one of them is a text action the bulletin filed",
          {c.number for c in picked} <= filed)
    check("...and every held text action is either selected or refused by name",
          filed == {c.number for c in picked} | set(refused))
    check("no rule this bulletin took out of force is selected", not (force & {c.number for c in picked}))
    check("...including any the same bulletin also amended (`_proof_selection` proves that "
          "case, because a month need not have one)", (force & filed) <= set(refused))
    check("nothing about the committed selection is reported as a fault", not problems)



def _fixture_doc() -> str:
    """A rule document in the shape all 36,955 of them are written in, with an
    `## At a glance` a curator could have edited, relationship edges another tool put
    there, and -- the case that matters -- a FULL TEXT containing the same strings the
    provenance lines are found by.

    KEPT INSIDE A FUNCTION so its `status:` line is proof code rather than a write of this
    module's own. `legal_status.py --check` scans `src/` for legal-status literals and
    excludes only `_fixture*`/`_proof_*`/`selftest` bodies; as a module-level constant this
    string made this file a SECOND WRITER of a claim about Oregon law, and the gate said so
    the first time it ran. That is the interlock working, and it is why this module can
    say it writes no legal status of its own and have it mean something."""
    return """---
id: oar-999-001-0010
title: "A Rule"
source_url: "https://example.invalid/999-001-0010"
retrieved: "2026-01-02"
source_sha256: "%s"
status: repealed
conversion_notes: "rule text sliced from the OARD page (site chrome excluded); whitespace-collapsed with breaks at subsection markers"
relationships:
  implements:
    - ors-1.100
tags: ["oar", "chapter-999", "division-001"]
---

> **NON-AUTHORITATIVE — AI-friendly reference only.** This is a curated copy, not the
> official text. Verify against OARD:
> <https://example.invalid/999-001-0010> (retrieved 2026-01-02).

# A Rule (OAR 999-001-0010)

## At a glance

A sentence a curator wrote by hand and nothing here may throw away.

## Full text

999-001-0010 A Rule. The old text. retrieved 2026-01-02 sha256 `%s`
- Source: <https://example.invalid/spoof> · retrieved 2026-01-02 · sha256 `%s`

## Provenance & change history

- Source: <https://example.invalid/999-001-0010> · retrieved 2026-01-02 · sha256 `%s`
- See [CHANGELOG](../../CHANGELOG.md).
""" % (("0" * 64,) * 4)


def _proof_refresh(check) -> None:
    """A RE-INGEST REFRESHES TEXT AND PROVENANCE, AND TOUCHES NOTHING ELSE.

    The criterion "the rule was re-ingested" is trivially satisfiable by REGENERATING the
    document from the ingest template, which passes while deleting the relationship edges,
    the curator's `## At a glance` and the upstream-tracking field that other tools put
    there. So what this function leaves alone is asserted here as hard as what it changes.

    THE LAST CASE IS THE ONE THAT BITES. A rule's own verbatim text can contain the
    literal strings the provenance lines are found by -- `sha256`, `retrieved`, a
    `- Source: <...>` bullet -- and a whole-document substitution rewrites the rule's TEXT
    while looking like it rewrote the provenance. `refresh()` splits the document at its
    section markers first, so the body is never scanned for either."""
    doc = _fixture_doc()
    new = refresh(doc, "999-001-0010 A Rule. The NEW text.", "a" * 64, "2026-08-23")
    check("the new text is what the document now serves",
          "The NEW text." in new)
    check("...and the old text is gone", "The old text." not in new)
    check("the frontmatter carries the new hash", 'source_sha256: "' + "a" * 64 in new)
    check("...and the new retrieval date", 'retrieved: "2026-08-23"' in new)
    check("the disclaimer carries the new retrieval date",
          "(retrieved 2026-08-23)." in new)
    check("the provenance bullet carries both",
          "- Source: <https://example.invalid/999-001-0010> · retrieved 2026-08-23 · "
          "sha256 `" + "a" * 64 + "`" in new)
    check("the curator's own sentence survives",
          "A sentence a curator wrote by hand" in new)
    check("the relationship edges survive", "- ors-1.100" in new)
    check("the legal status is not this function's to touch", "status: repealed" in new)
    check("a provenance-shaped line INSIDE the rule text is left as served",
          "- Source: <https://example.invalid/spoof> · retrieved 2026-01-02 · sha256 "
          "`" + "0" * 64 + "`" not in new)

    # RE-RUNNING PRODUCES BYTE-IDENTICAL OUTPUT, asserted on the function rather than
    # observed once by running a command twice.
    check("refreshing an already-refreshed document changes not one byte",
          refresh(new, "999-001-0010 A Rule. The NEW text.", "a" * 64, "2026-08-23") == new)
    check("...and the same inputs always give the same bytes",
          refresh(doc, "x", "b" * 64, "2026-08-23")
          == refresh(doc, "x", "b" * 64, "2026-08-23"))

    # THE TITLE IS THE PAGE'S (B1): a text from another page may not keep the old name.
    generated = doc.replace("A sentence a curator wrote by hand and nothing here may throw away.",
                            "OAR 999-001-0010 — A Rule. Chapter 999, Division 001. Statutory authority and AON")
    titled = refresh(generated, "x", "a" * 64, "2026-08-23", title='The "New" Title')
    check("the page's title stands in the frontmatter, with double quotes written as single ones",
          "\ntitle: \"The 'New' Title\"\n" in titled)
    check("...in the heading", '\n# The "New" Title (OAR 999-001-0010)\n' in titled)
    check("...and in the sentence of `At a glance` that named the old one",
          '\nOAR 999-001-0010 — The "New" Title. Chapter 999, Division 001.' in titled)
    check("a sentence a curator wrote in its place keeps its words",
          "A sentence a curator wrote by hand" in refresh(doc, "x", "a" * 64, "2026-08-23", title="New"))
    elsewhere = generated.replace("OAR 999-001-0010 — A Rule.", "OAR 999-001-0010 — Another Name.")
    check("...also one that names the rule otherwise", "OAR 999-001-0010 — Another Name. Chapter"
          in refresh(elsewhere, "x", "a" * 64, "2026-08-23", title="New"))
    check("a document with no heading, or no `title:` line, to write the title into is refused",
          all(refresh(generated.replace(line, ""), "x", "a" * 64, "2026-08-23", title="New") is None
              for line in ("# A Rule (OAR 999-001-0010)", 'title: "A Rule"')))
    check("a page whose title cannot be read changes no title",
          'title: "A Rule"' in new and "# A Rule (OAR 999-001-0010)" in new)

    # A DOCUMENT THIS CANNOT PARSE IS REFUSED, NOT QUIETLY RETURNED UNCHANGED. Returning
    # the input is what makes a refresh that did nothing indistinguishable from one that
    # had nothing to do.
    for name, broken in (
            ("no full-text section", doc.replace("## Full text", "## Text")),
            ("no provenance section",
             doc.replace("## Provenance & change history", "## Notes")),
            ("no provenance bullet",
             doc.replace("- Source: <https://example.invalid/999-001-0010> · "
                                  "retrieved 2026-01-02 · sha256 `" + "0" * 64 + "`",
                                  "- Source: unknown")),
            ("no disclaimer date",
             doc.replace("(retrieved 2026-01-02).", "(retrieved unknown).")),
            ("no source_sha256", doc.replace("source_sha256: ", "sha: ")),
            ("no retrieved", doc.replace('retrieved: "2026-01-02"', "retrieved:")),
    ):
        check(f"a document with {name} is refused rather than returned unchanged",
              refresh(broken, "x", "a" * 64, "2026-08-23") is None)



def _marked(number, action="amend", notice=FIXTURE_NOTICE, **kw) -> dict:
    """A catalog row recording a re-ingest WHOLE -- both keys, the way `--run` writes it."""
    return _row(number, **{ACTION_KEY: action, NOTICE_KEY: notice}, **kw)


def _proof_the_record_a_row_keeps(check) -> None:
    """WHAT A RE-INGESTED ROW SAYS, and every way it can say it wrongly.

    `a-re-ingest-cites-its-notice` is counted rather than tested pairwise. Written as
    `bool(action) != bool(notice)` it would pass a row holding neither and a row holding
    both, which is right, and would also have to be re-derived for a third key -- counting
    is the shape that survives the key list growing."""
    both = check_rows(_fixture_catalog(_marked("999-001-0010")))
    check("a fully recorded row is not a finding", not both)
    for missing in REINGEST_KEYS:
        row = _marked("999-001-0010")
        row.pop(missing)
        found = check_rows(_fixture_catalog(row))
        check(f"a row recording a re-ingest with no {missing} is caught",
              any(f.rule == "a-re-ingest-cites-its-notice" for f in found))
    check("a row recording no re-ingest at all is not a finding",
          not check_rows(_fixture_catalog(_row("999-001-0010"))))

    # THE SPLIT, ONE LEVEL DOWN. A row is where a re-ingest is recorded, so a row that
    # records one for a repeal is the resurrection written down -- caught on the word
    # alone, without having to look at any bulletin.
    for action in sorted(FORCE_ACTIONS):
        found = check_rows(_fixture_catalog(_marked("999-001-0010", action=action)))
        check(f"a row recording a re-ingest of a {action} is caught",
              any(f.rule == "a-re-ingested-action-changes-text" for f in found))
    check("...and a verb no bulletin files is caught too",
          any(f.rule == "a-re-ingested-action-changes-text"
              for f in check_rows(_fixture_catalog(_marked("999-001-0010", action="tidy")))))

    # MARKED, NEVER RE-INGESTED. A row carrying a Bulletin-set legal status is a rule
    # somebody has to look at; this path writing to it is the failure the whole ticket is
    # about, and it is caught on the ROW rather than only on the document.
    out_of_force = _marked("999-001-0010", legal_status="repealed",
                           legal_status_action="repeal", legal_status_notice=FIXTURE_NOTICE)
    found = [f.detail for f in check_rows(_fixture_catalog(out_of_force))
             if f.rule == "a-force-marked-rule-is-not-re-ingested"]
    check("a row that is out of force AND recorded re-ingested is caught", len(found) == 1)
    check("...and says how it is cleared for a rule that lost its force after its text was read",
          f"take {', '.join(REINGEST_KEYS)} off its catalog row" in found[0])
    check("...and the same row without the re-ingest record is not",
          not check_rows(_fixture_catalog(
              _row("999-001-0010", legal_status="repealed",
                   legal_status_action="repeal", legal_status_notice=FIXTURE_NOTICE))))


def _proof_the_notice_and_the_catalog_agree(check) -> None:
    """THE RULE THAT MAKES EVERY OTHER RULE HERE UNSATISFIABLE BY DOING NOTHING.

    Everything in `check_rows` checks a row that EXISTS. Strip the two keys off all 306 and
    every one of those rules passes on a corpus that re-ingested nothing -- so this reads
    the NOTICE and asks what the catalog is missing, in both directions."""
    cat = _fixture_catalog(_row("999-001-0010"), _row("999-001-0020"))
    wl = _fixture_worklist(("999-001-0010", "amend", HELD))
    found = check_recorded(cat, wl)
    check("a filed amendment nothing recorded is caught",
          any(f.rule == "a-filed-text-action-is-re-ingested" for f in found))
    check("...and is not a finding once it is recorded",
          not any(f.rule == "a-filed-text-action-is-re-ingested"
                  for f in check_recorded(_fixture_catalog(_marked("999-001-0010")), wl)))
    check("...nor is it demanded of a rule the bulletin did not name",
          not any(f.site == "999-001-0020" for f in found))

    # THE OTHER DIRECTION, and it fails differently: a row citing this month's bulletin for
    # a filing that bulletin does not contain is a claim whose citation does not support it,
    # which is worse than an uncited one because it looks checked.
    found = check_recorded(_fixture_catalog(_marked("999-001-0010"), _marked("999-001-0020")), wl)
    check("a row citing this bulletin for a rule it filed no text action against is caught",
          any(f.rule == "the-notice-names-the-re-ingest" and f.site == "999-001-0020"
              for f in found))
    check("a row citing an EARLIER bulletin is left alone -- this corpus keeps one month "
          "at a time and could not check is never reported as is not there",
          not check_recorded(
              _fixture_catalog(_marked("999-001-0010"),
                               _marked("999-001-0020", notice="July 2026 (bulltnRsn=1760)")),
              wl))

    # IN FORCE, AMENDED, AND NEVER FETCHED (August 2026: fifteen rules this path refused while
    # they were wrongly marked out of force). Said on the row for this bulletin it is an answer;
    # said for another one it is not, and a reason nobody declared never is.
    def refused_as(why, notice=FIXTURE_NOTICE):
        return [f.rule for f in check_recorded(_fixture_catalog(
            _row("999-001-0010", reingest_refused=why, reingest_refused_notice=notice)), wl)]
    check("an amendment nobody fetched can be recorded as exactly that",
          refused_as("not_fetched") == [])
    check("...against this bulletin only", refused_as("not_fetched", "July 2026 (bulltnRsn=1760)")
          == ["a-filed-text-action-is-re-ingested"])
    check("...and an undeclared reason is still caught", refused_as("later")
          == ["a-refusal-is-recorded-in-the-ingest-vocabulary"])
    # THE MONTH READ AGAIN, with a filing that cannot be opened this time: the rules it amended
    # are missing from the worklist, and rows that wait stand beside theirs.
    beside = _fixture_catalog(
        _row("999-001-0010", reingest_refused=NOT_FETCHED, reingest_refused_notice=FIXTURE_NOTICE),
        _marked("999-001-0020"))
    check("a row that waits does not hide one that cites a filing this bulletin does not hold",
          [(f.rule, f.site) for f in check_recorded(beside, wl)]
          == [("the-notice-names-the-re-ingest", "999-001-0020")])
    said = [f.detail for f in check_recorded(beside, dict(wl, unread_filings=[
        {"filing": "AON 9-2026", "reason": "filing-unreadable"}]))]
    check("...and where a filing could not be read, it is named, not called no filing at all",
          len(said) == 1 and "AON 9-2026" in said[0] and "filed no text action" not in said[0])
    # IT IS NOT A WAY OUT OF THE GATE FOR ANOTHER MONTH, whichever bulletin the worklist holds.
    def row_says(notice):
        return [f.rule for f in check_rows(_fixture_catalog(_row(
            "999-001-0010", reingest_refused=NOT_FETCHED, reingest_refused_notice=notice)))]
    check("`not_fetched` is accepted for the one bulletin it was made for",
          row_says(NOT_FETCHED_NOTICE) == [])
    check("...and refused for any other", row_says("September 2026 (bulltnRsn=1781)")
          == ["a-refusal-is-recorded-in-the-ingest-vocabulary"])

    # A ROW REACHABLE UNDER TWO NUMBERS IS ONE ROW. 484 catalog rows carry `served_as` --
    # the number OARD actually serves, which is the number the bulletin names and the
    # document is filed under, while the row's own `number` is what this corpus asked for.
    # 42 of this month's 306 amendments are reachable only that way. Asking the reverse
    # scan "is this NAME one we re-ingested" reported every one of them as citing a
    # bulletin that had not named it, and the gate said so on the committed catalog before
    # anything else did.
    served = _fixture_catalog(_marked("999-001-0777", served_as="999-001-0010"))
    check("a rule the catalog reaches only through `served_as` is re-ingested",
          not any(f.rule == "a-filed-text-action-is-re-ingested"
                  for f in check_recorded(served, wl)))
    check("...and its row is not ALSO reported as citing a bulletin that did not name it",
          not check_recorded(served, wl))

    # THE OVERLAP, END TO END. The bulletin amends AND repeals one rule; the re-ingest must
    # be demanded of neither and recorded for neither.
    wl2 = _fixture_worklist(("999-001-0010", "amend", HELD), ("999-001-0010", "repeal", HELD))
    check("a rule the same bulletin amended and repealed is not demanded of the catalog",
          not check_recorded(_fixture_catalog(_row("999-001-0010")), wl2))
    check("...and recording one against it is caught by the notice too",
          any(f.rule in ("the-notice-names-the-re-ingest",
                         "a-force-marked-rule-is-not-re-ingested")
              for f in check_recorded(_fixture_catalog(_marked("999-001-0010")), wl2)))


def _proof_documents(check) -> None:
    """PROVENANCE, AND THE BYTE-IDENTICAL RE-RUN, fired against COMMITTED documents.

    Both rules are about a real file on disk and a real snapshot beside it, so both are
    proved by mutating a COPY OF A COMMITTED DOCUMENT IN MEMORY rather than by inventing
    one -- a provenance rule proved on a fixture is one nobody has watched fire on the
    corpus it governs. Nothing here writes to the working tree."""
    catalog = yaml.safe_load(CATALOG.read_text())
    picked, _, _ = select(load_worklist(), catalog)
    check("there are committed documents to check at all", len(picked) > 0)
    check("...and every one of them verifies against its own snapshot, unmutated",
          not check_documents(picked))

    one = picked[0]
    doc_id = f"oar-{one.number}"
    text = one.path.read_text()
    snapshot = (SNAPSHOT_DIR / f"{doc_id}.txt").read_text()
    sha = hash_snapshot(doc_id, "html")
    html = (SNAPSHOT_DIR / f"{doc_id}.html").read_text()
    check("...including the one the rest of this proof mutates",
          not check_document(one.number, text, snapshot, sha, html))
    # a title left behind by a refresh: the page the snapshot was made from names the rule otherwise
    stale = re.sub(r"^# .* (\(OAR [\d-]+\))$", r"# An Old Name \1", text, count=1, flags=re.M)
    check("a document that kept a title its page does not carry is caught, and the repair named sends no request",
          [(f.rule, f.detail.endswith("run: python3 src/backfill_oar_titles.py"))
           for f in check_document(one.number, stale, snapshot, sha, html)]
          == [("the-re-ingest-reproduces-its-document", True)])

    # A document whose full text drifted from the snapshot it cites: provenance no longer
    # covers the text, and the re-ingest is no longer reproducible from its source.
    drifted = text.replace("\n\n## Provenance & change history\n",
                           "\nA line nobody fetched.\n\n## Provenance & change history\n")
    check("a document whose text drifted from its snapshot is caught",
          any(f.rule == "the-re-ingest-reproduces-its-document" and f.detail.endswith(REGENERATE)
              for f in check_document(one.number, drifted, snapshot, sha, html)))
    # A document whose markers moved is one the refresh cannot parse, and it must be
    # reported rather than passed for want of anything to compare.
    unparseable = text.replace("## Full text", "## Text")
    check("...and so is one the refresh can no longer parse at all",
          any(f.rule == "the-re-ingest-reproduces-its-document"
              for f in check_document(one.number, unparseable, snapshot, sha, html)))
    # A document whose recorded hash is not the hash of the snapshot beside it.
    rehashed = re.sub(r'^source_sha256: "[0-9a-f]{64}"$',
                      'source_sha256: "' + "f" * 64 + '"', text, count=1, flags=re.M)
    check("a document whose recorded hash is not its snapshot's is caught",
          any(f.rule == "a-re-ingested-rule-matches-its-snapshot"
              for f in check_document(one.number, rehashed, snapshot, sha, html)))
    # ...and the snapshot moving under a document that did not is the same finding from
    # the other side, which is what an upstream edit nobody re-ingested looks like.
    check("...as is a snapshot that moved under a document that did not",
          any(f.rule == "a-re-ingested-rule-matches-its-snapshot"
              for f in check_document(one.number, text, snapshot, "e" * 64, html)))
    check("nothing in this proof wrote to the working tree",
          one.path.read_text() == text)



def _fixture_in_force() -> str:
    """`_fixture_doc()` as a rule that the commands may read: in force."""
    return _fixture_doc().replace("status: repealed", "status: current")


def _page(number, body="(1) Some rule text that is comfortably longer than the hundred "
                       "characters the slicer insists on before it will believe a page "
                       "carries a rule at all.", version=1) -> Page:
    """One rule as `RulesSite.division` gives it."""
    return Page(oar_current_version.version_url(str(version)),
                "<html><head><title>Oregon Secretary of State Administrative Rules</title></head>"
                f"<body><h1>{number}</h1><div>{number} A Rule</div><div>{body}</div></body></html>")


@contextlib.contextmanager
def _standing_in(**names):
    """This module's globals replaced for the length of one run, so that a command runs WHOLE on
    fixtures: no network, and nothing committed in reach (#252)."""
    real = {name: globals()[name] for name in names}
    globals().update(names)
    try:
        yield
    finally:
        globals().update(real)


@contextlib.contextmanager
def _a_document(source="https://example.invalid/999-001-0010", text=None):
    """(the candidate of one made-up rule, where its snapshots go), everything in a folder that
    is gone afterwards, so that nothing committed is in reach (#252)."""
    with tempfile.TemporaryDirectory() as d:
        path, snapshots = Path(d) / "oar-999-001-0010.md", Path(d) / "snapshots"
        snapshots.mkdir()
        path.write_text((text or _fixture_in_force()).replace("https://example.invalid/999-001-0010", source))
        real = hash_snapshot
        with _standing_in(SNAPSHOT_DIR=snapshots, hash_snapshot=lambda doc, fmt: real(doc, fmt, snapshots)):
            yield Candidate("999-001-0010", "amend", {}, path), snapshots


FIXTURE_REGISTRY = {"999": {"slug": "test-agency", "oar_name": "Test Agency"}}


def _proof_the_run_refuses_what_is_not_an_amendment(check) -> None:
    """WHAT THE STATE PRINTS IS NOT ALWAYS THE FILING THE BULLETIN NAMED.

    The bulletin said this rule's TEXT changed. In every case here the page of its division says
    something else: the rule is not on it, it is on it twice, it has no body. Each is a claim
    about FORCE or about identity that this path may not apply unattended. They are refusals
    rather than exceptions because one rule must not stop the others with the catalog half-written.
    (A page that is not the state's, or another division's, never gets here: `rules_site.py`.)

    EVERY DOCUMENT HERE IS A MADE-UP ONE in a folder of its own (#252): a broken refusal writes,
    and may not write into the corpus."""
    number, notice = "999-001-0010", "August 2026 (bulltnRsn=1761)"
    for name, pages, reason in (
            ("its division does not print it", [], "not_served"),
            ("its division prints two rules of that number", [_page(number), _page(number, version=2)], "not_sliceable"),
            ("the page carries no sliceable rule body", [_page(number, "short")], "not_sliceable")):
        with _a_document() as (one, snapshots):
            before = one.path.read_text()
            wrote, problems = reingest_one(one, pages, FIXTURE_REGISTRY, "2026-08-23", notice=notice)
            check(f"a re-ingest is refused when {name}", not wrote and
                  [f.rule for f in problems] == ["a-filed-text-action-is-re-ingested"])
            check("...and nothing is written", one.path.read_text() == before and not list(snapshots.iterdir()))
            check("...but the refusal is recorded on the row (#245), in the ingest vocabulary, for the bulletin that "
                  "asked, and is NOT spellable as a re-ingest", one.row == {REFUSED_KEY: reason, REFUSED_NOTICE_KEY: notice})

    # A REPEALED RULE IS PRINTED SO: number, title, and the lines that alone are longer than any lower bound
    lines = ("<p><b>Statutory/Other Authority:</b> ORS 1.002</p><p><b>History:</b><br>TST 2-2025, amend filed "
             "01/02/2025, effective 02/01/2025<br>TST 1-2024, adopt filed 07/26/2024</p>")
    bare = _page(number)._replace(html="<html><body><p><strong>999-001-0010</strong><br><strong>A Rule</strong></p>"
                                       f"{lines}</body></html>")
    with _a_document() as (one, snapshots):
        before = one.path.read_text()
        wrote, problems = reingest_one(one, [bare], FIXTURE_REGISTRY, "2026-08-23", notice=notice)
        check("a rule printed with its title and no text does not replace the text held here",
              not wrote and bool(problems) and one.path.read_text() == before and not list(snapshots.iterdir())
              and one.row.get(REFUSED_KEY) == "not_sliceable")

    # THE GATE IT CLEARS, on this module's own fixtures rather than a hand-rolled catalog.
    # A row with neither the re-ingest keys nor a refusal is red; the same row carrying the
    # refusal is not; a refusal citing ANOTHER bulletin is red again, because a rule refused
    # in July says nothing about what August filed.
    wl = _fixture_worklist(("999-001-0010", "amend", HELD))

    def _found(row, rule="a-filed-text-action-is-re-ingested"):
        return any(f.rule == rule
                   for f in check_recorded(_fixture_catalog(row), wl))

    check("a filed action with neither a re-ingest nor a refusal is red",
          _found(_row("999-001-0010")))
    check("...and the same row carrying the refusal against THIS bulletin is not",
          not _found(_row("999-001-0010", **{REFUSED_KEY: "renumbered",
                                             REFUSED_NOTICE_KEY: FIXTURE_NOTICE})))
    check("...and a refusal citing a DIFFERENT bulletin is red again",
          _found(_row("999-001-0010", **{REFUSED_KEY: "renumbered",
                                         REFUSED_NOTICE_KEY: "July 2026 (bulltnRsn=1741)"})))
    check("...and a refusal reason outside the ingest vocabulary is reported",
          _found(_row("999-001-0010", **{REFUSED_KEY: "gave_up",
                                         REFUSED_NOTICE_KEY: FIXTURE_NOTICE}),
                 rule="a-refusal-is-recorded-in-the-ingest-vocabulary"))
    # #336: REFUSAL_REASONS used to restate three of the ingest vocabulary's four
    # not-served words as its own literal, omitting `needs_registry` -- a legitimate
    # refusal (the agency registry a rule's chapter would join has a gap a human resolves)
    # that this rule reported as if it were an invented word like `gave_up` above.
    check("...and a needs_registry refusal is accepted as a valid recorded reason (#336)",
          not _found(_row("999-001-0010", **{REFUSED_KEY: "needs_registry",
                                             REFUSED_NOTICE_KEY: FIXTURE_NOTICE})))

    # THE STRONGER PROOF #336's OTHER READER ALREADY CARRIES (2026-09 review
    # response): `review_queue.oar_review_items()` reads
    # `ingest_status.X` FRESH on every call, so widening the shared partition changes its
    # answer without its own code changing at all -- proof this reader imports rather than
    # restates, not merely that today's four words happen to agree with a literal someone
    # could still have hardcoded here. `check_recorded()` reads
    # `ingest_status.INGEST_REFUSAL_REASONS` the same way (not the old module-level
    # `REFUSAL_REASONS` alias, which bound the tuple OBJECT once at import and would not
    # have moved): shrinking the shared partition to exclude `needs_registry` must turn the
    # SAME refusal this module just accepted above back into a violation, with nothing here
    # changed but the import.
    orig = ingest_status.INGEST_REFUSAL_REASONS
    ingest_status.INGEST_REFUSAL_REASONS = tuple(
        v for v in orig if v != "needs_registry")
    try:
        narrowed_finds_it = _found(
            _row("999-001-0010", **{REFUSED_KEY: "needs_registry",
                                    REFUSED_NOTICE_KEY: FIXTURE_NOTICE}),
            rule="a-refusal-is-recorded-in-the-ingest-vocabulary")
    finally:
        ingest_status.INGEST_REFUSAL_REASONS = orig
    check("check_recorded() reads ingest_status.INGEST_REFUSAL_REASONS rather than a copy "
          "of it: narrowing the shared partition to exclude needs_registry must turn the "
          "SAME refusal back into a violation",
          narrowed_finds_it)


def _proof_the_commands_over_a_month(check) -> None:
    """`--run` AND THE REPORT THEMSELVES, over a September that holds every kind of rule they
    meet. The other proofs call the functions the commands are made of; which page is read,
    and what a row says afterwards, is decided by the commands. The site is a pretend one."""
    from rules_site_selftest import REFUSAL, Pretend, division
    september = "September 2026 (bulltnRsn=1781)"
    waits = {REFUSED_KEY: NOT_FETCHED, REFUSED_NOTICE_KEY: NOT_FETCHED_NOTICE}
    amended, again, waiting_for, repealed, marked, left_open, beside = (
        f"999-001-00{i}0" for i in range(1, 8))
    moved, quiet = "999-002-0010", "999-003-0010"
    numbers = (amended, again, waiting_for, repealed, marked, left_open, beside, moved, quiet)
    rows = {r["number"]: r for r in (
        _row(amended), _row(again, **waits), _row(waiting_for, **waits), _row(repealed, **waits),
        _row(marked, legal_status="repealed", legal_status_action="repeal",
             legal_status_notice=FIXTURE_NOTICE, **waits),
        _row(left_open), _row(beside), _row(moved), _row(quiet))}
    worklist = dict(_fixture_worklist((amended, "amend", HELD), (again, "amend", HELD),
                                      (repealed, "repeal", HELD), bulletin=september),
                    unread_filings=[{"filing": "AON 8-2026", "reason": "effect-unclear",
                                     "rules": [left_open]}])
    body = "(1) What the state prints today, in more than the hundred characters that the slicer wants to see. "

    def the_site(url, leave_out=(), twice=""):
        name = f"999-00{url[-1]}"
        printed = [(n, 7) for n in numbers if n[:7] == name and n not in leave_out]
        printed += [(n, 8) for n, _ in printed if n == twice]
        return division(name, *((n, version, "A Rule", body * 2) for n, version in printed))

    def month(*commands, answers=(the_site,), noted=None, day="2026-12-28", addresses=("1", "2", "3"),
              compared=None, month_of=None):
        """(exit codes, what each command printed, the divisions asked for, rows, the numbers whose text
        was replaced, the versions the watch was told of)."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            snapshots, catalog = root / "snapshots", root / "oar.yml"
            snapshots.mkdir()
            catalog.write_text(yaml.safe_dump(_fixture_catalog(*rows.values())))
            documents = {n: root / row["path"] for n, row in rows.items()}
            for number, path in documents.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(_fixture_in_force().replace("999-001-0010", number))
            documents[beside].write_text(documents[beside].read_text().replace(
                "The old text.", f"{body * 2}Statutory/Other Authority: ORS 1.002 History: TST 1-2024, adopt filed 07/26/2024"
            ).replace(f"{beside} A Rule. ", f"{beside} A Rule ").replace(
                " retrieved 2026-01-02 sha256 `" + "0" * 64 + "`\n- Source: <https://example.invalid/spoof> · "
                "retrieved 2026-01-02 · sha256 `" + "0" * 64 + "`", "", 1))
            watch, asked, said, codes = Watch(), [], [], []
            noted = {} if noted is None else noted
            watch.follow(["999"])
            watch.see("999", {n: ("6",) for n in numbers}, "2026-09-01")
            watch.see("999", {n: ("7",) if n == moved else ("6",) for n in numbers}, "2026-10-01",
                      {f"999-00{i}": i for i in addresses})

            def load_texts():
                return {**(compared or {}),
                        **{n: (address.rpartition("=")[2], "2026-10-02") for n, address in noted.items()}}

            def a_sitting():
                p = Pretend(*answers)
                asked.append(p.seen)
                return p.site

            real_hash = hash_snapshot
            with _standing_in(
                    REPO_ROOT=root, CATALOG=catalog, SNAPSHOT_DIR=snapshots, TODAY=day,
                    hash_snapshot=lambda doc, fmt: real_hash(doc, fmt, snapshots),
                    load_worklist=lambda: month_of or worklist, texts_taken=noted.update, RulesSite=a_sitting,
                    Watch=SimpleNamespace(load=lambda: watch), load_texts=load_texts,
                    documents=lambda: dict.fromkeys(numbers, Document()),
                    load_registry_by_chapter=lambda: FIXTURE_REGISTRY):
                for command in commands or (cmd_report, cmd_run, cmd_report):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                        try:
                            codes.append(command())
                        except KeyboardInterrupt:
                            codes.append("broken off")
                    said.append(out.getvalue())
            after = {r["number"]: r for r in catalog_rules(yaml.safe_load(catalog.read_text()))}
            replaced = {n for n, p in documents.items() if "What the state prints today" in p.read_text()} - {beside}
        return codes, said, [str(r.url)[-1] for s in asked for r in s], after, replaced, noted

    codes, said, asked, after, replaced, noted = month()
    read = {amended, again, waiting_for, left_open, moved}
    check("--run reads the rules this bulletin amends, the one still waiting for an earlier month's text, the one a "
          "filing leaves open and the one the watch found changed, with one request for each of their two divisions",
          (asked, replaced, codes) == (["1", "2"], read, [0, 0, 0]))
    check("...and never a rule that is out of force, marked or filed as such this month",
          not {repealed, marked} & set(noted) and all(after[n] == rows[n] for n in (repealed, marked)))
    check("...records the amended rules for this bulletin, nothing for the others, and none of them waits any longer",
          all(after[n] == _marked(n, notice=september) for n in (amended, again))
          and all(after[n] == _row(n) for n in (waiting_for, left_open, moved, beside, quiet)))
    check("...and the watch is told the version of every text it read, also of the neighbour that had not moved",
          noted == {n: oar_current_version.version_url("7") for n in read | {beside}})
    check("the report counts what is still to be read and where, before the run and after it",
          "0 of 2 rule(s) re-ingested" in said[0] and "5 rule(s) outstanding in 2 division(s)" in said[0]
          and "2 of 2 rule(s) re-ingested" in said[2] and "0 rule(s) outstanding" in said[2])
    check("...and counts the compared ones, the zero included", "0 rule(s) were compared since" in said[0])
    check("...and every command names the rules it will not read, and the filing to open",
          all(f"NOT FETCHED OAR {n} — out of force" in text for text in said
              for n in (repealed, marked))
          and all(f"LEFT OPEN OAR {left_open} — the action lines of AON 8-2026" in text
                  for text in said))
    check("...and the ones whose text may be old, until it has been read",
          [f"NOT FETCHED OAR {n} — filed against in" in text for text in said
           for n in (again, waiting_for)] == [True, True, False, False, False, False])

    # B2: a text compared after the first of the Bulletin's month has what that Bulletin filed
    since = {n: ("6", "2026-09-02") for n in (amended, again, waiting_for, left_open)}
    codes, said, asked, after, replaced, noted = month(compared={**since, moved: ("7", "2026-09-20")})
    check("a run that finds every text compared since the Bulletin came out sends no request and ends green",
          (asked, replaced, noted, codes) == ([], set(), {}, [0, 0, 0]))
    check("...records the rows as after a refresh, without reading anything",
          all(after[n] == _marked(n, notice=september) for n in (amended, again))
          and all(after[n] == _row(n) for n in (waiting_for, left_open)))
    check("...and says how many, as the report before it does",
          "4 rule(s) were compared since" in said[0] and "4 rule(s) were compared since" in said[1]
          and "0 rule(s) outstanding" in said[0])
    check("...and does not say of a compared rule that it has not been read since",
          f"NOT FETCHED OAR {again} — filed against in" in said[0] and "may be older unless" in said[0]
          and "without a request" not in said[0])
    _, _, asked, _, _, _ = month(cmd_run, compared={**since, moved: ("6", "2026-09-20")})
    check("a rule the watch calls changed is asked for although it was compared since", asked == ["2"])
    _, _, asked, _, _, _ = month(cmd_run, compared={**since, amended: ("6", "2026-09-01"), moved: ("7", "2026-09-20")})
    check("a text noted on the first of the Bulletin's month, a day of UTC, is asked for once more", asked == ["1"])
    # The rule is one this Bulletin amends; the site turns the reader away, so nothing may be recorded for it.
    _, _, asked, after, _, _ = month(cmd_run, answers=(REFUSAL,), compared={
        **since, amended: ("5", "2026-09-20"), moved: ("7", "2026-09-20")})
    check("...also where the Bulletin names it, and its row says nothing until it has been read",
          asked == ["1"] and after[amended] == rows[amended])

    # B3: a repeal that is still ahead marks nothing; the rule's History is where it is recorded
    ahead = dict(worklist, retrieved="2026-09-03", unread_filings=[], rules=[
        {"number": quiet, "action": "repeal", "corpus_state": HELD, "effective": "2027-01-01"},
        {"number": marked, "action": "suspend", "corpus_state": HELD, "effective": "2027-01-01"}])
    _, _, asked, after, _, noted = month(cmd_run, month_of=ahead)
    check("the text of a held rule with a repeal still ahead is asked for, and its row says nothing of it",
          "3" in asked and quiet in noted and after[quiet] == _row(quiet))
    codes, said, _, _, _, _ = month(cmd_check, month_of=ahead)
    check("...and --check fails until the rule's own History holds it",
          codes == [1] and f"[a-filing-still-ahead-is-in-the-history] {quiet}" in said[0])
    _, said, _, _, _, _ = month(cmd_report, month_of=ahead)
    check("...and the report counts it among the rules to read", "5 rule(s) outstanding in 3 division(s)" in said[0])
    _, _, asked, _, _, _ = month(cmd_run, month_of=ahead, compared={quiet: ("6", "2026-09-02")})
    check("...unless it was compared since the Bulletin came out", "3" not in asked)

    codes, said, asked, after, replaced, noted = month(cmd_run, answers=(
        lambda url: the_site(url, leave_out=(amended, again, waiting_for, left_open, beside)),))
    check("a rule its division does not print is recorded as refused where this bulletin asked for it",
          codes == [1] and replaced == {moved} == set(noted) and all(after[n] == _row(
              n, reingest_refused="not_served", reingest_refused_notice=september)
              for n in (amended, again)))
    check("...and one still waiting goes on waiting, so that every later run names it",
          after[waiting_for] == rows[waiting_for] and after[left_open] == rows[left_open])
    check("...and one a filing leaves open is not said to have been amended",
          ["filed a text action" in line for line in said[0].splitlines()
           if "FAIL" in line and left_open in line] == [False])
    check("...and a neighbour nobody asked about is not reported at all", beside not in said[0])

    codes, said, asked, after, replaced, noted = month(cmd_run, answers=(REFUSAL,))
    check("a site that turns this reader away leaves every row and every document as it was, and is asked once",
          codes == [1] and asked == ["1"] and not replaced and not noted and after == rows)
    _, _, asked, _, _, _ = month(cmd_run, answers=(REFUSAL,), day="2026-12-29")
    check("...and the next day starts at another division, so that one that ends the sitting blocks no other for good",
          asked == ["2"])
    turned_away = [the_site, REFUSAL]
    codes, said, asked, after, replaced, noted = month(cmd_run, cmd_report, answers=turned_away)
    check("a sitting that ends early keeps what it read, fails, and says how much is left",
          codes == [1, 0] and asked == ["1", "2"] and replaced == read - {moved} and "1 rule(s) in 1 division(s) were not read" in said[0]
          and "1 rule(s) outstanding in 1 division(s)" in said[1])
    noted, when_killed = {}, {}

    def killed(url):
        when_killed.update(noted)
        raise KeyboardInterrupt
    codes, said, asked, after, replaced, noted = month(cmd_run, answers=(the_site, killed), noted=noted)
    check("a run that is broken off has already noted the version of every text it read",
          codes == ["broken off"] and set(when_killed) == read - {moved} | {beside})
    check("...and saves what it says of them in the catalog",
          all(after[n] == _marked(n, notice=september) for n in (amended, again))
          and after[waiting_for] == _row(waiting_for))
    codes, said, asked, after, replaced, noted = month(cmd_run, answers=(
        lambda url: the_site(url[:-1] + "3") if url[-1] == "1" else the_site(url),))
    check("a division whose address opens another division is reported, nothing is recorded for it, and the next one is read",
          codes == [1] and asked == ["1", "2"] and replaced == {moved} and after == rows and "999-001" in said[0])


    twice = lambda url: the_site(url, twice=beside)
    codes, said, asked, after, replaced, noted = month(cmd_run, answers=(twice,))
    check("a neighbour printed twice, of which nobody can say which is its page, is left alone without failing the run",
          codes == [0] and replaced == read and beside not in said[0] and beside not in noted)
    codes, said, asked, after, replaced, noted = month(cmd_run, addresses=("2", "3"))
    check("a division that the weekly reading has no address for is reported and not asked for, and the next is read",
          codes == [1] and asked == ["2"] and replaced == {moved} and "999-001" in said[0])


def _proof_a_rule_is_read_under_the_number_it_is_filed_under(check) -> None:
    """A renumbered rule's row names the document of another number: the text is that number's."""
    old, new = "999-001-0010", "999-001-0020"
    found = in_force({}, _fixture_catalog(_row(old, served_as=new), _row(new)))
    check("a row whose document is filed under another number is not read under its own", set(found) == {new})
    month = _fixture_worklist((new, "amend", HELD))

    def said(row, changed, texts):
        rows = _fixture_catalog(row)
        return [[c.number for c in some] for some in outstanding(month, rows, select(month, rows)[0], changed, texts)]

    row, since = _row(old, served_as=new), {new: ("6", "2026-08-02")}
    check("...its text is looked up under the number it is filed under",
          [said(row, {}, {}), said(row, {}, since), said(row, {new}, since)] == [[[new], []], [[], [new]], [[new], []]])
    check("...and what its row records for this bulletin is not asked for again",
          said(_marked(new), {}, {}) == [[], []])


def _proof_only_a_text_that_moved_is_replaced(check) -> None:
    """THE RULE'S OWN TEXT DECIDES, on whatever page it stands (#269).

    A re-run on a later day must not stamp today over a text that did not move, and a division's
    page brings dozens of those along. So the comparison is between the words the state prints
    and the words held here, not between two pages: the page of a division hashes differently
    from the rule's own page although the rule is the same. The moved text goes through the same
    call, because a guard that never writes at all would satisfy the first half."""
    number, today = "999-001-0010", "2027-01-05"
    note = ("(1) Text long enough for the slicer to believe that the page carries a rule at all, which takes "
            "a hundred characters. [ED. NOTE: To view attachments referenced in rule text, click here %s]")
    own_page = _page(number, note % "for PDF copy.")
    held = refresh(_fixture_in_force(), *_as_reingest_one_would_compute(own_page.html.encode(), f"oar-{number}"),
                   "2026-01-02")

    def division_page(body, version=1):
        page = _page(number, body, version)
        return page._replace(html=page.html.replace("<body>", "<body><h3>Division 1</h3>"))

    for name, body in (("the same text on the page of its division", note % "for PDF copy."),
                       ("a text that differs only in how the state links its attachment there", note % "to view rule.")):
        with _a_document(text=held) as (candidate, snapshots):
            taken = {}
            wrote, problems = reingest_one(candidate, [division_page(body)], FIXTURE_REGISTRY, today, taken=taken)
            check(f"{name} changes nothing here", not wrote and not problems
                  and candidate.path.read_text() == held and not list(snapshots.iterdir()))
            check("...and is noted as the text of the version just read",
                  taken == {number: oar_current_version.version_url("1")})
    with _a_document(text=held) as (candidate, snapshots):
        taken, page = {}, division_page(note.replace("(1) Text", "(1) A new text") % "to view rule.", version=2)
        wrote, problems = reingest_one(candidate, [page], FIXTURE_REGISTRY, today, taken=taken)
        now = candidate.path.read_text()
        check("a text that moved is replaced, and the day is the day it was read",
              wrote and not problems and "(1) A new text" in now and _retrieved(now) == today)
        check("...the page it came from is kept beside it", (snapshots / f"oar-{number}.html").read_text() == page.html)
        check("...its version is noted", taken == {number: oar_current_version.version_url("2")})
        check("...the address a reader opens stays the rule's own", 'source_url: "https://example.invalid/999-001-0010"' in now)
        check("...the document says that the text was cut from the page of its division",
              "from the OARD page of its division (" in now)
        again, _ = reingest_one(candidate, [page], FIXTURE_REGISTRY, "2027-02-01")
        check("...and reading it once more changes nothing", not again and candidate.path.read_text() == now)
    with _a_document(text=held) as (candidate, _):
        page = division_page(note.replace("(1) Text", "(1) A new text") % "to view rule.", version=2)
        named = f"<body><strong>{number}</strong><br><strong>New Name</strong>"
        page = page._replace(html=page.html.replace("<body>", named))
        wrote, problems = reingest_one(candidate, [page], FIXTURE_REGISTRY, today)
        now = candidate.path.read_text()
        check("a refreshed document takes the title of the page its text came from",
              wrote and not problems and 'title: "New Name"' in now and f"# New Name (OAR {number})" in now)


def _proof_a_filing_still_ahead_is_recorded(check) -> None:
    """The state prints a filing at the head of a rule's History from the day it is made, above a text
    that is still the old one. The History is where it is recorded, so it reaches the document; its
    dates and its verb count only from the day it takes effect."""
    number, today = "999-001-0010", "2026-12-24"
    old_line = "TST 1-2024, adopt filed 07/26/2024, effective 08/01/2024"

    def printed(body, *lines):
        history = "<br>".join((*lines, old_line))
        return _page(number, f"{body}</div><div><b>History:</b><br>{history}")

    def taken_on(day, page):
        text = refresh(_fixture_in_force(), *_as_reingest_one_would_compute(page.html.encode(), f"oar-{number}"), day)
        return text.replace("status: current\n", 'status: current\neffective_date: "2024-08-01"\n'
                            'source_version: "TST 1-2024, effective 2024-08-01"\n')

    body = "(1) Text long enough for the slicer to believe that the page carries a rule at all, a hundred characters. "
    ahead = "TST 2-2026, {} filed 12/01/2026, effective 01/19/2027"
    before, amended = printed(body), printed(body, ahead.format("amend"))
    held, since = taken_on("2026-01-02", before), taken_on("2026-12-02", amended)
    for name, filing, text in (("a filed amend that is not in force yet", ahead.format("amend"), body),
                               ("a filed repeal that is not in force yet", ahead.format("repeal"), body),
                               ("a repeal ahead of a text that moved", ahead.format("repeal"), f"{body}(2) More.")):
        with _a_document(text=held) as (candidate, _):
            wrote, problems = reingest_one(candidate, [printed(text, filing)], FIXTURE_REGISTRY, today)
            now = candidate.path.read_text()
            check(f"{name} is written into the History, with the day the page was read",
                  wrote and not problems and f"History: {filing}" in now and _retrieved(now) == today)
            check("...and the status, the date and the version stay those of the filing in force",
                  _doc_status(now) == "current" and 'effective_date: "2024-08-01"' in now
                  and 'source_version: "TST 1-2024, effective 2024-08-01"' in now)
    said = [enrich_derive(now, f"oar-{number}", FIXTURE_REGISTRY, None, "current", today=date(2027, 1, day))["status"]
            for day in (18, 19)]
    check("the stored repeal repeals the document on the day it takes effect and not the day before",
          said == ["current", "repealed"])
    for day, version, wrote in (("2027-01-18", "TST 1-2024, effective 2024-08-01", False),
                                ("2027-01-19", "TST 2-2026, effective 2027-01-19", True)):
        with _a_document(text=since) as (candidate, _):
            said = reingest_one(candidate, [amended], FIXTURE_REGISTRY, day)
            now = candidate.path.read_text()
            check(f"the same words read again on {day} are dated by the filing in force on that day",
                  said == (wrote, []) and f'source_version: "{version}"' in now
                  and _retrieved(now) == (day if wrote else "2026-12-02"))
    filed = dict(_fixture_worklist((number, "repeal", HELD)), retrieved=today)
    filed["rules"][0]["effective"] = "2027-01-19"
    with _a_document(text=held) as (candidate, _):
        rows = _fixture_catalog(_row(number, path=str(candidate.path)))
        found = [f.site for f in check_ahead(rows, filed)]
        reingest_one(candidate, [printed(body, ahead.format("repeal"))], FIXTURE_REGISTRY, today)
        check("--check asks for a rule with a repeal ahead until the rule's own History holds it",
              (found, check_ahead(rows, filed)) == ([number], []))
    with _a_document(text=held) as (candidate, _):
        page = printed(body, "TST 2-2025, repeal filed 05/01/2025, effective 07/01/2025")
        wrote, problems = reingest_one(candidate, [page], FIXTURE_REGISTRY, "2025-06-01")
        check("what is in force is judged on the day the page was read, not on the day of the clock",
              wrote and not problems)
    with _a_document(text=since) as (candidate, snapshots):
        taken = {}
        wrote, problems = reingest_one(candidate, [amended], FIXTURE_REGISTRY, today, taken=taken)
        check("a filing that was printed already when the text was taken changes nothing, and the version is noted",
              not wrote and not problems and candidate.path.read_text() == since
              and taken == {number: oar_current_version.version_url("1")})
    with _a_document(text=held) as (candidate, snapshots):
        taken, page = {}, printed(body, "TST 2-2026, repeal filed 12/01/2026, effective 12/02/2026")
        wrote, problems = reingest_one(candidate, [page], FIXTURE_REGISTRY, today, notice=FIXTURE_NOTICE, taken=taken)
        check("a repeal in force would change the rule's status: it is refused by name and nothing is written",
              not wrote and [f.rule for f in problems] == ["a-filed-text-action-is-re-ingested"]
              and number in str(problems[0])
              and candidate.path.read_text() == held and not list(snapshots.iterdir()) and not taken)


def _proof_a_pinned_document_follows_the_version_listed(check) -> None:
    """#440: A DOCUMENT PINNED TO A VERSION IS REFRESHED FROM THE VERSION THE STATE LISTS NOW.

    The pin never changes when a rule is amended (a new version number is given instead), so a
    refresh that read the pinned page would see the old text forever. Where the state lists
    several versions of the number, the pinned one is this document's."""
    number, url = "999-001-0010", oar_current_version.version_url
    text = "(1) The %s text, comfortably past the hundred characters the slicer insists on before it believes a page carries a rule."
    ten, eleven = _page(number, text % "pinned", 10), _page(number, text % "amended", 11)
    held = refresh(_fixture_in_force(), *_as_reingest_one_would_compute(ten.html.encode(), f"oar-{number}"),
                   "2026-01-02")
    for name, pages, version in (("one new version", [eleven], "11"), ("the pinned version", [ten], "10"),
                                 ("the pinned version and another", [eleven, ten], "10"),
                                 ("the same text as a new version", [_page(number, text % "pinned", 12)], "12")):
        with _a_document(url("10"), held) as (candidate, _):
            taken = {}
            wrote, problems = reingest_one(candidate, pages, FIXTURE_REGISTRY, "2026-10-07", taken=taken)
            now = candidate.path.read_text()
            check(f"where the state lists {name}, the document names version {version} in all three places",
                  not problems and wrote == (version != "10") and f'source_url: "{url(version)}"' in now
                  and f"> <{url(version)}>" in now and f"- Source: <{url(version)}>" in now)
            check("...and that version is noted", taken == {number: url(version)})
    with _a_document(url("10"), held) as (candidate, _):
        wrote, problems = reingest_one(candidate, [eleven, _page(number, text % "other", 12)], FIXTURE_REGISTRY, "2026-10-07")
        check("two versions that are both not the pinned one are refused: nobody can say which is this document's",
              bool(problems) and not wrote and candidate.path.read_text() == held.replace(
                  "https://example.invalid/999-001-0010", url("10")))


def _proof_the_extracted_helper_reproduces_the_pipeline(check) -> None:
    """#290: `_as_reingest_one_would_compute()` is the ONE place `snapshot_text ->
    snapshot_slice -> flow_to_lines -> content_hash` runs, in that order, on freshly
    fetched bytes -- the exact chain that used to be hand-assembled in full in TWO
    separate places (`reingest_one` itself, and a proof of this file), plus a third,
    partial copy (`check_document`'s slice/flow half, which still goes through
    `_slice_and_flow` rather than this helper, since it starts from an already-committed
    snapshot with no raw bytes to re-derive `snapshot_text` from). Proved here two ways:
    against the SAME four functions called directly, in the order the issue itself names
    them -- an independent oracle, not a second copy of the helper's own logic, so a
    fifth normalization step added to one and not the other is caught by disagreement
    rather than trusted by construction; and against a GOLDEN HASH pinned as a literal
    below, because the first comparison alone is still a same-file copy of the helper's
    three lines and would stay green if both copies picked up an identical, wrong, extra
    step -- the golden literal is the one thing here that cannot silently move with the
    code it is checking. (The other proofs build the held document with this same helper, so
    this one, via the golden hash, is the one place a wrong `_as_reingest_one_would_compute`
    has anywhere left to fail.)"""
    number = "999-002-0020"
    doc_id = f"oar-{number}"
    raw = (f"<html><body><h1>{number}</h1><div>{number} A Rule</div><div>"
           "(1) A paragraph long enough to clear the hundred-character "
           "floor the slicer enforces, and distinctive enough that a "
           "wrong slice or a dropped normalization step would show up in "
           "the text rather than hiding behind a shared fixture.</div></body></html>").encode()
    text = snapshot_text(raw)
    body = snapshot_slice(doc_id, doc_id, text)
    want_full_text = flow_to_lines(body)
    want_sha = content_hash(raw, "html")
    got_full_text, got_sha = _as_reingest_one_would_compute(raw, doc_id)
    check("the extracted helper reproduces the hand-assembled pipeline's text, byte "
          "for byte", got_full_text == want_full_text)
    check("...and its hash", got_sha == want_sha)
    # GOLDEN VALUES, computed once against this exact fixture and pinned as literals --
    # unlike the two checks above, these cannot be satisfied by the helper and its oracle
    # drifting together, because nothing here re-derives them from the helper's own code.
    GOLDEN_FULL_TEXT_SHA256 = \
        "7bb5988d7e62b1c9049c2fcbff6a435c62983092ad6e0ddac5150d023b20be0e"
    GOLDEN_CONTENT_SHA = \
        "b1684b84c58fe66b283618de2c2d1b440957e9ac56288fa4ec4d9aa10cc036f8"
    check("...and the helper's output matches a golden hash pinned independently of "
          "either copy of the pipeline's own code",
          hashlib.sha256(got_full_text.encode("utf-8")).hexdigest()
          == GOLDEN_FULL_TEXT_SHA256 and got_sha == GOLDEN_CONTENT_SHA)


def _proof_the_status_survives_the_call_this_path_makes(check) -> None:
    """LAYER TWO, AT THE EXACT CALL SITE. `select()` refuses every rule the Bulletin took
    out of force, so nothing here should ever hand one to the enricher -- and this proves
    that if something did, the status would still come back untouched.

    Fired through `enrich_oar.derive()` rather than through `legal_status.resolve()`
    directly, because the composition is what this module actually calls and a proof of the
    inner function alone would not notice this path passing the argument in the wrong
    place. The body says nothing about a repeal; the document says `current`; the Bulletin
    says `repealed`; the answer must be `repealed`."""
    registry = load_registry_by_chapter()
    chapter = next(iter(registry))
    body = "## Full text\n\n(1) Text that mentions no history at all.\n"
    for bulletin in ("repealed", "superseded"):
        d = enrich_derive(body, f"oar-{chapter}-001-0010", registry, bulletin, "current")
        check(f"a bulletin-set {bulletin!r} survives the enrich call this path makes",
              d["status"] == bulletin)
    d = enrich_derive(body, f"oar-{chapter}-001-0010", registry, None, "repealed")
    check("...and a rule the Bulletin has said nothing about keeps what its document says",
          d["status"] == "repealed")
    # THE RESURRECTION ITSELF, WATCHED HAPPENING. Every other proof here watches the
    # arrangement HOLD, and a guarantee only ever seen holding is one nobody can tell from
    # a guarantee that stopped being enforced. This is the mutation: drop the Bulletin
    # argument on the way in -- which is exactly what a re-ingest that forgot to pass it
    # does, and what `ingest_oar.py`'s hardcoded literal did to every rule it wrote -- and
    # a rule the Bulletin repealed comes back `current`, under provenance, silently.
    resurrected = enrich_derive(body, f"oar-{chapter}-001-0010", registry, None, "current")
    check("dropping the bulletin argument RESURRECTS a repealed rule -- the failure this "
          "path exists not to have, watched happening",
          resurrected["status"] == "current"
          and enrich_derive(body, f"oar-{chapter}-001-0010", registry,
                            "repealed", "current")["status"] == "repealed")


def selftest() -> int:
    check = Checks()
    _proof_the_split_is_exact(check)
    _proof_selection(check)
    _proof_the_committed_selection(check)
    _proof_refresh(check)
    _proof_the_record_a_row_keeps(check)
    _proof_the_notice_and_the_catalog_agree(check)
    _proof_documents(check)
    _proof_the_run_refuses_what_is_not_an_amendment(check)
    _proof_the_commands_over_a_month(check)
    _proof_a_rule_is_read_under_the_number_it_is_filed_under(check)
    _proof_only_a_text_that_moved_is_replaced(check)
    _proof_a_filing_still_ahead_is_recorded(check)
    _proof_a_pinned_document_follows_the_version_listed(check)
    _proof_the_extracted_helper_reproduces_the_pipeline(check)
    _proof_the_status_survives_the_call_this_path_makes(check)
    check("every rule this module can report is declared",
          legal_status.emitted_rules(Path(__file__).read_text()) == set(CHECK_RULES))
    check("...and every declared rule was watched firing, not merely listed",
          set(CHECK_RULES) <= _FIRED)
    return check.report(
        f"{len(CHECK_RULES)} rule(s) declared, every one both emitted by this module and "
        "watched firing here -- selftest")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.check:
        return cmd_check()
    if a.run:
        return cmd_run()
    return cmd_report()


if __name__ == "__main__":
    raise SystemExit(main())
