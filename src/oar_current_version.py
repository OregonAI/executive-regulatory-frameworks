#!/usr/bin/env python3
"""Whether the version a document is pinned to is still the one the state lists (#440).

  python3 src/oar_current_version.py --resolve        # report: is each pinned rsn still current?
  python3 src/oar_current_version.py --mark           # record the mechanism on each pinned document
  python3 src/oar_current_version.py --check          # CI (offline): every pinned document says so
  python3 src/oar_current_version.py --selftest       # CI: what a listing says of a pinned version

WHY. #442 re-pointed documents at pinned `viewSingleRule.action?ruleVrsnRsn=<n>` pages, because the bare
`view.action?ruleNumber=` URL is a soft 404 for those numbers. The state issues a NEW `ruleVrsnRsn` when a
rule is amended, so a pinned page never changes, and reading it again reports an amended rule as
"unchanged" forever. The chapter listing names the version of every number it carries, so:

  * a number listed with another rsn than the pinned one has been AMENDED: that is the page to fetch;
  * a number the listing no longer carries is not current. The pinned LAST-IN-FORCE record is kept, and the
    document says so (`current_version_listed: false`);
  * a chapter without a reading is UNREADABLE, never read as "the number was repealed". "Could not check"
    is not "is not there".

`current_version_listed: true` says ONLY that the listing links a record for the number. It says nothing
about force: the state still lists some sunset rules and those are `status: repealed` beside `listed: true`.

The listings are the weekly watch's record (`oar_watch.py`): no command here asks the state for anything,
and a reading too old for the watch is none."""
import argparse
import datetime as dt
import re
import sys
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import yaml

from oar_ids import is_version_id, pinned_rsn, rule_number  # noqa: F401 (pinned_rsn re-exported: one regex, #439)
from repo_lib import Checks, content_files

OARD = "https://secure.sos.state.or.us/oard"
VERSION_URL = OARD + "/viewSingleRule.action?ruleVrsnRsn={rsn}"

# The row of a chapter listing: the rule number is the link text, the record is the href's
# ruleVrsnRsn (a session id sits between, which is why the pattern skips to the parameter).
LISTING_LINK_RE = re.compile(r"<a href='[^']*?ruleVrsnRsn=(\d+)'>(\d{3}-\d{3}-\d{4})</a>")

CURRENT, AMENDED, NOT_LISTED, AMBIGUOUS = "current", "amended", "not_listed", "ambiguous"
Resolution = namedtuple("Resolution", "number pinned rsn state")

# What each pinned document says about itself.
VIA_KEY, LISTED_KEY, VIA_VALUE = "current_version_via", "current_version_listed", "chapter-listing"
VIA_LINE_RE = re.compile(r"^current_version_via: .*\n", re.M)
LISTED_LINE_RE = re.compile(r"^current_version_listed: .*\n", re.M)


def parse_listing(html: str) -> dict:
    """A chapter listing page -> {rule number: (rsn, ...)} in page order, no duplicates."""
    out = {}
    for rsn, number in LISTING_LINK_RE.findall(html):
        seen = out.setdefault(number, [])
        if rsn not in seen:
            seen.append(rsn)
    return {n: tuple(v) for n, v in out.items()}


def resolve_number(number: str, pinned: str, listing: dict) -> Resolution:
    """Pure: what a readable `listing` says about `number`, which is pinned at `pinned`."""
    rsns = listing.get(number)
    if not rsns:
        return Resolution(number, pinned, pinned, NOT_LISTED)
    if pinned in rsns:
        return Resolution(number, pinned, pinned, CURRENT)
    if len(rsns) == 1:
        return Resolution(number, pinned, rsns[0], AMENDED)
    return Resolution(number, pinned, pinned, AMBIGUOUS)


def version_url(rsn: str) -> str:
    return VERSION_URL.format(rsn=rsn)


def pinned_documents(paths=None) -> dict:
    """{rule number: (path, pinned rsn)} for every OAR document pinned to a record."""
    out = {}
    for p in (paths if paths is not None else content_files()):
        if not p.stem.startswith("oar-") or is_version_id(p.stem):
            continue    # a versioned document IS its record (#439): nothing to resolve
        rsn = pinned_rsn(p.read_text(encoding="utf-8"))
        if rsn:
            out[rule_number(p.stem)] = (p, rsn)
    return out


def mark_text(text: str, listed: bool) -> str:
    """The document with its resolution record set: where the current version comes from, and
    whether the listing of record still carries the number."""
    text = VIA_LINE_RE.sub("", LISTED_LINE_RE.sub("", text, count=1), count=1)
    lines = f'{VIA_KEY}: "{VIA_VALUE}"\n{LISTED_KEY}: {"true" if listed else "false"}\n'
    new, n = re.subn(r"^((?:upstream_tracking|source_sha256): .*\n)(?!upstream_tracking)",
                     lambda m: m.group(1) + lines, text, count=1, flags=re.M)
    return new if n else text


# ----------------------------------------------------------------------------- commands


def _resolve_all(watch, paths, day):
    """(pinned documents, {number: Resolution}, what could not be read), by the weekly watch's record."""
    from oar_watch import Watch    # here, not above: oar_watch reads rules_site, which reads this module
    watch = watch or Watch.load()
    day = day or dt.datetime.now(dt.timezone.utc).date().isoformat()
    pinned, out, unreadable = pinned_documents(paths), {}, []
    for number, (_, rsn) in sorted(pinned.items()):
        listing = watch.listing(number[:3], day)
        if listing is None:
            unreadable.append(f"{number}: the weekly record has no recent reading of chapter {number[:3]}")
        else:
            out[number] = resolve_number(number, rsn, listing)
    return pinned, out, unreadable


def cmd_resolve(watch=None, paths=None, day: str = "") -> int:
    _, res, unreadable = _resolve_all(watch, paths, day)
    for r in res.values():
        print(f"{r.state:10} oar-{r.number} pinned {r.pinned} -> {r.rsn}")
    for u in unreadable:
        print(f"UNREADABLE {u}")
    print(f"{len(res)} pinned document(s) resolved: "
          + ", ".join(f"{s} {sum(1 for r in res.values() if r.state == s)}"
                      for s in (CURRENT, AMENDED, NOT_LISTED, AMBIGUOUS)))
    return 1 if unreadable else 0


def cmd_mark(watch=None, paths=None, day: str = "") -> int:
    pinned, res, unreadable = _resolve_all(watch, paths, day)
    changed = 0
    for number, r in res.items():
        path, _ = pinned[number]
        text = path.read_text(encoding="utf-8")
        new = mark_text(text, r.state != NOT_LISTED)
        if new != text:
            path.write_text(new, encoding="utf-8")
            changed += 1
    for u in unreadable:
        print(f"UNREADABLE {u}")
    print(f"marked {changed} of {len(res)} pinned document(s)")
    return 1 if unreadable else 0


def check_documents(docs: dict) -> list:
    """Offline. `docs` is {number: text}. Every document pinned to a record must say its current
    version is resolved through the chapter listing, and say whether the listing still carries
    it; nothing else may claim it."""
    out = []
    for number, text in sorted(docs.items()):
        block = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
        fm = yaml.safe_load(block.group(1)) if block else {}
        pinned = pinned_rsn(text) is not None
        if pinned and (fm.get(VIA_KEY) != VIA_VALUE or not isinstance(fm.get(LISTED_KEY), bool)):
            out.append(f"oar-{number} is pinned to a ruleVrsnRsn but does not record that its "
                       f"current version is resolved via the chapter listing -- run: "
                       "python3 src/oar_current_version.py --mark")
        if not pinned and (VIA_KEY in fm or LISTED_KEY in fm):
            out.append(f"oar-{number} claims chapter-listing resolution but is not pinned")
    return out


def cmd_check() -> int:
    docs = {}
    for p in content_files():
        if p.stem.startswith("oar-") and not is_version_id(p.stem):
            text = p.read_text(encoding="utf-8")
            if pinned_rsn(text) or VIA_KEY in text[:4000]:
                docs[rule_number(p.stem)] = text
    problems = check_documents(docs)
    for p in problems:
        print("FAIL", p)
    if problems:
        return 1
    n = sum(1 for t in docs.values() if pinned_rsn(t))
    gone = sum(1 for t in docs.values() if pinned_rsn(t) and re.search(
        r"^current_version_listed: false$", t, re.M))
    print(f"OK: {n} document(s) pinned to a ruleVrsnRsn, every one records resolution via the "
          f"chapter listing ({gone} no longer listed: pinned last-in-force record kept)")
    return 0


# --------------------------------------------------------------------------- selftest


def _listing(*pairs, chapter="813") -> str:
    rows = "".join(
        f"<p><strong><a href='/oard/viewSingleRule.action;JSESSIONID_OARD=abc!-1?ruleVrsnRsn={rsn}'>"
        f"{num}</a></strong>&nbsp;&nbsp;A Rule</p>" for num, rsn in pairs)
    return f"<html><body><h3>Chapter {chapter}</h3>{rows}</body></html>"


def _proof_parse_listing(check) -> None:
    got = parse_listing(_listing(("813-005-0025", "335876"), ("813-005-0030", "196419")))
    check("a chapter listing yields number -> the ruleVrsnRsn it links to",
          got == {"813-005-0025": ("335876",), "813-005-0030": ("196419",)})
    check("a number the listing links twice keeps both records, in order",
          parse_listing(_listing(("165-020-0125", "5"), ("165-020-0125", "9")))
          == {"165-020-0125": ("5", "9")})


def _proof_resolve(check) -> None:
    lst = parse_listing(_listing(("813-005-0025", "335877"), ("813-005-0030", "196419"),
                                 ("165-020-0125", "5"), ("165-020-0125", "9")))
    r = resolve_number("813-005-0030", "196419", lst)
    check("a pinned rsn the listing still names is current", r.state == CURRENT and r.rsn == "196419")
    r = resolve_number("813-005-0025", "335876", lst)
    check("a NEW rsn in the listing is an amendment: the listing's rsn is what is fetched",
          r.state == AMENDED and r.rsn == "335877")
    r = resolve_number("813-005-0020", "333874", lst)
    check("a number the listing no longer carries keeps the pinned last-in-force record",
          r.state == NOT_LISTED and r.rsn == "333874")
    r = resolve_number("165-020-0125", "5", lst)
    check("two records for one number, the pinned one among them, stays pinned",
          r.state == CURRENT and r.rsn == "5")
    r = resolve_number("165-020-0125", "3", lst)
    check("two records and neither is the pinned one is AMBIGUOUS, never a guess",
          r.state == AMBIGUOUS and r.rsn == "3")


def _pinned_doc(rsn="335876", extra="") -> str:
    return ('---\nid: oar-813-005-0025\nsource_url: "https://secure.sos.state.or.us/oard/'
            f'viewSingleRule.action?ruleVrsnRsn={rsn}"\nsource_sha256: "{"0" * 64}"\n'
            f'upstream_tracking: manifest\n{extra}---\n\nbody\n')


def _proof_documents(check) -> None:
    check("a pinned document's rsn is read from its source_url", pinned_rsn(_pinned_doc()) == "335876")
    check("an unpinned document has none", pinned_rsn(
        '---\nsource_url: "https://secure.sos.state.or.us/oard/view.action?ruleNumber=1-1-1"\n---\n') is None)
    marked = mark_text(_pinned_doc(), True)
    check("marking records the mechanism and that the listing carries the number",
          'current_version_via: "chapter-listing"\ncurrent_version_listed: true\n' in marked)
    check("...idempotently", mark_text(marked, True) == marked)
    check("...and flips to false when the listing no longer carries it",
          "current_version_listed: false" in mark_text(marked, False)
          and mark_text(marked, False).count("current_version_via") == 1)
    check("an unmarked pinned document is refused by the offline check",
          check_documents({"813-005-0025": _pinned_doc()}) != [])
    check("...a marked one passes", not check_documents({"813-005-0025": marked}))
    check("...a claim on an unpinned document is refused", check_documents(
        {"1-1-1": "---\nid: oar-1-1-1\ncurrent_version_via: chapter-listing\n---\n"}) != [])


def _proof_record(check) -> None:
    """--resolve and --mark from a made-up weekly record."""
    import contextlib
    import io
    import tempfile
    from oar_watch import Rule, Watch

    watch = Watch()
    watch.read = {"813": "2027-01-03", "999": ""}
    watch.rules = {"813-005-0025": Rule("335877", "-", "335877"), "813-005-0030": Rule("196419", "-", "196419")}

    def run(command, paths, day):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = command(watch, paths, day)
        return code, out.getvalue()

    with tempfile.TemporaryDirectory() as d:
        paths = []
        for number, rsn in (("813-005-0020", "333874"), ("813-005-0025", "335876"),
                            ("813-005-0030", "196419"), ("999-001-0001", "7")):
            paths.append(Path(d) / f"oar-{number}.md")
            paths[-1].write_text(_pinned_doc(rsn))
        code, said = run(cmd_resolve, paths, "2027-01-05")
        check("the weekly record says which pinned version is amended, current or no longer listed",
              "amended    oar-813-005-0025 pinned 335876 -> 335877" in said
              and "current    oar-813-005-0030" in said and "not_listed oar-813-005-0020" in said)
        check("...and a chapter it has not read is unreadable, so the run fails",
              code == 1 and "UNREADABLE 999-001-0001" in said)
        code, said = run(cmd_mark, paths, "2027-01-05")
        check("--mark records what the record says, and marks nothing it cannot read", code == 1
              and ["current_version_listed: false" in p.read_text() for p in paths[:3]] == [True, False, False]
              and "current_version_listed: true" in paths[1].read_text() and paths[3].read_text() == _pinned_doc("7"))
        before = [p.read_text() for p in paths]
        watch.rules.clear()
        code, said = run(cmd_mark, paths, "2027-03-01")
        check("a reading of more than 40 days ago says nothing: no document is marked for it",
              code == 1 and said.count("UNREADABLE") == 4 and [p.read_text() for p in paths] == before)


def selftest() -> int:
    check = Checks()
    _proof_parse_listing(check)
    _proof_resolve(check)
    _proof_documents(check)
    _proof_record(check)
    return check.report()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for f in ("resolve", "mark", "check", "selftest"):
        ap.add_argument("--" + f, action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.check:
        return cmd_check()
    if a.mark:
        return cmd_mark()
    return cmd_resolve()


if __name__ == "__main__":
    raise SystemExit(main())
