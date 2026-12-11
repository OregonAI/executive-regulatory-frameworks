#!/usr/bin/env python3
"""Enrich OAR rule frontmatter from the structured lines OARD prints inside every
rule's own verbatim text — pure mechanical parsing of already-committed content,
no new fetches, no fabrication (HC-1: anything that doesn't parse cleanly is left
null rather than guessed).

  python3 src/enrich_oar.py            # enrich every rules/**/oar-*.md in place
  python3 src/enrich_oar.py --check    # CI: fail if any rule's frontmatter drifts
                                       # from what its own body's lines say
  python3 src/enrich_oar.py oar-125-010-0005   # one rule (testing)

What gets filled, and from where (all inside the committed '## Full text'):
  legal_authority       <- "Statutory/Other Authority:" line (verbatim citations,
                           split on ','/'&'; bare section numbers re-prefixed with
                           the family of the preceding token, e.g. "ORS 279.015 &
                           279.055" -> ["ORS 279.015", "ORS 279.055"]; ranges kept
                           as printed)
  statutes_implemented  <- "Statutes/Other Implemented:" line, same parsing
  effective_date        <- the FIRST (newest) History action's effective date
                           ("effective 05/01/2026" | "cert. ef. 12-28-06" |
                           "f. & ef. 11-3-83"; 2-digit years pivot at 30)
  source_version        <- newest History action id + its date (e.g. "DAS 2-2026,
                           effective 05/01/2026")
  relationships.supersedes <- "renumbered from NNN-NNN-NNNN" in the newest action,
                           recorded as the citation string "OAR <old>"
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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import yaml

from oar_ids import is_version_id, plain_id
from legal_status import (FORCE_FIELD_KEYS, bulletin_status_by_rule, force_fields,
                          history_force, resolve, retrieved_as_of, rule_number)
from repo_lib import REPO_ROOT, Checks, content_files, parse_frontmatter

AUTH_RE = re.compile(r"Statutory/Other Authority:\s*(.*?)\s*(?=Statutes/Other Implemented:|History:|$)", re.S)
IMPL_RE = re.compile(r"Statutes/Other Implemented:\s*(.*?)\s*(?=Statutory/Other Authority:|History:|$)", re.S)
HIST_RE = re.compile(r"^History:\s*(.*)$", re.M)
# one History action: "DAS 2-2026, ..." / "OSCIO 1-2024, ..." / "GS 7-1983, ..."
ACTION_ID_RE = re.compile(r"([A-Z]{2,8} \d+-\d{4}(?:\(Temp\))?)")
EFF_LONG_RE = re.compile(r"effective (\d{2}/\d{2}/\d{4})")
EFF_SHORT_RE = re.compile(r"(?:cert\. ef\.|& ef\.|cert\. &? ?ef\.|ef\.)\s*(\d{1,2}-\d{1,2}-\d{2,4})")
RENUM_RE = re.compile(r"renumbered from (\d{3}-\d{3}-\d{4})")
REPEAL_RE = re.compile(r"\brepeal", re.I)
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


def parse_effective(action_text: str):
    """Effective date (ISO) from one History action's text, or None."""
    m = EFF_LONG_RE.search(action_text)
    if m:
        mm, dd, yyyy = m.group(1).split("/")
        return f"{yyyy}-{mm}-{dd}"
    m = EFF_SHORT_RE.search(action_text)
    if m:
        mo, d, y = m.group(1).split("-")
        if len(y) == 2:
            y = ("20" if int(y) <= 30 else "19") + y
        return f"{y}-{int(mo):02d}-{int(d):02d}"
    return None


def parse_history(hist: str):
    """(newest_action_id, newest_effective_iso, renumbered_from, repealed) from a History
    line. Actions run newest-first; each starts with an id like 'DAS 2-2026'. `repealed`
    reflects ONLY the newest action — an older action mentioning "repealed by ... enacted
    in lieu of" must not mark a rule that was later re-adopted as currently repealed."""
    ids = list(ACTION_ID_RE.finditer(hist))
    if not ids:
        return (None, parse_effective(hist),
                (RENUM_RE.search(hist).group(1) if RENUM_RE.search(hist) else None),
                bool(REPEAL_RE.search(hist)))
    first = ids[0]
    end = ids[1].start() if len(ids) > 1 else len(hist)
    newest = hist[first.start():end]
    renum = RENUM_RE.search(newest)
    return (first.group(1), parse_effective(newest), (renum.group(1) if renum else None),
            bool(REPEAL_RE.search(newest)))


def derive(body: str, doc_id: str, registry_by_chapter: dict, bulletin_status=None,
           existing_status=None, today=None) -> dict:
    """All derivable frontmatter values for one rule, from its own body text.

    `bulletin_status` is the legal status the Oregon Bulletin set for this rule, off the OAR
    catalog's `legal_status` key, or None where it has said nothing. It is a PARAMETER and
    not a lookup here because this function is called once per document by `main()` and once
    per rule by `ingest_oar`, and the catalog is read once by each of them rather than
    once per rule document.

    `existing_status` is what the document already says, and it is what a rule with NO
    `History:` line falls back to: 39 rules OARD serves print none, and for those this
    function has read no history rather than having read one that is not a repeal. The two
    are different states and only one of them licenses restamping the field."""
    d = {}
    m = AUTH_RE.search(body)
    d["legal_authority"] = parse_citation_list(m.group(1)) if m else []
    m = IMPL_RE.search(body)
    d["statutes_implemented"] = parse_citation_list(m.group(1)) if m else []
    m = HIST_RE.search(body)
    action_id = eff = renum = None
    # None, not False: a rule whose text prints no History line is one this function has not
    # read a history for, which `legal_status.resolve()` distinguishes from a history read
    # and found not to be a repeal. 39 rules are in that state.
    repealed = None
    if m:
        action_id, eff, renum, repealed = parse_history(m.group(1))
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
    # the build for the Bulletin being right. What it knows -- whether the newest History
    # action is a repeal -- is now handed to the one writer, which weighs it against what
    # the Bulletin filed (ADR 0006).
    # #441: what the rule's own History says beyond a repeal -- a passed sunset, an unlifted
    # newest-action suspension -- is read by `legal_status.history_force()` and handed to the
    # one writer; the fields that record it are `legal_status.force_fields()`'s.
    force = history_force(m.group(1) if m else None, today)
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


def check_as_of(fm: dict, today=None):
    """The date `--check` judges a document's History-derived force fields AS OF.

    THE RULE: the gate judges a document as of its own `retrieved` date (the same reading
    `legal_status.check_force_fields` uses, via `legal_status.retrieved_as_of`), never as of
    the calendar, so a suspension that ends (or a sunset that arrives) after the commit does
    not turn the nightly red with nothing changed. The WRITE path (`python3 src/enrich_oar.py`,
    ingest and refresh) stamps as of the refresh date, because a refresh also moves `retrieved`.
    An injected `today` wins (selftests).
    """
    return today or retrieved_as_of(fm.get("retrieved"))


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
    if d.get("shared_history") and fm.get("source_version") != d["source_version"]:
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


def selftest() -> int:
    check = Checks()
    reg = _fixture_registry_by_chapter()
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
    from datetime import date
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
                suspended_effective="2026-07-01", suspended_through="2026-12-27")
    check("a document holding the derived suspension is not drift",
          expected_mismatch(fm_s, dp) == [])
    check("a document missing the suspension is drift",
          "suspended_by" in expected_mismatch(dict(fm_s, suspended_by=None), dp))
    check("a document still carrying a suspension that no longer holds is drift",
          "suspended_by" in expected_mismatch(fm_s, derive(
              susp_body, "oar-125-010-0005", reg, today=date(2027, 1, 1))))
    # --check judges as of the document's own `retrieved`, not the calendar: a suspension
    # whose through date has passed since the commit is still what the document recorded.
    check("--check judges as of `retrieved`: a past suspended_through is not drift",
          expected_mismatch(fm_s, derive(susp_body, "oar-125-010-0005", reg,
                                         today=check_as_of(dict(fm_s, retrieved="2026-12-01"))))
          == [])
    check("...and as of the calendar it would be (the failure this prevents)",
          "suspended_by" in expected_mismatch(fm_s, derive(
              susp_body, "oar-125-010-0005", reg, today=date(2027, 1, 1))))
    check("an injected today wins over retrieved",
          check_as_of(dict(retrieved="2026-12-01"), date(2027, 1, 1)) == date(2027, 1, 1)
          and check_as_of({"retrieved": date(2026, 12, 1)}) == date(2026, 12, 1))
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


def main():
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
        d = derive(body, fm["id"], registry, bulletin.get(rule_number(fm["id"])),
                   fm.get("status"), today=check_as_of(fm) if check else None)
        if check:
            bad = expected_mismatch(fm, d)
            if bad:
                print(f"DRIFT  {p.relative_to(REPO_ROOT)}: {', '.join(bad)}")
                drift += 1
        else:
            if apply(p, d):
                changed += 1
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
