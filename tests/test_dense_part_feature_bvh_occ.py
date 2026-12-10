"""G26 dense single-part feature BVH — OCC ⊆ box check and edge identity.

The product FeatureBvh build does not evaluate OCC. This file computes
``_occ_leaf_box_si`` in the test and checks it sits inside the padded
tree box from ``feature_bbox_si``. Pick identity stays mandatory.
``BRepCheck`` is not a gate. Not castle; not the 1M path.
"""

from __future__ import annotations

import pytest

from kenforma.gpu.edge_pick import EdgeResolver, pick_edge_at
from kenforma.gpu.face_pick import FaceResolver, MM_PER_M
from kenforma.gpu.feature_bvh import (
    FeatureBvh, _box_subseteq, _occ_leaf_box_si, _padded_tree_extents,
)

from tests.dense_part_pick_fixture import (
    make_dense_pattern_pick_part, make_dense_pick_part,
    make_mixed_kind_pick_part, placeable_entries, sample_point_m,
)


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='needs pythonocc-core')


def _edge_midpoint_m(occ_edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    curve = BRepAdaptor_Curve(occ_edge)
    u = 0.5 * (curve.FirstParameter() + curve.LastParameter())
    pnt = curve.Value(u)
    return (pnt.X() / MM_PER_M, pnt.Y() / MM_PER_M, pnt.Z() / MM_PER_M)


def test_trusted_occ_box_subseteq_padded_tree_box():
    """For every trusted extrude/cut_extrude leaf, OCC box ⊆ padded tree box.

    OCC boxes are computed here only. The product build leaves
    ``leaf.occ_box`` unset.
    """
    part = make_dense_pick_part(64)
    tree = FeatureBvh(part)
    trusted = [leaf for leaf in tree.leaves if leaf.trusted]
    assert len(trusted) == 65
    for leaf in trusted:
        assert leaf.kind in ('extrude', 'cut_extrude'), leaf.name
        assert leaf.raw_box is not None, leaf.name
        assert leaf.occ_box is None, leaf.name
        occ = _occ_leaf_box_si(part, leaf.face_ids)
        assert occ is not None, leaf.name
        padded = _padded_tree_extents(leaf.raw_box)
        assert _box_subseteq(occ, padded), (leaf.name, occ, padded)

    mixed = make_mixed_kind_pick_part()
    mixed_tree = FeatureBvh(mixed)
    for leaf in mixed_tree.leaves:
        assert leaf.occ_box is None, leaf.name
        if not leaf.trusted or leaf.raw_box is None:
            continue
        occ = _occ_leaf_box_si(mixed, leaf.face_ids)
        if occ is None:
            continue
        assert _box_subseteq(occ, _padded_tree_extents(leaf.raw_box)), leaf.name

    patterned = make_dense_pattern_pick_part()
    ptree = FeatureBvh(patterned)
    inst = [leaf for leaf in ptree.leaves
            if leaf.trusted and leaf.kind in (
                'pattern_linear', 'pattern_circular', 'mirror')]
    assert inst, 'expected boxed pattern/mirror instance sub-leaves'
    for leaf in inst:
        assert leaf.raw_box is not None, leaf.name
        assert leaf.occ_box is None, leaf.name
        occ = _occ_leaf_box_si(patterned, leaf.face_ids)
        assert occ is not None, leaf.name
        assert _box_subseteq(occ, _padded_tree_extents(leaf.raw_box)), (
            leaf.name, occ, _padded_tree_extents(leaf.raw_box))


def test_edge_identity():
    """Hole-wall ``pick_edge_at`` via the BVH face matches linear EdgeResolver."""
    part = make_dense_pick_part(64)
    wall = next(face for face in part.named_faces()
                if face.identifier == 'Cut_1.wall')
    occ_edges = [edge for edge in wall.edges
                 if getattr(edge, '_occ_edge', None) is not None]
    assert occ_edges, 'Cut_1.wall has no OCC edges'
    linear_faces = FaceResolver(part, use_bvh=False)
    bvh_faces = FaceResolver(part, use_bvh=True)
    assert bvh_faces.uses_feature_bvh
    linear_edges = EdgeResolver(part)
    matched = 0
    for edge in occ_edges:
        pt = _edge_midpoint_m(edge._occ_edge)
        face_l, why_l = linear_faces.resolve(pt)
        face_t, why_t = bvh_faces.resolve(pt)
        if face_l is None and face_t is None:
            continue
        assert face_l == face_t, (face_l, why_l, face_t, why_t, pt)
        got_l, why_el = linear_edges.resolve(pt, face=face_l)
        got_t, why_et = pick_edge_at(part, pt, face=face_t)
        assert got_l == got_t, (got_l, why_el, got_t, why_et, face_l, pt)
        if got_l is not None:
            assert got_l.startswith(f'{face_l}.edge_')
            matched += 1
    assert matched >= 1

    # On-solid wall sample: face identity is still required even when
    # the point is not on an edge.
    attrs = dict(placeable_entries(part))
    wall_pt = sample_point_m(attrs['Cut_1.wall'])
    assert wall_pt is not None
    assert linear_faces.resolve(wall_pt)[0] == bvh_faces.resolve(wall_pt)[0]
