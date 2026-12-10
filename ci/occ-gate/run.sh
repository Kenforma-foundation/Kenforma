#!/usr/bin/env bash
# One pytest side of an OCC tier, the recheck on main, or the serial
# gap-fill after a crash.
#
#   bash ci/occ-gate/run.sh side    <version> <head|base> <tree> <venv> [targets...]
#   bash ci/occ-gate/run.sh recheck <version> <base-tree> <venv>
#   bash ci/occ-gate/run.sh gap     <version> <head-tree> <base-tree> <venv>
#
# pr-tier.yml, checkpoint.yml and release.yml call this. Results go to
# $OUT/<version>/<side>.{xml,log,rc,wall}, which ci/occ_gate.py summary
# reads. With no targets, `side` runs the whole `tests` tree: checkpoint.yml
# and release.yml do that. pr-tier.yml always passes its selection and
# fails on an empty one, never falling back to the full suite (pinned by
# tests/test_pr_tier.py). 8.0.1.2 is the only version (Lead 2, 2026-10-21).
# A target
# missing from this side's tree (a test file the PR adds) is dropped
# with a note, so base never errors on a head-only file.
# Settings match the QA box's driver: fresh HOME, offscreen Qt, no
# bytecode, own --basetemp, -p no:cacheprovider -rfEs. Worker count is
# OCC_GATE_WORKERS. A run that outlives OCC_GATE_SIDE_MINUTES (default 45, the PR tier cap; was
# the 30-minute cap measured on 8.0.1) gets one
# SIGINT (then SIGKILL after 60 s): exit 124 (or 137), which the summary
# reads as INFRA (timeout), never as a test result.
# Teardown watchdog: once the log shows `[100%]` every test has reported.
# A run still alive OCC_GATE_TEARDOWN_GRACE seconds (default 120) later is
# hung in teardown (#2706's 8.0.1 head side: [100%], no F/E, then stuck
# waiting for its workers until the cap killed it at 840 s; that hang
# was on 8.0.1). The watchdog
# writes the process tree and worker stacks to <side>.stacks (py-spy when
# the runner has it; otherwise SIGABRT with PYTHONFAULTHANDLER=1 prints
# every thread's traceback into the side log), kills the tree, and exits
# TEARDOWN_HANG_RC (199): INFRA (teardown hang), distinct from a timeout.
# OCC_GATE_SIDE_SECONDS overrides the minutes cap (tests only).
# `recheck` (the PR tier) runs on main only the test files that failed
# on the head, as the base side, so a clean head costs no main run. With
# no head failure it writes <version>/base.none and runs nothing.
# `gap` reruns the union of both sides' crashed-worker ids once,
# serially (-n 0), on each side. That is the box's gap-fill, not a
# rerun-to-green: it only recovers ids a dead worker never reported.
set -euo pipefail
: "${OUT:?set by the workflow}" "${OCC_GATE_WORKERS:?set by the workflow}"
: "${RUNNER_TEMP:?set by the runner}"
minutes="${OCC_GATE_SIDE_MINUTES:-45}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
helper="$here/occ_gate.py"
TEARDOWN_HANG_RC=199
grace="${OCC_GATE_TEARDOWN_GRACE:-120}"

descendants() {  # <pid>: every descendant pid, children first
  local c
  for c in $(ps -o pid= --ppid "$1" 2>/dev/null); do
    echo "$c"
    descendants "$c"
  done
}

teardown_hang() {  # <pid> <log>: dump stacks, kill the tree
  local pid=$1 log=$2 stacks="${2%.log}.stacks" p
  local -a kids
  mapfile -t kids < <(descendants "$pid")
  {
    echo "teardown hang: [100%] was in the log and pytest was still running ${grace} s later"
    ps -o pid,ppid,etime,stat,wchan:32,args -p "$(printf '%s,' "$pid" "${kids[@]}" | sed 's/,$//')" || true
  } > "$stacks"
  if command -v py-spy > /dev/null 2>&1; then
    for p in "${kids[@]}"; do py-spy dump --pid "$p" >> "$stacks" 2>&1 || true; done
  else
    echo "py-spy is not on this runner: faulthandler tracebacks (SIGABRT) are at the end of $(basename "$log")" >> "$stacks"
  fi
  for p in "${kids[@]}"; do
    [[ "$(cat "/proc/$p/comm" 2>/dev/null)" == python* ]] && kill -ABRT "$p" 2>/dev/null || true
  done
  sleep 3
  kill -KILL "${kids[@]}" "$pid" 2>/dev/null || true
}

run_pytest() {  # <tree> <venv> <log> <junit> <basetemp> <home> <workers> <cap-min> [args...]
  local tree=$1 venv=$2 log=$3 junit=$4 bt=$5 home=$6 workers=$7 cap=$8
  shift 8
  mkdir -p "$home"
  local cap_s=$(( cap * 60 ))
  [[ -n "${OCC_GATE_SIDE_SECONDS:-}" ]] && cap_s=$OCC_GATE_SIDE_SECONDS
  local rc=0 seen=0 pid
  # -p no:pytest-qt: #2658 put pytest-qt in [dev]; the OCC envs have no Qt, so pytest aborts rc 4 before collecting.
  # --dist loadgroup, explicit (Kernel review via Lead 2): an xdist_group
  # stays on one worker. tests/conftest.py only switches to loadgroup when
  # -m does not exclude display, so -m occ must not rely on it. Harmless
  # at -n 0 (the serial gap-fill).
  (cd "$tree" && exec env -u PYTHONPATH -u XDG_CACHE_HOME HOME="$home" \
      QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 PYTHONFAULTHANDLER=1 \
      timeout --signal=INT --kill-after=60 "${cap_s}s" \
      "$venv/bin/python" -m pytest "$@" -m occ -n "$workers" --dist loadgroup -p no:pytest-qt \
      -p no:cacheprovider -rfEs -q --basetemp="$bt" --junitxml="$junit") \
      > "$log" 2>&1 &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    if (( seen == 0 )) && grep -q '\[100%\]' "$log" 2>/dev/null; then seen=$(date +%s); fi
    if (( seen > 0 && $(date +%s) - seen >= grace )); then
      teardown_hang "$pid" "$log"
      wait "$pid" 2>/dev/null || true
      echo "$TEARDOWN_HANG_RC"
      return
    fi
    sleep "${OCC_GATE_POLL_SECONDS:-5}"
  done
  wait "$pid" || rc=$?
  echo "$rc"
}

case "${1:-}" in
  side)
    [[ $# -ge 5 ]] || { echo "::error::usage: run.sh side <version> <side> <tree> <venv> [targets...]"; exit 2; }
    version=$2 side=$3 tree=$4 venv=$5
    shift 5
    d="$OUT/$version"
    mkdir -p "$d"
    targets=()
    extra=()
    if [[ $# -eq 0 ]]; then
      targets=(tests)
      extra+=(--run-slow)
    else
      for t in "$@"; do
        if [[ -e "$tree/$t" ]]; then targets+=("$t"); else echo "$t" >> "$d/$side.dropped"; fi
      done
      if [[ ${#targets[@]} -eq 0 ]]; then
        echo "no target exists in the $side tree" > "$d/$side.log"
        echo 5 > "$d/$side.rc"
        echo 0 > "$d/$side.wall"
        exit 0
      fi
    fi
    t0=$(date +%s)
    rc=$(run_pytest "$tree" "$venv" "$d/$side.log" "$d/$side.xml" \
      "$RUNNER_TEMP/bt-$version-$side" "$RUNNER_TEMP/home-$version-$side" \
      "$OCC_GATE_WORKERS" "$minutes" "${targets[@]}" "${extra[@]}")
    echo "$rc" > "$d/$side.rc"
    echo $(( $(date +%s) - t0 )) > "$d/$side.wall"
    echo "$version $side: pytest exit $rc in $(cat "$d/$side.wall") s at -n $OCC_GATE_WORKERS"
    tail -1 "$d/$side.log" || true
    ;;
  recheck)
    [[ $# -eq 4 ]] || { echo "::error::usage: run.sh recheck <version> <base-tree> <venv>"; exit 2; }
    version=$2 base_tree=$3 venv=$4
    d="$OUT/$version"
    mapfile -t files < <(python3 "$helper" failed-files --out "$OUT")
    if [[ ${#files[@]} -eq 0 ]]; then
      echo "the head had no failure; nothing ran on main" > "$d/base.none"
      echo "$version: head clean, no recheck on main"
      exit 0
    fi
    echo "$version: rerunning ${#files[@]} failing test files on main"
    bash "${BASH_SOURCE[0]}" side "$version" base "$base_tree" "$venv" "${files[@]}"
    ;;
  gap)
    [[ $# -eq 5 ]] || { echo "::error::usage: run.sh gap <version> <head-tree> <base-tree> <venv>"; exit 2; }
    version=$2 head_tree=$3 base_tree=$4 venv=$5
    d="$OUT/$version"
    lost=()
    for side in head base; do
      [[ -f "$d/$side.log" ]] || continue
      while IFS= read -r nid; do lost+=("$nid"); done \
        < <(python3 "$helper" crashed-ids --log "$d/$side.log")
    done
    if [[ ${#lost[@]} -eq 0 ]]; then echo "$version: no crashed-worker ids"; exit 0; fi
    mapfile -t lost < <(printf '%s\n' "${lost[@]}" | sort -u)
    echo "$version: gap-filling ${#lost[@]} crashed-worker ids serially on both sides"
    for side in head base; do
      tree=$head_tree
      [[ $side == base ]] && tree=$base_tree
      [[ -f "$d/$side.xml" && ! -f "$d/$side.cached" ]] || continue
      rc=$(run_pytest "$tree" "$venv" "$d/${side}_gap.log" "$d/${side}_gap.xml" \
        "$RUNNER_TEMP/bt-$version-$side-gap" "$RUNNER_TEMP/home-$version-$side-gap" \
        0 10 "${lost[@]}")
      echo "$version $side gap-fill: pytest exit $rc"
    done
    ;;
  *)
    echo "::error::usage: run.sh side|recheck|gap ..."
    exit 2
    ;;
esac
