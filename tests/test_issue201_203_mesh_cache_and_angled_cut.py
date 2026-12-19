"""Tests for Issues #201 & #203: Viewport mesh disk cache, complexity routing & angled cut_extrude."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.geometry.subd_cage import SubDCage
from kenforma.part import Material, Part
from kenforma.ui.gl._occ_mesh_fallback import (
    clear_viewport_occ_cache,
    collect_assembly_occ_fallback,
    resolve_part_occ_fallback,
    tessellate_part_for_viewport,
)
from kenforma.ui.gl._viewport_mesh_disk_cache import (
    ASSEMBLY_OCC_COMPLEXITY_THRESHOLD,
    part_solid_feature_count,
)
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


def test_disk_cache_module_zero_eager_occ_imports() -> None:
    code = (
        "import sys; "
        "import kenforma.ui.gl._viewport_mesh_disk_cache, kenforma.ui.gl._occ_mesh_fallback; "
        "bad = [m for m in sys.modules if m.startswith('OCC')]; "
        "assert not bad, f'Forbidden eager OCC imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_viewport_mesh_disk_cache_save_and_reload_zero_retessellation(
    tmp_path: Path, monkeypatch,
) -> None:
    """Plain-tier: saving a SubD mesh to disk reloads after clear_viewport_occ_cache() with 0 retess."""
    cache_dir = tmp_path / 'vp_cache'
    monkeypatch.setenv('KENFORMA_VIEWPORT_CACHE_DIR', str(cache_dir))
    monkeypatch.delenv('KENFORMA_DISABLE_VIEWPORT_CACHE', raising=False)
    clear_viewport_occ_cache()

    part = Part(
        name='CachedHull', units=UnitSystem('mm', 'degree'),
        material=Material.carbon_fiber(), registry=ColorRegistry(),
    )
    part.subd_hull(cage=SubDCage.from_box(90.0, 50.0, 40.0), subdivisions=1, to_brep=False, name='Hull')

    m1 = tessellate_part_for_viewport(part, linear_deflection_mm=0.5)
    assert m1 is not None and m1.n_triangles > 10
    npz_files = list(cache_dir.glob('*.npz'))
    assert len(npz_files) == 1

    # Clear in-memory LRU and monkeypatch SubD fallback to explode if called
    clear_viewport_occ_cache()
    import kenforma.ui.gl._occ_mesh_fallback as fb_mod
    monkeypatch.setattr(fb_mod, '_subd_fallback_mesh', lambda *_a, **_k: (_ for _ in ()).throw(AssertionError('re-tessellated')))

    m2 = tessellate_part_for_viewport(part, linear_deflection_mm=0.5)
    assert m2 is not None
    assert m2.n_triangles == m1.n_triangles
    assert np.allclose(m2.vertices_m, m1.vertices_m)
    assert np.array_equal(m2.indices, m1.indices)
    assert m2.albedo == m1.albedo


@pytest.mark.occ
def test_complex_opaque_leaf_routes_to_occ_and_skips_sdf_while_simple_stays_sdf(
    tmp_path: Path, monkeypatch,
) -> None:
    """Live OCC (#201): >16-feature opaque leaf routes to OCC + skips SDF; <=16-feature stays SDF."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.ui.gl.viewport import KenformaGLViewport

    monkeypatch.setenv('KENFORMA_DISABLE_VIEWPORT_CACHE', '1')
    clear_viewport_occ_cache()

    # Complex part with 18 solid features (> ASSEMBLY_OCC_COMPLEXITY_THRESHOLD = 16)
    complex_file = tmp_path / 'complex_panel.kenforma'
    complex_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='ComplexPanel', units=UnitSystem('mm', 'degree'), "
        "material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane, name='base_sk')\n"
        "def base_sk(s):\n"
        "    s.polyline([(0*mm,0*mm),(200*mm,0*mm),(200*mm,80*mm),(0*mm,80*mm)], name='p')\n"
        "    return s\n"
        "part.extrude(base_sk, depth=15*mm, name='Base')\n"
        "for i in range(17):\n"
        "    @part.sketch(part.XY_plane, name=f'boss_{i}')\n"
        "    def _b(s, _i=i):\n"
        "        x0 = 5.0 + _i * 11.0\n"
        "        s.polyline([(x0*mm,10*mm),((x0+6)*mm,10*mm),((x0+6)*mm,20*mm),(x0*mm,20*mm)], name='r')\n"
        "        return s\n"
        "    part.extrude(_b, depth=22*mm, name=f'Rib_{i}')\n",
        encoding='utf-8',
    )

    simple_file = tmp_path / 'simple_block.kenforma'
    simple_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='SimpleBlock', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm,0*mm),(40*mm,0*mm),(40*mm,40*mm),(0*mm,40*mm)], name='p')\n"
        "    return s\n"
        "part.extrude(sk, depth=20*mm, name='Block')\n",
        encoding='utf-8',
    )

    asm = Assembly(name='ComplexityAsm', units=UnitSystem('mm', 'degree'))
    c_inst = asm.insert(str(complex_file), name='panel_0')
    c_inst.set_pose(tx=0 * mm, ty=0 * mm, tz=0 * mm)
    s_inst = asm.insert(str(simple_file), name='block_0')
    s_inst.set_pose(tx=250 * mm, ty=0 * mm, tz=0 * mm)
    assert part_solid_feature_count(c_inst.part) > ASSEMBLY_OCC_COMPLEXITY_THRESHOLD
    assert part_solid_feature_count(s_inst.part) <= ASSEMBLY_OCC_COMPLEXITY_THRESHOLD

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

        def _rebuild_shader(self) -> None: pass
        def update(self) -> None: pass
        def context(self): return None

    host = _Host()
    KenformaGLViewport.load_assembly(host, asm)
    assert host._imported_meshes is not None
    assert len(host._imported_meshes.meshes) == 1
    assert host._imported_meshes.meshes[0].feature_name.startswith('panel_0.')
    # Only simple block_0 stays in SDF transforms (panel_0 slot is None/skipped!)
    active_xforms = [r for r in (host._transforms_pending or ()) if r is not None]
    assert len(active_xforms) == 1


@pytest.mark.occ
def test_angled_datum_cut_extrude_clears_undrawn_notice_when_occ_tessellates(
    tmp_path: Path, monkeypatch,
) -> None:
    """Live OCC (#203): plane_through_axis(X, 30 deg) + cut_extrude clears remaining_undrawn."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    monkeypatch.setenv('KENFORMA_DISABLE_VIEWPORT_CACHE', '1')
    clear_viewport_occ_cache()

    part_file = tmp_path / 'tilted_cut.kenforma'
    part_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, degree, mm\n"
        "part = Part(name='TiltedCut', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane, name='base_sk')\n"
        "def base_sk(s):\n"
        "    s.polyline([(-25*mm,-25*mm),(25*mm,-25*mm),(25*mm,25*mm),(-25*mm,25*mm)], name='p')\n"
        "    return s\n"
        "part.extrude(base_sk, depth=30*mm, name='Block')\n"
        "p_tilt = part.plane_through_axis(part.axis.X, angle=30.0 * degree, name='Tilt30')\n"
        "@part.sketch(p_tilt, name='hole_sk')\n"
        "def hole_sk(s):\n"
        "    s.circle(s.point(0*mm, 15*mm), 6*mm, name='c')\n"
        "    return s\n"
        "part.cut_extrude(hole_sk, depth=60*mm, symmetric=True, name='TiltedHole')\n",
        encoding='utf-8',
    )

    asm = Assembly(name='TiltedAsm', units=UnitSystem('mm', 'degree'))
    inst = asm.insert(str(part_file), name='block_0')
    part = inst.part

    # Single-part path
    c1 = GlslSdfCompiler()
    c1.compile(part)
    assert any(r[1] == 'cut_extrude' and 'angled datum plane' in r[2] for r in c1.last_undrawn)
    mesh, rem1 = resolve_part_occ_fallback(part, c1.last_undrawn)
    assert mesh is not None and mesh.n_triangles > 20
    assert rem1 == []

    # Assembly path
    c2 = GlslSdfCompiler()
    c2.update_assembly(asm)
    asm_meshes, rem2 = collect_assembly_occ_fallback(asm, c2.last_undrawn)
    assert not asm_meshes.is_empty()
    assert rem2 == []
