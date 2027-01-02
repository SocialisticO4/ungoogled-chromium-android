#!/usr/bin/env bash
# lost.sh RUN ATTEMPT: succeeds if the run failed only because GitHub lost a machine, and may still go on by itself.
# retry.yml lets such a run go on, and update.yml reports everything else.
set -euo pipefail
run=$1 attempt=$2 tries=4
[ "$attempt" -lt "$tries" ] || { echo "no tries left"; exit 1; }
failed=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run/attempts/$attempt/jobs?per_page=100" \
  --jq '.jobs[] | select(.conclusion == "failure" and (.name | endswith("/ finished") | not)) | .id')
[ -n "$failed" ] || { echo "no failed job"; exit 1; }
for job in $failed; do
  notes=$(gh api "repos/$GITHUB_REPOSITORY/check-runs/$job/annotations" --jq '.[].message')
  grep -qE 'lost communication with the server|received a shutdown signal' <<< "$notes" \
    || { echo "job $job failed for a reason of its own"; exit 1; }
done
echo "GitHub lost a machine"
