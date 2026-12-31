"""
tests/test_hardware_install_isolation.py
========================================
The laptop workflow must not pip-install into the shared conda env.

That env is also the maintainer's working env. A ``pip install`` there
moved PyQt6-Qt6 out of ~/.local and broke ``import PyQt6.QtCore`` for
every user (Lead block 5845709701). Every install and every later
python, pip, ruff and pytest invocation goes through the job-local
venv at ``$RUNNER_TEMP/kf-venv``, with ``PYTHONNOUSERSITE=1``.
"""

from __future__ import annotations

import ast
import copy
import io
import os
import re
import sys
import types
from collections.abc import Mapping
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest
import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent
HARDWARE = REPO_ROOT / '.github' / 'workflows' / 'hardware.yml'
CI = REPO_ROOT / '.github' / 'workflows' / 'ci.yml'
RECORD_SCRIPT = REPO_ROOT / 'ci' / 'record_qt_pins.py'
SETUP_SCRIPT = REPO_ROOT / 'ci' / 'setup_job_venv.sh'
SETUP_CALL = 'ci/setup_job_venv.sh'
_RECORD_CALL = (
    '"$RUNNER_TEMP/kf-venv/bin/python" ci/record_qt_pins.py '
    'ci/constraints-qt.txt'
)
_PTH_WRITE = (
    "printf '%s\\n' \"$conda_site\" > \"${venv_site}/conda-env-imports.pth\""
)
LOADER_ENV_VARS = (
    'LD_LIBRARY_PATH',
    'QT_PLUGIN_PATH',
    'QT_QPA_PLATFORM_PLUGIN_PATH',
)
_INSTALL_SUBCOMMANDS = (
    'install', 'update', 'upgrade', 'remove', 'uninstall', 'create', 'env',
)
_CONDA_TOOLS = ('conda', 'mamba', 'micromamba')
_REQUIRED_WHEELS = ('PyQt6', 'PyQt6-Qt6', 'PyQt6-sip', 'PyOpenGL')
_FAKE_DBUS = '/fake/libQt6DBus.so.6'
_INSIDE_VENV = '/tmp/job/kf-venv'
_INSIDE_LIB = (
    _INSIDE_VENV
    + '/lib/python3.12/site-packages/PyQt6/Qt6/lib/libQt6DBus.so.6'
)
_OUTSIDE_DIST = '/opt/conda/lib/python3.12/site-packages/PyQt6'
_MAPS_SAMPLE = (
    'aaa r-xp 00000000 00:00 1 /opt/conda/lib/libQt6DBus.so.6.11.2\n'
    'bbb r-xp 00000000 00:00 2 '
    '/tmp/job/kf-venv/lib/python3.12/site-packages/PyQt6/Qt6/lib/'
    'libQt6Core.so.6\n'
)
VENV_PYTHON = '"$RUNNER_TEMP/kf-venv/bin/python"'
VENV_RUFF = '"$RUNNER_TEMP/kf-venv/bin/ruff"'
BOOTSTRAP = 'python -m venv "$RUNNER_TEMP/kf-venv"'
_JOBS = ('quick-shard', 'full', 'fem', 'quarantine', 'laptop-display')
_START_JOBS = ('start-t4', 'quick')
# ci.yml jobs that run a stdlib script with ci/fetch_python.sh's python3
# and install nothing, so they need no job venv (ci.yml skip-tokens).
CI_STDLIB_JOBS = ('skip-tokens',)
_RUFF_STEPS = {
    'quick-shard': ('ruff check', 'ruff check (advisory, full tree)'),
    'full': ('ruff check',),
    'laptop-display': (),
    'fem': (),
    'quarantine': (),
}
_PYTEST_STEPS = {
    'quick-shard': ('Pure-Python tier', 'Quick display tier (xvfb, llvmpipe)'),
    'full': (
        'Pure-Python and occ tiers',
        'GPU and display tiers',
        'Quick display tier (xvfb, llvmpipe)',
        'OCC display pins (xvfb, llvmpipe)',
    ),
    'laptop-display': (
        'Isolated paint and CPU-ratio timing',
        'Offscreen-skip GL widgets (xcb, session display)',
        'Latex tier',
        'Timing tier (serial)',
        'Real-display focus',
    ),
    'fem': ('FEM StudyMesh and MOOSE',),
    'quarantine': ('Quarantine report',),
}


def _strip_shell_comment(line: str) -> str:
    """Drop an unquoted ``#`` comment. ``${#arr[@]}`` is not one."""
    out: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote == "'":
            out.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            out.append(ch)
            if ch == '\\' and i + 1 < len(line):
                out.append(line[i + 1])
                i += 2
                continue
            if ch == '"':
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == '#' and (not out or out[-1] in ' \t;'):
            break
        out.append(ch)
        i += 1
    return ''.join(out).rstrip()


def _shell_code(run: str) -> str:
    return '\n'.join(_strip_shell_comment(line) for line in run.splitlines())


def _strip_quotes(text: str) -> str:
    """Replace quoted spans so words inside echo strings are not commands."""
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in ("'", '"'):
            quote = ch
            i += 1
            while i < len(text) and text[i] != quote:
                if quote == '"' and text[i] == '\\':
                    i += 2
                    continue
                i += 1
            i += 1
            out.append("''")
            continue
        out.append(ch)
        i += 1
    return ''.join(out)


def _logical_lines(code: str) -> list[str]:
    lines: list[str] = []
    pending = ''
    for line in code.splitlines():
        if pending:
            line = pending + ' ' + line.strip()
            pending = ''
        if line.endswith('\\'):
            pending = line[:-1].rstrip()
            continue
        if line.strip():
            lines.append(line)
    if pending:
        lines.append(pending)
    return lines


def _tokenize_shell(line: str) -> list[str]:
    """Split a shell line, keeping quoted spans as one token."""
    tokens: list[str] = []
    index = 0
    length = len(line)
    while index < length:
        ch = line[index]
        if ch in ' \t':
            index += 1
            continue
        if line.startswith(('&&', '||'), index):
            tokens.append(line[index:index + 2])
            index += 2
            continue
        if ch in ';&|()':
            tokens.append(ch)
            index += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            index += 1
            buf: list[str] = []
            while index < length and line[index] != quote:
                if quote == '"' and line[index] == '\\' and index + 1 < length:
                    buf.append(line[index + 1])
                    index += 2
                    continue
                buf.append(line[index])
                index += 1
            index = min(index + 1, length)
            tokens.append(''.join(buf))
            continue
        buf = []
        while (
            index < length
            and line[index] not in " \t'\";&|()"
            and not line.startswith(('&&', '||'), index)
        ):
            buf.append(line[index])
            index += 1
        tokens.append(''.join(buf))
    return tokens


def _split_shell_commands(tokens: list[str]) -> list[list[str]]:
    commands: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in {';', '&&', '||', '|', '&', '(', ')'}:
            if current:
                commands.append(current)
                current = []
            continue
        current.append(token)
    if current:
        commands.append(current)
    return commands


def _skip_wrappers(cmd: list[str]) -> int:
    index = 0
    while index < len(cmd):
        token = cmd[index]
        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*=.*', token):
            index += 1
            continue
        if token in ('sudo', 'command', 'nohup', 'time'):
            index += 1
            while index < len(cmd) and cmd[index].startswith('-'):
                index += 1
            continue
        if token == 'env':
            index += 1
            while index < len(cmd) and (
                cmd[index].startswith('-')
                or re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*=.*', cmd[index])
            ):
                index += 1
            continue
        break
    return index


_RETARGET_LONG = ('--prefix', '--target', '--root', '--user')
_PIP_ENV_VARS = ('PIP_PREFIX', 'PIP_TARGET', 'PIP_USER')
# The quote class is its own literal. Folding it into the raw string
# makes ``\b`` a backspace, and ``python3 -m venv`` stops matching.
_FOREIGN_VENV = re.compile(
    r'(?<![\w.-])(?:'
    + r'python[\d.]*'
    + '["\']?'
    + r'[ \t]+-m[ \t]+venv\b'
    + r'|(?:[\w./~-]+/)?virtualenv\b'
    + r'|uv[ \t]+venv\b'
    + r'|(?:conda|mamba|micromamba)[ \t]+create\b'
    + r')'
)


def _installer_kind(word: str) -> str | None:
    if word in ('$CONDA_EXE', '${CONDA_EXE}'):
        return 'conda'
    base = word.rsplit('/', 1)[-1]
    if re.fullmatch(r'pip[\d.]*', base):
        return 'pip'
    if base == 'pipx':
        return 'pipx'
    if base in _CONDA_TOOLS:
        return base
    return None


def _is_python_exe(word: str) -> bool:
    return re.fullmatch(r'python[\d.]*', word.rsplit('/', 1)[-1]) is not None


def _has_module_pip(args: list[str]) -> bool:
    for index, token in enumerate(args[:-1]):
        if token == '-m' and re.fullmatch(r'pip[\d.]*', args[index + 1]):
            return True
    return False


def _assert_install_command(cmd: list[str], line: str) -> None:
    """Only the venv interpreter's ``-m pip install --no-user`` may install."""
    index = _skip_wrappers(cmd)
    if index >= len(cmd):
        return
    exe = cmd[index]
    kind = _installer_kind(exe)
    rest = cmd[index + 1:]
    if kind == 'pip':
        if rest and rest[0] in _INSTALL_SUBCOMMANDS:
            _assert_pip_line(line)
        return
    if kind == 'pipx':
        raise AssertionError(line)
    if kind in _CONDA_TOOLS:
        # ``conda env list`` is read-only (hardware.yml picks kenforma-801).
        if rest[:2] == ['env', 'list']:
            return
        if rest and rest[0] in _INSTALL_SUBCOMMANDS:
            raise AssertionError(line)
        return
    if _is_python_exe(exe) and _has_module_pip(rest):
        _assert_pip_line(line)


def _assert_quoted_installers(code: str) -> None:
    for line in _logical_lines(code):
        for cmd in _split_shell_commands(_tokenize_shell(line)):
            _assert_install_command(cmd, line)


def _label_list(value: object) -> list[str]:
    if isinstance(value, str):
        return [part.strip() for part in value.split(',') if part.strip()]
    if isinstance(value, list):
        return [str(item) for item in value]
    return []


def _is_self_hosted(job: dict) -> bool:
    """List, comma-string, or ``{group, labels}`` runs-on."""
    runs_on = job.get('runs-on')
    if isinstance(runs_on, str):
        labels = _label_list(runs_on)
    elif isinstance(runs_on, list):
        labels = [str(item) for item in runs_on]
    elif isinstance(runs_on, dict):
        labels = _label_list(runs_on.get('labels'))
    else:
        return False
    return any('self-hosted' in label for label in labels)


def _is_long_retarget(token: str) -> bool:
    """Unambiguous prefix of ``--prefix``, ``--target``, ``--root``, ``--user``.

    ``--prefi`` matches only ``--prefix``. ``--no-user`` is not a prefix
    of ``--user``, and ``--tb`` is not a prefix of ``--target``.
    """
    body = token.split('=', 1)[0]
    if not body.startswith('--') or len(body) < 3:
        return False
    return sum(flag.startswith(body) for flag in _RETARGET_LONG) == 1


def _is_short_target(token: str) -> bool:
    """``-t``, ``-tDIR``, and ``-t=DIR``. ``--target`` is a long flag."""
    if token.startswith('--'):
        return False
    return token == '-t' or token.startswith('-t=') or (
        token.startswith('-t') and len(token) > 2
    )


def _assert_no_long_retarget(code: str) -> None:
    for line in _logical_lines(code):
        for token in _tokenize_shell(line):
            if _is_long_retarget(token):
                raise AssertionError(line)


def _assert_no_short_target(code: str) -> None:
    for line in _logical_lines(code):
        for token in _tokenize_shell(line):
            if _is_short_target(token):
                raise AssertionError(line)


def _assert_no_foreign_venv(code: str) -> None:
    """Venv creation belongs only in ``ci/setup_job_venv.sh``, not a step."""
    if '--system-site-packages' in code:
        raise AssertionError(code)
    if _FOREIGN_VENV.search(code):
        raise AssertionError(code)


def _assert_no_pip_env(env: object, where: str) -> None:
    if not isinstance(env, dict):
        return
    for name in _PIP_ENV_VARS:
        if name in env:
            raise AssertionError(f'{where} sets {name}')


def _assert_no_pip_env_assignment(code: str, where: str) -> None:
    for line in _logical_lines(code):
        tokens = _tokenize_shell(line)
        for index, token in enumerate(tokens):
            for name in _PIP_ENV_VARS:
                if token == 'export' and index + 1 < len(tokens):
                    nxt = tokens[index + 1]
                    if nxt == name or nxt.startswith(name + '='):
                        raise AssertionError(f'{where} sets {name}')
                if token == name or token.startswith(name + '='):
                    raise AssertionError(f'{where} sets {name}')


def _assert_no_loader_env(env: object, where: str) -> None:
    if not isinstance(env, dict):
        return
    for name in LOADER_ENV_VARS:
        if env.get(name):
            raise AssertionError(f'{where} sets {name}={env[name]!r}')


def _assert_no_loader_assignment(code: str, where: str) -> None:
    for line in _logical_lines(code):
        tokens = _tokenize_shell(line)
        for index, token in enumerate(tokens):
            for name in LOADER_ENV_VARS:
                if token == 'export' and index + 1 < len(tokens):
                    nxt = tokens[index + 1]
                    if nxt == name or nxt.startswith(name + '='):
                        raise AssertionError(f'{where} sets {name}')
                if token.startswith(name + '='):
                    raise AssertionError(f'{where} sets {name}')


def _load() -> tuple[str, dict]:
    text = HARDWARE.read_text(encoding='utf-8')
    return text, yaml.safe_load(text)


def _named(job: dict, name: str) -> dict:
    for step in job['steps']:
        if step.get('name') == name:
            return step
    raise AssertionError(name)


def _assert_no_user_flag(code: str) -> None:
    for line in _logical_lines(code):
        # ``--no-user`` is required. A bare ``--user`` is the shared-site flag.
        if re.search(r'(^|\s)--user(\s|$)', line):
            raise AssertionError(line)


def _record_script(doc: dict) -> str:
    override = doc.get('_record_script')
    if isinstance(override, str):
        return override
    return RECORD_SCRIPT.read_text(encoding='utf-8')


def _assert_pip_line(line: str) -> None:
    """The only installer is the venv's pip, with no shared-env target."""
    assert VENV_PYTHON in line, line
    assert '-m pip' in line, line
    assert '--no-user' in line, line
    _assert_no_user_flag(line)
    _assert_no_long_retarget(line)
    _assert_no_short_target(line)


def _assert_commands(code: str) -> None:
    _assert_quoted_installers(code)
    for line in _logical_lines(code):
        unquoted = _strip_quotes(line)
        # Raw line, not the quote-stripped one: `bash -c "pip install …"`
        # and `eval "conda install …"` have to fail on their own, not only
        # because the setup script's `pip install` count went up.
        # A preceding quote is a boundary, so `bash -c "pip install …"`
        # and `eval "conda install …"` match. A path separator is not:
        # `/usr/bin/pip` is a command word, caught below and by the tokenizer.
        if (
            re.search(r'(?<![\w.-])pip[\d.]*\b', line)
            or 'pip install' in line
            or re.search(r'-m pip\b', line)
        ):
            _assert_pip_line(line)
        if re.search(r'(?<![\w.-])pipx\b', line):
            raise AssertionError(line)
        if re.search(
            r'(?<![\w.-])(?:[\w./~-]+/)?'
            r'(conda|mamba|micromamba)\s+'
            r'(install|update|upgrade|remove|uninstall|create)\b',
            line,
        ):
            raise AssertionError(line)
        # ``conda env list`` is read-only. Any other ``conda env …`` writes.
        if re.search(
            r'(?<![\w.-])(?:[\w./~-]+/)?'
            r'(conda|mamba|micromamba)\s+env\b',
            line,
        ) and not re.search(
            r'(?<![\w.-])(?:[\w./~-]+/)?'
            r'(conda|mamba|micromamba)\s+env\s+list\b',
            line,
        ):
            raise AssertionError(line)
        if re.search(r'(?<![\w./"-])python\b', unquoted):
            assert 'python -m venv' in unquoted, line
            assert '$RUNNER_TEMP/kf-venv' in line, line
    # pytest and ruff count only as the command word. ``pytest`` passed
    # to the setup script is a pip requirement, not an invocation.
    for line in _logical_lines(code):
        for cmd in _split_shell_commands(_tokenize_shell(line)):
            index = _skip_wrappers(cmd)
            if index >= len(cmd):
                continue
            exe = cmd[index]
            rest = cmd[index + 1:]
            base = exe.rsplit('/', 1)[-1]
            if base == 'pytest' or (
                _is_python_exe(exe) and rest[:2] == ['-m', 'pytest']
            ):
                assert VENV_PYTHON in line, line
                assert '-m pytest' in line, line
            if base == 'ruff' or (
                _is_python_exe(exe) and rest[:2] == ['-m', 'ruff']
            ):
                assert VENV_RUFF in line, line


def _assert_pth_after_pip(install_code: str) -> None:
    lines = _logical_lines(install_code)
    pip_at = None
    venv_site_at = None
    redirects: list[int] = []
    for index, line in enumerate(lines):
        unquoted = _strip_quotes(line)
        if 'pip install' in unquoted or re.search(r'-m pip\b', unquoted):
            pip_at = index
        if re.search(r'\bvenv_site=', line):
            assert VENV_PYTHON in line, line
            assert 'sysconfig.get_path' in line, line
            assert 'purelib' in line, line
            venv_site_at = index
        if '.pth' in line and '>' in line:
            redirects.append(index)
    assert pip_at is not None
    assert venv_site_at is not None
    assert len(redirects) == 1
    target = lines[redirects[0]]
    assert '"${venv_site}/' in target, target
    assert redirects[0] > pip_at, (redirects[0], pip_at)
    assert venv_site_at < redirects[0]


def _assert_record_script(script: str) -> None:
    for token in (
        'PyQt6', 'PyQt6-Qt6', 'PyQt6-sip', 'PyOpenGL',
        'site-packages', 'realpath', 'kf-venv',
        'QLibraryInfo', 'QT_VERSION_STR', '/proc/self/maps',
        'libQt6', 'PyQt6/Qt6/lib', '::error::',
        'import PyQt6.QtGui', 'read_mapped_libqt6', 'if failed:',
        *LOADER_ENV_VARS,
    ):
        assert token in script, token
    assert '::warning::' not in script
    gui = script.find('import PyQt6.QtGui')
    maps = script.find('mapped = read_mapped_libqt6()')
    assert gui != -1 and maps != -1 and gui < maps, (gui, maps)


def _setup_script(doc: dict) -> str:
    override = doc.get('_setup_script')
    if isinstance(override, str):
        return override
    return SETUP_SCRIPT.read_text(encoding='utf-8')


def _assert_setup_script(script: str) -> None:
    """The one installer both workflows are allowed to call."""
    assert BOOTSTRAP in script
    assert '--system-site-packages' not in script
    code = _shell_code(script)
    assert code.count('pip install') == 1
    lines = _logical_lines(code)
    bootstrap_at = next(
        index for index, line in enumerate(lines) if BOOTSTRAP in line)
    path_at = next(
        index for index, line in enumerate(lines)
        if '>> "$GITHUB_PATH"' in line)
    assert path_at > bootstrap_at
    _assert_pth_after_pip(code)
    _assert_no_user_flag(code)
    _assert_no_long_retarget(code)
    _assert_no_short_target(code)
    _assert_commands(code)
    _assert_no_loader_assignment(code, 'setup script')
    _assert_no_pip_env_assignment(code, 'setup script')


def _job_calls_setup(job: dict) -> bool:
    for step in job.get('steps') or []:
        run = step.get('run')
        if isinstance(run, str) and SETUP_CALL in run:
            return True
    return False


def _job_installs_ui(job: dict) -> bool:
    for step in job.get('steps') or []:
        run = step.get('run')
        if not isinstance(run, str):
            continue
        for match in re.finditer(r"""-e\s+(['"])\.\[([^'"]+)\]\1""", run):
            extras = {
                part.strip()
                for part in match.group(2).split(',')
                if part.strip()
            }
            if 'ui' in extras:
                return True
    return False


def _assert_setup_call(code: str) -> None:
    """Requirements passed to the setup script must not retarget pip."""
    _assert_no_user_flag(code)
    _assert_no_long_retarget(code)
    _assert_no_short_target(code)
    if '--system-site-packages' in code:
        raise AssertionError(code)


def _assert_cleanup(job_name: str, job: dict) -> None:
    cleanup = _named(job, 'Remove job-local venv')
    assert cleanup.get('if') == 'always()', job_name
    assert 'rm -rf "$RUNNER_TEMP/kf-venv"' in cleanup['run']


def _assert_job_steps(job_name: str, job: dict) -> None:
    assert (job.get('env') or {}).get('PYTHONNOUSERSITE') == '1', job_name
    assert 'PYTHONPATH' not in (job.get('env') or {}), (
        f'{job_name} env sets PYTHONPATH; the workflow env clears it')
    _assert_no_loader_env(job.get('env'), f'{job_name} env')
    _assert_no_pip_env(job.get('env'), f'{job_name} env')
    for step in job.get('steps') or []:
        nouser = (step.get('env') or {}).get('PYTHONNOUSERSITE', '1')
        assert str(nouser) == '1', step.get('name')
        assert 'PYTHONPATH' not in (step.get('env') or {}), (
            f'{job_name} step {step.get("name")} env sets PYTHONPATH')
        where = f'{job_name} step {step.get("name")}'
        _assert_no_loader_env(step.get('env'), where)
        _assert_no_pip_env(step.get('env'), where)
        run = step.get('run')
        if not isinstance(run, str):
            continue
        code = _shell_code(run)
        _assert_no_user_flag(code)
        _assert_no_long_retarget(code)
        _assert_commands(code)
        _assert_no_foreign_venv(code)
        _assert_no_loader_assignment(code, where)
        _assert_no_pip_env_assignment(code, where)
        if SETUP_CALL in code:
            _assert_setup_call(code)


def _assert_stdlib_job(job_name: str, job: dict) -> None:
    """No venv and no install: the fetched python3 runs a stdlib script."""
    for step in job.get('steps') or []:
        code = _shell_code(str(step.get('run', '')))
        assert SETUP_CALL not in code, job_name
        assert 'kf-venv' not in code, job_name
        assert not re.search(r'\bpip[x3]?\b|\buv\b|\bconda\b', code), (job_name, code)
    cleanup = _named(job, 'Remove job-local Python')
    assert cleanup.get('if') == 'always()', job_name
    assert 'rm -rf "$RUNNER_TEMP/kf-python"' in cleanup['run']


def _hosted_jobs(doc: dict) -> list[tuple[str, dict]]:
    return [
        (name, job)
        for name, job in doc['jobs'].items()
        if isinstance(job, dict) and _is_self_hosted(job)
    ]


def _assert_workflow(doc: dict, stdlib_jobs: tuple[str, ...] = ()) -> None:
    """Apply the venv rules to every self-hosted job in one workflow."""
    assert (doc.get('env') or {}).get('PYTHONNOUSERSITE') == '1'
    # A runner started with PYTHONPATH set puts that tree ahead of the job
    # venv in every child python (hardware full 36377867529 drew with
    # ~/kenforma-pr2602-15f1). Empty is ignored by Python.
    assert (doc.get('env') or {}).get('PYTHONPATH') == '', (
        'workflow env must set PYTHONPATH to the empty string')
    _assert_no_loader_env(doc.get('env'), 'workflow env')
    _assert_no_pip_env(doc.get('env'), 'workflow env')
    hosted = _hosted_jobs(doc)
    assert hosted, 'no self-hosted job'
    for job_name, job in hosted:
        _assert_job_steps(job_name, job)
        if job_name in stdlib_jobs:
            _assert_stdlib_job(job_name, job)
            continue
        if job_name in _START_JOBS:
            assert not _job_calls_setup(job), job_name
            continue
        assert _job_calls_setup(job), job_name
        _assert_cleanup(job_name, job)
        if _job_installs_ui(job):
            record = _named(job, 'Record Qt and PyOpenGL versions')
            record_code = _shell_code(record['run'])
            assert _RECORD_CALL in record_code
            assert 'kf-venv' in record_code
        if job_name not in _JOBS:
            continue
        install = _named(job, 'Install kenforma and the test tools')
        assert SETUP_CALL in install['run']
        assert install.get('id') == 'install'
        if job_name == 'full':
            assert 'jax.devices() has no GPU' in install['run']
            assert 'getattr(d, "platform", None) == "gpu"' in install['run']
        for step_name in _RUFF_STEPS[job_name]:
            assert VENV_RUFF in _named(job, step_name)['run']
        for step_name in _PYTEST_STEPS[job_name]:
            run = _named(job, step_name)['run']
            assert VENV_PYTHON in run
            assert '-m pytest' in run


def assert_install_isolation(hardware: dict, ci: dict | None = None) -> None:
    """Fail when a self-hosted job can write the shared conda env or ~/.local."""
    _assert_record_script(_record_script(hardware))
    _assert_setup_script(_setup_script(hardware))
    _assert_workflow(hardware)
    if ci is None:
        ci = yaml.safe_load(CI.read_text(encoding='utf-8'))
    _assert_workflow(ci, CI_STDLIB_JOBS)


def _load_ci() -> dict:
    return yaml.safe_load(CI.read_text(encoding='utf-8'))


def test_the_jobs_install_into_a_job_local_venv():
    _loaded, doc = _load()
    assert _loaded
    assert_install_isolation(doc, _load_ci())


def test_each_isolation_rule_fails_when_reverted():
    """One mutant per rule. A survivor means the pin is decorative."""
    _loaded, doc = _load()
    assert _loaded
    ci = _load_ci()

    def dies(mutate) -> None:
        trial = copy.deepcopy(doc)
        mutate(trial)
        try:
            assert_install_isolation(trial)
        except AssertionError:
            return
        raise AssertionError('mutant survived')

    def dies_ci(mutate) -> None:
        trial = copy.deepcopy(ci)
        mutate(trial)
        try:
            assert_install_isolation(doc, trial)
        except AssertionError:
            return
        raise AssertionError('mutant survived')

    def install(trial, job='quick-shard'):
        return _named(trial['jobs'][job], 'Install kenforma and the test tools')

    def script_override(trial, old: str, new: str) -> None:
        source = _record_script(trial)
        assert old in source
        trial['_record_script'] = source.replace(old, new)

    def patch_setup(trial, old: str, new: str) -> None:
        source = _setup_script(trial)
        assert old in source
        trial['_setup_script'] = source.replace(old, new, 1)

    dies(lambda trial: patch_setup(
        trial, f'{VENV_PYTHON} -m pip install', 'python -m pip install'))
    dies(lambda trial: patch_setup(trial, '--no-user', '--no-user --user'))
    dies(lambda trial: trial['jobs']['quick-shard']['env'].__delitem__(
        'PYTHONNOUSERSITE'))
    dies(lambda trial: trial['jobs']['full']['env'].__setitem__(
        'PYTHONNOUSERSITE', '0'))
    dies(lambda trial: _named(
        trial['jobs']['quick-shard'], 'Pure-Python tier').__setitem__(
        'run', _named(
            trial['jobs']['quick-shard'], 'Pure-Python tier')['run'].replace(
            f'{VENV_PYTHON} -m pytest', 'python -m pytest', 1)))
    dies(lambda trial: script_override(trial, 'site-packages', 'dist-packages'))
    dies(lambda trial: _named(
        trial['jobs']['quick-shard'], 'Remove job-local venv').__setitem__(
        'if', None))
    dies(lambda trial: patch_setup(
        trial, BOOTSTRAP, BOOTSTRAP + ' --system-site-packages'))
    dies(lambda trial: install(trial).__setitem__(
        'env', {'PYTHONNOUSERSITE': '0'}))
    def move_pth_before_pip(trial) -> None:
        source = _setup_script(trial).replace(_PTH_WRITE, '', 1)
        old = f'{VENV_PYTHON} -m pip install'
        assert old in source
        trial['_setup_script'] = source.replace(
            old, _PTH_WRITE + '\n' + old, 1)

    dies(move_pth_before_pip)
    dies(lambda trial: patch_setup(
        trial, '> "${venv_site}/', '> "${conda_site}/'))
    dies(lambda trial: script_override(trial, 'if failed:', 'if False:'))
    def append_install(snippet: str):
        def mutate(trial) -> None:
            step = install(trial)
            step['run'] = step['run'] + '\n' + snippet + '\n'
        return mutate

    dies(append_install('pip3 install pyqt'))
    dies(append_install('pip3.12 install pyqt'))
    dies(append_install('conda install --yes pyqt'))
    dies(append_install('mamba install --yes pyqt'))
    dies(append_install('conda env create -n foo'))
    dies(append_install('conda env update -n kenforma'))
    dies(lambda trial: patch_setup(
        trial, 'names="$(conda env list |', 'names="$(conda env create |'))
    dies(lambda trial: patch_setup(
        trial, '--no-user', '--no-user --prefix "$CONDA_PREFIX"'))
    dies(lambda trial: patch_setup(
        trial, '--no-user', '--no-user --target ~/.local'))
    dies(lambda trial: patch_setup(
        trial, '--no-user', '--no-user -t ~/.local'))
    dies(lambda trial: patch_setup(
        trial, '--no-user', '--no-user --root /'))
    dies(append_install('micromamba install --yes pyqt'))
    dies(lambda trial: install(trial, 'full').__setitem__(
        'run', install(trial, 'full')['run'].replace(
            'jax.devices() has no GPU',
            'jax devices',
            1)))

    def cleanup(trial, job='quick-shard'):
        return _named(trial['jobs'][job], 'Remove job-local venv')

    def append_cleanup(snippet: str):
        def mutate(trial) -> None:
            step = cleanup(trial)
            step['run'] = step['run'] + '\n' + snippet + '\n'
        return mutate

    dies(append_cleanup('"$CONDA_PREFIX/bin/pip" install foo'))
    dies(append_cleanup('"$CONDA_EXE" install -y pyqt'))
    dies(append_cleanup('~/miniconda3/bin/conda install -y pyqt'))
    dies(append_cleanup('/usr/bin/python3 -m pip install foo'))
    dies(append_cleanup('${CONDA_PREFIX}/bin/python -m pip install foo'))
    dies(append_cleanup('env pip install foo'))
    dies(append_cleanup('sudo pip install foo'))
    dies(lambda trial: trial['jobs'].__setitem__('extra', {
        'runs-on': ['self-hosted', 'linux'],
        'env': {'PYTHONNOUSERSITE': '1'},
        'steps': [{
            'name': 'Install extra',
            'run': 'pip install foo\n',
        }],
    }))
    dies(lambda trial: _named(
        trial['jobs']['quick-shard'],
        'Quick display tier (xvfb, llvmpipe)',
    )['env'].__setitem__('LD_LIBRARY_PATH', '/opt/conda/lib'))
    dies(lambda trial: _named(
        trial['jobs']['full'],
        'Quick display tier (xvfb, llvmpipe)',
    )['env'].__setitem__(
        'QT_PLUGIN_PATH', '/opt/conda/lib/qt6/plugins'))
    dies(lambda trial: trial['jobs']['quick-shard']['env'].__setitem__(
        'QT_QPA_PLATFORM_PLUGIN_PATH', '/opt/conda/plugins/platforms'))
    dies(lambda trial: trial['env'].__setitem__(
        'LD_LIBRARY_PATH', '/opt/conda/lib'))
    dies(lambda trial: _named(
        trial['jobs']['quick-shard'],
        'Quick display tier (xvfb, llvmpipe)',
    ).__setitem__(
        'run',
        _named(
            trial['jobs']['quick-shard'],
            'Quick display tier (xvfb, llvmpipe)',
        )['run'] + '\nexport QT_QPA_PLATFORM_PLUGIN_PATH=/opt/conda/platforms\n',
    ))
    dies_ci(lambda trial: _named(
        trial['jobs']['targeted'],
        'Install kenforma and the test tools',
    ).__setitem__('run', "python -m pip install -e '.[dev]' -q\n"))
    dies_ci(lambda trial: trial['env'].__delitem__('PYTHONNOUSERSITE'))
    # The inherited-PYTHONPATH clear, in both workflows.
    dies(lambda trial: trial['env'].__delitem__('PYTHONPATH'))
    dies(lambda trial: trial['env'].__setitem__(
        'PYTHONPATH', '/home/runner/kenforma-pr2602-15f1'))
    dies(lambda trial: trial['jobs']['full']['env'].__setitem__(
        'PYTHONPATH', '/home/runner/kenforma-pr2602-15f1'))
    dies(lambda trial: _named(
        trial['jobs']['full'], 'Pure-Python and occ tiers',
    ).setdefault('env', {}).__setitem__('PYTHONPATH', '/tmp/other'))
    dies_ci(lambda trial: trial['env'].__delitem__('PYTHONPATH'))
    dies_ci(lambda trial: trial['env'].__setitem__('PYTHONPATH', '/tmp/other'))
    dies_ci(lambda trial: trial['jobs']['targeted'].setdefault(
        'env', {}).__setitem__('PYTHONPATH', '/tmp/other'))
    dies_ci(lambda trial: trial['jobs']['targeted'].__setitem__(
        'steps', [
            step for step in trial['jobs']['targeted']['steps']
            if SETUP_CALL not in str(step.get('run', ''))
        ]))
    dies_ci(lambda trial: trial['jobs']['secrets'].__setitem__(
        'steps', [
            step for step in trial['jobs']['secrets']['steps']
            if SETUP_CALL not in str(step.get('run', ''))
        ]))
    def stdlib_step(trial, name='Refuse skip tokens in the PR title and commit headlines'):
        return _named(trial['jobs']['skip-tokens'], name)

    for snippet in ('bash ci/setup_job_venv.sh pytest',
                    '"$RUNNER_TEMP/kf-python/bin/python3" -m pip install foo',
                    'pip install foo', 'uv pip install foo',
                    '"$RUNNER_TEMP/kf-venv/bin/python" ci/check_skip_tokens.py'):
        dies_ci(lambda trial, snippet=snippet: stdlib_step(trial).__setitem__(
            'run', stdlib_step(trial)['run'] + '\n' + snippet + '\n'))
    dies_ci(lambda trial: trial['jobs']['skip-tokens']['steps'].remove(
        stdlib_step(trial, 'Remove job-local Python')))
    dies_ci(lambda trial: stdlib_step(trial, 'Remove job-local Python').pop('if'))
    dies_ci(lambda trial: trial['jobs']['skip-tokens']['env'].__delitem__(
        'PYTHONNOUSERSITE'))
    dies_ci(lambda trial: trial['jobs'].__setitem__('extra', {
        'runs-on': ['self-hosted', 'linux'],
        'env': {'PYTHONNOUSERSITE': '1'},
        'steps': [{
            'name': 'Do nothing',
            'run': 'echo hi\n',
        }],
    }))
    # Venv creation and --system-site-packages outside the setup script.
    _venv_outside = 'python -m venv --system-site-packages "$RUNNER_TEMP/kf-venv"'
    dies(append_install(_venv_outside))
    dies(append_install('python -m venv /tmp/other-venv'))
    dies(append_install('python3 -m venv /tmp/other-venv'))
    dies(append_install('virtualenv /tmp/other-venv'))
    dies(append_install('uv venv /tmp/other-venv'))
    dies(append_install('conda create -y -n other python=3.12'))
    dies(append_install('bash -c "pip install foo"'))
    dies(append_install('bash -c "python -m venv /tmp/other-venv"'))
    dies(append_install('eval "conda install -y foo"'))
    dies(append_install('pipx install foo'))
    dies(append_install('bash -c "pipx install foo"'))
    dies(lambda trial: patch_setup(
        trial, '--no-user', '--no-user -t/tmp/site'))
    for flag in ('--prefi', '--targ', '--roo', '--use'):
        dies(lambda trial, flag=flag: install(trial).__setitem__(
            'run', install(trial)['run'] + f' {flag} /tmp\n'))
    dies(lambda trial: install(trial).__setitem__(
        'env', {'PIP_PREFIX': '/tmp'}))
    dies(lambda trial: install(trial, 'full').__setitem__(
        'env', {'PIP_TARGET': '/tmp'}))
    dies(lambda trial: trial['jobs']['quick-shard']['env'].__setitem__(
        'PIP_USER', '1'))
    dies(lambda trial: trial['env'].__setitem__('PIP_PREFIX', '/tmp'))
    dies(append_install('PIP_TARGET=/tmp'))
    dies(append_install('export PIP_USER=1'))
    dies(lambda trial: trial['jobs'].__setitem__('grouped', {
        'runs-on': {'group': 'laptop', 'labels': ['self-hosted', 'linux']},
        'env': {'PYTHONNOUSERSITE': '1'},
        'steps': [{
            'name': 'Install extra',
            'run': 'pip install foo\n',
        }],
    }))

    def append_ci(trial, snippet: str) -> None:
        step = _named(trial['jobs']['targeted'], 'Targeted subset')
        step['run'] = step['run'] + '\n' + snippet + '\n'

    dies_ci(lambda trial: append_ci(trial, _venv_outside))
    dies_ci(lambda trial: append_ci(trial, 'virtualenv /tmp/other-venv'))
    dies_ci(lambda trial: append_ci(trial, 'uv venv /tmp/other-venv'))
    dies_ci(lambda trial: append_ci(trial, 'conda create -y -n other python=3.12'))
    # A closing quote used to hide the interpreter from the venv regex,
    # which demanded a space immediately after ``python``.
    for quoted in (
        '"$CONDA_PREFIX/bin/python" -m venv /tmp/x',
        "'$CONDA_PREFIX/bin/python' -m venv /tmp/x",
        '"$RUNNER_TEMP/kf-venv/bin/python" -m venv /tmp/x',
        "'$RUNNER_TEMP/kf-venv/bin/python' -m venv /tmp/x",
    ):
        dies(append_install(quoted))
        dies_ci(lambda trial, quoted=quoted: append_ci(trial, quoted))
    dies_ci(lambda trial: trial['jobs'].__setitem__('grouped', {
        'runs-on': {'group': 'laptop', 'labels': ['self-hosted']},
        'env': {'PYTHONNOUSERSITE': '1'},
        'steps': [{
            'name': 'Install extra',
            'run': 'pip install foo\n',
        }],
    }))
    _assert_each_record_mutant_kills_only_its_case()


def _load_record_source(source: str, name: str):
    module = types.ModuleType(name)
    module.__file__ = str(RECORD_SCRIPT)
    exec(compile(source, str(RECORD_SCRIPT), 'exec'), module.__dict__)
    return module


def _load_record_module():
    return _load_record_source(
        RECORD_SCRIPT.read_text(encoding='utf-8'),
        'record_qt_pins_under_test',
    )


def _qt_stack_skip_reason() -> str | None:
    """None when the four pinned wheels import. Otherwise a skip reason."""
    try:
        import PyQt6.QtGui  # noqa: F401
        from importlib.metadata import version
        for name in _REQUIRED_WHEELS:
            version(name)
    except ModuleNotFoundError as exc:
        return f'PyQt6 is not installed ({exc})'
    except Exception as exc:
        return (
            'PyQt6 Qt stack could not be imported '
            f'({type(exc).__name__}: {exc})'
        )
    return None


def _need_qt_stack() -> None:
    reason = _qt_stack_skip_reason()
    if reason:
        pytest.skip(reason)


def _outside_maps_error() -> str:
    resolved = os.path.realpath(_FAKE_DBUS)
    return (
        '::error::libQt6 mapped outside the venv '
        f'PyQt6/Qt6/lib: {resolved}'
    )


def _qtgui_import_before_maps(source: str) -> bool:
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name != 'main':
            continue
        gui_line = None
        maps_line = None
        for child in ast.walk(node):
            if isinstance(child, ast.Import):
                for alias in child.names:
                    if alias.name == 'PyQt6.QtGui':
                        gui_line = child.lineno
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Name)
                and child.func.id == 'read_mapped_libqt6'
            ):
                maps_line = child.lineno
        return (
            gui_line is not None
            and maps_line is not None
            and gui_line < maps_line
        )
    return False


def _record_detectors(mod, source: str) -> dict[str, bool]:
    """True when that one fault is still reported and the good input is not."""
    outside = mod.maps_errors([_FAKE_DBUS], _INSIDE_VENV)
    empty = mod.maps_errors([], _INSIDE_VENV)
    inside = mod.maps_errors([_INSIDE_LIB], _INSIDE_VENV)
    qlib_bad = mod.qlibrary_error('6.11.2', '9.9.9')
    qlib_ok = mod.qlibrary_error('6.11.2', '6.11.2')
    dist_bad = mod.dist_location_error(
        'PyQt6-Qt6', _OUTSIDE_DIST, _INSIDE_VENV)
    dist_ok = mod.dist_location_error(
        'PyQt6-Qt6',
        _INSIDE_VENV + '/lib/python3.12/site-packages/PyQt6',
        _INSIDE_VENV,
    )
    env_empty = mod.loader_env_errors({})
    mapped = mod.mapped_libqt6(_MAPS_SAMPLE)
    try:
        code = mod.exit_code(True)
    except SystemExit as exc:
        code = exc.code
    return {
        'maps_outside': outside == [_outside_maps_error()] and inside == [],
        'empty_maps': (
            empty == ['::error::no libQt6 mapping in /proc/self/maps']
            and inside == []
        ),
        'qlibrary': (
            qlib_bad == (
                "::error::QLibraryInfo.version() '6.11.2' != "
                "PyQt6-Qt6 pin '9.9.9'"
            )
            and qlib_ok is None
        ),
        'dist_outside': (
            dist_bad == (
                '::error::PyQt6-Qt6 is outside the job venv '
                f'site-packages: {_OUTSIDE_DIST}'
            )
            and dist_ok is None
        ),
        'env_ld': _env_detector(mod, 'LD_LIBRARY_PATH', '/opt/conda/lib')
        and env_empty == [],
        'env_plugin': _env_detector(
            mod, 'QT_PLUGIN_PATH', '/opt/conda/lib/qt6/plugins'),
        'env_platform': _env_detector(
            mod, 'QT_QPA_PLATFORM_PLUGIN_PATH', '/opt/conda/platforms'),
        'qtgui_import': _qtgui_import_before_maps(source),
        'dbus_mapped': (
            any(path.endswith('libQt6DBus.so.6.11.2') for path in mapped)
            and any('libQt6Core.so.6' in path for path in mapped)
        ),
        'exit_gate': code == 1,
    }


def _env_detector(mod, name: str, value: str) -> bool:
    errors = mod.loader_env_errors({name: value})
    return errors == [
        f'::error::{name} is set ({value}); Qt may load '
        'libraries from outside the job venv'
    ]


def _record_mutants() -> list[tuple[str, str]]:
    source = RECORD_SCRIPT.read_text(encoding='utf-8')
    under = (
        '        under = (\n'
        '            resolved.startswith(venv_root + os.sep)\n'
        '            and _QT_LIB in resolved\n'
        '        )\n'
    )
    mutants = {
        'maps_outside': source.replace(under, '        under = True\n', 1),
        'empty_maps': source.replace(
            '    if not mapped:\n', '    if False and not mapped:\n', 1),
        'qlibrary': source.replace(
            '    if qlib != qt_pin:\n',
            '    if False and qlib != qt_pin:\n',
            1),
        'dist_outside': source.replace(
            '    if not under_venv or not in_site:\n',
            '    if False and (not under_venv or not in_site):\n',
            1),
        'env_ld': source.replace("    'LD_LIBRARY_PATH',\n", '', 1),
        'env_plugin': source.replace("    'QT_PLUGIN_PATH',\n", '', 1),
        'env_platform': source.replace(
            "    'QT_QPA_PLATFORM_PLUGIN_PATH',\n", '', 1),
        'qtgui_import': source.replace(
            '    import PyQt6.QtGui\n', '', 1).replace(
            "    print('PyQt6.QtGui', os.path.realpath(PyQt6.QtGui.__file__))\n",
            '',
            1),
        'dbus_mapped': source.replace(
            "base.startswith('libQt6') or f'{os.sep}libQt6' in path",
            "base.startswith('libQt6Core') or f'{os.sep}libQt6Core' in path",
            1),
        'exit_gate': source.replace('    if failed:\n', '    if False:\n', 1),
    }
    return [(name, mutated) for name, mutated in mutants.items()]


def _assert_each_record_mutant_kills_only_its_case() -> None:
    for name, mutated in _record_mutants():
        original = RECORD_SCRIPT.read_text(encoding='utf-8')
        assert mutated != original, name
        mod = _load_record_source(mutated, f'record_mutant_{name}')
        detected = _record_detectors(mod, mutated)
        failed = [case for case, ok in detected.items() if not ok]
        assert failed == [name], (name, failed)


def test_maps_outside_the_venv_names_libqt6dbus(monkeypatch):
    """One foreign libQt6DBus path, injected through the maps seam."""
    mod = _load_record_module()
    monkeypatch.setattr(mod, 'read_mapped_libqt6', lambda: [_FAKE_DBUS])
    errors = mod.maps_errors(mod.read_mapped_libqt6(), _INSIDE_VENV)
    assert errors == [_outside_maps_error()]
    assert mod.maps_errors([_INSIDE_LIB], _INSIDE_VENV) == []


def test_empty_libqt6_maps_fail():
    mod = _load_record_module()
    assert mod.maps_errors([], _INSIDE_VENV) == [
        '::error::no libQt6 mapping in /proc/self/maps',
    ]


def test_qlibraryinfo_mismatch_names_the_pin():
    mod = _load_record_module()
    assert mod.qlibrary_error('6.11.2', '9.9.9') == (
        "::error::QLibraryInfo.version() '6.11.2' != PyQt6-Qt6 pin '9.9.9'"
    )
    assert mod.qlibrary_error('6.11.2', '6.11.2') is None


def test_dist_outside_the_venv_names_the_wheel():
    mod = _load_record_module()
    assert mod.dist_location_error(
        'PyQt6-Qt6', _OUTSIDE_DIST, _INSIDE_VENV,
    ) == (
        '::error::PyQt6-Qt6 is outside the job venv '
        f'site-packages: {_OUTSIDE_DIST}'
    )
    assert mod.dist_location_error(
        'PyQt6-Qt6',
        _INSIDE_VENV + '/lib/python3.12/site-packages/PyQt6',
        _INSIDE_VENV,
    ) is None


@pytest.mark.parametrize('name,value', [
    ('LD_LIBRARY_PATH', '/opt/conda/lib'),
    ('QT_PLUGIN_PATH', '/opt/conda/lib/qt6/plugins'),
    ('QT_QPA_PLATFORM_PLUGIN_PATH', '/opt/conda/platforms'),
])
def test_each_loader_env_var_is_an_error(name, value):
    mod = _load_record_module()
    assert mod.loader_env_errors({name: value}) == [
        f'::error::{name} is set ({value}); Qt may load '
        'libraries from outside the job venv',
    ]
    assert mod.loader_env_errors({}) == []


def test_qtgui_import_precedes_the_maps_read():
    source = RECORD_SCRIPT.read_text(encoding='utf-8')
    assert _qtgui_import_before_maps(source)


def test_mapped_libqt6_includes_dbus_not_only_core():
    mod = _load_record_module()
    mapped = mod.mapped_libqt6(_MAPS_SAMPLE)
    assert any(path.endswith('libQt6DBus.so.6.11.2') for path in mapped)
    assert any('libQt6Core.so.6' in path for path in mapped)


def test_importing_qtgui_maps_libqt6dbus():
    """The real maps read sees libQt6DBus after ``import PyQt6.QtGui``.

    Every ``main()`` test replaces ``read_mapped_libqt6``, so a filter
    inside that function would not fail them. This call does not.
    """
    _need_qt_stack()
    import PyQt6.QtGui  # noqa: F401
    mod = _load_record_module()
    mapped = mod.read_mapped_libqt6()
    assert any(
        os.path.basename(path).startswith('libQt6DBus') for path in mapped
    ), mapped


def _pins_from_installed() -> str:
    from importlib.metadata import version
    return ''.join(
        f'{name}=={version(name)}\n' for name in _REQUIRED_WHEELS)


def _invoke_record_main(
    mod,
    tmp_path: Path,
    *,
    link_prefix: bool,
    mapped: list[str],
    qlib: str,
    env_extra: Mapping[str, str] | None = None,
    pins_text: str | None = None,
) -> tuple[int, str]:
    venv = tmp_path / 'kf-venv'
    if link_prefix:
        venv.symlink_to(Path(sys.prefix), target_is_directory=True)
    else:
        venv.mkdir()
    pins = tmp_path / 'pins.txt'
    pins.write_text(
        _pins_from_installed() if pins_text is None else pins_text,
        encoding='utf-8',
    )
    mod.read_mapped_libqt6 = lambda paths=list(mapped): list(paths)
    mod.qt_library_version = lambda value=qlib: value
    env = os.environ.copy()
    for name in LOADER_ENV_VARS:
        env.pop(name, None)
    env['RUNNER_TEMP'] = str(tmp_path)
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    if env_extra:
        env.update(env_extra)
    out = io.StringIO()
    err = io.StringIO()
    argv = sys.argv
    previous = os.environ.copy()
    try:
        sys.argv = [str(RECORD_SCRIPT), str(pins)]
        os.environ.clear()
        os.environ.update(env)
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = mod.main()
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
    finally:
        sys.argv = argv
        os.environ.clear()
        os.environ.update(previous)
    return code, out.getvalue() + err.getvalue()


def _wheel_qt_pin() -> str:
    from importlib.metadata import version
    return version('PyQt6-Qt6')


def _inside_mapped_path() -> str:
    return (
        os.path.realpath(sys.prefix)
        + '/lib/python3.12/site-packages/PyQt6/Qt6/lib/libQt6DBus.so.6'
    )


def _assert_only(output: str, expected: str, forbidden: tuple[str, ...]) -> None:
    assert expected in output, output
    for text in forbidden:
        assert text not in output, output


_OTHER_ERRORS = (
    '::error::QLibraryInfo.version()',
    '::error::no libQt6 mapping',
    'is outside the job venv',
    'mapped outside the venv',
    '::error::LD_LIBRARY_PATH is set',
    '::error::QT_PLUGIN_PATH is set',
    '::error::QT_QPA_PLATFORM_PLUGIN_PATH is set',
    'installed ',
)


def test_record_main_passes_when_every_check_passes(tmp_path, monkeypatch):
    _need_qt_stack()
    mod = _load_record_module()
    monkeypatch.setattr(
        mod, 'read_mapped_libqt6', lambda: [_inside_mapped_path()])
    monkeypatch.setattr(mod, 'qt_library_version', _wheel_qt_pin)
    code, output = _invoke_record_main(
        mod,
        tmp_path,
        link_prefix=True,
        mapped=[_inside_mapped_path()],
        qlib=_wheel_qt_pin(),
    )
    assert code == 0, output
    assert '::error::' not in output, output


def test_record_main_maps_outside_names_libqt6dbus(tmp_path, monkeypatch):
    _need_qt_stack()
    mod = _load_record_module()
    monkeypatch.setattr(mod, 'read_mapped_libqt6', lambda: [_FAKE_DBUS])
    code, output = _invoke_record_main(
        mod,
        tmp_path,
        link_prefix=True,
        mapped=[_FAKE_DBUS],
        qlib=_wheel_qt_pin(),
    )
    assert code == 1, output
    _assert_only(output, _outside_maps_error(), tuple(
        text for text in _OTHER_ERRORS if text != 'mapped outside the venv'))


def test_record_main_empty_maps_fail(tmp_path, monkeypatch):
    _need_qt_stack()
    mod = _load_record_module()
    monkeypatch.setattr(mod, 'read_mapped_libqt6', lambda: [])
    code, output = _invoke_record_main(
        mod,
        tmp_path,
        link_prefix=True,
        mapped=[],
        qlib=_wheel_qt_pin(),
    )
    assert code == 1, output
    _assert_only(
        output,
        '::error::no libQt6 mapping in /proc/self/maps',
        tuple(text for text in _OTHER_ERRORS if text != '::error::no libQt6 mapping'),
    )


def test_record_main_qlibraryinfo_mismatch_names_the_pin(tmp_path, monkeypatch):
    _need_qt_stack()
    mod = _load_record_module()
    monkeypatch.setattr(mod, 'qt_library_version', lambda: '9.9.9')
    pin = _wheel_qt_pin()
    code, output = _invoke_record_main(
        mod,
        tmp_path,
        link_prefix=True,
        mapped=[_inside_mapped_path()],
        qlib='9.9.9',
    )
    assert code == 1, output
    _assert_only(
        output,
        f"::error::QLibraryInfo.version() '9.9.9' != PyQt6-Qt6 pin {pin!r}",
        tuple(
            text for text in _OTHER_ERRORS
            if text != '::error::QLibraryInfo.version()'
        ),
    )


def test_record_main_dist_outside_names_pyqt6_qt6(tmp_path, monkeypatch):
    _need_qt_stack()
    mod = _load_record_module()
    venv = tmp_path / 'kf-venv'
    # Created by _invoke_record_main. The mapped path has to sit under it.
    mapped = str(
        tmp_path / 'kf-venv' / 'lib' / 'site-packages'
        / 'PyQt6' / 'Qt6' / 'lib' / 'libQt6DBus.so.6')
    monkeypatch.setattr(mod, 'read_mapped_libqt6', lambda: [mapped])
    code, output = _invoke_record_main(
        mod,
        tmp_path,
        link_prefix=False,
        mapped=[mapped],
        qlib=_wheel_qt_pin(),
    )
    assert code == 1, output
    assert '::error::PyQt6-Qt6 is outside the job venv site-packages:' in output
    for text in (
        '::error::QLibraryInfo.version()',
        '::error::no libQt6 mapping',
        'mapped outside the venv',
        '::error::LD_LIBRARY_PATH is set',
        '::error::QT_PLUGIN_PATH is set',
        '::error::QT_QPA_PLATFORM_PLUGIN_PATH is set',
    ):
        assert text not in output, output
    # The directory is created inside _invoke; touch it so the assertion
    # above names the wheel and the maps path stays under that venv.
    assert venv.is_dir()


@pytest.mark.parametrize('name,value', [
    ('LD_LIBRARY_PATH', '/opt/conda/lib'),
    ('QT_PLUGIN_PATH', '/opt/conda/lib/qt6/plugins'),
    ('QT_QPA_PLATFORM_PLUGIN_PATH', '/opt/conda/platforms'),
])
def test_record_main_each_loader_env_var_is_an_error(
    tmp_path, monkeypatch, name, value,
):
    _need_qt_stack()
    mod = _load_record_module()
    monkeypatch.setattr(
        mod, 'read_mapped_libqt6', lambda: [_inside_mapped_path()])
    code, output = _invoke_record_main(
        mod,
        tmp_path,
        link_prefix=True,
        mapped=[_inside_mapped_path()],
        qlib=_wheel_qt_pin(),
        env_extra={name: value},
    )
    assert code == 1, output
    expected = (
        f'::error::{name} is set ({value}); Qt may load '
        'libraries from outside the job venv'
    )
    forbidden = tuple(
        text for text in _OTHER_ERRORS
        if text != f'::error::{name} is set'
    )
    _assert_only(output, expected, forbidden)


def test_record_main_wheel_pin_mismatch_is_the_only_error(tmp_path):
    """main() must fail when the pins file disagrees with the installed wheel.

    QLibraryInfo is stubbed to the pins file's PyQt6-Qt6 value, and the
    maps path sits inside the venv, so the only ``::error::`` is
    ``installed … != pin``. Ignoring that compare in ``main()`` leaves
    every other test green.
    """
    _need_qt_stack()
    mod = _load_record_module()
    installed = _wheel_qt_pin()
    wrong = '9.9.9' if installed != '9.9.9' else '0.0.0'
    pins = _pins_from_installed().replace(
        f'PyQt6-Qt6=={installed}\n',
        f'PyQt6-Qt6=={wrong}\n',
        1,
    )
    assert f'PyQt6-Qt6=={wrong}' in pins
    code, output = _invoke_record_main(
        mod,
        tmp_path,
        link_prefix=True,
        mapped=[_inside_mapped_path()],
        qlib=wrong,
        pins_text=pins,
    )
    assert code == 1, output
    errors = [line for line in output.splitlines() if '::error::' in line]
    assert errors == [
        f"::error::PyQt6-Qt6 installed {installed!r} != pin {wrong!r}",
    ]
