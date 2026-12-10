"""
tests/test_propagation_difference_occ.py
=======================================
18a OCC proof for the three Difference cases the step names: a
through cut, a blind pocket, and a tool fully inside the base.

In those three, every ACTIVE name binds exactly one OCC face
through the production resolver
(``kenforma.drawing.view._hidden_line._index_faces``), those faces
cover the solid (``IsSame``, both directions), and no REMOVED name
binds. Counts are 7 / 8 / 9.

A tangent kiss and a flush tool are not this file. Those keep the
tool names ACTIVE on purpose (conservative), and those names have
no OCC face — deliberate unbound ghosts. Their status pins live in
``tests/test_propagation_difference.py``. Union / Intersection
(18b) and the full boolean sweep (18c) are
``tests/test_propagation_boolean_occ.py``.

Requires pythonocc-core; skipped where OCC isn't installed.

Run with:
    pytest tests/test_propagation_difference_occ.py -m occ -v
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing.binding import assign_matches_multi, expected_attrs
from kenforma.drawing.binding.occ_attrs import occ_face_attrs, seam_split_groups
from kenforma.drawing.view._hidden_line import _index_faces
from kenforma.export.step import FeatureEvaluator
from kenforma.geometry.face import FaceStatus
from kenforma.units import mm

from tests.test_propagation_difference import (
    _SQUARE,
    _active,
    _block_and_pin,
    _box_names,
    _cyl_names,
    _extrude_disc,
    _extrude_rect,
    _part,
    _removed,
)


def _through_cut():
    return _block_and_pin(overhang_mm=5.0)


def _blind_pocket():
    part = _part('blind')
    block = _extrude_rect(
        part, mm, 'Block',
        ((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)),
        20.0,
    )
    above = part.offset_plane(part.XY_plane, offset=22 * mm, name='above')
    pocket = _extrude_disc(
        part, mm, 'Pocket', (0.0, 0.0), 5.0, 7.0,
        plane=above, direction='-Z',
    )
    part.difference(block, pocket, name='Op')
    return part


def _tool_fully_inside():
    part = _part('cavity')
    base = _extrude_rect(part, mm, 'Base', _SQUARE, 12.0)
    mid = part.offset_plane(part.XY_plane, offset=4 * mm, name='mid')
    tool = _extrude_disc(
        part, mm, 'Tool', (5.0, 5.0), 2.0, 4.0, plane=mid,
    )
    part.difference(base, tool, name='Op')
    return part


def _compound(part):
    return FeatureEvaluator(part).evaluate()[0]


def _explorer_faces(compound):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces, walk = [], TopExp_Explorer(compound, TopAbs_FACE)
    while walk.More():
        faces.append(topods.Face(walk.Current()))
        walk.Next()
    return faces


def _bind_all_names(part, occ_faces):
    """Matcher output for every named face, including REMOVED.

    Production ``_index_faces`` offers ``active_faces()`` only, so
    it cannot catch a REMOVED leak. The matcher does not filter on
    status: a REMOVED name gets a real prediction and competes.
    """
    occ_pairs = [(f, occ_face_attrs(f)) for f in occ_faces]
    groups = seam_split_groups(occ_faces)
    predicted = [(nf, expected_attrs(nf, part)) for nf in part.all_named_faces()]
    assignments = assign_matches_multi(predicted, occ_pairs, groups=groups)
    return {n.identifier: occ for n, occ in assignments.items()}


def _status_names(part, status) -> set[str]:
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is status
    }


def _assert_active_bijection_and_removed_unbound(part, n_faces: int):
    """ACTIVE→face is a bijection of ``n_faces``; no REMOVED name binds.

    ACTIVE keys come from production ``_index_faces``. Coverage of
    the explorer list is both directions (``IsSame``). Each ACTIVE
    name owns exactly one face. The all-names matcher pass is only
    the REMOVED leak check.
    """
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    compound = _compound(part)
    occ_faces = _explorer_faces(compound)
    _invert, assignments = _index_faces(part, compound)
    bound_active = {
        nf.identifier: occ for nf, occ in assignments.items()
    }

    active = _status_names(part, FaceStatus.ACTIVE)
    removed = _status_names(part, FaceStatus.REMOVED)
    missing = active - set(bound_active)
    assert not missing, sorted(missing)

    seen = TopTools_IndexedMapOfShape()
    for name in sorted(active):
        faces = bound_active[name]
        assert len(faces) == 1, (name, len(faces))
        occ = faces[0]
        assert not seen.Contains(occ), name
        seen.Add(occ)

    solid = TopTools_IndexedMapOfShape()
    for occ in occ_faces:
        if not solid.Contains(occ):
            solid.Add(occ)
    assert seen.Size() == n_faces
    assert solid.Size() == n_faces
    for index in range(1, solid.Size() + 1):
        assert seen.Contains(solid.FindKey(index))
    for index in range(1, seen.Size() + 1):
        assert solid.Contains(seen.FindKey(index))

    leaked = removed & set(_bind_all_names(part, occ_faces))
    assert not leaked, sorted(leaked)


class TestDifferenceActiveBindsDistinctOccFaces:
    """Through / blind / closed-void Difference: ACTIVE↔OCC bijection."""

    def test_through_cut(self):
        part = _through_cut()
        assert _removed(part) == {'Pin.top', 'Pin.bottom'}
        assert _active(part) == _box_names('Block') | {'Pin.lateral'}
        _assert_active_bijection_and_removed_unbound(part, 7)

    def test_blind_pocket(self):
        part = _blind_pocket()
        # Sketch at z = 22, 7 mm toward −Z: floor at z = 15 is the
        # far cap ``Pocket.top``; ``Pocket.bottom`` is the opening.
        assert _removed(part) == {'Pocket.bottom'}
        assert _active(part) == (
            _box_names('Block') | {'Pocket.top', 'Pocket.lateral'}
        )
        _assert_active_bijection_and_removed_unbound(part, 8)

    def test_tool_fully_inside(self):
        part = _tool_fully_inside()
        assert _removed(part) == set()
        assert _active(part) == _box_names('Base') | _cyl_names('Tool')
        _assert_active_bijection_and_removed_unbound(part, 9)
