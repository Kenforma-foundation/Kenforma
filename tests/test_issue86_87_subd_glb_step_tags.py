"""Regression tests for CyberCar Issues #86, #87, and #89 (Part.export_step).

- Issue #86: Part.export_glb() exports the post-boolean OCC B-Rep tessellation
  (preserving surviving semantic material tags) when cut_extrude/booleans modify
  a subd_hull solid, instead of short-circuiting to the pre-cut SubD cage.
- Issue #87:
  1. export_step() / part.export_step() emits SubDCage semantic face tags
     (MasterHull.<tag>_*) verbatim into the STEP file (ADVANCED_FACE names).
  2. SubDCage.inset_faces(..., tag=...) tags the newly created outer bevel/ring
     faces (exposing last_inset_ring_faces) so chaining extrude_faces(..., tag=...)
     preserves BOTH ring and inner tags; explicit ring_tag= and inner_tag= work.
- Issue #89 (5a): Part.export_step(out_path, **kwargs) convenience method.
"""
from __future__ import annotations

import json

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.subd_cage import SubDCage
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_bezel_grille_cage() -> SubDCage:
    """Build a closed SubDCage with bezel ring + recessed grille + headlight + glass."""
    cage = SubDCage.from_box(180.0, 90.0, 60.0, origin_mm=(0.0, 0.0, 0.0), tag='obsidian_armor')
    # Face 5 (-X front fascia): inset ring tagged 'grille_bezel', then extrude inner 'grille_mesh'
    cage.inset_faces([5], distance_mm=8.0, tag='grille_bezel')
    assert len(cage.last_inset_ring_faces) == 4
    cage.extrude_faces(cage.last_inset_faces, offset_vec_mm=(12.0, 0.0, 0.0), crease=1.0, tag='grille_mesh')

    # Face 2 (-Y flank): inset ring 'headlight_housing', inner 'glass_lens'
    cage.inset_faces([2], distance_mm=6.0, ring_tag='headlight_housing', inner_tag='glass_lens')
    cage.extrude_faces(cage.last_inset_faces, offset_vec_mm=(0.0, 6.0, 0.0), crease=1.0, tag='glass_lens')

    # Face 1 (+Z top): inset with explicit inner_tag='smoked_glass'
    cage.inset_faces([1], distance_mm=10.0, inner_tag='smoked_glass')
    return cage


def test_issue87_inset_faces_tags_bezel_ring_and_preserves_both_tags():
    cage = _make_bezel_grille_cage()

    # Both outer bevel/ring tags AND inner extruded tags must survive!
    assert len(cage.faces_with_tag('grille_bezel')) == 4
    assert len(cage.faces_with_tag('grille_mesh')) == 5
    assert len(cage.faces_with_tag('headlight_housing')) == 4
    assert len(cage.faces_with_tag('glass_lens')) == 5
    assert len(cage.faces_with_tag('smoked_glass')) == 1
    assert len(cage.faces_with_tag('obsidian_armor')) >= 5

    res = cage.subdivide(subdivisions=1)
    assert res.is_watertight
    tags = set(res.face_tags.values())
    assert {
        'obsidian_armor',
        'grille_bezel',
        'grille_mesh',
        'headlight_housing',
        'glass_lens',
        'smoked_glass',
    }.issubset(tags)


def test_issue87_glb_contains_bezel_and_grille_materials_plain(tmp_path):
    part = Part(
        name='cyber_bezel',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    cage = _make_bezel_grille_cage()
    part.subd_hull(cage=cage, subdivisions=1, to_brep=True, name='MasterHull')

    glb_path = tmp_path / 'cyber_bezel.glb'
    res = part.export_glb(glb_path)
    assert glb_path.is_file()
    gltf = json.loads(res.gltf_json)
    mat_names = {m['name'] for m in gltf['materials']}
    assert {
        'obsidian_armor',
        'grille_bezel',
        'grille_mesh',
        'headlight_housing',
        'glass_lens',
        'smoked_glass',
    }.issubset(mat_names)


@pytest.mark.occ
def test_issue87_step_export_emits_subd_face_tags_verbatim(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    part = Part(
        name='cyber_step_tags',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    cage = _make_bezel_grille_cage()
    part.subd_hull(cage=cage, subdivisions=1, to_brep=True, name='MasterHull')

    # Also exercises Issue #89 item 5a: Part.export_step(...) convenience method
    step_path = tmp_path / 'master_hull.step'
    step_res = part.export_step(step_path)
    assert step_res.success, step_res.errors
    assert step_path.is_file()
    step_text = step_path.read_text(encoding='utf-8', errors='replace')
    assert 'ISO-10303-21;' in step_text

    # Every semantic SubDCage face tag must appear verbatim in the exported STEP file
    for tag in (
        'MasterHull.obsidian_armor_0',
        'MasterHull.grille_bezel_0',
        'MasterHull.grille_mesh_0',
        'MasterHull.headlight_housing_0',
        'MasterHull.glass_lens_0',
        'MasterHull.smoked_glass_0',
    ):
        assert tag in step_text, f'Missing STEP named face tag {tag!r} in exported .step'


@pytest.mark.occ
def test_issue86_export_glb_reflects_post_subd_boolean_cuts(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export._step.evaluator import FeatureEvaluator

    def _build_part(*, with_wheel_arch_cut: bool) -> Part:
        part = Part(
            name='cyber_cut_hull',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )
        cage = _make_bezel_grille_cage()
        part.subd_hull(cage=cage, subdivisions=1, to_brep=True, name='MasterHull')
        if with_wheel_arch_cut:
            @part.sketch(part.offset_plane(part.XY_plane, offset=65.0 * mm))
            def arch_cut_sk(sk):
                ctr = sk.point(90.0 * mm, 45.0 * mm)
                sk.circle(ctr, 22.0 * mm, name='arch_bore')
                return sk

            part.cut_extrude(arch_cut_sk, depth=75.0 * mm, direction='-Z', name='ArchCut')
        return part

    part_pre = _build_part(with_wheel_arch_cut=False)
    part_post = _build_part(with_wheel_arch_cut=True)

    # Confirm OCC B-Rep volume strictly decreases and remains valid
    _c1, s1 = FeatureEvaluator(part_pre).evaluate(use_cache=False)
    _c2, s2 = FeatureEvaluator(part_post).evaluate(use_cache=False)
    assert BRepCheck_Analyzer(s2[0]).IsValid()
    p1, p2 = GProp_GProps(), GProp_GProps()
    brepgprop.VolumeProperties(s1[0], p1)
    brepgprop.VolumeProperties(s2[0], p2)
    assert p2.Mass() < p1.Mass() * 0.90

    pre_glb = tmp_path / 'precut.glb'
    post_glb = tmp_path / 'postcut.glb'
    res_pre = part_pre.export_glb(pre_glb)
    res_post = part_post.export_glb(post_glb)

    # Post-cut GLB must NOT be identical to the pre-cut SubD cage!
    assert res_post.glb_bytes != res_pre.glb_bytes
    assert res_post.sha256 != res_pre.sha256

    # Surviving semantic material tags must be preserved in the post-boolean GLB
    gltf_post = json.loads(res_post.gltf_json)
    mat_names = {m['name'] for m in gltf_post['materials']}
    assert {'obsidian_armor', 'grille_bezel', 'grille_mesh', 'glass_lens'}.issubset(mat_names)
