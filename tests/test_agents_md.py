"""AGENTS.md is executable.

Every fenced ``bash`` / ``sh`` block is a shell script. A block whose
immediately preceding line is ``<!-- requires: occ -->`` runs only
under ``pytest -m occ``. Every fenced ``python`` block is compiled
and executed. A ``# example: <relative path>`` line also executes
that file. Every relative Markdown link must name a file in the repo.
A non-zero command fails the test.
"""

from __future__ import annotations

import ast
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / 'AGENTS.md'
REPO_URL = 'https://github.com/Kenforma-foundation/kenforma'

_ALLOWED_FENCES = frozenset({'bash', 'sh', 'python', 'text'})
_FENCE_RE = re.compile(r'```([^\n`]*)\n(.*?)```', re.DOTALL)
_EXAMPLE_RE = re.compile(r'(?m)^# example: (\S+)\s*$')
_LINK_RE = re.compile(r'\[[^\]]*\]\(([^)]+)\)')
_URL_RE = re.compile(r'https?://[^\s)>]+')
_OCC_RE = re.compile(r'<!--\s*requires:\s*occ\s*-->')

_STAGE = ('examples', 'drawings', 'docs/first-hour')
_COMMAND_TIMEOUT_S = 180
_SNIPPET_TIMEOUT_S = 120


def _text() -> str:
    return AGENTS.read_text(encoding='utf-8')


def _occ_marker(text: str, fence_at: int) -> bool:
    """True when the line immediately above the fence is the occ marker."""
    prefix = text[:fence_at]
    if prefix.endswith('\n'):
        prefix = prefix[:-1]
    line = prefix.split('\n')[-1].strip() if prefix else ''
    return _OCC_RE.fullmatch(line) is not None


def _shell_blocks():
    text = _text()
    blocks = []
    for match in _FENCE_RE.finditer(text):
        lang = match.group(1).strip()
        if lang not in _ALLOWED_FENCES:
            raise AssertionError(
                f'fence language {lang!r} is not bash, sh, python, or text'
            )
        if lang not in ('bash', 'sh'):
            continue
        body = match.group(2)
        if not body.strip():
            raise AssertionError(f'empty {lang} fence')
        blocks.append((_occ_marker(text, match.start()), body))
    return blocks


def _python_blocks():
    blocks = []
    for match in _FENCE_RE.finditer(_text()):
        if match.group(1) != 'python':
            continue
        body = match.group(2)
        if not body.strip():
            raise AssertionError('empty python fence')
        blocks.append(body)
    return blocks


def _env_script_dirs() -> list[Path]:
    """Directories that hold this interpreter's console scripts.

    A venv (and a Linux conda env) puts ``python`` and ``kenforma``
    in the same directory. A Windows conda env puts ``python.exe``
    in ``sys.prefix`` and scripts in ``sys.prefix / 'Scripts'``.
    """
    exe_dir = Path(sys.executable).parent
    prefix = Path(sys.prefix)
    dirs = [exe_dir]
    for extra in (prefix / 'Scripts', prefix / 'bin'):
        if extra not in dirs:
            dirs.append(extra)
    return dirs


def _env() -> dict:
    """The job env's script dirs, then the inherited PATH. No shim.

    ``Path.resolve()`` on a venv ``python`` follows the symlink into the
    base env, whose ``kenforma`` can be a different checkout. The parent
    of ``sys.executable`` is the venv bin even when that path is a symlink.
    A conda env on Windows keeps ``python.exe`` in the prefix and
    ``kenforma`` in ``Scripts/``.

    A console script started in the staged copy puts its own bin first on
    ``sys.path``, then ``PYTHONPATH``, then site-packages. An inherited
    ``PYTHONPATH`` naming another checkout therefore beats the venv's
    editable install (hardware full 36377867529 drew ``bracket.kendraw``
    with ``~/kenforma-pr2602-15f1``), so ``PYTHONPATH`` is this checkout.
    """
    env = os.environ.copy()
    script_dirs = [str(path) for path in _env_script_dirs() if path.is_dir()]
    env['PATH'] = os.pathsep.join(script_dirs + [env.get('PATH', '')])
    env['PYTHONPATH'] = str(ROOT)
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env['MPLBACKEND'] = 'Agg'
    return env


def _stage(dest: Path) -> None:
    for rel in _STAGE:
        shutil.copytree(
            ROOT / rel,
            dest / rel,
            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'),
        )


def _run(argv, *, cwd: Path, timeout: int, label: str) -> None:
    try:
        proc = subprocess.run(
            argv,
            cwd=cwd,
            env=_env(),
            timeout=timeout,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ''
        if isinstance(out, bytes):
            out = out.decode('utf-8', 'replace')
        pytest.fail(f'{label} timed out after {timeout}s\n{out}')
    if proc.returncode != 0:
        tail = proc.stdout[-4000:]
        pytest.fail(f'{label} exited {proc.returncode}\n{tail}')


def _shell_params():
    params = []
    for index, (occ, body) in enumerate(_shell_blocks()):
        mark = pytest.mark.occ if occ else ()
        params.append(pytest.param(
            occ, body, id=f"{'occ' if occ else 'sh'}-{index}", marks=mark,
        ))
    return params


def _python_params():
    return [
        pytest.param(body, id=f'py-{index}')
        for index, body in enumerate(_python_blocks())
    ]


def _assert_kenforma_is_this_checkout(cwd: Path) -> None:
    """The blocks' ``kenforma`` is this env's script, importing ROOT."""
    env = _env()
    allowed = {
        path.resolve() for path in _env_script_dirs() if path.is_dir()
    }
    found = shutil.which('kenforma', path=env['PATH'])
    if found is None or Path(found).resolve().parent not in allowed:
        pytest.fail(
            f'`kenforma` on the block PATH is {found}, not under '
            f'{Path(sys.prefix)}; install this checkout into the venv '
            'or conda env under test'
        )
    probe = subprocess.run(
        [sys.executable, '-c',
         'import kenforma; print(kenforma.__file__)'],
        cwd=cwd, env=env, text=True, capture_output=True, timeout=60,
    )
    where = probe.stdout.strip()
    if probe.returncode != 0 or not Path(where).resolve().is_relative_to(
        ROOT.resolve(),
    ):
        pytest.fail(
            f'a process started in {cwd} imports kenforma from '
            f'{where or probe.stderr[-800:]}, not this checkout {ROOT}'
        )


def test_env_pins_pythonpath_to_this_checkout(monkeypatch):
    """An inherited PYTHONPATH naming another checkout does not survive."""
    monkeypatch.setenv('PYTHONPATH', '/home/someone/kenforma-stale')
    env = _env()
    assert env['PYTHONPATH'] == str(ROOT)
    assert env['PATH'].split(os.pathsep)[0] == str(Path(sys.executable).parent)


def test_the_check_refuses_a_kenforma_script_outside_the_venv(
    monkeypatch, tmp_path,
):
    monkeypatch.setattr(
        shutil, 'which', lambda name, path=None: '/opt/other/bin/kenforma',
    )
    with pytest.raises(pytest.fail.Exception, match='/opt/other/bin/kenforma'):
        _assert_kenforma_is_this_checkout(tmp_path)


def test_the_check_accepts_kenforma_in_a_conda_scripts_dir(
    monkeypatch, tmp_path,
):
    """Windows conda: python.exe lives in prefix, kenforma in Scripts/."""
    prefix = tmp_path / 'conda-env'
    scripts = prefix / 'Scripts'
    scripts.mkdir(parents=True)
    kenforma = scripts / 'kenforma'
    kenforma.write_text('', encoding='utf-8')
    monkeypatch.setattr(sys, 'executable', str(prefix / 'python.exe'))
    monkeypatch.setattr(sys, 'prefix', str(prefix))
    monkeypatch.setattr(
        shutil, 'which', lambda name, path=None: str(kenforma),
    )

    class _Probe:
        returncode = 0
        stdout = str(ROOT / 'kenforma' / '__init__.py') + '\n'
        stderr = ''

    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: _Probe())
    _assert_kenforma_is_this_checkout(tmp_path)


def test_the_check_refuses_an_import_from_another_checkout(
    monkeypatch, tmp_path,
):
    """A leak the pin cannot beat still fails, naming where it came from."""
    stale = tmp_path / 'stale'
    (stale / 'kenforma').mkdir(parents=True)
    (stale / 'kenforma' / '__init__.py').write_text('', encoding='utf-8')
    bindir = Path(sys.executable).parent
    monkeypatch.setattr(
        shutil, 'which', lambda name, path=None: str(bindir / 'kenforma'),
    )
    env = _env()
    env['PYTHONPATH'] = str(stale)
    monkeypatch.setitem(globals(), '_env', lambda: env)
    with pytest.raises(pytest.fail.Exception, match='stale'):
        _assert_kenforma_is_this_checkout(tmp_path)


@pytest.mark.parametrize('occ,body', _shell_params())
def test_agents_md_shell_block(occ, body, tmp_path):
    """Run one fenced shell block. occ blocks need pythonocc-core."""
    if occ:
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for this AGENTS.md command',
        )
    _stage(tmp_path)
    _assert_kenforma_is_this_checkout(tmp_path)
    script = 'set -euo pipefail\n' + body
    _run(
        ['bash', '-c', script],
        cwd=tmp_path,
        timeout=_COMMAND_TIMEOUT_S,
        label='AGENTS.md shell block',
    )


@pytest.mark.parametrize('body', _python_params())
def test_agents_md_python_block(body):
    """Compile and execute one python fence, and any named example."""
    compile(body, str(AGENTS), 'exec')
    _run(
        [sys.executable, '-c', body],
        cwd=ROOT,
        timeout=_SNIPPET_TIMEOUT_S,
        label='AGENTS.md python snippet',
    )
    for rel in _EXAMPLE_RE.findall(body):
        path = (ROOT / rel).resolve()
        if not path.is_file() or not path.is_relative_to(ROOT):
            pytest.fail(f'example path does not resolve: {rel}')
        _run(
            [sys.executable, str(path)],
            cwd=ROOT,
            timeout=_SNIPPET_TIMEOUT_S,
            label=f'example {rel}',
        )


def test_agents_md_length_and_commands():
    lines = _text().splitlines()
    assert 150 <= len(lines) <= 300
    shells = _shell_blocks()
    assert shells
    assert any(occ for occ, _body in shells)
    assert _python_blocks()
    text = _text()
    assert 'Activate.ps1' in text
    assert 'PYTHONUTF8' in text
    assert 'git checkout v0.1.0' in text


def test_agents_md_links_resolve():
    text = _text()
    for url in _URL_RE.findall(text):
        assert url.startswith(REPO_URL), url
    for raw in _LINK_RE.findall(text):
        target = raw.strip()
        if target.startswith('<') and target.endswith('>'):
            target = target[1:-1].strip()
        if ' ' in target:
            target = target.split(' ', 1)[0]
        if target.startswith(('http://', 'https://', 'mailto:', '#')):
            continue
        rel = target.split('#', 1)[0]
        if not rel:
            continue
        path = (ROOT / rel).resolve()
        assert path.is_file(), rel
        assert path.is_relative_to(ROOT), rel


def test_setup_py_dev_extra():
    """The install block's ``[dev]`` extra is a real extras_require key."""
    tree = ast.parse((ROOT / 'setup.py').read_text(encoding='utf-8'))
    dev = None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != 'extras_require':
                continue
            if not isinstance(keyword.value, ast.Dict):
                continue
            for key, value in zip(keyword.value.keys, keyword.value.values):
                if isinstance(key, ast.Constant) and key.value == 'dev':
                    dev = value
    assert dev is not None, 'setup.py has no [dev] extra'
    assert isinstance(dev, ast.List)
    names = []
    for elt in dev.elts:
        assert isinstance(elt, ast.Constant) and isinstance(elt.value, str)
        names.append(re.split(r'[<>=!\[]', elt.value, maxsplit=1)[0].strip())
    assert 'pytest' in names
    assert 'pytest-xdist' in names


_SECTION_RE = re.compile(
    r'^## Refusals and errors\n(.*?)(?=^## )', re.M | re.S,
)
_QUOTE_RE = re.compile(
    r'`([^`]+)`(?: and `([^`]+)`)? in \[([^\]]+)\]\(([^)]+)\)',
)


def _render(node, names):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if not isinstance(node, ast.JoinedStr):
        return None
    out = []
    for part in node.values:
        if isinstance(part, ast.Constant):
            out.append(part.value)
        elif (
            isinstance(part.value, ast.Name)
            and part.value.id in names
            and part.conversion == -1
        ):
            out.append(names[part.value.id])
        else:
            conv = {-1: '', 114: '!r', 115: '!s', 97: '!a'}[part.conversion]
            spec = ''
            if part.format_spec is not None:
                spec = ':' + ''.join(
                    v.value for v in part.format_spec.values
                    if isinstance(v, ast.Constant)
                )
            out.append('{' + ast.unparse(part.value) + conv + spec + '}')
    return ''.join(out)


def _templates(path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    names = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            text = _render(node.value, {})
            if text is not None:
                names[node.targets[0].id] = text
    return [t for t in (_render(n, names) for n in ast.walk(tree)) if t]


def _quotes():
    section = _SECTION_RE.search(_text())
    assert section, 'AGENTS.md lost "## Refusals and errors"'
    rows = []
    for first, second, label, target in _QUOTE_RE.findall(section.group(1)):
        assert label == target, (label, target)
        rows += [
            pytest.param(t, target, id=t[:40])
            for t in (first, second) if t
        ]
    assert len(rows) >= 10
    return rows


@pytest.mark.parametrize('quoted,target', _quotes())
def test_agents_md_refusal_is_built_by_the_cited_file(quoted, target):
    assert any(quoted in t for t in _templates(ROOT / target)), (target, quoted)


NOT_FOR_ASSISTANTS = {'pull': 'fetches other git repositories'}


def _cli(*args):
    return subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', *args],
        cwd=ROOT, capture_output=True, text=True, timeout=180,
    )


def test_agents_md_names_every_subcommand():
    choices = re.search(r'\{([a-z,-]+)\}', _cli('--help').stdout).group(1)
    for name in choices.split(','):
        assert f'kenforma {name}' in _text() or name in NOT_FOR_ASSISTANTS, name


def test_agents_md_flags_exist():
    # A hyphen inside a path (`first-hour`) is not a flag. The flag is
    # the first whitespace-separated token that starts with `-`.
    for command, flag in re.findall(
        r'`kenforma (check|run|draw|tour|autodim)\b[^`]*?\s(--?[a-z][a-z-]*)',
        _text(),
    ):
        assert flag in _cli(command, '--help').stdout, (command, flag)


def test_agents_md_backends_are_the_registry():
    from kenforma.drawing.backend import _BACKENDS
    sentence = re.search(r'`--backend` is (.*?)\.\s', _text()).group(1)
    assert set(re.findall(r'`([a-z][a-z0-9]*)`', sentence)) == set(_BACKENDS)


def test_agents_md_check_exit_codes(tmp_path):
    """Exit numbers are read from the prose, then checked against the CLI."""
    text = _text()
    clean, warns, errors = (
        int(n) for n in re.search(
            r'`kenforma check` exits (\d+) when the file is clean, '
            r'(\d+) when it only warns, and (\d+) when the file is missing',
            text,
        ).groups()
    )
    # Pinned to today's CLI. Sketch errors exit 2.
    sketch_exit = int(re.search(
        r'A sketch error \(such as over-constraint\) is reported under the sketch\. '
        r'The exit code is (\d+); '
        r'treat any reported sketch error as a failure',
        text,
    ).group(1))
    run_fail = int(re.search(
        r'`kenforma run` exits (\d+) when the file does not build',
        text,
    ).group(1))
    drawn, draw_err, draw_bad = (
        int(n) for n in re.search(
            r'`kenforma draw` exits (\d+) when the file was written complete, '
            r'(\d+) on an error or when an annotation was skipped '
            r'\(stdout then says `Wrote <path> \(incomplete\)`\), '
            r'and (\d+) on a bad flag',
            text,
        ).groups()
    )
    assert _cli('check', 'examples/first_hour.kenforma').returncode == clean
    assert _cli('check', 'examples/cut_plate.kenforma').returncode == clean
    assert warns == 1
    assert _cli('check', 'examples/does-not-exist.kenforma').returncode == errors
    over = tmp_path / 'over.kenforma'
    over.write_text(
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, inch\n'
        'part = Part(name="bad", units=UnitSystem("inch", "degree"), '
        'material=Material.aluminum())\n'
        '@part.sketch(part.XY_plane)\n'
        'def bad(sk):\n'
        '    a = sk.point(0.0 * inch, 0.0 * inch, name="A")\n'
        '    b = sk.point(2.0 * inch, 0.0 * inch, name="B")\n'
        '    sk.line(a, b, name="ab")\n'
        '    sk.constrain(sk.fixed_point(a), sk.fixed_point(b), '
        'sk.coincident(a, b))\n'
        '    return sk\n'
        'bad()\n',
        encoding='utf-8',
    )
    assert _cli('check', str(over)).returncode == sketch_exit
    js = _cli('check', '--json', str(over))
    assert js.returncode == sketch_exit
    assert 'RED' in js.stdout
    assert 'Sketch may be overconstrained' in js.stdout
    assert re.search(
        r'`kenforma check --json` shows `"errors": \[.*overconstrained.*\]` '
        r'on an overconstrained sketch \(health RED\)',
        text,
    )
    assert _cli('run', str(tmp_path / 'missing.kenforma')).returncode == run_fail
    sheet = tmp_path / 'sheet.kendraw'
    sheet.write_text(
        'from kenforma.drawing import Drawing, Sheet, DrawingMetadata\n'
        'd = Drawing(\n'
        "    sheet=Sheet.A(scale='1:1'),\n"
        "    metadata=DrawingMetadata(title='Blank sheet'),\n"
        ')\n',
        encoding='utf-8',
    )
    ok = _cli(
        'draw', str(sheet), '--backend', 'svg',
        '--out', str(tmp_path / 'sheet.svg'),
    )
    assert ok.returncode == drawn, ok.stderr
    assert _cli('draw', str(tmp_path / 'missing.kendraw')).returncode == draw_err
    assert _cli('draw', '--not-a-real-flag').returncode == draw_bad


def test_agents_md_no_files_is_not_a_clean_check(tmp_path):
    """No files found means nothing was checked; check exits 2."""
    text = _text()
    assert 'Pass the `.kenforma` path' in text
    assert 'no .kenforma files found' in text
    assert 'nothing was checked and the exit code is 2' in text
    follow = re.search(r'^## Known follow-ups\n(.*)\Z', text, re.M | re.S)
    assert follow is not None
    assert 'CLI owner is changing that exit' not in follow.group(1)
    proc = _cli('check', str(tmp_path))
    assert proc.returncode == 2
    assert 'no .kenforma files found' in proc.stderr
    assert 'nothing was checked' in proc.stderr


def test_agents_md_names_every_public_part_method():
    """Every public Part method is one whole backticked list token.

    The match is the public-method list only. Each comma-separated
    token is exactly `` `name` ``, so ``sweep`` is not satisfied by
    ``cut_sweep`` and a later ``sweep`` outside the list does not count.
    """
    from kenforma.part import _PUBLIC_PART_METHODS
    text = _text()
    section = re.search(
        r'Public Part methods that register a feature: ([^.]+)\.',
        text,
    )
    assert section, 'AGENTS.md lost the public Part method list'
    tokens = []
    for piece in section.group(1).split(','):
        match = re.fullmatch(r'`([A-Za-z0-9_]+)`', piece.strip())
        assert match, piece
        tokens.append(match.group(1))
    missing = sorted(name for name in _PUBLIC_PART_METHODS if name not in tokens)
    assert missing == []


_PRINTS_RE = re.compile(
    r'`kenforma ([^`]+)` prints (`[^`]+`(?: and `[^`]+`)*)',
)


def test_agents_md_command_output():
    """Each ``prints`` claim in the guide is a substring of that command."""
    claims = _PRINTS_RE.findall(_text())
    assert len(claims) >= 5, claims
    for args, printed in claims:
        expected = re.findall(r'`([^`]+)`', printed)
        assert expected, printed
        proc = _cli(*shlex.split(args))
        blob = proc.stdout + proc.stderr
        for bit in expected:
            assert bit in blob, (args, bit, blob[-800:])


# Audited from kenforma/runner.py, kenforma/drawing/_runner.py, and
# kenforma/collab/_pull.py (pull is registered from runner.main).
# check, run, and tour do not write the part and do not use the network.
# pull --status fetches nothing. --no-recursive, --timeout, --backend,
# --out, and --strict do not add a write or a network call beyond the
# command they modify.
AUDITED_SIDE_EFFECTS = frozenset({
    'kenforma autodim --init-rubric',
    'kenforma draw',
    'kenforma draw --no-update-pins',
    'kenforma draw --compile',
    'kenforma draw --commit',
    'kenforma pull',
    'kenforma pull --update',
    'kenforma pull --record-geometry',
    'kenforma pull --rerecord',
    'kenforma pull --purge-controlled',
    'kenforma pull --yes',
    'kenforma cache',
})
_SIDE_RE = re.compile(r'^## Side effects\n(.*?)(?=^## )', re.M | re.S)


def test_agents_md_side_effects():
    """The Side effects bullets are the audited set, and each flag is real."""
    text = _text()
    section = _SIDE_RE.search(text)
    assert section, 'AGENTS.md lost "## Side effects"'
    assert text.find('## Side effects') < text.find('```bash')
    entries = re.findall(r'^- `([^`]+)`', section.group(1), re.M)
    assert set(entries) == AUDITED_SIDE_EFFECTS
    assert len(entries) == len(set(entries))
    for entry in entries:
        parts = entry.split()
        assert parts[0] == 'kenforma', entry
        command = parts[1]
        help_out = _cli(command, '--help')
        assert help_out.returncode == 0, (entry, help_out.stderr)
        for flag in parts[2:]:
            assert flag.startswith('-'), entry
            assert flag in help_out.stdout, (entry, flag)


_INSTALL_TIMEOUT_S = 600


def _first_five_lines() -> list[str]:
    match = re.search(
        r'^## First five minutes\n+```text\n(.*?)```',
        _text(),
        re.M | re.S,
    )
    assert match, 'AGENTS.md lost the First five minutes text fence'
    return [line for line in match.group(1).splitlines() if line.strip()]


def _bash(script: str, *, cwd: Path, env: dict, timeout: int, label: str):
    try:
        proc = subprocess.run(
            ['bash', '-c', script],
            cwd=cwd,
            env=env,
            timeout=timeout,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ''
        if isinstance(out, bytes):
            out = out.decode('utf-8', 'replace')
        pytest.fail(f'{label} timed out after {timeout}s\n{out}')
    if proc.returncode != 0:
        pytest.fail(f'{label} exited {proc.returncode}\n{proc.stdout[-4000:]}')
    return proc


@pytest.mark.fresh_install
def test_agents_md_install_lines(tmp_path):
    """Run the doc's install fence in a fresh venv. No PATH shim.

    ``git clone`` and ``cd kenforma`` are the fresh-clone steps; this
    checkout is that tree. The venv is created in ``tmp_path``. The pip
    line runs with its cwd at the repo. The ``kenforma`` lines run from
    a staged copy so a draw cannot rewrite the workspace, and ``PATH``
    puts that venv's ``kenforma`` first.
    """
    lines = _first_five_lines()
    assert lines == [
        'git clone https://github.com/Kenforma-foundation/kenforma',
        'cd kenforma',
        "python3 -m venv .venv && . .venv/bin/activate",
        "python -m pip install -e '.[dev]'",
        'kenforma check examples/first_hour.kenforma',
        'kenforma run examples/first_hour.kenforma',
        'kenforma draw docs/first-hour/first_hour.kendraw --list-faces',
    ]
    venv_line, pip_line, *commands = lines[2:]
    env = os.environ.copy()
    bindir = str(Path(sys.executable).parent)
    env['PATH'] = bindir + os.pathsep + env.get('PATH', '')
    env.pop('PYTHONPATH', None)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env['MPLBACKEND'] = 'Agg'
    _bash(
        'set -euo pipefail\n'
        f'{venv_line}\n'
        f'cd {shlex.quote(str(ROOT))}\n'
        f'{pip_line}\n',
        cwd=tmp_path,
        env=env,
        timeout=_INSTALL_TIMEOUT_S,
        label='AGENTS.md install lines',
    )
    script = tmp_path / '.venv' / 'bin' / 'kenforma'
    body = script.read_text(encoding='utf-8')
    assert 'sys.argv = ["kenforma"' not in body
    assert 'kenforma.runner' in body
    stage = tmp_path / 'stage'
    stage.mkdir()
    _stage(stage)
    venv_bin = str(tmp_path / '.venv' / 'bin')
    run_env = env.copy()
    run_env['PATH'] = venv_bin + os.pathsep + env.get('PATH', '')
    run_env['VIRTUAL_ENV'] = str(tmp_path / '.venv')
    ran = _bash(
        'set -euo pipefail\n' + '\n'.join(commands) + '\n',
        cwd=stage,
        env=run_env,
        timeout=_COMMAND_TIMEOUT_S,
        label='AGENTS.md installed kenforma',
    )
    assert '5 features' in ran.stdout
    assert 'Features:' in ran.stdout
    assert 'named faces' in ran.stdout
