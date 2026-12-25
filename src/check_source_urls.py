#!/usr/bin/env python3
"""Check the `source_url`s this corpus publishes (#435).

  python3 src/check_source_urls.py              # weekly job: network, bounded
  python3 src/check_source_urls.py --check      # PR gate, OFFLINE: coverage arithmetic + wiring
  python3 src/check_source_urls.py --selftest   # PR gate, OFFLINE (loopback server only)
  python3 src/check_source_urls.py --dry-run    # print this week's plan, fetch nothing

WHY THIS EXISTS. The weekly lychee scan no longer reads verbatim documents (their body links
are copies of third-party text, and a dead URL in a faithful copy is accurate). What IS ours
in those documents is their frontmatter `source_url` -- the link we tell a reader to cite.
Something has to keep checking those.

WHO CHECKS WHICH (`--check` prints the live figures). The drift job fetches and hashes the
`source_url`s in `_meta/sources/*.yml`. This script answers for all the others:

  * RULE LINKS, the address a rule document carries as its `source_url` (42,904 on 2026-12-24),
    are answered from the record of the weekly watch, `_meta/oar-watch.tsv` (`oar_watch.py`), which
    holds what the state's chapter listings name. That takes no request at all.
    OK MEANS LISTED, NOT OPENED. A listing cannot tell whether the address opens the rule. The site
    sends a number that several of its records share to its search page (#439; the 39 known ones
    are linked by version number). Such a link shows when the rule is next refreshed, because
    its division prints two rules of that number and `reingest_oar.py` will not choose.
    ABOUT 2,800 LINKS ARE ON NO LISTING: repealed and renumbered rules, older versions, temporary
    rules that have run out, and chapter 624, which the site has no listing for. The site keeps a
    page for most of them but not for all: on 2026-11-05 nineteen links to temporary rules that had
    run out ended on its search page. OPENED_PER_WEEK of these links are opened each week, others
    each time, through `rules_site.py`. That is a SAMPLE, enough to notice when the site stops
    keeping such pages; one round through all of them takes years, and until its turn comes such a
    link gets no answer here. It is small because the state's firewall refuses some single rule
    pages at present.
  * EVERYTHING ELSE (executive orders, DEQ records) is opened every week. A wall-clock
    `--deadline-minutes` stops that part and lists what it did NOT reach as NOT CHECKED: a run
    that ran out of time says so, it does not report the rest as fine.

STATUS MEANINGS, for the pages opened outside the rules site. A page that ends in a 2xx is ok.
404/410 and a redirect that cannot be followed (loop, no Location) FAIL at once; DNS and TLS
failures FAIL after RETRY_WAITS retries with backoff (exit 1).
COULD NOT CHECK (owner decision 2026-11-18): when the upstream fetch cannot be completed -- a
timeout, a refused or reset connection or a 5xx on the last attempt (after the retries), a 429 from a host not in
KNOWN_BLOCKED ("throttled"), a host recorded in KNOWN_BLOCKED ("blocked"), a URL the deadline did
not reach ("not checked") -- the result says nothing about the page. Each is listed, emitted as a
`::warning title=source-urls could not check::` annotation (first 20, then a count), and the job
exits 0 when nothing really failed. Over 2026-10-19..11-16 the weekly job went red on different
URLs every week, all of which answered from elsewhere. Only real dead links exit 1; 403 is a FAIL,
because a 403 cannot be told from a withdrawn page. KNOWN_BLOCKED is the federal-reference
mechanism: a host that refuses our runners with a recorded status is reported unverifiable,
and only while it keeps answering that exact status. A page that redirects into the state's rules site or records
server is "blocked" too: the redirect is not followed, since only `rules_site.py` asks those.

RULE LINKS have one entry that sums them up. It is NOT CHECKED while the watch has no recent reading
of a chapter, and says of how many links nothing is known. Turning red over a listing that cannot be
read is the watch's part (`rules-watch.yml`). Of the sample opened at the rules site, a link that ends
on the search page is a FAIL. An error page or a 404 is asked for once more; twice is a FAIL too, or
COULD NOT CHECK if the sitting there ends before the site has given another page as it should. The
page at which it ends (a refusal, a site in trouble) is NOT CHECKED.

ESCALATION (#462). `--previous-record FILE` / `--record-out FILE` carry a small JSON record of the
URLs that were "could not check" (throttled) between weekly runs; a URL in both this run's record
and the previous one fails the job (exit 1), naming both dates. A missing or unreadable record is
"no previous run" with a `::notice`. See `evaluate_escalation` for exactly which verdicts count.
The scheduled `source-urls` job passes them (artifact `source-urls-record`; `--check` fails if it stops).

Network-dependent, so it runs in the weekly `check-links` workflow, never as a per-PR gate.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import errno
import json
import http.server
import math
import os
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from ingest_lib import OnlyThePoliteReader, leave_to_the_polite_reader
from oar_ids import PINNED_ADDRESS, PLAIN_ADDRESS
from oar_watch import TOO_OLD, Watch
from rules_site import BASE as RULES_SITE, RulesSite, SittingOver, WrongPage

ROOT = Path(__file__).resolve().parent.parent
UA = ("OregonAI-corpus-bot/0.1 (+https://github.com/OregonAI/executive-regulatory-frameworks; "
      "civic corpus link check)")

OPENED_PER_WEEK = 5    # rule links no listing vouches for that are opened each week, others each time
TIMEOUT = 30
PAUSE = 0.25           # seconds each worker waits after a request
WORKERS = 4
DEADLINE_MINUTES = 40

# TRANSIENT FAULTS (#437), at the hosts opened here (`rules_site.py` has its own, slower manners).
# A host may refuse some connections, time out or answer 5xx for a while: www.oregon.gov gave 18
# HTTP 503s on 2026-10-26, and every page was there the week after. A refused/reset connection, a
# timeout or a 5xx is retried with growing waits (3 attempts in all); if the LAST attempt is still
# one of those, the URL is "could not check" (a warning), not dead. A REFUSAL or RESET (only
# those) also puts the HOST on a shared cool-down, so every worker pauses instead of keeping the
# burst going; a timeout or 5xx only makes the retrying worker sleep before its own retry.
# 404/410/403/429 and a redirect loop are answers, not faults: never retried.
RETRY_WAITS = (2, 6)   # seconds before attempt 2 and attempt 3
# BUDGET. `--check` requires
#   URLs opened every week * SECONDS_PER_URL / workers + RETRY_ALLOWANCE_S <= deadline.
# Both figures were measured on 2026-10-07 (run 37571625562), when this part opened the rules too:
# 2,313 URLs took ~39.5 min on 4 workers, i.e. 4.1 s per URL per worker slot, pause included, and
# 72 connections were refused. They are an upper bound for the hosts that are left.
# RETRY_ALLOWANCE_S: the host-wide cool-down stops ALL workers, so its waits are serial wall clock,
# not divided by workers: 72 refusals, each costing 2 + 6 s, is 72 x 8 = 576 s (an upper bound:
# overlapping cool-downs merge, they do not add). WORST CASE, stated: every sleep is bounded by the
# deadline check before each URL, so a host that refuses everything cannot run past the deadline by
# more than the URL in flight, 3 attempts x TIMEOUT + 8 s of waits = 98 s. The rest of the window is
# then reported not-checked (a warning, never ok). With the few links opened at the rules site after
# it (at most 20 minutes and one answer) that is about 63 min of a 75-minute job.
SECONDS_PER_URL = 4.1
EXPECTED_REFUSALS = 72   # refusals seen in run 37571625562
RETRY_ALLOWANCE_S = EXPECTED_REFUSALS * sum(RETRY_WAITS)

# host -> {"status", "since", "evidence"}. Empty today: nothing is recorded as refusing our
# runners. An entry is a fact about OUR ACCESS, never about upstream; see the module docstring.
KNOWN_BLOCKED: dict[str, dict] = {}

FM = re.compile(r"\A---\r?\n(.*?)\r?\n---", re.S)
SRC = re.compile(r"^source_url:[ \t]*(.*?)[ \t]*$", re.M)


def _source_url(text: str) -> str | None:
    m = FM.match(text)
    if not m:
        return None
    mm = SRC.search(m.group(1))
    if not mm:
        return None
    v = mm.group(1).strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        v = v[1:-1]
    return v or None


def document_urls(root: Path = ROOT) -> dict[str, list[str]]:
    """{source_url: [document paths]} over every markdown document, hidden dirs and
    `_meta/` (templates, snapshots) excluded -- they are not published documents."""
    urls: dict[str, list[str]] = defaultdict(list)
    for dirpath, dirs, files in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (rel_dir == "." and d == "_meta"))
        for f in sorted(files):
            if not f.endswith(".md"):
                continue
            p = Path(dirpath, f)
            u = _source_url(p.read_text(encoding="utf-8", errors="replace"))
            if u:
                urls[u].append(p.relative_to(root).as_posix())
    return urls


def manifest_urls(root: Path = ROOT) -> set[str]:
    out = set()
    for f in sorted((root / "_meta" / "sources").glob("*.yml")):
        for s in (yaml.safe_load(f.read_text()) or {}).get("sources", []) or []:
            if s.get("url"):
                out.add(s["url"])
    return out


RULE_LINK = re.compile(f"{PLAIN_ADDRESS}|{PINNED_ADDRESS}")


def rule_links(docs) -> dict[str, dict[str, str]]:
    """{chapter: {url: what the chapter's listing names when the link is good}}: the rule number of
    a plain address, the version number of one pinned to a version."""
    links: dict[str, dict[str, str]] = defaultdict(dict)
    for url, paths in docs.items():
        m = RULE_LINK.fullmatch(url)
        if m:
            chapter = m.group(1)[:3] if m.group(1) else paths[0].split("/")[1]
            links[chapter][url] = m.group(1) or m.group(2)
    return links


def check_rule_links(links, watch: Watch, day: str, week: int, site: RulesSite) -> dict[str, tuple[str, str]]:
    """-> {url: (verdict, detail)}: the rule links as the watch's record answers for them on `day`,
    and a few of those that no listing vouches for as the site does. One entry, RULES_SITE, sums up."""
    results: dict[str, tuple[str, str]] = {}
    unlisted, unread, listed, opened = [], [], 0, 0
    for chapter, urls in sorted(links.items()):
        listing = watch.listing(chapter, day) if chapter in watch.read else {}
        if listing is None:
            unread.append(chapter)
            continue
        vouched = {n for n, versions in listing.items() if len(versions) == 1}.union(*listing.values())
        for url, name in sorted(urls.items()):
            if name in vouched:
                results[url] = ("ok", f"on the listing of chapter {chapter}, read {watch.read[chapter]}")
                listed += 1
            else:
                unlisted.append(url)
    doubtful, ended = [], ""
    for i in range(min(OPENED_PER_WEEK, len(unlisted))):
        url = unlisted[(week * OPENED_PER_WEEK + i) % len(unlisted)]
        try:
            site.rule_page(url)
            results[url] = ("ok", "opened")
            doubtful.clear()
        except WrongPage as e:
            results[url] = ("fail", str(e))
            doubtful += [] if e.certain else [url]
        except SittingOver as e:
            ended = str(e)
            results[url] = ("not-checked", ended)
            break
        opened += 1
    if ended:   # a site in trouble sends error pages too, so those it ended on prove no dead link
        results.update({u: ("throttled", results[u][1]) for u in doubtful})
    said = [ended] if ended else [f"one sign of trouble forgiven ({site.trouble})"] if site.trouble else []
    said.append(f"{listed} link(s) on the chapter listings the watch has read, {len(unlisted)} on none, "
                f"{opened} of these opened with {site.requests} request(s)")
    if unread:
        said.append(f"nothing known of {sum(len(links[c]) for c in unread)} link(s): no reading of the last {TOO_OLD} "
                    f"days for chapter(s) {' '.join(unread)}")
    results[RULES_SITE] = ("not-checked" if unread else "ok", "; ".join(said))
    return results


def rule_link_problems(pages) -> list[str]:
    """Pure: which addresses at the rules site this check would take for ordinary pages."""
    stray = [u for u in pages if u.startswith(RULES_SITE)]
    return [f"{len(stray)} address(es) at the rules site are not rule links and would be opened four at a "
            f"time, e.g. {stray[0]}; teach `rule_links` that shape"] if stray else []


def classify(status: int, host: str) -> str:
    """ok | blocked | throttled | fail  (blocked only for a host whose RECORDED status this is)."""
    known = KNOWN_BLOCKED.get(host)
    if known and status == known["status"]:
        return "blocked"
    if status == 429:
        return "throttled"
    return "ok" if status < 400 else "fail"


RETRIED: dict[str, int] = {}       # url -> retries it needed (reported by main)
_COOLDOWN: dict[str, float] = {}   # host -> monotonic time before which nobody sends to it
_LOCK = threading.Lock()


def _note_transient(host: str, wait: float) -> None:
    with _LOCK:
        _COOLDOWN[host] = max(_COOLDOWN.get(host, 0.0), time.monotonic() + wait)


def _wait_cooldown(host: str) -> None:
    with _LOCK:
        until = _COOLDOWN.get(host, 0.0)
    delay = until - time.monotonic()
    if delay > 0:
        time.sleep(delay)


def _is_refusal(e: BaseException) -> bool:
    """A refused or reset connection: the host pushing back on a burst (not a slow page or a 5xx)."""
    r = e.reason if isinstance(e, urllib.error.URLError) else e
    return isinstance(r, (ConnectionRefusedError, ConnectionResetError))


def _is_timeout(e: BaseException) -> bool:
    r = e.reason if isinstance(e, urllib.error.URLError) else e
    return isinstance(r, (TimeoutError, socket.timeout))


def budget_problem(n_urls: int, workers: int = WORKERS, deadline_minutes: float = DEADLINE_MINUTES):
    """None when n_urls fit the deadline with the retry allowance, else the reason."""
    need = n_urls * SECONDS_PER_URL / workers + RETRY_ALLOWANCE_S  # allowance is serial: it stalls every worker
    if need > deadline_minutes * 60:
        return (f"{n_urls} URLs need ~{need / 60:.1f} min ({SECONDS_PER_URL}s/URL over {workers} workers "
                f"+ {RETRY_ALLOWANCE_S}s retry allowance), over the {deadline_minutes:g}-minute deadline")
    return None


class _Chain(urllib.request.HTTPRedirectHandler):
    """Records every redirect target, so the detail of a fault can say which hop it happened on."""

    def __init__(self):
        self.seen: list[str] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.seen.append(newurl)
        leave_to_the_polite_reader(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _after_hop(chain: list[str]) -> str:
    """' (after redirect to <last hop>)' or ''. Detail only: a hop never decides the verdict."""
    return f" (after redirect to {chain[-1]})" if chain else ""


def fetch(url: str, waits=RETRY_WAITS) -> tuple[str, str]:
    """-> (verdict, detail). Transport errors and 5xx are retried after each of `waits` seconds
    (shared per-host cool-down); never raises."""
    host = urllib.parse.urlsplit(url).hostname or ""
    last = ""
    last_code: int | None = None
    inconclusive = False  # the LAST attempt ended in a refusal, reset or timeout: not an answer about the page
    # (chosen: the LAST attempt decides, not all of them; a refusal then a DNS failure is a fail)
    attempts = len(waits) + 1
    for attempt in range(attempts):
        _wait_cooldown(host)
        if attempt:
            with _LOCK:
                RETRIED[url] = attempt
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
        chain = _Chain()
        try:
            with urllib.request.build_opener(chain).open(req, timeout=TIMEOUT) as r:
                r.read(1)  # the body starts; the headers alone prove less
                return classify(r.status, host), f"HTTP {r.status}"
        except OnlyThePoliteReader as e:     # not followed, so nothing is known of where it leads
            return "blocked", str(e)
        except urllib.error.HTTPError as e:
            if 300 <= e.code < 400:
                return "fail", f"HTTP {e.code} (redirect not followed)"
            if e.code < 500:
                return classify(e.code, host), f"HTTP {e.code}"
            last, last_code = f"HTTP {e.code}{_after_hop(chain.seen)}", e.code
        except Exception as e:  # noqa: BLE001 -- reported, not raised
            last, last_code = f"{type(e).__name__}: {e}{_after_hop(chain.seen)}", None
            inconclusive = _is_refusal(e) or _is_timeout(e)
            if _is_refusal(e) and attempt < attempts - 1:
                _note_transient(host, waits[attempt])
                continue
        if attempt < attempts - 1:
            time.sleep(waits[attempt])
    if last_code is not None:  # a 5xx on the last attempt is an answer: a host recorded as returning it is blocked
        v = classify(last_code, host)  # a 5xx that never cleared is the host failing, not a dead link
        return ("throttled" if v == "fail" else v), f"{last} (after {attempts} attempts)"
    if inconclusive:  # the last attempt was refused/reset/timed out: about our access, not about the page
        return "throttled", f"{last} (after {attempts} attempts; could not check)"
    return "fail", f"{last} (after {attempts} attempts)"


def run_fetches(urls, workers: int = WORKERS, deadline: float | None = None, fetcher=fetch, pause: float = PAUSE):
    """-> {url: (verdict, detail)}; a url the deadline stopped us before is `not-checked`."""
    results: dict[str, tuple[str, str]] = {}
    RETRIED.clear()

    def one(u):
        if deadline is not None and time.monotonic() > deadline:
            return u, ("not-checked", "deadline reached before this URL")
        r = fetcher(u)
        time.sleep(pause)
        return u, r

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        for u, r in ex.map(one, urls):
            results[u] = r
    return results


def coverage(root: Path = ROOT):
    """(every document's url, the drift job's urls, the urls to open here every week)"""
    docs = document_urls(root)
    man = manifest_urls(root)
    pages = sorted(u for u in docs if u not in man and not RULE_LINK.fullmatch(u))
    return docs, man, pages


def _week(today: dt.date | None = None) -> int:
    return (today or dt.date.today()).toordinal() // 7


def lychee_wiring_problems(wf: dict) -> list[str]:
    """Pure: what is wrong with how the parsed check-links workflow calls lychee."""
    bad = []
    lychee = next((j.get("with", {}) for j in wf["jobs"].values() if "check-links.yml" in str(j.get("uses", ""))), {})
    if int(lychee.get("max-retries", 0)) < 3 or float(lychee.get("retry-wait-time", 0)) < 2:
        bad.append("check-links.yml gives lychee no retries (max-retries >= 3, retry-wait-time >= 2); "
                   "a refused connection on one curated link would turn the run red (#437)")
    # DRIFT.md lists hundreds of rule links and lychee opened them all within half a minute.
    skipped = str(lychee.get("exclude-urls", "")).split()
    opened = [a for a in ("view.action?ruleNumber=101-001-0005", "viewSingleRule.action?ruleVrsnRsn=328381",
                          "displayChapterRules.action?selectedChapter=36")
              if not any(re.search(p, RULES_SITE + a) for p in skipped)]
    if opened:
        bad.append(f"check-links.yml lets lychee open pages of the rules site ({opened[0]}); exclude the whole site "
                   "(exclude-urls), src/check_source_urls.py answers for the rule links from the chapter listings")
    if "accept-codes" in lychee:
        bad.append("check-links.yml sets accept-codes; widening it hides real failures (#437)")
    return bad


_SCHEDULE_ONLY = "github.event_name == 'schedule'"


def _conjuncts(step: dict) -> list[str]:
    """A step's `if` split on `&&`, each part whole and trimmed, so that a part must BE
    `always()` or the schedule test (a substring match would accept `!always()` or `... || true`)."""
    text = " ".join(str(step.get("if", "")).replace("${{", " ").replace("}}", " ").split())
    return [part.strip() for part in text.split("&&")]


def _norm_path(path: str) -> str:
    """A workflow path with the two spellings of the runner temp folder made equal, quotes dropped."""
    return str(path).replace("${{ runner.temp }}", "$RUNNER_TEMP").replace('"', "").strip()


def record_wiring_problems(wf: dict, script_text: str | None = None) -> list[str]:
    """(#462): what is wrong with how the weekly job carries the escalation record from one
    scheduled run to the next. The job that runs this script must (1) fetch the last scheduled
    run's record BEFORE it, (2) pass --previous-record and --record-out, (3) save the record
    AFTER it with `if: always()` (a failed escalation run must still record, or the next run
    cannot see two in a row), and (4) do (1) and (3) on the schedule only, never on a pull request;
    and the two halves must meet: (5) the upload's artifact name is the one the fetch script
    downloads (read from the script text, `src/fetch_previous_record.sh` unless given), (6) the
    upload sets `if-no-files-found: ignore`, (7) the upload path is the file --record-out writes,
    (8) --previous-record is record.json in the fetch script's output folder. Both `--flag path`
    and `--flag=path` are read; a flag whose path cannot be read is itself a problem."""
    jobs = [j for j in wf["jobs"].values()
            if any("src/check_source_urls.py" in (s.get("run") or "") for s in j.get("steps", []))]
    if not jobs:
        return []  # the "does not run" problem is reported by check() itself
    steps = jobs[0]["steps"]
    at = next(i for i, s in enumerate(steps) if "src/check_source_urls.py" in (s.get("run") or ""))
    run = steps[at]["run"]
    bad = []
    for flag in ("--previous-record", "--record-out"):
        if flag not in run:
            bad.append(f"the source-urls step does not pass {flag}; the escalation record is never read or written (#462)")
    fetch = [s for s in steps[:at] if "fetch_previous_record.sh" in (s.get("run") or "")]
    save = [s for s in steps[at + 1:] if "actions/upload-artifact" in (s.get("uses") or "")]
    if not fetch:
        bad.append("no step before check_source_urls.py runs src/fetch_previous_record.sh; "
                   "the previous run's record is never restored (#462)")
    if not save:
        bad.append("no step after check_source_urls.py uploads the record (actions/upload-artifact) (#462)")
    elif "always()" not in _conjuncts(save[0]):
        bad.append("the record upload has no `if: always()`; a failed escalation run would not record, "
                   "so the next run could not see two in a row (#462)")
    for what, found in (("restore", fetch), ("upload", save)):
        if found and _SCHEDULE_ONLY not in _conjuncts(found[0]):
            bad.append(f"the record {what} step is not limited to `github.event_name == 'schedule'`; "
                       "only the weekly run may read or write the record (#462)")
    # The two halves must meet: a rename on one side would leave the record never found and the
    # escalation silently never firing.
    script_text = FETCH_SCRIPT.read_text() if script_text is None else script_text
    named = re.search(r'^name="([^"]+)"', script_text, re.M)
    if save:
        with_ = save[0].get("with") or {}
        if not named or with_.get("name") != named.group(1):
            bad.append("the record upload's artifact name is not the one src/fetch_previous_record.sh downloads (#462)")
        if with_.get("if-no-files-found") != "ignore":
            bad.append("the record upload does not set `if-no-files-found: ignore`; a run that wrote no record "
                       "would fail on the upload (#462)")
        out = re.search(r"--record-out[\s=]+([^\s-]\S*)", run)
        if "--record-out" in run and not out:
            bad.append("the path after --record-out cannot be read, so the upload path cannot be checked (#462)")
        elif out and _norm_path(out.group(1)) != _norm_path(with_.get("path", "")):
            bad.append("the record upload path is not the file the check writes with --record-out (#462)")
    if fetch:
        folder = re.search(r"fetch_previous_record\.sh\s+(\S+)", fetch[0]["run"])
        prev = re.search(r"--previous-record[\s=]+([^\s-]\S*)", run)
        if "--previous-record" in run and not prev:
            bad.append("the path after --previous-record cannot be read, so it cannot be checked against the fetch folder (#462)")
        elif folder and prev and _norm_path(prev.group(1)) != _norm_path(folder.group(1)) + "/record.json":
            bad.append("--previous-record is not record.json in the folder src/fetch_previous_record.sh writes to (#462)")
    return bad


def check() -> int:
    """Offline. The arithmetic the weekly job's claim rests on, and its wiring."""
    docs, man, pages = coverage()
    links = rule_links(docs)
    n_links = sum(map(len, links.values()))
    print(f"  {len(docs)} distinct source_url(s) across {sum(len(v) for v in docs.values())} document(s)")
    print(f"  {n_links} are rule links in {len(links)} chapter(s), answered from the watch's record "
          f"(src/oar_watch.py); {OPENED_PER_WEEK} of those on no listing are opened each week")
    print(f"  {len(docs) - n_links - len(pages)} more are manifest URLs (drift job); {len(pages)} are opened here "
          f"every week: worst case {len(pages) * SECONDS_PER_URL / WORKERS / 60:.1f} min + "
          f"{RETRY_ALLOWANCE_S / 60:.1f} min retry allowance, deadline {DEADLINE_MINUTES} min")
    bad = rule_link_problems(pages)
    over = budget_problem(len(pages))
    if over:
        bad.append(f"the weekly run does not fit the deadline with retries: {over}")
    # THE NUMBERS ARE THE POINT: a zero-document population would be a green run that checked nothing.
    if not links or not pages:
        bad.append("no source_url population found; refusing to call that covered")
    wf = yaml.safe_load((ROOT / ".github/workflows/check-links.yml").read_text())
    steps = [s for j in wf["jobs"].values() for s in j.get("steps", [])]
    if not any("src/check_source_urls.py" in (s.get("run") or "") for s in steps):
        bad.append(".github/workflows/check-links.yml does not run src/check_source_urls.py")
    if "schedule" not in (wf.get(True) or wf.get("on") or {}):
        bad.append("check-links.yml has no schedule; the source_url check would only run by hand")
    bad += lychee_wiring_problems(wf)
    bad += record_wiring_problems(wf)
    for m in bad:
        print("FAIL", m, file=sys.stderr)
    return 1 if bad else 0


class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        code = {"/ok": 200, "/gone": 404, "/forbidden": 403, "/throttle": 429, "/boom": 500}.get(self.path)
        if self.path == "/loop":
            self.send_response(302)
            self.send_header("Location", "/loop")
            self.end_headers()
            return
        if self.path in ("/to503", "/todead"):  # a redirect whose target then fails
            self.send_response(302)
            self.send_header("Location", "/boom" if self.path == "/to503" else f"http://127.0.0.1:{_H.dead_port}/x")
            self.end_headers()
            return
        m = re.fullmatch(r"/(reset|boom)(\d)", self.path)
        if m:  # misbehave on the first N hits of this path, then answer 200
            _H.hits[self.path] += 1
            if _H.hits[self.path] <= int(m.group(2)):
                if m.group(1) == "reset":
                    self.close_connection = True
                    self.connection.close()
                    return
                self.send_response(500)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"no")
                return
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")
            return
        if self.path == "/torules":
            self.send_response(302)
            self.send_header("Location", RULES_SITE + "view.action?ruleNumber=101-001-0005")
            self.end_headers()
            return
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
            return
        self.send_response(code or 404)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")
        _H.agents.append(self.headers.get("User-Agent"))

    def log_message(self, *a):
        pass

    agents: list = []
    hits: dict = defaultdict(int)
    dead_port = 9


def _selftest_retries(eq, base: str) -> None:
    """#437: a transient transport fault is retried with backoff and only then a FAIL; the
    semantics of 404/403/429 and redirect loops are untouched (not retried)."""
    fast = (0.01, 0.01)
    # server resets (closes with no response) the first 2 connections, then serves 200
    _H.hits.clear()
    RETRIED.clear()
    v = fetch(base + "/reset2", waits=fast)
    eq("reset twice then 200 is ok", v[0], "ok")
    eq("...and it is counted as retried", RETRIED.get(base + "/reset2"), 2)
    # three resets with only two retries allowed: the host kept pushing back, which says nothing
    # about whether the page exists -> throttled (listed, warned), not a dead link
    _H.hits.clear()
    v = fetch(base + "/reset3", waits=fast)
    eq("reset on every attempt is throttled, not a dead link", v[0], "throttled")
    eq("...detail names the attempt count", "after 3 attempts" in v[1], True)
    # a port nothing listens on (ECONNREFUSED on every attempt) is the same
    dead = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H, bind_and_activate=False)
    dead.server_bind()
    try:
        v = fetch(f"http://127.0.0.1:{dead.server_address[1]}/ok", waits=fast)
        eq("connection refused on every attempt is throttled", v[0], "throttled")
        eq("...detail keeps the error type", "URLError" in v[1], True)
    finally:
        dead.server_close()
    # a timeout on every attempt is could-not-check too (a listener that accepts and never answers)
    hang = socket.socket()
    hang.bind(("127.0.0.1", 0))
    hang.listen(8)
    global TIMEOUT
    old_timeout, TIMEOUT = TIMEOUT, 0.2
    try:
        v = fetch(f"http://127.0.0.1:{hang.getsockname()[1]}/ok", waits=fast)
        eq("timeout on every attempt is throttled", v[0], "throttled")
    finally:
        TIMEOUT = old_timeout
        hang.close()
    # DNS failure is still a dead link
    real_gai = socket.getaddrinfo

    def _no_dns(*a, **k):
        raise socket.gaierror(-2, "Name or service not known")
    socket.getaddrinfo = _no_dns  # no network: a constructed DNS failure, not a real lookup
    try:
        eq("DNS failure is a fail", fetch("http://no-such-host.invalid/x", waits=fast)[0], "fail")
    finally:
        socket.getaddrinfo = real_gai
    eq("a refusal is recognised by type, not text",
       _is_refusal(urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, "x"))), True)
    # 5xx first, then 200
    _H.hits.clear()
    eq("500 then 200 is ok", fetch(base + "/boom1", waits=fast)[0], "ok")
    eq("a persistent 500 is could-not-check, not a dead link", fetch(base + "/boom", waits=fast)[0], "throttled")
    # non-transient answers are NOT retried
    for path in ("/gone", "/forbidden", "/throttle", "/loop"):
        RETRIED.clear()
        fetch(base + path, waits=fast)
        eq(f"{path} is not retried", RETRIED.get(base + path), None)
    # a real ECONNREFUSED: nothing listens, the listener appears 0.4s later
    # the port is bound (so nothing else can take it) but not listening: Linux refuses connections
    late = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H, bind_and_activate=False)
    late.server_bind()
    port = late.server_address[1]
    up = threading.Event()

    def _come_up():
        late.server_activate()
        up.set()
        late.serve_forever()
    timer = threading.Timer(0.4, _come_up)
    timer.daemon = True
    timer.start()
    try:
        v = fetch(f"http://127.0.0.1:{port}/ok", waits=(0.3, 0.6, 1.0))
        eq("connection refused, then the host comes up, is ok", v[0], "ok")
        eq("...with a counted retry", RETRIED.get(f"http://127.0.0.1:{port}/ok", 0) >= 1, True)
    finally:
        timer.cancel()
        if up.is_set():
            late.shutdown()
        late.server_close()
    # a refusal makes the HOST cool down, so the other workers back off too
    _COOLDOWN.clear()
    _note_transient("h.example", 5)
    eq("cooldown is recorded per host", "h.example" in _COOLDOWN and "other.example" not in _COOLDOWN, True)
    _COOLDOWN.clear()
    # ...and another worker really waits on it, while a different host does not
    _note_transient("127.0.0.1", 0.3)
    t0 = time.monotonic()
    th = threading.Thread(target=lambda: fetch(base + "/ok", waits=fast))
    th.start()
    th.join()
    eq("a cooled host delays another worker", time.monotonic() - t0 >= 0.28, True)
    _COOLDOWN.clear()
    _note_transient("other.example", 5)
    t0 = time.monotonic()
    fetch(base + "/ok", waits=fast)
    eq("a different host is not delayed", time.monotonic() - t0 < 0.25, True)
    _COOLDOWN.clear()
    # a recorded 5xx host is blocked (KNOWN_BLOCKED semantics), an unrecorded one fails
    KNOWN_BLOCKED["127.0.0.1"] = {"status": 500, "since": "t", "evidence": "t"}
    try:
        eq("recorded persistent 500 is blocked", fetch(base + "/boom", waits=fast)[0], "blocked")
    finally:
        del KNOWN_BLOCKED["127.0.0.1"]
    eq("unrecorded persistent 500 is could-not-check", fetch(base + "/boom", waits=fast)[0], "throttled")
    # only refusals/resets cool the host; a 500 does not
    _COOLDOWN.clear()
    fetch(base + "/boom", waits=fast)
    eq("a 5xx does not cool the whole host", _COOLDOWN, {})
    # the run reports how many URLs needed a retry
    RETRIED.clear()
    res = run_fetches([base + "/reset2", base + "/ok"], workers=2, pause=0, fetcher=lambda u: fetch(u, waits=fast))
    eq("run_fetches verdicts after retry", sorted(v[0] for v in res.values()), ["ok", "ok"])
    eq("retried count reported", len(RETRIED), 1)
    # the workflow wiring rules can fail
    good = {"jobs": {"l": {"uses": "./.github/workflows/check-links.yml", "with": {"max-retries": 3, "retry-wait-time": 2,
        "exclude-urls": f"^http://other/\n^{RULES_SITE}\n"}}}}
    eq("good lychee wiring has no problems", lychee_wiring_problems(good), [])
    for key, word in (("max-retries", "no retries"), ("exclude-urls", "lets lychee open")):
        less = {k: v for k, v in good["jobs"]["l"]["with"].items() if k != key}
        found = lychee_wiring_problems({"jobs": {"l": {"uses": "x/check-links.yml", "with": less}}})
        eq(f"lychee without {key} is a problem", (found != [], all(word in m for m in found)), (True, True))
    good["jobs"]["l"]["with"]["accept-codes"] = "200..=599"
    eq("accept-codes is a problem", len(lychee_wiring_problems(good)), 1)
    # the deadline arithmetic the budget rests on
    eq("budget fits: worst-case run time is under the deadline", budget_problem(1700, 4, 40) is None, True)
    eq("budget counts the cool-down serially", "retry allowance" in (budget_problem(10**6) or ""), True)
    eq("budget breaks when the window outgrows the deadline", budget_problem(1847, 4, 40) is not None, True)


def _outcome_for_test():
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = _emit_outcome({"throttled": [("http://x/a", "HTTP 503")], "ok": [("http://x/b", "HTTP 200")]})
    return code, sum(1 for l in buf.getvalue().splitlines() if l.startswith("::warning title=source-urls"))


def _selftest_escalation(eq) -> None:
    """#462: the same URL 'could not check' in two consecutive runs fails; once only warns."""
    A, B = "http://h.example/a", "http://h.example/b"
    T = lambda d="timed out": ("throttled", d)  # noqa: E731
    OK = ("ok", "HTTP 200")
    d1, d2 = "2026-12-07", "2026-12-14"

    # first run: no previous record -> nothing fails; this run's inconclusive URL is recorded
    f, w, rec = evaluate_escalation(None, {A: T(), B: OK}, d1)
    eq("first run: no failures", f, [])
    eq("first run: record names the date and only the inconclusive URL",
       (rec["date"], sorted(rec["urls"])), (d1, [A]))
    eq("first run: record keeps the reason", rec["urls"][A]["reason"], "timed out")

    # once inconclusive: previous record is clean -> still only a warning (no failure)
    f, w, rec = evaluate_escalation({"version": 1, "date": d1, "urls": {}}, {A: T()}, d2)
    eq("once inconclusive: no failure", f, [])
    eq("once inconclusive: recorded", sorted(rec["urls"]), [A])

    # twice in a row: fails, names URL and both dates
    prev = {"version": 1, "date": d1, "urls": {A: {"verdict": "throttled", "reason": "timed out"}}}
    f, w, rec = evaluate_escalation(prev, {A: T(), B: OK}, d2)
    eq("twice inconclusive: one failure", len(f), 1)
    eq("failure names the URL and both dates", all(s in f[0] for s in (A, d1, d2)), True)
    eq("twice inconclusive: still recorded for next week", sorted(rec["urls"]), [A])

    # recovered URL: previous inconclusive, now ok -> no failure, dropped from the record
    f, w, rec = evaluate_escalation(prev, {A: OK}, d2)
    eq("recovered: no failure", f, [])
    eq("recovered: dropped from record", rec["urls"], {})

    # removed from the corpus (or outside this week's window): not in results -> no failure, dropped
    f, w, rec = evaluate_escalation(prev, {B: OK}, d2)
    eq("removed URL: no failure", f, [])
    eq("removed URL: dropped from record", rec["urls"], {})

    # a dead link in this run is the existing fail path, not an escalation
    f, w, rec = evaluate_escalation(prev, {A: ("fail", "HTTP 404")}, d2)
    eq("dead link is not escalated here and is not recorded", (f, rec["urls"]), ([], {}))

    # not-checked (deadline) and blocked (recorded host) never escalate and are not recorded
    pb = {"version": 1, "date": d1, "urls": {A: {"verdict": "throttled", "reason": "x"},
                                              B: {"verdict": "throttled", "reason": "x"}}}
    f, w, rec = evaluate_escalation(pb, {A: ("not-checked", "deadline"), B: ("blocked", "403")}, d2)
    eq("not-checked / blocked do not escalate", (f, rec["urls"]), ([], {}))

    # corrupt records are treated as no previous run, never a failure
    for name, bad in (("not a dict", ["x"]), ("string", "oops"), ("no urls", {"date": d1}),
                      ("urls wrong type", {"date": d1, "urls": [A]}), ("no date", {"urls": {A: {}}})):
        f, w, rec = evaluate_escalation(bad, {A: T()}, d2)
        eq(f"corrupt record ({name}): no failure", f, [])
        eq(f"corrupt record ({name}): this run still recorded", sorted(rec["urls"]), [A])
    f, w, rec = evaluate_escalation({"version": 1, "date": d1, "urls": {A: "junk", B: {"verdict": "throttled", "reason": "r"}}},
                                    {A: T(), B: T()}, d2)
    eq("one malformed entry is ignored, the good one still escalates", (len(f), B in f[0]), (1, True))

    # same URL, different reasons: still the same URL inconclusive twice; both reasons named
    prev_r = {"version": 1, "date": d1, "urls": {A: {"verdict": "throttled", "reason": "Connection refused"}}}
    f, w, rec = evaluate_escalation(prev_r, {A: T("timed out")}, d2)
    eq("different reasons escalate", len(f), 1)
    eq("both reasons are named", all(s in f[0] for s in ("Connection refused", "timed out")), True)

    # the record file: missing -> notice (never a failure); unreadable -> notice; round trip
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "rec.json"
        got, note = load_record(p)
        eq("missing record: none + notice", (got, "no previous record" in note), (None, True))
        p.write_text("{not json", encoding="utf-8")
        got, note = load_record(p)
        eq("unreadable record: none + notice", (got, "unreadable" in note), (None, True))
        _, _, rec = evaluate_escalation(None, {A: T()}, d1)
        write_record(p, rec)
        got, note = load_record(p)
        eq("round trip", (got, note), (rec, ""))
        eq("no path means no previous run", load_record(None)[0], None)

    # the wiring in main(): _escalate prints the notice/error lines, writes the record, returns failures
    import contextlib
    import io
    import tempfile as _tf
    global ESCALATING
    with _tf.TemporaryDirectory() as td:
        prev_p, out_p = Path(td) / "prev.json", Path(td) / "sub" / "out.json"

        def run(prev, res, day):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                esc = _escalate(prev, out_p, res, day)
            return esc, buf.getvalue()

        esc, out = run(prev_p, {A: T()}, d1)
        eq("wiring: missing record prints a ::notice", "::notice title=source-urls escalation::" in out, True)
        eq("wiring: first run does not escalate", esc, [])
        eq("wiring: record written", sorted(json.loads(out_p.read_text())["urls"]), [A])
        prev_p.write_text(out_p.read_text(), encoding="utf-8")
        esc, out = run(prev_p, {A: T()}, d2)
        eq("wiring: second run escalates", len(esc), 1)
        eq("wiring: ::error names the URL and both dates",
           [l for l in out.splitlines() if l.startswith("::error title=source-urls could not check twice::")
            and all(x in l for x in (A, d1, d2))] != [], True)
        eq("wiring: escalation yields exit 1", _exit_code({}, esc), 1)
        prev_p.write_text("[]", encoding="utf-8")
        esc, out = run(prev_p, {A: T()}, d2)
        eq("wiring: wrong-shaped record is a ::notice, not a ::warning",
           ("::notice title=source-urls escalation::" in out, "::warning" in out, esc), (True, False, []))
        eq("wiring: nothing requested writes nothing", _escalate(None, None, {A: T()}, d2), [])
        # the record keeps the actual verdict
        old_esc = ESCALATING
        ESCALATING = ("throttled", "blocked")
        try:
            _, _, rec = evaluate_escalation(None, {A: ("blocked", "403")}, d1)
        finally:
            ESCALATING = old_esc
        eq("record keeps the actual verdict", rec["urls"][A]["verdict"], "blocked")
        # the step summary names escalated URLs
        sp = Path(td) / "summary.md"
        old_env = os.environ.get("GITHUB_STEP_SUMMARY")
        os.environ["GITHUB_STEP_SUMMARY"] = str(sp)
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                _emit_outcome({"throttled": [(A, "x")]}, [f"{A} twice"])
        finally:
            if old_env is None:
                del os.environ["GITHUB_STEP_SUMMARY"]
            else:
                os.environ["GITHUB_STEP_SUMMARY"] = old_env
        eq("summary names escalated URLs", "twice" in sp.read_text(), True)

    # wiring: escalation makes the job exit 1 even when nothing else failed
    eq("escalation failure exits 1", _exit_code({"throttled": [1]}, ["x"]), 1)
    eq("no escalation, no fail exits 0", _exit_code({"throttled": [1]}, []), 0)


def _selftest_rule_links(eq) -> None:
    """Rule links are answered from the watch's record; a few that no listing vouches for are
    opened at a pretend rules site. No network."""
    import httpx
    from oar_watch import Watch
    from rules_site_selftest import MAINTENANCE, REFUSAL, SITE_ERROR, Pretend, page
    view, version = RULES_SITE + "view.action?ruleNumber=", RULES_SITE + "viewSingleRule.action?ruleVrsnRsn="

    def doc(number, suffix=""):
        return [f"rules/{number[:3]}/{number[4:7]}/oar-{number}{suffix}.md"]
    docs = {view + "100-001-0005": doc("100-001-0005"),            # listed
            version + "10": doc("100-001-0015"),                   # pinned to the version in force
            version + "9": doc("100-001-0015", "-v9"),             # an older version of it
            view + "100-001-0999": doc("100-001-0999"),            # repealed: on no listing
            view + "624-010-0000": doc("624-010-0000"),            # a chapter without a listing
            view + "101-001-0005": doc("101-001-0005"),            # a chapter not read yet
            "https://agency.example/policy.pdf": ["agencies/a/policies/p.md"]}
    links = rule_links(docs)
    eq("only rule documents' addresses are rule links", sorted(links), ["100", "101", "624"])
    day, week = "2026-12-28", 101

    def record(**versions):
        watch = Watch()
        watch.follow(("100", "101"))
        watch.see("100", {"100-001-0005": versions.get("shared", ("5",)), "100-001-0015": ("10",)}, "2026-12-01")
        if versions.get("all"):
            watch.see("101", {"101-001-0005": ("4",)}, "2026-12-27")
        return watch

    def run(watch=None, on=day, **changed):
        """({address: (verdict, detail)}, the addresses asked for)"""
        site = Pretend(lambda url: next((a for part, a in changed.items() if part in url),
                                        page("<p><strong>100-001-0999</strong> A Rule</p>")))
        res = check_rule_links(links, watch or record(all=True), on, week, site.site)
        return {u.replace(RULES_SITE, ""): v for u, v in res.items()}, [str(r.url) for r in site.seen]

    res, asked = run()
    eq("a listed rule's link is ok without opening it",
       (res["view.action?ruleNumber=100-001-0005"], any("0005" in u for u in asked)),
       (("ok", "on the listing of chapter 100, read 2026-12-01"), False))
    eq("a link pinned to the version in force is ok the same way",
       (res["viewSingleRule.action?ruleVrsnRsn=10"][0], any("Rsn=10" in u for u in asked)), ("ok", False))
    eq("links no listing vouches for are opened: an older version, a repealed rule, a chapter without a listing",
       sorted(u.split("=")[1] for u in asked), ["100-001-0999", "624-010-0000", "9"])
    eq("...and are ok when a rule opens", {res[u][0] for u in res if u.endswith(("0999", "=9", "0000"))}, {"ok"})
    eq("the entry for the site sums it up",
       (res[""][0], "3 link(s) on the chapter listings" in res[""][1], "3 on none, 3 of these opened" in res[""][1]), ("ok", True, True))
    _, asked = run(record(all=True, shared=("5", "6")))
    eq("a number listed with two versions is shared, so the listing does not vouch for its plain address (#439)",
       any("100-001-0005" in u for u in asked), True)
    for name, watch, on in (("a chapter not read yet", record(), day), ("a chapter not read for too long", record(all=True), "2027-01-20")):
        res, _ = run(watch, on)
        kept = "101" if name.endswith("yet") else "100"
        eq(f"{name} answers nothing about its links, and the entry for the site says how many",
           (any(f"{kept}-001-0005" in u for u in res), res[""][0], f"chapter(s) {kept}" in res[""][1]), (False, "not-checked", True))

    many = {"100": {view + f"100-002-{i:04d}": f"100-002-{i:04d}" for i in range(3 * OPENED_PER_WEEK)}}
    opened = []
    for turn in range(3):
        site = Pretend(page("<p><strong>100-002-0001</strong>"))
        check_rule_links(many, record(), day, week + turn, site.site)
        opened.append({str(r.url) for r in site.seen})
    eq("the unlisted links are opened a few at a time, others each time",
       ([len(o) for o in opened], len(set().union(*opened))), ([OPENED_PER_WEEK] * 3, 3 * OPENED_PER_WEEK))

    # a link that is opened: the first of the three is the older version, the second chapter 624's
    first, last = "viewSingleRule.action?ruleVrsnRsn=9", "view.action?ruleNumber=100-001-0999"
    eq("(the order in which these tests open them)", [u.replace(RULES_SITE, "") for u in run()[1]][::2], [first, last])
    search = httpx.Response(302, headers={"Location": "/oard/ruleSearchResults.action;JSESSIONID_OARD=x!-1"})
    not_found = page("Rule with number 100-001-0015 not found.")
    res, _ = run(**{"Rsn=9": search, "ruleSearchResults": not_found, "ruleNumber=624": REFUSAL})
    eq("one that ends on the search page is a dead link, also when a refusal comes after it",
       (res[first][0], "search page" in res[first][1]), ("fail", True))
    for name, wrong in (("the site's error page", SITE_ERROR), ("HTTP 404", 404)):
        res, asked = run(**{"Rsn=9": wrong})
        eq(f"...and so is one that opens {name} twice", (res[first][0], sum("Rsn=9" in u for u in asked)), ("fail", 2))
        res, _ = run(**{"Rsn=9": wrong, "ruleNumber=624": REFUSAL})
        eq(f"...but {name} proves nothing when the site then ends the sitting", res[first][0], "throttled")
        res, _ = run(**{"Rsn=9": wrong, "ruleNumber=100-001-0999": REFUSAL})
        eq(f"...unless another page has come as it should in between ({name})", (res[first][0], res[last][0]),
           ("fail", "not-checked"))
    for name, wrong in (("refused", REFUSAL), ("under maintenance", MAINTENANCE), ("not answered", 503)):
        res, _ = run(**{"action": wrong})
        eq(f"when these links are {name}, one is not checked, no more are asked for and the listed links stay ok",
           (sorted(v for v, _ in res.values() if v != "ok"), last in res, res["view.action?ruleNumber=100-001-0005"][0]),
           (["not-checked"], False, "ok"))

    eq("good rule links have no problems", rule_link_problems(["https://a/b"]), [])
    found = rule_link_problems([RULES_SITE + "home.action"])
    eq("another address at the rules site is a problem", (len(found), "home.action" in " ".join(found)), (1, True))
    mondays = [dt.date(2026, 12, 28) + dt.timedelta(weeks=i) for i in range(3)]
    eq("each Monday has a turn of its own", [_week(d) - _week(mondays[0]) for d in mondays], [0, 1, 2])


def _selftest_weekly_run(eq, base: str) -> None:
    """The weekly job from end to end: a loopback page, a record, a pretend rules site."""
    import contextlib
    import io
    import tempfile
    from unittest import mock
    import httpx
    from oar_watch import Watch
    from rules_site_selftest import REFUSAL, Pretend, page
    rule = RULES_SITE + "view.action?ruleNumber="
    docs = {rule + n: [f"rules/100/001/oar-{n}.md"] for n in ("100-001-0001", "100-001-0002")}
    docs[base + "/ok"] = ["agencies/a/policies/p.md"]
    watch = Watch()
    watch.see("100", {"100-001-0001": ("1",)}, "2026-12-27")

    def monday(answer, site=None, day=dt.date(2026, 12, 28)):
        """(exit code, requests at the rules site, log and step summary)"""
        pretend, out = Pretend(answer), io.StringIO()
        with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            summary = Path(td) / "summary.md"
            summary.touch()
            with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(summary)}):
                code = weekly_run(docs, [base + "/ok"], watch, day, site=site or (lambda: pretend.site))
            out.write(summary.read_text())
        return code, len(pretend.seen), out.getvalue()
    code, sent, out = monday(page("<p><strong>100-001-0002</strong>"))
    eq("a good week: exit 0, only the unlisted link opened, and the log says what the listings gave",
       (code, sent, "1 link(s) on the chapter listings" in out, "ok=3, fail=0" in out,
        "Not every rule link" in out), (0, 1, True, True, False))
    code, sent, out = monday(REFUSAL)
    eq("a refusal: exit 0 with a warning, nothing more asked", (code, sent, "::warning" in out), (0, 1, True))
    eq("...and the link that was opened is counted as not checked",
       ("1 URL(s) were NOT CHECKED: the time ran out" in out, "| not-checked | 1 |" in out), (True, True))
    code, sent, out = monday(REFUSAL, day=dt.date(2027, 2, 8))
    said = out.partition("Not every rule link was checked: ")[2].partition("\n")[0]
    eq("an old record: the rules site has its own sentence with its own reason",
       (code, sent, "nothing known of 2 link(s)" in said), (0, 0, True))
    eq("...and no URL is said to have run out of time, in the log or in the table",
       ("URL(s) were NOT CHECKED" in out, "not-checked=0" in out, "| not-checked | 0 |" in out), (False, True, True))
    code, sent, out = monday(lambda url: page("Rule with number 100-001-0001 not found.") if "ruleSearchResults" in url else
                             httpx.Response(302, headers={"Location": "/oard/ruleSearchResults.action"}))
    eq("a dead link fails", (code, "FAIL" in out), (1, True))

    def broken():
        raise KeyError("a fault of our own")
    code, _, out = monday(REFUSAL, site=broken)
    eq("a fault of our own fails at once, but the pages' results are kept",
       (code, "a fault of our own" in out, "ok=1" in out), (1, True, True))


def selftest() -> int:
    fails = []

    def eq(name, got, want):
        if got != want:
            fails.append(f"{name}: got {got!r}, want {want!r}")

    # extraction
    eq("plain", _source_url("---\nid: x\nsource_url: https://a/b?c=1\n---\nbody"), "https://a/b?c=1")
    eq("quoted", _source_url("---\nsource_url: 'https://a'\n---\n"), "https://a")
    eq("absent is None, not ''", _source_url("---\nid: x\n---\nsource_url: https://in-body\n"), None)
    eq("no frontmatter", _source_url("source_url: https://a"), None)

    # classification
    eq("2xx ok", classify(200, "h"), "ok")
    eq("404 fails", classify(404, "h"), "fail")
    eq("403 fails when not recorded", classify(403, "h"), "fail")
    eq("429 throttled", classify(429, "h"), "throttled")
    KNOWN_BLOCKED["blocked.example"] = {"status": 403, "since": "t", "evidence": "t"}
    try:
        eq("recorded 403 blocked", classify(403, "blocked.example"), "blocked")
        eq("recorded host, other status still fails", classify(404, "blocked.example"), "fail")
    finally:
        del KNOWN_BLOCKED["blocked.example"]

    # the real fetch path against a loopback server
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        for path, want in (("/ok", "ok"), ("/redirect", "ok"), ("/gone", "fail"),
                           ("/forbidden", "fail"), ("/throttle", "throttled")):
            eq(f"fetch {path}", fetch(base + path)[0], want)
        eq("redirect loop fails, not ok", fetch(base + "/loop")[0], "fail")
        v = fetch(base + "/torules", waits=(0.01, 0.01))
        eq("a redirect into the rules site is not followed: a warning that says who may ask",
           (v[0], "src/rules_site.py" in v[1]), ("blocked", True))
        # a fault behind a redirect says nothing about the page either
        fast2 = (0.01, 0.01)
        v = fetch(base + "/to503", waits=fast2)
        eq("a redirect whose target 503s is could-not-check, and the detail names the hop",
           (v[0], "after redirect to" in v[1]), ("throttled", True))
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        _H.dead_port = dead.getsockname()[1]
        try:
            v = fetch(base + "/todead", waits=fast2)
            eq("a redirect whose target is refused is could-not-check too",
               (v[0], "could not check" in v[1]), ("throttled", True))
        finally:
            dead.close()
            _H.dead_port = 9
        eq("honest user agent sent", set(a for a in _H.agents if a), {UA})
        eq("unreachable (refusing) host is throttled, never ok", fetch("http://127.0.0.1:9/x", waits=(0.01, 0.01))[0], "throttled")
        _selftest_retries(eq, base)
        res = run_fetches([base + "/ok", base + "/gone"], workers=2, pause=0)
        eq("run_fetches verdicts", {u.rsplit("/", 1)[1]: v[0] for u, v in res.items()}, {"ok": "ok", "gone": "fail"})
        res = run_fetches([base + "/ok"] * 1 + [base + "/gone"], workers=1, deadline=time.monotonic() - 1, pause=0)
        eq("deadline lists the rest as not-checked, never ok", {v[0] for v in res.values()}, {"not-checked"})
        eq("verdicts -> exit: all ok is 0", _exit_code({"ok": [1]}), 0)
        eq("verdicts -> exit: not-checked passes (warned)", _exit_code({"ok": [1], "not-checked": [1]}), 0)
        eq("verdicts -> exit: throttled passes (warned)", _exit_code({"throttled": [1]}), 0)
        eq("verdicts -> exit: blocked passes (warned)", _exit_code({"blocked": [1]}), 0)
        w = _warning_lines({"throttled": [("http://x/a::b", "HTTP 503\n::error::boom")], "blocked": [("http://x/c", "403")]})
        eq("one warning per could-not-check URL", len(w), 2)
        eq("warning uses the fixed title", all(l.startswith("::warning title=source-urls could not check::") for l in w), True)
        eq("warning is one line", all("\n" not in l and "\r" not in l for l in w), True)
        eq("newline escaped GitHub-style, % first", _one_line("a%b\r\nc"), "a%25b%0D%0Ac")
        eq("a forged command stays inside the message", any("%0A::error::boom" in l for l in w), True)
        eq("main output: warnings printed, exit 0 for throttled-only", _outcome_for_test(), (0, 1))
        many = {"throttled": [(f"http://x/{i}", "t") for i in range(25)]}
        wm = _warning_lines(many)
        eq("warnings capped at 20 plus a count", (len(wm), "5 more" in wm[-1]), (21, True))
        eq("no warnings when nothing is uncheckable", _warning_lines({"ok": [1], "fail": [("u", "d")]}), [])
        eq("verdicts -> exit: fail beats could-not-check", _exit_code({"fail": [1], "not-checked": [1]}), 1)
        _selftest_escalation(eq)
        _selftest_rule_links(eq)
        _selftest_weekly_run(eq, base)
        _selftest_record_wiring(eq)
        _selftest_fetch_script(eq)
    finally:
        srv.shutdown()

    for m in fails:
        print("FAIL", m, file=sys.stderr)
    if fails:
        return 1
    print("selftest ok: extraction, rule links, classification, fetch, redirects, deadline, exit codes, the weekly run")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--selftest", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--deadline-minutes", type=float, default=DEADLINE_MINUTES)
    ap.add_argument("--previous-record", default=None, help="JSON record of the last run's could-not-check URLs (#462)")
    ap.add_argument("--record-out", default=None, help="write this run's could-not-check record here (#462)")
    a = ap.parse_args()
    if a.check:
        return check()
    if a.selftest:
        return selftest()

    docs, _, pages = coverage()
    if a.dry_run:
        print(f"  {len(pages)} page(s) to open, and {OPENED_PER_WEEK} rule link(s) that no listing vouches for")
        return 0
    return weekly_run(docs, pages, Watch.load(), dt.date.today(), workers=a.workers, deadline_minutes=a.deadline_minutes,
                      previous_record=a.previous_record, record_out=a.record_out)


def weekly_run(docs, pages, watch: Watch, today: dt.date, *, site=RulesSite, workers: int = WORKERS,
               deadline_minutes: float = DEADLINE_MINUTES, previous_record=None, record_out=None) -> int:
    """The weekly job after its arguments: open the pages, answer for the rule links, report."""
    links = rule_links(docs)
    print(f"  {len(docs)} distinct source_url(s); {len(pages)} opened here every week; "
          f"{sum(map(len, links.values()))} rule links in {len(links)} chapter(s)")
    res = run_fetches(pages, workers, time.monotonic() + deadline_minutes * 60)
    try:
        answers = check_rule_links(links, watch, today.isoformat(), _week(today), site())
    except Exception as e:  # noqa: BLE001 -- a fault of ours: red, but the pages' results and the record are kept
        answers = {RULES_SITE: ("fail", f"our own reader failed: {type(e).__name__}: {e}")}
    res.update(answers)
    print(f"  rules site: {answers[RULES_SITE][1]}")
    tally = defaultdict(list)
    for u, (v, d) in sorted(res.items()):
        tally[v].append((u, d))
    for v in ("fail", "blocked", "throttled", "not-checked"):
        for u, d in tally[v][:50]:
            print(f"  {v.upper():11} {u}  {d}" + (f"  ({len(docs[u])} document(s), e.g. {docs[u][0]})" if u in docs else ""))
        if len(tally[v]) > 50:
            print(f"  {v.upper():11} ... {len(tally[v]) - 50} more")
    print()
    print("  " + ", ".join(f"{v}={_count(tally, v)}" for v in ("ok", "fail", "blocked", "throttled", "not-checked")))
    retried = {u: n for u, n in RETRIED.items() if u in res}
    ends = Counter(res[u][0] for u in retried)
    print(f"  {len(retried)} URL(s) needed a retry (transient fault): "
          + ", ".join(f"{ends[v]} ended {v}" for v in ("ok", "fail", "throttled", "blocked") if ends[v]))
    late = _count(tally, "not-checked")
    if late:
        print(f"{late} URL(s) were NOT CHECKED: the time ran out or the rules site ended the sitting.")
    if answers[RULES_SITE][0] == "not-checked":     # not one address, and nothing need have run out or ended
        print(f"Not every rule link was checked: {answers[RULES_SITE][1]}.")
    if tally["blocked"] or tally["throttled"]:
        print(f"{len(tally['blocked']) + len(tally['throttled'])} URL(s) could not be verified "
              f"(blocked/throttled); not confirmed reachable (warning, not a failure).")
    escalated: list[str] = []
    if previous_record or record_out:
        escalated = _escalate(previous_record, record_out, res, today.isoformat())
    return _emit_outcome(tally, escalated, answers[RULES_SITE][1])


def _count(tally, verdict: str) -> int:
    """How many addresses ended so. The entry that sums up the rule links is not an address that was
    opened or left unchecked. A failure of it is counted: something did fail."""
    return sum(1 for u, _ in tally.get(verdict, []) if u != RULES_SITE or verdict == "fail")


def _escalate(previous_path, record_out, res, today: str) -> list[str]:
    """The escalation step of the weekly run: read the carried record, print the ::notice / ::error
    lines, write this run's record (when asked), and return the failures."""
    previous, notice = load_record(previous_path)
    if notice:
        print(f"::notice title=source-urls escalation::{_one_line(notice)}")
    escalated, notes, record = evaluate_escalation(previous, res, today)
    for m in notes:  # a record of the wrong shape is "no previous run" too: a notice, as for a missing one
        print(f"::notice title=source-urls escalation::{_one_line(m)}")
    for m in escalated:
        print(f"::error title=source-urls could not check twice::{_one_line(m)}")
    if record_out:
        write_record(record_out, record)
    return escalated


def _selftest_record_wiring(eq) -> None:
    """#462: the workflow must carry the record from one scheduled run to the next. Each rule below
    is proved able to fail on a copy of a good job, and the real workflow is read by `--check`."""
    import copy
    good = {"jobs": {"source-urls": {"steps": [
        {"uses": "actions/checkout@v4"},
        {"name": "restore", "if": "github.event_name == 'schedule'",
         "run": 'bash src/fetch_previous_record.sh "$RUNNER_TEMP/prev"'},
        {"name": "check", "run": 'python3 src/check_source_urls.py --previous-record "$RUNNER_TEMP/prev/record.json" '
                                 '--record-out "$RUNNER_TEMP/out/record.json"'},
        {"uses": "actions/upload-artifact@v7", "if": "always() && github.event_name == 'schedule'",
         "with": {"name": "source-urls-record", "path": "${{ runner.temp }}/out/record.json",
                  "if-no-files-found": "ignore"}},
    ]}}}
    eq("good record wiring has no problems", record_wiring_problems(good), [])

    def broken(mutate, word):
        """The problems found in a mutated copy: exactly one, and it names `word`."""
        wf = copy.deepcopy(good)
        mutate(wf["jobs"]["source-urls"]["steps"])
        found = record_wiring_problems(wf)
        return len(found), bool(found) and word in found[0]

    sched = "github.event_name == 'schedule'"
    eq("no --previous-record is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace('--previous-record "$RUNNER_TEMP/prev/record.json"', "")), "--previous-record"), (1, True))
    eq("no --record-out is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace('--record-out "$RUNNER_TEMP/out/record.json"', "")), "--record-out"), (1, True))
    eq("no restore step is a problem", broken(lambda s: s.pop(1), "never restored"), (1, True))
    eq("restore after the check is a problem", broken(lambda s: s.insert(3, s.pop(1)), "never restored"), (1, True))
    eq("save without if: always() is a problem",
       broken(lambda s: s[3].update({"if": sched}), "always()"), (1, True))
    eq("a negated always() is a problem",
       broken(lambda s: s[3].update({"if": f"!always() && {sched}"}), "always()"), (1, True))
    eq("no save step is a problem", broken(lambda s: s.pop(3), "uploads the record"), (1, True))
    eq("a restore that also runs on pull requests is a problem",
       broken(lambda s: s[1].pop("if"), "limited to"), (1, True))
    eq("a restore whose condition is always true is a problem",
       broken(lambda s: s[1].update({"if": f"{sched} || true"}), "limited to"), (1, True))
    eq("a save that also runs on pull requests is a problem",
       broken(lambda s: s[3].update({"if": "always()"}), "limited to"), (1, True))
    # The two halves must meet (the record would silently never be found otherwise).
    eq("an upload under another artifact name is a problem",
       broken(lambda s: s[3]["with"].update(name="other"), "artifact name"), (1, True))
    eq("an upload of another file than --record-out is a problem",
       broken(lambda s: s[3]["with"].update(path="${{ runner.temp }}/x/record.json"), "--record-out"), (1, True))
    eq("an upload that errors on a missing record is a problem",
       broken(lambda s: s[3]["with"].update({"if-no-files-found": "error"}), "ignore"), (1, True))
    eq("an upload with no if-no-files-found is a problem",
       broken(lambda s: s[3]["with"].pop("if-no-files-found"), "ignore"), (1, True))
    eq("a --previous-record in another folder than the fetch script's is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace("/prev/record.json", "/q/record.json")), "--previous-record"), (1, True))
    eq("a --previous-record that is not record.json is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace("/prev/record.json", "/prev/other.json")), "--previous-record"), (1, True))
    eq("the `=` spelling of --record-out pointing elsewhere is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace('--record-out "$RUNNER_TEMP/out/record.json"', '--record-out="$RUNNER_TEMP/else/record.json"')), "--record-out"), (1, True))
    eq("the `=` spelling of --previous-record in another folder is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace('--previous-record "$RUNNER_TEMP/prev/record.json"', '--previous-record="$RUNNER_TEMP/q/record.json"')), "--previous-record"), (1, True))
    eq("the `=` spelling with the right paths is no problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace("--previous-record ", "--previous-record=").replace("--record-out ", "--record-out=")), "x"), (0, False))
    eq("a --record-out with no readable path is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace('--record-out "$RUNNER_TEMP/out/record.json"', "--record-out")), "--record-out"), (1, True))
    eq("a --previous-record with no readable path is a problem",
       broken(lambda s: s[2].update(run=s[2]["run"].replace('--previous-record "$RUNNER_TEMP/prev/record.json"', "--previous-record")), "--previous-record"), (1, True))
    renamed = FETCH_SCRIPT.read_text().replace('name="source-urls-record"', 'name="renamed"')
    eq("the fetch script downloading another artifact name is a problem",
       (renamed != FETCH_SCRIPT.read_text(), [m for m in record_wiring_problems(good, renamed) if "artifact name" in m] != []),
       (True, True))
    eq("the real fetch script and the good job meet", record_wiring_problems(good, FETCH_SCRIPT.read_text()), [])


FETCH_SCRIPT = ROOT / "src" / "fetch_previous_record.sh"


def _selftest_fetch_script(eq) -> None:
    """#462: the shell that finds the last scheduled run's record with `gh` and the default token.
    A fake `gh` on PATH stands in for GitHub; no network."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "bin").mkdir()
        fake = td / "bin" / "gh"
        fake.write_text(
            "#!/bin/bash\n"
            'echo "$*" >> "$FAKE_LOG"\n'
            'if [ "$1 $2" = "run list" ]; then\n'
            '  [ -n "$FAKE_LIST_FAILS" ] && { echo "HTTP 403" >&2; exit 1; }\n'
            '  for i in $FAKE_IDS; do echo "$i"; done; exit 0\n'
            "fi\n"
            'if [ "$1 $2" = "run download" ]; then\n'
            '  id="$3"; dir=""\n'
            '  while [ $# -gt 0 ]; do [ "$1" = "-D" ] && dir="$2"; shift; done\n'
            '  case " $FAKE_HAVE " in *" $id "*) mkdir -p "$dir"; echo "{\\"from\\": $id}" > "$dir/record.json"; exit 0;; esac\n'
            '  echo "no artifact" >&2; exit 1\n'
            "fi\n"
            "exit 2\n")
        fake.chmod(0o755)

        def run(name, ids, have, list_fails=False, script=None):
            out, log = td / name, td / (name + ".log")
            env = {"PATH": f"{td / 'bin'}:{os.environ['PATH']}", "FAKE_IDS": ids, "FAKE_HAVE": have,
                   "FAKE_LOG": str(log), "GITHUB_REPOSITORY": "o/r", "GITHUB_RUN_ID": "300", "GH_TOKEN": "t"}
            if list_fails:
                env["FAKE_LIST_FAILS"] = "1"
            r = subprocess.run(["bash", str(script or FETCH_SCRIPT), str(out)], env=env, capture_output=True, text=True, timeout=60)
            rec = out / "record.json"
            got = json.loads(rec.read_text())["from"] if rec.exists() else None
            return r.returncode, got, r.stdout, log.read_text() if log.exists() else ""

        rc, got, so, log = run("a", "300 250 200", "250 200")
        eq("newest earlier run with a record wins; the current run is skipped", (rc, got), (0, 250))
        eq("only scheduled runs of this workflow on main are listed",
           all(w in log for w in ("--event schedule", "--branch main", "check-links.yml")), True)
        eq("the current run is never downloaded", "run download 300" in log, False)
        eq("the download asks for the artifact the upload names, by `-n`", "-n source-urls-record" in log, True)
        eq("only completed runs are listed", "--status completed" in log, True)
        rc, got, so, log = run("b", "300 250 200", "200")
        eq("only the newest earlier run is tried: no record there is no previous run, never an older one",
           (rc, got, "::notice" in so, "run download 200" in log), (0, None, True, False))
        rc, got, so, log = run("c", "300 250", "")
        eq("no record anywhere: exit 0, nothing written, a notice", (rc, got, "::notice" in so), (0, None, True))
        rc, got, so, log = run("d", "", "")
        eq("no earlier run at all: exit 0 with a notice", (rc, got, "::notice" in so), (0, None, True))
        rc, got, so, log = run("e", "250", "250", list_fails=True)
        eq("a failed listing is a notice, never a failure", (rc, got, "::notice" in so), (0, None, True))

        def mutant_log(name, old, new):
            """The gh calls of a copy of the script with `old` replaced by `new`."""
            text = FETCH_SCRIPT.read_text()
            copy_ = td / (name + ".sh")
            copy_.write_text(text.replace(old, new))
            return run(name, "300 250", "250", script=copy_)[3]

        eq("the mutants' target text is in the script",
           [t in FETCH_SCRIPT.read_text() for t in (' -n "$name"', 'name="source-urls-record"', "--status completed ")],
           [True, True, True])
        eq("a script that drops `-n` is caught", "-n source-urls-record" in mutant_log("m1", " -n \"$name\"", ""), False)
        eq("a script that downloads another artifact name is caught",
           "-n source-urls-record" in mutant_log("m2", 'name="source-urls-record"', 'name="renamed"'), False)
        eq("a script that drops `--status completed` is caught",
           "--status completed" in mutant_log("m3", "--status completed ", ""), False)


def _exit_code(tally, escalated=()) -> int:
    """1 = an address failed (a dead link, a wrong listing address, a fault of our own), or one was
    "could not check" two runs in a row (`escalated`); 0 otherwise. A single could-not-check result (blocked, throttled, not-checked)
    is warned about (_warning_lines), never a failure."""
    return 1 if tally.get("fail") or escalated else 0


# ESCALATION (#462). A host that stays unreachable would warn every week and never go red. The run
# writes a small JSON record of the URLs that were "could not check" (see below), the weekly job
# carries it to the next run (a workflow artifact read back with `gh`, see
# src/fetch_previous_record.sh; never a commit to main), and a URL that is in this run's record
# AND the previous run's fails the job, naming both dates.
#
# WHICH VERDICTS COUNT. Only "throttled": a timeout, refusal/reset, 5xx or 429 on the last attempt,
# i.e. the host did not answer us. "blocked" is a redirect not followed into the state's servers, or
# KNOWN_BLOCKED's own rule (a recorded host,
# reported unverifiable and warned about while it keeps answering that status) and does not
# escalate; "not-checked" is the deadline running out, which says nothing about the host, or a sample
# page at which the sitting at the rules site ended. Neither
# is recorded, so neither can be the first half of a pair. A URL missing from this run's results
# (removed from the corpus, or a rule link opened as a sample) is dropped from the record: "two runs
# in a row" means checked in both. The entry for the rule links is never "throttled", so it does not
# escalate: a chapter whose listing cannot be read turns the watch's own workflow red.
RECORD_VERSION = 1
ESCALATING = ("throttled",)


def evaluate_escalation(previous, results, today: str):
    """(previous record, this run's {url: (verdict, detail)}, date) -> (failures, warnings, new record).

    `previous` is whatever was parsed from the carried file (None = no previous run); anything not
    shaped like a record, or an entry not shaped like one, counts as no previous run for it: a bad
    record never fails the job. The new record holds only this run's escalating URLs."""
    warnings: list[str] = []
    prev_date, prev_urls = None, {}
    if previous is not None:
        if (isinstance(previous, dict) and isinstance(previous.get("date"), str)
                and isinstance(previous.get("urls"), dict)):
            prev_date, prev_urls = previous["date"], previous["urls"]
        else:
            warnings.append("previous record is not in the expected shape; treated as no previous run")
    now = {u: (v, str(d)) for u, (v, d) in results.items() if v in ESCALATING}
    failures = []
    for u in sorted(now):
        before = prev_urls.get(u)
        if prev_date is None or not isinstance(before, dict):
            continue
        failures.append(f"{u} could not be checked on {prev_date} ({before.get('reason', 'unknown reason')}) "
                        f"and again on {today} ({now[u][1]})")
    record = {"version": RECORD_VERSION, "date": today,
              "urls": {u: {"verdict": now[u][0], "reason": now[u][1]} for u in sorted(now)}}
    return failures, warnings, record


def load_record(path):
    """-> (parsed record or None, notice). Missing or unreadable is "no previous run", never an error."""
    if path is None:
        return None, "no previous record path given; treated as no previous run"
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, f"no previous record at {path} (a first run, an expired artifact, or a manual run that restores none); treated as no previous run"
    except OSError as e:
        return None, f"previous record unreadable ({e}); treated as no previous run"
    try:
        return json.loads(text), ""
    except ValueError as e:
        return None, f"previous record unreadable ({e}); treated as no previous run"


def write_record(path, record) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")


WARN_CAP = 20


def _one_line(text: str) -> str:
    """GitHub's workflow-command escaping (`%` first, then CR, LF), so upstream text stays one
    line and cannot start a command; other whitespace runs fold to one space."""
    t = str(text).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return re.sub(r"[ \t\f\v]+", " ", t).strip()


def _warning_lines(tally) -> list[str]:
    items = [(u, f"{v}: {d}") for v in ("blocked", "throttled", "not-checked") for u, d in tally.get(v, [])]
    lines = [f"::warning title=source-urls could not check::{_one_line(u)} {_one_line(d)}"
             for u, d in items[:WARN_CAP]]
    if len(items) > WARN_CAP:
        lines.append(f"::warning title=source-urls could not check::{len(items) - WARN_CAP} more URL(s) "
                     f"could not be checked (see the log)")
    return lines


def _emit_outcome(tally, escalated=(), rules_site: str = "") -> int:
    """Step summary, one warning annotation per could-not-check URL, and the exit code."""
    _step_summary(tally, escalated, rules_site)
    for line in _warning_lines(tally):
        print(line)
    code = _exit_code(tally, escalated)
    if tally.get("fail"):
        print(f"{len(tally['fail'])} address(es) failed; see the FAIL lines above", file=sys.stderr)
    if escalated:
        print(f"{len(escalated)} address(es) could not be checked two runs in a row",
              file=sys.stderr)
    return code


def _step_summary(tally, escalated=(), rules_site: str = "") -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = ["## Could not check", "", "| verdict | URLs |", "|---|---|"]
    for v in ("ok", "fail", "blocked", "throttled", "not-checked"):
        lines.append(f"| {v} | {_count(tally, v)} |")
    if rules_site:
        lines += ["", f"Rules site: {_one_line(rules_site)}"]
    if escalated:
        lines += ["", f"### Could not check two runs in a row ({len(escalated)})", ""] + [f"- {m}" for m in escalated]
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError as e:
        print(f"could not write step summary: {e}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
