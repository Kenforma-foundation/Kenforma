#!/bin/bash
# The occ gate's head side: the PR head merged onto the pinned main sha.
#
#   bash ci/occ-gate/merge.sh <checkout at main> <main sha> <head sha>
#
# Both gate sides then share one main: base = main@<main sha>, head =
# merge(main@<main sha>, <head sha>). A PR that is behind main no longer
# shows main's fixes as head-only failures (#2651 at 24392340, 74 behind:
# 42 head-only failures, none from the PR). Not refs/pull/N/merge: GitHub
# rebuilds that asynchronously, so its main parent can differ from the
# pinned base. Not the merge base: that ignores today's main and env.
#
# The merge commit is deterministic: fixed identity, the head's committer
# date as both dates, and a fixed message. Same parents and same tree give
# the same sha, so the gpu2 job can check it rebuilt exactly what the cpu
# preflight's trial merge built.
#
# Exit 0: the work tree is the merge; prints merged=, tree=, main=, head=.
# Exit 2: merge conflict; prints conflict=<path> per file, aborts the
#         merge and leaves the checkout at main. The gate reports NOT RUN.
# Exit 3: infra (checkout not at main, head not fetchable, bad sha).
set -euo pipefail
dir=${1:?checkout} main=${2:?main sha} head=${3:?head sha}
infra() { echo "::error::INFRA: $1"; exit 3; }
[[ $main =~ ^[0-9a-f]{40}$ && $head =~ ^[0-9a-f]{40}$ ]] || infra "want two full shas, got '$main' '$head'"
cd "$dir"
at=$(git rev-parse HEAD) || infra "$dir is not a git checkout"
[[ $at == "$main" ]] || infra "$dir is at $at, not main $main"
if ! git cat-file -e "$head^{commit}" 2>/dev/null; then
  git fetch --no-tags --quiet origin "$head" || infra "cannot fetch head $head"
fi
when=$(git show -s --format=%cI "$head")
export GIT_AUTHOR_NAME=occ-gate GIT_COMMITTER_NAME=occ-gate
export GIT_AUTHOR_EMAIL=occ-gate@kenforma.invalid GIT_COMMITTER_EMAIL=occ-gate@kenforma.invalid
export GIT_AUTHOR_DATE="$when" GIT_COMMITTER_DATE="$when"
log=$(mktemp)
if ! git -c rerere.enabled=false -c commit.gpgsign=false merge --no-ff --no-edit \
    -m "occ-gate: merge $head onto main $main" "$head" > "$log" 2>&1; then
  mapfile -t files < <(git diff --name-only --diff-filter=U)
  if (( ${#files[@]} == 0 )); then cat "$log"; rm -f "$log"; infra "git merge failed without a conflict"; fi
  git merge --abort
  rm -f "$log"
  printf 'conflict=%s\n' "${files[@]}"
  echo "::error::NOT RUN: head $head does not merge cleanly onto main $main (${#files[@]} files). Merge main into the branch, then re-add full-occ."
  exit 2
fi
rm -f "$log"
merged=$(git rev-parse HEAD)
[[ $merged != "$main" ]] || infra "head $head is already in main $main; nothing to gate"
[[ "$(git rev-parse HEAD^1) $(git rev-parse HEAD^2)" == "$main $head" ]] || infra "merge parents are not main $main and head $head"
echo "merged=$merged"
echo "tree=$(git rev-parse 'HEAD^{tree}')"
echo "main=$main"
echo "head=$head"
