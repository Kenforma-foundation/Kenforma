"""
tests/test_hardware_full_jax.py
===============================
hardware.yml ``full`` must install the jax it checks for.

``full``'s install step ends with a hard check that ``jax.devices()``
in the job venv shows a GPU. Since #2612 (96c3e86f) the job runs in a
job-local venv with ``PYTHONNOUSERSITE=1`` and sees the conda
``kenforma`` env only through a ``.pth`` written after pip. The
laptop's CUDA jax (0.10.0, with its ``nvidia-*`` wheels) is not in that
env: it is in ``~/.local``, which the old conda-activated job imported
and the venv no longer may. Every main push from 292e5d73 on then died
at that check with ``ModuleNotFoundError: No module named 'jax'``
(hardware run 36276972700, job 108501507463, and each push after it),
and the serial GPU/display/latex tier never ran. #2612's own push
carried a skip token, so no full job ran on it, and the PR runs only
``quick``, which never imports jax.

So the pin is on the install itself: the setup call in ``full``'s
install step asks pip for a CUDA jax, either ``jax[cuda12]`` as a
requirement or through setup.py's ``gpu`` extra, at an exact ``==``
version (on the requirement or in a ``-c`` file the call reads). The
GPU check runs after that call in the same step, and the setup script
never puts the user site behind the venv, which would bring back the
hidden dependency this file exists for.

The job's budget is pinned here too: ``timeout-minutes: 180``.
The serial step is 130 minutes. The 90-minute step timed out at
5409.9 s on 1d00715a in run 39810847194 (job 119936351914),
so the known-crash rerun never ran; green at b797e528 was
87.4 min. Earlier steps are about 25 min of untimed pre-steps,
so the job cap is at least the sum of the full job's step
``timeout-minutes`` plus 25 (151 + 25 = 176). Dispatch
36308098077 measured setup 3m50s, pure+occ 15m34s and the
serial GPU/display/latex tier about 22m (73% when the old 35
cancelled it).

The mate-solver benchmark step carries the GPU tier's gate,
``!cancelled() && steps.install.outcome == 'success'``, so a red tier
above it no longer skips it (dispatch 36311146592 ran every tier and
skipped only the benchmark).

Owned by the QA seat. Pure Python; reads hardware.yml, setup.py, the
setup script and the constraints files the call names.
"""

from __future__ import annotations

import ast
import copy
import re
import shlex
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
SETUP_SCRIPT = REPO_ROOT / 'ci' / 'setup_job_venv.sh'
SETUP_PY = REPO_ROOT / 'setup.py'
SETUP_CALL = 'ci/setup_job_venv.sh'
INSTALL_STEP = 'Install kenforma and the test tools'
GPU_CHECK = 'jax.devices() has no GPU'
VENV_PYTHON = '"$RUNNER_TEMP/kf-venv/bin/python"'
_REQ = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?\s*(.*)$')


def _load() -> dict:
    # Imported here so the module collects without PyYAML.
    import yaml
    return yaml.safe_load(HARDWARE.read_text(encoding='utf-8'))


def _read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding='utf-8')


def _name(text: str) -> str:
    return re.sub(r'[-_.]+', '-', text).lower()


def _requirement(text: str) -> tuple[str, set[str], str]:
    match = _REQ.match(text.strip())
    assert match, f'unparsed requirement {text!r}'
    extras = {part.strip() for part in (match.group(2) or '').split(',')
              if part.strip()}
    return _name(match.group(1)), extras, match.group(3).strip()


def _gpu_extra(setup_py: str) -> list[str]:
    for node in ast.walk(ast.parse(setup_py)):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if (isinstance(key, ast.Constant) and key.value == 'gpu'
                    and isinstance(value, ast.List)):
                return [item.value for item in value.elts
                        if isinstance(item, ast.Constant)]
    return []


def _logical_lines(run: str) -> list[str]:
    lines: list[str] = []
    pending = ''
    for raw in run.splitlines():
        line = raw.rstrip()
        if line.endswith('\\'):
            pending += line[:-1] + ' '
            continue
        lines.append(pending + line)
        pending = ''
    if pending:
        lines.append(pending)
    return lines


def _setup_args(install_run: str) -> tuple[int, list[str]]:
    """Index of the setup call among the step's lines, and its arguments."""
    lines = _logical_lines(install_run)
    calls = [i for i, line in enumerate(lines)
             if not line.lstrip().startswith('#') and SETUP_CALL in line]
    assert len(calls) == 1, f'want one setup call in the install step: {calls}'
    words = shlex.split(lines[calls[0]], comments=True)
    at = next(i for i, word in enumerate(words) if word.endswith(SETUP_CALL))
    return calls[0], words[at + 1:]


def assert_full_installs_jax(doc: dict, read=_read,
                             setup_py: str | None = None,
                             setup_script: str | None = None) -> None:
    full = doc['jobs']['full']
    install = [step for step in full['steps']
               if step.get('name') == INSTALL_STEP]
    assert len(install) == 1, INSTALL_STEP
    run = install[0]['run']
    call_at, args = _setup_args(run)

    requirements: list[str] = []
    editables: list[str] = []
    constraints: list[str] = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ('-e', '--editable'):
            editables.append(args[i + 1])
            i += 2
        elif arg in ('-c', '--constraint'):
            constraints.append(args[i + 1])
            i += 2
        elif arg in ('-r', '--requirement'):
            requirements += [line.split('#', 1)[0].strip()
                             for line in read(args[i + 1]).splitlines()
                             if line.split('#', 1)[0].strip()]
            i += 2
        elif arg.startswith('-'):
            i += 1
        else:
            requirements.append(arg)
            i += 1

    # What asks pip for a CUDA jax: a requirement, or the gpu extra.
    wanted: list[str] = []
    for text in requirements:
        name, extras, spec = _requirement(text)
        if name == 'jax':
            wanted.append(text)
            assert any(extra.startswith('cuda12') for extra in extras), (
                f'{text!r} is a CPU-only jax; jax.devices() would show no GPU')
    for spec in editables:
        match = re.fullmatch(r'\.\[([^\]]*)\]', spec)
        extras = {part.strip() for part in match.group(1).split(',')} if match else set()
        if 'gpu' in extras:
            gpu = _gpu_extra(setup_py if setup_py is not None
                             else SETUP_PY.read_text(encoding='utf-8'))
            jax = [item for item in gpu if _requirement(item)[0] == 'jax']
            assert jax and any(extra.startswith('cuda12')
                               for extra in _requirement(jax[0])[1]), gpu
            wanted.append(jax[0])
    assert wanted, (
        f'full installs no jax ({args!r}); ~/.local is hidden, so '
        f'{GPU_CHECK!r} fails with ModuleNotFoundError')

    # One exact version, on the requirement or in a -c file.
    pinned = any(re.match(r'^==\s*\d', _requirement(text)[2])
                 for text in wanted)
    for path in constraints:
        for line in read(path).splitlines():
            code = line.split('#', 1)[0].strip()
            # Nested ``-c`` / ``-r`` lines are includes, not packages
            # (ci/constraints-qt.txt includes constraints-ezdxf.txt).
            if (code and not code.startswith('-')
                    and _requirement(code)[0] == 'jax' and re.match(
                    r'^==\s*\d', _requirement(code)[2])):
                pinned = True
    assert pinned, f'jax is not pinned with == in {wanted!r} or {constraints!r}'

    # The check comes after the install, in the same step, in the venv.
    lines = _logical_lines(run)
    checks = [i for i, line in enumerate(lines) if 'import sys, jax' in line]
    assert checks and all(i > call_at for i in checks), (
        'the jax GPU check must follow the setup call')
    assert GPU_CHECK in run
    assert all(lines[i].lstrip().startswith(VENV_PYTHON) for i in checks)
    assert str((full.get('env') or {}).get('PYTHONNOUSERSITE')) == '1'

    # No user site behind the venv: jax has to come from pip.
    script = (setup_script if setup_script is not None
              else SETUP_SCRIPT.read_text(encoding='utf-8'))
    code = '\n'.join(line.split('#', 1)[0] for line in script.splitlines())
    for word in ('.local', 'getusersitepackages', 'USER_SITE',
                 'PYTHONUSERBASE', 'PYTHONNOUSERSITE=0'):
        assert word not in code, f'setup script reaches the user site: {word}'


def test_full_installs_a_pinned_cuda_jax():
    assert_full_installs_jax(_load())


def test_each_mutant_fails_the_pin():
    """One mutant per property. A survivor means the pin is decorative."""
    doc = _load()
    install_run = next(step['run'] for step in doc['jobs']['full']['steps']
                       if step.get('name') == INSTALL_STEP)
    call = next(line for line in _logical_lines(install_run)
                if SETUP_CALL in line)
    jax_args = [word for word in shlex.split(call)
                if not word.startswith(('-', '.'))
                and _requirement(word)[0] == 'jax']
    assert len(jax_args) == 1, call
    jax_arg = jax_args[0]

    def with_run(new_run: str) -> dict:
        trial = copy.deepcopy(doc)
        for step in trial['jobs']['full']['steps']:
            if step.get('name') == INSTALL_STEP:
                step['run'] = new_run
        return trial

    def dies(trial: dict, **kwargs) -> None:
        try:
            assert_full_installs_jax(trial, **kwargs)
        except (AssertionError, KeyError, StopIteration):
            return
        raise AssertionError('mutant survived')

    def swap(new: str) -> dict:
        assert f"'{jax_arg}'" in install_run
        return with_run(install_run.replace(f"'{jax_arg}'", new, 1))

    # Main before this fix: no jax on the install line.
    dies(swap(''))
    dies(swap("'jax==0.10.0'"))
    dies(swap("'jax[cpu]==0.10.0'"))
    dies(swap("'jax[cuda12]'"))
    dies(swap("'jax[cuda12]>=0.10.0'"))
    dies(swap("'jaxlib==0.10.0'"))
    # The gpu extra without a pin anywhere.
    dies(with_run(install_run.replace(f"'{jax_arg}'", '', 1).replace(
        "'.[dev,ui,fem]'", "'.[dev,ui,fem,gpu]'", 1)))
    # The gpu extra when setup.py's gpu extra lost its CUDA jax.
    gpu_pinned = with_run(install_run.replace(f"'{jax_arg}'", '', 1).replace(
        "'.[dev,ui,fem]'", "'.[dev,ui,fem,gpu]'", 1).replace(
        '-c ci/constraints-qt.txt', '-c ci/constraints-qt.txt -c ci/pins.txt', 1))

    def read_with_pin(path: str) -> str:
        return 'jax==0.10.0\n' if path == 'ci/pins.txt' else _read(path)

    assert_full_installs_jax(gpu_pinned, read=read_with_pin)
    dies(gpu_pinned, read=read_with_pin,
         setup_py="setup(extras_require={'gpu': ['jax', 'cupy-cuda12x']})")
    # The check moved ahead of the install, or out of the venv.
    lines = install_run.splitlines()
    call_line = next(i for i, line in enumerate(lines) if SETUP_CALL in line)
    moved = [lines[call_line]]
    reordered = '\n'.join(lines[:call_line] + lines[call_line + 1:] + moved)
    dies(with_run(reordered))
    dies(with_run(install_run.replace(
        f'{VENV_PYTHON} -c \'import sys, jax', "python -c 'import sys, jax", 1)))
    dies(with_run(install_run.replace(GPU_CHECK, 'no GPU', 1)))
    # jax commented out, or a second setup call that is the real one.
    dies(swap(f"# '{jax_arg}'"))
    dies(with_run(install_run + f"\nbash {SETUP_CALL} '{jax_arg}'\n"))
    # PYTHONNOUSERSITE off, or the user site written behind the venv.
    trial = copy.deepcopy(doc)
    trial['jobs']['full']['env']['PYTHONNOUSERSITE'] = '0'
    dies(trial)
    script = SETUP_SCRIPT.read_text(encoding='utf-8')
    dies(doc, setup_script=script + (
        '\nprintf \'%s\\n\' "$HOME/.local/lib/python${pyver}/site-packages"'
        ' > "${venv_site}/user.pth"\n'))
    dies(doc, setup_script=script + (
        '\n"$RUNNER_TEMP/kf-venv/bin/python" -c "import site; '
        'print(site.getusersitepackages())" > "${venv_site}/user.pth"\n'))


FULL_TIMEOUT_MINUTES = 180
PRE_SERIAL_MINUTES = 25


def _full_step_budget_sum(job: dict) -> int:
    return sum(
        int(step['timeout-minutes'])
        for step in job.get('steps') or []
        if step.get('timeout-minutes') is not None
    )


def assert_full_budget(doc: dict) -> None:
    job = doc['jobs']['full']
    minutes = job.get('timeout-minutes')
    step_budgets = _full_step_budget_sum(job)
    floor = step_budgets + PRE_SERIAL_MINUTES
    assert minutes == FULL_TIMEOUT_MINUTES, (
        f'full timeout-minutes {minutes!r}; 130-min serial step plus '
        f'{PRE_SERIAL_MINUTES} min untimed pre-steps, so '
        f'{FULL_TIMEOUT_MINUTES}')
    assert minutes is not None and int(minutes) >= floor, (
        f'full timeout-minutes {minutes!r} < sum of step budgets '
        f'{step_budgets} + {PRE_SERIAL_MINUTES} untimed pre-steps '
        f'({floor})')


def test_full_has_the_measured_budget():
    assert_full_budget(_load())


def _assert_pre_step_margin(doc: dict) -> None:
    job = doc['jobs']['full']
    minutes = job.get('timeout-minutes')
    floor = _full_step_budget_sum(job) + PRE_SERIAL_MINUTES
    assert minutes is not None and int(minutes) >= floor, (
        f'full timeout-minutes {minutes!r} leaves less than '
        f'{PRE_SERIAL_MINUTES} min over step budgets '
        f'{_full_step_budget_sum(job)}')


def test_full_job_keeps_twenty_five_minutes_of_untimed_pre_steps():
    """#3494 QA2: margin 24 over the step-budget sum must fail."""
    doc = _load()
    _assert_pre_step_margin(doc)
    thin = copy.deepcopy(doc)
    thin['jobs']['full']['timeout-minutes'] = (
        _full_step_budget_sum(thin['jobs']['full']) + 24)
    try:
        _assert_pre_step_margin(thin)
    except AssertionError:
        return
    raise AssertionError('step-sum+24 pre-step margin mutant survived')


def test_each_budget_mutant_fails_the_pin():
    doc = _load()
    for value in (35, 45, 59, 60, 61, 69, 70, 71, 89, 90, 91, 119, 120,
                  129, 130, 169, 170, 171, 179, '90', None):
        trial = copy.deepcopy(doc)
        if value is None:
            trial['jobs']['full'].pop('timeout-minutes')
        else:
            trial['jobs']['full']['timeout-minutes'] = value
        try:
            assert_full_budget(trial)
        except AssertionError:
            continue
        raise AssertionError(f'budget mutant survived: {value!r}')
    overflow = copy.deepcopy(doc)
    for step in overflow['jobs']['full']['steps']:
        if step.get('name') == 'Quick display tier (xvfb, llvmpipe)':
            step['timeout-minutes'] = 50
            break
    else:
        raise AssertionError('xvfb step missing')
    try:
        assert_full_budget(overflow)
    except AssertionError:
        pass
    else:
        raise AssertionError('step-budget overflow mutant survived')
    # #3494 QA2: +25 untimed pre-step margin. Job cap at step-sum+24
    # must fail; raising the xvfb step to 30 must overflow 180.
    thin = copy.deepcopy(doc)
    thin['jobs']['full']['timeout-minutes'] = (
        _full_step_budget_sum(thin['jobs']['full']) + 24)
    try:
        assert_full_budget(thin)
    except AssertionError:
        pass
    else:
        raise AssertionError('step-sum+24 margin mutant survived')
    display30 = copy.deepcopy(doc)
    for step in display30['jobs']['full']['steps']:
        if step.get('name') == 'Quick display tier (xvfb, llvmpipe)':
            step['timeout-minutes'] = 30
            break
    else:
        raise AssertionError('xvfb step missing')
    try:
        assert_full_budget(display30)
    except AssertionError:
        pass
    else:
        raise AssertionError('display step=30 mutant survived')


BENCHMARK_STEP = 'Assembly mate solver benchmark'
GPU_TIER_STEP = 'GPU and display tiers'
TIER_GATE = "${{ !cancelled() && steps.install.outcome == 'success' }}"


def _gate_parts(cond) -> set[str]:
    text = str(cond or '').strip()
    match = re.fullmatch(r'\$\{\{(.*)\}\}', text, re.S)
    body = (match.group(1) if match else text).strip()
    return {part.strip() for part in body.split('&&')}


def assert_benchmark_gate(doc: dict) -> None:
    steps = doc['jobs']['full']['steps']
    named = {step.get('name'): step for step in steps}
    bench = named.get(BENCHMARK_STEP)
    assert bench is not None, BENCHMARK_STEP
    gpu = named[GPU_TIER_STEP]
    # The id the gate reads is the install step's, in this job.
    install = named[INSTALL_STEP]
    assert install.get('id') == 'install', install.get('id')
    want = {'!cancelled()', "steps.install.outcome == 'success'"}
    for step in (bench, gpu):
        assert step.get('if') == TIER_GATE, (step.get('name'), step.get('if'))
        assert _gate_parts(step['if']) == want, step.get('if')
    # Runs after the tiers it must survive.
    order = [step.get('name') for step in steps]
    assert order.index(BENCHMARK_STEP) > order.index(GPU_TIER_STEP)


def test_the_benchmark_runs_after_a_red_tier():
    assert_benchmark_gate(_load())


def test_each_benchmark_gate_mutant_fails_the_pin():
    """One mutant per property. A survivor means the pin is decorative."""
    doc = _load()

    def step(trial, name=BENCHMARK_STEP):
        return next(s for s in trial['jobs']['full']['steps']
                    if s.get('name') == name)

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_benchmark_gate(trial)
        except (AssertionError, KeyError, StopIteration, ValueError):
            return
        raise AssertionError('mutant survived')

    def set_if(value, name=BENCHMARK_STEP):
        return lambda trial: step(trial, name).__setitem__('if', value)

    dies(lambda trial: step(trial).pop('if'))
    dies(set_if('success()'))
    dies(set_if('${{ success() }}'))
    dies(set_if("${{ steps.install.outcome == 'success' }}"))
    dies(set_if("${{ !cancelled() && steps.setup.outcome == 'success' }}"))
    dies(set_if("${{ !cancelled() && steps.record.outcome == 'success' }}"))
    dies(set_if("${{ !cancelled() && steps.install.outcome == 'failure' }}"))
    dies(set_if('${{ always() }}'))
    dies(set_if('always()'))
    dies(set_if("${{ always() && steps.install.outcome == 'success' }}"))
    # The gate moved to another step.
    def move(trial) -> None:
        gate = step(trial).pop('if')
        step(trial, 'Pure-Python and occ tiers')['if'] = gate
    dies(move)
    # The install step's id renamed, so the gate reads nothing.
    dies(lambda trial: step(trial, INSTALL_STEP).__setitem__('id', 'setup'))
    # Benchmark moved ahead of the tiers.
    def reorder(trial) -> None:
        steps = trial['jobs']['full']['steps']
        bench = step(trial)
        steps.remove(bench)
        steps.insert(1, bench)
    dies(reorder)
