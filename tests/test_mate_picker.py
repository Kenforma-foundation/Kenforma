"""
Ctrl+M picker rows — cloud tier, no Qt.

The session still returns every kind, greyed or not. The picker splits
that list on the same ``enabled`` flag the menu used to grey out.
"""

from __future__ import annotations

from kenforma.ui.mate_controller import (
    KIND_ALIGNED,
    KIND_ANGLE,
    KIND_COINCIDENT,
    KIND_CONCENTRIC,
    KIND_DISTANCE,
    KIND_FIXED,
    KIND_HINGE,
    KIND_MIDPLANE,
    KIND_PARALLEL,
    KIND_PERPENDICULAR,
    KIND_TANGENT,
    MateSession,
)
from kenforma.ui.mate_picker import (
    EMPTY_MATE_PICKER,
    WHY_NOT_FONT_PX,
    WHY_NOT_LABEL,
    exclusion_line,
    picker_rows,
)
from kenforma.ui.named_face_model import FaceRow
from kenforma.ui.picking import FacePick


def _session(rows):
    def lookup(instance, identifier):
        return rows.get((instance, identifier))

    return MateSession(face_lookup=lookup)


def _planes():
    session = _session({
        ('plate', 'Plate.top'): FaceRow('Plate.top', kind='planar'),
        ('block', 'Block.top'): FaceRow('Block.top', kind='planar'),
    })
    assert session.pick(FacePick('plate', 'Plate.top')) is None
    assert session.pick(FacePick('block', 'Block.top')) is None
    return session


def _cones():
    session = _session({
        ('nose', 'Nose.side'): FaceRow('Nose.side', kind='conical'),
        ('tail', 'Tail.side'): FaceRow('Tail.side', kind='conical'),
    })
    assert session.pick(FacePick('nose', 'Nose.side')) is None
    assert session.pick(FacePick('tail', 'Tail.side')) is None
    return session


def test_a_face_pair_keeps_only_the_enabled_kinds():
    selectable, excluded = picker_rows(_planes().palette())
    keys = [entry.key for entry in selectable]
    assert keys == [
        KIND_COINCIDENT, KIND_DISTANCE, KIND_ANGLE, KIND_FIXED,
        KIND_PARALLEL, KIND_PERPENDICULAR, KIND_HINGE,
    ]
    assert KIND_ALIGNED not in keys
    assert KIND_CONCENTRIC not in keys
    assert KIND_TANGENT not in keys
    assert KIND_MIDPLANE not in keys
    assert all(entry.enabled for entry in selectable)
    assert all(not entry.enabled for entry in excluded)
    assert {entry.key for entry in excluded} >= {
        KIND_ALIGNED, KIND_CONCENTRIC, KIND_TANGENT, KIND_MIDPLANE}


def test_excluded_lines_repeat_the_session_reason():
    _selectable, excluded = picker_rows(_planes().palette())
    aligned = next(entry for entry in excluded if entry.key == KIND_ALIGNED)
    line = exclusion_line(aligned)
    assert line.startswith('Aligned — ')
    assert 'cylindrical' in line
    assert aligned.tooltip in line


def test_a_conical_pair_enables_only_fixed():
    """Fixed anchors one instance. Every two-pick kind is refused."""
    selectable, excluded = picker_rows(_cones().palette())
    assert [entry.key for entry in selectable] == [KIND_FIXED]
    assert excluded
    assert all(not entry.enabled for entry in excluded)


def test_nothing_enabled_is_an_empty_selectable_list():
    session = _session({})
    selectable, excluded = picker_rows(session.palette())
    assert selectable == []
    assert len(excluded) == 11
    assert EMPTY_MATE_PICKER
    assert WHY_NOT_LABEL == 'Why not …?'
    assert WHY_NOT_FONT_PX == 12
