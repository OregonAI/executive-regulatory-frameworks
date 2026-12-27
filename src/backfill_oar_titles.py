#!/usr/bin/env python3
"""One-off backfill for the OAR title-truncation bug fixed in ingest_oar.py: the old title
extraction guessed a prose boundary in the flattened rule text and stopped at the first
capitalized word — which, since OARD titles are Title Case, was almost always the SECOND
word of the title ("Approval and Execution of Financing Agreements" -> "Approval and").
Affected an estimated 89% of ingested OAR rules.

Re-derives every already-ingested rule's title from its own already-cached snapshot HTML
(_meta/snapshots/oar-*.html — OARD's own title markup, via repo_lib.rule_title_from_html(), no
network calls) and writes it with the refresh's own `reingest_oar.retitled()`, so that there is one
implementation of where a title stands. Everything else in each file is left untouched. A rule
whose snapshot doesn't match the expected markup (a small number of OARD disambiguation pages) is
left alone rather than guessed; a document whose heading or `title:` line is not found is named
and left alone.

  python3 src/backfill_oar_titles.py            # apply
  python3 src/backfill_oar_titles.py --check    # report only, no writes; exit 1 if any diff
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from oar_ids import rule_number
from reingest_oar import retitled
from repo_lib import REPO_ROOT, content_files, parse_frontmatter, rule_title_from_html


def main():
    check = "--check" in sys.argv
    files = [p for p in content_files() if "rules" in p.parts and p.stem.startswith("oar-")]

    n_diff = n_left = n_no_snapshot = 0
    for p in files:
        rule = rule_number(p.stem)
        html_path = REPO_ROOT / "_meta/snapshots" / f"{p.stem}.html"
        if not html_path.exists():
            n_no_snapshot += 1
            continue
        raw = html_path.read_text(encoding="utf-8", errors="replace")
        new_title = rule_title_from_html(raw, rule)
        if not new_title:
            continue  # unrecognized page shape (e.g. a disambiguation page) — leave as-is
        text = p.read_text(encoding="utf-8")
        head, full_text, rest = text.partition("\n## Full text\n")     # the rule's own words stay
        new = retitled(head, new_title)
        if new == head:
            continue
        n_diff += 1
        if new is None:
            n_left += 1
            print(f"WARN  {p.relative_to(REPO_ROOT)}: no heading or `title:` line found — left alone, "
                  "check by hand")
        elif check:
            was, now = parse_frontmatter(p)[0].get("title"), new_title.replace('"', "'")
            print(f"DIFF  {p.relative_to(REPO_ROOT)}: {was!r} -> {now!r}")
        else:
            p.write_text(new + full_text + rest, encoding="utf-8")

    if check:
        if n_diff:
            print(f"FAILED: {n_diff} rule(s) would get a corrected title "
                  f"({n_no_snapshot} rule(s) have no cached snapshot to check) — run: "
                  "python3 src/backfill_oar_titles.py")
            sys.exit(1)
        print(f"OK: no title corrections pending ({n_no_snapshot} rule(s) had no snapshot).")
        return
    print(f"backfilled {n_diff - n_left} of {n_diff} rule title(s)"
          + (f" ({n_left} left alone, see WARN lines above)" if n_left else "")
          + f"; {n_no_snapshot} rule(s) had no cached snapshot to check")


if __name__ == "__main__":
    main()
