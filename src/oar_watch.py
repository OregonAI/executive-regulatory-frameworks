#!/usr/bin/env python3
"""The watch over every Oregon rule: which version the state lists, and which one our text is.

  python3 src/oar_watch.py             what has changed, what is on no list, what is missing here (offline)
  python3 src/oar_watch.py --read      the weekly reading: one sitting at the rules site
  python3 src/oar_watch.py --check     CI, offline: both files are whole and no chapter is forgotten

WHY VERSION NUMBERS. The state gives a rule a new version number (`ruleVrsnRsn`) whenever an
amendment takes effect, and the chapter listing names that number for every rule of the chapter.
So 180 listings say which of 43,000 rules have changed. Hashing the rules' own pages took about
20,850 requests a month and reached a sixth of them (ADR 0006).

TWO FILES WITH ONE WRITER EACH, so that the weekly run and a refresh of rule texts can be merged
in any order:

  * `_meta/oar-watch.tsv`, the record, is what the state lists. Only the weekly reading writes it:
    the day each chapter's listing was last read (and the day a try failed, when the last one did),
    the address of each division's page and, for each rule, the version listed. Once a rule has
    moved, also the day a reading last showed that, and the version listed when the watch began.
  * `_meta/oar-texts.tsv` is which version our text of a rule was taken from, and when. Only an
    ingest writes it (`texts_taken`), also when the text turned out to be the same. It stands
    beside the documents so that confirming a text changes no document. A document pinned to a
    version says so in its own address, and that counts.

The link check, discovery and `oar_current_version.py` read the record. The monthly report reads
both files, and so does the refresh (`reingest_oar.py`), which also takes the addresses of the
divisions from the record, as the ingest does.

WHAT IT CANNOT SAY. Most texts taken before the watch began have no version number, so the watch can
tell that the rule changed SINCE, not that our text was right to begin with: "not confirmed". A
rule that leaves its listing is "not listed". Whether it was repealed is the Bulletin's to say,
not the watch's. A listing that could not be read says nothing about its rules. The plain command also
names the rules served here as in force that no listing names, and the listed ones without a document.
"""
import argparse
import datetime as dt
import fcntl
import functools
import os
import re
import sys
from collections import Counter, namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

from oar_ids import pinned_rsn, split_id  # noqa: E402
from repo_lib import REPO_ROOT, content_files  # noqa: E402
from rules_site import BASE as RULES_SITE, RulesSite, SittingOver, WrongPage  # noqa: E402

RECORD = REPO_ROOT / "_meta/oar-watch.tsv"
TEXTS = REPO_ROOT / "_meta/oar-texts.tsv"
CATALOG = REPO_ROOT / "_meta/catalog/oar.yml"
LISTINGS_A_WEEK = 48    # 180 listings, so each is read once in four weekly readings
TOO_OLD = 40            # days: more than one missed week behind that rhythm

NONE = "-"              # no version listed; no change seen; never read

# What the watch says of the text we hold of a rule.
CHANGED = "changed"                 # the state lists another version
UP_TO_DATE = "up to date"           # it is the version listed, or was taken after the last reading
NOT_CONFIRMED = "not confirmed"     # the listing has not moved, but nobody knows the text's version
NOT_LISTED = "not listed"
NOT_READ = "not read yet"
NOT_WATCHED = "not on the watch"    # its chapter has no listing, or no reading has met it yet

HEADER = """\
# What the state's chapter listings name. Written by src/oar_watch.py --read, which says what it means.
# A chapter: its number, the day its listing was last read (- never), the day of a failed try since (- none).
# A division: its number, the number in the address of the page with all its rules.
# A rule: its number, the version listed (- not listed any more). A rule that has moved also: the day a reading
# last showed it, and the version listed when the watch began (- not listed then;
# old: the text here was known to be another version).
"""
TEXTS_HEADER = """\
# Which version of a rule the text here was taken from. Noted when a text is taken in or read again (texts_taken in
# src/oar_watch.py). The first 740, of texts taken from July to October 2026, come from saved pages, which print it.
# The rule's number, the version, the day it was taken. A rule that is not here: nobody noted the version.
"""

Rule = namedtuple("Rule", "listed since first")
Trouble = namedtuple("Trouble", "text failing")
Trouble.__str__ = lambda self: self.text
# A rule's documents here: the version(s) they are pinned to, or "", and whether one is served as in force.
Document = namedtuple("Document", "pinned current", defaults=("", True))


def _join(versions) -> str:
    return ",".join(sorted(set(versions), key=int)) or NONE


class Watch:
    """The record in memory. `read`: {chapter: the day its listing was last read, "" never};
    `failed`: {chapter: the day of a try that failed since}; `rules`: {number: Rule};
    `divisions`: {"333-002": the number in the address of its page}."""

    def __init__(self):
        self.read, self.failed, self.rules, self.divisions = {}, {}, {}, {}

    @classmethod
    def load(cls, path: Path = RECORD) -> "Watch":
        watch = cls()
        for n, (key, *rest) in _lines(path):
            if len(rest) == 2 and re.fullmatch(r"\d{3}", key):
                watch.read[key] = "" if rest[0] == NONE else rest[0]
                if rest[1] != NONE:
                    watch.failed[key] = rest[1]
            elif len(rest) == 1 and re.fullmatch(r"\d{3}-\d{3}", key):
                watch.divisions[key] = rest[0]
            elif len(rest) in (1, 3) and re.fullmatch(r"\d{3}-\d{3}-\d{4}", key):
                watch.rules[key] = Rule(*rest) if len(rest) == 3 else Rule(rest[0], NONE, rest[0])
            else:
                raise ValueError(f"{path.name} line {n} is no chapter, division or rule: {[key, *rest]}")
        return watch

    def text(self) -> str:
        rows = {c: (day or NONE, self.failed.get(c, NONE)) for c, day in self.read.items()}
        rows |= {d: (address,) for d, address in self.divisions.items()}
        rows |= {n: (r.listed,) if r == (r.listed, NONE, r.listed) else r for n, r in self.rules.items()}
        return HEADER + "".join("\t".join((key, *rows[key])) + "\n" for key in sorted(rows))

    def save(self, path: Path = RECORD) -> None:
        _write_whole(path, self.text())

    # ------------------------------------------------------------------ what a reading does

    def follow(self, chapters) -> None:
        """Watch the chapters that have a listing now. The others leave the watch with their rules."""
        for chapter in set(self.read) - set(chapters):
            for number in self.of(chapter):
                del self.rules[number]
            self._put_divisions(chapter, {})
            self.failed.pop(chapter, None)
            del self.read[chapter]
        for chapter in chapters:
            self.read.setdefault(chapter, "")

    def see(self, chapter: str, rules: dict, day: str, divisions: dict | None = None) -> None:
        """The chapter's listing was read: a `rules_site.Listing`, and the day."""
        read_before = bool(self.read.get(chapter))
        for number in set(rules) | set(self.of(chapter)):
            now, was = _join(rules.get(number, ())), self.rules.get(number)
            if was is None:
                self.rules[number] = Rule(now, day, NONE) if read_before else Rule(now, NONE, now)
            elif was.listed != now:
                self.rules[number] = was._replace(listed=now, since=day)
        self._put_divisions(chapter, divisions or {})
        self.read[chapter] = day
        self.failed.pop(chapter, None)

    def _put_divisions(self, chapter: str, divisions: dict) -> None:
        self.divisions = {d: i for d, i in self.divisions.items() if d[:3] != chapter} | divisions

    # ------------------------------------------------------------------ what it says

    def of(self, chapter: str) -> list:
        return [n for n in self.rules if n.startswith(chapter + "-")]

    def listing(self, chapter: str, day: str):
        """The chapter's listing as last read, {rule number: (version, ...)}, or None when there is
        no reading of the last TOO_OLD days."""
        read = self.read.get(chapter)
        if not read or _days(read, day) > TOO_OLD:
            return None
        return {n: tuple(self.rules[n].listed.split(",")) for n in self.of(chapter) if self.rules[n].listed != NONE}

    def division(self, number: str) -> str:
        """The address of the page that holds this rule's whole division, "" when none is listed."""
        page = self.divisions.get(number[:7])
        return f"{RULES_SITE}displayDivisionRules.action?selectedDivision={page}" if page else ""

    def states(self, docs: dict, texts: dict) -> dict:
        """{rule number: what the watch says of our text}, for the rules `documents()` found and
        the versions `load_texts()` knows."""
        out = {}
        for number, (pinned, _) in docs.items():
            version, taken = texts.get(number, ("", ""))
            if pinned and version not in pinned.split(","):
                version, taken = pinned, ""
            out[number] = self._state(number, pinned or version, taken)
        return out

    def unlisted(self, docs: dict, texts: dict) -> list:
        """The rules served here as in force although their chapter's list, as last read, does not
        name them: repealed or suspended, renumbered, or a temporary rule that ran out.
        Not one whose text was taken since."""
        states = self.states(docs, texts)
        return sorted(n for n, document in docs.items() if document.current and states[n] == NOT_LISTED)

    def without_document(self, docs: dict) -> list:
        """The rules the state lists that have no document here."""
        return sorted(n for n, rule in self.rules.items() if rule.listed != NONE and n not in docs)

    def _state(self, number: str, held: str, taken: str) -> str:
        """`held`: the version(s) our text is, "" when nobody knows. `taken`: the day it was taken."""
        read, rule = self.read.get(number[:3]), self.rules.get(number)
        if not read:
            return NOT_WATCHED if read is None else NOT_READ
        if rule is None or rule.listed == NONE:
            return UP_TO_DATE if taken > read else NOT_LISTED    # a new rule, taken in since the reading
        if not held:
            return NOT_CONFIRMED if rule.listed == rule.first else CHANGED
        return UP_TO_DATE if taken > read or set(rule.listed.split(",")) <= set(held.split(",")) else CHANGED


# -------------------------------------------------------------------------- the weekly reading


def read(watch: Watch, addresses: dict, site: RulesSite, day: str, most: int = LISTINGS_A_WEEK) -> list:
    """Read the listings that were read longest ago, at most `most` of them, into `watch`.
    Returns what went wrong. One bad week is a warning. It fails when somebody has to act: an
    address that opens another chapter, or a chapter no reading covers."""
    wrong = []
    watch.follow(addresses)
    turn = sorted(addresses, key=lambda c: (watch.read[c], c))[:most]
    # The ones that failed last time come last, the longest ago first among them, or a chapter that
    # ends every sitting hides the others for good.
    for chapter in sorted(turn, key=lambda c: watch.failed.get(c, "")):
        # A chapter may hold no rule (404). One that had rules is believed to be empty only when
        # its listing has been so for TOO_OLD days: until then it may be a fault of the site's.
        empty = (all(watch.rules[n].listed == NONE for n in watch.of(chapter))
                 or _days(watch.read[chapter], day) > TOO_OLD)
        sent = site.requests
        try:
            listing = site.chapter_listing(chapter, addresses[chapter], may_be_empty=empty)
            watch.see(chapter, listing.rules, day, listing.divisions)
        except SittingOver as e:
            asked = site.requests > sent    # else the sitting's own limit struck: no fault of this chapter's
            if asked:
                watch.failed[chapter] = day
            wrong.append(Trouble(f"{e}. The chapters not reached come first next week",
                                 asked and not watch.read[chapter]))
            break
        except WrongPage as e:
            watch.failed[chapter] = day
            wrong.append(Trouble(f"{e}. `src/catalog_oar.py --discover` renews the address, or records that the site "
                                 "no longer offers the chapter", e.certain or not watch.read[chapter]))
    old = sorted(c for c in addresses if watch.read[c] and _days(watch.read[c], day) > TOO_OLD)
    if old:
        wrong.append(Trouble(f"{len(old)} chapter listing(s) not read for more than {TOO_OLD} days: "
                             f"{', '.join(old)}", True))
    return wrong


def _days(since: str, day: str) -> int:
    return (dt.date.fromisoformat(day) - dt.date.fromisoformat(since)).days


def _today() -> str:
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def news(before: dict, after: dict) -> dict:
    """What a reading brought: {what: [rule numbers]}, from the rules before and after it."""
    out = {}
    for number, rule in sorted(after.items()):
        was = before.get(number)
        if rule.since == NONE or (was is not None and rule.since == was.since):
            continue
        what = ("newly listed" if was is None else "no longer listed" if rule.listed == NONE
                else "listed again" if was.listed == NONE else "new version")
        out.setdefault(what, []).append(number)
    return out


# -------------------------------------------------------------------------- the texts we hold


def _lines(path: Path):
    """(line number, its columns) of one of the two files."""
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.startswith("#"):
            yield n, line.split("\t")


def documents(paths=None) -> dict:
    """{rule number: Document}, of the whole corpus or of `paths`."""
    out = {}
    for p in content_files() if paths is None else paths:
        parts = split_id(p.stem) if p.stem.startswith("oar-") else None
        if parts:
            with p.open(encoding="utf-8") as f:
                head = f.read(4096)
            served = re.search(r"^status: current$", head.split("\n---", 1)[0], re.M)
            out.setdefault(parts[0], []).append((pinned_rsn(head), served is not None))
    return {n: Document(_join(v for v, _ in of if v) if any(v for v, _ in of) else "", any(c for _, c in of))
            for n, of in out.items()}


def load_texts(path: Path = TEXTS) -> dict:
    """{rule number: (the version our text was taken from, the day it was taken)}, as far as noted."""
    out = {}
    for n, columns in _lines(path) if path.exists() else ():
        if len(columns) != 3 or not re.fullmatch(r"\d{3}-\d{3}-\d{4}\t\d+\t\d{4}-\d\d-\d\d", "\t".join(columns)):
            raise ValueError(f"{path.name} line {n} is not a rule, a version and a day: {columns}")
        out[columns[0]] = (columns[1], columns[2])
    return out


def _texts(notes: dict) -> str:
    return TEXTS_HEADER + "".join(f"{n}\t{version}\t{day}\n" for n, (version, day) in sorted(notes.items()))


def _write_whole(path: Path, text: str) -> None:
    """The file whole or not at all: a run stopped in the middle of a write must not leave half of it,
    or nothing. Written beside the lock, where git does not look, then put in the old file's place."""
    new = path.parent / ".cache" / (path.name + ".new")
    new.parent.mkdir(exist_ok=True)
    new.write_text(text, encoding="utf-8")
    os.replace(new, path)


def texts_taken(taken: dict, day: str = "", path: Path = TEXTS) -> None:
    """Our text of these rules was just taken from these pages: {rule number: the page's address}.
    Under a lock, because ingests may run side by side."""
    lock = path.parent / ".cache" / (path.name + ".lock")
    lock.parent.mkdir(exist_ok=True)
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        notes = load_texts(path)
        for number, address in taken.items():
            version = re.search(r"/viewSingleRule\.action[^?]*\?ruleVrsnRsn=(\d+)", address)
            notes.pop(number, None)
            if version:
                notes[number] = (version.group(1), day or _today())
        _write_whole(path, _texts(notes))


# -------------------------------------------------------------------------- the chapters


@functools.lru_cache(maxsize=None)
def _chapters(catalog: Path) -> list:
    return yaml.load(catalog.read_text(encoding="utf-8"),
                     Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))["chapters"]


def listing_addresses(catalog: Path = CATALOG) -> dict:
    """{chapter: the address of its listing}. Chapter 624 has none, and neither has a chapter that
    `catalog_oar.py --discover` has found missing from the site's own chapter menu."""
    return {c["chapter"]: c["url"] for c in _chapters(catalog)
            if "displayChapterRules.action" in (c.get("url") or "") and not c.get("not_in_oard_dropdown")}


def forgotten(docs: dict, catalog: Path = CATALOG) -> list:
    """The chapters of these rules that nothing would watch: no listing address in the catalog,
    and no mark there that the site does not offer the chapter."""
    not_offered = {c["chapter"] for c in _chapters(catalog) if c.get("not_in_oard_dropdown")}
    return sorted({n[:3] for n in docs} - set(listing_addresses(catalog)) - not_offered)


# -------------------------------------------------------------------------- commands


def _numbers(numbers) -> str:
    return ", ".join(numbers[:200]) + (f" and {len(numbers) - 200} more" if len(numbers) > 200 else "")


def cmd_read() -> int:
    addresses = listing_addresses()
    if not addresses:    # every chapter would leave the watch with its rules
        print("::error title=The watch over the state's rules::_meta/catalog/oar.yml gives no listing address at "
              "all, so nothing was read and the record was left alone")
        return 1
    watch, site, day = Watch.load(), RulesSite(), _today()
    before, read_before = dict(watch.rules), dict(watch.read)
    wrong = read(watch, addresses, site, day)
    watch.save()
    done = sum(watch.read[c] != read_before.get(c, "") for c in watch.read)
    print(f"{done} chapter listing(s) read with {site.requests} request(s); "
          f"the oldest reading of the {len(watch.read)} is from {min(watch.read.values()) or 'never'}")
    for what, numbers in news(before, watch.rules).items():
        print(f"{what}: {len(numbers)} rule(s): {_numbers(numbers)}")
    for w in wrong:
        print(f"::{'error' if w.failing else 'warning'} title=The watch over the state's rules::{w}")
    return 1 if any(w.failing for w in wrong) else 0


def _summary(states: dict) -> str:
    return "; ".join(f"{n} {state}" for state, n in Counter(states.values()).most_common())


def cmd_report() -> int:
    watch, docs, texts = Watch.load(), documents(), load_texts()
    states = watch.states(docs, texts)
    changed = sorted(n for n, state in states.items() if state == CHANGED)
    print(f"{len(docs)} rule(s) with a document here: {_summary(states)}")
    print(f"changed at the state and not refreshed here: {len(changed)} rule(s); run `src/reingest_oar.py --run`")
    for number in changed:
        rule, ours = watch.rules[number], docs[number].pinned or texts.get(number, ("not known",))[0]
        print(f"  {number}  listed {rule.listed}, ours {ours}, seen {rule.since}")
    for heading, numbers, todo in (
            ("served here as in force and on no list of the state", watch.unlisted(docs, texts),
             "`src/enrich_oar.py` applies a repeal that the rule's own History holds; for the others a person "
             "decides (ADR 0006)"),
            ("listed by the state and without a document here", watch.without_document(docs),
             "run `src/catalog_oar.py --discover`, then `src/ingest_oar.py --ingest <chapter>`")):
        print(f"{heading}: {len(numbers)} rule(s); {todo}")
        for number in numbers:
            print(f"  {number}")
    return 0


def cmd_check() -> int:
    bad = []
    try:
        watch, texts = Watch.load(), load_texts()
    except (OSError, ValueError) as e:
        print(f"FAIL {e}")
        return 1
    for path, text in ((RECORD, watch.text()), (TEXTS, _texts(texts))):
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            bad.append(f"{path.name} is not as this module writes it (order, header, or missing)")
    docs = documents()
    bad += [f"chapter {c} has rule documents, and _meta/catalog/oar.yml has neither the address of its listing nor the "
            "mark that the site does not offer it: nothing would watch its rules. `src/catalog_oar.py --discover` finds "
            "out which" for c in forgotten(docs)]
    for b in bad:
        print("FAIL", b)
    print(f"{len(watch.read)} chapter(s) and {len(docs)} rule(s) with a document here: {_summary(watch.states(docs, texts))}")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    which = ap.add_mutually_exclusive_group()
    for name in ("read", "check"):
        which.add_argument("--" + name, action="store_true")
    a = ap.parse_args()
    return cmd_read() if a.read else cmd_check() if a.check else cmd_report()


if __name__ == "__main__":
    raise SystemExit(main())
