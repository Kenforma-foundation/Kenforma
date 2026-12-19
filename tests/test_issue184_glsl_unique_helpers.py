"""Tests for Issue #184: GlslSdfCompiler namespaces _op<N> & _poly<N> per partdef."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from kenforma.assembly import Assembly
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, mm

_GLSL_FUNC_DEF_RE = re.compile(
    r'^\s*(?:float|vec[234]|void|int)\s+(_\w+|seed_\w+|sdf_loft_\w+|sdf_partdef_\d+)\s*\(',
    re.MULTILINE,
)


def _write_rail_part(path: Path, name: str, length_mm: float, cut_x_mm: float, n_cuts: int = 4) -> Path:
    """Rail part with non-rectangular polygon cuts + YZ cylinder cut that emit _op<N> & _poly<N>."""
    path.write_text(
        "# Classification: UNCONTROLLED\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n"
        f"part = Part(name={name!r}, units=UnitSystem('mm', 'degree'), "
        "material=Material.steel(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane, name='rail_sk')\n"
        "def rail_sk(s):\n"
        f"    s.polyline([(0*mm, 0*mm), ({length_mm}*mm, 0*mm), "
        f"({length_mm}*mm, 60*mm), (0*mm, 60*mm)], name='rail')\n"
        "    return s\n"
        "part.extrude(rail_sk, depth=40.0 * mm, name='Rail')\n"
        f"for idx in range({n_cuts}):\n"
        f"    cx = {cut_x_mm} + idx * 12.0\n"
        "    @part.sketch(part.XY_plane, name=f'hex_cut_{idx}')\n"
        "    def _hex(s, _cx=cx):\n"
        "        s.polyline([\n"
        "            ((_cx - 2.5)*mm, 18*mm), ((_cx + 2.5)*mm, 18*mm),\n"
        "            ((_cx + 3.5)*mm, 30*mm), ((_cx + 2.5)*mm, 42*mm),\n"
        "            ((_cx - 2.5)*mm, 42*mm), ((_cx - 3.5)*mm, 30*mm),\n"
        "        ], name='hex')\n"
        "        return s\n"
        "    part.cut_extrude(_hex, depth=40.0 * mm, name=f'HexCut_{idx}')\n"
        "@part.sketch(part.YZ_plane, name='side_hole_sk')\n"
        "def side_hole_sk(s):\n"
        "    s.circle(s.point(30.0 * mm, 20.0 * mm), 6.0 * mm, name='bolt')\n"
        "    return s\n"
        "part.cut_extrude(side_hole_sk, depth=25.0 * mm, name='SideHole')\n",
        encoding='utf-8',
    )
    return path


def _duplicate_glsl_defs(glsl: str) -> dict[str, int]:
    counts = Counter(_GLSL_FUNC_DEF_RE.findall(glsl))
    return {fn: cnt for fn, cnt in counts.items() if cnt > 1}


def test_multipart_assembly_namespaces_op_and_poly_helpers_without_duplicates(tmp_path: Path) -> None:
    """Two distinct rails emitting _op<N> & _poly<N> must produce zero duplicate GLSL defs."""
    rail_l = _write_rail_part(tmp_path / 'rail_left.kenforma', 'ChassisRailLeft', 900.0, 20.0, n_cuts=66)
    rail_r = _write_rail_part(tmp_path / 'rail_right.kenforma', 'ChassisRailRight', 920.0, 25.0, n_cuts=66)

    asm = Assembly(name='LadderFrame', units=UnitSystem('mm', 'degree'))
    asm.insert(str(rail_l), name='rail_left').set_pose(tx=0.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    asm.insert(str(rail_r), name='rail_right').set_pose(tx=0.0 * mm, ty=120.0 * mm, tz=0.0 * mm)

    # Default auto mode triggers bool_cull when n_leaves >= FEATURE_BVH_MIN_LEAVES (65)
    compiler = GlslSdfCompiler()
    glsl = compiler.compile_assembly(asm)

    defs = _GLSL_FUNC_DEF_RE.findall(glsl)
    assert any(name.startswith('_op_d0_') for name in defs), f'Expected _op_d0_ in {defs}'
    assert any(name.startswith('_op_d1_') for name in defs), f'Expected _op_d1_ in {defs}'
    assert any(name.startswith('_poly_d0_') for name in defs), f'Expected _poly_d0_ in {defs}'
    assert any(name.startswith('_poly_d1_') for name in defs), f'Expected _poly_d1_ in {defs}'
    assert _duplicate_glsl_defs(glsl) == {}


def test_incremental_update_assembly_keeps_op_helpers_unique(tmp_path: Path) -> None:
    """Incremental one-part rebuild in update_assembly() must not re-introduce duplicate _op<N>."""
    rail_a = _write_rail_part(tmp_path / 'rail_a.kenforma', 'RailA', 180.0, 20.0, n_cuts=4)
    rail_b = _write_rail_part(tmp_path / 'rail_b.kenforma', 'RailB', 190.0, 25.0, n_cuts=4)
    rail_b_v2 = _write_rail_part(tmp_path / 'rail_b_v2.kenforma', 'RailB', 220.0, 30.0, n_cuts=4)

    asm1 = Assembly(name='FrameV1', units=UnitSystem('mm', 'degree'))
    asm1.insert(str(rail_a), name='a').set_pose(tx=0.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    asm1.insert(str(rail_b), name='b').set_pose(tx=0.0 * mm, ty=100.0 * mm, tz=0.0 * mm)

    compiler = GlslSdfCompiler(bool_cull='on')
    glsl1 = compiler.update_assembly(asm1)
    assert _duplicate_glsl_defs(glsl1) == {}

    asm2 = Assembly(name='FrameV2', units=UnitSystem('mm', 'degree'))
    asm2.insert(str(rail_a), name='a').set_pose(tx=0.0 * mm, ty=0.0 * mm, tz=0.0 * mm)
    asm2.insert(str(rail_b_v2), name='b').set_pose(tx=0.0 * mm, ty=100.0 * mm, tz=0.0 * mm)

    glsl2 = compiler.update_assembly(asm2)
    assert _duplicate_glsl_defs(glsl2) == {}
    defs2 = _GLSL_FUNC_DEF_RE.findall(glsl2)
    assert any(name.startswith('_op_d0_') for name in defs2)
    assert any(name.startswith('_op_d1_') for name in defs2)
