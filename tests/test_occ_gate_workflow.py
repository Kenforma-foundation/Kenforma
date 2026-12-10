"""
tests/test_occ_gate_workflow.py
===============================
The OCC machinery the three test tiers share, pinned: the gate runners,
the locked 8.0.1.2 env (``ci/occ-gate/prep.sh``), the worker knob and the
pytest line (``ci/occ-gate/run.sh``). The per-PR ``occ-gate.yml`` and
its ``full-occ`` label are gone (Lead 2, 2026-09-28 20:52 CT); what it
ran moved to ``checkpoint.yml`` on main, and PRs get ``pr-tier.yml``.

* Only the tier jobs that run OCC tests ask for
  ``[self-hosted, linux, kf-occ-gate]`` (kf-runner-gpu2,
  kf-runner-cpu-1, kf-runner-gate-3 and kf-runner-gate-4;
  tests/test_runner_labels.py GATE_RUNNERS owns the table): the
  ``occ`` jobs of pr-tier.yml, checkpoint.yml and release.yml. Each one's
  first step after its checkout is ``runner_kind.sh occ-gate``, before
  any env, pip or pytest work.
* pythonocc-core 8.0.1.2 only: no workflow, no ci/ script and no lock
  names 7.9.3.
* GPU seat 4's env cache, now in prep.sh: ``~/.cache/kf-occ-envs`` of
  the runner user from ``ci/occ_gate.py cache-root``, refused inside
  ``_work``; env-prep with its 2-env / 20 GB defaults (no override); a
  sha256-checked micromamba at the helper's path; the env marked
  complete, then sealed read-only; every failure infra (exit 3).
* One knob, ``OCC_GATE_WORKERS``, default 4; run.sh passes it to every
  parallel side, ``-m occ -n "$workers" --dist loadgroup -p no:pytest-qt``
  (``--dist loadgroup`` explicit: an ``xdist_group`` stays on one worker).
* No rerun-to-green, skip or deselect in any tier's test steps.

* ``render-benchmark.yml`` and ``render-examples.yml`` also name
  ``kf-occ-gate``, but with ``t4`` so only gpu2 matches
  (tests/test_render_benchmark_workflow.py,
  tests/test_render_examples_workflow.py).

Owned by the QA seat. Reads the workflows and the ci/ scripts.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path

from tests.test_runner_labels import GATE_RUNNERS, matches


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / '.github' / 'workflows'
TIERS = {'pr-tier.yml': 'occ', 'checkpoint.yml': 'occ', 'release.yml': 'occ'}
RUN_SH = REPO_ROOT / 'ci' / 'occ-gate' / 'run.sh'
PREP_SH = REPO_ROOT / 'ci' / 'occ-gate' / 'prep.sh'
GATE_LABELS = ['self-hosted', 'linux', 'kf-occ-gate']


def _load(name: str) -> dict:
    import yaml
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding='utf-8'))


def _docs() -> dict:
    return {name: _load(name) for name in TIERS}


def _code(text: str) -> str:
    return '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))


# ── checks; each takes the parsed docs or the text so mutants can hit it ──

def assert_gate_jobs(docs: dict) -> None:
    for name, doc in docs.items():
        gated = sorted(j for j, job in doc['jobs'].items() if job.get('runs-on') == GATE_LABELS)
        assert gated == [TIERS[name]], (name, gated)
        for job_name, job in doc['jobs'].items():
            labels = job.get('runs-on')
            if job_name != TIERS[name]:
                assert 'kf-occ-gate' not in [str(x).lower() for x in labels], (name, job_name)
        job = doc['jobs'][TIERS[name]]
        assert matches(job['runs-on']) == GATE_RUNNERS, name
        assert job['permissions'] == {'contents': 'read'}, (name, job['permissions'])
        steps = job['steps']
        kind = [i for i, s in enumerate(steps)
                if re.fullmatch(r'bash (gatetools|head)/ci/runner_kind\.sh occ-gate',
                                str(s.get('run', '')).strip())]
        assert kind, name
        work = [i for i, s in enumerate(steps)
                if re.search(r'prep\.sh|run\.sh|micromamba|pip install|pytest|env-prep',
                             str(s.get('run', '')))]
        assert work and min(work) > kind[0], (name, kind, work)
        assert all(str(s.get('uses', '')).startswith('actions/') for s in steps[:kind[0]]), name
        for step in steps:
            code = str(step.get('run', ''))
            if 'run.sh side' in code:
                assert 'continue-on-error' not in step, (name, step.get('name'))
                assert int(step['env']['OCC_GATE_SIDE_MINUTES']) < job['timeout-minutes']


def assert_801_only(texts: dict) -> None:
    for name, text in texts.items():
        for bad in ('7.9.3', '7_9_3', 'full-occ'):
            assert bad not in text, (name, bad)
        # '793' as a bare token (an env or lock name like occ793), not a PR
        # number: hardware.yml cites #2793 since #2855.
        assert not re.search(r'(?<![#\d])793(?!\d)', text), (name, '793')
    assert 'OCC_VERSION=8.0.1.2' in texts['ci/tiers.conf']


def assert_env_cache(prep: str) -> None:
    code = _code(prep)
    for needle in (
            'rc=0; root=$($H cache-root --workspace "${RUNNER_WORKSPACE:-}") || rc=$?',
            '[[ $rc -eq 0 ]] || infra ',
            'mkdir -p "$root" || infra ',
            'echo "OCC_GATE_ROOT=$root" >> "$GITHUB_ENV"',
            'export OCC_GATE_ROOT="$root"',
            'lock="$here/occ-gate/occ-$v.lock"',
            'echo "OCC_VENV=$venv" >> "$GITHUB_ENV"',
            '"$venv/bin/python" -m pip install --no-user -q -c "$here/constraints-ezdxf.txt" -e "${tree}[dev]"'):
        assert needle in code, needle
    assert re.search(r'^v=8\.0\.1\.2$', code, re.M)
    assert '/opt/' not in code
    assert code.index('cache-root') < code.index('env-prep')
    call = re.search(r'\$H env-prep ([^)]*)\)', code).group(1)
    assert call == '--root "$OCC_GATE_ROOT" --lock "$lock"', call
    assert '"$MM" create -y -q -p "$prefix" -f "$lock"' in code
    assert '{ rm -rf "$prefix"; infra "micromamba create failed' in code
    create = code.index('"$MM" create')
    marker = code.index('touch "$prefix/.complete"')
    sealed = code.index('$H seal --path "$prefix"')
    assert create < marker < sealed, 'seal the env after the marker'
    assert re.search(r'[0-9a-f]{64}  \$RUNNER_TEMP/mm/mm\.tar\.bz2" \| sha256sum -c -', code)
    assert 'infra() { echo "$1" > "$OUT/infra.txt"; echo "::error::INFRA: $1"; exit 3; }' in code
    assert not re.search(r'chmod\s+-R\s+[au]\+w', code)


def assert_workers_knob(docs: dict, run_sh: str) -> None:
    pr = docs['pr-tier.yml']
    assert pr['env']['OCC_GATE_WORKERS'] == "${{ inputs.workers || '8' }}"
    on = pr.get('on', pr.get(True))            # YAML 1.1 reads a bare `on` as True
    assert str(on['workflow_dispatch']['inputs']['workers']['default']) == '8'
    for name in ('checkpoint.yml', 'release.yml'):
        assert docs[name]['env']['OCC_GATE_WORKERS'] == '4', name
    for name, doc in docs.items():
        for job in doc['jobs'].values():
            assert 'OCC_GATE_WORKERS' not in (job.get('env') or {}), name
            for step in job.get('steps') or []:
                assert 'OCC_GATE_WORKERS' not in (step.get('env') or {}), name
    code = _code(run_sh)
    assert '"$OCC_GATE_WORKERS" "$minutes"' in code
    assert '-m occ -n "$workers" --dist loadgroup -p no:pytest-qt' in code
    # Exactly one --dist, and it is loadgroup (Kernel review via Lead 2).
    assert re.findall(r'--dist[ =](\S+)', code) == ['loadgroup'], re.findall(r'--dist[ =](\S+)', code)
    assert re.findall(r'-n \d+', code) == []
    assert '0 10 "${lost[@]}"' in code


def assert_no_rerun_or_skip(docs: dict, run_sh: str, prep: str) -> None:
    texts = [run_sh, prep]
    for doc in docs.values():
        texts += [str(s.get('run', '')) for s in doc['jobs']['occ']['steps']]
    for text in texts:
        for bad in ('--reruns', '--lf', '--last-failed', '--deselect', ' -k ',
                    '--sw', '--stepwise', 'xfail', '-p no:xdist'):
            assert bad not in text, bad


def check_all(docs: dict, texts: dict, run_sh: str, prep: str) -> None:
    assert_gate_jobs(docs)
    assert_801_only(texts)
    assert_env_cache(prep)
    assert_workers_knob(docs, run_sh)
    assert_no_rerun_or_skip(docs, run_sh, prep)


def _texts() -> dict:
    names = [f'.github/workflows/{n}' for n in sorted(p.name for p in WORKFLOWS.glob('*.yml'))]
    names += ['ci/occ_gate.py', 'ci/occ-gate/run.sh', 'ci/occ-gate/prep.sh', 'ci/tiers.conf',
              'ci/check_pr_body_ci.py', 'ci/affected.py', 'ci/checkpoint.py']
    return {n: (REPO_ROOT / n).read_text(encoding='utf-8') for n in names}


# ── the tests ──────────────────────────────────────────────────────────

def test_only_the_tier_occ_jobs_ask_for_the_gate_runners():
    assert_gate_jobs(_docs())


def test_no_workflow_or_script_names_7_9_3_or_the_old_label():
    assert_801_only(_texts())


def test_prep_keeps_the_seat_4_env_cache():
    assert_env_cache(PREP_SH.read_text(encoding='utf-8'))


def test_one_worker_knob_defaulting_to_four():
    assert_workers_knob(_docs(), RUN_SH.read_text(encoding='utf-8'))


def test_no_rerun_skip_or_deselect_in_the_tiers():
    assert_no_rerun_or_skip(_docs(), RUN_SH.read_text(encoding='utf-8'),
                            PREP_SH.read_text(encoding='utf-8'))


def assert_default_cap(run_sh: str, conf_text: str) -> None:
    """run.sh's default side cap is the PR tier's 45 (Lead 2, 2026-11-02; was #2832's 30
    cap, timed out at -n 4 on kf-runner-cpu-1): ci/tiers.conf PR_TIER_SIDE_MINUTES, never main's old 28."""
    code = '\n'.join(ln for ln in run_sh.splitlines() if not ln.lstrip().startswith('#'))
    cap = re.findall(r'minutes="\$\{OCC_GATE_SIDE_MINUTES:-(\d+)\}"', code)
    conf = dict(ln.split('=', 1) for ln in conf_text.splitlines()
                if ln.strip() and not ln.lstrip().startswith('#'))
    assert cap == ['45'] == [conf['PR_TIER_SIDE_MINUTES']], (cap, conf.get('PR_TIER_SIDE_MINUTES'))


def test_run_sh_default_cap_is_the_pr_tier_cap():
    run_sh = RUN_SH.read_text(encoding='utf-8')
    conf = (REPO_ROOT / 'ci' / 'tiers.conf').read_text(encoding='utf-8')
    assert_default_cap(run_sh, conf)
    for label, sh, cf in (
            ('run.sh back to 30', run_sh.replace('OCC_GATE_SIDE_MINUTES:-45}', 'OCC_GATE_SIDE_MINUTES:-30}'), conf),
            ('run.sh default removed', run_sh.replace('"${OCC_GATE_SIDE_MINUTES:-45}"', '"$OCC_GATE_SIDE_MINUTES"'), conf),
            ('tiers.conf drifts', run_sh, conf.replace('PR_TIER_SIDE_MINUTES=45', 'PR_TIER_SIDE_MINUTES=30'))):
        try:
            assert_default_cap(sh, cf)
        except AssertionError:
            continue
        raise AssertionError(f'mutant survived: {label}')


def test_the_per_pr_gate_workflow_is_gone():
    assert not (WORKFLOWS / 'occ-gate.yml').exists()
    named = sorted(p.name for p in WORKFLOWS.glob('*.y*ml')
                   if 'kf-occ-gate' in p.read_text(encoding='utf-8').lower())
    assert named == sorted([
        *TIERS, 'render-benchmark.yml', 'render-examples.yml']), named


def test_micromamba_is_installed_as_micromamba_at_the_helpers_path():
    text = (REPO_ROOT / 'ci' / 'occ_gate.py').read_text(encoding='utf-8')
    version = re.search(r"^MICROMAMBA = '([^']+)'$", text, re.M).group(1)
    binary = re.search(r"^MICROMAMBA_BIN = f'([^']+)'$", text, re.M).group(1)
    binary = binary.replace('{MICROMAMBA}', version)
    prep = PREP_SH.read_text(encoding='utf-8')
    mm = re.search(r'^MM="([^"]+)"$', prep, re.M).group(1)
    assert mm == f'$OCC_GATE_ROOT/{binary}', mm
    assert f'micromamba-{version}-0.tar.bz2' in prep
    assert 'install -m 0755 "$RUNNER_TEMP/mm/bin/micromamba" "$MM"' in prep
    legacy = f'"$OCC_GATE_ROOT/bin/micromamba-{version}"'
    drop = prep.index(f'rm -f {legacy}')
    assert prep.index(f'[[ -f {legacy} ]]') < drop < prep.index('mkdir -p "$(dirname "$MM")"')


def test_each_mutant_fails_the_pins():
    """One mutant per property. A survivor means the check is decorative."""
    docs, texts = _docs(), _texts()
    run_sh = RUN_SH.read_text(encoding='utf-8')
    prep = PREP_SH.read_text(encoding='utf-8')
    check_all(docs, texts, run_sh, prep)                   # positive control

    def dies(mutate=None, sh=run_sh, pr=prep, text=None) -> None:
        trial = copy.deepcopy(docs)
        if mutate:
            mutate(trial)
        trial_texts = dict(texts)
        if text:
            key, old, new = text
            assert old in trial_texts[key], old
            trial_texts[key] = trial_texts[key].replace(old, new)
        try:
            check_all(trial, trial_texts, sh, pr)
        except (AssertionError, KeyError, TypeError, AttributeError, ValueError, IndexError):
            return
        raise AssertionError('mutant survived')

    def occ(t, name='pr-tier.yml'):
        return t[name]['jobs']['occ']

    # Routing: the occ job leaves the gate runners, or another job lands there.
    for labels in (['self-hosted', 'linux', 'kf-hw-quick'], ['self-hosted', 'linux', 'gpu'],
                   ['self-hosted', 'linux']):
        dies(lambda t, v=labels: occ(t, 'checkpoint.yml').__setitem__('runs-on', v))
    dies(lambda t: t['pr-tier.yml']['jobs']['report'].__setitem__('runs-on', GATE_LABELS))
    dies(lambda t: t['checkpoint.yml']['jobs']['quick'].__setitem__(
        'runs-on', ['self-hosted', 'linux', 'kf-occ-gate']))
    # Runner kind first, then the work.
    dies(lambda t: occ(t)['steps'].pop(1))
    dies(lambda t: occ(t, 'release.yml')['steps'].insert(1, occ(t, 'release.yml')['steps'].pop(
        next(i for i, s in enumerate(occ(t, 'release.yml')['steps'])
             if 'prep.sh' in str(s.get('run', ''))))))
    dies(lambda t: occ(t)['permissions'].__setitem__('contents', 'write'))
    dies(lambda t: next(s for s in occ(t)['steps'] if 'run.sh side' in str(s.get('run', '')))
         .__setitem__('continue-on-error', True))
    dies(lambda t: next(s for s in occ(t, 'checkpoint.yml')['steps']
                        if 'run.sh side' in str(s.get('run', '')))['env']
         .__setitem__('OCC_GATE_SIDE_MINUTES', '600'))
    # 7.9.3 or the old label back anywhere.
    dies(text=('.github/workflows/checkpoint.yml', "'17 8 * * *'", "'17 8 * * *'\n# 7.9.3"))
    dies(text=('ci/occ_gate.py', "VERSIONS = ('8.0.1.2',)", "VERSIONS = ('7.9.3', '8.0.1.2')"))
    dies(text=('ci/tiers.conf', 'OCC_VERSION=8.0.1.2', 'OCC_VERSION=7.9.3'))
    dies(text=('ci/tiers.conf', 'OCC_VERSION=8.0.1.2', 'OCC_VERSION=8.0.1.2\nENV=occ793'))
    dies(text=('.github/workflows/pr-tier.yml', 'name: pr-tier\n', 'name: pr-tier\n# full-occ\n'))
    # Env cache.
    dies(pr=prep.replace('[[ $rc -eq 0 ]] || infra ', 'true || infra '))
    dies(pr=prep.replace('--workspace "${RUNNER_WORKSPACE:-}"', '--workspace /'))
    dies(pr=prep.replace('echo "OCC_GATE_ROOT=$root" >> "$GITHUB_ENV"', 'true'))
    dies(pr=prep.replace('$H seal --path "$prefix"', 'true'))
    dies(pr=prep.replace('touch "$prefix/.complete"', 'true'))
    dies(pr=prep.replace('| sha256sum -c -', '| cat'))
    dies(pr=prep.replace('--lock "$lock")', '--lock "$lock" --min-free-gb 1)'))
    dies(pr=prep.replace('--lock "$lock")', '--lock "$lock" --keep 9)'))
    dies(pr=prep.replace('v=8.0.1.2\n', 'v=7.9.3\n'))
    dies(pr=prep.replace('exit 3; }', 'exit 1; }'))
    dies(pr=prep.replace(' -c "$here/constraints-ezdxf.txt"', ''))
    # The knob.
    dies(lambda t: t['pr-tier.yml']['env'].__setitem__('OCC_GATE_WORKERS', "${{ inputs.workers || '4' }}"))
    dies(lambda t: occ(t)['env'].__setitem__('OCC_GATE_WORKERS', '6'))
    dies(sh=run_sh.replace('-m occ -n "$workers"', '-m occ -n 8'))
    dies(sh=run_sh.replace(' -p no:pytest-qt', ''))
    dies(sh=run_sh.replace(' --dist loadgroup', ''))
    dies(sh=run_sh.replace('--dist loadgroup', '--dist worksteal'))
    dies(sh=run_sh.replace('--dist loadgroup', '--dist load'))
    dies(sh=run_sh.replace('-p no:pytest-qt \\', '-p no:pytest-qt --dist=load \\'))
    dies(sh=run_sh.replace(' -m occ ', ' -m occ --reruns 2 '))
    dies(lambda t: occ(t, 'release.yml')['steps'][-3].__setitem__(
        'run', 'python -m pytest --lf'))
