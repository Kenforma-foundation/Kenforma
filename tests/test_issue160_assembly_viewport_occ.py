"""Tests for Issue #160: Assembly & single-part desktop viewport OCC/Sub-D mesh fallback."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.geometry.subd_cage import SubDCage
from kenforma.part import Material, Part
from kenforma.ui.gl._occ_mesh_fallback import (
    clear_viewport_occ_cache,
    viewport_occ_cache_size,
)
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.imported_mesh import (
    collect_assembly_imported_meshes,
    collect_imported_meshes,
    filter_resolved_part_undrawn,
)
from kenforma.units import UnitSystem, degree, mm


def _write_subd_part_file(path: Path, name: str = 'SubDHull') -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.geometry.subd_cage import SubDCage\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "part.subd_hull(cage=SubDCage.from_box(80.0, 50.0, 40.0), subdivisions=1, to_brep=False, name='Hull')\n",
        encoding='utf-8',
    )
    return path


def _write_yz_circle_part_file(path: Path, name: str = 'YZHub', radius_mm: float = 20.0) -> Path:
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
        f"    s.circle(c, {radius_mm} * mm, name='od')\n"
        f"    s.circle(c, {radius_mm * 0.4} * mm, name='id')\n"
        "    return s\n"
        "part.extrude(sk, depth=40.0 * mm, name='Hub')\n",
        encoding='utf-8',
    )
    return path


def _write_multiloop_flange_file(path: Path, name: str = 'BellFlange') -> Path:
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "import math\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane)\n"
        "def sk(s):\n"
        "    s.circle(s.point(0.0 * mm, 0.0 * mm), 120.0 * mm, name='od')\n"
        "    s.circle(s.point(0.0 * mm, 0.0 * mm), 75.0 * mm, name='bore')\n"
        "    for i in range(12):\n"
        "        a = i * (2.0 * math.pi / 12.0)\n"
        "        s.circle(s.point(98.0 * math.cos(a) * mm, 98.0 * math.sin(a) * mm), "
        "5.5 * mm, name=f'bolt_{i}')\n"
        "    return s\n"
        "part.extrude(sk, depth=18.0 * mm, name='Flange')\n",
        encoding='utf-8',
    )
    return path


def test_assembly_fallback_zero_eager_occ_imports() -> None:
    code = (
        "import sys; "
        "import kenforma.ui.gl.imported_mesh, kenforma.ui.gl._occ_mesh_fallback, "
        "kenforma.ui.gl.compiler; "
        "bad = [m for m in sys.modules if m.startswith('OCC')]; "
        "assert not bad, f'Forbidden eager OCC imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_plain_subd_assembly_world_transform_dedup_and_notice_clearing(tmp_path: Path) -> None:
    """Plain-tier (zero OCC): SubDCage assembly produces world-placed meshes and clears undrawn."""
    clear_viewport_occ_cache()
    subd_file = _write_subd_part_file(tmp_path / 'hull.kenforma')

    asm = Assembly(name='SubDAsm', units=UnitSystem('mm', 'degree'))
    asm.insert(str(subd_file), name='hull_a').set_pose(tx=0.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    asm.insert(str(subd_file), name='hull_b').set_pose(
        tx=250.0 * mm, ty=0.0 * mm, tz=0.0 * mm, rz=90.0 * degree,
    )

    compiler = GlslSdfCompiler()
    compiler.update_assembly(asm)
    meshes, remaining = collect_assembly_imported_meshes(asm, compiler.last_undrawn)

    assert not meshes.is_empty()
    assert len(meshes.meshes) == 2
    assert meshes.n_triangles > 20
    assert remaining == []
    assert viewport_occ_cache_size() == 1
    assert meshes.meshes[1].bbox_si[0][0] - meshes.meshes[0].bbox_si[0][0] > 0.15


def test_viewport_load_part_and_load_assembly_populate_imported_meshes(tmp_path: Path) -> None:
    """Unbound KenformaGLViewport.load_part & load_assembly populate _imported_meshes."""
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

    clear_viewport_occ_cache()
    subd_part = Part(
        name='SingleHull', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry(),
    )
    subd_part.subd_hull(cage=SubDCage.from_box(60.0, 40.0, 30.0), subdivisions=1, to_brep=False, name='Hull')

    host = _Host()
    KenformaGLViewport.load_part(host, subd_part)
    assert host._imported_meshes is not None and not host._imported_meshes.is_empty()
    assert host.notices[-1] == []

    subd_file = _write_subd_part_file(tmp_path / 'asm_hull.kenforma')
    asm = Assembly(name='ViewportSubDAsm', units=UnitSystem('mm', 'degree'))
    asm.insert(str(subd_file), name='body_0').set_pose(tx=100.0 * mm, ty=0.0 * mm, tz=0.0 * mm)

    KenformaGLViewport.load_assembly(host, asm)
    assert host._imported_meshes is not None and len(host._imported_meshes.meshes) == 1
    assert host.notices[-1] == []

    kept = filter_resolved_part_undrawn(
        subd_part, [('Loft1', 'loft', 'unsupported'), ('Hull', 'subd_hull', 'mesh')],
        host._imported_meshes,
    )
    assert kept == [('Loft1', 'loft', 'unsupported')]


@pytest.mark.occ
def test_mixed_assembly_subd_step_yz_circle_multiloop_and_repeated_hubs(tmp_path: Path) -> None:
    """Live OCC: Assembly with SubD, import_step, YZ circle, 14-circle flange, 6x hubs, nested subasm."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    clear_viewport_occ_cache()

    seed = Part(
        name='StepSeed', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry(),
    )

    @seed.sketch(seed.YZ_plane)
    def seed_sk(s):
        s.circle(s.point(0.0 * mm, 0.0 * mm), 15.0 * mm, name='od')
        return s

    seed.extrude(seed_sk, depth=30.0 * mm, name='Pin')
    step_path = tmp_path / 'pin.step'
    assert seed.export_step(step_path).success

    step_part_file = tmp_path / 'imported_pin.kenforma'
    step_part_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem\n"
        "part = Part(name='ImportedPin', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        f"part.import_step({str(step_path)!r}, name='Body')\n",
        encoding='utf-8',
    )

    subd_file = _write_subd_part_file(tmp_path / 'hull.kenforma')
    yz_file = _write_yz_circle_part_file(tmp_path / 'shaft.kenforma', name='YZShaft', radius_mm=24.0)
    flange_file = _write_multiloop_flange_file(tmp_path / 'flange.kenforma')
    hub_file = _write_yz_circle_part_file(tmp_path / 'hub.kenforma', name='PlanetaryHub', radius_mm=18.0)

    sub_asm_file = tmp_path / 'sub_drive.kenasm'
    sub_asm_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem, mm\n"
        "assembly = Assembly(name='SubDrive', units=UnitSystem('mm', 'degree'))\n"
        f"assembly.insert({str(hub_file)!r}, name='nested_hub').set_pose("
        "tx=0.0 * mm, ty=0.0 * mm, tz=80.0 * mm)\n",
        encoding='utf-8',
    )

    asm = Assembly(name='MixedVehicleAsm', units=UnitSystem('mm', 'degree'))
    asm.insert(str(subd_file), name='body_shell').set_pose(tx=0.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    asm.insert(str(step_part_file), name='step_pin').set_pose(tx=120.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    asm.insert(str(yz_file), name='yz_shaft').set_pose(tx=240.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    asm.insert(str(flange_file), name='bell_flange').set_pose(tx=360.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    for i in range(6):
        asm.insert(str(hub_file), name=f'hub_{i}').set_pose(
            tx=float(i * 60.0) * mm, ty=150.0 * mm, tz=0.0 * mm,
        )
    asm.insert_assembly(str(sub_asm_file), name='sub_drive')

    compiler = GlslSdfCompiler()
    compiler.update_assembly(asm)
    assert len(compiler.last_undrawn) >= 1

    meshes, remaining = collect_assembly_imported_meshes(asm, compiler.last_undrawn)
    assert not meshes.is_empty()
    assert len(meshes.meshes) == 11
    assert remaining == []
    assert viewport_occ_cache_size() <= 5

    flange_part = asm.get_instance('bell_flange').part
    c_single = GlslSdfCompiler()
    c_single.compile(flange_part)
    single_meshes = collect_imported_meshes(flange_part, undrawn=c_single.last_undrawn)
    assert not single_meshes.is_empty()
    assert filter_resolved_part_undrawn(flange_part, c_single.last_undrawn, single_meshes) == []
