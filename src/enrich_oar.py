#!/usr/bin/env python3
"""Enrich OAR rule frontmatter from the structured lines OARD prints inside every
rule's own verbatim text — pure mechanical parsing of already-committed content,
no new fetches, no fabrication (HC-1: anything that doesn't parse cleanly is left
null rather than guessed).

  python3 src/enrich_oar.py            # enrich every rules/**/oar-*.md in place
  python3 src/enrich_oar.py --check    # CI: fail if any rule's frontmatter says what its own
                                       # body's lines said on no day since its text was taken
  python3 src/enrich_oar.py oar-125-010-0005   # one rule (testing)

What gets filled, and from where (all inside the committed '## Full text'):
  legal_authority       <- "Statutory/Other Authority:" line (verbatim citations,
                           split on ','/'&'; bare section numbers re-prefixed with
                           the family of the preceding token, e.g. "ORS 279.015 &
                           279.055" -> ["ORS 279.015", "ORS 279.055"]; ranges kept
                           as printed)
  statutes_implemented  <- "Statutes/Other Implemented:" line, same parsing
  effective_date        <- the effective date of the History filing in force when the
                           text was taken (`retrieved`): the first one printed that had
                           taken effect and had not ended ("effective 05/01/2026" |
                           "cert. ef. 12-28-06" | "f. & ef. 11-3-83"; 2-digit years
                           pivot at 30). The state prints a filing before it takes effect.
                           Where the filing in force today repeals the rule, its date.
                           `_in_force()` names where the first one printed is not the one.
  source_version        <- that filing's id + date (e.g. "DAS 2-2026, effective
                           2026-05-01")
  relationships.supersedes <- "renumbered from NNN-NNN-NNNN" in that filing, recorded as
                           the citation string "OAR <old>"
  status, suspension    <- what the filing in force today says (see `legal_status.py`)
  agency                <- rule's chapter -> _meta/catalog/agencies.yml org (keyed
                           by oar_chapter; sub-units get their own slug)
  issuing_body          <- that org's OAR NAME (`oar_name`), the name the rules index
                           gives the body — an OAR-derived join, from an OAR chapter to
                           the body that holds it, so it matches on the OAR name and not
                           on `name`, which ADR 0003 promotes to the statutory name

Used by ingest_oar.py at document-creation time too, so future imports are born
enriched; this script's file-rewrite mode exists for backfilling and for the CI
drift check."""
import re
import sys
from collections import namedtuple
from datetime import date, timedelta
from itertools import takewhile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import yaml

from oar_ids import is_version_id, plain_id
from legal_status import (DATE_RE, FORCE_FIELD_KEYS, TEMP_RULE_MAX_DAYS, bulletin_status_by_rule, force_fields,
                          history_force, history_line, parse_date, resolve, retrieved_as_of, rule_number)
from repo_lib import REPO_ROOT, Checks, content_files, parse_frontmatter

AUTH_RE = re.compile(r"Statutory/Other Authority:\s*(.*?)\s*(?=Statutes/Other Implemented:|History:|$)", re.S)
IMPL_RE = re.compile(r"Statutes/Other Implemented:\s*(.*?)\s*(?=Statutory/Other Authority:|History:|$)", re.S)
# one History action: "DAS 2-2026, ..." / "OSCIO 1-2024, ..." / "GS 7-1983, ..."
# a number without a year counts only at the head of a History, as what the rule was reverted to
ACTION_ID_RE = re.compile(r"([A-Z]{2,8} \d+-\d{4}(?:\(Temp\))?|(?<=^Reverted to )[A-Z]{2,8} \d+)")
EFF_LONG_RE = re.compile(r"effective (\d{2}/\d{2}/\d{4})")
EFF_SHORT_RE = re.compile(r"\bef\.?\s*(\d{1,2}-\d{1,2}-\d{2,4})")       # the state drops the second period
# the day a temporary filing ends: only where it directly follows the filing's own effective date
ENDS_RE = re.compile(r"\s*(?:through|thru)\s*(\d{2}/\d{2}/\d{4}|\d{1,2}-\d{1,2}-\d{2,4})")
RENUM_RE = re.compile(r"renumbered from (\d{3}-\d{3}-\d{4})")
REPEAL_RE = re.compile(r"\brepeal", re.I)
# after it the same printed line goes on with another filing
SAME_LINE_RE = re.compile(r"[;,]\s*$")
# the words the state prints in FRONT of a filing number; they belong to that filing
LEAD_RE = re.compile(r"(?:(?:\d{3}-\d{3}-\d{4}\(Temp\) |Temp(?:orary)? )?repealed by "
                     r"|(?:Temp(?:orary)? )?suspended by |Reverted to )(?:[A-Z]+-)?$", re.I)
REPEAL_FILED_RE = re.compile(r",\s*repeal filed")
# RCW is Washington's code. It appears in the Gorge Commission's rules alongside ORS and
# survived the bug only because it does not start with a digit; naming it explicitly
# makes that correctness deliberate rather than accidental, and lets a bare section
# following it inherit RCW instead of the list's opening family.
CITE_FAMILY_RE = re.compile(
    r"^(ORS|OAR|OL|USC|CFR|RCW|Or Laws|Oregon Laws|Ch\.?|Chapter|Sec\.?|Section)\b", re.I)
# A year-led session-law or bill citation ("2013 HB 2633", "2010 OL Ch. 30") starts with a
# digit like a bare continuation number would, but is a citation in its own right — never
# ORS-prefixed, and doesn't change what family a later bare digit continues.
SESSION_OR_BILL_RE = re.compile(r"^\d{4}\s+(OL|Oregon Laws|c\.|HB|SB)\b", re.I)
# A bare "42 CFR 441.505" / "45 USC 1234" starts with a digit too, but is its own family.
# THE PERIODS MATTER. This first accepted only unpunctuated "CFR"/"USC", so the form
# Oregon actually publishes — "16 U.S.C. § 544c(b)" — fell through to the bare-digit
# rule below and inherited the list's leading "ORS", producing "ORS 16 U.S.C. § 544c(b)"
# on 272 documents. Oregon Revised Statutes and the United States Code are different
# bodies of law; that citation cannot exist. It came from OAR chapter 350, the Columbia
# River Gorge Commission, whose rules cite Oregon, Washington and federal law in one
# list precisely because the compact is bi-state.
CFR_USC_BARE_RE = re.compile(r"^\d+(\.\d+)?\s+(C\.?\s?F\.?\s?R|U\.?\s?S\.?\s?C)\.?(?=\s|$|\W)", re.I)
# A bare parenthetical ("(4)", "(1)(yy)") split off by the '&'/',' splitter is a subsection
# continuation of the PREVIOUS citation, not a new one.
CONTINUATION_RE = re.compile(r"^\(")


def parse_citation_list(text: str) -> list:
    """'ORS 184.340, 278.405 & 655.520' -> ['ORS 184.340','ORS 278.405','ORS 655.520'].
    Ranges ('ORS 655.505 - 655.555') and non-standard cites kept as printed.

    Splitting a compound citation on ','/'&' can strand fragments that aren't citations on
    their own: a bare subsection continuation ('& (4)'), a session-law/bill year+id that
    happens to start with a digit ('2013 HB 2633'), or a bare CFR/USC cite. Each is handled
    below rather than falling through to the bare-digit ORS/OAR re-prefix rule, which would
    otherwise fabricate a citation family the source text never asserted (e.g. 'ORS 723' for
    what the source actually means as 'Ch. 723', or 'ORS 2013 HB 2633')."""
    text = re.sub(r"\s+", " ", text).strip().rstrip(".,;")
    if not text:
        return []
    # protect range hyphens with spaces around them from being treated as separators
    # COMPOUND NAME — NOT-A-REGISTRY-NAME: the string split here is a compound CITATION
    # ('ORS 184.340, 278.405 & 655.520'), not a body's name.
    parts = re.split(r",|\s&\s", text)
    out, family = [], None
    for p in parts:
        p = p.strip().rstrip(".,;")
        if not p:
            continue
        if CONTINUATION_RE.match(p) and out:
            out[-1] = f"{out[-1]} & {p}"
            continue
        m = CITE_FAMILY_RE.match(p)
        if m:
            # "Ch"/"Sec" match without their optional period (a word boundary sits right
            # after the letters, before "."), so normalize for a consistent later prefix
            family = m.group(1).rstrip(".")
            if family in ("Ch", "Sec"):
                family += "."
            out.append(p)
        elif SESSION_OR_BILL_RE.match(p) or CFR_USC_BARE_RE.match(p):
            out.append(p)  # own family; doesn't inherit or set `family`
        elif re.match(r"^\d", p) and family:
            out.append(f"{family} {p}")
        else:
            out.append(p)  # keep verbatim ("Chapter 690 Oregon Laws 1983", etc.)
    # merge an "OL <year>" immediately followed by "Ch./Chapter <n>" into one citation
    # (the source usually means "chapter N, Oregon Laws <year>" split across '&'/',')
    merged = []
    for p in out:
        if (merged and re.match(r"^(OL|Oregon Laws)\s+\d{4}$", merged[-1], re.I)
                and re.match(r"^(Ch\.?|Chapter)\s+\d", p, re.I)):
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged


def _iso(printed: str) -> str:
    """"05/01/2026" or "6-1-01" (2-digit years pivot at 30) -> ISO."""
    day = parse_date(re.split("[-/]", printed))
    return day and day.isoformat()


def _span(action_text: str) -> tuple:
    """(effective, ends) of one History action's text, ISO, None where it prints none, and the
    length of the action's own words: they stop at its last date."""
    m = EFF_LONG_RE.search(action_text) or EFF_SHORT_RE.search(action_text)
    if not m:
        return None, None, len(action_text)
    ends = ENDS_RE.match(action_text, m.end())
    return _iso(m.group(1)), _iso(ends.group(1)) if ends else None, (ends or m).end()


Filing = namedtuple("Filing", "number text start effective ends length repeals")


def _filings(hist: str) -> list:
    """The filings a History line lists, in the order the state prints them. `start` is where
    the words in front of the number begin."""
    found = []
    for m in ACTION_ID_RE.finditer(hist):
        if hist[:m.start()].endswith("suspends temporary "):
            continue        # named inside another filing: no filing of its own
        lead = LEAD_RE.search(hist, max(0, m.start() - 40), m.start())
        found.append((lead.start() if lead else m.start(), m, lead.group() if lead else ""))
    out = []
    for i, (start, m, lead) in enumerate(found):
        text = hist[m.start():found[i + 1][0] if i + 1 < len(found) else len(hist)]
        # "Temp repealed by" ends a temporary version and repeals nothing
        repeals = (lead.lower().startswith("repealed by")
                   or bool(REPEAL_FILED_RE.match(text, len(m.group()))))
        effective, ends, length = _span(text)
        if effective and not ends and m.group(1).endswith("(Temp)"):    # ORS 183.335: 180 days at most
            ends = (date.fromisoformat(effective) + timedelta(days=TEMP_RULE_MAX_DAYS)).isoformat()
        out.append(Filing(m.group(1), text, start, effective, ends, length, repeals))
    return out


def _in_force(filings: list, on: str):
    """The first filing printed that has not ended before `on`. Among the records the state took over
    in 2017 there are two places where the newest does not come first: a filing of today's form below
    an older one, and a printed line of its own, oldest first, parted by ";" or ","."""
    def holds(f):
        return on <= (f.ends or on)
    at = next((i for i, f in enumerate(filings) if holds(f)), 0)
    f, below = filings[at], filings[at + 1:]
    if not f.effective or EFF_LONG_RE.search(f.text):
        return f        # without its date nobody can tell which way its line runs
    newer = list(takewhile(lambda g: EFF_LONG_RE.search(g.text), below))
    after = below[len(newer):][:1]      # older than the first one, or here begins another record's History
    if newer and all((g.effective or "") < f.effective for g in after):
        return next(filter(holds, newer), f)
    last = f
    for g in below:
        if not SAME_LINE_RE.search(last.text) or (g.effective or f.effective) < f.effective:
            break
        last, f = g, g if holds(g) and g.effective else f
    return f


def parse_history(hist: str, day=None):
    """(action_id, effective_iso, renumbered_from, repealed) of the filing in force on `day`:
    the first one printed that has taken effect by then and has not ended before it. A filing
    without a readable date counts as in force. By position and not by the latest date, because
    the state's order is the better witness; `_in_force()` names the two places where it is not.
    Without a `day`, and where none qualifies, the first one printed."""
    hist = (_without_later(hist, day) if day else "").strip() or hist
    filings = _filings(hist)
    if not filings:
        renum = RENUM_RE.search(hist)
        return (None, _span(hist)[0], renum.group(1) if renum else None,
                bool(REPEAL_RE.search(hist)))
    on = day.isoformat() if day else None
    f = _in_force(filings, on) if on else filings[0]
    renum = RENUM_RE.search(f.text)
    return (f.number, f.effective, renum.group(1) if renum else None, f.repeals)


def _without(history: str, gone) -> str:
    """The History without the filings `gone` holds of. What else the state prints around them
    stays: a sunset, an entry without a year in its number."""
    for f in reversed(_filings(history)):
        if gone(f):
            own = history.index(f.number, f.start) + f.length
            history = history[:f.start] + history[own:].lstrip()
    return history


def _without_later(history: str, day) -> str:
    """The History without the filings that take effect after `day`. The state prints a filing
    from the day it is made."""
    on = day.isoformat()
    return _without(history, lambda f: (f.effective or on) > on)


def _without_ended_suspensions(history: str, day) -> str:
    """The History without the suspensions that ended before `day`. A suspension has no text: one
    taken while it ran is the text of the filing before it."""
    on = day.isoformat()
    return _without(history, lambda f: (f.ends or on) < on
                    and f.text.startswith(f"{f.number}, temporary suspend filed"))


def derive(body: str, doc_id: str, registry_by_chapter: dict, bulletin_status=None,
           existing_status=None, today=None, taken=None) -> dict:
    """All derivable frontmatter values for one rule, from its own body text.

    `taken` is the day the text was taken (default: `today`). The status is that of the filing
    in force today; the date, version and renumbering are those of the filing in force when
    the text was taken -- except where today's is a repeal, which dates every repealed rule.

    `bulletin_status` is the legal status the Oregon Bulletin set for this rule, off the OAR
    catalog's `legal_status` key, or None where it has said nothing. It is a PARAMETER and
    not a lookup here because this function is called once per document by `main()` and once
    per rule by `ingest_oar`, and the catalog is read once by each of them rather than
    once per rule document.

    `existing_status` is what the document already says, and it is what a rule with NO
    `History:` line falls back to: a rule OARD serves may print none, and for those this
    function has read no history rather than having read one that is not a repeal. The two
    are different states and only one of them licenses restamping the field."""
    d = {}
    m = AUTH_RE.search(body)
    d["legal_authority"] = parse_citation_list(m.group(1)) if m else []
    m = IMPL_RE.search(body)
    d["statutes_implemented"] = parse_citation_list(m.group(1)) if m else []
    line = history_line(body)
    action_id = eff = renum = None
    # None, not False: a rule whose text prints no History line is one this function has not
    # read a history for, which `legal_status.resolve()` distinguishes from a history read
    # and found not to be a repeal.
    repealed = history = None
    today = today or date.today()
    if line is not None:
        now = parse_history(line, today)
        repealed = now[3]
        action_id, eff, renum, _ = now if repealed else parse_history(
            _without_ended_suspensions(line, today), taken or today)
        history = _without_later(line, today)     # what has not begun is not recorded
    d["effective_date"] = eff
    d["source_version"] = (f"{action_id}, effective {eff}" if action_id and eff
                           else action_id)
    d["renumbered_from"] = renum
    # #439 (review S1): an OLDER record of a rule (a versioned document carrying `superseded`)
    # prints the newer record's whole History, so the newest action is not its own filing. Its
    # date is unknown -- null, as the repo records an unknown -- and no action is stamped.
    d["shared_history"] = bool(is_version_id(doc_id) and existing_status == "superseded")
    if d["shared_history"]:
        d["effective_date"] = None
        d["source_version"] = (f"the page prints the History of the rule's newer record "
                               f"({plain_id(rule_number(doc_id))}); this record's own filing "
                               f"is not printed")
    # THE ENRICHER NO LONGER DECIDES THE LEGAL STATUS, and this line is why the gate in
    # `legal_status.py` exists. It used to read `"repealed" if repealed else "current"`,
    # which made this module a second writer of a claim about Oregon law AND its enforcer:
    # `expected_mismatch` compares the field, so once the Bulletin records a repeal against
    # a rule whose OARD History line does not print one yet, the old line would have
    # restamped the document `current` and this module's nightly `--check` would have failed
    # the build for the Bulletin being right. What it knows -- whether the filing
    # in force today is a repeal -- is now handed to the one writer, which weighs it against what the
    # Bulletin filed (ADR 0006).
    # #441: what the rule's own History says beyond a repeal -- a passed sunset, an unlifted
    # suspension that is the newest begun -- is read by `legal_status.history_force()` and handed to the
    # one writer; the fields that record it are `legal_status.force_fields()`'s.
    force = history_force(history, today)
    d["status"] = resolve(bulletin=bulletin_status, history_repealed=repealed,
                          existing=existing_status, history_sunset=force.sunset,
                          older_record=is_version_id(doc_id))
    d["force"] = force_fields(d["status"], force, bulletin=bulletin_status,
                              history_repealed=repealed)
    ch = doc_id.split("-")[1]
    org = registry_by_chapter.get(ch)
    if org is None:
        raise SystemExit(f"{doc_id}: chapter {ch} not in the agency registry — run "
                         "catalog_agencies.py --refresh first")
    d["agency"] = org["slug"]
    # NAME READER — JOIN (OAR-derived). THE MOST CONSEQUENTIAL NAME READ IN THIS REPOSITORY:
    # it stamps a registry string into every rule document's frontmatter. The document says
    # who issued the rule, the rule reached this body through its OAR chapter, and the name
    # every one of those documents carries today is the rules index's title — so the field
    # read here is `oar_name` (CONTEXT.md, *OAR name*: "the string OAR-derived joins must
    # match"). Reading `name` instead would leave newly enriched documents carrying a
    # statutory issuing body while every existing one carries the OAR title, with nothing
    # reporting the split; `expected_mismatch` below now compares the field, so a split that
    # does happen is reported by --check rather than discovered later.
    if not org.get("oar_name"):
        raise SystemExit(f"{doc_id}: registry row {org.get('slug')!r} carries no oar_name — "
                         "the issuing body cannot be stamped from a name no row states; run "
                         "catalog_agencies.py --check")
    d["issuing_body"] = org["oar_name"]
    return d


def load_registry_by_chapter():
    cat = yaml.safe_load((REPO_ROOT / "_meta/catalog/agencies.yml").read_text())
    return {o["oar_chapter"]: o for o in cat["organizations"] if o.get("oar_chapter")}


def _yaml_list_block(key: str, values: list) -> str:
    if not values:
        return f"{key}: []"
    return f"{key}:\n" + "\n".join(f'  - "{v}"' for v in values)


def apply(path: Path, d: dict) -> bool:
    """Rewrite one rule file's frontmatter to match the derived values (targeted
    line edits, preserving the file's formatting). Returns True if changed."""
    text = orig = path.read_text()

    text = re.sub(r"^legal_authority:(?:\s*\[\]|(?:\n  (?:-|\[\]).*)+)",
                  _yaml_list_block("legal_authority", d["legal_authority"]),
                  text, count=1, flags=re.M)
    if "statutes_implemented:" in text:
        text = re.sub(r"^statutes_implemented:(?:\s*\[\]|(?:\n  (?:-|\[\]).*)+)",
                      _yaml_list_block("statutes_implemented", d["statutes_implemented"]),
                      text, count=1, flags=re.M)
    elif d["statutes_implemented"]:
        text = re.sub(r"(^legal_authority:(?:\s*\[\]|(?:\n  .*)+))",
                      r"\1\n" + _yaml_list_block("statutes_implemented",
                                                 d["statutes_implemented"]),
                      text, count=1, flags=re.M)
    if d["effective_date"]:
        text = re.sub(r'^effective_date: .*$', f'effective_date: "{d["effective_date"]}"',
                      text, count=1, flags=re.M)
    elif d.get("shared_history"):
        text = re.sub(r'^effective_date: .*$', 'effective_date: null', text, count=1, flags=re.M)
    if d["source_version"]:
        text = re.sub(r'^source_version: .*$', f'source_version: "{d["source_version"]}"',
                      text, count=1, flags=re.M)
    text = re.sub(r'^agency: .*$', f'agency: {d["agency"]}', text, count=1, flags=re.M)
    text = re.sub(r'^issuing_body: .*$', f'issuing_body: "{d["issuing_body"]}"',
                  text, count=1, flags=re.M)
    # LEGAL STATUS - READER: stamps the value `derive()` was given by the one writer. This
    # is the strongest write in the repository -- it replaces whatever a document already
    # said, across every file -- and it names no status of its own.
    text = re.sub(r'^status: .*$', f'status: {d["status"]}', text, count=1, flags=re.M)
    # LEGAL STATUS - READER: the History-derived force fields (#441) sit directly after the
    # status line they explain; stale ones are dropped so a lapsed suspension leaves no trace.
    text = re.sub(r'^(?:%s): .*\n' % "|".join(FORCE_FIELD_KEYS), "", text, flags=re.M)
    text = re.sub(r'^(status: .*\n)', lambda mm: mm.group(1) + "".join(
        f'{k}: "{d["force"][k]}"\n' for k in FORCE_FIELD_KEYS if k in d["force"]),
        text, count=1, flags=re.M)
    if d["renumbered_from"]:
        sup = f'OAR {d["renumbered_from"]}'
        if f'"{sup}"' not in text:
            text = re.sub(r'^  supersedes: \[\]$', f'  supersedes:\n    - "{sup}"',
                          text, count=1, flags=re.M)
    if text != orig:
        path.write_text(text)
        return True
    return False


def days_to_check(body: str, taken, today) -> list:
    """The days on which `--check` asks whether a document says what its own History said: the
    day its text was `taken`, each later day up to today on which a date printed in
    the History begins or has just passed, and today.

    A document is right when one of them agrees: the calendar moving on after a commit must
    not turn the nightly red with nothing changed, and the write path, which writes what holds
    on the day it runs, must not write what `--check` refuses."""
    printed = {parse_date(t) for t in DATE_RE.findall(history_line(body) or "")}
    printed.discard(None)           # a date no calendar has
    later = {day for d in printed for day in (d, d + timedelta(days=1)) if taken < day <= today}
    return [taken, *sorted(later | {today})]


def expected_mismatch(fm: dict, d: dict) -> list:
    """Field names where current frontmatter differs from the derived values."""
    bad = []
    if (fm.get("legal_authority") or []) != d["legal_authority"]:
        bad.append("legal_authority")
    if (fm.get("statutes_implemented") or []) != d["statutes_implemented"]:
        bad.append("statutes_implemented")
    if d["effective_date"] and str(fm.get("effective_date") or "") != d["effective_date"]:
        bad.append("effective_date")
    if d.get("shared_history") and fm.get("effective_date") is not None:
        bad.append("effective_date")      # an older record has no date of its own to state
    if d["source_version"] and fm.get("source_version") != d["source_version"]:
        bad.append("source_version")
    if fm.get("agency") != d["agency"]:
        bad.append("agency")
    # THE ISSUING BODY, COMPARED RATHER THAN ASSUMED. This field was written by `apply()`
    # and checked by nothing, so a document whose issuing body had drifted from the registry
    # read exactly like one that agreed with it. It matters now because ADR 0003 splits the
    # two names apart: `name` becomes the statutory name while `oar_name` keeps the string
    # every document holds, and the only way "nothing changed" is a measurement
    # rather than an assumption is if the disagreement is reported. Measured across the
    # whole corpus when this comparison landed: 0 of 36,953 documents disagree.
    if fm.get("issuing_body") != d["issuing_body"]:
        bad.append("issuing_body")
    if fm.get("status") != d["status"]:
        bad.append("status")
    for k in FORCE_FIELD_KEYS:
        if (str(fm[k]) if fm.get(k) is not None else None) != d["force"].get(k):
            bad.append(k)
    return bad


# ------------------------------------------------------------------------------ selftest
#
# THE PROOF THAT THE ENRICHER STAMPS THE OAR NAME, and the reason it is a synthetic fixture
# rather than a row from the committed registry: `name` and `oar_name` hold the same bytes
# on 187 of the 190 rows today (#279, re-measured for #281 — differing only on the three
# whose established statutory name is not the rules index's title, #168), so a fixture
# taken from committed data passes whichever field the code reads. The fixture below is
# FAULT-INJECTED in the sense ADR 0003 makes real — `name` already moved to the statutory
# already moved to the statutory name, `oar_name` left where the rules index put it — which
# is the only state in which the two readings can be told apart.


def _fixture_registry_by_chapter():
    """One chapter, with the two names holding what ADR 0003 makes them hold. The statutory
    name here is the one ORS 184.305 gives the department; the OAR name is what the rules
    index prints as chapter 125's title (CONTEXT.md, *Statutory name* / *OAR name*)."""
    return {"125": {"slug": "department-of-administrative-services",
                    "name": "Oregon Department of Administrative Services",
                    "oar_name": "Department of Administrative Services"}}


_FIXTURE_BODY = """## Full text

Some rule text.

Statutory/Other Authority: ORS 184.340
Statutes/Other Implemented: ORS 279A.050
History: DAS 2-2026, effective 05/01/2026
"""


# Real History lines (cut after the filings that matter), and the days as literals.
_H_461_125_0830 = ("SSP 19-2026, amend filed 03/19/2026, effective 04/01/2026 Temp repealed by SSP 36-2015, "
                   "f. 12-23-15, cert. ef. 1-1-16 SSP 29-2015(Temp), f. & cert. ef. 10-1-15 thru 3-28-16 ")
_H_411_340_0135 = ("Repealed by APD 15-2016, f. 6-28-16, cert. ef. 6-29-16 APD 44-2014, f. 12-26-14, "
                   "cert. ef. 12-28-14 ")


_H_141_085_0745 = ("DSL 3-2026, repeal filed 05/26/2026, effective 05/03/2027 DSL 1-2011, f. & cert. ef. 3-1-11 "
                   "DSL 8-2009, f. 12-15-09, cert. ef. 1-1-10 ")
_H_101_020_0066 = ("PEBB 9-2018, temporary amend filed 08/22/2018, effective 08/22/2018 through 02/17/2019 "
                   "PEBB 2-2017, f. & cert. ef. 8-17-17 ")
_H_411_057_0100 = ("APD 18-2026, temporary suspends temporary APD 13-2026, filed 07/01/2026, effective 07/01/2026 "
                   "through 12/27/2026 APD 13-2026, temporary amend filed 06/23/2026, effective 07/01/2026 "
                   "through 12/27/2026 APD 24-2020, amend filed 06/20/2020, effective 06/24/2020 ")
_H_340_045_0005 = ("DEQ 15-2017, amend filed 10/31/2017, effective 11/01/2017 DEQ 113, f. & ef. 5-10-76 "
                   "DEQ 53(Temp), f. & ef. 6-21-73 thru 10-18-73 ")
_H_735_162 = ("MV 8-1981, f. & ef. 7-1-81, Renumbered from 735-061-{} MV 46, f. 9-10-71, ef. 10-1-71 "
              "Repealed by DMV 1-2004, f. & cert. ef. 1-15-04 DMV 3-1999, f. & cert. ef. 9-3-99 ")
# the state prints this one's old, repealed record of the same number after the one in force
_H_735_162_0000 = _H_735_162.format("0010")


def _selftest_filings(check) -> None:
    check("a filing that has not taken effect by the day is not in force",
          parse_history(_H_141_085_0745, date(2026, 7, 19)) == ("DSL 1-2011", "2011-03-01", None, False)
          and parse_history(_H_141_085_0745, date(2027, 5, 3))[::3] == ("DSL 3-2026", True))
    check("a temporary filing holds on its last day and not after it",
          parse_history(_H_101_020_0066, date(2019, 2, 17))[0] == "PEBB 9-2018"
          and parse_history(_H_101_020_0066, date(2019, 2, 18))[0] == "PEBB 2-2017")
    check("a number named inside another filing is no filing of its own",
          parse_history(_H_411_057_0100, date(2026, 7, 19))[:2] == ("APD 18-2026", "2026-07-01")
          and parse_history(_H_411_057_0100, date(2026, 12, 28))[0] == "APD 24-2020")
    check("an older entry without a year in its number lends the filing before it no end",
          parse_history("DEQ 1-2026, temporary amend filed 01/05/2026, effective 01/05/2026 through 07/03/2026 "
                        + _H_340_045_0005, date(2026, 12, 24))[0] == "DEQ 15-2017")
    check("the order printed decides, not the latest date: a repeal printed further down is another record's",
          parse_history(_H_735_162_0000, date(2026, 12, 24)) == ("MV 8-1981", "1981-07-01", None, False))
    check("a filing without a readable date counts as in force",
          parse_history("DOJ 4-2001, f. DOJ 2-1992, f. & cert. ef. 3-2-92", date(2026, 1, 1))[0] == "DOJ 4-2001")
    check("where no filing qualifies the first one printed answers",
          parse_history(_H_141_085_0745.split(" DSL 1-2011")[0], date(2026, 1, 1))[0] == "DSL 3-2026")
    check("`cert. ef` and `ef` without the second period are dates",
          parse_history("DOJ 4-2001, f. & cert. ef 6-1-01 ")[1] == "2001-06-01"
          and parse_history("PH 6-2013, f. & cert. ef 2-4-13 ")[1] == "2013-02-04"
          and parse_history("AD 1-1980, f. 1-2-80, ef 2-4-80 ")[1] == "1980-02-04")

    check("`Temp repealed by` in front of an older filing is not the newer filing's word",
          parse_history(_H_461_125_0830) == ("SSP 19-2026", "2026-04-01", None, False))
    older = "DOJ 3-1998, f. & cert. ef. 4-1-98 JD 5-1997(Temp), f. & cert. ef. 10-17-97 "
    for words in ("Repealed by ", "Suspended by ", "Temp repealed by ", "Temporary repealed by ",
                  "Temporary Suspended by ", "137-045-0020(Temp) repealed by ", "Reverted to ",
                  "Suspended by SOS-", "Reverted to SOS-"):
        check(f"`{words}` goes with the filing after it, and only `Repealed by` repeals",
              _without_later(words + "DOJ 1-2027, temporary amend filed 01/05/2027, effective 02/01/2027 through "
                            "07/30/2027 " + words + older, date(2027, 1, 10)) == words + older
              and parse_history(words + older)[3] is (words == "Repealed by "))
    temporary = "SSP 29-2015(Temp), f. & cert. ef. 10-1-15 thru 3-28-16 SSP 8-2013, f. & cert. ef. 4-1-13 "
    check("`thru` ends a filing as `through` does",
          [parse_history(temporary, date(2016, 3, d))[0] for d in (28, 29)] == ["SSP 29-2015(Temp)", "SSP 8-2013"])
    now = date(2026, 12, 24)
    ended = "REV 40-2024, temporary amend filed 07/01/2024, effective 07/01/2024 through 08/01/2024 "
    newer = ended + "REV 34-2024, repeal filed 06/25/2024, effective 06/25/2024 "
    own = "REV 1-2010, f. & cert. ef. 7-1-10 REV 2-2001, f. & cert. ef. 1-1-01 "
    other = "REV 9-2017, f. & cert. ef. 7-1-17 "
    check("a filing of today's form right below an older one is the one in force, but not where another record begins",
          [parse_history("REV 26-2016, f. 8-29-16, cert. ef. 9-1-16 " + below, now)[0::3]
           for below in (newer + own, newer + other, own + own + newer)]
          == [("REV 34-2024", True), ("REV 26-2016", False), ("REV 26-2016", False)])
    line = ("FCS 13-2011(Temp), f. & cert. ef. 12-15-11 thru 6-12-12 FCS 9-2008, f. 10-15-08, cert. ef. 10-16-08, "
            "FCS 6-2009(Temp), f. 8-21-09 thru 2-17-10; Administrative correction 3-18-10; FCS 6-2010, f. & cert. ef. "
            "6-4-10; FCS 8-2010(Temp), f. & cert. ef. 7-1-10 thru 12-27-10{} FCS 11-2011, f. & cert. ef. 7-1-11 ")
    check("in a line of older filings, oldest first, the last one that holds counts, and not the line after it",
          [parse_history(line.format(end), now)[0] for end in ("", ";")] == ["FCS 6-2010", "FCS 11-2011"])
    check("...but not in a line that runs on to an older one",
          parse_history("PEBB 1-2013, f. & cert. ef. 9-24-13 Renumbered from 101-020-0070, PEBB 7-2010, f. 12-10-10, "
                        "cert. ef. 1-1-11 ", now)[0] == "PEBB 1-2013")
    check("a temporary filing printed without an end ends after 180 days",
          [parse_history("FWC 47-1995(Temp), f. & cert. ef. 6-5-95 FWC 2-1987, f. & ef. 1-23-87 ", date(1995, 12, d))[0]
           for d in (2, 3)] == ["FWC 47-1995(Temp)", "FWC 2-1987"])
    check("where every filing has ended the first one printed counts",
          parse_history(ended.replace("REV 40", "REV 41") + ended, now)[0] == "REV 41-2024")
    reverted = ("Reverted to DVA 45, f. & ef. 12-1-75 Suspended by DVA 11-2013(Temp), f. & cert. ef. 11-15-13 thru "
                "1-19-14 DVA 45, f. & ef. 12-1-75 DVA 22-1957, f. 11-15-57, ef. 11-14-57 ")
    check("the filing a rule was reverted to is one, also without a year in its number",
          parse_history(reverted, date(2026, 7, 19)) == ("DVA 45", "1975-12-01", None, False))
    further = ("DEQ 106, f. & ef. 12-29-75 Reverted to DEQ 7, f. 3-31-70, ef. 4-25-70 DEQ 95(Temp), f. & ef. 8-27-75 "
               "thru 12-24-75 DEQ 7, f. 3-31-70, ef. 4-25-70 ")
    check("...but only where the History begins with it: further down it would date a newer rule by the older one",
          parse_history(further, date(2026, 7, 19))[1] == "1975-12-29")
    two = ("LB 2-2027, repeal filed 01/06/2027, effective 03/01/2027 "
           "LB 1-2027, amend filed 01/05/2027, effective 02/01/2027 ")
    check("two filings that wait are both left out", _without_later(two + older, date(2027, 1, 10)) == older)
    waiting = "LB 1-2027, repeal filed 01/05/2027, effective 02/01/2027 LB 6, f. & ef. 9-17-64 "
    check("a repeal that waits leaves a rule in force whose old entries carry no year in their number",
          parse_history(waiting, date(2027, 1, 31)) == (None, "1964-09-17", None, False)
          and parse_history(waiting, date(2027, 2, 1)) == ("LB 1-2027", "2027-02-01", None, True))
    undated = ("FCS 6-2009(Temp), f. 8-21-09 thru 2-17-10; FCS 6-2010, f. & cert. ef. 6-4-10 ",
               "MV 8-1981, Renumbered from 735-061-0010, MV 46-1971, f. 9-10-71, ef. 10-1-71 ",
               "OSHA 4-1998, f. 8-28-98; WCD 5-1977, f. 4-20-77 ",
               "PAR 3-1991, f. & ef. 2-31-91 PAR 1-1988, f. & ef. 5-1-88 ")      # a date no calendar has
    check("a first filing without a readable date is the one in force, whatever its line goes on to say",
          [parse_history(line, date(2026, 12, 25))[:2] for line in undated]
          == [("FCS 6-2009(Temp)", None), ("MV 8-1981", None), ("OSHA 4-1998", None), ("PAR 3-1991", None)])
    check("`Repealed by` in front of the first filing repeals the rule",
          parse_history(_H_411_340_0135)[3] is True)


_H_437 = ("Repealed by OSHA 4-1998, f. 8-28-98, cert. ef. 10-1-98 WCD 5-1977, f. 4-20-77, cert. ef. 6-1-77 "
          "WCB{} 3-1976, f. 3-1-76, cert. ef. 3-15-76 ")
# the status each of these rules has on 24 December 2026, from its own History
_STATUS_BY_RULE = {
    "141-085-0745": ("current", _H_141_085_0745),
    "461-125-0830": ("current", _H_461_125_0830),
    "603-024-0584": ("current", "AD 630-1960, f. 1-19-60, Renumbered from 603-024-0634 Repealed by AD 630, "
                                "f. 1-19-60 AD 474, f. 9-2-54, ef. 8-1-54 "),
    "735-162-0000": ("current", _H_735_162_0000),
    "735-162-0020": ("current", _H_735_162.format("0020")),
    "735-162-0050": ("current", _H_735_162.format("0040")),
    "740-100-0200": ("current", "Renumbered from 860-065-0090, MCT 3-1996, f. & cert. ef. 3-14-96 Renumbered from "
                                "860-035-0090, PUC 156, f. 8-6-73, ef. 8-15-73 (Order No. 73-507) Repealed by "
                                "PUC 3-2004, f. & cert. ef. 1-15-04 PUC 12-1999, f. & cert. ef. 11-18-99 "),
    "411-340-0135": ("repealed", _H_411_340_0135),
    "437-081-0879": ("repealed", _H_437.format(" (Safety)")),
    "437-081-0985": ("repealed", _H_437.format("")),
    "635-004-0420": ("repealed", "Repealed by DFW 77-2015, f. & cert. ef. 6-29-15 Suspended by DFW 47-2015(Temp), "
                                 "f. 5-21-15, cert. ef. 5-27-15 thru 11-22-15 DFW 75-2012, f. 6-28-12, "
                                 "cert. ef. 7-1-12 "),
}
# repealed, and dated by the repeal although their text was taken before it took effect
_REPEALS_SINCE_TAKEN = {
    "414-470-0075": (date(2026, 7, 19), "DELC 10-2026", "2026-08-01",
                     "DELC 10-2026, repeal filed 06/29/2026, effective 08/01/2026 ELD 5-2020, adopt filed "
                     "01/30/2020, effective 01/30/2020 "),
    "851-031-0065": (date(2026, 8, 28), "BN 4-2026", "2026-09-01",
                     "BN 4-2026, repeal filed 08/21/2026, effective 09/01/2026 BN 6-2021, adopt filed "
                     "06/21/2021, effective 07/01/2021 "),
    "859-200-0148": (date(2026, 8, 28), "PSRB 2-2026", "2026-09-15",
                     "PSRB 2-2026, repeal filed 08/26/2026, effective 09/15/2026 PSRB 1-2026, adopt filed "
                     "06/30/2026, effective 07/01/2026 "),
}
_H_333_610_0090 = ("PH 27-2026, temporary suspend filed 06/25/2026, effective 06/25/2026 through 12/21/2026 "
                   "HD 13-1994, f. & cert. ef. 4-22-94 ")


def _body(history: str) -> str:
    return f"## Full text\n\nText.\n\nHistory: {history}\n"


def _selftest_dates_and_status(check, reg) -> None:
    def rule(history, today, taken=None, existing=None):
        return derive(_body(history), "oar-125-010-0005", reg, existing_status=existing,
                      today=today, taken=taken)

    today, taken = date(2026, 12, 24), date(2026, 7, 19)
    for number, (status, history) in _STATUS_BY_RULE.items():
        check(f"{number} is {status}", rule(history, today, taken)["status"] == status)
    check("a repeal that has not taken effect yet leaves the rule in force, whatever the document says",
          rule(_H_141_085_0745, today, taken, existing="repealed")["status"] == "current")
    d = rule(_H_141_085_0745, date(2027, 5, 3), taken)
    check("one that has taken effect since the text was taken repeals it, and dates it",
          d["status"] == "repealed" and d["source_version"] == "DSL 3-2026, effective 2027-05-03")
    for number, (day, by, effective, history) in _REPEALS_SINCE_TAKEN.items():
        d = rule(history, today, day)
        check(f"{number} stays repealed and dated by its repeal",
              (d["status"], d["source_version"]) == ("repealed", f"{by}, effective {effective}"))
    d = rule("DSL 2-2026, amend filed 05/04/2026, effective 07/01/2027 DSL 6-2020, minor correction filed "
             "05/12/2020, effective 05/12/2020 ", today, taken)
    check("a filing printed before it takes effect does not date the text above it",
          (d["effective_date"], d["source_version"]) == ("2020-05-12", "DSL 6-2020, effective 2020-05-12"))
    check("a temporary filing that had ended when the text was taken does not date it",
          rule(_H_101_020_0066, today, taken)["effective_date"] == "2017-08-17")
    check("...and dates a text taken while it ran, although it has ended since",
          rule(_H_101_020_0066, today, date(2018, 9, 1))["source_version"] == "PEBB 9-2018, effective 2018-08-22")
    retrieved, _, _, through, history = _ENDED_SUSPENSIONS["309-035-0275"]
    taken, last = date.fromisoformat(retrieved), date.fromisoformat(through)
    check("on its last day a suspension has not ended: it still dates the text taken while it ran",
          [rule(history, day, taken)["source_version"] for day in (last, last + timedelta(days=1))]
          == ["BHS 14-2026, effective 2026-06-01", "BHS 4-2025, effective 2025-03-01"])
    renumbered = ("DMAP 1-2027, amend filed 01/05/2027, effective 02/01/2027 DMAP 40-2023, renumbered from "
                  "410-180-0380, filed 05/04/2023, effective 05/04/2023 ")
    check("`renumbered_from` comes from the filing that dates the text, and from no other",
          rule(renumbered, date(2027, 3, 1), date(2027, 1, 10))["renumbered_from"] == "410-180-0380"
          and rule(renumbered, date(2027, 3, 1))["renumbered_from"] is None)
    check("without `taken` the text is today's",
          rule(_H_141_085_0745, today)["effective_date"] == "2011-03-01")
    own = derive("## Full text\n\nHistory: Has a history of this.\n\nHistory: OSHA 5-2018, amend filed 11/29/2018, "
                 "effective 12/17/2018 \n", "oar-125-010-0005", reg, today=today)
    check("a line of the rule's own text that begins with `History:` is not the History",
          own["source_version"] == "OSHA 5-2018, effective 2018-12-17")
    check("a suspension that has not begun is not recorded",
          rule(_H_333_610_0090, date(2026, 6, 24))["force"] == {}
          and rule(_H_333_610_0090, date(2026, 6, 25))["force"]["suspended_by"] == "PH 27-2026")
    sunset = "Sunset on 05/08/2023 OASC 1-2001, f. & cert. ef. 2-15-01 "
    check("a filing that waits in front of a sunset does not lift it",
          rule("OASC 1-2027, amend filed 01/05/2027, effective 02/01/2027 " + sunset, date(2027, 1, 10))["force"]
          == {"repeal_basis": "sunset 2023-05-08 (History)"})


# rules whose temporary suspension has ended: (retrieved, filing, effective, through, History)
_DMV = ("DMV 10-2026, temporary suspend filed 03/13/2026, effective 04/11/2026 through 10/07/2026 DMV 9-2026, "
        "temporary suspend filed 03/12/2026, effective 03/16/2026 through 04/10/2026 DMV 24-2020, adopt filed "
        "06/25/2020, effective 07/06/2020 ")
_ENDED_SUSPENSIONS = {
    "309-035-0275": ("2026-08-28", "BHS 14-2026", "2026-06-01", "2026-11-25",
                     "BHS 14-2026, temporary suspend filed 06/01/2026, effective 06/01/2026 through 11/25/2026 "
                     "BHS 4-2025, adopt filed 02/28/2025, effective 03/01/2025 "),
    "333-610-0090": ("2026-07-19", "PH 27-2026", "2026-06-25", "2026-12-21", _H_333_610_0090),
    "735-063-0265": ("2026-07-19", "DMV 10-2026", "2026-04-11", "2026-10-07", _DMV),
}


def _document(number, retrieved, filing, effective, status="current", suspended_through=None):
    """Frontmatter values for a rule document that says this."""
    suspension = (f'suspended_by: "{filing[0]}"\nsuspended_effective: "{filing[1]}"\n'
                  f'suspended_through: "{suspended_through}"\n') if suspended_through else ""
    return (f'---\nid: oar-{number}\nlegal_authority: []\nagency: x\nissuing_body: "Y"\n'
            f'effective_date: "{effective[1]}"\nsource_version: "{effective[0]}, effective {effective[1]}"\n'
            f'status: {status}\n{suspension}retrieved: "{retrieved}"\n---\n\n')


def _selftest_check_and_write(check) -> None:
    # LEGAL STATUS - NOT-A-RULE: made-up documents in a temporary folder
    import contextlib
    import io
    import tempfile
    from unittest import mock

    registry = {c: {"slug": "x", "oar_name": "Y"} for c in ("141", "309", "333", "409", "735")}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def run(day, *args, bulletin=None):
            """What `main()` prints and whether it passed, over the documents in the folder."""
            out = io.StringIO()
            with mock.patch.multiple(sys.modules[__name__], REPO_ROOT=root,
                                     content_files=lambda: sorted(root.glob("oar-*.md")),
                                     load_registry_by_chapter=lambda: registry,
                                     bulletin_status_by_rule=lambda: bulletin or {}), \
                    mock.patch.object(sys, "argv", ["enrich_oar.py", *args]), contextlib.redirect_stdout(out):
                try:
                    main(today=day)
                except SystemExit:
                    return False, out.getvalue()
            return True, out.getvalue()

        def one(number, history, *says, **kw):
            for p in root.glob("oar-*.md"):
                p.unlink()
            (root / f"oar-{number}.md").write_text(_document(number, *says, **kw) + _body(history))

        today = date(2026, 12, 24)
        check("--check asks about today also where the History prints no date of it",
              days_to_check(_body("DOJ 1-2020"), date(2026, 7, 19), today) == [date(2026, 7, 19), today])
        texts = {"309-035-0275": "BHS 4-2025, effective 2025-03-01", "333-610-0090": "HD 13-1994, effective 1994-04-22",
                 "735-063-0265": "DMV 24-2020, effective 2020-07-06"}
        for number, (retrieved, by, effective, through, history) in _ENDED_SUSPENSIONS.items():
            filing = (by, effective)
            one(number, history, retrieved, filing, filing, suspended_through=through)
            check(f"{number}: --check accepts what its History said when the text was taken",
                  run(today, "--check")[0])
            check(f"{number}: no status is named where only another field changes", "STATUS" not in run(today)[1])
            check(f"{number}: the ended suspension is cleared and --check still passes, later too",
                  "suspended_" not in (root / f"oar-{number}.md").read_text()
                  and run(today, "--check")[0] and run(date(2027, 6, 1), "--check")[0])
            check(f"{number}: ...and the text is dated by the filing before the suspension, which has no text",
                  f'source_version: "{texts[number]}"' in (root / f"oar-{number}.md").read_text())

        before, repeal = ("DSL 1-2011", "2011-03-01"), ("DSL 3-2026", "2027-05-03")
        one("141-085-0745", _H_141_085_0745, "2026-07-19", repeal, repeal, status="repealed")
        ok, said = run(today, "--check")
        check("--check refuses a repeal that no day since the text was taken gives",
              not ok and "status" in said)
        check("...and accepts it once it has taken effect", run(date(2027, 6, 1), "--check")[0])
        one("141-085-0745", _H_141_085_0745, "2026-07-19", before, before)
        check("a document from before a repeal stays right without a commit",
              run(date(2027, 6, 1), "--check")[0])
        said = run(date(2027, 6, 1))[1]
        check("the write path names a rule whose status it changes, with the filing",
              "STATUS  oar-141-085-0745: current -> repealed (DSL 3-2026, effective 2027-05-03)" in said)
        text = (root / "oar-141-085-0745.md").read_text()
        check("...while the write path writes what holds that day, which --check then accepts",
              "status: repealed" in text and 'source_version: "DSL 3-2026, effective 2027-05-03"' in text
              and run(date(2027, 6, 1), "--check")[0])

        one("141-085-0745", _H_141_085_0745, "2026-07-19", before, before)
        check("...and where the Bulletin decides the status it says so, not the filing that dates the text",
              "current -> superseded (filed in the Bulletin)"  # LEGAL STATUS - NOT-A-RULE: made-up document
              in run(today, bulletin={"141-085-0745": resolve(bulletin="superseded")})[1])

        one("141-085-0745-v260963", _H_141_085_0745, "2026-07-19", before, before)
        check("...also for one of the versioned documents of a number",
              "current -> superseded (filed in the Bulletin)"  # LEGAL STATUS - NOT-A-RULE: made-up document
              in run(today, bulletin={"141-085-0745": resolve(bulletin="superseded")})[1])

        ended = ("OHP 5-2025", "2025-11-26")
        one("409-039-0010", "OHP 5-2025, temporary amend filed 11/26/2025, effective 11/26/2025 through 12/31/2025 "
            "OHP 4-2025, amend filed 11/26/2025, effective 11/26/2025 ", "2026-08-28", ended, ended)
        ok, said = run(today, "--check")
        check("--check refuses a version that no day gives, although the date agrees",
              not ok and "source_version" in said)

        older, newer = ("HD 13-1994", "1994-04-22"), ("PH 27-2026", "2026-06-25")
        one("333-610-0090", _H_333_610_0090, "2026-06-01", newer, older, suspended_through="2026-12-21")
        check("--check accepts what held on a day between the taking of the text and today",
              run(date(2027, 1, 1), "--check")[0])
        one("333-610-0090", "PH 1-2027, repeal filed 12/01/2026, effective 01/10/2027 " + _H_333_610_0090
            + "HD 1-1987, f. 2-31-87, ef. 3-1-87 ", "2026-07-19", older, older)
        check("--check accepts what held from the day after an end until the next filing, past a date no calendar has",
              run(date(2027, 2, 1), "--check")[0])


def selftest() -> int:
    check = Checks()
    _selftest_filings(check)
    reg = _fixture_registry_by_chapter()
    _selftest_dates_and_status(check, reg)
    _selftest_check_and_write(check)
    d = derive(_FIXTURE_BODY, "oar-125-010-0005", reg)
    # THE FIELD THE DOCUMENT CARRIES. `issuing_body` is stamped into every rule document,
    # and the rules index's title is what every one of them holds today — so the enricher
    # reads the field that holds that string and keeps holding it after ADR 0003 promotes
    # `name`. Both halves are asserted: reading `name` would pass an equality test against
    # the OAR name on every committed row, and only the inequality catches it.
    check("issuing_body is the OAR name", d["issuing_body"] == reg["125"]["oar_name"])
    check("issuing_body is not the statutory name", d["issuing_body"] != reg["125"]["name"])
    check("agency is the slug", d["agency"] == reg["125"]["slug"])

    # THE DRIFT --check REPORTS. A document whose `issuing_body` disagrees with the registry
    # is the split this ticket exists to make visible: after ADR 0003 promotes `name`, a
    # re-enrichment that quietly restamped every document would be indistinguishable from
    # one that changed nothing unless the comparison is made and printed.
    fm_ok = {"issuing_body": reg["125"]["oar_name"], "agency": reg["125"]["slug"],
             "legal_authority": d["legal_authority"],
             "statutes_implemented": d["statutes_implemented"],
             "effective_date": d["effective_date"], "status": d["status"]}
    check("a document holding the OAR name is not drift",
          "issuing_body" not in expected_mismatch(fm_ok, d))
    check("a document holding the statutory name is drift",
          "issuing_body" in expected_mismatch(dict(fm_ok, issuing_body=reg["125"]["name"]), d))

    # A ROW WITH NO OAR NAME. `catalog_agencies.py --check` requires one on every row, so
    # this state should be unreachable — and if it is ever reached, the enricher must say so
    # rather than stamp a name no source states. Refused loudly, in the same form as a
    # chapter the registry does not carry.
    try:
        derive(_FIXTURE_BODY, "oar-125-010-0005",
               {"125": {"slug": "das", "name": "Oregon Department of Administrative Services"}})
        check("a registry row with no oar_name is refused", False)
    except SystemExit as e:
        check("a registry row with no oar_name is refused", "oar_name" in str(e))

    # #441: THE RULE'S OWN HISTORY SAYS IT SUNSET, OR IS SUSPENDED. The bodies are shaped like
    # committed documents (oar-808-005-0010; oar-165-002-0010) and `today` is injected.
    today = date(2026, 10, 7)
    sunset_body = ("## Full text\n\nText.\n\nHistory: Sunset on 09-28-2017 LCB 1-2000, f. & "
                   "cert. ef. 2-1-00 LCB 2-1988, f. 1-26-88, cert. ef. 2-1-88\n")
    ds = derive(sunset_body, "oar-125-010-0005", reg, today=today)
    check("a passed sunset in the rule's own History makes it repealed, basis recorded",
          ds["status"] == "repealed"
          and ds["force"] == {"repeal_basis": "sunset 2017-09-28 (History)"})
    check("the Bulletin stays authoritative: its status wins and the History records nothing",
          derive(sunset_body, "oar-125-010-0005", reg, "superseded", today=today)["status"]
          == "superseded"
          and derive(sunset_body, "oar-125-010-0005", reg, "superseded",
                     today=today)["force"] == {})
    # #444: an OWN-record sunset then a plain amendment is NOT active, a sunset then a permanent
    # adopt filed after it IS active, a sunset in a predecessor number's record is ignored, and
    # the Bulletin still wins. CONSTRUCTED bodies: the amend and adopt actions are verbatim from
    # oar-436-060-0018 and oar-603-076-0018, but the Histories joined from them are typed here,
    # not mirrored text; the bracketed body is CUT from oar-436-060-0018.
    amended_body = ("## Full text\n\nText.\n\nHistory: WCD 7-2020, amend filed 03/13/2020, "
                    "effective 04/01/2020 WCD 6-2016, f. 11-28-16, cert. ef. 1-1-17 Sunset on "
                    "09-28-2017 \n")
    da = derive(amended_body, "oar-125-010-0005", reg, existing_status="current", today=today)
    check("a sunset then an amendment, with the document already `current`, is repealed",
          da["status"] == "repealed"
          and da["force"] == {"repeal_basis": "sunset 2017-09-28 (History)"})
    bracket_body = ("## Full text\n\nText.\n\nHistory: WCD 5-2025, amend filed 12/23/2025, "
                    "effective 01/01/2026 WCD 2-2004, f. 2-19-04, cert. ef. 2-29-04, Renumbered "
                    "from 436-030-0045 Sunset on 09-28-2017 [WCD 5-1990(Temp), f. 6-18-90, cert. "
                    "ef. 7-1-90; Renumbered to 436-060-0018 by WCD 2-2004, f. 2-19-04 cert. ef. "
                    "2-29-04]\n")
    db = derive(bracket_body, "oar-125-010-0005", reg, existing_status="current", today=today)
    check("a sunset in a predecessor's bracketed record leaves a `current` rule current",
          db["status"] == "current" and db["force"] == {})
    readopt_body = ("## Full text\n\nText.\n\nHistory: DOA 18-2023, adopt filed 04/28/2023, "
                    "effective 05/01/2023 Sunset on 09-28-2017 LCB 1-2000, f. & cert. ef. 2-1-00\n")
    dr = derive(readopt_body, "oar-125-010-0005", reg, existing_status="current", today=today)
    check("a sunset then a permanent adopt filed after it is not repealed by the sunset",
          dr["status"] == "current" and dr["force"] == {})
    check("...and the Bulletin still wins over a re-adoption",
          derive(readopt_body, "oar-125-010-0005", reg, "repealed", today=today)["status"]
          == "repealed")
    susp_body = ("## Full text\n\nText.\n\nHistory: ELECT 14-2026, temporary suspend filed "
                 "07/01/2026, effective 07/01/2026 through 12/27/2026 ELECT 20-2009, f. & "
                 "cert. ef. 12-31-09\n")
    dp = derive(susp_body, "oar-125-010-0005", reg, today=today)
    check("an unlifted newest-action suspension stays current and is recorded",
          dp["status"] == "current" and dp["force"] == {
              "suspended_by": "ELECT 14-2026", "suspended_effective": "2026-07-01",
              "suspended_through": "2026-12-27"})
    check("the same History after its through date is plain current, nothing recorded",
          derive(susp_body, "oar-125-010-0005", reg, today=date(2027, 1, 1))["force"] == {})
    fm_s = dict(fm_ok, legal_authority=[], statutes_implemented=[],
                effective_date=dp["effective_date"], status="current", suspended_by="ELECT 14-2026",
                suspended_effective="2026-07-01", suspended_through="2026-12-27",
                source_version=dp["source_version"])
    check("a document holding the derived suspension is not drift",
          expected_mismatch(fm_s, dp) == [])
    check("a document missing the suspension is drift",
          "suspended_by" in expected_mismatch(dict(fm_s, suspended_by=None), dp))
    check("a document still carrying a suspension that no longer holds is drift",
          "suspended_by" in expected_mismatch(fm_s, derive(
              susp_body, "oar-125-010-0005", reg, today=date(2027, 1, 1))))
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "oar-125-010-0005.md"
        head = ("---\nid: oar-125-010-0005\nlegal_authority: []\nagency: x\n"
                'issuing_body: "y"\nstatus: current\nsupersedes: null\n---\n\n')
        f.write_text(head + susp_body)
        apply(f, dp)
        once = f.read_text()
        check("apply writes the suspension beside the status",
              'status: current\nsuspended_by: "ELECT 14-2026"\n' in once
              and 'suspended_through: "2026-12-27"' in once)
        apply(f, dp)
        check("...and is idempotent", f.read_text() == once)
        apply(f, derive(susp_body, "oar-125-010-0005", reg, today=date(2027, 1, 1)))
        check("...and removes the fields when the suspension no longer holds",
              "suspended_" not in f.read_text())
        f.write_text(head + sunset_body)
        apply(f, ds)
        check("apply writes status repealed and the basis",
              "status: repealed\nrepeal_basis: \"sunset 2017-09-28 (History)\"\n" in f.read_text())

    return check.report()


def main(today=None):
    today = today or date.today()
    if "--selftest" in sys.argv:
        return selftest()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    check = "--check" in sys.argv
    registry = load_registry_by_chapter()
    # Read once, for every rule. Empty until #229 records the first filed repeal;
    # `legal_status.py --check` is what prints the count so a zero stays visible.
    bulletin = bulletin_status_by_rule()

    targets = []
    for p in content_files():
        if p.stem.startswith("oar-") and (not args or p.stem in args):
            targets.append(p)

    changed = drift = 0
    for p in targets:
        fm, body = parse_frontmatter(p)
        taken = retrieved_as_of(fm.get("retrieved"))

        def derived(day):
            return derive(body, fm["id"], registry, bulletin.get(rule_number(fm["id"])),
                          fm.get("status"), today=day, taken=taken)

        if check:
            for day in days_to_check(body, taken, today):
                bad = expected_mismatch(fm, derived(day))
                if not bad:
                    break
            if bad:         # as of today, the last day asked: what running the script would change
                print(f"DRIFT  {p.relative_to(REPO_ROOT)}: {', '.join(bad)}")
                drift += 1
        elif apply(p, (now := derived(today))):
            changed += 1
            if now["status"] != fm.get("status"):       # a claim about force reaches a person (ADR 0006)
                filed = bulletin.get(rule_number(fm["id"])) == now["status"]
                why = "filed in the Bulletin" if filed else now["source_version"]
                print(f"STATUS  {p.stem}: {fm.get('status')} -> {now['status']} ({why})")
    if check:
        if drift:
            print(f"FAILED: {drift} rule(s) drifted from their own body's structured "
                  "lines — run: python3 src/enrich_oar.py")
            sys.exit(1)
        print(f"OK: {len(targets)} rule(s) match their own structured lines.")
    else:
        print(f"enriched {changed} of {len(targets)} rule file(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
