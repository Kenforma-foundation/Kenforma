"""
tests/test_runner_kind.py
=========================
``ci/runner_kind.sh`` and where hardware.yml runs it, pinned.

Each hardware.yml job runs ``ci/runner_kind.sh`` as its first step
after checkout. It maps ``RUNNER_NAME`` to a kind (``aduggleby`` is
``laptop``, ``kf-runner-gpu-1`` and ``kf-runner-gpu2`` are
``cloud-gpu``; ``kf-runner-cpu-1``, the second occ gate runner, is
written as ``cloud-gpu`` too and takes quick (no argument) and
``occ-gate`` only, never ``laptop`` or ``cloud-gpu``; Lead 2,
2026-09-28 14:08 CT; ``kf-runner-gate-3`` and ``kf-runner-gate-4`` are
dual-role GCE runners, quick and ``occ-gate``, since 2026-11-01;
``kf-runner-l4-1`` is the new GCP L4 (quick / ``cloud-gpu``);
``kf-runner-cpu-2`` takes quick; ``kf-runner-quick-5`` is a quick-only GCE
runner, quick and nothing else; Lead 2 GO 2026-09-29 10:46 CT), checks that against
the DMI product name (GCE VMs say ``Google Compute Engine``), and
appends ``KF_RUNNER_KIND`` to ``$GITHUB_ENV``. full passes ``full``,
so a mislabelled runner fails there, before the install (on
2026-09-27 the T4 still carried ``gpu`` and took main's full, run
36315531572). Every pytest step refuses to run without the variable.
``tests/conftest.py`` reads it (tests/test_runner_kind_gating.py).

Both jobs' Record step also prints ``nproc``, ``free -g``,
``df -h "$GITHUB_WORKSPACE"``, ``lscpu`` and ``lsblk``, and quick's
pytest steps run ``-v -rfE --durations=25``: the T4's first quick runs
(PR #2720) were cancelled at the cap with 24 failures and no ids, no
core count and no slowest-test list. Quick's pure-Python tier also
runs ``--dist worksteal`` (one worker was left alone with the slow
example builds for 9.5 min), sets ``EGL_PLATFORM=surfaceless`` (its
llvmpipe EGL children had no display to open on the T4) and
``PYTHONUNBUFFERED=1``, and prints UTC markers and an import-time
probe before pytest, so the start-up can be split.

Before that tier, quick pre-warms pytest's assertion-rewrite cache:
eight ``--collect-only`` processes (``xargs -P 8``, every 8th test
file each) write ``__pycache__/*.<tag>-pytest-<version>.pyc`` with
``PYTHONDONTWRITEBYTECODE`` unset, so the eight xdist workers read the
rewritten modules instead of each rewriting all of tests/ (the T4 spent
7m36s and 8m22s collecting, PR #2720). The step is non-fatal: the tier
re-collects every file and reports any collection error itself. Nothing
in the workflow or the scripts it runs may turn bytecode writing off,
move ``PYTHONPYCACHEPREFIX``, or pass ``-B`` or ``--assert=plain`` to
    the tier. quick's cap is 60 (was 45; display 25 does not fit
    setup ~4 + Pure-Python ~22 + pre-warm 5 + display 25 = ~56).

Owned by the QA seat. Pure Python plus bash; reads hardware.yml and
the script.
"""

from __future__ import annotations

import copy
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_runner_labels import GATE_RUNNERS, _assert_loud


REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
SCRIPT = REPO_ROOT / 'ci' / 'runner_kind.sh'

KIND_RUNS = {
    'quick-shard': 'bash ci/runner_kind.sh',
    'full': 'bash ci/runner_kind.sh full',
    'laptop-display': 'bash ci/runner_kind.sh laptop',
}
GUARD = ': "${KF_RUNNER_KIND:?'
INSTALL = 'Install kenforma and the test tools'
#: quick's -m arguments, as they were before the T4 (the gating is in
#: conftest, not in a marker expression). The last marker is forwarded
#: to scripts/rerun_known_worker_crashes.py on the xvfb display tier.
QUICK_M_ARGS = [
    'pytest',
    # Pure-Python tier has two mutually-exclusive if/else branches (#4700):
    # PR-scoped affected files vs full tests/ fallback.
    'pytest', '"not occ and not gpu and not display and not latex"',
    'pytest', '"not occ and not gpu and not display and not latex"',
    'pytest', "'display and not occ and not gpu'",
    "'display and not occ and not gpu'",
    # JAX pins (CPU jax): pip installs jax, pytest runs only the -k jax
    # nodes of tests/test_assembly_angle_align.py (#4188 N3).
    'pip', 'pytest',
]
#: full's -m arguments in step order. The xvfb display tier forwards
#: ``-m 'display and not occ and not gpu'`` to the known-crash rerun
#: the same way quick does; an extra or missing copy changes this list.
#: ``tests.test_hardware_full_serial_display`` and ``tests.occ_display_pins``
#: are the two ``--check-log`` readers (skips are not success).
FULL_M_ARGS = [
    'tests.hardware_manifest',
    'pytest', '"not gpu and not display and not latex"',
    '"not gpu and not display and not latex"',
    'pytest', '"gpu or display"',
    '"gpu or display"',
    'pytest', "'display and not occ and not gpu'",
    "'display and not occ and not gpu'",
    'pytest', "'display and occ'",
    'tests.occ_display_pins',
]
GCE = 'Google Compute Engine'
#: The gate-only GCE runners (Lead 2 GO 2026-09-29 06:43 CT): the occ gate
#: and nothing else.
GATE_ONLY = ('kf-runner-gate-3', 'kf-runner-gate-4')
#: The quick-only GCE runners (Lead 2 GO 2026-09-29 10:46 CT): quick (no argument) and
#: nothing else.
QUICK_ONLY = ('kf-runner-quick-5',)
QUICK_ONLY_CHECK = 'if [[ "$runner" == kf-runner-quick-5 && -n "$want" ]]; then'
GATE_CHECK = re.compile(r'^if \[\[ "\$want" == occ-gate (&& "\$runner" != \S+ )+\]\]; then$', re.M)
LAPTOP_DMI = 'Latitude 7680'
RECORD = 'Record Qt and PyOpenGL versions'
RESOURCES = (
    'echo "nproc: $(nproc)"',
    'echo "free -g:"; free -g',
    'echo "df -h \\$GITHUB_WORKSPACE:"; df -h "$GITHUB_WORKSPACE"',
    "echo \"lscpu:\"; lscpu | grep -E 'Model name|Thread|Core|MHz'",
    'echo "lsblk:"; lsblk -d -o NAME,ROTA,SIZE,MODEL',
)
PURE = 'Pure-Python tier'
# Lead ruling 2026-09-27: T4 quick measured 19m55s (run 36329835701
# attempt 3) and 21m04s (run 36334003258) at 30. After #2728's rewrite
# cache pre-warm, kf-runner-gpu2 (the L4) measured 10m50s (run
# 36350338782), so the cap was 20. Raised to 30 after #2954 job
# 110032667294 in run 36757887204 (~1218 s) was killed mid-xvfb.
# Raised to 45 (Lead 2, 12:10 CT Oct 8): kf-runner-cpu-1 now spends
# ~22 min in Pure-Python plus ~5 min display plus ~4 min setup/prewarm
# (runs 37794961052, 37797991458), so the 30-min job cap cancelled
# after every step had already succeeded. Display is now 25 (#3498 /
# #3499). Worst budget: setup ~4 + Pure-Python ~22 + pre-warm 5 +
# display 25 = ~56, over 45. Raised to 60; margin ~4 min.
QUICK_TIMEOUT = 60
XVFB_QUICK = 'Quick display tier (xvfb, llvmpipe)'
PREWARM = 'Pre-warm the assertion-rewrite cache'
INSTALL_OK = "${{ !cancelled() && steps.install.outcome == 'success' }}"
#: Each exactly once in the pre-warm step's run.
PREWARM_RUN = (
    'unset PYTHONDONTWRITEBYTECODE\n',
    "find tests -type f \\( -name 'test_*.py' -o -name '*_test.py' \\)",
    'printf \'%s\\0\' "${files[i]}" >> "$prewarm/chunk$(( i % 8 ))"',
    'xargs -0 -n 1 -P 8 bash -c',
    '"$0" -m pytest --collect-only -q -p no:xdist -p no:cacheprovider '
    '"${chunk[@]}"',
    '"$RUNNER_TEMP/kf-venv/bin/python" || status=$?',
)
#: Would stop the pre-warm writing the cache or the tier reading it.
NO_CACHE_ENV = ('PYTHONDONTWRITEBYTECODE', 'PYTHONPYCACHEPREFIX')
NO_CACHE_ARGS = ('--assert', 'PYTEST_DONT_REWRITE', 'PYTEST_ADDOPTS')
NO_B = re.compile(r'(?<![\w-])-B(?![\w-])')
PURE_ENV = {'EGL_PLATFORM': 'surfaceless', 'PYTHONUNBUFFERED': '1'}
IMPORT_PROBE = (
    '-X importtime',
    "-c 'import kenforma, OCC.Core.BRepPrimAPI, PyQt6.QtWidgets'",
    '2> "$RUNNER_TEMP/importtime.txt"',
    'echo "import probe end: $(date -u +%H:%M:%S.%N)"',
    "sort -t'|' -k2 -n \"$RUNNER_TEMP/importtime.txt\" | tail -15",
)
PYTEST_MARKERS = (
    'echo "pytest start: $(date -u +%H:%M:%S.%N)"',
    'trap \'echo "pytest end: $(date -u +%H:%M:%S.%N)"\' EXIT',
)
VERBOSE = {
    'Pure-Python tier': '-v -rfE --durations=25 --tb=short -n 8 --dist worksteal',
    'Quick display tier (xvfb, llvmpipe)':
        '-v -rfEs --durations=25 --kf-profile-fixtures --tb=short',
}


def _load() -> tuple[str, dict]:
    import yaml
    text = HARDWARE.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _m_args(run: str) -> list[str]:
    return re.findall(r'''(?<![\w-])-m\s+("[^"]*"|'[^']*'|\S+)''', run)


def assert_prewarm(doc: dict) -> None:
    """The rewrite cache is warmed in parallel, then read by the tier."""
    quick = doc['jobs']['quick-shard']
    steps = quick['steps']
    names = [step.get('name') for step in steps]
    assert names.count(PREWARM) == 1, names
    at = names.index(PREWARM)
    assert names.index(INSTALL) < at, names
    assert names[at + 1] == 'Select PR plain-tier and display scope', (
        f'{PREWARM} is not followed by scope selection'
    )
    assert names[at + 2] == PURE, f'scope selection is not right before {PURE}'
    prewarm, pure = steps[at], steps[at + 2]
    assert prewarm.get('if') == INSTALL_OK, prewarm.get('if')
    assert pure.get('if') == INSTALL_OK, pure.get('if')
    # Non-fatal: the tier re-collects and reports collection errors.
    assert prewarm.get('continue-on-error') is True, PREWARM
    minutes = prewarm.get('timeout-minutes')
    assert type(minutes) is int and 0 < minutes <= 5, minutes
    assert (prewarm.get('env') or {}) == {'QT_QPA_PLATFORM': 'offscreen'}, (
        prewarm.get('env'))
    run = str(prewarm.get('run', ''))
    for needle in PREWARM_RUN:
        assert run.count(needle) == 1, f'{PREWARM}: {needle!r}'
    assert run.count('-m pytest') == 1, PREWARM
    assert run.index(PREWARM_RUN[0]) < run.index('-m pytest'), (
        f'{PREWARM}: bytecode writing is turned on after pytest')
    pytest_line = run[run.index('-m pytest'):].split('\n', 1)[0]
    assert not re.search(r'(?<![\w-])(-n|--numprocesses|-m|-k)(?![\w-])',
                         pytest_line.replace('-m pytest', '', 1)), (
        f'{PREWARM}: {pytest_line!r}')
    rest = run.replace(PREWARM_RUN[0], '', 1)
    for token in NO_CACHE_ENV + NO_CACHE_ARGS:
        assert token not in rest, f'{PREWARM}: {token}'
    assert not NO_B.search(run), f'{PREWARM}: -B'

    for where, env in (('workflow', doc.get('env')), ('quick', quick.get('env')),
                       *((step.get('name'), step.get('env')) for step in steps)):
        for key in NO_CACHE_ENV + NO_CACHE_ARGS:
            assert key not in (env or {}), f'{where} env sets {key}'
    for step in steps:
        if step is prewarm:
            continue
        step_run = str(step.get('run', ''))
        for token in NO_CACHE_ENV:
            assert token not in step_run, f'quick {step.get("name")}: {token}'
    pure_run = str(pure.get('run', ''))
    for token in NO_CACHE_ARGS:
        assert token not in pure_run, f'quick {PURE}: {token}'
    assert not NO_B.search(pure_run), f'quick {PURE}: -B'
    # The scripts quick runs could write either into $GITHUB_ENV.
    for script in ('ci/runner_kind.sh', 'ci/setup_job_venv.sh'):
        text = (REPO_ROOT / script).read_text(encoding='utf-8')
        for token in NO_CACHE_ENV:
            assert token not in text, f'{script}: {token}'
    ini = (REPO_ROOT / 'pytest.ini').read_text(encoding='utf-8')
    assert '--assert' not in ini and 'enable_assertion_pass_hook' not in ini


def assert_kind_steps(doc: dict) -> None:
    """Runner kind is step 2 in both jobs; every pytest step needs its output."""
    envs = [('workflow', doc.get('env'))]
    full_env = doc['jobs']['full'].get('env') or {}
    assert str(full_env.get('KENFORMA_REQUIRE_XVFB')) == '1', full_env
    assert str(doc['env'].get('KENFORMA_REQUIRE_XVFB')) == '0'
    for other in ('quick', 'quick-shard', 'laptop-display', 'fem', 'quarantine', 'start-t4'):
        other_env = (doc['jobs'][other].get('env') or {})
        assert other_env.get('KENFORMA_REQUIRE_XVFB') in (None, '0'), other

    for job_name, want in KIND_RUNS.items():
        job = doc['jobs'][job_name]
        steps = job['steps']
        envs.append((job_name, job.get('env')))
        assert str(steps[0].get('uses', '')).startswith('actions/checkout@'), (
            f'{job_name}: step 1 is not checkout')
        kind = steps[1]
        assert kind.get('name') == 'Runner kind', f'{job_name}: {kind!r}'
        assert kind.get('id') == 'kind', f'{job_name}: {kind!r}'
        assert str(kind.get('run', '')).strip() == want, (
            f'{job_name}: runs {kind.get("run")!r}; want {want!r}')
        assert 'env' not in kind and 'if' not in kind, job_name
        assert kind.get('continue-on-error') in (None, False), job_name
        names = [step.get('name') for step in steps]
        assert names.index(INSTALL) > 1, f'{job_name}: install before kind'
        pytest_steps = 0
        for index, step in enumerate(steps):
            envs.append((f'{job_name} {step.get("name")}', step.get('env')))
            run = str(step.get('run', ''))
            if index != 1:
                assert 'runner_kind.sh' not in run, (
                    f'{job_name} {step.get("name")}: runs runner_kind.sh again')
                assert not re.search(r'KF_RUNNER_KIND\s*=', run), (
                    f'{job_name} {step.get("name")}: writes KF_RUNNER_KIND')
            if '-m pytest' in run:
                pytest_steps += 1
                assert index > 1, f'{job_name} {step.get("name")}'
                assert GUARD in run, (
                    f'{job_name} {step.get("name")}: no KF_RUNNER_KIND guard')
                assert run.index(GUARD) < run.index('-m pytest'), (
                    f'{job_name} {step.get("name")}: guard after pytest')
            for arg in _m_args(run):
                if job_name == 'laptop-display':
                    continue
                assert 'timing' not in arg, (
                    f'{job_name} {step.get("name")}: -m {arg}; conftest '
                    'gates timing by KF_RUNNER_KIND, not a marker expression')
        assert pytest_steps >= 2, (job_name, pytest_steps)
    for where, env in envs:
        assert 'KF_RUNNER_KIND' not in (env or {}), f'{where} env sets it'

    for job_name in KIND_RUNS:
        record = next(step for step in doc['jobs'][job_name]['steps']
                      if step.get('name') == RECORD)
        run = str(record.get('run', ''))
        for line in RESOURCES:
            assert line in run, f'{job_name} {RECORD}: {line!r} missing'
            assert run.index(line) < run.index('ci/record_qt_pins.py'), (
                f'{job_name} {RECORD}: {line!r} after the pin check')

    quick = doc['jobs']['quick-shard']
    assert quick.get('timeout-minutes') == QUICK_TIMEOUT, (
        f"quick timeout-minutes {quick.get('timeout-minutes')!r}; "
        f'want {QUICK_TIMEOUT}')
    for name, flags in VERBOSE.items():
        run = next(str(step.get('run', '')) for step in quick['steps']
                   if step.get('name') == name)
        if name == PURE:
            assert run.count(flags) == 2, f'quick {name}: {flags!r} missing from a branch'
        else:
            assert flags in run, f'quick {name}: {flags!r} missing'
        assert not re.search(r'(?<![\w-])-q(?![\w-])', run), f'quick {name}: -q'
    pure = next(step for step in quick['steps'] if step.get('name') == PURE)
    pure_env = pure.get('env') or {}
    for key, value in PURE_ENV.items():
        assert str(pure_env.get(key)) == value, (
            f'quick {PURE}: env {key}={pure_env.get(key)!r}; want {value!r}')
    pure_run = str(pure.get('run', ''))
    pytest_at = pure_run.index('-m pytest')
    for needle in IMPORT_PROBE + PYTEST_MARKERS:
        assert needle in pure_run, f'quick {PURE}: {needle!r} missing'
        assert pure_run.index(needle) < pytest_at, (
            f'quick {PURE}: {needle!r} after pytest')
    # PR #4700 has two mutually-exclusive if/else branches (affected vs full).
    assert pure_run.count('-m pytest') == 2, f'quick {PURE}: expected affected/full branches'
    # The xvfb tier has a real DISPLAY; EGL stays on its default there.
    for step in quick['steps'] + doc['jobs']['full']['steps']:
        if step is not pure:
            assert 'EGL_PLATFORM' not in (step.get('env') or {}), (
                step.get('name'))
            assert 'EGL_PLATFORM' not in str(step.get('run', '')), (
                step.get('name'))
    quick_runs = '\n'.join(str(step.get('run', '')) for step in quick['steps'])
    assert [arg for step in quick['steps']
            for arg in _m_args(str(step.get('run', '')))] == QUICK_M_ARGS
    # The cloud GPU has no jax (docs/self-hosted-runner.md, cloud GPU setup).
    assert 'jax.devices' not in quick_runs
    assert 'hardware_manifest' not in quick_runs

    full = doc['jobs']['full']
    assert [arg for step in full['steps']
            for arg in _m_args(str(step.get('run', '')))] == FULL_M_ARGS
    manifest = [index for index, step in enumerate(full['steps'])
                if '-m tests.hardware_manifest --check cloud-gpu'
                in str(step.get('run', ''))]
    assert len(manifest) == 1 and manifest[0] > 1, manifest

    assert_prewarm(doc)

    fem = doc['jobs']['fem']
    fem_names = [step.get('name') for step in fem['steps']]
    assert fem_names[1] == 'Check FEM diff', fem_names
    fem_kind = fem['steps'][2]
    assert fem_kind.get('name') == 'Runner kind'
    assert str(fem_kind.get('run', '')).strip() == 'bash ci/runner_kind.sh', (
        f"fem: runs {fem_kind.get('run')!r}; want 'bash ci/runner_kind.sh' "
        '(kf-fem, not laptop)')
    assert fem_names[3] == 'Preflight MOOSE and gmsh', fem_names
    assert fem_names[4] == 'Preflight conda', fem_names
    assert fem_names[5] == 'Install kenforma and the test tools', fem_names
    assert str(fem['steps'][3].get('run', '')).strip() == 'bash ci/preflight_fem.sh'
    assert str(fem['steps'][4].get('run', '')).strip() == 'bash ci/preflight_conda.sh'
    quick = doc['jobs']['quick-shard']
    quick_names = [step.get('name') for step in quick['steps']]
    assert quick_names[2] == 'Preflight conda', quick_names
    assert quick_names[3] == 'Install kenforma and the test tools', quick_names
    assert str(quick['steps'][2].get('run', '')).strip() == (
        'bash ci/preflight_conda.sh')
    start = doc['jobs']['start-t4']
    assert start.get('continue-on-error') is True
    assert str(start['steps'][1].get('run', '')).strip() == (
        'bash ci/start_kf_runner_gpu_1.sh')
    script = REPO_ROOT / 'ci' / 'start_kf_runner_gpu_1.sh'
    assert script.is_file()
    text = script.read_text(encoding='utf-8')
    assert 'gcloud compute instances start' in text
    assert 'kf-runner-gpu-1' in text
    assert 'us-central1-b' in text
    assert 'neon-partition-509821-r1' in text
    assert 'exit 0' in text
    assert 'Runner.Listener' in text
    assert 'wait_for_runner_process' in text
    assert 'seq 1 30' in text
    assert 'NVIDIA L4' in text


def assert_script_text(text: str) -> None:
    _assert_loud('runner_kind.sh', text, 'case "$runner" in',
                 'KF_DMI_PRODUCT_FILE', "'Google Compute Engine'",
                 'echo "KF_RUNNER_KIND=$kind" >> "$GITHUB_ENV"',
                 runner='$runner')
    assert text.startswith('#!/usr/bin/env bash\n')
    assert 'set -euo pipefail' in text
    assert 'kf-runner-gpu-1' in text and 'kf-runner-gpu2' in text
    assert 'kf-runner-gpu-1 / kf-runner-gpu2 (cloud-gpu)' in text
    assert 'want laptop, cloud-gpu, occ-gate or full' in text
    assert ('if [[ "$want" == occ-gate && "$runner" != kf-runner-gpu2 '
            '&& "$runner" != kf-runner-cpu-1 && "$runner" != kf-runner-gate-3 '
            '&& "$runner" != kf-runner-gate-4 ]]; then' in text)
    # The occ-gate allow-list is exactly test_runner_labels.GATE_RUNNERS
    # (the runners that carry kf-occ-gate): no more, no fewer.
    assert len(GATE_CHECK.findall(text)) == 1, 'want one occ-gate check'
    line = GATE_CHECK.search(text).group(0)
    allowed = set(re.findall(r'"\$runner" != (\S+)', line))
    assert allowed == set(GATE_RUNNERS), (sorted(allowed), sorted(GATE_RUNNERS))
    # kf-runner-gate-3 / -4: quick and the occ gate (2026-11-01).
    assert ('if [[ "$runner" == kf-runner-gate-3 && -n "$want" && "$want" != occ-gate ]] || '
            '[[ "$runner" == kf-runner-gate-4 && -n "$want" && "$want" != occ-gate ]]; then'
            in text)
    for name in GATE_ONLY:
        assert f'  {name})\n    kind=cloud-gpu\n    ;;\n' in text, name
    assert '  kf-runner-cpu-1)\n    kind=cloud-gpu\n    ;;\n' in text
    assert '  kf-runner-l4-1)\n    kind=cloud-gpu\n    ;;\n' in text
    assert '  kf-runner-cpu-2)\n    kind=cloud-gpu\n    ;;\n' in text
    assert ('if [[ "$runner" == kf-runner-cpu-2 && -n "$want" ]]; then'
            in text)
    # kf-runner-quick-5: quick only (Lead 2 GO 2026-09-29 10:46 CT).
    assert text.count(QUICK_ONLY_CHECK) == 1, QUICK_ONLY_CHECK
    for name in QUICK_ONLY:
        assert f'  {name})\n    kind=cloud-gpu\n    ;;\n' in text, name
    # kf-runner-cpu-1 (GCE e2-standard-8, no GPU; 2026-09-28) takes quick
    # (no argument) and the occ gate, nothing else (Lead 2, 14:08 CT).
    assert ('if [[ "$runner" == kf-runner-cpu-1 && -n "$want" '
            '&& "$want" != occ-gate ]]; then' in text)


def _run(script: Path, tmp_path: Path, name: str, dmi: str | None,
         *args: str, preset: str | None = None) -> tuple[int, str, str]:
    env_file = tmp_path / f'github_env_{name}_{len(args)}_{preset}'
    env_file.write_text('', encoding='utf-8')
    dmi_file = tmp_path / 'product_name'
    if dmi is None:
        dmi_file = tmp_path / 'no_such_product_name'
    else:
        dmi_file.write_text(dmi + '\n', encoding='utf-8')
    env = {
        'PATH': '/usr/bin:/bin',
        'RUNNER_NAME': name,
        'GITHUB_ENV': str(env_file),
        'KF_DMI_PRODUCT_FILE': str(dmi_file),
    }
    if preset is not None:
        env['KF_RUNNER_KIND'] = preset
    result = subprocess.run(
        ['bash', str(script), *args], env=env, capture_output=True,
        text=True, timeout=30, check=False)
    return result.returncode, result.stdout, env_file.read_text(encoding='utf-8')


def assert_script_behaviour(script: Path, tmp_path: Path) -> None:
    ok = [
        ('aduggleby', LAPTOP_DMI, (), 'laptop'),
        ('aduggleby', None, (), 'laptop'),
        ('aduggleby', LAPTOP_DMI, ('laptop',), 'laptop'),
        ('kf-runner-gpu-1', GCE, (), 'cloud-gpu'),
        ('kf-runner-gpu-1', GCE, ('cloud-gpu',), 'cloud-gpu'),
        ('kf-runner-gpu-1', GCE, ('full',), 'cloud-gpu'),
        ('kf-runner-gpu2', GCE, (), 'cloud-gpu'),
        ('kf-runner-gpu2', GCE, ('cloud-gpu',), 'cloud-gpu'),
        # the tier OCC jobs: gpu2 or cpu-1, both still written as cloud-gpu
        # (tests/conftest.py knows only laptop and cloud-gpu).
        ('kf-runner-gpu2', GCE, ('occ-gate',), 'cloud-gpu'),
        ('kf-runner-cpu-1', GCE, ('occ-gate',), 'cloud-gpu'),
        # kf-runner-cpu-1 also takes quick (Lead 2, 2026-09-28 14:08 CT),
        # still written as cloud-gpu so conftest keeps the cloud-gpu skips.
        ('kf-runner-cpu-1', GCE, (), 'cloud-gpu'),
        # kf-runner-gate-3 / -4: quick and the occ gate, written as cloud-gpu.
        *[(name, GCE, ('occ-gate',), 'cloud-gpu') for name in GATE_ONLY],
        *[(name, GCE, (), 'cloud-gpu') for name in GATE_ONLY],
        # kf-runner-quick-5: quick (no argument), written as cloud-gpu.
        *[(name, GCE, (), 'cloud-gpu') for name in QUICK_ONLY],
        # kf-runner-cpu-2: quick (no argument), written as cloud-gpu.
        ('kf-runner-cpu-2', GCE, (), 'cloud-gpu'),
        # kf-runner-l4-1: quick and an explicit cloud-gpu, like gpu-1.
        ('kf-runner-l4-1', GCE, (), 'cloud-gpu'),
        ('kf-runner-l4-1', GCE, ('cloud-gpu',), 'cloud-gpu'),
    ]
    for name, dmi, args, kind in ok:
        code, out, written = _run(script, tmp_path, name, dmi, *args)
        assert code == 0, (name, args, out)
        assert written == f'KF_RUNNER_KIND={kind}\n', (name, args, written)
    code, out, written = _run(
        script, tmp_path, 'aduggleby', LAPTOP_DMI, preset='laptop')
    assert code == 0 and written == 'KF_RUNNER_KIND=laptop\n', out
    code, out, written = _run(
        script, tmp_path, 'kf-runner-cpu-1', GCE, preset='cloud-gpu')
    assert code == 0 and written == 'KF_RUNNER_KIND=cloud-gpu\n', out
    for name in GATE_ONLY:
        code, out, written = _run(
            script, tmp_path, name, GCE, 'occ-gate', preset='cloud-gpu')
        assert code == 0 and written == 'KF_RUNNER_KIND=cloud-gpu\n', (name, out)
        code, out, written = _run(
            script, tmp_path, name, GCE, preset='cloud-gpu')
        assert code == 0 and written == 'KF_RUNNER_KIND=cloud-gpu\n', (name, out)

    bad = [
        ('kf-runner-gpu-1', GCE, ('laptop',), None,
         '::error::this job needs a laptop runner; runner kf-runner-gpu-1 '
         'is cloud-gpu'),
        ('kf-runner-gpu2', GCE, ('laptop',), None,
         '::error::this job needs a laptop runner; runner kf-runner-gpu2 '
         'is cloud-gpu'),
        ('kf-runner-gpu2', GCE, ('full',), None,
         '::error::hardware.yml full runs only on kf-runner-gpu-1 (L4); '
         'runner kf-runner-gpu2 took it'),
        ('kf-runner-l4-1', GCE, ('full',), None,
         '::error::hardware.yml full runs only on kf-runner-gpu-1 (L4); '
         'runner kf-runner-l4-1 took it'),
        ('aduggleby', LAPTOP_DMI, ('full',), None,
         '::error::hardware.yml full runs only on kf-runner-gpu-1 (L4); '
         'runner aduggleby took it'),
        ('aduggleby', LAPTOP_DMI, ('cloud-gpu',), None,
         '::error::this job needs a cloud-gpu runner; runner aduggleby is '
         'laptop'),
        # The pre-2026-09-27 spelling. Andrew re-registered the T4 as
        # kf-runner-gpu-1; the old name must fail loudly, not map.
        ('kf-runner-gpu1', GCE, (), None,
         '::error::runner kf-runner-gpu1 is not in ci/runner_kind.sh'),
        # The L4 is kf-runner-gpu2; a neighbouring name must not map.
        ('kf-runner-gpu3', GCE, (), None,
         '::error::runner kf-runner-gpu3 is not in ci/runner_kind.sh'),
        ('aduggleby-cpu-2', LAPTOP_DMI, (), None,
         '::error::runner aduggleby-cpu-2 is not in ci/runner_kind.sh'),
        ('kf-runner-gpu-1', LAPTOP_DMI, (), None,
         '::error::runner kf-runner-gpu-1 is mapped to cloud-gpu'),
        ('kf-runner-gpu-1', None, (), None,
         '::error::runner kf-runner-gpu-1 is mapped to cloud-gpu'),
        ('kf-runner-gpu2', LAPTOP_DMI, (), None,
         '::error::runner kf-runner-gpu2 is mapped to cloud-gpu'),
        ('kf-runner-gpu2', None, (), None,
         '::error::runner kf-runner-gpu2 is mapped to cloud-gpu'),
        ('aduggleby', GCE, (), None,
         '::error::runner aduggleby is mapped to laptop'),
        ('kf-runner-gpu-1', GCE, (), 'laptop',
         '::error::runner kf-runner-gpu-1 has KF_RUNNER_KIND=laptop preset'),
        ('kf-runner-gpu2', GCE, (), 'laptop',
         '::error::runner kf-runner-gpu2 has KF_RUNNER_KIND=laptop preset'),
        # GPU seat 4: occ-gate mode refuses every runner but gpu2 and
        # cpu-1, including made-up names and either on the wrong hardware.
        *[(name, dmi, ('occ-gate',), None,
           '::error::the occ gate runs only on kf-runner-gpu2, '
           'kf-runner-cpu-1, kf-runner-gate-3 or kf-runner-gate-4; '
           f'runner {name} took it')
          for name, dmi in (
              ('kf-runner-gpu-1', GCE), ('aduggleby', LAPTOP_DMI),
              ('aduggleby-cpu-2', LAPTOP_DMI),
              ('kf-runner-gpu3', GCE), ('kf-runner-gpu2-old', GCE),
              ('KF-RUNNER-GPU2', GCE), ('fake-occ-gate-runner', GCE),
              ('kf-runner-cpu1', GCE), ('kf-runner-cpu-1-old', GCE),
              ('KF-RUNNER-CPU-1', GCE), ('kf-runner-cpu-3', GCE),
              # Neighbours of the gate-only names must not get through.
              ('kf-runner-gate-5', GCE), ('kf-runner-gate-2', GCE),
              ('kf-runner-gate-30', GCE), ('kf-runner-gate3', GCE),
              ('KF-RUNNER-GATE-3', GCE), ('kf-runner-gate-4-old', GCE))],
        ('kf-runner-gpu2', LAPTOP_DMI, ('occ-gate',), None,
         '::error::runner kf-runner-gpu2 is mapped to cloud-gpu'),
        ('kf-runner-gpu2', GCE, ('occ-gate',), 'laptop',
         '::error::runner kf-runner-gpu2 has KF_RUNNER_KIND=laptop preset'),
        ('kf-runner-cpu-1', LAPTOP_DMI, ('occ-gate',), None,
         '::error::runner kf-runner-cpu-1 is mapped to cloud-gpu'),
        ('kf-runner-cpu-1', None, ('occ-gate',), None,
         '::error::runner kf-runner-cpu-1 is mapped to cloud-gpu'),
        ('kf-runner-cpu-1', GCE, ('occ-gate',), 'laptop',
         '::error::runner kf-runner-cpu-1 has KF_RUNNER_KIND=laptop preset'),
        # kf-runner-cpu-1 takes quick and the occ gate only: full
        # (laptop) and an explicit cloud-gpu still fail on it, even on
        # GCE and with a matching preset.
        *[('kf-runner-cpu-1', GCE, args, preset,
           '::error::runner kf-runner-cpu-1 takes only quick '
           '(ci/runner_kind.sh) and the occ gate (ci/runner_kind.sh '
           f"occ-gate); this job asked for '{args[0]}'")
          for args in (('laptop',), ('cloud-gpu',), ('full',))
          for preset in (None, 'cloud-gpu', 'laptop')],
        # quick on cpu-1 keeps the DMI and preset checks.
        ('kf-runner-cpu-1', LAPTOP_DMI, (), None,
         '::error::runner kf-runner-cpu-1 is mapped to cloud-gpu'),
        ('kf-runner-cpu-1', None, (), None,
         '::error::runner kf-runner-cpu-1 is mapped to cloud-gpu'),
        ('kf-runner-cpu-1', GCE, (), 'laptop',
         '::error::runner kf-runner-cpu-1 has KF_RUNNER_KIND=laptop preset'),
        # No other tier name gets through on cpu-1.
        *[('kf-runner-cpu-1', GCE, (asked,), None,
           f"::error::ci/runner_kind.sh was asked for kind '{asked}' on "
           'runner kf-runner-cpu-1')
          for asked in ('quick', 'gpu', 'timing')],
        ('aduggleby', LAPTOP_DMI, ('gpu',), None,
         "::error::ci/runner_kind.sh was asked for kind 'gpu' on runner "
         'aduggleby'),
        # kf-runner-gate-3 / -4 take quick and the occ gate: full
        # (laptop) and an explicit cloud-gpu fail, on GCE and with
        # any preset.
        *[(name, GCE, args, preset,
           f'::error::runner {name} takes only quick '
           '(ci/runner_kind.sh) and the occ gate (ci/runner_kind.sh '
           f"occ-gate); this job asked for '{args[0]}'")
          for name in GATE_ONLY
          for args in (('laptop',), ('cloud-gpu',), ('full',))
          for preset in (None, 'cloud-gpu', 'laptop')],
        # kf-runner-cpu-2 takes quick only.
        *[('kf-runner-cpu-2', GCE, (asked,), preset,
           '::error::runner kf-runner-cpu-2 takes only quick '
           '(ci/runner_kind.sh with no argument); this job asked for '
           f"'{asked}'")
          for asked in ('occ-gate', 'laptop', 'cloud-gpu', 'full')
          for preset in (None, 'cloud-gpu', 'laptop')],
        # kf-runner-l4-1: full fails; occ-gate is not on the allow-list.
        ('kf-runner-l4-1', GCE, ('laptop',), None,
         '::error::this job needs a laptop runner; runner kf-runner-l4-1 '
         'is cloud-gpu'),
        ('kf-runner-l4-1', GCE, ('occ-gate',), None,
         '::error::the occ gate runs only on kf-runner-gpu2, '
         'kf-runner-cpu-1, kf-runner-gate-3 or kf-runner-gate-4; '
         'runner kf-runner-l4-1 took it'),
        ('kf-runner-l4-1', LAPTOP_DMI, (), None,
         '::error::runner kf-runner-l4-1 is mapped to cloud-gpu'),
        # The gate on them keeps the DMI and preset checks.
        *[(name, dmi, ('occ-gate',), preset,
           f'::error::runner {name} {message}')
          for name in GATE_ONLY
          for dmi, preset, message in (
              (LAPTOP_DMI, None, 'is mapped to cloud-gpu'),
              (None, None, 'is mapped to cloud-gpu'),
              (GCE, 'laptop', 'has KF_RUNNER_KIND=laptop preset'))],
        # quick on them keeps the DMI and preset checks.
        *[(name, dmi, (), preset,
           f'::error::runner {name} {message}')
          for name in GATE_ONLY
          for dmi, preset, message in (
              (LAPTOP_DMI, None, 'is mapped to cloud-gpu'),
              (None, None, 'is mapped to cloud-gpu'),
              (GCE, 'laptop', 'has KF_RUNNER_KIND=laptop preset'))],
        # A neighbour name is not mapped for quick either.
        *[(name, GCE, (), None,
           f'::error::runner {name} is not in ci/runner_kind.sh')
          for name in ('kf-runner-gate-5', 'kf-runner-gate3', 'KF-RUNNER-GATE-4')],
        # kf-runner-quick-5 takes quick only: the occ gate, full (laptop)
        # and cloud-gpu fail, on GCE and with any preset.
        *[(name, GCE, (asked,), preset,
           f'::error::runner {name} takes only quick (ci/runner_kind.sh with '
           f"no argument); this job asked for '{asked}'")
          for name in QUICK_ONLY
          for asked in ('occ-gate', 'laptop', 'cloud-gpu', 'full')
          for preset in (None, 'cloud-gpu', 'laptop')],
        # quick on it keeps the DMI and preset checks.
        *[(name, dmi, (), preset, f'::error::runner {name} {message}')
          for name in QUICK_ONLY
          for dmi, preset, message in (
              (LAPTOP_DMI, None, 'is mapped to cloud-gpu'),
              (None, None, 'is mapped to cloud-gpu'),
              (GCE, 'laptop', 'has KF_RUNNER_KIND=laptop preset'))],
        # Neighbour names are not mapped, and not let through the gate.
        *[(name, GCE, (), None,
           f'::error::runner {name} is not in ci/runner_kind.sh')
          for name in ('kf-runner-quick-6', 'kf-runner-quick5', 'KF-RUNNER-QUICK-5',
                       'kf-runner-quick-5-old', 'kf-runner-quick-50')],
    ]
    for name, dmi, args, preset, message in bad:
        code, out, written = _run(
            script, tmp_path, name, dmi, *args, preset=preset)
        assert code == 1, (name, args, preset, code, out)
        assert message in out, (name, args, preset, out)
        assert written == '', (name, args, preset, written)

    result = subprocess.run(
        ['bash', str(script)], capture_output=True, text=True, timeout=30,
        check=False, env={'PATH': '/usr/bin:/bin', 'RUNNER_NAME': 'aduggleby'})
    assert result.returncode == 1
    assert '::error::GITHUB_ENV is not set on runner aduggleby' in result.stdout


def test_runner_kind_is_the_first_step_and_every_pytest_step_needs_it():
    _, doc = _load()
    assert_kind_steps(doc)


def test_the_script_is_executable_and_fails_loudly():
    assert SCRIPT.stat().st_mode & 0o111, 'ci/runner_kind.sh is not executable'
    assert_script_text(SCRIPT.read_text(encoding='utf-8'))


@pytest.mark.skipif(sys.platform != 'linux', reason='bash runner script')
def test_the_script_maps_each_runner_and_refuses_the_rest(tmp_path):
    assert_script_behaviour(SCRIPT, tmp_path)


def test_each_workflow_mutant_fails_the_pin():
    """Design section 5.3, mutants 1-5, and a few neighbours."""
    _, doc = _load()

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_kind_steps(trial)
        except (AssertionError, KeyError, TypeError, ValueError, IndexError):
            return
        raise AssertionError('workflow mutant survived')

    def steps(trial, job):
        return trial['jobs'][job]['steps']

    def named(trial, job, name):
        return next(s for s in steps(trial, job) if s.get('name') == name)

    def edit(job, name, old, new):
        def mutate(trial):
            step = named(trial, job, name)
            assert old in step['run'], old
            step['run'] = step['run'].replace(old, new, 1)
        return mutate

    dies(lambda t: t['jobs']['full']['env'].__setitem__(
        'KENFORMA_REQUIRE_XVFB', '0'))
    dies(lambda t: t['jobs']['full']['env'].__delitem__(
        'KENFORMA_REQUIRE_XVFB'))
    dies(lambda t: t['jobs']['quick-shard']['env'].__setitem__(
        'KENFORMA_REQUIRE_XVFB', '1'))
    # 1. full loses `full` (gpu-1 would then fail the laptop-only check).
    dies(lambda t: steps(t, 'full')[1].__setitem__(
        'run', 'bash ci/runner_kind.sh'))
    dies(lambda t: steps(t, 'full')[1].__setitem__(
        'run', 'bash ci/runner_kind.sh laptop'))
    # 2. the kind step moves after the install, in either job.
    for job in KIND_RUNS:
        def move(trial, job=job):
            s = steps(trial, job)
            s.insert(3, s.pop(1))
        dies(move)
        dies(lambda t, job=job: steps(t, job).pop(1))
        dies(lambda t, job=job: steps(t, job)[1].__setitem__('id', 'runner'))
        dies(lambda t, job=job: steps(t, job)[1].__setitem__(
            'continue-on-error', True))
    dies(lambda t: steps(t, 'fem').pop(2))
    dies(edit('fem', 'Preflight MOOSE and gmsh',
              'bash ci/preflight_fem.sh', 'bash ci/preflight_fem.sh --skip'))
    dies(lambda t: steps(t, 'quick-shard').pop(2))
    dies(edit('quick-shard', 'Preflight conda',
              'bash ci/preflight_conda.sh', 'true'))
    dies(lambda t: steps(t, 'fem').pop(3))
    dies(edit('fem', 'Preflight conda',
              'bash ci/preflight_conda.sh', 'true'))
    # 3. an env sets the kind instead of the script.
    dies(lambda t: t['jobs']['quick-shard']['env'].__setitem__(
        'KF_RUNNER_KIND', 'laptop'))
    dies(lambda t: t['env'].__setitem__('KF_RUNNER_KIND', 'laptop'))
    dies(lambda t: named(t, 'quick-shard', 'Pure-Python tier')['env'].__setitem__(
        'KF_RUNNER_KIND', 'cloud-gpu'))
    dies(edit('quick-shard', 'Pure-Python tier', GUARD,
              'echo "KF_RUNNER_KIND=laptop" >> "$GITHUB_ENV"\n' + GUARD))
    # 4. a pytest step loses the guard.
    for job, name in (
        ('quick-shard', 'Pure-Python tier'),
        ('quick-shard', 'Quick display tier (xvfb, llvmpipe)'),
        ('full', 'Pure-Python and occ tiers'),
        ('full', 'GPU and display tiers'),
        ('full', 'Quick display tier (xvfb, llvmpipe)'),
        ('laptop-display', 'Isolated paint and CPU-ratio timing'),
        ('laptop-display', 'Offscreen-skip GL widgets (xcb, session display)'),
        ('laptop-display', 'Latex tier'),
        ('laptop-display', 'Timing tier (serial)'),
        ('laptop-display', 'Real-display focus'),
    ):
        dies(edit(job, name, ': "${KF_RUNNER_KIND:?set by the Runner kind step}"\n', ''))
    # 5. a marker expression gates timing.
    dies(edit('quick-shard', 'Pure-Python tier', 'and not latex"',
              'and not latex and not timing"'))
    dies(edit('full', 'Pure-Python and occ tiers', 'and not latex"',
              'and not latex and not timing"'))
    # quick grows a jax probe or the laptop manifest; full loses it.
    dies(edit('quick-shard', 'Pure-Python tier', GUARD,
              '"$RUNNER_TEMP/kf-venv/bin/python" -c "import jax; jax.devices()"\n'
              + GUARD))
    dies(edit('quick-shard', 'Pure-Python tier', GUARD,
              '"$RUNNER_TEMP/kf-venv/bin/python" -m tests.hardware_manifest '
              '--check laptop\n' + GUARD))
    dies(edit('full', 'Environment manifest', '--check cloud-gpu', '--check any'))
    # a job stops printing its runner's resources, or quick goes quiet.
    for job in KIND_RUNS:
        for line in RESOURCES:
            dies(edit(job, RECORD, line + '\n', ''))
    dies(edit('quick-shard', 'Pure-Python tier', '-v -rfE --durations=25', '-q'))
    dies(edit('quick-shard', 'Pure-Python tier', '-rfE', '-rs'))
    dies(edit('quick-shard', 'Pure-Python tier', '--durations=25', '--durations=0'))
    dies(edit('quick-shard', 'Quick display tier (xvfb, llvmpipe)',
              '-v -rfEs --durations=25', '-q -rs'))
    dies(edit('quick-shard', 'Quick display tier (xvfb, llvmpipe)',
              '--tb=short', '--tb=short -q'))
    dies(edit('quick-shard', 'Quick display tier (xvfb, llvmpipe)',
              "  -m 'display and not occ and not gpu' \\\n"
              '  --basetemp="$RUNNER_TEMP/xvfb/pt"',
              '  --basetemp="$RUNNER_TEMP/xvfb/pt"'))
    dies(edit('full', 'Quick display tier (xvfb, llvmpipe)',
              "  --python \"$RUNNER_TEMP/kf-venv/bin/python\" -- \\\n"
              "  -m 'display and not occ and not gpu'",
              "  --python \"$RUNNER_TEMP/kf-venv/bin/python\" --"))
    # the quick cap drifts either way, or goes.
    for value in (20, 19, 30, 31, 44, 45, 46, 59, 61, '60'):
        dies(lambda t, value=value: t['jobs']['quick-shard'].__setitem__(
            'timeout-minutes', value))
    dies(lambda t: t['jobs']['quick-shard'].pop('timeout-minutes'))
    # worksteal, the pure tier's env, the import probe and the markers.
    dies(edit('quick-shard', PURE, ' --dist worksteal', ''))
    dies(edit('quick-shard', PURE, '--dist worksteal', '--dist load'))
    for key in PURE_ENV:
        dies(lambda t, key=key: named(t, 'quick-shard', PURE)['env'].pop(key))
    dies(lambda t: named(t, 'quick-shard', PURE)['env'].__setitem__(
        'EGL_PLATFORM', 'x11'))
    dies(lambda t: named(t, 'quick-shard', PURE)['env'].__setitem__(
        'PYTHONUNBUFFERED', '0'))
    dies(lambda t: named(t, 'quick-shard', XVFB_QUICK).setdefault(
        'env', {}).__setitem__('EGL_PLATFORM', 'surfaceless'))
    dies(lambda t: named(t, 'full', 'Pure-Python and occ tiers').setdefault(
        'env', {}).__setitem__('EGL_PLATFORM', 'surfaceless'))
    for needle in IMPORT_PROBE + PYTEST_MARKERS:
        dies(edit('quick-shard', PURE, needle, ''))

    def probe_after_pytest(trial):
        step = named(trial, 'quick-shard', PURE)
        lines = step['run'].splitlines(keepends=True)
        start = next(i for i, line in enumerate(lines)
                     if line.startswith('echo "import probe start'))
        stop = next(i for i, line in enumerate(lines)
                    if line.startswith('trap '))
        moved = lines[:start] + lines[stop:] + lines[start:stop]
        assert moved != lines
        step['run'] = ''.join(moved)
    dies(probe_after_pytest)

    # The rewrite cache pre-warm goes, turns serial, stops writing, or
    # the tier stops reading what it wrote.
    dies(lambda t: steps(t, 'quick-shard').remove(named(t, 'quick-shard', PREWARM)))
    dies(edit('quick-shard', PREWARM, ' -P 8', ''))
    dies(edit('quick-shard', PREWARM, '-P 8', '-P 1'))
    dies(lambda t: named(t, 'quick-shard', PURE)['env'].__setitem__(
        'PYTHONDONTWRITEBYTECODE', '1'))
    dies(edit('quick-shard', PURE, GUARD, 'export PYTHONDONTWRITEBYTECODE=1\n' + GUARD))
    dies(edit('quick-shard', PURE, '-p no:cacheprovider',
              '-p no:cacheprovider --assert=plain'))
    dies(edit('quick-shard', PURE, '"$RUNNER_TEMP/kf-venv/bin/python" -m pytest',
              '"$RUNNER_TEMP/kf-venv/bin/python" -B -m pytest'))
    dies(edit('quick-shard', PURE, GUARD, 'export PYTHONPYCACHEPREFIX=/tmp/pyc\n' + GUARD))
    dies(lambda t: t['jobs']['quick-shard']['env'].__setitem__(
        'PYTHONDONTWRITEBYTECODE', '1'))
    dies(lambda t: t['env'].__setitem__('PYTHONDONTWRITEBYTECODE', '1'))
    dies(edit('quick-shard', INSTALL, 'bash ci/setup_job_venv.sh',
              'echo PYTHONDONTWRITEBYTECODE=1 >> "$GITHUB_ENV"\nbash ci/setup_job_venv.sh'))
    dies(edit('quick-shard', PREWARM, 'unset PYTHONDONTWRITEBYTECODE\n', ''))
    dies(edit('quick-shard', PREWARM, 'unset PYTHONDONTWRITEBYTECODE\n',
              'export PYTHONDONTWRITEBYTECODE=1\n'))
    dies(lambda t: named(t, 'quick-shard', PREWARM)['env'].__setitem__(
        'PYTHONDONTWRITEBYTECODE', '1'))
    dies(edit('quick-shard', PREWARM, '--collect-only ', ''))
    dies(edit('quick-shard', PREWARM, '-p no:xdist', '-n 8'))
    dies(edit('quick-shard', PREWARM, 'i % 8', 'i % 1'))
    dies(lambda t: named(t, 'quick-shard', PREWARM).__setitem__(
        'continue-on-error', False))
    dies(lambda t: named(t, 'quick-shard', PREWARM).pop('timeout-minutes'))
    dies(lambda t: named(t, 'quick-shard', PREWARM).pop('if'))

    def prewarm_after_tier(trial):
        s = steps(trial, 'quick-shard')
        at = next(i for i, step in enumerate(s) if step.get('name') == PREWARM)
        s.insert(at + 1, s.pop(at))
    dies(prewarm_after_tier)


def test_each_script_mutant_fails_the_pin(tmp_path):
    """Design section 5.3, mutants 6-15."""
    text = SCRIPT.read_text(encoding='utf-8')

    def dies(label, old, new, count=1):
        assert text.count(old) >= 1, (label, old)
        mutant = text.replace(old, new, count)
        path = tmp_path / f'mutant_{label}.sh'
        path.write_text(mutant, encoding='utf-8')
        work = tmp_path / label
        work.mkdir()
        try:
            assert_script_text(mutant)
            assert_script_behaviour(path, work)
        except AssertionError:
            return
        raise AssertionError(f'script mutant {label} survived')

    dies('m06_t4_is_laptop', '  kf-runner-gpu-1)\n    kind=cloud-gpu\n',
         '  kf-runner-gpu-1)\n    kind=laptop\n')
    dies('m06_l4_is_laptop', '  kf-runner-gpu2)\n    kind=cloud-gpu\n',
         '  kf-runner-gpu2)\n    kind=laptop\n')
    unknown = re.search(r'  \*\)\n    echo "[^\n]*"\n    exit 1\n', text).group(0)
    dies('m07_default_laptop', unknown, '  *)\n    kind=laptop\n')
    dies('m08_default_cloud', unknown, '  *)\n    kind=cloud-gpu\n')
    dmi_start = text.index('if [[ "$kind" == cloud-gpu && "$product"')
    dmi_end = text.index('if [[ -n "${KF_RUNNER_KIND:-}"')
    dies('m09_no_dmi', text[dmi_start:dmi_end], '')
    want_start = text.index('if [[ -n "$want" && "$kind" != "$want" ]]')
    want_end = text.index('echo "KF_RUNNER_KIND=$kind" >> "$GITHUB_ENV"')
    dies('m10_no_want', text[want_start:want_end], '')
    dies('m11_exit_true', '  exit 1\nfi\necho "KF_RUNNER_KIND',
         '  true\nfi\necho "KF_RUNNER_KIND')
    dies('m12_devnull', '>> "$GITHUB_ENV"', '> /dev/null')
    dies('m13_warning', 'echo "::error::this job needs',
         'echo "warning: this job needs')
    dies('m14_no_runner', 'runner $runner is $kind.', 'this runner is $kind.')
    dies('m15_or_true', 'echo "KF_RUNNER_KIND=$kind" >> "$GITHUB_ENV"',
         'echo "KF_RUNNER_KIND=$kind" >> "$GITHUB_ENV" || true')
    # Neighbours: a looser name pattern, a preset that wins.
    dies('name_glob', '  kf-runner-gpu-1)\n', '  kf-runner-gpu*)\n')
    dies('name_glob_gpu2', '  kf-runner-gpu2)\n', '  kf-runner-gpu*)\n')
    dies('old_spelling', '  kf-runner-gpu-1)\n', '  kf-runner-gpu1)\n')
    preset_start = text.index('if [[ -n "${KF_RUNNER_KIND:-}"')
    dies('no_preset_check', text[preset_start:want_start], '')
    # GPU seat 4: occ-gate mode lets any runner but gpu2 through.
    gate_start = text.index('# occ-gate: only kf-runner-gpu2')
    gate_end = text.index('case "$runner" in')
    dies('occ_gate_no_check', text[gate_start:gate_end],
         'if [[ "$want" == occ-gate ]]; then want=cloud-gpu; fi\n')
    dies('occ_gate_any_cloud',
         '&& "$runner" != kf-runner-gpu2 && "$runner" != kf-runner-cpu-1 '
         '&& "$runner" != kf-runner-gate-3 && "$runner" != kf-runner-gate-4 ]]',
         '&& "$runner" == aduggleby ]]')
    dies('occ_gate_exit_true',
         'Labels)."\n  exit 1\nfi\nif [[ "$want" == occ-gate ]]',
         'Labels)."\n  true\nfi\nif [[ "$want" == occ-gate ]]')
    dies('occ_gate_kind', 'then want=cloud-gpu; fi', 'then want=occ-gate; fi')
    # kf-runner-cpu-1 (2026-09-28): dropped from the gate check, unmapped,
    # mapped to laptop, a looser name, or its quick-and-gate check gone or
    # soft.
    dies('occ_gate_no_cpu1', ' && "$runner" != kf-runner-cpu-1 &&', ' &&')
    dies('cpu1_unmapped', '  kf-runner-cpu-1)\n    kind=cloud-gpu\n    ;;\n', '')
    dies('cpu1_is_laptop', '  kf-runner-cpu-1)\n    kind=cloud-gpu\n',
         '  kf-runner-cpu-1)\n    kind=laptop\n')
    dies('name_glob_cpu1', '  kf-runner-cpu-1)\n', '  kf-runner-cpu*)\n')
    cpu1_start = text.index('# kf-runner-cpu-1: quick and the occ gate only')
    dies('cpu1_any_want', text[cpu1_start:gate_start], '')
    dies('cpu1_exit_true',
         'Labels)."\n  exit 1\nfi\n# occ-gate: only',
         'Labels)."\n  true\nfi\n# occ-gate: only')
    # Lead 2, 2026-09-28 14:08 CT: cpu-1 takes quick and the occ gate.
    cpu1_want = '&& -n "$want" && "$want" != occ-gate ]]; then'
    # (a) cpu-1 refuses quick again: the old guard, or quick rewritten
    # into a refused want ahead of an unchanged guard.
    cpu1_guard = '# kf-runner-cpu-1: quick and the occ gate only'
    dies('cpu1_refuses_quick', cpu1_want, '&& "$want" != occ-gate ]]; then')
    dies('cpu1_refuses_quick_rewrite', cpu1_guard,
         'if [[ "$runner" == kf-runner-cpu-1 && -z "$want" ]]; then '
         'want=laptop; fi\n' + cpu1_guard)
    # (b) cpu-1 takes full (laptop): through the guard, or passed off as
    # quick ahead of an unchanged guard. Same for an explicit cloud-gpu.
    dies('cpu1_guard_passes_full', cpu1_want,
         '&& -n "$want" && "$want" != occ-gate && "$want" != laptop ]]; then')
    for asked in ('laptop', 'cloud-gpu'):
        dies(f'cpu1_accepts_{asked}', cpu1_guard,
             f'if [[ "$runner" == kf-runner-cpu-1 && "$want" == {asked} ]]; '
             "then want=''; fi\n" + cpu1_guard)
    dies('cpu1_guard_passes_cloud_gpu', cpu1_want,
         '&& -n "$want" && "$want" != occ-gate && "$want" != cloud-gpu ]]; then')
    # (c) another runner gains or loses a tier.
    for name, asked in (('aduggleby', 'cloud-gpu'), ('kf-runner-gpu2', 'laptop'),
                        ('kf-runner-gpu-1', 'laptop')):
        dies(f'{name}_loses_quick', cpu1_guard,
             f'if [[ "$runner" == {name} && -z "$want" ]]; then '
             f'want={asked}; fi\n' + cpu1_guard)
    dies('gpu1_gains_gate', ' && "$runner" != kf-runner-gate-4 ]]',
         ' && "$runner" != kf-runner-gate-4 && "$runner" != kf-runner-gpu-1 ]]')
    dies('laptop_cpu2_gains_tiers', '  aduggleby)\n',
         '  aduggleby|aduggleby-cpu-2)\n')
    dies('cloud_cpu2_is_laptop', '  kf-runner-cpu-2)\n    kind=cloud-gpu\n',
         '  kf-runner-cpu-2)\n    kind=laptop\n')
    dies('cloud_cpu2_unmapped', '  kf-runner-cpu-2)\n    kind=cloud-gpu\n    ;;\n', '')
    dies('l4_1_is_laptop', '  kf-runner-l4-1)\n    kind=cloud-gpu\n',
         '  kf-runner-l4-1)\n    kind=laptop\n')
    dies('l4_1_unmapped', '  kf-runner-l4-1)\n    kind=cloud-gpu\n    ;;\n', '')
    dies('l4_1_gains_gate', ' && "$runner" != kf-runner-gate-4 ]]',
         ' && "$runner" != kf-runner-gate-4 && "$runner" != kf-runner-l4-1 ]]')
    # (d) cpu-1's kind is no longer cloud-gpu.
    dies('cpu1_is_cpu', '  kf-runner-cpu-1)\n    kind=cloud-gpu\n',
         '  kf-runner-cpu-1)\n    kind=cpu\n')
    # kf-runner-gate-3 / -4 (dual-role 2026-11-01). (e) Each name
    # removed: from the occ-gate allow-list, from the name map, or both.
    gate_only_check = (
        'if [[ "$runner" == kf-runner-gate-3 && -n "$want" && "$want" != occ-gate ]] || '
        '[[ "$runner" == kf-runner-gate-4 && -n "$want" && "$want" != occ-gate ]]; then')
    for name in GATE_ONLY:
        dies(f'{name}_not_allowed', f' && "$runner" != {name}', '')
        dies(f'{name}_unmapped', f'  {name})\n    kind=cloud-gpu\n    ;;\n', '')
        dies(f'{name}_is_laptop', f'  {name})\n    kind=cloud-gpu\n',
             f'  {name})\n    kind=laptop\n')
        dies(f'{name}_widened', f'  {name})\n', f'  {name}|kf-runner-gate-5)\n')
    # (f) Guard goes, goes soft, drops one name, lets laptop/cloud-gpu
    # through, or refuses quick again.
    gate_only_start = text.index('# kf-runner-gate-3 / kf-runner-gate-4: quick and the occ gate')
    dies('gate_only_no_guard', text[gate_only_start:cpu1_start], '')
    dies('gate_only_exit_true',
         'Labels)."\n  exit 1\nfi\n# kf-runner-cpu-1: quick',
         'Labels)."\n  true\nfi\n# kf-runner-cpu-1: quick')
    dies('gate3_not_guarded',
         '[[ "$runner" == kf-runner-gate-3 && -n "$want" && "$want" != occ-gate ]] || ', '')
    dies('gate4_not_guarded',
         ' || [[ "$runner" == kf-runner-gate-4 && -n "$want" && "$want" != occ-gate ]]', '')
    dies('gate_only_refuses_quick', gate_only_check,
         'if [[ "$runner" == kf-runner-gate-3 && "$want" != occ-gate ]] || '
         '[[ "$runner" == kf-runner-gate-4 && "$want" != occ-gate ]]; then')
    for asked, cond in (('laptop', '"$want" != laptop'),
                        ('cloud-gpu', '"$want" != cloud-gpu')):
        dies(f'gate_only_passes_{asked}', gate_only_check,
             gate_only_check.replace('"$want" != occ-gate ]]',
                                     f'"$want" != occ-gate && {cond} ]]'))
    for name in GATE_ONLY:
        for asked in ('laptop', 'cloud-gpu'):
            dies(f'{name}_accepts_{asked}', gate_only_check,
                 f'if [[ "$runner" == {name} && "$want" == {asked} ]]; then want=""; fi\n'
                 + gate_only_check)
    # (g) Another runner joins the gate guard, or a name glob.
    dies('gpu2_gate_only', gate_only_check,
         gate_only_check.replace('; then', ' || [[ "$runner" == kf-runner-gpu2 && -n "$want" && "$want" != occ-gate ]]; then'))
    dies('gate_only_glob_map', '  kf-runner-gate-3)\n', '  kf-runner-gate-*)\n')
    # kf-runner-quick-5 (Lead 2 GO 2026-09-29 10:46 CT). (h) The name removed: unmapped,
    # mapped to laptop, or widened to a neighbour.
    q5_map = '  kf-runner-quick-5)\n    kind=cloud-gpu\n    ;;\n'
    dies('quick5_unmapped', q5_map, '')
    dies('quick5_is_laptop', '  kf-runner-quick-5)\n    kind=cloud-gpu\n',
         '  kf-runner-quick-5)\n    kind=laptop\n')
    dies('quick5_glob', '  kf-runner-quick-5)\n', '  kf-runner-quick-*)\n')
    dies('quick5_widened', '  kf-runner-quick-5)\n', '  kf-runner-quick-5|kf-runner-quick-6)\n')
    # (i) Wrongly accepted for each other kind: the guard goes, goes soft,
    # lets one kind through, or a rewrite ahead of it turns that kind
    # into quick; or quick-5 joins the occ-gate allow-list.
    q5_start = text.index('# kf-runner-quick-5: quick only')
    dies('quick5_no_guard', text[q5_start:gate_only_start], '')
    dies('quick5_exit_true',
         'Labels)."\n  exit 1\nfi\n# kf-runner-cpu-2: quick only',
         'Labels)."\n  true\nfi\n# kf-runner-cpu-2: quick only')
    for asked in ('occ-gate', 'laptop', 'cloud-gpu'):
        dies(f'quick5_guard_passes_{asked}', QUICK_ONLY_CHECK,
             QUICK_ONLY_CHECK.replace('-n "$want" ]]', f'-n "$want" && "$want" != {asked} ]]'))
        dies(f'quick5_accepts_{asked}', QUICK_ONLY_CHECK,
             f'if [[ "$runner" == kf-runner-quick-5 && "$want" == {asked} ]]; then '
             "want=''; fi\n" + QUICK_ONLY_CHECK)
    dies('quick5_gains_gate', ' && "$runner" != kf-runner-gate-4 ]]',
         ' && "$runner" != kf-runner-gate-4 && "$runner" != kf-runner-quick-5 ]]')
    # (j) Another runner joins the quick-only guard (gpu2 would lose the gate).
    dies('gpu2_quick_only', QUICK_ONLY_CHECK,
         'if [[ ( "$runner" == kf-runner-quick-5 || "$runner" == kf-runner-gpu2 ) '
         '&& -n "$want" ]]; then')


# QA, 2026-09-28: kf-runner-cpu-1 has xvfb, xcb and Mesa installed, so a
# skipped quick display tier there is lost coverage and fails the job.
# Every other runner keeps the warn-and-skip (KENFORMA_REQUIRE_XVFB=0).
PROBE = 'Probe xvfb and xcb libraries'
PROBE_MISSING = 'if [[ ${#missing[@]} -gt 0 ]]; then\n'
PROBE_CPU1 = 'if [[ "${RUNNER_NAME:-}" == kf-runner-cpu-1 ]]; then\n'
PROBE_CPU1_ERROR = ('::error::Quick display tier would be skipped on runner '
                    'kf-runner-cpu-1')
PROBE_WARNING = '::warning::Quick display tier skipped'
#: RUNNER_NAME values that keep the warning; None leaves it unset.
PROBE_WARN_RUNNERS = (
    'aduggleby', 'kf-runner-gpu-1', 'kf-runner-gpu2', 'kf-runner-cpu-2',
    'aduggleby-cpu-2', 'kf-runner-cpu-1-old', 'kf-runner-cpu1',
    'KF-RUNNER-CPU-1', None)


def _probe_run(doc: dict) -> str:
    steps = doc['jobs']['quick-shard']['steps']
    matching = [step for step in steps if step.get('name') == PROBE]
    assert len(matching) == 1, PROBE
    return str(matching[0].get('run', ''))


def _run_probe(run: str, tmp_path: Path, runner: str | None,
               require: str = '0') -> tuple[int, str, str]:
    """The probe as the runner runs it, with every package missing."""
    work = tmp_path / f'probe_{runner}_{require}'
    work.mkdir()
    fake = work / 'bin'
    fake.mkdir()
    dpkg = fake / 'dpkg'
    dpkg.write_text('#!/bin/sh\nexit 1\n', encoding='utf-8')
    dpkg.chmod(0o755)
    script = work / 'probe.sh'
    script.write_text(run, encoding='utf-8')
    output = work / 'github_output'
    output.write_text('', encoding='utf-8')
    env = {'PATH': f'{fake}:/usr/bin:/bin', 'GITHUB_OUTPUT': str(output),
           'KENFORMA_REQUIRE_XVFB': require}
    if runner is not None:
        env['RUNNER_NAME'] = runner
    result = subprocess.run(
        ['bash', '--noprofile', '--norc', '-eo', 'pipefail', str(script)],
        env=env, capture_output=True, text=True, timeout=60, check=False)
    return (result.returncode, result.stdout,
            output.read_text(encoding='utf-8'))


def assert_probe_display(run: str, tmp_path: Path) -> None:
    code = '\n'.join(line.strip() for line in run.splitlines())
    missing_at = code.find(PROBE_MISSING.strip())
    cpu1_at = code.find(PROBE_CPU1.strip())
    exit0_at = code.find('exit 0')
    assert -1 < missing_at < cpu1_at < exit0_at, (
        f'{PROBE}: the kf-runner-cpu-1 check is not inside the missing branch')
    assert code.count(PROBE_CPU1.strip()) == 1, PROBE
    rc, out, written = _run_probe(run, tmp_path, 'kf-runner-cpu-1')
    assert rc == 1, (rc, out)
    assert PROBE_CPU1_ERROR in out, out
    assert PROBE_WARNING not in out, out
    assert written == 'ready=false\n', written
    for runner in PROBE_WARN_RUNNERS:
        rc, out, written = _run_probe(run, tmp_path, runner)
        assert rc == 0, (runner, rc, out)
        assert PROBE_WARNING in out, (runner, out)
        assert '::error::' not in out, (runner, out)
        assert written == 'ready=false\n', (runner, written)
    rc, out, _ = _run_probe(run, tmp_path, 'aduggleby', require='1')
    assert rc == 1 and PROBE_WARNING in out, (rc, out)


@pytest.mark.skipif(sys.platform != 'linux', reason='bash probe step')
def test_a_display_skip_fails_on_kf_runner_cpu_1_and_warns_elsewhere(tmp_path):
    _, doc = _load()
    assert_probe_display(_probe_run(doc), tmp_path)


@pytest.mark.skipif(sys.platform != 'linux', reason='bash probe step')
def test_each_display_skip_mutant_fails_the_pin(tmp_path):
    _, doc = _load()
    run = _probe_run(doc)
    lines = run.splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines)
              if line.strip() == PROBE_CPU1.strip())
    block = ''.join(lines[at:at + 5])
    assert block.rstrip().endswith('fi'), block

    def dies(label, mutant):
        assert mutant != run, label
        work = tmp_path / label
        work.mkdir()
        try:
            assert_probe_display(mutant, work)
        except AssertionError:
            return
        raise AssertionError(f'display skip mutant {label} survived')

    # The cpu-1 check goes, goes soft, or warns instead of failing.
    dies('no_cpu1_check', run.replace(block, '', 1))
    dies('cpu1_exit_0', run.replace(block, block.replace('exit 1', 'exit 0'), 1))
    dies('cpu1_warning', run.replace(
        block, block.replace('::error::', '::warning::'), 1))
    dies('cpu1_true', run.replace(block, block.replace('exit 1', 'true'), 1))
    # It widens to other runners, or to every runner.
    dies('cpu_glob', run.replace('== kf-runner-cpu-1 ]]', '== kf-runner-cpu* ]]', 1))
    dies('any_runner', run.replace(
        '"${RUNNER_NAME:-}" == kf-runner-cpu-1', '-n "${RUNNER_NAME:-}"', 1))
    dies('case_insensitive', run.replace(
        '"${RUNNER_NAME:-}" == kf-runner-cpu-1',
        '"${RUNNER_NAME,,}" == kf-runner-cpu-1', 1))
    # It moves out of the missing branch (would fail with the packages there).
    moved = run.replace(block, '', 1)
    assert moved.count(PROBE_MISSING) == 1, PROBE_MISSING
    moved = moved.replace(PROBE_MISSING, block + PROBE_MISSING, 1)
    dies('cpu1_outside_missing', moved)
    # The warning goes on the other runners.
    dies('no_warning', run.replace(
        'echo "::warning::Quick display tier skipped;',
        'echo "Quick display tier skipped;', 1))
