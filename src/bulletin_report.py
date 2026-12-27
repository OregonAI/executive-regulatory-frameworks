#!/usr/bin/env python3
"""The monthly Oregon Bulletin report: one issue per run, beside the watch over the rules (#231).

  python3 src/bulletin_report.py             # print the report; files NOTHING
  python3 src/bulletin_report.py --file-issue  # file the ONE issue this run has to file
  python3 src/bulletin_report.py --check     # CI: the report's rules, over committed data
  python3 src/bulletin_report.py --selftest  # CI: every rule --check enforces, fired

WHY THIS EXISTS. #226-#230 built a reader, a status writer and an automatic re-ingest, and
every one of them still depended on somebody remembering to run it and to read what it
said. corpus-toolkit#67 exists because two capped drift runs put their notice on stderr and
concluded `success`. So the reader runs on a cron and its findings arrive in the issue
tracker -- ONE issue per run, because August 2026 filed 418 actions against rules this
corpus holds and a 25-issue cap turns one-issue-per-rule into 393 findings nobody sees.

IT RUNS BESIDE THE WATCH, NOT INSTEAD OF IT. ADR 0006 rejected replacement: a silent upstream
correction files no notice, so under a Bulletin-only design "no filing this month" and
"nothing changed" become the same observation. The watch (`oar_watch.py`) reads about a quarter of
the state's chapter listings every week, so each rule once in four weeks, and records the version
number listed; the text of a rule moved when the state lists another version than the one held here
(not always a newer one: when a temporary change runs out an older one is back). The four cases,
and neither signal is the other's arbiter:

  | Bulletin | version listed | meaning |
  |---|---|---|
  | names a rule | the one held here | filed; not in force when last read, or no change to the text -- no alarm |
  | SILENT | ANOTHER ONE | not in this Bulletin -- THE LOUD ONE, reported first |
  | names a rule | another one | agreement |
  | silent | the one held here | quiet -- counted, not listed |

THE LOUD ONE IS NOT YET "NOBODY ANNOUNCED IT". This report holds one month's Bulletin; a filing
from an earlier month may have taken effect since, one of a Bulletin not read yet may have, or a
temporary change may have run out. The rule's own History line tells them apart, so the report says "not in
this Bulletin" and where to look.

THE FIFTH CASE, WHICH THE TABLE DOES NOT HAVE. Most texts taken before the watch began
(December 2026) have no version number, so nobody can say whether one is the version listed. Such a rule
is "could not check" -- never "did not move", and the report says how many there are.

WHAT THE LISTS ALONE SHOW. A rule repealed, suspended or renumbered, or a temporary one that ran out,
leaves its chapter's list; a new one is listed and has no document here. Both are named, as findings, whether
or not this Bulletin names them.

THE GUARD THAT KEEPS THE LOUD CASE HONEST. In a chapter where more than half of the watched rules
moved, no rule is named: the report gives the chapter with both numbers. By chapter, because one
event at the site shows only in the chapters read since. More than `NAMES_AT_MOST` names in one
list of the watch's are given by chapter too, so those lists never make the issue too long.
In August 2026 a new footer moved every
hash (#244); a renumbering of the site's records would do it to every version. That is
corpus-toolkit's ADR 0010 one level up -- a group finding reports correlation, not cause.

WHAT THIS RUN NEVER DOES. It files at most ONE issue, and files none at all when there is
nothing to report; it writes no file in the repository and pushes no commit; THIS MODULE
touches the network in no mode -- the Bulletin reading is `check_bulletin.py`'s committed
worklist, and what the state lists and which version we hold are the watch's two committed files;
and it files nothing unless `--file-issue` is passed, so the default of every command anybody types by hand is a dry run.

WHAT `--check` READS, AND WHY IT IS NOT SATISFIABLE BY REPORTING LESS. Every rule about the
report's SHAPE is satisfied by a report that carries nothing. So the gate reads the NOTICE
-- the committed worklist -- and demands that the body carry every unread filing and every
coverage-gap rule it names, and that the counts partition its rows exactly. A report that
dropped the 121 missing-from-mirrored-chapter rules would pass every other rule here."""
import argparse
import ast
import json
import re
import subprocess
import sys
from collections import Counter, namedtuple
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import yaml

import check_bulletin
import legal_status
import oar_watch
# The one reader of the one file `check_bulletin.py` writes, and one printer for the
# failures -- a second copy of either is where the two spellings drift apart.
from legal_status import load_worklist, report
from repo_lib import REPO_ROOT, Checks

WORKLIST = check_bulletin.WORKLIST
# THE WORKLIST STATE THIS REPORT LISTS AS A COVERAGE GAP -- `check_bulletin.py`'s
# vocabulary, SPELLED A SECOND TIME HERE. A rename there would leave this filtering on a
# value the notice no longer writes, which matches NOTHING and reads exactly like a month
# with no coverage gaps -- the measurement error ADR 0006 records itself making, 121 rules
# wide. So `the-vocabulary-the-census-counts-is-the-readers` compares the two, and until
# it does this constant is not trusted. Same arrangement as `reingest_oar.HELD`.
MISSING_STATE = "missing_from_mirrored_chapter"

# THE WATCH'S RECORD: which version of every rule the state lists, and which one is held here.
RECORD = oar_watch.RECORD

# THE WORKFLOW THIS MODULE IS THE BODY OF, and the one that must keep the watch alive beside
# it. Both are read as TEXT by `--check`: a cadence that lives in a comment is a cadence
# nobody is running, and ADR 0006's "runs beside" is a claim about a file on disk.
WORKFLOW = REPO_ROOT / ".github/workflows/bulletin-report.yml"
WATCH_WORKFLOW = REPO_ROOT / ".github/workflows/rules-watch.yml"

# THE CADENCE, DECLARED HERE AND CHECKED THERE. The Oregon Bulletin appears on the FIRST
# BUSINESS DAY of each month, so a monthly cron is the matching cadence and any day-of-month
# below 2 can fire before the bulletin it is meant to read exists.
CRON = "0 15 6 * *"
# THE EARLIEST DAY A RUN CAN HONESTLY CLAIM TO HAVE READ THIS MONTH'S BULLETIN. The first
# BUSINESS day is as late as the 4th: the 1st a Saturday, the 2nd a Sunday, the 3rd a
# Monday holiday. A run before it reads LAST month's bulletin and reports it as this
# month's -- and `check_bulletin.bulletin_date()` takes the same care in the other
# direction, using the 1st as the EARLIEST a named bulletin can exist. Set to 2 this
# guard passed a cron on the 2nd and the 3rd, both of which can precede publication:
# the number has to be the latest the Bulletin can appear, not the earliest.
EARLIEST_DAY = 4

# THE MOST RULES ONE LIST OF THE WATCH'S NAMES (the Bulletin's own are never cut; `--check` fails).
# thousands at once are one event at the site, and their names would not fit into an issue
# (2,000 take 35,000 characters).
NAMES_AT_MOST = 2000

# The one issue a run files, and the strings that make a second run recognise the first.
# TITLED BY BULLETIN AND MONTH: two runs in the same month must find each other, and a run in
# the next month must not, also when nobody has read a newer bulletin: the watch's lists are new.
ISSUE_TITLE = "Bulletin report — {bulletin}, as of {month}"
ISSUE_LABELS = ("source-change", "needs-triage")
# How many issues the duplicate scan reads before it refuses to answer. Every issue the
# repository has ever had, with room -- the scan compares titles EXACTLY rather than
# trusting a search query, and a window that filled up is reported as "cannot tell"
# rather than as "not there".
ISSUE_SCAN_LIMIT = 1000

# GitHub refuses an issue body over 65,536 characters. A report that silently truncated its
# lists to fit would be corpus-toolkit#67 again, so the size is a rule rather than a slice.
BODY_LIMIT = 65536

REGENERATE = "python3 src/bulletin_report.py"

# THE SECTION HEADINGS TWO RULES READ THE BODY THROUGH, declared where the body writes
# them. `an-unannounced-change-is-reported-first` compares their positions and
# `no-observation-is-not-no-disagreement` slices between them; spelled twice, a heading
# reworded in `issue_body` would leave both searching for a section that is not there --
# and a search that finds nothing returns the same clean answer as one that finds
# everything in order.
LOUD_HEADING = "## Another version listed at the state, and not in this Bulletin"
# WHAT THE LOUD SECTION SAYS WHEN THERE WAS NO READING, declared rather than left
# as prose. `no-observation-is-not-no-disagreement` reads it back, and a gate that matched
# on a sentence would go quiet the first time somebody reworded the sentence -- which is
# the failure mode of every check that greps for English.
NOT_COMPUTED = "**Not computed.**"
# A per-rule count of anything, in the section that must carry none when no listing was
# read. Structural, so it survives a rewording that keeps the claim.
A_COUNT_OF_RULES_RE = re.compile(r"\b\d+ rule\(s\)")
UNLISTED_HEADING = "## Served here as in force, and on no list of the state"
MISSING_HEADING = "## Missing from a chapter this corpus mirrors"
UNCHECKED_HEADING = "## Could not check"
CALM_HEADING = "## Filed, and the version held here was listed when last read (no alarm)"
COUNTS_HEADING = "## Counts"

_FIRED = set()


class Failure(legal_status.Failure):
    """One rule, the thing it is about, and what is wrong with it.

    Subclassed so this module's rule names are counted in ITS OWN `_FIRED` set: sharing
    `legal_status`'s would let a rule that never fired here be reported as watched
    because a rule of the same name fired there."""

    __slots__ = ()

    def __new__(cls, rule, site, detail):
        _FIRED.add(rule)
        return tuple.__new__(cls, (rule, site, detail))


# EVERY RULE THIS MODULE CAN REPORT, each demonstrated failing by a proof below and
# compared against what the code actually emits, read out of this module's own syntax
# tree, so the declaration cannot drift from it.
CHECK_RULES = (
    # the notice, and the vocabulary it is counted through
    "the-notice-is-readable", "the-vocabulary-the-census-counts-is-the-readers",
    # the half no rule about the report's shape can state
    "the-census-accounts-for-every-filing", "an-unread-filing-reaches-the-report",
    "a-coverage-gap-reaches-the-report",
    # what a run files, and when it files nothing
    "the-run-files-one-issue", "a-run-with-nothing-to-report-files-nothing",
    # ADR 0006's four cases, and the fifth the table does not have
    "an-unannounced-change-is-reported-first", "a-filing-with-no-movement-is-not-an-alarm",
    "an-unwatched-rule-is-not-an-unchanged-one", "no-observation-is-not-no-disagreement",
    "the-watchs-record-is-readable",
    # the guard that keeps the loud case from being manufactured in bulk
    "a-chapter-wide-move-is-not-per-rule-notice", "every-moved-rule-is-named-or-counted",
    # the two facts that live in workflow files
    "the-reader-runs-on-the-bulletins-cadence", "the-watch-still-runs",
    # a run that cannot finish must say so (#420)
    "a-non-completing-run-still-files-its-report",
)


# ------------------------------------------------------------------ what the Bulletin said


class Census(namedtuple("Census", "bulletin url retrieved filings rows named by_action "
                                  "by_state unread gaps unknown_targets")):
    """Everything the committed worklist says, counted. Nothing derived from a fetch.

    `by_action` and `by_state` are Counters over the SAME rows, so each is a partition of
    `rows` and either one disagreeing with it is a row that was dropped on the way to the
    report -- which is the one way a report like this passes by carrying less.

    `named` is every rule the bulletin was filed against: the ones with a row, and the ones a
    filing leaves open. A filing nobody could read names nothing here."""

    __slots__ = ()

    def filings_unread(self) -> int:
        """Filings, not entries: the count `check_bulletin.py` refuses to write past."""
        return check_bulletin.filings_lost((u.get("filing"), u.get("reason"))
                                           for u in self.unread)


def months_unread(bulletin: str, today) -> int:
    """How many bulletins have been published since the one this worklist reports.

    THE PREMISE OF THE WHOLE SERIES IS THAT THE MECHANISM STOPS DEPENDING ON ANYBODY
    REMEMBERING, and without this it still does. `bulletin_report.py` reads the COMMITTED
    worklist; `check_bulletin.py` -- the thing that fetches a new one -- writes a file, and
    a scheduled job may not commit one, so nothing on a cron reads September's bulletin.
    Left alone, the 6 September run rebuilds August's report, matches August's issue title,
    prints `already filed` and exits 0: A GREEN RUN THAT FILES NOTHING, for a month nobody
    read. That is a quiet month and an unread one producing the identical outcome, which is
    the substitution this repository refuses.

    So the run counts them and REPORTS the count. It is not a `--check` rule: that gate runs
    on every pull request, and a rule that goes red the moment the month turns would block
    every unrelated change until somebody re-ran the reader -- #245's shape, a gate red for
    a reason nobody's patch caused. The mechanism is what `--check` gates; the fact is what
    the issue carries.

    Dates come from `check_bulletin.bulletin_date()`, the one place that knows a bulletin
    is named for the month it appears in."""
    published = check_bulletin.bulletin_date(bulletin)
    if published is None:
        return 0  # unreadable -- `check_bulletin.py --check` owns that failure
    return max(0, (today.year - published.year) * 12 + today.month - published.month)


def census(worklist) -> Census:
    """Count the worklist. One counter, because `--report`, `--check` and the issue body
    all state these numbers and three copies is three chances for them to disagree."""
    rows = list(worklist.get("rules") or [])
    return Census(
        bulletin=str(worklist.get("bulletin") or ""),
        url=str(worklist.get("bulletin_url") or ""),
        retrieved=str(worklist.get("retrieved") or ""),
        filings=worklist.get("filings"),
        rows=rows,
        named={str(r.get("number")) for r in rows} | set(legal_status.rules_left_open(worklist)),
        by_action=Counter(str(r.get("action")) for r in rows),
        by_state=Counter(str(r.get("corpus_state")) for r in rows),
        unread=list(worklist.get("unread_filings") or []),
        # THE COVERAGE GAP, NAMED. 121 rules in August 2026, 43 of them amendments to
        # rules that existed and changed in chapters this corpus claims to mirror. A count
        # sends nobody anywhere; the numbers are what a person opens OARD with.
        gaps=[str(r.get("number")) for r in rows
              if r.get("corpus_state") == MISSING_STATE],
        # A renumber whose filing line did not say where the text went. NOT a repeal --
        # `check_bulletin.UNKNOWN_TARGET` exists so no consumer can read it as one -- and
        # not something this report may quietly drop either.
        unknown_targets=[str(r.get("number")) for r in rows
                         if r.get("renumbered_to") == check_bulletin.UNKNOWN_TARGET],
    )


def check_census(c: Census, actions, states) -> list:
    """Every way the census stops being a faithful count of the notice.

    THE VOCABULARY IS CHECKED, NOT TRUSTED, for the reason `reingest_oar.py` checks its
    own: `check_bulletin.py` writes these values and a rename there leaves this counting
    rows under a heading no reader recognises, or -- worse -- filtering `gaps` on a state
    the writer no longer emits, which matches NOTHING and looks exactly like a month with
    no coverage gaps. Every argument is passed in so the rule can be fired on synthetic
    vocabularies."""
    failures = []
    for s in sorted(set(c.by_state) - set(states)):
        failures.append(Failure(
            "the-vocabulary-the-census-counts-is-the-readers", s,
            f"is a corpus state in the committed worklist that "
            f"`check_bulletin.CORPUS_STATES` does not contain ({', '.join(states)}). The "
            "report counts it under no heading -- and if the coverage-gap value is the one "
            "that moved, `gaps` is empty for a reason that is not `there were none`"))
    for a in sorted(set(c.by_action) - set(actions)):
        failures.append(Failure(
            "the-vocabulary-the-census-counts-is-the-readers", a,
            f"is an action in the committed worklist that `check_bulletin.ACTIONS` does "
            f"not contain ({', '.join(actions)}). The report counts it under a heading no "
            "consumer has a case for"))
    if MISSING_STATE not in states:
        failures.append(Failure(
            "the-vocabulary-the-census-counts-is-the-readers",
            MISSING_STATE,
            f"is the worklist state this report lists as a coverage gap, and "
            f"`check_bulletin.py` writes {', '.join(states)}. A list filtered on a value "
            "the notice no longer uses is empty, and an empty list of coverage gaps reads "
            "exactly like a month that had none")
        )
    for name, counted in (("action", c.by_action), ("corpus_state", c.by_state)):
        if sum(counted.values()) != len(c.rows):
            failures.append(Failure(
                "the-census-accounts-for-every-filing", name,
                f"counts {sum(counted.values())} of the worklist's {len(c.rows)} row(s). "
                "The counts are a partition of the same rows, so a total that is short is "
                "a filing this report is not telling anybody about"))
    return failures


# --------------------------------------------------------------- what the watch observed


class Observation(namedtuple("Observation", "moved known watched days unconfirmed unread "
                                            "unlisted without_document")):
    """What the watch over the rules says, by rule number.

    `moved`: the state lists another version than the text held here. `known`: the version the
    text held here was taken from is known, so this report may say whether it moved. `watched`:
    its chapter's list has been read and names it, or its text is newer than that reading; a rule on
    no list cannot move, and would water down the share that moved. A rule that is watched and not known is
    one this report may call neither moved nor still (`unconfirmed`).
    `days`: {chapter: the day its listing was last read}; `unread`: how many have none yet."""

    __slots__ = ()

    @property
    def read(self) -> str:
        days = sorted(self.days.values())
        return f"between {days[0]} and {days[-1]}" + (f" ({self.unread} chapter(s) not yet)" if self.unread else "")


def read_watch(watch, docs, texts) -> Observation:
    """What the watch says of the rules in `docs`, or None where no listing has been read at all.

    None IS A DISTINCT ANSWER and this module never lets it collapse into "nothing moved"."""
    days = {c: day for c, day in watch.read.items() if day}
    if not days:
        return None
    states = watch.states(docs, texts)

    def rules(*wanted):
        return {n for n, s in states.items() if s in wanted}
    return Observation(moved=rules(oar_watch.CHANGED), known=rules(oar_watch.CHANGED, oar_watch.UP_TO_DATE),
                       watched=set(states) - rules(oar_watch.NOT_READ, oar_watch.NOT_WATCHED, oar_watch.NOT_LISTED),
                       days=days, unconfirmed=rules(oar_watch.NOT_CONFIRMED), unread=len(watch.read) - len(days),
                       unlisted=watch.unlisted(docs, texts), without_document=watch.without_document(docs))


# ----------------------------------------------------------------- where the two disagree


class Disagreement(namedtuple("Disagreement", "unannounced withheld sizes agreement "
                                              "filed_not_moved not_watched quiet "
                                              "watched read unconfirmed unread filed_read "
                                              "unlisted without_document")):
    """ADR 0006's four cases over one month, plus the fifth the table does not have.

    A moved rule the Bulletin does not name is in `unannounced`, by name, or counted in
    `withheld`, {chapter: how many}: a move that took most of a chapter is one event, and
    naming its rules states hundreds of times something nobody observed hundreds of times.
    `sizes`, {chapter: (moved, watched)}, is for every chapter that may be given by number."""

    __slots__ = ()

    def unnamed(self) -> int:
        """Moved rules the Bulletin does not name, by name or by number."""
        return len(self.unannounced) + sum(self.withheld.values())

    def moved_total(self) -> int:
        return self.unnamed() + len(self.agreement)


def _chapters(numbers) -> Counter:
    return Counter(n[:3] for n in numbers)


def _mostly_moved(observation: Observation) -> set:
    """The chapters in which more than half of the watched rules moved."""
    watched = _chapters(observation.watched)
    return {c for c, n in _chapters(observation.moved).items() if 2 * n > watched[c]}


def classify(named: set, observation: Observation) -> Disagreement:
    """Join the notice to the observation. Pure; every input passed in.

    THE ASYMMETRY IS DELIBERATE. `moved` is positive evidence, so `unannounced` and
    `agreement` are claims this run can support. "Did not move" is claimed ONLY for a rule
    whose text here has a known version; every other named rule goes to `not_watched`, which
    says nobody can tell rather than saying it held still."""
    if observation is None:
        return None
    moved, still = observation.moved, observation.known - observation.moved
    unnamed, mostly = sorted(moved - named), _mostly_moved(observation)
    unannounced = [n for n in unnamed if n[:3] not in mostly]
    if len(unannounced) > NAMES_AT_MOST:
        unannounced = []
    in_chapter, watched = _chapters(moved), _chapters(observation.watched)
    return Disagreement(
        unannounced=unannounced,
        withheld=dict(sorted((_chapters(unnamed) - _chapters(unannounced)).items())),
        sizes={c: (in_chapter[c], watched[c]) for c in sorted(in_chapter)},
        agreement=sorted(named & moved),
        filed_not_moved=sorted(named & still),
        # EVERY NAMED RULE THIS RUN CANNOT SPEAK ABOUT: not held here, on no listing, its
        # listing not read, or a text whose version nobody recorded. All are `could not check`.
        not_watched=sorted(named - still - moved),
        quiet=len(still - named), watched=len(observation.watched), read=observation.read,
        unconfirmed=len(observation.unconfirmed - named), unread=observation.unread,
        filed_read=sorted({observation.days[n[:3]] for n in named & still}),
        unlisted=observation.unlisted, without_document=observation.without_document,
    )


def check_disagreement(named: set, observation: Observation, d: Disagreement) -> list:
    """Every way the join stops being what ADR 0006 decided.

    Fired on whatever is passed in, so `--selftest` can hand it a mutated classification
    and watch each rule go red -- a rule that can only run against `classify()`'s own
    output is one that agrees with the code by construction."""
    failures = []
    if d is None:
        return failures
    for n in d.filed_not_moved:
        if n not in observation.known:
            failures.append(Failure(
                "an-unwatched-rule-is-not-an-unchanged-one", n,
                "was filed against by the Bulletin and the watch does not know which version "
                "the text held here is, so nothing was compared. Reporting it as `filed, not "
                "yet in force` reads a missing reading as an observation that it held still -- "
                "could not check, published as is not there"))
        if n in observation.moved:
            failures.append(Failure(
                "a-filing-with-no-movement-is-not-an-alarm", n,
                "moved and was filed against: that is agreement, the third case of ADR "
                "0006's table, and it belongs in neither the without-alarm list nor the "
                "loud one"))
    for n in d.unannounced:
        if n in named:
            failures.append(Failure(
                "a-filing-with-no-movement-is-not-an-alarm", n,
                "was named by the Bulletin, so its movement was announced. Reporting it "
                "among the ones this Bulletin does not name is the loud case fired on the "
                "quiet one, and the loud case is only worth anything if it is rare"))
        if n not in observation.moved:
            failures.append(Failure(
                "an-unannounced-change-is-reported-first", n,
                "is reported as moved and the watch did not observe it move. The claim rests "
                "on no evidence at all"))
    mostly = _mostly_moved(observation)
    names = [n for n in d.unannounced if n[:3] in mostly]
    if names or len(d.unannounced) > NAMES_AT_MOST:
        failures.append(Failure(
            "a-chapter-wide-move-is-not-per-rule-notice", f"{len(names or d.unannounced)} rule(s)",
            "are named one by one, out of chapters where more than half of the watched rules moved, "
            f"or more than {NAMES_AT_MOST} of them at once. That is ONE event with one cause, and "
            "naming it per rule publishes that many findings about rule text nobody observed"))
    expected, given = _chapters(observation.moved - named), _chapters(set(d.unannounced)) + Counter(d.withheld)
    for c in sorted(set(expected) | set(given)):
        if expected[c] != given[c] or (c in d.withheld and c in _chapters(d.unannounced)):
            failures.append(Failure(
                "every-moved-rule-is-named-or-counted", f"chapter {c}",
                f"has {expected[c]} moved rule(s) the Bulletin does not name, and the report names "
                f"{_chapters(d.unannounced)[c]} and counts {d.withheld.get(c, 0)}. Each is in exactly "
                "one of the two, or a change is lost or told twice"))
    return failures


# ---------------------------------------------------------------------------- the report


class Report(namedtuple("Report", "census disagreement unread_months")):
    """One run's whole finding: what was filed, and where it disagrees with what moved."""

    __slots__ = ()

    def findings(self) -> list:
        """(label, count) for everything this run has to say, in reporting order.

        ONE DEFINITION, because "is there anything to report" and "what does the issue
        say" are the same question and answering it twice is how a run files an empty
        issue -- or files none while holding a finding."""
        c, d = self.census, self.disagreement
        out = [("month(s) whose bulletin NOBODY HAS READ -- the newest filings this "
                "report knows nothing about", self.unread_months),
               ("rules with another version listed at the state that this Bulletin does not name",
                d.unnamed() if d else 0),
               ("rules served here as in force that no list names", len(d.unlisted) if d else 0),
               ("rules the state lists that have no document here", len(d.without_document) if d else 0),
               ("rules filed against that the watch cannot speak about",
                len(d.not_watched) if d else 0)]
        # An absent observation is a finding only where the Bulletin named something: with
        # nothing filed AND nothing read there is genuinely nothing this report knows,
        # and an issue that says so every month trains its readers to close it unread.
        if d is None and self.census.rows:
            out.append(("the disagreement could not be computed: no chapter listing read", 1))
        out += [("rule actions filed", len(c.rows)),
                ("filings that could not be read, or leave open what is in force",
                 c.filings_unread()),
                ("rules missing from a chapter this corpus mirrors", len(c.gaps)),
                ("renumbers whose destination the filing did not state",
                 len(c.unknown_targets))]
        return [(label, n) for label, n in out if n]

    def should_file(self) -> bool:
        """Whether this run has anything to file an issue about.

        A run with nothing to report files NO issue -- the acceptance criterion, and the
        reason this is `any(findings)` rather than a flag somebody sets."""
        return bool(self.findings())


def _bullets(numbers, per_line=8) -> list:
    """Rule numbers, wrapped. Every one of them: a list that said `and 400 more` would be
    corpus-toolkit#67 with extra steps."""
    return [", ".join(numbers[i:i + per_line]) for i in range(0, len(numbers), per_line)]


def _by_chapter(entries: list) -> list:
    """Chapters and their numbers, wrapped."""
    return ["    " + "; ".join(entries[i:i + 6]) for i in range(0, len(entries), 6)]


def issue_title(c: Census, today=None) -> str:
    return ISSUE_TITLE.format(bulletin=c.bulletin or "unknown bulletin",
                              month=(today or date.today()).strftime("%B %Y"))


def _named_or_by_chapter(numbers, by_chapter: bool) -> list:
    if not by_chapter:
        return [f"    {line}" for line in _bullets(numbers)]
    return ["    By chapter, the names being too many for one issue:", ""] + _by_chapter(
        [f"{c} ({n})" for c, n in sorted(_chapters(numbers).items())])


def issue_body(r: Report) -> str:
    """The one issue's body. A list of the watch's with more than NAMES_AT_MOST rules is given by
    chapter, and so is the longest one left while the whole is still too long, so no event at the
    site makes the issue too long. The Bulletin's own lists are not shortened."""
    d = r.disagreement
    # the loud one last: of equally long lists it is the last to lose its names
    lists = {"unlisted": d.unlisted, "missing": d.without_document, "unannounced": d.unannounced} if d else {}
    by_chapter = {k for k, numbers in lists.items() if len(numbers) > NAMES_AT_MOST}
    while True:
        body = _body(r, by_chapter)
        named = [k for k, numbers in lists.items() if numbers and k not in by_chapter]
        if len(body) <= BODY_LIMIT or not named:
            return body
        by_chapter.add(max(named, key=lambda k: len(lists[k])))


def _body(r: Report, by_chapter: set) -> str:
    """The body, with the lists in `by_chapter` given by numbers. THE LOUD CASE IS FIRST, and
    everything counted is listed.

    Section order is a rule (`an-unannounced-change-is-reported-first`), not a preference:
    a finding a reader has to scroll past a 549-row census to reach is one nobody reads,
    which is the whole of corpus-toolkit#67."""
    c, d = r.census, r.disagreement
    L = [f"Generated by `{REGENERATE}` from the committed "
         f"`_meta/bulletin-worklist.yml` and the watch's `_meta/oar-watch.tsv` and `_meta/oar-texts.tsv`. "
         "Nothing here was re-fetched.", "",
         f"**{c.bulletin}** — {c.url}", "",
         f"Read {c.retrieved}; {c.filings} filing(s), {len(c.rows)} rule action(s)."
         + (f" The state's chapter listings were read {d.read}." if d else ""), ""]

    if r.unread_months:
        L += [f"> ⚠️ **{r.unread_months} bulletin(s) have been published since "
              f"{c.bulletin} and nobody has read them.** What is said below about filings is "
              f"that of {c.bulletin}: nothing they filed is in it. Run "
              "`python3 src/check_bulletin.py` and commit the worklist.", ""]
    L += ["## What this run found", ""]
    L += [f"- {n} {label}" for label, n in r.findings()] or ["- nothing", ""]
    L += [""]

    L += [LOUD_HEADING, ""]
    if d is None:
        L += [f"{NOT_COMPUTED} `{RECORD.name}` holds no reading of any chapter listing, so "
              "nothing was compared. That is not the same as nothing having moved (ADR 0006).", ""]
    elif d.unnamed():
        L += [f"**{d.unnamed()} rule(s) have another version listed at the state than the text held "
              "here, and this Bulletin does not name them.** An earlier filing took effect, a temporary "
              "change ran out, a Bulletin not read yet filed it, or something changed that nobody announced: "
              "the rule's own History line says which. `src/reingest_oar.py --run` takes the new texts and "
              "makes this list shorter.", ""]
        withheld = d.withheld
        if "unannounced" in by_chapter:
            withheld = dict(sorted((Counter(d.withheld) + _chapters(d.unannounced)).items()))
        elif d.unannounced:
            L += [f"    {line}" for line in _bullets(d.unannounced)] + [""]
        if withheld:
            L += [f"{sum(withheld.values())} of them are given by chapter and not by name: more than "
                  "half of the chapter's watched rules moved, which is one event, or the names would be "
                  "too many for one issue. Each chapter with the rules that moved, of the watched ones:", ""]
            L += _by_chapter([f"{c} ({d.sizes[c][0]} of {d.sizes[c][1]})" for c in withheld]) + [""]
    else:
        L += ["None. Every rule with another version listed at the state was named by a filing.", ""]

    L += [UNLISTED_HEADING, ""]
    if d is None:
        L += [f"{NOT_COMPUTED} No chapter listing has been read.", ""]
    elif d.unlisted:
        L += [f"**{len(d.unlisted)} rule(s)** are served here as in force and their chapter's list, as last "
              "read, does not name them: repealed or suspended, renumbered, or a temporary rule that ran out. "
              "`src/enrich_oar.py` applies a repeal that the rule's own History holds, from its day on. For the "
              "others a person decides: only the Bulletin changes their status (ADR 0006).", ""]
        L += _named_or_by_chapter(d.unlisted, "unlisted" in by_chapter) + [""]
    else:
        L += ["None.", ""]

    L += [UNCHECKED_HEADING, ""]
    if d is None:
        L += ["Every rule the Bulletin named: no chapter listing has been read.", ""]
    else:
        L += [f"**{len(d.not_watched)} rule(s)** the Bulletin filed against are ones the watch "
              "cannot speak about: their text was taken before versions were recorded, no "
              "listing names them, or this corpus does not hold them. Nothing here says "
              "whether their text moved.", ""]
        if d.not_watched:
            L += [f"    {line}" for line in _bullets(d.not_watched)] + [""]
        L += [f"Besides, for **{d.unconfirmed}** rule(s) that the Bulletin does not name nobody knows whether "
              f"the text is the version listed (\"not confirmed\"), and **{d.unread}** chapter(s) have not "
              "been read yet.", ""]

    L += [CALM_HEADING, ""]
    if d is None:
        L += ["Not computed — see above.", ""]
    else:
        when = f" ({d.filed_read[0]} to {d.filed_read[-1]})" if d.filed_read else ""
        L += [f"{len(d.filed_not_moved)} rule(s) were filed against and, when their chapters were last read"
              f"{when}, the state listed the version held here: not in force by then, or filed without a "
              "change to the text (or the text here was taken since). A change since then shows at the next "
              "reading, within four weeks. Recorded, not a fault.", ""]
        if d.filed_not_moved:
            L += [f"    {line}" for line in _bullets(d.filed_not_moved)] + [""]
        L += [f"{len(d.agreement)} rule(s) were filed against and moved (agreement); "
              f"{d.quiet} rule(s) were silent in both signals.", ""]

    L += [COUNTS_HEADING, "", "| action | rules |", "|---|---|"]
    L += [f"| {a} | {c.by_action.get(a, 0)} |" for a in check_bulletin.ACTIONS]
    L += ["", "| what this corpus knows | rules |", "|---|---|"]
    L += [f"| {s} | {c.by_state.get(s, 0)} |" for s in check_bulletin.CORPUS_STATES]
    L += [""]

    L += ["## Unknowns", ""]
    if c.unread:
        L += [f"**{c.filings_unread()} filing(s) could not be read, or leave open what is in "
              "force**, so the rules they are about are not in the worklist for a reason that "
              "is not *nothing happened to them*:", ""]
        for u in c.unread:
            link = f" — {u.get('url')}" if u.get("url") else ""
            rules = f" about {', '.join(u['rules'])}" if u.get("rules") else ""
            L += [f"- `{u.get('filing')}` ({u.get('reason')}){rules}{link}"]
        L += [""]
    else:
        L += ["Every filing in the operative table was read.", ""]
    if c.unknown_targets:
        L += [f"**{len(c.unknown_targets)} renumber(s) did not state a destination.** A "
              "renumber with an unknown target is not a repeal — the text is somewhere:",
              ""] + [f"    {line}" for line in _bullets(c.unknown_targets)] + [""]

    L += [MISSING_HEADING, ""]
    if c.gaps:
        L += [f"**{len(c.gaps)} rule(s)** were filed against in chapters this corpus "
              "mirrors and are absent from `rules/`. A coverage gap, not a boundary:", ""]
        L += [f"    {line}" for line in _bullets(c.gaps)] + [""]
    else:
        L += ["None filed against by this Bulletin.", ""]
    if d is None:
        L += ["What the state lists and is not here was not computed: no chapter listing has been read.", ""]
    elif d.without_document:
        L += [f"**{len(d.without_document)} rule(s)** are listed by the state and have no document here: "
              "`src/catalog_oar.py --discover`, then `src/ingest_oar.py --ingest <chapter>`.", ""]
        L += _named_or_by_chapter(d.without_document, "missing" in by_chapter) + [""]
    return "\n".join(L).rstrip() + "\n"


def check_body(r: Report, body: str) -> list:
    """Everything the census counted must be IN the body, and the body must fit.

    This is the half no rule about the report's shape can state: a report that dropped the
    121 coverage-gap rules, or every unread filing, satisfies every other rule in this
    module and tells a reader that the month was clean."""
    failures = []
    for u in r.census.unread:
        if str(u.get("filing")) not in body:
            failures.append(Failure(
                "an-unread-filing-reaches-the-report", str(u.get("filing")),
                "is a filing whose rules nobody knows and the issue body does not name "
                "it. Its rules are missing from the worklist for a reason that is not "
                "`nothing happened to them`, and an issue that does not say so publishes "
                "a parse failure as a quiet month"))
    for n in r.census.gaps:
        if n not in body:
            failures.append(Failure(
                "a-coverage-gap-reaches-the-report", n,
                "is a rule filed against in a chapter this corpus mirrors and absent from "
                "`rules/`, and the issue body does not name it. The count alone sends "
                "nobody anywhere"))
    # THE ORDER, GATED RATHER THAN ASSERTED IN A DOCSTRING. `issue_body` says the loud
    # case is first and two constants are declared for reading it back, and until this
    # rule existed nothing in `--check` compared their positions: a reworded or reordered
    # section passed CI with the finding buried under a 549-row census, which is
    # corpus-toolkit#67's failure reproduced inside the fix for it.
    where = {h: body.find(h) for h in (LOUD_HEADING, UNLISTED_HEADING, UNCHECKED_HEADING,
                                       CALM_HEADING, COUNTS_HEADING)}
    for h, at in where.items():
        if at < 0:
            failures.append(Failure(
                "an-unannounced-change-is-reported-first", h,
                "is a section this module declares and the body does not contain. The two "
                "rules that read the body back find nothing, and a search that finds "
                "nothing returns the same clean answer as one that finds everything in "
                "the right order"))
    if all(at >= 0 for at in where.values()) and not (
            where[LOUD_HEADING] < where[UNLISTED_HEADING] < where[UNCHECKED_HEADING]
            < where[CALM_HEADING] < where[COUNTS_HEADING]):
        failures.append(Failure(
            "an-unannounced-change-is-reported-first",
            " then ".join(h for h, _ in sorted(where.items(), key=lambda kv: kv[1])),
            f"is the order this body puts its sections in. `{LOUD_HEADING}` is the one that "
            "asks for something to be done, and a finding a reader reaches only after "
            "scrolling past the census is one nobody reads"))
    if len(body) > BODY_LIMIT:
        failures.append(Failure(
            "the-run-files-one-issue", f"{len(body)} characters",
            f"is over GitHub's {BODY_LIMIT}-character issue body limit, so the filing "
            "would fail or be cut. Report less by REPORTING FEWER FINDINGS, never by "
            "silently truncating the lists"))
    return failures


def issues_for(r: Report) -> list:
    """The issues this run files: exactly one, or none.

    A LIST, so `the-run-files-one-issue` has something to count. The number this returns
    is the whole of ADR 0006's "one issue per run, not per rule": a month files hundreds of
    rule actions and a 25-issue cap makes per-rule filing a way of reporting 25 of them."""
    if not r.should_file():
        return []
    return [(issue_title(r.census), issue_body(r))]


def check_filing(r: Report, planned: list) -> list:
    failures = []
    if len(planned) > 1:
        failures.append(Failure(
            "the-run-files-one-issue", f"{len(planned)} issues",
            f"would be filed by one run over {len(r.census.rows)} rule action(s). ADR "
            "0006 files ONE issue per run: the tracker caps a drift run at 25 issues, so "
            "a per-rule filing reports the first 25 findings and drops the rest on "
            "stderr, which is corpus-toolkit#67"))
    if planned and not r.should_file():
        failures.append(Failure(
            "a-run-with-nothing-to-report-files-nothing", f"{len(planned)} issue(s)",
            "would be filed by a run holding no finding at all. An issue that says "
            "nothing trains its readers to close this report unread"))
    if r.should_file() and not planned:
        failures.append(Failure(
            "a-run-with-nothing-to-report-files-nothing",
            "; ".join(f"{n} {l}" for l, n in r.findings()),
            "are findings this run holds and it plans to file nothing. The rule is that a "
            "run with NOTHING to report files nothing -- satisfying it by filing nothing "
            "ever is the same silence corpus-toolkit#67 is about"))
    return failures


def check_no_observation(r: Report, body: str) -> list:
    """A run with no reading must SAY it has none.

    The failure this rule exists for is a body that renders `0 rules moved` from a reading it
    never had: a positive claim about Oregon rule text derived from nothing."""
    if r.disagreement is not None:
        return []
    # SCOPED TO THE SECTION, because "None." is a truthful answer under other headings
    # and a substring search over the whole body would report the coverage-gap section's
    # honest `None.` as a disagreement claim -- a guard firing on the wrong condition.
    section = body.split(LOUD_HEADING, 1)[-1].split("\n## ", 1)[0]
    if A_COUNT_OF_RULES_RE.search(section) or NOT_COMPUTED not in section:
        return [Failure(
            "no-observation-is-not-no-disagreement", r.census.bulletin or "this run",
            "has no reading of any chapter listing and its issue body reports a disagreement "
            "result anyway: `nobody looked` published as `nothing moved`, the substitution ADR "
            "0006 rejected replacement over")]
    return []


# ------------------------------------------------------- the two facts in workflow files


CRON_RE = re.compile(r"^\s*-\s*cron:\s*[\"']([^\"']+)[\"']", re.M)


def workflow(text):
    """A workflow file's crons and its LIVE run commands, or None if it does not parse.

    STRUCTURE, NOT A SUBSTRING SCAN. Both gates below used to ask whether a string appeared
    anywhere in the file, which a COMMENTED-OUT job satisfies. A job
    switched off with `if: false`, or a step commented out, would have kept both gates green
    while nothing ran. `on:` is read under both spellings because YAML 1.1 parses the bare
    word as the boolean True and PyYAML still does."""
    try:
        d = yaml.safe_load(text) if text is not None else None
    except yaml.YAMLError:
        return None
    if not isinstance(d, dict):
        return None
    on = d.get("on", d.get(True)) or {}
    sched = (on.get("schedule") or []) if isinstance(on, dict) else []
    crons = [str(s.get("cron")) for s in sched if isinstance(s, dict) and s.get("cron")]
    runs = []
    for j in (d.get("jobs") or {}).values():
        if not isinstance(j, dict) or str(j.get("if", "")).strip().lower() == "false":
            continue
        for st in (j.get("steps") or []):
            if isinstance(st, dict) and "run" in st \
                    and str(st.get("if", "")).strip().lower() != "false":
                runs.append(" ".join(str(st["run"]).split()))
    return crons, runs


def _runs_that(runs, needle) -> bool:
    """Whether any LIVE run step carries `needle`.

    ONE PREDICATE, because two rules ask it of two different files: that THIS workflow runs
    this reader, and that the watch's workflow keeps reading the listings beside it."""
    return any(needle in r for r in runs)


def check_schedule(text) -> list:
    """The reader runs on a cron, and the cron is the Bulletin's cadence.

    READ OFF THE WORKFLOW FILE, because that is where the cadence actually lives -- the
    same argument `scheduled.yml`'s own header makes about `recheck:` configuring nothing.
    A schedule that exists only in a docstring is a schedule nobody is running."""
    parsed = workflow(text)
    if parsed is None:
        return [Failure("the-reader-runs-on-the-bulletins-cadence", str(WORKFLOW),
                        "does not exist or does not parse, so nothing runs this reader on "
                        "a schedule and the mechanism is back to depending on somebody "
                        "remembering")]
    crons, runs = parsed
    failures = []
    if CRON not in crons:
        failures.append(Failure(
            "the-reader-runs-on-the-bulletins-cadence", ", ".join(crons) or "no cron",
            f"is what the workflow schedules and this module declares {CRON!r}. Two "
            "spellings of one cadence is the drift this repository keeps finding"))
    for c in crons:
        parts = c.split()
        if len(parts) != 5:
            failures.append(Failure("the-reader-runs-on-the-bulletins-cadence", c,
                                    "is not a five-field cron expression"))
            continue
        _, _, dom, month, _ = parts
        if month != "*" or not dom.isdigit():
            failures.append(Failure(
                "the-reader-runs-on-the-bulletins-cadence", c,
                "is not MONTHLY on a fixed day. The Oregon Bulletin is published on the "
                "first business day of every month, so a reader on any other cadence "
                "either re-reads a bulletin it has read or skips one entirely -- and a "
                "skipped month is a repeal served here as though nothing had happened"))
        elif int(dom) < EARLIEST_DAY:
            failures.append(Failure(
                "the-reader-runs-on-the-bulletins-cadence", c,
                f"fires on day {dom} of the month and the Bulletin appears on the first "
                f"BUSINESS day, which is as late as the {EARLIEST_DAY}th -- the 1st a "
                "Saturday, the 2nd a Sunday, the 3rd a Monday holiday. A run before it is "
                "published reads last month's bulletin and reports it as this month's"))
    if not _runs_that(runs, "bulletin_report.py"):
        failures.append(Failure(
            "the-reader-runs-on-the-bulletins-cadence", str(WORKFLOW),
            "schedules no LIVE step that invokes this reader. A cron on a workflow whose "
            "only mention of the module is a comment, or a step switched off with "
            "`if: false`, is a cadence that runs nothing"))
    return failures


def check_watch_still_runs(text) -> list:
    """The watch still runs beside this, which ADR 0006 requires and this file cannot assume.

    ADR 0006 REJECTED REPLACEMENT. The watch is the ONLY signal that can see a change nobody
    announced, so a change that quietly dropped it would leave the loud case of the four-case
    table permanently empty, and an empty loud case looks like good news."""
    parsed = workflow(text)
    if parsed is None:
        return [Failure("the-watch-still-runs", str(WATCH_WORKFLOW),
                        "does not exist or does not parse, so nothing reads the state's chapter "
                        "listings on a schedule")]
    crons, runs = parsed
    failures = []
    # weekly: any day of any month, on named days of the week
    if not any(len(c.split()) == 5 and c.split()[2:4] == ["*", "*"] for c in crons):
        failures.append(Failure("the-watch-still-runs", ", ".join(crons) or "no cron",
                                "is not a weekly (or more frequent) schedule. The readings take turns "
                                "through the chapters, so a rarer one leaves most of them unread"))
    if not _runs_that(runs, WATCH_STEP):
        failures.append(Failure(
            "the-watch-still-runs", WATCH_STEP,
            "is in no LIVE step of the watch's workflow, so nobody reads the chapter listings and "
            "`silent` and `unchanged` become the same observation -- the substitution ADR 0006 "
            "rejected replacement over"))
    return failures


WATCH_STEP = "src/oar_watch.py --read"


# ------------------------------------------------ surviving a run that cannot finish (#420)


def _report_job(text):
    """The `report` job's own steps, or None.

    A SEPARATE READ FROM `workflow()`, which only ever returns run-command text: whether a
    step can be trusted to run after an earlier one failed is a question about `if:`."""
    try:
        d = yaml.safe_load(text) if text is not None else None
    except yaml.YAMLError:
        return None
    if not isinstance(d, dict):
        return None
    job = (d.get("jobs") or {}).get("report")
    if not isinstance(job, dict):
        return None
    return [s for s in (job.get("steps") or []) if isinstance(s, dict)]


def _find_step(steps, *needles):
    """The first step whose normalised `run:` carries every needle, or None."""
    for s in steps:
        run = " ".join(str(s.get("run", "")).split())
        if all(n in run for n in needles):
            return s
    return None


def check_survives_incomplete_run(text) -> list:
    """A step that fails must not be able to take the report and the filing down with it.

    THE FIRST RUN THIS WORKFLOW EVER HAD was cancelled at a long step before the report, and
    every step after it -- including the one that files the issue -- was skipped (#420). The
    long step is gone; the two that report must still be willing to run whatever happened
    before them."""
    parsed = _report_job(text)
    if parsed is None:
        return [Failure(
            "a-non-completing-run-still-files-its-report", str(WORKFLOW),
            "does not exist, does not parse, or declares no `report` job, so nothing here "
            "can be checked for surviving a slow or failed run")]
    steps = parsed
    report_step = _find_step(steps, "bulletin_report.py")
    file_step = _find_step(steps, "bulletin_report.py", "--file-issue")
    failures = []
    for step, label in ((report_step, "What the report would say"),
                        (file_step, "File the one issue this run has to file")):
        if step is None:
            failures.append(Failure(
                "a-non-completing-run-still-files-its-report", label,
                "no step in the `report` job runs it any more"))
            continue
        cond = str(step.get("if", "")).strip()
        if "always()" not in cond:
            failures.append(Failure(
                "a-non-completing-run-still-files-its-report", label,
                f"its `if:` is {cond or '(default -- only if every earlier step succeeded)'!r}, "
                "so a step that failed or was cancelled earlier in the job -- including "
                "the job's OWN timeout -- skips it. That is #420: the step that files the "
                "one issue this run has to file never ran, and a cancelled run reported "
                "nothing"))
    return failures


def _text(path: Path):
    try:
        return path.read_text()
    except OSError:
        return None


# ------------------------------------------------------------------------------ commands


def build() -> tuple:
    """(Report, failures) from committed data."""
    worklist = load_worklist()
    if not isinstance(worklist, dict):
        return None, [Failure(
            "the-notice-is-readable", str(WORKLIST),
            "is absent or unreadable, so this run has no notice to report. A report built "
            "from no worklist is an empty one, and an empty one reads like a quiet month")]
    c = census(worklist)
    observation, failures = None, []
    try:
        observation = read_watch(oar_watch.Watch.load(RECORD), oar_watch.documents(), oar_watch.load_texts())
    except (OSError, ValueError) as e:
        # NAMED, NOT RAISED: a gate that dies instead of naming its rule is what #226 closed.
        failures.append(Failure(
            "the-watchs-record-is-readable", str(RECORD),
            f"cannot be read ({e}), so this run does not know what the watch saw"))
    d = classify(c.named, observation)
    failures += check_census(c, check_bulletin.ACTIONS, check_bulletin.CORPUS_STATES)
    failures += check_disagreement(c.named, observation, d)
    return Report(census=c, disagreement=d,
                  unread_months=months_unread(c.bulletin, date.today())), failures


def cmd_check() -> int:
    r, failures = build()
    if r is not None:
        body = issue_body(r)
        failures += check_body(r, body) + check_filing(r, issues_for(r))
        failures += check_no_observation(r, body)
    failures += check_schedule(_text(WORKFLOW))
    failures += check_watch_still_runs(_text(WATCH_WORKFLOW))
    failures += check_survives_incomplete_run(_text(WORKFLOW))
    if report(failures):
        print(f"\n{len(failures)} bulletin-report violation(s)", file=sys.stderr)
        return 1
    _census_line(r)
    return 0


def _census_line(r: Report) -> None:
    """The numbers, on every run. A guarantee that can only be watched NOT firing is one
    nobody can tell from a guard that stopped running."""
    d = r.disagreement
    print(f"{r.census.bulletin}: " + ", ".join(f"{n} {l}" for l, n in r.findings()))
    if d is None:
        print("no chapter listing has been read — the disagreement was NOT computed, which is "
              "not the same as no disagreement")
    else:
        print(f"watch: {d.moved_total()} of {d.watched} watched rule(s) have another version listed at the state; "
              f"{sum(d.withheld.values())} given by chapter; "
              f"{len(d.agreement)} agreement, {len(d.filed_not_moved)} filed and still, "
              f"{len(d.not_watched)} filed and could not check, {d.quiet} quiet")
    print(f"{len(issues_for(r))} issue(s) would be filed")


def cmd_report() -> int:
    r, failures = build()
    if report(failures):
        return 1
    planned = issues_for(r)
    _census_line(r)
    print()
    for title, body in planned:
        print(f"=== {title} ===")
        print(body)
    print("DRY RUN — nothing was filed. Pass --file-issue to file it.")
    return 0


def _gh(args) -> subprocess.CompletedProcess:
    return subprocess.run(["gh"] + args, capture_output=True, text=True)


def cmd_file_issue() -> int:
    """File the one issue, once.

    IDEMPOTENT BY TITLE. A re-run in the same month must find the issue the first run
    opened rather than opening a second: the cron can fire twice, a `workflow_dispatch`
    can follow a schedule, and a report that stacked one issue per attempt is the per-rule
    filing this design rejected, arriving by another route."""
    r, failures = build()
    if report(failures):
        return 1
    planned = issues_for(r)
    _census_line(r)
    if not planned:
        print("nothing to report — no issue filed")
        return 0
    title, body = planned[0]
    # LISTED AND COMPARED EXACTLY, not searched. GitHub's search index lags a new issue by
    # seconds to minutes and its query grammar would have to survive an em dash, an equals
    # sign and a parenthesised `bulltnRsn` -- a search that silently matched nothing would
    # file a second issue for the month, which is the per-run guarantee broken by the one
    # mechanism meant to keep it.
    found = _gh(["issue", "list", "--state", "all", "--json", "number,title",
                 "--limit", str(ISSUE_SCAN_LIMIT)])
    if found.returncode != 0:
        print(f"gh issue list failed: {found.stderr.strip()}", file=sys.stderr)
        return 1
    existing = json.loads(found.stdout or "[]")
    for issue in existing:
        if issue.get("title") == title:
            print(f"already filed as #{issue['number']} — nothing to do")
            return 0
    if len(existing) >= ISSUE_SCAN_LIMIT:
        # REFUSE RATHER THAN RISK A DUPLICATE. The scan filled its page, so an issue with
        # this title may sit past the end of it and this run cannot tell. Filing anyway
        # trades a certain duplicate for an assumed absence.
        print(f"{len(existing)} issue(s) is the whole scan window, so this run cannot "
              f"tell whether {title!r} already exists. Refusing to file — raise "
              f"ISSUE_SCAN_LIMIT.", file=sys.stderr)
        return 1
    made = _gh(["issue", "create", "--title", title, "--body", body]
               + [a for label in ISSUE_LABELS for a in ("--label", label)])
    if made.returncode != 0:
        print(f"gh issue create failed: {made.stderr.strip()}", file=sys.stderr)
        return 1
    print(made.stdout.strip())
    return 0


# ------------------------------------------------------------------------------ selftest
#
# THE PROOF THAT EVERYTHING ABOVE CAN FAIL. Synthetic fixtures except where a proof says
# otherwise -- the two that matter most are fired against the COMMITTED worklist and the
# COMMITTED workflow files, because a rule proved only against a fixture is one nobody has
# watched work on the thing it governs.

FIXTURE_BULLETIN = "August 2026 (bulltnRsn=1761)"


def _fixture_worklist(*actions, unread=(), filings=3, bulletin=FIXTURE_BULLETIN) -> dict:
    """A worklist in `check_bulletin.render_worklist()`'s shape. Each action is
    (number, action, corpus_state) or (number, action, corpus_state, renumbered_to)."""
    rules = []
    for a in actions:
        row = {"number": a[0], "action": a[1], "corpus_state": a[2]}
        if len(a) > 3:
            row["renumbered_to"] = a[3]
        rules.append(row)
    return {"bulletin": bulletin,
            "bulletin_url": f"https://secure.sos.state.or.us/oard/displayBulletin.action",
            "retrieved": "2026-08-22", "filings": filings,
            "unread_filings": [dict(u) for u in unread], "rules": rules}


def _observe(numbers, *moved, unknown=(), listed=True):
    """The watch over `numbers` after one reading: `moved` have another version listed at the state
    than the text held here, `unknown` a text whose version nobody recorded."""
    watch = oar_watch.Watch()
    watch.follow({n[:3] for n in numbers})
    for chapter in sorted({n[:3] for n in numbers}) if listed else ():
        watch.see(chapter, {n: ("2" if n in moved else "1",) for n in numbers if n[:3] == chapter},
                  "2027-01-04")
    return read_watch(watch, {n: oar_watch.Document("" if n in unknown else "1") for n in numbers}, {})


def _report_of(worklist, observation, unread_months=0) -> Report:
    c = census(worklist)
    return Report(census=c, disagreement=classify(c.named, observation),
                  unread_months=unread_months)


def _proof_the_census_is_a_faithful_count(check) -> None:
    """THE HALF NO RULE ABOUT THE REPORT'S SHAPE CAN STATE. Every rule about what the body
    looks like is satisfied by a body carrying nothing, so these are fired by taking
    information AWAY from a census that had it."""
    wl = _fixture_worklist(("999-001-0010", "amend", "held"),
                           ("999-002-0020", "adopt", MISSING_STATE))
    c = census(wl)
    check("a census with an action the reader never emits is caught",
          any(f.rule == "the-vocabulary-the-census-counts-is-the-readers" and f.site == "amend"
              for f in check_census(c, ("adopt",), check_bulletin.CORPUS_STATES)))
    check("a coverage-gap state the reader no longer writes is caught -- the filter that "
          "matches nothing and reads like a month with no gaps",
          any(f.rule == "the-vocabulary-the-census-counts-is-the-readers"
              and f.site == MISSING_STATE
              for f in check_census(c, check_bulletin.ACTIONS, ("held",))))
    # DISTINCT FROM THE RULE ABOVE: the coverage-gap value is still declared, and a row
    # arrived carrying a state nothing here has a heading for. Fired separately so the two
    # branches are not proved by one assertion that either could satisfy.
    stray = census(_fixture_worklist(("999-001-0010", "amend", "in_corpus")))
    check("a worklist row carrying a corpus state the reader never writes is caught",
          any(f.rule == "the-vocabulary-the-census-counts-is-the-readers"
              and f.site == "in_corpus"
              for f in check_census(stray, check_bulletin.ACTIONS,
                                    check_bulletin.CORPUS_STATES)))
    short = c._replace(by_action=Counter({"amend": 1}))
    check("counts that do not add up to the rows they came from are caught",
          any(f.rule == "the-census-accounts-for-every-filing" and f.site == "action"
              for f in check_census(short, check_bulletin.ACTIONS,
                                    check_bulletin.CORPUS_STATES)))
    check("...and the committed vocabularies are the ones this census counts through",
          not check_census(census(load_worklist()), check_bulletin.ACTIONS,
                           check_bulletin.CORPUS_STATES))
    check("the coverage gap is NAMED, not only counted", c.gaps == ["999-002-0020"])


def _proof_the_body_carries_what_it_counts(check) -> None:
    """A REPORT PASSES EVERY OTHER RULE HERE BY CARRYING LESS. Fired by deleting from the
    body, which is exactly what a well-meant `and 400 more` would do."""
    wl = _fixture_worklist(("999-001-0010", "amend", "held"),
                           ("999-002-0020", "adopt", MISSING_STATE),
                           ("999-003-0030", "renumber", "held",
                            check_bulletin.UNKNOWN_TARGET),
                           unread=[{"filing": "AON 12-2026", "reason": "filing-unreadable",
                                    "url": "https://records/1"}])
    r = _report_of(wl, None)
    body = issue_body(r)
    check("the committed shape of an unread filing reaches the body", "AON 12-2026" in body)
    check("a body that dropped the unread filing is caught",
          any(f.rule == "an-unread-filing-reaches-the-report"
              for f in check_body(r, body.replace("AON 12-2026", "AON 99-9999"))))
    # Two reasons, one filing; and what is said of it is true of a filing that was read too.
    twice = _report_of(_fixture_worklist(("999-001-0010", "amend", "held"), unread=[
        {"filing": "AON 12-2026", "reason": "action-line-truncated"},
        {"filing": "AON 12-2026", "reason": "effect-unclear", "rules": ["999-001-0040"]}]), None)
    check("a filing listed for two reasons is one filing, in the issue and in what files it",
          "**1 filing(s) could not be read, or leave open what is in force**" in issue_body(twice)
          and 1 in [n for label, n in twice.findings() if "leave open what is in force" in label])
    check("...and the issue names the rules it leaves open",
          "`AON 12-2026` (effect-unclear) about 999-001-0040" in issue_body(twice))
    check("the coverage-gap rule number reaches the body", "999-002-0020" in body)
    check("a body that dropped the coverage-gap rules is caught",
          any(f.rule == "a-coverage-gap-reaches-the-report" and f.site == "999-002-0020"
              for f in check_body(r, body.replace("999-002-0020", ""))))
    check("a body that put the counts above the loud case is caught",
          any(f.rule == "an-unannounced-change-is-reported-first"
              for f in check_body(r, COUNTS_HEADING + "\n" + body)))
    check("a body that dropped a section the two body-readers slice on is caught",
          any(f.rule == "an-unannounced-change-is-reported-first"
              and f.site == CALM_HEADING
              for f in check_body(r, body.replace(CALM_HEADING, "## Something else"))))
    check("...and the real body is in the declared order",
          not [f for f in check_body(r, body)
               if f.rule == "an-unannounced-change-is-reported-first"])
    check("a body over GitHub's issue limit is caught rather than truncated",
          any(f.rule == "the-run-files-one-issue"
              for f in check_body(r, "x" * (BODY_LIMIT + 1))))
    check("a renumber with no stated destination is reported and is not a repeal",
          "999-003-0030" in body and "not a repeal" in body)
    check("...and the committed worklist's own body carries all of its coverage gaps",
          not check_body(*(lambda x: (x, issue_body(x)))(build()[0])))


def _proof_one_issue_or_none(check) -> None:
    """ONE ISSUE PER RUN, AND NONE WHEN THERE IS NOTHING. Both directions, because a
    `should_file` that always says no satisfies the acceptance criterion by never
    reporting anything -- the silence corpus-toolkit#67 is about."""
    many = _fixture_worklist(*[(f"999-001-{i:04d}", "amend", "held") for i in range(40)])
    r = _report_of(many, None)
    check("40 rule actions produce exactly ONE issue", len(issues_for(r)) == 1)
    check("a run that planned an issue per rule is caught",
          any(f.rule == "the-run-files-one-issue" for f in check_filing(
              r, [(f"t{i}", "b") for i in range(40)])))
    empty = _report_of(_fixture_worklist(filings=0), None)
    check("a run with nothing filed, nothing unread and no observation has no finding",
          empty.findings() == [] and not empty.should_file())
    check("...and files no issue", issues_for(empty) == [])
    check("a run that filed an issue holding no finding is caught",
          any(f.rule == "a-run-with-nothing-to-report-files-nothing"
              for f in check_filing(empty, [("t", "b")])))
    check("a run holding findings and filing nothing is caught -- the other direction, "
          "which a always-file-nothing implementation would pass",
          any(f.rule == "a-run-with-nothing-to-report-files-nothing"
              for f in check_filing(r, [])))
    check("...and the COMMITTED worklist is a run that must file",
          build()[0].should_file() and len(issues_for(build()[0])) == 1)


def _proof_each_month_files_its_own_issue(check) -> None:
    """The watch's lists have no other way into the tracker: a worklist nobody renewed must not keep
    them out of it, month after month."""
    from datetime import date as _date
    census = _report_of(_fixture_worklist(("999-001-0010", "amend", "held")), None).census
    check("two runs in one month make the same title, and a run in the next month another one",
          issue_title(census, _date(2027, 1, 6)) == issue_title(census, _date(2027, 1, 30))
          != issue_title(census, _date(2027, 2, 6)) and "January 2027" in issue_title(census, _date(2027, 1, 6)))


def _proof_the_four_cases(check) -> None:
    """ADR 0006'S TABLE, AND THE FIFTH CASE THE TABLE DOES NOT HAVE.

    Every case is built from POSITIVE evidence in the fixture -- a rule that is watched, a
    rule that moved, a rule the bulletin named -- so no outcome here is reached by an
    absence being read as a fact."""
    # TWENTY WATCHED RULES AND TWO THAT MOVED, so the chapter is at 10% and the guard
    # is NOT what decides these cases. A four-rule fixture with three movers is 75%
    # and every per-rule outcome below would be withheld -- the guard passing the proofs
    # for the classification, which is a proof of the wrong thing.
    numbers = [f"999-001-{i:04d}" for i in range(10, 210, 10)]
    # 0010 named + moved (agreement); 0020 named + watched + still; 0030 moved + unnamed
    # (LOUD); the rest watched, still, unnamed (quiet); 888-001-0010 named + NOT watched.
    obs = _observe(numbers, "999-001-0010", "999-001-0030")
    named = {"999-001-0010", "999-001-0020", "888-001-0010"}
    d = classify(named, obs)
    check("named and moved is agreement", d.agreement == ["999-001-0010"])
    check("named and still is recorded WITHOUT alarm", d.filed_not_moved == ["999-001-0020"])
    check("moved and unnamed is the LOUD case", d.unannounced == ["999-001-0030"])
    check("silent and still is counted, not listed", d.quiet == 17)
    check("named and never watched is its own outcome, not `still`",
          d.not_watched == ["888-001-0010"]
          and "888-001-0010" not in d.filed_not_moved)
    # A FILING THAT LEAVES OPEN WHAT IS IN FORCE HAS NO ROW, AND IS AN ANNOUNCEMENT. Its rule
    # moving is not a change nobody announced.
    part = _report_of(_fixture_worklist(("999-001-0020", "amend", "held"), unread=[
        {"filing": "AON 8-2026", "reason": "effect-unclear", "rules": ["999-001-0010"]}]), obs)
    check("a rule a filing leaves open is one the Bulletin named",
          (part.disagreement.agreement, part.disagreement.unannounced)
          == (["999-001-0010"], ["999-001-0030"]))
    body = issue_body(_report_of(_fixture_worklist(*[(n, "amend", "held") for n in
                                                     sorted(named)]), obs))
    check("the loud case is reported FIRST -- before the without-alarm section",
          body.index(LOUD_HEADING) < body.index(CALM_HEADING))
    check("...and before the counts a reader would otherwise scroll past",
          body.index(LOUD_HEADING) < body.index(COUNTS_HEADING))
    # ONE MONTH'S BULLETIN CANNOT SAY THAT NOBODY ANNOUNCED IT (#434 said so of 122 rules, many
    # of them filed in the two months nobody had read).
    loud = body.split(LOUD_HEADING, 1)[1].split("\n## ", 1)[0]
    check("...and says where to look, not that nobody announced it",
          "999-001-0030" in loud and "History" in loud and "earlier filing" in loud)
    # A TEXT WHOSE VERSION NOBODY RECORDED is the quieter half of the same rule: the state
    # lists the rule, so `watched` alone would let the claim through, and the text held here
    # has been compared to nothing.
    unknown = _observe(numbers, "999-001-0010", "999-001-0030", unknown=("999-001-0020",))
    check("a rule whose text here has no recorded version is `could not check`, never "
          "`filed, not yet in force`",
          "999-001-0020" in classify(named, unknown).not_watched
          and "999-001-0020" not in classify(named, unknown).filed_not_moved)
    check("...and claiming it held still is caught",
          any(f.rule == "an-unwatched-rule-is-not-an-unchanged-one"
              and f.site == "999-001-0020"
              for f in check_disagreement(named, unknown, classify(
                  named, unknown)._replace(filed_not_moved=["999-001-0020"]))))
    check("...and it is not counted among the quiet ones either",
          classify({"999-001-0010"}, unknown).quiet == 17)
    check("an unwatched rule reported as `filed, not yet in force` is caught",
          any(f.rule == "an-unwatched-rule-is-not-an-unchanged-one"
              and f.site == "888-001-0010"
              for f in check_disagreement(named, obs, d._replace(
                  filed_not_moved=["999-001-0020", "888-001-0010"]))))
    check("a rule the Bulletin NAMED reported as one it does not name is caught",
          any(f.rule == "a-filing-with-no-movement-is-not-an-alarm"
              and f.site == "999-001-0010"
              for f in check_disagreement(named, obs,
                                          d._replace(unannounced=["999-001-0010"]))))
    check("a rule reported as moved that the watch never saw move is caught",
          any(f.rule == "an-unannounced-change-is-reported-first"
              and f.site == "999-009-9999"
              for f in check_disagreement(named, obs,
                                          d._replace(unannounced=["999-009-9999"]))))
    check("a rule that moved AND was filed against, put in the without-alarm list, is caught",
          any(f.rule == "a-filing-with-no-movement-is-not-an-alarm"
              and f.site == "999-001-0010"
              for f in check_disagreement(named, obs,
                                          d._replace(filed_not_moved=["999-001-0010"]))))
    check("...and the honest classification fires none of them",
          not check_disagreement(named, obs, d))
    # A RULE THE STATE LISTS AND THIS CORPUS DOES NOT HOLD was compared to nothing.
    watch = oar_watch.Watch()
    watch.see("999", {"999-001-0010": ("1",), "999-001-0020": ("5",)}, "2027-01-04")
    new = classify({"999-001-0020"}, read_watch(watch, {"999-001-0010": oar_watch.Document("1")}, {}))
    check("a rule filed against that this corpus does not hold is `could not check`",
          new.not_watched == ["999-001-0020"] and new.watched == 1 and not new.unannounced)
    # THE READINGS ARE UP TO FOUR WEEKS OLD, and a change since then is not in this report.
    watch = oar_watch.Watch()
    watch.follow(("997", "998", "999"))
    watch.see("999", {}, "2027-01-03")
    watch.see("998", {}, "2027-01-17")
    check("the body says from when the watch's readings are, and how many chapters it has none of",
          "read between 2027-01-03 and 2027-01-17 (1 chapter(s) not yet)"
          in issue_body(_report_of(_fixture_worklist(), read_watch(watch, {}, {}))))


def _proof_the_report_says_only_what_the_record_shows(check) -> None:
    """A listing can go back to an older version, and a reading can be four weeks old."""
    watch = oar_watch.Watch()
    watch.follow(("996", "997", "998", "999"))
    for chapter, day in (("996", "2026-12-27"), ("998", "2027-01-03"), ("999", "2027-01-17")):
        watch.see(chapter, {f"{chapter}-001-{i:04d}": ("1",) for i in range(1, 6)}, day)
    watch.see("999", {f"999-001-{i:04d}": ("2" if i == 1 else "1",) for i in range(1, 6)}, "2027-01-17")
    docs = {f"998-001-{i:04d}": oar_watch.Document("1") for i in range(1, 6)}
    docs |= {f"999-001-{i:04d}": oar_watch.Document("1" if i < 4 else "") for i in range(1, 6)}
    docs |= {n: oar_watch.Document("") for n in ("997-001-0001", "999-001-0009")}     # not read yet; on no list
    docs["996-001-0001"] = oar_watch.Document("1")     # read before the others, and nothing filed against it
    named = [(n, "amend", "held") for n in ("998-001-0001", "999-001-0002", "999-001-0005")]
    body = issue_body(_report_of(_fixture_worklist(*named), read_watch(watch, docs, {})))

    def section(heading):
        return body.split(heading, 1)[1].split("\n## ", 1)[0]
    loud, unchecked, calm = section(LOUD_HEADING), section(UNCHECKED_HEADING), section(CALM_HEADING)
    check("another version is never called a newer one: a temporary change that ran out brings back an old one",
          "newer" not in body and "another version" in loud)
    check("...the three causes are named, and how the list gets shorter",
          all(words in loud for words in ("earlier filing took effect", "temporary change ran out",
                                          "Bulletin not read yet", "nobody announced", "src/reingest_oar.py --run")))
    check("a filed rule that has not moved is said of the day its chapter was last read, not of today",
          "when their chapters were last read (2027-01-03 to 2027-01-17), the state listed the version held here"
          in calm and "within four weeks" in calm and "still" not in CALM_HEADING + calm)
    check("...and the report says of how many unnamed rules nobody knows the version, and what is unread",
          "for **1** rule(s) that the Bulletin does not name nobody knows whether the text is the version "
          "listed (\"not confirmed\"), and **1** chapter(s) have not been read yet" in unchecked)


def _proof_the_two_lists_of_the_watch(check) -> None:
    """A rule repealed or run out leaves its list, whatever the Bulletin says; a new one has no document."""
    watch = oar_watch.Watch()
    watch.follow(("999",))
    watch.see("999", {"999-001-0010": ("1",), "999-001-0020": ("1",)}, "2027-01-03")
    watch.see("999", {"999-001-0010": ("1",), "999-001-0030": ("1",)}, "2027-01-10")
    docs = {n: oar_watch.Document("1") for n in ("999-001-0010", "999-001-0020")}
    r = _report_of(_fixture_worklist(filings=0), read_watch(watch, docs, {}))
    body = issue_body(r)
    check("both are findings, with something to file though the Bulletin filed nothing",
          [n for label, n in r.findings() if "in force that no list names" in label] == [1]
          and [n for label, n in r.findings() if "no document here" in label] == [1] and len(issues_for(r)) == 1)
    own = body.split(UNLISTED_HEADING, 1)[-1].split("\n## ", 1)[0]
    check("a rule served here as in force that no list names has its own section, right after the loud one",
          "999-001-0020" in own and "ADR 0006" in own
          and body.index(LOUD_HEADING) < body.index(UNLISTED_HEADING) < body.index(UNCHECKED_HEADING))
    check("...and a suspension is among the causes it names", "repealed or suspended" in own)
    check("...and says who acts: the enricher on a repeal in the History, a person on the others",
          "`src/enrich_oar.py` applies a repeal" in own and "For the others a person decides" in own)
    missing = body.split(MISSING_HEADING, 1)[1]
    check("a rule the state lists that has no document here is named with the missing ones",
          "999-001-0030" in missing and "src/ingest_oar.py --ingest" in missing)
    check("a body that buried the list of rules no list names is caught",
          any(f.rule == "an-unannounced-change-is-reported-first"
              for f in check_body(r, body.replace(UNLISTED_HEADING + own, "") + UNLISTED_HEADING + own)))

    def month(moved, unlisted, missing):
        """Rules in chapters of 300, few of each kind in any one of them."""
        watch = oar_watch.Watch()
        chapters = [str(c) for c in range(100, 280)]
        watch.follow(chapters)
        docs, kinds = {}, ("moved", "unlisted", "missing")
        left = dict(zip(kinds, (moved, unlisted, missing)))
        for i, chapter in enumerate(chapters):
            share = {k: (left[k] + len(chapters) - 1 - i) // len(chapters) for k in kinds}
            here = {k: [f"{chapter}-{j:03d}-{n:04d}" for n in range(share[k])] for j, k in enumerate(kinds, 1)}
            still = [f"{chapter}-004-{i2:04d}" for i2 in range(80)]
            listed = {n: ("2",) for n in here["moved"]} | {n: ("1",) for n in here["missing"] + still}
            watch.see(chapter, listed, "2027-01-03")
            docs |= {n: oar_watch.Document("1") for n in here["moved"] + here["unlisted"] + still}
        r = _report_of(_fixture_worklist(filings=0), read_watch(watch, docs, {}))
        return r, issue_body(r)
    r, body = month(0, 2001, 2001)
    check("more than 2,000 names in either list are given by chapter instead",
          "100-002-0000" not in body and "100-003-0000" not in body and "100 (12)" in body
          and len(body) <= BODY_LIMIT)
    r, body = month(500, 1900, 2000)
    check("...and when the three do not fit together, the longest gives way first",
          "100-001-0000" in body and "100-002-0000" in body and "100-003-0000" not in body and len(body) <= BODY_LIMIT)
    r, body = month(1900, 1500, 1500)
    check("...the loud one too, when it is the longest", "100 (11 of " in body and "100-002-0000" in body
          and "100-003-0000" in body and len(body) <= BODY_LIMIT and not check_body(r, body))
    r, body = month(1900, 1900, 1900)
    check("three long lists that do not fit together: still one issue within GitHub's limit, every rule "
          "named or counted", len(body) <= BODY_LIMIT and not check_body(r, body)
          and "rule(s) have another version" in body and "100 (11)" in body)
    check("...and of equally long lists the loud one keeps its names longest",
          "100-001-0000" in body and "100-002-0000" not in body and "100-003-0000" in body)


def _proof_a_chapter_wide_move_is_not_per_rule_notice(check) -> None:
    """THE GUARD THAT KEEPS THE LOUD CASE HONEST, on 43,000 watched rules in 180 chapters. One
    event at the site shows only in the chapters read since, so the share is taken by chapter."""
    of = {str(c): [f"{c}-001-{i:04d}" for i in range(239)] for c in range(100, 280)}
    numbers = [n for chapter in of.values() for n in chapter]

    def month(moved):
        obs = _observe(numbers, *moved)
        r = _report_of(_fixture_worklist(), obs)
        return obs, r.disagreement, issue_body(r)

    def honest(obs, d, body):
        return not check_disagreement(set(), obs, d) and len(body) <= BODY_LIMIT

    renumbered = [n for c in range(100, 130) for n in of[str(c)]]
    obs, d, body = month(renumbered + of["150"][:3])
    check("30 chapters renumbered completely: each is given with its numbers, not one rule of them by name",
          d.withheld == {str(c): 239 for c in range(100, 130)} and "100 (239 of 239)" in body
          and not any(n in body for n in renumbered) and honest(obs, d, body))
    check("...and the few that moved elsewhere are still named",
          d.unannounced == of["150"][:3] and of["150"][2] in body)
    for event, moved in (("40 % of the rules of every chapter", [n for c in of.values() for n in c[:96]]),
                         ("43,000 rules moved", numbers)):
        obs, d, body = month(moved)
        check(f"{event}: every chapter is given with its numbers, and the issue fits",
              d.unannounced == [] and len(d.withheld) == 180 and sum(d.withheld.values()) == len(moved)
              and honest(obs, d, body))
    ordinary = [n for c in range(100, 160) for n in of[str(c)][:6]] + [of[str(c)][6] for c in range(100, 140)]
    obs, d, body = month(ordinary)
    check("an ordinary month, 400 moved rules in 60 chapters: all of them are named",
          d.unannounced == sorted(ordinary) and not d.withheld and all(n in body for n in ordinary)
          and honest(obs, d, body))

    def caught(rule, **changed):
        return any(f.rule == rule for f in check_disagreement(set(), obs, d._replace(**changed)))
    check("a moved rule that is neither named nor counted is caught",
          caught("every-moved-rule-is-named-or-counted", unannounced=d.unannounced[1:]))
    check("...and one that is both", caught("every-moved-rule-is-named-or-counted", withheld={"100": 1}))
    check("...and a chapter told both ways, though its sum is right",
          caught("every-moved-rule-is-named-or-counted", unannounced=d.unannounced[1:], withheld={"100": 1}))
    check("...and one rule named twice in the place of another of its chapter",
          caught("every-moved-rule-is-named-or-counted", unannounced=d.unannounced[:1] * 2 + d.unannounced[2:]))

    few = [f"999-001-{i:04d}" for i in range(20)]
    half, more = _observe(few, *few[:10]), _observe(few, *few[:11])
    check("half of a chapter is still named, more than half is not",
          (classify(set(), half).unannounced, classify(set(), more).withheld) == (few[:10], {"999": 11}))
    watch = oar_watch.Watch()
    watch.follow(("999",))
    watch.see("999", {n: ("2",) for n in few[:8]} | {n: ("1",) for n in few[8:10]}, "2027-01-04")
    watch.rules.update({n: oar_watch.Rule("2", "2027-01-04", "1") for n in few[:8]})
    d = classify(set(), read_watch(watch, {n: oar_watch.Document("1") for n in few}, {}))
    check("a rule on no list cannot move and does not count: 8 moved of 10 listed is more than half",
          (d.unannounced, d.withheld, d.sizes) == ([], {"999": 8}, {"999": (8, 10)}))
    check("naming them after all is caught",
          any(f.rule == "a-chapter-wide-move-is-not-per-rule-notice" for f in check_disagreement(
              set(), more, classify(set(), more)._replace(unannounced=few[:11], withheld={}))))
    obs = _observe(numbers, *[n for c in of.values() for n in c[:12]])
    d = classify(set(), obs)
    check("...and so are more than 2,000 names", any(
        f.rule == "a-chapter-wide-move-is-not-per-rule-notice" for f in check_disagreement(
            set(), obs, d._replace(unannounced=sorted(obs.moved), withheld={}))))


def _proof_no_observation_is_not_no_disagreement(check) -> None:
    """COULD NOT CHECK IS NEVER REPORTED AS IS NOT THERE, on the signal whose absence is
    hardest to see: a record nobody has read a listing into shows no rule that moved, and so
    does one whose every rule held still."""
    missing = _observe(["999-001-0010"], listed=False)
    check("a record without a reading is None, not an empty observation", missing is None)
    wl = _fixture_worklist(("999-001-0010", "amend", "held"))
    r = _report_of(wl, missing)
    body = issue_body(r)
    check("the body says the disagreement was NOT COMPUTED", NOT_COMPUTED in body)
    section = body.split(LOUD_HEADING, 1)[-1].split("\n## ", 1)[0]
    check("...and states no count of rules at all in that section",
          not A_COUNT_OF_RULES_RE.search(section))
    check("...and the run still has a finding to file", r.should_file())
    check("a body that reported a clean disagreement result from no reading is caught",
          any(f.rule == "no-observation-is-not-no-disagreement"
              for f in check_no_observation(
                  r, body.replace(NOT_COMPUTED, "None. 0 rule(s) moved unannounced."))))
    check("...and a body that simply stopped mentioning it is caught too",
          any(f.rule == "no-observation-is-not-no-disagreement"
              for f in check_no_observation(r, LOUD_HEADING)))
    still = _observe(["999-001-0010"])
    check("a reading in which nothing moved is an observation, and is not None",
          still is not None and still.moved == set() and still.known == {"999-001-0010"})


def _wf(cron=CRON, run="python3 src/bulletin_report.py --file-issue", job_if=None, step_if=None) -> str:
    """A workflow file in the committed one's shape. Real YAML, because both gates parse
    rather than scan -- a fixture that was only a string would prove nothing about the
    thing that broke them, which was a job switched off and a comment left behind."""
    return yaml.safe_dump({
        "on": {"schedule": [{"cron": cron}] if cron else [], "workflow_dispatch": None},
        "jobs": {"report": dict({"if": job_if} if job_if is not None else {},
                                steps=[dict({"if": step_if} if step_if is not None else {}, run=run)])},
    }, sort_keys=False)


def _watch_wf(cron="20 13 * * 3", run=f"python3 {WATCH_STEP}", **options) -> str:
    return _wf(cron=cron, run=run, **options)


def _proof_the_two_facts_in_workflow_files(check) -> None:
    """THE CADENCE AND THE OTHER SIGNAL, read off the files where they actually live.

    Both are fired on synthetic workflows FIRST -- a rule compared only against the
    committed file it was written from passes forever -- and then on the committed files.
    Every synthetic one is COMPLETE BUT FOR THE THING UNDER TEST, so a proof cannot pass
    because the fixture was missing something else."""
    check("a workflow with no cron at all is caught",
          any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
              for f in check_schedule(_wf(cron=None))))
    check("a workflow file that does not exist is caught, and is not a pass",
          any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
              for f in check_schedule(None)))
    check("a workflow file that does not parse is caught, and is not a pass",
          any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
              for f in check_schedule("on: [\n  unbalanced")))
    check("a DAILY cron -- not the Bulletin's cadence -- is caught",
          any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
              for f in check_schedule(_wf(cron="0 15 * * *"))))
    # THE DAY THE GUARD USED TO LET THROUGH. The first BUSINESS day is as late as the 4th
    # (1st Saturday, 2nd Sunday, 3rd a Monday holiday), and this rule passed days 2 and 3
    # while saying in its own message that they can precede publication.
    for day in (1, 2, 3):
        check(f"a monthly cron on day {day} is caught -- the Bulletin can appear as late "
              "as the 4th, and a run before it reads LAST month's",
              any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
                  for f in check_schedule(_wf(cron=f"0 15 {day} * *"))))
    check("a cron that disagrees with the cadence this module declares is caught",
          any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
              for f in check_schedule(_wf(cron="0 15 9 * *"))))
    check("a cron on a workflow that never invokes this reader is caught",
          any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
              for f in check_schedule(_wf(run="python3 src/something.py"))))
    check("...and a workflow whose ONLY step invoking it is switched off with `if: false` "
          "is caught too -- the case a substring scan of the file passed",
          any(f.rule == "the-reader-runs-on-the-bulletins-cadence"
              for f in check_schedule(_wf(step_if=False))))
    check("...and the COMMITTED workflow satisfies every one of them",
          not check_schedule(_text(WORKFLOW)))
    check("a watch that runs every week in a live step is the shape this asks for",
          not check_watch_still_runs(_watch_wf()))
    for why, text in (
            ("a watch workflow that stopped reading the listings -- the change that would leave "
             "the loud case permanently empty", _watch_wf(run="python3 src/oar_watch.py --check")),
            ("a watch JOB switched off with `if: false`", _watch_wf(job_if=False)),
            ("a watch STEP switched off with `if: false`", _watch_wf(step_if=False)),
            ("a watch workflow with its cron removed", _watch_wf(cron=None)),
            ("a watch that runs once a month", _watch_wf(cron="20 13 5 * *")),
            ("a missing watch workflow", None),
            ("a watch workflow that does not parse", "on: [\n  unbalanced")):
        check(f"{why} is caught, and is not a pass",
              any(f.rule == "the-watch-still-runs" for f in check_watch_still_runs(text)))
    check("...and the COMMITTED watch still reads the listings every week, in a live step",
          not check_watch_still_runs(_text(WATCH_WORKFLOW)))


def _report_wf(report_if="always()",
               file_if="always() && (github.event_name == 'schedule' || inputs.file_issue)") -> str:
    """A `report` job in the committed workflow's shape, carrying the `if:` attributes `_wf()`
    does not model -- COMPLETE BUT FOR THE THING UNDER TEST, same discipline as `_wf()` itself.
    Defaults match what the FIXED workflow declares, so every keyword argument is one knob away
    from the passing shape."""
    steps = [dict({"if": report_if} if report_if is not None else {},
                  **{"name": "What the report would say", "run": "python3 src/bulletin_report.py"}),
             dict({"if": file_if} if file_if is not None else {},
                  **{"name": "File the one issue this run has to file",
                     "run": "python3 src/bulletin_report.py --file-issue"})]
    return yaml.safe_dump({"on": {"schedule": [{"cron": CRON}], "workflow_dispatch": None},
                           "jobs": {"report": {"steps": steps}}}, sort_keys=False)


def _proof_a_non_completing_run_still_files_its_report(check) -> None:
    """#420: the first run of this workflow was cancelled at a long step, and every step after
    it -- including the one that files the issue -- was skipped."""
    check("a job whose two reporting steps are willing to run after a failure passes",
          not check_survives_incomplete_run(_report_wf()))
    check("a report step left at the default `if:` is caught -- an earlier failure "
          "skips it, which is the step #420 found silent",
          any(f.rule == "a-non-completing-run-still-files-its-report"
              for f in check_survives_incomplete_run(_report_wf(report_if=None))))
    check("a filing step that kept its dry-run gate but dropped `always()` is caught the "
          "same way",
          any(f.rule == "a-non-completing-run-still-files-its-report"
              for f in check_survives_incomplete_run(_report_wf(
                  file_if="github.event_name == 'schedule' || inputs.file_issue"))))
    check("a workflow with no `report` job at all is caught, and is not a pass",
          any(f.rule == "a-non-completing-run-still-files-its-report"
              for f in check_survives_incomplete_run(
                  yaml.safe_dump({"on": {"schedule": [{"cron": CRON}]}, "jobs": {}}))))
    check("a workflow file that does not parse is caught, and is not a pass",
          any(f.rule == "a-non-completing-run-still-files-its-report"
              for f in check_survives_incomplete_run("on: [\n  unbalanced")))
    check("...and the COMMITTED workflow satisfies every one of them",
          not check_survives_incomplete_run(_text(WORKFLOW)))


def _proof_a_month_nobody_read_is_a_finding(check) -> None:
    """THE PREMISE OF THE SERIES, and the way this module would have quietly failed it.

    `bulletin_report.py` reads the COMMITTED worklist and nothing on a cron writes a new
    one, so without this the September run rebuilds August's report, matches August's issue
    title and exits 0 having filed nothing -- a green run for a month nobody read, which is
    indistinguishable from a month with nothing in it."""
    from datetime import date as _date
    check("a worklist read in its own month is not behind",
          months_unread("August 2026 (bulltnRsn=1761)", _date(2026, 8, 31)) == 0)
    check("a worklist two months old counts both",
          months_unread("August 2026 (bulltnRsn=1761)", _date(2026, 10, 2)) == 2)
    check("a bulletin line nothing can read is not counted as fresh OR as stale here -- "
          "`check_bulletin.py --check` owns that failure",
          months_unread("not a bulletin", _date(2026, 10, 2)) == 0)
    wl = _fixture_worklist(("999-001-0010", "amend", "held"))
    stale = _report_of(wl, None, unread_months=2)
    check("an unread month is a FINDING, so the run has something to file",
          any("NOBODY HAS READ" in label for label, _ in stale.findings())
          and stale.should_file())
    check("...and it says nothing against what the watch read since",
          "NOTHING about the months since" not in issue_body(stale) and "filed" in issue_body(stale).split("> ")[1])
    check("...and it is the FIRST thing the issue says, above the loud case",
          issue_body(stale).index("NOBODY HAS READ") < issue_body(stale).index(LOUD_HEADING))
    check("...while a run whose month WAS read says nothing of the kind",
          not any("NOBODY HAS READ" in label
                  for label, _ in _report_of(wl, None).findings()))
    # A MONTH NOBODY READ AND NOTHING ELSE TO SAY still files, which is the whole point.
    empty = _report_of(_fixture_worklist(filings=0), None, unread_months=1)
    check("an empty worklist that is a month behind still files an issue",
          empty.should_file() and len(issues_for(empty)) == 1)


def _proof_the_notice_must_be_readable(check) -> None:
    """A gate that dies instead of naming its rule is what #226 exists to close."""
    saved = legal_status.WORKLIST
    try:
        legal_status.WORKLIST = REPO_ROOT / "_meta/no-such-worklist.yml"
        r, failures = build()
        check("an unreadable worklist names its rule instead of raising",
              r is None and any(f.rule == "the-notice-is-readable" for f in failures))
    finally:
        legal_status.WORKLIST = saved
    check("...and the committed worklist reads", isinstance(load_worklist(), dict))
    saved_record = globals()["RECORD"]
    try:
        globals()["RECORD"] = REPO_ROOT / "_meta/no-such-watch.tsv"
        r, failures = build()
        check("an unreadable record of the watch names its rule instead of raising, and the "
              "report says that nothing was compared",
              any(f.rule == "the-watchs-record-is-readable" for f in failures)
              and r.disagreement is None)
    finally:
        globals()["RECORD"] = saved_record
    check("...and the committed record reads",
          not any(f.rule == "the-watchs-record-is-readable" for f in build()[1]))


def orphaned_proofs(source) -> set:
    """Proof functions defined in this module that `selftest()` never calls.

    A proof nobody runs is indistinguishable from one that passes, and it is worse than no
    proof at all: the file reads as though the rule were watched."""
    tree = ast.parse(source)
    defined = {n.name for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef) and n.name.startswith("_proof_")}
    body = next((n for n in ast.walk(tree)
                 if isinstance(n, ast.FunctionDef) and n.name == "selftest"), None)
    called = {n.func.id for n in ast.walk(body) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Name)} if body else set()
    return defined - called


def selftest() -> int:
    check = Checks()
    _proof_the_census_is_a_faithful_count(check)
    _proof_the_body_carries_what_it_counts(check)
    _proof_one_issue_or_none(check)
    _proof_each_month_files_its_own_issue(check)
    _proof_the_four_cases(check)
    _proof_the_report_says_only_what_the_record_shows(check)
    _proof_the_two_lists_of_the_watch(check)
    _proof_a_chapter_wide_move_is_not_per_rule_notice(check)
    _proof_no_observation_is_not_no_disagreement(check)
    _proof_the_two_facts_in_workflow_files(check)
    _proof_a_non_completing_run_still_files_its_report(check)
    _proof_a_month_nobody_read_is_a_finding(check)
    _proof_the_notice_must_be_readable(check)
    check("every rule this module can report is declared",
          legal_status.emitted_rules(Path(__file__).read_text()) == set(CHECK_RULES))
    check("...and every declared rule was watched firing, not merely listed",
          set(CHECK_RULES) <= _FIRED)
    # AND EVERY PROOF IS ACTUALLY RUN. The two rules above compare the CHECK_RULES table
    # with the Failures this module emits, and neither can see a proof that was written and
    # never called -- which is how `_proof_a_month_nobody_read_is_a_finding` sat in this
    # file, fully written, contributing nothing, while the selftest reported OK. It could
    # not: `months_unread()` produces a FINDING rather than a Failure, so no rule name goes
    # missing when its proof stops running. Read out of this module's own syntax tree,
    # like `emitted_rules`.
    source = Path(__file__).read_text()
    check("a proof written in this file and never called is caught",
          orphaned_proofs(source.replace(
              "    _proof_a_month_nobody_read_is_a_finding(check)\n", ""))
          == {"_proof_a_month_nobody_read_is_a_finding"})
    check("...and every proof written in this file is one `selftest()` calls",
          orphaned_proofs(source) == set())
    return check.report(
        f"{len(CHECK_RULES)} rule(s) declared, every one both emitted by this module and "
        "watched firing here -- selftest")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    # THE OUTWARD-ACTING FLAG, AND IT IS NOT THE DEFAULT. Every command a person types by
    # hand prints the report and files nothing; only a caller that asked for it in so many
    # words reaches the tracker.
    ap.add_argument("--file-issue", action="store_true",
                    help="file the one issue this run has to file (needs `gh`)")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.check:
        return cmd_check()
    if a.file_issue:
        return cmd_file_issue()
    return cmd_report()


if __name__ == "__main__":
    raise SystemExit(main())
