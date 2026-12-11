#!/bin/bash
# Fetch the escalation record (#462) the last scheduled `check-links` run uploaded, using only
# `gh` and the workflow's default token. Usage: fetch_previous_record.sh OUTDIR
# Needs GH_TOKEN, GITHUB_REPOSITORY and GITHUB_RUN_ID (all set by the workflow). Newest first, it
# tries each earlier scheduled run on main (failed runs included: the artifact is uploaded with
# `if: always()`) until one still has the artifact. Never fails: no record is "no previous run",
# which check_source_urls.py reports as a ::notice. OUTDIR/record.json exists only when one was found.
out="${1:?usage: fetch_previous_record.sh OUTDIR}"
name="source-urls-record"
mkdir -p "$out"
if ! ids=$(gh run list -R "$GITHUB_REPOSITORY" --workflow check-links.yml --event schedule \
      --branch main --status completed --limit 10 --json databaseId -q '.[].databaseId'); then
  echo "::notice title=source-urls escalation::could not list earlier runs; treated as no previous run"
  exit 0
fi
for id in $ids; do
  [ "$id" = "$GITHUB_RUN_ID" ] && continue
  if gh run download "$id" -R "$GITHUB_REPOSITORY" -n "$name" -D "$out" >/dev/null 2>&1 \
      && [ -f "$out/record.json" ]; then
    echo "previous record: run $id"
    exit 0
  fi
done
echo "::notice title=source-urls escalation::no earlier scheduled run has a record (first run, or its artifact expired); treated as no previous run"
exit 0
