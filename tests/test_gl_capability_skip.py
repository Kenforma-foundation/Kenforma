"""
tests/test_gl_capability_skip.py
================================
Missing PyOpenGL takes the existing llvmpipe capability skip.

PyOpenGL is in setup.py's ``ui`` extra, not ``dev``. In an env without
it, ``tests/test_transparent_slab.py`` failed instead of skipping: its
child imported ``OpenGL.GL`` / ``OpenGL.EGL`` outside the
``_NoLlvmPipe`` mapping, so the child exited 1, not 2. Twelve mocked-GL
tests in ``tests/test_shade_attribution.py`` and
``tests/test_frame_profile_verdict.py::test_sustained_verdict_uses_the_real_viewport_api``
failed the same way, on ``import OpenGL.GL`` or on patching a
``kenforma.ui.gl.viewport`` name that only exists when PyOpenGL
imports. The 22 llvmpipe-child tests in
``tests/test_gl_section_display.py`` failed like the slab test, at nine
import sites. ``tests/test_gl_camera_basis.py`` already had the guard;
the four files now use its wording, ``PyOpenGL/EGL unavailable: ...``.

This is the skip those tests already take when the renderer is not
llvmpipe (Andrew's laptop). Where PyOpenGL imports, nothing here
changes what they run.

The shim is an ``OpenGL`` package on ``PYTHONPATH`` whose import
raises, so it hides PyOpenGL where it is installed and changes nothing
where it is not. The mocked-GL child is a nested pytest: it must not
inherit ``KENFORMA_GPU_EDGE_RUN`` or C2's sessionfinish treats a live
occ shard publish as a vacuous ``-k`` run (hw full 37047806579).
Only the imports are guarded:
``test_only_the_pyopengl_imports_are_guarded`` fails if a guard grows
to cover anything else, and an assertion in either child still fails
the parent. The section-display child is checked through one kind,
``edge``; the guard count pins the other eight sites.

Unmarked: plain tier. Reads only ``tests/``. Owned by the QA seat.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree

import pytest

from tests import test_gl_section_display as section
from tests import test_transparent_slab as slab
from tests.gpu_edge_numbering_support import (
    RUN_ENV,
    drop_inherited_run_env,
    stats_dir,
)

REPO = Path(__file__).resolve().parents[1]
REASON = 'PyOpenGL/EGL unavailable'

#: File -> number of ``try`` blocks that map a PyOpenGL import failure
#: to the capability skip.
GUARDED = {
    'test_transparent_slab.py': 2,
    'test_shade_attribution.py': 1,
    'test_frame_profile_verdict.py': 1,
    'test_gl_section_display.py': 9,
}

#: One test per guarded path: ``_ready``, a patched viewport name, and
#: the frame script's sustained drive.
MOCKED_GL_TESTS = (
    'tests/test_shade_attribution.py::TestSwaplessSustainedDrive'
    '::test_negative_n_is_rejected_before_the_context',
    'tests/test_shade_attribution.py::TestDroppedFramesDoNotLeakQueries'
    '::test_no_open_slot_allocates_nothing',
    'tests/test_frame_profile_verdict.py'
    '::test_sustained_verdict_uses_the_real_viewport_api',
)


def _hide_pyopengl(tmp_path: Path) -> Path:
    """A directory whose ``OpenGL`` package cannot be imported."""
    package = tmp_path / 'no_pyopengl' / 'OpenGL'
    package.mkdir(parents=True)
    (package / '__init__.py').write_text(
        'raise ModuleNotFoundError(\n'
        '    "No module named \'OpenGL\' (hidden by '
        'tests/test_gl_capability_skip.py)", name="OpenGL")\n',
        encoding='utf-8',
    )
    return package.parent


def _env(shim: Path) -> dict:
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith('PYTEST_')
    }
    drop_inherited_run_env(env)
    env['PYTHONPATH'] = os.pathsep.join(
        [str(REPO), str(shim), env.get('PYTHONPATH', '')])
    return env


def _hidden_child(tmp_path: Path, argv: list[str], tag: str) -> dict:
    """Run an llvmpipe child with PyOpenGL hidden; return its skip line."""
    env = _env(_hide_pyopengl(tmp_path))
    env.update(slab._LLVMPIPE_ENV)
    proc = subprocess.run(
        [sys.executable, *argv],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 2, proc.stderr or proc.stdout
    lines = [
        line for line in proc.stdout.splitlines() if line.startswith(tag)
    ]
    assert len(lines) == 1, proc.stdout
    return json.loads(lines[0][len(tag):])


def test_the_slab_child_exits_2_with_the_pyopengl_reason(tmp_path):
    payload = _hidden_child(
        tmp_path, ['-m', 'tests.test_transparent_slab', 'slab'], 'SLAB_JSON ')
    assert payload['status'] == 'skip', payload
    assert payload['reason'].startswith(REASON + ': '), payload


def test_the_section_display_child_exits_2_with_the_pyopengl_reason(
        tmp_path):
    payload = _hidden_child(
        tmp_path, [str(REPO / 'tests' / 'test_gl_section_display.py'), 'edge'],
        'SECTION_JSON ')
    assert payload['status'] == 'skip', payload
    assert payload['reason'].startswith(REASON + ': '), payload


def test_the_slab_parent_maps_it_to_a_skip(tmp_path, monkeypatch):
    monkeypatch.setenv('PYTHONPATH', str(_hide_pyopengl(tmp_path)))
    monkeypatch.setattr(slab, '_CHILD_CACHE', {})
    with pytest.raises(pytest.skip.Exception, match=REASON):
        slab._run_child('slab')


def test_the_section_display_parent_maps_it_to_a_skip(tmp_path, monkeypatch):
    monkeypatch.setenv('PYTHONPATH', str(_hide_pyopengl(tmp_path)))
    monkeypatch.setattr(section, '_CHILD_CACHE', {})
    with pytest.raises(pytest.skip.Exception, match=REASON):
        section._run_child('edge')


def test_the_mocked_gl_tests_skip_rather_than_fail(tmp_path, monkeypatch):
    """Hidden PyOpenGL skips; a live gpu-edge publish must not fail us.

    Hardware full 37047806579: the three tests skipped, then the child
    sessionfinish saw a 3-bin occ publish on the inherited
    ``KENFORMA_GPU_EDGE_RUN`` and exited 1 (``assert 1 == 0``).
    """
    import shutil

    run_key = f'mocked-gl-{os.getpid()}'
    monkeypatch.setenv(RUN_ENV, run_key)
    parent_dir = stats_dir()
    (parent_dir / 'start_key.json').write_text(
        json.dumps({'0': {}}), encoding='utf-8')
    report = tmp_path / 'report.xml'
    try:
        proc = subprocess.run(
            [sys.executable, '-m', 'pytest', '-q', '--tb=short',
             '-p', 'no:cacheprovider', '-p', 'no:randomly',
             f'--junitxml={report}', *MOCKED_GL_TESTS],
            cwd=str(REPO),
            env=_env(_hide_pyopengl(tmp_path)),
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        out = proc.stdout + '\n' + proc.stderr
        assert proc.returncode == 0, out
        assert 'partial shard publish' not in out, out
        cases = ElementTree.parse(report).getroot().iter('testcase')
        outcomes = {}
        for case in cases:
            skipped = case.find('skipped')
            outcomes[case.get('name')] = (
                None if skipped is None else skipped.get('message', ''))
        assert len(outcomes) == len(MOCKED_GL_TESTS), (outcomes, out)
        for name, message in outcomes.items():
            assert message is not None, (name, out)
            assert REASON in message, (name, message)
        assert parent_dir.exists(), out
        assert json.loads(
            (parent_dir / 'start_key.json').read_text(encoding='utf-8')
        ) == {'0': {}}
    finally:
        shutil.rmtree(parent_dir, ignore_errors=True)


#: (module, child kind, the child function that kind runs)
CHILDREN = {
    'slab': (slab, 'slab', '_child_slab'),
    'section': (section, 'edge', '_child_edge'),
}


@pytest.mark.parametrize('which', sorted(CHILDREN))
def test_an_assertion_in_the_child_is_not_a_skip(which, monkeypatch):
    module, kind, child = CHILDREN[which]

    def broken():
        raise AssertionError('plate hidden')

    monkeypatch.setattr(module, child, broken)
    with pytest.raises(AssertionError, match='plate hidden'):
        module._child_main(kind)


@pytest.mark.parametrize('which', sorted(CHILDREN))
def test_a_child_that_exits_1_fails_the_parent(which, monkeypatch):
    module, kind, _child = CHILDREN[which]

    def run(*_args, **_kwargs):
        return subprocess.CompletedProcess(
            _args, 1, stdout='', stderr='AssertionError: plate hidden')

    monkeypatch.setattr(module, 'subprocess', SimpleNamespace(run=run))
    monkeypatch.setattr(module, '_CHILD_CACHE', {})
    # pytest.raises would let a Skipped through, and this test would
    # skip instead of failing.
    try:
        module._run_child(kind)
    except pytest.skip.Exception as exc:
        pytest.fail(f'exit 1 was mapped to a skip: {exc}')
    except AssertionError as exc:
        assert 'plate hidden' in str(exc)
    else:
        pytest.fail('exit 1 did not fail the parent')


def _guards(path: Path) -> list[ast.Try]:
    """``try`` blocks whose handler mentions the PyOpenGL reason."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        for handler in node.handlers:
            texts = [
                sub.value for sub in ast.walk(handler)
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str)
            ]
            if any(text.startswith(REASON) for text in texts):
                found.append(node)
                break
    return found


@pytest.mark.parametrize('name', sorted(GUARDED))
def test_only_the_pyopengl_imports_are_guarded(name):
    guards = _guards(REPO / 'tests' / name)
    assert len(guards) == GUARDED[name], (name, len(guards))
    for guard in guards:
        assert guard.body, name
        for stmt in guard.body:
            assert isinstance(stmt, ast.Import | ast.ImportFrom), (
                name, guard.lineno, ast.dump(stmt)[:120])
            modules = (
                [alias.name for alias in stmt.names]
                if isinstance(stmt, ast.Import) else [stmt.module or ''])
            assert all(
                module == 'OpenGL' or module.startswith('OpenGL.')
                for module in modules), (name, guard.lineno, modules)
        assert len(guard.handlers) == 1, (name, guard.lineno)
        assert not guard.orelse and not guard.finalbody, (name, guard.lineno)
