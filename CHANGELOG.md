# Changelog — Oregon Executive Regulatory Frameworks

Keep a Changelog format; ISO dates. Change types: Added, Source-Updated,
Superseded, Repealed, Removed, Verified, Fixed, Security.
Repo-curation dates only — official effective dates live in frontmatter.

Per-body change history predates this file and lives in each content root's own
`CHANGELOG.md` (e.g. `executive-orders/CHANGELOG.md`); this root file tracks
corpus-wide changes from 2026-08-02 forward.

## [Unreleased]

### Removed
- 2026-12-13 — **The old local embeddings design is retired (#483, #485).** Deleted `src/build_embeddings.py` (the repo-local bge-m3 builder), its `build_embeddings --check` gate and `requirements-embeddings.txt`; `requirements.txt` no longer installs `torch`, `sentence-transformers` or the PyTorch CPU wheel index. The image builds its index with the toolkit's static-model builder and queries are encoded by the shared encoder, so the serving path imports none of them (the server import path was run with both packages blocked). `tests/test_image.py` now pins their absence. **Left in place:** `_meta/embeddings/projection.2d.json`, its `.gitignore` exception, `src/build_topic_projection.py` and the topic map (`viz/topic-map.html`, its gate and its entry on the published site): the map is user-facing, so whether to keep or retire it is a separate decision.

### Added
- 2026-12-27 — **211 rules that the state lists and this mirror did not hold**, in 60 divisions, all of them adopted since July (42 in chapter 736, 28 in 309, 14 in 123, 13 in 333, 13 in 462, 101 in 31 others). No rule on the lists is left without a document.
- 2026-12-13 — **The `Dockerfile` builds the semantic (vector) index in the image build (#483, corpus-toolkit#256).** Stage 1 fetches the pinned static CPU model (`corpus-fetch-semantic-model`, checked against `_meta/semantic-model.manifest.json`) and builds the index (`corpus-build-semantic-index`); the serving image copies only `/embeddings` and sets `CORPUS_EMBEDDINGS_DIR`/`CORPUS_SEMANTIC_DIR`, so it holds the index for exactly its own content and no model, and the build fails if the index and the corpus disagree on document count.
  - **Config.** `_meta/corpus.yml` `plugins:` names `semantic_backend` (`model2vec`), `semantic_model` (`minishlab/potion-retrieval-32M`) and `semantic_model_revision` (a commit); the manifest is byte-identical to corpus-template's. Stage 1's toolkit install is derived from `requirements.txt` (still the only pin site), not from `requirements-embeddings.txt`, which here is the old hand-built index's toolchain.
  - **Cut-over.** On the cluster the old bge-m3 volume is mounted AT `/embeddings` and both folder variables point to it, so after this merges the pod still reads the old index with the bge-m3 encoder and stays healthy; the later cluster change removes the mount and switches the encoder in one commit. Until then the new index in the image is shadowed.
  - **Tests.** `tests/test_image.py` pins the Dockerfile text, the config keys and the manifest, and runs as a gate in `tests/gates.py` (so inside `validate-frontmatter`'s phase 1). No retrieval question set is added.
  - **Left alone on purpose.** `_meta/embeddings/projection.2d.json`, its `.gitignore` exception, the topic map and its gate; `src/build_embeddings.py` and its gate; torch and sentence-transformers in `requirements.txt` (#485).

### Changed
- 2026-12-24 — **Every rule is watched by its version number through the state's chapter lists, and the state's servers get far fewer requests (ADR 0006, amended; owner decision).**
  - **The watch.** Every Sunday `rules-watch.yml` reads 48 chapter lists, so each list is read once in four weeks. `_meta/oar-watch.tsv` is what the state lists; `_meta/oar-texts.tsv` is which version our text of a rule is from.
  - **Requests before.** The drift run asked for 6,950 rule pages on the 5th and the monthly report for the same pages on the 6th, three requests each, about 41,700 a month. The quarterly sweep asked once more, and the refresh after a Bulletin took three requests a rule.
  - **Requests now.** On a schedule: 48 lists a week and 15 requests for the five links the Monday check opens, 18 when one is asked a second time. By hand: one request for each division that is refreshed or taken in, however many of its rules changed, and each filing of a Bulletin only once.
  - **One reader** (`src/rules_site.py`) asks both of the state's servers: one request at a time, a rest after each, a cap for a sitting, and none after the first page that is not the site's own. Nothing else in the repository can ask them.
  - **Whole divisions.** `reingest_oar.py --run` and `ingest_oar.py --ingest` read by division, and the next run reads what a sitting could not reach; each day starts at another division.
  - **What a refresh will not write.** A filing that is not in force yet moves no text and no date. A History that would change a rule's status is refused by name. A rule printed without its text does not replace the text held.
  - **Discovery.** `catalog_oar.py --discover` reads only new chapters and those where the record lists a rule that the catalog lacks.
  - **The Bulletin.** `check_bulletin.py` keeps the filings it has read, and the worklist says which bulletin was read before it (`after`). The state's records server no longer puts the PDF into its viewer page (seen on 23 December 2026), so no filing could be read any more; the reader asks for the file itself. A filing that the server says it cannot make (HTTP 500, seen for one filing of November 2026) is recorded as unread and does not stop the month.
  - **Report and link check.** The monthly report reads the record and fetches nothing, and files one issue for each month, also when no newer Bulletin has been read. The Monday link check answers rule links from the record.
  - **What the watch does not see.** A text that changes under the same version number. The 15 rules of chapter 624, which the site has no list for. For a text whose version nobody noted ("not confirmed"), whether the rule had already changed before the first reading.
  - **What was known at the start.** The first record marks the rules where that could be told: by the version number, by the rule's own History, or by a filing of the Bulletins of September to December 2026. Of the rules those Bulletins changed that are in force now, 20 showed no sign in the lists: 19 are marked by hand from the filings and the last holds the right text. Reading those Bulletins, which is still to be done, covers the rest.
  - **The first record.** All 180 lists were read once on 24 and 25 December 2026. 1,150 rules in 304 divisions are known to be another version than our text. 193 rules are served here as in force although their chapter's list does not name them, and 211 listed rules have no document here; `python3 src/oar_watch.py` prints both lists.
  - **Beside it.** The watch's two files are written whole or not at all. `check_updates.py --due` never calls a group with nothing to hash (`oar`) due, and always one that nobody has filled in yet (its signal still begins with `TODO`).
  - **Removed.** The 6,959 entries of `_meta/sources/oar.yml` (the group stays, empty) and the group's schema fields `sample_cursor` and `seeded_from`; the monthly report's own fetching; `src/seed_oar_watch.py`, `src/oar_watch_coverage.py` and `src/mark_upstream_tracking.py`; the options `oar_current_version.py --sync-manifest`, `ingest_oar.py --skip-group` and `catalog_oar.py --redo`. Agents are no longer shown `upstream_tracking`; the line stays in the documents that have it.
- 2026-12-24 — **The weekly link check answers the rule links from the state's chapter listings: about 60 requests to the rules site every Monday instead of about 4,500 (owner decision).** On 2026-12-21 `src/check_source_urls.py` opened 1,057 rules at three requests each, four at a time, and lychee opened 438 more from `DRIFT.md` within a minute. The site's firewall has again been refusing some single rule pages since 2026-12-18.
  - **How.** `displayChapterRules.action` names every current rule of a chapter for one request. The check reads the listings of a quarter of the chapters each week, so every one of the 42,904 rule links is looked up once in 4 weeks instead of once in 34, and the 6,898 that the drift job hashes are now part of it. Chapters that a run could not read come first in the next one.
  - **What is checked less than before.** About 2,600 links are on no listing: repealed and renumbered rules, older versions, temporary rules that have run out, chapter 624. They were opened once in 34 weeks. Now 5 a week are opened as a sample, and one round through all of them takes years. A link that is listed is not opened, so a number that several of the site's records share (#439) no longer shows up here. It shows when the Bulletin next names the rule, because `reingest_oar.py` refuses the search page, or, for the 6,898 links that the drift job hashes too, as a change in `DRIFT.md`.
  - **Manners.** The new `src/rules_site.py` is the reader: one request at a time, after every answer a rest of 3 seconds or as long as the answer took, at most 100 requests and 20 minutes. The first page that is not the site's own (the firewall's refusal, its script check, the office's maintenance page; all HTTP 200) ends the run's reading, with no second try. After one request without an answer, or one error page or 404 of the site, the same address is asked once more a minute later. The next such sign ends the reading too, unless it is that address giving a wrong page again: then the address is wrong and the reading goes on.
  - **Its name.** At the rules site this check called itself `OregonAI-corpus-bot/0.1` until now. Now it sends `Mozilla/5.0 (compatible; OregonAI-CivicCorpus/<version>; +<this repository>)`, the name of the toolkit's fetcher since 2026-11-11 (corpus-toolkit ADR-0019). It was not chosen because of the refusals. The drift job reads the same site as `corpus-toolkit-change-detector`.
  - **Verdicts.** If the reading ended before every listing was read, the rules site is "could not check": a warning the first Monday, a red run the second in a row (#462), never a dead link. A refusal of the sample alone stays a warning. A rule link that ends on the search page still fails, and so does a listing address that opens another chapter or gives a wrong page twice (could not check, if the reading ends before the site has given another page as it should).
  - lychee no longer opens the rules site at all (`exclude-urls`). `--check` fails if it would again, if a week needs more listings than one run reads, if a chapter with rule documents has no listing address in the catalog, or if an address at the rules site is not recognised as a rule link. The 34-week rotation by hash is gone.
- 2026-12-11 — **`check-links` `source-urls`: a URL "could not check" in two consecutive weekly runs fails (#462); the weekly job is wired.** `src/check_source_urls.py` gains `--previous-record` and `--record-out` and a pure `evaluate_escalation(previous, results, date)`. Only `throttled` results (timeout, refused/reset, 5xx, 429 after the retries) are recorded; `blocked` (KNOWN_BLOCKED, empty today) and `not-checked` (deadline) never escalate. A URL not checked this run, or recovered, is dropped from the record. A missing or corrupt record is "no previous run" with a `::notice`. Real dead links still fail at once. The bulk OARD URLs are visited once per 34 weeks, so only URLs checked every run (the small hosts) can escalate. **The weekly job carries the record as an artifact, not a cache.** The scheduled `source-urls` job runs `src/fetch_previous_record.sh` (only `gh` and the default token; the job gains `actions: read`), which downloads the `source-urls-record` artifact of the newest earlier scheduled run on main, and only that run (if it left no record, because it timed out, crashed or its artifact expired, that is "no previous run"; an older record is never used, so "two runs in a row" means two consecutive runs); passes `--previous-record` and `--record-out` (paths in `RUNNER_TEMP`, outside the checkout); and uploads this run's record with `actions/upload-artifact@v7` under `if: always()`, so a run that failed on the escalation still records. Restore and upload are limited to `github.event_name == 'schedule'`: a pull request never triggers this workflow, and a manual dispatch checks without reading or writing the record. `--check` reads the workflow and fails if the flags, the restore-before-check, the `if: always()` upload or the schedule-only conditions go (each rule proved able to fail in `--selftest`); the shell's logic is selftested with a fake `gh`. **Why not `actions/cache`** (GitHub's documentation as recalled, not testable here): a cache entry is evicted after 7 days without access and is scoped by branch, and a Monday-to-Monday job sits right at that limit. Measured with `gh run list`: the three scheduled runs on main so far started 2026-11-23 21:30, 11-30 22:41 and 12-07 22:59 UTC (the cron says Monday 09:17), so the gaps were 7 days 1h11m and 7 days 0h18m, past 7 days, and a cache saved at the end of one run would usually have expired before the next began; an artifact keeps 90 days by default (a repository can set a shorter retention). If a record is missing anyway (first run, expired artifact), the code treats it as "no previous run" with a `::notice`. Not tested here, only on the first scheduled run: the `actions/upload-artifact@v7` pin and that `gh run download` finds the artifact with the default token. `--selftest` covers first run, once, twice, recovered, removed, corrupt record and differing reasons. `--check` also pins the hand-off between the workflow and `src/fetch_previous_record.sh`: the upload's artifact name equals the one the script downloads, the upload path is the `--record-out` file, `--previous-record` is `record.json` in the script's output folder, and the upload sets `if-no-files-found: ignore` (both `--flag path` and `--flag=path` spellings are read); the script's selftest asserts the `gh` calls carry `-n <name>` and `--status completed`.

### Source-Updated
- 2026-12-27 — **The rules are up to date with the state's lists of 24 to 27 December 2026, and the Bulletins of September to December are read (owner's order).** No rule in force is known any more to be older than the version the state lists. For 32,381 rules nobody noted which version our text is ("not confirmed"). 6,545 such rules stood on the pages read now, and 4 of them had other words in force.
  - **Texts.** All 8,035 rules on 370 division pages were read again between 24 and 27 December, with at most 100 requests in a sitting. The text of 1,360 was replaced: 1,074 read differently now, 284 have only another History, and 2 are word for word as before. 126 have another title. An independent comparison of all these rules with their page, letter by letter, found no difference but a space inside 241 words (as in #450). For 1,226 of the rules the text in force was filed in one of the four Bulletins; all but the five of OBDD 22-2026 (below) say letter for letter what was filed.
  - **Bulletins.** September 2026 (`bulltnRsn` 1781), October (1801), November (1821) and December (1841): 387 filings, 385 of them read. 138 rules held here are repealed by them, and 12 more are suspended. 436-100-0001, 436-100-0002, 858-010-0002, 858-020-0115 and 858-020-0116 are repealed from 1 January 2027 on, and in force until then. DMAP 43-2026 and DFW 113-2026 were read, but their action lines do not say what is in force: 410-141-3545 and 635-016-0520 stay `current`, with the text that the state's page prints. The second names DFW 113-2026, which ends on 31 December. The weekly watch will not notice that, because the state's version number stays the same, so a person has to read its page again after New Year. Not read: DFW 106-2026 and the minor correction WRD 68-2026 (the state's server cannot make their PDFs). The state's pages name the first at 635-041-0075 and the second at 690-077-0075, and both texts were taken from there.
  - **What the state's lists say.** Every rule served as in force is on its chapter's list except 61. 36 of them are temporary rules whose last day has passed (17 in 309-073, 9 in 123-100, 7 in 699-020, 123-662-2100, 165-016-9901, 736-149-0020). They are still served as in force, although their own History gives that day: whether an ended temporary rule is to be marked as out of force has not been decided yet. The other 25 (19 in 855-143, 3 in 166-400, 3 in 715-010) wait for the January Bulletin: December filings that it will carry have probably repealed most of them. A list alone changes no status here (ADR 0006).
  - **Five rules are further from the law now than before, because the state's own page is**: 123-650-4100, 123-674-0200, 123-674-1200, 123-674-2500 and 123-674-6400. The page prints OBDD 22-2026 (24 November) at the head of the History and above it a text from before the temporary OBDD 10-2026, not the text that was filed; 123-674-1200 lacks its exception (e) there. The other 30 rules of the filing agree with it letter for letter. The weekly watch names a rule as changed once the state lists a new version of it. A correction under the same version number it does not see, so a person has to look at these five again. A sixth rule was like that before: 123-011-0035 names OBDD 8-2024 of 6 May 2024, which says that eligibility "shall be for a period up to 12 months". The page, and so our text, still says "shall last 12 months".
  - **839-025-0200 stands twice on its page**: an older version with a highest public works fee of $7,500, and the one in force since 12 August 2026 (BLI 8-2026) with $12,500. `reingest_oar.py` does not choose between two texts under one number and notes that on the rule's catalog row. The document has the text in force, letter for letter what was filed.
  - **The 21 rules put back in force on 24 December** are all on the state's lists.

### Verified
- 2026-12-03 — **Agency registry names flagged in #466 (DAS 588, 260, 258, 404), re-derived from the 2025 ORS held in this corpus: all five current names already resolve; no registry row changed.** Each name was read from the section's own `## Full text`, never from a bill. ORS 326.430(1)(a) (`ors-326.430`): "The Department of Early Learning and Care is established."; ORS 476.020(1) (`ors-476.020`): "The Department of the State Fire Marshal is established."; ORS 401.052(1) (`ors-401.052`): "The Oregon Department of Emergency Management is established."; ORS 151.213(1) (`ors-151.213`): "The Oregon Public Defense Commission is established in the executive branch of state government." All four are 2025 Edition documents. The sections' history lines give session-law citations only (for example `2021 c.539 §2`, `2023 c.554 §3`, `2023 c.281 §§2,77,100`), not effective dates, and no mirrored ORS section prints the old names (Early Learning Division, Office of State Fire Marshal, Office of Emergency Management, Public Defense Services Commission: 0 sections), so the corpus's statute text establishes the current names but cannot show that each is the same body as the registry row. The rows therefore keep their OAR-chapter name (`unverified-oar-title`, 404 aside) and carry the current name as an alias, as #455 left them; no effective date is recorded, because none is in the corpus. `link_budget_codes.py --selftest` gains a proof that the five strings (the four names and "State Fire Marshal") resolve through `catalog_agencies.resolve`; it fails when an alias is removed. Open for the owner: whether to promote `name` for 404 (ORS 151.213 is already its enabling authority; #455 question 3) and whether to add a "was part of, now separate" relation kind for 588, 260 and 258 (#455 question 10), without which promoting them would derive an `administered_by` relation the statute ends.

### Fixed
- 2026-12-27 — **Seven rules in force had lost words of the law, because a `<` was taken for the start of a tag.** Where the state prints `<60 mm` without writing the sign as `&lt;`, everything up to the next `>` was missing: 76 words about leakage radiation in 333-123-0025, 30 in 635-410-0030, whose survival rates were wrong without them, 23 in 333-123-0030, 14 in 160-010-0011 and 6 in 330-070-0076. 603-052-1206 and 603-052-1211 had lost an address that stands in angle brackets; the second says where to send an application. 690-051-0240 had lost three signs. `html_to_text.py` now takes a `<` for the start of a tag only where a tag's name, `/`, `!` or `?` follows. The eight are cut anew from the pages kept here, without a request; no other stored page reads differently. A new comparison of all 43,115 rules with the page kept for each, letter by letter, finds no other lost word.
- 2026-12-27 — **165-016-9901 has its text again.** The rule was a temporary one and ended on 30 August. The update of 10 September (#392) then replaced its text by the state's page "Rule with number 165-016-9901 not found", and took its authority, its statutes and its links with it. The text taken on 28 August is back from this repository's history. No other rule document holds such a page.
- 2026-12-27 — **A rule's date, version and status come from the filing that is in force, not from the first one its History prints (ADR 0006, amended).** The state prints a filing from the day it is made, sometimes months before it takes effect, and leaves a temporary one there after it has ended.
  - **Effect on what was held.** 465 dates (187 documents had none, most of them because the state sometimes writes `ef` without its period), 475 version lines, 13 statuses, and 25 titles that still were those of an earlier text.
    - Repealed → current: 141-085-0745, whose repeal takes effect on 3 May 2027; 603-024-0584, 735-162-0000, 735-162-0020, 735-162-0050 and 740-100-0200, below whose own History the state prints that of an older, repealed rule of the same number; 461-125-0830, of which only a temporary version was repealed.
    - Current → repealed: 411-340-0135, 437-081-0879, 437-081-0985, 437-081-2305 and 635-004-0420, where `Repealed by` stands in front of the filing's number; 851-047-0040, whose repeal of 2023 the state prints below an older filing.
  - **A suspension that ends by itself is lifted.** The Bulletin's row and the catalog row say until when (`through`, `legal_status_through`; 27 rules, the first on 8 January 2027), REVIEW.md names the day, and `legal_status.py --mark` takes the mark back once a Bulletin is read after it. Such a mark used to stay for good. A suspension has no text of its own: once it has ended, the document names the filing before it.
  - **`enrich_oar.py --check`** accepts what a document's own History said on any day since its text was taken, so it no longer turns red because a day has passed. It now compares the version line of every document whose History names a filing with its year.
  - **`reingest_oar.py --run`** stores a filing that is still ahead, takes over the page's title, and does not ask again for a text that was compared after the Bulletin came out.
  - **`check_bulletin.py`** writes on a repeal or suspension the day it takes effect (`effective`). `legal_status.py --mark` leaves a rule alone whose day is still ahead, and `enrich_oar.py` acts on that day from the rule's own History. Where the rule is out of force already, a repeal or a further suspension is marked at once.
  - **A repeal or suspension of a rule that the catalog holds under another number** (484 rows name one in `served_as`) is marked. Before, `--mark` found no such rule and wrote nothing at all, for any rule of that month. None of the Bulletins read so far had such a case.
  - **Eight documents still carry another filing's name or date**, because the entries that count print no year of four digits in their number: 274-020-0305, 274-020-0350, 335-010-0070, 603-024-0584, 603-051-0485, 603-051-0515, 603-051-0590 and 635-002-0035.
  - **`build_governor_priorities_data.py --check`** judges its file by the year it was made in. It would have turned red on 1 January with nothing changed.
- 2026-12-27 — **`check_bulletin.py` reads a filing that the Bulletin links at the rules site itself.** One row of the 387 has such a link (`viewReceiptPDF.action`): OBP 4-2026, which amends 19 rules of chapter 858, renumbers 19, adopts 14 and repeals 3, all from 1 January 2027 on. The state's pages do not announce the 19 new numbers, so the old ones stay `current` here until a person marks them. The reader knew only the link to the records server and left that filing out, named as unread.
- 2026-12-27 — **A section of the federal code is no longer taken for an Oregon statute.** `link_graph.py` read the number in "42 CFR 431.220" as ORS 431.220, so the rule was listed as implementing that statute. Nine such links are gone or do not come to be; the texts read now would have added four of them: 461-025-0310 and 461-025-0311 (ORS 431.220 and 431.230), 461-135-0010 (435.120), 461-135-0700 (416.310), 461-145-0435 (825.125), and two policies of the Oregon Health Authority's review board (46.405 and 312.110). A tenth is gone from the authority's policy on research misconduct, which writes "pursuant to § 93.310" and means 42 CFR 93, not ORS 93.310.
- 2026-12-27 — **The skill `check-updates` names every command that a change of the rules needs.** The marks and stamps now come before the graph, which holds every status. Six commands were missing, and a pull request made without them fails its checks: `detect_mechanical.py --write`, `build_conflict_coverage.py`, `scan_external_citations.py`, `scan_ors_citations.py`, `corpus-generate-status` and `stated_census.py --check`.
- 2026-12-24 — **A Bulletin line about a rule's temporary version is no longer read as a repeal or suspension of the
  rule, and 21 rules marked out of force since August are `current` again.** `REPEAL: Temporary 839-025-0200 from BLI
  7-2026` ends the temporary version that filing BLI 7-2026 made; what happened to the rule is on the same filing's
  other line for it (`AMEND: 839-025-0200`). `check_bulletin.py` took both as actions on the rule.
  - **The reader** skips such a line. Where a filing leaves open what is in force, the rule gets no row and the filing
    goes to `unread_filings` with the rule's number (`effect-unclear`): only the temporary version is named, or the rule
    and its temporary version are both suspended, or one filing both changes the rule and takes it out of force, or a
    repeal or suspension says more than the rule's number, in words the reader does not know. The monthly report, the hash
    watch and `reingest_oar.py` treat such a rule as named by the Bulletin. A filing with no action line goes to
    `unread_filings` too (`filing-no-actions`).
  - **Measured** on 293 of the 387 filings of the September to December bulletins (not read: 92 minor corrections, DFW
    106-2026, OBP 4-2026). The old reader takes a rule out of force in 486 rows, the new one in 159. For 325 of the
    others the same filing adopted or amended the rule. The last two are unread now: DMAP 43-2026 (410-141-3545), which
    says that the permanent text is back, and DFW 113-2026 (635-016-0520), which says that a restriction is lifted.
  - **Repealed → current**: 170-002-0147, 291-082-0105, 291-082-0110, 291-104-0111, 291-104-0125, 410-141-3830,
    461-145-0455, 461-170-0011, 875-010-0031. **Superseded → current**: 250-020-0161, 309-035-0158, 411-057-0100,
    411-057-0110, 411-057-0140, 411-057-0160, 411-057-0165, 411-057-0170, 635-004-0275, 635-004-0585, 635-016-0500,
    635-041-0076.
  - **How they were found.** The August filings could not be read again: since 2026-12-23 the rules site answers the
    machine this was done on with a block page. For fifteen, an adoption or amendment stood beside the repeal or
    suspension in the same month, which happens in none of those 159 rows. The six in 411-057 carry the History line
    `APD 18-2026, temporary suspends temporary APD 13-2026`. (That version was all there was of 411-057-0165; APD 22-2026
    put the rule back on 11 August.) A script took the 21 rows out of `_meta/bulletin-worklist.yml` and listed APD 18-2026
    as unread; reading August again (bulltnRsn 1761) has to confirm it.
  - **The 83 marks that stay were each checked.** For all 25 suspensions the state's saved page says `not currently in
    effect`, for 16 repeals it names the repeal, and the other 42 repealed rules are gone from the division lists of
    oregon.public.law, which do have every rule August adopted or amended in those divisions.
  - **Their text is a separate matter.** The refresh of August passed over marked rules. For the fifteen it should have
    refreshed, the catalog row now says so (`reingest_refused: not_fetched`, a reason accepted for this bulletin only).
    `reingest_oar.py` and its `--run` name them, and `--run` fetches them, whichever bulletin the worklist holds by
    then, unless they are out of force. Six of them already hold what August filed: 170-002-0147, 309-035-0158,
    461-145-0455, 461-170-0011, 635-016-0500, 635-041-0076.
  - **`reingest_oar.py --run`** treats a page that is not the rules site's own as a source it could not read. It used to
    record the block page as `not_served`, which says that the state has no such rule.
  - **`legal_status.py --mark`** now also takes back a mark that names this worklist's bulletin and that the bulletin does
    not file. A filing that names the rules it leaves open holds back the marks on those; any other unread filing holds
    back all of them. The command lists what it took back and what it had to leave. It removes a mark; it does not restore
    one that an earlier bulletin had set.
  - **A History that starts `X, temporary suspends temporary Y`** is no longer recorded as a suspension of the rule
    (`suspended_by`), unless Y is what adopted the rule.
- 2026-12-11 — **The last two search-page documents (#439) are resolved with a versioned id, `oar-<number>-v<ruleVrsnRsn>`: 581-023-0006 keeps its plain id on the current record and the older record becomes its own document; 165-020-0125 has no plain document and its seven rules are each their own.** `results_page_documents.py` now finds zero search-page documents. Owner decision 2026-12-11 accepted the id scheme PR #442 proposed. No existing id changed except that the plain `oar-165-020-0125` (a search page, never a rule) is retired; every other id a citation names resolves as before. THREE SUPERVISOR RULINGS, each reversible, are put to the owner in the PR body: (1) 581-023-0006's current record is rsn 276369; (2) rsn 25321 is mirrored and its status is derived by the corrected classifier; (3) the plain id `oar-165-020-0125` is retired, with no pointer document.
  - **The id scheme** (`src/oar_ids.py`, the one place that reads or writes it): the plain id `oar-<number>` is the cited one (ADR 0006) and never moves where a rule holds it; every other OARD record under one number is `oar-<number>-v<rsn>`, where the rsn is OARD's own record id, so the suffix is derived from the source and two records cannot collide. A versioned document must pin the record its id names; it must have its plain id unless its number is catalogued `not_sliceable`; the documents on disk are exactly the `versions` its catalog row lists; no record is mirrored twice (`oar_ids.py --check`, gated; the selftest is `src/oar_ids_selftest.py`). Every reader that sliced a rule number out of a file name or a manifest id (`legal_status.rule_number`, `repo_lib.snapshot_slice`, `repo_lib.oar_rule_path`, `oar_current_version`, `check_bulletin.held_rules`, `backfill_oar_titles`, `seed_oar_watch`, `oar_watch_coverage`, `results_page_documents`) goes through `oar_ids`, and the pinned-record regex is defined once there. Citations: `OAR <number>` resolves to the plain id where there is one and the answer names the other records; where there is none it resolves to nothing and names every record, as the Oregon Constitution's ambiguous numeral does; `OAR <number>-v<rsn>` resolves to that record.
  - **`581-023-0006`** (rsn 260963 and 276369, the same rule; the two pages differ only by subsection (4)(c), which suspends (4)(b) for the 2019-20 and 2020-21 school years). The plain id mirrors 276369; `oar-581-023-0006-v260963` mirrors 260963 with status `superseded`, and the plain document lists it under `relationships.supersedes`. RULING 1: 276369 is the current record. THE BASIS IS INFERENCE FROM THE TEXT AND THE HISTORY, not anything OARD marks: OARD's chapter listing links both records and neither page flags one as current. Both pages print the same History (newest action ODE 3-2021, amend filed 01/28/2021), so no History action is later than either. Subsection (4)(c) is a 2020-era suspension naming 2019-20 and 2020-21, so a record without it is either text from before 2020 or text after (4)(c) was removed; a removal would need a later History action, and there is none. So 276369, which has (4)(c), is the text the History ends at. The record number is NOT part of the basis: record numbers are not chronological (re-measured 2026-12-11 over the 47 pinned records that carry an effective date: 137 pairs out of date order, because rsn below about 230000 follows chapter order, not date; even among the 19 records above 230000 there are 5, for example 292992 effective 2022-08-17 numbered above 291164 effective 2022-12-23, and 336790 effective 2026-06-18 numbered below 333874 and 335876, effective 2026-07-06). The owner should confirm this one reading. Because both pages print one History, 260963's own effective date is not printed: its `effective_date` is `null` and its `source_version` says the page prints the newer record's History (the History's newest action is the newer text's, not this one's).
  - **`165-020-0125`** (12 entries on the results page = 7 different special-district rules, each listed twice as plain and "Text in ORMS" twin entries except Unity and Northern Wasco). Each rule is mirrored from its own `viewSingleRule` page, taking the twin OARD's chapter listing links, as #442 did: `-v25304` Ukiah, `-v25305` Unity, `-v25309` Rajneeshpuram, `-v25312` Lake Creek, `-v25315` Moro, `-v25319` Wallowa Lake, `-v25321` Northern Wasco. Each History carries `Sunset on 09-28-2017` in the rule's own record, so the status code derives `repealed` (`repeal_basis: "sunset 2017-09-28 (History)"`). RULING 2: Northern Wasco's History is `Sunset on 09-28-2017 [SD 1-1986, f. & ef. 1-13-86 thru 6-30-89]`; the classifier first read that bracket as a predecessor's record, but the bracket is the record's own 1986 filing and names no renumbering, and it is the only record of its rule. `legal_status.sunset_records()` now counts a `predecessor-bracket` only when the bracket says `Renumber`; all 26 brackets in the corpus (measured) do, and `sunset_records` and the derived sunset over every rule are identical before and after, so no existing status changes. RULING 3: the plain id is retired. It never held a rule's text, nothing cites it (no corpus document names it; no edge in the graph), so, following the Oregon Constitution precedent (`citation_schemes`: an ambiguous numeral resolves to nothing and names the alternatives), a citation to OAR 165-020-0125 resolves to nothing and names the seven records. A pointer document was rejected: a `stub` content_mode means "exists but is not public" in the toolkit and would say something false, and it would have had to carry a status for a rule that is not one. The catalog row stays (no path drops a row, #276) as `not_sliceable` with no path and its `versions`.
  - **`ingest_oar.py`**: `--ingest-record NUMBER=RSN [--superseded]` writes `oar-NUMBER-vRSN` (never overwrites, fetches only that record's page, refuses a results page or another number), records it on the number's catalog row (`versions`) and in the drift manifest; `--share-number NUMBER` retires the plain-id document of a number several rules share (refuses a real rule, a number with no versions, and a plain id another document names). `--ingest-version` now also registers the document it writes in the drift manifest. `legal_status.resolve(older_record=True)`: an older record whose own History is not a repeal is `superseded`; CONTEXT.md now defines this second meaning.
- 2026-12-11 — **A sunset counts only when it is in the rule's own record; no status changes (#444, operator directive 2026-10-08, narrowed by the owner 2026-12-11).** The first build of this change repealed 33 rules whose History prints a passed sunset (PR #476, since rebuilt). The evidence showed the sunset is the predecessor number's in all 33 or not placed by the text, so the owner narrowed the directive: **a passed sunset in the rule's OWN record means not active, unless a later permanent `adopt filed` action in that record put the rule back in force; a sunset in a predecessor number's record does not make the present rule inactive.** The Bulletin still wins (`resolve()` returns its status unchanged). No document changes: every one of the 52 rules that print `Sunset on` keeps the status main holds (19 `repealed`, 33 `current`), and the 33's files are byte-identical to main.
  - **How the corpus marks a predecessor's record** (found in the 52 Histories, never from a rule number; `legal_status.sunset_records()`): (1) `predecessor-bracket`, the sunset is IMMEDIATELY followed by `[` (one further down does not count): the old record is printed in brackets, ending `Renumbered to 436-060-0018 by ...` (436-060-0018, 411-033-0020) or `Renumbered by LCB 3-1999 ...` (the 24 808-002 rules, the old number 808-002-0010 renumbered out); (2) `predecessor-tail`, a `Renumbered from` precedes the sunset and what follows it is at least two actions that are the ordered suffix of the actions printed above it: the History of the old document, printed again (the six 808-009 rules; the tail is word for word the whole History of oar-808-005-0010 or oar-808-001-0035, both `repealed`); (3) `undecided`, a `Renumbered from` precedes the sunset but the text after it is neither; (4) otherwise `own`.
  - **All 52, classified.**

    | Class | Count | Rules | Status (unchanged) |
    |---|---|---|---|
    | own record | 19 | 165-014-0090, 333-015-0090, 409-015-0022, 624-001-0000, 624-010-0000/0010/0020/0030/0040/0050/0060, 624-030-0010/0020/0030/0040, 660-001-0105, 808-001-0035, 808-005-0010, 836-010-0014 | `repealed` (all 19; the sunset is the History's first or last word, or in a one-record History; none carries an `adopt filed`) |
    | predecessor, bracketed record | 26 | 411-033-0020, 436-060-0018, 808-002-0120/0140/0160/0200/0240/0280/0300/0320/0340/0360/0420/0440/0480/0500/0520/0560/0580/0620/0680/0760/0780/0800/0820/0880 | `current` |
    | predecessor, History of a separate document | 6 | 808-009-0090/0300/0320/0335/0340/0420 | `current` |
    | undecided | 1 | 150-309-0260 | `current` (listed in REVIEW.md) |

  - **The 33 rules the first build repealed return to exactly what main holds** (`status`, no `repeal_basis`, `implements` edges, the statutes' `implemented_by`, generated views); `git diff origin/main -- rules statutes _meta viz` is empty for them. 436-060-0018 carries amendments effective through 2026-01-01 (WCD 5-2025) and 808-002-0280 through 2024-08-09, which a present-day rule would; they are not a reason either way under the narrowed rule.
  - **Undecided: 150-309-0260 (supervisor's ruling, reversible by the owner).** Verbatim: `REV 41-2024, minor correction filed 06/25/2024, effective 06/25/2024 Renumbered from 150-309.360, REV 26-2016, f. 8-12-16, cert. ef. 9-1-16 RD 9-1997, f. & cert. ef. 12-31-97 RD 8-1991, f. 12-30-91, cert. ef. 12-31-91 Sunset on 09-28-2017 Reverted to Sunset on 09-28-2017 TC 3-1980(Temp), f. & cert. ef. 5-20-80 150-310(Note)`. The sunset follows the pre-2016 actions printed after `Renumbered from 150-309.360` (so by position it is not the leading record's), but there is no bracket and no repeat of an old document (`TC 3-1980(Temp)` is printed nowhere above it), and the sibling oar-150-309-0250, renumbered the same way (`Renumbered from 150-309.200-(C), REV 26-2016`), prints no sunset. The History does not say whose sunset it is, so it is not counted, the rule stays `current`, and REVIEW.md lists it ("Rules whose sunset the History does not place"). No Bulletin notice names it.
  - **Rules repealed by sunset earlier (#443, 19):** all `own`; none moves back to `current`. Nothing is listed under this item.
  - **Code.** `legal_status.history_force()` counts `own` sunsets only (the latest passed one governs); the `adopt filed` exception is unchanged and `restored` is in memory only. `review_queue.py` lists `undecided` rules. Selftest fixtures are labelled verbatim, cut, spliced or constructed beside each case; they cover a predecessor-record sunset (bracketed, `Renumbered by`, repeated document, undecided) not repealing, an own-record sunset (including a one-record History with the sunset in the middle, and a constructed own sunset behind plain amendments) repealing, and re-adoption lifting it, plus constructed cases that an own sunset printed before a later bracket stays own and that one repeated (or reordered) action after a sunset is not a predecessor's tail; five mutants (every sunset treated as own; no sunset operative; a `[` anywhere after the sunset; the tail test as a subset; the tail with one id) each fail cases in the `legal_status.py` and `enrich_oar.py` selftests.
  - **Consumers checked.** Nothing about status changes, so no consumer moves: graph edges, `implemented_by`, agency graph, freshness and policy-age data, `llms.txt` counts and `CONTEXT.md` census figures (40,752 current / 37 superseded / 2,108 repealed) are exactly what main has. The lapsed suspension fields on `309-035-0275`, `735-063-0265`, `735-063-0268` are a calendar change `enrich_oar.py` would clear and are not part of #444.

- 2026-12-05 — **`ingest_oar.py --selftest` no longer makes a live request to secure.sos.state.or.us, and fails if it ever does again.** The gate timed out after 120 s on main's scheduled run and on a pin PR (2026-12-05) and died on "Connection reset by peer" on 2026-12-04; when the site answers it takes about 0.5 s. The #338 fixture (`_renumbered_out_exists_stamps_path`) stubbed the module global `fetch`, but `cmd_ingest` has called `fetch_page` since #442, so the fixture fetched rule 125-800-0005 for real on every run. It now stubs `fetch_page` with a result of the same shape (`body`, `url`) and still goes red when the #338 regression is put back. The selftest also blocks and counts socket connects and DNS lookups for its whole run and fails with its own line if any are tried. Run with all connects blocked, the other 51 `--selftest` gates in `tests/gates.py` make no connection except `check_source_urls.py`, whose loopback server is documented as its offline check.

- 2026-12-02 — **`check-links` `source-urls`: an OARD fetch that fails on the search-page hop is "could not check", not a soft-404.** The weekly job stayed red after #461: 9, 80 and 59 FAILs on 2026-11-16, 11-23 and 11-30. The 50 failures each of the last two logs lists share no URL, and every one reads `soft-404: redirected to …ruleSearchResults.action…, then URLError` (timed out or connection refused). `src/check_source_urls.py` took a redirect to `ruleSearchResults.action` anywhere in the chain as proof the rule is gone. It is not: every rule number, live or not, is first sent there. Measured 2026-12-02: `150-311-0710`, `812-030-0300` and `836-071-0148` each go `view.action` → `ruleSearchResults.action` → `viewSingleRule.action` (200), while `999-999-9999` stops on `ruleSearchResults.action` (200). Only the final URL is evidence now; a fault on the hop is retried like any other and, if it does not clear, is a warning under the 2026-11-18 rule. A rule that ends on the search page still fails. The selftest gains a live rule that hops through the search page, and its two "hop then 503 / refused" cases now expect could-not-check.

### Changed
- 2026-11-18 — **`check-links` `source-urls`: a fetch that cannot be completed is "could not check" (a warning), not a dead link (owner decision).** The job failed weekly from 2026-10-19 (4 of the last 5 runs; 5, 19, 1, 9 FAILs) on different URLs each week (`secure.sos.state.or.us/oard` `timed out` / `Connection refused`, once 18 `www.oregon.gov` EO PDFs `HTTP 503`); all 16 OARD URLs re-fetched on 2026-11-18 answer 302 to the rule. `src/check_source_urls.py` now treats a timeout, refused/reset connection or 5xx on the last attempt (after the retries), a 429, a recorded-blocked host and a URL the deadline did not reach as "could not check": listed, one `::warning title=source-urls could not check::` annotation each (first 20, then a count; one line, GitHub-escaped `%`/CR/LF), exit 0 when nothing really failed (was exit 2). 404/410, DNS, TLS, 403 and soft-404 still fail (exit 1). `--selftest` covers it.
- 2026-10-31 — **Agency registry re-validated against Oregon statute, with an agent's word-for-word quote-check counted as the review the registry's labels require** (operator decision 2026-10-30; ADR 0003 and ADR 0004 each gain a dated Amendment beside their unedited text). Every value comes from this corpus's own ORS or Constitution mirror, or from another corpus document for an acronym. Names and authorities are written by `link_enabling_authority.py --apply`, aliases and the new rows by `link_budget_codes.py`, relation kinds by `derive_relation_kinds.py`; the curated placements, the OPDS revert and the nulled chapters are hand edits that the gates then check, and no generated file is edited by hand.
  - **The rule.** `name_basis: enabling-authority`, `enabling_authority`, a reviewed absence and a `source: statute` placement may rest on a quotation taken from the mirror and re-matched word for word on every `--check`, inside the section's own `## Full text` (the mirror's banner, `At a glance` line and provenance block are not the section; a constitutional quotation is held to its section, not its article). One matcher does it for both tables (`repo_lib.quote_in_full_text`). Who reviewed a row stays distinguishable and no registry field is added: `link_enabling_authority.py` keeps a human table and an agent table for each fact, and `--check` counts them apart (authorities 56 agent quote-checked / 125 human-reviewed before the decision, of which 111 also carry a quotation as additional evidence; names 167 / 6). A row in an agent table, or in neither, with no quotation fails. Six rows added with PR #452 were read by the agent that added them and are not yet confirmed by the maintainer, as their comment says; they sit in the human table with that caveat.
  - **What changed in the registry (197 rows -> 231).** 34 bodies a statute creates that the registry lacked, each admitted by its enabling authority (chapterless, `absent_from_index_as_of` dated from the recorded 2026-09-12 observation, `source_url` null); 133 statutory names on existing rows, 73 of which replace the OAR chapter title (name census 6 -> 173 `enabling-authority`); 22 enabling authorities on existing rows (the State Land Board's is `Or. Const. Art. VIII, sec. 5`, the section that created it, not ORS 273.031 which carries it out); 23 `source: statute` placements, each with the sentence that states it in `QUOTE_CHECKS` (the gate requires it to name the relation's target as the parent: a placement retargeted to another body now fails); 80 acronym aliases and 76 former OAR titles kept as aliases (aliases 19 -> 170).
  - **Declined, and why.** The Office of Public Defense Services keeps its OAR title (ORS 151.213 creates the Oregon Public Defense Commission, not the Office; the Lottery, the State Library and PERS were declined for the same reason). The Oregon Hemp Commission's placement under the Department of Agriculture is `source: registry`, not `statute`: no mirrored section states it (ORS 571.404 gives the department duties over the commission and 571.406 has the Director appoint its members). Bodies for which no creating section was found keep no `enabling_authority` key and are recorded in `LOOKED_AT` (17, each with the reason), so `--check` no longer reports them as "not looked at yet". The State Fire Marshal, Early Learning and Emergency Management are established as standalone departments by statute while the index still files them under their old parents; recording that as their authority would derive `administered_by` against the attachment the statute ended, so it is not recorded.
  - **Acronyms.** One rule: no corpus document may pair the acronym with a body other than the one the alias names, in the registry or not. ODA, DOE, OSAC, ORC (OYA Research Committee), OST (Oregon Ocean Science Trust), DOJ (United States Department of Justice) and DHS (Department of Homeland Security) are recorded for no body (`SHARED_ACRONYMS`, each with two documents, re-matched on every `--check`; `link_budget_codes.py --collisions` rescans the corpus). An acronym is any single token with two or more capitals, so a dotted or hyphenated one needs its quotation too.
  - **Consequence for consumers that join on `name`.** 73 names changed. Every replaced OAR title is kept as an alias (written by `link_budget_codes.py` from the row's own `oar_name`, so a consumer that reads `name` and `aliases` and not `oar_name` keeps resolving the string the rules index prints; the straight-apostrophe titles of the four names that now print the typographic apostrophe included), and `oar_name` is unchanged. An alias equal to the row's own name is refused.
  - **`parent_chapter`.** The eight Health Licensing Office boards hold two placements (the index files them under the Oregon Health Authority, a statute under the Office), and one chapter cannot state both, so it is null; `--refresh` and its simulation now null it too (`keep_parent_chapter_null_where_sources_disagree`, proved at both call sites by running the refresh against a stubbed network). A body the index does not carry has no scraped chapter, so nine rows that had one typed in by hand are null and `parent-agrees` lets the null stand there.
  - **Derived views keep their totals.** Two placements that form a chain (board -> Health Licensing Office -> Oregon Health Authority) are not a disagreement and the board stays in the Authority's totals; a `statute` placement with no other source beside it (a department under the commission that governs it) is recorded and not climbed, so the policy-gap view still credits the department (97 agencies; Authority 5,346 rules; Environmental Quality 2,146 rules and 52 policies) until the owner decides. The authority graph is unchanged (175 agencies, 15 coloured departments) except that the eight boards' `parent` is the Office.
  - **Gates added** (each proved able to fail by `--selftest`, or by a planted violation in a throwaway copy): `quote-in-the-cited-text` on `## Full text` only; `statutory-name-in-a-quote` for every name not a human's; `agent-review-has-a-quote`; `review-record-is-one-kind`; `statute-placement-has-a-quote` naming the parent; `looked-at-is-unrecorded`; `note-numbers-current` now also holds the note's absent-from-index count and chapter list (an earlier commit message said it did; it held only the chapterless count); alias evidence for dotted and hyphenated acronyms, shared acronyms, aliases against the table in both directions.
  - Gates re-run on the committed tree: `catalog_agencies.py --check` and `--selftest`, `link_enabling_authority.py --check` and `--selftest`, `link_budget_codes.py --check` and `--selftest`, `derive_relation_kinds.py --check` and `--selftest`, `pytest -n auto -m check`, `pytest -n auto` (the failures that were already present at b99d23b910 are unchanged).

### Fixed
- 2026-11-12 — **ORS section text trimmed to its own section (#446, #449).** 8,774 `statutes/ors-*.md` documents no longer carry the repealed-section stubs and the chapter page's closing rule that followed them, nor (547 of them) the parenthesised subheading of the group that followed; documents carrying a stub 8,435 -> 23, ending in the closing rule 525 -> 6 (5 are a different, kept, seventy-eight underscore rule). 23 documents whose overrun holds Legislative Counsel notes found nowhere else are held untrimmed (`_meta/ors-section-bounds-held.txt`); details and method in `statutes/CHANGELOG.md`. New gate `check_ors_section_bounds.py`.
- 2026-10-07 — **Pinned OAR documents resolve their current version through OARD's chapter listing (#440), and a rule's own History decides sunset and suspension (#441).**
  One PR because both touch the same documents.
  - **`enrich_oar.py --check` is judged as of each document's `retrieved` date** (`legal_status.retrieved_as_of`, the reading `check_force_fields` uses), so the two `suspended_through: "2026-10-07"` documents (`735-063-0265`, `-0268`) do not turn the nightly red on 2026-10-08; the write path still stamps as of the refresh date.
  - **#440, the resolver.** `src/oar_current_version.py` reads OARD's `displayChapterRules.action`
    listing of record (chapter id from `_meta/catalog/oar.yml`, fetched once per chapter through the
    honest-UA fetcher) and maps every rule number to the `ruleVrsnRsn` its row links. Per number:
    the pinned rsn is still named -> current; the listing names a different rsn -> AMENDED, and that
    rsn is the page to fetch; the listing does not carry the number -> the pinned last-in-force record
    is kept and the document says so; an unreadable listing (error page, chapter with no id) is refused
    and never read as a repeal. Re-measured today: the 37 documents from #439 are pinned; **32 are
    still the listing's current record ("listed" means the listing links a record, nothing about
    force: 7 of the 32 are the sunset rules below, `repealed` by #441, which OARD lists as migrated
    repeals), 0 are amended, 5 are no longer listed** (`345-020-0040`,
    `660-012-0016`, `813-005-0020`, `858-010-0037`, `918-674-0025`: pinned last-in-force record kept).
    The issue said 6 are manifest-tracked; **4** are (`123-042-0020`, `813-005-0020`, `813-005-0025`,
    `918-674-0025`).
    - Used by `reingest_oar.py` (the Bulletin refresh fetches the listing's record, and when it is a
      new one `refresh()` re-sources `source_url`, the banner and the provenance line, and the manifest
      entry's url and baseline hash follow), `seed_oar_watch.py` (a pinned document is enrolled at its
      record, not the soft-404 bare-number URL) and `oar_current_version.py --sync-manifest` (moves a
      tracked entry's `url` to the listing's record and leaves its `sha256`, so drift reports the
      amendment). The check-updates skill runs `--sync-manifest` before the `oar` group.
    - Each of the 37 documents now carries `current_version_via: "chapter-listing"` and
      `current_version_listed: true|false`; `oar_current_version.py --check` (CI) refuses a pinned
      document without them. Selftest: a new rsn in a fixture listing changes the URL fetched and the
      document's source; both are registered gates.
    - NOT done here, so this change is `Refs #440`, not a close: the scheduled drift run is
      corpus-toolkit's reusable workflow and hashes the manifest `url` it is given. Nothing runs
      `--sync-manifest` on the schedule, so an amendment of a tracked document (e.g. `813-005-0025`)
      is reported unchanged by a scheduled run until someone runs it by hand (documented in the
      skill). Follow-up: a scheduled sync step or toolkit pre-drift hook. The 33 untracked pinned
      documents are noticed only through the Bulletin refresh.
  - **#441, sunset and suspension from the rule's own History** (operator decision 2026-10-07).
    `legal_status.history_force()` reads the History; `resolve()` / `force_fields()` (still the one
    writer) decide. `enrich_oar.py` stamps. A passed `Sunset on <date>` that is the History's last
    word -> `status: repealed`, `repeal_basis: "sunset <date> (History)"`. A suspension that is the
    NEWEST History action and has not ended -> stays `current`, `suspended_by` + `suspended_effective`
    + `suspended_through`. **The Bulletin stays authoritative:** a Bulletin-set status is returned
    unchanged and no History field is recorded beside it (the 37 filed suspensions are already
    `superseded`). The new fields are listed in `mcp.extra_document_fields` (`_meta/corpus.yml`;
    `schema:` there accepts only doc_types).
    - **Re-measured, narrower than the survey.** 52 rules print a past sunset in their History, not 45.
      19 are repealed because the sunset is the History's last word. The other **33 stay `current` on
      purpose**: a later amendment (`436-060-0018`, `150-309-0260`, `808-002-0280` ...) or a
      renumbering with the old record's bracketed history after it (`411-033-0020`, 24 of
      `808-002-*`, 6 of `808-009-*`) means the sunset is an earlier version's or the old number's, and
      repealing them would be a false statement about Oregon law. A human should confirm these 33:
      150-309-0260, 411-033-0020, 436-060-0018, 808-002-0120/0140/0160/0200/0240/0280/0300/0320/0340/
      0360/0420/0440/0480/0500/0520/0560/0580/0620/0680/0760/0780/0800/0820/0880,
      808-009-0090/0300/0320/0335/0340/0420.
    - **Status changes (19, `current` -> `repealed`):** `165-014-0090`, `333-015-0090`, `409-015-0022`,
      `660-001-0105`, `808-001-0035`, `808-005-0010`, `836-010-0014` (sunset 2017-09-28, History) and
      `624-001-0000`, `624-010-0000`, `624-010-0010`, `624-010-0020`, `624-010-0030`, `624-010-0040`,
      `624-010-0050`, `624-010-0060`, `624-030-0010`, `624-030-0020`, `624-030-0030`, `624-030-0040`
      (sunset 2023-05-08, History). All seven rules issue #441 names (listed above as the 2017-09-28 group) are among the 19.
    - **Suspension recorded, status unchanged (4):** `309-035-0275` (BHS 14-2026, through 2026-11-25),
      `333-610-0090` (PH 27-2026, through 2026-12-21), `735-063-0265` and `735-063-0268` (DMV 10-2026,
      through 2026-10-07). Because these depend on the date, `enrich_oar.py --check` (nightly) flags a
      lapsed one and `python3 src/enrich_oar.py` clears it.
    - `legal_status.py --check` now also refuses a force field beside the wrong status, beside a
      Bulletin-marked rule, and a passed operative sunset left unrecorded; `--selftest` watches both
      new rules fire.
- 2026-10-07 — **39 OAR documents that were OARD search-result pages become the rule behind the number, 37 of them; two are left flagged (#439).**
  Each of the 39 documents titled "returned N results" published OARD's results list and footer as
  the rule's `verbatim` text. Re-measured on `main` today: 39 by title and the same 39 by body
  (`New Search | Modify Search`), no others. The results are NOT, as the issue assumed, mostly two
  live rules sharing a number: OARD's number search lists every record that matches, which is (a) an
  older rule that held the number before it was repealed, (b) the "Text in ORMS" twin entry of the
  same record, or (c) a different rule whose History cites the number (410-146-0085, 436-105-0511,
  690-501-0005 ...). Identity: the corpus has no suffix scheme for same-number rules and none was
  added; each document keeps its id `oar-<number>` (ADR 0006: ids are cited; the graph and
  `doc-30-3-4`, `eo-15-18` references stay valid) and now mirrors the one record that prints that number, picked from
  OARD's own current listing of the chapter (`displayChapterRules.action`) where it names one, and for
  the five rules the listing no longer carries (repealed 2022-2026) the one record whose own page
  prints the number with a repeal in its History. `source_url` is that record's
  `viewSingleRule.action?ruleVrsnRsn=` page; every word of text came from that page through
  `ingest_oar.py`, none typed. Older same-number records and records cited-by-History are listed
  below and are not mirrored (cited-by ones already have their own number).
  - Became (37), `<number>` -> record mirrored; also listed:
    - `123-042-0020` -> ruleVrsnRsn=336790; also listed: ruleVrsnRsn=4517 "Eligible and Ineligible Activities" (History opens "Repealed by…"; same number, not mirrored)
    - `137-045-0070` -> ruleVrsnRsn=309566; also listed: ruleVrsnRsn=11175 "Application Date" (History opens "Repealed by…"; same number, not mirrored)
    - `137-080-0020` -> ruleVrsnRsn=13433; also listed: ruleVrsnRsn=13430 "Disbursement of Moneys in the Escrow Account" (History opens "Repealed by…"; same number, not mirrored)
    - `150-308-0540` -> ruleVrsnRsn=18504; also listed: 150-308-0570 Computation of Changed Property Ratio for Centrally Assessed Property (a different rule that cites 150-308-0540, has its own number)
    - `165-014-0090` -> ruleVrsnRsn=24989; also listed: ruleVrsnRsn=24988 "Time for Withdrawal of Prospective Petition" (the same rule's non-"Text in ORMS" twin entry; not mirrored)
    - `166-020-0045` -> ruleVrsnRsn=25741; also listed: ruleVrsnRsn=25743 "Photocopies" (History opens "Repealed by…"; same number, not mirrored)
    - `255-075-0001` -> ruleVrsnRsn=273414; also listed: ruleVrsnRsn=32998 "Definitions" (History opens "Repealed by…"; same number, not mirrored)
    - `309-022-0192` -> ruleVrsnRsn=254431; also listed: ruleVrsnRsn=44127 "Variances" (History opens "Repealed by…"; same number, not mirrored)
    - `331-430-0000` -> ruleVrsnRsn=242889; also listed: ruleVrsnRsn=50361 "Disciplinary Action" (History opens "Repealed by…"; same number, not mirrored)
    - `333-015-0090` -> ruleVrsnRsn=53575; also listed: ruleVrsnRsn=53574 "Effective Date" (the same rule's non-"Text in ORMS" twin entry; not mirrored)
    - `333-030-0085` -> ruleVrsnRsn=55929; also listed: ruleVrsnRsn=55934 "Sewerage System" (History opens "Repealed by…"; same number, not mirrored)
    - `340-222-0090` -> ruleVrsnRsn=73672; also listed: ruleVrsnRsn=73673 "Combining and Splitting Sources" (History opens "Repealed by…"; same number, not mirrored)
    - `345-020-0040` -> ruleVrsnRsn=304079; also listed: 345-025-0006 Mandatory Conditions in Site Certificates (a different rule that cites 345-020-0040, has its own number)
    - `409-015-0022` -> ruleVrsnRsn=81567; also listed: ruleVrsnRsn=81566 "Instructions to Form RR-4" (the same rule's non-"Text in ORMS" twin entry; not mirrored)
    - `410-146-0080` -> ruleVrsnRsn=234114; also listed: 410-146-0085 Encounter and Recognized Practitioners (a different rule that cites 410-146-0080, has its own number); 410-146-0086 Multiple Encounters (a different rule that cites 410-146-0080, has its own number)
    - `415-065-0070` -> ruleVrsnRsn=103867; also listed: ruleVrsnRsn=103868 "Monitoring Entity" (History opens "Repealed by…"; same number, not mirrored)
    - `436-105-0510` -> ruleVrsnRsn=107939; also listed: 436-105-0511 Worker Eligibility (a different rule that cites 436-105-0510, has its own number); 436-105-0512 End of Eligibility (a different rule that cites 436-105-0510, has its own number)
    - `575-037-0040` -> ruleVrsnRsn=333807; also listed: ruleVrsnRsn=137560 "Administrative Guidelines" (History opens "Repealed by…"; same number, not mirrored)
    - `586-030-0025` -> ruleVrsnRsn=153282; also listed: ruleVrsnRsn=153281 "Hearing" (History opens "Repealed by…"; same number, not mirrored)
    - `629-001-0030` -> ruleVrsnRsn=161014; also listed: ruleVrsnRsn=161015 "Conduct of Rulemaking Hearing" (History opens "Sunset on…"; same number, not mirrored)
    - `629-620-0200` -> ruleVrsnRsn=162551; also listed: ruleVrsnRsn=162552 "Petroleum Product Precautions" (History opens "Repealed by…"; same number, not mirrored)
    - `635-140-0025` -> ruleVrsnRsn=327639; also listed: ruleVrsnRsn=173336 "Five-Year Review" (History opens "Repealed by…"; same number, not mirrored)
    - `660-001-0105` -> ruleVrsnRsn=174854; also listed: ruleVrsnRsn=174853 "Hearings Officer’s Authority and Respon­sibility" (the same rule's non-"Text in ORMS" twin entry, identical History; not mirrored)
    - `660-012-0016` -> ruleVrsnRsn=292992 (OARD's results page lists it twice, both rows the same record; nothing else to list)
    - `660-025-0230` -> ruleVrsnRsn=175905; also listed: ruleVrsnRsn=175903 "Applicable Rules for Jurisdictions Choosing the Former Process" (History opens "Repealed by…"; same number, not mirrored)
    - `690-080-0010` -> ruleVrsnRsn=178390; also listed: 690-501-0005 Classifications (a different rule that cites 690-080-0010, has its own number); 690-501-0010 Minimum Perennial Streamflows (a different rule that cites 690-080-0010, has its own number); 690-501-0020 Storage (a different rule that cites 690-080-0010, has its own number); 690-501-0030 Out-of-Basin Appropriations (a different rule that cites 690-080-0010, has its own number); 690-501-0040 Water Quality (a different rule that cites 690-080-0010, has its own number)
    - `735-080-0040` -> ruleVrsnRsn=310315; also listed: ruleVrsnRsn=186570 "Mechanical Test Requirements" (History opens "Repealed by…"; same number, not mirrored)
    - `804-010-0020` -> ruleVrsnRsn=329568; also listed: ruleVrsnRsn=191455 "Extension of Experience" (History opens "Repealed by…"; same number, not mirrored)
    - `808-001-0035` -> ruleVrsnRsn=192064; also listed: ruleVrsnRsn=192059 "Migrated from Repeals and Renumbers file" (History opens "Sunset on…"; same number, not mirrored)
    - `808-005-0010` -> ruleVrsnRsn=193159; also listed: ruleVrsnRsn=193155 "Migrated from Repeals and Renumbers file" (History opens "Sunset on…"; same number, not mirrored)
    - `813-005-0020` -> ruleVrsnRsn=333874; also listed: ruleVrsnRsn=196415 "Sale of Bonds" (History opens "Repealed by…"; same number, not mirrored)
    - `813-005-0025` -> ruleVrsnRsn=335876; also listed: ruleVrsnRsn=196418 "Purchase of Bonds" (History opens "Repealed by…"; same number, not mirrored)
    - `813-005-0030` -> ruleVrsnRsn=196419; also listed: ruleVrsnRsn=196421 "Land Use Goal Compliance and Comprehensive Plan Compatibility" (History opens "Repealed by…"; same number, not mirrored)
    - `836-010-0014` -> ruleVrsnRsn=202433; also listed: ruleVrsnRsn=202432 "Notice and Procedural Requirements for Expanded Transitional Health Benefit Plans" (the same rule's non-"Text in ORMS" twin entry, identical History; not mirrored)
    - `836-054-0020` -> ruleVrsnRsn=204658; also listed: ruleVrsnRsn=204654 "Report Content — Product Liability Claim Information" (History opens "Repealed by…"; same number, not mirrored)
    - `858-010-0037` -> ruleVrsnRsn=325808; also listed: ruleVrsnRsn=219915 "Recognition of Training Site" (History opens "Repealed by…"; same number, not mirrored)
    - `918-674-0025` -> ruleVrsnRsn=337297; also listed: ruleVrsnRsn=229397 "Tests of Materials" (History opens "Repealed by…"; same number, not mirrored)
  - NOT resolved (2), still search-results documents, still recorded as such in the catalog
    (`results_page_documents.py` continues to gate them):
    - `165-020-0125`: 12 entries are seven different special-district rules (Ukiah, Unity, Rajneeshpuram,
      Lake Creek, Moro, Wallowa Lake, Northern Wasco) all numbered 165-020-0125, every one sunset
      2017 with no text; OARD's listing names five of them. No record is "the" rule, so choosing one would be a guess.
    - `581-023-0006`: OARD's listing carries two records (ruleVrsnRsn=260963 and 276369) of the same
      rule, byte-identical except 276369 adds a subsection (4)(c) suspending (4)(b) for the 2019-20 and 2020-21 school years
      (both History lines open "ODE 3-2021"). Two live versions share one number; this needs
      a human decision on an id scheme. Proposal for that decision: keep `oar-581-023-0006` for the
      record OARD's own chapter listing names as current and give the other `oar-581-023-0006-v<ruleVrsnRsn>`
      (a suffix, so the bare id stays the cited one per ADR 0006); this widens every `\d{4}`-anchored
      id pattern in the pipeline, which is why it is not done here. Until then the document keeps
      the `results_page_documents` gate red-listed rather than asserting navigation chrome as law.
  - `src/ingest_oar.py`: `is_search_results_page` also fires on a final URL containing
    `ruleSearchResults.action` (imported from `check_source_urls.SOFT_404`, not retyped) and on a
    singular "returned 1 result."; `--ingest` fetches through `ingest_lib.fetch_page` so the final URL
    is known. (The refusal to write a results page, #251/#334, was already there; this closes the
    two cases it could not see.) New `--ingest-version NUMBER=RSN`, which replaces ONLY a document that
    is itself a results page, refuses a page that prints another number, and mirrors the record by
    version id. Selftest (registered: `ingest_oar.py --selftest`) covers all of it.
  - `src/reingest_oar.py`: the Bulletin refresh fetches a document's own `viewSingleRule` `source_url`
    (not the bare-number URL, a results page for these numbers) and passes the final URL to
    `is_search_results_page`, so both ingest paths share one soft-404 signal. `--ingest-version` clears a
    stale `reingest_refused` on the row (`813-005-0025` carried one from August 2026 though its
    document now mirrors that amendment) and rejects a malformed `NUMBER=RSN` with a usage error.
  - Regenerated: `_meta/graph.json`, `REVIEW.md`, `_meta/governor_priorities.json`,
    `_meta/catalog/mechanical-findings.yml`, 85 `relationships` backlinks, `upstream_tracking` on 37
    documents, `_meta/sources/oar.yml` url+sha for the 6 tracked ones; `CONTEXT.md` census figures.
  - Left for a follow-up (found, not fixed): the 37 documents are pinned to the `ruleVrsnRsn` that is
    current today. OARD issues a new `ruleVrsnRsn` when a rule is amended, and the bare-number URL is a
    soft-404 for these numbers, so the drift check (`_meta/sources/oar.yml`) and the Bulletin refresh
    (`reingest_oar.py`, which now fetches the document's own `source_url` and refuses a results page
    by final URL too) will see the pinned page as unchanged until the record is re-resolved by
    hand with `--ingest-version`. A resolver that maps number to current `ruleVrsnRsn` from
    `displayChapterRules.action` is the fix and is not built here.
  - Left for a follow-up (found, not fixed): seven of the 37 are rules whose History says "Sunset on
    09-28-2017" or "Suspended" (165-014-0090, 333-015-0090, 409-015-0022, 660-001-0105, 808-001-0035,
    808-005-0010, 836-010-0014) and are `status: current` by the corpus's existing convention for
    such Histories (12 earlier documents are the same); the ingester has no state for sunset.
- 2026-10-07 — **`check-links`: a refused connection is retried before it is a finding (#437).**
  The first live run after #436 (37571625562) was red in both jobs on transient faults, not dead
  links: lychee 1,100 links / 3 errors, all `secure.sos.state.or.us/oard` URLs in `DRIFT.md`
  ("Connection failed"); `source-urls` ok=2,241 fail=72, essentially all `[Errno 111] Connection
  refused`, and 20 of 20 of those re-fetched ok from outside GitHub. No document was changed.
  - `src/check_source_urls.py`: a refused/reset connection, timeout, DNS error or 5xx is retried
    with backoff (waits 2 s then 6 s, 3 attempts) and only then a FAIL; a refusal or reset (only
    those) also puts the host on a shared cool-down so every worker pauses and the burst stops,
    while a timeout or 5xx only makes the retrying worker wait. 404/410/403/429, soft-404 and
    redirect-loop semantics, `KNOWN_BLOCKED` (including a recorded 5xx on the last attempt) and exit
    codes 0/1/2 are unchanged. The run now
    prints how many URLs needed a retry and how they ended.
  - BUDGET: that run took ~39.5 min of the 40-minute deadline for 2,313 URLs (4.1 s per URL per
    worker, 4 workers), so retries on top of the same window would have produced not-checked
    URLs. `CYCLE_WEEKS` goes 20 -> 34 (every OAR page now visited once per 34 weeks, not 20; this trades
    coverage frequency for the retry budget and is an operator call): the largest run is 578 + 1,122
    = 1,700 URLs, 29.0 min plus a 9.6-min retry allowance (72 refusals x 8 s of cool-down, counted as
    serial wall clock because the cool-down stops all 4 workers, not divided by workers) = 38.6 min of 40. `--check` now fails if that arithmetic stops fitting. Worst
    case, a host that refuses everything: the deadline check before each URL stops the run at 40 min
    plus the URL in flight (3 x 30 s timeout + 8 s waits = 98 s), inside the 75-minute job limit, and
    the unreached rest is reported NOT CHECKED (red), never ok.
  - `check-links.yml`: lychee `max-retries: 5`, `retry-wait-time: 10` (toolkit default 3 / 2 s).
    `accept-codes` is not widened.
  - Selftest: loopback server that resets the first N connections (ok after retry, fail when
    every attempt resets), 500-then-200, a port that really refuses until a listener comes up,
    non-transient answers not retried, and the deadline arithmetic.

- 2026-10-06 — **`check-links` scoped to the links this corpus publishes, and our own
  `source_url`s given a check that is not lychee (#435).** The weekly lychee run had never
  passed (failed in 40-57 minutes through 2026-09-14, then cancelled at the six-hour limit on
  09-21, 09-28 and 10-05; the 09-14 run reported 330,307 link occurrences, 46,133 unique, 343
  errors in 174 files -- 105 in `rules/`, 67 in `agencies/`, 2 in `executive-orders/` (some of the `agencies/` ones are curated `_index.md`
  pages, which stay in scope), none under `statutes/` or `constitution/`). Re-measured by `content_mode`: 81,982 of ~82,100 markdown files are verbatim copies
  (`rules/` 42,612 of 42,614, `statutes/` 37,534 of 37,536, `constitution/` 339 of 341,
  `executive-orders/` 524 of 528, `agencies/` 973 of 1,085) -- the issue's table was right,
  and a dead URL inside a faithful copy of the law is accurate, so the fix is scope, not
  editing text. No document text was changed.
  - `check-links.yml` `exclude-paths` now names the verbatim file prefixes (`/oar-`, `/ors-`,
    `/orconst-`, `executive-orders/eo-`, and the verbatim agency prefixes), not directories, so
    every `_index.md`, `CHANGELOG.md`, README/docs, `external-references/` and `llms.txt`
    stay scanned: **150 files, 415 link occurrences, 307 distinct URLs**, hidden directories included (the gate scans `.github/`, `.claude/`, `.out-of-scope/` too, erring toward over-checking because whether lychee's glob enters them is unconfirmed; the first run's `Total` shows which) (measured by
    extracting URLs from the in-scope files; the 09-14 run checked ~15 unique URLs/s, so
    about 20 seconds of fetching, seconds-to-minutes with retries, against a 6-hour limit).
    lychee's own `--exclude-path` cannot say "this prefix except those files" (regular
    expressions, no look-ahead), so 2 summary EOs, 3 summary OAM exhibits and 1 hidden decision record
    (`.out-of-scope/dhs-policy-transmittals-full-ingest.md`) that share a
    prefix with verbatim siblings are out of the scan; this is declared, per file, in
    `KNOWN_UNCOVERED` rather than left silent. Their `source_url`s are still checked below.
  - New gate `src/check_links_scope.py --check/--selftest`: derives verbatim vs curated from
    each document's own `content_mode` and fails if a verbatim document is left in lychee's
    scope (a new agency prefix arrives as a red gate, not a slow weekly run), if a curated
    document is swept out undeclared, or if a declaration goes stale. It caught two prefixes
    of its own while this was written (`/eo-` also matched `_meta/eo-review-queue.md`,
    `/eis-` an `_index.md`).
  - New `src/check_source_urls.py` and a `source-urls` job in the weekly `check-links`
    workflow, modelled on federal-reference's. Measured: 44,638 distinct document
    `source_url`s across 81,997 documents; 8,052 are manifest URLs (`_meta/sources/*.yml`,
    which the drift job fetches); **36,586 are not** -- 36,008 per-rule OAR pages, 526 EO PDFs
    on oregon.gov, 52 DEQ records -- and nothing checked them. The job fetches the small
    hosts in full each Monday and the OAR pages in a deterministic rotating window (about
    2,500 fetches a run, four workers, honest user agent, a 40-minute deadline that lists what
    it did not reach as NOT CHECKED); every OAR page is visited once per 20-week cycle, by
    sha1-hash slot, so adding documents never moves another URL or skips a week. A missing or
    repealed OAR rule is caught by its final URL: OARD answers an unknown rule with a 302 to
    `ruleSearchResults.action`, which returns 200, so that redirect target is a failure (a
    status-only check could never fail on 98% of the population). Redirect loops fail. A run
    with throttled or not-reached URLs exits 2 (red) and writes its tally to the step summary,
    because a skipped check is not a green one. Manifest URLs (8,052) are covered by the
    drift job, which runs monthly (quarterly for `ors`, constitution, DHS transmittals and
    retention schedules) and reports an isolated dead URL as FETCH FAILED in `DRIFT.md`,
    not as a red job. Its
    `--check`/`--selftest` gates are offline (the self-test fetches from a loopback server).

- 2026-10-01 — **The dead `das-policies-listing.json` citation, and its root cause (#425).**
  Re-measured: 98 DAS policy/procedure documents (87 `policies/`, 11 `procedures/`), plus
  one historical line in `policies/CHANGELOG.md`, still cited the pre-rename snapshot
  filename `_meta/snapshots/das-policies-listing.json` — renamed to
  `department-of-administrative-services-policies-listing.json` by `rename_agency_slug.py`
  back in e71034a168 (2026-07-18), which moved the file itself but never touched the prose
  reference to its old name inside the documents it had just moved. The issue's own ~93
  estimate undercounted. #426 had already hand-fixed six of these documents
  (`das-107-009-0030`, `das-40-080-01`, `das-50-030-01`, and their renamed counterparts)
  along with both `_index.md` listing links, as part of its DAS policies-listing refresh;
  this change covers the 98 that fix missed. The one historical line in
  `policies/CHANGELOG.md` is left naming the old filename, the same treatment this root
  CHANGELOG gives its own old-filename mentions above — a `CHANGELOG.md` describes what
  was true when the entry was written, not today's filename. All 98 content documents
  mechanically rewritten to the current filename; `grep -rl das-policies-listing.json`
  (outside `CHANGELOG.md`/history) now returns nothing.

  Root cause closed in `rename_agency_slug.py`: after renaming
  `_meta/snapshots/<old>-*.json`, a new pass rewrites every `_meta/snapshots/<old-name>`
  prose reference inside the renamed agency tree to the new filename, via a
  `rewrite_snapshot_prose()` helper with its own `--selftest` (also a new gate) proving the
  rewrite fires and leaves unrelated text alone.

- 2026-10-01 — **`refresh_document()` left two prose retrieved dates behind frontmatter on
  a second refresh, and 131 documents had drifted (#424).** The issue's own ~21 estimate
  undercounted; re-measured 131 documents (52 `agencies/`, 79 `rules/` — worst case
  `rules/414` at 44) carry a prose "retrieved" date (the non-authoritative banner, the
  `## Provenance & change history` line, or both) older than the frontmatter `retrieved`
  field that the same refresh already advanced. All 131 restamped to agree with
  frontmatter.

  A further 25 `executive-orders/*.md` documents carried a *banner* retrieved date AHEAD
  of frontmatter — corrected in the same pass, not left as a deliberate non-finding.
  Re-checked against the commits that produced them: all 25 were metadata stubs given
  their first machine-readable full text by 9662ead1f1 (15, 2026-07-25) or e1723c7f46
  (10, 2026-08-02), OCR'd from a freshly re-fetched PDF — `content_mode` moved from
  `summary` to `verbatim` and `source_sha256` changed, not "re-verified ... without
  changing it" as an earlier draft of this entry and `provenance_dates.py`'s docstring
  claimed. Frontmatter `retrieved` and the provenance line were simply never re-stamped
  to the date that fetch happened on — the #424 bug in the opposite direction. All 25
  restamped to the banner's date, and `--check` now fails on any disagreement in either
  direction, not only a prose date strictly behind frontmatter.

  BANNER_RE also only matched the bare "(retrieved D)" spelling; the statute and
  constitution banners read "(retrieved D, 2025 Edition)" or "(retrieved D, in effect
  following ...)" (~37,870 documents), so every one of those was silently never compared.
  Fixed, with a `--check` count of how many documents had no banner match at all so a
  future spelling gap is visible rather than silently folded into "checked".

  `ingest_lib.refresh_document()` now re-stamps both prose dates the same way it already
  re-stamps the two spellings of the source hash, via a new `restamp_retrieved_prose()`
  with its own `--selftest`. `restamp_retrieved_prose()` now replaces whatever date
  currently sits in each prose spelling (matched on surrounding punctuation), not only
  one keyed to the exact old frontmatter value, so a document whose prose already
  disagreed with frontmatter — the 25 executive orders' shape before this fix, or any
  future hand-edited document — is restamped on its next refresh instead of being
  silently skipped and left for the gate to catch after the fact. `src/provenance_dates.py`
  (new) is a `provenance_spelling.py`-style `--check`/`--selftest` gate proving frontmatter
  and both prose retrieved dates agree, registered in `tests/gates.py`; its frontmatter
  regex also now accepts `retrieved: '...'` (single-quoted, as 74 content documents are),
  not only the double-quoted spelling.

### Added
- 2026-10-01 — **`doc_type: transmittal` pilot (issue #79)**: registered the new
  verbatim doc_type (`_meta/corpus.yml`'s schema extension plus the
  `agencies/<slug>/transmittals` content root), a new ingester
  (`src/ingest_transmittals.py`), and a build-time freshness join
  (`src/build_dhs_transmittal_freshness.py`, ADR 0001: computed every run, never
  written into any policy's own frontmatter). Ingested 25 real ODHS APD Policy
  Transmittals verbatim, each with an `announces` field read from the transmittal's own
  "Policy/rule numbers:" field. 9/25 carry a literal effective date (e.g. "January 1,
  2026", "10/01/2025"); the rest say "Upon release"/"Immediately"/"Upon Receipt"/blank
  and are `null` by design (never guessed).

  **Pilot result, measured against issue #79's bar verbatim ("resolves a supersession or
  effective date for ≥50% of the DHS policies it references" AND "surfaces ≥1 [held]
  policy ... demonstrably stale"): FAILS both legs — 0 policies referenced (fails leg 1
  vacuously; for context, 0/17 of all held DHS policies resolved), 0 stale.**
  The issue's working survey assumed a program "owning the dhs-010-* series"; verified
  against ODHS's own site, no such program exists — the 17 held DHS policies are all
  agency-wide Director's Office policies, and ODHS's Policy Transmittal systems are
  per case-service program (APD/CW/ODDS/OEP/SSP/VR), each with its own OAR/CBA-based
  numbering that does not overlap the `dhs-0XX-0XX` series. Full accounting and the
  decided exclusion: [`.out-of-scope/dhs-policy-transmittals-full-ingest.md`](.out-of-scope/dhs-policy-transmittals-full-ingest.md).
  `corpus-validate-frontmatter` and `corpus-verify-provenance` both pass on the 25
  new documents. No existing DHS policy document was changed.

### Source-Updated
- 2026-09-10 — **The remaining OAR rules: 54 ordinary re-ingests plus 3 live Columbia River
  Gorge Commission rules** (final group of the re-ingest queue except the repeals, below).
  Chapters touched: 333 (10), 851 (8), 291/309/635 (5 each), 411/413 (4 each), 410/660 (2 each),
  and one each in 123, 165, 250, 259, 695, 813, 839, 856, 875.

  **16 of the 56 were reverted before this landed, and the repo's own design is why.** Those
  rules carry `status: repealed` or `superseded`, and `reingest_oar.py` refuses by name to
  text-refresh a rule whose force the Bulletin changed — *"its text is left as served and a
  person reviews it"*. Driving them through the generic `refresh_document` path bypassed that
  judgement, and for two of them it did real damage: `oar-695-046-0195` went **140 → 37 words**
  and `oar-851-031-0065` **369 → 34**, because OARD now serves those pages as a repeal notice and
  nothing else. That is the same deletion-under-provenance the 41 chapter-350 rules were spared,
  reached by a different route. All 16 documents, snapshots and manifest baselines are restored
  to their pre-refresh state; none of them appears in this PR's diff.

  `oar-333-333-5080` came back **unchanged**. It was the one *new* access failure in the
  2026-09-09 drift run, first seen that day and never escalated; the page serves the psilocybin
  safety-and-support-plan rule normally and its bytes still hash to the committed baseline. That
  failure was a flake during a five-hour sweep, not a withdrawal.

  Manifest baselines re-seeded with the drift detector's formula. **51 of 57 reproduce the hash
  the drift run observed.** The six that do not are accounted for: `oar-333-333-5080` had no
  `now` hash recorded (it was a fetch failure that run), and the five `oar-309-073-*` Crisis
  Stabilization Center rules were edited again upstream between the sweep (2026-09-09 03:10Z)
  and this ingest — their pages hash stably across repeated fetches today, just to a different
  value than yesterday. Every baseline written equals the bytes actually mirrored, which is the
  invariant that matters.

- 2026-09-10 — **The four remaining small groups: OYA 5, DOC 1, retention schedules 2, and the
  Constitution** (sixth group of the re-ingest queue; only OAR is left after this, plus the Gorge
  repeals awaiting a decision).

  - **OYA (5)** — small, and measured rather than assumed: 98%+ of each body survives. Three are
    review-date bumps (`07/25/2024`→`07/25/2026`, `08/01/2024`→`08/01/2026`,
    `08/12/2024`→`08/12/2026`) and a `Revision/Review:` → `Review:` label change. One is real:
    `oya-i-e-1-0` renames the responsible office from **Media Relations** to **OYA External
    Communications**.
  - **DOC (1)** — `doc-10-4-01`, 96.1% of body retained; its `Supersedes:` date moves
    `11/12/20` → `8/7/24`.
  - **Retention schedules (2)** — both new editions. `schedule-psrb` (75.2% retained) gains an
    `05 Hearing Exhibit Files — retain 25 years after case closed` series and renumbers around it.
    `schedule-forestry` is a substantial rewrite: **23.4% retained, 11,072 → 9,934 words**, edition
    `2015-0014` → **`2026-0006`**.
  - **The Constitution** — baseline refreshed, no text re-ingested, because
    `ingest_constitution.py --drift` proves there is no text to re-ingest: **371 section numbers
    compared, 0 changed, 0 could not be checked, 371 unchanged.** The page hash moved on text
    outside every section this mirror slices. This is the operator's verified-refresh carve-out
    used exactly as intended — proven per source that the live words equal the mirrored words —
    and it touches 339 section documents because they all carry the one page hash (678 hash
    occurrences, frontmatter and provenance line, plus their `retrieved` dates). `--drift` now
    reports *page unchanged*, and `provenance_spelling.py --check` agrees across all 81,921
    documents.

  Manifest baselines re-seeded with the drift detector's formula; **all 8 PDF sources reproduce
  the hash the drift run observed**. Dates carry `refresh_document`'s TODO marker (HC-1).

- 2026-09-09 — **Oregon State Hospital: 6 re-ingested, 3 recovered from renamed paths, and a
  pre-existing document/source mismatch fixed** (fifth group of the re-ingest queue).

  **Three more "withdrawn" documents were relocations.** OSH dropped the
  `(ADMINISTRATIVE DIRECTIVE)` suffix from two folder names and renamed one file:
  `8.027 Weapons on Campus`, `8.037 Patient Property and Valuables - Handling and Storage`,
  and `6.053`. Re-pointed and re-ingested. **`oha-osh-8-027` came back `unchanged`** — the
  bytes at the new address hash identical to the committed baseline, which is the re-point
  verifying itself: same document, new URL.

  **`oha-osh-6-053` was mirroring the wrong file, and had been.** The document declares
  `doc_type: policy`, `citation: OSH Policy 6.053`, title *Education Services for Patients
  Under 21* — but its `## Full text` was `POLICY ATTACHMENT / PROCEDURES A: School Enrollment`.
  The ingester's `fileref_re` had taken the first PDF in the folder. It now points at the
  policy itself (`6.053 Education Services for Patients 18 through 21 Years of Age.pdf`), and
  the title follows the source: *Educational Services for Patients 18 through 21 Years of Age*.
  Noted in passing: the attachment OSH now publishes as `6.053 Procedures **B** - School
  Enrollment.pdf` still reads `PROCEDURES **A**: School Enrollment` inside, checkboxed
  "Revision of existing policy", dated 2026-08-10.

  Manifest baselines re-seeded with the drift detector's formula; **6 of 9 reproduce the hash
  the drift run observed** — the three that do not are exactly the re-pointed ones, which that
  run could not fetch.

- 2026-09-09 — **OAM: 15 re-ingested, 4 of them at URLs the corpus had lost, and chapter 45's
  policy/procedure split recorded as superseded** (fourth group of the re-ingest queue).

  **The four "withdrawn" chapter-45 policies were never withdrawn.** `oam-45-10-00`,
  `-45-15-00`, `-45-25-00` and `-45-35-00` were mirrored from `…/45.10.00 Voluntary
  Deductions-Final Draft.pdf`-style URLs — *draft* PDFs, which is why all four carried
  `status: draft` and no effective date. DAS has since published the adopted policies at short
  URLs (`45.10.00.pdf` …), effective 08/07/2026, and retired the draft URLs. The corpus read
  the 404s as withdrawal. Manifest `url` and each document's `source_url` are re-pointed, the
  documents re-ingested, and `status: draft` → `current`: this corpus now mirrors the adopted
  policy rather than a draft that no longer exists.

  **The policy/procedure split is over, and the sources say so.** Each combined policy states
  what it replaces in its own masthead — `SUPERSEDES: Policy # 45.10.00.PO and 45.10.00.PR
  (2/27/2008)`, and likewise for 45.15.00 (08/15/2001), 45.25.00 (03/04/2003) and 45.35.00
  (06/29/2007). Every one of those dates matches the effective date the committed listing
  snapshot records for that `.po`/`.pr` row. So the eight `-po`/`-pr` documents get
  `status: superseded`, and each combined policy's `relationships.supersedes` names the two it
  replaced. **This is recorded because Oregon states it, not because a fetch returned 404.**

  Retitled to follow their sources: *Voluntary Deductions* → *Payroll: Voluntary Deductions*;
  *Payroll Accounts Reimbursement* → *Payroll: Payroll Accounts Reimbursement*; ***Salary
  Advances* → *Payroll: Payroll Advance***; *Review of Gross Pay Adjustments* → *Payroll:
  Review of Gross Pay Adjustments*.

  **A triage finding corrected.** The 2026-09-08 triage recorded `oam-75-40-01-fo` as "the
  `.pdf` URL now serves a **.docx** (58,562 B); committed snapshot is a PDF". It is none of
  those things: the manifest URL is `75.40.01.fo.xlsx`, the declared format is `xlsx`, and both
  the old and new snapshots are valid XLSX workbooks (`xl/workbook.xml` present, no `word/`
  parts). The byte count was right and the diagnosis was wrong. It is an ordinary content
  change to a spreadsheet form; `## Full text` is untouched, as it should be for a format with
  no text extraction.

  Manifest baselines re-seeded with the drift detector's formula. **11 of 15 reproduce the hash
  the drift run observed** — the four that do not are exactly the re-pointed ones, which that
  run could not fetch at all.

  **Left for a decision, not guessed at:** the eight `-po`/`-pr` manifest entries still point at
  URLs that now 404, so they will report as access failures every run. The corpus has no
  precedent for a source that is both superseded and withdrawn upstream — the other superseded
  documents in the repo (`schedule-public-safety`, `schedule-military`, `schedule-puc`) keep
  manifest entries whose URLs still resolve. Entries left in place; the rule is worth setting
  once rather than per-document.

- 2026-09-09 — **DAS re-issued its 26 drifted statewide policies in August 2026** (third group
  of the re-ingest queue). Every one is on a new masthead — `NUMBER:` / `EFFECTIVE DATE:` /
  `POLICY OWNER:` / `DIVISION:` / `INTERNAL OR STATEWIDE POLICY:` / `LAST REVIEWED DATE:` /
  `SUPERSEDES:` / `PAGE NUMBER:` / `REFERENCE/AUTHORITY:` — with new effective dates (mostly
  August 1 or August 21, 2026) and a `SUPERSEDES:` line naming the prior version.

  The re-template is not the whole story, which is why this was measured with the repo's own
  extractor (`ingest_lib.clean_pdf_text`, furniture stripped) rather than by eyeballing the
  header. Body-text retention, as 8-word shingles surviving from the old text — a lower bound,
  since reflow alone breaks shingles:

  | policy | body kept | words |
  |---|---|---|
  | `das-107-009-0030` | **1.1%** | 555 → 1,035 |
  | `das-10-011-01` Personnel Records | **13.1%** | 581 → 800 |
  | `das-50-035-01` | 35.3% | 393 → 395 |
  | `das-60-000-11` | 36.8% | 377 → 390 |
  | `das-40-080-01` | 40.9% | 249 → 269 |
  | the other 21 | 50–82% | — |

  `das-107-009-0030` is not a re-template at all: 1.1% of its body survives and it is retitled
  from *Business Equity, Inclusion and Engagement in Public Procurement* to *Fair Access in
  Public Procurement*. It is a replacement policy wearing the old number. See the retitling
  entry below.

  **Five of the 26 were retitled upstream**, so the document's `title`, its `# ` heading and the
  manifest `notes` now name what the source names itself:

  | id | was | is |
  |---|---|---|
  | `das-107-009-0030` | Business Equity, Inclusion and Engagement in Public Procurement | **Fair Access in Public Procurement** |
  | `das-40-080-01` | Reemployment | Rehire |
  | `das-50-030-01` | Restoration of **Removed** Management Service Employees | Restoration of Management Service Employees |
  | `das-60-000-03` | Oregon Family Leave Act | Oregon Family Leave Act (OFLA) |
  | `das-60-000-15` | Family and Medical Leave | Federal Family and Medical Leave Act (FMLA) |

  Each document's `## At a glance` line still carries the older name, because that line is
  explicitly attributed to the *policies listing of record* — the committed listing snapshot,
  dated 2026-07-18 — and refreshing that snapshot is intake-gated. The two are now visibly
  dated claims about two dated sources rather than one silent contradiction. `citation` is
  listing-derived for the same reason and keeps `(under revision)` on `das-107-009-0030`.

  **`das-107-009-0030` answers a question that was open about the withdrawn-document list.** Its
  own masthead reads: `SUPERSEDES: Policy 107-009-0030 and Procedure 107-009-0030_PR (Business
  Equity, Inclusion and Engagement in Public Procurement, 2020)`. So `das-107-009-0030_pr` — one
  of the documents a 404 had suggested was simply withdrawn — is *superseded*, and Oregon says
  so in the replacing document. That is a supersession to record, not an absence to delete.

  Manifest baselines re-seeded from the committed `.pdf` snapshots with the drift detector's
  formula; **26 of 26 reproduce the hash the drift run observed**. Dates carry
  `refresh_document`'s TODO marker for human transcription (HC-1).

- 2026-09-09 — **The other 28 chapter-414 rules re-ingested: DELC rolls Every Child Belongs
  through the chapter** (second group of the re-ingest queue; the mechanical 16 landed in the
  entry below). These are the rows the renumbering PR deliberately left behind because they
  carry substantive edits. One filing programme accounts for nearly all of them:

  - **A new defined term.** `“Every Child Belongs (ECB)” is Oregon's early childhood suspension
    and expulsion prevention program` enters the definitions rule of divisions 210, 305 and 320
    (`-0100`), which is what shifted every later subsection number and produced the 16
    cross-reference renumberings. Division 360's `-0100` re-numbers from a new `(1)` instead.
  - **A new required policy.** Each program's records/handbook list gains a
    "Suspension and expulsion prevention policy" item citing the division's own `-0750` rule —
    `(h)` in 210, `(u)` in 305, `(z)` in 320, `(j)` in 360 (`-0200`), and again in the parent
    handbook rules (`-0260`).
  - **A new notification duty.** Each `-0720` (physical restraint) rule gains subsection (7):
    the provider must contact Every Child Belongs when physical restraint is used more than
    once on a specific young child. Transcribed as filed, including division 320's
    `In not done previously` where the other three read `If not done previously`.
  - **Temporary safety-based intervention** added to the reportable-actions lists in the
    `-0270` rules.
  - **Medical care plans rewritten** in the `-1050` rules: a new subsection (1) defining
    "qualified professional", and the duty restated around a written care plan rather than
    around a child "who has or is at increased risk for" a condition.
  - **Division 580 renamed throughout**: "Early Childhood Care and Education Provider" becomes
    "Early Learning and Care Program", and "the Early Childhood Suspension and Expulsion
    Prevention Program" becomes "Every Child Belongs".

  Also picked up in passing, since re-ingest takes the page as filed: `oar-414-210-0270` had
  cited `414-360-0720` where it means `414-210-0720` — a wrong-division cross-reference this
  corpus was mirroring faithfully, now corrected upstream.

  Two things this re-ingest exposed, both left as found rather than edited:

  - **The corpus holds none of the four `-0750` rules the new text points at.**
    `_meta/catalog/mechanical-findings.yml` gains five dead citations against
    `OAR 414-210-0750`, `414-305-0750`, `414-320-0750` and `414-360-0750` — the suspension and
    expulsion prevention rules that the whole Every Child Belongs programme hangs on. Distinct
    dead targets 1,968 → 1,972. They are a corpus gap, not a drafting error; filed for ingest.
  - **`oar-414-320-0200(7)(d)` cites `OAR 414-305-0750`** — the certified-centers division's
    rule — inside a certified-ONB-program rule, where every sibling reference in the same
    document reads `414-320-`. It reads like an upstream slip, but it is what DELC filed, so it
    is mirrored as filed and reported here rather than silently corrected.

  Manifest baselines re-seeded from the committed `.html` snapshots with the drift detector's
  formula, `content_hash(raw, "html", volatile_patterns)`; **28 of 28 reproduce the hash the
  2026-09-03 drift run observed**. Not written through `check_updates.py --refresh` (#383).
  Effective/reviewed dates carry `refresh_document`'s TODO marker for human transcription
  (HC-1) and reach `review_queue.py`.

- 2026-09-09 — **16 chapter-414 rules re-ingested: a cross-reference renumbering, and nothing
  else** (first group of the ~191-document re-ingest queue). Each of these rules cites a
  definition by subsection number in its own division's `-0100` definitions rule, and DELC's
  September 2026 filings inserted definitions ahead of those, shifting every later number.
  The corpus was serving the old pointers: `414-210-0100(19)` where the rule now reads `(21)`,
  `414-305-0100(32)` → `(34)`, `414-360-0100(21)` → `(24)`, and so on across divisions 210,
  305, 320 and 360.

  Measured before re-ingesting, not after: all 44 chapter-414 rows in `DRIFT.md` were fetched
  and their rule slices diffed word-by-word against the committed snapshots. 16 differ ONLY in
  a cross-reference number (`oar-414-210-0840` also gains a space in `(9)No` → `(9) No`); those
  16 are this PR. The other 28 carry substantive edits — a new subsection (7) on Every Child
  Belongs notification in the four `-0720` rules, new suspension-and-expulsion-policy clauses
  in the `-0260` rules, and larger rewrites in the `-0100` definitions rules themselves — and
  are deliberately left for their own PR rather than folded in behind a mechanical banner.
  Per-rule diffs: `/tmp/oregonai-handoff/oar-414-measured-2026-09-09.json`.

  Manifest baselines in `_meta/sources/oar.yml` were re-seeded from the committed `.html`
  snapshots with `content_hash(raw, "html", volatile_patterns)` — the drift detector's own
  formula — and each of the 16 reproduces the `now` hash that run observed. Note for whoever
  re-ingests the next group: `check_updates.py --refresh` writes this baseline with
  `repo_lib.content_hash(raw, fmt)`, which omits `volatile_patterns`. The two agree only when
  the page happens to carry no volatile bytes, and OARD sets `JSESSIONID_OARD` intermittently,
  so that path can write a baseline the drift detector will never reproduce. Filed separately;
  the 16 entries here were edited directly instead.

  Effective/reviewed dates carry `refresh_document`'s TODO marker for human transcription
  (HC-1) and reach `review_queue.py`.

### Verified
- 2026-09-10 — **The Columbia River Gorge Commission chapter-350 rules: 44 rows, not 21, and
  re-ingesting 41 of them would destroy mirrored text.** Measured by fetching every chapter-350
  row in `DRIFT.md` and slicing it with `repo_lib.snapshot_slice`. No document was changed for
  the 41; the 3 live rules are re-ingested in the entry above.

  - **41 are already `status: repealed` in this corpus.** The legal status was recorded when the
    Bulletin filed it; nothing about that decision is outstanding. What changed is the *page*:
    OARD now serves only the History block — `CRGC 1-2026, repeal filed 07/22/2026, effective
    09/01/2026`, plus prior filings — and no rule text at all.
  - **Re-ingesting them would replace rule text with filing history.** `oar-350-012-0008` holds
    **1,735 words** of mirrored rule text; the page now yields **53**. `oar-350-016-0004`: 1,446 →
    112. `oar-350-016-0009`: 1,256 → 109. Across the 41 the pages yield 33–112 words, all of it
    history. Under this corpus's reproduction policy — mirror the full text, because a summary
    makes a corpus worthless — a re-ingest here is not an update. It is the deletion of the only
    readily accessible copy of what these rules said, performed under provenance.
  - **3 of the 44 are not repeals at all**: `oar-350-011-0010` (36 → 360 words),
    `oar-350-016-0010` (171 → 681), `oar-350-016-0020` (212 → 657), all `status: current` and all
    substantially expanded — the Gorge Commission's replacement rules on delegating rulemaking
    authority and on what counts as a rule. Those are ordinary re-ingests and are done.

  **Recommendation, for the maintainer to rule on:** do not re-ingest the 41. Their text is the
  last text in force and their status is already correct. That leaves them reporting as drift on
  every run, which is *true* — upstream no longer serves what this corpus holds — and the
  verified-refresh carve-out does not apply, because the live words demonstrably do not equal the
  mirrored words. The real question is what a drift report should do with a source whose upstream
  has stopped publishing it, which is the same question the 8 superseded OAM `-po`/`-pr` entries
  raise. One rule should answer both.

- 2026-09-09 — **`oha-osh-6-006` must NOT be removed; `oha-osh-6-001` is the only OSH document
  the evidence supports removing.** Both were on the withdrawn-19 list, both 404, both with no
  policy folder in the live SharePoint library. They are not the same case:

  - **`oha-osh-6-006`** (Ongrounds/Offgrounds Movement) — OSH's own **current** administrative
    directives cite policy 6.006 by number: `Supt Directive - Outings Risk Mitigation 6.006
    11-15-24.pdf`, and `Superintendent-Directive-8.041-6.029-6.006-8.014-Personal-Searches-2023.06.26.pdf`.
    A hospital does not issue a directive modifying a policy it has repealed. The PDF is
    unpublished; the policy is operative. Under this repo's overriding rule — *could not check
    is never reported as is not there* — that is an unavailable source, not an absent policy.
  - **`oha-osh-6-001`** (Patient Transfers) — the string `6.001` appears in **zero** of the 544
    live library paths, and there is no folder. Nothing cites it. Consistent with withdrawal.

  Measured by re-querying the library through `ingest_policies._sp_pdf_rows`. No document was
  removed in this PR.

- 2026-09-04 — **DAS codes 260 and 588 identified as the same reorganization class #212
  fixed for DAS code 258** (#354). `link_budget_codes.py`'s own `REORGANIZED` table already
  named all three codes as affected by this staleness, but only 258 carried the research;
  260 (State Fire Marshal) and 588 (Early Learning) now do too. Confirmed: ORS 476.020(1)
  establishes the Department of the State Fire Marshal (HB 2927, Oregon Laws 2021, ch. 539 —
  the same act #212 read for 258), and ORS 326.430(1)(a) establishes the Department of Early
  Learning and Care (HB 3073, 2021 regular session). Chapter 837 was checked against OARD
  directly; chapter 414's OARD page could not be resolved to a `selectedChapter` id this
  session (retried 2026-09-04), so it is cited through three independent mirrors instead and
  recorded as "could not check" against OARD, not "confirmed" — **that one measurement is
  still outstanding, and #354 should stay open (or a narrow follow-up filed) for it rather
  than being treated as fully closed.**

  Both bodies stay `#212`'s one-row treatment (current statutory name as an `aliases` entry,
  no second row, no `enabling_authority` recorded — see the `oregon-military-department-
  office-of-emergency-management` row's `curator_note` for the full reasoning, referenced
  rather than repeated on the new notes). This is a deliberate departure from #354's literal
  Ask, which asked for `#212`'s *full* treatment on both rows (a new row for the standalone
  body, the predecessor marked superseded) — that reading is not applied here, following the
  precedent #212 itself set for 258 (one row, not two, on `main`); flagged for maintainer
  sign-off or an issue amendment rather than decided unilaterally.

  Citations recorded as verified prose on each row's own `curator_note`
  (`_meta/catalog/agencies.yml`) and cross-referenced from `link_enabling_authority.py`'s
  `MAPPED` table and `link_budget_codes.py`'s `REORGANIZED` table, rather than entered into
  `enabling_authority`, because doing so would derive (`src/derive_relation_kinds.py`) an
  `administered_by` relation onto each row's still-scraped, still-stale OAR-index placement —
  asserting exactly the administrative attachment each statute ends.

  Gates re-run: `derive_relation_kinds.py --check`, `catalog_agencies.py --check`,
  `link_enabling_authority.py --check`, `link_budget_codes.py --check` — all exit 0, tree
  clean.

### Removed
- 2026-08-31 — **`budget_agency_code` retired from the agency registry** (#177, the
  contract half of the two-step rename #175 began; parent #164 / ADR 0003). Deleted from
  all 80 rows that carried it, along with the sentence in the registry's own top-level
  `note` describing the pair. `das_agency_number` is now the only key the number is
  written under: `write_das_agency_number()` (`src/catalog_agencies.py`) writes one key,
  not two, and `link_budget_codes.py` writes and checks only that field. The equality
  assertion the deprecation cycle depended on (`deprecated-key-agrees`) is gone with the
  second key it compared; in its place, `catalog_agencies.py --check` gained
  `budget-agency-code-retired`, which fails any row where the old key reappears — proved
  by `--selftest`'s `budget-agency-code-reappears` case, which writes the key back onto a
  fixture row and asserts the rule fires.

  Confirmed safe before deleting: every one of the 80 rows carried both keys with equal
  values on the committed registry (verified directly against `_meta/catalog/agencies.yml`
  before this change), so no data was lost and no side was silently chosen. Re-verified the
  fleet against each sibling repo's `origin/main` immediately before this change
  (`git grep -l budget_agency_code origin/main`, run from a fresh clone of each repo):
  `oregon-budget` carries it only in its #37 dual-key detection guard
  (`build_joins.py:112,116`, which reads either key on purpose and needs no change), a code
  comment explaining the absence of a fallback (`link_agency_registry.py:375`), its own
  CHANGELOG, and tests asserting the deprecated key resolves to nothing
  (`test_agency_crosswalk.py`, `test_registry_join.py`); `oregon-kpm` carries it only in a
  comment pointing readers at `das_agency_number`; `oregon-stories` carries it only in
  comments and `test_the_deprecated_budget_agency_code_joins_nothing`, which asserts the
  deprecated key joins nothing. `oregon-counties`, `oregon-audits`, `federal-reference`,
  `oregon-legislature`, `oregon-collective-bargaining`, `corpus-gateway` and `corpus-chat`
  carry no occurrence at all. No repo reads the key for a live join.

### Fixed
- 2026-09-11 — **Code-review follow-up on #394/#348** (both below): `ingest_status.py`'s
  new restatement scan was O(N²) in the number of `src/*.py` files (`--check`/`--selftest`
  measured 15-16s each, up from 0.08s before #394 — every gate's 120s CI timeout was
  unchanged and untested against the new cost). Root cause: computing cross-module import
  visibility once per target module re-parsed AND re-walked every other file's AST each
  time. Fixed by parsing every source once and computing that visibility for every module
  in a single pass — new `write_site_scan.all_externally_referenced_names()`, batching what
  `externally_referenced_names()` does per-call. Measured after: 0.6s for `--check` and for
  `--selftest`, matching the pre-#394 order of magnitude. `catalog_oar.py`'s existing use of
  `externally_referenced_names()` (a fixed ~4-module list, not all of `src/`) is unaffected
  and still passes its own selftest.

  Also from that review: `ingest_status.py --check`'s OK line printed a hard-coded `0`
  restatements rather than the measured count (now `len(restatements)`); the two-word floor
  a partition can restate at (`_MIN_RESTATEMENT_SIZE`) rested on an ungated comment that no
  declared partition is narrower — `--selftest` now asserts it, so a future partition
  narrowing to one word fails the assertion instead of silently narrowing the rule's reach
  (see the #394 entry below for what the floor itself means and why it deviates from that
  issue's literal text); `backfill_ors_titles.patch_statute_file()`'s `ch_title` parameter,
  dead since #348 (documented as "accepted but no longer read"), is dropped — its one other
  caller (`backfill_ors_286_titles.py`) and all three `--selftest` fixtures updated to the
  5-argument signature; and one `--selftest` docstring described a failure mode (`0/3`) that
  does not match what the code it was documenting actually does when run RED (`n=2`,
  reproduced directly against the pre-#348 code) — corrected to describe the real cause.

  **Declined**: a Fowler "duplicated code" finding on `restated_vocabulary_sites()`'s two
  branches (real tree vs. a synthetic fixture, each with their own parse-or-skip loop).
  After the O(N²) fix above the two branches diverge further, not less: the real branch now
  builds a corpus-wide tree cache and calls the batch cross-module scan, while the synthetic
  branch parses one fixture with no cross-file concept at all. Unifying them would trade
  ~4 duplicated lines for closures/indirection describing what are now two different
  computations, not one rule stated twice — declined as a net readability loss, not a real
  duplication.

  Also: `.github/workflows/validate-frontmatter.yml`'s gate-count comment (checks/selftests
  in the PR-tier workflow) had drifted (42/36 measured stale, actual 43/37 after #348 added
  its two gates) — corrected; the runner-minute totals in the same comment were dropped
  rather than re-stated, since nothing gates them either and they would only go stale the
  same way. And GitHub issues #397/#398 (filed while doing #348's own work) shipped with
  zero labels and a sign-off line citing AGENTS.md's retired "open an issue, period" rule —
  both now carry a topic label (`bug`; #398 also `ready-for-human`, since it needs a human
  to hand-verify text against a snapshot) and cite the actual current exception relied on.
- 2026-09-11 — **#348: `backfill_ors_titles.py` had never been run against the full
  backlog — 1,443 stale catalog section titles, pre-existing, confirmed present on `main`
  before this PR's own changes.** Triggered by code review of #341/#346/#288, which found
  two rows (`171.992`, `221.928`) carrying garbage-suffixed titles despite a CHANGELOG entry
  calling them "hand-verified" — measured false against `backfill_ors_286_titles.FIXES`.

  **Reviewed a sample of the 1,443 diffs before running it for real, per the issue's own
  ask; re-classified exactly, not sampled, in code review afterward.** *(Correction: an
  earlier draft of this entry gave 1,424 / 11 / ~19, which sums to 1,454 for a change that
  touches 1,443 rows — an arithmetic error, not a second measurement. The numbers below are
  a full classification of all 1,443 diffs — `old_title`/`new_title` compared directly
  between `_meta/catalog/ors.yml` at this commit's parent and this commit — not a sample.)*
  1,431 complete a citation range `parse_toc()`'s #286/#292 xref fix now resolves correctly
  where the stale catalog entry was truncated mid-range (`'Definitions for ORS 100.301 to'`
  → `'...to 100.320'`); 12 replace a bare all-caps heading fragment the catalog held instead
  of the section's real catchline (`'BRIBERY'` → `'Misuse of confidential information'`), of
  which 2 (`453.185`, `723.498`) newly acquire `parse_toc()`'s pre-existing (not new, not
  worse) practice of gluing a following section-group heading onto a title when nothing
  separates them. How many **already-committed** titles carry that same glued-heading shape
  depends on the pattern used to detect it — narrower and broader reasonable heuristics
  measured on this same catalog range from the low hundreds to several thousand — so no
  single count is restated here as precise; see #397 (filed rather than guessed at here,
  since fixing `parse_toc()` itself is a different, unscoped change) for the actual glued
  example and what would fix it at the source.

  **Found and fixed a live bug in `backfill_ors_titles.py`'s own patch logic while running
  it for real**, not `parse_toc()`'s: `patch_statute_file()`'s At-a-glance-line match
  embedded the CURRENT catalog's chapter title, but 1,180 of 1,429 already-ingested files
  being patched carry an OLDER chapter title in that line (chapter titles have since been
  enriched in `ors.yml` with nothing re-syncing this line) — the mismatch made the search
  string not found, silently leaving `title:`/the `#` heading correctly patched while the
  At-a-glance line kept the stale section title, a NEW three-way disagreement this
  module's own patch would have introduced, not one it found. A second, related bug hit 5
  more files whose chapter title itself holds parentheses (`"Certain Executive Branch
  Departments (incl. DAS)"`, chapter 184) breaking a naive `[^)]*` capture. Both fixed by
  matching only the section-title portion of the line and preserving whatever chapter-title
  text the file already has (`src/backfill_ors_titles.py`'s `patch_statute_file`), proved
  against fixtures reproducing each drift in a new `--selftest` (red before green: the
  first fix watched failing at `n=2` of 3 occurrences patched, the second at `n=2` for a
  different reason — a regex that stopped at the WRONG close-paren rather than not matching
  at all).

  **Result**: `python3 src/backfill_ors_titles.py --check` — 1443 → 0 diffs. 1,425 of 1,429
  already-ingested statute files fully patched (`title:` frontmatter, `#` heading, At-a-
  glance line all three); 16 rows `backfill_ors_286_titles.FIXES` protects, correctly
  skipped; 4 files left untouched and reported (0/3 matched, safe no-op) because their own
  committed frontmatter title had already drifted to the single word `"and"`, independent
  of the catalog and unrelated to this bug — filed as #398.

  `backfill_ors_titles.py --check` and a new `--selftest` (proving `patch_statute_file`
  against the two drift shapes above) are now wired into CI as `tier=pr` gates
  (`tests/gates.py`), closing the issue's own "what to decide" ask for CATALOG-vs-SNAPSHOT
  drift: that backlog no longer silently regrows. A second, narrower drift stays ungated on
  purpose: nothing in this repo compares an already-ingested statute FILE's own `title:`
  against its catalog row, so the 4 `"and"`-titled files #398 names will not be caught again
  by CI even after a human hand-corrects them and something later re-drifts one the same
  way — deciding what that comparison should tolerate (a hand-edited title legitimately
  differing from the catalog on purpose, vs. drifted) is exactly the judgement #398 asks a
  human to make on these 4 rows first.

  Regenerated the derived-view chain per AGENTS.md (this PR touches the ORS catalog):
  `link_graph` → `scan_external_citations` → `build_freshness_data` /
  `build_authority_explorer` / `build_topic_map` → `build_freshness` →
  `detect_mechanical --write` → `build_conflict_candidates_data` → `build_conflict_coverage`
  / `build_statute_fan` / `build_agency_graph` → `build_governor_priorities_data` /
  `build_policy_age`.
- 2026-09-10 — **#351: `enabling-authority-review.yml` was stale — regenerating it with
  `link_enabling_authority.py --propose` surfaces a new tier-1 candidate for the dietitians
  board.** Found while closing #211/#220, when that PR reverted its own review-sheet
  regeneration to keep this unrelated candidate out of its diff. ORS 691.485(1): "There is
  established, within the Health Licensing Office, the Board of Licensed Dietitians to advise
  the office with regard to the regulation of dietitians." Moved
  `oregon-health-authority-health-licensing-office-board-of-licensed-dietitians` into MAPPED
  in `src/link_enabling_authority.py`, ran `--apply` to write `enabling_authority: ORS
  691.485` into the registry, then `src/derive_relation_kinds.py --apply` to bring its
  relation under `oregon-health-authority` from `undetermined` to `administered_by` (basis
  `reviewed-enabling-authority`). `link_enabling_authority.py --check` and
  `derive_relation_kinds.py --check` both went from failing (reproduced against a freshly
  regenerated sheet: `derive_relation_kinds.py --check` disagreed with the committed
  `undetermined` relation) to exit 0. The full derived-view chain
  (`link_graph`/`scan_external_citations`/`build_freshness_data`/`build_authority_explorer`/
  `build_topic_map`/`build_freshness`/`detect_mechanical`/`build_conflict_candidates_data`/
  `build_conflict_coverage`/`build_statute_fan`/`build_agency_graph`/
  `build_governor_priorities_data`/`build_policy_age`) was checked and found already current
  — this one relation is not an input any of them derive from differently.
- 2026-09-10 — **#394: the AST scan that found #336's three ingest-status restatements was a
  one-time review technique, run by hand, never turned into a gated rule** — so a fourth
  restatement the same shape would sail through uncaught. `ingest_status.py` gains
  `restated_vocabulary_sites()`/`check_restatements()` (`ingest-vocabulary-not-restated`,
  wired into the existing `ingest_status.py --check` gate), which walks every other
  `src/*.py` module for a literal tuple/set/list restating two or more
  `INGEST_STATUS_VALUES` words in production code — reusing `write_site_scan.walk_production`
  / `externally_referenced_names` (#339) rather than a second AST walker, so a fixture inside
  some OTHER module's own `selftest` (`seed_oar_watch.py`, `review_queue.py` both widen the
  shared partition this way to prove they notice) is excluded the same way #339 already
  proved, not misreported as a new restatement.

  **Deliberate deviation from the issue's literal text**: the issue asks for "a literal
  tuple/set whose members are all ... words" with no size floor, but this rule only fires at
  two-or-more words (`_MIN_RESTATEMENT_SIZE`) — no partition this module declares is
  narrower than that (`HELD_INGEST_STATUSES`, the smallest, has two), and a single-word
  literal like `review_queue._REGISTRY_STATUSES = ("needs_registry",)` names one status for
  one purpose rather than restating a slice of a partition. That premise is now gated, not
  just commented: `--selftest` asserts every declared partition is at least
  `_MIN_RESTATEMENT_SIZE` words, so the day one narrows to one word this rule fails instead
  of silently going blind on the shape it exists to catch.

  **Found a real fourth restatement running it**: `catalog_oar._FETCHED_STATUSES =
  ("ingested", "renumbered")` — byte-identical to `ingest_status.HELD_INGEST_STATUSES`, hand-
  typed rather than imported, agreeing with the declaration only because nobody had widened
  `HELD_INGEST_STATUSES` yet. Now imports `HELD_INGEST_STATUSES` directly. No committed data
  changed; `_NOTHING_FETCHED_STATUSES` (derived from it) is unchanged in value.
- 2026-09-10 — **#339: `catalog_oar.py`'s `FIELDS` table declared each field's `writers` and
  gated none of it.** `FieldSpec.writers` (added by #334) read like a declared, gated fact
  — "`ingest_oar.py` is the only writer of `path`" — but nothing checked it: adding a
  writer tomorrow that assigns a key its `FIELDS` entry does not name it for would pass
  silently.

  Added the AST-scan half `ingest_status.ingest_vocabulary()` already demonstrates for one
  field (`status`), widened to all twelve and to the three write shapes this repo's four
  writer modules actually use: a literal-key subscript assignment (`r["path"] = ...`), a
  dict literal (`{"number": num, "status": "not_ingested"}`), and — `reingest_oar.py` and
  `legal_status.py`'s shape for every multi-key group they write — `for key, value in
  zip(KEYS, ...): row[key] = value`, where `KEYS` is a module-level tuple of key-constants
  resolved back to strings rather than a literal at the write site itself. Missing that
  third shape would have reported both modules as never writing anything they write this
  way. Two new gated rules, `writers-declared-not-observed` and
  `writer-observed-not-declared`, both directions of the same comparison
  `check_writers()` makes against `observed_field_writers()`'s scan of
  `catalog_oar.py`/`ingest_oar.py`/`reingest_oar.py`/`legal_status.py`'s own source, wired
  into `catalog_oar.py --check` (already a `tier=pr` gate; no new gate needed).

  **A real trap found and closed along the way**: a naive whole-module AST walk reads a
  test fixture's synthetic row dict (`{"number": "1-001-0001", "status": "ingested", ...}`,
  built to feed `check_row_shape`/`reingest_one` a fake row) as indistinguishable from a
  real write, and also reads `FIELDS = {...}` itself (a dict literal whose keys are exactly
  the row keys this scan looks for) as a write. Excluding functions by a `_proof_*`/
  `_fixture*` naming guess caught most of these but missed two real ones —
  `reingest_oar.py`'s `_row` helper and `ingest_oar.py`'s
  `_renumbered_out_exists_stamps_path` — so the exclusion is computed from each module's
  own call graph instead (every top-level function reachable only from `selftest`/
  `cmd_selftest`, to a fixed point), and `FIELDS` is excluded by name. Verified against the
  real four files: every field's declared writers now agree exactly with what is actually
  observed, in both directions.

  **Review response (same day):** the ~250-line AST-scan itself moved out of
  `catalog_oar.py` into its own module, `src/write_site_scan.py` — general-purpose Python
  source analysis with nothing OAR-specific about it, the same reason `check_rule_ledger.py`
  and `repo_lib.assigned_string_constants` each got their own home rather than living inside
  the first module that needed them; `catalog_oar.py` keeps only `WRITER_MODULE_PATHS`,
  `observed_field_writers()` and `check_writers()`. Two more findings closed there:

  - The module-local "reachable only from `selftest`" call-graph walk misclassified a
    function as test-only whenever its only NAMED caller inside its own module happened to
    be `selftest` — true of a real production function some OTHER module imports and calls,
    same as a true fixture. Measured live: `legal_status.resolve` (imported by
    `ingest_oar.py`, `enrich_oar.py`) and `catalog_oar.display_note` (imported by
    `review_queue.py`) were both this shape, and a write added inside either would have
    passed `check_writers()` green with zero findings — reproduced end to end before this
    fix. `write_site_scan.externally_referenced_names()` now scans every other file a caller
    hands it for `from module import name` / `module.name` references and excludes those
    names from test-only classification, no matter how the function's own module reaches it.
  - `.setdefault("key", ...)` and `.update(key=value, ...)` / `.update({"key": ...})` are now
    recognized write shapes (no live use in the four writer modules today, so this closes a
    latent gap rather than a live one).

  `catalog_oar.cmd_check()`'s two questions — does the given catalog's row shape pass, and do
  the real four writer files agree with `FIELDS` — were also coupled: passing a fixture
  catalog via `catalog_path` still ran `check_writers()` against whatever the real committed
  `ingest_oar.py`/`reingest_oar.py`/`legal_status.py` happen to say today, so an unrelated
  syntax drift in those files could turn a `--selftest` fixture proof red for a reason that
  proof's own text never named. `check_writers()` now runs only from `cmd_check()`'s no-arg
  (real CI) path; the real-files comparison is still proved directly in `--selftest`,
  unconditionally, so no coverage was lost.

  A stricter version of the scan — attribute a key write only through an object already
  proven to carry the row's identifying field (`number`) — was tried, to close a real
  false-positive mode (an unrelated dict reusing a declared field's name as a key; measured
  at 39 of 51 unconstrained findings not a row field at all) and reverted: `ingest_oar.py`,
  `reingest_oar.py` and `legal_status.py` all mutate a row `number` was set in ELSEWHERE (at
  discovery, once, never rewritten — `FIELDS`'s own comment on `number`), so the constraint
  made every one of their real writes as invisible as the false positive it was meant to
  catch. Left unconstrained, with the false-positive mode named in `write_site_scan.py`'s own
  module docstring instead, so the next such failure is diagnosed there first rather than
  rediscovered.
- 2026-09-10 — **#336: the held/not-held ingest-status partition was still restated in
  three readers #333 did not reach.** `ingest_status.HELD_INGEST_STATUSES` is the one
  declared partition (`ingested`, `renumbered` are held; the rest are not), but
  `seed_oar_watch.held_rules()`, `review_queue.py`'s catalog scan, and
  `reingest_oar.REFUSAL_REASONS` each carried their own literal tuple restating some slice
  of it — agreeing with the declaration today only because nobody had added a seventh word
  yet. Two concrete gaps, not just theoretical drift: `review_queue.py`'s tuple and
  `reingest_oar.py`'s `REFUSAL_REASONS` both omitted `needs_registry` — a row quarantined on
  an agency-registry gap never reached REVIEW.md, and a re-ingest legitimately refused for
  that reason was reported as if `needs_registry` were an invented word.

  `ingest_status.py` now declares two more partitions the same way it already declares
  `HELD_INGEST_STATUSES` — a `_..._BY_VALUE` dict covering every word in
  `INGEST_STATUS_VALUES`, so a new word with no answer in either dict is a `KeyError` at
  derivation time, not a silent gap: `REVIEW_QUEUE_INGEST_STATUSES` (does this not-held
  status reach a human) and `INGEST_REFUSAL_REASONS` (may `reingest_oar.py` record this as
  why a re-ingest refused). All three readers now import rather than restate:
  `seed_oar_watch.held_rules()` reads `HELD_INGEST_STATUSES`, `review_queue.py`'s new
  `oar_review_items()` reads `REVIEW_QUEUE_INGEST_STATUSES`, and
  `reingest_oar.REFUSAL_REASONS` is bound directly to `INGEST_REFUSAL_REASONS`. No
  committed data changed — the real corpus has no `needs_registry` rows yet — this closes
  the gap for the day one is written.

  **Review response (same day):**
  - `reingest_oar.py` bound the partition at IMPORT time (`REFUSAL_REASONS = ingest_status.
    INGEST_REFUSAL_REASONS`), the one reader of the three that did not re-read it per call —
    a proof widening the shared partition (the same shape the other two readers' own
    selftests use) could not have caught a regression back to a hardcoded tuple, because
    widening `ingest_status.INGEST_REFUSAL_REASONS` afterward would not have moved this
    reader's already-bound alias. `check_recorded()` now reads
    `ingest_status.INGEST_REFUSAL_REASONS` directly at the use site, and `--selftest` gained
    the same widen/narrow proof the other two readers carry — verified red against the old
    alias shape, green against the fix.
  - `review_queue.py` was reaching REVIEW.md for `needs_registry`, but into the
    "renumbered / repealed rules (auto-resolved — verify mappings)" section, whose heading
    and remedy ("OARD served a different rule number, spot-check the mapping") is not true
    of a registry quarantine — a different defect with a different fix (correct
    `_meta/catalog/agencies.yml`, not verify a mapping). It now gets its own section, printed
    even at zero, naming the actual remedy (`catalog_agencies.py --refresh` or the missing
    `oar_name`).
  - `review_queue.py`'s `cmd_selftest()` hand-rolled its own fails-list/print scaffolding
    instead of `repo_lib.Checks`, and the predicted drift was already live: its printed
    verdict claimed "2 rule(s) declared, every one watched firing" while asserting three
    (now seven, with the registry-bucket proofs above) conditions. It now uses `Checks` like
    every other `--selftest` in this repo, so the count is derived from what actually ran.
    The `tests/gates.py` entry naming this gate is renamed too — it said "the shared
    held/not-held partition," which is `HELD_INGEST_STATUSES`, not the review-queue
    partition this gate actually watches.
  - `ingest_status.py`'s own "WHAT THIS MODULE OWNS" docstring list and `cmd_check()`'s
    success line still named only the held/not-held partition after this ticket added two
    more (`REVIEW_QUEUE_INGEST_STATUSES`, `INGEST_REFUSAL_REASONS`) — both now name all
    three, word counts included. The three partitions' derivation (`tuple(v for v in
    INGEST_STATUS_VALUES if _X[v])`, written three times, plus its own completeness check
    duplicated a fourth time in `--selftest`) is now one `_partition()` helper that asserts
    completeness at derivation time rather than only when someone remembers to test it.
  - The AST scan for a literal tuple/set of ingest-status words declared OUTSIDE
    `ingest_status.py` — how #336's own issue found the three restatements this ticket
    removed — was not adopted as a gated rule. It still isn't: a fourth restatement
    reappearing is not yet caught mechanically, which is named here rather than left
    implied. Filed as #394 rather than folded in here, the same reason #339 was filed
    separately from #334.
- 2026-09-10 — **#383: `check_updates.py --refresh` could write a manifest baseline
  `corpus-detect-changes` would never reproduce.** `check_group()` derived the byte-hashing
  `fmt` from a source's url extension only, never its own declared `format:` field — a
  second, incomplete copy of the precedence `corpus_toolkit.sources.changes._format_for`
  applies to the identical question when the drift detector computes the same source's hash.
  Live example: the 13 DEQ Internal Management Directives are served from
  `DocumentStream.ashx?uri=N` (`_meta/sources/department-of-environmental-quality-policies.
  yml`) and declare `format: pdf` because the url does not self-describe; `--refresh` hashed
  them as html while the detector reads `format:` and hashes them as pdf, so a baseline this
  tool wrote could disagree with the one it is meant to match on the very next run.

  **Review response (same day):** the first fix re-implemented the detector's precedence as
  a second, verbatim copy inside `check_updates.py` — the identical "one fact spelled in two
  places" shape #383 itself was filed over, this time with only a comment, not a gate,
  asserting the two agreed. `_source_format()` is gone; `repo_lib.source_format()` now binds
  `corpus_toolkit.sources.changes._format_for` directly (the seam `repo_lib`'s header already
  declares, the same way `citation_schemes.py` imports the toolkit's private `_SCHEMES`
  rather than restate it), and `check_group()` calls that one name. The selftest proof was
  rewritten too: it used to compute its "expected" hash via `repo_lib.content_hash` — the
  same wrapper the code under test calls — so it could pin `check_updates` against itself but
  not detect a divergence from the detector's own formula. It now imports
  `corpus_toolkit.repo.content_hash` and `corpus_toolkit.sources.changes._format_for`
  directly, independent of anything `check_updates.py` wraps, and asserts the baseline
  `check_group()` writes equals what those two toolkit calls compute for the same source —
  verified red against the pre-review-response code and green against the fix.

  Also corrected: **"the two can no longer restate the question differently" overclaimed
  what shipped.** `repo_lib.content_hash` had no `watch` parameter at all, so a *watched* json
  source's baseline would still have been computed two different ways (the detector's
  `content_hash(raw, fmt, patterns, watch=s.get("watch"))` vs. this repo's watch-blind
  wrapper) — latent, not live (`grep -rn 'watch:' _meta/sources/*.yml` finds no source using
  it today), but the claim was broader than the fix. `repo_lib.content_hash` now forwards
  `watch`, and `check_group()` passes `s.get("watch")` through, closing that gap too rather
  than leaving it for the day a source declares one.

  No baselines were re-seeded by this change — that is a re-ingest concern, not a
  checker-code one.
- 2026-09-10 — **`catalog_ors.py`'s `_RECOVERED_TAIL_CAP` (2000 chars) was unmeasured
  against real corpus data** — the review of #346's fix built a synthetic chapter that
  reaches it and reproduces the garbage-suffixed-title failure mode #346's thread measured
  and rejected. Measured against all 569 committed ORS chapter snapshots
  (`_meta/catalog/ors.yml`): 523 are ordinary (the density-cut match is a body
  reoccurrence), 38 carry no "EDITION" token so `parse_toc` returns `[]` before the
  recovered/ordinary decision point is ever reached, and 8 reach `parse_toc`'s
  RECOVERED-last-entry branch at all (171, 186, 191, 199, 221, 237, 306, 358) — of those
  8, only 4 (171, 186, 221, 306) survive `parse_toc`'s own downstream filters into the
  catalog, and in every one of the 8, `_catchline_end` stops at the ALL-CAPS-heading or
  standalone-"Note" marker well under the cap — **zero reach `_RECOVERED_TAIL_CAP`
  itself**. Per #349's own decision tree, that means no new heuristic is warranted (a
  third boundary rule invented without corpus evidence to validate it against repeats
  #293's mistake); two synthetic `--selftest` assertions now pin today's fallback
  behavior on the issue's own worked example — one on the entry's title (which the
  ordinary 160-char truncation determines, not the cap, so it is insensitive to the cap's
  value) and a second calling `_catchline_end` directly against a markerless tail, which
  pins the cap's literal value and goes red the moment `_RECOVERED_TAIL_CAP` moves away
  from 2000 — so a future change to the cap is a deliberate edit of an assertion rather
  than a silent behavior change (#349).
- 2026-09-10 — **`reingest_oar.py`'s fetch-slice-flow-hash pipeline was hand-copied at
  three call sites** (`reingest_one` itself, `check_document`'s byte-identical re-run
  check, and the selftest fixture that builds "what a re-fetch would compute"). A new
  `_as_reingest_one_would_compute(raw, doc_id) -> (full_text, sha)` runs `snapshot_text ->
  snapshot_slice -> flow_to_lines -> content_hash`, in that order, in one place;
  `check_document`'s partial copy (it starts from an already-snapshotted text, not raw
  bytes) shares the slice/flow half through a new `_slice_and_flow(doc_id, text)`. Pure
  refactor — proved byte-identical before and after by hashing `reingest_one`'s actual
  output for a synthetic fixture both before this change and after (`bbdba1c7…` /
  `8e1cb927…`, unchanged). The refactor also moved the selftest fixture's own
  before/after comparison onto the same shared helper on both sides, which made it
  self-consistent by construction rather than an independent check; a golden SHA-256 pin
  on the helper's output for a fixed fixture (`7bb5988d…` full text, `b1684b84…` hash) now
  carries that guarantee instead, re-derivable in the repo rather than resting on this
  session's transcript (#290).
- 2026-09-10 — **`refresh_document` destroyed the frontmatter of any document whose
  `conversion_notes` wraps over more than one line.** The substitution was
  `re.sub(r'^conversion_notes: .*$', ..., flags=re.M)`, which replaces the *first line* of the
  scalar and leaves its indented continuation lines behind as orphaned text. The result is not
  valid YAML — the document's frontmatter stops parsing at all, which is how it was found:
  `parse_frontmatter` raised on `schedule-forestry` immediately after re-ingesting it.

  **76 documents are exposed** — every retention schedule carries a multi-line
  `conversion_notes`, because the extractor writes a paragraph naming exactly which running
  headers it stripped and what it deliberately left alone. Any of them re-ingested through this
  path would have been silently corrupted; two were, in this branch, and are restored and re-run
  through the fixed code.

  The pattern now consumes the whole scalar (`(?:\n[ \t]+\S.*)*`). Frontmatter keys sit at
  column 0, so any following indented line belongs to the scalar being replaced.

- 2026-09-09 — **Every ingester's fetch went out under a browser's name.** `ingest_lib.fetch`
  is the single point the nine ingesters that reach the network go through (`ingest_oar`,
  `reingest_oar`, `ingest_eo`, `ingest_policies`, `ingest_ors`, `ingest_ors_renumbering`,
  `ingest_constitution`, `catalog_ors`, `check_updates`). It sent
  `Mozilla/5.0 (executive-regulatory-frameworks updater; ...)` — a browser's name with ours
  demoted to the comment — over bare `urllib`, with no rate limit between requests to one
  host and none of this corpus's declared TLS supplements. It now delegates to
  `corpus_toolkit.sources.fetch.Fetcher` (ADR 0016), which sends
  `OregonAI-CivicCorpus/<version> (+<this repo>; public-records archival)`, completes the
  declared chains, and spaces requests to a host by `min_interval`. One `Fetcher` is built
  lazily and shared process-wide, because its rate limiting is per-instance state and nine
  importers sharing the name have to share the host clock to mean anything.

  Behaviour change for callers: a non-2xx now raises (`Refused`/`Challenge`, both
  `FetchError`, or httpx's `HTTPStatusError`) rather than returning a body — the same shape
  `urllib.error.HTTPError` already gave them, so the existing `except Exception` handlers in
  `refresh_document` and friends are unchanged. Found while preparing the ~191-document
  re-ingest queue: that campaign is 191 fetches at agency servers, and they should not go out
  under a name that is not ours.
- 2026-09-02 — **#338: a renumbered OAR row whose served target's file already existed on
  disk never got its `path` recorded.** `ingest_oar.py`'s `out.exists()` branch gated the
  `r["path"]` write on `served == num`, so a row like 125-800-0005 (served as
  128-030-0005, whose file another row already wrote) recorded `served_as` but not where
  the document lives. `path` is now stamped from `out` in that branch regardless of the
  `served == num` status gate. Fixture in `--selftest` (`_renumbered_out_exists_stamps_path`)
  runs `cmd_ingest` itself against a temporary catalog/group/rules tree rather than
  re-deriving the expected path by hand, and delegates to the real `repo_lib.oar_rule_path`
  via its documented `root=` parameter (#334) instead of a hand-rolled copy.

  In wiring the fixture through the real `cmd_ingest`, found it calling
  `repo_lib.division_status` without that name ever being imported into `ingest_oar.py` —
  a pre-existing `NameError` on any live nonempty-chapter `--ingest` run, invisible until
  now because nothing had exercised that path through the real function. Added the
  missing import as part of this fix. The 3 catalog rows this bug had already left with a
  stale or missing `path` (`_meta/catalog/oar.yml`) were hand-corrected to match what the
  fixed code writes.
- 2026-08-30 — **#341: `stated_census.py --check` had no floor, so a document's tagged-figure
  coverage could drop to zero and the run stayed green.** A stated figure, or a whole
  glossary entry, deleted outright removes it from `glossary_blocks()`'s scan — not an
  untagged-figure failure, since there is no longer a figure there to call untagged. Per
  AGENTS.md's "before gating a figure, ask whether it should exist," the floor is not a
  hand-maintained expected-count in prose; it is derived: the new `coverage-has-not-regressed`
  rule compares each PATH's accounted-for figure count (tagged or marked, matching or not)
  against that same path's text as of `repo_lib.resolve_base_ref()` (merge-base with
  origin/main, else HEAD~1 — now shared with `changed_content_files`'s own resolution rather
  than a second copy) and refuses a run whose coverage dropped. A path new since that ref, or
  a ref git cannot read, has nothing to compare against and is reported as such rather than
  left indistinguishable from a floor that held. `--selftest` proves it against the exact
  mutation #341's own repro used (a `**Term**:` header reworded to plain prose) and against a
  grown-coverage case that must NOT fail.

  Two gaps closed by code review before this landed further. (1) `repo_lib.committed_text()`
  used to report "nothing to compare against" for a path RENAMED in the same commit range —
  measured: copying `CONTEXT.md` to a new name and deleting a whole glossary entry from the
  copy, then `--check`ing the new name, exited 0 with "no comparison available," the exact
  silence this rule exists to close; the same edit in place correctly failed. Fixed: it now
  asks `git diff -M` for a committed rename pairing the miss, and reads the OLD name's text
  at the base ref instead of giving up (`--selftest` proves it against a disposable git repo,
  never the real corpus). (2) the failure message named a specific cause — a reworded or
  deleted `**Term**:` header — that is USUALLY not what actually happened: measured over
  every one of CONTEXT.md's 47 `**Term**:` headers and all 5 `##` section breaks, rewording or
  deleting one leaves the accounted count unchanged in every case tried, because
  `glossary_blocks()` merges that content into the PRECEDING entry rather than dropping it
  (real exception, not exercised by today's content: a term that is the FIRST one after a
  `##` break, with no earlier sibling to absorb the overflow). The message and both
  docstrings now say what is actually likely (a figure or an entry's whole body deleted) and
  name the header case as the narrower exception it is.
- 2026-08-30 — **#346: `catalog_ors.py`'s `parse_toc` could drop a chapter's own last TOC
  entry.** The TOC/body boundary is found by density — the first >600-char gap between
  section-number matches — and the match at that boundary was always excluded as though it
  were a body reoccurrence of an earlier entry. When a chapter's genuinely last TOC entry is
  itself followed by a large gap (no nearby cross-reference to its own number keeps density
  high past it), that exclusion silently dropped the entry instead. Measured against all 569
  committed `_meta/snapshots/ors-chapter-*.txt`: 4 chapters affected — 171 (`171.992`), 186
  (`186.520`), 221 (`221.928`), 306 (`306.815`) — with 565 chapters producing byte-identical
  catalogs before and after. Fixed by only excluding the boundary match when its own section
  number is already claimed by an earlier bound; when it is not, it becomes one more entry,
  bounded by its own catchline's end (`_catchline_end`) — the first of an ALL-CAPS
  part/subpart heading or a standalone "Note" marking editorial marginalia — rather than
  running on into chapter furniture the way an earlier, rejected version of this fix did
  (documented in #346's own thread). `_meta/catalog/ors.yml` gains the two entries this
  latent bug had kept out of a fresh catalog run entirely (`186.520`, `306.815`).
  `171.992` and `221.928` were ALREADY in the catalog (`catalog_ors.py` only ever adds a
  section not already known to a chapter, so this fix's own diff to `ors.yml` never touched
  either row) — code review measured that claiming they were "hand-verified" was false: both
  carried the exact garbage-suffixed title (heading and/or "Note" marginalia glued onto the
  real catchline) this fix's own `--selftest` now asserts must not exist, and neither is in
  `backfill_ors_286_titles.FIXES`, the repo's actual record of a hand-verified row. Backfilled
  those two titles alongside this fix, from the same corrected `parse_toc`, the same way
  `backfill_ors_titles.py` (unrelated, pre-existing, and untouched by this fix) would for any
  other stale catalog title — `_meta/catalog/ors.yml`, and `statutes/ors-171.992.md` /
  `statutes/ors-221.928.md`'s `title:` frontmatter, `#` heading, and "At a glance" line, are
  all now the clean, `anchor_ok`-agreeing title. `backfill_ors_titles.py --check` still fails
  on 1443 unrelated stale catalog titles (unchanged by this fix, present before it too) — a
  pre-existing backlog outside this issue's scope, tracked separately (#348).
- 2026-08-30 — **#288: `generated-views-nightly`'s six gates no longer rolled up into any
  aggregate check.** After #268's shard split, the nightly-only job ran under its own name
  with nothing depending on it, so a nightly gate failure was visible only to whoever opened
  the Actions run. `generated-views` now depends on `generated-views-nightly` too, with its
  schedule-vs-PR skip handled deliberately in the fan-in step (a `skipped` result is accepted
  ONLY for that one job, and ONLY on a non-schedule/workflow_dispatch event — every other
  result, and every other dependency, keeps the original uniform rule) rather than folded into
  the per-shard loop. `shard_generated_views.py`'s stale-`needs:` check used to compare
  against shard jobs only, which would have flagged this exact, legitimate dependency as
  nonexistent; a new rule requires the fan-in to depend on `generated-views-nightly`
  whenever that job exists. `check_all.py` already covered the nightly job's six gates
  locally (#329, confirmed here); this closes the CI-side gap.

  Code review measured what the stale-`needs:` check's first fix admitted: comparing
  `needs:` against every real job the workflow defines (not just shard jobs) accepted the
  ONE dependency #288 actually needed, but also silently accepted a `needs:` entry naming
  any other real job — including the fan-in depending on ITSELF (a cycle GitHub would
  refuse to even run) or on `frontmatter` (real, but completely unrelated) — three of the
  four shapes the original rule caught, gone. Narrowed to the actual allowed set: a shard
  job, or `generated-views-nightly` while it exists, nothing else. Also fixed: the fan-in's
  own green-summary line counted a correctly-skipped `generated-views-nightly` among the
  jobs that "succeeded" ("all 2 dependency job(s) succeeded" when only 1 ran), and its
  qualifying clause was split across two `echo` statements, printing as a truncated
  sentence — now one accurate line either way. Also recorded: the job-level
  `timeout-minutes: 80` cap had no
  measured basis — `gh run list`/`gh run view` against the only real history the job has (it
  did not exist as a separate job before #268's split) finds 3 scheduled runs since then, two
  completing all six steps in 13.2 and 19.5 minutes and one failing partway at 19.7 minutes;
  the cap comfortably covers that with the generous, rarely-firing margin #268 asks for, so it
  is left unchanged with the measurement now recorded in its comment.

- 2026-08-30 — **#295 found `ingest_ors.py`, `ingest_eo.py`, `ingest_policies.py` and
  `ingest_constitution.py` writing a fabricated `last_verified`/`verified_by` value at
  ingestion time (AGENTS.md rule 6: those fields are the human reviewer's alone to set, at
  approval); this closes it with a fix AND a gate, not just the fix.** All four generators
  now write both fields empty, matching the two OCR scripts (`ocr_fallback_eo.py`,
  `ocr_promote.py`) that already did it correctly. Every document across the affected
  content roots carrying the fabricated value from those four generators is un-stamped back
  to empty — a verification claim nobody made is worse than an honestly empty one, whatever
  the count.

  The gate is `src/verification_stamp.py` (`--check`/`--selftest`, wired into CI): an AST
  scan of every `src/*.py` except itself for a write to either field that is not the
  literal empty string. A review of this fix found and closed three gaps in the gate before
  it landed: (1) its field-value regex matched only `"..."`, missing the single-quoted
  spelling this corpus's own retention-schedule generator (780b192a53) already writes and a
  bare-unquoted spelling nothing stops a future generator from using — proved live with two
  synthetic evasion scripts that passed `--check` clean before the fix; (2) its population
  was `SRC.glob("ingest_*.py")`, a name-prefix filter that excluded `ocr_promote.py` and
  `ocr_fallback_eo.py` — the gate's own docstring names them as the correct exemplars — and
  a live mutation of `ocr_promote.py` to write a fabricated stamp passed `--check` clean
  under that population; the population is now every `src/*.py`, with the gate excluding
  only itself (the one file whose job is to talk ABOUT this shape); (3) widening the AST
  walk to a bare-value match introduced a false-positive path of its own (an f-string's
  interpolation boundary visited twice by `ast.walk()`, `_joinedstr_child_ids()`), caught
  by this fix's own adversarial testing and closed before landing, not left for a later
  review. `--selftest` now proves all of the above, including that a module explaining this
  rule in its own docstring cannot fail it by quoting the forbidden shape in prose.

- 2026-08-28 — **Code review of #281 found five fabricated or inverted figures in the
  commit that added the Oregon Hemp Commission's registry row, two of them load-bearing
  evidence quoted in the commit's own message and therefore uncorrectable there** (this
  repo's convention, established by prior commits in this cluster, is a new commit, never
  an amend). The row itself and its `enabling_authority: ORS 571.406` were sound and are
  unchanged; every correction below is to PROSE that mis-stated a re-measurement, not to
  the registry's own data.

  **Restated, because it cannot be corrected in place.** `180bb020b9`'s message states its
  evidence that the Hemp Commission has no OAR chapter as "`grep -in hemp
  _meta/catalog/oar.yml` returns nothing." Run against the mirrored catalog, that command
  returns THREE hits — `MARIJUANA AND HEMP TESTING`, `INDUSTRIAL HEMP`, and `CANNABIS
  CONCENTRATION LIMITS & HEMP PRODUCT REGISTRY` — none of them a `chapter:` title, and no
  chapter numbered 609 exists in `oar.yml` at all. The conclusion (`oar_chapter: null`) is
  correct; the quoted command is not the one that supports it. The evidence that does: no
  `chapter:` entry in `_meta/catalog/oar.yml` is titled for the Oregon Hemp Commission. The
  same message's opening paragraph also inverts the OAM 70.10.00 join it answers — it says
  21 of 22 OAM-named commissions have a registry row "(the 22nd, Alfalfa Seed, also carries
  one)". OAM 70.10.00's `60310` heading names exactly 22 commissions and Hemp (609) is one
  of them; `grep -i alfalfa` over the mirrored OAM returns nothing, so Alfalfa Seed is not
  in OAM's list at all and cannot be its 22nd name. Issue #281 and ADR 0003's amendment
  both state the join correctly ("21 that match OAM's list plus the Invasive Species
  Council"); the commit is the one place it reads backwards. A third commit-message claim
  does not survive re-measurement either: the message calls the `--propose` regeneration of
  `_meta/catalog/enabling-authority-review.yml` "required to confirm the matcher's own read
  of the new row" — `propose()` skips every slug already in `MAPPED` (`src/
  link_enabling_authority.py:522`), and the same commit put `oregon-hemp-commission` into
  `MAPPED` first, so the regenerated sheet carries no Hemp entry in either `candidates` or
  `no_candidate` and never produced an independent read. The tier-3 determination rests
  entirely on the implementer's manual reading, which is permitted for a `MAPPED` entry —
  the corroboration claim just did not happen. And the same message undercounts what
  `--propose` dropped: it says "5 already-decided entries," a direct diff of the sheet
  before and after shows 6 (`secretary-of-state` out of `candidates`, plus
  `legislative-assembly`, `office-of-public-defense-services`, `office-of-the-governor`,
  `oregon-military-department` and `saif-corporation` out of `no_candidate`) — legitimate
  drops, every one already carrying a reviewed `enabling_authority` on the base branch, so
  this is a miscount and not a lost review item, but worth naming because `secretary-of-
  state` is the one that left `candidates` on a `verdict: ''` row, which reads at a glance
  like an undecided item being discarded.

  **Fixed in place**, because these live in files rather than in commit-message prose:
  `_meta/catalog/agencies.yml`'s top-level note stated "null on 14 of the 19 chapterless
  rows" through a whitespace-only re-wrap of that exact sentence in the same commit that
  made the true count 15 of 20 — measured directly (20 rows carry `oar_chapter: null`, 15
  of those carry no `source_url`) and confirmed against `--check`'s own live "(20
  chapterless)" report, which the note contradicted in the same run that printed it. Fixed
  at the source of truth, `REGISTRY_NOTE` in `src/catalog_agencies.py`, and carried into the
  committed YAML by re-serializing the same `cat` dict through the same `yaml.safe_dump`
  call `cmd_refresh()` uses (diff against the previous commit: one line). The `FIELDS`
  doc-comment on `oar_chapter` carried the identical stale "19" one screen up in the same
  module, fixed alongside it. `src/link_enabling_authority.py`'s new `#281` comment claimed
  "none of its 34 catchlines" for ORS 571.400 to 571.501; the mirror holds 37 sections in
  that range (`ors-571.400.md` … `ors-571.501.md`), every one bracketed to the same 2021
  session law, so all 37 belong to the act — fixed to 37.

  **The wider sweep AGENTS.md already applied.** The commit correctly moved AGENTS.md's two
  inline counts from 189/4 to 190/5, which is the discipline this cluster of tickets keeps
  asking for — it just did not reach the other places carrying the same live counts.
  Re-measured and corrected in the same modules `#279` already fixed once for the shape of
  this exact drift: `src/expand_oar_name.py` ("189 is `len(organizations)`" → 190, "19 of
  those rows" → 20; its gated "170 chapter pages" sentence is untouched, since the chaptered
  count did not move), `src/catalog_oar.py` (two sites: "186 of the 189" → "187 of the 190",
  and the `--selftest` fixture docstring's "19 rows hold none" → 20), `src/agency_profile.py`
  and `src/name_readers.py` ("186 of the 189" → "187 of the 190" in both), `src/
  enrich_oar.py` ("all 189 rows today" → "187 of the 190" — this one was already inaccurate
  before #281, predating the three rows #168 gave an established name that differs from the
  OAR title; corrected to the true figure rather than just bumped), `src/
  record_name_basis.py` (two sites: "189 rows are carrying..." → 190, and its own "189 total
  rows" cross-reference to the gated sentence → 190), `src/build_policy_gap.py` ("returned
  for all 189" → 190), and `src/link_enabling_authority.py` (three further sites: "107 rows
  carry a reviewed enabling authority... four have been" → 114 and five, matching the live
  `MAPPED`/`STATUTORY_NAMES` table sizes; "189 OAR titles... 189 false statements... the 107
  by pattern-matching" → 190/190/114; "81 of 189 bodies" → "81 of 190" — the compound-name
  count itself did not move, since the new row's name carries no comma). Left alone as dated
  narrative, per this repo's own convention for text that records what was true at a
  specific past point rather than a live claim (`docs/adr/0004`'s two Amendment sections,
  and this file's own older entries): `link_enabling_authority.py:16`'s "matched 78 of 189
  bodies" describing the module's very first matcher attempt, and `:100`'s "63 of 189
  bodies have no candidate" describing the review sheet's state before three later tickets
  each closed part of that gap — both are history, not a claim about today's registry.

  **`note-numbers-current`, a new `check_registry()` rule**, closes the gap that let the
  "14 of the 19" sentence pass: `note-covers-fields` (#185) only proves every `FIELDS` name
  is mentioned somewhere in the registry's own top-level `note`, and `note-agrees-with-
  refresh` only proves the committed note matches the `REGISTRY_NOTE` literal — neither
  reads a number, so `REGISTRY_NOTE` going stale on its own, as it did here, passed both.
  The new rule extracts the note's "null on N of the M chapterless" claim
  (`NOTE_CHAPTERLESS_RE`) and checks it against `chapterless_source_url_census()`, computed
  from the committed rows the same run — the same shape as `#279`'s
  `chapter-page-count-current`, one field over. OPTIONAL, not required: the phrase is
  checked only when present, so the synthetic `--selftest` fixture (built to name every
  `FIELDS` key, never to be the real prose) does not need to carry it. Watched failing
  first: temporarily disabled the new check, re-ran `--selftest`, and got `FAIL
  note-chapterless-count-stale: expected a [note-numbers-current] failure, got
  [Failure(rule='note-agrees-with-refresh', ...)]` — confirming the new `_case_` actually
  exercises the new rule rather than piggybacking on an existing one — then restored it.

  **Two decisions recorded on the new row itself, in `curator_note`, rather than left
  silent.** First: the row's slug carries no `department-of-agriculture-` prefix (ADR 0003:
  no compound `Parent, Child` OAR name to split), so after this row the registry has 23
  rows matching that slug prefix and 24 rows whose `relations` target
  `department-of-agriculture` — measured, and no longer the same number; ADR 0003's
  amendment reasons in terms of "the registry's 23 Department-of-Agriculture rows" and a
  future reader re-deriving that sentence needs to know which join it meant. Second: OAM
  70.10.00 numbers this body 609 — stated in the same commit's own first paragraph — but
  `das_agency_number` stays unset, because `link_budget_codes.py` (the field's single
  writer) has not reviewed it and #281 closes only the OAR-index name gap, deliberately
  leaving the `das_agency_number` join at ADR 0003's standing "23 numbers matching no body"
  report (confirmed unchanged: `link_budget_codes.py --check` still reports 80 codes
  mapped; mapping 609 would drop that to 22, contradicting the ADR's own "still 23" claim
  from earlier the same day).

  **One pointer added to `docs/adr/0003`**, as a new dated `## Amendment` section rather
  than an edit to existing text, per that file's own append-beside convention: its
  2026-08-28 amendment says, in the present tense, that nothing has admitted the Oregon
  Hemp Commission "because the registry carries no row for it to admit" — true when
  written, false a few hours later the same day once `180bb020b9` landed. The new section
  says so and points at the citation that actually applies (ORS 571.406, not 576.062); the
  original sentence is left exactly as drafted.

  Gates, all re-run on this change:

      python3 src/catalog_agencies.py --check          -> 190 rows against 16 declared
                                                            fields; 287 curated value(s) and
                                                            18 manual row(s) survive a
                                                            simulated --refresh; chapter
                                                            pages: 170 of 190 (20
                                                            chapterless); enabling authority:
                                                            114 recorded, 76 not looked at
                                                            yet; name: 5 enabling-authority,
                                                            185 unverified-oar-title
      python3 src/catalog_agencies.py --selftest        -> 77 violation(s) demonstrated
                                                            failing, 18 name resolution(s)
                                                            proven (was 76; +1 is
                                                            `note-numbers-current`'s new
                                                            case, not a second copy of an
                                                            existing one)
      python3 src/link_enabling_authority.py --check    -> 114 recorded, 0 reviewed with
                                                            none to record, 76 of 190 not
                                                            looked at yet; 5 of 114 reviewed
                                                            authorities carry a read
                                                            statutory name
      python3 src/link_enabling_authority.py --selftest -> 29 violation(s) demonstrated
                                                            failing (unchanged)
      python3 src/derive_relation_kinds.py --check      -> 45 of 82 bodies have a kind
                                                            derived, 37 undetermined; 3
                                                            proposed / 42 reviewed
                                                            (unchanged)
      python3 src/derive_relation_kinds.py --selftest   -> 6 violation(s) demonstrated
                                                            failing, 4 derivation proof(s)
                                                            held (unchanged)
      python3 src/link_budget_codes.py --check          -> 80 codes mapped, 2 deliberately
                                                            unmapped, 14 manual entries, 17
                                                            aliases (unchanged)
      python3 src/catalog_oar.py --selftest             -> selftest OK
      python3 src/name_readers.py --check / --selftest  -> both OK (unchanged census)
      python3 src/enrich_oar.py --selftest              -> selftest OK
      python3 src/agency_profile.py --selftest          -> selftest OK
      python3 src/build_policy_gap.py --check           -> policy-documentation-gap.html is
                                                            current
      python3 src/shard_generated_views.py --check      -> manifest and workflow agree: 68
                                                            gate(s) across 5 shard(s) (no
                                                            gate added or renamed — the new
                                                            rule lives inside an existing
                                                            gated step)

  Refs #281


- 2026-08-28 — **`AGENTS.md` and `CONTEXT.md` said all 44 decided relation kinds rest on
  `proposed-enabling-authority`, the CANDIDATE basis "nobody has read"; `--check` measures
  the opposite majority** (#277). Re-measured rather than trusted the ticket's own figures,
  per this cluster of tickets' standing rule that a number in a filing is a lead and not a
  fact: `python3 src/catalog_agencies.py --check` on this branch reports "the 44 decided
  kind(s) rest on: 3 proposed-enabling-authority, 41 reviewed-enabling-authority" — the
  ticket's own re-measurement confirmed, not superseded. 44 is the correct count of DECIDED
  kinds (`kinds: 37 undetermined, 0 part_of, 44 administered_by`, also unchanged), but both
  documents attached it to the wrong half of the proposed/reviewed split: `AGENTS.md:482`
  said "All 44 rest on `proposed-enabling-authority`"; `CONTEXT.md`'s **Relation basis**
  entry said "44 of the 81 kinds rest on the second today" (the second = `proposed-
  enabling-authority`, the weaker, unread basis). Both understated the registry's own
  quality: a reader trusting either sentence would conclude 44 of 44 decided kinds are
  still waiting on review, when 41 have already cleared it — the third time this cluster of
  tickets has found a hand-typed count going stale in prose (#219, #279, now this).

  Followed #219's own precedent exactly rather than re-deriving it: reworded both sites to
  drop the number rather than update it to today's, pointing at `relation_census()` — already
  live, already printed by `catalog_agencies.py --check` on every run — as the one place the
  split is counted, instead of adding a third hand-maintained copy for a future review to
  leave behind. Swept the same shape into `src/derive_relation_kinds.py`'s module docstring
  in the same pass (found while reading it, not part of the ticket's own two named sites):
  its "so 44 of the 81 children become `administered_by`. The other 37 stay `undetermined`"
  (line 32) and "37 undetermined rows are the correct answer" (line 39, seven lines later —
  measured with `git show dc59fec:src/derive_relation_kinds.py | grep -n`, not estimated)
  carried the same present-tense count-in-prose risk one level down, in the module CONTEXT.md
  itself names as the field's only writer; both are now number-free, pointing at the same
  `relation_census()`. Code review of #277 found the sweep still incomplete — a single grep
  for the ticket's own sentence would have surfaced it — and this commit closes the rest:
  `.github/workflows/validate-frontmatter.yml:563`, a hand-editable CI comment carrying the
  ticket's exact sentence ("44 of the 81 are derived from candidates NOBODY HAS READ") in a
  third live site — `shard_generated_views.py --check` gates the shard job NAMES there, not
  the comment's wording, so nothing blocked the edit; two more pins in
  `src/derive_relation_kinds.py` itself (the `_registry()` selftest fixture's "This is the
  37."/"The 44." row labels, and an illustrative "44 bodies administered by their parent" in
  `--check`'s own docstring, both pinning the exact counts the module docstring just stopped
  naming); and one in an inline comment inside `src/catalog_agencies.py`'s
  `relation_census()` ('A census reporting only "44 administered_by"'), inside the function
  the other three sites now point readers at. Each is reworded to describe the shape without
  pinning today's count, the same fix already applied to `AGENTS.md`/`CONTEXT.md` above.
  Left alone: `docs/adr/0004`'s own "so 44 of the 81 children become `administered_by`" (its
  Amendment section, 2026-08-21) and `CHANGELOG.md`'s existing 2026-08-21 entry for #173 —
  both read as dated decision/history narrative describing the state that motivated a
  decision already made, the same register as this file's own dated entries, which this
  repo does not rewrite for later data drift (#219's own stated distinction, applied here
  rather than re-litigated).

  **No new `check_registry()` or `derive_relation_kinds.py --check` rule.** Nothing in this
  tree parses `AGENTS.md`, `CONTEXT.md`, or a Python module docstring the way
  `note-covers-fields` (#185) parses the registry's own committed YAML — there is no seam a
  gate could attach to without building a markdown/docstring scanner from nothing to watch
  three sentences, and the split isn't a bounded invariant to assert (a review landing can
  move it in either direction on the census, not toward a fixed target `--check` could
  compare against). Removing the hand-typed number is the durable fix available today: with
  no digit left in the prose, there is no fact left to drift, and the next reader is pointed
  at the one live count rather than asked to trust a pinned one.

  Gates, all re-run on this change:

      python3 src/catalog_agencies.py --check         -> unchanged census, including
                                                           "the 44 decided kind(s) rest on:
                                                           3 proposed-enabling-authority,
                                                           41 reviewed-enabling-authority"
      python3 src/catalog_agencies.py --selftest       -> 76 violation(s) demonstrated
                                                           failing, 18 name resolution(s)
                                                           proven (unchanged — no rule added)
      python3 src/derive_relation_kinds.py --check     -> unchanged: 44 of 81 derived, 37
                                                           undetermined, 3 proposed / 41
                                                           reviewed
      python3 src/derive_relation_kinds.py --selftest  -> 6 violation(s) demonstrated
                                                           failing, 4 derivation proof(s)
                                                           held (unchanged)
      python3 src/shard_generated_views.py --check     -> manifest and workflow agree: 68
                                                           gate(s) across 5 shard(s) (no gate
                                                           added or renamed)

- 2026-08-28 — **AC4 of #185 ("the note is not regenerated wholesale on every write")
  closed as out of scope, not implemented** (#278). #278 was filed on the theory that the
  registry's own top-level `note` (`agencies.yml`, the prose above `organizations`) might
  carry hand-appended curator prose that `cmd_refresh()`'s wholesale rewrite would silently
  destroy, by analogy to `catalog_oar.py`'s genuinely different case (`INITIAL_NOTE`, #241:
  4,425 committed characters today against a 1,875-character floor, from real appended
  paragraphs). A first pass at the fix froze the whole note once any content existed and
  retired the regression guard `note-agrees-with-refresh` — reviewed and found to reproduce
  #185's own root cause one level up: **measured, not assumed, by walking every one of the 23
  commits that have ever touched `_meta/catalog/agencies.yml` and comparing each commit's
  committed `note` against that same revision's module literal, the committed field has
  NEVER once exceeded its era's literal** — byte-identical at HEAD and at the commit
  immediately before #185's own fix (5,260 == 5,260). No curator prose has ever lived in this
  field; the two rows people point to when describing "curator prose on the note" are
  `curator_note` entries (#178, chapters 419/950), a different, already-protected field.
  AC4 is closed by #278's own second named option instead: `cmd_refresh()` keeps writing
  `REGISTRY_NOTE` wholesale, `note-agrees-with-refresh` is restored exactly as #185 left it,
  and the decision — the top-level `note` is scrape-only and never a place for curator
  prose — is now explicit in `AGENTS.md` and `CONTEXT.md` (a new **Registry note** glossary
  entry), not merely implied by an equality check nobody explained.

  Gates, all re-run on this change:

      python3 src/catalog_agencies.py --check     -> 189 rows against 16 declared fields;
                                                       285 curated value(s) and 17 manual
                                                       row(s) survive a simulated --refresh
      python3 src/catalog_agencies.py --selftest  -> 76 violation(s) demonstrated failing,
                                                       18 name resolution(s) proven

- 2026-08-28 — **`assert_scrape_declared()` excluded `SCRAPED_KEYS` and `MERGED_KEYS` but
  not `PER_ROW_KEYS`, so a real `--refresh` `sys.exit`'d before writing anything, every
  invocation, on unmodified main** (#275). `scraped_entry()` writes `name`/`name_basis` on
  every row it builds — the PER_ROW pair that lets an established statutory name survive
  `preserve_name()` untouched while an unverified OAR title gets rebuilt — but the exclusion
  guard only knew about SCRAPED and MERGED, so `{'name', 'name_basis'}` came back
  "undeclared" every time, before any row could be written. Fixed by deriving the exclusion
  from `FIELDS` (`admitted = set(FIELDS) - CURATED_KEYS - MANUAL_FLAG_KEYS`) rather than
  naming SCRAPED_KEYS/MERGED_KEYS/PER_ROW_KEYS by hand at the one call site that needed
  their union — the same shape #182 fixed for `preserve_curated()`'s key order, and the
  shape this function itself had already gone stale under once, the day PER_ROW joined the
  other two origins and this list did not. Verified live, not only against the fixture:
  `--refresh` against oregon.public.law completed end to end, 189 rows in `organizations`,
  106.48s wall-clock (2026-08-28, this branch); the committed registry was restored
  unchanged afterward, since a network-dependent refresh's output is not this ticket's data
  to commit. A follow-up code review of this fix found a fabricated timing figure and two
  falsified claims elsewhere in the same commit and corrected them in place (no separate
  CHANGELOG entry — folded into this one, since nothing it changed is user-visible beyond
  what this entry already describes).

  Gates, both re-run on this change (before the #278 entry above, which changed the
  `--selftest` figure further):

      python3 src/catalog_agencies.py --check     -> chapter pages: 170 of 189 row(s)
                                                       carry oar_chapter (19 chapterless)
      python3 src/catalog_agencies.py --selftest  -> 75 violation(s) demonstrated failing,
                                                       18 name resolution(s) proven

- 2026-08-28 — **170 vs 189: `expand_oar_name.py` and `record_name_basis.py` still said a
  full `--refresh` re-fetches 189 chapter pages** (#279). `CHANGELOG.md` and
  `catalog_agreement.py` already said 170 — measured, not copied forward: **170 is
  `sum(1 for o in orgs if o.get("oar_chapter"))` over the committed `agencies.yml`, and
  the OAR catalog's own 170 `chapters` (`_meta/catalog/oar.yml`) is the SAME 170 chapter
  numbers, set-equal, measured directly rather than assumed**. 189 is `len(organizations)`,
  this registry's total row count; 19 of those rows carry no `oar_chapter` (a body sits in
  the registry because it EXISTS, not because it issues rules — CONTEXT.md) and are never
  fetched by a refresh. Re-derived from first principles rather than trusting either
  figure, because the ticket's own premise needed correcting too: OARD's `ruleSearch.action`
  dropdown lists 181 chapters — not the 362 #270 quoted for that same dropdown, which
  counted raw `<option>` tags rather than chapters; OARD prints two identical `<select>`
  elements (`catalog_oar.py`'s own `chapter_id_map()` fixture, measured 2026-08-27), so 362
  raw options over 181 chapters is 2 per chapter, and `chapter_id_map()`'s dict
  comprehension dedupes them to one entry per chapter — reconciled here (code review of
  #279), not merely noted as a coincidence: `CHAPTER_OPTION_RE.findall()` returns 2 matches
  per chapter over that exact fixture, collapsing to 1 in the resulting map, so 181 is
  `len(id_map)` (`catalog_oar.py:616`'s `ChapterNotListed(ch, len(id_map))`) and is the
  correct chapter count either way. 181 sounded like a candidate for "the real number"
  — but that dropdown is a fact about a THIRD thing (`catalog_oar.py`'s discovery source,
  OARD itself, since #283) and has no bearing on what `catalog_agencies.py --refresh`
  fetches, which still scrapes `oregon.public.law` (a 2026-07-19 decision, unchanged by
  #283 — the two catalogs serve different jobs and #283 only moved rule-content discovery).
  **The harder question — should a count like this live in prose at all (#219's shape,
  four files over)** — answered *no* for these two files: `check_registry()` gains
  `chapter-page-count-current`, reading the real text of both scripts (injected as a
  parameter, defaulting to the real files, the same shape `refresh_note` already uses) and
  refusing either a stale count or a rewording that drops the checked phrase entirely; the
  live figure is now also `chapter_census()`, printed by `--check` on every run beside the
  other censuses (`authority_census`, `name_census`) rather than pinned into two scripts'
  docstrings to go stale independently again. `CHANGELOG.md`'s own 170 (a dated historical
  entry, like the rest of this file) and `catalog_agreement.py`'s printed count (already
  computed live, `len(cat.get('chapters', []))`, never hardcoded) needed no change.
  `--selftest` grew from 74 to 75 demonstrations (three assertions under one:
  `chapter-page-count-current` stays quiet on a true count, fires on a stale one, and fires
  when the checked phrase is dropped entirely). Found and NOT fixed here, opened as
  #299: the same docstring in `record_name_basis.py` carries two more stale counts (189
  vs. the measured 185 `unverified-oar-title` rows; 107 vs. the measured 113 rows carrying
  a reviewed enabling authority) — a different pair of fields, outside this ticket's own
  acceptance criteria.

  Gates, all re-run on this change:

      python3 src/catalog_agencies.py --check     -> chapter pages: 170 of 189 row(s)
                                                       carry oar_chapter (19 chapterless)
      python3 src/catalog_agencies.py --selftest  -> 75 violation(s) demonstrated failing,
                                                       18 name resolution(s) proven
      python3 src/catalog_oar.py --selftest        -> selftest OK (unchanged)
      python3 src/catalog_agreement.py --selftest  -> 3 rule(s) declared, every one watched
                                                       firing; 2 guard(s) held (unchanged)
      python3 src/catalog_agreement.py --check     -> 170 chapter(s), 42,615 rule row(s)
                                                       (unchanged)
      python3 src/shard_generated_views.py --check -> manifest and workflow agree: 68
                                                       gate(s) across 5 shard(s) (no gate
                                                       added or renamed)
- 2026-08-28 — **A two-axis review of #268's own split found the fix strands every PR on a
  check that cannot report — the exact failure #268 exists to end.** Shards 1-4 lost the
  `corpus-toolkit` checkout and install that the pre-split job ran before every gate (only
  shard-5 kept it), so `citation_schemes.py`, `snapshot_identity.py` (x2), and
  `bulletin_report.py` (x2) die on `ModuleNotFoundError` / import-time failures across all
  four of those shards on every PR — reproduced by running the exact CI commands with
  `corpus_toolkit` import-blocked. Root cause was six jobs hand-repeating the same
  toolchain preamble, so a re-shard could (and did) leave one shard subtly less capable
  than its siblings; fixed by hoisting the preamble into one composite action
  (`.github/actions/generated-views-setup`) every shard and the nightly job now call, and
  by teaching `shard_generated_views.py --check` to assert every shard's non-gate setup
  steps are identical (`setup_steps_by_shard()`) and that the fan-in job carries
  `if: always()` — the two drifts that were invisible to the gate/manifest-parity checks
  #268 shipped. Also fixed: every shard's job-level `timeout-minutes` was smaller than the
  sum of its own step-level `timeout-minutes` (shard-5 by 1 minute on day one; shards 1-4
  by 16–39 minutes once the toolkit-install fix restored their real running time), so a
  broad slowdown — the "wall-clock grows with the gate count" scenario #268 is about —
  would trip the job cap before any single step could and report `cancelled` with no gate
  named, exactly the outcome #268's last acceptance criterion forbids; job caps are now
  comfortably above their step sums (shard-1/2: 45m, shard-3: 35m, shard-4: 55m, shard-5:
  20m) and nightly's own cap (30m → 80m) got the same treatment plus per-step timeouts on
  all six of its gates, none of which had any before. The `...and what we publish must
  name every chapter we mirror` step — an unconditional `echo`, unable to fail since the
  proof it named moved into the neighboring step — is deleted; the neighboring step is
  renamed `llms.txt must be current, and name every chapter we mirror` so it keeps
  reporting both proofs under one name instead of one gate satisfied vacuously by an echo
  (AGENTS.md: "A gate that cannot fail is worse than no gate"). The fan-in's six
  hand-duplicated shard-result blocks are now one loop over `${{ toJSON(needs) }}`, so a
  future re-shard only ever needs to edit the job's `needs:` list. Net effect on the
  manifest: 65 gates → 64 (the two llms.txt entries merged into the one step that actually
  runs), 760.4s → 673.5s serial; `shard_generated_views.py --check` and `--selftest` both
  pass against the committed files. Declined: rolling `generated-views-nightly`'s result
  into the `generated-views` required check, which the base job did on scheduled runs —
  out of scope per #268's own words ("nightly-only gates... not what a PR waits on") and
  reintroduces the skip-vs-fail handling the fan-in design deliberately keeps out of the
  PR-tier path; filed as #288 instead.

- 2026-08-28 — **`generated-views` was one 38.8-minute serial job against a 60-minute cap,
  headroom that only shrank as the gate count grew (55 to 71 in two days)** (#268).
  Branch protection requires a check named literally `generated-views`, so the fix keeps
  that name as a FAN-IN job — `needs: [generated-views-shard-1..5]`, `if: always()`,
  asserting every shard's `needs.*.result == 'success'` explicitly, so it goes red on
  shard failure, cancellation, AND skip alike (a plain `needs:` job is silently SKIPPED
  when an upstream fails, which is the "cancellation reads as somebody's choice" failure
  this exists to end, one layer up). The 65 PR-tier gates are bin-packed by measured
  seconds (longest-processing-time-first) into 5 parallel shards, committed as
  `.github/generated-views-manifest.yml`; `src/shard_generated_views.py --check` (a new
  gate, itself sharded in) fails the run if a gate in the workflow has no manifest entry,
  if a manifest entry names a gate nothing runs, if a manifest's stated shard disagrees
  with where the gate actually lives, or if a shard job exists that the fan-in does not
  depend on — enforced rather than reviewed. The two llms.txt gates
  (`llms.txt must be current` / `...and what we publish must name every chapter we
  mirror`) are co-located in one shard and now run as a single `build_llms.py --check
  --selftest` invocation, sharing the one full-corpus `build()` call both proofs need
  (measured ~86.7s combined vs ~173.6s as two separate steps); `build_llms.py`'s
  `selftest()` now accepts a pre-built text instead of re-walking the corpus itself.
  Every gate step carries its own `timeout-minutes` (computed from its measured seconds,
  generous margin) so a gate that runs long fails under its own name rather than the
  whole shard timing out anonymously; job-level `timeout-minutes` stays only as a
  backstop, per the ticket's "a hidden expiry date is what #267 bought time on." Also
  fixed in passing: four different steps in the old job shared the literal name
  `...and that rule must be able to fail` (after `provenance_spelling.py`,
  `results_page_documents.py`, `oar_watch_coverage.py`, and `seed_oar_watch.py`'s
  respective `--check` steps) — harmless to GitHub Actions, which does not require step
  names to be unique, but it broke the manifest's own use of step name as a gate's
  identity, so each now carries a distinguishing parenthetical. Measured, this branch,
  2026-08-28: 65 PR-tier gates (63 timed individually, all passing, plus the two
  shard-manifest-coverage gates below at their own ~0.1s, added after the timing pass),
  760.4s serial;
  bin-packed makespan 141.9s local, ~4.0 CI-minutes at the measured 1.7x slowdown — down
  from the old job's 38.8 CI-minutes, and flat as gates are added, since wall-clock is now
  set by the slowest shard rather than the sum of all of them. Nightly-only gates
  (`generated-views-nightly`; schedule/workflow_dispatch) are out of scope for the
  manifest by design and untouched in substance, only relocated to their own
  conditioned job.

- 2026-08-27 — **`CONTEXT.md` and the registry's own comments said all 189 rows carry no
  `enabling_authority`** (#219). The claim was written when the field landed empty (#170,
  2026-08-21) and never re-measured since: on this branch 113 of 189 rows carry a reviewed
  authority, not the 0 that five of the six sites first found implied, nor the 107 that
  both the ticket's own body and the sixth — `catalog_agencies.py:119`, rewritten in this
  same change — quoted, two stale snapshots of a count that moves every time a review lands
  (measured via `python3 src/catalog_agencies.py --check`). `catalog_agencies.py` already
  computes this figure live, in `authority_census()`, and prints it on every `--check` run;
  rather than pin a second, hand-maintained copy of it in CONTEXT.md's "Enabling authority"
  entry and five comments across `catalog_agencies.py` (the `FIELDS` declaration among
  them, which the ticket names directly), every one of those is reworded to state the
  three-state reasoning — an absent key never means a body has no enabling authority —
  without a number, pointing at `authority_census()` as the one live source instead. A
  two-axis review of that change found the identical present-tense claim standing,
  unmeasured, at six more sites across three more files: `src/link_enabling_authority.py`
  — the module CONTEXT.md itself names as the field's only writer — in both its module
  docstring and a `--selftest` fixture comment, `src/derive_relation_kinds.py`'s module
  docstring and an `audit()` comment, and `docs/adr/0004`'s amendment section, twice. All
  six are reworded the same way, except the ADR's two, which read as a decision record
  rather than a description of today's registry and are dated (2026-08-21, when the
  amendment landed) instead of stripped of a figure. The same review also caught a second
  defect the first pass had introduced in `catalog_agencies.py`'s RELATION_KINDS comment:
  its replacement sentence, "sits as a PROPOSED candidate," is false for 57 of the 76
  not-yet-reviewed rows, which sit in the review sheet's `no_candidate` list instead — a
  matcher finding nothing is a statement about the matcher, never a proposal (the sheet's
  own note, AGENTS.md, and CONTEXT.md's "Undetermined" entry all say so), and the comment
  now names both states rather than only the stronger one. No new `check_registry()` rule:
  nothing in this tree parses CONTEXT.md, an ADR, or a Python comment the way
  `note-covers-fields` (#185) parses the registry's own committed YAML, so there is no seam
  for a gate to watch prose through, and building one to watch twelve sentences across five
  files would be new, disproportionate machinery for a fact `--check` already reports on
  every run. `--selftest` is unchanged (74 demonstrations) — no rule was added or changed,
  only the prose describing existing ones.
- 2026-08-27 — **The agency registry's own `note` was stale, and nothing checked it** (#185).
  The top-level prose above `organizations` in `agencies.yml` — this file's self-description,
  read by three sibling corpora — drifted from 669 characters naming 4 of the then-14 row
  fields, through two more revisions that each still fell short (4,299 naming 9 of 13, then
  5,260 naming 11 of 15), to a field set that had since grown to 16 with `curator_note`
  (#178) while the note stayed at 5,260, unchanged: measured on this branch, `oar_chapter`,
  `source_url`, `aliases`, `note` and `curator_note` were declared in `FIELDS` and named
  nowhere in the note. Only a full `--refresh` — which re-fetches all 170 chapter pages
  `rules/` mirrors — rewrites the committed copy, so each prior ticket that
  changed the field set updated the note text in `cmd_refresh()`'s source but left the
  committed file behind, and nothing compared the two. `check_registry()` gains
  `note-covers-fields`: every key `FIELDS` declares must be named somewhere in the registry's
  own `note`, checked against `fields` itself rather than a second hand-maintained list, the
  same reason `CURATED_KEYS` is derived rather than restated. Both the committed note and the
  code-side literal `cmd_refresh()` writes are corrected to name all 16 fields and are now
  byte-identical, so a future `--refresh` costs this paragraph a zero-line diff rather than a
  reversion. `--selftest` grew from 71 to 72 demonstrations
  (`note-missing-a-declared-field`, watched failing against the real gap — `curator_note` —
  before the fix landed).
- 2026-08-27 — **`note-requires-manual` refused the scrape's own fetch report** (#178). The
  guard #178 added to stop a hand-typed `note` from being silently rebuilt away by the next
  `--refresh` fired on the wrong condition: it refused ANY `note` on a row that was not
  `manual`, including the three sentences `cmd_refresh()` itself writes onto ordinary
  scraped rows (a chapter page's title not parsing, its fetch failing, a chapterless
  group's children disagreeing on a name prefix) — so the first refresh to hit a parse or
  fetch failure would produce a registry `--check` rejects, with no correct fix short of
  deleting the scrape's own report of its failure or freezing the row `manual`. `note` is
  split by origin instead: it stays SCRAPED and holds only the three sentences the scrape
  writes (`note-scrape-shape` refuses anything else), and curator prose about a row gets a
  field of its own, `curator_note` (CURATED), carried across a refresh on ANY row by
  `CURATED_KEYS` — no `manual: true` required. The two hand-typed notes committed today
  (chapters 419, 950) move to `curator_note`. `--selftest` grew from 69 to 71 demonstrations
  (one existing case corrected to the new rule, two new proofs that `curator_note` — unlike
  `manual` — needs no whole-row protection to survive a refresh).
- 2026-08-27 — **43 DHS/OHA sources are being watched again** (#140, #264, ADR 0007).
  `sharedsystems.dhsoha.state.or.us` serves its leaf certificate without the intermediate
  linking it to a root, so every fetch failed strictly and, at 3.2% of the run, sat under the
  20% systemic guard: from 2026-08-05 those sources had **no drift detection at all** while
  every scheduled run reported `success`. `_meta/tls-chain/sharedsystems.dhsoha.state.or.us.pem`
  now supplies the intermediate for **that host only**. Verification is not relaxed —
  measured, the same certificate ALONE is refused, because the path must still terminate at a
  root the system already trusts. The 43 documents are unchanged: their `source_url` is
  correct, and each already carries `source_sha256` plus a committed snapshot. The `check-links`
  URL exclusion for the host is removed. First comparison after the outage: **all 43 unchanged**
  against their recorded baselines. Needs corpus-toolkit v1.31.0 (ADR 0012); all pins move.

### Changed
- 2026-08-23 — The Bulletin runs monthly, files one issue, and reports what disagrees with
  the hash (#231, ADR 0006). The last of #226–#231 and **the only one that acts outward**:
  `.github/workflows/bulletin-report.yml` runs `python3 src/bulletin_report.py` on the 6th
  of each month — the Bulletin's first **business** day is as late as the 4th — and files
  **ONE issue per run, never one per rule**. August 2026
  named 549 rule actions against a 25-issue cap, so per-rule filing is a way of reporting 25
  of them and dropping 524 on stderr, which is corpus-toolkit#67. The issue carries the
  counts by action and by corpus state, every filing the reader could not open, every
  renumber with no stated destination, **all 121 rules missing from a chapter this corpus
  mirrors BY NUMBER** rather than as a total, and the disagreement with hashing.
  **HASHING IS NOT REPLACED.** ADR 0006 rejected replacement because a silent upstream
  correction files no notice, so `scheduled.yml`'s `monthly-drift` job is untouched and
  `hash-drift-still-runs` fails if the `oar` group ever stops being hashed on that cron.
  **THE LOUD CASE IS GUARDED, AND THE GUARD IS DOING WORK RIGHT NOW.** *Moved with no
  filing* is the finding this whole series exists for and it is exactly what a stale
  baseline manufactures in bulk. A full `corpus-detect-changes --config _meta/corpus.yml
  --group oar` run on 2026-08-23 reported **484 changed, 0 fetch failures, of 484 checked**
  — #244, the OARD page footer's app version inside the hashed text. Named per rule that is
  **484 confident "changed with nobody announcing it" claims, none of them about a rule's
  text**; measured, the naive report emits exactly 484. So when more than a fifth of a
  group's compared sources move together the run reports **ONE group-wide move**, says how
  many rules it declined to name and why, and emits **0** per-rule claims — corpus-toolkit's
  ADR 0010 one level up, and the manufactured-absence failure inverted. The threshold is
  watched from both sides: 100 of 100 withholds, 1 of 100 is still named.
  **THE TWO SIGNALS WATCH DISJOINT SETS, AND THE REPORT SAYS SO INSTEAD OF GUESSING.**
  `_meta/sources/oar.yml` watches 484 **individual rule pages** in chapters 105, 122, 125
  and 128; the August bulletin named 534 rules in 35 other chapters; **the overlap is zero**
  (#247). So *filed but not yet served* is claimed only for a rule the manifest watches and
  the run compared, and the other **534 are reported as NOT CHECKED** — an absence from
  `changed-sources.tsv` is never read as an observation that the hash held still, and an
  absent drift file is reported as *the disagreement was not computed* rather than as no
  disagreement. **A run with nothing to report files no issue**, and `--check` fires that
  rule in both directions: a `should_file` that always says no satisfies the criterion by
  reporting nothing ever. **16 rules, every one watched failing** in `--selftest`, and the
  two the gate cannot be satisfied by reporting less — the body must NAME every unread
  filing and every one of the 121 coverage gaps — are fired against the committed worklist.
  **WHAT IT MAY DO IS BOUNDED**: `contents: read`, so it cannot push a commit; it writes no
  file in the repository and fetches nothing itself; it files at most one issue, idempotent
  by title against an exact scan of every issue in the repo (a full scan window is reported
  as *cannot tell* and refuses to file, rather than risking a duplicate); and `--file-issue`
  is the default of nothing, so every command typed by hand is a dry run and
  `workflow_dispatch` defaults to one.
  **A MONTH NOBODY RE-READ IS ITS LOUDEST FINDING.** The module reads the *committed*
  worklist and `check_bulletin.py` — the thing that fetches a new one — writes a file this
  job may not commit. Left alone, the September run would rebuild August's report, match
  August's issue title, print `already filed` and exit 0: a green run for a month nobody
  read, which is what a month with nothing in it looks like. `months_unread()` counts the
  bulletins published since the committed one and the issue **leads with the count**. It is
  deliberately a finding and not a `--check` rule — a gate that went red the moment the
  month turned would block every unrelated PR, which is #245's shape. Its proof was written
  and never called, and **the selftest reported OK anyway**: the two rules that compare
  `CHECK_RULES` with what the module emits cannot see an uncalled proof, because a finding
  raises no `Failure` and so no rule name goes missing. `orphaned_proofs()` closes that —
  it reads `selftest()`'s own syntax tree and fails on a proof nothing calls, watched
  failing on the very proof that went missing.
  Two gaps found and filed rather than worked around: the `oar` hash watch covers 484
  individual rule pages in four chapters, **disjoint from every rule the Bulletin names**
  (#247), and `changed-sources.tsv` lists only what changed, so a consumer cannot tell
  *unchanged* from *fetch failed* (corpus-toolkit#160) — the without-alarm section carries
  that hedge in writing rather than claiming an observation it does not have.
- 2026-08-23 — Amendments re-ingest automatically, and cannot reach a rule out of force
  (#230, ADR 0006). **The August 2026 bulletin (bulltnRsn 1761) filed 318 amendments against
  rules this corpus holds**, and one issue per rule was rejected against a 25-issue cap. ADR
  0006 splits the Bulletin's actions on whether they change a rule's TEXT or its FORCE: an
  amendment is a text refresh the provenance chain already verifies, so a human adds nothing
  by approving each one. `python3 src/reingest_oar.py --run` is that path — **306 rules
  re-ingested, 306 documents rewritten, 0 refused mid-run**.
  **THE 12 RULES THIS BULLETIN AMENDED *AND* TOOK OUT OF FORCE ARE REFUSED BY NAME**, not
  quietly skipped: 8 repealed, 4 suspended. `ingest_oar.py` used to write `status: current`
  as a hardcoded literal, and run over one of those it would resurrect the rule — a false
  statement about Oregon law, published under provenance with a source URL and a hash beside
  it. #228 moved that decision into `legal_status.resolve()`; this is the caller that made
  the gate necessary, and it cannot reach those rules by **three independent means**:
  `TEXT_ACTIONS` and `legal_status.FORCE_ACTIONS` partition `check_bulletin.ACTIONS` exactly
  (a new verb upstream STOPS this path rather than defaulting into it); the status arrives
  from the one writer and **there is no legal-status literal in the module**, which
  `legal_status.py --check` enforces against the syntax tree; and `refresh()` replaces the
  `## Full text` section and its provenance and **leaves every other field** — regenerating
  the document from the ingest template would satisfy "the rule was re-ingested" by deleting
  the 1,187 authority citations and relationship entries other tools put into just these 306
  documents.
  **THE 100 ROWS #229 MARKED ARE UNTOUCHED — 0 of their documents changed**, and
  `legal_status.py --check` still reports all 100 served by a document that agrees with them.
  `reingest_oar.py --check` reads the committed worklist and demands a re-ingest record for
  every text action filed against a held rule, so **it cannot be satisfied by a corpus that
  re-ingested nothing** — it was red on 306 rules before this ran. Every re-ingested document
  is verified against the snapshot committed beside it and **reproduced byte for byte** by
  re-running `refresh()` over that snapshot, so "re-running produces byte-identical output" is
  a gate rather than an observation. A page that has not moved is **not rewritten at all** —
  `retrieved` is the date those bytes were taken, not the date somebody last looked, which is
  `_meta/sources/oar.yml`'s `last_checked` — so a re-run is a no-op **on any later day and
  not only before midnight**. Two further full runs rewrote 0 documents and left the whole
  working tree hashing to the same git tree object.
- 2026-08-22 — A repealed or suspended rule is marked, never deleted (#229, ADR 0006).
  **The August 2026 bulletin (bulltnRsn 1761) filed 66 repeals and 34 suspensions against
  rules this corpus holds, and all 100 were served `current`.** Deleting them breaks every
  citation pointing at them — this corpus mirrors ORS sections that cite administrative
  rules — and leaving them publishes a repealed rule as current under provenance.
  `python3 src/legal_status.py --mark` derives each one from `_meta/bulletin-worklist.yml`
  onto its OAR catalog row and `python3 src/enrich_oar.py` stamps the documents from there,
  so **the catalog writes and the document reads**: 100 catalog rows written, **86 rule
  documents rewritten** (the other 14 already read `repealed`, derived from their own OARD
  History line before the Bulletin was ever read). Nothing was deleted — every row keeps its
  path and its ingest status, and `a-marked-rule-is-still-served` fails if one stops naming a
  served document.
  **A SUSPENSION IS NOT A REPEAL, and the shared schema enum cannot say what one is.** Its
  five words are `current | superseded | repealed | proposed | draft`; `repealed` is the only
  one that names a loss of force and it means a PERMANENT one, while every suspension Oregon
  files carries an end date — **185** History lines in this corpus read `temporary suspend
  filed …, effective … through …`, so writing `repealed` for one is a claim the corpus can
  disprove from its own committed text. Leaving `current` is worse in the other direction:
  CONTEXT.md defines the field as whether the rule is IN FORCE, and corpus-toolkit prints
  `current` with no warning while printing anything else as "not current text". So a
  suspension is stamped **`superseded`** — the strongest thing the enum can truthfully say —
  and the half it cannot say is carried beside it on the catalog row in
  **`legal_status_action`** (`repeal` | `suspend`), with **`legal_status_notice`** naming the
  bulletin a human opens to check the claim. The three keys arrive together or
  `legal-status-cites-its-notice` refuses the row, and `legal-status-derives-from-the-action`
  gates their agreement, because the status and the action are one fact written twice.
  The missing enum member is filed upstream as **corpus-toolkit#159** rather than papered
  over here.
  **A REPEAL OR SUSPENSION REACHES A PERSON.** ADR 0006 splits actions on whether they change
  text or force: an amendment is a text refresh the provenance chain already verifies and
  #230 re-ingests without asking, while a claim about force is not applied silently. `--mark`
  names every rule it changes, and REVIEW.md — the repo's standing list of items needing human
  intervention — gains all 100 under *Rules the Oregon Bulletin took out of force*, gated by
  `review_queue.py --check`.
  **THE RULE THAT CANNOT BE SATISFIED BY DELETING INFORMATION.** Every other rule here checks
  a row that exists, so stripping the three keys off all 100 rows would leave them all passing
  on a corpus publishing 66 repealed rules as current. `a-filed-force-action-is-recorded`
  reads the committed worklist instead and asks what the catalog is missing — measured on
  `main` it fires **100 times**, which is what retired the vacuity: `legal-status-agrees`
  shipped in #228 honestly reported as running over **0 rows**, and it now covers **100**.
  Its converse, `the-notice-names-the-filing`, refuses a row citing this month's bulletin for
  a filing that bulletin does not contain — a citation that does not support its claim is
  worse than none, because it looks checked.
  **THE CENSUS ALSO SEES A DECISION TABLE NOW.** `legal_status.py`'s scan found a legal status
  written to a key named `status`; a dict mapping something else ONTO one —
  `{"repeal": "repealed", "suspend": "superseded"}` — named no such key and was invisible,
  and that is the exact shape the next second writer takes. A mapping TO a legal status is now
  a site; a mapping keyed BY one is still a lookup that writes nothing. `--selftest` proves
  both directions, and `FORCE_ACTIONS` — this ticket's own table — is the second site the
  census reports against `src/legal_status.py`, the one writer.
  WHAT MARKING THEM COST IN THE DERIVED GRAPH, MEASURED RATHER THAN LEFT QUIET.
  `link_graph.py` has dropped a non-current rule's `implements` edges since long before this
  ticket, so marking the 100 removed **113** of them (57 from 26 repealed rules, 56 from 33
  suspended ones) and the **113** reciprocal `implemented_by` lines from **37** ORS statute
  documents. **No node was removed and no document was deleted** — all 76,313 graph nodes
  survive, every marked rule among them, and `resolve_citation` still returns each one with
  its full text. But that rule tests `status != "current"`, so in the graph a suspension is
  now indistinguishable from a repeal — the collapse this ticket forbids, one layer below
  where its proofs look. It is `link_graph`'s decision to revisit, not this ticket's, and it
  is filed as **#242** with the numbers rather than fixed here. One second-order effect came
  with it: ORS 456.625's rule fan-in fell from 90 to 74, crossing
  `build_freshness_data.UBIQUITY_MAX`, so `rule_predates_statute_amendment` went **4,603 →
  4,630** — 27 rules joined a review queue because a different rule was suspended.
  Not touched, deliberately: the **49** rules the catalog marks `not_served` with the note
  *"OARD page contains no rule number (rule likely repealed)"*. They are inference from
  absence, they predate this, and #225 keeps them as the acceptance test for this mechanism
  rather than part of it.

- 2026-08-22 — The Bulletin worklist stops collapsing two states into one (#227, #233,
  ADR 0006). Three places in `src/check_bulletin.py` reported one thing where there were
  two, all the same failure shape.
  **`in_corpus: true|false` becomes `corpus_state`, with three values.** A rule this
  corpus does not hold in a chapter it MIRRORS is a coverage gap; a rule in a chapter
  outside the selection is a boundary. The old field said "not held" to both. #227 was
  written believing the third state had never occurred — the measurement behind that
  built the mirrored-chapter set with a pattern matching `oar-*.md` against `rules/`,
  which holds chapter DIRECTORIES, so the set was empty and every rule fell outside it.
  **Re-measured against the 170 chapters `rules/` actually mirrors, 121 of August's 131
  not-in-corpus rules are missing from chapters this corpus mirrors: 74 adoptions, 43
  AMENDMENTS, 1 repeal, 3 suspensions.** An amendment means the rule existed and its text
  changed, so those 43 are a live gap in chapters this corpus claims to hold, and
  `--check` now prints all three counts on every run instead of one number over the last
  two. The field is RENAMED rather than widened: every value of a two-state field is
  truthy, so a consumer reading the new spelling off the old name would find every row
  held. The chapter set that decides between the last two states is itself checked
  against the corpus's own held rules — a chapter listing that cannot account for the
  documents on disk makes the gate REFUSE rather than file every missing rule as one
  this corpus never wanted, which is the exact measurement error above, caught.
  **A renumber records where the text went, or records that it could not.** `RENUMBER: X
  to Y` paired every number on the line with every verb (#233), so Y — where the text
  WENT — was filed as a rule that had itself been renumbered, and the move X made had no
  target at all; under `AMEND & RENUMBER: X to Y`, Y was additionally reported as
  amended. Rows now carry `renumbered_to`, holding the destination or the literal
  `unknown`, which is deliberately not spellable as an action: renumbered, renumbered
  with an unknown target and repealed are three states and only the last means the text
  is gone. Two filings naming different destinations for one rule used to be resolved
  silently in favour of whichever the table listed first; that is now recorded.
  The destination comes from the filing line and never from the OAR catalog's `served_as`:
  that field is ingest status, a record of the number OARD served THIS MIRROR a document
  under, and filling the Bulletin's silence from it would publish a mirror's bookkeeping
  as a thing the Secretary of State said.
  August filed **0 renumbers**, so this half is proved on fixtures alone and reported as
  such — July filed 64, 32 against rules held here.
  **The worklist says how much of the month it is.** `filings` and `unread_filings` are
  new, and they are what keeps a month whose filings could not be fetched from reading as
  a month in which little was filed — the substitution ADR 0006 exists to prevent, which
  the file itself had no field to record. An unread filing is NAMED, with the link a
  human would follow where there is one, and with the `reason` its rules are unknown:
  a filing the records app would not serve is re-fetched, a table row with no link is
  looked up by hand, an action line that ran off its own end is read by eye. All three
  ways of losing rules reach the FILE — a loss reported only on stderr is the notice
  corpus-toolkit#67 exists because nobody read.
  **Also fixed, both from #233 and both latent rather than occurring**: an action line
  wrapping onto the next line lost everything after the trailing comma, and a `<tr>` in
  the operative table that carried cells but no filing link was dropped where nobody could
  see it. Wrapped lines are followed; a promise the parser cannot keep and a row it cannot
  read are both recorded. And a filings table that yields ZERO filings now refuses, which
  `filing-table` could not catch — the mark stays in place while the row layout moves,
  and zero filings is also what a quiet month looks like.
  **A missed month is an error.** The Bulletin is monthly, so the months between the OAR
  group's last look upstream and the bulletin a worklist names are countable, and a
  worklist that skipped one is not stale by anything the file itself carries: it names the
  newest bulletin and every row in it is correct.
  `--selftest` proves **40 violations across 26 rules**, with **14 reader proofs held**
  (was 25 across 16, with 7). Every new rule was watched failing before it existed and
  again with its condition removed. Synthetic fixtures throughout — every OAR number is in
  chapter 999 or 998, which Oregon does not have — and the clean-month must-not-fire guard
  still holds, now over a fixture carrying all three corpus states and both kinds of
  renumber, because a fixture whose rules were all held could not tell a reader that keeps
  a gap and a boundary apart from one that collapses them.
  `_meta/bulletin-worklist.yml` was regenerated from bulletin 1761 rather than migrated,
  so its bytes come from the one writer: 549 rule actions from 159 filings, 0 unread.

- 2026-08-22 — A rule's legal status has one writer, and a gate that fails if a second appears
  (#228, ADR 0006). A rule document's `status` is corpus-toolkit's `current | superseded |
  repealed | proposed | draft` and it is a claim about Oregon law. It had **two writers**:
  `ingest_oar.py` wrote `status: current` as a hardcoded literal onto every one of the
  **36,953** rule documents it created, and `enrich_oar.py` derived the field from the newest
  action in the rule's own OARD History line — which is where the **2,031** documents reading
  `repealed` came from — and then COMPARED it in a nightly gate. That second writer was also
  an enforcer: once #229 records a repeal the Bulletin filed against a rule whose History line
  does not print one yet, the old enricher would have restamped the document `current` and
  failed the build for the Bulletin being right. And once #230 re-ingests amendments
  automatically, the ingester's literal would resurrect a repealed rule silently, publishing a
  false statement about Oregon law under provenance.
  THE DECISION MOVES TO ONE FUNCTION, `legal_status.resolve()`, and both modules become
  readers of it. The order of authority is fixed and asserted rather than described: a status
  **the Bulletin set** — carried on the OAR catalog row's own `legal_status` key — then a
  repeal in **the rule's own served History**, then **what the document already says** — the
  state **39** of the 36,953 rules are in, because OARD prints no History line inside them and
  "read no history" is a different thing from "read one that is not a repeal" — then
  `current`, which a fresh ingest may assert only where nothing better is known. **Nothing
  below the first step may override it**, which is the whole safety property #229 and #230 are
  blocked on.
  `legal_status.py --check` (CI, every PR, ~4 s) enforces it against committed data: exactly
  one module in `src/` may be marked WRITER, every other write of one of those five words says
  which corpus it belongs to, the two fields spelled `status` hold each other's vocabulary
  nowhere across all **37,007** OAR catalog rule entries, and where the catalog states a
  Bulletin-set status the document must agree. `--selftest` fires **9 unmarked or mismarked
  writes across 4 rules** and leaves **7 clean modules alone**, and it gates two things a
  second copy of a fact could otherwise hide: this module's copy of the ingest vocabulary is
  compared against what `ingest_oar.py` actually writes, read out of its syntax tree, and only
  a document's FRONTMATTER is read for a status — a rule's verbatim text can print `status:`
  at the start of a line.
  THE TWO THAT COULD ONLY BE SHOWN BY BREAKING SOMETHING were watched failing: reintroducing
  the ingester's literal makes the gate exit 1 naming both writers, and with the Bulletin step
  deleted from `resolve()` a
  real run of the enricher over a real committed rule turned `repealed` back into `current` —
  caught by `--check`, and **not** caught by `enrich_oar.py --check`, which agreed with the
  resurrection. **This change rewrites no rule documents**: `enrich_oar.py --check` reports 0
  drift across all 36,953, and the ingester's template renders byte-identical output.
- 2026-08-22 — `name` is the statutory name, and every registry row says whether it holds one
  (#168, ADR 0003). ADR 0003 calls this the risky half and took it deliberately: the
  registry's subject is the body, and a body's name is the one its enabling authority gives
  it. It is safe to land now because no consumer resolves against `name` any more — #187
  moved the two OAR-derived joins onto `oar_name` — and because `_meta/corpus.yml` now
  declares `plugins.issuing_body_name_fields: [name, oar_name, aliases]`
  (corpus-toolkit#128, shipped in v1.29.0, which this repo is pinned to). Without that
  declaration `issuing_body_profile` matches `name` alone: measured against this registry with
  every name promoted, **189 of 189 bodies become unfindable by their OAR name; with the three
  fields declared, 0**. The declaration lands in the same change as the promotion, which is
  what the toolkit's MIGRATION.md requires.
  THIS CHANGE INVENTS NO STATUTORY NAMES, and the point of it is as much the provenance as the
  values. Every row carries `name_basis`, which is one of two words and never absent:
  `enabling-authority` — a human read the body's enabling authority and recorded what it calls
  the body — or `unverified-oar-title`, which says nobody has established a statutory name and
  `name` still holds the OAR chapter title it was scraped with, unchanged. **4 of 189 rows are
  established and 185 retain an unverified OAR title**, against 107 rows that carry a reviewed
  enabling authority and could be read next. A row that quietly kept its OAR title while the
  field's documented meaning changed would be a false statement about Oregon law published
  under provenance, and it would be invisible, because the string does not move — so the two
  states are named, `catalog_agencies.py --check` reports both counts on every run, and they
  can never be the same state.
  THE CLAIM IS GATED IN BOTH DIRECTIONS. `statutory-name-basis` fails a row claiming an
  established statutory name with no enabling authority to support it — and a reviewed absence
  (`none: <reason>`) does not support it either, because a body reviewed as having no enabling
  authority has no section a name could be read off. The other half is what makes "no row's
  name is blanked" checkable rather than promised: a row recording `unverified-oar-title` must
  hold exactly its `oar_name`, so a blank, a truncation or a hand-written guess in `name` is a
  contract violation rather than something a reader has to notice.
  A STATUTORY NAME IS RESOLVED, NOT ASSERTED. `link_enabling_authority.py` gains
  `STATUTORY_NAMES`, the single writer of an established `name`, and `--check` requires the
  recorded name to appear in the mirrored text of the ORS section that body's reviewed
  authority cites. The four established today are the three the enabling-authority review
  itself handed to this ticket — ORS 684.130, 681.400 and 675.590 each open "There is
  established [the|a] **State** Board of ...", where the rules index prints "Board of ..." —
  plus ORS 674.305's Appraiser Certification and Licensure Board, where the statute and the
  rules index agree and the row's BASIS changes while its name does not. An authority form
  whose text this gate cannot read is REPORTED as unchecked rather than passed over.
  `name` IS NEITHER SCRAPED NOR CURATED, because neither is true of it: an established name is
  curation `--refresh` must carry across, and an unverified one is rebuilt from the chapter
  page so an upstream retitle still reaches it. `FIELDS` gains a `PER_ROW` origin for the case,
  `preserve_name()` reads the row's own basis to decide, and `name-origin` refuses any
  whole-field declaration of `name` or `name_basis` — declared SCRAPED, the survival
  comparison would skip the key and a reviewed statutory name would be replaced by a
  publisher's spelling with nothing reporting it. `scraped_entry()` now takes `oar_name`
  rather than `name`, and the refresh simulation replays the scrape from `oar_name`, because
  the chapter page's title is the only name the scrape can see.
  `src/record_name_basis.py` is the one-time migration that recorded `unverified-oar-title` on
  all 189 rows, re-runnable and idempotent in the shape `expand_oar_name.py` established.
  CONTEXT.md carries the final meaning of all three name fields plus the new *name basis*
  term, and `raw_index_name` gets an entry of its own rather than a mention in someone else's
  _Avoid_ line.

### Removed
- 2026-08-21 — `parent_slug` is retired from the agency registry (#174). Hierarchy lives in
  `relations` and nowhere else: the pointer is off all 189 rows, `FIELDS` no longer declares
  it, and because rows are checked against an ALLOWLIST, `catalog_agencies.py --check`
  refuses it under `declared-field` if it ever comes back — a permanent proof of that is in
  `--selftest` (`the-retired-pointer-comes-back`). Every in-repo consumer moved first.
  `build_policy_gap.py` rolls sub-divisions up to their root agency and
  `build_agency_graph.py` groups a sub-unit with its department, both now through
  `catalog_agencies.root_body()` / `parent_targets()` — the one place hierarchy is walked, so
  a rollup carrying rule counts and a rollup carrying a node colour cannot place one body two
  ways. THE ROLLED-UP TOTALS AND THE GRAPH ARE UNCHANGED: 93 agencies, 36,953 OAR rules and
  690 policy documents before and after, and 166 nodes / 8,088 edges / 15 coloured groups
  before and after. A BODY ITS SOURCES DISAGREE ABOUT IS NOT ROLLED UP — a body may hold more
  than one relation and ADR 0003 keeps that disagreement, so neither rollup picks one
  reading; the body stands as its own root and the count is published beside the totals (zero
  today). `agency_profile.py` no longer reads the pointer, which is an OUTPUT SCHEMA CHANGE:
  its `registry` block no longer carries `parent_slug`, and carries `relations` in its place.
  `src/expand_relations.py` is DELETED — its only input was `parent_slug`, so it cannot run
  once the field is gone, and ADR 0004's new amendment is where the record of what it
  derived, and how, now lives. `parent_chapter` stays, as the different fact it is (the
  parent's OAR chapter, scraped from the same tree), and `parent-agrees` now states it
  against the body the relations name — including the case one chapter cannot express, where
  two sources name two parents. `name_readers.py --check` gained a second gate: nothing may
  derive hierarchy by splitting the compound `Parent, Child` name, and a site that takes a
  registry name apart on a comma fails unless it is classified as deriving a NAME.
  A body the walk CANNOT roll up says so on its own record — `not_a_root` on the policy-gap
  row, `parents_disagree` on the graph node — because a total of zero is exactly what would
  hide the first one, and a row that looked like a top-level agency would be a wrong number.
  What the pointer used to witness is now COUNTED on every `--check` run: 65 of the 81
  placements are still stated twice (`parent_chapter` names the parent's OAR chapter), and
  16 rest on the relation alone because their parent holds no chapter — a deleted entry
  there is rebuilt by the next `--refresh` and reported by nothing in the file, which is
  said out loud rather than left to be discovered.

### Added
- 2026-08-22 — The Oregon Bulletin reader joins the gated modules (#226, ADR 0006).
  47 modules under `src/` carried the house `--check`/`--selftest` pair and
  `src/check_bulletin.py` carried neither, so the nine rules it already applied — three
  refusals, three reported filing failures, and the parsing distinctions that keep a rule
  number CITED in a filing's justification from being read as a rule the filing CHANGED —
  had never been watched fail. **`--selftest` now proves 16 rules able to fail across 25
  cases, with 7 reader proofs held**, against synthetic bulletin pages and synthetic filing
  text: no network, no read of the committed worklist, no read of the mirrored rules.
  Every OAR number in the fixtures is in chapter 999, which Oregon does not have, so a
  fixture can never be mistaken for a claim about a real rule's legal force.
  `--check` audits `_meta/bulletin-worklist.yml` offline, the way `review_queue.py --check`
  audits `REVIEW.md`: every rule it marks held has a document in `rules/` and is named by
  `_meta/catalog/oar.yml` (requested number or `served_as`), every rule it marks not-held
  has neither, the file says which bulletin produced it and when, and the `bulltnRsn` it
  writes twice — in the `bulletin` line and inside `bulletin_url` — must agree with itself.
  **The rule with teeth is staleness**: a worklist whose bulletin predates the OAR source
  group's own `last_checked` has left filings unread, and a repeal among them is served here
  as though nothing had happened. It fails on the July worklist this repo was carrying.
  THE MUST-NOT-FIRE GUARD IS PART OF THE PROOF. A month that read cleanly and the worklist
  it wrote must produce nothing at all, so a blanket "always report" cannot pass — and the
  fixture is the reader's OWN output, rendered and parsed back, so the writer and the checker
  cannot drift into two spellings of one file format.
  TWO THINGS IT REFUSES TO ANSWER rather than answering confidently. An index page whose
  layout moved and a bulletin page with no filings table both yield "no filings", which is
  also what a quiet month yields; and a checkout with no mirrored rules gets a refusal
  instead of every held row reported as drift. Could not check is never is not there.
  A systemic failure — more than a fifth of a month's filings unreadable — now writes
  NOTHING. It previously wrote the short worklist and then exited 1, so a run that knew it
  was missing an unknown share of the month overwrote the last worklist that was whole.
  Neither gate touches the network; fetching stays behind the mode that already did it,
  and both were verified with every socket blocked.
- 2026-08-22 — `_meta/bulletin-worklist.yml` regenerated against the **August 2026**
  Bulletin (bulltnRsn 1761), replacing July's: 549 rule actions from 159 filings, 418
  against rules this corpus holds, 0 filing fetch or parse failures. 84 adopt, 361 amend,
  67 repeal, 37 suspend.
- 2026-08-21 — The Oregon Constitution's drift signal names WHICH sections moved
  (#197, ADR 0005). The group is one source and one sha256 for the whole document, because the
  Legislature publishes all 18 articles on one page — so any amendment anywhere moves the hash
  and the raw signal says that SOMETHING changed and never what. That limitation is recorded
  once, in `_meta/sources/constitution.yml`'s `upstream_signal`, and
  `ingest_constitution.py --drift PAGE` is the diff it says has to do the work. It slices every
  one of the catalog's **371 section numbers** out of the candidate page and out of the
  committed snapshot through `repo_lib.snapshot_slice` — the same function the ingest published
  through and `corpus-verify-provenance` verifies through, so a difference is a difference in
  the section's text and never in how two callers cut it out. THE VALUE IS ENTIRELY IN THE
  DIFFERENCE: a section whose text is unchanged is not reported at all, because a report that
  named every section on any change would tell an operator exactly what the one hash already
  told them. THREE ANSWERS PER SECTION, which may never be collapsed into two — CHANGED,
  unchanged, and COULD NOT CHECK. The third is CONTEXT.md's overriding rule on the population
  where breaking it is worst: a section that cannot be sliced out of the candidate page is NOT
  a section Oregon deleted, and a heading that stopped parsing and a repeal look identical from
  here, so the report says which reasons it has (`no-slice-on-the-candidate-page`,
  `no-slice-on-the-committed-snapshot`) and refuses to guess between them. Its honest second
  half is reported alongside: a slice runs heading to heading, so a heading that stops matching
  drops its text into the PRECEDING section, and that neighbour really did change. The run
  exits non-zero whenever the page moved, including when no sliced section accounts for it —
  a page that moved with every section intact means the change is outside the text this mirror
  publishes, and reporting that as `ok` would be the quiet pass this closes. THE BASELINE IS
  THE SNAPSHOT THE SECTIONS ARE SLICED FROM, never the group file's copy of its hash: read
  the other way round, the report run against the committed snapshot itself would say
  `page CHANGED` with no section to account for it, sending an operator to diff a snapshot
  against itself. That the group records a different number is a real disagreement — the
  update-check cycle would be comparing fetches against a hash this mirror does not hold —
  and it is reported as its own finding. The committed
  DOCUMENTS are read as well as the committed snapshot, for the reason
  `link_enabling_authority.py --check` reads them: against a `constitution/` that is not there
  every section still compares equal, and the report would be a clean bill of health for
  documents that do not exist, so a mirror missing what the catalog claims makes the run REFUSE
  rather than answer. The catalog is the ALLOWLIST — the filesystem never defines the
  population. Given a path (the page an operator already fetched, or the committed snapshot)
  nothing touches the network. Four rules are proved failing in `--selftest`, and CI runs the
  report against the committed snapshot, where the honest answer is that nothing moved: a drift
  report that always fires is not a drift report. Also: the content hash of a page is now
  declared ONCE, `repo_lib.normalized_text_hash`, which `content_hash`, `hash_snapshot` and
  this report all read — a second spelling would let the report and the group's recorded
  sha256 disagree about whether the page moved.
- 2026-08-21 — A constitutional enabling authority is RESOLVED against the mirror, not merely
  read for shape (#196, ADR 0005's amendment). `link_enabling_authority.py --check` resolves
  all three of ADR 0003's forms against a mirrored document now: an ORS citation against the
  mirrored statutes, an executive order against the mirrored orders, and a constitutional
  article against the **339 mirrored sections** of the Oregon Constitution. The
  `form checked, not resolved` line is GONE from the report and the constitutional count moved
  onto `resolved against the mirror` — the class that line counted is empty rather than small.
  `Or. Const. Art. XVII, sec. 99`, ADR 0005's own example of a citation that was well-formed
  and unverifiable, no longer passes: under ADR 0003 an enabling authority is ADMITTING
  evidence, so a class of it nothing could check was a hole in the rule rather than a
  formatting inconvenience. WHAT TOOK THE WORK IS NOT "DOES IT RESOLVE" — it is that an
  authority resolving to nothing says WHICH nothing, because a row citing a section Oregon
  repealed and a row citing a section that never existed are different errors and send a
  reviewer to re-read different documents. Five answers, none of them worded like another and
  none inferred from a missing file (`_meta/catalog/constitution.yml` records a status and a
  reason per article and per section): the page prints no such article; the article is printed
  and carries no sections (XI-A, XI-B, XI-C); the page prints no such section in it; the page
  prints the section and this corpus published no text for it (the 32 `history-only` sections);
  and the numeral names TWO operative articles, where resolving to nothing is a REFUSAL TO
  GUESS rather than a failure — a bare `Or. Const. Art. VII, sec. 1` is answered with the two
  citations to choose between, because the page prints that numeral only as (Amended) and
  (Original). A sixth answer is a statement about this corpus rather than about the
  Constitution — the catalog recording a section as published while `constitution/` does not
  carry it — and it points at `ingest_constitution.py --check`, whose gate that is. Resolution
  runs through the `or-const` citation scheme, the same code path `resolve_citation` serves to
  an agent, so the gate and the answer an agent gets cannot disagree; an empty `constitution/`
  makes the gate REFUSE TO ANSWER rather than report every constitutional authority as citing
  nothing (CONTEXT.md) — the mirror is read as well as the catalog for exactly that reason,
  since an empty directory would otherwise report every constitutional authority as RESOLVED
  against documents that are not there — and that refusal is proved failing rather than
  asserted. A seventh answer guards the resolver as a PUBLIC function: `--check` classifies
  the form first and cannot reach it, but answering "it resolves" about a string nothing
  recognised is the one thing a gate on admitting evidence may never say. `--selftest` holds
  20 demonstrated-failing proofs, five of them constitutional citations that must fire
  `authority-resolves` and one that no two of the five answers are the same string.
  **NO AUTHORITY IS RECORDED**: `MAPPED` and `UNMAPPED` are untouched, all 189 rows still read
  "nobody has looked yet", and the ~9 bodies whose authority is a constitutional article stay
  in #169's review population.
- 2026-08-21 — A recheck cadence for the BALLOT-MEASURE cycle, and one place a cadence is
  declared (#193). ADR 0005 reads **ACCEPTED**: the decision to mirror the Oregon
  Constitution is taken, nothing is ingested yet (#194), and the cadence that ADR argues
  about is now expressible. `even_year_general_election` = **765 days**, and it is NOT a
  second spelling of `biennial`: the two are the same length and two years apart in phase —
  `ors.yml`'s `biennial` means the edition published after the ODD-year legislative session,
  while constitutional amendments are decided at the general election in November of
  EVEN-numbered years. Measured over every anchor in the month after an election and every
  consecutive pair of general elections to 2100, a group comes due 30–67 days after the next
  election on the new cadence and between 5 days BEFORE it and 32 days after on `biennial` —
  so from the natural anchor, a check made promptly after an election, `biennial` lands on
  the wrong side of the event it exists to catch. 765 = 735 (the longest span between
  consecutive general elections, since the first-Tuesday-after-the-first-Monday rule slides
  election day between November 2 and 8) + 30 (the vote is canvassed and an approved
  amendment takes effect). The window is a ONE-HOP property: each check re-anchors
  `last_checked` on the day it ran, so the due date walks 30–37 days later per cycle —
  FORWARD by choice, since a shorter interval walks backward into a state it cannot leave
  (due before the election, finds nothing, re-anchors earlier, reports `ok` forever).
  THE CADENCE WAS DECLARED TWICE — `CADENCE_DAYS` in `src/check_updates.py` and the `recheck`
  enum in `_meta/schema/source-group.schema.json` — with nothing gating their agreement, the
  same shape as `CURATED_KEYS` in #165. The schema's `recheck` node is now DERIVED from the
  `CADENCES` table (`python3 src/check_updates.py --sync-schema` writes it; `--check` fails
  when the committed one has drifted), so a cadence cannot exist on one side only, and the
  schema now PRINTS each value's interval where a curator reads it. A group declaring a
  cadence nobody declared is REPORTED against that group — by `--check`, and by `--due` as a
  third state, `UNKNOWN CADENCE`, which is neither DUE nor ok (CONTEXT.md: "could not check"
  is never "is not there") — where it used to be a bare `KeyError` from a dict lookup inside
  `report_due()` that named the dict instead of the file and took every other group's
  due-state down with it; a `last_checked` nothing can date — the unquoted YAML `2026-08-01`
  parses to a date object, not a string — is the same third state rather than a ValueError.
  `--selftest` holds five demonstrated-failing rules and four measured behaviours; both
  gates run in CI. What the interval CANNOT do is hold its phase (#198), and nothing
  validates a group against the REST of that schema (#199). Every existing group's `--due`
  reading is byte-for-byte unchanged.
- 2026-08-21 — Relation KINDS on the agency registry, each recording what it was derived
  from (#173): 44 of the 81 children now record `administered_by` and 37 record
  `undetermined`. Every derived kind carries a new `basis` key, which is NOT the same fact as
  `source` — the source says who places the body under that parent, the basis says what
  settled which of ADR 0004's two kinds it is, and a relation the OAR index discovered can
  have its kind decided by a statute. THE TWO BASES ARE DIFFERENT STRENGTHS AND ALL 44 REST
  ON THE WEAKER ONE: `proposed-enabling-authority` means the kind was derived from a
  candidate in `_meta/catalog/enabling-authority-review.yml` that NOBODY HAS READ, where
  `reviewed-enabling-authority` means it was derived from the authority the row itself
  carries. ADR 0004 derives the kind from ADMITTING evidence and an unreviewed candidate is a
  proposal rather than evidence, so this deviates from that ADR as written and the ADR now
  records the deviation and its reasoning: the split was worth shipping before the review of
  126 candidates, and it is only defensible because the file says which strength each kind
  rests on and upgrades visibly when the review lands. NO KIND IS DERIVED FROM THE ABSENCE OF
  A CANDIDATE — the 37 stay `undetermined` because a matcher finding nothing is a statement
  about the matcher, and that list has already been wrong for 55 bodies in one session
  (118 → 95 → 82 → 63 as matcher gaps were closed), so 37 undetermined relations are the
  answer rather than a gap. `part_of` is derived by nothing at all, and a reviewed
  `none: <reason>` retires its row's proposal rather than becoming one. Written by ONE thing,
  `python3 src/derive_relation_kinds.py --apply` — re-runnable and byte-identical on a second
  run — whose `--check` compares the registry with the derivation in BOTH directions, so a
  kind that arrived any other way, or a row whose candidate has been reviewed since the last
  apply, is a red build. A derived kind lives on the relation whose kind it decides,
  INCLUDING the `oar-index` entry `--refresh` regenerates: `relations` now merges per KEY as
  well as per entry (`DECISION_KEYS`), so the scrape owns the placement and the derivation
  owns the decision, and the decision is carried only onto a rebuilt entry naming the same
  parent. Putting the kind on a second relation entry was rejected — a second entry is a
  second PLACEMENT, and no statute, DAS register or hand-written note places these bodies
  where the rules index does. Six new rules of the registry's contract, each demonstrated
  failing in `--selftest`: a kind with no basis; a basis this registry has no meaning for; a
  basis on a relation that decided nothing; an `administered_by` citing no authority; a
  *part of* relation that cites one; and `part-of-has-nothing-to-enable`, for a row asserting
  both a *part of* relation and an enabling authority of its own. THE CITATION A DERIVED
  RELATION CARRIES IS THE CONSTITUTING SECTION — ORS 576.062, the evidence its kind rests on
  — and never the section the department's administration runs on (ORS 576.066), which
  nobody in this repository has read; both bases are named for an *enabling authority* for
  exactly that reason, and recording the administering section stays a curated decision on a
  basis nothing derives, which `decision-not-ours` refuses to overwrite with a proposal.
  `AUTHORITY_FORMS` was NOT widened: every one of the 44 candidates is a single ORS section,
  so the range form ADR 0004's eight semi-independent boards are declared under
  (`ORS 182.456 to 182.472`) is still refused, and a candidate the registry cannot record is
  REPORTED under `candidate-form` rather than left quietly undetermined.
  `catalog_agencies.py --selftest` grew from 48 demonstrated failures to 55, and the new
  module's own proves six rules failing beside four derivation proofs.

- 2026-08-21 — `relations` on all 189 agency-registry rows (#171): every one of the 81
  children now carries a relation naming its parent, beside the `parent_slug` that still
  says the same thing (#174 retires the pointer). A relation records a `target` slug, the
  `source` whose evidence places the body there, a `kind`, and — where one has been
  established — the `authority` that makes it true (ADR 0004). THE KIND IS `undetermined`
  on every one of the 81 and is never guessed: choosing between *part of* and *administered
  by* turns on evidence the registry does not carry yet (#173), 25 of the 81 children have
  their own statutory authority and 56 do not, and writing either kind today would be
  dozens of false statements about Oregon law. `catalog_agencies.py --check` REPORTS the
  census — kinds and sources, zeroes included — on every run rather than letting the state
  go quiet. A body may hold several relations, because the OAR index, DAS and statute may
  place it under different parents and ADR 0003 keeps that disagreement rather than
  reconciling it; three-level nesting (`Health Licensing Office → Board of Cosmetology`)
  needs no special case, being two ordinary relations between three bodies. `relations` is
  the first field with a MIXED ORIGIN and is declared `MERGED`: `--refresh` regenerates the
  `oar-index` entries from the index tree, so an upstream re-filing still reaches the
  registry, while `preserve_relations()` carries every other entry across ENTRY BY ENTRY —
  the per-field origins could only be wrong about half of what the field holds, and
  declaring it SCRAPED would drop curated entries behind a rule that passed, which is #178
  (`note`, two origins, no way to tell them apart, a hand-written note destroyed by a
  refresh with nothing to report it). The source is never claimed falsely: the registry's
  one manual child — `oregon-health-authority-equity-and-inclusion-division`, a body the
  rules index does not carry — records `source: registry`, because the index placed it
  nowhere and no refresh can rebuild the entry. Six new rules of the registry's contract —
  `relation-shape`, `relation-unique`, `relation-resolves`, `relation-names-the-parent`,
  `index-relation-is-regenerated`, `relation-origin`, and the survival comparison now run
  per ENTRY for a merged field — each demonstrated failing in `--selftest`, which grew from
  28 demonstrations to 48.
  Landed by `src/expand_relations.py` (re-runnable, idempotent: a second run writes
  byte-identical output and never re-derives a list that may hold curation). `parent_slug`
  is unchanged on every row and no consumer changes.
- 2026-08-21 — the in-repo consumers of the agency registry moved onto `oar_name`, and
  every remaining reader of `name` is classified where it sits (#187). ADR 0003 makes
  `name` the statutory name and leaves the rules index's title in `oar_name`; because the
  two hold identical bytes on all 189 rows today, a consumer that should have moved and did
  not is invisible in the data, so every measurement below was ALSO run against a
  fault-injected registry — `name` replaced with a synthetic statutory name, `oar_name`
  untouched. The two OAR-derived joins now match `oar_name`: `src/enrich_oar.py`, which
  stamps `issuing_body` into rule frontmatter, and `src/catalog_oar.py`, which discovers
  chapters. NO DOCUMENT CHANGED and the corpus was not re-enriched — measured across all
  36,953 already-enriched rule documents, 0 carry an `issuing_body` that differs from their
  body's `oar_name` — and `enrich_oar.py --check` now COMPARES that field, which was
  written by the enricher and checked by nothing, so a future split is reported rather than
  assumed to be nil. Agency search spans every name a body is known by (statutory name, OAR
  name, curated aliases) in both places it is served, `catalog_agencies.find()` and the MCP
  `agency_profile` tool, and `resolve()` matches both names in every tier: against the
  committed registry the 76 recorded retention-schedule resolutions are unchanged, and
  against the fault-injected one matching `name` alone loses 32 of 72 while matching both
  loses none, and every one of the 189 rows is reachable by both of its names under a
  registry with `name` already promoted — a new `findable-by-both-names` rule of
  `catalog_agencies.py --check`, which runs that promotion in memory on every PR so the
  measurement is repeated rather than remembered. New gate
  `python3 src/name_readers.py --check` (CI, every PR) refuses a registry-`name` read
  carrying no JOIN / DISPLAY / MACHINERY classification beside it; its `--selftest`
  demonstrates all three of its rules failing, over six cases. The audit read 38 sites
  across 17 modules on `main` — six more modules than the issue's own census named — and
  classified the 33 that still read `name` once the two joins had moved. Three decisions
  beyond the letter of the issue, each recorded where the code is: aliases are spanned by
  search (the issue asked for the judgement), `resolve()` matches both names because the
  fault-injected measurement showed it losing 32 of 72 resolutions otherwise, and an empty
  query now matches NOTHING rather than every row — the missing-argument-as-wildcard hole
  the platform closed on its own MCP surface in corpus-toolkit#122.
- 2026-08-21 — `enabling_authority` on the agency registry (#170): the field that
  records what created a body — an ORS citation, a constitutional article, or an
  executive order, because ADR 0003 records an AUTHORITY rather than a statute so
  that constitutional offices have somewhere true to sit. It is CURATED and
  survives `--refresh`, and its single writer is
  `python3 src/link_enabling_authority.py --apply`, driven by the hand-reviewed
  `MAPPED` / `UNMAPPED` tables in that file. THE TABLES ARE STILL EMPTY and no
  registry row changed: this lands the field and its gate, not the data — the 126
  proposed candidates in `_meta/catalog/enabling-authority-review.yml` are
  proposals, and each becomes a row only after a human reads the section. Three
  states stay distinguishable: an authority recorded, `none: ` and a reason when
  someone looked and there is none, and an absent key — all 189 rows today —
  meaning nobody has looked yet. A blank value is a contract violation, because it
  asserts absence with nobody behind it. `link_enabling_authority.py --check` now
  runs in the `generated-views` CI job and can fail while the tables are empty (a
  row carrying an authority no table accounts for), alongside a new `--selftest`:
  ten cases covering all seven of its rules, plus a proof that `--apply` writes
  the same bytes on a second run.
- 2026-08-21 — `das_agency_number` on all 80 agency-registry rows that carry a
  DAS agency number (#175): ADR 0003 renames `budget_agency_code`, because the
  number identifies a body in the state's financial administration and says
  nothing about whether it spends money — thirteen semi-independent bodies carry
  one and are outside the state's accounting system entirely. This is the EXPAND
  half: both keys hold the same value, no consumer breaks mid-flight, and #177
  removes the old one once the 474 published documents keyed on it are
  regenerated (#163). Both keys are curated and survive `--refresh`; both are
  written together by `python3 src/link_budget_codes.py`, whose `--check` now
  verifies the registry against `das_agency_number`; and
  `catalog_agencies.py --check` fails any row carrying one key without the other
  or the two holding different numbers, proved by three `--selftest` cases.
- 2026-08-20 — `oar_name` on all 189 agency-registry rows (#166): the OAR name
  (CONTEXT.md) — the chapter page's own title — now has its own field instead of
  sharing `name`, which ADR 0003 turns into the statutory name. It is SCRAPED, so
  an upstream chapter retitle moves it. `name` is byte-identical on every row and
  nothing resolving against it moves, which is the point — sibling crosswalks
  move onto `oar_name` and are verified there BEFORE `name` changes meaning.
  Landed by
  `src/expand_oar_name.py` (re-runnable, idempotent), written from now on by
  `catalog_agencies.py --refresh`, and required on every row by
  `catalog_agencies.py --check`.
- 2026-08-02 — Scheduled upstream drift detection reinstated (M4 stage 3;
  cron retired 2026-07-18 had left the platform's largest corpus with no
  automatic freshness checking at all). `.github/workflows/scheduled.yml`:
  monthly check of the 13 bulletin/monthly-cadence source groups (5th of each
  month, via `corpus-detect-changes --group`, tolerant of isolated fetch
  failures) plus a quarterly full sweep of all 18 groups through the reusable
  workflow. Requires corpus-toolkit >= v1.22.0.
- 2026-08-02 — `upstream_tracking` honesty field on all 36,953 OAR rule
  documents (#78): `manifest` (484 rules with per-source entries in
  `_meta/sources/oar.yml`, re-hashed by the scheduled drift jobs) vs `none`
  (36,469 mass-imported rules that nothing re-checks against upstream).
  Maintained by `src/mark_upstream_tracking.py`, CI-gated with `--check`,
  served on MCP `get_document` via `mcp.extra_document_fields`.
- 2026-08-02 — `STATUS.md` bootstrapped (`corpus-generate-status`) and gated
  per-PR in the `generated-views` job; this root `CHANGELOG.md` created.
- 2026-08-02 — Oregon Bulletin pilot (#78): `src/check_bulletin.py` fetches the
  current monthly Bulletin from the OARD index and extracts the amended /
  adopted / repealed / renumbered / suspended OAR rule numbers into
  `_meta/bulletin-worklist.yml`, marking which are held in this corpus — the
  O(1-document-a-month) alternative to hashing 36k rules.
- 2026-08-02 — `_meta/eo-review-queue.md`: operator queue for the 25
  fallback-OCR executive orders that have never been human-verified (#77),
  ordered by cross-engine agreement (weakest first), signature blocks / names /
  dates called out as the priority fields.

### Fixed
- 2026-08-02 — `src/ocr_promote.py` and `src/ocr_fallback_eo.py` no longer
  stamp `last_verified` with the run date: machine promotion is not
  verification (AGENTS.md rule 6). The field now stays `""` until a human
  review is recorded via corpus-verify (corpus-toolkit >= v1.22.0) — the same
  fabrication class PR #109 removed corpus-wide, which these two writers would
  have silently reintroduced on their next run.
- 2026-08-02 — `REVIEW.md` regenerated: the executive-orders no-machine-
  verification row said 12 documents; ground truth after PR #105's ten OCR
  recoveries is 2 (`eo-12-09`, `eo-16-15`).
