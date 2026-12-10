#!/usr/bin/env bash
# Which kind of hardware runner this job is on, from the runner's name.
#
#   bash ci/runner_kind.sh           # quick (kf-hw-quick) or fem (kf-fem)
#   bash ci/runner_kind.sh laptop    # laptop-display / quarantine: aduggleby, or fail now
#   bash ci/runner_kind.sh full      # hardware.yml full: kf-runner-gpu-1 (L4) only.
#                                    # Kind written is still laptop|cloud-gpu.
#   bash ci/runner_kind.sh occ-gate  # tier OCC jobs: kf-runner-gpu2, kf-runner-cpu-1,
#                                    # kf-runner-gate-3 or kf-runner-gate-4
#
# Appends KF_RUNNER_KIND=laptop|cloud-gpu to $GITHUB_ENV. tests/conftest.py
# reads it: under cloud-gpu, tests marked timing and the real_display_focus
# group skip with a reason; the gpu tier skips except on kf-runner-gpu-1
# (the L4 now hosts hardware.yml full). Under laptop nothing skips.
#
# GitHub does not give a job its runner's labels, only RUNNER_NAME. The
# table below is the name -> kind map, and the DMI product name checks
# it: GCE VMs report "Google Compute Engine", the laptop does not. An
# unknown name, a mismatch, a preset KF_RUNNER_KIND that disagrees, or
# the wrong kind for this job fails the step before the install. That is
# the guard for a mislabelled runner (a T4 carrying `gpu` took main's
# full job on 2026-09-27). Pinned by tests/test_runner_kind.py.
#
# kf-runner-cpu-1 (GCE e2-standard-8, 8 vCPU, 32 GB, no GPU; added
# 2026-09-28) is the second occ gate runner and also takes quick (no
# argument; Lead 2, 2026-09-28 14:08 CT). Any other want (laptop, i.e.
# full, or cloud-gpu) fails on it. It writes KF_RUNNER_KIND=cloud-gpu
# like gpu2 (tests/conftest.py knows only laptop and cloud-gpu, and the
# cloud-gpu skips are the ones a GCE VM without a real display needs).
#
# kf-runner-gate-3 and kf-runner-gate-4 (GCE; Lead 2 GO 2026-09-29
# 06:43 CT, kf-hw-quick re-added 2026-11-01 after conda PATH + display
# libs) take quick (no argument) and the occ gate, like cpu-1: full
# (laptop) and an explicit cloud-gpu fail on them. They write
# KF_RUNNER_KIND=cloud-gpu (by design on GCE CPU runners).
#
# kf-runner-cpu-2 (GCE CPU, ci.yml + quick since 2026-10-31) takes
# hardware.yml quick (no argument) and nothing else: occ-gate, full
# (laptop) and cloud-gpu fail on it. It writes KF_RUNNER_KIND=cloud-gpu.
#
# kf-runner-l4-1 (GCP L4; Lead 2 2026-10-31; labels cloud-gpu, l4,
# gpu-cloud, kf-hw-quick; never gpu) takes quick (no argument) and an
# explicit cloud-gpu, like gpu-1. full (laptop) and occ-gate fail on
# it. It writes KF_RUNNER_KIND=cloud-gpu.
#
# kf-runner-quick-5 (GCE, no GPU; Lead 2 GO 2026-09-29 10:46 CT; QA plan
# /workspace/runner_spec/hw-runner-plan.md) takes hardware.yml quick (no
# argument) and nothing else: occ-gate, full (laptop) and cloud-gpu fail
# on it. It writes KF_RUNNER_KIND=cloud-gpu like the other GCE runners.
set -euo pipefail
runner="${RUNNER_NAME:-unknown}"
# The pin tests point this at a file of their own.
dmi="${KF_DMI_PRODUCT_FILE:-/sys/class/dmi/id/product_name}"
want="${1:-}"
if [[ -z "${GITHUB_ENV:-}" ]]; then
  echo "::error::GITHUB_ENV is not set on runner $runner; ci/runner_kind.sh writes KF_RUNNER_KIND there"
  exit 1
fi
if [[ -n "$want" && "$want" != laptop && "$want" != cloud-gpu && "$want" != occ-gate && "$want" != full ]]; then
  echo "::error::ci/runner_kind.sh was asked for kind '$want' on runner $runner; want laptop, cloud-gpu, occ-gate or full"
  exit 1
fi
# kf-runner-quick-5: quick only, so the occ gate, full or cloud-gpu on it fails.
if [[ "$runner" == kf-runner-quick-5 && -n "$want" ]]; then
  echo "::error::runner $runner takes only quick (ci/runner_kind.sh with no argument); this job asked for '$want'. Remove the label this job asks for from $runner (Settings > Actions > Runners > $runner > Labels)."
  exit 1
fi
# kf-runner-cpu-2: quick only (ci.yml uses the cpu label; runner_kind is not called).
if [[ "$runner" == kf-runner-cpu-2 && -n "$want" ]]; then
  echo "::error::runner $runner takes only quick (ci/runner_kind.sh with no argument); this job asked for '$want'. Remove the label this job asks for from $runner (Settings > Actions > Runners > $runner > Labels)."
  exit 1
fi
# kf-runner-gate-3 / kf-runner-gate-4: quick and the occ gate, so a full or cloud-gpu job on them fails.
if [[ "$runner" == kf-runner-gate-3 && -n "$want" && "$want" != occ-gate ]] || [[ "$runner" == kf-runner-gate-4 && -n "$want" && "$want" != occ-gate ]]; then
  echo "::error::runner $runner takes only quick (ci/runner_kind.sh) and the occ gate (ci/runner_kind.sh occ-gate); this job asked for '$want'. Remove the label this job asks for from $runner (Settings > Actions > Runners > $runner > Labels)."
  exit 1
fi
# kf-runner-cpu-1: quick and the occ gate only, so a full or cloud-gpu job on it fails.
if [[ "$runner" == kf-runner-cpu-1 && -n "$want" && "$want" != occ-gate ]]; then
  echo "::error::runner $runner takes only quick (ci/runner_kind.sh) and the occ gate (ci/runner_kind.sh occ-gate); this job asked for '$want'. Remove the label this job asks for from $runner (Settings > Actions > Runners > $runner > Labels)."
  exit 1
fi
# occ-gate: only kf-runner-gpu2, kf-runner-cpu-1, kf-runner-gate-3 or
# kf-runner-gate-4 may carry kf-occ-gate (GPU seat 4's condition; cpu-1
# added 2026-09-28, gate-3/gate-4 2026-09-29). All four are GCE runners,
# so the kind written stays cloud-gpu.
if [[ "$want" == occ-gate && "$runner" != kf-runner-gpu2 && "$runner" != kf-runner-cpu-1 && "$runner" != kf-runner-gate-3 && "$runner" != kf-runner-gate-4 ]]; then
  echo "::error::the occ gate runs only on kf-runner-gpu2, kf-runner-cpu-1, kf-runner-gate-3 or kf-runner-gate-4; runner $runner took it. Remove kf-occ-gate from $runner (Settings > Actions > Runners > $runner > Labels)."
  exit 1
fi
if [[ "$want" == occ-gate ]]; then want=cloud-gpu; fi
case "$runner" in
  aduggleby)
    kind=laptop
    ;;
  kf-runner-gpu-1)
    kind=cloud-gpu
    ;;
  kf-runner-gpu2)
    kind=cloud-gpu
    ;;
  kf-runner-cpu-1)
    kind=cloud-gpu
    ;;
  kf-runner-gate-3)
    kind=cloud-gpu
    ;;
  kf-runner-gate-4)
    kind=cloud-gpu
    ;;
  kf-runner-quick-5)
    kind=cloud-gpu
    ;;
  kf-runner-cpu-2)
    kind=cloud-gpu
    ;;
  kf-runner-l4-1)
    kind=cloud-gpu
    ;;
  *)
    echo "::error::runner $runner is not in ci/runner_kind.sh; hardware.yml full runs on kf-runner-gpu-1 (L4); laptop-display / quarantine on aduggleby; quick on kf-runner-gpu-1 / kf-runner-gpu2 (cloud-gpu), kf-runner-l4-1, kf-runner-cpu-1 / kf-runner-cpu-2 / kf-runner-quick-5 / kf-runner-gate-3 / kf-runner-gate-4 (cloud-gpu); fem on kf-fem (kf-runner-cpu-1; MOOSE on gpu-1 is a later follow-up); and the OCC tier jobs (pr-tier, checkpoint, release) on kf-runner-gpu2 / kf-runner-cpu-1 / kf-runner-gate-3 / kf-runner-gate-4. Check its labels (Settings > Actions > Runners)."
    exit 1
    ;;
esac
# full: kf-runner-gpu-1 (L4) only. Kind stays laptop|cloud-gpu.
# Remap is one line so tests/test_runner_labels._assert_loud only
# sees error-then-exit branches (every `; then` on its own line).
if [[ "$want" == full && "$runner" != kf-runner-gpu-1 ]]; then
  echo "::error::hardware.yml full runs only on kf-runner-gpu-1 (L4); runner $runner took it. Remove kf-hw-full from $runner (Settings > Actions > Runners > $runner > Labels)."
  exit 1
fi
if [[ "$want" == full ]]; then want="$kind"; fi
product=''
[[ -r "$dmi" ]] && product="$(<"$dmi")"
if [[ "$kind" == cloud-gpu && "$product" != 'Google Compute Engine' ]]; then
  echo "::error::runner $runner is mapped to cloud-gpu, but its DMI product is '$product', not Google Compute Engine"
  exit 1
fi
if [[ "$kind" == laptop && "$product" == 'Google Compute Engine' ]]; then
  echo "::error::runner $runner is mapped to laptop, but it runs on Google Compute Engine"
  exit 1
fi
if [[ -n "${KF_RUNNER_KIND:-}" && "$KF_RUNNER_KIND" != "$kind" ]]; then
  echo "::error::runner $runner has KF_RUNNER_KIND=$KF_RUNNER_KIND preset; ci/runner_kind.sh says $kind"
  exit 1
fi
if [[ -n "$want" && "$kind" != "$want" ]]; then
  echo "::error::this job needs a $want runner; runner $runner is $kind. It was misrouted: remove the label this job asks for from $runner (Settings > Actions > Runners > $runner > Labels)."
  exit 1
fi
echo "KF_RUNNER_KIND=$kind" >> "$GITHUB_ENV"
echo "KF_RUNNER_KIND=$kind on runner $runner (DMI product '$product')"
