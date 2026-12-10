"""sk.conic and sk.parabola — authoring, refusals, DOF, save/load.

Run with:
    pytest tests/test_sketch_conic.py -v
"""

from __future__ import annotations

import math
import pickle

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.hashing import _sketch_entities
from kenforma.sketch import (
    ConicDegenerateError,
    ConicRhoError,
    ParabolaOffCurveError,
    Sketch,
    SketchConic,
    SketchParabola,
    SketchPlane,
)
from kenforma.sketch._blocks import (
    MSG_ENTITY_FIELD,
    MSG_ENTITY_NUMBER,
    MSG_ENTITY_POINT,
)
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus, entity_dof
from kenforma.sketch._conic import point_on_parabola
from kenforma.units import UnitSystem, mm


@pytest.fixture
def sk():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _pts(sk, *xy, prefix='P'):
    out = []
    for i, (x, y) in enumerate(xy):
        out.append(sk.point(x * mm, y * mm, name=f'{prefix}{i}'))
    return out


class TestConicAuthoring:
    def test_rho_default_is_half(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a)
        assert isinstance(conic, SketchConic)
        assert conic.rho == 0.5
        assert conic.weight == pytest.approx(1.0)
        assert conic.start is s
        assert conic.end is e
        assert conic.apex is a

    def test_named_lookup(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a, name='Bow')
        assert sk.get_entity('Bow') is conic

    def test_point_on_curve_eval(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a, rho=0.5)
        x0, y0 = conic.point_at(0.0)
        x1, y1 = conic.point_at(1.0)
        assert x0 == pytest.approx(s.x)
        assert y0 == pytest.approx(s.y)
        assert x1 == pytest.approx(e.x)
        assert y1 == pytest.approx(e.y)
        mid = conic.point_at(0.5)
        # Integral quadratic: 0.25 P0 + 0.5 P1 + 0.25 P2
        assert mid[0] == pytest.approx(0.010)
        assert mid[1] == pytest.approx(0.005)

    def test_end_tangents_are_control_chords(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a)
        t0 = conic.tangent_at(0.0)
        t1 = conic.tangent_at(1.0)
        assert t0[0] == pytest.approx(a.x - s.x)
        assert t0[1] == pytest.approx(a.y - s.y)
        assert t1[0] == pytest.approx(e.x - a.x)
        assert t1[1] == pytest.approx(e.y - a.y)

    def test_rho_out_of_range(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        with pytest.raises(ConicRhoError, match=r'rho must be in \(0, 1\)'):
            sk.conic(s, e, a, rho=0.0)
        with pytest.raises(ConicRhoError, match=r'rho must be in \(0, 1\)'):
            sk.conic(s, e, a, rho=1.0)
        with pytest.raises(ConicRhoError, match=r'rho must be in \(0, 1\)'):
            sk.conic(s, e, a, rho=-0.2)

    def test_collinear_apex_is_degenerate(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 0))
        with pytest.raises(ConicDegenerateError, match='collinear'):
            sk.conic(s, e, a)


class TestParabolaAuthoring:
    def test_focus_vertex_start_end(self, sk):
        # y = x²/(4f) with f = 10 mm, vertex at origin, x along +Y.
        # Axis +Y, start/end at local x = 10 mm, y = ±20 mm:
        # y_local² = 4 f x_local → 0.020² = 4*0.010*0.010.
        focus, vertex, start, end = _pts(
            sk, (0, 10), (0, 0), (20, 10), (-20, 10), prefix='Q')
        para = sk.parabola(focus, vertex, start, end, name='Bowl')
        assert isinstance(para, SketchParabola)
        assert para.focus is focus
        assert para.vertex is vertex
        assert sk.get_entity('Bowl') is para
        u0 = para.parameter_of(start)
        u1 = para.parameter_of(end)
        p0 = para.point_at(u0)
        p1 = para.point_at(u1)
        assert p0[0] == pytest.approx(start.x, abs=1e-12)
        assert p0[1] == pytest.approx(start.y, abs=1e-12)
        assert p1[0] == pytest.approx(end.x, abs=1e-12)
        assert p1[1] == pytest.approx(end.y, abs=1e-12)

    def test_start_not_on_parabola(self, sk):
        focus, vertex, start, end = _pts(
            sk, (0, 10), (0, 0), (20, 0), (-20, 10), prefix='Q')
        with pytest.raises(ParabolaOffCurveError, match='start is not on'):
            sk.parabola(focus, vertex, start, end)

    def test_end_not_on_parabola(self, sk):
        focus, vertex, start, end = _pts(
            sk, (0, 10), (0, 0), (20, 10), (-20, 0), prefix='Q')
        with pytest.raises(ParabolaOffCurveError, match='end is not on'):
            sk.parabola(focus, vertex, start, end)

    def test_one_micrometre_off_curve_is_accepted(self, sk):
        """1e-6 m is the OCC / solver bound; a 1 µm leftover builds."""
        focus, vertex, end = _pts(
            sk, (0, 10), (0, 0), (-20, 10), prefix='Q')
        start = sk.point(20 * mm, 10 * mm + 0.001 * mm, name='S')
        para = sk.parabola(focus, vertex, start, end, name='Bowl')
        assert para.start is start
        assert point_on_parabola(
            (focus.x, focus.y), (vertex.x, vertex.y), (start.x, start.y))

    def test_ten_micrometres_off_curve_is_refused(self, sk):
        focus, vertex, end = _pts(
            sk, (0, 10), (0, 0), (-20, 10), prefix='Q')
        start = sk.point(20 * mm, 10 * mm + 0.010 * mm, name='S')
        with pytest.raises(ParabolaOffCurveError, match='start is not on'):
            sk.parabola(focus, vertex, start, end)

    def test_refused_conic_leaves_the_next_auto_name(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 0))
        with pytest.raises(ConicDegenerateError):
            sk.conic(s, e, a)
        s2, e2, a2 = _pts(sk, (0, 0), (20, 0), (10, 10), prefix='G')
        conic = sk.conic(s2, e2, a2)
        assert conic.name == 'CN0'

    def test_refused_parabola_leaves_the_next_auto_name(self, sk):
        focus, vertex, start, end = _pts(
            sk, (0, 10), (0, 0), (20, 0), (-20, 10), prefix='Q')
        with pytest.raises(ParabolaOffCurveError):
            sk.parabola(focus, vertex, start, end)
        start_ok, end_ok = _pts(sk, (20, 10), (-20, 10), prefix='R')
        para = sk.parabola(focus, vertex, start_ok, end_ok)
        assert para.name == 'PB0'


class TestRhoHalfIsParabola:
    def test_isosceles_conic_matches_parabola(self, sk):
        """rho=0.5 on an isosceles control triangle is that parabola."""
        start, end, apex = _pts(sk, (-20, 0), (20, 0), (0, 20))
        conic = sk.conic(start, end, apex, rho=0.5, name='C')
        # Vertex at (0, 10 mm), focus at (0, 0).
        focus, vertex = _pts(sk, (0, 0), (0, 10), prefix='F')
        para = sk.parabola(focus, vertex, start, end, name='P')
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            cx, cy = conic.point_at(t)
            u = para.parameter_of(
                type('Pt', (), {'x': cx, 'y': cy})())
            px, py = para.point_at(u)
            assert cx == pytest.approx(px, abs=1e-12)
            assert cy == pytest.approx(py, abs=1e-12)


class TestDof:
    def test_free_conic_has_six_dof(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a, name='Bow')
        report = entity_dof(sk)
        assert report[conic].dof == 6
        assert report[conic].state is ConstraintSystemStatus.UNDERCONSTRAINED
        assert report[s].dof == 2
        assert report.total_dof == 6

    def test_fixed_control_points_are_well_defined(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a, name='Bow')
        sk.constrain(sk.fixed_point(s), sk.fixed_point(e), sk.fixed_point(a))
        report = entity_dof(sk)
        assert report[conic].dof == 0
        assert report[conic].state is ConstraintSystemStatus.WELL_CONSTRAINED
        assert report.fully_defined is True

    def test_end_tangent_to_a_line(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        other = sk.point(0.0 * mm, -10.0 * mm, name='Q')
        conic = sk.conic(s, e, a, name='Bow')
        line = sk.line(other, s, name='L')
        sk.constrain(
            sk.fixed_point(s), sk.fixed_point(e), sk.fixed_point(a),
            sk.tangent(line, conic),
        )
        report = entity_dof(sk)
        # Line's free end still has 2, minus the tangent row.
        assert report[line].dof == 1
        assert report.status is ConstraintSystemStatus.UNDERCONSTRAINED


def _write_solved(sk, result):
    for name, (x, y) in result.positions.items():
        if name == 'origin':
            continue
        point = sk._points.get(name)
        if point is not None:
            point._x_si = x
            point._y_si = y


class TestParabolaEndsStayOnCurve:
    def test_solve_that_moves_the_vertex_keeps_ends_on_curve(self, sk):
        focus, vertex, start, end = _pts(
            sk, (0, 10), (0, 0), (20, 10), (-20, 10), prefix='Q')
        para = sk.parabola(focus, vertex, start, end, name='Bowl')
        sk.constrain(sk.fixed_point(focus))
        vertex._y_si = 0.002
        sk.constrain(sk.fixed_point(vertex))
        result = ConstraintSolver().solve(sk)
        assert result.converged
        _write_solved(sk, result)
        para.check_ends()
        assert point_on_parabola(
            (focus.x, focus.y), (vertex.x, vertex.y), (start.x, start.y))
        assert point_on_parabola(
            (focus.x, focus.y), (vertex.x, vertex.y), (end.x, end.y))

    def test_just_converged_residual_is_on_curve(self, sk):
        """~1e-8 m leftover (solver RMS) is on-curve; 1e-9 used to refuse it."""
        focus, vertex, end = _pts(
            sk, (0, 10), (0, 0), (-20, 10), prefix='Q')
        start = sk.point(20 * mm, 10 * mm + 1e-5 * mm, name='S')
        para = sk.parabola(focus, vertex, start, end, name='Bowl')
        para.check_ends()
        xy = ((focus.x, focus.y), (vertex.x, vertex.y), (start.x, start.y))
        assert point_on_parabola(*xy)
        assert not point_on_parabola(*xy, tol=1e-9)


def _conic_dump(sk, *, rho=0.4, name='Bow'):
    s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
    sk.conic(s, e, a, rho=rho, name=name)
    return sk.to_dict()


def _parabola_dump(sk, *, name='Bowl'):
    focus, vertex, start, end = _pts(
        sk, (0, 10), (0, 0), (20, 10), (-20, 10), prefix='Q')
    sk.parabola(focus, vertex, start, end, name=name)
    return sk.to_dict()


def _named_entity(payload, name):
    return next(rec for rec in payload['entities'] if rec.get('name') == name)


class TestSaveLoad:
    def test_pickle_round_trip(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a, rho=0.4, name='Bow')
        focus, vertex, start, end = _pts(
            sk, (0, 10), (0, 0), (20, 10), (-20, 10), prefix='Q')
        para = sk.parabola(focus, vertex, start, end, name='Bowl')
        restored = pickle.loads(pickle.dumps(sk))
        bow = restored.get_entity('Bow')
        bowl = restored.get_entity('Bowl')
        assert isinstance(bow, SketchConic)
        assert isinstance(bowl, SketchParabola)
        assert bow.rho == pytest.approx(0.4)
        assert bow.to_dict() == conic.to_dict()
        assert bowl.to_dict() == para.to_dict()
        assert bow.point_at(0.5) == pytest.approx(conic.point_at(0.5))

    def test_to_dict_from_dict_round_trip_geometry_and_hash(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a, rho=0.4, name='Bow')
        focus, vertex, start, end = _pts(
            sk, (0, 10), (0, 0), (20, 10), (-20, 10), prefix='Q')
        para = sk.parabola(focus, vertex, start, end, name='Bowl')
        original_hash = _sketch_entities(sk, where='test')
        loaded = Sketch.from_dict(sk.to_dict(), units=sk._units)
        bow = loaded.get_entity('Bow')
        bowl = loaded.get_entity('Bowl')
        assert isinstance(bow, SketchConic)
        assert isinstance(bowl, SketchParabola)
        assert bow.rho == 0.4
        assert bow.to_dict() == conic.to_dict()
        assert bowl.to_dict() == para.to_dict()
        assert (bow.start.x, bow.start.y) == pytest.approx((s.x, s.y))
        assert (bow.end.x, bow.end.y) == pytest.approx((e.x, e.y))
        assert (bow.apex.x, bow.apex.y) == pytest.approx((a.x, a.y))
        assert (bowl.focus.x, bowl.focus.y) == pytest.approx(
            (focus.x, focus.y))
        assert (bowl.vertex.x, bowl.vertex.y) == pytest.approx(
            (vertex.x, vertex.y))
        assert (bowl.start.x, bowl.start.y) == pytest.approx(
            (start.x, start.y))
        assert (bowl.end.x, bowl.end.y) == pytest.approx((end.x, end.y))
        loaded_hash = _sketch_entities(loaded, where='test')
        assert loaded_hash == original_hash
        conic_lines = [line for line in original_hash
                       if line.startswith('conic|Bow|')]
        parabola_lines = [line for line in original_hash
                          if line.startswith('parabola|Bowl|')]
        assert conic_lines
        assert parabola_lines
        # A silent rho=0.5 default would change the last hash field.
        assert conic_lines[0].rsplit('|', 1)[-1] == '0.4'

    def test_to_dict_names_control_points(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        conic = sk.conic(s, e, a, rho=0.3, name='Bow')
        payload = conic.to_dict()
        assert payload == {
            'type': 'conic',
            'name': 'Bow',
            'start': s.name,
            'end': e.name,
            'apex': a.name,
            'rho': 0.3,
        }


class TestFromDictRefusals:
    @pytest.mark.parametrize('field', ['start', 'end', 'apex', 'rho'])
    def test_conic_missing_field(self, sk, field):
        payload = _conic_dump(sk)
        _named_entity(payload, 'Bow').pop(field)
        with pytest.raises(ValueError) as caught:
            Sketch.from_dict(payload, units=sk._units)
        assert str(caught.value) == MSG_ENTITY_FIELD.format(
            kind='conic', field=field,
        )

    @pytest.mark.parametrize('field', ['focus', 'vertex', 'start', 'end'])
    def test_parabola_missing_field(self, sk, field):
        payload = _parabola_dump(sk)
        _named_entity(payload, 'Bowl').pop(field)
        with pytest.raises(ValueError) as caught:
            Sketch.from_dict(payload, units=sk._units)
        assert str(caught.value) == MSG_ENTITY_FIELD.format(
            kind='parabola', field=field,
        )

    @pytest.mark.parametrize('value', ['half', None, True, [0.4], {}])
    def test_conic_rho_bad_type(self, sk, value):
        payload = _conic_dump(sk)
        _named_entity(payload, 'Bow')['rho'] = value
        with pytest.raises(ValueError) as caught:
            Sketch.from_dict(payload, units=sk._units)
        assert str(caught.value) == MSG_ENTITY_NUMBER.format(
            kind='conic', field='rho', value=value,
        )

    @pytest.mark.parametrize('value', [float('nan'), float('inf'), float('-inf')])
    def test_conic_rho_not_finite(self, sk, value):
        payload = _conic_dump(sk)
        _named_entity(payload, 'Bow')['rho'] = value
        with pytest.raises(ValueError) as caught:
            Sketch.from_dict(payload, units=sk._units)
        assert str(caught.value) == MSG_ENTITY_NUMBER.format(
            kind='conic', field='rho', value=value,
        )

    @pytest.mark.parametrize('field,value', [
        ('start', 1),
        ('end', None),
        ('apex', ['P2']),
        ('start', ''),
    ])
    def test_conic_point_bad_type(self, sk, field, value):
        payload = _conic_dump(sk)
        _named_entity(payload, 'Bow')[field] = value
        with pytest.raises(ValueError) as caught:
            Sketch.from_dict(payload, units=sk._units)
        assert str(caught.value) == MSG_ENTITY_POINT.format(
            kind='conic', field=field, value=value,
        )

    @pytest.mark.parametrize('field,value', [
        ('focus', 0),
        ('vertex', None),
        ('start', ['Q2']),
        ('end', ''),
    ])
    def test_parabola_point_bad_type(self, sk, field, value):
        payload = _parabola_dump(sk)
        _named_entity(payload, 'Bowl')[field] = value
        with pytest.raises(ValueError) as caught:
            Sketch.from_dict(payload, units=sk._units)
        assert str(caught.value) == MSG_ENTITY_POINT.format(
            kind='parabola', field=field, value=value,
        )


class TestSetState:
    def test_setstate_defaults_missing_conics_and_parabolas(self, sk):
        state = sk.__getstate__()
        state.pop('_conics')
        state.pop('_parabolas')
        restored = Sketch.__new__(Sketch)
        restored.__setstate__(state)
        assert restored._conics == {}
        assert restored._parabolas == {}
        assert restored.get_entity('Bow') is None
        summary = restored.summary()
        assert 'Conics:        0' in summary
        assert 'Parabolas:     0' in summary


class TestHash:
    def test_new_kinds_do_not_change_a_line_sketch_hash(self, sk):
        a, b = _pts(sk, (0, 0), (10, 0), prefix='L')
        sk.line(a, b, name='S')
        lines = _sketch_entities(sk, where='test')
        assert all(not item.startswith('conic|') for item in lines)
        assert all(not item.startswith('parabola|') for item in lines)

    def test_conic_is_hashed(self, sk):
        s, e, a = _pts(sk, (0, 0), (20, 0), (10, 10))
        sk.conic(s, e, a, rho=0.5, name='Bow')
        text = '\n'.join(_sketch_entities(sk, where='test'))
        assert 'conic|Bow|' in text
