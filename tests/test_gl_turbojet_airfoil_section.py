"""Meridional / blade-to-blade section of the lofted fixture rows.

Follows ``tests/test_gl_section_display.py``: an llvmpipe child paints
``KenformaGLViewport`` with an analytic clip. The committed PNG under
``tests/fixtures/micro_turbojet/airfoil_sections.png`` is the
blade-to-blade overlay reviewers can open without a display job.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from tests.fixtures.micro_turbojet.airfoils import SECTION_PNG
from tests.llvmpipe_child import prepare_llvmpipe_child_env
from tests.turbojet_fixture import TURBOJET_DIR

REPO = Path(__file__).resolve().parents[1]
_LLVMPIPE_ENV = {
    'PYOPENGL_PLATFORM': 'egl',
    'LIBGL_ALWAYS_SOFTWARE': '1',
    'GALLIUM_DRIVER': 'llvmpipe',
}
_CHILD_CACHE: dict = {}


def _run_child(kind: str) -> dict:
    cached = _CHILD_CACHE.get(kind)
    if cached is not None:
        return cached
    env = os.environ.copy()
    env.update(_LLVMPIPE_ENV)
    prepare_llvmpipe_child_env(env)
    env['PYTHONPATH'] = str(REPO) + os.pathsep + env.get('PYTHONPATH', '')
    env.setdefault(
        'KENFORMA_AIRFOIL_SECTION_DIR',
        tempfile.mkdtemp(prefix='kenforma-airfoil-'),
    )
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), kind],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode == 2:
        reason = 'llvmpipe unavailable'
        for line in proc.stdout.splitlines():
            if line.startswith('SECTION_JSON '):
                reason = json.loads(line[len('SECTION_JSON '):]).get(
                    'reason', reason)
        pytest.skip(reason)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = None
    for line in proc.stdout.splitlines():
        if line.startswith('SECTION_JSON '):
            payload = json.loads(line[len('SECTION_JSON '):])
    assert payload is not None, proc.stdout
    assert payload['status'] == 'ok', payload
    _CHILD_CACHE[kind] = payload
    return payload


@pytest.mark.display
def test_committed_blade_to_blade_png_is_present():
    assert SECTION_PNG.is_file()
    data = SECTION_PNG.read_bytes()
    assert data.startswith(b'\x89PNG\r\n\x1a\n')
    assert data[16:24] == (1100).to_bytes(4, 'big') + (680).to_bytes(4, 'big')
    for name in ('airfoil_meridional.png', 'airfoil_cascade.png'):
        path = TURBOJET_DIR / name
        assert path.is_file(), name
        assert path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')


@pytest.mark.display
def test_meridional_clip_is_not_a_blank_frame():
    """XZ clip through the compressor. The cap is not the background."""
    data = _run_child('meridional')
    assert data['mean'] > 8.0, data
    assert data['std'] > 4.0, data
    assert data['wrote'].endswith('airfoil_meridional.png')


@pytest.mark.display
def test_blade_to_blade_clip_is_not_a_blank_frame():
    """XY clip through the compressor mid station."""
    data = _run_child('cascade')
    assert data['mean'] > 8.0, data
    assert data['std'] > 4.0, data
    assert data['wrote'].endswith('airfoil_cascade.png')


class _NoLlvmPipe(Exception):
    pass


def _child_frame(kind: str) -> dict:
    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glGenVertexArrays, glReadPixels, glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.runner import KenformaRunner
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from tests.main_y_up_pose import aim_main_y_up

    from tests.test_gl_section_display import (
        _NoLlvmPipe as _SectionNoLlvmPipe,
        _egl_context,
        _host,
    )

    w, h = 640, 480
    try:
        _egl_context()
    except _SectionNoLlvmPipe as exc:
        raise _NoLlvmPipe(str(exc)) from exc
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    result = KenformaRunner(verbose=False).run(
        str(TURBOJET_DIR / 'micro_turbojet_compressor.kenforma'))
    if not result.success or result.part is None:
        raise AssertionError(getattr(result, 'errors', None))
    view.load_part(result.part)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    out_dir = Path(os.environ.get(
        'KENFORMA_AIRFOIL_SECTION_DIR', str(TURBOJET_DIR)))
    if kind == 'meridional':
        # From +X, clip on Y = 0: the XZ meridian through the hub.
        aim_main_y_up(cam, 90.0, 0.0)
        view._clip_plane = (0.0, 1.0, 0.0, 0.0)
        dest = out_dir / 'airfoil_meridional.png'
    else:
        # From +Z, clip on Z = 6 mm: blade-to-blade at the mid station.
        aim_main_y_up(cam, 0.0, 0.0)
        cam.distance = min(float(cam.distance), 0.12)
        view._clip_plane = (0.0, 0.0, 1.0, 0.006)
        dest = out_dir / 'airfoil_cascade.png'
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
    rgb = np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))
    from PIL import Image
    Image.fromarray(rgb[:, :, :3]).save(dest)
    lum = rgb[:, :, :3].astype(np.float64).mean(axis=2)
    return {
        'status': 'ok',
        'kind': kind,
        'wrote': str(dest),
        'mean': float(lum.mean()),
        'std': float(lum.std()),
        'center': [int(v) for v in rgb[h // 2, w // 2, :3]],
    }


def _child_main(kind: str) -> None:
    try:
        payload = _child_frame(kind)
    except (_NoLlvmPipe, pytest.skip.Exception) as exc:
        print('SECTION_JSON ' + json.dumps({
            'status': 'skip', 'reason': str(exc)}), flush=True)
        raise SystemExit(2)
    print('SECTION_JSON ' + json.dumps(payload), flush=True)


if __name__ == '__main__':
    _child_main(sys.argv[1] if len(sys.argv) > 1 else 'meridional')
