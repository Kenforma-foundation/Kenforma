"""
tests/test_part_fillet_chamfer_vertex.py
=======================================
Item B7 — SolidWorks-parity ``Part.fillet_full_round``,
``Part.fillet_faces``, and ``Part.chamfer_vertex``.

Authoring: the feature is recorded, quantities are SI, and the
nonpositive-distance refusal is the exact sentence. Topology and
B-rep checks live in ``test_part_fillet_chamfer_vertex_occ.py``.
"""

from __future__ import annotations

import re

import pytest

from kenforma.part import Material, Part
from kenforma.part._fillet_parity import NONPOSITIVE_DISTANCES
from kenforma.units import UnitSystem, degree, mm


@pytest.fixture
def boxed():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='parity',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (40 * mm, 40 * mm),
            (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(box_sk, depth=40 * mm, name='Box')
    return part


class TestTheFeatureIsRecorded:
    def test_full_round_is_a_fillet_node(self, boxed):
        node = boxed.fillet_full_round(
            'Box.side_0', 'Box.top', 'Box.side_2', name='RibRound')
        assert node.kind == 'fillet'
        assert node.name == 'RibRound'
        assert node.params['fillet_kind'] == 'full_round'
        assert node.params['f1'] == 'Box.side_0'
        assert node.params['center'] == 'Box.top'
        assert node.params['f2'] == 'Box.side_2'
        assert boxed.get_feature('RibRound') is node

    def test_face_fillet_stores_the_sets_and_radius(self, boxed):
        node = boxed.fillet_faces(
            ['Box.top'], ['Box.side_0'], 3 * mm, name='FaceBlend')
        assert node.kind == 'fillet'
        assert node.params['fillet_kind'] == 'faces'
        assert node.params['set1'] == ['Box.top']
        assert node.params['set2'] == ['Box.side_0']
        assert node.params['radius_si'] == pytest.approx(0.003)

    def test_vertex_chamfer_stores_three_distances(self, boxed):
        node = boxed.chamfer_vertex(
            'Box.top.vertex_0', 3 * mm, 4 * mm, 5 * mm, name='Corner')
        assert node.kind == 'chamfer'
        assert node.params['chamfer_kind'] == 'vertex'
        assert node.params['vertex'] == 'Box.top.vertex_0'
        assert node.params['distance_si'] == pytest.approx(0.003)
        assert node.params['distance2_si'] == pytest.approx(0.004)
        assert node.params['distance3_si'] == pytest.approx(0.005)

    def test_existing_fillet_is_unchanged(self, boxed):
        node = boxed.fillet('Box.top', radius=2 * mm, name='TopRound')
        assert node.kind == 'fillet'
        assert 'fillet_kind' not in node.params
        assert node.params['selector'] == 'Box.top'
        assert node.params['whole_face'] is True
        assert node.params['radius_si'] == pytest.approx(0.002)


class TestExactStringRefusals:
    @pytest.mark.parametrize('bad', [0 * mm, -1 * mm])
    def test_nonpositive_distances(self, boxed, bad):
        with pytest.raises(
                ValueError, match=f'^{re.escape(NONPOSITIVE_DISTANCES)}$'):
            boxed.chamfer_vertex('Box.top.vertex_0', bad, 2 * mm, 3 * mm)

    def test_nonpositive_second_distance(self, boxed):
        with pytest.raises(
                ValueError, match=f'^{re.escape(NONPOSITIVE_DISTANCES)}$'):
            boxed.chamfer_vertex(
                'Box.top.vertex_0', 2 * mm, 0 * mm, 3 * mm)

    def test_bare_number_distance_is_still_a_type_error(self, boxed):
        with pytest.raises(TypeError, match='length Quantity'):
            boxed.chamfer_vertex('Box.top.vertex_0', 2, 3 * mm, 4 * mm)

    def test_unknown_full_round_face_raises_now(self, boxed):
        with pytest.raises(KeyError):
            boxed.fillet_full_round('NoSuch', 'Box.top', 'Box.side_2')
