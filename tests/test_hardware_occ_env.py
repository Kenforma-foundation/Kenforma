"""
tests/test_hardware_occ_env.py
=============================
Self-hosted workflows must pick kenforma-801 when that conda env exists,
and must not hard-code ``conda activate kenforma``.

Andrew ruled Kenforma supports only OCC 8.0+. ``ci/setup_job_venv.sh``
is the one place that chooses the env (``kenforma-801`` if
``conda env list`` has it, otherwise ``kenforma``) and writes
``KF_CONDA_ENV`` to ``$GITHUB_ENV``. hardware.yml and checkpoint.yml
quick then activate that variable (those steps run after the setup
script). release.yml's laptop job does not call the setup script — it
uses occ-gate prep for the 8.0.1.2 venv — so it repeats the same
kenforma-801-or-kenforma choice before ``conda activate "$KF_CONDA_ENV"``.
Immediately after hardware Install, ``ci/check_occ_version.sh`` prints
the runner, env, prefix and ``OCC.VERSION`` from the job venv.
The pin is ``ci/tiers.conf`` ``OCC_VERSION``. ``full`` hard-fails
unless ``OCC.VERSION`` equals that pin exactly (a stale 8.0.1
``kenforma-801`` is red). ``quick`` only warns on a mismatch
(gpu2/cpu-1 may still have a 7.9.0 ``kenforma`` or an unrebuilt
8.0.1 ``kenforma-801`` while Andrew rebuilds from the lock).

Owned by the QA seat. Pure Python; reads the workflows and the two
scripts.
"""

from __future__ import annotations

import copy
import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / '.github' / 'workflows'
HARDWARE = WORKFLOWS / 'hardware.yml'
CHECKPOINT = WORKFLOWS / 'checkpoint.yml'
RELEASE = WORKFLOWS / 'release.yml'
SETUP = REPO_ROOT / 'ci' / 'setup_job_venv.sh'
CHECK = REPO_ROOT / 'ci' / 'check_occ_version.sh'

INSTALL = 'Install kenforma and the test tools'
OCC_STEP = 'Check pythonocc-core version'
OCC_MODES = {'quick-shard': 'warn', 'full': 'fail', 'fem': 'fail',
             'laptop-display': 'fail'}
HARDWARE_JOBS = ('quick', 'quick-shard', 'full', 'fem', 'laptop-display')
ACTIVATE = 'conda activate "$KF_CONDA_ENV"'
HARD_ACTIVATE = 'conda activate kenforma'


def _load() -> tuple[str, dict]:
    import yaml
    text = HARDWARE.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _code_lines(text: str) -> list[str]:
    """Workflow lines with ``#`` comments stripped (not quoted hashes)."""
    out: list[str] = []
    for raw in text.splitlines():
        line = raw
        quote: str | None = None
        cut = len(line)
        i = 0
        while i < len(line):
            ch = line[i]
            if quote == "'":
                if ch == "'":
                    quote = None
                i += 1
                continue
            if quote == '"':
                if ch == '\\':
                    i += 2
                    continue
                if ch == '"':
                    quote = None
                i += 1
                continue
            if ch in ("'", '"'):
                quote = ch
                i += 1
                continue
            if ch == '#' and (i == 0 or line[i - 1] in ' \t'):
                cut = i
                break
            i += 1
        stripped = line[:cut].rstrip()
        if stripped:
            out.append(stripped)
    return out


def _named(job: dict, name: str) -> dict:
    for step in job['steps']:
        if step.get('name') == name:
            return step
    raise AssertionError(name)


def assert_no_hardcoded_kenforma_activate(text: str) -> None:
    assert HARD_ACTIVATE not in text


def assert_no_workflow_hardcodes_kenforma_activate() -> None:
    paths = sorted(WORKFLOWS.glob('*.yml'))
    assert {p.name for p in paths} >= {'hardware.yml', 'checkpoint.yml', 'release.yml'}
    for path in paths:
        assert_no_hardcoded_kenforma_activate(path.read_text(encoding='utf-8'))


def _step_run(job: dict, name: str) -> str:
    return str(_named(job, name).get('run', ''))


def assert_checkpoint_activates_after_setup(doc: dict) -> None:
    quick = doc['jobs']['quick']
    steps = quick['steps']
    setup_at = next(
        index for index, step in enumerate(steps)
        if 'ci/setup_job_venv.sh' in str(step.get('run', '')))
    saw = 0
    for index, step in enumerate(steps):
        run = str(step.get('run', ''))
        if 'conda activate' not in run:
            continue
        saw += 1
        assert index > setup_at, step.get('name')
        assert ACTIVATE in run, step.get('name')
        assert HARD_ACTIVATE not in run, step.get('name')
    assert saw >= 2, 'checkpoint quick lost an activate'


def assert_release_laptop_selects_kf_conda_env(doc: dict) -> None:
    run = _step_run(doc['jobs']['laptop'], 'Laptop tiers (serial)')
    assert 'conda env list' in run
    assert 'KF_CONDA_ENV=kenforma-801' in run
    assert re.search(r'(?m)^\s+KF_CONDA_ENV=kenforma$', run)
    assert ACTIVATE in run
    assert HARD_ACTIVATE not in run
    assert run.index('conda env list') < run.index(ACTIVATE)


def assert_setup_selects_kenforma_801(setup: str) -> None:
    code = '\n'.join(_code_lines(setup))
    assert 'conda env list' in code
    assert 'KF_CONDA_ENV=kenforma-801' in setup
    fallback = re.search(r'(?m)^\s+KF_CONDA_ENV=kenforma$', setup)
    assert fallback, 'fallback env is not kenforma'
    prefer = setup.index('KF_CONDA_ENV=kenforma-801')
    assert prefer < fallback.start()
    assert setup.index('conda env list') < prefer
    assert 'echo "KF_CONDA_ENV=$KF_CONDA_ENV" >> "$GITHUB_ENV"' in setup
    assert ACTIVATE in setup
    assert HARD_ACTIVATE not in _code_lines(setup)


def assert_occ_check_script(script: str) -> None:
    pin = dict(
        line.split('=', 1) for line in
        (REPO_ROOT / 'ci' / 'tiers.conf').read_text(encoding='utf-8').splitlines()
        if line.strip() and not line.lstrip().startswith('#')
    )['OCC_VERSION']
    for needle in (
        "mode=\"${1:-}\"",
        'warn',
        'fail',
        "print(f'runner: {runner}')",
        "print(f'conda env: {env_name}')",
        "print(f'conda prefix: {prefix}')",
        "print(f'OCC.VERSION: {version}')",
        'tiers.conf',
        'OCC_VERSION',
        'export KF_OCC_PIN=',
        'str(version) == pin',
        '::error::{message}',
        '::warning::{message}',
        "mode == 'fail'",
        'sys.exit(1)',
        ACTIVATE,
        'occ-{pin}.lock',
    ):
        assert needle in script, needle
    assert pin, 'ci/tiers.conf lost OCC_VERSION'
    assert 'need = (8, 0, 1)' not in script
    assert '_triple(version) >= need' not in script
    error_at = script.index('::error::{message}')
    warning_at = script.index('::warning::{message}')
    assert error_at < warning_at
    assert script.index("mode == 'fail'") < error_at
    assert script.index('str(version) == pin') < script.index("mode == 'fail'")
    assert script.index('tiers.conf') < script.index('export KF_OCC_PIN=')


def assert_hardware_occ_steps(doc: dict) -> None:
    jobs = doc['jobs']
    assert set(jobs) >= set(HARDWARE_JOBS)
    assert jobs['quick']['name'] == 'quick (pytest -n 8, pure-Python)'
    assert jobs['full']['name'] == 'full (pytest -n 8 + serial GPU/display)'
    assert jobs['fem']['name'] == 'fem (StudyMesh + MOOSE)'
    for job_name, mode in OCC_MODES.items():
        steps = jobs[job_name]['steps']
        names = [step.get('name') for step in steps]
        assert names.count(OCC_STEP) == 1, job_name
        assert names.index(OCC_STEP) == names.index(INSTALL) + 1, job_name
        install = _named(jobs[job_name], INSTALL)
        assert install.get('id') == 'install', job_name
        step = _named(jobs[job_name], OCC_STEP)
        run = str(step.get('run', '')).strip()
        assert run == f'bash ci/check_occ_version.sh {mode}', (job_name, run)
        expected_if = (
            "${{ !cancelled() && steps.fem_scope.outputs.run_fem == 'true' "
            "&& steps.install.outcome == 'success' }}"
            if job_name == 'fem'
            else "${{ !cancelled() && steps.install.outcome == 'success' }}"
        )
        assert step.get('if') == expected_if, job_name
        assert step.get('continue-on-error') in (None, False), job_name
        for later in steps[names.index(OCC_STEP) + 1:]:
            later_run = str(later.get('run', ''))
            if 'conda activate' in later_run:
                assert ACTIVATE in later_run, later.get('name')
                assert HARD_ACTIVATE not in later_run, later.get('name')


def test_hardware_yml_has_no_hardcoded_kenforma_activate():
    text, doc = _load()
    assert_no_hardcoded_kenforma_activate(text)
    assert_hardware_occ_steps(doc)


def test_no_workflow_hardcodes_conda_activate_kenforma():
    import yaml
    assert_no_workflow_hardcodes_kenforma_activate()
    assert_checkpoint_activates_after_setup(
        yaml.safe_load(CHECKPOINT.read_text(encoding='utf-8')))
    assert_release_laptop_selects_kf_conda_env(
        yaml.safe_load(RELEASE.read_text(encoding='utf-8')))


def test_setup_job_venv_selects_kenforma_801_when_listed():
    assert_setup_selects_kenforma_801(SETUP.read_text(encoding='utf-8'))


def test_full_requires_exact_occ_pin_and_quick_warns_on_mismatch():
    assert_occ_check_script(CHECK.read_text(encoding='utf-8'))
    _, doc = _load()
    assert_hardware_occ_steps(doc)


def test_each_occ_env_pin_fails_when_reverted():
    text, doc = _load()
    setup = SETUP.read_text(encoding='utf-8')
    check = CHECK.read_text(encoding='utf-8')

    def dies(fn, *args) -> None:
        try:
            fn(*args)
        except (AssertionError, KeyError, TypeError, ValueError):
            return
        raise AssertionError('mutant survived')

    hard = text.replace(ACTIVATE, HARD_ACTIVATE, 1)
    assert HARD_ACTIVATE in hard
    dies(assert_no_hardcoded_kenforma_activate, hard)

    trial = copy.deepcopy(doc)
    trial['jobs']['quick-shard']['steps'] = [
        step for step in trial['jobs']['quick-shard']['steps']
        if step.get('name') != OCC_STEP
    ]
    dies(assert_hardware_occ_steps, trial)

    trial = copy.deepcopy(doc)
    trial['jobs']['full']['steps'] = [
        step for step in trial['jobs']['full']['steps']
        if step.get('name') != OCC_STEP
    ]
    dies(assert_hardware_occ_steps, trial)

    trial = copy.deepcopy(doc)
    _named(trial['jobs']['quick-shard'], OCC_STEP)['run'] = (
        'bash ci/check_occ_version.sh fail')
    dies(assert_hardware_occ_steps, trial)

    trial = copy.deepcopy(doc)
    _named(trial['jobs']['full'], OCC_STEP)['run'] = (
        'bash ci/check_occ_version.sh warn')
    dies(assert_hardware_occ_steps, trial)

    trial = copy.deepcopy(doc)
    _named(trial['jobs']['quick-shard'], OCC_STEP)['continue-on-error'] = True
    dies(assert_hardware_occ_steps, trial)

    trial = copy.deepcopy(doc)
    trial['jobs']['quick']['name'] = 'quick'
    dies(assert_hardware_occ_steps, trial)

    dies(assert_setup_selects_kenforma_801, setup.replace(
        'KF_CONDA_ENV=kenforma-801', 'KF_CONDA_ENV=kenforma', 1))
    dies(assert_setup_selects_kenforma_801, setup.replace(
        'names="$(conda env list |', 'names="$(conda info --envs |', 1))
    dies(assert_setup_selects_kenforma_801, setup.replace(
        'echo "KF_CONDA_ENV=$KF_CONDA_ENV" >> "$GITHUB_ENV"', 'true', 1))
    dies(assert_setup_selects_kenforma_801, setup.replace(
        ACTIVATE, HARD_ACTIVATE, 1))

    dies(assert_occ_check_script, check.replace("mode == 'fail'", 'False'))
    dies(assert_occ_check_script, check.replace('::error::{message}', 'pass'))
    dies(assert_occ_check_script, check.replace('str(version) == pin', 'True'))
    dies(assert_occ_check_script, check.replace(
        'str(version) == pin', '_triple(version) >= (8, 0, 1)'))
    dies(assert_occ_check_script, check.replace('export KF_OCC_PIN=', 'true #'))
    dies(assert_occ_check_script, check.replace('tiers.conf', 'missing.conf'))
    dies(assert_occ_check_script, re.sub(
        r"print\(f'OCC\.VERSION: \{version\}'\)\n", '', check, count=1))

    import yaml
    checkpoint = yaml.safe_load(CHECKPOINT.read_text(encoding='utf-8'))
    trial = copy.deepcopy(checkpoint)
    _named(trial['jobs']['quick'], 'Full quick suite')['run'] = (
        _step_run(trial['jobs']['quick'], 'Full quick suite').replace(
            ACTIVATE, HARD_ACTIVATE, 1))
    dies(assert_checkpoint_activates_after_setup, trial)
    trial = copy.deepcopy(checkpoint)
    steps = trial['jobs']['quick']['steps']
    setup = next(s for s in steps if 'ci/setup_job_venv.sh' in str(s.get('run', '')))
    activate = next(s for s in steps if ACTIVATE in str(s.get('run', '')))
    steps.remove(setup)
    steps.insert(steps.index(activate) + 1, setup)
    dies(assert_checkpoint_activates_after_setup, trial)

    release = yaml.safe_load(RELEASE.read_text(encoding='utf-8'))
    trial = copy.deepcopy(release)
    _named(trial['jobs']['laptop'], 'Laptop tiers (serial)')['run'] = (
        _step_run(trial['jobs']['laptop'], 'Laptop tiers (serial)').replace(
            ACTIVATE, HARD_ACTIVATE, 1))
    dies(assert_release_laptop_selects_kf_conda_env, trial)
    trial = copy.deepcopy(release)
    _named(trial['jobs']['laptop'], 'Laptop tiers (serial)')['run'] = (
        _step_run(trial['jobs']['laptop'], 'Laptop tiers (serial)').replace(
            'KF_CONDA_ENV=kenforma-801', 'KF_CONDA_ENV=kenforma', 1))
    dies(assert_release_laptop_selects_kf_conda_env, trial)
