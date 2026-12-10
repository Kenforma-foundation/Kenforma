#!/usr/bin/env bash
# Best-effort start of the GCP L4 runner VM kf-runner-gpu-1
# (g2-standard-16, NVIDIA L4, 16 vCPU / 62 GiB).
#
# hardware.yml start-t4 runs this on a cpu runner (kf-runner-cpu-2 or
# aduggleby-cpu-2) before full queues, so a stopped VM does not
# leave kf-hw-full jobs pending until someone clicks Start.
#
# There is no service-account key in the repo (docs/self-hosted-runner.md
# §5.6). This script uses whatever gcloud ADC the cpu runner already
# has. If gcloud is missing, not logged in, or the instance name/zone
# is wrong, it prints the exact Start command and exits 0: full then
# stays queued until an operator runs that command (kf-hw-full is
# kf-runner-gpu-1 only). continue-on-error on start-t4 is the other
# half of that.
#
# After the VM is RUNNING, wait up to 5 minutes for the GitHub Actions
# listener (Runner.Listener) over gcloud ssh — same ADC as start, no
# extra credentials. Listing GitHub runners needs an admin token the
# workflow GITHUB_TOKEN does not have, so "online" in the Actions UI
# is not polled.
#
# Lead 2 (2026-11-13): kf-runner-gpu-1 is in zone us-central1-b,
# project neon-partition-509821-r1. INSTALL.md / scripts/setup_gcp_t4.sh
# still document creating kenforma-gpu (create example, a different
# name). Override with KF_T4_INSTANCE / KF_T4_ZONE / KF_T4_PROJECT.
set -euo pipefail

instance="${KF_T4_INSTANCE:-kf-runner-gpu-1}"
zone="${KF_T4_ZONE:-us-central1-b}"
project="${KF_T4_PROJECT:-neon-partition-509821-r1}"
manual="gcloud compute instances start ${instance} --zone=${zone} --project=${project}"

echo "start-t4: want instance ${instance} in ${zone} project ${project}"

if ! command -v gcloud >/dev/null 2>&1; then
  echo "::warning::gcloud is not on PATH on runner ${RUNNER_NAME:-unknown}. Start kf-runner-gpu-1 by hand:"
  echo "  ${manual}"
  echo "docs/self-hosted-runner.md §5.6"
  exit 0
fi

gcloud_args=(--zone="$zone" --project="$project")

# Best-effort: same ADC as start. GitHub runner "online" is not polled
# (Actions admin token). Auth failures return immediately; connection
# and "process not yet up" retry for up to 5 minutes.
wait_for_runner_process() {
  local i ssh_rc ssh_out
  echo "start-t4: waiting up to 5 min for Runner.Listener on ${instance}"
  for i in $(seq 1 30); do
    ssh_rc=0
    ssh_out="$(gcloud compute ssh "$instance" "${gcloud_args[@]}" \
      --quiet \
      --command='pgrep -f Runner.Listener >/dev/null' \
      --ssh-flag='-o StrictHostKeyChecking=no' \
      --ssh-flag='-o UserKnownHostsFile=/dev/null' \
      --ssh-flag='-o ConnectTimeout=8' \
      --ssh-flag='-o BatchMode=yes' 2>&1)" || ssh_rc=$?
    if [[ "$ssh_rc" -eq 0 ]]; then
      echo "start-t4: Runner.Listener is up"
      return 0
    fi
    if echo "$ssh_out" | grep -Eqi \
      'Permission denied|There is no instance|You do not currently have an active account|not authorized|OS Login|Failed to find|invalid ssh key|Could not SSH into the instance'; then
      echo "::warning::cannot check Runner.Listener over gcloud ssh without extra credentials. VM is RUNNING; GitHub runner online is not polled (Actions admin token). Jobs that need kf-hw-full may stay queued until the listener registers."
      echo "$ssh_out"
      return 0
    fi
    echo "start-t4: runner not up yet (try ${i}/30)"
    sleep 10
  done
  echo "::warning::${instance} is RUNNING but Runner.Listener was not seen within 5 min. Jobs that need kf-hw-full may stay queued."
  return 0
}

status=''
if ! status="$(gcloud compute instances describe "$instance" "${gcloud_args[@]}" --format='get(status)' 2>/dev/null)"; then
  echo "::warning::cannot describe ${instance} (${zone}, ${project}). Start kf-runner-gpu-1 by hand:"
  echo "  ${manual}"
  echo "If the VM is still named kenforma-gpu (INSTALL.md create example):"
  echo "  gcloud compute instances start kenforma-gpu --zone=${zone} --project=${project}"
  echo "docs/self-hosted-runner.md §5.6"
  exit 0
fi

echo "start-t4: ${instance} status=${status}"
if [[ "$status" == RUNNING ]]; then
  echo "start-t4: already RUNNING"
  wait_for_runner_process
  exit 0
fi

if ! gcloud compute instances start "$instance" "${gcloud_args[@]}"; then
  echo "::warning::gcloud start failed for ${instance}. Start kf-runner-gpu-1 by hand:"
  echo "  ${manual}"
  echo "docs/self-hosted-runner.md §5.6"
  exit 0
fi

# Spot start can take a minute before the runner process is listening.
for _ in 1 2 3 4 5 6 7 8 9 10; do
  status="$(gcloud compute instances describe "$instance" "${gcloud_args[@]}" --format='get(status)' 2>/dev/null || true)"
  echo "start-t4: ${instance} status=${status}"
  if [[ "$status" == RUNNING ]]; then
    echo "start-t4: RUNNING"
    wait_for_runner_process
    exit 0
  fi
  sleep 6
done
echo "::warning::${instance} did not reach RUNNING. Jobs that need kf-hw-full may stay queued. Start by hand: ${manual}"
exit 0
