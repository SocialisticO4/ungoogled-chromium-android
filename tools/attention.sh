#!/usr/bin/env bash
# attention.sh body            print the open attention issue's text
# attention.sh fail KEY TEXT   add a failure to it, opening it if needed
# attention.sh clear           close it
set -euo pipefail
label=needs-attention
number=$(gh issue list --repo "$GITHUB_REPOSITORY" --label "$label" --author app/github-actions --state open --json number --jq '.[0].number // empty')
body=''
[ -z "$number" ] || body=$(gh issue view "$number" --repo "$GITHUB_REPOSITORY" --json body --jq .body)
run="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
case "$1" in
  body) printf '%s\n' "$body" ;;
  fail)
    if grep -qF "($run)" <<< "$body"; then echo "this run is already in the issue"; exit 0; fi
    body=$(printf '%s\n\n- %s: %s ([run](%s))\n<!-- failed %s -->\n' \
      "${body:-The automatic update stopped. The last published version stays available. This closes by itself once a new version is out.}" \
      "$(date -u +%F)" "$3" "$run" "$2")
    if [ -n "$number" ]; then
      gh issue edit "$number" --repo "$GITHUB_REPOSITORY" --body "$body"
    else
      gh label create "$label" --repo "$GITHUB_REPOSITORY" --color D93F0B --force
      gh issue create --repo "$GITHUB_REPOSITORY" --title 'Automatic update needs attention' --label "$label" --body "$body"
    fi ;;
  clear)
    [ -z "$number" ] || gh issue close "$number" --repo "$GITHUB_REPOSITORY" --comment "Published again: $run" ;;
esac
