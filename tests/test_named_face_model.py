"""
tests/test_named_face_model.py
==============================
Pure-Python tests for the Named faces panel's model layer.

No PyQt6 import anywhere in this file — the row records, the filter and
the sort ordering live in ``kenforma.ui.named_face_model`` precisely so
they can be tested on a machine with no display. The widget shell is
covered separately in ``tests/test_named_face_panel.py`` (display tier).
"""

from __future__ import annotations

import pytest

from kenforma.units import UnitSystem, inch, degree
from kenforma.part import Part, Material
from kenforma.ui.named_face_model import (
    COLUMNS,
    COLUMN_TITLES,
    UNKNOWN_KIND,
    FaceRow,
    NamedFaceModel,
    face_kind,
    rows_from_part,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units():
    return UnitSystem(length=inch, angle=degree)


@pytest.fixture
def part(units):
    return Part(units=units, name='inspector_fixture',
                material=Material.aluminum())


@pytest.fixture
def boxed_part(part):
    """A single rectangular extrude named 'Boss1' — six named faces."""
    @part.sketch(part.XY_plane, name='boss_sk')
    def boss_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(boss_sk, depth=0.5 * inch, name='Boss1')
    return part


@pytest.fixture
def ringed_part(part):
    """An annular extrude named 'Ring'. Since the kernel split annular
    laterals it names both cylinders — ``Ring.lateral_outer`` and
    ``Ring.lateral_inner`` — but neither has a predicted kind yet, so the
    panel still has to degrade them."""
    @part.sketch(part.XY_plane, name='ring_sk')
    def ring_sk(sk):
        origin = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(origin, 2 * inch, name='outer')
        sk.circle(origin, 1 * inch, name='inner')
        return sk
    part.extrude(ring_sk, depth=0.25 * inch, name='Ring')
    return part


@pytest.fixture
def oval_part(part):
    """An ellipse extrude named 'Oval' — its ``.lateral`` is a surface of
    extrusion with no analytic kind to predict."""
    @part.sketch(part.XY_plane, name='oval_sk')
    def oval_sk(sk):
        origin = sk.point(0 * inch, 0 * inch, name='O')
        sk.ellipse(origin, 2 * inch, 1 * inch, name='oval')
        return sk
    part.extrude(oval_sk, depth=0.25 * inch, name='Oval')
    return part


def _rows(*specs) -> list[FaceRow]:
    """Build FaceRows from ``(identifier, alias, kind, feature, status)``."""
    return [FaceRow(identifier=i, alias=a, kind=k, feature=f, status=s)
            for i, a, k, f, s in specs]


# ── FaceRow ───────────────────────────────────────────────────────────────────

class TestFaceRow:

    def test_display_name_prefers_alias(self):
        assert FaceRow('Boss1.top', alias='seat').display_name == 'seat'

    def test_display_name_falls_back_to_identifier(self):
        assert FaceRow('Boss1.top').display_name == 'Boss1.top'

    def test_is_active_reads_the_status_string(self):
        assert FaceRow('Boss1.top', status='active').is_active
        assert not FaceRow('Boss1.top', status='split').is_active

    def test_empty_query_matches_everything(self):
        assert FaceRow('Boss1.top').matches('')
        assert FaceRow('Boss1.top').matches('   ')

    def test_substring_match_on_identifier(self):
        row = FaceRow('HolePattern.instance_3.Cut1.wall')
        assert row.matches('instance_3')
        assert row.matches('wall')
        assert not row.matches('instance_4')

    def test_substring_match_is_case_insensitive(self):
        assert FaceRow('Boss1.top').matches('BOSS')
        assert FaceRow('Boss1.top', alias='Seat').matches('seat')

    def test_match_on_alias_when_identifier_misses(self):
        row = FaceRow('Cut1.wall', alias='bolt_bore')
        assert row.matches('bolt')
        assert not row.matches('bolt_hole')

    def test_query_whitespace_is_stripped(self):
        assert FaceRow('Boss1.top').matches('  top  ')


# ── Building rows from a Part ─────────────────────────────────────────────────

class TestRowsFromPart:

    def test_none_part_yields_no_rows(self):
        assert rows_from_part(None) == []

    def test_object_without_the_named_face_api_yields_no_rows(self):
        assert rows_from_part(object()) == []

    def test_empty_part_yields_no_rows(self, part):
        assert rows_from_part(part) == []

    def test_extrude_rows_cover_every_named_face(self, boxed_part):
        rows = rows_from_part(boxed_part)
        ids = {r.identifier for r in rows}
        assert ids == {f.identifier for f in boxed_part.all_named_faces()}
        assert 'Boss1.top' in ids
        assert 'Boss1.bottom' in ids

    def test_rows_carry_the_owning_feature_and_status(self, boxed_part):
        row = next(r for r in rows_from_part(boxed_part)
                   if r.identifier == 'Boss1.top')
        assert row.feature == 'Boss1'
        assert row.status == 'active'
        assert row.alias == ''

    def test_rows_carry_the_alias_once_set(self, boxed_part):
        boxed_part.rename_face('Boss1.top', 'mounting_face')
        row = next(r for r in rows_from_part(boxed_part)
                   if r.identifier == 'Boss1.top')
        assert row.alias == 'mounting_face'

    def test_planar_cap_faces_report_a_kind(self, boxed_part):
        row = next(r for r in rows_from_part(boxed_part)
                   if r.identifier == 'Boss1.top')
        assert row.kind == 'planar'

    def test_polyline_side_faces_report_a_planar_kind(self, boxed_part):
        # These used to be the panel's example of an unpredictable face.
        # expected_attrs now resolves an sk.polyline profile's side planes,
        # so the panel must show the kind rather than a dash — a '—' here
        # would be the panel withholding something the kernel knows.
        sides = [r for r in rows_from_part(boxed_part)
                 if '.side_' in r.identifier]
        assert sides, 'the fixture should produce side faces'
        for row in sides:
            assert row.kind == 'planar', row.identifier
            assert row.kind_reason == ''

    @pytest.mark.parametrize('identifier', ['Ring.lateral_outer',
                                           'Ring.lateral_inner'])
    def test_annular_laterals_report_a_cylindrical_kind(self, ringed_part,
                                                        identifier):
        # These were the panel's example of an unpredictable face until
        # the kernel split '.lateral' in two and the binder learned to
        # predict each cylinder. A '—' here would be the panel
        # withholding something the kernel knows.
        row = next(r for r in rows_from_part(ringed_part)
                   if r.identifier == identifier)
        assert row.kind == 'cylindrical'
        assert row.kind_reason == ''

    def test_annular_laterals_carry_the_predicted_radius(self, ringed_part):
        """Tangent mate-by-picking reads this instead of asking."""
        rows = {r.identifier: r for r in rows_from_part(ringed_part)}
        assert rows['Ring.lateral_outer'].radius_mm == pytest.approx(50.8)
        assert rows['Ring.lateral_inner'].radius_mm == pytest.approx(25.4)
        assert rows['Ring.top'].radius_mm is None

    def test_unpredictable_kinds_degrade_to_a_dash_with_a_reason(self, oval_part):
        # An ellipse profile is what's left: its lateral is a surface of
        # extrusion with no analytic kind to name, so the panel must say
        # so rather than guess.
        row = next(r for r in rows_from_part(oval_part)
                   if r.identifier == 'Oval.lateral')
        assert row.kind == UNKNOWN_KIND
        assert row.kind_reason


class TestFaceKind:

    def test_kind_never_raises_on_a_broken_face(self, boxed_part):
        """The inspector is read-only; a face the kernel chokes on must
        degrade to '—' rather than take the panel (or the run) down."""
        class Exploding:
            @property
            def identifier(self):
                raise RuntimeError('boom')
        label, reason = face_kind(Exploding(), boxed_part)
        assert label == UNKNOWN_KIND
        assert 'boom' in reason

    def test_kind_of_a_planar_cap(self, boxed_part):
        face = boxed_part.named_face('Boss1.bottom')
        label, reason = face_kind(face, boxed_part)
        assert label == 'planar'
        assert reason == ''


# ── Filtering ─────────────────────────────────────────────────────────────────

class TestFilter:

    @pytest.fixture
    def model(self):
        m = NamedFaceModel()
        m.set_rows(_rows(
            ('Boss1.top',    'seat', 'planar',      'Boss1', 'active'),
            ('Boss1.bottom', '',     'planar',      'Boss1', 'active'),
            ('Cut1.wall',    '',     'cylindrical', 'Cut1',  'active'),
        ))
        return m

    def test_no_filter_shows_everything(self, model):
        assert len(model.visible_rows()) == 3

    def test_filter_narrows_by_identifier_substring(self, model):
        model.filter_text = 'Boss1'
        assert [r.identifier for r in model.visible_rows()] == \
            ['Boss1.bottom', 'Boss1.top']

    def test_filter_narrows_by_alias_substring(self, model):
        model.filter_text = 'seat'
        assert [r.identifier for r in model.visible_rows()] == ['Boss1.top']

    def test_filter_is_case_insensitive(self, model):
        model.filter_text = 'CUT1'
        assert [r.identifier for r in model.visible_rows()] == ['Cut1.wall']

    def test_filter_with_no_hits_shows_nothing(self, model):
        model.filter_text = 'nope'
        assert model.visible_rows() == []

    def test_setting_filter_to_none_clears_it(self, model):
        model.filter_text = 'Cut1'
        model.filter_text = None
        assert model.filter_text == ''
        assert len(model.visible_rows()) == 3

    def test_all_rows_ignores_the_filter(self, model):
        model.filter_text = 'Cut1'
        assert len(model.all_rows()) == 3


# ── Sorting ───────────────────────────────────────────────────────────────────

class TestSort:

    @pytest.fixture
    def model(self):
        m = NamedFaceModel()
        m.set_rows(_rows(
            ('Cut1.wall',    'bore', 'cylindrical', 'Cut1',  'removed'),
            ('Boss1.top',    '',     'planar',      'Boss1', 'active'),
            ('Boss1.side_0', 'seat', UNKNOWN_KIND,  'Boss1', 'active'),
        ))
        return m

    def test_default_sort_is_identifier_ascending(self, model):
        assert model.sort_column == 'id'
        assert not model.descending
        assert [r.identifier for r in model.visible_rows()] == \
            ['Boss1.side_0', 'Boss1.top', 'Cut1.wall']

    def test_descending_reverses(self, model):
        model.set_sort('id', descending=True)
        assert [r.identifier for r in model.visible_rows()] == \
            ['Cut1.wall', 'Boss1.top', 'Boss1.side_0']

    def test_alias_sort_puts_unaliased_rows_last(self, model):
        model.set_sort('alias')
        assert [r.identifier for r in model.visible_rows()] == \
            ['Cut1.wall', 'Boss1.side_0', 'Boss1.top']

    def test_kind_sort_puts_unknown_kinds_last(self, model):
        model.set_sort('kind')
        assert [r.kind for r in model.visible_rows()] == \
            ['cylindrical', 'planar', UNKNOWN_KIND]

    def test_feature_sort_groups_by_owning_feature(self, model):
        model.set_sort('feature')
        assert [r.feature for r in model.visible_rows()] == \
            ['Boss1', 'Boss1', 'Cut1']

    def test_status_sort_orders_by_status_string(self, model):
        model.set_sort('status')
        assert [r.status for r in model.visible_rows()] == \
            ['active', 'active', 'removed']

    def test_toggle_sort_on_a_new_column_starts_ascending(self, model):
        model.set_sort('id', descending=True)
        model.toggle_sort('feature')
        assert model.sort_column == 'feature'
        assert not model.descending

    def test_toggle_sort_on_the_same_column_flips(self, model):
        model.toggle_sort('id')
        assert model.descending
        model.toggle_sort('id')
        assert not model.descending

    def test_unknown_columns_are_ignored(self, model):
        model.set_sort('nope')
        assert model.sort_column == 'id'
        model.toggle_sort('nope')
        assert model.sort_column == 'id'

    def test_sort_is_total_so_repeated_calls_agree(self, model):
        model.set_sort('feature')
        first = [r.identifier for r in model.visible_rows()]
        assert first == [r.identifier for r in model.visible_rows()]


# ── Model lifecycle ───────────────────────────────────────────────────────────

class TestModelLifecycle:

    def test_load_part_populates(self, boxed_part):
        m = NamedFaceModel()
        m.load_part(boxed_part)
        assert len(m) == len(boxed_part.all_named_faces())

    def test_load_part_keeps_the_filter_and_sort(self, boxed_part):
        m = NamedFaceModel()
        m.filter_text = 'top'
        m.set_sort('feature', descending=True)
        m.load_part(boxed_part)
        assert m.filter_text == 'top'
        assert m.sort_column == 'feature' and m.descending
        assert [r.identifier for r in m.visible_rows()] == ['Boss1.top']

    def test_clear_empties_rows_but_keeps_the_view(self, boxed_part):
        m = NamedFaceModel()
        m.load_part(boxed_part)
        m.filter_text = 'top'
        m.clear()
        assert len(m) == 0
        assert m.visible_rows() == []
        assert m.filter_text == 'top'

    def test_load_part_none_clears(self, boxed_part):
        m = NamedFaceModel()
        m.load_part(boxed_part)
        m.load_part(None)
        assert len(m) == 0

    def test_row_for_identifier_finds_and_misses(self, boxed_part):
        m = NamedFaceModel()
        m.load_part(boxed_part)
        assert m.row_for_identifier('Boss1.top').identifier == 'Boss1.top'
        assert m.row_for_identifier('Nope.top') is None

    def test_row_for_identifier_ignores_the_filter(self, boxed_part):
        m = NamedFaceModel()
        m.load_part(boxed_part)
        m.filter_text = 'bottom'
        assert m.row_for_identifier('Boss1.top') is not None


class TestSummary:

    def test_summary_with_no_rows(self):
        assert NamedFaceModel().summary() == 'no named faces'

    def test_summary_with_one_row(self):
        m = NamedFaceModel()
        m.set_rows(_rows(('Boss1.top', '', 'planar', 'Boss1', 'active')))
        assert m.summary() == '1 face'

    def test_summary_with_every_row_visible(self, boxed_part):
        m = NamedFaceModel()
        m.load_part(boxed_part)
        assert m.summary() == f'{len(m)} faces'

    def test_summary_reports_the_filtered_count(self, boxed_part):
        m = NamedFaceModel()
        m.load_part(boxed_part)
        m.filter_text = 'Boss1.top'
        assert m.summary() == f'1 of {len(m)} faces'


# ── Non-active faces stay listed ──────────────────────────────────────────────

class TestNonActiveFacesAreListed:

    def test_rows_come_from_all_named_faces_not_just_active(self, part):
        """A face that a later feature split or removed must stay in the
        list carrying its FaceStatus — hiding it is exactly the confusion
        the inspector exists to remove."""
        @part.sketch(part.XY_plane, name='sk')
        def sk(s):
            s.polyline([
                (0 * inch, 0 * inch),
                (2 * inch, 0 * inch),
                (2 * inch, 2 * inch),
                (0 * inch, 2 * inch),
            ])
            return s
        part.extrude(sk, depth=1 * inch, name='Boss1')

        # Fake a status transition through the registry so the test does
        # not depend on which feature kinds happen to consume faces
        # today. REMOVED rather than the retired SPLIT (2026-09-09):
        # the point is that a non-ACTIVE face still reaches the panel,
        # and REMOVED is a status the propagators actually assign.
        from kenforma.geometry import FaceStatus
        part._face_registry.transition('Boss1.top', FaceStatus.REMOVED, 'Cut1')

        rows = rows_from_part(part)
        by_id = {r.identifier: r for r in rows}
        assert by_id['Boss1.top'].status == 'removed'
        assert not by_id['Boss1.top'].is_active
        # And it is still visible in the model, not filtered out.
        m = NamedFaceModel()
        m.load_part(part)
        assert 'Boss1.top' in {r.identifier for r in m.visible_rows()}


# ── Column metadata ───────────────────────────────────────────────────────────

def test_every_column_has_a_title():
    assert set(COLUMNS) == set(COLUMN_TITLES)
    assert COLUMNS[0] == 'id'
