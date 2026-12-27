# Oregon Executive Regulatory Frameworks

A corpus of Oregon statutes, administrative rules, executive orders, and agency-issued
policy documents, mirrored verbatim from their official sources. This file is the
glossary: what the words mean here, and which near-synonyms to avoid.

## The word that outranks the rest

**Could not check**:
The state of having been unable to determine something — a fetch that did not complete, a
file that would not parse, a record nobody has looked at yet, a gate that never ran. It is a
fact about THIS CORPUS's reach, never about the thing out of reach, and it is a finding in
its own right rather than the absence of one. Reports name it: `bulletin_report.py` publishes
a literal `## Could not check` section, because a rule the report could not read and a rule
the report read and found unchanged are two different answers that must not arrive as one.
**Could not check is never reported as is not there**, and that prohibition outranks every
other entry in this glossary — where a definition here and that rule could conflict, the rule
wins. It is stated as a rule, with its forms and what to do instead, in AGENTS.md.
_Avoid_: Not found, absent, none, no results, empty — every one of them reports a completed
search that returned nothing, which is the other finding. An absence may be claimed only when
it was MEASURED, and then it is cited as a search that ran

**Stated figure**:
A number written in this file's prose that claims to count something about the corpus. It is
either TAGGED to the measurement that produces it — `<!--census:namespace.key-->`, placed
immediately after the number and read by `src/stated_census.py --check` on every run — or
marked an OBSERVATION (below), never neither. #304 corrected five figures a generated view
had already moved past while this file had not; `stated_census.py` exists so the sixth one
is a red run instead of a sixth hand sweep, and while proving itself against the real corpus
rather than a fixture it found and fixed exactly that sixth one, in the *Hash observation*
entry below.
_Avoid_: Number, count, figure — unqualified, none of them say whether this file is
answerable for keeping the value current

**Observation**:
A stated figure about a dated, closed event, which cannot drift because the event it
describes is already over — the August 2026 bulletin's rule count does not change when a
later bulletin is read, so gating it against a live measurement would be gating it against
something it was never a claim about. Marked `<!--observed:YYYY-MM-DD-->`, immediately after
the number; the date is when a human confirmed the figure describes a closed event rather
than the corpus's current state, never the event's own date. It is accepted unconditionally
— `stated_census.py --check` never compares it to a measurement, unlike a `census:`-tagged
figure. Marking a figure this way is never a substitute for building the measurement that
would let it be tagged instead: it is honest only for a figure that is genuinely about the
past, and #306 is explicit that inventing a measurement it did not already have was the next
ticket's job, not licence to mark broadly and not come back.
_Avoid_: Snapshot, historical figure, fixed value — none of them say WHY the number cannot
drift, which is what tells a reader whether marking one this way is honest

## Documents

**Document**:
A single mirrored instrument — one statute section, one rule, one agency policy — carrying
its own frontmatter and its source's full text.
_Avoid_: Record, entry, page

**Policy**:
An agency-issued instrument stating a rule the agency itself follows. Distinguished from a
statute or administrative rule by who issues it, not by how binding it is.
_Avoid_: Directive, guidance

**Transmittal**:
A document that announces a change to a policy without being one. It says a policy changes
on a date; it does not state the rule. A transmittal is never the body of record for what a
policy says.
_Avoid_: Notice, memo, update

**Policy Transmittal (PT)**:
The specific ODHS transmittal series that announces policy changes. The sibling series
(Action Requests, Information Memoranda) are not Policy Transmittals and are out of scope
wherever "PT" is written.

**Announces**:
The relationship a transmittal bears to a policy. A transmittal *announces* a change; it
never supersedes, amends, or replaces the policy it refers to.
_Avoid_: Supersedes, updates, amends

## Agencies

**Issuing body**:
An Oregon state body this corpus can attribute a document to. It is the general term; a
*registry entry* is the record of one.
_Avoid_: Organization, entity, department (a Department is one kind of body, not the class)

**Agency registry**:
The catalog of issuing bodies, and the identity every other OregonAI corpus crosswalks
into. A body is in it because it EXISTS, not because it issues rules. Being absent means no
admitting evidence was found, never that none was sought.
_Avoid_: Agency list, catalog, org chart

**Admitting evidence**:
Evidence that puts a body in the registry: an OAR chapter, or an enabling authority. Either
alone is enough.

**Corroborating evidence**:
Evidence that attaches to a body already admitted but never admits one — a DAS agency
number is the case that forced the distinction. That a body is numbered for financial
administration says it exists; it does not say it is this registry's subject. Corroborating
evidence that matches nothing is REPORTED, never discarded: an unmatched number is a
question for a human, not noise.

**Registry slug**:
A body's stable identifier, and the only thing another corpus should join on. Names change
and are spelled differently by every source; the slug is what survives that.
_Avoid_: Agency id, key, code — a *code* here means a DAS agency number

**Statutory name**:
A body's name as its enabling authority states it, and what the registry's `name` field
means (ADR 0003). Distinguished from the name any particular publisher uses for it: the
Board of Chiropractic Examiners is what the rules index prints, and ORS 684.130 establishes
the **State** Board of Chiropractic Examiners. NOT EVERY ROW HOLDS ONE. Establishing a
statutory name means the authority that created the body being read — by a human, or by an
agent whose quotation of the section, taken from this corpus's own mirror, is matched word for
word against it on every run (operator decision 2026-10-30, ADR 0003's amendment) — and most
bodies have not been read yet, so `name` holds an unverified OAR title on those rows, and the row
says which it is holding in *name basis*. The field means "statutory name"; whether a
particular row has one is the row's to state, never something a reader may assume from the
field.
_Avoid_: Official name, legal name, proper name

**Name basis**:
Which of the two things a registry row's `name` is, written on the row in `name_basis`.
`enabling-authority` means the statutory name, read off the body's enabling authority by a
human or by an agent's word-for-word quote-check (ADR 0003's amendment) and recorded in
`src/link_enabling_authority.py`, which is the only thing that
establishes one; the row must carry an authority to support the claim, and
`catalog_agencies.py --check` refuses it otherwise. `unverified-oar-title` means nobody has
established a statutory name for this body and `name` still holds the OAR chapter title it
was scraped with, unchanged. The two are never the same state — a row quietly keeping its
OAR title under a field that means *statutory name* is a false statement about Oregon law
published under provenance, which is the same substitution `manual: true` was retired for
and the same one an explicit `unmapped` prevents. Which basis a row states also decides what
`--refresh` does to its name: an established name is carried across untouched, an unverified
one is rebuilt from the chapter page so an upstream retitle reaches it.
_Avoid_: Verified, confirmed, source — a basis says what a name was read off, not how sure
anyone is

**OAR name**:
The name the administrative rules index gives a body — its chapter page's own title, in
full. It differs from the statutory name often enough to matter, and it is the string
OAR-derived joins must match. Every registry entry carries one, in `oar_name`. Where a body
holds a chapter the field is scraped rather than curated, so an upstream retitle moves it,
which is the only reason a join can rely on it; the entries holding no chapter carry the
name this registry publishes for the body, which is what a join has to match and is not a
claim that the rules index prints it.
_Avoid_: Rules name, chapter name — and `raw_index_name`, which is the index's own
abbreviated spelling (`Board of Chiropractic Exam'rs`) and a different string

**Raw index name**:
The abbreviated spelling the rules index's own tree prints for a body — `Board of
Chiropractic Exam'rs`, `Dept. of Administrative Services` — kept verbatim in
`raw_index_name`. It is a THIRD string, not a variant of the OAR name: the index abbreviates
in its listing and prints the title in full on the chapter page, and the registry keeps both
because they are what two different pages of one publisher actually say. Nothing joins on it;
it is evidence of what the index printed, and it is scraped, so it moves when the index does.
_Avoid_: Short name, display name, abbreviation — none of those say whose spelling it is

**Enabling authority**:
What created the body — an ORS section, an article of the Oregon Constitution, or an
executive order. It is recorded as an AUTHORITY and not as a statute (ADR 0003), so
constitutional offices have somewhere true to sit: the Secretary of State and the State
Treasurer hold no statute, and a body created by executive order holds neither a statute nor
a constitutional article. It lives in `enabling_authority` on the registry rows that carry
one, reviewed in `src/link_enabling_authority.py` (by a human, or by an agent's quotation
matched word for word against the mirrored section, recorded beside the table in
`QUOTE_CHECKS`), which is the only thing that writes
the field. THREE STATES, which may never be collapsed into two: a value in one of those
three forms records an authority; `none: ` and a reason records that someone looked and
there is none to record (ADR 0004's commonest case — a *part of* unit has nothing separate
to enable); and an absent key means no authority is recorded — nobody has looked yet, or
somebody looked and found no section the registry can record (`LOOKED_AT` in
`src/link_enabling_authority.py` is the record of that search, and `--check` there counts the
two apart). Whatever today's split between the states is, that split moves as reviews land,
so it is `authority_census()`'s live count, printed by `catalog_agencies.py --check` on
every run, rather than a figure pinned in this glossary entry to go stale the next time it
moves. A body recorded *part of*
another may never carry an authority in the first form: the two are opposite claims about
one body, and `catalog_agencies.py --check` refuses
a row asserting both. Absence is never the claim that a body has no enabling authority, and
a blank value is refused for making that claim with nobody behind it.
_Avoid_: Enabling statute, creating ORS, organic act — all three presuppose a statute

**Legal status**:
Whether a rule is in force. It lives in the document's `status` frontmatter field, whose values
corpus-toolkit's schema fixes as `current | superseded | repealed | proposed | draft`, and it
is a claim about Oregon law. `superseded` has two meanings, both "not the operative text right
now": a rule the Bulletin filed a suspension against (the `filed_suspend` ones below), and,
since #439, an OLDER OARD record of a rule whose newer record the plain id holds
(`oar-<number>-v<rsn>`, carried by `legal_status.resolve(older_record=True)`; 581-023-0006's
older record is the one such record today, and it is counted in the `superseded` figure below). Measured over the committed corpus: 40,846
<!--census:legal_status_docs.status_current--> rules read `current`, 2,241
<!--census:legal_status_docs.status_repealed--> `repealed` and 28
<!--census:legal_status_docs.status_superseded--> `superseded`, computed by
`legal_status.document_status_counts()` and printed on every `legal_status.py --check` run
— a DIFFERENT MEASUREMENT from that module's own `census()`, which counts WRITE SITES in
`src/` modules rather than status values in documents (#307). ITS WRITER IS THE
OREGON BULLETIN (ADR 0006), and since
#228 that is a single function — `legal_status.resolve()` — rather than a convention. It had
two writers: `ingest_oar.py` wrote `status: current` as a hardcoded literal on every rule it
created, and `enrich_oar.py` derived the field from the rule's own History line and compared it
in a nightly gate, which would have restamped a Bulletin repeal back to `current` and then
failed the build for the Bulletin being right. Both now read the one writer, which weighs what
each of them knows in a fixed order: a status the Bulletin set, then a repeal in the rule's own
served History that has taken effect (*Filing in force*), then what the document already says, then
`current` — which a fresh ingest may assert only where nothing better is known. A Bulletin-set status
is carried on the OAR catalog row in `legal_status` and stamped onto the document from there, so the
catalog writes and the document reads.
`legal_status.py --check` fails if a second writer appears and `--selftest`
proves it, a re-ingest overwriting a Bulletin-set status included. Since #229 the Bulletin's
196 <!--census:legal_status_docs.filed_repeal--> repeals and 27
<!--census:legal_status_docs.filed_suspend--> suspensions against rules held here are recorded,
and the rules are MARKED AND KEPT — path, ingest status and document untouched, because deleting a repealed
rule breaks every citation pointing at it.
_Avoid_: Status, unqualified — the catalog has a different field by that name

**Filing in force**:
The filing whose words are a rule's text on a given day: the first one its History prints that has
taken effect by then and has not ended. The order printed decides, not the latest date, but for two
places in the records the state took over from its older system: a filing of today's form below an
older one, unless another rule's History begins there, and a line of several older filings, oldest
first. A temporary filing printed without an end ends when the law ends it (ORS 183.335). It is not
always the first filing printed, because the state prints a filing from the day it is made, sometimes
months before it takes effect, and leaves a temporary one there after it has ended. A rule document's
`effective_date` and `source_version` name the filing in force when its text was taken (`retrieved`),
or the repeal once its own History prints one that has taken effect; a rule that only the Bulletin
repeals keeps the date it had. Where no Bulletin has set one, its `status` follows the filing in force
today, so a rule whose repeal still lies ahead is `current`. A rule that has only temporary filings, all
of them ended, is `current` too: whether such a rule is marked is not decided yet (ADR 0006). A
suspension has no text: once it has ended, the document names the filing before it.
_Avoid_: newest filing, latest filing

**Filed force action**:
What the Oregon Bulletin did to a rule's FORCE, as opposed to its text — `repeal` or
`suspend`, the two of `check_bulletin.ACTIONS` that ADR 0006 routes to a person instead of to
an automatic re-ingest. It lives on the OAR catalog row in `legal_status_action`, beside the
`legal_status` it produces and the `legal_status_notice` that filed it, and all three arrive
together or `legal_status.py --check` refuses the row. One that takes effect after the day the
Bulletin was read is not on the row: the worklist says from when (`effective`), the rule stays in
force until then, and its own History carries the filing to its day. (Where the rule is out of force
already, a repeal or a further suspension goes on the row at once, because its text is not read again. A
suspension that begins later leaves a rule that is in force `current`; from its day the document says so
in `suspended_by`.) IT IS ON THE ROW BECAUSE THE SCHEMA
ENUM CANNOT HOLD IT: `current | superseded | repealed | proposed | draft` has one word for a
loss of force and it means a permanent one, while every suspension Oregon files carries an
end date — 251 <!--census:legal_status_docs.temp_suspend_full--> occurrences in this
corpus's History text read `temporary suspend filed …, effective … through …`, across 244
<!--census:legal_status_docs.temp_suspend_lines--> distinct History lines (a rule can print
more than one filing on the same line), computed by
`legal_status.temporary_suspension_counts()` (#307). The shorter phrase `temporary suspend
filed` alone matches exactly as many, 251
<!--census:legal_status_docs.temp_suspend_filed_mentions-->, meaning no suspension in this
corpus is currently on record filed with no closing date — the two figures are counted
separately (and can diverge; `--selftest` proves it) precisely so that agreement stays
visible as a measurement rather than an assumption. So a
suspension is stamped `superseded`, the strongest thing the shared enum can
truthfully say (this is not the operative text right now), and the action is what says the
loss is temporary (the gap in the shared enum is corpus-toolkit#159). Until when, where the filing
says it, stands beside it in `legal_status_through`: once a Bulletin is read after that day,
`legal_status.py --mark` takes the mark back. Without the action, 27
<!--census:legal_status_docs.filed_suspend--> suspended rules and 196
<!--census:legal_status_docs.filed_repeal--> repealed ones
would be one undifferentiated set, which is the collapse #229 exists to prevent.
_Avoid_: Bulletin action, filing type — a filing also adopts, amends and renumbers, and those
three change TEXT, re-ingest without asking (#230) and set no legal status at all

**Filed text action**:
What the Oregon Bulletin did to a rule's TEXT, as opposed to its force — `adopt`, `amend`
or `renumber`, the three of `check_bulletin.ACTIONS` that ADR 0006 routes to an AUTOMATIC
re-ingest instead of to a person. It lives in `reingest_oar.TEXT_ACTIONS`, and the two
tables together must cover `check_bulletin.ACTIONS` EXACTLY ONCE — a verb in neither is
read by nothing, a verb in both is re-ingested and reviewed with the re-ingest running
first, and `reingest_oar.py --check` fails on all three. The table is DECLARED rather than
derived as "everything that is not a force action", because a complement makes a verb
nobody has classified re-ingest unattended the day it appears upstream. A rule the same
bulletin ALSO took out of force is refused by rule and not by row, because re-ingesting it would
leave the whole safety property resting on `legal_status.resolve()` being handed the right
argument one line later. Measured on the August 2026 bulletin: 318 <!--observed:2026-08-28-->
amendments against rules this corpus holds, 306 <!--observed:2026-08-28--> re-ingested and
12 <!--observed:2026-08-28--> refused by name — wrongly: a line that ended only their TEMPORARY
version (`REPEAL: Temporary 839-025-0200 from BLI 7-2026`) had been read as a repeal or
suspension of the rule. Such a line is no action on the rule.
_Avoid_: Amendment, text change — an adoption and a renumber are neither, and a renumber
that changes a rule's number does not change the text under it

**Re-ingest record**:
What a catalog row says about a text refresh this corpus applied without asking anybody. It
lives on the OAR catalog row as `reingest_action` and `reingest_notice`, which arrive
together or `reingest_oar.py --check` refuses the row — the notice alone cannot say which
filing was applied and the action alone is a fact about no particular month. It is a claim
about THIS MIRROR, like ingest status and unlike legal status, and it never appears on a
row that carries a Bulletin-set `legal_status`: a rule out of force is MARKED AND LEFT
(ADR 0006) and an unattended write to one is how a repealed rule comes back as current
under provenance. `reingest_oar.py --check` reads the committed worklist and demands the
record for every text action filed against a held rule, so the gate cannot be satisfied by
a corpus that re-ingested nothing. A rule whose text was compared with the state's page after the
Bulletin came out gets the record without being asked for again, unless the watch calls it changed:
its History holds whatever that Bulletin filed, and the words of a filing that takes effect later come
once the watch finds them. A rule that a Bulletin has marked as out of force is refused by name instead.
The row may say instead why there was no refresh, in
`reingest_refused` and `reingest_refused_notice`: a word of *Ingest status*, or `not_fetched`,
entered by hand for a rule that was wrongly marked out of force when its text was amended
(15 <!--observed:2026-12-24--> rules of August 2026, the one bulletin it is accepted for).
_Avoid_: Status, unqualified — the OAR catalog row already spells two different fields that
way and this is a third fact about the same rule

**Ingest status**:
Whether this corpus holds a copy of a rule, and in what shape. It lives in
`_meta/catalog/oar.yml` as `rules[].status`, and its vocabulary — all SIX words, declared
in one module, `ingest_status.py` (#333, not restated here or anywhere that reads it) —
is `ingested` (42,628 <!--census:oar.ingested-->), `not_ingested`
(0 <!--census:oar.not_ingested--> since #238 ingested the 5,608
<!--observed:2026-08-28--> rules #270's OARD-direct discovery had found: the word means
OARD names a rule this mirror holds no document for, and a count of zero says the mirror is
complete against what OARD lists TODAY, never that the state has been retired), `renumbered`
(484 <!--census:oar.renumbered-->, carrying `served_as`), `not_served`
(49 <!--census:oar.not_served-->), `not_sliceable`
(1 <!--census:oar.not_sliceable-->, written when OARD serves a search-results page for the
number rather than a single rule — more than one rule shares it, #251; since #439 the one row
holding it, 165-020-0125, has no document of its own and lists the seven rules it was given to,
each mirrored as `oar-<number>-v<rsn>`) and
`needs_registry` (0 <!--census:oar.needs_registry-->, written when a renumbered rule's
enrichment cannot proceed because the agency registry does not yet know the chapter OARD
renumbered it into — a quarantine, resolved by a registry fix and a re-run). The last two
were long written by `ingest_oar.py` and undeclared by this entry (#297, closed by #333):
`ingest_status.py --check` is what now refuses that gap the moment either word's write site
changes and this vocabulary does not. It is a claim about THIS MIRROR,
never about Oregon law: a rule can be in force and absent here, or repealed and still held.
The Bulletin's claim about force sits on the SAME ROW under different keys — `legal_status`,
`legal_status_action` and `legal_status_notice`, none of which may appear without the others, and
`legal_status_through` for a suspension that states its last day
— and the two vocabularies never borrow each other's words — `legal_status.py --check` reads
all 43,162 <!--census:oar.total--> entries and refuses either field holding the other's
vocabulary, because on the
day they first collide nothing else in the repository would notice.
_Avoid_: Status, unqualified. The two fields share a name and mean different things, which is
why both entries exist

**Division status**:
A division's Ingest status, aggregated up from the rules beneath it — one level up from
Ingest status the way Ingest status is one level up from a single rule, and one level down
from Chapter selection. It lives in `_meta/catalog/oar.yml` as `divisions[].status`, derived
rather than stored (`repo_lib.division_status()`, the one writer, read by `catalog_oar.py`
and gated in both directions by `catalog_agreement.py --check`, which refuses a stored value
that disagrees with what the rules beneath it say). `ingested` and `partially_ingested` need
no Ingest-status word of their own — they mean every rule is HELD, or some but not all are —
but the rest of `DIVISION_STATUSES` deliberately REUSES `not_ingested`, `not_served`,
`not_sliceable` and `needs_registry` from the rule-level vocabulary rather than inventing
division-scoped synonyms: a division whose rules are UNIFORMLY one reasoned-absence word
keeps that same word, because coining a second spelling for the same reason would be the
thing `_Avoid_` lines exist to prevent, one level up from where they usually apply. `no_rules`
is the one word Ingest status has no counterpart for — nothing about an empty division's
rules has been enumerated FROM THIS FUNCTION'S OWN VANTAGE, whatever a division-level note
elsewhere happens to already say about it.
_Avoid_: Status, unqualified — this is a fourth fact spelled that way, and four of its five
non-`partially_ingested` words are also literally Ingest-status words; a rule row and the
division row above it can each carry `status` in the same document and mean two different
things by it

**Chapter selection**:
Whether an ORS chapter is in this corpus's mirror AT ALL — one level up from Ingest status,
which is about a document WITHIN a chapter already selected. It lives in
`_meta/sources/ors.yml`'s `ors` group, titled "ingested chapters" to say a selection is
intended rather than complete coverage (545+ of Oregon's chapters, and growing). #210 is
the case that forced the distinction: 154 <!--observed:2026-08-28--> citations pointed at
ORS chapter 151 and it was
outside the selection, and `citation_schemes._resolve_ors` answered exactly as it would
have for a citation to a chapter number Oregon does not use — the ORS scheme's OWN version
of collapsing "could not check" into "is not there" (see **Could not check** above, and
AGENTS.md for the rule). A citation into an
unselected chapter is a claim about THIS MIRROR and never about Oregon law, so it is now a
stated ABSENCE ("this corpus does not mirror ORS chapter N"), distinct from the generic
answer a citation to a genuinely WRONG section — one inside a chapter this corpus DOES
hold — gets. TWO STATES BENEATH THAT ABSENCE, which may never be collapsed into one: a
chapter `_meta/catalog/ors.yml`'s discovery map also lists (`not_mirrored_known_real`) is a
REAL chapter, scraped from oregonlegislature.gov, simply not selected — a coverage gap; a
chapter absent from both the mirrored set AND the discovery map
(`not_mirrored_unknown`) gets neither verdict, because the discovery map is itself scoped
to chapters "relevant to DAS/executive-branch administration" and was never asked about
most of the numbering space — its silence proves nothing, and is reported as exactly that
rather than guessed either way. `src/scan_ors_citations.py --check` (CI, every PR) is the
gate: measured on the committed corpus, 62
<!--census:ors_citation_gap.chapters_cited_outside_mirrored_set--> chapters this corpus's
own documents cite sit outside the selection (14
<!--census:ors_citation_gap.chapters_known_real_not_ingested--> corroborated real via the
discovery map, 48 <!--census:ors_citation_gap.chapters_no_corroborating_evidence--> with no
evidence either way — the same three counts already living in
`ors-citation-gap.yml`'s own `summary:` block and printed line, exposed here as named
quantities rather than recomputed, #307) — chapter 151 among neither any more,
and chapter 31 too, now that the whole of ORS is mirrored (the former largest single gap,
284 <!--observed:2026-08-28--> citations across 127 <!--observed:2026-08-28-->
documents when it was measured on 2026-08-28, is no longer a gap at all).
#292 IS A THIRD STATE, and it sits BENEATH the selection rather than outside it: a chapter
can be selected (its source page fetched, a row in `_meta/sources/ors.yml`) and still hold
ZERO documents — 15
<!--census:ors_citation_gap.chapters_mirrored_no_documents--> of the 594
<!--census:ors_citation_gap.chapters_mirrored--> mirrored chapters this corpus's own
documents actually cite (16 <!--observed:2026-08-30--> total, one of them uncited), every one a
`(Former Provisions)` chapter whose own printed text is entirely bracketed
`[renumbered ...]`/`[repealed ...]` history with nothing current left to ingest — confirmed
against the committed snapshots and against `_meta/catalog/ors.yml`'s own discovery-map row
for each, which independently lists zero sections too (`citation_schemes.
ors_chapters_holding_documents`'s own docstring has the full evidence). Selected is not the
same claim as held, on purpose: `ors_mirrored_chapters()` still answers only the selection
question (Chapter selection is unchanged by this), and `_ors_chapter_absence_note` now asks
BOTH before staying silent — a citation into one of these chapters gets its own stated absence
("this corpus selected ORS chapter N for mirroring... but holds zero documents from it"),
never the generic wrong-citation answer #210 was filed to stop one level up. `src/scan_ors_
citations.py`'s own report keeps this THIRD state out of `chapters_cited_outside_mirrored_
set` (`mirrored_no_documents_targets` and its own `summary:` fields instead) — these
chapters are not outside the selection, so counting them there would make that figure's own
name a false claim.
_Avoid_: Coverage, ingested — the first is vague about which of the two levels (chapter or
document) it means, and the second is Ingest status's word for the level below this one

**Worklist corpus state**:
What the Oregon Bulletin's monthly worklist knows about a rule a filing named, and it is
THREE things: `held` (a document is in `rules/`), `missing_from_mirrored_chapter` (this
corpus mirrors the chapter and holds no document — a coverage gap) and
`chapter_not_mirrored` (the chapter is outside the selection — a boundary, not a fault).
It lives in `_meta/bulletin-worklist.yml` as `rules[].corpus_state`. It is a claim about
THIS MIRROR and about nothing in Oregon law, which it shares with ingest status and not
with legal status. The August 2026 bulletin put 121 <!--observed:2026-08-28--> rules in the
second state, 43 <!--observed:2026-08-28--> of them
amendments; the field it replaced, `in_corpus: true|false`, had no way to say so.
_Avoid_: `in_corpus`, in corpus, held — the first is the two-state field this replaced,
and reading the new spelling off the old name finds every value truthy

**Monthly bulletin report**:
The one issue a scheduled run files about a month's Oregon Bulletin, and the last piece of
ADR 0006 (#231). It is ONE issue per RUN, never one per rule: August 2026 filed
549 <!--observed:2026-08-28--> rule actions and the tracker caps a drift run at
25 <!--observed:2026-08-28--> issues, so per-rule filing reports 25 <!--observed:2026-08-28-->
findings and drops the rest on stderr — which is corpus-toolkit#67. It carries the counts
by action and by corpus state, every filing `check_bulletin.py` could not open, every
renumber whose destination the filing did not state, all 121 <!--observed:2026-08-28-->
rules missing from a chapter this corpus mirrors BY NUMBER rather than as a total, and the
disagreement between the
Bulletin and the *Rules watch*. It is written by `src/bulletin_report.py`, runs from
`.github/workflows/bulletin-report.yml` on the 6th of each month — the Bulletin's first
BUSINESS day is as late as the 4th — writes nothing in the repository, and files NO issue at
all from a run holding no finding. Every command typed by hand is a dry run; only
`--file-issue` reaches the tracker, and it is idempotent by title so a second run in the
same month finds the first run's issue. IT READS THE COMMITTED WORKLIST AND CANNOT WRITE
ONE, so A MONTH NOBODY HAS RE-READ IS ITS LOUDEST FINDING: `months_unread()` counts the
bulletins published since the committed one and the issue leads with the count. Without it
the September run rebuilds August's report, matches August's issue title and exits
0 <!--observed:2026-08-28--> having filed nothing — a green run for a month nobody read,
indistinguishable from a month with
nothing in it. The module fetches nothing: what it reads of the watch is the committed
`_meta/oar-watch.tsv` and `_meta/oar-texts.tsv`.
_Avoid_: Drift report, worklist — the first is `corpus-detect-changes`'s report on the hashed
sources, which hold no rules, and the second is the file this reads


**Part of**:
The relation a unit bears to the body it is internal structure of. A unit is *part of* a
body when nothing separately constitutes it — the Highway Division is how the Department of
Transportation organises itself, not a second body. It has no enabling authority because
there is nothing separate to enable, which is a decision with a reason and not a gap. It is
DERIVED from a reviewed absence — `enabling_authority` recording `none: <reason>`, a human
having looked and found no separate authority — on basis `reviewed-absence`
(`src/derive_relation_kinds.py`, #222). It is never derived from a matcher merely finding no
candidate: that is a statement about the matcher, not about the body, and such a relation
stays *undetermined*. REVERSED, NOT SILENTLY: if a later matcher pass proposes a candidate
for a body already reviewed as having none, `--check` reports the conflict
(`reviewed-absence-conflicts-with-candidate`) rather than either re-deriving the kind or
staying quiet — the same discipline that keeps a mere absence from ever becoming *part of*
applies to a reviewed absence that stops being the last word.
_Avoid_: Under, belongs to, child of — all three also describe *administered by*

**Administered by**:
The relation a separately constituted body bears to the department that administers it. The
commodity commissions are *established as state commissions* by ORS 576.062 and
*administered by* the Department of Agriculture under ORS 576.066, which covers member
appointment, budget review and plan approval — not rulemaking, and not legal identity. The
relation cites the authority that establishes it, because a bare parent pointer states a
hierarchy where a cited one states a checkable claim about Oregon law.
_Avoid_: Division of, part of, reports to — an administered body is not part of its parent

**Relation**:
What one body's placement under another is recorded as: a `target` (the parent's registry
slug), a `source` (whose evidence places it there), a `kind` — *part of*, *administered by*,
or `undetermined` — the `basis` that kind was derived from, and the `authority` that makes
it true. It lives in `relations` on every registry row, and since #174 it is the ONLY
statement this registry makes about where a body sits — it REPLACED `parent_slug`, which a
row may no longer carry (ADR 0004). An *administered by* relation always cites an authority, because that
is the claim about Oregon law a reader checks; *part of* cites none, because there is
nothing separate to cite. WHICH section the citation is, is the `basis`'s to say. A derived
relation cites the section that CONSTITUTES the body — ORS 576.062, which is the evidence
its kind rests on — and not the one that establishes the administration; both derived bases
are named for an *enabling authority* for exactly that reason. ORS 576.066, the section the
department's administration runs on, is a curated decision on a basis nothing derives. A body may hold MORE THAN ONE, because DAS, the OAR index and
statute may each place it under a different parent, and ADR 0003 keeps that disagreement
rather than reconciling it: enabling authority decides, and the other readings are
recorded, not resolved away. An empty list says this registry places the body under no other.
_Avoid_: Parent, hierarchy, edge — a relation states whose reading it is, and those do not

**Relation source**:
Which evidence places a body under a parent, written on the relation itself: `oar-index`
(the rules index's tree, which is where the retired `parent_slug` came from), `statute`,
`das`, or
`registry` — a placement this registry recorded by hand, on evidence stated in the row's
`curator_note`, which is the only true source for the one body the rules index does not
carry. It is what makes one list able to hold two origins — an `oar-index` entry is
REGENERATED by `catalog_agencies.py --refresh`, so an upstream re-filing reaches the
registry, while every other entry is curation the refresh carries across untouched. An
`oar-index` entry on a row the scrape cannot see is refused twice over: the index placed
that body nowhere, and nothing can regenerate the entry. A relation with no source is
refused, because it is one nothing can keep safe.

`note` and `curator_note` are the same split one field down (#178): `note` used to hold
both the scrape's own "could not parse this title" flag and a person's hand-typed sentence,
with nothing on the row saying which was which, so a hand-written note was refused
everywhere but the one row shape a refresh could not rebuild out from under it. Curator
prose now has its own field — see **Curator note** — and `catalog_agencies.py --check`'s
`note-scrape-shape` refuses a `note` that is not one of the three sentences
`cmd_refresh()` itself writes, on any row, `manual` or not, rather than let one be mistaken
for the other.
_Avoid_: Provenance, origin — those name where a document came from, not who says the body
sits here; and never *basis*, which is the key BESIDE this one on the same relation and
answers a different question (what decided the kind)

**Curator note**:
Hand-typed prose about a registry row, living in `curator_note` since #178. It is the
CURATED half of the split that field's own history forced (see **Relation source**): the
other half, `note`, is written only by the scrape, and before the split a hand-typed
sentence had nowhere else to live — a curator writing one onto a row `manual` did not
protect had it destroyed by the next `--refresh` with nothing to report the loss.
`curator_note` needs none of `manual`'s whole-row protection: `CURATED_KEYS` carries it
across a refresh on ANY row, the same way it carries `das_agency_number`. The rows carrying
one today record findings a gated field cannot state on its own — a `manual` row whose
chapter the mirror's index omits (discovered via a renumbering redirect during the 2026-07
mass import), which is also the one placement `relation source` `registry` can cite as
evidence, or a body's identity change the current relation model has no way to express
(#212).
_Avoid_: Note — that is `note`, the field this one was split from, and now names only the
scrape's own three sentences (`NOTE_SCRAPE_TEMPLATES`): a chapter page's title not
parsing, its fetch failing, or a chapterless group's children disagreeing on a name
prefix

**Registry note**:
The agency registry file's OWN top-level `note` (`agencies.yml`, the prose above
`organizations`, read by three sibling corpora) — a third, unrelated field of the same name
as the two above, describing the FILE rather than any row in it. It is scrape-controlled,
regenerated in full on every `--refresh` from `REGISTRY_NOTE`, and is NOT a place curator
prose belongs (#278, closing AC4 of #185 as out of scope): measured across every commit that
has ever touched `agencies.yml`, the committed field has never once carried more than its
era's module literal, so nothing has ever needed the preservation a wholesale rewrite would
threaten. A curator with something to say about the REGISTRY belongs in this file's own
prose, discussed with whoever maintains `REGISTRY_NOTE`; a curator with something to say
about one ROW has **Curator note** above, which is the field built for exactly that and
already survives a refresh.
_Avoid_: Curator note — that field is per-row and protected; this one is whole-file and
regenerated

**Relation basis**:
What decided a relation's KIND, written on the relation itself and never the same fact as
its source: the source says who places this body under that one, the basis says what settled
which of ADR 0004's two kinds it is, and a relation the OAR index discovered can have its
kind decided by a statute. THREE STRENGTHS, which may never be collapsed into one:
`reviewed-enabling-authority` and `proposed-enabling-authority` both decide *administered
by* — the first is the basis ADR 0004 describes, the authority the row itself carries,
reviewed (by a human, or by an agent's quote-check, ADR 0004's amendment of 2026-10-30); the second is a CANDIDATE from `_meta/catalog/enabling-authority-review.yml`
that nobody has read, which is a proposal and not evidence. `reviewed-absence` decides the
OTHER kind, *part of* — `enabling_authority` recording `none: <reason>`, a reviewer (a human,
or an agent whose quotation shows the unit is internal structure) having looked and found
nothing separate to enable (#222; ADR 0004's second derivation, deferred by
#173 and taken up once the field existed to review an absence into). The split between all
three moves every time a review lands, so it is `relation_census()`'s live count, printed by
`catalog_agencies.py --check` on every run, rather than a figure pinned in this glossary
entry to go stale the next time it moves; the row upgrades visibly when the review lands. A
kind other than *undetermined* with no basis is refused, for the reason `manual: true` was
retired: an assertion records that someone decided, never what decided it. It is written by
one thing, `src/derive_relation_kinds.py`.
_Avoid_: Evidence, provenance, reason — a basis says what a KIND was derived from, and
`source` already answers where the relation came from

**Undetermined**:
The kind of a relation nobody has decided yet. Choosing between *part of* and *administered
by* turns on whether the body carries its own admitting evidence (ADR 0004), and
4 <!--census:agencies.relation_kind__undetermined--> of the
110 <!--census:agencies.relation_total_relations--> relations have none of any strength — so
`undetermined` is what they record, and
`catalog_agencies.py --check` reports the count on every run. It says the relation is REAL
and its kind unestablished, which is neither of the two kinds and is never a third one. It
is also never derived from a MERE absence: that a matcher found no candidate for a body is a
statement about the matcher, so a relation nothing speaks to stays undetermined rather than
becoming *part of* — that is distinct from a REVIEWED absence, `none: <reason>`, which a
human recorded and which does derive *part of* (#222; see **Part of** above).

OF THE REMAINING 4 <!--census:agencies.relation_kind__undetermined-->, THREE ARE NOT A BACKLOG,
AND NOT THE ORIGINAL KIND OF UNDETERMINED EITHER. This was 36 <!--observed:2026-09-12--> until a review
of every one of them recorded 33 <!--census:agencies.relation_basis__reviewed-absence--> reviewed
absences, and #222's derivation turned those into
33 <!--census:agencies.relation_kind__part_of--> *part of* relations.
They are the State Fire Marshal, Early Learning and Emergency Management: each
was detached from its parent by statute and made a standalone agency, while the OAR chapter
registration still places it under the old one. A reviewed absence would be the WRONG finding
for a body that is separately constituted, and recording its enabling authority would derive
*administered by*, asserting exactly the attachment the statute ended. So they stay
`undetermined` — not because nobody looked, but because this registry has no way yet to say
*was part of, now separate*. That gap is the reason for the count, and naming it here is the
difference between a known limit and an unexplained residue. The fourth IS the original kind:
Oregon Health Authority, Drug Treatment and Recovery Services (OAR chapter 944, registered
2026-10-17), where no mirrored section constitutes a body by that name and nobody has yet
reviewed whether it is a part of the Authority.
_Avoid_: Unknown, null, blank — an absent kind lets a consumer read whichever it prefers

**DAS agency number**:
The number DAS assigns a body in the Oregon Accounting Manual (OAM 70.10.00). It identifies
the body in the state's financial administration and is not evidence that the body spends
money: semi-independent bodies carry a number and are explicitly outside the state's
accounting system. It lives in `das_agency_number` on the registry entries that carry one,
hand-reviewed in `src/link_budget_codes.py`; absence means no counterpart was found, never
that none was sought. The field carried a different name, `budget_agency_code`, before ADR
0003; that name was kept readable as a deprecated alias for one cycle so consumers could move
at their own pace, and was retired by #177 once they had — `catalog_agencies.py --check`
now refuses the old key (`budget-agency-code-retired`) if it ever reappears.
_Avoid_: Budget code, agency code, spending code — those name a consumer, not the identifier

**Semi-independent**:
A body that DAS numbers but does not include in the state's accounting system. A fact about
financial administration, not about the body's legal status or its rulemaking authority.

## Provenance

**Verbatim**:
Text reproduced exactly as the source states it. The corpus's default and its reason for
existing — a document reduced to a summary answers no question its source would have.
_Avoid_: Full text, complete

**Derived**:
A fact the corpus computes rather than reads, such as a policy's currency inferred from a
transmittal that announces it. A derived fact is never written into a field that would make
a document appear to assert it about itself.
_Avoid_: Enriched, inferred, backfilled

**Upstream drift**:
A change in what a source URL serves since it was last mirrored. Drift is a claim about
bytes, not about meaning — a re-render, a template change, or a broken fetch all produce it
without any document changing. Rules are not hashed: whether one has moved is the *Rules watch*'s
to say.
_Avoid_: Update, change, staleness

**Hash observation**:
What one `corpus-detect-changes` run saw: the sources whose fetched bytes differed from a
RECORDED baseline, written to `changed-sources.tsv`. Its universe is the manifests in
`_meta/sources/`, not the corpus: policies, statutes, standards, and since 2026-12-24 no longer
the administrative rules, which the *Rules watch* observes. The file lists only what CHANGED, so
a source whose fetch failed is absent from it exactly as an unchanged one is, and a source's
absence is never read as "the hash did not move" (corpus-toolkit#160). An absent
`changed-sources.tsv` is a distinct answer again — nobody hashed anything — and is
byte-identical to the file a corpus with no drift produces.
_Avoid_: Change detection, hash check — both suggest a verdict where this is a reading

**Rules watch**:
What the state's chapter listings name, read once in four weeks for every chapter and kept in
`_meta/oar-watch.tsv`: the version the state lists for each rule, and the address of the page that
prints each division whole. It is the second of ADR 0006's two signals. It is OBSERVATION of what is in
force at the site, where the Bulletin is AUTHORITY about what was filed — neither arbitrates the other, and the disagreement is the finding. A rule is
*changed* when the state lists another version than the one the text here was taken from
(`_meta/oar-texts.tsv`; where nobody noted that, than it listed when the watch began, or the first
record marks our text as another version, `old`), *not confirmed* when nobody noted that version,
nothing marks it and the listing has not moved since the watch began, *not listed* when no listing
names it, and *not read yet* before its chapter's first reading. The hash watch it replaced on
2026-12-24 last looked at 6,950 <!--observed:2026-12-24--> pages in 146 <!--observed:2026-12-24--> chapters, and at only
484 <!--observed:2026-08-28--> when #247 found that none of the 534 <!--observed:2026-08-28-->
rules the August 2026 bulletin named, in 35 <!--observed:2026-08-28--> chapters, was among them.
This one watches every rule of a chapter that has a listing, which leaves out the
15 <!--observed:2026-12-24--> rules of chapter 624. It does not see a text that changes under the
same version number.
_Avoid_: Hash watch, drift check, sync; and "unchanged" for a rule that is only *not confirmed*

**Access failure**:
A fetch that did not complete. It is a fact about OUR access and never about the source: a
document nobody could reach has not been shown to be unchanged, changed, or gone. It is
neither drift nor absence, and a source that produced one was not compared — which is why it
is counted apart from both, and why `changed-sources.tsv` not naming a source is three
different answers rather than one. The live instance is the
43 <!--observed:2026-08-28--> DHS/OHA sources on
`sharedsystems.dhsoha.state.or.us`, which served its leaf certificate without the intermediate
that links it to a root: strictly unfetchable from 2026-08-05, 3.3% of the run and so under
the systemic threshold, reported `success` every time. An access failure is fixable on our
side exactly when fixing it does not relax verification (ADR 0007), and is otherwise reported
and left alone.
_Avoid_: Unverifiable, unreachable, dead link, gone — the first writes our problem into a
claim about the document, and the rest assert about upstream what we only know about ourselves

**Group-wide move**:
A chapter in which more than half of the watched rules are listed with another version than the
text held here. It is taken for ONE event with one cause — a renumbering of the site's records, say —
and not that many independent changes, so `bulletin_report.py` gives the chapter with both numbers
and emits no per-rule *not in this Bulletin* claim about it. By chapter, because one event shows only
in the chapters read since. Of the hashed sources, `corpus-detect-changes` reports a group whose
every compared source changed as one finding.
The instance it was built on is #244: the OARD page footer prints the app version inside the
text then hashed, and `v2.1.7` became `v2.1.8`, so every
watched source reported as moved. Named per rule that is
~484 <!--observed:2026-08-28--> confident claims about rule
text nobody observed — the manufactured-absence failure inverted. This is
corpus-toolkit's ADR 0010 one level up: a group drift finding reports correlation, not cause.
_Avoid_: Systemic drift, mass change — the first is the toolkit's FETCH-FAILURE threshold
and a group-wide move is a reading that succeeded


## Conflict analysis

**Conflict candidate**:
A model-proposed contradiction between two documents. A candidate is a hypothesis and is
never presented as a finding before a human verdict.
_Avoid_: Conflict, finding, contradiction

**Triage verdict**:
Our own binary judgment on whether a candidate is real — confirmed or dismissed. It records
what *we* concluded, and is the ground truth an evaluation scores against.
_Avoid_: Status, review, rating

**Audit corroboration**:
What an external auditor's report says that bears on a candidate. It is evidence about a
candidate, from a third party, and is never the same statement as a triage verdict — an
auditor who merely mentions a document has said nothing about whether the candidate is real.
_Avoid_: Validation, confirmation, agreement

**Cited as authority**:
The case where an audit cites a provision as the standard it measures an agency against,
rather than as a defect it found. The expected reading for a statute, and the reason a raw
citation overlap is not evidence on its own.
