"""Tests for Issue #181: SketchLine revolve GLSL emission and last_undrawn fallback."""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.ui.gl._occ_mesh_fallback import clear_viewport_occ_cache
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.imported_mesh import (
    collect_assembly_imported_meshes,
    collect_imported_meshes,
)
from kenforma.units import UnitSystem, degree, mm


def _make_issue181_repro_part() -> Part:
    """Exact Issue #181 repro: XZ_plane 4-line polygon revolve around Z + XY lug."""
    p = Part(
        name='TireCarcass',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XZ_plane, name='sk_prof')
    def sk_prof(s):
        ps = [
            s.point(200.0 * mm, -80.0 * mm),
            s.point(360.0 * mm, -80.0 * mm),
            s.point(360.0 * mm, 80.0 * mm),
            s.point(200.0 * mm, 80.0 * mm),
        ]
        for i in range(len(ps)):
            s.line(ps[i], ps[(i + 1) % len(ps)])
        return s

    p.revolve(sk_prof, axis='Z', angle=360.0 * degree, name='CarcassRevolve')

    @p.sketch(p.XY_plane, name='lug_sk')
    def lug_sk(s):
        s.polyline(
            [
                (355.0 * mm, -10.0 * mm),
                (370.0 * mm, -10.0 * mm),
                (370.0 * mm, 10.0 * mm),
                (355.0 * mm, 10.0 * mm),
            ],
            name='lug',
        )
        return s

    p.extrude(lug_sk, depth=20.0 * mm, name='Lug')
    return p


def _make_mixed_line_arc_revolve_part() -> Part:
    """Revolve profile with 3 lines + 1 arc (unsupported by SDF polygon walk)."""
    p = Part(
        name='MixedRev',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XZ_plane, name='mixed_sk')
    def mixed_sk(s):
        a = s.point(20.0 * mm, 0.0 * mm)
        b = s.point(40.0 * mm, 0.0 * mm)
        c = s.point(40.0 * mm, 20.0 * mm)
        d = s.point(20.0 * mm, 20.0 * mm)
        s.line(a, b)
        s.line(b, c)
        s.line(c, d)
        s.arc(s.point(20.0 * mm, 10.0 * mm), 10.0 * mm, 90.0 * degree, 270.0 * degree)
        return s

    p.revolve(mixed_sk, axis='Z', angle=360.0 * degree, name='ArcRev')
    return p


def test_revolve_sketch_line_polygon_emits_glsl_and_zero_undrawn() -> None:
    """Plain-tier: Issue #181 SketchLine polygon revolve emits GLSL directly with last_undrawn==[]."""
    p = _make_issue181_repro_part()
    compiler = GlslSdfCompiler(occ_fallback=False)
    glsl = compiler.compile(p)

    assert 'length(p.xy)' in glsl
    assert '0.200000' in glsl and '0.360000' in glsl
    assert compiler.last_undrawn == []


def test_unsupported_revolve_records_last_undrawn_never_silently_dropped() -> None:
    """Plain-tier: mixed line+arc and multi-loop line revolves record last_undrawn."""
    p_arc = _make_mixed_line_arc_revolve_part()
    c1 = GlslSdfCompiler(occ_fallback=False)
    c1.compile(p_arc)
    assert len(c1.last_undrawn) == 1
    assert c1.last_undrawn[0][0] == 'ArcRev'
    assert c1.last_undrawn[0][1] == 'revolve'

    # Two disjoint line loops in one revolve sketch also record last_undrawn
    p_two = Part(
        name='TwoLoopRev', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry(),
    )

    @p_two.sketch(p_two.XZ_plane, name='two_sk')
    def two_sk(s):
        for r0 in (20.0, 50.0):
            pts = [
                s.point(r0 * mm, 0.0 * mm),
                s.point((r0 + 10.0) * mm, 0.0 * mm),
                s.point((r0 + 10.0) * mm, 15.0 * mm),
                s.point(r0 * mm, 15.0 * mm),
            ]
            for i in range(4):
                s.line(pts[i], pts[(i + 1) % 4])
        return s

    p_two.revolve(two_sk, axis='Z', angle=360.0 * degree, name='DualRings')
    c2 = GlslSdfCompiler(occ_fallback=False)
    c2.compile(p_two)
    assert len(c2.last_undrawn) == 1
    assert c2.last_undrawn[0][0] == 'DualRings'
    assert c2.last_undrawn[0][1] == 'revolve'


@pytest.mark.occ
def test_unsupported_revolve_triggers_occ_fallback_in_part_and_assembly(tmp_path: Path) -> None:
    """Live OCC: unemitted revolve triggers collect_imported_meshes & assembly OCC fallback."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    clear_viewport_occ_cache()

    part_file = tmp_path / 'two_ring.kenforma'
    part_file.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, degree, mm\n"
        "part = Part(name='TwoRing', units=UnitSystem('mm', 'degree'), "
        "material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XZ_plane, name='two_sk')\n"
        "def two_sk(s):\n"
        "    for r0 in (20.0, 50.0):\n"
        "        pts = [s.point(r0*mm, 0*mm), s.point((r0+10)*mm, 0*mm), "
        "s.point((r0+10)*mm, 15*mm), s.point(r0*mm, 15*mm)]\n"
        "        for i in range(4):\n"
        "            s.line(pts[i], pts[(i+1)%4])\n"
        "    return s\n"
        "part.revolve(two_sk, axis='Z', angle=360*degree, name='DualRings')\n",
        encoding='utf-8',
    )

    asm = Assembly(name='RingAsm', units=UnitSystem('mm', 'degree'))
    asm.insert(str(part_file), name='rings_0').set_pose(tx=0.0 * mm, ty=0.0 * mm, tz=0.0 * mm)

    c_asm = GlslSdfCompiler(occ_fallback=False)
    c_asm.update_assembly(asm)
    assert len(c_asm.last_undrawn) == 1

    meshes, remaining = collect_assembly_imported_meshes(asm, c_asm.last_undrawn)
    assert not meshes.is_empty()
    assert len(meshes.meshes) == 1
    assert remaining == []

    single_part = asm.get_instance('rings_0').part
    single_meshes = collect_imported_meshes(single_part)
    assert not single_meshes.is_empty()
