"""Tests for Wave 36 PR 2/3: GPU-instanced OCC mesh rendering (glDrawArraysInstanced)."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.geometry.step_tessellate import ImportedMeshSet
from kenforma.ui.gl._instanced_mesh_drawer import (
    _INSTANCED_FRAG_SRC,
    _INSTANCED_VERT_SRC,
    build_instanced_groups,
    should_use_instanced_draw,
)
from kenforma.ui.gl._occ_mesh_fallback import (
    ViewportOccMesh,
    tessellate_part_for_viewport,
    transform_occ_mesh,
)
from kenforma.ui.gl.imported_mesh import ImportedMeshDrawer


def _proto_mesh(key: str = 'proto_bolt') -> ViewportOccMesh:
    return ViewportOccMesh(
        part_name='bolt',
        content_key=key,
        vertices_m=np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32),
        indices=np.array([[0, 1, 2]], dtype=np.int32),
        normals=np.array([[0.0, 0.0, 1.0]], dtype=np.float32),
        bbox_si=((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)),
        source='occ',
        albedo=(0.6, 0.65, 0.7),
    )


class _MockGL:
    GL_VERTEX_SHADER, GL_FRAGMENT_SHADER, GL_COMPILE_STATUS, GL_LINK_STATUS = 1, 2, 3, 4
    GL_ARRAY_BUFFER, GL_STATIC_DRAW, GL_FLOAT, GL_FALSE, GL_TRUE, GL_TRIANGLES, GL_DEPTH_TEST = 5, 6, 7, 0, 1, 8, 9

    def __init__(self, *, with_instancing: bool = True):
        self._next = 1
        self.divisors: list[tuple[int, int]] = []
        self.instanced_draws: list[tuple[int, int, int]] = []
        self.plain_draws: list[tuple[int, int]] = []
        self.shader_sources: list[str] = []
        if not with_instancing:
            self.glDrawArraysInstanced = self.glVertexAttribDivisor = None

    def glCreateShader(self, _k): self._next += 1; return self._next
    def glShaderSource(self, _s, src): self.shader_sources.append(src)
    def glCompileShader(self, _s): pass
    def glGetShaderiv(self, _s, _p): return 1
    def glCreateProgram(self): self._next += 1; return self._next
    def glAttachShader(self, _p, _s): pass
    def glLinkProgram(self, _p): pass
    def glGetProgramiv(self, _p, _q): return 1
    def glUseProgram(self, _p): pass
    def glGetUniformLocation(self, _p, _name): return 1
    def glUniformMatrix4fv(self, *_a): pass
    def glUniform3f(self, *_a): pass
    def glUniform4f(self, *_a): pass
    def glUniform1i(self, *_a): pass
    def glGenVertexArrays(self, _n): self._next += 1; return self._next
    def glGenBuffers(self, _n): self._next += 1; return self._next
    def glBindVertexArray(self, _v): pass
    def glBindBuffer(self, _t, _b): pass
    def glBufferData(self, *_a): pass
    def glEnableVertexAttribArray(self, _loc): pass
    def glVertexAttribPointer(self, *_a): pass
    def glVertexAttribDivisor(self, loc, div): self.divisors.append((int(loc), int(div)))
    def glDrawArraysInstanced(self, mode, first, count, n_inst): self.instanced_draws.append((int(first), int(count), int(n_inst)))
    def glDrawArrays(self, _m, first, count): self.plain_draws.append((int(first), int(count)))
    def glIsEnabled(self, _c): return False
    def glEnable(self, _c): pass
    def glDisable(self, _c): pass
    def glDepthMask(self, _m): pass


def _ten_instance_set() -> ImportedMeshSet:
    proto = _proto_mesh()
    meshes = []
    for i in range(10):
        xf = np.eye(4, dtype=np.float64)
        xf[0, 3] = float(i) * 0.1
        meshes.append(transform_occ_mesh(proto, xf, feature_name=f'bolt_{i}.bolt'))
    return ImportedMeshSet(meshes=meshes)


def test_ten_repeated_instances_collapse_to_one_instanced_group():
    """10 repeated prototype instances collapse into 1 InstancedMeshGroup (10x dedup)."""
    mset = _ten_instance_set()
    assert should_use_instanced_draw(mset) is True
    groups, ungrouped = build_instanced_groups(mset)
    assert len(groups) == 1 and ungrouped == []
    grp = groups[0]
    assert grp.prototype_key == 'proto_bolt'
    assert grp.n_instances == 10 and grp.n_triangles == 1 and grp.total_triangles == 10
    assert grp.transforms.shape == (10, 4, 4) and grp.transforms.dtype == np.float32
    assert grp.albedos.shape == (10, 3) and grp.albedos.dtype == np.float32
    assert grp.transforms[9, 0, 3] == pytest.approx(0.9, abs=1e-6)


def test_imported_mesh_drawer_uses_glDrawArraysInstanced_and_falls_back():
    """ImportedMeshDrawer uses glDrawArraysInstanced when supported and falls back otherwise."""
    mset = _ten_instance_set()
    cam = SimpleNamespace(position=lambda: (0.0, 0.0, 5.0), target=(0.0, 0.0, 0.0), fov=45.0, distance=5.0)
    mvp = np.eye(4, dtype=np.float32)

    gl_inst = _MockGL(with_instancing=True)
    drawer = ImportedMeshDrawer()
    t1 = drawer.draw(gl_inst, mset, cam, 800, 600, mvp=mvp)
    t2 = drawer.draw(gl_inst, mset, cam, 800, 600, mvp=mvp)
    assert t1 == 10 and t2 == 10
    assert gl_inst.instanced_draws == [(0, 3, 10), (0, 3, 10)]
    assert gl_inst.plain_draws == []
    assert drawer._instanced.upload_count == 1
    assert {(loc, div) for loc, div in gl_inst.divisors} >= {(0, 0), (1, 0), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1)}
    assert '#version 330' in _INSTANCED_VERT_SRC and 'aInstanceAlbedo' in _INSTANCED_VERT_SRC
    assert '#version 330' in _INSTANCED_FRAG_SRC and 'uClipEnabled' in _INSTANCED_FRAG_SRC

    gl_legacy = _MockGL(with_instancing=False)
    legacy_drawer = ImportedMeshDrawer()
    assert legacy_drawer.draw(gl_legacy, mset, cam, 800, 600, mvp=mvp) == 10
    assert len(gl_legacy.plain_draws) == 1 and gl_legacy.plain_draws[0] == (0, 30)


@pytest.mark.occ
def test_occ_repeated_parts_collapse_into_single_instanced_group():
    """Live OCC tessellated part repeated 4 times collapses to 1 InstancedMeshGroup."""
    pytest.importorskip('OCC.Core.BRepPrimAPI')
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(name='w36_block', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='S1')
    def s1(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name='p')
        return sk

    part.extrude(s1, depth=8 * mm, name='Pad')
    proto = tessellate_part_for_viewport(part, linear_deflection_mm=0.5)
    assert proto is not None and proto.n_triangles >= 12
    mset = ImportedMeshSet([
        transform_occ_mesh(proto, np.diag([1.0, 1.0, 1.0, 1.0]), feature_name=f'p{i}.w36_block')
        for i in range(4)
    ])
    groups, ungrouped = build_instanced_groups(mset)
    assert len(groups) == 1 and ungrouped == []
    assert groups[0].n_instances == 4
    assert groups[0].total_triangles == 4 * proto.n_triangles
