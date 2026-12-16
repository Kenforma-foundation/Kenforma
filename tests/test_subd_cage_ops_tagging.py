"""Tests for Issue #75 Feature 2: Fluent SubDCage ops + tag propagation to GLB & STEP."""
from __future__ import annotations

import json

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import SubDCage as GeomSubDCage
from kenforma.geometry.subd_cage import SubDCage
from kenforma.part import Material, Part, SubDCage as PartSubDCage
from kenforma.units import UnitSystem


def _build_cyber_nose_cage() -> SubDCage:
    """~30-line fluent SubDCage script: recessed hex grille, headlight pockets, smoked glass."""
    # Half-hull (y >= 0, open on y = 0 symmetry plane); front nose at x = 0, cabin at x = 160 mm
    verts = [
        # Centerline (y = 0)
        (0.0, 0.0, 8.0),      # 0: nose lower center
        (0.0, 0.0, 28.0),     # 1: nose upper center
        (45.0, 0.0, 42.0),    # 2: hood rear / windshield base center
        (115.0, 0.0, 62.0),   # 3: roof peak center
        (160.0, 0.0, 56.0),   # 4: rear roof center
        (160.0, 0.0, 4.0),    # 5: rear floor center
        # Outer flank (y = 65..72 mm)
        (6.0, 56.0, 10.0),    # 6: nose lower corner
        (6.0, 58.0, 30.0),    # 7: nose upper corner
        (48.0, 68.0, 40.0),   # 8: cowl corner
        (115.0, 54.0, 58.0),  # 9: roof rail
        (158.0, 62.0, 52.0),  # 10: rear shoulder
        (158.0, 66.0, 6.0),   # 11: rear lower corner
    ]
    # 7 outer faces (no y=0 interior cap -> XZ mirror welds watertight)
    faces = [
        (0, 6, 7, 1),    # 0: front nose / grille fascia
        (1, 7, 8, 2),    # 1: hood
        (2, 8, 9, 3),    # 2: windshield / smoked glass pane
        (3, 9, 10, 4),   # 3: roof
        (4, 10, 11, 5),  # 4: rear transom
        (5, 11, 6, 0),   # 5: underbody floor
        (6, 11, 10, 9, 8, 7),  # 6: outer flank (6-gon)
    ]
    cage = SubDCage(verts, faces, face_tags={i: 'obsidian_armor' for i in range(len(faces))})
    # Recessed grille pocket on front fascia (face 0), recessed headlight pocket on flank (face 6),
    # and cleanly bounded smoked glass windshield pane (face 2)
    (
        cage.inset_faces([0], distance_mm=5.0, tag='grille_mesh')
        .extrude_faces([0], offset_vec_mm=(10.0, 0.0, 0.0), crease=1.0, tag='grille_mesh')
        .inset_faces([6], distance_mm=6.0, tag='headlight_lens')
        .extrude_faces([6], offset_vec_mm=(0.0, -6.0, 0.0), crease=1.0, tag='headlight_lens')
        .inset_faces([2], distance_mm=4.0, inner_tag='smoked_glass')
        .tag_faces([2], material_tag='smoked_glass')
    )
    return cage


def test_subd_cage_fluent_hex_grille_headlights_and_glass_pane():
    cage = _build_cyber_nose_cage()
    assert len(cage.faces_with_tag('grille_mesh')) >= 5
    assert len(cage.faces_with_tag('headlight_lens')) >= 7
    assert len(cage.faces_with_tag('smoked_glass')) == 1

    res = cage.subdivide(subdivisions=2, symmetry_plane='XZ')
    assert res.is_watertight
    assert res.signed_volume > 0.0
    assert len(res.face_tags) == len(res.faces)

    tags_present = set(res.face_tags.values())
    assert tags_present == {'obsidian_armor', 'grille_mesh', 'headlight_lens', 'smoked_glass'}

    # Every quad patch carries its propagated semantic material_tag
    assert len(res.quad_patches) == len(res.faces)
    for patch in res.quad_patches:
        assert patch.material_tag == res.face_tags[patch.face_index]

    # Symmetry check: both +Y and -Y sides contain headlight_lens patches
    hl_y = [
        sum(c[1] for c in p.corners) / 4.0
        for p in res.quad_patches
        if p.material_tag == 'headlight_lens'
    ]
    assert any(y > 0.01 for y in hl_y)
    assert any(y < -0.01 for y in hl_y)


def test_part_subd_hull_cage_multimaterial_glb_export(tmp_path):
    part = Part(
        name='cyber_nose',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    cage = _build_cyber_nose_cage()
    node = part.subd_hull(
        cage=cage,
        subdivisions=2,
        symmetry_plane='XZ',
        to_brep=True,
        name='CyberNose',
    )
    assert node.kind == 'subd_hull'
    assert node.params['is_watertight'] is True
    assert set(node.params['face_tags'].values()) == {
        'obsidian_armor',
        'grille_mesh',
        'headlight_lens',
        'smoked_glass',
    }

    glb_path = tmp_path / 'cyber_nose.glb'
    res = part.export_glb(glb_path)
    assert glb_path.is_file()
    assert res.glb_bytes[:4] == b'glTF'
    assert res.material_count == 4
    assert res.mesh_count == 4

    gltf = json.loads(res.gltf_json)
    mat_names = {m['name'] for m in gltf['materials']}
    assert mat_names == {'obsidian_armor', 'grille_mesh', 'headlight_lens', 'smoked_glass'}
    assert len(gltf['meshes']) == 4
    assert len(gltf['nodes']) == 4


def test_subd_cage_from_box_scalar_extrude_and_exports():
    assert GeomSubDCage is SubDCage
    assert PartSubDCage is SubDCage

    box = SubDCage.from_box(60.0, 40.0, 30.0, tag='obsidian_armor')
    (
        box.inset_faces([1], distance_mm=5.0, tag='copper_brass')
        .extrude_faces([1], offset_vec_mm=-4.0, crease=1.0, tag='copper_brass')
        .crease_edges([(0, 1), (1, 2)], weight=1.0)
    )
    assert box.last_inset_faces == (1,)
    assert box.last_extruded_faces == (1,)
    res = box.subdivide(subdivisions=1)
    assert res.is_watertight
    assert set(res.face_tags.values()) == {'obsidian_armor', 'copper_brass'}


@pytest.mark.occ
def test_subd_cage_occ_named_face_groups_and_step_export(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export import export_step
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.geometry.face import FaceStatus

    part = Part(
        name='cyber_nose_occ',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    cage = _build_cyber_nose_cage()
    part.subd_hull(
        cage=cage,
        subdivisions=1,
        symmetry_plane='XZ',
        to_brep=True,
        name='CyberNose',
    )

    ev = FeatureEvaluator(part)
    _compound, shapes = ev.evaluate(use_cache=False)
    assert len(shapes) == 1
    solid = shapes[0]
    assert BRepCheck_Analyzer(solid).IsValid()

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    assert float(props.Mass()) > 10_000.0

    # Named face groups registered in Part._face_registry with semantic RGB colors
    reg = part._face_registry
    for tag in ('obsidian_armor', 'grille_mesh', 'headlight_lens', 'smoked_glass'):
        ident = f'CyberNose.{tag}_0'
        assert reg.has(ident), f'Missing named face {ident}'
        nf = reg.get(ident)
        assert nf.status == FaceStatus.ACTIVE
        assert nf.color is not None and len(nf.color) == 3

    # STEP export succeeds cleanly
    step_path = tmp_path / 'cyber_nose.step'
    step_res = export_step(part, str(step_path))
    assert step_res.success, step_res.errors
    raw = step_path.read_bytes()
    assert len(raw) > 2048
    assert b'ISO-10303-21;' in raw
