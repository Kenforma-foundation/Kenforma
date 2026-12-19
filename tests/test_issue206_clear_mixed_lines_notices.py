"""Regression tests for Issue #206: clear stale mixed-lines notices on OCC assembly leaves."""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.ui.gl._occ_mesh_fallback import (
    clear_viewport_occ_cache,
    collect_assembly_occ_fallback,
)
from kenforma.ui.gl._viewport_mesh_disk_cache import is_preserved_undrawn_row
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm

_MIXED_PART_SRC = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='BracketPlate',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)


def _square_lines(sk, x0, y0, size):
    pts = [
        sk.point((x0 + dx) * mm, (y0 + dy) * mm)
        for dx, dy in ((0.0, 0.0), (size, 0.0), (size, size), (0.0, size))
    ]
    for i in range(4):
        sk.line(pts[i], pts[(i + 1) % 4])


@part.sketch(part.XY_plane, name='pad_sk')
def pad_sk(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (60.0 * mm, 0.0 * mm),
         (60.0 * mm, 60.0 * mm), (0.0 * mm, 60.0 * mm)],
        name='pad_outline',
    )
    return sk


part.extrude(pad_sk, depth=10.0 * mm, name='Pad')


@part.sketch(part.offset_plane(part.XY_plane, 10.0 * mm), name='base_sk')
def base_sk(sk):
    _square_lines(sk, 0.0, 0.0, 60.0)
    c = sk.point(15.0 * mm, 15.0 * mm, name='c_base')
    sk.circle(c, 5.0 * mm, name='base_hole')
    return sk


part.extrude(base_sk, depth=10.0 * mm, name='BaseBoss')


@part.sketch(part.offset_plane(part.XY_plane, 20.0 * mm), name='pocket_sk')
def pocket_sk(sk):
    _square_lines(sk, 28.0, 28.0, 24.0)
    c = sk.point(40.0 * mm, 40.0 * mm, name='c_pkt')
    sk.circle(c, 4.0 * mm, name='pkt_island')
    return sk


part.cut_extrude(pocket_sk, depth=6.0 * mm, direction=-1, name='TopPocket')
"""


def test_is_preserved_undrawn_row_assembly_vs_single_part() -> None:
    mixed = "sketch 'base_sk': lines mixed with circles or arcs"
    angled = "sketch on angled datum plane"

    # Single-part mode preserves mixed-lines (test_gl_extrude_undrawn_profiles)
    assert is_preserved_undrawn_row("extrude", mixed) is True
    assert is_preserved_undrawn_row("cut_extrude", mixed) is True
    assert is_preserved_undrawn_row("extrude", angled) is True
    assert is_preserved_undrawn_row("cut_extrude", angled) is False

    # Assembly mode clears mixed-lines once OCC tessellation succeeds (#206)
    assert is_preserved_undrawn_row("extrude", mixed, assembly_mode=True) is False
    assert is_preserved_undrawn_row("cut_extrude", mixed, assembly_mode=True) is False
    assert is_preserved_undrawn_row("extrude", angled, assembly_mode=True) is True
    assert is_preserved_undrawn_row("cut_extrude", angled, assembly_mode=True) is False


@pytest.mark.occ
def test_assembly_occ_fallback_clears_mixed_lines_extrude_and_cut_extrude(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    monkeypatch.setenv("KENFORMA_DISABLE_VIEWPORT_CACHE", "1")
    clear_viewport_occ_cache()

    part_path = tmp_path / "bracket_plate.kenforma"
    part_path.write_text(_MIXED_PART_SRC, encoding="utf-8")

    asm = Assembly(name="Chassis", units=UnitSystem(length=mm, angle=degree))
    asm.insert(str(part_path), name="Bracket_L")

    compiler = GlslSdfCompiler(occ_fallback=False)
    compiler.compile_assembly(asm)
    undrawn = list(compiler.last_undrawn)
    assert any(
        kind == "extrude" and "lines mixed with circles or arcs" in reason
        for _n, kind, reason in undrawn
    ), f"Expected mixed-lines extrude notice, got {undrawn!r}"
    assert any(
        kind == "cut_extrude" and "lines mixed with circles or arcs" in reason
        for _n, kind, reason in undrawn
    ), f"Expected mixed-lines cut_extrude notice, got {undrawn!r}"

    mesh_set, remaining = collect_assembly_occ_fallback(asm, undrawn)
    assert not mesh_set.is_empty()
    assert len(mesh_set.meshes) == 1
    assert len(mesh_set.meshes[0].indices) > 0
    assert remaining == []
