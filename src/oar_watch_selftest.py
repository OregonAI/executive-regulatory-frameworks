#!/usr/bin/env python3
"""The selftest for `oar_watch.py`: a pretend rules site and a pretend corpus, no network.

  python3 src/oar_watch_selftest.py
"""
import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml  # noqa: E402

import oar_watch  # noqa: E402
from oar_watch import Document, Watch  # noqa: E402
from repo_lib import REPO_ROOT, Checks  # noqa: E402
from rules_site_selftest import REFUSAL, SITE_ERROR, Pretend, listing, page  # noqa: E402

A, B, C, D, E = "101-001-0005", "101-001-0015", "101-001-0025", "101-001-0035", "101-001-0045"
DAY1, DAY2, DAY3, DAY4 = "2026-12-28", "2027-01-18", "2027-02-15", "2027-03-08"


def watch_over(*chapters):
    watch = Watch()
    watch.follow(chapters)
    return watch


def _the_states_of_a_rule(check):
    docs = dict.fromkeys((A, B, C, D), Document()) | {C: Document("10")}
    watch = watch_over("101")
    check("before the first reading nothing is known", set(watch.states(docs, {}).values()) == {"not read yet"})
    watch.see("101", {A: ("5",), B: ("7",), C: ("10",), E: ("8",)}, DAY1)
    check("the first reading says which version is listed; it cannot say that our text is that one",
          watch.states(docs, {}) == {A: "not confirmed", B: "not confirmed", C: "up to date", D: "not listed"})
    check("...and a first reading is not a change", {r.since for r in watch.rules.values()} == {"-"})
    watch.see("101", {A: ("6",), B: ("7",), C: ("11",), E: ("8",)}, DAY2)
    states = watch.states(docs, {})
    check("another version than the first one listed means that our text is old, whether or not we knew its version",
          (states[A], states[C], watch.rules[A].since) == ("changed", "changed", DAY2))
    check("...and a rule whose version did not move is not touched", (states[B], watch.rules[B].since) == ("not confirmed", "-"))
    check("a text taken from the version listed is up to date", watch.states(docs, {A: ("6", DAY1)})[A] == "up to date")
    check("a text taken from another version before the reading is changed",
          watch.states(docs, {B: ("6", DAY1)})[B] == "changed")
    newer = {A: ("12", DAY3), C: ("13", DAY3)}
    states = watch.states({**docs, C: Document("13")}, newer)
    check("a text taken after the last reading is newer than what that reading listed",
          (states[A], states[C]) == ("up to date", "up to date"))
    watch.see("101", {A: ("12",), B: ("7",), C: ("14",)}, DAY4)
    states = watch.states({**docs, C: Document("13")}, newer)
    check("...and the next reading decides", (states[A], states[C]) == ("up to date", "changed"))
    check("a rule that leaves the listing is not listed, since that day",
          (watch.states({E: Document()}, {})[E], watch.rules[E]) == ("not listed", ("-", DAY4, "8")))
    check("a rule of a chapter without a listing is not on the watch",
          watch.states({"624-010-0000": Document()}, {}) == {"624-010-0000": "not on the watch"})

    watch.see("101", {A: ("12",), B: ("7", "9")}, DAY4)
    check("a number listed with two versions is up to date when both texts are held",
          [watch.states({B: Document(v)}, {})[B] for v in ("7,9", "7")] == ["up to date", "changed"])
    check("...also when one of the two was taken again",
          watch.states({B: Document("7,9")}, {B: ("9", DAY1)})[B] == "up to date")

    watch = watch_over("101")
    watch.see("101", {A: ("5",), B: ("7",)}, DAY1)
    watch.see("101", {D: ("4",)}, DAY2)
    before = dict(watch.rules)
    watch.see("101", {A: ("5",), B: ("8",), D: ("4",)}, DAY3)
    states = watch.states(dict.fromkeys((A, B, D), Document()), {})
    check("a rule that comes back to the listing is changed only if it comes back with another version",
          (states[A], states[B]) == ("not confirmed", "changed"))
    check("...and the news calls it listed again", oar_watch.news(before, watch.rules) == {"listed again": [A, B]})
    check("a rule we hold that was on no listing at first and comes onto it is changed: our text is from before",
          states[D] == "changed")


def _the_two_lists(check):
    watch = watch_over("101", "102")
    watch.see("101", {A: ("5",), B: ("7",), E: ("8",), D: ("4",)}, DAY1)
    watch.see("101", {A: ("5",), E: ("8",)}, DAY2)
    docs = {B: Document(), C: Document(), D: Document(current=False), A: Document(),
            "102-001-0005": Document(), "624-010-0000": Document()}
    check("served here as in force and not named by its chapter's list: left it, or never on it; in order",
          watch.unlisted(dict(reversed(docs.items())), {}) == [B, C])
    check("...and nothing is said of a chapter nobody has read, or that is not on the watch",
          not {"102-001-0005", "624-010-0000"} & set(watch.unlisted(docs, {})))
    taken = {C: ("9", DAY3)}
    check("a rule taken in after its chapter's list was read is not said to have left it: that list is older",
          (watch.unlisted(docs, taken), watch.states(docs, taken)[C]) == ([B], "up to date"))
    check("...but one taken before that reading, and not named by it, is",
          watch.unlisted(docs, {C: ("9", DAY1)}) == [B, C])
    check("a rule the state lists that has no document here is named; one that left the list is not",
          watch.without_document(docs) == [E])
    watch.see("101", {E: ("8",), C: ("3",), A: ("5",)}, DAY3)
    check("...sorted", watch.without_document({}) == [A, C, E])


def _the_listing_as_it_was_read(check):
    watch = watch_over("101", "102")
    check("a listing never read is no answer", watch.listing("101", DAY1) is None)
    watch.see("101", {A: ("5",), B: ("7", "9")}, DAY1)
    check("the record gives the listing back as it was read", watch.listing("101", DAY2) == {A: ("5",), B: ("7", "9")})
    check(f"...and none when it is older than {oar_watch.TOO_OLD} days",
          watch.listing("101", "2027-02-06") is not None and watch.listing("101", "2027-02-07") is None)
    watch.see("101", {A: ("5",)}, DAY2)
    check("...without the rules that have left it", watch.listing("101", DAY2) == {A: ("5",)})
    watch.see("101", {A: ("5",)}, DAY2, {"101-001": "7001", "101-002": "7002"})
    watch.see("102", {}, DAY2, {"102-001": "8001"})
    watch.see("101", {A: ("5",)}, DAY3, {"101-001": "7003"})
    check("the record knows the address of the page that holds a rule's whole division, as last listed",
          watch.division(A) == oar_watch.RULES_SITE + "displayDivisionRules.action?selectedDivision=7003")
    check("...and none for a division that is not listed any more", watch.division("101-002-0010") == "")
    check("...and a reading of one chapter says nothing about another's divisions", watch.division("102-001-0005") != "")


def _the_file(check, folder):
    watch = watch_over("101", "102")
    watch.see("101", {A: ("5",), B: ("11", "9")}, DAY1, {"101-001": "7001"})
    watch.see("101", {A: ("6",), B: ("11", "9")}, DAY2, {"101-001": "7001"})
    watch.failed["102"] = DAY2
    path = folder / "watch.tsv"
    watch.save(path)
    again = Watch.load(path)
    check("the record survives being written and read", vars(again) == vars(watch))
    lines = [x for x in path.read_text().splitlines() if not x.startswith("#")]
    check("it is one line for a chapter, a division and a rule, and only a rule that moved has more to say",
          lines == [f"101\t{DAY2}\t-", "101-001\t7001", f"{A}\t6\t{DAY2}\t5", f"{B}\t9,11", f"102\t-\t{DAY2}"])
    path.write_text(path.read_text().replace(f"{A}\t6\t{DAY2}\t5", f"{A}\t6\t{DAY2}"))
    try:
        Watch.load(path)
        check("a line that lost a column is refused", False)
    except ValueError as e:
        check("a line that lost a column is refused, and named", A in str(e))


def _a_write_that_breaks_off(check, folder):
    whole = Path.write_text

    def half(path, text, **options):
        whole(path, text[:len(text) // 2], **options)
        raise OSError("the disk is full")

    def broken_off(write) -> bool:
        with mock.patch.object(Path, "write_text", half):
            try:
                write()
            except OSError:
                return True
        return False
    address = oar_watch.RULES_SITE + "viewSingleRule.action?ruleVrsnRsn=9"
    watch = watch_over("101")
    watch.see("101", {A: ("5",), B: ("7",)}, DAY1)
    for name, path, write in (
            ("the note of our texts", folder / "broken-texts.tsv",
             lambda p: oar_watch.texts_taken({A: address}, DAY1, p)),
            ("the record", folder / "broken-watch.tsv", watch.save)):
        write(path)
        before = path.read_text()
        check(f"a write of {name} that breaks off in the middle leaves the old file whole",
              broken_off(lambda: write(path)) and path.read_text() == before)


def _the_weekly_reading(check):
    addresses = {c: f"{oar_watch.RULES_SITE}displayChapterRules.action?selectedChapter={c}0"
                 for c in ("100", "101", "102", "103")}
    pages = {f"selectedChapter={c}0": listing(c, (f"{c}-001-0005", 5)) for c in addresses}

    def sitting(watch, most=oar_watch.LISTINGS_A_WEEK, day=DAY2, **changed):
        site = Pretend(lambda url: next(a for part, a in [*changed.items(), *pages.items()] if part in url))
        wrong = oar_watch.read(watch, addresses, site.site, day, most)
        return wrong, [str(r.url)[-4:-1] for r in site.seen]

    def fresh():
        w = watch_over("100", "101", "103")
        for chapter, day in (("100", DAY1), ("101", "2026-12-14"), ("103", "2026-12-21")):
            w.see(chapter, {f"{chapter}-001-0005": ("5",)}, day)
        return w
    watch = fresh()
    wrong, asked = sitting(watch, most=2)
    check("a chapter never read comes first, also one that is new in the catalog, then the ones read longest ago",
          asked == ["102", "101"])
    check("...and the record says when", (wrong, watch.read["102"], watch.read["100"]) == ([], DAY2, DAY1))
    watch = fresh()
    watch.follow([*addresses, "104"])
    watch.see("104", {"104-001-0005": ("5",)}, DAY1, {"104-001": "7001"})
    sitting(watch)
    check("a chapter that has no listing any more leaves the watch with its rules",
          "104" not in watch.read and "104-001-0005" not in watch.rules and len(watch.rules) == 4)
    check("...and with its divisions; the ones that were read are known",
          sorted(watch.divisions) == ["100-001", "101-001", "102-001", "103-001"])
    watch = fresh()
    wrong, asked = sitting(watch, **{"selectedChapter=1010": REFUSAL})
    check("a refusal ends the sitting; what was read before it is kept",
          (asked, watch.read["102"], watch.read["101"]) == (["102", "101"], DAY2, "2026-12-14"))
    check("...and one bad week is a warning, not a failure", [w.failing for w in wrong] == [False])
    _, asked = sitting(watch, day=DAY3)
    check("the chapter that ended a sitting comes last in the next one, so it cannot hide the others for good",
          (asked, watch.failed) == (["103", "100", "102", "101"], {}))
    late = fresh()
    wrong, _ = sitting(late, day="2027-02-10", **{"selectedChapter=1020": REFUSAL})
    check(f"but a listing not read for more than {oar_watch.TOO_OLD} days fails and names the chapter",
          any(w.failing and "101" in str(w) for w in wrong))
    watch = fresh()
    wrong, asked = sitting(watch, **{"selectedChapter=1020": listing("661", ("661-001-0005", 1))})
    check("a listing address that opens another chapter fails, names the remedy, and the others are read",
          (len(asked), [w.failing for w in wrong], "catalog_oar.py --discover" in str(wrong[0]), watch.read["102"])
          == (4, [True], True, ""))
    empty = page("<h2>Chapter 102</h2>There are no rules to display.")
    watch = fresh()
    watch.see("102", {"102-001-0005": ("5",)}, "2026-12-20")
    wrong, _ = sitting(watch, **{"selectedChapter=1020": empty})
    check("an empty listing of a chapter that had rules is not believed",
          [w.failing for w in wrong] == [False] and watch.rules["102-001-0005"].listed == "5")
    watch = fresh()
    watch.see("102", {"102-001-0005": ("5",)}, "2026-12-01")
    wrong, _ = sitting(watch, **{"selectedChapter=1020": empty})
    check(f"...until it has been empty for more than {oar_watch.TOO_OLD} days: then its rules have left it",
          (wrong, watch.rules["102-001-0005"]) == ([], ("-", DAY2, "5")))
    watch = fresh()
    wrong, _ = sitting(watch, **{"selectedChapter=1020": empty})
    check("a chapter that never had a rule may be empty: that is a reading like any other",
          (wrong, watch.read["102"], watch.of("102")) == ([], DAY2, []))
    watch = fresh()
    watch.see("102", {"102-001-0005": ("5",)}, "2026-12-20")
    wrong, _ = sitting(watch, **{"selectedChapter=1020": SITE_ERROR})
    check("one error page of the site is a warning and the others are read",
          (len(wrong), wrong[0].failing, watch.read["101"]) == (1, False, DAY2))
    check("...and it names the remedy for a chapter that has ended", "no longer offers" in str(wrong[0]))
    watch = fresh()
    wrong, _ = sitting(watch, **{"selectedChapter=1020": SITE_ERROR})
    check("an error page for a chapter that has never been read fails: no earlier reading covers for it",
          [w.failing for w in wrong] == [True] and "102" in str(wrong[0]))
    watch = fresh()
    wrong, _ = sitting(watch, **{"selectedChapter=1020": REFUSAL})
    check("a sitting that ends at a chapter never read fails: nothing else covers it",
          [w.failing for w in wrong] == [True] and "102" not in watch.read.values() and watch.read["102"] == "")
    watch = fresh()
    spent = Pretend(lambda url: next(a for part, a in pages.items() if part in url))
    spent.site.cap = 1
    wrong = oar_watch.read(watch, addresses, spent.site, DAY2)
    check("the sitting's own limit is no chapter's failure: the next one in turn was not asked for, so no red run",
          ([w.failing for w in wrong], watch.failed, len(spent.seen), watch.read["101"])
          == ([False], {}, 1, "2026-12-14"))
    watch = fresh()
    watch.follow(addresses)
    watch.see("102", {}, "2026-12-01")
    watch.failed.update({"101": "2027-01-10", "102": "2027-01-17", "103": "2027-01-03"})
    _, asked = sitting(watch)
    check("among the chapters whose last try failed, the one that failed longest ago comes first, "
          "so one that fails every week cannot hide another for good", asked == ["100", "103", "101", "102"])


def _a_catalog_without_listings(check):
    saved = []
    watch = watch_over("101")
    watch.see("101", {A: ("5",)}, DAY1)
    watch.save = lambda: saved.append(True)
    record = type("Record", (), {"load": staticmethod(lambda: watch)})

    asked = []

    def no_site():
        asked.append(True)
        return Pretend(lambda url: REFUSAL).site
    with standing_in(Watch=record, listing_addresses=lambda: {}, RulesSite=no_site):
        try:
            code, lines = said(oar_watch.cmd_read)
        except ValueError as e:    # it went on with no chapter left
            code, lines = None, [str(e)]
    check("a catalog that gives no listing address is an error, and the record is left alone",
          code == 1 and lines[0].startswith("::error") and not asked and not saved and A in watch.rules)


def _what_a_reading_brought(check):
    watch = watch_over("101")
    before = dict(watch.rules)
    watch.see("101", {A: ("5",), B: ("7",), C: ("10",)}, DAY1)
    check("a first reading brings no news", oar_watch.news(before, watch.rules) == {})
    before = dict(watch.rules)
    watch.see("101", {A: ("6",), B: ("7",), E: ("8",)}, DAY2)
    check("a reading's news are the new versions, the rules that left and the rules that came",
          oar_watch.news(before, watch.rules) == {"new version": [A], "no longer listed": [C], "newly listed": [E]})


@contextlib.contextmanager
def standing_in(**changed):
    """`oar_watch` with other names for a while: a command reads its files and the site through them."""
    saved = {name: getattr(oar_watch, name) for name in changed}
    vars(oar_watch).update(changed)
    try:
        yield
    finally:
        vars(oar_watch).update(saved)


def said(command) -> tuple:
    """(exit code, the lines printed)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = command()
    return code, out.getvalue().splitlines()


def _what_the_command_prints(check):
    watch = watch_over("101")
    watch.see("101", {A: ("5",), B: ("7",)}, DAY1)
    many = [f"101-002-{i:04d}" for i in range(300)]
    watch.see("101", {A: ("6",), **{n: ("1",) for n in many}}, DAY2)
    watch.rules[C] = oar_watch.Rule("9", "-", "old")
    record = type("Record", (), {"load": staticmethod(lambda: watch)})
    docs = {A: Document(), B: Document(), C: Document()}
    with standing_in(Watch=record, documents=lambda: docs, load_texts=lambda: {}):
        code, lines = said(oar_watch.cmd_report)
    text = "\n".join(lines)
    check("a text nobody noted the version of is not called older: its version is not known",
          code == 0 and f"  {C}  listed 9, ours not known, seen -" in lines and "older" not in text)
    check("the changed rules come with what to do", "src/reingest_oar.py --run" in text)
    unlisted = text.find("a person decides: only the Bulletin changes a rule's status (ADR 0006)")
    missing = text.find("src/catalog_oar.py --discover`, then `src/ingest_oar.py --ingest <chapter>")
    check("after the changed rules come the ones no list names, then the ones without a document",
          0 <= text.find(f"  {A}") < unlisted < text.find(f"  {B}") < missing < text.find(many[0]))
    check("...every number of them", all(f"  {n}" in lines for n in many))


def _which_chapters_have_a_listing(check, folder):
    catalog, site = folder / "oar.yml", oar_watch.RULES_SITE
    address = site + "displayChapterRules.action?selectedChapter="
    catalog.write_text(json.dumps({"chapters": [
        {"chapter": "101", "url": address + "31"},
        {"chapter": "102", "url": address + "32", "not_in_oard_dropdown": True},
        {"chapter": "103", "url": site + "ruleSearch.action"},
        {"chapter": "624", "url": site + "ruleSearch.action", "not_in_oard_dropdown": True}]}))
    check("a chapter has a listing when the catalog has its address and the site still offers the chapter",
          oar_watch.listing_addresses(catalog) == {"101": address + "31"})
    held = {f"{c}-001-0005": Document() for c in ("101", "102", "103", "104", "624")}
    check("a chapter with documents that nothing would watch is caught, unless the site does not offer it",
          oar_watch.forgotten(held, catalog) == ["103", "104"])


def _which_version_our_text_is(check, folder):
    site, path = oar_watch.RULES_SITE, folder / "oar-texts.tsv"
    check("before the first ingest nothing is noted", oar_watch.load_texts(path) == {})
    oar_watch.texts_taken({B: site + "viewSingleRule.action;JSESSIONID_OARD=x!-1?ruleVrsnRsn=7",
                           A: site + "viewSingleRule.action?ruleVrsnRsn=6"}, DAY1, path)
    oar_watch.texts_taken({A: site + "viewSingleRule.action?ruleVrsnRsn=9"}, DAY2, path)
    check("an ingest notes which version its text is from, and when; the last one counts",
          oar_watch.load_texts(path) == {A: ("9", DAY2), B: ("7", DAY1)})
    check("...one line for a rule, in order, so two ingests of different rules can be merged",
          [x for x in path.read_text().splitlines() if not x.startswith("#")] == [f"{A}\t9\t{DAY2}", f"{B}\t7\t{DAY1}"])
    oar_watch.texts_taken({A: site + "view.action?ruleNumber=" + A}, DAY3, path)
    check("a text from an address that names no version takes the old note away: nobody knows which version it is",
          oar_watch.load_texts(path) == {B: ("7", DAY1)})
    path.write_text(path.read_text() + f"{C}\t10\n")
    try:
        oar_watch.load_texts(path)
        check("a line that lost a column is refused", False)
    except ValueError as e:
        check("a note that lost a column is refused, and named", C in str(e))


def _what_the_documents_say(check, folder):
    def document(name, status, rsn=""):
        query = f"viewSingleRule.action?ruleVrsnRsn={rsn}" if rsn else "view.action?ruleNumber=x"
        (folder / f"{name}.md").write_text(f'---\nsource_url: "{oar_watch.RULES_SITE}{query}"\nstatus: {status}\n---\n'
                                           "status: current\n")
        return folder / f"{name}.md"
    found = oar_watch.documents([document(f"oar-{A}", "current"), document(f"oar-{B}", "repealed"),
                                 document(f"oar-{C}-v11", "repealed", 11), document(f"oar-{C}-v10", "current", 10),
                                 document(f"oar-{D}", "superseded")])
    check("a document says which version it is pinned to and whether the rule is served here as in force",
          found == {A: ("", True), B: ("", False), C: ("10,11", True), D: ("", False)})


# The weekly run's `gh`, without a network: the pull requests are in a file, and `--jq` is jq's own.
GH = """#!/usr/bin/env python3
import json, os, subprocess, sys
state, args = json.load(open(os.environ["GH_STATE"])), sys.argv[1:]
def option(name): return args[args.index(name) + 1]
if args[1] in state["fails"]:
    sys.exit("HTTP 502")
if args[1] == "list":
    found = [p for p in state["prs"] if p["state"] == "OPEN" and p["branch"] == option("--head")]
elif args[1] == "view":
    found = next(p for p in state["prs"] if str(p["number"]) == args[2])
else:
    state["prs"].append({"number": len(state["prs"]) + 1, "branch": option("--head"), "state": "OPEN",
                         "isCrossRepository": False})
    json.dump(state, open(os.environ["GH_STATE"], "w"))
    sys.exit()
subprocess.run(["jq", "-r", option("--jq")], input=json.dumps(found), text=True, check=True)
"""
# The toolkit's script: merges the branch's own pull request when its checks are green.
MERGE = """import json, os, subprocess
state = json.load(open(os.environ["GH_STATE"]))
if state["green"]:
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], check=True)
    for p in state["prs"]:
        if not p["isCrossRepository"]:
            p["state"] = "MERGED"
    json.dump(state, open(os.environ["GH_STATE"], "w"))
"""


class Sundays:
    """The weekly workflow's own steps, with a real git, a pretend `gh` and a reading that adds a line."""

    def __init__(self, folder: Path):
        self.folder, self.weeks = folder, 0
        self.job = yaml.safe_load((REPO_ROOT / ".github/workflows/rules-watch.yml").read_text())["jobs"]["read"]
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}", "GH_STATE": str(folder / "gh.json"),
                    "GITHUB_ENV": str(folder / "env"), "GITHUB_STEP_SUMMARY": str(folder / "summary")}
        (folder / "gh").write_text(GH)
        (folder / "gh").chmod(0o755)
        self.gh(prs=[], green=True, fails=[])
        seed = folder / "seed"
        for name, text in (("_meta/oar-watch.tsv", ""), (".gitignore", ".toolkit/\n"), ("src/oar_watch.py",
                           "open('_meta/oar-watch.tsv', 'a').write('read\\n')\n")):
            (seed / name).parent.mkdir(parents=True, exist_ok=True)
            (seed / name).write_text(text)
        self.git("init", "-q", "--bare", "-b", "main", "origin.git")
        self.git("init", "-q", "-b", "main", "seed")
        self.git("-C", "seed", "add", "-A")
        self.git("-C", "seed", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "as it is")
        self.git("-C", "seed", "push", "-q", "../origin.git", "main")

    def git(self, *args) -> str:
        return subprocess.run(["git", *args], cwd=self.folder, env=self.env, check=True,
                              capture_output=True, text=True).stdout

    def gh(self, **changed) -> dict:
        path = self.folder / "gh.json"
        state = {**(json.loads(path.read_text()) if path.exists() else {}), **changed}
        path.write_text(json.dumps(state))
        return state

    def readings(self, branch: str = "main") -> int:
        return self.git("--git-dir", "origin.git", "show", f"{branch}:_meta/oar-watch.tsv").count("read")

    def run(self, **changed) -> tuple:
        """One week: (whether the run is red, what it printed)."""
        self.gh(**changed)
        self.weeks += 1
        work = f"work{self.weeks}"
        self.git("clone", "-q", "--depth", "1", f"file://{self.folder}/origin.git", work)
        script = self.folder / work / ".toolkit/.github/scripts/merge_gated_pr.py"
        script.parent.mkdir(parents=True)
        script.write_text(MERGE)
        (self.folder / "env").write_text("")
        red, out, env = False, "", dict(self.env)
        for step in self.job["steps"]:
            when = step.get("if", "")
            if "run" not in step or step["run"].startswith("pip ") or (red and "always()" not in when):
                continue
            if "env.STILL_OPEN != ''" in when and "STILL_OPEN" not in env:
                continue
            values = {name: "true" if name == "HAVE_BOT_TOKEN" else "x" if "${{" in str(v) else str(v)
                      for name, v in step.get("env", {}).items()}
            done = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
                                  cwd=self.folder / work, env={**env, **values}, capture_output=True, text=True)
            red, out = red or done.returncode != 0, out + done.stdout
            env.update(line.split("=", 1) for line in (self.folder / "env").read_text().splitlines())
        return red, out


def _errors(out: str) -> str:
    return "\n".join(line for line in out.splitlines() if line.startswith("::error"))


def _the_weekly_run_lands(check, folder):
    def sundays(name):
        (folder / name).mkdir()
        return Sundays(folder / name)
    week = sundays("good")
    check("the run is for main only: started on another branch it would merge that branch",
          week.job.get("if") == "github.ref == 'refs/heads/main'")
    red, _ = week.run()
    check("a good week: the record is on main and the run is green", (red, week.readings()) == (False, 1))

    week = sundays("stays-open")
    red, _ = week.run(green=False)
    check("a pull request whose checks are not green stays open, and that week is not red yet",
          (red, week.readings(), week.readings("chore/rules-watch")) == (False, 0, 1))
    red, out = week.run()
    check("the next reading goes on from that pull request's record, and the run is red and names it",
          (red, week.readings("chore/rules-watch")) == (True, 2) and "#1" in _errors(out))

    week = sundays("merges-after-all")
    week.run(green=False)
    red, out = week.run(green=True)
    check("a pull request left open that this run merged leaves nothing to do: the run is green",
          (red, week.readings(), _errors(out)) == (False, 2, "") and "::notice" in out)

    week = sundays("no-answer")
    week.run(green=False)
    red, out = week.run(green=True, fails=["view"])
    check("...but not when GitHub does not say that it was merged", red and "#1" in _errors(out))

    week = sundays("fork")
    fork = {"number": 1, "branch": "chore/rules-watch", "state": "OPEN", "isCrossRepository": True}
    red, out = week.run(prs=[fork])
    check("a fork's pull request from a branch of the same name is not the last reading's",
          (red, week.readings()) == (False, 1) and len(week.gh()["prs"]) == 2)

    week = sundays("github-down")
    red, out = week.run(fails=["list"])
    check("when GitHub does not say which pull request is open, nothing is read and an error says why",
          red and "GitHub" in _errors(out) and week.readings() == 0 and "nothing was read" in out)

    week = sundays("no-pr")
    red, out = week.run(fails=["create"])
    check("when no pull request can be opened, the error names the branch with the reading and the secret",
          red and all(word in _errors(out) for word in ("chore/rules-watch", "DRIFT_BOT_TOKEN")))


def selftest() -> int:
    import tempfile
    check = Checks()
    _the_states_of_a_rule(check)
    _the_listing_as_it_was_read(check)
    _the_two_lists(check)
    with tempfile.TemporaryDirectory() as t:
        _the_file(check, Path(t))
        _which_version_our_text_is(check, Path(t))
        _a_write_that_breaks_off(check, Path(t))
        _which_chapters_have_a_listing(check, Path(t))
        _what_the_documents_say(check, Path(t))
        _the_weekly_run_lands(check, Path(t))
    _the_weekly_reading(check)
    _a_catalog_without_listings(check)
    _what_a_reading_brought(check)
    _what_the_command_prints(check)
    return check.report("oar_watch selftest")


if __name__ == "__main__":
    raise SystemExit(selftest())
