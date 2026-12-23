"""Tests for Issue #164: Nested subassemblies in GL viewport, depth_test=True, and per-part colors."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.ui.gl._occ_mesh_fallback import clear_viewport_occ_cache
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler, assembly_viewport_leaves
from kenforma.ui.gl.imported_mesh import ImportedMeshDrawer, collect_assembly_imported_meshes
from kenforma.ui.gl.shaders import _part_material
from kenforma.units import UnitSystem, mm


def _write_box_part(path: Path, name: str, material_expr: str = 'Material.steel()') -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        f"material={material_expr}, registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm, 0*mm), (60*mm, 0*mm), (60*mm, 40*mm), (0*mm, 40*mm)], name='p')\n"
        "    return s\n"
        "part.extrude(sk, depth=20.0 * mm, name='Block')\n",
        encoding='utf-8',
    )
    return path


def _write_subd_part(path: Path, name: str, material_expr: str = 'Material.carbon_fiber()') -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.geometry.subd_cage import SubDCage\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        f"material={material_expr}, registry=ColorRegistry())\n"
        "part.subd_hull(cage=SubDCage.from_box(100.0, 60.0, 40.0), subdivisions=1, to_brep=False, name='Hull')\n",
        encoding='utf-8',
    )
    return path


def _write_yz_circle_part(path: Path, name: str) -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.YZ_plane)\n"
        "def sk(s):\n"
        "    c = s.point(0.0 * mm, 0.0 * mm)\n"
        "    s.circle(c, 22.0 * mm, name='od')\n"
        "    s.circle(c, 9.0 * mm, name='id')\n"
        "    return s\n"
        "part.extrude(sk, depth=40.0 * mm, name='Hub')\n",
        encoding='utf-8',
    )
    return path


def _write_multiloop_flange(path: Path, name: str) -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "import math\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.circle(s.point(0.0 * mm, 0.0 * mm), 90.0 * mm, name='od')\n"
        "    s.circle(s.point(0.0 * mm, 0.0 * mm), 50.0 * mm, name='bore')\n"
        "    for i in range(6):\n"
        "        a = i * (2.0 * math.pi / 6.0)\n"
        "        s.circle(s.point(70.0 * math.cos(a) * mm, 70.0 * math.sin(a) * mm), 5.0 * mm, name=f'b{i}')\n"
        "    return s\n"
        "part.extrude(sk, depth=15.0 * mm, name='Flange')\n",
        encoding='utf-8',
    )
    return path


def test_nested_subassemblies_plain_sdf_and_subd_compile_frame_and_color(tmp_path: Path) -> None:
    """Issue #164: Master assembly with 0 direct instances + 2 nested subassemblies."""
    from kenforma.ui.gl.viewport import KenformaGLViewport

    clear_viewport_occ_cache()
    rail_f = _write_box_part(tmp_path / 'rail.kenforma', 'ChassisRail', 'Material.steel()')
    arm_f = _write_box_part(tmp_path / 'arm.kenforma', 'ControlArm', 'Material.aluminum()')
    hull_f = _write_subd_part(tmp_path / 'hull.kenforma', 'BodyShell', 'Material.carbon_fiber()')

    sub_chassis = tmp_path / 'sub_chassis.kenasm'
    sub_chassis.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "assembly = Assembly(name='SubChassis', units=UnitSystem('mm', 'degree'))\n"
        f"assembly.insert({str(rail_f)!r}, name='rail_l').set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n"
        f"assembly.insert({str(arm_f)!r}, name='arm_r').set_pose(tx=100*mm, ty=50*mm, tz=0*mm)\n",
        encoding='utf-8',
    )
    sub_body = tmp_path / 'sub_body.kenasm'
    sub_body.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "assembly = Assembly(name='SubBody', units=UnitSystem('mm', 'degree'))\n"
        f"assembly.insert({str(rail_f)!r}, name='mount_bar').set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n"
        f"assembly.insert({str(hull_f)!r}, name='outer_shell').set_pose(tx=50*mm, ty=0*mm, tz=20*mm)\n",
        encoding='utf-8',
    )

    top = Assembly(name='MasterVehicle', units=UnitSystem('mm', 'degree'))
    top.insert_assembly(str(sub_chassis), name='chassis').set_pose(tx=500 * mm, ty=0 * mm, tz=0 * mm)
    top.insert_assembly(str(sub_body), name='body').set_pose(tx=1200 * mm, ty=0 * mm, tz=0 * mm)

    assert len(top.instances) == 0
    assert len(assembly_viewport_leaves(top)) == 4

    compiler = GlslSdfCompiler()
    glsl = compiler.update_assembly(top)
    assert 'sdf_partdef' in glsl
    assert len(compiler.last_instance_transforms) == 4

    class _Host:
        _would_refit = KenformaGLViewport._would_refit
        _first_paint_lod_wanted = KenformaGLViewport._first_paint_lod_wanted
        begin_interactive_lod = KenformaGLViewport.begin_interactive_lod
        _frame_assembly_camera = KenformaGLViewport._frame_assembly_camera
        note_tlas_changed = KenformaGLViewport.note_tlas_changed

        def __init__(self) -> None:
            self._camera, self._compiler = OrbitCamera(), GlslSdfCompiler()
            self._overlay = self._part_ref = self._imported_meshes = None
            self._assembly_materials, self._assembly_instances, self.notices = [], [], []

        def _show_undrawn_notice(self, items) -> None:
            self.notices.append(list(items))

        def _rebuild_shader(self) -> None:
            pass

        def update(self) -> None:
            pass

        def context(self):
            return None

    host = _Host()
    framed = KenformaGLViewport.load_assembly(host, top)
    assert framed is True
    assert len(host._assembly_instances) == 4
    assert len(host._assembly_materials) == 4
    assert len(host._assembly_bounds) == 4
    assert host.notices[-1] == []
    # Camera framed across posed nested subassemblies (X spans ~0.5 m .. 1.35 m)
    assert host._camera.target[0] > 0.5

    # Only the 1 SubDCage part goes to _imported_meshes (not the 3 pure-SDF parts!)
    assert host._imported_meshes is not None
    assert len(host._imported_meshes.meshes) == 1
    hull_mesh = host._imported_meshes.meshes[0]
    assert hull_mesh.bbox_si[0][0] > 1.2
    hull_leaf = [i for i in assembly_viewport_leaves(top) if i.name.endswith('outer_shell')][0]
    expected_rgb = _part_material(hull_leaf.part)[0]
    assert hull_mesh.albedo is not None
    assert np.allclose(hull_mesh.albedo, expected_rgb, atol=1e-5)


def test_display_depth_test_and_per_mesh_albedo_draws() -> None:
    """Display mode passes depth_test=True and emits per-mesh uAlbedo calls."""
    from kenforma.ui.gl.viewport import KenformaGLViewport

    recorded_kwargs: list[dict] = []

    class _SpyDrawer:
        def draw(self, gl, meshes, camera, w, h, **kw):
            recorded_kwargs.append(dict(kw))
            return 2

    host = SimpleNamespace(
        _imported_meshes=SimpleNamespace(is_empty=lambda: False),
        _imported_mesh_drawer=_SpyDrawer(),
        _imported_gl=object(),
        _camera=OrbitCamera(),
        _assembly_instances=[],
        _pick_mode=False,
        framebuffer_size=lambda: (800, 600),
    )
    KenformaGLViewport._draw_imported_meshes(host)
    assert recorded_kwargs[-1].get('depth_test') is True

    host._pick_mode = True
    host._pick_size = (80, 60)
    host._imported_gl = None
    KenformaGLViewport._draw_imported_meshes(host)
    assert recorded_kwargs[-1].get('depth_test') is False
    assert recorded_kwargs[-1].get('flat_color') is True

    # Verify ImportedMeshDrawer issues per-mesh uAlbedo in display mode
    m1 = TessellationMesh('A', [[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]], [[0, 0, 1]], albedo=(0.9, 0.1, 0.2))
    m2 = TessellationMesh('B', [[0, 0, 1], [1, 0, 1], [0, 1, 1]], [[0, 1, 2]], [[0, 0, 1]], albedo=(0.1, 0.3, 0.8))
    albedos_drawn: list[tuple[float, float, float]] = []
    draws: list[tuple[int, int]] = []

    class _FakeGL:
        GL_VERTEX_SHADER, GL_FRAGMENT_SHADER, GL_COMPILE_STATUS, GL_LINK_STATUS = 1, 2, 3, 4
        GL_ARRAY_BUFFER, GL_STATIC_DRAW, GL_FLOAT, GL_FALSE, GL_TRUE = 5, 6, 7, 8, 9
        GL_TRIANGLES, GL_DEPTH_TEST, GL_LEQUAL = 10, 11, 12

        def glCreateShader(self, k): return k
        def glShaderSource(self, s, src): pass
        def glCompileShader(self, s): pass
        def glGetShaderiv(self, s, p): return 1
        def glCreateProgram(self): return 99
        def glAttachShader(self, p, s): pass
        def glLinkProgram(self, p): pass
        def glGetProgramiv(self, p, q): return 1
        def glGenVertexArrays(self, n): return 1
        def glGenBuffers(self, n): return 2
        def glBindVertexArray(self, v): pass
        def glBindBuffer(self, t, b): pass
        def glBufferData(self, t, sz, data, u): pass
        def glEnableVertexAttribArray(self, loc): pass
        def glVertexAttribPointer(self, *a): pass
        def glUseProgram(self, p): pass
        def glGetUniformLocation(self, p, name): return {'uAlbedo': 7}.get(name, 1)
        def glUniformMatrix4fv(self, *a): pass
        def glUniform1i(self, *a): pass
        def glUniform4f(self, *a): pass
        def glIsEnabled(self, cap): return False
        def glEnable(self, cap): pass
        def glDisable(self, cap): pass
        def glDepthFunc(self, fn): pass
        def glDepthMask(self, flag): pass
        def glUniform3f(self, loc, x, y, z):
            if loc == 7:
                albedos_drawn.append((x, y, z))
        def glDrawArrays(self, mode, start, count):
            draws.append((start, count))

    drawer = ImportedMeshDrawer()
    n_tris = drawer.draw(_FakeGL(), ImportedMeshSet(meshes=[m1, m2]), OrbitCamera(), 800, 600, depth_test=True)
    assert n_tris == 2
    assert draws == [(0, 3), (3, 3)]
    assert albedos_drawn[-2:] == [(0.9, 0.1, 0.2), (0.1, 0.3, 0.8)]


@pytest.mark.occ
def test_nested_subassemblies_live_occ_yz_circle_and_multiloop_flange(tmp_path: Path) -> None:
    """Live OCC: Nested subassemblies mix pure-SDF parts with YZ circle, flange, and SubD."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    clear_viewport_occ_cache()

    box_f = _write_box_part(tmp_path / 'box.kenforma', 'FrameTube', 'Material.steel()')
    yz_f = _write_yz_circle_part(tmp_path / 'hub.kenforma', 'PlanetaryHub')
    flange_f = _write_multiloop_flange(tmp_path / 'flange.kenforma', 'BellFlange')
    subd_f = _write_subd_part(tmp_path / 'shell.kenforma', 'SubDCowl', 'Material.titanium()')

    sub_a = tmp_path / 'sub_frame.kenasm'
    sub_a.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "assembly = Assembly(name='SubFrame', units=UnitSystem('mm', 'degree'))\n"
        f"assembly.insert({str(box_f)!r}, name='tube_0').set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n"
        f"assembly.insert({str(box_f)!r}, name='tube_1').set_pose(tx=0*mm, ty=100*mm, tz=0*mm)\n"
        f"assembly.insert({str(yz_f)!r}, name='yz_hub').set_pose(tx=50*mm, ty=0*mm, tz=0*mm)\n",
        encoding='utf-8',
    )
    sub_b = tmp_path / 'sub_drive.kenasm'
    sub_b.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "assembly = Assembly(name='SubDrive', units=UnitSystem('mm', 'degree'))\n"
        f"assembly.insert({str(flange_f)!r}, name='flange_0').set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n"
        f"assembly.insert({str(subd_f)!r}, name='cowl_0').set_pose(tx=0*mm, ty=0*mm, tz=50*mm)\n",
        encoding='utf-8',
    )

    top = Assembly(name='MasterDrive', units=UnitSystem('mm', 'degree'))
    top.insert_assembly(str(sub_a), name='frame').set_pose(tx=0 * mm, ty=0 * mm, tz=0 * mm)
    top.insert_assembly(str(sub_b), name='drive').set_pose(tx=800 * mm, ty=0 * mm, tz=0 * mm)

    compiler = GlslSdfCompiler()
    glsl = compiler.update_assembly(top)
    assert 'sdf_partdef' in glsl
    assert len(compiler.last_instance_transforms) == 5

    meshes, remaining = collect_assembly_imported_meshes(top, compiler.last_undrawn)
    assert remaining == []
    # Only the 3 OCC/Sub-D leaves (frame.yz_hub, drive.flange_0, drive.cowl_0), NOT the 2 pure-SDF tubes
    assert len(meshes.meshes) == 3
    by_name = {m.feature_name.rsplit('.', 1)[0]: m for m in meshes.meshes}
    assert set(by_name) == {'frame.yz_hub', 'drive.flange_0', 'drive.cowl_0'}
    assert by_name['drive.flange_0'].bbox_si[0][0] > 0.7
    assert by_name['drive.cowl_0'].bbox_si[0][0] > 0.79
    assert all(m.albedo is not None and len(m.albedo) == 3 for m in meshes.meshes)
