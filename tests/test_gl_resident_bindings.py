"""KENFORMA_GL_DEBUG logs a resident texture unit that is not ours.

The assembly paint asks before it rebinds. The flag is off unless the
env var is set, and a mismatch is one line per unit per process.
GL is stubbed: this does not construct a QOpenGLWidget.
"""

from __future__ import annotations

import logging

import pytest


@pytest.fixture
def viewport():
    from kenforma.ui.gl import viewport as vp
    if not vp._GL_AVAILABLE:
        pytest.skip('PyOpenGL is not importable')
    vp._RESIDENT_BIND_LOGGED.clear()
    saved = vp._GL_DEBUG
    yield vp
    vp._RESIDENT_BIND_LOGGED.clear()
    vp._GL_DEBUG = saved


def _stub(vp):
    """A host for the four methods. Not a QOpenGLWidget: constructing
    one aborts on the offscreen platform, and these methods only need
    the texture ids and the GL calls they close over.
    """
    view = vp.KenformaGLViewport

    class Host:
        _note_resident_texture_bindings = view._note_resident_texture_bindings
        _note_resident_unit = view._note_resident_unit
        _rebind_resident_textures = view._rebind_resident_textures
        _rebind_table = view._rebind_table

    host = Host()
    host.BVH_NODE_UNIT = view.BVH_NODE_UNIT
    host.INSTANCE_XF_UNIT = view.INSTANCE_XF_UNIT
    host.LOD_CUT_UNIT = view.LOD_CUT_UNIT
    host._bvh_tex = 11
    host._bvh_tex_target = vp.GL_TEXTURE_2D
    host._transform_tex = 9
    host._transform_tex_target = vp.GL_TEXTURE_2D
    host._lod_tex = 8
    host._lod_tex_target = vp.GL_TEXTURE_2D_ARRAY
    return host


def _install_gl(monkeypatch, vp, bindings):
    active = {'unit': None}
    calls = []

    def glActiveTexture(unit):
        active['unit'] = unit
        calls.append(('active', unit))

    def glGetIntegerv(pname):
        calls.append(('get', active['unit'], pname))
        return bindings[(active['unit'], pname)]

    monkeypatch.setattr(vp, 'glActiveTexture', glActiveTexture)
    monkeypatch.setattr(vp, 'glGetIntegerv', glGetIntegerv)
    return active, calls


def test_a_mismatched_unit_is_logged_once(viewport, monkeypatch, caplog):
    vp = viewport
    monkeypatch.setattr(vp, '_gl_debug_enabled', lambda: True)
    bvh_unit = vp.GL_TEXTURE0 + vp.KenformaGLViewport.BVH_NODE_UNIT
    xf_unit = vp.GL_TEXTURE0 + vp.KenformaGLViewport.INSTANCE_XF_UNIT
    lod_unit = vp.GL_TEXTURE0 + vp.KenformaGLViewport.LOD_CUT_UNIT
    bindings = {
        (bvh_unit, vp.GL_TEXTURE_BINDING_2D): 0,
        (xf_unit, vp.GL_TEXTURE_BINDING_2D): 9,
        (lod_unit, vp.GL_TEXTURE_BINDING_2D_ARRAY): [3],
    }
    active, calls = _install_gl(monkeypatch, vp, bindings)
    stub = _stub(vp)

    with caplog.at_level(logging.WARNING, logger='kenforma.viewport'):
        stub._note_resident_texture_bindings()
        first = list(caplog.records)
        gets_after_first = [c for c in calls if c[0] == 'get']
        stub._note_resident_texture_bindings()

    texts = [r.getMessage() for r in first]
    assert len(texts) == 2
    assert 'unit 4 held id 0, expected 11' in texts[0]
    assert 'unit 6 held id 3, expected 8' in texts[1]
    assert all('unit 5' not in t for t in texts)
    # The array table is read with the array binding, not the 2-D one.
    assert (lod_unit, vp.GL_TEXTURE_BINDING_2D_ARRAY) in [
        (c[1], c[2]) for c in gets_after_first]
    assert (lod_unit, vp.GL_TEXTURE_BINDING_2D) not in [
        (c[1], c[2]) for c in gets_after_first]
    # Second pass: the two mismatched units are not queried again.
    # The matching transform unit still is, until it mismatches.
    second_gets = [c for c in calls if c[0] == 'get'][len(gets_after_first):]
    assert second_gets == [(
        'get', xf_unit, vp.GL_TEXTURE_BINDING_2D)]
    assert [r.getMessage() for r in caplog.records] == texts
    assert active['unit'] == vp.GL_TEXTURE0


def test_the_flag_off_does_not_touch_gl(viewport, monkeypatch):
    vp = viewport
    monkeypatch.setattr(vp, '_gl_debug_enabled', lambda: False)
    _active, calls = _install_gl(monkeypatch, vp, {})
    _stub(vp)._note_resident_texture_bindings()
    assert calls == []


def test_the_env_read_is_cached(viewport, monkeypatch):
    vp = viewport
    vp._GL_DEBUG = None
    monkeypatch.setenv('KENFORMA_GL_DEBUG', '1')
    assert vp._gl_debug_enabled() is True
    monkeypatch.setenv('KENFORMA_GL_DEBUG', '')
    assert vp._gl_debug_enabled() is True
    vp._GL_DEBUG = None
    assert vp._gl_debug_enabled() is False


def test_a_wheel_event_logs_one_pose_line(viewport, monkeypatch, caplog):
    import re

    from kenforma.ui.gl.camera import OrbitCamera

    vp = viewport
    vp._GL_DEBUG = None
    monkeypatch.setenv('KENFORMA_GL_DEBUG', '1')
    assert vp._gl_debug_enabled() is True

    cam = OrbitCamera()
    cam.distance = 1.0

    class Host:
        _log_wheel_pose = vp.KenformaGLViewport._log_wheel_pose

    host = Host()
    host._camera = cam
    host.framebuffer_size = lambda: (64, 64)
    host.update = lambda: None
    host._refresh_overlay = lambda: None

    class _Delta:
        def x(self):
            return 0

        def y(self):
            return 120

    class _Wheel:
        def angleDelta(self):
            return _Delta()

        def modifiers(self):
            return vp.Qt.KeyboardModifier.NoModifier

    with caplog.at_level('INFO', logger='kenforma.gl'):
        vp.KenformaGLViewport.wheelEvent(host, _Wheel())

    lines = [r.getMessage() for r in caplog.records
             if r.name == 'kenforma.gl']
    assert len(lines) == 1
    az = f'{cam.azimuth:.6g}'
    el = f'{cam.elevation:.6g}'
    match = re.fullmatch(
        rf'kenforma\.gl: wheel dy=120 az={re.escape(az)} '
        rf'el={re.escape(el)} dist=(?P<dist>\S+) '
        r'target=\([^)]*\) eye=\([^)]*\) size=64x64 fov=45',
        lines[0],
    )
    assert match, lines[0]
    assert float(match.group('dist')) == cam.distance
    assert match.group('dist') == f'{cam.distance:.6g}'


def test_a_wheel_pose_reaches_stderr_under_default_logging():
    """One wheel event, default logging, and the pose line is on stderr.

    ``caplog.at_level`` is not used. Pytest's log plugin installs a
    root handler, which hides ``logging.lastResort``, so this runs in
    a fresh interpreter where only WARNING and above reach stderr.
    """
    import os
    import re
    import subprocess
    import sys

    script = r"""
import os
os.environ['KENFORMA_GL_DEBUG'] = '1'
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl import viewport as vp

cam = OrbitCamera()
cam.distance = 1.0

class Host:
    _log_wheel_pose = vp.KenformaGLViewport._log_wheel_pose

host = Host()
host._camera = cam
host.framebuffer_size = lambda: (64, 64)
host.update = lambda: None
host._refresh_overlay = lambda: None

class _Delta:
    def x(self):
        return 0
    def y(self):
        return 120

class _Wheel:
    def angleDelta(self):
        return _Delta()
    def modifiers(self):
        return vp.Qt.KeyboardModifier.NoModifier

vp.KenformaGLViewport.wheelEvent(host, _Wheel())
print(f'{cam.azimuth:.6g} {cam.elevation:.6g} {cam.distance:.6g}')
"""
    env = os.environ.copy()
    env.pop('KENFORMA_GL_DEBUG', None)
    proc = subprocess.run(
        [sys.executable, '-c', script],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [line for line in proc.stderr.splitlines()
             if 'kenforma.gl: wheel dy=' in line]
    assert len(lines) == 1, proc.stderr
    az, el, dist = proc.stdout.split()
    match = re.search(
        rf'kenforma\.gl: wheel dy=120 az={re.escape(az)} '
        rf'el={re.escape(el)} dist=(?P<dist>\S+) '
        r'target=\([^)]*\) eye=\([^)]*\) size=64x64 fov=45',
        lines[0],
    )
    assert match, lines[0]
    assert match.group('dist') == dist


def test_a_wheel_event_logs_nothing_when_debug_is_off(viewport, monkeypatch, caplog):
    from kenforma.ui.gl.camera import OrbitCamera

    vp = viewport
    vp._GL_DEBUG = None
    monkeypatch.delenv('KENFORMA_GL_DEBUG', raising=False)
    assert vp._gl_debug_enabled() is False

    cam = OrbitCamera()

    class Host:
        _log_wheel_pose = vp.KenformaGLViewport._log_wheel_pose

    host = Host()
    host._camera = cam
    host.framebuffer_size = lambda: (64, 64)
    host.update = lambda: None
    host._refresh_overlay = lambda: None

    class _Delta:
        def x(self):
            return 0

        def y(self):
            return 120

    class _Wheel:
        def angleDelta(self):
            return _Delta()

        def modifiers(self):
            return vp.Qt.KeyboardModifier.NoModifier

    with caplog.at_level('INFO', logger='kenforma.gl'):
        vp.KenformaGLViewport.wheelEvent(host, _Wheel())
    assert [r for r in caplog.records if r.name == 'kenforma.gl'] == []
    assert cam.distance == OrbitCamera().distance * 0.9


def test_rebind_restores_texture_unit_zero(viewport, monkeypatch):
    vp = viewport
    active, calls = _install_gl(monkeypatch, vp, {})
    bound = []

    def glBindTexture(target, tex):
        bound.append((target, tex))

    monkeypatch.setattr(vp, 'glBindTexture', glBindTexture)
    stub = _stub(vp)
    stub._rebind_resident_textures()
    assert [tex for _target, tex in bound] == [11, 9, 8]
    assert active['unit'] == vp.GL_TEXTURE0
    assert calls[-1] == ('active', vp.GL_TEXTURE0)
