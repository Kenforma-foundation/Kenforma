"""
CI / laptop smoke for the headless VisIt Exodus loop.

``scripts/visit_exodus_smoke.py`` is the product check: open an
Exodus, Pseudocolor a known field, SaveWindow a PNG. This file
keeps that script from rotting when VisIt is absent, and runs
it for real when VisIt is on PATH *and* a laptop-generated
Exodus exists.

There is no committed tiny synthetic Exodus in ``tests/`` —
do not add one. Generate a real file on aduggleby from the
lifting-eye or pipe Path A decks (see laptop commands in
``docs/fem-visit-smoke-2026-09-20.md``), then re-run.

Owned by the FEM seat. Pure Python; no marker. Skip-with-reason
when ``visit`` / ``visit-cli`` is missing or no Exodus artifact
is present. DualBrep / CADFS stay parked.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / 'scripts' / 'visit_exodus_smoke.py'
NOTE = REPO / 'docs' / 'fem-visit-smoke-2026-09-20.md'
GITIGNORE = REPO / '.gitignore'

# Laptop-generated products. None of these are committed.
# Prefer Path A (smaller shell mesh) then the lifting eye.
CANDIDATE_EXODUS = (
    REPO / 'fem' / 'pipe_expansion_loop' / 'path_a_shell_linear_static.e',
    REPO / 'fem' / 'lifting_eye' / 'lifting_eye_linear_static.e',
    REPO / 'fem' / 'pipe_expansion_loop' / 'path_b_solid_thermal.e',
)

GENERATE_HINT = (
    'no Exodus artifact; generate on the laptop with '
    'fem/README.md Path A or lifting-eye solve, then '
    'python scripts/visit_exodus_smoke.py --exodus '
    'fem/pipe_expansion_loop/path_a_shell_linear_static.e '
    '--var vonmises_stress --out-png /tmp/path_a_vonmises.png'
)

PNG_MAGIC = b'\x89PNG\r\n\x1a\n'

sys.path.insert(0, str(REPO / 'scripts'))
import visit_exodus_smoke as ves  # noqa: E402


def _visit_bin():
    return ves.resolve_visit_bin()


def _first_exodus():
    for path in CANDIDATE_EXODUS:
        if path.is_file():
            return path
    return None


def _write_fake_visit(path: Path, *, open_ok=True, plot_ok=True, save_ok=True):
    """Minimal VisIt CLI stand-in: exec the session script with stubs."""
    path.write_text(
        '#!/usr/bin/env python3\n'
        'import os\n'
        'import sys\n'
        f'OPEN_OK = {open_ok!r}\n'
        f'PLOT_OK = {plot_ok!r}\n'
        f'SAVE_OK = {save_ok!r}\n'
        'args = sys.argv[1:]\n'
        'script = args[args.index("-s") + 1] if "-s" in args else None\n'
        'if script is None:\n'
        '    sys.exit(9)\n'
        '\n'
        'def OpenDatabase(exodus):\n'
        '    return bool(OPEN_OK and os.path.isfile(exodus))\n'
        '\n'
        'def AddPlot(kind, var):\n'
        '    return bool(PLOT_OK and kind == "Pseudocolor" and var)\n'
        '\n'
        'def DrawPlots():\n'
        '    return True\n'
        '\n'
        'class _SWA:\n'
        '    PNG = "PNG"\n'
        '    def __init__(self):\n'
        '        self.format = None\n'
        '        self.fileName = "visit"\n'
        '        self.family = 0\n'
        '        self.outputToCurrentDirectory = 1\n'
        '        self.outputDirectory = "."\n'
        '        self.screenCapture = 0\n'
        '        self.width = 0\n'
        '        self.height = 0\n'
        '\n'
        'def SaveWindowAttributes():\n'
        '    return _SWA()\n'
        '\n'
        '_swa = None\n'
        'def SetSaveWindowAttributes(s):\n'
        '    global _swa\n'
        '    _swa = s\n'
        '\n'
        'def SaveWindow():\n'
        '    if not SAVE_OK:\n'
        '        return ""\n'
        '    directory = (_swa.outputDirectory if _swa is not None\n'
        '                 and not _swa.outputToCurrentDirectory else ".")\n'
        '    name = _swa.fileName if _swa is not None else "visit"\n'
        '    dest = os.path.join(directory, name)\n'
        '    if not dest.endswith(".png"):\n'
        '        dest = dest + ".png"\n'
        '    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)\n'
        '    with open(dest, "wb") as handle:\n'
        '        handle.write(b"\\x89PNG\\r\\n\\x1a\\n" + b"\\x00" * 2048)\n'
        '    return dest\n'
        '\n'
        'ns = {\n'
        '    "OpenDatabase": OpenDatabase,\n'
        '    "AddPlot": AddPlot,\n'
        '    "DrawPlots": DrawPlots,\n'
        '    "SaveWindowAttributes": SaveWindowAttributes,\n'
        '    "SetSaveWindowAttributes": SetSaveWindowAttributes,\n'
        '    "SaveWindow": SaveWindow,\n'
        '}\n'
        'exec(open(script, encoding="utf-8").read(), ns)\n',
        encoding='utf-8',
    )
    path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def test_script_and_note_exist():
    assert SCRIPT.is_file()
    assert NOTE.is_file()
    text = SCRIPT.read_text(encoding='utf-8')
    for needle in (
        'visit -cli -nowin -s',
        'visit-cli',
        'OpenDatabase',
        'AddPlot',
        'Pseudocolor',
        'DrawPlots',
        'SaveWindowAttributes',
        'conda env',
        'visit',
        'aduggleby',
        '--exodus',
        '--var',
        '--out-png',
        '--visit-bin',
    ):
        assert needle in text, f'script missing {needle!r}'


def test_note_documents_the_loop_and_later_cfd():
    text = NOTE.read_text(encoding='utf-8')
    for needle in (
        'MOOSE',
        'Exodus',
        'VisIt',
        'OpenFOAM',
        'NEK5000',
        'headless',
        'visit -cli -nowin -s',
        'conda env',
        'visit',
        'aduggleby',
        'path_a_shell_linear_static',
        'lifting_eye_linear_static',
        'scripts/visit_exodus_smoke.py',
        'DualBrep',
        'STATUS.md',
        'vonmises_stress',
    ):
        assert needle in text, f'note missing {needle!r}'
    assert 'do not edit' in text.lower() or 'Do not edit' in text


def test_no_committed_tiny_exodus_in_tests():
    """A synthetic .e would rot against real MOOSE output. Skip instead."""
    assert not list((REPO / 'tests').rglob('*.e'))
    assert not list((REPO / 'tests').rglob('*.exo'))


def test_gitignore_keeps_fem_exodus_out_of_git():
    text = GITIGNORE.read_text(encoding='utf-8')
    assert 'fem/**/*.e' in text


def test_help_exits_zero():
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), '--help'],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0
    assert '--exodus' in proc.stdout
    assert '--var' in proc.stdout
    assert '--out-png' in proc.stdout


def test_missing_exodus_exits_nonzero(tmp_path):
    missing = tmp_path / 'no_such.e'
    out = tmp_path / 'out.png'
    proc = subprocess.run(
        [
            sys.executable, str(SCRIPT),
            '--exodus', str(missing),
            '--var', 'vonmises_stress',
            '--out-png', str(out),
        ],
        capture_output=True, text=True,
    )
    assert proc.returncode != 0
    assert not out.is_file()


def test_kenforma_visit_pin_is_used_when_executable(tmp_path, monkeypatch):
    visit = tmp_path / 'visit'
    visit.write_text('#!/bin/sh\n', encoding='utf-8')
    visit.chmod(0o755)
    monkeypatch.setenv('KENFORMA_VISIT', str(visit))

    def which(name):
        raise AssertionError(f'PATH lookup should not run for {name}')

    monkeypatch.setattr(ves.shutil, 'which', which)
    assert ves.resolve_visit_bin() == visit


def test_kenforma_visit_bad_pin_falls_back_to_which_visit(tmp_path, monkeypatch):
    fallback = tmp_path / 'visit'
    fallback.write_text('#!/bin/sh\n', encoding='utf-8')
    fallback.chmod(0o755)
    monkeypatch.setenv('KENFORMA_VISIT', str(tmp_path / 'missing-visit'))

    def which(name):
        if name == 'visit':
            return str(fallback)
        return None

    monkeypatch.setattr(ves.shutil, 'which', which)
    assert ves.resolve_visit_bin() == fallback


def test_kenforma_visit_unset_uses_which_visit(tmp_path, monkeypatch):
    monkeypatch.delenv('KENFORMA_VISIT', raising=False)
    fallback = tmp_path / 'visit'
    fallback.write_text('#!/bin/sh\n', encoding='utf-8')
    fallback.chmod(0o755)

    def which(name):
        if name == 'visit':
            return str(fallback)
        return None

    monkeypatch.setattr(ves.shutil, 'which', which)
    assert ves.resolve_visit_bin() == fallback


def test_kenforma_visit_unusable_pin_does_not_raise(monkeypatch):
    monkeypatch.setenv('KENFORMA_VISIT', '/no/such/kenforma-visit')

    def which(name):
        raise OSError(f'which failed for {name}')

    monkeypatch.setattr(ves.shutil, 'which', which)
    assert ves.resolve_visit_bin() is None


def test_visit_argv_matches_the_documented_invocation(tmp_path):
    session = tmp_path / 's.py'
    visit = tmp_path / 'visit'
    visit_cli = tmp_path / 'visit-cli'
    assert ves.visit_argv(visit, session) == [
        str(visit), '-cli', '-nowin', '-s', str(session),
    ]
    assert ves.visit_argv(visit_cli, session) == [
        str(visit_cli), '-nowin', '-s', str(session),
    ]


def test_session_script_drives_the_visit_loop(tmp_path):
    exodus = tmp_path / 'case.e'
    out = tmp_path / 'plot.png'
    body = ves.render_session_script(exodus, 'vonmises_stress', out)
    for needle in (
        'OpenDatabase',
        'AddPlot',
        'Pseudocolor',
        'vonmises_stress',
        'DrawPlots',
        'SaveWindowAttributes',
        'SaveWindow',
    ):
        assert needle in body


def test_fake_visit_writes_a_real_png(tmp_path):
    """Wrapper + session script, without a real VisIt install."""
    visit = tmp_path / 'visit'
    _write_fake_visit(visit)
    exodus = tmp_path / 'case.e'
    exodus.write_bytes(b'not a real exodus; the stub only checks existence\n')
    out = tmp_path / 'plot.png'
    code = ves.main([
        '--exodus', str(exodus),
        '--var', 'vonmises_stress',
        '--out-png', str(out),
        '--visit-bin', str(visit),
    ])
    assert code == 0
    assert out.is_file()
    assert out.stat().st_size > 1024
    assert out.read_bytes()[:8] == PNG_MAGIC


@pytest.mark.parametrize('kwargs, expect', [
    ({'open_ok': False}, 2),
    ({'plot_ok': False}, 3),
    ({'save_ok': False}, 5),
])
def test_fake_visit_failures_are_nonzero(tmp_path, kwargs, expect):
    visit = tmp_path / 'visit'
    _write_fake_visit(visit, **kwargs)
    exodus = tmp_path / 'case.e'
    exodus.write_bytes(b'x\n')
    out = tmp_path / 'plot.png'
    code = ves.main([
        '--exodus', str(exodus),
        '--var', 'vonmises_stress',
        '--out-png', str(out),
        '--visit-bin', str(visit),
    ])
    assert code == expect
    assert not out.is_file() or not ves.is_png(out)


def test_live_visit_exodus_png_or_skip(tmp_path):
    """The real loop. Skip is the hosted-CI result; laptop runs it."""
    if _visit_bin() is None:
        pytest.skip(
            'visit / visit-cli not on PATH; activate conda env '
            "'visit' on aduggleby"
        )
    exodus = _first_exodus()
    if exodus is None:
        pytest.skip(GENERATE_HINT)
    out = tmp_path / (exodus.stem + '_vonmises.png')
    proc = subprocess.run(
        [
            sys.executable, str(SCRIPT),
            '--exodus', str(exodus),
            '--var', 'vonmises_stress',
            '--out-png', str(out),
        ],
        capture_output=True, text=True,
        env=os.environ.copy(),
    )
    assert proc.returncode == 0, proc.stderr
    assert out.is_file()
    assert out.stat().st_size > 1024
    assert out.read_bytes()[:8] == PNG_MAGIC
