#!/usr/bin/env python3
"""The selftest for `oar_ids.py` and for every reader that now goes through it (#439).

  python3 src/oar_ids_selftest.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from oar_ids import (is_version_id, plain_id, problems, rule_number, rule_path,  # noqa: E402
                     split_id, version_id, versions_of)


def selftest() -> int:
    from repo_lib import Checks
    check = Checks()
    check("a plain id is its own number and has no record",
          split_id("oar-581-023-0006") == ("581-023-0006", None))
    check("a versioned id splits into the number and the OARD record",
          split_id("oar-581-023-0006-v260963") == ("581-023-0006", "260963"))
    check("rule_number reads the number off either spelling",
          rule_number("oar-581-023-0006-v260963") == "581-023-0006"
          and rule_number("oar-581-023-0006") == "581-023-0006")
    check("a thing that is not an OAR id is not one, and comes back unchanged",
          split_id("ors-174.100") is None and rule_number("ors-174.100") == "ors-174.100"
          and split_id("oar-581-023-0006-v") is None and split_id("oar-581-023-0006-x1") is None
          and split_id("oar-581-023-0006-v12-3") is None)
    check("version_id builds the id and refuses a non-number or a non-record",
          version_id("165-020-0125", 25304) == "oar-165-020-0125-v25304")
    for bad in (("165-020-125", "5"), ("165-020-0125", "x"), ("165-020-0125", "")):
        try:
            version_id(*bad)
            check(f"version_id refuses {bad}", False)
        except ValueError:
            check(f"version_id refuses {bad}", True)
    check("a plain id and a versioned id are never equal, so they can never collide",
          plain_id("581-023-0006") != version_id("581-023-0006", "260963")
          and version_id("581-023-0006", "1") != version_id("581-023-0006", "10"))
    root = Path("/r")
    check("the path of a plain document is unchanged",
          rule_path("581-023-0006", root=root) == Path("/r/rules/581/023/oar-581-023-0006.md"))
    check("a versioned document sits beside it, named by its id",
          rule_path("581-023-0006", "260963", root=root)
          == Path("/r/rules/581/023/oar-581-023-0006-v260963.md"))
    ids = ["oar-581-023-0006", "oar-581-023-0006-v9", "oar-581-023-0006-v10",
           "oar-581-023-0008", "oar-581-023-0060-v1"]
    check("versions_of names only this number's records, in record order",
          versions_of("581-023-0006", ids) == ["oar-581-023-0006-v9", "oar-581-023-0006-v10"])

    def doc(rsn):
        return ('source_url: "https://secure.sos.state.or.us/oard/viewSingleRule.action'
                f'?ruleVrsnRsn={rsn}"\n')
    good = {"oar-1-1": "", "oar-581-023-0006": doc(2), "oar-581-023-0006-v1": doc(1)}
    listed = {"581-023-0006": {"status": "ingested", "versions": ["oar-581-023-0006-v1"]}}
    check("a plain id and a version that pins its own record are consistent",
          problems({"oar-581-023-0006": doc(2), "oar-581-023-0006-v1": doc(1)}, listed) == [])
    check("a version whose source_url pins another record is caught",
          problems({"oar-581-023-0006": doc(2), "oar-581-023-0006-v1": doc(7)}) != [])
    check("a version with no plain id is caught",
          problems({"oar-581-023-0006-v1": doc(1)}) != [])
    check("one record mirrored by two documents is caught",
          problems({"oar-581-023-0006": doc(1), "oar-581-023-0006-v1": doc(1)}) != [])
    check("a corpus whose catalog lists its versions has nothing to report",
          problems(good, listed) == [] and problems({"oar-581-023-0008": ""}, {}) == [])
    # A NUMBER NO SINGLE RULE HOLDS (165-020-0125, #439 review): the catalog row says
    # `not_sliceable`, the plain id is NOT a document (the Oregon Constitution's ambiguous
    # numeral resolves to nothing and names the alternatives), and each record is `-v<rsn>`.
    shared = {"oar-165-020-0125-v1": doc(1), "oar-165-020-0125-v2": doc(2)}
    row = {"165-020-0125": {"status": "not_sliceable",
                            "versions": ["oar-165-020-0125-v1", "oar-165-020-0125-v2"]}}
    check("versions of a number the catalog says no single rule holds need no plain id",
          problems(shared, row) == [])
    check("...but a plain document under such a number is caught",
          problems({**shared, "oar-165-020-0125": doc(3)}, row) != [])
    check("...and without that catalog row the same versions are still caught",
          problems(shared, {}) != [])
    # THE CATALOG AND THE DISK NAME THE SAME RECORDS, so the citation resolver (which names
    # the versioned documents it finds) can never miss one the catalog lists, or the reverse.
    check("a record on disk the catalog row does not list is caught",
          problems({**shared, "oar-165-020-0125-v3": doc(3)}, row) != [])
    check("a record the catalog row lists that is not on disk is caught",
          problems({"oar-165-020-0125-v1": doc(1)}, row) != [])
    one = {"581-023-0006": {"status": "ingested", "versions": ["oar-581-023-0006-v1"]}}
    check("a number with a plain document and its listed record is consistent",
          problems({"oar-581-023-0006": doc(2), "oar-581-023-0006-v1": doc(1)}, one) == [])
    _readers(check)
    _more_readers(check)
    _older_record(check)
    _version_files(check)
    return check.report()


def _readers(check) -> None:
    """The tools that used to slice `[len("oar-"):]` now agree with `rule_number`."""
    import legal_status
    import repo_lib
    vid = "oar-581-023-0006-v260963"
    check("legal_status.rule_number reads a versioned id as its rule number",
          legal_status.rule_number(vid) == "581-023-0006")
    check("repo_lib.oar_rule_path delegates, so a version has its own path",
          repo_lib.oar_rule_path("581-023-0006", rsn="260963", root=Path("/r"))
          == Path("/r/rules/581/023/oar-581-023-0006-v260963.md")
          and repo_lib.oar_rule_path("581-023-0006", root=Path("/r"))
          == Path("/r/rules/581/023/oar-581-023-0006.md"))
    raw = "x 581-023-0006 Student Accounting Rule text here. Please use this link to bookmark y"
    check("a version's text is sliced from the snapshot by the RULE number, not its id",
          repo_lib.snapshot_slice(vid, vid, raw).startswith("581-023-0006 Student"))


def _more_readers(check) -> None:
    """The readers #439's first pass left slicing `[4:]` / `replace("oar-", "")` (review S4): a
    manifest entry or a file named `oar-<number>-v<rsn>` is a record OF the number, never a
    number itself, and one regex reads the pinned record."""
    import oar_current_version
    import oar_watch_coverage
    import results_page_documents
    import seed_oar_watch
    man = {"sources": [{"id": "oar-165-020-0125-v25304"}, {"id": "oar-165-020-0125-v25305"},
                       {"id": "oar-581-023-0006"}]}
    check("seed_oar_watch reads the watched NUMBERS off the manifest's ids",
          seed_oar_watch.watched_numbers(man) == {"165-020-0125", "581-023-0006"})
    check("oar_watch_coverage counts a number once however many records of it are watched",
          oar_watch_coverage.measure(man, {"rules": []}, set())["watched"] == 2)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "oar-165-020-0125-v1.md").write_text(
            "165-020-0125 returned 2 results. New Search | Modify Search Rows per page: 25")
        got = results_page_documents.survey(root, {})
        check("a versioned results page is surveyed under its rule NUMBER",
              got[0] == ["165-020-0125"])
        got = results_page_documents.survey(root, {"165-020-0125": results_page_documents.MARK + " x"})
        check("...and a note filed under the number records it", got[0] == [] and got[1] == 1)
    man2 = {"sources": [{"id": "oar-581-023-0006", "url": "x/viewSingleRule.action?ruleVrsnRsn=1"},
                        {"id": "oar-581-023-0006-v260963",
                         "url": "x/viewSingleRule.action?ruleVrsnRsn=260963"}]}
    res = {"581-023-0006": oar_current_version.Resolution("581-023-0006", "1", "9",
                                                           oar_current_version.AMENDED)}
    moved = oar_current_version.sync_manifest(man2, res)
    check("sync_manifest moves a plain entry to its current record and never a versioned one",
          moved == ["oar-581-023-0006"] and "260963" in man2["sources"][1]["url"])
    import oar_ids
    check("oar_current_version reads the pinned record through oar_ids, one regex",
          oar_current_version.pinned_rsn is oar_ids.pinned_rsn
          and not hasattr(oar_current_version, "PINNED_RE"))
    check("...scoped to the frontmatter when there is one",
          oar_ids.pinned_rsn('---\nid: x\n---\nsource_url: "https://secure.sos.state.or.us/oard/'
                             'viewSingleRule.action?ruleVrsnRsn=5"\n') is None)


def _older_record(check) -> None:
    """An older record of a rule is `superseded`, and stays so when the enricher re-reads it."""
    import legal_status
    from enrich_oar import derive, load_registry_by_chapter
    r = legal_status.resolve
    check("an older record whose History is not a repeal is superseded",
          r(history_repealed=False, existing="superseded", older_record=True) == "superseded")
    check("...a repeal in its own History still wins: it is out of force, not just old",
          r(history_repealed=True, older_record=True) == "repealed")
    check("...so does a passed sunset", r(history_sunset=object(), older_record=True) == "repealed")
    check("...and so does the Bulletin", r(bulletin="repealed", older_record=True) == "repealed")
    check("a versioned document that is a different rule, not an older record, is untouched",
          r(history_repealed=False, existing="current", older_record=True) == "current")
    check("a record that is not older keeps what it always got",
          r(history_repealed=False, existing="superseded") == "current")
    body = "History: ODE 3-2021, amend filed 01/28/2021, effective 01/28/2021 ODE 2-2016, f. & cert. ef. 2-5-16"
    reg = load_registry_by_chapter()
    check("the enricher keeps a versioned document's `superseded` (it is a reader)",
          derive(body, "oar-581-023-0006-v1", reg, None, "superseded")["status"] == "superseded")
    # THE OLDER RECORD'S DATE (#439 review S1): the older record prints the newer record's whole
    # History, so its newest action is not its own filing. No date is invented: effective_date
    # is unknown (null) and source_version says the History is shared.
    older = derive(body, "oar-581-023-0006-v1", reg, None, "superseded")
    check("an older record's effective date is unknown, not the newer text's",
          older["effective_date"] is None and older["shared_history"] is True)
    check("...and its source_version says both records print one History, naming no action",
          "History" in older["source_version"] and "oar-581-023-0006" in older["source_version"]
          and "ODE 3-2021" not in older["source_version"])
    from enrich_oar import expected_mismatch
    check("...a document that still states the newer text's date is a mismatch",
          "effective_date" in expected_mismatch({"effective_date": "2021-01-28", **{
              k: older[k] for k in ("legal_authority", "statutes_implemented", "agency",
                                    "issuing_body", "status")}}, older)
          and "effective_date" not in expected_mismatch({"effective_date": None, **{
              k: older[k] for k in ("legal_authority", "statutes_implemented", "agency",
                                    "issuing_body", "status")}}, older))
    check("a versioned record that is a different rule keeps the date of its own History",
          derive(body, "oar-581-023-0006-v1", reg, None, "current")["effective_date"] == "2021-01-28")
    check("...but a PLAIN id carrying `superseded` is re-derived as before",
          derive(body, "oar-581-023-0006", reg, None, "superseded")["status"] == "current")


def _version_files(check) -> None:
    import tempfile
    import oar_current_version
    import check_bulletin
    body = ('---\nid: %s\nsource_url: "https://secure.sos.state.or.us/oard/viewSingleRule.action'
            '?ruleVrsnRsn=%s"\n---\n')
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        a = d / "oar-581-023-0006.md"
        b = d / "oar-581-023-0006-v260963.md"
        a.write_text(body % ("oar-581-023-0006", "276369"))
        b.write_text(body % ("oar-581-023-0006-v260963", "260963"))
        got = oar_current_version.pinned_documents([a, b])
        check("a versioned document is not resolved through the chapter listing: its record IS "
              "its identity, and it must not displace the plain one under the same number",
              set(got) == {"581-023-0006"} and got["581-023-0006"][1] == "276369")
        (d / "rules" / "581" / "023").mkdir(parents=True)
        for f in (a, b):
            (d / "rules" / "581" / "023" / f.name).write_text(f.read_text())
        old = check_bulletin.RULES_DIR
        check_bulletin.RULES_DIR = d / "rules"
        try:
            check("the held-rule census counts a number once, not once per record",
                  check_bulletin.held_rules() == {"581-023-0006"})
        finally:
            check_bulletin.RULES_DIR = old



if __name__ == "__main__":
    sys.exit(selftest())
