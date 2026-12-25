# Oregon Executive Regulatory Frameworks

Part of the [OregonAI](https://github.com/OregonAI) civic corpus platform
([corpus-toolkit](https://github.com/OregonAI/corpus-toolkit)). Archetype: **document**.

> ## ⚠️ NON-AUTHORITATIVE — AI-friendly reference only
> This repository contains **curated full-text copies** of Oregon statutes, administrative
> rules, executive-branch policies, and standards. It is **not the official text of Oregon law
> or policy** and must never be used as a source of truth for compliance decisions. Every
> document links to its authoritative source — always verify there. Oregon's own online
> databases carry the same warning: the official ORS text is the printed published copy.
> See [DISCLAIMER.md](DISCLAIMER.md).

## What this is

A public, AI-agent-friendly knowledge base of the rules and processes that govern Oregon
executive-branch agencies, starting with the Department of Administrative Services (DAS).
Each document is one Markdown file with a strict YAML provenance header (source URL,
authority level, effective/retrieval dates, content hash, verification record) and a body in
which the complete source text lives under a `## Full text` section (every line diffed
against the pinned source snapshot by CI). Curator-authored content is confined to
`## At a glance`, `## Curator notes`, and `## Cross-references`. Third-party standards
(ISO, CIS, NIST) are summary + official link only.

The full design rationale lives in [repo-design.md](repo-design.md).

## How to navigate

| Entry point | For |
|---|---|
| [llms.txt](llms.txt) | Machine-readable master index — start here if you are an AI agent |
| [AGENTS.md](AGENTS.md) | Canonical agent guide: repo rules, anti-fabrication requirements |
| [REVIEW.md](REVIEW.md) | Generated queue of everything needing human review/intervention |
| `*/_index.md` | Per-directory scoped maps ("how to find the right document") |
| Frontmatter `relationships` | Graph edges: walk from any policy up to its statute or out to referenced standards |
| [docs/mcp.md](docs/mcp.md) | MCP server: search, citation resolution, and authority-graph tools over this corpus (stdio or HTTP) |

## Structure

```
constitution/        Oregon Constitution, one document per section (whole document)
statutes/            ORS — Oregon Revised Statutes (jurisdiction-wide)
rules/               OAR — Oregon Administrative Rules (chapter/division)
executive-orders/    Governor's executive orders
agencies/department-of-administrative-services/   DAS-scoped: policies/ · procedures/ · accounting-manual/ · standards/
external-references/ Non-policy documents that policies require agencies to uphold
_meta/               Corpus config, schemas, templates, intake skill, source manifest, snapshots
src/                 Ingestion, catalog, and derived-view tooling. Frontmatter
                     validation, provenance verification, change detection, and the
                     MCP server come from corpus-toolkit (pinned in requirements.txt);
                     src/citation_schemes.py and snapshot_slice.py
                     are this corpus's plugins into that framework.
```

Organized by **authority tier** (constitution → statute → rule → executive order → policy →
standard → external reference), with agency-scoped material under `agencies/<agency>/` so new agencies
can be added without schema changes.

## Guarantees (enforced by CI)

- Every content file has complete provenance frontmatter (`validate-frontmatter`).
- Every `[VERBATIM]` quote is diffed against a pinned source snapshot (`verify-provenance`).
- Upstream sources are re-checked on schedule again (`scheduled.yml`, since 2026-08-02):
  monthly for the bulletin-cadence groups, quarterly as a full sweep of every group; what
  changed is written to [DRIFT.md](DRIFT.md) by a self-merging PR, not filed as issues
  (corpus-toolkit ADR-0015). (The original cron was retired 2026-07-18 because one dead
  fetch failed the whole run; corpus-toolkit v1.22.0's partial-failure tolerance and
  `--group` filter made an unattended schedule viable.) Dispatching `scheduled.yml` by hand
  runs the full sweep on demand. Oregon's administrative rules are watched apart from that, by
  the version numbers in the state's chapter listings: about a quarter of the chapters every
  Sunday, so each rule once in four weeks (`rules-watch.yml`, `src/oar_watch.py`).
  `_meta/oar-watch.tsv` says which version of each rule the state lists, and
  `python3 src/oar_watch.py` prints the rules whose text here is another version than the one listed.
- All changes go through PR review with CODEOWNERS. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Content (curated government material): **CC0-1.0**. Tooling, structure, and metadata: **MIT**.
See [LICENSE](LICENSE).
