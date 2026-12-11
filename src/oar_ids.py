#!/usr/bin/env python3
"""OAR document ids: one rule number, one or more OARD records (#439).

  python3 src/oar_ids.py --check            every versioned document agrees with its own id
  python3 src/oar_ids_selftest.py           every rule, watched failing

THE SCHEME (owner decision, 2026-12-11). A document is `oar-<number>` -- the id ADR 0006
says is cited, and it never changes. When OARD holds more than one RECORD under one number,
the records past the first are `oar-<number>-v<ruleVrsnRsn>`: the rsn is OARD's own id for
the record, so the suffix is derived from the source and cannot be chosen.

  * two records of ONE rule (581-023-0006: the same rule before and after an amendment):
    the current record keeps the plain id, the other is `-v<rsn>`;
  * several DIFFERENT rules that were given one number (165-020-0125: seven special-district
    rules): no record is "the" rule, so each is `-v<rsn>` and the plain id is a stub that
    says so and lists them.

This module is the one place that reads or writes that shape. It imports NOTHING from the
rest of `src/`, anywhere, even inside a function (everything else imports it, and
`name_readers.py` closes its scan population over imports: a module that imported the registry
readers would pull every importer of this one into that population). Its selftest therefore
lives in `oar_ids_selftest.py`, so every other tool that used to
read an OAR number out of a file name by slicing `[len("oar-"):]` calls `rule_number()`
instead and a versioned file name can never be mistaken for a rule number."""
import argparse
import re
import sys
from pathlib import Path

NUMBER = r"\d{3}-\d{3}-\d{4}"
ID_RE = re.compile(rf"^oar-({NUMBER})(?:-v(\d+))?$")
# the rsn is read off a pinned source_url, the same shape `oar_current_version` owns
_PINNED_RE = re.compile(r'^source_url:\s*"?https://secure\.sos\.state\.or\.us/oard/'
                        r'viewSingleRule\.action\?ruleVrsnRsn=(\d+)', re.M)


def split_id(doc_id: str):
    """`oar-581-023-0006-v260963` -> ("581-023-0006", "260963"); a plain id -> (number, None);
    anything that is not an OAR rule id -> None."""
    m = ID_RE.match(doc_id or "")
    return (m.group(1), m.group(2)) if m else None


def rule_number(doc_id: str) -> str:
    """The OAR rule number a document id (or file stem) is a record of. A string that is not an
    OAR rule id comes back unchanged, as `legal_status.rule_number` always did."""
    parts = split_id(doc_id)
    return parts[0] if parts else doc_id


def is_version_id(doc_id: str) -> bool:
    parts = split_id(doc_id)
    return bool(parts and parts[1])


def plain_id(number: str) -> str:
    return f"oar-{number}"


def version_id(number: str, rsn) -> str:
    rsn = str(rsn)
    if not re.fullmatch(NUMBER, number) or not rsn.isdigit():
        raise ValueError(f"{number!r}/{rsn!r}: not an OAR number and a ruleVrsnRsn")
    return f"oar-{number}-v{rsn}"


def rule_path(number: str, rsn=None, root: Path = None) -> Path:
    """rules/<chapter>/<division>/<id>.md. THE ONE DEFINITION; `repo_lib.oar_rule_path`
    delegates here."""
    if root is None:
        root = Path(__file__).resolve().parent.parent
    ch, div, _ = number.split("-")
    name = version_id(number, rsn) if rsn else plain_id(number)
    return root / "rules" / ch / div / f"{name}.md"


def versions_of(number: str, ids) -> list:
    """The versioned ids among `ids` that are records of `number`, sorted by rsn."""
    out = []
    for i in ids:
        parts = split_id(i)
        if parts and parts[1] and parts[0] == number:
            out.append((int(parts[1]), i))
    return [i for _, i in sorted(out)]


def pinned_rsn(text: str):
    m = _PINNED_RE.search(text)
    return m.group(1) if m else None


def problems(docs: dict) -> list:
    """`docs`: {doc id: document text}. What is wrong with the versioned ids among them.
    Pure, so the selftest can feed it a broken set."""
    out = []
    seen = {}
    for doc_id in sorted(docs):
        parts = split_id(doc_id)
        if not parts:
            continue
        number, suffix = parts
        pinned = pinned_rsn(docs[doc_id])
        if suffix:
            if pinned != suffix:
                out.append(f"{doc_id}: its id says record {suffix} but its source_url pins "
                           f"{pinned or 'no record'}")
            if plain_id(number) not in docs:
                out.append(f"{doc_id}: there is no {plain_id(number)} for this number to be a "
                           f"version of -- a version with no plain id is uncitable by number")
        if pinned:
            if pinned in seen:
                out.append(f"{doc_id} and {seen[pinned]} both mirror record {pinned}: one "
                           f"record is one document")
            seen[pinned] = doc_id
    return out


def cmd_check() -> int:
    root = Path(__file__).resolve().parent.parent / "rules"
    docs = {p.stem: p.read_text(encoding="utf-8", errors="replace")
            for p in sorted(root.rglob("oar-*.md"))}
    bad = problems(docs)
    n = sum(1 for d in docs if is_version_id(d))
    for b in bad:
        print(f"  FAIL [a-versioned-id-is-its-own-record] {b}")
    if bad:
        print(f"\n{len(bad)} problem(s) across {n} versioned document(s).")
        return 1
    print(f"OAR ids: {len(docs):,} rule document(s); {n} versioned; every one pins the record "
          f"its id names, has its plain id, and no record is mirrored twice.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.parse_args()
    return cmd_check()


if __name__ == "__main__":
    sys.exit(main())
