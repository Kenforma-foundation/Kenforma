"""
tests/test_ui_mate_overlay.py
=============================
Mate-distance viewport chrome — the marks, not the paint. Cloud tier.

No Qt. ``kenforma/ui/mate_overlay.py`` decides which ``mate_distance``
gaps are drawable. The overlay projects them; that path is
``tests/test_ui_mate_overlay_wiring.py``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.ui.mate_overlay import (
    MateDistanceMark, distance_marks, emphasized_name, format_gap,
    is_degenerate, length_unit_name, mark_from_mate, midpoint,
    span_length_m,
)


class FakeFace:
    def __init__(self, name, point, instance_name=''):
        self.name = name
        self.point_world = tuple(point)
        self.instance = SimpleNamespace(name=instance_name) if instance_name \
            else None


class FakeMate:
    def __init__(self, kind='OFFSET', name='stack_gap', offset_si=0.00635,
                 entity_a=None, entity_b=None):
        self.kind = SimpleNamespace(name=kind)
        self.name = name
        self.offset_si = offset_si
        self.entity_a = entity_a
        self.entity_b = entity_b


class FakeAssembly:
    def __init__(self, mates, units=None):
        self.mates = list(mates)
        self.units = units


def _faces(gap_m=0.00635):
    return (
        FakeFace('+Z', (0.0, 0.0, 0.0), 'plate'),
        FakeFace('-Z', (0.0, 0.0, gap_m), 'block'),
    )


# ── Labels ────────────────────────────────────────────────────────────────────

class TestFormatGap:

    def test_millimetres_are_the_default(self):
        assert format_gap(6.35) == '6.35 mm'

    def test_inches_use_the_assembly_unit(self):
        assert format_gap(6.35, unit='inch') == '0.25 in'

    def test_a_signed_gap_keeps_its_sign(self):
        assert format_gap(-6.35) == '-6.35 mm'

    def test_zero_still_looks_like_a_length(self):
        assert format_gap(0.0) == '0.0 mm'


class TestLengthUnit:

    def test_missing_units_are_millimetres(self):
        assert length_unit_name(FakeAssembly([])) == 'mm'

    def test_an_inch_system_is_inch(self):
        units = SimpleNamespace(length=SimpleNamespace(name='inch'))
        assert length_unit_name(FakeAssembly([], units=units)) == 'inch'


# ── Which mates draw ──────────────────────────────────────────────────────────

class TestWhichMatesDraw:

    def test_a_face_face_offset_draws(self):
        a, b = _faces()
        mark = mark_from_mate(FakeMate(entity_a=a, entity_b=b))
        assert mark is not None
        assert mark.name == 'stack_gap'
        assert mark.label == '6.35 mm'
        assert mark.face_a == 'plate.+Z'
        assert mark.face_b == 'block.-Z'
        assert mark.point_a == (0.0, 0.0, 0.0)
        assert mark.point_b == (0.0, 0.0, 0.00635)

    def test_an_axis_pair_does_not_draw(self):
        axis = SimpleNamespace(name='Z', instance=SimpleNamespace(name='bolt'))
        mark = mark_from_mate(FakeMate(kind='CONCENTRIC', name='bore',
                                       entity_a=axis, entity_b=axis))
        assert mark is None

    @pytest.mark.parametrize('kind', [
        'COINCIDENT', 'ALIGNED', 'CONCENTRIC', 'FIXED',
        'ANGLE', 'PARALLEL', 'PERPENDICULAR', 'TANGENT',
    ])
    def test_a_kind_with_no_single_length_does_not_draw(self, kind):
        a, b = _faces()
        assert mark_from_mate(FakeMate(kind=kind, entity_a=a, entity_b=b)) \
            is None

    def test_missing_face_points_do_not_draw(self):
        assert mark_from_mate(FakeMate()) is None


# ── Assembly walk ─────────────────────────────────────────────────────────────

class TestDistanceMarks:

    def test_one_named_gap_is_emphasised(self):
        a, b = _faces()
        marks = distance_marks(FakeAssembly([
            FakeMate(entity_a=a, entity_b=b),
        ]))
        assert len(marks) == 1
        assert marks[0].selected is True

    def test_a_selection_wins_among_two(self):
        a, b = _faces()
        c, d = _faces(0.0127)
        marks = distance_marks(FakeAssembly([
            FakeMate(name='lower', entity_a=a, entity_b=b),
            FakeMate(name='upper', offset_si=0.0127, entity_a=c, entity_b=d),
        ]), selected_name='upper')
        assert [m.name for m in marks] == ['lower', 'upper']
        assert [m.selected for m in marks] == [False, True]
        assert marks[1].label == '12.7 mm'

    def test_two_without_a_selection_stay_unemphasised(self):
        a, b = _faces()
        c, d = _faces(0.0127)
        marks = distance_marks(FakeAssembly([
            FakeMate(name='lower', entity_a=a, entity_b=b),
            FakeMate(name='upper', offset_si=0.0127, entity_a=c, entity_b=d),
        ]))
        assert [m.selected for m in marks] == [False, False]
        assert emphasized_name(FakeAssembly([
            FakeMate(name='lower', entity_a=a, entity_b=b),
            FakeMate(name='upper', entity_a=c, entity_b=d),
        ])) == ''

    def test_a_part_run_is_empty(self):
        assert distance_marks(None) == ()

    def test_coincident_mates_are_skipped(self):
        a, b = _faces(0.0)
        marks = distance_marks(FakeAssembly([
            FakeMate(kind='COINCIDENT', name='flush', entity_a=a, entity_b=b),
        ]))
        assert marks == ()


# ── Geometry helpers ──────────────────────────────────────────────────────────

class TestSpan:

    def test_the_midpoint_is_halfway(self):
        mark = MateDistanceMark(
            name='gap', label='6.35 mm',
            face_a='plate.+Z', face_b='block.-Z',
            point_a=(0.0, 0.0, 0.0), point_b=(0.0, 0.0, 0.00635),
        )
        assert midpoint(mark) == (0.0, 0.0, 0.003175)
        assert span_length_m(mark) == pytest.approx(0.00635)
        assert is_degenerate(mark) is False

    def test_a_flush_pair_is_degenerate(self):
        mark = MateDistanceMark(
            name='flush', label='0.0 mm',
            face_a='plate.+Z', face_b='block.-Z',
            point_a=(0.0, 0.0, 0.0), point_b=(0.0, 0.0, 0.0),
        )
        assert is_degenerate(mark) is True
