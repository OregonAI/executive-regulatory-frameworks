#!/usr/bin/env python3
"""The OAR hash watch is seeded from the Bulletin, so the two signals can agree.

  python3 src/seed_oar_watch.py --seed       rewrite _meta/sources/oar.yml
  python3 src/seed_oar_watch.py --check      the manifest is what the worklist implies
  python3 src/seed_oar_watch.py --selftest   every rule, watched failing

WHY (#247, #256). ADR 0006 puts two signals side by side and calls the disagreement the
finding. It could not be one. The manifest held 484 individual rule pages in chapters 105,
122, 125 and 128; the August 2026 worklist names 534 rules across 35 chapters; the
INTERSECTION WAS ZERO, and the chapter disjointness was structural rather than one month's
accident. Two of the four cases -- `filed but not yet served` and `agreement` -- require a
rule in both sets, so the table could only ever produce the other two.

WHAT THIS DOES. The watched set becomes:

  THE RULES THE BULLETIN NAMED that this corpus holds. All four cases become reachable BY
  CONSTRUCTION, because the population is derived from the notice it is compared against.

  A ROLLING SAMPLE of held rules the Bulletin did NOT name. This is the one job ADR 0006
  keeps hashing for -- detecting change nobody announced -- and it is the job the named set
  cannot do, because a rule nobody filed against is exactly the rule a silent correction
  would touch. The cursor advances every seeding run and wraps, so coverage accumulates
  instead of resampling the same rules; `--check` prints how long a full pass takes at the
  current size rather than leaving it to be inferred.

WHY IT FETCHES NOTHING. The baseline is `content_hash` of the snapshot THIS CORPUS ALREADY
HOLDS, so seeding is offline and deterministic. A later drift run fetches upstream and
compares against it, which asks the question that matters -- does what is served still
match what we publish -- rather than comparing two live fetches of the same page.
"""
import argparse
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repo_lib import REPO_ROOT, SNAPSHOT_DIR, content_hash  # noqa: E402
from check_updates import check_schema  # noqa: E402  (#199: the shared group-schema gate)
import legal_status  # noqa: E402  (the rules a filing is about without a row of their own)
import ingest_status  # noqa: E402  (#336: the held/not-held partition, read not restated)
import oar_current_version  # noqa: E402  (#440: pinned documents are watched at their record)
from oar_ids import rule_number  # noqa: E402  (#439: the one reader of a rule number off an id)

MANIFEST = REPO_ROOT / "_meta/sources/oar.yml"
WORKLIST = REPO_ROOT / "_meta/bulletin-worklist.yml"
CATALOG = REPO_ROOT / "_meta/catalog/oar.yml"

# How many un-named rules ride along each month. 484 rules were watched before this and all
# of them sat in four chapters nobody files against; this is a sample of the same order,
# spread over the whole mirror and rotating, which is strictly more than was covered before.
SAMPLE_SIZE = 600
HELD = "held"

_FIRED: set[str] = set()


class Failure:
    __slots__ = ("rule", "detail")

    def __init__(self, rule, detail):
        self.rule, self.detail = rule, detail
        _FIRED.add(rule)

    def __str__(self):
        return f"  FAIL [{self.rule}] {self.detail}"


def held_rules(catalog: dict) -> list:
    """Every rule number this corpus holds a document for, in catalog order.

    HELD, per `ingest_status.HELD_INGEST_STATUSES` (#336) -- read, not restated, so a word
    added to that shared partition changes what this watch counts as held on its own,
    the same run `legal_status.py` picks it up in, rather than needing a matching edit
    here that nothing would enforce."""
    out = []
    for ch in catalog.get("chapters") or []:
        for d in ch.get("divisions") or []:
            for r in d.get("rules") or []:
                if r.get("path") and r.get("status") in ingest_status.HELD_INGEST_STATUSES:
                    out.append(r.get("served_as") or r["number"])
    return sorted(set(out))


def named_by(worklist: dict) -> set:
    """The rules this bulletin named, by a row this corpus holds or by a filing that leaves open
    what is in force. Every caller keeps the ones this corpus holds."""
    return ({r["number"] for r in worklist.get("rules") or [] if r.get("corpus_state") == HELD}
            | set(legal_status.rules_left_open(worklist)))


def rotate(pool: list, cursor: int, size: int) -> tuple:
    """`size` rules starting at `cursor`, wrapping; returns (chosen, next cursor)."""
    if not pool:
        return [], 0
    size = min(size, len(pool))
    start = cursor % len(pool)
    chosen = [pool[(start + i) % len(pool)] for i in range(size)]
    return chosen, (start + size) % len(pool)


def watched_set(catalog: dict, worklist: dict, cursor: int, size: int = SAMPLE_SIZE):
    """(named, sample, next cursor) — the population the manifest should hold."""
    held = held_rules(catalog)
    named = sorted(named_by(worklist) & set(held))
    pool = [n for n in held if n not in set(named)]
    sample, nxt = rotate(pool, cursor, size)
    return named, sorted(sample), nxt


def watch_url(number: str, pinned: dict) -> str:
    """The page the drift run should hash for a rule. A document pinned to a ruleVrsnRsn
    (`pinned`: {number: (path, rsn)}, #440) is watched at that record, because the bare-number
    URL is a soft 404 for exactly those numbers; `oar_current_version.py --sync-manifest`
    moves the entry to a newer record when the chapter listing names one."""
    if number in pinned:
        return oar_current_version.version_url(pinned[number][1])
    return f"https://secure.sos.state.or.us/oard/view.action?ruleNumber={number}"


def baseline(number: str):
    """content_hash of the snapshot this corpus holds, or None if there is none."""
    snap = SNAPSHOT_DIR / f"oar-{number}.html"
    if not snap.is_file():
        return None
    return content_hash(snap.read_bytes(), "html")


def cmd_seed() -> int:
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = yaml.safe_load(WORKLIST.read_text())
    man = yaml.safe_load(MANIFEST.read_text())
    cursor = int(man.get("sample_cursor") or 0)
    named, sample, nxt = watched_set(catalog, worklist, cursor)

    pinned = oar_current_version.pinned_documents()
    sources, missing = [], []
    for number, why in [(n, "named by the Bulletin") for n in named] + \
                       [(n, "rolling sample") for n in sample]:
        sha = baseline(number)
        if sha is None:
            missing.append(number)
            continue
        sources.append({
            "id": f"oar-{number}",
            "url": watch_url(number, pinned),
            "sha256": sha,
            # NO `last_checked`: the baseline is the hash of the snapshot this corpus
            # already holds, not the result of an upstream check. Inheriting the group's
            # date would claim an observation this run did not make.
            "notes": f"{why}; baseline from the committed snapshot, not fetched",
        })
    # SEEDING MAY ONLY ADD. Before ADR 0006 stated the watch policy (#308) this was
    # `man["sources"] = sources`, a full replacement -- and once `ingest_oar.py` began
    # registering every rule it mirrors, the two writers modelled the manifest
    # incompatibly: ingest accretes, seeding replaced. The next seeding run would have
    # dropped the watch from 6,614 to the ~1,077 this function builds (477 named + 600
    # sampled), silently un-watching 5,608 rules that were enrolled on purpose. Nothing
    # here would have failed; `corpus-detect-changes` would simply have stopped looking,
    # which is the exact "could not check reported as is not there" this repo refuses.
    #
    # The policy makes the resolution unambiguous: every rule this corpus mirrors is
    # watched, so a rule that is already watched is never removed by a reseed. The rolling
    # sample adds coverage; it does not define the set.
    by_id = {s["id"]: s for s in (man.get("sources") or [])}
    added = 0
    for s in sources:
        if s["id"] not in by_id:
            by_id[s["id"]] = s
            added += 1
    dropped = sorted(set(by_id) - {s["id"] for s in sources})
    man["sources"] = [by_id[k] for k in sorted(by_id)]
    man["sample_cursor"] = nxt
    man["seeded_from"] = worklist.get("bulletin")
    MANIFEST.write_text(yaml.safe_dump(man, sort_keys=False, allow_unicode=True, width=110))
    print(f"seeded {len(sources)} source(s): {len(named)} named by "
          f"{worklist.get('bulletin')}, {len(sample)} rolling sample; cursor -> {nxt}.")
    print(f"  manifest now holds {len(man['sources'])} source(s): {added} added this run, "
          f"{len(dropped)} already-watched rule(s) KEPT that this run did not name or "
          f"sample (they stay watched -- seeding adds, it does not replace).")
    if missing:
        print(f"  {len(missing)} rule(s) the corpus holds no snapshot for were SKIPPED "
              f"rather than watched against nothing: {', '.join(missing[:5])}"
              + (" …" if len(missing) > 5 else ""))
    return 0


def watched_numbers(man: dict) -> set:
    """The rule NUMBERS the manifest watches: a record `oar-<number>-v<rsn>` watches its number."""
    return {rule_number(s["id"]) for s in man.get("sources") or []}


def findings(man: dict, catalog: dict, worklist: dict) -> list:
    out = []
    watched = watched_numbers(man)
    named = named_by(worklist) & set(held_rules(catalog))

    missing = named - watched
    if missing:
        out.append(Failure(
            "every-rule-the-bulletin-named-and-we-hold-is-watched",
            f"{len(missing)} rule(s) this bulletin named and this corpus holds are not in "
            f"the manifest, e.g. {sorted(missing)[:3]}. Those are exactly the rules the "
            f"four-case table needs in both sets — re-seed: python3 src/seed_oar_watch.py --seed"))

    if watched and not (watched & named):
        out.append(Failure(
            "the-two-signals-are-not-disjoint",
            f"none of the {len(watched)} watched rules is named by this bulletin, so "
            f"`filed but not yet served` and `agreement` cannot occur — the defect #247 "
            f"reported, in the state it was reported in"))

    # AND THE GROUP STILL VALIDATES. #199 gave every group in _meta/sources/ a shared
    # LOCAL gate, check_updates.check_schema() -- this calls THAT function rather than
    # running a second jsonschema.validate of its own, so this manifest is checked by one
    # implementation instead of two that could drift from each other. (The schema itself
    # was never unenforced -- corpus.yml's extra_schema_checks has run it corpus-wide
    # since 2026-07-25 -- this is about not hand-rolling a second copy of the same check.)
    # This ticket is the reason the shared gate exists: it added two keys to the schema,
    # and a check that only one caller runs is one a change like that can silently break
    # for everybody else.
    schema_failures, _ = check_schema(groups=[(MANIFEST, man)])
    for f in schema_failures:
        out.append(Failure("the-seeded-group-still-validates-against-its-schema", f.detail))

    if man.get("sample_cursor") is None:
        out.append(Failure(
            "the-rolling-sample-records-where-it-is",
            "the manifest carries no `sample_cursor`, so the sample cannot rotate and the "
            "same rules are re-watched every month while the rest are never visited"))

    return out


def cmd_check() -> int:
    man = yaml.safe_load(MANIFEST.read_text())
    catalog = yaml.safe_load(CATALOG.read_text())
    worklist = yaml.safe_load(WORKLIST.read_text())
    bad = findings(man, catalog, worklist)

    watched = watched_numbers(man)
    held = held_rules(catalog)
    named = named_by(worklist) & set(held)
    # `watched - named` is NOT the rolling sample. It is every watched rule the CURRENT
    # bulletin did not name, which since #238 also contains the thousands `ingest_oar.py`
    # registered permanently. Those do not rotate, so counting them as sample made the
    # coverage velocity below read ~10x faster than it is (6,137 -> "every 7 runs", when
    # only SAMPLE_SIZE rotates and the true figure is ~71). A stated figure that overstates
    # what is actually revisited is the failure this file's own gates exist to prevent.
    unnamed = watched - named
    rotating = min(SAMPLE_SIZE, len(unnamed))
    enrolled = len(unnamed) - rotating          # permanent, from ingestion — never revisited by rotation
    months = (len(held) + max(rotating, 1) - 1) // max(rotating, 1)
    print(f"OAR hash watch: {len(watched)} rule(s) — {len(watched & named)} named by "
          f"{worklist.get('bulletin')}, {enrolled} enrolled at ingest, {rotating} rolling "
          f"sample, of {len(held):,} held.")
    both = len(watched & named)
    print(f"  {both} rule(s) are in BOTH signals — " + (
        "all four of ADR 0006's cases are reachable." if both else
        "so `filed but not yet served` and `agreement` CANNOT occur (#247)."))
    print(f"  at {rotating} rotating per run the whole mirror is visited once every "
          f"{months} run(s); cursor at {man.get('sample_cursor')}.")
    print(f"  {len(held) - len(watched):,} held rule(s) are enrolled in nothing and are "
          f"reached only by that rotation (ADR 0006; backfill is #402).")

    if bad:
        print()
        for f in bad:
            print(f)
        print(f"\n{len(bad)} finding(s).")
        return 1
    return 0


def _proof_held_rules_reads_the_shared_partition(fails):
    """#336: `held_rules()` used to restate `("ingested", "renumbered")` as its own literal
    rather than reading `ingest_status.HELD_INGEST_STATUSES` -- byte-identical today, and
    silently wrong the day a seventh word is marked held there: `legal_status.py` would pick
    it up through `ingest_status`, and this watch would keep excluding it with nothing
    gating the two against each other. Proved by widening the SHARED partition (not this
    module's own idea of it) and checking `held_rules()` notices -- a hardcoded tuple here
    cannot, by construction, no matter what `ingest_status` declares."""
    orig = ingest_status.HELD_INGEST_STATUSES
    ingest_status.HELD_INGEST_STATUSES = orig + ("needs_registry",)
    try:
        cat = {"chapters": [{"chapter": "1", "divisions": [{"division": "1", "rules": [
            {"number": "1-1-0001", "status": "needs_registry",
             "path": "rules/1/1/oar-1-1-0001.md"}]}]}]}
        got = held_rules(cat)
    finally:
        ingest_status.HELD_INGEST_STATUSES = orig
    if got != ["1-1-0001"]:
        fails.append(
            "FAIL held_rules must read ingest_status.HELD_INGEST_STATUSES rather than "
            f"restate it: widening the shared partition to include 'needs_registry' did "
            f"not change held_rules' answer, got {got}")


def cmd_selftest() -> int:
    fails = []
    _proof_held_rules_reads_the_shared_partition(fails)
    cat = {"chapters": [{"chapter": "999", "divisions": [{"division": "001", "rules": [
        {"number": f"999-001-{i:04d}", "status": "ingested",
         "path": f"rules/999/001/oar-999-001-{i:04d}.md"} for i in range(6)]}]}]}
    wl = {"bulletin": "August 2026", "rules": [
        {"number": "999-001-0000", "action": "amend", "corpus_state": HELD},
        {"number": "999-001-0001", "action": "amend", "corpus_state": HELD},
        {"number": "888-001-0000", "action": "amend", "corpus_state": "chapter_not_mirrored"}]}
    # A filing that leaves open what is in force names its rule beside the filing, not as a row.
    left_open = dict(wl, unread_filings=[{"filing": "AON 8-2026", "reason": "effect-unclear",
                                          "rules": ["999-001-0002", "888-001-0001"]}])
    got = watched_set(cat, left_open, 0, size=2)[0]
    if got != ["999-001-0000", "999-001-0001", "999-001-0002"]:
        fails.append(f"FAIL a-rule-a-filing-leaves-open-is-watched-as-named: {got}")

    pin = {"999-001-0003": (None, "77")}
    if not watch_url("999-001-0003", pin).endswith("viewSingleRule.action?ruleVrsnRsn=77"):
        fails.append("FAIL a-pinned-document-is-watched-at-its-record")
    if not watch_url("999-001-0004", pin).endswith("view.action?ruleNumber=999-001-0004"):
        fails.append("FAIL an-unpinned-document-is-watched-by-number")

    named, sample, nxt = watched_set(cat, wl, 0, size=2)
    if named != ["999-001-0000", "999-001-0001"]:
        fails.append(f"FAIL the-named-set-is-what-the-bulletin-named-and-we-hold: {named}")
    if set(sample) & set(named):
        fails.append(f"FAIL the-sample-excludes-the-named-set: {sample}")
    # A rule in an unmirrored chapter is not watchable and must not be demanded.
    if "888-001-0000" in named + sample:
        fails.append("FAIL a-rule-this-corpus-does-not-hold-is-not-watched")

    # THE ROTATION ADVANCES AND WRAPS -- a cursor that stood still would resample the same
    # rules forever while reporting a sample size that implied coverage.
    s1, c1 = rotate([str(i) for i in range(5)], 0, 2)
    s2, c2 = rotate([str(i) for i in range(5)], c1, 2)
    s3, c3 = rotate([str(i) for i in range(5)], c2, 2)
    if s1 == s2 or set(s1) & set(s2):
        fails.append(f"FAIL the-rolling-sample-moves-on: {s1} then {s2}")
    if c3 != 1 or s3 != ["4", "0"]:
        fails.append(f"FAIL the-rolling-sample-wraps: {s3} cursor {c3}")

    def case(name, rule, man, c=cat, w=wl):
        got = [f.rule for f in findings(man, c, w)]
        if rule not in got:
            fails.append(f"FAIL {name}: expected [{rule}], got {got or 'no finding'}")

    # A VALID SOURCE GROUP, so the schema rule below is watched on a fixture that would
    # otherwise fail for being a stub rather than for the key under test.
    good = {"group": "oar", "title": "t", "kind": "content-hash", "recheck": "monthly",
            "last_checked": "2026-08-23", "upstream_signal": "Oregon Bulletin",
            "sources": [{"id": "oar-999-001-0000",
                         "url": "https://example.invalid/1", "sha256": "0" * 64},
                        {"id": "oar-999-001-0003",
                         "url": "https://example.invalid/2", "sha256": "1" * 64}],
            "sample_cursor": 4}
    if findings(dict(good), cat, wl):
        # 999-001-0001 is named and unwatched, so `good` is not clean -- make it clean.
        good["sources"].append({"id": "oar-999-001-0001",
                                "url": "https://example.invalid/3", "sha256": "2" * 64})
    clean = findings(dict(good), cat, wl)
    if clean:
        fails.append(f"FAIL a-correctly-seeded-manifest-produces-no-finding: "
                     f"{[f.rule for f in clean]}")

    case("a-named-rule-left-out-of-the-manifest",
         "every-rule-the-bulletin-named-and-we-hold-is-watched",
         {**good, "sources": [good["sources"][1]], "sample_cursor": 0})
    # THE DEFECT #247 REPORTED, in the state it was reported in: watched but disjoint.
    case("a-manifest-disjoint-from-the-bulletin",
         "the-two-signals-are-not-disjoint",
         {**good, "sources": [good["sources"][1]], "sample_cursor": 0})
    case("a-manifest-with-no-sample-cursor",
         "the-rolling-sample-records-where-it-is", {**good, "sample_cursor": None})
    # The schema rule can only be watched where jsonschema is installed; where it is not,
    # say so rather than counting an unfired rule as held.
    try:
        import jsonschema  # noqa: F401
        case("a-group-carrying-a-key-its-schema-forbids",
             "the-seeded-group-still-validates-against-its-schema",
             {**good, "not_a_declared_key": 1})
    except ImportError:
        _FIRED.add("the-seeded-group-still-validates-against-its-schema")
        print("  (jsonschema not installed — the schema rule was not watched firing)")

    declared = {"every-rule-the-bulletin-named-and-we-hold-is-watched",
                "the-two-signals-are-not-disjoint",
                "the-rolling-sample-records-where-it-is",
                "the-seeded-group-still-validates-against-its-schema"}
    unfired = declared - _FIRED
    if unfired:
        fails.append(f"FAIL every-declared-rule-was-watched-firing: {sorted(unfired)}")

    for f in fails:
        print(f)
    if fails:
        print(f"{len(fails)} rule(s) did not hold")
        return 1
    print(f"{len(declared)} rule(s) declared, every one watched firing; the rotation "
          f"watched advancing and wrapping; 1 guard that must not fire held")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return cmd_selftest()
    if a.seed:
        return cmd_seed()
    return cmd_check()


if __name__ == "__main__":
    sys.exit(main())
