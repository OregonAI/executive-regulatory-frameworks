#!/usr/bin/env python3
"""The one writer of a rule's LEGAL STATUS, and the gate that fails if a second appears.

  python3 src/legal_status.py             # the census of every legal-status write in src/
  python3 src/legal_status.py --mark      # derive the catalog's legal statuses from the
                                          #     committed Oregon Bulletin worklist (#229),
                                          #     and NAME every rule whose force changed
  python3 src/legal_status.py --check     # CI: one writer, and the catalog and the
                                          #     documents agree about legal status
  python3 src/legal_status.py --selftest  # CI: every rule --check enforces fires

WHY THIS EXISTS. A rule document's `status` frontmatter field is corpus-toolkit's schema
enum -- `current | superseded | repealed | proposed | draft` -- and it is A CLAIM ABOUT
OREGON LAW (CONTEXT.md, *Legal status*). ADR 0006 gives it ONE writer, the Oregon Bulletin.

It had two. Measured on `main` the day this module landed:

  src/ingest_oar.py   `status: current` written as a hardcoded literal into every rule
                      document it creates
  src/enrich_oar.py   `d["status"] = "repealed" if repealed else "current"`, derived from
                      the newest History action in the rule's own served text, stamped over
                      `^status: .*$` by `apply()` -- and COMPARED by `--check`, a gate that
                      runs nightly

That second one is not merely another writer: it is an enforcer. Once #229 records a repeal
the Bulletin filed against a rule whose OARD History line does not yet print one, the
enricher's rewrite mode would restamp the document `current` and its `--check` would fail
the build for the Bulletin being right. And once #230 re-ingests amendments automatically,
an amended rule runs straight through the ingester's literal -- silently resurrecting a rule
the Bulletin marked repealed, and publishing a false statement about Oregon law under
provenance. This is the two-writers failure that broke this repository's CI on 2026-08-22,
in the one form where the thing that drifts is not a derived view but a claim about law.

So the decision moves HERE, into `resolve()`, and both of those modules become readers of
it. Neither decides any more; each supplies what it knows and is told the answer.

THE ORDER OF AUTHORITY, and why each step sits where it does:

  1. the Bulletin      `bulletin=` -- the status the Oregon Bulletin set, carried on the OAR
                       catalog's rule entry (`legal_status`, see below). ADR 0006's writer.
                       NOTHING BELOW MAY OVERRIDE IT: that single fact is the whole safety
                       property #230 is blocked on.
  2. the rule's own    `history_repealed=` -- whether the History filing in force today
     served text       inside the rule is a repeal. It is the rule's own text and
                       it beats what a document happens to hold, which is how documents
                       reading `repealed` today came to say so.
  3. what the document `existing=` -- a caller that has learned nothing new keeps what the
     already says      document says rather than asserting over it. This is the state of a rule
                       OARD prints no History line inside: the enricher has read no
                       history rather than one that is not a repeal, and without this step
                       it would restamp `current` over whatever such a document said.
  4. `current`         nothing better is known. This is the ONLY thing this ticket lets a
                       fresh ingest assert, and it is what a first ingest of a rule OARD
                       serves normally has.

LEGAL STATUS IS NOT INGEST STATUS, and this is the failure mode of the whole area. Two
fields are spelled `status` and they mean different things (CONTEXT.md keeps two glossary
entries for exactly this reason):

  the document's `status`        whether the rule is IN FORCE -- a claim about Oregon law
  the catalog's `rules[].status` whether THIS MIRROR holds a copy, and in what shape:
                                 `ingested` (36,474), `not_ingested` (5,608, #270),
                                 `renumbered` (484), `not_served` (49)

A rule can be in force and absent here, or repealed and still held. So the Bulletin's claim
about force gets its OWN key on the catalog row -- `legal_status` -- and never borrows the
one already there. `--check` refuses either field holding the other's vocabulary, over all
42,615 committed rule entries, because the day those two collide the collision is invisible.

THE GATE IS AN ALLOWLIST, NOT A BLOCKLIST (CONTEXT.md's overriding rule). Any site in `src/`
that writes a legal-status value must say, where it sits, which of four things it is; a
site with no marker FAILS rather than being passed over, because an unmarked write is one
nobody has looked at and "could not check" is never reported as "is not there".

  WRITER              the site decides a rule's legal status. ONE MODULE MAY CARRY IT. A
                      second module carrying it is the failure this gate exists for, and it
                      fails the run.
  READER              the site STAMPS a legal status it was handed and decides nothing --
                      the enricher's line rewrite is the one such site. A reader may not
                      hold a legal-status literal of its own, and `--check` refuses one that
                      does, so "reader" cannot be used to smuggle a decision past the count.
  NOT-A-RULE          the site writes a status for something that is not an OAR rule -- an
                      executive order, an ORS section, a policy. ADR 0006 fixes the writer
                      of a RULE's legal status; those have their own sources and the
                      Bulletin is not one of them. The marker records that somebody checked
                      which corpus the site was writing into.
  NOT-A-LEGAL-STATUS  the `status` here is the catalog's ingest status, or another field
                      that shares the name. The marker is the place the two-fields-one-name
                      confusion has to be resolved out loud.

WHAT THIS GATE DOES NOT CLAIM. That a site's marker is TRUE -- a rule write mismarked
`NOT-A-RULE` reads to a scanner exactly like an executive order's. What it enforces is that
every site was read and its reading recorded next to it, and that no second module claims to
decide. The scan is also LITERAL-ONLY: it finds a legal-status value written as a constant,
so a status held in a variable and assigned from somewhere else passes it. It is deliberately
over-inclusive in the other direction -- every `status`-keyed write of one of those five
words, whatever corpus it is about -- because the cost of that is a marker on a site that
turns out to be an executive order's, and the cost of the other direction is a second writer
of Oregon law nobody knows about."""
import argparse
import ast
import contextlib
import io
import re
import sys
import tempfile
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import yaml

import ingest_status
from check_rule_ledger import RuleLedger
from ingest_status import HELD_INGEST_STATUSES, INGEST_STATUS_VALUES
from repo_lib import REPO_ROOT, Checks, assigned_string_constants

SRC = REPO_ROOT / "src"
CATALOG = REPO_ROOT / "_meta/catalog/oar.yml"
RULES_DIR = REPO_ROOT / "rules"

# corpus-toolkit's schema enum for a document's `status`. Not this repository's to extend:
# it is shared by every corpus, and #225 put renaming it out of scope.
LEGAL_STATUS_VALUES = ("current", "superseded", "repealed", "proposed", "draft")

# What a fresh ingest may assert, and only where nothing better is known (step 4 above).
UNKNOWN_BUT_SERVED = "current"

# THE OAR CATALOG'S OWN `status` VOCABULARY -- ingest status, a claim about this mirror --
# IS NOT DECLARED HERE (#333). It used to be: a module about LEGAL status hosting the
# INGEST vocabulary was the exact collision CONTEXT.md's *Ingest status* entry keeps an
# `_Avoid_` line to name ("Status, unqualified. The two fields share a name and mean
# different things, which is why both entries exist"). `ingest_status.py` is that
# vocabulary's one module now -- the value set, the held/not-held partition derived from
# it, the writers' census and the gate that compares them (`ingest-vocabulary-declared-once`,
# moved there with it). `HELD_INGEST_STATUSES` and `INGEST_STATUS_VALUES` (imported at the
# top of this file) are what `--check` below still needs, to refuse a catalog row holding
# either field's words in the other's key; the `ingest_status` module itself is imported so
# `cmd_check()` can still run ITS gate as part of `legal_status.py --check` -- the CI step
# already wired into `.github/workflows/validate-frontmatter.yml` keeps enforcing the rule
# with no workflow change, because the enforcement moved with the code that decides it, not
# with the process that happens to run it.

# The catalog key carrying a Bulletin-set legal status. Deliberately NOT `status`.
CATALOG_KEY = "legal_status"

# WHAT A FILED ACTION DOES TO A RULE'S FORCE. The mapping lives HERE, in the one writer,
# because the mapping IS the decision: a module that turned `repeal` into `repealed` and
# handed the answer to `resolve()` would be deciding a rule's legal status somewhere else,
# and ADR 0006 allows one place. Only the two actions that change FORCE are here --
# `adopt`, `amend` and `renumber` change TEXT and are #230's, which is the split ADR 0006
# makes and the reason this table is not simply every verb `check_bulletin.ACTIONS` names.
#
# A SUSPENSION IS NOT A REPEAL, and the schema enum cannot say what it is. Its five words
# are `current | superseded | repealed | proposed | draft`; `repealed` is the only one that
# names a loss of force and it means a PERMANENT one. Every suspension this corpus holds
# text for prints an END DATE -- its History text reads `temporary suspend filed ...,
# effective ... THROUGH ...` -- so writing `repealed` for one is a claim the corpus can
# disprove from its own committed text, and #229 forbids it in as many words. THE COUNT IS
# DELIBERATELY NOT RESTATED HERE: an earlier version of this comment pinned it as a literal
# (185, then drifted to 248) with nothing rechecking a number written in prose -- the same
# failure #307 exists to close, one level up. `temporary_suspension_counts()` below is the
# one place that count is computed, and `document_status_census()`'s printed line and
# CONTEXT.md's *Filed force action* entry are where it is stated; this comment does not
# restate it again, so it cannot drift a third time. Leaving
# `current` is the other direction and it is worse: CONTEXT.md defines this field as
# WHETHER THE RULE IS IN FORCE, and corpus-toolkit's consumers print `current` with no
# warning at all while printing anything else as "not current text". So the enum carries
# the part it can say -- THIS IS NOT THE OPERATIVE TEXT RIGHT NOW -- and the part it cannot
# is carried beside it in the catalog's `legal_status_action`, which is what tells a
# suspension from a repeal and is why that key exists rather than being derivable.
# The missing enum member is filed upstream as corpus-toolkit#159, not papered over
# here, and this comment is what a reader follows when that issue is settled.
#
# LEGAL STATUS - WRITER: this table is the decision, and `force_status()` below is
# the only reader of it.
FORCE_ACTIONS = {"repeal": "repealed", "suspend": "superseded"}

# The catalog keys that say WHERE a Bulletin-set legal status came from. `legal_status` is
# a claim about Oregon law and a claim about law with no citation is unattributable; these
# are what a human follows to check it, and `legal-status-cites-its-notice` requires them.
ACTION_KEY = "legal_status_action"
NOTICE_KEY = "legal_status_notice"

# The three keys a marked row states, IN THE ORDER THEY ARE WRITTEN, declared once so the
# writer, the gates and REVIEW.md read the same list. `legal-status-cites-its-notice`
# requires all three or none: a status with no notice is a claim about Oregon law nobody
# can check, and an action with no status is a filing recorded as having changed nothing.
MARKED_KEYS = (CATALOG_KEY, ACTION_KEY, NOTICE_KEY)
# the last day of a suspension that ends by itself; kept on the row because the next worklist no longer names it
END_KEY = "legal_status_through"

# The Oregon Bulletin's monthly worklist -- the NOTICE a legal status is derived from
# (ADR 0006). Read here and written nowhere: `check_bulletin.py` is its one writer.
WORKLIST = REPO_ROOT / "_meta/bulletin-worklist.yml"

# What re-derives the catalog from that notice, quoted by every rule that can
# only be fixed by running it.
REGENERATE = "python3 src/legal_status.py --mark && python3 src/enrich_oar.py"

MARKER_RE = re.compile(r"LEGAL STATUS\s+[-–—]+\s+([A-Z][A-Z_-]*)")
PURPOSES = ("WRITER", "READER", "NOT-A-RULE", "NOT-A-LEGAL-STATUS")

# How far above a write its marker may sit when the write is not inside a function, matching
# `name_readers.py`: the comment blocks in this codebase are long and one marker legitimately
# covers a small group of writes. Inside a function the marker may also sit anywhere at or
# below the `def` -- see `scan_source`.
MARKER_WINDOW = 30

# Not a purpose: what a module is marked with when the scan could not read it at all. It
# fails like an unmarked write, under its own rule, because the two are different states.
UNREADABLE = "UNREADABLE"

# Proof code is not a writer. A fixture that hands `resolve()` a synthetic Bulletin status,
# or a selftest source written to break a rule, states something about this gate rather than
# about any document -- and demanding WRITER next to it would put the marker on code that
# writes nothing. ANCHORED, and narrowly: an unanchored `fixture` alternative would exempt a
# production `load_fixture_rows()` from a gate whose whole rule is that an unmarked write
# fails, and an exemption nobody marked is the thing this module refuses everywhere else.
PROOF_FUNCTIONS = re.compile(r"^(selftest|_case_|_proof_|_fixture)")

FRONTMATTER_RE = re.compile(r"^\s*status:\s*(" + "|".join(LEGAL_STATUS_VALUES) + r")\s*$")

Site = namedtuple("Site", "path line text function purpose")

# EVERY RULE THIS MODULE CAN REPORT, and each is demonstrated failing by a proof below.
# Declared rather than counted at run time so a rule added with no proof is visible as a
# list that did not grow -- and compared against what the code actually emits, read out of
# this module's own syntax tree by `emitted_rules()`, so the declaration cannot drift from
# it. `--selftest` asserts both that this list is what the code can emit and that every
# name on it was watched firing during the run -- `_FIRED`, recorded by `Failure` itself.
CHECK_RULES = (
    # the census -- who may decide a rule's legal status, and where
    "readable-module", "legal-status-write-classified", "known-purpose",
    "a-reader-decides-nothing", "one-writer",
    # the two fields spelled `status` -- "ingest-vocabulary-declared-once" moved to
    # ingest_status.py with the vocabulary it gates (#333); this module still refuses
    # either field holding the other's words on a committed catalog row
    "two-fields-named-status", "ingest-status-is-known", "bulletin-status-is-known",
    # a marked row: what it must say, and that the document still carries it
    "legal-status-cites-its-notice", "legal-status-action-is-known",
    "legal-status-derives-from-the-action", "a-marked-rule-is-still-served",
    "the-document-reads-it", "legal-status-agrees",
    # the notice, and the half no rule about an existing row can state
    "catalog-reaches-the-rule", "a-filed-force-action-is-recorded",
    "the-notice-names-the-filing", "the-notice-is-readable",
    # what a rule's OWN History says beyond a repeal (#441), and that it is recorded
    "force-field-agrees-with-status", "history-force-is-recorded",
)

# THE CHECK-RULE LEDGER (#319). Recording a rule name when a Failure is built (`_FIRED`), the
# AST scan of this module's own source for the rule names it can EMIT (`emitted_rules()`),
# and the both-directions comparison of the two against `CHECK_RULES` used to be hand-rolled
# here -- `stated_census.py` carried the identical shape, character for character, and this
# is the one copy both now share. `Failure` and `emitted_rules` stay module-level names with
# the same signatures they always had: `reingest_oar.py` subclasses `Failure` (overriding
# `__new__` to record into ITS OWN `_FIRED`, never this one) and `bulletin_report.py` does
# the same; both call `legal_status.emitted_rules(...)` by name. Neither is touched by this
# ticket ("no caller outside these two modules changes" -- #319's own acceptance criterion),
# and neither has anything to change: the names they import still resolve the same way.
_LEDGER = RuleLedger(CHECK_RULES, __file__)
Failure = _LEDGER.Failure
emitted_rules = _LEDGER.emitted_rules


# ------------------------------------------------------------------- the one writer


def resolve(*, bulletin=None, history_repealed=None, existing=None,
            history_sunset=None, older_record=False) -> str:
    """The legal status a rule document must carry. THE ONLY PLACE THIS IS DECIDED.

    Every argument is what one caller happens to know, and `None` means "this caller has
    nothing to say", which is a different thing from `False`: `history_repealed=False` is
    an OARD History line read and found not to be a repeal, and `history_repealed=None` is
    a caller that never looked at one.

    `history_sunset` (#441) is the date of a sunset in the rule's own History that has
    PASSED and is operative (see `history_force()`), or None. It is the same kind of fact as
    a repeal in the rule's own text -- a rule that sunset no longer has legal effect -- and
    sits at the same step: below the Bulletin, above what the document already says.

    See the order of authority in this module's docstring. The first step is the safety
    property the rest of the Bulletin work rests on and it is asserted here, not implied:
    a Bulletin-set status is RETURNED UNCHANGED whatever else the caller supplies."""
    # LEGAL STATUS - WRITER: this is that one place. Nothing below step 1 may override it.
    if bulletin is not None:
        if bulletin not in LEGAL_STATUS_VALUES:
            raise ValueError(
                f"{bulletin!r} is not a legal status ({', '.join(LEGAL_STATUS_VALUES)}) -- "
                "the OAR catalog's `status` field is INGEST status and its vocabulary is "
                "not this one (CONTEXT.md, *Legal status* / *Ingest status*)")
        return bulletin
    if history_sunset is not None:
        return "repealed"
    if history_repealed:
        return "repealed"
    if older_record and existing == "superseded":
        # #439: `older_record` says the document is a versioned one (`oar-<number>-v<rsn>`);
        # an ingest marked `--superseded` made it the OLDER text of a rule OARD also holds in
        # a newer record. It is out of force only if its own History says so (the lines
        # above); otherwise it stays `superseded`, the shared schema's word for which version
        # of the text this is. A versioned document that is a different RULE is not touched.
        return "superseded"
    if history_repealed is not None:
        return "repealed" if history_repealed else UNKNOWN_BUT_SERVED
    if existing in LEGAL_STATUS_VALUES:
        return existing
    return UNKNOWN_BUT_SERVED


# ------------------------------------------- force the rule's OWN History states (#441)
#
# Two things a rule's History can say about force that are not a repeal, and the operator's
# decision on #441 (2026-10-07) for each:
#
#   a SUNSET in the rule's OWN record whose date has passed
#                                   -> `status: repealed`, basis recorded from the History
#                                      (`repeal_basis: sunset 2017-09-28 (History)`). A future
#                                      sunset leaves the rule current. (#444: the only exception
#                                      is a permanent `adopt filed` action in the rule's own
#                                      History dated after the sunset; an amendment is not one.
#                                      Owner, 2026-12-11: a sunset in a PREDECESSOR number's
#                                      record, or one the History does not place, does not
#                                      count at all. See `sunset_records()` and `_sunset()`.)
#   a SUSPENSION that is the newest BEGUN History action and is not lifted
#                                   -> stays `status: current`; the suspension is recorded
#                                      (`suspended_by`, `suspended_effective`,
#                                      `suspended_through`). An older suspension that ended
#                                      stays plain current with nothing recorded.
#
# HOW THIS COMBINES WITH THE BULLETIN. Not as a peer: the Bulletin stays authoritative where
# it has spoken. `resolve()` returns a Bulletin-set status unchanged, and `force_fields()`
# records NOTHING from the History for a rule the Bulletin has a status for, so a filed
# suspension (stamped `superseded` with `legal_status_action`) is never also described by a
# History-derived field that could contradict it. Where the Bulletin is silent, the History
# is the evidence there is, and it is read the way the repeal is: from the rule's own text,
# never inferred. The sunset test reads the operator's directive (#444) -- see `_sunset()`.
SUNSET_RE = re.compile(r"Sunset on (\d{1,2})[-/](\d{1,2})[-/](\d{4})")
DATE_RE = re.compile(r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4}|\d{2})\b")
_ACTION_ID = r"[A-Z]{2,8} \d+-\d{4}"
# "ELECT 14-2026, temporary suspend filed 07/01/2026, effective 07/01/2026 through 12/27/2026".
# The NEWEST action leads the History. "APD 18-2026, temporary suspends temporary APD 13-2026,
# filed ..." names the version it ends, and `_suspension()` says what that comes to.
SUSPEND_TEMP_RE = re.compile(
    rf"^({_ACTION_ID}), temporary suspends?(?: temporary ({_ACTION_ID}))?\b"
    r".*?filed \d{2}/\d{2}/\d{4}, "
    r"effective (\d{2}/\d{2}/\d{4})(?: through (\d{2}/\d{2}/\d{4}))?")
# older style: "Suspended by ID 12-2015, f. & cert. ef. 10-16-15" at the head of the History
SUSPEND_LEADING_RE = re.compile(
    rf"^Suspended by ({_ACTION_ID}(?:\(Temp\))?)(.*?)(?= {_ACTION_ID}|$)")

TEMP_RULE_MAX_DAYS = 180   # ORS 183.335(6): a temporary rule (or suspension) lasts at most 180 days
HistoryForce = namedtuple("HistoryForce", "sunset suspension restored", defaults=(None,))
Suspension = namedtuple("Suspension", "by effective through")


def parse_date(m):
    """(month, day, year) strings -> date, or None. Two-digit years pivot at 30 (<= 30 is 20xx)."""
    from datetime import date
    mo, dd, y = int(m[0]), int(m[1]), m[2]
    y = int(y) if len(y) == 4 else (2000 + int(y) if int(y) <= 30
                                    else 1900 + int(y))
    try:
        return date(y, mo, dd)
    except ValueError:
        return None


# A permanent filing that ADOPTS the rule: "DOA 18-2023, adopt filed 04/28/2023, effective
# 05/01/2023". `temporary adopt` does not match (the id is followed by ", temporary"), and
# neither does `amend`, `minor correction`, `renumber` or the old `f. & cert. ef.` style,
# whose line does not say what the filing did. Measured on the mirror 2026-12-09, `adopt` is
# the only verb OARD prints for a filing that puts a rule text into force.
ADOPT_RE = re.compile(
    rf"({_ACTION_ID}), adopt filed \d{{2}}/\d{{2}}/\d{{4}}, effective (\d{{2}}/\d{{2}}/\d{{4}})")


# WHOSE RECORD A SUNSET IS IN (#444, owner's decision 2026-12-11). OARD merges the History of
# every record that ever held a rule's number, newest record first, so a `Sunset on` printed in
# a History is not always the present rule's. Three forms of a PREDECESSOR's record, each
# found in the text itself (never from a rule number):
#   predecessor-bracket  the sunset is IMMEDIATELY followed by `[` (a `[` further down does
#                        not count) and the bracket says `Renumber` (#439: a bracket that does
#                        not is the rule's own record, e.g. `[SD 1-1986, f. & ef. 1-13-86 thru
#                        6-30-89]`; all 26 brackets measured 2026-12-11 say it): the old record
#                        is printed in brackets after it (`[...; Renumbered to 436-060-0018 by ...]`, or the old
#                        number renumbering out: `[...; Renumbered by LCB 3-1999 ...]`).
#   predecessor-tail     the History has a `Renumbered from` before the sunset, and everything
#                        after the sunset is the History of the old document printed again:
#                        the action ids after it (at least two) are the ordered suffix of
#                        the ids printed above it.
#   undecided            a `Renumbered from` before the sunset, but the text after it is
#                        neither: the History does not say whose sunset it is.
# Anything else is `own`. Only an `own` sunset counts. `undecided` is NOT counted (the status
# stays as it was before this directive) and review_queue.py lists each one for the owner.
RENUMBERED_FROM_RE = re.compile(r"renumbered from", re.I)
_ACTION_IN_TEXT_RE = re.compile(rf"\b{_ACTION_ID}\b")


def _bracket(text: str) -> str:
    """The bracketed run that opens `text` (which starts with `[`), to its matching `]`, or to
    the end of the text where it never closes. Brackets may nest."""
    depth = 0
    for i, ch in enumerate(text):
        depth += (ch == "[") - (ch == "]")
        if depth == 0:
            return text[:i + 1]
    return text


def sunset_records(history: str) -> list:
    """[(date, kind)] for every `Sunset on` in `history` whose date can be read, in order of
    appearance. kind: `own`, `predecessor-bracket`, `predecessor-tail` or `undecided` (see the
    note above). Pure: the date a sunset is judged against is not an input here."""
    out = []
    for s in SUNSET_RE.finditer(history):
        when = parse_date(s.groups())
        if when is None:
            continue
        before, after = history[:s.start()], history[s.end():]
        if after.lstrip().startswith("[") and "renumber" in _bracket(after.lstrip()).lower():
            kind = "predecessor-bracket"
        elif RENUMBERED_FROM_RE.search(before):
            repeated = _ACTION_IN_TEXT_RE.findall(after)
            printed = _ACTION_IN_TEXT_RE.findall(before)
            kind = ("predecessor-tail"
                    if len(repeated) >= 2 and printed[-len(repeated):] == repeated
                    else "undecided")
        else:
            kind = "own"
        out.append((when, kind))
    return out


def _sunset(history: str, today):
    """(sunset, restored) for `history`: the date of an operative passed sunset, or None, and
    the permanent adoption that put the rule back in force after it, or None.

    THE OPERATOR'S DIRECTIVE (#444, 2026-10-08), NARROWED BY THE OWNER (2026-12-11): a passed
    sunset in the rule's OWN record means the rule is NOT ACTIVE. A sunset in a predecessor
    number's record (see `sunset_records()`) does not count, and neither does one the History
    does not place: no date or status is inferred. Among own sunsets the one that governs is
    the LATEST passed one. An own sunset is lifted only by an explicit action in the rule's own
    History dated AFTER it that put the rule back into force: a permanent `adopt filed` action
    whose effective date is later than the sunset (`restored` keeps that action so a restored
    rule's line can be cited). An amendment or a minor correction is not one, and a line whose
    date cannot be read is ambiguous, and ambiguity is NOT active. A sunset still ahead of
    `today` is not a loss of force yet."""
    passed = [when for when, kind in sunset_records(history)
              if kind == "own" and when <= today]
    if not passed:
        return None, None
    sunset = max(passed)
    for a in ADOPT_RE.finditer(history):
        eff = parse_date(a.group(2).replace("/", "-").split("-"))
        if eff is not None and eff > sunset:
            return None, (eff, a.group(0))
    return sunset, None


def _suspension(history: str, today):
    """The unlifted suspension that is the NEWEST action of `history`, or None. An action is
    the newest only when it leads the History; one buried under a later action ended."""
    from datetime import datetime, timedelta
    h = history.strip()
    m = SUSPEND_TEMP_RE.match(h)
    if m:
        # ONLY A TEMPORARY VERSION ENDED, so the permanent text applies again -- unless that
        # version is what adopted the rule, and there is no other text.
        version = m.group(2)
        if version and f"{version}, temporary adopt filed" not in h:
            return None

        def d(x):
            return datetime.strptime(x, "%m/%d/%Y").date() if x else None
        susp = Suspension(m.group(1), d(m.group(3)), d(m.group(4)))
    else:
        m = SUSPEND_LEADING_RE.match(h)
        if not m:
            return None
        dates = [parse_date(x) for x in DATE_RE.findall(m.group(2))]
        thru = re.search(r"\b(?:thru|through) (\d{1,2}[-/]\d{1,2}[-/]\d{2,4})", m.group(2))
        end = parse_date(DATE_RE.match(thru.group(1)).groups()) if thru else None
        susp = Suspension(m.group(1), dates[0] if dates else None, end)
    if susp.through is not None and susp.through < today:
        return None
    # A TEMPORARY suspension cannot outlive 180 days (ORS 183.335(6)), so an old-style
    # `(Temp)` suspension with no stated end is lifted once 180 days have passed since its
    # effective date. Only a permanent suspending filing is recorded as open-ended.
    if (susp.through is None and susp.by.endswith("(Temp)") and susp.effective is not None
            and susp.effective + timedelta(days=TEMP_RULE_MAX_DAYS) < today):
        return None
    return susp


def history_force(history, today=None) -> HistoryForce:
    """What the rule's own History says about force, as of `today`: `.sunset` (date of an
    operative passed sunset) and `.suspension` (an unlifted newest-action suspension).
    Pure; `today` is a parameter so nothing depends on the day it runs."""
    from datetime import date
    today = today or date.today()
    if not history:
        return HistoryForce(None, None)
    sunset, restored = _sunset(history, today)
    return HistoryForce(sunset, _suspension(history, today), restored)


def force_fields(status, force, bulletin=None, history_repealed=None) -> dict:
    """The extra frontmatter a rule's History-derived force is recorded in, for a document
    whose `status` is already decided -- {} where nothing is to be recorded.

      repeal_basis        "sunset 2017-09-28 (History)"   status repealed by a sunset
      suspended_by        "ELECT 14-2026"                 the suspending rule's own id
      suspended_effective "2026-07-01"
      suspended_through   "2026-12-27"   (absent when the History states no end)

    Nothing is recorded where the Bulletin has a status for the rule (it stays authoritative
    and these would be a second voice), and a sunset basis only where the sunset is WHY the
    status is repealed (a repeal by the filing in force keeps its own, older way)."""
    # LEGAL STATUS - READER: records what resolve() was told; decides no status of its own.
    if bulletin is not None:
        return {}
    if status == "repealed" and force.sunset is not None and not history_repealed:
        return {"repeal_basis": f"sunset {force.sunset.isoformat()} (History)"}
    if status == UNKNOWN_BUT_SERVED and force.suspension is not None:
        s = force.suspension
        out = {"suspended_by": s.by}
        if s.effective:
            out["suspended_effective"] = s.effective.isoformat()
        if s.through:
            out["suspended_through"] = s.through.isoformat()
        return out
    return {}


HIST_LINE_RE = re.compile(r"^History:\s*(.*)$", re.M)


def history_line(body: str):
    """The rule's History, or None. It ends the page, so it is the last line that begins so: a
    rule's own text may hold one too."""
    lines = HIST_LINE_RE.findall(body)
    return lines[-1] if lines else None


FORCE_FIELD_KEYS = ("repeal_basis", "suspended_by", "suspended_effective",
                    "suspended_through")


def force_status(action: str):
    """The legal status a filed ACTION puts a rule in, or None if it changes no force.

    THE OTHER HALF OF THE ONE WRITER. `resolve()` weighs what several callers know about a
    rule; this turns the Bulletin's verb into the thing `resolve()` is handed. Both live
    here because both are the decision ADR 0006 gives one place."""
    # LEGAL STATUS - WRITER: the action-to-force table above is a decision about Oregon
    # law and this is the only place it is read.
    return FORCE_ACTIONS.get(action)


def bulletin_status_by_rule(catalog=None) -> dict:
    """{the number a rule's document is filed under: legal status} for every catalog rule
    entry the Bulletin has set one on.

    `--check` prints the count on every run, so that marks which silently went away are visible."""
    return {held_as(r): r[CATALOG_KEY] for r in catalog_rules(catalog)
            if r.get(CATALOG_KEY) is not None}



def held_as(row) -> str:
    """The number a row's document is filed under, which is the one the Bulletin prints: a row may
    keep the number asked for, while the state serves the rule under another."""
    return row.get("served_as") or row.get("number")


def rows_by_rule_number(catalog) -> dict:
    """{rule number: the OAR catalog row that serves it}.

    KEYED ON BOTH `number` AND `served_as`, because 484 rows are the number this corpus
    ASKED FOR and the document on disk is filed under the number OARD SERVED -- 42 of the
    318 rules the August 2026 bulletin amended are reachable only through `served_as`, and a
    lookup on `number` alone would report them as rules the catalog does not name. A row's
    own `number` WINS a collision (5 served-as values are also some other row's number):
    it is the row's identity, and the fallback is a redirect."""
    by_served = {r["served_as"]: r for r in catalog_rules(catalog) if r.get("served_as")}
    by_number = {r["number"]: r for r in catalog_rules(catalog) if r.get("number")}
    return {**by_served, **by_number}


def takes_effect_later(row, worklist) -> bool:
    """Whether the end of force this row files was still ahead on the day the bulletin was read
    (`retrieved`, never today: a gate would turn red on the day a repeal takes effect)."""
    day, read = row.get("effective"), worklist.get("retrieved")
    return bool(day and read) and str(day) > str(read)


def has_ended(day, worklist) -> bool:
    """Whether a suspension that lasts through `day` was over when the bulletin was read. Never today's
    day, for the reason `takes_effect_later` gives."""
    read = worklist.get("retrieved")
    return bool(day and read) and str(day) < str(read)


def suspensions_over(catalog, worklist) -> dict:
    """{the number a rule's document is filed under: the last day} for every marked suspension that was
    over when the bulletin was read."""
    return {held_as(row): str(row[END_KEY]) for row in catalog_rules(catalog)
            if row.get(ACTION_KEY) == "suspend" and has_ended(row.get(END_KEY), worklist)}


def _held_force_rows(worklist) -> list:
    """The worklist's repeals and suspensions of held rules."""
    return [row for row in worklist.get("rules") or []
            if isinstance(row, dict) and row.get("corpus_state") == "held" and force_status(row.get("action"))]


def filed_force_actions(worklist, catalog) -> dict:
    """{the number a rule's document is filed under: (legal status, the action that caused it,
    a suspension's last day or None)} for every force action one bulletin filed against a rule this corpus HOLDS.

    ONE PLACE, read by the writer and by the gate that checks the writer ran. A second
    copy of this precedence would let `mark()` and `check_filings()` disagree about what
    the same month says, which is the one fact written twice this module exists to refuse.

    A PERMANENT LOSS OF FORCE BEATS A TEMPORARY ONE, IN EITHER ORDER. One month can file
    both against one rule, and taking the rows in file order would make the answer depend
    on which was written second -- a repealed rule left `superseded` because its suspension
    came after is a permanent loss of force served as a recoverable one, this ticket's
    failure mode inverted. (Two suspensions of one rule are one row: `check_bulletin.py`.)

    ONE THAT TAKES EFFECT LATER IS LEFT OUT (`takes_effect_later`): the rule is in force until
    then. The state prints it in the rule's History, and `enrich_oar.py` acts on its day. NOT WHERE
    THE RULE IS OUT OF FORCE ALREADY, marked in `catalog` or suspended in this worklist: the text of
    such a rule is not read again, so nothing else would record it. So a second suspension filed while
    the first one runs gives the mark its end at once. A repeal counts at once too, also where the
    suspension ends some days before the repeal's day: the rule is then served as repealed early.
    A SUSPENSION THAT HAD ENDED (`has_ended`) is left out."""
    rows = [row for row in _held_force_rows(worklist)
            if not (row["action"] == "suspend" and has_ended(row.get("through"), worklist))]
    filed, over = {}, suspensions_over(catalog, worklist)
    out_already = set(bulletin_status_by_rule(catalog)) - set(over)
    out_already |= {row.get("number") for row in rows
                    if row["action"] == "suspend" and not takes_effect_later(row, worklist)}
    for row in sorted(rows, key=lambda r: r["action"] == "repeal"):      # the repeal comes last and counts
        if takes_effect_later(row, worklist) and row.get("number") not in out_already:
            continue
        action = row["action"]
        end = str(row["through"]) if action == "suspend" and row.get("through") else None
        filed[row["number"]] = (force_status(action), action, end)
    return filed


def still_ahead(worklist, catalog) -> dict:
    """{the number a rule's document is filed under: (action, day)} for every held rule with a repeal or
    suspension that is filed and not filed as in force yet, so that no command passes over it in silence."""
    filed, ahead = filed_force_actions(worklist, catalog), {}
    for row in _held_force_rows(worklist):
        number = row.get("number")
        if (number not in filed and takes_effect_later(row, worklist)
                and (number not in ahead or row["action"] == "repeal")):
            ahead[number] = (row["action"], str(row["effective"]))
    return ahead


def filed_census(catalog, worklist) -> str:
    """The census line of the Bulletin's marks, BY ACTION: the schema enum cannot make that
    distinction, and one count of "rules out of force" would let every suspension become a repeal
    with the total unchanged, which is exactly the collapse #229 forbids.
    `catalog_force_action_counts()` is also what `stated_census.py` resolves a
    `census:legal_status_docs.filed_*` tag against (#307), so this line and CONTEXT.md agree."""
    by_action = catalog_force_action_counts(catalog)
    return (f"{by_action['total']} rule(s) marked out of force by the Bulletin: "
            + ", ".join(f"{a} {by_action[a]} ({force_status(a)})" for a in sorted(FORCE_ACTIONS))
            + f"; {len(filed_force_actions(worklist, catalog))} filed by {worklist.get('bulletin')}, "
              f"every one recorded; {len(still_ahead(worklist, catalog))} more not in force on the day it was read")


def rules_left_open(worklist) -> dict:
    """{rule number: the filing} for every rule a filing is about whose lines leave open what is
    in force (`effect-unclear`; the worklist names it beside the filing, not as a row). What
    the filing did is a person's to read. THAT it is about the rule is known: such a rule is
    neither unannounced nor unwatched, and the filing says nothing about any other rule."""
    return {str(number): str(entry.get("filing"))
            for entry in worklist.get("unread_filings") or [] if isinstance(entry, dict)
            for number in entry.get("rules") or []}


def catalog_force_action_counts(catalog=None) -> dict:
    """How many committed OAR catalog rows carry each Bulletin-filed FORCE action
    (`legal_status_action`) -- CONTEXT.md's *Legal status* and *Filed force action*
    entries' counts of filed repeals and suspensions (#307 code review: `cmd_check()` already
    prints exactly this `Counter` every run, so those two figures sat as `observed:` marks
    only because nothing exposed the count it was already computing by name).

    Named categories, THE ZEROES INCLUDED (AGENTS.md) -- every action `FORCE_ACTIONS`
    knows, not just the ones the catalog currently holds, so an action that happens to be
    zero this month reads as measured rather than as never asked. A row with no
    Bulletin-set `legal_status` at all (the overwhelming majority of the catalog) carries no
    action and is not counted -- this is a census of FILED ACTIONS, not of rules.

    `catalog=None` reads the committed OAR catalog; `--selftest` passes a synthetic one
    built the same way every other proof in this module does (`_fixture_catalog`)."""
    counts = {a: 0 for a in FORCE_ACTIONS}
    total = 0
    for r in catalog_rules(catalog):
        if r.get(CATALOG_KEY) is None:
            continue
        counts[r.get(ACTION_KEY)] = counts.get(r.get(ACTION_KEY), 0) + 1
        total += 1
    counts["total"] = total
    return counts


def mark(catalog, worklist) -> tuple:
    """Write every force action the Bulletin filed against a rule this corpus HOLDS onto
    its OAR catalog row. Returns (rows changed, Problems).

    MARKED, NEVER DELETED (ADR 0006). Nothing here removes a document, a path or an ingest
    status: this corpus mirrors ORS sections that cite administrative rules, and a citation
    resolves through the catalog row and the file it names. What changes is three keys on
    a row that keeps everything else it had.

    A MARK THIS WORKLIST'S OWN BULLETIN DOES NOT FILE IS TAKEN BACK, which is what a month
    read again by a repaired reader comes to. Without it the row `the-notice-names-the-filing`
    refuses could not be cleared by the command that finding names. Not where a filing could
    not be read, which may hold the repeal that is missing: one that names the rules it leaves
    open keeps the marks on those, any other keeps them all. A row citing any other bulletin is
    left alone: this worklist cannot say anything about it. TAKING BACK REMOVES, IT DOES NOT
    RESTORE: a mark of an earlier bulletin that this one had overwritten is gone.

    THE CATALOG WRITES AND THE DOCUMENT READS. This function stops at the catalog;
    `enrich_oar.py` stamps the document from `bulletin_status_by_rule()`, so a legal status
    is decided in one place and written into every file from one other.

    A ROW IS ONLY WRITTEN FOR A RULE RECORDED `held`. A claim about Oregon law needs a
    document to carry it, and `the-document-reads-it` refuses a row stating one for a
    document nobody can find -- so a repeal filed against a chapter this corpus never
    mirrored is left alone rather than recorded as a fact nothing here serves.

    Both arguments are passed in rather than read here, so `--selftest` can fire the whole
    write against a synthetic bulletin and a synthetic catalog."""
    rows = rows_by_rule_number(catalog)
    filed, problems = filed_force_actions(worklist, catalog), []
    for number in sorted(set(filed) - set(rows)):
        problems.append(Failure(
            "catalog-reaches-the-rule", f"{number}",
            f"the Bulletin filed a {filed[number][1]} against it and the OAR catalog "
            "names no such rule, so there is no row to write the status onto and no "
            "document to stamp it from. The catalog writes and the document reads -- a "
            "rule reachable from neither is drift, not an accident"))
        filed.pop(number)

    notice, changed = worklist.get("bulletin"), 0
    over = suspensions_over(catalog, worklist)
    for number, (status, action, end) in filed.items():
        row = rows[number]
        if (*(row.get(k) for k in MARKED_KEYS), row.get(END_KEY)) == (status, action, notice, end):
            continue
        # LEGAL STATUS - WRITER: the three keys, written together. The status is what the
        # document reads; the action is the part of the fact the schema enum cannot hold
        # (a suspension is not a repeal); the notice is the citation that makes a claim
        # about Oregon law checkable. `legal-status-cites-its-notice` refuses any of the
        # three arriving without the others.
        for key, value in zip(MARKED_KEYS, (status, action, notice)):
            row[key] = value
        row.pop(END_KEY, None)
        if end:
            row[END_KEY] = end      # after the three, so that the file reads in that order
        changed += 1
    for row in catalog_rules(catalog):
        number = held_as(row)
        if number not in filed and ((number in over and row.get(END_KEY)) or (
                notice and row.get(NOTICE_KEY) == notice and not filings_that_may_file(number, worklist))):
            for key in (*MARKED_KEYS, END_KEY):
                row.pop(key, None)
            changed += 1
    return changed, problems


def filings_that_may_file(number, worklist) -> list:
    """What may hold an action on this rule that the worklist has no row for, by name: a filing
    that leaves open what is in force for this very rule, and every filing that names no rules.
    A worklist without rows, or without a word on what was unread, may lack anything."""
    unread = worklist.get("unread_filings")
    if not worklist.get("rules") or not isinstance(unread, list):
        return [f"{_label(WORKLIST)}, which does not say what was unread"]
    return [str(u.get("filing") if isinstance(u, dict) else u) for u in unread
            if not isinstance(u, dict) or not u.get("rules") or number in u["rules"]]


def the_unread_may_hold_it(filings) -> str:
    """What a finding says about a row whose filing may be among those: could not check, and
    the two ways to check."""
    return (f"What the worklist lists as unread may hold it ({', '.join(filings)}): open that "
            "and enter the rule's action as a row, or read the bulletin again once it can be "
            "opened -- run: python3 src/check_bulletin.py --rsn <n>")


def catalog_rules(catalog=None):
    """Every rule entry in the OAR catalog, flat."""
    cat = catalog if catalog is not None else yaml.safe_load(CATALOG.read_text())
    for ch in cat.get("chapters") or []:
        for d in ch.get("divisions") or []:
            rules = d.get("rules")
            if not isinstance(rules, list):
                continue
            yield from rules


# ------------------------------------------------------------------- the census


def _frontmatter_writes(lines):
    """Lines writing a legal status as a frontmatter literal -- `status: current` inside a
    document template.

    Read off the TEXT rather than the syntax tree, unlike everything below it: these sit
    inside multi-line f-strings, where the constant chunk carrying the line begins many
    lines above it and an AST position would put the marker window over the wrong code."""
    for i, line in enumerate(lines, 1):
        if FRONTMATTER_RE.match(line.split("#")[0].rstrip()):
            yield i


def _yields_a_status(node) -> bool:
    """Whether an expression evaluates to a legal-status literal."""
    return bool(assigned_string_constants(node) & set(LEGAL_STATUS_VALUES))


def _status_key_writes(tree):
    """Lines assigning a legal-status word to something named `status`.

    Through the syntax tree, because the shapes differ and the text does not distinguish
    them: `d["status"] = "repealed" if repealed else "current"`, `{"status": "repealed"}`,
    `status = "current"`, `f(status="draft")`. A READ of the key writes nothing and is not
    a site -- this gate is about who decides, not about who looks."""
    def decides(value):
        return any(isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and n.value in LEGAL_STATUS_VALUES for n in ast.walk(value))

    def names_status(target):
        if isinstance(target, ast.Subscript):
            return isinstance(target.slice, ast.Constant) and target.slice.value in (
                "status", CATALOG_KEY)
        if isinstance(target, ast.Name):
            return target.id in ("status", CATALOG_KEY)
        if isinstance(target, ast.Attribute):
            return target.attr in ("status", CATALOG_KEY)
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and decides(node.value):
            if any(names_status(t) for t in node.targets):
                yield node.lineno
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            if names_status(node.target) and decides(node.value):
                yield node.lineno
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (isinstance(k, ast.Constant) and k.value in ("status", CATALOG_KEY)
                        and decides(v)):
                    yield k.lineno
                # A MAPPING ONTO A LEGAL STATUS DECIDES ONE, whatever its keys are called.
                # `{"repeal": "repealed", "suspend": "superseded"}` turns the Bulletin's
                # verb into a claim about Oregon law and names no key `status` anywhere,
                # so every rule above it passed over the most consequential table #229
                # adds -- and that table is the shape the next second writer takes.
                # Narrower than `decides()` on purpose, and asymmetric: the VALUE must be
                # the status. A dict KEYED by one (`{"repealed": "no longer in force"}`)
                # is a lookup that writes nothing, and reporting it would put this gate on
                # every consumer that renders the field.
                elif _yields_a_status(v):
                    yield (k or v).lineno
        elif isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg in ("status", CATALOG_KEY) and decides(kw.value):
                    yield kw.value.lineno
        # A FUNCTION THAT RETURNS ONE DECIDES ONE. Without this the strongest write in the
        # repository would be invisible to its own gate: `resolve()` below assigns nothing
        # and keys nothing -- it hands the answer back -- so a scan looking only for
        # assignments would report a corpus with no writer at all and pass. Narrower than
        # `decides()` on purpose: the RETURNED VALUE must be the status, not merely contain
        # the word, or `return [r for r in rows if r["status"] == "current"]` -- a filter
        # that writes nothing -- would be reported as a write of Oregon law.
        elif isinstance(node, ast.Return) and node.value is not None \
                and _yields_a_status(node.value):
            yield node.lineno


def _status_line_rewrites(tree):
    """Lines rewriting a document's existing `status:` line in place -- the `re.sub` shape
    the enricher stamps every file with.

    Its VALUE is not a constant, so nothing above finds it, and it is the most powerful
    write in the repository: it replaces whatever a document already said."""
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("sub", "subn")):
            continue
        if any(isinstance(a, ast.Constant) and isinstance(a.value, str)
               and re.search(r"\bstatus:", a.value) for a in node.args):
            yield node.lineno


def _enclosing_functions(tree):
    """{line: (innermost function name, its `def` line)} for every line inside a body."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for line in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                out[line] = (node.name, node.lineno)
    return out


def scan_source(path: str, source: str) -> list:
    """Every legal-status write in one module, with the marker classifying it (or None).

    A module that does not PARSE is reported as one unreadable site rather than skipped:
    it is a module this scan could not read, which is not the same as one with no writes."""
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return [Site(path, e.lineno or 0, f"module does not parse: {e.msg}", None,
                     UNREADABLE)]
    lines = source.splitlines()
    functions = _enclosing_functions(tree)
    markers = {}
    for i, line in enumerate(lines, 1):
        m = MARKER_RE.search(line)
        if m:
            markers[i] = m.group(1)

    found = set(_frontmatter_writes(lines)) | set(_status_key_writes(tree)) \
        | set(_status_line_rewrites(tree))
    sites = []
    for line in sorted(found):
        function, def_line = functions.get(line, (None, line))
        if function and PROOF_FUNCTIONS.search(function):
            continue
        # WHERE A MARKER MAY SIT: within `MARKER_WINDOW` lines above the write, or ANYWHERE
        # IN THE SAME FUNCTION. The second half is not a loosening for its own sake -- four
        # of the writes this gate found are `status: current` lines inside multi-line
        # frontmatter templates, where a `#` comment cannot be placed at all -- it would be
        # written into every document -- so the nearest line that can carry one is the
        # comment block above the function, up to 42 lines away.
        start = min(line, def_line) - MARKER_WINDOW
        near = [n for n in markers if start <= n <= line]
        sites.append(Site(path, line, lines[line - 1].strip(), function,
                          markers[max(near)] if near else None))
    return sites


def _label(path) -> str:
    try:
        return str(Path(path).relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def census(paths=None) -> list:
    """Every legal-status write in src/, in file and line order."""
    paths = sorted(paths if paths is not None else SRC.glob("*.py"))
    sites = []
    for p in paths:
        sites += scan_source(_label(p), Path(p).read_text())
    return sites


def _holds_a_status_literal(text: str) -> bool:
    """Whether a source line names one of the five legal-status words inside a string.

    Word-bounded and quote-bounded so `d["status"]` and a variable called `current_rules`
    do not read as literals -- what is being looked for is the WORD written out as a value,
    which is what deciding a status looks like."""
    return any(re.search(rf"""['"]{v}['"]|:\s*{v}\b""", text) for v in LEGAL_STATUS_VALUES)


def check_sites(sites) -> list:
    """Every way the census violates the one-writer contract, as Failures."""
    failures = []
    for s in sites:
        if s.purpose == UNREADABLE:
            failures.append(Failure(
                "readable-module", f"{s.path}:{s.line}",
                f"{s.text} -- no legal-status write in it could be evaluated, which is not "
                "the same as its having none"))
        elif s.purpose is None:
            failures.append(Failure(
                "legal-status-write-classified", f"{s.path}:{s.line}",
                f"writes a legal status with no marker within {MARKER_WINDOW} lines above "
                f"it or anywhere in its function: {s.text[:70]!r}. A rule's `status` is a "
                f"claim about Oregon law and ADR 0006 gives it one writer -- mark the site "
                f"`LEGAL STATUS - {'|'.join(PURPOSES)}` and say which it is"))
        elif s.purpose not in PURPOSES:
            failures.append(Failure(
                "known-purpose", f"{s.path}:{s.line}",
                f"marked {s.purpose!r}, which is not one of {', '.join(PURPOSES)}"))
        # THE ESCAPE HATCH, CLOSED. Without this a second writer could keep its hardcoded
        # `status: repealed` and call itself a reader, and the one-writer count -- which
        # only counts modules carrying WRITER -- would report one writer and pass. A reader
        # is a site that stamps a value it was handed, so it holds no legal-status word of
        # its own, and that is mechanically checkable where the marker's truth is not.
        elif s.purpose == "READER" and _holds_a_status_literal(s.text):
            failures.append(Failure(
                "a-reader-decides-nothing", f"{s.path}:{s.line}",
                f"marked READER and holds the legal-status literal it claims to have been "
                f"handed: {s.text[:70]!r}. A site that names the status is deciding it -- "
                "mark it WRITER and it will be counted, or take the literal out"))

    # THE RULE THIS MODULE EXISTS FOR. Counted over MODULES and not over sites: the one
    # writer legitimately decides in more than one place inside its own file, and what may
    # not happen is a SECOND FILE claiming to decide.
    writers = sorted({s.path for s in sites if s.purpose == "WRITER"})
    if len(writers) > 1:
        for path in writers:
            failures.append(Failure(
                "one-writer", path,
                f"{len(writers)} modules write legal status and ADR 0006 allows ONE: "
                f"{', '.join(writers)}. Two writers drift, and the thing that drifts here "
                "is a claim about Oregon law -- an amended rule running through a second "
                "writer's `current` resurrects one the Bulletin marked repealed. Route this "
                "site through `legal_status.resolve()` and mark it READER, or say which of "
                "the other purposes it is"))
    return failures


# ------------------------------------------------------------------- committed data


def check_committed(catalog, doc_status) -> list:
    """Every way the COMMITTED data breaks the one-writer arrangement, as Failures.

    `doc_status` is {rule number: the document's `status`}, passed in rather than read here
    so the rules can be fired against fixtures by `--selftest`. A number ABSENT from it is
    a document this run could not read, which is reported rather than skipped."""
    failures = []
    for r in catalog_rules(catalog):
        num = held_as(r)
        ingest, legal = r.get("status"), r.get(CATALOG_KEY)

        # THE TWO FIELDS NAMED `status`, kept apart by measurement rather than by the
        # glossary alone. A catalog row saying `status: repealed` is a claim about Oregon
        # law written into the field that means "does this mirror hold a copy", and the day
        # it happens nothing else in the repository would notice.
        if ingest is not None and ingest in LEGAL_STATUS_VALUES:
            failures.append(Failure(
                "two-fields-named-status", f"{num}",
                f"catalog `status: {ingest}` is a LEGAL status in the field that means "
                f"INGEST status ({', '.join(INGEST_STATUS_VALUES)}). A rule can be in force "
                f"and absent here, or repealed and still held -- a Bulletin-set status "
                f"belongs in `{CATALOG_KEY}` (CONTEXT.md, *Legal status* / *Ingest status*)"))
        if ingest is not None and ingest not in INGEST_STATUS_VALUES \
                and ingest not in LEGAL_STATUS_VALUES:
            failures.append(Failure(
                "ingest-status-is-known", f"{num}",
                f"catalog `status: {ingest}` is not one of the ingest-status words this "
                f"module knows ({', '.join(INGEST_STATUS_VALUES)}). A word in neither "
                "vocabulary is one nothing here can tell a claim about this mirror from a "
                "claim about Oregon law by -- if `ingest_oar.py` writes it, "
                "`ingest-vocabulary-declared-once` will name it too; if nothing does, it is "
                "a value nobody declared"))
        if legal is not None and legal in INGEST_STATUS_VALUES:
            failures.append(Failure(
                "two-fields-named-status", f"{num}",
                f"catalog `{CATALOG_KEY}: {legal}` is an INGEST status in the field that "
                f"means LEGAL status ({', '.join(LEGAL_STATUS_VALUES)})"))
        elif legal is not None and legal not in LEGAL_STATUS_VALUES:
            failures.append(Failure(
                "bulletin-status-is-known", f"{num}",
                f"{legal!r} is not one of corpus-toolkit's {', '.join(LEGAL_STATUS_VALUES)}"))

        # WHERE THE CLAIM CAME FROM. `legal_status` is the Oregon Bulletin's word for
        # whether a rule is in force, and a claim about Oregon law with no citation is
        # unattributable -- nobody can check it and nothing can tell it from a value
        # somebody typed. The ACTION is not decoration either: it is the half of the fact
        # corpus-toolkit's five-word enum has no room for, so a row that loses it can no
        # longer tell a suspension from a repeal (ADR 0006, and #229's whole point).
        action, notice = r.get(ACTION_KEY), r.get(NOTICE_KEY)
        # ALL THREE OR NONE, counted rather than tested pairwise. Written as
        # `(legal is not None) != (bool(action) and bool(notice))` this rule PASSED a row
        # carrying an action alone -- both sides came out false, so a row saying a repeal
        # was filed while saying no rule lost its force and naming no bulletin read as
        # clean. A guard that fires on the wrong condition is one nobody can tell from a
        # guard that works, and this one was watched failing on each of the three keys
        # only after it was written to count them.
        present = [k for k, v in ((CATALOG_KEY, legal), (ACTION_KEY, action),
                                  (NOTICE_KEY, notice)) if v is not None]
        if present and len(present) != len(MARKED_KEYS):
            failures.append(Failure(
                "legal-status-cites-its-notice", f"{num}",
                f"holds {', '.join(present)} and not "
                f"{', '.join(k for k in MARKED_KEYS if k not in present)}. "
                "The three are one record and arrive together: the status is what the "
                "document reads, the action is what the schema enum cannot say, and the "
                "notice is the bulletin a human opens to check the claim. Any of them "
                "without the others is a statement about Oregon law nobody can follow -- "
                f"re-derive with: {REGENERATE}"))
        elif legal is not None and action not in FORCE_ACTIONS:
            failures.append(Failure(
                "legal-status-action-is-known", f"{num}",
                f"{ACTION_KEY}={action!r} changes no rule's FORCE. The Bulletin's actions "
                f"that do are {', '.join(sorted(FORCE_ACTIONS))}; an adoption, an "
                "amendment or a renumber changes TEXT, which re-ingests on its own "
                "(ADR 0006) and is not a claim anybody set a legal status from"))
        elif legal is not None and force_status(action) != legal:
            failures.append(Failure(
                "legal-status-derives-from-the-action", f"{num}",
                f"is recorded {action!r} and {legal!r}, and a {action} makes a rule "
                f"{force_status(action)!r}. The two are ONE FACT WRITTEN TWICE and this is "
                "the gate on their agreement -- a row reading `suspend` beside `repealed` "
                "publishes a temporary loss of force as a permanent one, which is the "
                "substitution #229 exists to prevent"))
        if r.get(END_KEY) is not None and not (
                action == "suspend" and re.fullmatch(r"\d{4}-\d\d-\d\d", str(r[END_KEY]))):
            failures.append(Failure(
                "legal-status-cites-its-notice", f"{num}",
                f"states {END_KEY}={r[END_KEY]!r} on a row marked {action!r}. Only a suspension ends by itself, and "
                "its last day is an ISO date, compared as text with `retrieved` -- correct it or take it off the row"))
        # MARKED, NEVER DELETED. The catalog row is what a citation resolves through, so a
        # row that carries a repeal while saying this mirror no longer holds the rule is
        # the deletion ADR 0006 refuses, recorded as though it were the marking.
        if legal is not None and ingest not in HELD_INGEST_STATUSES:
            failures.append(Failure(
                "a-marked-rule-is-still-served", f"{num}",
                f"carries {CATALOG_KEY}={legal!r} and ingest status {ingest!r}, which is "
                f"not one of {', '.join(HELD_INGEST_STATUSES)}. ADR 0006 marks a repealed "
                "rule and KEEPS it: this corpus mirrors ORS sections that cite "
                "administrative rules, and a row that stops naming a served document "
                "breaks every citation pointing at it while still looking answered"))

        # ONE FACT DECLARED TWICE, AND THE GATE ON THEIR AGREEMENT. The catalog is the
        # writer and the document is a reader (ADR 0006); a document that stopped agreeing
        # with the row it was stamped from is the drift this arrangement is supposed to make
        # detectable rather than accidental.
        if legal in LEGAL_STATUS_VALUES:
            if num not in doc_status:
                failures.append(Failure(
                    "the-document-reads-it", f"{num}",
                    f"the catalog says the Bulletin set {legal!r} and no document could be "
                    "read to carry it. A row stating a legal status for a document nobody "
                    "can find asserts something about Oregon law that nothing serves -- "
                    "could not check is never reported as is not there"))
            elif doc_status[num] != legal:
                failures.append(Failure(
                    "legal-status-agrees", f"{num}",
                    f"the catalog says the Bulletin set {legal!r} and the document says "
                    f"{doc_status[num]!r}. The catalog writes and the document reads -- "
                    "re-stamp it rather than editing the document by hand"))
    return failures



def check_filings(catalog, worklist) -> list:
    """The rule that makes every other rule here unsatisfiable by doing nothing.

    Everything in `check_committed` checks a row that EXISTS. Strip the three keys off all
    of them and every one of those rules passes on a corpus publishing every repealed
    rule as `current` -- a gate a blank field satisfies, which is the shape #226 and #228
    both had to close. This one reads the NOTICE and asks what is missing from the catalog,
    so the only way to satisfy it is to have done the work.

    Both directions, because they fail differently. A filing nothing recorded serves a
    rule that lost its force as though it had not; a row citing this month's bulletin for
    a filing the bulletin does not contain is a claim with a citation that does not support
    it, which is worse than an uncited one because it looks checked.

    SCOPED TO THE BULLETIN THIS WORKLIST HOLDS. This corpus keeps one month's worklist at a
    time, so a row citing an earlier bulletin is one this run has nothing to read it
    against -- it is left alone rather than reported, because could not check is never
    reported as is not there."""
    # NOTHING TO CHECK AGAINST IS NOT A CLEAN BILL. A worklist this could not read yields
    # no filings, and no filings is exactly what a corpus with nothing outstanding looks
    # like -- so the gate refuses rather than reporting the catalog complete on the
    # strength of having read nothing. Its SHAPE is `check_bulletin.py --check`'s to
    # report; this says only that the notice could not be read here.
    rules = worklist.get("rules") if isinstance(worklist, dict) else None
    if not isinstance(rules, list) or not rules:
        return [Failure(
            "the-notice-is-readable", _label(WORKLIST),
            f"holds no rule actions ({rules!r}), so nothing here can say which repeals and "
            "suspensions the catalog is missing. Every bulletin measured has named "
            "hundreds; a worklist that cannot be read and a month in which nothing was "
            "filed are different things -- run: python3 src/check_bulletin.py")]
    rows = rows_by_rule_number(catalog)
    notice = worklist.get("bulletin")
    filed, left_open = filed_force_actions(worklist, catalog), rules_left_open(worklist)
    failures = []
    for number, (status, action, end) in sorted(filed.items()):
        row = rows.get(number)
        # A number the catalog does not name is `check_bulletin.py --check`'s
        # `catalog-knows-the-rule`, and reporting it twice would put one defect in two
        # gates' counts.
        if row is None:
            continue
        held = tuple(row.get(k) for k in MARKED_KEYS)
        if held != (status, action, notice):
            failures.append(Failure(
                "a-filed-force-action-is-recorded", f"{number}",
                f"{notice} filed a {action} against it and this corpus holds the rule, and "
                f"its catalog row says {held!r} rather than "
                f"{(status, action, notice)!r}. Until the row says so the document is "
                f"served as though nothing had happened -- run: {REGENERATE}"))
        elif row.get(END_KEY) != end:
            failures.append(Failure(
                "a-filed-force-action-is-recorded", f"{number}",
                f"{notice} files a {action} that lasts through {end!r} and its catalog row says "
                f"{row.get(END_KEY)!r} -- run: {REGENERATE}"))
    over = suspensions_over(catalog, worklist)
    for row in sorted(catalog_rules(catalog), key=lambda r: str(held_as(r))):
        number = held_as(row)
        if number not in filed and number in over and row.get(END_KEY):
            failures.append(Failure(
                "a-filed-force-action-is-recorded", f"{number}",
                f"is still marked for a suspension that lasted through {over[number]}, and {notice} was read "
                f"after that day -- run: {REGENERATE}"))
        elif row.get(NOTICE_KEY) == notice and number not in filed:
            unread = filings_that_may_file(number, worklist)
            failures.append(Failure(
                "the-notice-names-the-filing", f"{number}",
                f"cites {notice!r} for a {row.get(ACTION_KEY)!r} that the worklist does not file as in force. A "
                "claim about Oregon law whose citation does not support it is worse than one "
                "with no citation, because it looks checked. "
                + (f"Read {left_open[number]}, whose lines leave open what is in force. Out of "
                   "force: move the rule from `unread_filings` to a row with its action in "
                   f"{_label(WORKLIST)}. In force: take {', '.join((*MARKED_KEYS, END_KEY))} off its "
                   f"catalog row and run: python3 src/enrich_oar.py oar-{number}"
                   if number in left_open else
                   the_unread_may_hold_it(unread) if unread else f"Run: {REGENERATE}")))
    return failures


def marks_not_filed(before, catalog, worklist, over=None) -> list:
    """The lines `--mark` prints about marks this bulletin files nothing for: the ones it took
    back (`before` is `bulletin_status_by_rule()` from before the write, `over` is
    `suspensions_over()` from then) and the ones it had to leave because the month was not read
    whole. [] where there is neither.

    A CLAIM ABOUT FORCE IS NOT WITHDRAWN SILENTLY, and not left standing silently either."""
    taken_back = sorted(set(before) - set(bulletin_status_by_rule(catalog)))
    left = sorted(f.site for f in check_filings(catalog, worklist)
                  if f.rule == "the-notice-names-the-filing")
    lines, over = [], over or {}
    ended = [number for number in taken_back if number in over]
    not_filed = [number for number in taken_back if number not in over]
    if ended:
        lines += [f"taken back: {len(ended)} rule(s) whose suspension has ended"]
        lines += [f"  OAR {number} (was {before[number]!r}), suspended through {over[number]}" for number in ended]
        unread = dict.fromkeys(filing for number in ended for filing in filings_that_may_file(number, worklist))
        if unread:
            lines += [f"what is on the worklist's unread list may repeal them -- open: {', '.join(unread)}"]
    if not_filed:
        lines += [f"taken back: {len(not_filed)} rule(s) the bulletin does not file a repeal or "
                  "suspension in force of"]
        lines += [f"  OAR {number} (was {before[number]!r})" for number in not_filed]
    if taken_back:
        lines += ["a marked rule is not re-ingested, so their text may be old -- run: python3 "
                  "src/reingest_oar.py --run"]
    if left:
        left_open = rules_left_open(worklist)
        unread = dict.fromkeys(filing for number in left
                               for filing in filings_that_may_file(number, worklist))
        lines += [f"left marked: {len(left)} rule(s) the worklist has no repeal or suspension "
                  f"of. What is on its unread list may be one -- open: {', '.join(unread)}"]
        lines += [f"  OAR {number}" + (f" -- {left_open[number]}" if number in left_open else "")
                  for number in left]
    return lines


# The `status:` line of a rule document, read off the text. The whole frontmatter is not
# parsed here for one field: reading every rule document this way takes
# about two seconds and a YAML parse of the same set costs thirty. Applied to the
# FRONTMATTER BLOCK ONLY -- a rule's verbatim text can print `status:` at the start of a
# line, and a body line read as the document's legal status would report a disagreement
# that is not there.
DOC_STATUS_RE = re.compile(r"^status:\s*(\S+)\s*$", re.M)
FRONTMATTER_BLOCK_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def doc_status_by_rule(catalog, numbers) -> dict:
    """{the number a rule's document is filed under: the document's `status`} for the rules asked
    about, and NOTHING ELSE.

    Scoped to the rules the catalog states a Bulletin-set legal status for, because those
    are the only ones there is a second declaration of the fact to compare against -- and
    because reading every document to check a handful is what turns a per-run gate
    into one somebody moves to the nightly tier and stops watching.

    A rule whose row names no path, or whose file is unreadable or prints no `status:`
    line, is LEFT OUT rather than defaulted, so `check_committed` reports it."""
    want = set(numbers)
    out = {}
    for r in catalog_rules(catalog):
        if held_as(r) not in want or not r.get("path"):
            continue
        p = REPO_ROOT / r["path"]
        try:
            head = p.read_text()[:8000]
        except OSError:
            continue
        block = FRONTMATTER_BLOCK_RE.match(head)
        if not block:
            continue
        m = DOC_STATUS_RE.search(block.group(1))
        if m:
            out[held_as(r)] = m.group(1)
    return out


def rule_number(doc_id: str) -> str:
    """`oar-125-010-0005` -> `125-010-0005`, the key both the OAR catalog and the Bulletin
    worklist use. One place, because two call sites slicing `[4:]` by hand is the same
    second copy this module refuses everywhere else."""
    from oar_ids import split_id  # #439: a versioned id is a record of the same number
    parts = split_id(doc_id)
    if parts:
        return parts[0]
    return doc_id[4:] if doc_id.startswith("oar-") else doc_id


# ------------------------------------------------------- the document-level censuses (#307)
#
# `census()` ABOVE COUNTS SOMETHING ELSE WEARING THE SAME WORD. It walks `src/*.py` and
# counts WRITE SITES -- lines of code that decide a legal status. The two functions below
# walk `rules/` and count STATUS VALUES -- what the committed DOCUMENTS actually say. A
# module writing legal status once and a corpus holding 42,561 claims about it are
# different facts, and #304 found both pinned by hand in CONTEXT.md with nothing behind
# either. Giving the second one `census()`'s name would make the collision this comment is
# about invisible again the next time someone reads the function list and assumes there is
# one census per module; two names for two measurements is the fix, not a docstring apology
# next to an overloaded one.

TEMP_SUSPEND_FULL_RE = re.compile(
    r"temporary suspend filed \d{2}/\d{2}/\d{4}, effective \d{2}/\d{2}/\d{4} "
    r"through \d{2}/\d{2}/\d{4}")
# The shorter phrase alone -- every occurrence of this is a filed temporary suspension,
# whether or not this corpus's own text goes on to record where it ends. Compared against
# `TEMP_SUSPEND_FULL_RE`'s count rather than trusted alone: an OPEN-ENDED suspension (filed,
# in force, with no closing date on record yet) would match this and not that, and the two
# counts are reported side by side so a gap between them is a visible fact rather than a
# silent undercount hiding inside one number.
TEMP_SUSPEND_MENTION_RE = re.compile(r"temporary suspend filed")


def _rule_document_paths() -> list:
    """Every committed rule document's path -- `rules/oar-*.md` rather than `rules/*.md`,
    which also matches `rules/_index.md` and `rules/CHANGELOG.md`: two files that are not
    claims about Oregon law and whose absence of a `status:` line would otherwise be
    reported as a corpus gap rather than left out as never having been one. #229's own
    worklist reader (`check_bulletin.py`) already names this glob `RULES_DIR` for the same
    reason; this module gets its own constant because it is a different corpus of callers
    and `import check_bulletin` for one glob would be the heavier dependency.

    REFUSES rather than returning an empty list if the walk could not run at all --
    `rules/` missing, or present but yielding nothing. Either state is NOT a corpus that
    was measured and found to hold zero documents, and the two document-level censuses
    below printing "0 rule document(s)" on that state would be exactly the substitution
    AGENTS.md's overriding rule forbids: a fetch that failed reported as a measurement of
    zero (#307 code review)."""
    if not RULES_DIR.is_dir():
        raise RuntimeError(
            f"{RULES_DIR} is not a directory -- refusing to report the document-level "
            "legal-status censuses as zero when the corpus could not be walked. Could not "
            "check is never reported as is not there (AGENTS.md).")
    paths = sorted(RULES_DIR.rglob("oar-*.md"))
    if not paths:
        raise RuntimeError(
            f"{RULES_DIR} exists but no oar-*.md documents were found in it -- same "
            "refusal, for the same reason: a walk that found nothing here is not "
            "distinguishable from one that could not run, so it may not be reported as "
            "the corpus's true zero.")
    return paths


def _rule_document_texts() -> list:
    """The full text of every committed rule document, via `_rule_document_paths()`.
    Kept as a convenience for a caller wanting only ONE of the two document-level
    censuses (both accept `texts=` for exactly this); the live-corpus path wanting BOTH
    together is `document_censuses()` below, which reads each document once and does not
    hold every document's text in memory at once the way materializing this list does."""
    return [p.read_text() for p in _rule_document_paths()]


def _status_key(text: str) -> str:
    """The `status:` value off a single document's FRONTMATTER BLOCK ONLY -- shared by
    `document_status_counts()` and `document_censuses()` so the classification rule is
    written once, not once per caller. See `document_status_counts()` for why frontmatter-
    only matters (a rule's own served text can print a body line that starts `status:`)."""
    block = FRONTMATTER_BLOCK_RE.match(text)
    m = DOC_STATUS_RE.search(block.group(1)) if block else None
    return m.group(1) if m else "no_status"


def _temp_suspend_matches(text: str) -> tuple:
    """`(full, mentions, lines)` for a single document's History text -- shared by
    `temporary_suspension_counts()` and `document_censuses()`, same reason as
    `_status_key()`. See `temporary_suspension_counts()` for what each of the three
    counts."""
    full = len(TEMP_SUSPEND_FULL_RE.findall(text))
    mentions = len(TEMP_SUSPEND_MENTION_RE.findall(text))
    lines = sum(1 for line in text.splitlines() if TEMP_SUSPEND_MENTION_RE.search(line))
    return full, mentions, lines


def document_censuses(paths=None) -> tuple:
    """`(document_status_counts(), temporary_suspension_counts())`, computed TOGETHER IN
    ONE PASS over the corpus -- the live-corpus path both `cmd_check()` and
    `stated_census._legal_status_docs_measurement()` call for both censuses at once.

    Reads each committed document's text once and discards it before the next, rather than
    materializing every document's text into a list first and handing it to both counting
    functions in turn (what this replaced at those two call sites): #307 code review
    measured that list-of-texts shape at 2.3x peak RSS -- 268MB->633MB for `legal_status.py
    --check`, 267MB->625MB for `stated_census.py --check` -- against roughly a one-second
    difference in wall time from reading the corpus's 42,561 files twice, which is the
    trade the list shape was defending and the wrong one at this corpus's size.

    NOT A THIRD COPY OF THE COUNTING LOGIC: `_status_key()` and `_temp_suspend_matches()`
    are the SAME per-document classifiers `document_status_counts()` and
    `temporary_suspension_counts()` call, so a rule added to either is a rule this function
    also sees. Kept as a third function rather than folding the two together, because those
    two stay independently provable against synthetic texts with no disk access at all
    (`_proof_document_status_counts`, `_proof_temporary_suspension_counts`); this one is the
    disk-facing composition of both, proved separately (`_proof_document_censuses`).

    `paths=None` walks every committed `rules/oar-*.md` (`_rule_document_paths()`);
    `--selftest` passes a list of objects carrying `.read_text()` instead -- the same
    interface a `pathlib.Path` offers, so a real path and a fixture are interchangeable
    here."""
    if paths is None:
        paths = _rule_document_paths()
    status_counts = {v: 0 for v in LEGAL_STATUS_VALUES}
    status_counts["no_status"] = 0
    total = full = mentions = lines = 0
    for p in paths:
        text = p.read_text()
        total += 1
        key = _status_key(text)
        status_counts[key] = status_counts.get(key, 0) + 1
        f, m, l = _temp_suspend_matches(text)
        full += f
        mentions += m
        lines += l
    status_counts["total"] = total
    return status_counts, {"full": full, "filed_mentions": mentions, "lines": lines}


def document_status_counts(texts=None) -> dict:
    """The `status:` distribution over every committed rule document -- CONTEXT.md's *Legal
    status* entry's "40,442 current / 2,085 repealed / 34 superseded" (#307). A DIFFERENT
    MEASUREMENT FROM `census()` ABOVE, wearing the same word -- see this section's banner
    comment.

    Every value in `LEGAL_STATUS_VALUES` is a named key, THE ZEROES INCLUDED (AGENTS.md): a
    schema word this corpus currently holds none of must still read as a measured zero, not
    as a key absent because nobody asked. `no_status` counts a document whose frontmatter
    block carries no `status:` line at all -- read the same way `doc_status_by_rule` does,
    off the FRONTMATTER BLOCK ONLY, because a rule's own served text can print a line that
    starts `status:` in its body (the exact case `_proof_only_frontmatter_is_read_for_a_
    status` exists to prove `doc_status_by_rule` does not misread), and a bare frontmatter
    value this module has no name for -- a schema drift nothing else here would catch --
    surfaces under its own literal key rather than being folded into `no_status` and hidden.

    `texts=None` reads the committed corpus (`_rule_document_texts()`); `--selftest` passes
    a list of synthetic document strings instead, so this can be proved without touching
    disk."""
    if texts is None:
        texts = _rule_document_texts()
    counts = {v: 0 for v in LEGAL_STATUS_VALUES}
    counts["no_status"] = 0
    total = 0
    for text in texts:
        total += 1
        key = _status_key(text)
        counts[key] = counts.get(key, 0) + 1
    counts["total"] = total
    return counts


def document_status_census(texts=None, counts=None) -> str:
    """`document_status_counts()`, formatted -- printed by `--check` on every run, the same
    reason `catalog_agencies.py`'s `*_census()` functions are (#306's own precedent): a
    figure that can only be watched NOT changing is one nobody can tell from a figure that
    stopped being measured. FORMATS the dict rather than measuring anything itself, so this
    sentence and a `census:legal_status_docs.status_*` tag elsewhere can never disagree
    about what the corpus holds.

    `counts=None` computes it (`document_status_counts(texts)`); a caller that already has
    the dict -- `cmd_check()`, from `document_censuses()` -- passes it directly rather than
    re-deriving it, so formatting a printed line never re-reads the corpus."""
    c = counts if counts is not None else document_status_counts(texts)
    named = ", ".join(f"{c[v]} {v}" for v in LEGAL_STATUS_VALUES)
    return f"{c['total']} rule document(s): {named} ({c['no_status']} carry no status: line)"


def temporary_suspension_counts(texts=None) -> dict:
    """How many times committed rule documents' History text reads `temporary suspend
    filed …, effective … through …` -- CONTEXT.md's *Filed force action* entry's figure for
    why a suspension is stamped `superseded` rather than `repealed` (#307): every suspension
    Oregon files carries an end date, which is the fact this counts.

    `full` AND `filed_mentions` COUNT OCCURRENCES, NOT LINES, and `lines` IS THE SEPARATE
    FIGURE FOR THAT: a rule amended and re-suspended more than once prints every filing on
    the SAME History line, so an occurrence count and a line count can differ (measured on
    the committed corpus: 248 occurrences on 241 distinct lines -- #307 code review found
    the prose calling the occurrence count "History lines", which is wrong for three
    documents that print more than one filing on one line). Naming the occurrence counts a
    line count would be wrong for what they measure, which is why neither this docstring nor
    `temporary_suspension_census()`'s printed sentence calls `full` or `filed_mentions` a
    line.

    `full` is the complete shape (a filed date AND a recorded effective/through pair);
    `filed_mentions` is the bare `temporary suspend filed` phrase alone, which every `full`
    match is also an instance of. THE TWO ARE REPORTED SEPARATELY ON PURPOSE -- see
    `TEMP_SUSPEND_MENTION_RE`'s comment -- so a suspension filed with no closing date on
    record yet would move `filed_mentions` without moving `full`, visibly, rather than being
    silently absorbed into one count that cannot tell the two shapes apart. On the corpus
    committed here today the two agree; a future filing that makes them diverge is exactly
    what keeping both is for. `lines` is keyed to `filed_mentions` (the loosest pattern),
    not `full`, so a filing with no recorded closing date still counts as its own line.

    `texts=None` reads the committed corpus; `--selftest` passes synthetic strings."""
    if texts is None:
        texts = _rule_document_texts()
    full = mentions = lines = 0
    for text in texts:
        f, m, l = _temp_suspend_matches(text)
        full += f
        mentions += m
        lines += l
    return {"full": full, "filed_mentions": mentions, "lines": lines}


def temporary_suspension_census(texts=None, counts=None) -> str:
    """`temporary_suspension_counts()`, formatted -- printed by `--check` on every run,
    same reason `document_status_census()` is, `counts=` included."""
    c = counts if counts is not None else temporary_suspension_counts(texts)
    return (f"{c['full']} temporary-suspend History occurrence(s) read in full "
            f"(effective ... through ...); {c['filed_mentions']} `temporary suspend filed` "
            f"mention(s) in all, across {c['lines']} distinct History line(s)")


# ------------------------------------------------------------------- commands


def report(failures) -> int:
    """Print every failure and return the count. One printer, because both commands print
    the same shape and a second copy is where the two spellings drift apart."""
    for f in failures:
        print(f"  FAIL [{f.rule}] {f.site}: {f.detail}", file=sys.stderr)
    return len(failures)


def load_worklist():
    """The committed Oregon Bulletin worklist, or None where it could not be read.

    Read only: `check_bulletin.py` is its one writer. A file that is absent or unparseable
    comes back as None rather than as a traceback, so `the-notice-is-readable` names the
    rule -- a gate that dies instead of naming its rule is what #226 exists to close."""
    try:
        return yaml.safe_load(WORKLIST.read_text())
    except (OSError, yaml.YAMLError):
        return None


def retrieved_as_of(retrieved):
    """The date a document is judged AS OF: its `retrieved` frontmatter value (a date, a
    datetime or an ISO string), or today when it has none / it does not parse. The one
    reading every gate shares, so a gate and `check_force_fields` cannot disagree."""
    from datetime import date, datetime
    if isinstance(retrieved, datetime):
        return retrieved.date()
    if isinstance(retrieved, date):
        return retrieved
    m = re.match(r'\s*"?(\d{4})-(\d{2})-(\d{2})', str(retrieved or ""))
    try:
        return date(*map(int, m.groups())) if m else date.today()
    except ValueError:
        return date.today()


def _retrieved_date(fm: str):
    """The document's `retrieved` date, or today when it has none / it does not parse."""
    m = re.search(r'^retrieved:\s*(.*)$', fm, re.M)
    return retrieved_as_of(m.group(1) if m else None)


def check_force_fields(texts, bulletin_numbers, today=None) -> list:
    """The History-derived force fields (#441) must agree with the status beside them, and a
    rule whose own History carries an operative passed sunset must be recorded as one.

      force-field-agrees-with-status  `repeal_basis` only on a `repealed` document,
                                      `suspended_by` (and its dates) only on a `current` one,
                                      and neither on a rule the Bulletin has a status for
                                      -- the Bulletin is the one voice there.
      history-force-is-recorded       an operative sunset (`history_force()`) on a rule the
                                      Bulletin is silent about, whose document is not
                                      `repealed` and does not say why.

    Only what cannot go stale with the calendar is enforced here. A sunset is judged as of
    the document's own `retrieved` date (unless `today` is injected), so a rule that prints a
    FUTURE sunset does not turn this PR-tier gate red on the sunset date with no commit
    involved; `enrich_oar.py`, run with every change of the data, writes what holds that day.
    Whether a SUSPENSION still holds depends on the day too, and is left to it: its `--check`
    accepts what held on any day since the text was taken.
    """
    out = []
    for text in texts:
        block = FRONTMATTER_BLOCK_RE.match(text)
        if not block:
            continue
        fm = block.group(1)
        if not (re.search(r"^(?:repeal_basis|suspended_by):", fm, re.M)
                or "Sunset on" in text):
            continue
        id_m = re.search(r"^id:\s*(\S+)", fm, re.M)
        st_m = DOC_STATUS_RE.search(fm)
        number = rule_number(id_m.group(1)) if id_m else "?"
        status = st_m.group(1) if st_m else None
        spoken = number in bulletin_numbers
        has_basis = bool(re.search(r"^repeal_basis:", fm, re.M))
        has_susp = bool(re.search(r"^suspended_(?:by|effective|through):", fm, re.M))
        if (has_basis and status != "repealed") or (has_susp and status != UNKNOWN_BUT_SERVED):
            out.append(Failure("force-field-agrees-with-status", number,
                               f"carries a History-derived force field beside status {status!r}"))
        elif (has_basis or has_susp) and spoken:
            out.append(Failure("force-field-agrees-with-status", number,
                               "carries a History-derived force field though the Bulletin set "
                               "this rule's status; the Bulletin is the one voice"))
        if not spoken and not has_basis:
            hist = history_line(text[block.end():])
            as_of = today or _retrieved_date(fm)
            if history_force(hist, as_of).sunset is not None \
                    and status != "repealed":
                out.append(Failure("history-force-is-recorded", number,
                                   "its own History carries a passed sunset and the document "
                                   f"still says {status!r}: run python3 src/enrich_oar.py"))
    return out


def cmd_check() -> int:
    sites = census()
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = load_worklist()
    bulletin_set = bulletin_status_by_rule(catalog)
    failures = (check_sites(sites)
                + ingest_status.check_vocabulary(ingest_status.ingest_vocabulary())
                + check_committed(catalog, doc_status_by_rule(catalog, bulletin_set))
                + check_filings(catalog, worklist)
                + check_force_fields((p.read_text() for p in _rule_document_paths()),
                                     set(bulletin_set)))
    if report(failures):
        print(f"\n{len(failures)} legal-status violation(s)", file=sys.stderr)
        return 1
    writers = sorted({s.path for s in sites if s.purpose == "WRITER"})
    n_rules = sum(1 for _ in catalog_rules(catalog))
    # THE CENSUS LINE, printed on every clean run, because a rule that can only be watched
    # NOT firing is one nobody can tell from a rule that stopped running. The Bulletin-set
    # count was zero until #229 recorded the August 2026 bulletin; it is on screen so a run
    # that silently went back to zero is visible.
    print(f"{len(sites)} legal-status write(s) across "
          f"{len({s.path for s in sites})} module(s), every one marked: "
          + ", ".join(f"{p.lower()} {sum(1 for s in sites if s.purpose == p)}"
                      for p in PURPOSES))
    print(f"one writer: {writers[0] if writers else 'NONE'}")
    # MEASURED, not asserted. A summary line whose last number is the literal `0` says
    # nothing a clean run does not already imply, and this ticket is about facts stated
    # twice with nothing checking they agree.
    crossed = sum(1 for r in catalog_rules(catalog)
                  if r.get("status") in LEGAL_STATUS_VALUES
                  or r.get(CATALOG_KEY) in INGEST_STATUS_VALUES)
    print(f"{n_rules} catalog rule entr(ies) checked; {len(bulletin_set)} carr(y) a "
          f"Bulletin-set `{CATALOG_KEY}`, every one STILL SERVED by a document that "
          f"could be read and agrees with it; {crossed} hold the other field's vocabulary")
    print(filed_census(catalog, worklist))
    # THE TWO DOCUMENT-LEVEL CENSUSES (#307), printed the same way every other census in
    # this run is: a figure `stated_census.py` resolves a `census:legal_status_docs.*` tag
    # against, so CONTEXT.md's prose and this line can never quietly disagree about what
    # the corpus holds. `census()` above counted WRITE SITES; this counts STATUS VALUES.
    # ONE PASS OVER THE CORPUS, shared by both, AT FLAT MEMORY -- see `document_censuses()`.
    status_counts, temp_counts = document_censuses()
    print(document_status_census(counts=status_counts))
    print(temporary_suspension_census(counts=temp_counts))
    return 0


def cmd_mark() -> int:
    """Derive the catalog's legal statuses from the committed worklist, and SAY SO.

    A REPEAL OR SUSPENSION REACHES A PERSON (ADR 0006). An amendment is a text refresh the
    provenance chain already verifies and #230 re-ingests without asking; a claim about
    FORCE is not applied silently, so every rule this changes is named here, and
    `review_queue.py` puts the standing list in REVIEW.md where the other items needing
    human attention live. corpus-toolkit#67 exists because a notice on stderr is a notice
    nobody read."""
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = load_worklist()
    # THE SAME REFUSAL THE GATE MAKES, on the write side. A worklist this could not read
    # names no filings, and marking nothing would leave the catalog looking derived.
    unreadable = [f for f in check_filings(catalog, worklist)
                  if f.rule == "the-notice-is-readable"]
    if report(unreadable):
        return 1
    before, over = bulletin_status_by_rule(catalog), suspensions_over(catalog, worklist)
    changed, problems = mark(catalog, worklist)
    if report(problems):
        print(f"\n{len(problems)} rule(s) the Bulletin named and the catalog cannot reach",
              file=sys.stderr)
        return 1
    marked = sorted((held_as(r), r.get(ACTION_KEY), r[CATALOG_KEY])
                    for r in catalog_rules(catalog) if r.get(CATALOG_KEY) is not None)
    for action in sorted(FORCE_ACTIONS):
        rules = [m for m in marked if m[1] == action]
        print(f"\n{action}: {len(rules)} rule(s) -> status {force_status(action)!r}")
        for number, _, _ in rules:
            print(f"  OAR {number}")
    ahead = still_ahead(worklist, catalog)
    print(f"\n{len(ahead)} rule(s) with a repeal or suspension not in force on the day the Bulletin was read, "
          "not marked")
    for number, (action, day) in sorted(ahead.items()):
        print(f"  OAR {number} — {action} on {day}")
    not_filed = marks_not_filed(before, catalog, worklist, over)
    if not_filed:
        print("\n" + "\n".join(not_filed))
    print(f"\n{worklist.get('bulletin')}: {worklist.get('bulletin_url')}")
    print(f"{changed} catalog row(s) rewritten, {len(marked)} marked in all. THE CATALOG "
          "WRITES AND THE DOCUMENT READS -- stamp the documents with: "
          "python3 src/enrich_oar.py")
    CATALOG.write_text(yaml.safe_dump(catalog, sort_keys=False, allow_unicode=True,
                                      width=100))
    return 0


def cmd_census() -> int:
    sites = census()
    for path in sorted({s.path for s in sites}):
        print(path)
        for s in sorted((x for x in sites if x.path == path), key=lambda x: x.line):
            print(f"  {s.line:>5}  {str(s.purpose or 'UNMARKED'):<20} {s.text[:60]}")
    print(f"\n{len(sites)} site(s) across {len({s.path for s in sites})} module(s)")
    for p in PURPOSES + (None,):
        print(f"  {str(p or 'UNMARKED').lower():<22} "
              f"{sum(1 for s in sites if s.purpose == p)}")
    return 0


# ------------------------------------------------------------------------------ selftest
#
# THE PROOF THAT EVERYTHING ABOVE CAN FAIL. Two of these are the only way their criteria can
# be shown at all -- introducing a second writer, and a re-ingest overwriting a status the
# Bulletin set are both things you prove by BREAKING the arrangement and watching, never by
# adding code. Every source below is synthetic; every fixture lives in a function this
# module's own scan excludes as proof code (`PROOF_FUNCTIONS`), which is why the
# `status: current` lines inside them are not counted as writes of this module's own.


def _fixture_sources() -> dict:
    """{case name: a synthetic module}, each written to break exactly one rule.

    Kept inside a function so the frontmatter literals in them are proof code rather than
    writes -- and that exclusion is itself proved by `clean-module-with-proof-code` below."""
    marked = "# LEGAL STATUS " + "- WRITER\n"
    reader = "# LEGAL STATUS " + "- READER\n"
    invented = "# LEGAL STATUS " + "- PROBABLY_FINE\n"
    not_a_rule = "# LEGAL STATUS " + "- NOT-A-RULE\n"
    not_a_legal_status = "# LEGAL STATUS " + "- NOT-A-LEGAL-STATUS\n"
    template = '\ndef doc_body(x):\n    return f"""---\nid: {x}\nstatus: current\n---\n"""\n'
    return {
        # A module with no legal-status write at all.
        "clean-module": "\ndef titles(rows):\n    return [r['title'] for r in rows]\n",
        # A READ of the field decides nothing and is not a site.
        "reading-a-status-is-not-writing-one":
            "\ndef live(rows):\n    return [r for r in rows if r['status'] == 'current']\n",
        # The four shapes a write takes, each unmarked.
        "unmarked-frontmatter-literal": template,
        "unmarked-key-assignment":
            "\ndef mark(d, gone):\n    d['status'] = 'repealed' if gone else 'current'\n",
        "unmarked-dict-literal":
            "\ndef row(sec):\n    return {'section': sec, 'status': 'repealed'}\n",
        "unmarked-line-rewrite":
            "\nimport re\n\n\ndef stamp(text, v):\n"
            "    return re.sub(r'^status: .*$', 'status: repealed', text, flags=re.M)\n",
        "unmarked-return":
            "\ndef status_of(gone):\n    return 'repealed' if gone else 'current'\n",
        # Marked, but with a word this repository has no meaning for.
        "invented-purpose": invented + "\ndef status_of(gone):\n    return 'current'\n",
        # Correctly marked: one writer, and a non-rule write beside it.
        "one-writer-only":
            marked + "\ndef status_of(gone):\n    return 'repealed' if gone else 'current'\n",
        "a-non-rule-write-is-marked-as-one": not_a_rule + template,
        # THE MUTATION. A second module claiming to decide -- scanned together with
        # `one-writer-only` below, because one module alone can never break this rule.
        "a-second-writer":
            marked + "\ndef status_of(gone):\n    return 'repealed' if gone else 'current'\n",
        # THE ESCAPE HATCH. A second writer that calls itself a reader keeps its literal, and
        # a gate counting only WRITER markers would report one writer and pass.
        "a-reader-that-decides":
            reader + "\ndef status_of(gone):\n    return 'repealed' if gone else 'current'\n",
        # A reader that genuinely stamps what it was handed.
        "a-reader-that-stamps-what-it-was-given":
            reader + "\nimport re\n\n\ndef stamp(text, v):\n"
            "    return re.sub(r'^status: .*$', f'status: {v}', text, flags=re.M)\n",
        # A module this scan could not read at all, which is not a module with no writes.
        "module-that-does-not-parse": "\ndef status_of(gone)\n    return 'current'\n",
        # Proof code is not a writer: the literal sits in a fixture.
        "clean-module-with-proof-code":
            "\ndef _fixture_document():\n    return 'status: repealed'\n",
        # ...and the exemption is ANCHORED. A production helper whose name merely contains
        # the word is not proof code, and exempting it would be an unmarked escape from a
        # gate whose rule is that an unmarked write fails.
        "a-production-function-named-like-a-fixture":
            "\ndef load_fixture_rows(d):\n    d['status'] = 'repealed'\n",
        # A DECISION TABLE MAPPING SOMETHING ELSE ONTO A LEGAL STATUS. The keys are not
        # `status`, so nothing above this ticket saw it -- and it is the exact shape the
        # next second writer takes: the Bulletin's verb turned into a claim about Oregon
        # law by a module that is not the one writer. A mapping TO a legal status decides
        # one as surely as an assignment OF one.
        "unmarked-action-table":
            "\ndef status_of(action):\n"
            "    return {'repeal': 'repealed', 'suspend': 'superseded'}.get(action)\n",
        # ...and a mapping that merely mentions the words as KEYS is a lookup, not a
        # decision: the narrowing that keeps this from firing on every consumer.
        "a-status-keyed-lookup-is-not-a-decision":
            "\ndef label(status):\n"
            "    return {'repealed': 'no longer in force', 'draft': 'not adopted'}[status]\n",
        # THE FOURTH PURPOSE, exercised. No site in src/ carries it today -- the catalog's
        # own `not_ingested` is not one of the five words, so nothing trips the scan -- and
        # a purpose nobody has watched being accepted is one nobody knows is accepted.
        "a-status-that-is-not-a-legal-status":
            not_a_legal_status + "\ndef mark(d, gone):\n"
            "    d['status'] = 'repealed' if gone else 'current'\n",
    }


# (case name, the rule it must break -- None for a source that must come out clean)
_SOURCE_CASES = [
    ("clean-module", None),
    ("reading-a-status-is-not-writing-one", None),
    ("unmarked-frontmatter-literal", "legal-status-write-classified"),
    ("unmarked-key-assignment", "legal-status-write-classified"),
    ("unmarked-dict-literal", "legal-status-write-classified"),
    ("unmarked-line-rewrite", "legal-status-write-classified"),
    ("unmarked-return", "legal-status-write-classified"),
    ("invented-purpose", "known-purpose"),
    ("one-writer-only", None),
    ("a-non-rule-write-is-marked-as-one", None),
    ("a-reader-that-decides", "a-reader-decides-nothing"),
    ("a-reader-that-stamps-what-it-was-given", None),
    ("module-that-does-not-parse", "readable-module"),
    ("clean-module-with-proof-code", None),
    ("a-production-function-named-like-a-fixture", "legal-status-write-classified"),
    ("a-status-that-is-not-a-legal-status", None),
    ("unmarked-action-table", "legal-status-write-classified"),
    ("a-status-keyed-lookup-is-not-a-decision", None),
]


def _fixture_catalog(number="101-015-0056", **rule) -> dict:
    """A one-rule OAR catalog in the committed file's shape."""
    return {"chapters": [{"chapter": "101", "divisions": [
        {"division": "15", "rules": [dict({"number": number}, **rule)]}]}]}


# The bulletin a fixture cites when the proof is about something other than the citation.
FIXTURE_NOTICE = "August 2026 (bulltnRsn=1761)"


def _marked_fixture(**rule) -> dict:
    """A one-rule catalog whose row is marked WHOLE -- status, action and notice together,
    the three keys `legal-status-cites-its-notice` requires of each other.

    Separate from `_fixture_catalog` on purpose: the rule that a marked row cites its
    notice is proved by STRIPPING keys off a row, so the fixture that builds one must not
    fill them back in."""
    return _fixture_catalog(legal_status_notice=FIXTURE_NOTICE, **rule)


def _proof_resolve(check) -> None:
    from datetime import date
    """The order of authority, asserted rather than described.

    THE SECOND MUTATION PROOF LIVES HERE. `bulletin-survives-a-re-ingest` is the exact shape
    of what #230 will do: a rule the Bulletin marked repealed is fetched again, its OARD
    History line does not print a repeal, and the document on disk still says `current`. Both
    of the other two inputs say `current` and the answer must still be `repealed` -- delete
    the first branch of `resolve()` and this is the case that goes red."""
    check("a fresh ingest asserts current where nothing better is known",
          resolve() == UNKNOWN_BUT_SERVED)
    check("...and only where nothing better is known: a repeal in the rule's own history "
          "wins", resolve(history_repealed=True) == "repealed")
    check("a re-ingest that learned nothing keeps what the document says",
          resolve(existing="repealed") == "repealed")
    check("a bulletin-set status beats the rule's own history line",
          resolve(bulletin="repealed", history_repealed=False) == "repealed")
    check("a bulletin-set status beats what the document already says",
          resolve(bulletin="repealed", existing="current") == "repealed")
    check("bulletin-survives-a-re-ingest: repealed, history silent, document says current",
          resolve(bulletin="repealed", history_repealed=False, existing="current")
          == "repealed")
    check("...and the same holds for every value in the schema enum",
          all(resolve(bulletin=v, history_repealed=True, existing="current") == v
              for v in LEGAL_STATUS_VALUES))
    check("a bulletin-set status beats a History sunset, whatever else is supplied",
          all(resolve(bulletin=v, history_sunset=date(2017, 9, 28), history_repealed=False,
                      existing="current") == v for v in LEGAL_STATUS_VALUES))
    check("a History sunset beats history_repealed=False and the existing status",
          resolve(history_sunset=date(2017, 9, 28), history_repealed=False,
                  existing="current") == "repealed")
    check("a history line read and found not to be a repeal is not silence",
          resolve(history_repealed=False, existing="repealed") == UNKNOWN_BUT_SERVED)
    try:
        resolve(bulletin="ingested")
        check("an ingest status is refused as a legal status", False)
    except ValueError as e:
        check("an ingest status is refused as a legal status", "INGEST" in str(e).upper()
              or "not a legal status" in str(e))


def _proof_history_force(check) -> None:
    """What a rule's OWN History says about force beyond a repeal (#441): a sunset that has
    passed, a suspension nobody has lifted. Each History is labelled verbatim, cut, spliced or
    constructed beside it, so the expected values come from OARD's text and the decision, not
    from re-running the parser. `today` is a parameter: nothing here depends on the
    day the proof runs."""
    from datetime import date
    today = date(2026, 10, 7)
    leading = ("Sunset on 09-28-2017 LCB 1-2000, f. & cert. ef. 2-1-00 LSCB 2-1995, f. 8-8-95, "
               "cert. ef. 8-15-95 LCB 2-1990, f. 7-27-90, cert. ef. 8-1-90 LCB 1-1988, f. 1-26-88, "
               "cert. ef. 2-1-88 ")
    f = history_force(leading, today)                        # oar-808-005-0010, the whole History
    check("a leading Sunset whose date has passed is operative",
          f.sunset == date(2017, 9, 28) and f.suspension is None)
    trailing = ("Reverted to ELECT 34-1990, f. & cert. ef. 9-14-90 ELECT 34-1990, f. & cert. "
                "ef. 9-14-90 ELECT 30-1990(Temp), f. & cert. ef. 7-23-90 Sunset on 09-28-2017 ")
    check("a trailing Sunset after a reversion is operative (oar-165-014-0090)",
          history_force(trailing, today).sunset == date(2017, 9, 28))
    check("a FUTURE sunset is not a loss of force: the rule stays current",
          history_force("Sunset on 05/08/2030 OASC 1-2004, f. 1-15-04 cert. ef. 1-16-04 ",
                        today).sunset is None)
    # #444 (operator directive 2026-10-08): a passed sunset in the rule's OWN record is a loss of
    # force UNLESS the record carries a permanent `adopt filed` action dated after it.
    # #444, narrowed by the owner's decision of 2026-12-11: a sunset counts only when it is in
    # the rule's OWN record. OARD merges the History of every record that ever held a number,
    # so a `Sunset on` can be the predecessor number's; that one does not make the present rule
    # inactive. Provenance of every fixture is stated beside it: VERBATIM (the whole mirrored
    # History), CUT (exact mirrored actions with the named part dropped), SPLICED (exact mirrored
    # pieces joined) or CONSTRUCTED (typed here, not mirrored text). The expected values are the
    # decision's, not what the parser returned.
    #
    # PREDECESSOR'S RECORD, form 1: the sunset opens a bracketed old record. VERBATIM
    # oar-436-060-0018 (amended through 2026-01-01; the bracket ends "Renumbered to 436-060-0018").
    bracketed_renumbered_to = (
        "WCD 5-2025, amend filed 12/23/2025, effective 01/01/2026 WCD 14-2024, amend filed "
        "06/07/2024, effective 07/01/2024 WCD 14-2022, amend filed 12/20/2022, effective "
        "01/01/2024 WCD 6-2022, amend filed 07/05/2022, effective 09/01/2022 WCD 7-2020, amend "
        "filed 03/13/2020, effective 04/01/2020 WCD 6-2016, f. 11-28-16, cert. ef. 1-1-17 "
        "WCD 3-2009, f. 12-1-09, cert. ef. 1-1-10 WCD 5-2008, f. 12-15-08, cert. ef. 1-1-09 "
        "WCD 10-2007, f. 11-1-07, cert. ef. 1-1-08 WCD 9-2004, f. 10-26-04, cert. ef. 1-1-05 "
        "WCD 2-2004, f. 2-19-04, cert. ef. 2-29-04, Renumbered from 436-030-0045 Sunset on "
        "09-28-2017 [WCD 5-1990(Temp), f. 6-18-90, cert. ef. 7-1-90; WCD 31-1990, f. 12-10-90, "
        "cert. ef. 12-26-90; WCD 5-1992, f. 1-17-92, cert. ef. 2-20-92; WCD 12-1994, f. 11-18-94, "
        "cert. ef. 1-1-95; WCD 8-1996, f. 2-14-96, cert. ef. 2-18-96; WCD 17-1997, f. 12-22-97, "
        "cert. ef. 1-15-98; WCD 9-2000, f. 11-13-00, cert. ef. 1-1-01; WCD 10-2001, f. 11-16-01, "
        "cert. ef. 1-1-02; Renumbered to 436-060-0018 by WCD 2-2004, f. 2-19-04 cert. ef. "
        "2-29-04] ")
    check("a sunset inside a bracketed old record ending `Renumbered to` is the predecessor's: "
          "the present rule is not made inactive (oar-436-060-0018)",
          history_force(bracketed_renumbered_to, today).sunset is None)
    # CUT from oar-411-033-0020: its first and its oldest own action and the bracket's first
    # and last entries; the actions between them dropped.
    check("...the same for the `[... Renumbered to 411-033-0020 ...]` record (oar-411-033-0020)",
          history_force("Renumbered from 411-030-0090 by APD 12-2017, f. & cert. ef. 5-30-17 "
                        "SSD 4-1993, f. 4-30-93, cert. ef. 6-1-93 Sunset on 09-28-2017 "
                        "[SSD 4-1993, f. 4-30-93, cert. ef. 6-1-93; Renumbered to 411-033-0020 "
                        "by APD 12-2017, f. & cert. ef. 5-30-17] ", today).sunset is None)
    # CUT from oar-808-002-0320: four own actions verbatim and in order (LCB 8-2017, LCB 9-2015,
    # LCB 3-1999, LC 3); the other actions and the middle of the bracket are dropped. The bracket
    # ends "Renumbered by LCB 3-1999" (the old number renumbered OUT), not "Renumbered to".
    check("...and a bracket that ends `Renumbered by` (808-002-0010 renumbered out), with a "
          "permanent amend filed after the sunset (oar-808-002-0320, LCB 8-2017)",
          history_force("LCB 8-2017, amend filed 11/29/2017, effective 12/01/2017 LCB 9-2015, "
                        "f. 12-22-15, cert. ef. 1-1-16 LCB 3-1999, f. & cert. ef. 11-17-99, "
                        "Renumbered from 808-002-0010 LC 3, f. & ef. 2-7-77 Sunset on 09-28-2017 "
                        "[LC 3, f. & ef. 2-7-77; LCB 1-1999, f. & cert. ef. 2-11-99; Renumbered "
                        "by LCB 3-1999 f. & cert. ef. 11-17-99] ", today).sunset is None)
    # PREDECESSOR'S RECORD, form 2: after the sunset comes the History of a separate predecessor
    # document, printed in full. VERBATIM oar-808-009-0300; the tail is oar-808-005-0010's whole
    # History, which is itself the `leading` record above.
    tail_of_predecessor = (
        "LCB 1-2000, f. & cert. ef. 2-1-00, Renumbered from 808-005-0010 LSCB 2-1995, f. 8-8-95, "
        "cert. ef. 8-15-95 LCB 2-1990, f. 7-27-90, cert. ef. 8-1-90 LCB 1-1988, f. 1-26-88, "
        "cert. ef. 2-1-88 " + leading)
    check("a sunset that opens the History of a separate predecessor document (every action "
          "after it already printed above it) is the predecessor's (oar-808-009-0300)",
          history_force(tail_of_predecessor, today).sunset is None)
    # UNDECIDED: VERBATIM oar-150-309-0260. The sunset sits after a `Renumbered from`, so it is
    # not the leading record's, but nothing after it is a bracket or a repeat of the predecessor
    # (`TC 3-1980(Temp)` is printed nowhere above), so the History does not say whose it is.
    # The supervisor's ruling, reversible by the owner: not counted, status stays as main holds.
    undecided = ("REV 41-2024, minor correction filed 06/25/2024, effective 06/25/2024 Renumbered "
                 "from 150-309.360, REV 26-2016, f. 8-12-16, cert. ef. 9-1-16 RD 9-1997, f. & cert. "
                 "ef. 12-31-97 RD 8-1991, f. 12-30-91, cert. ef. 12-31-91 Sunset on 09-28-2017 "
                 "Reverted to Sunset on 09-28-2017 TC 3-1980(Temp), f. & cert. ef. 5-20-80 "
                 "150-310(Note) ")
    check("a sunset after a renumbering that the History does not place is not counted "
          "(oar-150-309-0260: printed twice, no bracket, no repeat)",
          history_force(undecided, today).sunset is None)
    check("...and it is reported as undecided, so a person is shown it",
          [k for _, k in sunset_records(undecided)] == ["undecided", "undecided"])
    check("sunset_records names each form",
          [k for _, k in sunset_records(bracketed_renumbered_to)] == ["predecessor-bracket"]
          and [k for _, k in sunset_records(tail_of_predecessor)] == ["predecessor-tail"]
          and [k for _, k in sunset_records(leading)] == ["own"])
    # REVIEW OF 2026-12-11 (#439): a bracket is a predecessor's record only when it says the
    # old number was renumbered. VERBATIM oar-165-020-0125 rsn 25321 (Northern Wasco): the
    # bracket after the sunset is the record's OWN 1986 filing and its end date, naming no
    # other number. The sunset is the rule's own, so the rule is repealed.
    own_bracket = "Sunset on 09-28-2017 [SD 1-1986, f. & ef. 1-13-86 thru 6-30-89] "
    check("a sunset followed by a bracket that does not say Renumber is the rule's own "
          "(oar-165-020-0125 rsn 25321)",
          [k for _, k in sunset_records(own_bracket)] == ["own"]
          and history_force(own_bracket, today).sunset == date(2017, 9, 28))
    # REVIEW OF 2026-12-10: the bracket form counts only when the `[` IMMEDIATELY follows the
    # sunset. CONSTRUCTED: an own sunset typed in front of the VERBATIM oar-461-135-1250 History,
    # whose bracket is a suspended temporary record of the SAME number, further down.
    own_before_samenumber_bracket = (
        "Sunset on 05/08/2025 SSP 26-2021, amend filed 03/24/2021, effective 04/01/2021 "
        "SSP 15-2016, f. & cert. ef. 4-1-16 SSP 30-2012, f. 9-28-12, cert. ef. 10-1-12 "
        "SSP 15-2012(Temp), f. & cert. ef. 4-13-12 thru 10-9-12 SSP 14-2012(Temp), f. & cert. "
        "ef. 4-12-12 thru 10-9-12 [SSP 13-2011(Temp), f. & cert. ef. 6-15-11 thru 12-12-11; "
        "Suspended by SSP 14 2011(Temp), f. & cert. ef. 6-29-11 thru 12-12-11] SSP 41-2010, "
        "f. 12-30-10, cert. ef. 1-1-11 ")
    check("an own sunset printed before a later same-number bracket is the rule's own "
          "(constructed over oar-461-135-1250)",
          history_force(own_before_samenumber_bracket, today).sunset == date(2025, 5, 8)
          and [k for _, k in sunset_records(own_before_samenumber_bracket)] == ["own"])
    # CONSTRUCTED: an own sunset typed in front of the VERBATIM oar-436-060-0018 History, whose
    # predecessor's bracket comes further down.
    own_before_predecessor_bracket = "Sunset on 05/08/2025 " + bracketed_renumbered_to
    check("an own sunset printed before a History whose predecessor bracket comes further down "
          "is the rule's own (constructed over oar-436-060-0018)",
          history_force(own_before_predecessor_bracket, today).sunset == date(2025, 5, 8)
          and [k for _, k in sunset_records(own_before_predecessor_bracket)][0] == "own")
    # CONSTRUCTED: one repeated action after an own sunset is not the old document's History
    # again. The tail form needs the ORDERED SUFFIX of the actions above it, at least two ids.
    own_then_one_repeat = ("WRD 5-2025, renumbered from 690-602-0013, filed 04/02/2025, effective "
                           "04/02/2025 SSD 4-1993, f. 4-30-93, cert. ef. 6-1-93 Sunset on "
                           "09-28-2017 Reverted to SSD 4-1993, f. 4-30-93, cert. ef. 6-1-93 ")
    check("one action repeated after a sunset is not a predecessor's tail: the sunset is not "
          "classed predecessor-tail",
          [k for _, k in sunset_records(own_then_one_repeat)] != ["predecessor-tail"])
    # CONSTRUCTED: two ids repeated after the sunset, but out of order against the actions above.
    out_of_order = ("REV 26-2016, f. 8-12-16 RD 9-1997, f. 12-31-97 RD 8-1991, f. 12-30-91 "
                    "Renumbered from 150-309.360 Sunset on 09-28-2017 RD 8-1991, f. 12-30-91 "
                    "RD 9-1997, f. 12-31-97 ")
    check("two actions repeated after a sunset in a different order are not a predecessor's tail",
          [k for _, k in sunset_records(out_of_order)] != ["predecessor-tail"])
    # OWN RECORD: the sunset is the rule's. VERBATIM oar-660-001-0105: the sunset sits in the
    # middle of a one-record History (no renumbering, no bracket) and still counts.
    check("a sunset in the middle of a one-record History is the rule's own (oar-660-001-0105)",
          history_force("LCD 1-1978, f. & ef. 1-19-78 Reverted to LCD 1-1978, f. & ef. 1-19-78 "
                        "Sunset on 09-28-2017 LCD 11(Temp), f. & ef. 9-16-77 thru 1-13-78 ",
                        today).sunset == date(2017, 9, 28))
    # CONSTRUCTED: plain amendments and a minor correction typed in front of oar-808-005-0010's
    # own-record sunset (VERBATIM `leading`). No mirrored rule has an own sunset and a later
    # amendment, so the case is built; the directive says it stays inactive.
    amended = ("REV 41-2024, minor correction filed 06/25/2024, effective 06/25/2024 WCD 7-2020, "
               "amend filed 03/13/2020, effective 04/01/2020 " + leading)
    check("an OWN-record sunset then plain amendments and a minor correction is NOT active",
          history_force(amended, today).sunset == date(2017, 9, 28)
          and history_force(amended, today).restored is None)
    # CONSTRUCTED: a new-style renumbering filed after the sunset (the action is verbatim off
    # oar-690-602-1300) puts the sunset in the predecessor's record: the sunset is not counted.
    check("a new-style `renumbered from` action printed above the sunset makes the sunset the "
          "predecessor's, not an own-record loss of force",
          history_force("WRD 5-2025, renumbered from 690-602-0013, filed 04/02/2025, effective "
                        "04/02/2025 SSD 4-1993, f. 4-30-93, cert. ef. 6-1-93 Sunset on 09-28-2017 ",
                        today).sunset is None)
    # No mirrored rule has a post-sunset adoption (measured 2026-12-09: 0 of 52), so the
    # re-adoption fixtures are SPLICED: `sun` is oar-808-005-0010's whole History, VERBATIM;
    # the `DOA 18-2023, adopt filed ...` action is verbatim off oar-603-076-0018 and is placed
    # in front of it. No mirrored rule reads like this; the combination is CONSTRUCTED.
    sun = ("Sunset on 09-28-2017 LCB 1-2000, f. & cert. ef. 2-1-00 LSCB 2-1995, f. 8-8-95, "
           "cert. ef. 8-15-95 LCB 2-1990, f. 7-27-90, cert. ef. 8-1-90 LCB 1-1988, f. 1-26-88, "
           "cert. ef. 2-1-88 ")
    readopt = "DOA 18-2023, adopt filed 04/28/2023, effective 05/01/2023 " + sun
    f = history_force(readopt, today)
    check("a sunset then a permanent adopt filed after it IS active, and the line is kept",
          f.sunset is None and f.restored == (date(2023, 5, 1),
          "DOA 18-2023, adopt filed 04/28/2023, effective 05/01/2023"))
    # CONSTRUCTED: the 2016 adopt line is typed here (no mirrored adopt predates 2017).
    check("an adopt dated BEFORE the sunset restores nothing",
          history_force("LCB 1-2000, f. & cert. ef. 2-1-00 DOA 3-2016, adopt filed 04/28/2016, "
                        "effective 05/01/2016 " + sun, today).sunset == date(2017, 9, 28))
    # CONSTRUCTED: the `temporary adopt ... through` line is typed here on the real adopt line.
    check("a TEMPORARY adopt after the sunset restores nothing (a temporary rule is not a "
          "permanent filing)",
          history_force("DOA 18-2023, temporary adopt filed 04/28/2023, effective 05/01/2023 "
                        "through 10/27/2023 " + sun, today).sunset == date(2017, 9, 28))
    # CONSTRUCTED: the real adopt line with its `, effective ...` half removed.
    check("an adopt whose effective date cannot be read is ambiguous, so NOT active",
          history_force("DOA 18-2023, adopt filed 04/28/2023 " + sun, today).sunset
          == date(2017, 9, 28))
    # CONSTRUCTED: typed here (a later sunset in front of an earlier adopt and sunset).
    check("an adopt followed by a LATER sunset: the later sunset governs (not active)",
          history_force("Sunset on 05/08/2023 DOA 18-2016, adopt filed 04/28/2016, effective "
                        "05/01/2016 Sunset on 09-28-2012 ", today).sunset == date(2023, 5, 8))
    # CONSTRUCTED: a future sunset and a plain permanent adopt, with no passed sunset at all.
    check("a future sunset alone is not a loss of force, and the adopt beside it records "
          "nothing",
          history_force("Sunset on 05/08/2030 DOA 18-2023, adopt filed 04/28/2023, effective "
                        "05/01/2023 LCB 1-2000, f. & cert. ef. 2-1-00 ", today)
          == HistoryForce(None, None))
    check("no History, no force claim", history_force("", today) == HistoryForce(None, None))
    s = history_force("ELECT 14-2026, temporary suspend filed 07/01/2026, effective "
                      "07/01/2026 through 12/27/2026 ELECT 20-2009, f. & cert. ef. 12-31-09 ",
                      today).suspension                           # oar-165-002-0010
    check("a temporary suspension that is the NEWEST action and has not ended is recorded",
          s == Suspension("ELECT 14-2026", date(2026, 7, 1), date(2026, 12, 27)))
    check("...and one that ended is plain current, nothing recorded (oar-250-030-0160)",
          history_force("OSMB 13-2018, temporary suspends temporary OSMB 12-2018, filed "
                        "08/08/2018, effective 08/08/2018 through 01/25/2019 OSMB 12-2018, "
                        "temporary amend filed 08/03/2018, effective 08/03/2018 through "
                        "01/25/2019 ", today).suspension is None)
    # OAR 411-057-0100 as the state prints it. APD 18-2026 ended the temporary version, the
    # permanent text of 2020 applied again, and the state's page carries no "not currently in
    # effect", as it does for every rule that is itself suspended.
    ended = ("APD 18-2026, temporary suspends temporary APD 13-2026, filed 07/01/2026, "
             "effective 07/01/2026 through 12/27/2026 APD 13-2026, temporary {} filed "
             "06/23/2026, effective 07/01/2026 through 12/27/2026 ")
    check("the suspension of a TEMPORARY VERSION is not a suspension of the rule",
          history_force(ended.format("amend") + "APD 24-2020, amend filed 06/20/2020, "
                        "effective 06/24/2020 ", today).suspension is None)
    check("...unless that version is all there was (oar-411-057-0165, July 2026)",
          history_force(ended.format("adopt"), today).suspension
          == Suspension("APD 18-2026", date(2026, 7, 1), date(2026, 12, 27)))
    check("the through date itself is still inside the suspension (oar-735-063-0265)",
          history_force("DMV 10-2026, temporary suspend filed 03/13/2026, effective "
                        "04/11/2026 through 10/07/2026 ", today).suspension is not None)
    check("an older suspension under a newer permanent action is not recorded "
          "(oar-137-020-0800: DOJ 12-2012 is newest)",
          history_force("DOJ 12-2012, f. 7-23-12, cert. ef. 7-24-12 Suspended by DOJ "
                        "4-2012(Temp), f. & cert. ef. 2-15-12 thru 7-24-12 ", today)
          .suspension is None)
    old = history_force("Suspended by ID 12-2015, f. & cert. ef. 10-16-15 ID 11-2015(Temp) ",
                        today).suspension
    check("an old-style leading 'Suspended by' with no end date is recorded as open-ended",
          old == Suspension("ID 12-2015", date(2015, 10, 16), None))
    check("an old-style (Temp) suspension with no end, past 180 days, is lifted (ORS 183.335(6))",
          history_force("Suspended by ID 12-2015(Temp), f. & cert. ef. 10-16-15 ID 11-2015 ",
                        today).suspension is None)
    check("...but inside its 180 days it is still recorded",
          history_force("Suspended by ID 12-2026(Temp), f. & cert. ef. 9-16-26 ID 11-2015 ",
                        today).suspension == Suspension("ID 12-2026(Temp)", date(2026, 9, 16),
                                                        None))
    check("...and with a 'thru' date already past it is lifted (oar-137-020-0800 shape)",
          history_force("Suspended by DVA 11-2013(Temp), f. & cert. ef. 11-15-13 thru "
                        "1-19-14 DVA 45, f. & ef. 12-1-75 ", today).suspension is None)


def _force_doc(status, extra="", history="History: Sunset on 09-28-2017 LCB 1-2000, f. & cert. ef. 2-1-00"):
    return (f"---\nid: oar-808-005-0010\nstatus: {status}\n{extra}---\n\n## Full text\n\n"
            f"{history}\n")


def _proof_history_force_fields_are_recorded(check) -> None:
    """`check_force_fields()` (#441): the fields and the status must agree, and a rule whose
    own History carries an operative passed sunset must say so. Time-independent by
    construction -- a sunset that has passed stays passed, so this gate cannot go red on a
    day nobody touched the corpus (a sunset still ahead of the document's `retrieved` date is
    left to `enrich_oar.py`, run with every change of the data)."""
    from datetime import date
    today = date(2026, 10, 7)
    basis = 'repeal_basis: "sunset 2017-09-28 (History)"\n'
    good = [_force_doc("repealed", basis)]
    check("a sunset rule that is repealed with its basis passes",
          not check_force_fields(good, set(), today))
    quoting = "History: is what a rule may print at the start of a line of its own.\n\nHistory: "
    check("the History is the last line that begins so: a rule's own text may hold one too",
          [f.rule for f in check_force_fields(
              [_force_doc("current", "", quoting + "Sunset on 09-28-2017 LCB 1-2000, f. & cert. ef. 2-1-00")],
              set(), today)] == ["history-force-is-recorded"])
    future = _force_doc("current", "", "History: Sunset on 12-31-2026 LCB 1-2000, f. & cert. ef. 2-1-00")
    future = future.replace("status: current\n", 'status: current\nretrieved: "2026-10-01"\n')
    check("a sunset dated after the document's `retrieved` date is not a PR-tier failure",
          not check_force_fields([future], set()))
    check("a sunset rule still served `current` is refused [history-force-is-recorded]",
          any(f.rule == "history-force-is-recorded"
              for f in check_force_fields([_force_doc("current")], set(), today)))
    check("...but not where the Bulletin has spoken for that rule",
          not check_force_fields([_force_doc("superseded")],
                                 {"808-005-0010"}, today))
    check("a basis on a document that is not repealed is refused [force-field-agrees-with-status]",
          any(f.rule == "force-field-agrees-with-status" for f in check_force_fields(
              [_force_doc("current", basis, "History: LCB 1-2000, f. 2-1-00")],
              set(), today)))
    check("a suspension on a document that is not current is refused",
          any(f.rule == "force-field-agrees-with-status" for f in check_force_fields(
              [_force_doc("repealed", 'suspended_by: "ELECT 14-2026"\n')],
              set(), today)))
    check("a force field on a Bulletin-marked rule is refused (the Bulletin is the one voice)",
          any(f.rule == "force-field-agrees-with-status" for f in check_force_fields(
              [_force_doc("superseded", 'suspended_by: "ELECT 14-2026"\n')],
              {"808-005-0010"}, today)))


def _proof_the_gate_sees_a_second_writer(check) -> None:
    """ONE MODULE ALONE CAN NEVER BREAK THE ONE-WRITER RULE, so it is fired over a PAIR.

    This is the criterion's mutation: `one-writer-only` on its own is clean, and the same
    source scanned beside a second module carrying the same marker fails."""
    sources = _fixture_sources()
    alone = check_sites(scan_source("<writer>", sources["one-writer-only"]))
    check("one writer alone is clean", not alone)
    both = check_sites(scan_source("<writer>", sources["one-writer-only"])
                       + scan_source("<second-writer>", sources["a-second-writer"]))
    check("a second writer fails the gate",
          any(f.rule == "one-writer" for f in both))
    check("...and names both modules", any("<second-writer>" in f.detail for f in both))


def _proof_the_agreement_rule_reads_real_documents(check) -> None:
    """THE ONE FACT DECLARED TWICE, fired against a COMMITTED document rather than a string.

    `legal-status-agrees` compares the catalog's Bulletin-set status with the document's,
    and NO COMMITTED ROW CARRIES ONE YET -- #229 is what records the first. A rule proved
    only against a fixture catalog and a fixture document would be a rule nobody has watched
    reach a real file, and this repository has shipped a guard that could not fail. So the
    fixture row names a real path, `doc_status_by_rule` opens it, and the document's own
    committed `status: repealed` is what the comparison is made against."""
    real, path = "101-015-0056", "rules/101/015/oar-101-015-0056.md"
    # WHAT THE DOCUMENT SAYS IS READ, NOT ASSERTED. Pinning the expected value here would
    # turn a legitimate future restamp of this one rule into a red gate for an unrelated
    # reason; what this proves is that the function reaches a real file and returns what is
    # in it, so the fixture row is built from the answer rather than the other way round.
    said = doc_status_by_rule(_fixture_catalog(number=real, status="ingested", path=path),
                              [real])
    check("a committed rule document's status is read off disk",
          said.get(real) in LEGAL_STATUS_VALUES)
    # AND THE ROW IS BUILT WHOLE. Since #229 a catalog row stating a legal status also
    # states the action and the notice it came from, and `legal-status-derives-from-the-
    # action` gates the pair -- so the fixture takes the action that PRODUCES what the
    # document says rather than restating the status beside an unrelated verb.
    action = next((a for a, v in FORCE_ACTIONS.items() if v == said.get(real)), None)
    check("...and it is a status some filed action produces", action is not None)
    agreeing = _marked_fixture(number=real, status="ingested", path=path,
                               legal_status=said.get(real), legal_status_action=action)
    check("a document agreeing with the catalog is not a finding",
          not check_committed(agreeing, said))
    # THE OVERWRITE, CAUGHT. This is what a re-ingest stamping a different status over a
    # Bulletin-set one leaves behind on disk, and it is the state `--check` must refuse.
    other = next(v for v in LEGAL_STATUS_VALUES if v != said.get(real))
    overwritten = check_committed(agreeing, {real: other})
    check("a re-ingest that overwrote a bulletin-set status is caught",
          any(f.rule == "legal-status-agrees" for f in overwritten))
    check("...and a row whose document could not be read is not silently passed",
          any(f.rule == "the-document-reads-it"
              for f in check_committed(agreeing, {})))
    # A row naming no path is one no document could be read for, and must not pass either.
    pathless = _marked_fixture(number=real, status="ingested",
                               legal_status="repealed", legal_status_action="repeal")
    check("...nor is a row that names no document at all",
          any(f.rule == "the-document-reads-it"
              for f in check_committed(pathless,
                                       doc_status_by_rule(pathless, [real]))))


def _proof_the_two_fields_named_status(check) -> None:
    """The failure mode CONTEXT.md keeps two glossary entries to prevent."""
    legal_in_the_ingest_field = _fixture_catalog(status="repealed")
    check("a legal status in the catalog's ingest-status field is caught",
          any(f.rule == "two-fields-named-status"
              for f in check_committed(legal_in_the_ingest_field, {})))
    ingest_in_the_legal_field = _fixture_catalog(status="ingested",
                                                 legal_status="not_served")
    check("an ingest status in the catalog's legal-status field is caught",
          any(f.rule == "two-fields-named-status"
              for f in check_committed(ingest_in_the_legal_field, {})))
    check("a value in neither vocabulary is caught",
          any(f.rule == "bulletin-status-is-known"
              for f in check_committed(_fixture_catalog(status="ingested",
                                                        legal_status="retired"), {})))
    # THE MUST-NOT-FIRE GUARD. All but 100 of the 42,615 committed rows are exactly this
    # shape -- an ingest status and no legal status -- so a rule that fired on it would
    # fire 42,515 times, and a "clean catalog produces no finding" proof is what stops a
    # blanket refusal passing for a working gate.
    check("a catalog carrying only ingest statuses produces no finding",
          not check_committed(_fixture_catalog(status="ingested",
                                               path="rules/101/015/oar-101-015-0056.md"),
                              {}))
    check("...for every one of the ingest vocabulary's words",
          not [f for v in INGEST_STATUS_VALUES
               for f in check_committed(_fixture_catalog(status=v), {})])
    # THE IMPORTED INGEST VOCABULARY, STILL GATED HERE. `INGEST_STATUS_VALUES` used to be a
    # second copy of what `ingest_oar.py` writes, restated in this module -- the exact
    # unchecked-second-copy shape this whole module is about -- until #333 moved the
    # declaration to `ingest_status.py` and made this an import of the SAME tuple (proved
    # by identity in `_proof_the_ingest_vocabulary_is_imported_not_restated` below). What
    # this module still checks, on the object it now imports rather than owns: a word this
    # vocabulary has not got is reported rather than passed over as "not a legal status,
    # therefore fine".
    check("an ingest status this module does not know is caught",
          any(f.rule == "ingest-status-is-known"
              for f in check_committed(_fixture_catalog(status="quarantined"), {})))


def _proof_the_ingest_vocabulary_is_imported_not_restated(check) -> None:
    """`INGEST_STATUS_VALUES` and `HELD_INGEST_STATUSES` used to be declared here, a second
    copy of `ingest_status.py`'s own vocabulary -- the exact shape this module exists to
    refuse everywhere else (#333). The AST-scanned writers'-check that used to prove that
    copy agreed with `ingest_oar.py` moved with the vocabulary; what stays provable HERE is
    that this module reads the SAME objects `ingest_status` declares, not two tuples that
    happen to agree today."""
    check("this module's INGEST_STATUS_VALUES IS ingest_status's, not a copy of it",
          INGEST_STATUS_VALUES is ingest_status.INGEST_STATUS_VALUES)
    check("...and the same for the held/not-held partition",
          HELD_INGEST_STATUSES is ingest_status.HELD_INGEST_STATUSES)
    check("cmd_check() reaches ingest_status's own gate: a synthetic writer missing a word "
          "this module declares is still caught through the imported functions",
          any(f.rule == "ingest-vocabulary-declared-once"
              for f in ingest_status.check_vocabulary(
                  set(INGEST_STATUS_VALUES) - {"needs_registry"})))


def _proof_only_frontmatter_is_read_for_a_status(check) -> None:
    """A rule's verbatim text can print `status:` at the start of a line, and this corpus's
    whole content policy is that the full text is reproduced unaltered. Reading such a line
    as the document's legal status would report a disagreement that is not there.

    Fired through `doc_status_by_rule` rather than against the regex, because what is being
    proved is what the function returns to the agreement rule."""
    d = Path(tempfile.mkdtemp())
    (d / "oar-125-010-0005.md").write_text(
        "---\nid: oar-125-010-0005\nstatus: repealed\n---\n\n## Full text\n\n"
        "status: current shall be recorded by the agency.\n")
    cat = _marked_fixture(number="125-010-0005", status="ingested",
                          legal_status="repealed", legal_status_action="repeal",
                          path=str(d / "oar-125-010-0005.md"))
    got = doc_status_by_rule(cat, ["125-010-0005"])
    check("a `status:` line in a rule's own text is not read as its legal status",
          got.get("125-010-0005") == "repealed")
    check("...so the agreement rule reports nothing on it", not check_committed(cat, got))
    # A file with no frontmatter block at all yields no status, and the row stating one is
    # reported rather than passed over.
    (d / "oar-125-010-0006.md").write_text("status: current\n")
    bare = _marked_fixture(number="125-010-0006", status="ingested",
                           legal_status="repealed", legal_status_action="repeal",
                           path=str(d / "oar-125-010-0006.md"))
    check("a file with no frontmatter block is a document that could not be read",
          any(f.rule == "the-document-reads-it"
              for f in check_committed(bare, doc_status_by_rule(bare, ["125-010-0006"]))))


def _proof_force_status(check) -> None:
    """WHAT A FILED ACTION DOES TO A RULE'S FORCE, asserted rather than described."""
    check("a filed repeal is a repeal", force_status("repeal") == "repealed")
    check("a filed suspension is not a repeal", force_status("suspend") != "repealed")
    check("a suspension takes the rule out of force",
          force_status("suspend") != UNKNOWN_BUT_SERVED)
    check("every force action maps into the schema enum",
          all(v in LEGAL_STATUS_VALUES for v in FORCE_ACTIONS.values()))
    check("an amendment is not a force action", force_status("amend") is None)


def _fixture_worklist(*actions, bulletin=FIXTURE_NOTICE) -> dict:
    """A bulletin worklist in the committed file's shape. `actions` are (number, action,
    corpus_state) triples."""
    return {"bulletin": bulletin, "unread_filings": [], "rules": [
        {"number": n, "action": a, "corpus_state": st} for n, a, st in actions]}


def _proof_marking(check) -> None:
    """THE WRITE ITSELF: a filed action becomes a catalog row, and a suspension does not
    become a repeal."""
    cat = _fixture_catalog(number="101-015-0056", status="ingested",
                           path="rules/101/015/oar-101-015-0056.md")
    cat["chapters"][0]["divisions"][0]["rules"].append(
        {"number": "165-002-0010", "status": "ingested",
         "path": "rules/165/002/oar-165-002-0010.md"})
    work = _fixture_worklist(("101-015-0056", "repeal", "held"),
                             ("165-002-0010", "suspend", "held"))
    written, problems = mark(cat, work)
    rows = {r["number"]: r for r in catalog_rules(cat)}
    check("a filed repeal is written onto the catalog row",
          rows["101-015-0056"][CATALOG_KEY] == "repealed")
    check("...and cites the notice it came from",
          rows["101-015-0056"][NOTICE_KEY] == FIXTURE_NOTICE)
    # THE CRITERION. Both rows lose force and the two are told apart in BOTH fields --
    # flip FORCE_ACTIONS["suspend"] to "repealed" and this is what goes red.
    check("a suspension is not written as a repeal",
          rows["165-002-0010"][CATALOG_KEY] != "repealed")
    check("...and the action that produced it is on the row",
          (rows["165-002-0010"][ACTION_KEY], rows["101-015-0056"][ACTION_KEY])
          == ("suspend", "repeal"))
    check("both rules are marked", written == 2 and not problems)
    # MARKED, NEVER DELETED: the row keeps its ingest status and its path.
    check("a marked rule is still held and still has a document",
          (rows["101-015-0056"]["status"], bool(rows["101-015-0056"]["path"]))
          == ("ingested", True))
    check("re-marking the same worklist writes nothing new", mark(cat, work)[0] == 0)
    # AN AMENDMENT CHANGES TEXT, NOT FORCE -- #230's, and this writer must not touch it.
    amended = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
    check("an amendment is not a legal-status write",
          mark(amended, _fixture_worklist(("101-015-0056", "amend", "held")))[0] == 0
          and CATALOG_KEY not in list(catalog_rules(amended))[0])
    # A RULE THIS CORPUS DOES NOT HOLD gets no claim written about it: there is no
    # document to carry it, and a catalog row asserting a status nothing serves is what
    # `the-document-reads-it` exists to refuse.
    absent = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
    check("a rule the corpus does not hold is not marked",
          mark(absent, _fixture_worklist(
              ("101-015-0056", "repeal", "chapter_not_mirrored")))[0] == 0)
    # A NUMBER THE CATALOG DOES NOT NAME IS REPORTED, not skipped: the catalog writes and
    # the document reads, so a filing against a rule the catalog cannot reach is drift.
    stranger = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
    check("a filing against a rule the catalog does not name is reported",
          any(f.rule == "catalog-reaches-the-rule" for f in mark(
              stranger, _fixture_worklist(("999-999-9999", "repeal", "held")))[1]))
    # TWO FILINGS IN ONE MONTH. A repeal and a suspension against the same rule is a
    # permanent loss of force and a temporary one filed together; the permanent one is
    # what the rule ends in, whichever order the rows arrive.
    both = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
    mark(both, _fixture_worklist(("101-015-0056", "suspend", "held"),
                                 ("101-015-0056", "repeal", "held")))
    check("a repeal filed alongside a suspension wins",
          list(catalog_rules(both))[0][CATALOG_KEY] == "repealed")
    reversed_ = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
    mark(reversed_, _fixture_worklist(("101-015-0056", "repeal", "held"),
                                      ("101-015-0056", "suspend", "held")))
    check("...whichever order the rows arrive in",
          list(catalog_rules(reversed_))[0][CATALOG_KEY] == "repealed")


def _mark_over(catalog, worklist) -> tuple:
    """`--mark` over a catalog and a worklist in a scratch folder: (exit code, the catalog it
    wrote, what it printed). Nothing committed is in reach."""
    global CATALOG, load_worklist
    real, told = (CATALOG, load_worklist), io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        CATALOG, load_worklist = Path(d) / "oar.yml", lambda: worklist
        try:
            CATALOG.write_text(yaml.safe_dump(catalog))
            with contextlib.redirect_stdout(told):
                code = cmd_mark()
            return code, yaml.safe_load(CATALOG.read_text()), told.getvalue()
        finally:
            CATALOG, load_worklist = real


def _proof_a_mark_its_own_notice_does_not_file_is_taken_back(check) -> None:
    """THE OTHER HALF OF RE-READING A MONTH. `the-notice-names-the-filing` refuses a row that
    cites this bulletin for a filing the bulletin does not contain, and tells its reader to run
    `--mark`; that only ever added marks, so the finding could not be cleared by the command it
    named. Twenty-one rules of August 2026 stood repealed or suspended on a misread line."""
    def row(cat):
        return list(catalog_rules(cat))[0]
    held = dict(number="101-015-0056", status="ingested", path="x.md")
    cat = _fixture_catalog(**held)
    mark(cat, _fixture_worklist(("101-015-0056", "amend", "held"),
                                ("101-015-0056", "repeal", "held")))
    reread = _fixture_worklist(("101-015-0056", "amend", "held"))
    before = bulletin_status_by_rule(cat)
    check("the finding for such a row names the command that clears it",
          [REGENERATE in str(f) for f in check_filings(cat, reread)
           if f.rule == "the-notice-names-the-filing"] == [True])
    # COULD NOT CHECK IS NOT IS NOT THERE: a repeal missing from a month that was not read whole
    # may stand in the part nobody read.
    for name, partly in (("a filing nobody could read", dict(reread, unread_filings=[
                              {"filing": "AON 9-2026", "reason": "filing-unreadable"}])),
                         ("no word on unread filings", {k: v for k, v in reread.items()
                                                        if k != "unread_filings"}),
                         ("no actions at all", dict(reread, rules=[]))):
        check(f"a month read with {name} takes no mark back",
              mark(cat, partly)[0] == 0 and row(cat).get(CATALOG_KEY) == "repealed")
    said = "\n".join(marks_not_filed(before, cat, dict(reread, unread_filings=[
        {"filing": "AON 9-2026", "reason": "filing-unreadable"}])))
    check("...and `--mark` says which marks it left, and which filings to open",
          "101-015-0056" in said and "AON 9-2026" in said)
    check("...and the finding names that filing, not a command that leaves the mark",
          ["AON 9-2026" in str(f) and REGENERATE not in str(f)
           for f in check_filings(cat, dict(reread, unread_filings=[
               {"filing": "AON 9-2026", "reason": "filing-unreadable"}]))
           if f.rule == "the-notice-names-the-filing"] == [True])
    # A FILING THAT NAMES THE RULES IT LEAVES OPEN SAYS NOTHING ABOUT ANY OTHER RULE.
    def left_open(*numbers):
        return dict(reread, unread_filings=[
            {"filing": f"AON {i}-2026", "reason": "effect-unclear", "rules": [number]}
            for i, number in enumerate(numbers, 7)])
    ours, other = "101-015-0056", "101-015-0099"
    check("a filing that leaves this very rule open takes no mark back",
          mark(cat, left_open(other, ours))[0] == 0 and row(cat).get(CATALOG_KEY) == "repealed")
    said = "\n".join(marks_not_filed(before, cat, left_open(other, ours)))
    check("...and `--mark` names the filing about it, and no other",
          "AON 8-2026" in said and "AON 7-2026" not in said)
    found = [str(f) for f in check_filings(cat, left_open(other, ours))
             if f.rule == "the-notice-names-the-filing"]
    check("...and the finding sends its reader to that filing, not to a command that leaves it",
          ["AON 8-2026" in f and REGENERATE not in f for f in found] == [True])
    check("...and names what stamps the document once the mark is off the row",
          "python3 src/enrich_oar.py oar-101-015-0056" in found[0])
    elsewhere = _fixture_catalog(**row(cat))
    check("a filing that leaves only another rule open does not keep a mark",
          mark(elsewhere, left_open(other))[0] == 1 and row(elsewhere) == held)
    changed, problems = mark(cat, reread)
    check("a mark its own notice does not file is taken back",
          changed == 1 and not problems and not check_filings(cat, reread))
    # THE COMMAND ITSELF: what it writes, and what it tells the person who ran it.
    code, written, told = _mark_over(_fixture_catalog(**dict(held, **dict(zip(
        MARKED_KEYS, ("repealed", "repeal", FIXTURE_NOTICE))))), reread)
    check("...by `--mark`, which says so", code == 0 and row(written) == held
          and "taken back: 1 rule(s)" in told and "OAR 101-015-0056 (was 'repealed')" in told)
    check("...all three keys of it, and nothing else on the row", row(cat) == held)
    check("...once", mark(cat, reread)[0] == 0)
    said = "\n".join(marks_not_filed(before, cat, reread))
    check("...and `--mark` names it, with the status it had",
          "101-015-0056" in said and "'repealed'" in said)
    check("a month that files everything it is cited for prints nothing here",
          marks_not_filed({}, cat, reread) == [])
    # ANOTHER MONTH'S MARK IS NOT THIS NOTICE'S TO TAKE BACK: this corpus holds one worklist
    # at a time, so a row citing an earlier bulletin has nothing here to be read against.
    earlier = _fixture_catalog(**held)
    mark(earlier, _fixture_worklist(("101-015-0056", "repeal", "held")))
    mark(earlier, _fixture_worklist(("101-015-0056", "amend", "held"),
                                    bulletin="September 2026 (bulltnRsn=1781)"))
    check("a mark from an earlier bulletin stays",
          (row(earlier)[CATALOG_KEY], row(earlier)[NOTICE_KEY]) == ("repealed", FIXTURE_NOTICE))
    # A WORKLIST THAT DOES NOT SAY WHICH BULLETIN IT IS cites nothing, and an unmarked row
    # cites nothing either: that is not agreement.
    unnamed = _fixture_catalog(**held)
    check("a worklist with no bulletin line takes nothing back",
          mark(unnamed, _fixture_worklist(("101-015-0056", "amend", "held"),
                                          bulletin=None))[0] == 0)


def _proof_a_marked_row_says_where_it_came_from(check) -> None:
    """A CLAIM ABOUT OREGON LAW CARRIES ITS CITATION, or it is unattributable.

    `legal_status` is the Bulletin's word for whether a rule is in force. A row holding one
    with no action and no notice states that word on nobody's authority -- and the action
    is not decoration: it is the half of the fact corpus-toolkit's five-word enum cannot
    hold, so a row that loses it can no longer tell a suspension from a repeal."""
    marked = dict(number="101-015-0056", status="ingested",
                  path="rules/101/015/oar-101-015-0056.md", legal_status="repealed",
                  legal_status_action="repeal",
                  legal_status_notice=FIXTURE_NOTICE)
    whole = _fixture_catalog(**marked)
    said = doc_status_by_rule(whole, ["101-015-0056"])
    check("a fully attributed row is not a finding",
          not [f for f in check_committed(whole, dict(said, **{"101-015-0056": "repealed"}))])
    # EACH OF THE THREE, ALONE AND MISSING. Both directions matter and the second is the
    # one that got through: written as a pair of booleans this rule PASSED a row holding
    # `legal_status_action: repeal` and nothing else -- a filing recorded as having changed
    # no rule's force, which is the fact the ticket exists to record, lost.
    for key in MARKED_KEYS:
        stripped = {k: v for k, v in marked.items() if k != key}
        check(f"a marked row with no {key} is caught",
              any(f.rule == "legal-status-cites-its-notice"
                  for f in check_committed(_fixture_catalog(**stripped),
                                           {"101-015-0056": "repealed"})))
        alone = {k: v for k, v in marked.items() if k not in MARKED_KEYS or k == key}
        check(f"a row holding {key} and neither of the others is caught",
              any(f.rule == "legal-status-cites-its-notice"
                  for f in check_committed(_fixture_catalog(**alone),
                                           {"101-015-0056": "repealed"})))
    # Only a suspension ends by itself: an end on any other row would give the rule its force back.
    for name, row in (("an unmarked row", _HELD_ROW), ("a repealed row", marked)):
        check(f"{name} that states an end is caught",
              [f.rule for f in check_committed(_fixture_catalog(**row, legal_status_through="2027-03-19"),
                                               {"101-015-0056": "repealed"})] == ["legal-status-cites-its-notice"])
    # THE MUST-NOT-FIRE SIDE: an unmarked row is every one of the 36,907 rows that carry
    # no Bulletin claim at all, and a rule that fired on those would fire 36,907 times.
    check("a row carrying none of the three is not a finding",
          not [f for f in check_committed(
              _fixture_catalog(number="101-015-0056", status="ingested",
                               path="rules/101/015/oar-101-015-0056.md"), {})
              if f.rule == "legal-status-cites-its-notice"])
    # THE ACTION AND THE STATUS ARE ONE FACT WRITTEN TWICE, so their agreement is gated.
    # Without this a row could say `legal_status_action: suspend` beside `legal_status:
    # repealed` and every other rule here would pass it -- a temporary loss of force
    # published as a permanent one, which is the thing #229 exists to prevent.
    check("a status that does not follow from its action is caught",
          any(f.rule == "legal-status-derives-from-the-action"
              for f in check_committed(
                  _fixture_catalog(**dict(marked, legal_status_action="suspend")),
                  {"101-015-0056": "repealed"})))
    check("an action that changes no force is caught",
          any(f.rule == "legal-status-action-is-known"
              for f in check_committed(
                  _fixture_catalog(**dict(marked, legal_status_action="amend")),
                  {"101-015-0056": "repealed"})))
    # MARKED, NEVER DELETED. The row that carries the repeal is the row a citation
    # resolves through; an ingest status saying this mirror no longer holds the rule is
    # what deleting the document leaves behind, and it must not pass as a clean repeal.
    check("a marked rule the catalog no longer holds is caught",
          any(f.rule == "a-marked-rule-is-still-served"
              for f in check_committed(
                  _fixture_catalog(**dict(marked, status="not_served")),
                  {"101-015-0056": "repealed"})))


def _proof_every_filed_force_action_is_recorded(check) -> None:
    """THE RULE THAT MAKES THE OTHERS UNSATISFIABLE BY DOING NOTHING.

    Every rule above checks a row that EXISTS. Delete the three keys from every one of them
    and every one of those rules passes on a corpus that publishes repealed rules as
    current -- a criterion a blank file satisfies. This is the rule that reads the notice
    and asks what is missing, and it is the one that had to be written last because it is
    the only one that cannot be satisfied by deleting information."""
    cat = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
    work = _fixture_worklist(("101-015-0056", "repeal", "held"))
    check("a filed repeal nothing recorded is caught",
          any(f.rule == "a-filed-force-action-is-recorded"
              for f in check_filings(cat, work)))
    mark(cat, work)
    check("...and is not a finding once it is recorded", not check_filings(cat, work))
    # THE MUST-NOT-FIRE GUARD, on the other side: an amendment is #230's and a rule this
    # corpus does not hold has no document to carry a claim, so neither may be demanded.
    for action, state in (("amend", "held"), ("repeal", "chapter_not_mirrored"),
                          ("repeal", "missing_from_mirrored_chapter")):
        bare = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
        check(f"a {action} recorded {state} is not demanded",
              not check_filings(bare, _fixture_worklist(
                  ("101-015-0056", action, state))))
    # A NOTICE THIS COULD NOT READ IS NOT A MONTH WITH NOTHING IN IT. Without this the
    # whole rule above passes on an unreadable worklist, which is the same "could not
    # check reported as is not there" substitution one level up.
    for unreadable in (None, {}, {"rules": []}, {"rules": None}, "not a mapping"):
        check(f"an unreadable notice is refused, not read as a quiet month ({unreadable!r})",
              any(f.rule == "the-notice-is-readable"
                  for f in check_filings(cat, unreadable)))
    # AND THE CONVERSE. A row citing this month's bulletin for a filing the bulletin does
    # not contain is a claim about Oregon law with a citation that does not support it,
    # which is worse than an uncited one -- it looks checked.
    invented = _fixture_catalog(number="101-015-0056", status="ingested", path="x.md")
    mark(invented, _fixture_worklist(("101-015-0056", "repeal", "held")))
    check("a marked row this month's bulletin does not support is caught",
          any(f.rule == "the-notice-names-the-filing"
              for f in check_filings(invented, _fixture_worklist(
                  ("101-015-0056", "amend", "held")))))
    # ...and a row citing a DIFFERENT bulletin is left alone: this corpus holds one
    # month's worklist at a time, so an older notice is one this run cannot read, and
    # "could not check" is never reported as "is not there".
    check("a row citing an earlier bulletin is not contradicted by this one",
          not check_filings(invented, _fixture_worklist(
              ("101-015-0056", "amend", "held"),
              bulletin="September 2026 (bulltnRsn=1762)")))


def _proof_a_repeal_that_takes_effect_later_marks_nothing_yet(check) -> None:
    """Such a rule is in force until its day. What decides is the day the Bulletin was read, not today's,
    so that no gate turns red on the day a repeal takes effect."""
    def work(*actions):
        rows = [dict({"number": "101-015-0056", "action": a, "corpus_state": "held"},
                     **({"effective": day} if day else {})) for a, day in actions]
        return {"bulletin": FIXTURE_NOTICE, "retrieved": "2026-12-07", "unread_filings": [], "rules": rows}
    held = dict(number="101-015-0056", status="ingested", path="x.md")
    for day, filed in (("2027-01-01", False), ("2026-12-08", False), ("2026-12-07", True),
                       ("2026-12-01", True), (None, True)):
        check(f"a repeal effective {day} read on 2026-12-07 is {'' if filed else 'not '}filed as in force",
              bool(filed_force_actions(work(("repeal", day)), _fixture_catalog(**held))) == filed)
    repealed = {"101-015-0056": (FORCE_ACTIONS["repeal"], "repeal", None)}
    check("a repeal still ahead of a rule that is suspended in the same worklist is filed at once",
          filed_force_actions(work(("repeal", "2027-01-01"), ("suspend", "2026-12-01")),
                              _fixture_catalog(**held)) == repealed)
    check("...but not where the suspension is still ahead too",
          filed_force_actions(work(("repeal", "2027-01-01"), ("suspend", "2026-12-08")),
                              _fixture_catalog(**held)) == {})
    # A marked rule's text is never read again, so nothing else would ever record its repeal.
    suspended = _fixture_catalog(**held, legal_status=FORCE_ACTIONS["suspend"], legal_status_action="suspend",
                                 legal_status_notice="July 2026 (bulltnRsn=1741)")
    ahead = work(("repeal", "2027-01-01"))
    check("a repeal still ahead of a rule that an earlier bulletin took out of force is marked at once",
          mark(suspended, ahead)[0] == 1 and bulletin_status_by_rule(suspended)
          == {"101-015-0056": FORCE_ACTIONS["repeal"]})
    check("...and marking again keeps it", mark(suspended, ahead) == (0, []) and not check_filings(suspended, ahead))
    cat = _fixture_catalog(**held)
    check("a repeal still ahead is not marked, and the gate does not ask for a mark",
          mark(cat, ahead) == (0, []) and not check_filings(cat, ahead))
    check("...it is named with its day", still_ahead(ahead, cat) == {"101-015-0056": ("repeal", "2027-01-01")})
    both = (("repeal", "2027-01-01"), ("suspend", "2026-12-20"))
    check("...a repeal before a suspension, in either order",
          all(still_ahead(work(*rows), cat) == still_ahead(ahead, cat) for rows in (both, both[::-1])))
    check("...and counted by the census line, the zero included",
          "; 1 more not in force on the day" in filed_census(cat, ahead)
          and "; 0 more not in force on the day" in filed_census(cat, work(("repeal", "2026-12-07"))))
    said = [_mark_over(cat, dict(month, bulletin_url="u"))[2] for month in (ahead, work(("amend", None)))]
    check("`--mark` names every rule with a repeal still ahead and its day",
          "1 rule(s) with a repeal or suspension not in force on the day the Bulletin was read, not marked" in said[0]
          and "  OAR 101-015-0056 — repeal on 2027-01-01" in said[0])
    check("...and says when there is none", "0 rule(s) with a repeal or suspension not in force" in said[1])


def _suspension_work(read, action="suspend", notice=FIXTURE_NOTICE, **row) -> dict:
    """A month read on `read` that files one action against one held rule."""
    return {"bulletin": notice, "bulletin_url": "u", "retrieved": read, "unread_filings": [],
            "rules": [dict(row, number="101-015-0056", action=action, corpus_state="held")]}


_HELD_ROW = dict(number="101-015-0056", status="ingested", path="x.md")
_SUSPENSION = dict(effective="2026-09-21", through="2027-03-19")


def _proof_a_marked_suspension_says_until_when(check) -> None:
    """A filing suspends a rule until a day: the row keeps the day, for the next worklist no longer names it."""
    month = _suspension_work("2026-12-07", **_SUSPENSION)
    cat = _fixture_catalog(**_HELD_ROW)
    mark(cat, month)
    row = next(iter(catalog_rules(cat)))
    check("a suspension with an end is marked, and the row says until when, after the three keys",
          list(row)[-4:] == [*MARKED_KEYS, "legal_status_through"]
          and row["legal_status_through"] == "2027-03-19" and not check_filings(cat, month))
    check("...and marking again changes nothing", mark(cat, month) == (0, []))
    del row["legal_status_through"]
    said = [(f.rule, f.detail) for f in check_filings(cat, month)]
    check("a row that lacks only the end is a finding that says so",
          [rule for rule, _ in said] == ["a-filed-force-action-is-recorded"] and "lasts through" in said[0][1])
    check("...which `--mark` puts back", mark(cat, month)[0] == 1 and not check_filings(cat, month))
    typed = _fixture_catalog(**dict(row, legal_status_through="03/19/2027"))
    said = check_committed(typed, {row["number"]: "superseded"})  # LEGAL STATUS - NOT-A-RULE: made-up row
    check("an end in another form of date is refused, which would count as passed at once",
          [f.rule for f in said] == ["legal-status-cites-its-notice"] and "take it off the row" in said[0].detail)
    check("...and so is an end beside a repeal, with the same way out",
          "take it off the row" in check_committed(
              _fixture_catalog(**dict(row, legal_status="repealed", legal_status_action="repeal",
                                      legal_status_through="2027-03-19")),
              {row["number"]: "repealed"})[0].detail)  # LEGAL STATUS - NOT-A-RULE: made-up rows
    left_open = dict(_suspension_work("2026-12-07", "amend"),
                     unread_filings=[{"filing": "TST 9-2027", "reason": "r", "rules": [row["number"]]}])
    check("a mark to be taken off by hand is named with its end, which would stay behind otherwise",
          "legal_status_through off its catalog row" in check_filings(cat, left_open)[0].detail)
    open_ended = _suspension_work("2026-12-07", effective="2026-09-21")
    mark(cat, month)
    mark(cat, open_ended)
    check("a suspension filed again without an end loses the end", "legal_status_through" not in row)
    mark(cat, month)
    mark(cat, _suspension_work("2026-12-07", "repeal"))
    check("...and so does a rule that is repealed", "legal_status_through" not in row)
    both = _suspension_work("2026-12-07", **_SUSPENSION)
    both["rules"] += _suspension_work("2026-12-07", "repeal")["rules"]
    cat = _fixture_catalog(**_HELD_ROW)
    mark(cat, both)
    check("a rule suspended and repealed in one month gets no end beside the repeal",
          "legal_status_through" not in next(iter(catalog_rules(cat))) and not check_filings(cat, both))


def _suspended_fixture(month=None) -> dict:
    """A catalog whose one rule was marked by `month`, a suspension with an end unless another is given."""
    cat = _fixture_catalog(**_HELD_ROW)
    mark(cat, month or _suspension_work("2026-12-07", **_SUSPENSION))
    return cat


def _proof_a_suspension_that_has_ended_is_taken_back(check) -> None:
    """From a Bulletin read after its last day, whatever that Bulletin filed, the rule is in force again."""
    number = "101-015-0056"
    april = "April 2027 (bulltnRsn=9999)"
    cat = _suspended_fixture()
    row = next(iter(catalog_rules(cat)))
    last_day = _suspension_work("2027-03-19", "amend", april)
    check("a suspension stays on its last day", mark(cat, last_day) == (0, []) and CATALOG_KEY in row)
    later = _suspension_work("2027-03-20", "amend", april)
    check("...the gate asks for `--mark` once a Bulletin is read after it",
          [(f.rule, f.site) for f in check_filings(cat, later)] == [("a-filed-force-action-is-recorded", number)]
          and "lasted through 2027-03-19" in check_filings(cat, later)[0].detail)
    check("...which takes the mark back, whatever Bulletin filed it",
          mark(cat, later)[0] == 1 and not set(row) & {*MARKED_KEYS, END_KEY} and not check_filings(cat, later))
    # filed while the first one runs, to begin when it ends: the text of a marked rule is not read again
    for end in ("2027-09-15", None):
        cat = _suspended_fixture()
        again = _suspension_work("2027-03-05", notice="March 2027 (bulltnRsn=9998)", effective="2027-03-20",
                                 **({"through": end} if end else {}))
        check(f"suspended again (through {end}) before the first suspension ends: stays marked through the second",
              mark(cat, again)[0] == 1 and mark(cat, again) == (0, []) and mark(cat, later) == (0, [])
              and len(bulletin_status_by_rule(cat)) == 1)
    ended = _suspension_work("2027-03-20", **_SUSPENSION)
    cat = _fixture_catalog(**_HELD_ROW)
    check("a suspension that had ended when its Bulletin was read is not marked, nor named as ahead",
          mark(cat, ended) == (0, []) and still_ahead(ended, cat) == {} and not check_filings(cat, ended))
    ended["rules"].append({"number": number, "action": "repeal", "corpus_state": "held", "effective": "2027-05-01"})
    cat = _suspended_fixture()
    check("a repeal of a rule whose suspension has ended waits for its own day",
          filed_force_actions(ended, cat) == {} and mark(cat, ended)[0] == 1
          and not bulletin_status_by_rule(cat) and still_ahead(ended, cat) == {number: ("repeal", "2027-05-01")})


def _proof_a_person_is_told_that_a_suspension_ended(check) -> None:
    line = "  OAR 101-015-0056 (was 'superseded'), suspended through 2027-03-19"
    april = _suspension_work("2027-03-20", "amend", "April 2027 (bulltnRsn=9999)")
    said = _mark_over(_suspended_fixture(), april)[2]
    check("`--mark` names a mark it takes back for an ended suspension with the day it ended",
          "taken back: 1 rule(s) whose suspension has ended" in said and line in said
          and "does not file a repeal or suspension" not in said and "src/reingest_oar.py --run" in said)
    check("...and says nothing of unread filings where there are none", "may repeal them" not in said)
    said = _mark_over(_suspended_fixture(), dict(april, unread_filings=[{"filing": "TST 9-2027", "reason": "r"}]))[2]
    check("...and names a filing nobody could read, which may repeal the rule",
          "may repeal them -- open: TST 9-2027" in said)


def _proof_a_mark_taken_off_in_part_does_not_stop_the_command(check) -> None:
    """`--check` sends a person to `--mark` for such a row, so `--mark` has to get through it."""
    cat = _suspended_fixture()
    del next(iter(catalog_rules(cat)))[ACTION_KEY]
    try:
        code = _mark_over(cat, _suspension_work("2026-12-07", "amend", "April 2027 (bulltnRsn=9999)"))[0]
    except KeyError as gone:
        code = repr(gone)
    check("`--mark` gets through a row whose mark was taken off only in part", code == 0)


def _proof_a_rule_filed_under_another_number_is_marked(check) -> None:
    """The Bulletin names the number the state serves, and the row keeps the one this mirror asked for."""
    asked = "101-015-0001"
    other = dict(_HELD_ROW, number=asked, served_as=_HELD_ROW["number"])
    month = _suspension_work("2026-12-07", **_SUSPENSION)
    cat = _fixture_catalog(**other)
    check("a rule that the row holds under another number is marked, for the document's own number",
          mark(cat, month) == (1, []) and mark(cat, month) == (0, []) and not check_filings(cat, month)
          and list(bulletin_status_by_rule(cat)) == [_HELD_ROW["number"]])
    check("...and not marked, it is a finding", len(check_filings(_fixture_catalog(**other), month)) == 1)
    check("...and the mark is taken back after its day",
          mark(cat, _suspension_work("2027-03-20", "amend", "April 2027 (bulltnRsn=9999)")) == (1, [])
          and not bulletin_status_by_rule(cat))
    cat = _fixture_catalog(**other)
    mark(cat, month)
    left = dict(_suspension_work("2026-12-07", "amend"),
                unread_filings=[{"filing": "TST 9-2027", "reason": "r", "rules": [_HELD_ROW["number"]]}])
    check("...and a filing that leaves the served number open keeps the mark", mark(cat, left) == (0, []))
    cat = _fixture_catalog(**_HELD_ROW)
    next(iter(cat["chapters"]))["divisions"][0]["rules"].append(dict(other))
    mark(cat, month)
    april = _suspension_work("2027-03-20", "amend", "April 2027 (bulltnRsn=9999)")
    check("a rule with two rows has one of them marked, and its ended suspension is reported once",
          len(check_filings(cat, april)) == 1)
    check("...and counted once when it is taken back", mark(cat, april) == (1, []))


def _proof_catalog_force_action_counts(check) -> None:
    """`catalog_force_action_counts()`: CONTEXT.md's *Legal status* and *Filed force
    action* entries' counts of repeals and suspensions (#307 code review) -- these sat as
    `observed:` marks though `cmd_check()` already computed and printed exactly this
    `Counter` every run. Proven against a synthetic multi-rule catalog, not the committed
    one, so the mutation below is controlled rather than a coincidence of whatever the
    corpus's current bulletin happens to hold."""
    def _row(number, action):
        return {"number": number, CATALOG_KEY: force_status(action), ACTION_KEY: action,
                NOTICE_KEY: FIXTURE_NOTICE}
    cat = {"chapters": [{"divisions": [{"rules": [
        _row("101-015-0001", "repeal"), _row("101-015-0002", "repeal"),
        _row("101-015-0003", "suspend"),
        {"number": "101-015-0004"},  # no Bulletin-set status at all -- not a filed action
    ]}]}]}
    counts = catalog_force_action_counts(cat)
    check("every FORCE_ACTIONS word is a named category, the zeroes included",
          set(FORCE_ACTIONS) <= set(counts))
    check("a mixed catalog counts each filed action correctly",
          (counts["repeal"], counts["suspend"]) == (2, 1))
    check("the total counts only rows carrying a Bulletin-set status, not every row",
          counts["total"] == 3)
    # THE MUTATION: change the underlying data, watch the figure move.
    cat["chapters"][0]["divisions"][0]["rules"].append(_row("101-015-0005", "suspend"))
    moved = catalog_force_action_counts(cat)
    check("...and the count MOVES when the underlying data does",
          moved["suspend"] == counts["suspend"] + 1 and moved["repeal"] == counts["repeal"])
    # A CATALOG WITH NO FILED ACTIONS AT ALL still names both categories at zero
    # (AGENTS.md) rather than omitting them because nothing filed this month.
    empty = catalog_force_action_counts({"chapters": [{"divisions": [{"rules": [
        {"number": "101-015-0006"}]}]}]})
    check("a catalog with nothing filed reports both actions as a measured zero, not absent",
          empty == {"repeal": 0, "suspend": 0, "total": 0})


def _fixture_rule_doc(status: str) -> str:
    """A minimal committed rule document's text, frontmatter and all -- the shape
    `document_status_counts` and `temporary_suspension_counts` read."""
    return f"---\nid: oar-1-001-0001\nstatus: {status}\n---\n\n## Full text\n\nbody.\n"


def _proof_document_status_counts(check) -> None:
    """`document_status_counts()`: CONTEXT.md's *Legal status* headline figure (#307), and
    a DIFFERENT MEASUREMENT from `census()` above wearing the same word -- see this
    module's "the document-level censuses" section banner. Proven against synthetic
    document texts, not the corpus, so this stays fast and independent of the corpus's
    current distribution -- and so the mutation below (the point of #307's own ticket:
    "change the underlying data, watch the figure move") is a controlled one rather than a
    coincidence of whatever the committed corpus happens to hold today."""
    docs = [_fixture_rule_doc("current"), _fixture_rule_doc("current"),
            _fixture_rule_doc("repealed")]
    counts = document_status_counts(docs)
    check("every LEGAL_STATUS_VALUES word is a named category, the zeroes included",
          set(LEGAL_STATUS_VALUES) <= set(counts))
    check("a mixed set of documents counts each status correctly",
          (counts["current"], counts["repealed"], counts["superseded"]) == (2, 1, 0))
    check("the total is every document counted, whatever its status",
          counts["total"] == len(docs))
    # THE MUTATION: change the underlying data, watch the figure move.
    moved = document_status_counts(docs + [_fixture_rule_doc("repealed")])
    check("...and the count MOVES when the underlying data does",
          moved["repealed"] == counts["repealed"] + 1
          and moved["current"] == counts["current"])
    # A document with no status: line at all is a NAMED category, not a silent drop --
    # "could not check is never reported as is not there" applied to this census itself.
    no_status = document_status_counts(docs + ["---\nid: oar-1-001-0002\n---\n\nbody\n"])
    check("a document with no status: line is counted as its own named category",
          no_status.get("no_status") == 1)
    # A rule's own served text can print a `status:` line INSIDE its body -- this corpus's
    # whole content policy is that the full text is reproduced unaltered, and reading such
    # a line as the document's legal status would misclassify it. Same rule
    # `doc_status_by_rule` keeps by reading the frontmatter block only
    # (`_proof_only_frontmatter_is_read_for_a_status`, above).
    body_only = document_status_counts(
        ["---\nid: oar-1-001-0003\n---\n\nstatus: current shall be recorded by the agency.\n"])
    check("a `status:` line in a document's own BODY is not read as its frontmatter status",
          body_only.get("no_status") == 1 and body_only.get("current", 0) == 0)


def _proof_temporary_suspension_counts(check) -> None:
    """`temporary_suspension_counts()`: CONTEXT.md's *Filed force action* entry's History-
    line figure (#307) -- why a suspension is stamped `superseded` rather than `repealed`:
    every suspension Oregon files carries an end date, and this counts the lines that say
    so. Proven against synthetic History text, not the corpus."""
    full_line = ("History: BHS 1-2024, temporary suspend filed 01/01/2024, effective "
                "01/01/2024 through 06/01/2024 BHS 2-2023, adopt filed 03/03/2023, "
                "effective 03/03/2023\n")
    # AN OPEN-ENDED SUSPENSION: filed, and in force, with no closing date on record yet --
    # a real possibility this corpus's own text distinguishes with the `full` vs
    # `filed_mentions` split (see the module docstring at `TEMP_SUSPEND_MENTION_RE`).
    open_ended = "History: BHS 3-2024, temporary suspend filed 02/02/2024, effective 02/02/2024\n"

    counts = temporary_suspension_counts([full_line])
    check("a full temporary-suspend History line is counted in both figures",
          (counts["full"], counts["filed_mentions"]) == (1, 1))
    check("...and as one distinct line",
          counts["lines"] == 1)

    diverging = temporary_suspension_counts([full_line, open_ended])
    check("a filed suspension with no recorded through-date moves filed_mentions and not "
          "full -- the two figures CAN diverge, and this is what that looks like",
          (diverging["filed_mentions"], diverging["full"]) == (2, 1))

    # THE MUTATION: change the underlying data, watch the figure move.
    doubled = temporary_suspension_counts([full_line, full_line])
    check("...and full MOVES when a second complete line is added",
          doubled["full"] == counts["full"] + 1)

    # TWO FILINGS, ONE LINE: `full`/`filed_mentions` count OCCURRENCES, `lines` counts
    # DISTINCT LINES, and #307 code review found prose that called an occurrence count a
    # line count -- this is the case that makes the two different numbers.
    two_on_one_line = ("History: BHS 4-2024, temporary suspend filed 01/01/2024, effective "
                       "01/01/2024 through 06/01/2024 BHS 5-2024, temporary suspend filed "
                       "07/01/2024, effective 07/01/2024 through 12/01/2024\n")
    two_filings = temporary_suspension_counts([two_on_one_line])
    check("two filings on the same physical line count as two occurrences...",
          (two_filings["full"], two_filings["filed_mentions"]) == (2, 2))
    check("...but as ONE line -- occurrences and lines are different figures",
          two_filings["lines"] == 1)

    clean = temporary_suspension_counts(["History: BHS 1-2024, adopt filed 01/01/2024, "
                                         "effective 01/01/2024\n"])
    check("a History line with no temporary suspension at all counts zero, not absent",
          clean == {"full": 0, "filed_mentions": 0, "lines": 0})


class _FixtureDoc:
    """A `pathlib.Path`-shaped stand-in offering just `.read_text()` -- what
    `document_censuses()` asks of everything in `paths`, so this proves it against synthetic
    documents without either function reading `rules/` from disk."""
    def __init__(self, text):
        self._text = text

    def read_text(self):
        return self._text


def _proof_document_censuses(check) -> None:
    """`document_censuses()`: the live-corpus path both `cmd_check()` and
    `stated_census._legal_status_docs_measurement()` call for `document_status_counts()`
    and `temporary_suspension_counts()` TOGETHER, in one pass, at flat memory (#307 code
    review). Proves the one-pass result AGREES with calling the two functions separately on
    the same documents -- the property that makes replacing "materialize a list, call both"
    with this safe -- and that it moves the same way the two functions already proved they
    do above."""
    docs = [_fixture_rule_doc("current"), _fixture_rule_doc("repealed"),
           "History: BHS 1-2024, temporary suspend filed 01/01/2024, effective "
           "01/01/2024 through 06/01/2024\n"]
    separately = (document_status_counts(docs), temporary_suspension_counts(docs))
    together = document_censuses([_FixtureDoc(d) for d in docs])
    check("one pass over the same documents agrees with the two functions run separately",
          together == separately)
    # THE MUTATION: change the underlying data, watch the figure move -- through the
    # one-pass path, not just the two functions it composes.
    moved = document_censuses([_FixtureDoc(d) for d in docs] + [_FixtureDoc(_fixture_rule_doc(
        "repealed"))])
    check("...and document_censuses() moves the same way when a document is added",
          moved[0]["repealed"] == together[0]["repealed"] + 1)


def _proof_a_corpus_that_could_not_be_walked_is_refused(check) -> None:
    """`_rule_document_paths()`: a `rules/` directory that does not exist, or that exists
    and yields nothing, is REFUSED rather than reported as a corpus of zero documents --
    AGENTS.md's overriding rule applied to the two document-level censuses, which would
    otherwise print a full set of measured-looking zeroes on a corpus that could not be
    read at all (#307 code review)."""
    real_rules_dir = globals()["RULES_DIR"]
    try:
        with tempfile.TemporaryDirectory() as d:
            globals()["RULES_DIR"] = Path(d) / "does-not-exist"
            raised = False
            try:
                _rule_document_paths()
            except RuntimeError:
                raised = True
            check("a missing rules/ directory is refused, not read as a corpus of zero",
                  raised)

            globals()["RULES_DIR"] = Path(d)  # exists, but holds no oar-*.md at all
            raised = False
            try:
                _rule_document_paths()
            except RuntimeError:
                raised = True
            check("an empty rules/ directory is refused the same way, for the same reason",
                  raised)
    finally:
        globals()["RULES_DIR"] = real_rules_dir


def selftest() -> int:
    check = Checks()
    _proof_resolve(check)
    _proof_force_status(check)
    _proof_history_force(check)
    _proof_history_force_fields_are_recorded(check)
    _proof_marking(check)
    _proof_a_mark_its_own_notice_does_not_file_is_taken_back(check)
    sources = _fixture_sources()
    for name, rule in _SOURCE_CASES:
        failures = check_sites(scan_source(f"<{name}>", sources[name]))
        if rule is None:
            check(f"{name}: no finding", not failures)
        else:
            check(f"{name}: [{rule}]", any(f.rule == rule for f in failures))
    _proof_the_gate_sees_a_second_writer(check)
    _proof_the_agreement_rule_reads_real_documents(check)
    _proof_the_two_fields_named_status(check)
    _proof_the_ingest_vocabulary_is_imported_not_restated(check)
    _proof_only_frontmatter_is_read_for_a_status(check)
    _proof_a_marked_row_says_where_it_came_from(check)
    _proof_every_filed_force_action_is_recorded(check)
    _proof_a_repeal_that_takes_effect_later_marks_nothing_yet(check)
    _proof_a_marked_suspension_says_until_when(check)
    _proof_a_suspension_that_has_ended_is_taken_back(check)
    _proof_a_person_is_told_that_a_suspension_ended(check)
    _proof_a_rule_filed_under_another_number_is_marked(check)
    _proof_a_mark_taken_off_in_part_does_not_stop_the_command(check)
    _proof_catalog_force_action_counts(check)
    _proof_document_status_counts(check)
    _proof_temporary_suspension_counts(check)
    _proof_document_censuses(check)
    _proof_a_corpus_that_could_not_be_walked_is_refused(check)
    # THE DECLARATION, GATED FROM BOTH SIDES -- `_LEDGER.gaps()` (#319), replacing the two
    # hand-rolled comparisons this module and `stated_census.py` used to each carry a copy
    # of. A rule the code can emit and `CHECK_RULES` does not name would go uncounted; a rule
    # named there that nothing above actually made fire is one nobody has watched work, and a
    # name in two lists is not a proof.
    gaps = _LEDGER.gaps()
    # THE RULE NAME IS IN THE CHECK'S OWN LABEL, not only in its boolean, so a failure here
    # names what is missing rather than only saying that something is -- `Checks` prints the
    # label unconditionally and the boolean separately, and a label that says the same thing
    # whether the check passed or failed would make a `--selftest` failure here as mute as
    # the boolean it wraps. Silent on a clean run: the appended detail is the empty string
    # exactly when there is nothing to name, so the PASS line is unchanged.
    declared_gap = (f" (emitted-not-declared={sorted(gaps.emitted_but_undeclared)}, "
                    f"declared-not-emitted={sorted(gaps.unemitted_but_declared)})"
                    if gaps.emitted_but_undeclared or gaps.unemitted_but_declared else "")
    check("every rule this module can report is declared" + declared_gap,
          not declared_gap)
    unfired_gap = f" (unfired={sorted(gaps.unfired)})" if gaps.unfired else ""
    check("...and every declared rule was watched firing, not merely listed" + unfired_gap,
          not unfired_gap)
    return check.report(
        f"{sum(1 for c in _SOURCE_CASES if c[1])} unmarked or mismarked write(s) "
        f"demonstrated failing across {len({c[1] for c in _SOURCE_CASES if c[1]})} rule(s), "
        f"{sum(1 for c in _SOURCE_CASES if not c[1])} clean module(s) left alone, "
        f"{_LEDGER.demonstrated_count} rule(s) declared, every one both emitted by this "
        "module and watched firing here; "
        "a second writer, an overwritten bulletin status and a suspension written as a "
        "repeal all watched failing -- selftest")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--mark", action="store_true",
                    help="derive the catalog's legal statuses from the committed Oregon "
                         "Bulletin worklist and name every rule that changed")
    a = ap.parse_args()
    if a.check:
        return cmd_check()
    if a.mark:
        return cmd_mark()
    if a.selftest:
        return selftest()
    return cmd_census()


if __name__ == "__main__":
    raise SystemExit(main())
