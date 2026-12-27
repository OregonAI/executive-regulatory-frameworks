#!/usr/bin/env python3
"""The selftest for `rules_site.py`: a pretend rules site, no network, no waiting.

  python3 src/rules_site_selftest.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import httpx  # noqa: E402

import rules_site  # noqa: E402
from repo_lib import Checks, normalize_volatile, snapshot_slice, snapshot_text  # noqa: E402
from rules_site import Listing, NoOneRule, RecordsSite, RulesSite, SittingOver, WrongPage  # noqa: E402

LISTING = rules_site.BASE + "displayChapterRules.action?selectedChapter="


def page(body: str, title: str = "Oregon Secretary of State Administrative Rules") -> str:
    return f"<html><head><title>{title}</title></head><body>{body}</body>\n</html>\n"


def listing(chapter: str, *rules) -> str:
    """A chapter listing. The page of division 1 has the address number 7001, and so on."""
    rows, heading = "", ""
    for number, rsn in rules:
        division = int(number[4:7])
        link = f"<h3><a href='/oard/displayDivisionRules.action;JSESSIONID_OARD=a!-1?selectedDivision={7000 + division}'>"
        if link != heading:
            heading = link
            rows += f"{link}Division {division}&nbsp;-&nbsp;A PART\n</a></h3><div>{link}A PART\n</a></h3>"
        rows += (f"<p><strong><a href='/oard/viewSingleRule.action;JSESSIONID_OARD=a!-1?ruleVrsnRsn={rsn}'>"
                 f"{number}</a></strong>&nbsp;&nbsp;A Rule\n</p>")
    return page(f"<h1>An Agency</h1><h2>A Board - Chapter {chapter}</h2>{rows}")


def division(name: str, *rules) -> str:
    """The page of a division, shaped like the ones read on 2026-12-22. A rule: number, version, title, text."""
    blocks = "".join(f"""<div class='rule_div'>


            <p><strong><a href='/oard/viewSingleRule.action;JSESSIONID_OARD=a!-1?ruleVrsnRsn={rsn}'>{number}</a></strong>

                <br><strong>{title}</strong></p>
            <p><p>{text}</p>
</p>

            <p>
                    <b>Statutory/Other Authority:</b>&nbsp;ORS 1.002<br>
                <b>History:</b><br>
            <a href='/oard/viewReceiptTRIM.action;JSESSIONID_OARD=a!-1?ptId=1'>TST 1-2024, adopt filed 07/26/2024</a><br>
            </p>
            </div>
""" for number, rsn, title, text in rules)
    chapter, part = name.split("-")
    return page(f"""<div id="content"><h1><a href='/oard/x'>A Board</a></h1><h2><a href='/oard/x'>Chapter {chapter}</a></h2>
        <h3>Division {int(part)}<br>A PART</h3>
{blocks}        </div>

<div class="sos-footer-wrapper"><li>System Requirements</li> <div class="copyright">All Rights Reserved</div></div>""")


CHAPTER_101 = listing("101", ("101-001-0005", 328381), ("101-001-0015", 10))
REFUSAL = page("<p>Our cyber-security service has identified a problem that prevents us from completing "
               "your request.</p><p><strong>Your support ID is: <11674731153916359614>.</strong></p>",
               title="Oregon Secretary of State Captcha/Support ID")
SCRIPT_CHECK = ("<html><head><noscript>Please enable JavaScript to view the page content.<br/>"
                "Your support ID is: 1234567.</noscript></head><body></body></html>")
MAINTENANCE = page("We're Workin' on It!", title="Oregon Secretary of State : We&#39;re Workin&#39; on It!")
CUT_OFF = CHAPTER_101[:len(CHAPTER_101) // 2]
SITE_ERROR = page('<div class="errors">Error retrieving chapter and current rules.</div>')
# Not text, and with words in it that would be a refusal on a page.
PDF = b"%PDF-1.4 \xe2\xe3\xcf\xd3\x00\xff Your support ID is: 1234567. " + b"a filing, as it was handed in. " * 9
RULE = page("<h2>Chapter 101</h2><p><strong>101-001-0005</strong>\n<br><strong>A Rule\n</strong></p>")


def served(pdf: bytes):
    """A filing as the records server hands it out: the file itself."""
    return lambda url: httpx.Response(200, content=pdf, headers={"Content-Type": "application/pdf"})


FILING = served(PDF)


def no_pdf(url: str) -> httpx.Response:
    """The records server's own word that it cannot hand out this one file, as seen on 2026-12-23."""
    return httpx.Response(500, html=(
        "<html><head><title>PDF Error</title></head><body><h2 style='color: darkred;'>Unable to generate PDF</h2>"
        "<p> Error: Cannot write to the output file.</p></body></html>"))


def _redirect(to: str) -> httpx.Response:
    return httpx.Response(302, headers={"Location": to, "Set-Cookie": "JSESSIONID_OARD=abc; Path=/oard"})


TO_THE_SEARCH_PAGE = _redirect("/oard/ruleSearchResults.action;JSESSIONID_OARD=x!-1?ruleNumber=101-001-0005")
TO_THE_RULE = _redirect("/oard/viewSingleRule.action?ruleVrsnRsn=1")


class Pretend:
    """A pretend site and a pretend clock. `answers` are used up one per request (the last one
    repeats): a page, a status number, an exception, or (seconds it takes, one of those). A
    single function is asked for the answer to each address instead. `site`: which one it plays."""

    def __init__(self, *answers, site=RulesSite):
        self.answers, self.seen, self.now, self.sent_at = list(answers), [], 0.0, []
        self.site = site(transport=httpx.MockTransport(self._answer), sleep=self._sleep, clock=lambda: self.now)

    def _sleep(self, seconds):
        self.now += seconds

    def _answer(self, request):
        self.seen.append(request)
        self.sent_at.append(self.now)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if callable(a):
            a = a(str(request.url))
        if isinstance(a, tuple):
            self.now += a[0]
            a = a[1]
        if isinstance(a, Exception):
            raise a
        if isinstance(a, httpx.Response):
            return a
        return httpx.Response(a, text="") if isinstance(a, int) else httpx.Response(200, html=a)

    def ask(self, chapter="101", **options):
        """The listing, or the error that came instead."""
        try:
            return self.site.chapter_listing(chapter, LISTING + "36", **options)
        except (SittingOver, WrongPage) as e:
            return e

    def whole(self, name="101-001"):
        """The rules of the division, or the error that came instead."""
        try:
            return self.site.division(name, rules_site.BASE + "displayDivisionRules.action?selectedDivision=7001")
        except (SittingOver, WrongPage) as e:
            return e

    def rule(self):
        """The page of rule 101-001-0005, or the error that came instead."""
        try:
            return self.site.rule_page(rules_site.BASE + "view.action?ruleNumber=101-001-0005")
        except (SittingOver, WrongPage) as e:
            return e


def _listings(check):
    p = Pretend(listing("101", ("101-001-0005", 328381), ("101-001-0015", 10), ("101-020-0010", 11)))
    got = p.ask()
    check("a chapter listing gives every rule number and the version in force",
          got.rules == {"101-001-0005": ("328381",), "101-001-0015": ("10",), "101-020-0010": ("11",)})
    check("...and the page itself, for a reader of the titles", got.html == p.answers[0])
    check("...and the number in the address of each division's page", got.divisions == {"101-001": "7001", "101-020": "7020"})
    check("...for one request", len(p.seen) == 1 and p.site.requests == 1)
    p = Pretend(CHAPTER_101)
    got = p.ask("102")
    check("the listing of another chapter settles it at once, and says which one came",
          isinstance(got, WrongPage) and got.certain and "101" in str(got) and len(p.seen) == 1)
    check("...and the sitting goes on", isinstance(p.ask("101"), Listing) and not p.site.trouble)
    p = Pretend(page("<h2>A Board - Chapter 101</h2><h3>Division 25&nbsp;-&nbsp;General</h3>"))
    check("a chapter that holds no rule is an answer when the caller says that it may be empty",
          p.ask(may_be_empty=True).rules == {} and len(p.seen) == 1 and not p.site.trouble)
    p = Pretend(CHAPTER_101.replace("ruleVrsnRsn=", "x="), SITE_ERROR)
    check("...but not one whose rules cannot be read, and not the site's error page",
          isinstance(p.ask(may_be_empty=True), SittingOver | WrongPage))


def _whole_divisions(check):
    first = ("101-001-0005", 11, "Purpose", "<div>(1) The rules begin here, see 101-001-0015.</div>")
    second = ("101-001-0015", 12, "Scope", "(1) They apply to all.")
    p = Pretend(division("101-001", first, second))
    got = p.whole()
    check("one request gives every rule of a division, each with the address of its version",
          {n: [x.url for x in pages] for n, pages in got.items()}
          == {"101-001-0005": [rules_site.BASE + "viewSingleRule.action?ruleVrsnRsn=11"],
              "101-001-0015": [rules_site.BASE + "viewSingleRule.action?ruleVrsnRsn=12"]} and len(p.seen) == 1)

    def text(number):
        raw = normalize_volatile(got[number][0].html.encode())
        return snapshot_slice(f"oar-{number}", f"oar-{number}", snapshot_text(raw)).strip()
    check("...as a page of its own that is cut like the rule's own page: without its neighbours and the footer",
          [text(n) for n in got] ==
          ["101-001-0005 Purpose (1) The rules begin here, see 101-001-0015. Statutory/Other Authority: ORS 1.002 "
           "History: TST 1-2024, adopt filed 07/26/2024",
           "101-001-0015 Scope (1) They apply to all. Statutory/Other Authority: ORS 1.002 "
           "History: TST 1-2024, adopt filed 07/26/2024"])
    check("...and that is still a whole page of the site's", not any(
        rules_site.not_the_sites_own(x.html) for pages in got.values() for x in pages))
    got = Pretend(division("101-001", first, (first[0], 13, *first[2:]))).whole()
    check("a number that the state lists twice has two pages",
          [x.url[-2:] for x in got["101-001-0005"]] == ["11", "13"])
    p = Pretend(division("101-002", ("101-002-0010", 14, "Fees", "None.")), CHAPTER_101)
    got = p.whole()
    check("the page of another division settles it at once, and says which one came",
          isinstance(got, WrongPage) and got.certain and "101-002" in str(got) and len(p.seen) == 1)
    right = division("101-001", first, second)
    for name, answer in (("the site's own error page", SITE_ERROR),
                         ("a page with a rule that cannot be read", right.replace("ruleVrsnRsn=12'", "ruleVrsnRsn='")),
                         ("a page that prints no rule", division("101-001")),
                         ("a page whose footer is not where it was", right.replace("sos-footer-wrapper", "footer"))):
        p = Pretend(answer, right)
        check(f"{name} is no answer for a division: it is asked for once more",
              isinstance(p.whole(), dict) and bool(p.site.trouble))


def _rule_pages(check):
    p = Pretend(RULE)
    check("a rule's page is a page that prints a rule", "A Rule" in p.rule().html and len(p.seen) == 1)
    for name, says, shared in (
            ("there is no such rule", "<li><span>Rule with number 101-001-0005 not found.</span></li>", False),
            ("several rules share the number", "<p>Your search for 101-001-0005 returned 2 results.</p>", True)):
        p = Pretend(TO_THE_SEARCH_PAGE, page(says), CHAPTER_101)
        got = p.rule()
        check(f"an address that ends on the site's search page settles it at once when it says that {name}",
              isinstance(got, NoOneRule) and got.certain and "search page" in str(got) and len(p.seen) == 2)
        check("...and says which of the two it is", got.shared is shared)
        check("...and the sitting goes on", isinstance(p.ask(), Listing) and not p.site.trouble)
    # Every rule's address passes through the search page, so a fault of the site's shows there too.
    p = Pretend(TO_THE_SEARCH_PAGE, SITE_ERROR, TO_THE_RULE, RULE)
    check("the site's error page in the place of its search page says nothing about the rule: it is asked for once more",
          "A Rule" in getattr(p.rule(), "html", "") and bool(p.site.trouble))
    p = Pretend(TO_THE_SEARCH_PAGE, SITE_ERROR, TO_THE_SEARCH_PAGE, SITE_ERROR, CHAPTER_101)
    got = p.rule()
    check("...and twice is a wrong page, but not for certain",
          isinstance(got, WrongPage) and not got.certain and len(p.seen) == 4)


def _the_bulletin_and_its_filings(check):
    index = page("<h1>Oregon Bulletin</h1>")
    p = Pretend(index, REFUSAL)
    check("any other page of the rules site comes whole", p.site.page(rules_site.BASE + "displayBulletins.action").html == index)

    def filing(p):
        try:
            return p.site.filing("101")
        except (SittingOver, WrongPage) as e:
            return e
    p = Pretend(FILING, site=RecordsSite)
    check("a filing is the file the records server sends, byte for byte, for one request",
          filing(p) == PDF and [str(r.url) for r in p.seen] == [
              "https://records.sos.state.or.us/ORSOSCMSearch/Search/DocumentStream.ashx?uri=101"])
    filing(p)
    check("...read with the same manners: one at a time, with a rest after each",
          p.sent_at[1] - p.sent_at[0] == rules_site.PAUSE)
    for name, answer in (("the firewall's refusal", REFUSAL), ("a script check", SCRIPT_CHECK), ("HTTP 403", 403)):
        p = Pretend(FILING, answer, FILING, site=RecordsSite)
        filing(p)
        got = filing(p)
        check(f"...and {name} ends the sitting there too", isinstance(got, SittingOver) and str(filing(p)) == str(got)
              and len(p.seen) == 2 and p.site.over == str(got))
    p = Pretend(page("no document"), FILING, site=RecordsSite)
    check("a page without a PDF is asked for once more", filing(p) == PDF and len(p.seen) == 2)
    p = Pretend(page("no document"), page("no document"), FILING, site=RecordsSite)
    check("...and twice is a filing that cannot be read, and the next one is",
          isinstance(filing(p), WrongPage) and filing(p) == PDF and not p.site.over)
    p = Pretend(no_pdf, FILING, site=RecordsSite)
    got = filing(p)
    check("a filing that the server says it cannot hand out is a wrong page at once, and for certain",
          isinstance(got, WrongPage) and got.certain and "Unable to generate PDF" in str(got) and len(p.seen) == 1)
    check("...which is no sign of trouble, and the next filing gets its turn without the minute of a second try",
          not p.site.trouble and filing(p) == PDF and p.sent_at[1] - p.sent_at[0] == rules_site.PAUSE)
    p = Pretend(no_pdf, no_pdf, no_pdf, FILING, site=RecordsSite)
    filing(p), filing(p)
    got = filing(p)
    check("...but three of them one after the other are the server's trouble: the sitting ends",
          isinstance(got, SittingOver) and "Unable to generate PDF" in str(got) and str(filing(p)) == str(got)
          and len(p.seen) == 3)
    p = Pretend(no_pdf, no_pdf, FILING, no_pdf, no_pdf, FILING, site=RecordsSite)
    got = [filing(p) for _ in range(6)]
    check("...and a filing that is served in between starts the count again",
          got[2] == got[5] == PDF and not p.site.over and len(p.seen) == 6)
    for name, answer in (("another HTTP 500", httpx.Response(500, html=page("Something broke."))),
                         ("HTTP 503", 503), ("a timeout", httpx.ReadTimeout("slow")),
                         ("a dropped connection", httpx.RemoteProtocolError("gone"))):
        p = Pretend(answer, answer, FILING, site=RecordsSite)
        check(f"...while {name} there is a sign of trouble as before: a second try, and then the sitting ends",
              isinstance(filing(p), SittingOver) and len(p.seen) == 2)
    p = Pretend(no_pdf, CHAPTER_101)
    check("the rules site has no such word: that answer there is a sign of trouble like any other",
          isinstance(p.ask(), Listing) and bool(p.site.trouble) and len(p.seen) == 2)
    p = Pretend(httpx.Response(502, html=no_pdf("").text), FILING, site=RecordsSite)
    check("...and those words with another status than 500 are no word about the file",
          filing(p) == PDF and len(p.seen) == 2 and bool(p.site.trouble))
    p = Pretend(FILING, site=RecordsSite)
    check(f"a sitting there stops at {rules_site.FILINGS_CAP} requests",
          sum(not isinstance(filing(p), Exception) for _ in range(rules_site.FILINGS_CAP + 1)) == len(p.seen)
          == rules_site.FILINGS_CAP <= 250)
    p = Pretend(FILING, site=RecordsSite)
    check("a sitting there is long enough for the filings of a month (190 in July 2026)",
          not any(isinstance(filing(p), Exception) for _ in range(190)))


def _a_filing_at_the_rules_site(check):
    def filing(p):
        try:
            return p.site.filing("63876")
        except (SittingOver, WrongPage) as e:
            return e
    p = Pretend(FILING)
    check("a filing that the Bulletin links at the rules site is the file it sends, byte for byte, for one request",
          filing(p) == PDF and [str(r.url) for r in p.seen] == [
              "https://secure.sos.state.or.us/oard/viewReceiptPDF.action?filingRsn=63876"])


    p = Pretend(SITE_ERROR, SITE_ERROR, FILING)
    got = filing(p)
    check("...and the site's own error page instead of it, twice, is a wrong page and no filing",
          isinstance(got, WrongPage) and len(p.seen) == 2)
    check("...and the next address still gets its turn", filing(p) == PDF and not p.site.over)
    p = Pretend(REFUSAL, FILING)
    got = filing(p)
    check("...while the firewall's refusal there ends the sitting",
          isinstance(got, SittingOver) and "11674731153916359614" in str(got) and str(filing(p)) == str(got)
          and len(p.seen) == 1)


    p = Pretend(FILING, CHAPTER_101)
    check("...and a PDF at any other address of the site is still no page of its own",
          isinstance(p.ask(), SittingOver) and len(p.seen) == 1)
    p = Pretend(_redirect("https://files.example.net/x.pdf"), FILING)
    check("...nor is a PDF that a redirect leads to from the filing's address: it is not the filing",
          isinstance(filing(p), SittingOver) and len(p.seen) == 2)


def _another_page_of_the_site(check):
    unreadable = CHAPTER_101.replace("ruleVrsnRsn=10'", 'ruleVrsnRsn=10"')
    for name, answer, ask, right in (
            ("the site's own error page for a listing", SITE_ERROR, Pretend.ask, CHAPTER_101),
            ("HTTP 404 for a listing", 404, Pretend.ask, CHAPTER_101),
            ("a listing that lists nothing", page("<h2>Chapter 101</h2>There are no rules to display."),
             Pretend.ask, CHAPTER_101),
            ("a listing with one rule that cannot be read", unreadable, Pretend.ask, CHAPTER_101),
            ("the site's own error page for a rule", SITE_ERROR, Pretend.rule, RULE),
            ("HTTP 410 for a rule", 410, Pretend.rule, RULE)):
        p = Pretend(answer, right)
        check(f"{name} is asked for once more, after a wait",
              not isinstance(ask(p), Exception) and p.sent_at[1] - p.sent_at[0] >= rules_site.RETRY_WAIT)
        check("...and the sitting remembers it as a sign of trouble", bool(p.site.trouble))
        p = Pretend(answer, answer, right, answer, right)
        got = ask(p)
        check(f"{name} twice is a wrong page, but not for certain",
              isinstance(got, WrongPage) and not got.certain and len(p.seen) == 2)
        check("...the next address is still asked for", not isinstance(ask(p), Exception))
        got = ask(p)
        check("...and the next sign of trouble ends the sitting: it is the site, not the address",
              isinstance(got, SittingOver) and len(p.seen) == 4)
    p = Pretend(503, CHAPTER_101, SITE_ERROR)
    p.ask()
    got = p.ask()
    check("a request without an answer and an error page are two signs of the same trouble, and both are named",
          isinstance(got, SittingOver) and "503" in str(got) and "no chapter" in str(got))
    p = Pretend(503, SITE_ERROR, CHAPTER_101)
    check("...also when they come for the same address", isinstance(p.ask(), SittingOver) and len(p.seen) == 2)


def _wrong_pages_end_it(check):
    for name, answer, says in (
            ("the firewall's refusal", REFUSAL, "11674731153916359614"),
            ("its refusal as it was printed in 2025", REFUSAL.replace("is: <11674731153916359614>", "is: < 836786382436199373>"),
             "836786382436199373"),
            ("a script check", SCRIPT_CHECK, "1234567"),
            ("the office's maintenance page", MAINTENANCE, "Workin' on It"),
            ("half a page", CUT_OFF, "cut off"),
            ("HTTP 403", 403, "it refused: "),
            ("HTTP 429", 429, "it refused: "),
            ("an error nobody foresaw", RuntimeError("nobody foresaw this"), "could not be read: nobody foresaw")):
        p = Pretend(CHAPTER_101, answer, CHAPTER_101)
        p.ask()
        got = p.ask()
        check(f"{name} ends the sitting and the reason says so ({says})",
              isinstance(got, SittingOver) and says in str(got))
        again = p.ask()
        check(f"...and after {name} nothing more is asked",
              isinstance(again, SittingOver) and str(again) == str(got) and len(p.seen) == 2)


def _no_answer(check):
    for name, fault in (("a timeout", httpx.ReadTimeout("slow")), ("a refused connection", httpx.ConnectError("no")),
                        ("a dropped connection", httpx.RemoteProtocolError("gone")), ("HTTP 503", 503)):
        p = Pretend(fault, CHAPTER_101)
        check(f"{name} is tried once more", isinstance(p.ask(), Listing) and len(p.seen) == 2)
        check(f"...after a wait of {rules_site.RETRY_WAIT:g} seconds",
              p.sent_at[1] - p.sent_at[0] >= rules_site.RETRY_WAIT)
        p = Pretend(fault, fault, CHAPTER_101)
        check(f"{name} twice ends the sitting", isinstance(p.ask(), SittingOver) and len(p.seen) == 2)
        p = Pretend(fault, CHAPTER_101, fault, CHAPTER_101)
        p.ask()
        check(f"{name} on two different pages ends the sitting too",
              isinstance(p.ask(), SittingOver) and len(p.seen) == 3)


def _manners(check):
    check("the manners are no worse than these: 3 seconds of rest, a minute before a second try, "
          "100 requests, 20 minutes",
          rules_site.PAUSE >= 3 and rules_site.RETRY_WAIT >= 60 and rules_site.CAP <= 100
          and rules_site.LONGEST <= 1200 and rules_site.TIMEOUT <= 60)
    p = Pretend(CHAPTER_101)
    p.ask(), p.ask()
    check(f"there is a rest of {rules_site.PAUSE:g} seconds between two requests",
          p.sent_at[1] - p.sent_at[0] == rules_site.PAUSE)
    p = Pretend((20.0, CHAPTER_101))
    p.ask(), p.ask()
    check("...and a slow answer earns the site as long a rest as it took",
          p.sent_at[1] - p.sent_at[0] == 40.0)
    p = Pretend((90.0, SITE_ERROR), CHAPTER_101)
    p.ask()
    check("...also before a second try, when the answer took longer than the wait for one",
          p.sent_at[1] - p.sent_at[0] == 180.0)
    p = Pretend(CHAPTER_101)
    for _ in range(rules_site.CAP):
        p.ask()
    got = p.ask()
    check(f"a sitting stops at {rules_site.CAP} requests",
          isinstance(got, SittingOver) and len(p.seen) == rules_site.CAP and str(rules_site.CAP) in str(got))
    p = Pretend((rules_site.LONGEST / 3 + 1, CHAPTER_101))
    p.ask(), p.ask()
    got = p.ask()
    check(f"a sitting stops after {rules_site.LONGEST / 60:g} minutes",
          isinstance(got, SittingOver) and "minutes" in str(got) and len(p.seen) == 2)
    p = Pretend((55.0, CHAPTER_101))
    while not isinstance(p.ask(), SittingOver):
        pass
    check("...and sends nothing after them: the rest before a request counts",
          max(p.sent_at) <= rules_site.LONGEST)

    p = Pretend(TO_THE_RULE, RULE)
    got = p.rule()
    check("a redirect is followed, counted, and the page says where it ended",
          p.site.requests == 2 and got.url.endswith("viewSingleRule.action?ruleVrsnRsn=1"))
    check("...and the rest comes before the second request of a redirect too",
          p.sent_at[1] - p.sent_at[0] == rules_site.PAUSE)
    check("one sitting is one session: the site's cookie is sent back",
          "JSESSIONID_OARD=abc" in p.seen[1].headers.get("Cookie", ""))
    p = Pretend(TO_THE_RULE, httpx.ReadTimeout("slow"), TO_THE_RULE, RULE)
    p.rule()
    check("a visit that breaks off after a redirect is counted in full, and so is its second try",
          p.site.requests == len(p.seen) == 4)
    p = Pretend(TO_THE_RULE)
    check("an address that redirects for ever cannot use more than the sitting's requests",
          isinstance(p.rule(), SittingOver) and len(p.seen) <= rules_site.CAP)
    names = {r.headers["User-Agent"] for r in p.seen}
    check("every request says who is asking and where to find us",
          len(names) == 1 and "OregonAI-CivicCorpus" in min(names)
          and "github.com/OregonAI/executive-regulatory-frameworks" in min(names))


def selftest() -> int:
    check = Checks()
    for proof in (_listings, _whole_divisions, _rule_pages, _the_bulletin_and_its_filings, _a_filing_at_the_rules_site,
                  _another_page_of_the_site,
                  _wrong_pages_end_it, _no_answer, _manners):
        proof(check)
    return check.report("rules_site selftest")


if __name__ == "__main__":
    raise SystemExit(selftest())
