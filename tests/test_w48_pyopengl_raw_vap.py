"""Wave 48 P0 tests: PyOpenGL raw glVertexAttribPointer & ctypes.c_void_p offsets."""

from __future__ import annotations

import ctypes
import sys
from types import ModuleType, SimpleNamespace

import numpy as np
import pytest

from kenforma.ui.gl._instanced_mesh_drawer import (
    InstancedMeshDrawer,
    InstancedMeshGroup,
    _resolve_vertex_attrib_pointer,
)
from kenforma.ui.gl.imported_mesh import _buffer_attrib


def test_resolve_vertex_attrib_pointer_uses_raw_gl_for_opengl_modules(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel_raw = object()
    fake_gl20 = ModuleType('OpenGL.raw.GL.VERSION.GL_2_0')
    fake_gl20.glVertexAttribPointer = sentinel_raw  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, 'OpenGL', ModuleType('OpenGL'))
    monkeypatch.setitem(sys.modules, 'OpenGL.raw', ModuleType('OpenGL.raw'))
    monkeypatch.setitem(sys.modules, 'OpenGL.raw.GL', ModuleType('OpenGL.raw.GL'))
    monkeypatch.setitem(sys.modules, 'OpenGL.raw.GL.VERSION', ModuleType('OpenGL.raw.GL.VERSION'))
    monkeypatch.setitem(sys.modules, 'OpenGL.raw.GL.VERSION.GL_2_0', fake_gl20)

    fake_opengl_gl = SimpleNamespace(__name__='OpenGL.GL', glVertexAttribPointer=object())
    assert _resolve_vertex_attrib_pointer(fake_opengl_gl) is sentinel_raw

    # Mock / spy GL objects without an 'OpenGL.' module name keep their own method.
    spy_vap = object()
    spy_gl = SimpleNamespace(glVertexAttribPointer=spy_vap)
    assert _resolve_vertex_attrib_pointer(spy_gl) is spy_vap


def test_instanced_upload_and_buffer_attrib_pass_c_void_p_offsets() -> None:
    vap_calls: list[tuple] = []

    class _SpyGL:
        GL_ARRAY_BUFFER = 0x8892
        GL_STATIC_DRAW = 0x88E4
        GL_FLOAT = 0x1406
        GL_FALSE = 0

        def __init__(self) -> None:
            self._id = 0

        def glGenVertexArrays(self, _n):
            self._id += 1
            return self._id

        def glGenBuffers(self, _n):
            self._id += 1
            return self._id

        def glBindVertexArray(self, _vao):
            pass

        def glBindBuffer(self, _target, _buf):
            pass

        def glBufferData(self, _target, _size, _data, _usage):
            pass

        def glEnableVertexAttribArray(self, _loc):
            pass

        def glVertexAttribDivisor(self, _loc, _div):
            pass

        def glVertexAttribPointer(self, loc, size, typ, norm, stride, ptr):
            vap_calls.append((loc, size, stride, ptr))

    gl = _SpyGL()
    grp = InstancedMeshGroup(
        prototype_key='p0',
        positions=np.zeros((3, 3), dtype=np.float32),
        normals=np.zeros((3, 3), dtype=np.float32),
        transforms=np.broadcast_to(np.eye(4, dtype=np.float32), (2, 4, 4)).copy(),
        albedos=np.ones((2, 3), dtype=np.float32),
    )
    drawer = InstancedMeshDrawer()
    drawer._upload_groups(gl, [grp])

    # 8 attributes: loc 0 (pos), 1 (nrm), 2..5 (mat4 rows 0..3 @ stride 64), 6 (albedo), 9 (alpha).
    assert len(vap_calls) == 8
    for loc, _size, _stride, ptr in vap_calls:
        assert isinstance(ptr, ctypes.c_void_p), f'loc={loc} expected c_void_p, got {type(ptr)}'
    mat_offsets = [(loc, stride, ptr.value) for loc, _sz, stride, ptr in vap_calls if 2 <= loc <= 5]
    assert mat_offsets == [
        (2, 64, None),   # ctypes.c_void_p(0).value is None
        (3, 64, 16),
        (4, 64, 32),
        (5, 64, 48),
    ]

    # _buffer_attrib in imported_mesh.py also passes ctypes.c_void_p(0).
    vap_calls.clear()
    _buffer_attrib(gl, 1, 0, np.zeros((3, 3), dtype=np.float32))
    assert len(vap_calls) == 1
    assert isinstance(vap_calls[0][3], ctypes.c_void_p)
    assert vap_calls[0][3].value is None
