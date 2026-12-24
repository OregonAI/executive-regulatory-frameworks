#!/usr/bin/env python3
"""The state's rules site (OARD), read politely.

    from rules_site import RulesSite, SittingOver, WrongPage
    site = RulesSite()
    site.chapter_listing("333", url)    # -> {rule number: (version number, ...)}
    site.rule_page(url)                 # -> Page(url, html), one rule

ONE LISTING SAYS WHAT HUNDREDS OF RULE PAGES SAY. The chapter listing
(`displayChapterRules.action`) names every current rule of a chapter and, in its link, the
number of the version in force. That is one request a chapter. Looking a rule up by its own
address is three.

A `RulesSite` IS ONE SITTING, and it keeps these manners so that no caller has to:

  * One request at a time, in one session, under the name the toolkit's fetcher sends
    (corpus-toolkit ADR-0019; the drift job has its own). After each answer, a redirect
    included, it rests PAUSE seconds, or as long as the answer took if that was longer. It sends
    nothing more once CAP requests are sent or LONGEST seconds are over.
  * The first answer that is not the site's own page ends the sitting. The refusal of the
    state's firewall, its script check and the office's maintenance page all arrive as
    HTTP 200, so the test is the page's title. Nobody asks again in that run, and nobody asks
    under another name or from another address: a refusal is an answer.
  * A site in trouble is left alone. No answer (a timeout, a dropped connection, a 5xx) and a
    page of the site that is not the one asked for (its error page, a 404) are signs of trouble.
    After the first one the same address is asked once more, RETRY_WAIT seconds later; the next
    one ends the sitting. The exception is an address that gets a wrong page both times: the
    site answers and the address is wrong, so the next address still gets its turn.

After the end every call raises `SittingOver` and sends nothing. What was not read then is
"could not check". It never means that a rule is gone.
"""
import html
import re
import sys
import time
from collections import namedtuple
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx  # noqa: E402
from corpus_toolkit import config as config_mod  # noqa: E402
from corpus_toolkit.sources.fetch import Fetcher, FetchError  # noqa: E402

from oar_current_version import parse_listing  # noqa: E402
from oar_ids import NUMBER  # noqa: E402
from repo_lib import REPO_ROOT  # noqa: E402

BASE = "https://secure.sos.state.or.us/oard/"
TITLE = "Oregon Secretary of State Administrative Rules"
# Where the site sends an address it knows no single rule for: an unknown number, a temporary
# rule that has run out, a number that several rules share. Every rule's address passes through
# this page (measured 2026-12-02), so only the place where a request ENDS says so, and only with
# one of these two sentences on the page: a fault of the site's shows at this address too.
SEARCH_PAGE = "ruleSearchResults.action"
NO_ONE_RULE_RE = re.compile(r"\bnot found\.|\breturned \d+ results?\.")

PAUSE = 3.0         # seconds of rest after an answer
RETRY_WAIT = 60.0   # seconds before an address that showed a sign of trouble is asked once more
CAP = 100           # requests in one sitting, redirects included
LONGEST = 1200.0    # seconds one sitting may last
TIMEOUT = 60.0

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
SUPPORT_ID_RE = re.compile(r"support ID(?:</b>)?(?: is)?:\s*<?\s*(\d{6,})", re.I)
CHAPTER_RE = re.compile(r"<h2>[^<]*\bChapter (\d{3})\s*</h2>")
PRINTED_RULE_RE = re.compile(rf">\s*({NUMBER})\s*<")
RULE_RE = re.compile(rf"<p>\s*<strong>\s*{NUMBER}\s*</strong>")

Page = namedtuple("Page", "url html")   # url: where the request ended, after redirects


class SittingOver(Exception):
    """The site is not asked again in this run; the message says why."""


class WrongPage(Exception):
    """The site answered, but not with the page that was asked for. `certain`: that page settles
    it (another chapter's listing, the search page). Otherwise it was an error page, a 404 or a
    page that cannot be read, twice, and a site in trouble sends those too."""

    def __init__(self, why: str, certain: bool = False):
        super().__init__(why)
        self.certain = certain


class _SignOfTrouble(Exception):
    """One try that failed. `answered`: with a wrong page, as opposed to no answer at all."""

    def __init__(self, sign: str, answered: bool = True):
        super().__init__(sign)
        self.answered = answered


def not_the_sites_own(text: str) -> str:
    """Why this page is not one of the rules site's own, whole; "" when it is."""
    found = TITLE_RE.search(text)
    title = " ".join(html.unescape(found.group(1)).split()) if found else ""
    if title != TITLE:
        support = SUPPORT_ID_RE.search(text)
        return (f"it answered with {f'a page titled {title!r}' if title else 'a page without a title'} "
                f"instead of its own" + (f" (support ID {support.group(1)})" if support else ""))
    if not text.rstrip().lower().endswith("</html>"):
        return "its page arrived cut off"
    return ""


def _got_no_answer(error: Exception) -> bool:
    """Whether the site did not answer, as opposed to answering no. The fetcher reports a
    dropped connection as a refusal and keeps the transport's own error as the cause."""
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code >= 500
    return isinstance(error, httpx.TransportError) or isinstance(error.__cause__, httpx.TransportError)


class RulesSite:
    """One sitting at the rules site. See the module's text for what it does for its caller.
    `requests` is how many it has sent, `trouble` the one sign of trouble it has forgiven."""

    def __init__(self, *, sleep=time.sleep, clock=time.monotonic, **options):
        # A 429 is not waited out by the fetcher: it ends the sitting like any other refusal.
        self._fetcher = Fetcher(config_mod.load(REPO_ROOT / "_meta" / "corpus.yml"), backoff=(),
                                timeout=TIMEOUT, sleep=sleep, clock=clock, **options)
        self._fetcher.client().event_hooks["request"].append(self._before_a_request)
        self._sleep, self._clock = sleep, clock
        self._began = self._asked = self._rest_until = clock()
        self._waiting = False       # whether a request is out and its answer not in yet
        self._over = ""             # why the sitting ended
        self.trouble = ""
        self.requests = 0

    def chapter_listing(self, chapter: str, url: str) -> dict:
        """{rule number: (version number, ...)} for every rule the site lists in `chapter`.
        `url` is the listing's address, from the catalog. The site's id for a chapter is not the
        chapter's number and may move, so the page has to name the chapter it lists. A listing
        that lists nothing, or a rule that cannot be read, is not taken for an answer."""
        def read(page):
            lists = CHAPTER_RE.search(page.html)
            if not lists:
                raise _SignOfTrouble("the page names no chapter")
            if lists.group(1) != chapter:
                raise WrongPage(f"{url} lists chapter {lists.group(1)}, not chapter {chapter}", certain=True)
            rules, printed = parse_listing(page.html), set(PRINTED_RULE_RE.findall(page.html))
            if not rules or set(rules) != printed:
                raise _SignOfTrouble(f"the listing prints {len(printed)} rule number(s) and {len(rules)} can be read")
            return rules
        return self._read(url, read)

    def rule_page(self, url: str) -> Page:
        """The page of one rule, by either kind of address. It may print another number than the
        address asks for: that is how the site answers for a renumbered rule."""
        def read(page):
            if SEARCH_PAGE in page.url and NO_ONE_RULE_RE.search(page.html):
                raise WrongPage(f"{url} ends on the site's search page: it opens no rule", certain=True)
            if not RULE_RE.search(page.html):
                raise _SignOfTrouble("the page prints no rule")
            return page
        return self._read(url, read)

    def _read(self, url: str, read):
        """What `read` makes of the page at `url`, asked for a second time after a sign of trouble."""
        wrong_page = False
        while True:
            try:
                return read(self._page(url))
            except _SignOfTrouble as sign:
                if wrong_page and sign.answered:
                    raise WrongPage(f"{url}: {sign}") from None
                if self.trouble:
                    self._end(f"it is in trouble ({self.trouble}; {url}: {sign})")
                self.trouble, wrong_page = f"{url}: {sign}", sign.answered
                self._rest_until = max(self._rest_until, self._clock() + RETRY_WAIT)

    def _page(self, url: str) -> Page:
        if self._over:
            raise SittingOver(self._over)
        try:
            response = self._fetcher.get_response(url)
        except SittingOver:
            raise
        except Exception as error:  # noqa: BLE001 -- a fault nobody foresaw is no reason to go on asking
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
            if status in (404, 410) or _got_no_answer(error):
                raise _SignOfTrouble(f"HTTP {status}" if status else str(error) or type(error).__name__,
                                     answered=status in (404, 410)) from error
            refused = isinstance(error, (FetchError, httpx.HTTPStatusError))
            self._end(f"{'it refused' if refused else 'its answer could not be read'}: {error}")
        finally:
            self._answered()
        foreign = not_the_sites_own(response.text)
        if foreign:
            self._end(foreign)
        return Page(str(response.url), response.text)

    def _before_a_request(self, _request):
        """The client calls this before everything it sends, the hops of a redirect included."""
        self._answered()
        if self.requests >= CAP:
            self._end(f"the {CAP} requests of one sitting were used up")
        if max(self._clock(), self._rest_until) - self._began > LONGEST:
            self._end(f"the {LONGEST / 60:g} minutes of one sitting were over")
        self._sleep(max(0.0, self._rest_until - self._clock()))
        self._waiting, self._asked = True, self._clock()
        self.requests += 1

    def _answered(self):
        if self._waiting:
            now = self._clock()
            self._waiting, self._rest_until = False, now + max(PAUSE, now - self._asked)

    def _end(self, why: str):
        self._over = f"the rules site was left alone after {self.requests} request(s): {why}"
        raise SittingOver(self._over)
