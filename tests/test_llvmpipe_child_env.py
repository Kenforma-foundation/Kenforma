"""The llvmpipe child's env gets Mesa's vendor file only when it exists."""

from __future__ import annotations

import os
import subprocess
from types import SimpleNamespace

import pytest

from tests import llvmpipe_child
from tests import test_gl_camera_basis as basis
from tests import test_gl_section_display as section
from tests import test_gl_turbojet_airfoil_section as turbojet
from tests import test_transparent_slab as slab

KEY = llvmpipe_child.EGL_VENDOR_KEY
MESA = llvmpipe_child.MESA_EGL_VENDOR


def _capture(box: dict):
    def run(argv, **kwargs):
        box['env'] = kwargs['env']
        return subprocess.CompletedProcess(argv, 2, stdout='', stderr='')
    return run


def _child_env(launcher: str, monkeypatch) -> dict:
    box: dict = {}
    fake = SimpleNamespace(run=_capture(box))
    if launcher == 'section':
        monkeypatch.setattr(section, '_CHILD_CACHE', {})
        monkeypatch.setattr(section, 'subprocess', fake)
        with pytest.raises(pytest.skip.Exception):
            section._run_child('edge')
    elif launcher == 'slab':
        monkeypatch.setattr(slab, '_CHILD_CACHE', {})
        monkeypatch.setattr(slab, 'subprocess', fake)
        with pytest.raises(pytest.skip.Exception):
            slab._run_child('slab')
    elif launcher == 'basis':
        monkeypatch.setattr(basis, 'subprocess', fake)
        basis._run_llvmpipe_child()
    elif launcher == 'turbojet':
        monkeypatch.setattr(turbojet, '_CHILD_CACHE', {})
        monkeypatch.setattr(turbojet, 'subprocess', fake)
        with pytest.raises(pytest.skip.Exception):
            turbojet._run_child('meridional')
    else:
        raise AssertionError(launcher)
    return box['env']


@pytest.mark.parametrize('launcher', ['section', 'slab', 'basis', 'turbojet'])
def test_the_child_env_gets_mesa_only_when_the_vendor_file_exists(
        launcher, monkeypatch):
    """One failing condition at a time: the file is there, or it is not."""
    monkeypatch.delenv(KEY, raising=False)
    parent_before = os.environ.get(KEY)

    monkeypatch.setattr(llvmpipe_child, 'mesa_egl_vendor_installed', lambda: True)
    present = _child_env(launcher, monkeypatch)
    assert present[KEY] == MESA
    assert present['GALLIUM_DRIVER'] == 'llvmpipe'
    assert os.environ.get(KEY) == parent_before

    monkeypatch.setattr(llvmpipe_child, 'mesa_egl_vendor_installed', lambda: False)
    absent = _child_env(launcher, monkeypatch)
    assert KEY not in absent
    assert absent['GALLIUM_DRIVER'] == 'llvmpipe'
    assert os.environ.get(KEY) == parent_before


def test_ensure_headless_egl_sets_surfaceless_only_without_display():
    """#3478 unset DISPLAY; the child needs Mesa surfaceless, not session :1."""
    bare = {'FOO': '1'}
    llvmpipe_child.ensure_headless_egl(bare)
    assert bare['EGL_PLATFORM'] == 'surfaceless'
    assert 'DISPLAY' not in bare

    session = {'DISPLAY': ':1'}
    llvmpipe_child.ensure_headless_egl(session)
    assert 'EGL_PLATFORM' not in session
    assert session['DISPLAY'] == ':1'

    empty = {'DISPLAY': '', 'EGL_PLATFORM': 'device'}
    llvmpipe_child.ensure_headless_egl(empty)
    assert 'DISPLAY' not in empty
    assert empty['EGL_PLATFORM'] == 'device'


@pytest.mark.parametrize('launcher', ['section', 'slab', 'basis', 'turbojet'])
def test_child_env_uses_surfaceless_when_display_is_unset(
        launcher, monkeypatch):
    monkeypatch.delenv('DISPLAY', raising=False)
    monkeypatch.delenv('EGL_PLATFORM', raising=False)
    env = _child_env(launcher, monkeypatch)
    assert not env.get('DISPLAY')
    assert env['EGL_PLATFORM'] == 'surfaceless'
    assert env['GALLIUM_DRIVER'] == 'llvmpipe'


@pytest.mark.parametrize('launcher', ['section', 'slab', 'basis', 'turbojet'])
def test_child_env_keeps_a_real_display(launcher, monkeypatch):
    monkeypatch.setenv('DISPLAY', ':99')
    monkeypatch.delenv('EGL_PLATFORM', raising=False)
    env = _child_env(launcher, monkeypatch)
    assert env.get('DISPLAY') == ':99'
    assert 'EGL_PLATFORM' not in env


class _EGLError(Exception):
    """Stand-in for PyOpenGL's EGLError when that package is not imported."""


def _boom(*_args):
    raise _EGLError('EGL_NOT_INITIALIZED')


def test_egl_initialized_is_true_when_initialize_returns_true():
    assert llvmpipe_child.egl_initialized(lambda *_a: True, None, 0, 0) is True


def test_egl_initialized_does_not_swallow_other_errors():
    def boom(*_args):
        raise RuntimeError('EGL_NOT_INITIALIZED')

    with pytest.raises(RuntimeError, match='EGL_NOT_INITIALIZED'):
        llvmpipe_child.egl_initialized(boom, None, 0, 0)


def test_egl_initialize_failure_skips_off_hardware(monkeypatch):
    monkeypatch.delenv(llvmpipe_child.HARDWARE_RUNNER_ENV, raising=False)
    monkeypatch.setattr(llvmpipe_child, 'egl_error_type', lambda: _EGLError)
    with pytest.raises(pytest.skip.Exception, match='EGL_NOT_INITIALIZED'):
        llvmpipe_child.egl_initialized(_boom, None, 0, 0)
    with pytest.raises(pytest.skip.Exception, match='eglInitialize failed'):
        llvmpipe_child.egl_initialized(lambda *_a: False, None, 0, 0)


@pytest.mark.parametrize('kind', ['laptop', 'cloud-gpu'])
def test_egl_initialize_failure_fails_on_hardware(kind, monkeypatch):
    monkeypatch.setenv(llvmpipe_child.HARDWARE_RUNNER_ENV, kind)
    monkeypatch.setattr(llvmpipe_child, 'egl_error_type', lambda: _EGLError)
    with pytest.raises(pytest.fail.Exception, match='EGL_NOT_INITIALIZED'):
        llvmpipe_child.egl_initialized(_boom, None, 0, 0)
    with pytest.raises(pytest.fail.Exception, match='eglInitialize failed'):
        llvmpipe_child.egl_initialized(lambda *_a: False, None, 0, 0)
