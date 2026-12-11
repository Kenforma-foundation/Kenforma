"""Tests for first-class Part.* convenience API methods (Wave 2).

Covers all 9 new convenience methods wired via ``PartConvenienceMixin``:
``export_glb``, ``export_3mf``, ``export_usda``, ``export_parasolid``,
``analyze_dfm``, ``release_gate``, ``unfold_fold``, ``combine_bodies``,
and ``extract_cavity``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.export.gltf_pbr_assembly import parse_glb_container
from kenforma.export.parasolid_bridge import parse_parasolid_xt
from kenforma.export.threemf_am_export import parse_3mf_archive
from kenforma.export.usd_scene_export import parse_usda_scene
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_sample_part(name: str = 'Wave2Bracket') -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    lx, ly = 60.0 * mm, 40.0 * mm

    @part.sketch(part.XY_plane)
    def base_profile(sk):
        sk.polyline([(zero, zero), (lx, zero), (lx, ly), (zero, ly)], name='outline')
        return sk

    part.extrude(base_profile, depth=15.0 * mm, name='BasePad')
    return part


def test_export_glb_3mf_usda_and_parasolid(tmp_path: Path) -> None:
    part = _make_sample_part()

    glb_path = tmp_path / 'bracket.glb'
    glb_res = part.export_glb(glb_path)
    assert glb_path.exists() and glb_path.stat().st_size == len(glb_res.glb_bytes)
    doc, _ = parse_glb_container(glb_res.glb_bytes)
    assert doc['asset']['version'] == '2.0'

    mf_path = tmp_path / 'bracket.3mf'
    mf_res = part.export_3mf(mf_path)
    assert mf_path.exists()
    parsed_3mf = parse_3mf_archive(mf_res.archive_bytes)
    assert parsed_3mf.total_triangles == 12
    assert parsed_3mf.build_item_count == 1

    usd_path = tmp_path / 'bracket.usda'
    usd_res = part.export_usda(usd_path)
    assert usd_path.exists()
    parsed_usd = parse_usda_scene(usd_res.usda_text)
    assert parsed_usd.version == '1.0'
    assert parsed_usd.instanceable_count == 1

    xt_path = tmp_path / 'bracket.x_t'
    xt_text = part.export_parasolid(xt_path)
    assert xt_path.exists()
    parsed_xt = parse_parasolid_xt(xt_text)
    assert len(parsed_xt.bodies) == 1


def test_analyze_dfm_release_gate_unfold_fold_and_extract_cavity() -> None:
    part = _make_sample_part()

    dfm = part.analyze_dfm(process='cnc_3axis', min_wall_mm=1.5, use_occ=False)
    assert dfm.passed is True
    assert dfm.score_0_100 == 100.0

    gate = part.release_gate(stage='CDR', revision='B', use_occ=False)
    assert gate.verdict in ('GO', 'CONDITIONAL', 'NO_GO')
    assert len(gate.sha256_seal) == 64

    uf = part.unfold_fold(thickness_mm=2.0, bend_radius_mm=4.0, build_occ=False)
    assert uf.flat_length_mm > 50.0
    assert abs(uf.area_conservation_error_mm2) < 1e-4

    cav = part.extract_cavity(wall_thickness_mm=3.0, draft_angle_deg=2.0, build_occ=False)
    assert cav.required_clamp_force_kn > 0.0
    assert cav.parting_line_perimeter_mm > 0.0


def test_combine_bodies_registers_boolean_feature() -> None:
    part = _make_sample_part('MultiBodyTest')
    zero = 0.0 * mm
    s = 20.0 * mm

    @part.sketch(part.XY_plane)
    def boss_sk(sk):
        sk.polyline([(zero, zero), (s, zero), (s, s), (zero, s)], name='boss')
        return sk

    part.extrude(boss_sk, depth=25.0 * mm, name='Boss')
    feat = part.combine_bodies('add', 'BasePad', ['Boss'], new_name='MergedSolid')
    assert feat.name == 'MergedSolid'
    assert feat.kind == 'union'

    with pytest.raises(ValueError, match='Unsupported combine_bodies op'):
        part.combine_bodies('invalid_op', 'BasePad', ['Boss'])


@pytest.mark.occ
def test_occ_backed_dfm_and_release_gate() -> None:
    part = _make_sample_part('OccPart')
    dfm = part.analyze_dfm(process='cnc_3axis', use_occ=True)
    assert dfm.min_wall_mm > 10.0
    gate = part.release_gate(stage='CDR', use_occ=True)
    assert len(gate.sha256_seal) == 64
