"""Ingestion/refresh machinery shared by intake batches and the check-updates skill.
HC-1: everything written into '## Full text' comes from the fetched snapshot text —
never from model knowledge. Effective/version dates are NEVER updated automatically;
a changed source gets a TODO marker for human transcription."""
import functools
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from corpus_toolkit.sources.fetch import Fetcher

from repo_lib import (DIR_DOC_TYPE, JURISDICTION_WIDE_DIRS, REPO_ROOT, SNAPSHOT_DIR,
                      content_hash, normalize_ws, parse_frontmatter, snapshot_slice)
from rules_site import BASE as RULES_SITE, RECORD_VIEWER

FURN_RE = re.compile(
    r"(Page[s]? \d+ of \d+\s*$)|(^Level 1, Published)|(^\.\d+ OF \.\d+$)|"
    r"(^Policy No: .*)|(^Statewide Procedure No: .*)|(^OAM \d\d\.\d\d\.\d\d.{0,40}$)|"
    r"(^Policy: \d.*Effective)")
FURN_HINTS = ("page", "oregon accounting manual", "policy no", "statewide policy",
              "level 1, published", "effective:", "reviewed:")

# Per-agency page-furniture patterns (data, not one ever-growing regex). Each
# agency's PDFs have their own running header/footer; the shared FURN_RE handles DAS/OAM.
# A running footer whose page number varies per page ("Effective: 04/14/21  Page 3") is
# NOT caught by the repeated-identical-line rule below, so agencies with that style need
# an explicit pattern here. Keyed by registry slug.
AGENCY_FURNITURE = {
    "department-of-corrections": [
        re.compile(r"^Effective:\s*[\d/]+\s+Page\s+\d+"),   # per-page footer
    ],
    # ODHS|OHA shared "Operational Policy" template (OSH, ISPO, DHS agency policies):
    # per-page footer "Page N of M          <policy code> (mm/yy)" — the shared FURN_RE's
    # 'Page N of M' pattern requires end-of-line, but this template appends a trailing
    # policy-number/date, so it needs its own pattern.
    "oregon-health-authority": [
        re.compile(r"^Page\s+\d+\s+of\s+\d+\b"),
    ],
    "department-of-human-services": [
        re.compile(r"^Page\s+\d+\s+of\s+\d+\b"),
    ],
    # per-page footer "Page N of M   <num> <title>   Effective: MM/DD/YYYY" — trailing
    # effective-date text means the shared FURN_RE's end-of-line 'Page N of M' doesn't match.
    "oregon-youth-authority": [
        re.compile(r"^Page\s+\d+\s+of\s+\d+\s+\S.*Effective:\s*[\d/]+\s*$"),
    ],
    # repeated per-page "ORDER NO." header field (its value is a stamp/image, not extracted
    # text, so the label alone repeats on every page with nothing after it)
    "public-utility-commission": [
        re.compile(r"^ORDER NO\.\s*$"),
    ],
    # DEQ IMDs span 2001-2026 with no single template (different authors/divisions), so
    # footers vary; this narrow pattern only strips a bare "M/D/YYYY" per-page date-stamp
    # footer, optionally followed by a short page-number token — never matches real body
    # text, which doesn't consist of just a date.
    "department-of-environmental-quality": [
        re.compile(r"^\d{1,2}/\d{1,2}/\d{4}\s*[ivxIVX0-9]{0,4}\s*$"),
    ],
}


def clean_pdf_text(raw: str, agency: str | None = None):
    """Strip page furniture from pdftotext output. Returns (text, conversion_notes).
    `agency` (registry slug) adds that agency's furniture patterns to the shared ones."""
    extra = AGENCY_FURNITURE.get(agency or "", ())
    lines = raw.replace("\f", "\n").splitlines()
    counts = Counter(normalize_ws(l) for l in lines if normalize_ws(l))
    stripped = Counter()
    out = []
    for l in lines:
        nl = normalize_ws(l)
        low = nl.lower()
        if nl and len(nl) < 140 and (FURN_RE.search(nl) or any(p.search(nl) for p in extra)):
            stripped[re.sub(r"\d+", "N", nl)[:55]] += 1
            continue
        if nl and counts[nl] >= 3 and len(nl) < 130 and any(h in low for h in FURN_HINTS):
            stripped[nl[:55]] += 1
            continue
        if re.fullmatch(r"\d{1,3}", nl) and counts[nl] >= 2:
            stripped["(bare page numbers)"] += 1
            continue
        out.append(l.rstrip())
    res, blank = [], 0
    for l in out:
        if not l.strip():
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        res.append(l)
    notes = "; ".join(f"stripped page line '{k}' x{v}" for k, v in stripped.most_common(4))
    return "\n".join(res).strip("\n"), (notes or "no page furniture detected")


# What a regenerated ORS section's frontmatter says about how its text was made (#463). One
# declaration: the generator, the offline regenerator and the refresh path all write it.
ORS_CONVERSION_NOTES = ("sliced the section's text out of the shared chapter snapshot; the "
                        "paragraph breaks are the publisher's own, one blank line between "
                        "paragraphs (whitespace-only)")


def flow_to_lines(norm_text: str) -> str:
    """Break a whitespace-collapsed slice at subsection markers (whitespace-only change)."""
    t = re.sub(r" (?=\(\d{1,2}\) )", "\n\n", norm_text)
    t = re.sub(r" (?=History: )", "\n\n", t)
    t = re.sub(r" (?=Statutory/Other Authority)", "\n\n", t)
    return t


def output_dir_for(doc_type: str, agency: str | None = None) -> Path:
    """The one correct directory for a new document of this doc_type — the single
    place ingestion code should derive a target path from, instead of hand-typing
    'agencies/<slug>/policies' (or similar) and risking the procedures/policies mixup
    this function exists to prevent. Mirrors DIR_DOC_TYPE / validate_frontmatter.py's
    CI-enforced check, so a mistake here would be caught even without this helper —
    but using it means new code is correct by construction."""
    body_dir = next((d for d, dt in DIR_DOC_TYPE.items() if dt == doc_type), None)
    if body_dir is None:
        raise ValueError(f"no known directory for doc_type {doc_type!r}")
    if body_dir in JURISDICTION_WIDE_DIRS:
        return REPO_ROOT / body_dir
    if not agency:
        raise ValueError(f"doc_type {doc_type!r} is agency-scoped; pass agency=")
    return REPO_ROOT / "agencies" / agency / body_dir


_FETCHER = None


def _fetcher() -> Fetcher:
    """The one Fetcher this process uses. Rate limiting is per-instance state, so the
    nine ingesters that import `fetch` have to share an instance to share a host clock."""
    global _FETCHER
    if _FETCHER is None:
        from corpus_toolkit import config as config_mod
        _FETCHER = Fetcher(config_mod.load(REPO_ROOT / "_meta" / "corpus.yml"))
        _FETCHER.client().event_hooks["request"].append(     # a redirect too
            lambda request: leave_to_the_polite_reader(str(request.url)))
    return _FETCHER


class OnlyThePoliteReader(ValueError):
    """An address that only `rules_site.py` may ask."""


def leave_to_the_polite_reader(url: str) -> None:
    """The state's rules site and records server stand behind a firewall, so only `rules_site.py`,
    which spaces and counts its requests, may ask them. Raises before anything is sent."""
    asked = urlsplit(url)
    rules, records = urlsplit(RULES_SITE), urlsplit(RECORD_VIEWER)
    host = (asked.hostname or "").rstrip(".")     # a host may end in a dot, and IIS takes any case and `//`
    path = re.sub("/+", "/", asked.path.lower())
    if host == records.hostname or (host == rules.hostname and path.startswith(rules.path.rstrip("/"))):
        raise OnlyThePoliteReader(f"{url}: only src/rules_site.py asks this server")


def fetch(url: str) -> bytes:
    """Fetch a source's bytes through the platform's fetch discipline (ADR 0016).

    This is the choke point every ingester in this repo reaches the network through, which
    is why it is the thing worth getting right once. It used to send
    `Mozilla/5.0 (executive-regulatory-frameworks updater; ...)` -- a browser's name with
    ours in the comment -- at agency servers, unthrottled. `Fetcher` sends
    `OregonAI-CivicCorpus/<version> (+<this repo>; public-records archival)`, completes this
    corpus's declared TLS chains, and keeps requests to one host `min_interval` apart.

    Raises rather than returning an error body: `Refused`/`Challenge` (both `FetchError`)
    for a refusal, httpx's `HTTPStatusError` for any other non-2xx. Callers that treated
    urllib's `HTTPError` as an exception keep working unchanged."""
    leave_to_the_polite_reader(url)
    return _fetcher().get(url).body


def fetch_page(url: str):
    """`fetch`, keeping what it throws away: the status, the content type and the FINAL url
    after redirects. A caller that must tell a rule from a soft-404 needs the last (#439)."""
    leave_to_the_polite_reader(url)
    return _fetcher().get(url)


def build_fulltext(fm: dict) -> tuple:
    """(full text, conversion notes) for a doc from its committed snapshot. None if no text."""
    doc_id = fm["id"]
    snap_id = fm.get("snapshot_id") or doc_id
    txt_path = SNAPSHOT_DIR / f"{snap_id}.txt"
    if not txt_path.is_file():
        return None, None
    raw = txt_path.read_text(encoding="utf-8", errors="replace")
    if len(normalize_ws(raw)) < 200:
        return None, None
    if doc_id.startswith("ors-") and snap_id.startswith("ors-chapter-"):
        from repo_lib import snapshot_slice_paragraphs
        sl = snapshot_slice_paragraphs(doc_id, snap_id, raw)
        return (sl, ORS_CONVERSION_NOTES) if sl else (None, None)
    sl = snapshot_slice(doc_id, snap_id, raw)
    if doc_id.startswith(("ors-", "oar-")):
        return flow_to_lines(sl), ("sliced the document's own text out of the shared snapshot; "
                                   "line breaks inserted at subsection markers (whitespace-only)")
    if snap_id != doc_id:
        text, notes = clean_pdf_text(sl, fm.get("agency"))
        return text, f"slice of the shared snapshot; {notes}"
    return clean_pdf_text(raw, fm.get("agency"))


_BANNER_DATE_RE = re.compile(r'(\(retrieved )\d{4}-\d{2}-\d{2}([,)])')
_PROSE_DATE_RE = re.compile(r'(· retrieved )\d{4}-\d{2}-\d{2}( ·)')


def restamp_retrieved_prose(text: str, old_date: str, new_date: str) -> str:
    """Re-stamp the two PROSE copies of a document's retrieval date (#424) the same way
    `refresh_document()` already re-stamps the two spellings of the source hash.

    The two prose spellings:
      banner   (retrieved D).            or   (retrieved D, 2025 Edition).
      prose    · retrieved D ·

    Matched on the surrounding punctuation exactly as `src/provenance_dates.py` reads
    them back (BANNER_RE allows a trailing qualifier before the close-paren, for the
    statute/constitution "D, 2025 Edition" spelling), so a document this function has
    touched is one that gate reads as agreeing. Unlike a plain string replace keyed on
    `old_date`, this replaces WHATEVER date currently sits in each spelling -- so a
    document whose prose already disagrees with frontmatter (the 25 executive orders
    recovered #424's non-finding showed, or any future hand-edited document) is restamped
    too, not silently skipped because its prose date never equaled `old_date`.
    `old_date` is accepted for backward compatibility but no longer consulted."""
    text = _BANNER_DATE_RE.sub(rf'\g<1>{new_date}\g<2>', text)
    text = _PROSE_DATE_RE.sub(rf'\g<1>{new_date}\g<2>', text)
    return text


def refresh_document(md_path: Path, today: str) -> str:
    """Re-fetch a document's source. Returns 'unchanged' | 'updated' | 'error: ...'.
    On change: refreshes snapshot (+.txt), frontmatter retrieved/source_sha256/
    conversion_notes, and regenerates ONLY the '## Full text' section. Effective/version
    dates get a TODO marker — humans transcribe those from the new source (HC-1)."""
    fm, _ = parse_frontmatter(md_path)
    snap_id = fm.get("snapshot_id") or fm["id"]
    fmt = fm["source_format"]
    try:
        raw = fetch(fm["source_url"])
    except Exception as e:
        return f"error: fetch failed ({e})"
    if fmt == "pdf" and raw[:5] != b"%PDF-":
        return "error: fetched content is not a PDF"
    new_sha = content_hash(raw, fmt)
    if new_sha == fm["source_sha256"]:
        return "unchanged"

    raw_path = SNAPSHOT_DIR / f"{snap_id}.{fmt}"
    raw_path.write_bytes(raw)
    if fmt == "pdf":
        subprocess.run(["pdftotext", "-layout", str(raw_path),
                        str(SNAPSHOT_DIR / f"{snap_id}.txt")], capture_output=True)
    elif fmt in ("html", "xml"):
        from repo_lib import snapshot_text
        (SNAPSHOT_DIR / f"{snap_id}.txt").write_text(snapshot_text(raw), encoding="utf-8")

    text = md_path.read_text()
    old_retrieved = fm.get("retrieved")
    text = re.sub(r'^retrieved: .*$', f'retrieved: "{today}"', text, count=1, flags=re.M)
    if old_retrieved:
        text = restamp_retrieved_prose(text, old_retrieved, today)
    text = text.replace(fm["source_sha256"], new_sha)
    fm["source_sha256"] = new_sha
    ft, conv = build_fulltext(fm)
    if ft is not None and "## Full text" in text:
        text = re.sub(r"^## Full text\s*$.*?(?=^## |\Z)",
                      f"## Full text\n\n{ft}\n\n", text, count=1, flags=re.M | re.S)
        # CONSUME THE WHOLE SCALAR, not its first line. 76 documents -- every retention
        # schedule -- carry a conversion_notes that YAML wraps over several indented
        # continuation lines. Matching only `^conversion_notes: .*$` replaced the first
        # line and left the continuations behind as orphaned text, which is not valid
        # YAML: the document's frontmatter stopped parsing at all. Frontmatter keys sit at
        # column 0, so any following line that is indented belongs to this scalar.
        text = re.sub(r'^conversion_notes: .*(?:\n[ \t]+\S.*)*$',
                      f'conversion_notes: "{(conv or "").replace(chr(34), chr(39))}"',
                      text, count=1, flags=re.M)
    # dates must be re-transcribed by a human from the new source, never assumed
    if "TODO: human verification required" not in text:
        text = re.sub(r'^(effective_date: .*)$',
                      r'\1  # <!-- TODO: human verification required: source changed; re-transcribe effective/reviewed/version dates from the new source -->',
                      text, count=1, flags=re.M)
    md_path.write_text(text)
    return "updated"


# ---------------------------------------------------------------- selftest

def _selftest_the_state_servers_are_refused() -> list:
    """Nothing but `rules_site.py` may ask the state's two servers. A pretend fetcher notes what is sent."""
    global _FETCHER
    sent, fails = [], []
    real, _FETCHER = _FETCHER, SimpleNamespace(get=lambda url: sent.append(url) or SimpleNamespace(body=b""))
    try:
        for ask in (fetch, fetch_page):
            for url in ("https://secure.sos.state.or.us/oard/view.action?ruleNumber=125-800-0005",
                        "HTTP://Secure.SOS.State.OR.US:443/oard/displayBulletin.action",
                        "https://records.sos.state.or.us/ORSOSCMSearch/Search/RecordViewer.aspx?uri=1",
                        "https://secure.sos.state.or.us//OARD/home.action",
                        "https://records.sos.state.or.us./x"):
                try:
                    ask(url)
                    fails.append(f"FAIL {ask.__name__} refuses {url}: it did not")
                except ValueError as e:
                    if "src/rules_site.py" not in str(e):
                        fails.append(f"FAIL {ask.__name__}'s refusal names src/rules_site.py: {e}")
        if sent:
            fails.append(f"FAIL a refused address is not sent: {sent}")
        for url in ("https://secure.sos.state.or.us/prs/x", "https://sos.oregon.gov/oard.pdf"):
            fetch(url)
        if len(sent) != 2:
            fails.append(f"FAIL every other address is still fetched: {sent}")
    finally:
        _FETCHER = real
    return fails + _selftest_a_redirect_into_the_rules_site_is_not_followed()


def _selftest_a_redirect_into_the_rules_site_is_not_followed() -> list:
    """The toolkit's fetcher follows redirects, so another host can lead it there. A pretend network."""
    global _FETCHER, Fetcher
    import httpx
    sent, fails = [], []

    def answer(request):
        sent.append(str(request.url))
        if request.url.host == "www.oregon.gov":
            return httpx.Response(302, headers={"Location": RULES_SITE + "view.action?ruleNumber=125-800-0005"})
        return httpx.Response(200, html="<html>a page</html>")

    real, toolkit = _FETCHER, Fetcher
    Fetcher = functools.partial(toolkit, transport=httpx.MockTransport(answer), sleep=lambda seconds: None)
    try:
        for ask in (fetch, fetch_page):
            _FETCHER = None
            sent.clear()
            try:
                ask("https://www.oregon.gov/moved")
                fails.append(f"FAIL {ask.__name__} refuses a redirect into the rules site: it did not")
            except ValueError:
                pass
            if sent != ["https://www.oregon.gov/moved"]:
                fails.append(f"FAIL only the other host is asked: {sent}")
    finally:
        _FETCHER, Fetcher = real, toolkit
    return fails


def _selftest() -> int:
    """`restamp_retrieved_prose()` in isolation, from strings only -- nothing here opens a
    file for writing. `src/provenance_dates.py --check` is the corpus-wide half of this
    proof (that every committed document's three dates actually agree); this is the unit
    the fix lives in."""
    fails = _selftest_the_state_servers_are_refused()
    old, new = "2026-07-18", "2026-09-09"
    fixture = (
        '---\n'
        'id: "example"\n'
        f'retrieved: "{old}"\n'
        'source_sha256: "aaaa"\n'
        '---\n\n'
        '> **NON-AUTHORITATIVE — AI-friendly reference only.** This is a curated copy of '
        'the\n'
        f'> official text. Verify against the official source: '
        f'<https://example.invalid/x.pdf> (retrieved {old}).\n\n'
        '## Provenance & change history\n\n'
        f'- Source: <https://example.invalid/x.pdf> · retrieved {old} · '
        'sha256 `aaaa`\n'
    )

    out = restamp_retrieved_prose(fixture, old, new)

    if f"(retrieved {new})" not in out:
        fails.append("FAIL the-banner-date-is-restamped: "
                     f"{new!r} not found in the banner after restamping")
    if f"· retrieved {new} ·" not in out:
        fails.append("FAIL the-provenance-line-date-is-restamped: "
                     f"{new!r} not found in the provenance line after restamping")
    # Frontmatter is deliberately out of scope here -- refresh_document() re-stamps it
    # itself, before calling this function -- so only the two PROSE occurrences are
    # checked for leftover old dates, not the whole document.
    prose_only = out.split("---\n", 2)[-1]
    if old in prose_only:
        fails.append(f"FAIL the-old-date-is-left-nowhere-in-prose: {old!r} still present "
                     f"in the body after restamping")

    # A DOCUMENT WITH NO PROSE DATES (frontmatter-only, e.g. one of the 26 that never
    # carry the provenance line) must pass through unchanged rather than raise.
    bare = f'---\nretrieved: "{old}"\n---\n\nno prose dates here.\n'
    bare_out = restamp_retrieved_prose(bare, old, new)
    if bare_out != bare:
        fails.append("FAIL a-document-with-no-prose-dates-is-left-alone: "
                     f"restamping a bare document changed it: {bare_out!r}")

    # A DOCUMENT WHOSE PROSE ALREADY DISAGREES WITH `old_date` (the 25 executive orders'
    # shape before they were corrected, or any hand-edited document) must still be
    # restamped to `new_date` -- a plain string replace keyed on `old_date` would skip it
    # silently, leaving the gate to catch it only after the fact.
    already_ahead = "2026-08-02"
    disagreeing = (
        '---\n'
        f'retrieved: "{old}"\n'
        '---\n\n'
        f'> Verify against the official source: <https://example.invalid/x.pdf> '
        f'(retrieved {already_ahead}).\n\n'
        '## Provenance & change history\n\n'
        f'- Source: <https://example.invalid/x.pdf> · retrieved {already_ahead} · '
        'sha256 `aaaa`\n'
    )
    disagreeing_out = restamp_retrieved_prose(disagreeing, old, new)
    if f"(retrieved {new})" not in disagreeing_out:
        fails.append("FAIL a-prose-date-already-disagreeing-with-old-date-is-restamped: "
                     f"banner not moved to {new!r}: {disagreeing_out!r}")
    if f"· retrieved {new} ·" not in disagreeing_out:
        fails.append("FAIL a-prose-date-already-disagreeing-with-old-date-is-restamped: "
                     f"provenance line not moved to {new!r}: {disagreeing_out!r}")

    # THE STATUTE/CONSTITUTION BANNER SPELLING: "(retrieved D, 2025 Edition)" must
    # restamp too, keeping its trailing qualifier rather than losing it or failing to match.
    qualified = (
        '---\n'
        f'retrieved: "{old}"\n'
        '---\n\n'
        f'> Verify against the official source: <https://example.invalid/ors1.html> '
        f'(retrieved {old}, 2025 Edition).\n'
    )
    qualified_out = restamp_retrieved_prose(qualified, old, new)
    if f"(retrieved {new}, 2025 Edition)" not in qualified_out:
        fails.append("FAIL a-qualified-statute-banner-is-restamped-keeping-its-qualifier: "
                     f"expected '(retrieved {new}, 2025 Edition)' in {qualified_out!r}")

    for f in fails:
        print(f)
    if fails:
        print(f"{len(fails)} rule(s) did not hold")
        return 1
    print("restamp_retrieved_prose(): banner and provenance-line dates both restamp, "
          "a document with neither is left alone")
    return 0


def main() -> int:
    if "--selftest" in sys.argv:
        return _selftest()
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
