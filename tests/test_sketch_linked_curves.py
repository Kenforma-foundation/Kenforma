"""Linked sketch curves: intersection, silhouette, and face curves.

``sk.intersection_curve``, ``sk.silhouette`` and ``sk.face_curves``
write sketch entities that keep a source identifier. They re-derive
when the model changes. Old ``to_dict`` dumps without
``linked_format`` load unchanged. A refusal leaves the sketch
untouched, including auto-name counters.
"""

from __future__ import annotations

import json
import pickle
import weakref
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.part import Material, Part
from kenforma.sketch import (
    LINKED_SOURCE_MISSING,
    LinkedError,
    LinkedPolyline,
    LinkedSource,
    SKETCH_LINKED_FORMAT,
    Sketch,
    SketchPlane,
)
from kenforma.sketch._base import ConstraintExpr
from kenforma.sketch._linked import (
    BAD_UV,
    CONSTRAINED_RELINK,
    DEGENERATE,
    FACE_CURVES,
    FORMAT_EMPTY,
    FORMAT_LINK_FIELDS,
    FORMAT_NON_POSITIVE,
    FORMAT_NOT_INT,
    INTERSECTION,
    LINKED_CYCLE,
    LINKED_ORDER,
    NO_FACE_CURVES,
    SILHOUETTE,
    WALK_FAILED,
    _stop_before_sketch,
    linked_entities,
    mark_linked,
    rebuild_linked_curves,
    refresh_all_linked_curves,
    sketch_from_dict,
)
from kenforma.units import UnitSystem, degree, mm


_FIXTURE = (
    Path(__file__).resolve().parent
    / 'fixtures' / 'sketch_linked' / 'pre_linked.json'
)

_MISSING = "Cannot intersection_curve 'Pad': the source is missing."


def _units():
    return UnitSystem(length=mm, angle=degree)


def _part(name='linked'):
    return Part(
        name=name,
        units=_units(),
        material=Material.aluminum(),
    )


def _xz_sketch():
    return Sketch(plane=SketchPlane.XZ, units=_units(), name='section')


def _xy_sketch():
    return Sketch(plane=SketchPlane.XY, units=_units(), name='grid')


def _line(y_m, ident='Pad'):
    return LinkedSource(
        INTERSECTION, ident,
        curves=(
            LinkedPolyline(((0.0, y_m), (0.02, y_m)), closed=False),
        ),
    )


def _lines(ys, ident='Pad'):
    return LinkedSource(
        INTERSECTION, ident,
        curves=tuple(
            LinkedPolyline(((0.0, y), (0.02, y)), closed=False) for y in ys
        ),
    )


def _split_rect(ident='Pad'):
    return LinkedSource(
        INTERSECTION, ident,
        curves=(
            LinkedPolyline(((0.0, 0.0), (0.01, 0.0)), closed=False),
            LinkedPolyline(((0.01, 0.0), (0.02, 0.0)), closed=False),
            LinkedPolyline(((0.02, 0.0), (0.02, 0.01)), closed=False),
            LinkedPolyline(((0.02, 0.01), (0.01, 0.01)), closed=False),
            LinkedPolyline(((0.01, 0.01), (0.0, 0.01)), closed=False),
            LinkedPolyline(((0.0, 0.01), (0.0, 0.0)), closed=False),
        ),
    )


def _merged_rect(ident='Pad'):
    return LinkedSource(
        INTERSECTION, ident,
        curves=(
            LinkedPolyline(((0.0, 0.0), (0.02, 0.0)), closed=False),
            LinkedPolyline(((0.02, 0.0), (0.02, 0.01)), closed=False),
            LinkedPolyline(((0.02, 0.01), (0.0, 0.01)), closed=False),
            LinkedPolyline(((0.0, 0.01), (0.0, 0.0)), closed=False),
        ),
    )


def _constraint_still_bound(expr, entities):
    from kenforma.sketch._linked import _constraint_names

    held = []
    for entity in entities:
        held.append(entity)
        for attr in ('_start', '_end', '_center'):
            point = getattr(entity, attr, None)
            if point is not None:
                held.append(point)
    return any(_constraint_names(expr, item) for item in held)


def _host(source):
    sources = {source.identifier: source}

    def resolve_linked_curves(kind, ident, params):
        if ident not in sources:
            return None
        return sources[ident]

    return SimpleNamespace(
        resolve_linked_curves=resolve_linked_curves,
        sources=sources,
    )


def _curve(sketch, index=0):
    found = linked_entities(sketch)
    assert found, 'expected a linked curve'
    found.sort(key=lambda item: int(getattr(item, 'link_index', 0) or 0))
    return found[index]


def _points(entity):
    from kenforma.sketch._linked import _points_si
    return _points_si(entity)


class TestLiterals:
    def test_missing_source_string_is_exact(self):
        assert LINKED_SOURCE_MISSING == (
            "Cannot {op} '{ident}': the source is missing.")
        assert LINKED_SOURCE_MISSING.format(
            op='intersection_curve', ident='Pad') == _MISSING
        assert SKETCH_LINKED_FORMAT == 1
        assert BAD_UV == 'sk.face_curves: u and v must be integers ≥ 0.'
        assert LINKED_CYCLE == (
            "Cannot {op} '{ident}': that source is produced by this sketch.")
        assert LINKED_ORDER == (
            "Cannot {op} '{ident}': that source is defined after this sketch.")
        assert WALK_FAILED == (
            'sk.silhouette: outline walk of {ident!r} failed.')
        assert CONSTRAINED_RELINK == (
            "Cannot {op} '{ident}': rebuild would drop, retarget or change "
            'the kind of a constrained linked curve.')


class TestCreation:
    def test_intersection_curve_writes_a_linked_entity(self):
        sk = _xz_sketch()
        source = _line(0.005)
        created = sk.intersection_curve(source, name='cut')
        assert len(created) == 1
        entity = created[0]
        assert entity.name == 'cut'
        assert entity.link_kind == INTERSECTION
        assert entity.link_source == 'Pad'
        assert entity.link_index == 0
        assert entity.link_id == 'intersection_curve:Pad:0'
        ys = [p[1] for p in _points(entity)]
        assert ys[0] == pytest.approx(0.005, abs=1e-12)
        assert ys[1] == pytest.approx(0.005, abs=1e-12)
        xs = [p[0] for p in _points(entity)]
        assert xs[0] == pytest.approx(0.0, abs=1e-12)
        assert xs[1] == pytest.approx(0.02, abs=1e-12)

    def test_name_is_applied_to_every_curve(self):
        sk = _xz_sketch()
        created = sk.intersection_curve(_lines((0.005, 0.008)), name='sec')
        assert [entity.name for entity in created] == ['sec', 'sec_2']
        assert [entity.link_index for entity in created] == [0, 1]


class TestOwningPartWeakref:
    """``@part.sketch`` stores ``_part`` as a weakref. Linked curves
    must unwrap it; pierce stays ``_part``-only and does not.
    """

    def test_string_id_inside_sketch_wrapper_resolves(self):
        part = _part()
        host = _host(_line(0.005))
        part.resolve_linked_curves = host.resolve_linked_curves
        captured = {}

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            captured['during'] = isinstance(sk._part, weakref.ref)
            created = sk.intersection_curve('Pad', name='front')
            captured['created'] = created
            return sk

        sketch = cut()
        assert captured['during'] is True
        assert len(captured['created']) == 1
        entity = captured['created'][0]
        assert entity.name == 'front'
        assert entity.link_kind == INTERSECTION
        assert entity.link_source == 'Pad'
        assert '_part' not in sketch.__dict__

    def test_silhouette_and_face_curves_unwrap_part_weakref(self):
        part = _part()
        host = _host(_line(0.005, 'Pad'))
        host.sources['Face'] = _line(0.008, 'Face')
        part.resolve_linked_curves = host.resolve_linked_curves
        for kind, call, ident in (
            (SILHOUETTE, lambda sk: sk.silhouette('Pad'), 'Pad'),
            (FACE_CURVES, lambda sk: sk.face_curves('Face', u=1, v=1), 'Face'),
        ):
            sk = _xz_sketch()
            sk._part = weakref.ref(part)
            created = call(sk)
            assert len(created) == 1
            assert created[0].link_kind == kind
            assert created[0].link_source == ident

    def test_part_ref_still_resolves_after_part_is_popped(self):
        part = _part()
        host = _host(_line(0.005))
        part.resolve_linked_curves = host.resolve_linked_curves
        sk = _xz_sketch()
        sk._part_ref = weakref.ref(part)
        created = sk.intersection_curve('Pad')
        assert len(created) == 1
        assert created[0].link_source == 'Pad'


class TestUpdate:
    def test_source_move_updates_the_linked_entity(self):
        sk = _xz_sketch()
        host = _host(_line(0.005))
        sk._part = host
        sk.intersection_curve(_line(0.005))
        entity = _curve(sk)
        assert _points(entity)[0][1] == pytest.approx(0.005, abs=1e-12)

        host.sources['Pad'] = _line(0.012)
        rebuild_linked_curves(sk, host)
        assert _points(entity)[0][1] == pytest.approx(0.012, abs=1e-12)
        assert _points(entity)[1][1] == pytest.approx(0.012, abs=1e-12)

    def test_count_change_remints_by_link_id(self):
        sk = _xz_sketch()
        host = _host(_lines((0.005, 0.008)))
        sk._part = host
        created = sk.intersection_curve(_lines((0.005, 0.008)))
        assert len(created) == 2
        first_id = created[0].link_id
        host.sources['Pad'] = _lines((0.012,))
        rebuild_linked_curves(sk, host)
        found = linked_entities(sk)
        assert len(found) == 1
        assert found[0].link_id == first_id
        assert _points(found[0])[0][1] == pytest.approx(0.012, abs=1e-12)


class TestConstrainedRelink:
    def test_constraint_names_walks_a_compound_and_a_point(self):
        from kenforma.sketch._linked import _constraint_names

        sk = _xz_sketch()
        a = sk.point(0.0 * mm, 0.0 * mm)
        b = sk.point(10.0 * mm, 0.0 * mm)
        line = sk.line(a, b)
        other = sk.point(0.0 * mm, 10.0 * mm)
        simple = sk.length(line) == 10.0 * mm
        compound = ConstraintExpr(
            kind='group', lhs=sk.horizontal(line), rhs=simple)
        point_expr = sk.coincident(line.start, other)
        assert _constraint_names(simple, line)
        assert _constraint_names(compound, line)
        assert _constraint_names(point_expr, line.start)
        assert not _constraint_names(point_expr, line)
        assert not _constraint_names(simple, other)

    def test_six_to_four_merge_with_user_constraints_is_refused(self):
        sk = _xz_sketch()
        six = _split_rect()
        host = _host(six)
        sk._part = host
        created = sk.intersection_curve(six)
        assert len(created) == 6
        dropped = created[0]
        shifted = created[3]
        sk.constrain(sk.length(dropped) == 10.0 * mm)
        sk.constrain(sk.coincident(shifted.start, created[2].end))
        sk.constrain(ConstraintExpr(
            kind='group',
            lhs=sk.horizontal(created[1]),
            rhs=sk.length(created[4]) == 10.0 * mm,
        ))
        before_ids = [entity.id for entity in sk.entities]
        before_names = [entity.name for entity in sk.entities]
        before_counters = dict(sk._counters)
        before_constraints = list(sk._constraints)
        before_links = [
            (entity.link_id, entity.link_kind, _points(entity))
            for entity in created
        ]
        host.sources['Pad'] = _merged_rect()
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert caught.value.code == 'constrained_relink'
        assert str(caught.value) == CONSTRAINED_RELINK.format(
            op=INTERSECTION, ident='Pad')
        assert [entity.id for entity in sk.entities] == before_ids
        assert [entity.name for entity in sk.entities] == before_names
        assert dict(sk._counters) == before_counters
        assert list(sk._constraints) == before_constraints
        found = linked_entities(sk)
        assert [
            (entity.link_id, entity.link_kind, _points(entity))
            for entity in found
        ] == before_links
        for expr in sk._constraints:
            assert _constraint_still_bound(expr, list(sk._entities))

    def test_constrained_source_move_follows_and_keeps_constraints(self):
        sk = _xz_sketch()
        host = _host(_line(0.005))
        sk._part = host
        entity = sk.intersection_curve(_line(0.005))[0]
        sk.constrain(sk.length(entity) == 20.0 * mm)
        exprs = list(sk._constraints)
        link_id = entity.link_id
        host.sources['Pad'] = _line(0.012)
        rebuild_linked_curves(sk, host)
        assert _points(entity)[0][1] == pytest.approx(0.012, abs=1e-12)
        assert _points(entity)[1][1] == pytest.approx(0.012, abs=1e-12)
        assert list(sk._constraints) == exprs
        assert entity.link_id == link_id
        assert type(entity).__name__ == 'SketchLine'

    def test_equal_count_reorder_binds_the_same_edge_not_the_slot(self):
        sk = _xz_sketch()
        host = _host(_lines((0.005, 0.012)))
        sk._part = host
        created = sk.intersection_curve(_lines((0.005, 0.012)))
        low = created[0]
        assert _points(low)[0][1] == pytest.approx(0.005, abs=1e-12)
        sk.constrain(sk.length(low) == 20.0 * mm)
        exprs = list(sk._constraints)
        # Walk order flips; both edges nudge. Index-0 pairing would
        # retarget the constraint onto 0.013. Unique nearest keeps 0.006.
        host.sources['Pad'] = _lines((0.013, 0.006))
        rebuild_linked_curves(sk, host)
        assert _points(low)[0][1] == pytest.approx(0.006, abs=1e-12)
        assert _points(low)[1][1] == pytest.approx(0.006, abs=1e-12)
        assert list(sk._constraints) == exprs
        highs = [
            entity for entity in linked_entities(sk) if entity is not low]
        assert highs
        assert _points(highs[0])[0][1] == pytest.approx(0.013, abs=1e-12)

    def test_ambiguous_or_taken_slot_raises_and_leaves_state(self):
        sk = _xz_sketch()
        host = _host(_lines((0.005, 0.015)))
        sk._part = host
        created = sk.intersection_curve(_lines((0.005, 0.015)))
        low = created[0]
        sk.constrain(sk.length(low) == 20.0 * mm)
        before_ids = [entity.id for entity in sk.entities]
        before_points = [_points(entity) for entity in created]
        before_constraints = list(sk._constraints)
        # Two new lines sit equally far from the constrained edge.
        host.sources['Pad'] = _lines((0.010, 0.000))
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert caught.value.code == 'constrained_relink'
        assert str(caught.value) == CONSTRAINED_RELINK.format(
            op=INTERSECTION, ident='Pad')
        assert [entity.id for entity in sk.entities] == before_ids
        assert [_points(entity) for entity in created] == before_points
        assert list(sk._constraints) == before_constraints

        host.sources['Pad'] = _lines((0.015, 0.020))
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert caught.value.code == 'constrained_relink'
        assert str(caught.value) == CONSTRAINED_RELINK.format(
            op=INTERSECTION, ident='Pad')
        assert [entity.id for entity in sk.entities] == before_ids
        assert [_points(entity) for entity in created] == before_points
        assert list(sk._constraints) == before_constraints

    def test_near_tie_raises_constrained_relink(self):
        sk = _xz_sketch()
        host = _host(_lines((0.005, 0.015)))
        sk._part = host
        created = sk.intersection_curve(_lines((0.005, 0.015)))
        low = created[0]
        sk.constrain(sk.length(low) == 20.0 * mm)
        before_ids = [entity.id for entity in sk.entities]
        before_points = [_points(entity) for entity in created]
        # 0.010 and 0.00002 are a relative near-tie around 0.005.
        # Exact equality would pick 0.00002.
        host.sources['Pad'] = _lines((0.010, 0.00002))
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert caught.value.code == 'constrained_relink'
        assert str(caught.value) == CONSTRAINED_RELINK.format(
            op=INTERSECTION, ident='Pad')
        assert [entity.id for entity in sk.entities] == before_ids
        assert [_points(entity) for entity in created] == before_points

    def test_far_match_cap_raises_constrained_relink(self):
        sk = _xz_sketch()
        host = _host(_line(0.005))
        sk._part = host
        entity = sk.intersection_curve(_line(0.005))[0]
        sk.constrain(sk.length(entity) == 20.0 * mm)
        before = _points(entity)
        host.sources['Pad'] = _line(2.0)
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert caught.value.code == 'constrained_relink'
        assert str(caught.value) == CONSTRAINED_RELINK.format(
            op=INTERSECTION, ident='Pad')
        assert _points(entity) == before

    def test_arc_distance_scales_angle_by_radius(self):
        from kenforma.sketch._linked import LinkedCurve, _curve_distance, _curve_key

        arc = LinkedCurve(
            kind='arc', center=(0.0, 0.0), radius=0.010,
            start_angle=0.0, sweep=1.0)
        spun = LinkedCurve(
            kind='arc', center=(0.0, 0.0), radius=0.010,
            start_angle=0.2, sweep=1.0)
        assert _curve_distance(_curve_key(arc), _curve_key(spun)) == (
            pytest.approx((0.010 * 0.2) ** 2, rel=1e-9))
        ellipse = LinkedCurve(
            kind='ellipse', center=(0.0, 0.0),
            major=0.020, minor=0.010, angle=0.0)
        rotated = LinkedCurve(
            kind='ellipse', center=(0.0, 0.0),
            major=0.020, minor=0.010, angle=0.3)
        assert _curve_distance(_curve_key(ellipse), _curve_key(rotated)) == (
            pytest.approx((0.020 * 0.3) ** 2, rel=1e-9))

    def test_constrained_kind_change_is_refused(self):
        from kenforma.sketch._linked import LinkedCurve

        sk = _xz_sketch()
        host = _host(_line(0.005))
        sk._part = host
        entity = sk.intersection_curve(_line(0.005))[0]
        sk.constrain(sk.length(entity) == 20.0 * mm)
        before = _points(entity)
        host.sources['Pad'] = LinkedSource(
            INTERSECTION, 'Pad',
            curves=(
                LinkedCurve(
                    kind='circle', center=(0.01, 0.005), radius=0.005,
                    closed=True),
            ),
        )
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert caught.value.code == 'constrained_relink'
        assert _points(entity) == before
        assert type(entity).__name__ == 'SketchLine'
        assert list(sk._constraints)

    def test_count_increase_adds_the_new_curve(self):
        sk = _xz_sketch()
        host = _host(_lines((0.005,)))
        sk._part = host
        sk.intersection_curve(_lines((0.005,)))
        host.sources['Pad'] = _lines((0.005, 0.009))
        rebuild_linked_curves(sk, host)
        found = linked_entities(sk)
        assert len(found) == 2
        ys = sorted(_points(entity)[0][1] for entity in found)
        assert ys[0] == pytest.approx(0.005, abs=1e-12)
        assert ys[1] == pytest.approx(0.009, abs=1e-12)

    def test_two_groups_refuse_all_or_nothing(self):
        sk = _xz_sketch()
        host = _host(_line(0.005, 'Pad'))
        host.sources['Boss'] = _line(0.008, 'Boss')
        sk._part = host
        pad = sk.intersection_curve(_line(0.005, 'Pad'))[0]
        boss = sk.intersection_curve(_line(0.008, 'Boss'))[0]
        host.sources['Pad'] = _line(0.012, 'Pad')
        del host.sources['Boss']
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op=INTERSECTION, ident='Boss')
        assert caught.value.code == 'missing_source'
        assert _points(pad)[0][1] == pytest.approx(0.005, abs=1e-12)
        assert _points(boss)[0][1] == pytest.approx(0.008, abs=1e-12)

    def test_rebuild_twice_is_deterministic(self):
        sk = _xz_sketch()
        host = _host(_lines((0.005, 0.008)))
        sk._part = host
        sk.intersection_curve(_lines((0.005, 0.008)), name='sec')
        first = sk.to_dict()
        rebuild_linked_curves(sk, host)
        second = sk.to_dict()
        rebuild_linked_curves(sk, host)
        third = sk.to_dict()
        assert first['entities'] == second['entities'] == third['entities']


class TestRoundTrip:
    def test_to_dict_round_trip_preserves_the_link(self):
        sk = _xz_sketch()
        host = _host(_line(0.005))
        sk._part = host
        sk.intersection_curve(_line(0.005), name='cut')
        payload = sk.to_dict()
        assert payload['linked_format'] == SKETCH_LINKED_FORMAT
        rec = next(e for e in payload['entities'] if e.get('link_kind'))
        assert rec['name'] == 'cut'
        assert rec['link_kind'] == INTERSECTION
        assert rec['link_source'] == 'Pad'
        assert rec['link_index'] == 0
        assert rec['link_id'] == 'intersection_curve:Pad:0'
        assert rec['points_si'][0][1] == pytest.approx(0.005, abs=1e-12)

        loaded = sketch_from_dict(payload, units=_units())
        entity = _curve(loaded)
        assert entity.name == 'cut'
        assert entity.link_kind == INTERSECTION
        assert entity.link_source == 'Pad'
        assert _points(entity)[0][1] == pytest.approx(0.005, abs=1e-12)

        host.sources['Pad'] = _line(0.012)
        rebuild_linked_curves(loaded, host)
        assert _points(entity)[0][1] == pytest.approx(0.012, abs=1e-12)
        assert _curve(loaded).name == 'cut'

    def test_pickle_preserves_the_link(self):
        sk = _xz_sketch()
        sk.intersection_curve(_line(0.005), name='cut')
        cloned = pickle.loads(pickle.dumps(sk))
        entity = _curve(cloned)
        assert entity.link_kind == INTERSECTION
        assert entity.link_source == 'Pad'
        assert entity.name == 'cut'
        assert _points(entity)[1][0] == pytest.approx(0.02, abs=1e-12)

    def test_dump_without_links_omits_the_format_key(self):
        sk = _xz_sketch()
        sk.point(0.0 * mm, 0.0 * mm)
        payload = sk.to_dict()
        assert 'linked_format' not in payload
        for rec in payload['entities']:
            assert 'link_kind' not in rec
            assert 'link_source' not in rec


class TestRefusal:
    def test_missing_source_leaves_state_and_auto_names(self):
        sk = _xz_sketch()
        before_ids = [entity.id for entity in sk.entities]
        before_counters = dict(sk._counters)
        before_names = [entity.name for entity in sk.entities]
        before_constraints = list(sk._constraints)
        before_registry = dict(sk._registry._registry)
        before_reg_counters = dict(sk._registry._counters)
        with pytest.raises(LinkedError) as caught:
            sk.intersection_curve('Pad')
        assert str(caught.value) == _MISSING
        assert caught.value.code == 'missing_source'
        assert [entity.id for entity in sk.entities] == before_ids
        assert dict(sk._counters) == before_counters
        assert [entity.name for entity in sk.entities] == before_names
        assert list(sk._constraints) == before_constraints
        assert dict(sk._registry._registry) == before_registry
        assert dict(sk._registry._counters) == before_reg_counters
        assert linked_entities(sk) == []

    def test_bad_uv_leaves_state_and_auto_names(self):
        sk = _xy_sketch()
        before_ids = [entity.id for entity in sk.entities]
        before_counters = dict(sk._counters)
        with pytest.raises(LinkedError) as caught:
            sk.face_curves('Pad.top', u=-1, v=1)
        assert str(caught.value) == BAD_UV
        assert caught.value.code == 'bad_uv'
        assert [entity.id for entity in sk.entities] == before_ids
        assert dict(sk._counters) == before_counters

    def test_zero_isolines_leave_auto_names(self):
        sk = _xy_sketch()
        host = _host(LinkedSource(FACE_CURVES, 'Pad.top', curves=()))
        sk._part = host
        before_counters = dict(sk._counters)
        with pytest.raises(LinkedError) as caught:
            sk.face_curves('Pad.top', u=0, v=0)
        assert str(caught.value) == NO_FACE_CURVES.format(ident='Pad.top')
        assert dict(sk._counters) == before_counters

    def test_missing_source_on_rebuild_does_not_keep_a_stale_success(self):
        sk = _xz_sketch()
        host = _host(_line(0.005))
        sk._part = host
        entity = sk.intersection_curve(_line(0.005))[0]
        before = _points(entity)
        host.sources.clear()
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sk, host)
        assert str(caught.value) == _MISSING
        assert _points(entity) == before
        assert entity.link_kind == INTERSECTION

    def test_second_polyline_refusal_restores_mid_mint(self):
        sk = _xz_sketch()
        sk.line(
            sk.point(0.0 * mm, 0.0 * mm),
            sk.point(1.0 * mm, 0.0 * mm),
            name='sec_2',
        )
        before_ids = [entity.id for entity in sk.entities]
        before_counters = dict(sk._counters)
        before_names = [entity.name for entity in sk.entities]
        before_registry = dict(sk._registry._registry)
        with pytest.raises(ValueError):
            sk.intersection_curve(_lines((0.005, 0.008)), name='sec')
        assert [entity.id for entity in sk.entities] == before_ids
        assert dict(sk._counters) == before_counters
        assert [entity.name for entity in sk.entities] == before_names
        assert dict(sk._registry._registry) == before_registry
        assert linked_entities(sk) == []

    def test_degenerate_second_curve_is_refused(self):
        sk = _xz_sketch()
        source = LinkedSource(
            INTERSECTION, 'Pad',
            curves=(
                LinkedPolyline(((0.0, 0.005), (0.02, 0.005))),
                LinkedPolyline(((0.0, 0.008),)),
            ),
        )
        before_counters = dict(sk._counters)
        with pytest.raises(LinkedError) as caught:
            sk.intersection_curve(source)
        assert caught.value.code == 'degenerate'
        assert str(caught.value) == DEGENERATE.format(op=INTERSECTION)
        assert dict(sk._counters) == before_counters
        assert linked_entities(sk) == []


class TestOldFormat:
    def test_old_format_fixture_loads(self):
        raw = _FIXTURE.read_text(encoding='utf-8')
        payload = json.loads(raw)
        assert 'linked_format' not in payload
        for rec in payload['entities']:
            assert 'link_kind' not in rec
            assert 'link_source' not in rec
        sk = sketch_from_dict(payload, units=_units())
        assert linked_entities(sk) == []
        assert 'linked_format' not in sk.to_dict()
        names = [entity.name for entity in sk.entities if entity.name != 'origin']
        assert names == ['E0']
        entity = next(e for e in sk.entities if e.name == 'E0')
        assert getattr(entity, 'form', None) == 'points'
        assert entity.n_points == 2
        assert entity.closed is False

    def test_newer_linked_format_is_refused(self):
        payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
        payload['linked_format'] = SKETCH_LINKED_FORMAT + 1
        with pytest.raises(LinkedError, match='linked_format'):
            sketch_from_dict(payload, units=_units())

    def test_bool_linked_format_is_refused(self):
        payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
        payload['linked_format'] = True
        with pytest.raises(LinkedError) as caught:
            sketch_from_dict(payload, units=_units())
        assert caught.value.code == 'linked_format'
        assert str(caught.value) == FORMAT_NOT_INT.format(raw=True)

    def test_zero_and_negative_linked_format_are_refused(self):
        payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
        for raw in (0, -1):
            payload['linked_format'] = raw
            with pytest.raises(LinkedError) as caught:
                sketch_from_dict(payload, units=_units())
            assert str(caught.value) == FORMAT_NON_POSITIVE.format(raw=raw)

    def test_non_int_string_linked_format_is_refused(self):
        payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
        payload['linked_format'] = '1'
        with pytest.raises(LinkedError) as caught:
            sketch_from_dict(payload, units=_units())
        assert str(caught.value) == FORMAT_NOT_INT.format(raw='1')

    def test_link_fields_without_format_are_refused(self):
        payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
        payload['entities'][0]['link_kind'] = INTERSECTION
        payload['entities'][0]['link_source'] = 'Pad'
        with pytest.raises(LinkedError) as caught:
            sketch_from_dict(payload, units=_units())
        assert str(caught.value) == FORMAT_LINK_FIELDS

    def test_v1_without_link_fields_is_refused(self):
        payload = json.loads(_FIXTURE.read_text(encoding='utf-8'))
        payload['linked_format'] = 1
        with pytest.raises(LinkedError) as caught:
            sketch_from_dict(payload, units=_units())
        assert str(caught.value) == FORMAT_EMPTY


class TestCycle:
    def test_self_cycle_is_refused(self):
        part = _part()

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')
        sketch = part.get_feature('pad').params['sketch']
        dummy = sketch.curve_points(
            [(0.0 * mm, 0.0 * mm), (10.0 * mm, 0.0 * mm)])
        mark_linked(dummy, SILHOUETTE, 'Pad', 0)
        with pytest.raises(LinkedError) as caught:
            rebuild_linked_curves(sketch, part)
        assert caught.value.code == 'cycle'
        assert str(caught.value) == LINKED_CYCLE.format(
            op=SILHOUETTE, ident='Pad')
        assert dummy.link_kind == SILHOUETTE


class TestTwoSketches:
    def test_refresh_all_refuses_every_sketch(self):
        part = _part()

        @part.sketch(part.XZ_plane, name='one')
        def one(sk):
            return sk

        @part.sketch(part.XZ_plane, name='two')
        def two(sk):
            return sk

        first = one()
        second = two()
        host = _host(_line(0.005, 'Pad'))
        host.sources['Boss'] = _line(0.008, 'Boss')
        part.resolve_linked_curves = host.resolve_linked_curves
        first._part = part
        second._part = part
        pad = first.intersection_curve(_line(0.005, 'Pad'))[0]
        boss = second.intersection_curve(_line(0.008, 'Boss'))[0]
        host.sources['Pad'] = _line(0.012, 'Pad')
        del host.sources['Boss']
        with pytest.raises(LinkedError) as caught:
            refresh_all_linked_curves(part)
        assert caught.value.code == 'missing_source'
        assert _points(pad)[0][1] == pytest.approx(0.005, abs=1e-12)
        assert _points(boss)[0][1] == pytest.approx(0.008, abs=1e-12)


class TestBSplineForm:
    def test_de_boor_hits_the_clamped_endpoints(self):
        from kenforma.sketch._entities_curve import _de_boor, _eval_bspline_si

        poles = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]
        knots = [0.0, 0.0, 0.5, 1.0, 1.0]
        start = _de_boor(poles, knots, 1, 0.0)
        end = _de_boor(poles, knots, 1, 1.0)
        assert start[0] == pytest.approx(0.0, abs=1e-12)
        assert start[1] == pytest.approx(0.0, abs=1e-12)
        assert end[0] == pytest.approx(1.0, abs=1e-12)
        assert end[1] == pytest.approx(1.0, abs=1e-12)
        sampled = _eval_bspline_si(
            poles, knots, (2, 1, 2), 1, False, 5)
        assert sampled[0][0] == pytest.approx(0.0, abs=1e-12)
        assert sampled[-1][0] == pytest.approx(1.0, abs=1e-12)
        assert sampled[-1][1] == pytest.approx(1.0, abs=1e-12)

    def test_periodic_sampling_omits_the_duplicate_end(self):
        from kenforma.sketch._entities_curve import _eval_bspline_si

        poles = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        knots = [0.0, 0.0, 1.0 / 3.0, 2.0 / 3.0, 1.0, 1.0]
        closed = _eval_bspline_si(poles, knots, (2, 1, 1, 2), 1, False, 8)
        periodic = _eval_bspline_si(poles, knots, (2, 1, 1, 2), 1, True, 8)
        assert len(periodic) == 8
        assert len(closed) == 8
        assert closed[-1][0] == pytest.approx(0.0, abs=1e-12)
        assert closed[-1][1] == pytest.approx(1.0, abs=1e-12)
        span = abs(periodic[-1][0] - periodic[0][0]) + abs(
            periodic[-1][1] - periodic[0][1])
        assert span > 1e-9

    def test_poles_are_not_promoted_to_a_circle(self):
        import kenforma.sketch._linked as linked

        assert not hasattr(linked, '_poles_as_circle')
        assert not hasattr(linked, '_circle_from_3')
        poles = [(0.01, 0.0), (0.0, 0.01), (-0.01, 0.0), (0.0, -0.01)]
        assert linked._collinear_line(poles) is None
        # Circumcircle of the poles is not a substitute for the curve.
        fitted = linked._circle_through_points(poles[0], poles[1], poles[2])
        assert fitted is not None
        assert abs(fitted[2] - 0.01) < 1e-12


class TestCollinearMerge:
    def test_degree_two_collinear_lines_merge(self):
        from kenforma.sketch._linked import LinkedCurve, _merge_collinear_curves

        first = LinkedCurve(
            kind='line', start=(0.0, 0.0), end=(0.001, 0.0),
            points_si=((0.0, 0.0), (0.001, 0.0)))
        second = LinkedCurve(
            kind='line', start=(0.001, 0.0), end=(0.002, 0.0),
            points_si=((0.001, 0.0), (0.002, 0.0)))
        out = _merge_collinear_curves((first, second))
        assert len(out) == 1
        assert out[0].kind == 'line'
        ends = tuple(sorted((out[0].start, out[0].end)))
        assert ends[0][0] == pytest.approx(0.0, abs=1e-12)
        assert ends[1][0] == pytest.approx(0.002, abs=1e-12)

    def test_t_junction_is_not_merged(self):
        from kenforma.sketch._linked import LinkedCurve, _merge_collinear_curves

        left = LinkedCurve(
            kind='line', start=(0.0, 0.0), end=(0.001, 0.0),
            points_si=((0.0, 0.0), (0.001, 0.0)))
        right = LinkedCurve(
            kind='line', start=(0.001, 0.0), end=(0.002, 0.0),
            points_si=((0.001, 0.0), (0.002, 0.0)))
        stem = LinkedCurve(
            kind='line', start=(0.001, 0.0), end=(0.001, 0.001),
            points_si=((0.001, 0.0), (0.001, 0.001)))
        out = _merge_collinear_curves((left, right, stem))
        assert len(out) == 3
        assert all(curve.kind == 'line' for curve in out)


class TestCreationRefuse:
    def test_self_cycle_is_refused_at_creation(self):
        part = _part()

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')
        sketch = part.get_feature('pad').params['sketch']
        before_ids = [entity.id for entity in sketch.entities]
        before_counters = dict(sketch._counters)
        before_names = [entity.name for entity in sketch.entities]
        with pytest.raises(LinkedError) as caught:
            sketch.silhouette('Pad')
        assert caught.value.code == 'cycle'
        assert str(caught.value) == LINKED_CYCLE.format(
            op=SILHOUETTE, ident='Pad')
        assert [entity.id for entity in sketch.entities] == before_ids
        assert dict(sketch._counters) == before_counters
        assert [entity.name for entity in sketch.entities] == before_names
        assert linked_entities(sketch) == []

    def test_later_feature_is_refused_at_creation(self):
        part = _part()

        @part.sketch(part.XZ_plane, name='early')
        def early(sk):
            return sk

        sketch = early()

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')
        before_counters = dict(sketch._counters)
        with pytest.raises(LinkedError) as caught:
            sketch.silhouette('Pad')
        assert caught.value.code == 'order'
        assert str(caught.value) == LINKED_ORDER.format(
            op=SILHOUETTE, ident='Pad')
        assert dict(sketch._counters) == before_counters
        assert linked_entities(sketch) == []


class TestStopBeforeSketch:
    def test_stop_before_sketch_skips_sketch_3d(self):
        part = _part()

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')
        part.sketch_3d(name='Path3D')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            return sk

        sketch = outline()

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (10.0 * mm, 0.0 * mm),
                (10.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.cut_extrude(cut, depth=5.0 * mm, direction='+Z', name='Pocket')
        stop = _stop_before_sketch(part, sketch)
        assert stop == 'Pad'
        assert stop != 'Path3D'
        kinds = [getattr(node, 'kind', None) for node in part._features]
        names = [getattr(node, 'name', None) for node in part._features]
        assert kinds == [
            'sketch', 'extrude', 'sketch_3d', 'sketch', 'sketch', 'cut_extrude',
        ]
        assert names == ['pad', 'Pad', 'Path3D', 'outline', 'cut', 'Pocket']
