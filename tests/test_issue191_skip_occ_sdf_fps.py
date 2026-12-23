"""Tests for Issue #191: Skip SDF raymarching for OCC-resolved leaves + cross-subasm parse cache."""

from __future__ import annotations

from pathlib import Path
import re

import pytest

from kenforma.assembly import Assembly
from kenforma.ui.gl._occ_mesh_fallback import clear_viewport_occ_cache
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, mm


def _write_box_part(path: Path, name: str = 'PureBox') -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm, 0*mm), (50*mm, 0*mm), (50*mm, 30*mm), (0*mm, 30*mm)], name='b')\n"
        "    return s\n"
        "part.extrude(sk, depth=20.0 * mm, name='Box')\n",
        encoding='utf-8',
    )
    return path


def _write_subd_part(path: Path, name: str = 'SubDBody') -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.geometry.subd_cage import SubDCage\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.carbon_fiber(), registry=ColorRegistry())\n"
        "part.subd_hull(cage=SubDCage.from_box(80.0, 50.0, 40.0), subdivisions=1, to_brep=False, name='Hull')\n",
        encoding='utf-8',
    )
    return path


def _write_yz_circle_part(path: Path, name: str = 'YZHub') -> Path:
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
        "    s.circle(c, 20.0 * mm, name='od')\n"
        "    s.circle(c, 8.0 * mm, name='id')\n"
        "    return s\n"
        "part.extrude(sk, depth=35.0 * mm, name='Hub')\n",
        encoding='utf-8',
    )
    return path


def _make_viewport_host():
    from kenforma.ui.gl.viewport import KenformaGLViewport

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

    return _Host()


def test_cross_subassembly_parse_cache_executes_shared_part_once(tmp_path: Path) -> None:
    """Shared .kenforma across 3 nested subassemblies executes once, with independent copies."""
    counter_file = tmp_path / 'exec_count.txt'
    counter_file.write_text('0', encoding='utf-8')

    shared_part = tmp_path / 'shared_bracket.kenforma'
    shared_part.write_text(
        "# Classification: UNCONTROLLED\n"
        "from pathlib import Path\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"_cf = Path({str(counter_file)!r})\n"
        "_cf.write_text(str(int(_cf.read_text(encoding='utf-8')) + 1), encoding='utf-8')\n"
        "part = Part(name='SharedBracket', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.polyline([(0*mm, 0*mm), (40*mm, 0*mm), (40*mm, 20*mm), (0*mm, 20*mm)], name='p')\n"
        "    return s\n"
        "part.extrude(sk, depth=10.0 * mm, name='Pad')\n",
        encoding='utf-8',
    )

    sub_paths = []
    for k in range(3):
        sp = tmp_path / f'sub_{k}.kenasm'
        sp.write_text(
            "# Classification: UNCONTROLLED\n"
            "from kenforma.assembly import Assembly\n"
            "from kenforma.units import UnitSystem, mm\n"
            f"assembly = Assembly(name='Sub{k}', units=UnitSystem('mm', 'degree'))\n"
            f"assembly.insert({str(shared_part)!r}, name='b0').set_pose(tx=0*mm, ty=0*mm, tz=0*mm)\n"
            f"assembly.insert({str(shared_part)!r}, name='b1').set_pose(tx=60*mm, ty=0*mm, tz=0*mm)\n",
            encoding='utf-8',
        )
        sub_paths.append(sp)

    master = Assembly(name='Master', units=UnitSystem('mm', 'degree'))
    for k, sp in enumerate(sub_paths):
        master.insert_assembly(str(sp), name=f's{k}').set_pose(
            tx=0 * mm, ty=float(k * 80) * mm, tz=0 * mm,
        )

    assert int(counter_file.read_text(encoding='utf-8')) == 1

    # Verify instances received independent Part copies (mutating one does not mutate another)
    leaves = [inst for sub in master.subassemblies for inst in sub.assembly.instances]
    assert len(leaves) == 6
    assert leaves[0].part is not leaves[1].part
    assert leaves[0].part is not leaves[2].part


def test_load_assembly_skips_sdf_for_subd_occ_resolved_instances_plain(tmp_path: Path) -> None:
    """Plain-tier: 20 SubD instances + 2 pure-SDF boxes -> GLSL emits SDF ONLY for the 2 boxes."""
    from kenforma.ui.gl.viewport import KenformaGLViewport

    clear_viewport_occ_cache()
    box_f = _write_box_part(tmp_path / 'box.kenforma')
    subd_f = _write_subd_part(tmp_path / 'subd.kenforma')

    asm = Assembly(name='MixedPlain', units=UnitSystem('mm', 'degree'))
    for i in range(20):
        asm.insert(str(subd_f), name=f'hull_{i}').set_pose(
            tx=float(i * 100) * mm, ty=0 * mm, tz=0 * mm,
        )
    asm.insert(str(box_f), name='box_0').set_pose(tx=0 * mm, ty=200 * mm, tz=0 * mm)
    asm.insert(str(box_f), name='box_1').set_pose(tx=100 * mm, ty=200 * mm, tz=0 * mm)

    host = _make_viewport_host()
    framed = KenformaGLViewport.load_assembly(host, asm)
    assert framed is True
    assert host._imported_meshes is not None
    assert len(host._imported_meshes.meshes) == 20
    assert len(host._assembly_instances) == 22

    # Only the 2 pure-SDF boxes have active SDF transforms (20 SubD slots are None/empty!)
    active_xforms = [r for r in (host._transforms_pending or ()) if r is not None]
    assert len(active_xforms) == 2
    partdefs = re.findall(r'float\s+sdf_partdef_(\d+)\s*\(', host._sdf_glsl)
    assert len(partdefs) == 1


@pytest.mark.occ
def test_load_assembly_skips_sdf_for_20_occ_leaves_and_keeps_2_pure_sdf_leaves(tmp_path: Path) -> None:
    """Live OCC: 20 YZ-circle hubs (OCC fallback) + 2 pure-SDF boxes -> GLSL has only 2 SDF leaves."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.ui.gl.viewport import KenformaGLViewport

    clear_viewport_occ_cache()
    box_f = _write_box_part(tmp_path / 'box.kenforma')
    hub_f = _write_yz_circle_part(tmp_path / 'hub.kenforma')

    asm = Assembly(name='MixedOCC', units=UnitSystem('mm', 'degree'))
    for i in range(20):
        asm.insert(str(hub_f), name=f'hub_{i}').set_pose(
            tx=float(i * 80) * mm, ty=0 * mm, tz=0 * mm,
        )
    asm.insert(str(box_f), name='box_0').set_pose(tx=0 * mm, ty=150 * mm, tz=0 * mm)
    asm.insert(str(box_f), name='box_1').set_pose(tx=100 * mm, ty=150 * mm, tz=0 * mm)

    host = _make_viewport_host()
    framed = KenformaGLViewport.load_assembly(host, asm)
    assert framed is True
    assert host._imported_meshes is not None
    assert len(host._imported_meshes.meshes) == 20
    assert host.notices[-1] == []

    # Active SDF transforms == 2 (only box_0 and box_1, NOT the 20 OCC-resolved hubs!)
    active_xforms = [r for r in (host._transforms_pending or ()) if r is not None]
    assert len(active_xforms) == 2
    partdefs = re.findall(r'float\s+sdf_partdef_(\d+)\s*\(', host._sdf_glsl)
    assert len(partdefs) == 1
