"""
tests/test_ui_app_launch_harness.py
===================================
Plain-tier pins for the ``KenformaApplication`` launch subprocess.

``tests/test_ui_app.py::TestTheLaunchPath`` is display-marked and
constructs the real application. This file does not: it pins the
child environment and the ``LAUNCH_OK`` handshake so #3481 cannot
regress on a machine with no Qt.

The flake after #3478: hardware.yml's serial step now unsets
``DISPLAY``, but the child still printed ``LAUNCH_OK`` into a
block-buffered pipe and then hit PyQt sip teardown. A SIGSEGV there
left stdout empty (``assert 'LAUNCH_OK' in ''``) under laptop
hw-full load. The harness now unbuffers the child, flushes the
marker, ``os._exit``s, and drops a leaked session display when the
inherited QPA is offscreen.

Nothing here is skipped or xfailed.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from ._app_launch import (
    NO_GL_QPA_PLATFORMS,
    inherited_qpa,
    launch_child_env,
    parent_pythonpath,
)


REPO = Path(__file__).resolve().parent.parent
LAUNCH_TEST = Path(__file__).resolve().parent / 'test_ui_app.py'


def _launch_source() -> str:
    return LAUNCH_TEST.read_text(encoding='utf-8')


def test_no_gl_qpa_names_match_the_product_frozenset():
    """Local copy must stay aligned with kenforma.ui.gl.

    Importing that module pulls Qt. Read the assignment as text so
    the plain tier can pin the names without PyQt6.
    """
    gl_init = (REPO / 'kenforma' / 'ui' / 'gl' / '__init__.py').read_text(
        encoding='utf-8')
    start = gl_init.index('_PLATFORMS_WITHOUT_OPENGL_WIDGET = frozenset({')
    block = gl_init[start:gl_init.index('})', start)]
    names = set(re.findall(r"'([a-z]+)'", block))
    assert names == set(NO_GL_QPA_PLATFORMS)


def test_launch_child_env_does_not_mutate_the_parent():
    parent = {'DISPLAY': ':1', 'QT_QPA_PLATFORM': 'offscreen'}
    launch_child_env(parent, home='/h', pythonpath='/p')
    assert parent == {'DISPLAY': ':1', 'QT_QPA_PLATFORM': 'offscreen'}


def test_offscreen_child_drops_the_session_display():
    """#3478 mix: offscreen QPA plus gdm :1. The child must not inherit it."""
    env = launch_child_env(
        {
            'DISPLAY': ':1',
            'XAUTHORITY': '/run/user/1000/gdm/Xauthority',
            'QT_QPA_PLATFORM': 'offscreen',
            'HOME': '/old-home',
            'XDG_DATA_HOME': '/old-xdg',
            'KEEP': 'yes',
        },
        home='/tmp/launch-home',
        pythonpath='/tmp/py',
    )
    assert 'DISPLAY' not in env
    assert 'XAUTHORITY' not in env
    assert env['HOME'] == '/tmp/launch-home'
    assert env['PYTHONPATH'] == '/tmp/py'
    assert env['PYTHONUNBUFFERED'] == '1'
    assert 'XDG_DATA_HOME' not in env
    assert env['KEEP'] == 'yes'


def test_minimal_vnc_and_linuxfb_also_drop_display():
    for plat in sorted(NO_GL_QPA_PLATFORMS - {'offscreen'}):
        env = launch_child_env(
            {'DISPLAY': ':1', 'XAUTHORITY': '/auth', 'QT_QPA_PLATFORM': plat},
            home='/h',
            pythonpath='/p',
        )
        assert 'DISPLAY' not in env, plat
        assert 'XAUTHORITY' not in env, plat


def test_xcb_child_keeps_the_session_display():
    """xvfb / session display proofs need :1 (or the xvfb display)."""
    env = launch_child_env(
        {
            'DISPLAY': ':1',
            'XAUTHORITY': '/auth',
            'QT_QPA_PLATFORM': 'xcb',
        },
        home='/h',
        pythonpath='/p',
    )
    assert env['DISPLAY'] == ':1'
    assert env['XAUTHORITY'] == '/auth'
    assert env['PYTHONUNBUFFERED'] == '1'


def test_unset_qpa_keeps_display():
    env = launch_child_env(
        {'DISPLAY': ':99'},
        home='/h',
        pythonpath='/p',
    )
    assert env['DISPLAY'] == ':99'
    assert inherited_qpa(env) == ''


def test_parent_pythonpath_keeps_only_directories(tmp_path):
    missing = tmp_path / 'nope'
    present = tmp_path / 'yes'
    present.mkdir()
    joined = parent_pythonpath(['', str(present), str(missing)])
    assert joined == str(present)


def test_launch_script_flushes_and_exits_without_qt_teardown():
    source = _launch_source()
    assert 'print("LAUNCH_OK", flush=True)' in source
    assert '_os._exit(0)' in source
    assert "sys.executable, '-u', '-c', script" in source
    assert 'launch_child_env(' in source


def test_launching_twice_is_not_skipped_or_xfailed():
    """#3481: do not skip or xfail this node."""
    source = _launch_source()
    start = source.index('def test_launching_twice_is_safe')
    block = source[start:source.index('\n    def ', start + 1)]
    assert 'xfail' not in block
    assert 'skip(' not in block
    assert 'pytest.mark.skip' not in block
    assert "assert 'LAUNCH_OK' in first.stdout" not in block


def test_flushed_launch_ok_survives_os_exit():
    """The #3481 handshake: flush, then skip interpreter finalization."""
    script = 'print("LAUNCH_OK", flush=True)\nimport os\nos._exit(0)\n'
    result = subprocess.run(
        [sys.executable, '-u', '-c', script],
        capture_output=True, text=True, timeout=15,
    )
    assert 'LAUNCH_OK' in result.stdout, result.stderr
    assert result.returncode == 0


def test_python_dash_u_writes_launch_ok_before_os_exit():
    """``-u`` is the fixture's belt: an unflushed print still lands."""
    script = 'print("LAUNCH_OK")\nimport os\nos._exit(0)\n'
    result = subprocess.run(
        [sys.executable, '-u', '-c', script],
        capture_output=True, text=True, timeout=15,
    )
    assert 'LAUNCH_OK' in result.stdout, result.stderr
    assert result.returncode == 0


def test_unbuffered_env_writes_launch_ok_before_os_exit():
    script = 'print("LAUNCH_OK")\nimport os\nos._exit(0)\n'
    env = dict(os.environ)
    env['PYTHONUNBUFFERED'] = '1'
    result = subprocess.run(
        [sys.executable, '-c', script],
        capture_output=True, text=True, timeout=15, env=env,
    )
    assert 'LAUNCH_OK' in result.stdout, result.stderr
    assert result.returncode == 0
