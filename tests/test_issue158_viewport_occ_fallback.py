"""Tests for Issue #158: Live-OCC B-Rep tessellation fallback in desktop viewport compiler."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.ui.gl._occ_mesh_fallback import (
    clear_viewport_occ_cache,
    viewport_occ_cache_size,
)
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.imported_mesh import collect_imported_meshes
from kenforma.units import UnitSystem, mm


def _make_yz_circle_part(name: str = 'YZShaft') -> Part:
    p = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.YZ_plane, name='yz_sk')
    def sk(s):
        c = s.point(0.0 * mm, 0.0 * mm)
        s.circle(c, 25.0 * mm, name='shaft_od')
        s.circle(c, 10.0 * mm, name='shaft_id')
        return s

    p.extrude(sk, depth=80.0 * mm, name='Shaft')
    return p


def _make_multiloop_flange_part(name: str = 'SAE3BellFlange') -> Part:
    p = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XY_plane, name='flange_sk')
    def sk(s):
        s.circle(s.point(0.0 * mm, 0.0 * mm), 120.0 * mm, name='od')
        s.circle(s.point(0.0 * mm, 0.0 * mm), 75.0 * mm, name='bore')
        # 12 bolt holes around PCD -> 14 total circles in one sketch
        for idx in range(12):
            ang = idx * (2.0 * np.pi / 12.0)
            cx = 98.0 * float(np.cos(ang)) * mm
            cy = 98.0 * float(np.sin(ang)) * mm
            s.circle(s.point(cx, cy), 5.5 * mm, name=f'bolt_{idx}')
        return s

    p.extrude(sk, depth=18.0 * mm, name='Flange')
    return p


def test_compiler_zero_eager_occ_imports() -> None:
    code = (
        "import sys; "
        "import kenforma.ui.gl.compiler, kenforma.ui.gl._occ_mesh_fallback; "
        "bad = [m for m in sys.modules if m.startswith('OCC')]; "
        "assert not bad, f'Forbidden eager OCC imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_yz_circle_and_multiloop_flange_resolve_with_zero_undrawn_via_occ() -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    clear_viewport_occ_cache()

    # 1. YZ-plane circle extrude
    yz_part = _make_yz_circle_part()
    c_yz = GlslSdfCompiler(occ_fallback=True)
    c_yz.compile(yz_part)
    assert c_yz.last_undrawn == []
    assert c_yz.last_occ_fallback_mesh is not None
    assert c_yz.last_occ_fallback_mesh.n_triangles > 20
    assert c_yz.last_occ_fallback_mesh.normals.shape == (c_yz.last_occ_fallback_mesh.n_triangles, 3)

    # 2. Multi-loop sketch (14 circles like sae3_bell_flange)
    flange = _make_multiloop_flange_part()
    c_fl = GlslSdfCompiler(occ_fallback=True)
    c_fl.compile(flange)
    assert c_fl.last_undrawn == []
    assert c_fl.last_occ_fallback_mesh is not None
    assert c_fl.last_occ_fallback_mesh.n_triangles > 100

    # collect_imported_meshes surfaces the fallback mesh for viewport.py automatically
    overlay = collect_imported_meshes(flange)
    assert not overlay.is_empty()
    assert overlay.n_triangles > 100

    # Default GlslSdfCompiler() preserves SDF-only last_undrawn contract
    c_default = GlslSdfCompiler()
    c_default.compile(flange)
    assert len(c_default.last_undrawn) >= 1


@pytest.mark.occ
def test_import_step_and_repeated_assembly_instances_cached_with_zero_undrawn(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    clear_viewport_occ_cache()

    # Export a STEP file, then build a part that imports it via import_step
    src_part = _make_yz_circle_part('StepSeed')
    step_path = tmp_path / 'seed.step'
    exp = src_part.export_step(step_path)
    assert exp.success

    imp_part = Part(
        name='ImportedHub',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    imp_part.import_step(str(step_path), name='Body')
    c_imp = GlslSdfCompiler(occ_fallback=True)
    c_imp.compile(imp_part)
    assert c_imp.last_undrawn == []
    assert c_imp.last_occ_fallback_mesh is not None
    assert c_imp.last_occ_fallback_mesh.n_triangles > 20

    # Multi-part Assembly with 4 repeated instances of a YZ-circle part
    hub_file = tmp_path / 'hub.kenforma'
    hub_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        "part = Part(name='PlanetaryHub', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.YZ_plane)\n"
        "def sk(s):\n"
        "    c = s.point(0.0 * mm, 0.0 * mm)\n"
        "    s.circle(c, 20.0 * mm, name='od')\n"
        "    s.circle(c, 8.0 * mm, name='id')\n"
        "    return s\n"
        "part.extrude(sk, depth=40.0 * mm, name='Hub')\n",
        encoding='utf-8',
    )
    clear_viewport_occ_cache()
    asm = Assembly(name='DriveAssembly', units=UnitSystem('mm', 'degree'))
    for i in range(4):
        inst = asm.insert(str(hub_file), name=f'hub_{i}')
        inst.set_pose(tx=float(i * 60.0) * mm, ty=0.0 * mm, tz=0.0 * mm)

    c_asm = GlslSdfCompiler(occ_fallback=True)
    c_asm.compile_assembly(asm)
    assert c_asm.last_undrawn == []
    # All 4 repeated instances share 1 cached tessellation entry
    assert viewport_occ_cache_size() == 1
