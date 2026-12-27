#!/usr/bin/env python3
"""The state's rules site (OARD) and its records server, read politely.

    from rules_site import RecordsSite, RulesSite, SittingOver, WrongPage
    site = RulesSite()
    site.chapter_listing("333", url)    # -> Listing(rules, divisions, html), one chapter
    site.division("333-002", url)       # -> {rule number: [Page, ...]}, every rule of it in full
    site.rule_page(url)                 # -> Page(url, html), one rule
    site.page(url)                      # -> Page(url, html), any other page (the Oregon Bulletin)
    site.filing("12345")                # -> bytes, the PDF of one filing the Bulletin links here
    RecordsSite().filing("1234567")     # -> bytes, the PDF of one filing it links there

NOTHING ELSE IN THIS REPOSITORY ASKS THESE TWO SERVERS (`ingest_lib.fetch` refuses to).

ONE LISTING SAYS WHAT HUNDREDS OF RULE PAGES SAY. The chapter listing
(`displayChapterRules.action`) names every current rule of a chapter and, in its link, the
number of the version in force. That is one request a chapter. The page of a division prints
all its rules in full, for one request too. Looking a single rule up by its number is three.

A FILING IS ASKED FOR AS THE FILE ITSELF (`DocumentStream.ashx`), one request each. The page a
person opens for it (`RECORD_VIEWER`) holds only a frame around that file. A filing that the
Bulletin links by `filingRsn` is at the rules site (`FILING_PDF`), which sends the PDF itself.

EACH OF THE TWO IS ONE `Sitting`, which keeps these manners so that no caller has to:

  * One request at a time, in one session, under the name the toolkit's fetcher sends
    (corpus-toolkit ADR-0019; the drift job has its own). After each answer, a redirect
    included, it rests PAUSE seconds, or as long as the answer took if that was longer. It sends
    nothing more once CAP requests are sent or LONGEST seconds are over. (The records server has
    a cap of its own: a month has up to 200 filings, a file each.)
  * The first answer that is not the site's own page (or the filing's PDF that was asked for)
    ends the sitting. The refusal of the
    state's firewall, its script check and the office's maintenance page all arrive as
    HTTP 200, so the test is the page's title. Nobody asks again in that run, and nobody asks
    under another name or from another address: a refusal is an answer.
  * A site in trouble is left alone. No answer (a timeout, a dropped connection, a 5xx) and a
    page of the site that is not the one asked for (its error page, a 404) are signs of trouble.
    After the first one the same address is asked once more, RETRY_WAIT seconds later; the next
    one ends the sitting. The exception is an address that gets a wrong page both times: the
    site answers and the address is wrong, so the next address still gets its turn.
  * One file that the records server says it cannot make (HTTP 500, "Unable to generate PDF",
    seen 2026-12-23 for a filing that stayed so) is a wrong page of that filing at once: asking
    again would not help. Three in a row are the server's trouble and end the sitting.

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

from oar_current_version import parse_listing, version_url  # noqa: E402
from oar_ids import NUMBER  # noqa: E402
from repo_lib import REPO_ROOT  # noqa: E402

BASE = "https://secure.sos.state.or.us/oard/"
RECORD_VIEWER = "https://records.sos.state.or.us/ORSOSCMSearch/Search/RecordViewer.aspx?uri={}"   # for a person
DOCUMENT_STREAM = "https://records.sos.state.or.us/ORSOSCMSearch/Search/DocumentStream.ashx?uri={}"   # the file
FILING_PDF = BASE + "viewReceiptPDF.action?filingRsn={}"   # the file, where the Bulletin links it here
TITLE = "Oregon Secretary of State Administrative Rules"
# Where the site sends an address it knows no single rule for: an unknown number, a temporary
# rule that has run out, a number that several rules share. Every rule's address passes through
# this page (measured 2026-12-02), so only the place where a request ENDS says so, and only with
# one of these two sentences on the page: a fault of the site's shows at this address too.
SEARCH_PAGE = "ruleSearchResults.action"
NO_ONE_RULE_RE = re.compile(r"\bnot found\.|\breturned \d+ results?\.")

PAUSE = 3.0         # seconds of rest after an answer
RETRY_WAIT = 60.0   # seconds before an address that showed a sign of trouble is asked once more
CAP = 100           # requests in one sitting at the rules site, redirects included
FILINGS_CAP = 250   # ... and at the records server
LONGEST = 1200.0    # seconds one sitting may last
TIMEOUT = 60.0

TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
SUPPORT_ID_RE = re.compile(r"support ID(?:</b>)?(?: is)?:\s*<?\s*(\d{6,})", re.I)
CHAPTER_RE = re.compile(r"<h2>[^<]*\bChapter (\d{3})\s*</h2>")
DIVISION_RE = re.compile(r"\?selectedDivision=(\d+)'>\s*Division (\d+)&nbsp;")
PRINTED_RULE_RE = re.compile(rf">\s*({NUMBER})\s*<")
RULE_RE = re.compile(rf"<p>\s*<strong>\s*{NUMBER}\s*</strong>")
# On the page of a division: what every rule begins with, its first line, and what follows the last rule.
RULE_BLOCK = "<div class='rule_div'>"
BLOCK_RE = re.compile(rf"\s*<p>\s*<strong>\s*<a href='[^']*\?ruleVrsnRsn=(\d+)'>\s*({NUMBER})\s*</a>")
FOOTER = '<div class="sos-footer-wrapper">'
PDF_START = b"%PDF-"   # what every PDF begins with
# What the records server says, with HTTP 500, about a file that it cannot make.
NO_PDF = "Unable to generate PDF"
NO_PDFS_IN_A_ROW = 3   # ... and this many files one after the other are the server's trouble

# url: where the request ended, after redirects; body: the answer as it was sent, for a file
Page = namedtuple("Page", "url html body", defaults=(b"",))
# rules: {"333-002-0010": (version number, ...)}; divisions: {"333-002": the number in the address of its page};
# html: the page itself, for a reader of the titles
Listing = namedtuple("Listing", "rules divisions html", defaults=("",))


class SittingOver(Exception):
    """The site is not asked again in this run; the message says why."""


class WrongPage(Exception):
    """The site answered, but not with the page that was asked for. `certain`: that page settles
    it (another chapter's listing, the search page). Otherwise it was an error page, a 404 or a
    page that cannot be read, twice, and a site in trouble sends those too."""

    def __init__(self, why: str, certain: bool = False):
        super().__init__(why)
        self.certain = certain


class NoOneRule(WrongPage):
    """The address opens no rule: the site knows none of that number or, when `shared`, more than one."""

    def __init__(self, why: str, shared: bool):
        super().__init__(why, certain=True)
        self.shared = shared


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


class Sitting:
    """One sitting at one of the state's sites. See the module's text for the manners it keeps.
    `requests` is how many it has sent, `trouble` the one sign of trouble it has forgiven, `over`
    why it has ended ("" while it goes on). A site says what it is called (`name`), how many
    requests a sitting has (`cap`) and which pages are not its own (`_foreign`)."""

    name, cap = "", 0

    def __init__(self, *, sleep=time.sleep, clock=time.monotonic, **options):
        # A 429 is not waited out by the fetcher: it ends the sitting like any other refusal.
        self._fetcher = Fetcher(config_mod.load(REPO_ROOT / "_meta" / "corpus.yml"), backoff=(),
                                timeout=TIMEOUT, sleep=sleep, clock=clock, **options)
        self._fetcher.client().event_hooks["request"].append(self._before_a_request)
        self._sleep, self._clock = sleep, clock
        self._began = self._asked = self._rest_until = clock()
        self._waiting = False       # whether a request is out and its answer not in yet
        self.over = self.trouble = ""
        self.requests = 0

    def _foreign(self, page: Page) -> str:
        """Why this page is not one of the site's own, "" when it is."""
        raise NotImplementedError

    def _refusal_of_one(self, response: httpx.Response) -> str:
        """The site's own word that it cannot hand out what this one address names, "" when it is
        not that."""
        return ""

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
        if self.over:
            raise SittingOver(self.over)
        try:
            response = self._fetcher.get_response(url)
        except SittingOver:
            raise
        except Exception as error:  # noqa: BLE001 -- a fault nobody foresaw is no reason to go on asking
            status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
            one = self._refusal_of_one(error.response) if status else ""
            if one:
                raise WrongPage(f"{url}: {one}", certain=True) from error
            if status in (404, 410) or _got_no_answer(error):
                raise _SignOfTrouble(f"HTTP {status}" if status else str(error) or type(error).__name__,
                                     answered=status in (404, 410)) from error
            refused = isinstance(error, (FetchError, httpx.HTTPStatusError))
            self._end(f"{'it refused' if refused else 'its answer could not be read'}: {error}")
        finally:
            self._answered()
        page = Page(str(response.url), response.text, response.content)
        foreign = self._foreign(page)
        if foreign:
            self._end(foreign)
        return page

    def _before_a_request(self, _request):
        """The client calls this before everything it sends, the hops of a redirect included."""
        self._answered()
        if self.requests >= self.cap:
            self._end(f"the {self.cap} requests of one sitting were used up")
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
        self.over = f"{self.name} was left alone after {self.requests} request(s): {why}"
        raise SittingOver(self.over)


class RulesSite(Sitting):
    """One sitting at the rules site."""

    name, cap = "the rules site", CAP

    def _foreign(self, page: Page) -> str:
        # A PDF is the site's own only at a filing's address: there, and not where a redirect led.
        if page.url.startswith(FILING_PDF.format("")) and page.body.startswith(PDF_START):
            return ""
        return not_the_sites_own(page.html)

    def filing(self, filing_rsn: str) -> bytes:
        """The PDF of a filing that the Bulletin links at this site."""
        def read(page):
            if not page.body.startswith(PDF_START):
                raise _SignOfTrouble("the answer is no PDF")
            return page.body
        return self._read(FILING_PDF.format(filing_rsn), read)

    def page(self, url: str) -> Page:
        """Any page of the site, whole. Whether it is the one that was meant is the caller's to see."""
        return self._read(url, lambda page: page)

    def chapter_listing(self, chapter: str, url: str, may_be_empty: bool = False) -> Listing:
        """Every rule the site lists in `chapter`, with the version in force, and every division.
        `url` is the listing's address, from the catalog. The site's id for a chapter is not the
        chapter's number and may move, so the page has to name the chapter it lists. A listing
        with a rule that cannot be read is not taken for an answer, and neither is one that lists
        nothing, unless the caller knows of no rule there (`may_be_empty`)."""
        def read(page):
            lists = CHAPTER_RE.search(page.html)
            if not lists:
                raise _SignOfTrouble("the page names no chapter")
            if lists.group(1) != chapter:
                raise WrongPage(f"{url} lists chapter {lists.group(1)}, not chapter {chapter}", certain=True)
            rules, printed = parse_listing(page.html), set(PRINTED_RULE_RE.findall(page.html))
            if set(rules) != printed or not (rules or may_be_empty):
                raise _SignOfTrouble(f"the listing prints {len(printed)} rule number(s) and {len(rules)} can be read")
            return Listing(rules, {f"{chapter}-{int(n):03d}": i for i, n in DIVISION_RE.findall(page.html)},
                           page.html)
        return self._read(url, read)

    def division(self, name: str, url: str) -> dict:
        """{rule number: [Page, ...]} for every rule of the division `name` ("333-002"), in full,
        from the one page that prints them all. Each rule comes as a page of its own: the top of
        that page and the rule, without the other rules and the footer, so that it is read and
        stored like the rule's own page. Its url is the address of the version. A number that the
        state lists more than once has more than one page."""
        def read(page):
            top, *blocks = page.html.partition(FOOTER)[0].split(RULE_BLOCK)
            rules = [BLOCK_RE.match(b) for b in blocks]
            if not blocks or None in rules or FOOTER not in page.html:
                raise _SignOfTrouble(f"the page prints {len(blocks)} rule(s) and {len(blocks) - rules.count(None)} "
                                     "can be read" + ("" if FOOTER in page.html else ", and its footer is missing"))
            others = {r.group(2)[:7] for r in rules} - {name}
            if others:
                raise WrongPage(f"{url} is the page of division {', '.join(sorted(others))}, not of {name}",
                                certain=True)
            out = {}
            for rule, block in zip(rules, blocks):
                out.setdefault(rule.group(2), []).append(Page(version_url(rule.group(1)), (
                    f"{top}<!-- One rule of the page of division {name}. Its other rules and the footer are left "
                    f"out. -->\n{RULE_BLOCK}{block.rstrip()}\n</body>\n</html>\n")))
            return out
        return self._read(url, read)

    def rule_page(self, url: str) -> Page:
        """The page of one rule, by either kind of address. It may print another number than the
        address asks for: that is how the site answers for a renumbered rule."""
        def read(page):
            says = NO_ONE_RULE_RE.search(page.html)
            if SEARCH_PAGE in page.url and says:
                raise NoOneRule(f"{url} ends on the site's search page: it opens no rule",
                                shared="returned" in says.group())
            if not RULE_RE.search(page.html):
                raise _SignOfTrouble("the page prints no rule")
            return page
        return self._read(url, read)


class RecordsSite(Sitting):
    """One sitting at the records server, where most filings are kept that the Bulletin links."""

    name, cap = "the records server", FILINGS_CAP

    def _foreign(self, page: Page) -> str:
        support = SUPPORT_ID_RE.search(page.html)
        return "" if page.body.startswith(PDF_START) or not support else (
            f"it answered with a refusal instead of a filing (support ID {support.group(1)})")

    def _refusal_of_one(self, response: httpx.Response) -> str:
        if response.status_code != 500 or NO_PDF not in response.text:
            return ""
        self._no_pdfs += 1
        if self._no_pdfs == NO_PDFS_IN_A_ROW:
            self._end(f"it answered {NO_PDF!r} for {NO_PDFS_IN_A_ROW} files one after the other")
        return f"HTTP 500, {NO_PDF!r}: the server cannot hand out this file"

    def __init__(self, **options):
        super().__init__(**options)
        self._no_pdfs = 0    # files in a row that the server could not make

    def filing(self, pt_id: str) -> bytes:
        """The PDF of a filing, as it was handed in."""
        def read(page):
            if not page.body.startswith(PDF_START):
                raise _SignOfTrouble("the answer is no PDF")
            self._no_pdfs = 0
            return page.body
        return self._read(DOCUMENT_STREAM.format(pt_id), read)
