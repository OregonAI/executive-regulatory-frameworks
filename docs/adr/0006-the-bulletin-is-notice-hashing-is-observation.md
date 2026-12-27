# The Bulletin is notice; hashing is observation

> **Amended on 2026-12-24.** The rules are no longer hashed. The observation is the version number
> that the state's chapter listing names for every rule; see the amendment at the end. The
> distinction below stands, and so does "neither is the arbiter of the other". The figures, the four
> rules of the request budget, the rolling sample and the two gates named here are history.

Oregon publishes the **Oregon Bulletin** on the first business day of each month: the
official digest of rule filings. `src/check_bulletin.py` reads it and writes
`_meta/bulletin-worklist.yml` — every OAR rule number that month's permanent, temporary and
minor-correction filings adopt, amend, repeal, renumber or suspend. August 2026 (bulltnRsn
1761): 549 rule actions from 159 filings, 418 against rules this corpus holds.

Separately, `corpus-detect-changes` hashes the sources in `_meta/sources/oar.yml` and
reports what moved. Those are individual rule pages. The set was **seeded** from this
worklist (#256) — every rule the Bulletin named that this corpus holds, plus a rolling
sample of held rules it did not name — and it **grows with ingestion**: `ingest_oar.py`
registers every rule it mirrors, so a newly-held rule is watched from the day it arrives.

**The policy is: every rule this corpus mirrors is watched, from the day it is ingested.**
Decided on #308, 2026-09-11. The #256 seeding — a Bulletin-named set plus a rolling sample —
was scaffolding for a mirror that was too incomplete to watch wholesale, not a statement that
a subset is the right thing to watch. `ingest_oar.py` registering every rule it mirrors is
therefore the policy working, not a side effect to be undone.

**The binding constraint is a request budget, not a coverage fraction.** #402 priced the
backfill and the arithmetic decides this. `corpus_toolkit.sources.fetch` holds
`MIN_INTERVAL = 2.0` seconds between requests **to the same host**, and every OAR rule page
is on one host, `secure.sos.state.or.us`. The watch therefore costs **1,800 pages per hour,
serially, and cannot be parallelised without abandoning that interval** — which is not on the
table. Today's 6,950 pages is **3.9 hours per run**. Enrolling all 42,897 would be **23.8
hours per run, 42,897 requests a week to a single state server.**

**That is refused, on politeness grounds, and recorded here rather than deferred.** The cost
would not be ours; it would be imposed on the Secretary of State, to detect changes that for
the Bulletin-named half Oregon *already announces*. Hashing is the backstop for change nobody
filed. A backstop does not have to be exhaustive to be honest — it has to be **stated**.

So the watch is defined by four rules, in this order:

1. **Every rule the Bulletin names is watched.** Unconditional, unaffected by any budget —
   477 this month.
2. **Every rule `ingest_oar.py` enrols stays watched.** Accretive, and why coverage rises on
   its own as the mirror is re-ingested.
3. **The rolling sample is sized to fill the remaining request budget**, not to reach a
   coverage percentage.
4. **Full enrolment of the 35,947 is refused**, for the arithmetic above, until either the
   interval or the corpus's relationship with the host changes.

Today that yields **6,950 rule pages across 146 chapters — 16.2% of the 42,897 rule documents
on disk**, across 180 mirrored chapters. Of those 6,950, 1,006 carry the #256 seeding (406
Bulletin-named, 600 sampled), 5,608 arrived with #238's ingest, 51 arrived with the #238/
#385 follow-on that ingested the last 47 chapter-350 adoptions and the four chapter-414
`-0750` rules, 48 arrived with the chapter-800 ingest (State Board of Tax Practitioners), and
237 with the ingest of chapters 111, 180, 265, 648, 699, 750, 816, 925 and 944.

This is **not** "watch a subset because it is cheaper." Rule 1 is unconditional, rule 2 means
the number grows without anyone deciding to grow it, and rule 4 makes the refusal legible.
*Could not check is never reported as is not there* — and a stated budget says exactly what is
and is not being observed, which is the opposite of the paragraph #308 was filed against.

**The rolling sample therefore does not retire.** It is the only mechanism that reaches the
35,947 — it walks the whole mirror, not the watched set, so retiring it would take those rules
from *visited once every ~71 runs* to *never visited*. Under a budget rather than a backfill,
that rotation is permanent infrastructure, not a transitional measure.

We decided the two run **side by side**, and that neither is the arbiter of the other.

## The distinction

The Bulletin is **authority about what was filed**. Hashing is **observation of what is
served**. They answer different questions, so "which is right when they disagree" is the
wrong frame — the disagreement is itself the finding, and there are four cases:

| Bulletin | hash | what it means |
|---|---|---|
| names a rule | unchanged | filed but not yet served, or served identically |
| silent | moved | **a change nobody announced** — the loud one |
| names a rule | moved | agreement |
| silent | unchanged | quiet — indistinguishable from a broken fetcher, which is why Q8's sequence check exists |

This is [ADR 0010](https://github.com/OregonAI/corpus-toolkit/blob/main/docs/adr/0010-a-group-drift-finding-reports-correlation-not-cause.md)'s
distinction one level up. That ADR refused to read a group drift finding as evidence of a
shared *cause*; this one refuses to read either signal as the *truth* about the other.

## Considered and rejected: the Bulletin replaces hashing

corpus-toolkit#78's premise was replacement — "read ONE document a month instead of hashing
36k rules" — and the arithmetic is compelling. We rejected it because a silent upstream
correction files no notice. Under a Bulletin-only design "no filing this month" and "nothing
changed" become the same observation, which is the substitution this repository refuses
everywhere else: **could not check is never reported as is not there.** (This ADR applies
that rule; it is not where it lives. It is stated in AGENTS.md and defined in `CONTEXT.md`
under **Could not check** — which is where two docstrings in `src/` citing "ADR 0006" for it
should have been pointing.)

Hashing is kept for exactly one job it alone can do: detecting change nobody announced. It is
no longer the primary signal — but the reason first given here was wrong, and the correction
is what made the table work.

The manifest holds individual rule pages, so a moved hash **does** name a rule exactly. What
it could not do was name a rule the Bulletin also named. The 484 rules watched before #256
sat in chapters 105, 122, 125 and 128; the worklist names rules across 35 chapters, none of
them those four. **The intersection was zero and the disjointness was structural**, so two of
the four cases below — *filed but not yet served* and *agreement* — could never occur (#247).

The watched set is now **derived from the notice it is compared against**, so all four cases
are reachable by construction: 406 rules are in both signals this month. The rolling sample
carries the other half of the job, because a rule nobody filed against is exactly the rule a
silent correction would touch; the cursor advances and wraps, so at 600 a run the whole
mirror is visited once every **71** runs — stated rather than implied, and a far weaker
guarantee than the named half.

Under the policy stated above the sample is **permanent**, and its weakness is now its whole
justification: it is the only coverage the 35,947 un-enrolled rules have, and #402 decided
they stay un-enrolled because the alternative is 23.6 hours of requests a week to one state
server. The sample shrinks only as `ingest_oar.py` enrols rules by re-ingesting them. It does
not retire — under a request budget there is no point at which nothing remains for it to
reach.

`src/seed_oar_watch.py --check` fails if a rule this bulletin named and this corpus holds is
not watched, and `src/oar_watch_coverage.py --check` fails if this paragraph and the manifest
stop agreeing.

## Consequences

**Legal status gets one writer, and it is the Bulletin.** A rule document's `status` —
corpus-toolkit's schema enum `current | superseded | repealed | proposed | draft` — is a claim
about force. `ingest_oar.py` currently writes `status: current` as a hardcoded literal on
every rule it creates, so an auto-re-ingest of an amended rule would silently resurrect one
the Bulletin had marked repealed. A fresh ingest may assert `current` only where it has no
better information, and must never overwrite a status the Bulletin set. One writer, gated —
the arrangement `name_basis` and `issuing_body_registry_fault` already use.

**A repealed rule is marked, never deleted.** 58 repeals and 25 suspensions this month land
on rules we hold (corrected on 2026-12-24: 21 lines that ended only a temporary version of a
rule had been read as repeals and suspensions of the rule; the other counts in this record are
as first read). Deleting them breaks the citations that point at them; leaving them
untouched publishes a repealed rule as current under provenance. The status is derived in
`_meta/catalog/oar.yml` and stamped onto the document from there, so the catalog is the
writer and the document is a reader.

**Actions split on whether they change text or force.** An amendment is a text refresh the
provenance chain already verifies, so it re-ingests automatically. A repeal or suspension is a
claim about force and goes to a human. 418 rules this month would have been 418 tickets
against a 25-issue cap; splitting on action puts review where judgement is needed.

**`in_corpus` is three states, not two.** *Held*, *chapter not mirrored*, and *missing from
a mirrored chapter* are different facts, and the third is a genuine coverage gap rather than a
boundary. Measured on the August bulletin against the 170 mirrored chapters: of 131
not-in-corpus rules, **121 are in chapters this corpus mirrors and are absent from disk** — 74
adoptions, 43 amendments, 1 repeal, 3 suspensions — and only 10 are genuinely out of scope. The
43 amendments are rules that existed and changed in chapters we claim to mirror.

An earlier draft of this ADR said the opposite — that no not-in-corpus rule was missing from a
mirrored chapter, and that the third state was therefore being built before it could occur. That
came from a query whose chapter set was built by a regex expecting `oar-*.md` filenames in a
directory that holds chapter *directories*; the set was empty, so every rule fell outside it. A
query matching nothing returns the same clean answer as one matching everything. **The two
meanings have already collided, 121 times in one month, and the collision is currently
invisible** — which is a stronger reason for the split, not a weaker one.

The worklist records them as `corpus_state: held | missing_from_mirrored_chapter |
chapter_not_mirrored`, a RENAMED field rather than a widened `in_corpus`: every value of a
two-state field is truthy, so a consumer reading the new spelling off the old name would find
every row held. And the mirrored-chapter set that decides between the last two is itself
checked against the corpus's own held rules — a chapter listing that cannot account for the
documents on disk makes the gate refuse, which is the measurement error above, caught.

**A renumber records its destination or says it could not.** `_meta/catalog/oar.yml` already
stores `served_as`; the worklist today records `action: renumber` with no target. July filed
64 renumbers, 32 against rules we hold. *Renumbered*, *renumbered with unknown target*, and
*repealed* are three states and only one of them means the text is gone.

**A gap in the bulletin sequence is an error.** `bulltnRsn` is monotonic and the bulletins are
monthly, so a missed month is detectable and must fail rather than pass quietly. A filing that
cannot be fetched or parsed leaves its rules in an explicit unknown state — otherwise a parse
failure and a quiet month produce the identical empty worklist.

**The monthly report files an issue.** corpus-toolkit#67 exists because both observed capped
drift runs put their notice on stderr and nobody read it. One issue per run, not per rule.

## What this does not settle

Whether the 49 rules the catalog marks `not_served` with the note *"OARD page contains no rule
number (rule likely repealed)"* are in fact repealed. That is inference from absence, hedged,
and predates this decision; the Bulletin can retire it as a backlog. Their documents currently
say `current`.

## Amendment (2026-12-24): the observation is the chapter listing, not the hash

**Decided by the owner.** The state gives a rule a new version number (`ruleVrsnRsn`) whenever an
amendment takes effect, and the listing of a chapter (`displayChapterRules.action`) names, for one
request, the version in force of every rule of that chapter. `src/oar_watch.py` reads the 180
listings, 48 each Sunday, so each one once in four weeks, and keeps in `_meta/oar-watch.tsv` which
version the state lists for every rule. Which version the text here was taken from stands in
`_meta/oar-texts.tsv`, written by the command that took it. When the two differ, the text here is
another version. They are two files because they have two writers: the Sunday reading and the refresh
after a Bulletin are about the same rules in the same week, and in one file they would collide.

The listing also gives the address of each division's page, which prints the whole text of all of its
rules for one request. The record keeps those addresses. `reingest_oar.py --run` reads every rule
that the Bulletin or the watch names by whole division, through the same reader
(`src/rules_site.py`), unless its text was compared after the Bulletin came out and the watch does not
call it changed. A History that would change a rule's status now is refused and left to a person.
`catalog_oar.py --discover` reads only new chapters and those where the record lists a rule that the
catalog lacks.

**Why.** Hashing asked for three pages a rule: about 20,850 requests a month to reach a sixth of the
rules, and as many again on the 6th for the monthly report. In December 2026 the state's firewall
began to refuse some of them. The listings take 48 requests a week and reach every rule but the 15
of chapter 624, which the site offers no listing for. So the four rules of the request budget become
one: **every rule of a chapter that has a listing is watched.** Nothing is sampled and nothing is
seeded from the Bulletin.

**What it was tried on.** In saved pages of 104 amendments that had taken effect, all 104 rules had a
new number. The numbers are not in order of date: a version gets its number when the agency starts to
draft it, not when it files it (813-037-0005: a temporary amendment filed on 21 September 2026 has
number 311026, far below the numbers given out that month). A listing can also go back to an older
number when a temporary change runs out. So the watch says "another version", never "newer". A filing
that is not in force yet adds a line to the rule's History and no new number.

The four cases, read with the listing:

| Bulletin | version listed | what it means |
|---|---|---|
| names a rule | the one held here | filed but not yet in force |
| silent | another one | **not in this Bulletin**: an earlier filing has taken effect, a temporary change ran out, a Bulletin not read yet filed it, or nobody announced it. The rule's own History line tells which |
| names a rule | another one | agreement |
| silent | the one held here | quiet |

**What is lost, and stated.** A text can change on the site under the same version number: in the
autumn of 2026 new headings changed pages that the drift run looked at. A hash
sees that and a listing does not. That is the silent correction this record kept hashing for, so for
that one case *nothing was reported* no longer means *nothing changed*. It comes out only when the
text itself is read again. Of the 438 rules that the drift run had last seen changed, 161 are *not
confirmed* and are named by no list; 91 of them are in 19 divisions that no refresh reads for now.
The list they come from is `git show 2d677a2a3f:DRIFT.md`.

**What the watch cannot say.** Most texts taken before the watch began carry no version number (740
saved pages print theirs, and those were noted). While
the listing has not moved, whether it is the version listed is *not confirmed* until the text is read
again, and is never reported as unchanged. A rule that leaves its listing is *not listed*; whether it
was repealed is the Bulletin's to say. `oar_watch.py` and the monthly report name the rules served
here as in force that left their listing, because nobody files a notice when a temporary rule runs
out. A listing that could not be read says nothing about its rules. Nor does one that names no rule
at all where the last reading found some: it is asked for again the next week, and is believed only
once that last reading is more than 40 days old. A chapter that has never had a rule on its listing
(chapter 404, Office of Public Defense Services) is read like any other.

**The reading is a guest at the state's site.** One sitting a week, on Sunday: one request at a time,
a rest after each, and none after the first page that is not the site's own (`src/rules_site.py`). A
refusal at a chapter read before is a warning, and the chapters not reached come first the next week.
The run is red only when somebody has to act (`rules-watch.yml` lists when), among them a chapter
that no reading has covered for 40 days. Nobody works around a refusal.

**Consequences.** The group `oar` stays in `_meta/sources/` with an empty `sources:`, as
`executive-orders` does, and the drift run no longer lists rules in `DRIFT.md`. The first record
marks the texts that were already known to be another version: by the version number, by the rule's
own History or by a filing in the Bulletins of September to December 2026. The weekly link check
reads the record instead of the site's listings, and opens five unlisted links a week.
`upstream_tracking` (*hashed* or *not hashed*) no longer tells rules apart and is not shown to agents
any more.

## Amendment (2026-12-27): a filing counts from the day it takes effect

**The owner ordered the wrong dates and statuses corrected (24 December 2026).** The state prints a
filing at the head of a rule's History from the day it is made, months before it takes effect in some
cases, and leaves a temporary one there after it has ended. The text above it is the text of the filing
in force. `enrich_oar.py` took a rule's date, version and status from the first filing printed. So
141-085-0745 was served as repealed although its repeal takes effect on 3 May 2027, and 278 documents
carried the date of a filing whose text they do not hold.

**What holds now.** The filing in force on a day is the first one printed that has taken effect and has
not ended. The order printed decides: under some numbers the state prints an old, repealed record after
the present one, with the later dates. In the records taken over in 2017 there are two places where it
does not, and `enrich_oar._in_force()` names them. The date and version of a document are those of the
filing in force when its text was taken, or of the repeal once its own History prints one that has taken
effect. A rule that only the Bulletin repeals keeps the date it had. Where no Bulletin has set
one, a rule's status is that of the filing in force today.

**Not decided.** A rule that has only temporary filings, all of them ended, has no filing in force. It
stays `current`, although its own History gives its last day, until the owner decides whether such a rule
is marked as out of force.

**What follows for a repeal that is filed ahead.** The next month's Bulletin names it, sometimes long
before its day. The worklist's row says from when it holds (`effective`), and `legal_status.py --mark`
leaves the rule alone as long as that day was still ahead when the Bulletin was read, and names it with
its day. No gate turns red because a day has passed: that would have nothing to do with the commit it
judges. The rule's text is read once more, so that its own History carries the repeal; `reingest_oar.py
--check` fails until it does. `enrich_oar.py` acts on it on its day and names the rule, because a claim
about force reaches a person. A rule that is out of force already is the exception: its text is not
read again, so its repeal, or a further suspension, is marked at once.

**What follows for a suspension that ends by itself.** Its filing states the last day. The worklist's
row and the catalog row keep it (`through`, `legal_status_through`), and `legal_status.py --mark` takes
the mark back once a Bulletin is read after that day, and names the rule. Before, such a mark stayed
for good, and the rule would have been served as out of force long after its suspension had ended. A
suspension has no text of its own, so the document then names the filing before it. A later Bulletin's
filing that puts a marked rule back in force before that, such as an amendment that ends a suspension
early, changes nothing by itself: `reingest_oar.py` refuses the marked rule, names it and says what a
person has to do.
