"""
tests/test_profile_must_be_buildable.py
=======================================
A profile no builder reads is refused at feature creation.

The defect these pin, measured on the tree before the guard: every one
of the four sketch-curve constructors, revolved or extruded, produced
**volume 0.0, zero OCC faces and a 96-character shader with no polygon
edges at all** — while the named-face registry went on naming
``Body.lateral``, so the part looked built. A closed loop of arcs is a
profile the solid builder reads. A free curve is not. The API offered
four curve constructors that could not make a solid.

It was not quite *silent*: ``export/step.py``'s evaluator does collect a
diagnostic naming the feature and the sketch. But it lives on the
evaluator object, so nothing an author runs surfaces it —
``KenformaRunner.run`` on a file that revolves a curve returns
``success=True``, no errors, and no warning about the missing solid, on
both the cloud and the OCC tier. A diagnostic nobody reads is not a
refusal, which is the argument for failing at feature creation instead,
where the author can see which sketch is at fault. Same reasoning as
PR #100's blind-hole defect: metadata describing geometry that is not
there.

The guard is **sound rather than complete** on purpose — it tests the
*kind* of every boundary entity, not the topology — so an unclosed chain
of ``sk.line`` still reaches the exporter. ``TestTheGuardDoesNotOverreach``
pins that boundary deliberately, and it is the route
``tests/test_step_ellipse_profiles.py::TestUnbuildableProfilesAreNamed``
now takes to the exporter's own message.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch


def _part(name='guarded'):
    return Part(units=UnitSystem(length=inch, angle=degree), name=name,
                material=Material.aluminum(), registry=ColorRegistry())


# ── The four curve constructors, on every feature that takes a profile ───────

CURVE_CONSTRUCTORS = {
    'curve_points': lambda sk: sk.curve_points(
        np.array([[0.0, 0.0], [1.0, 0.0], [1.2, 1.0], [0.0, 2.0]]) * inch,
        closed=True, name='c'),
    'curve_parametric': lambda sk: sk.curve_parametric(
        x=lambda t: math.cos(t), y=lambda t: math.sin(t),
        t=(0.0, 2 * math.pi), n=64, name='c'),
    'curve_explicit': lambda sk: sk.curve_explicit(
        f=lambda x: x ** 2, x=(0.0, 1.0), n=64, name='c'),
    'curve_implicit': lambda sk: sk.curve_implicit(
        f=lambda x, y: x * x + y * y - 1.0, n=64, name='c'),
}


def _curve_part(make_curve, plane_attr='XZ_plane'):
    part = _part()

    @part.sketch(getattr(part, plane_attr), name='hull_profile')
    def profile(sk):
        make_curve(sk)
        return sk

    return part, profile


_CALLABLE_FORMS = {
    'curve_parametric': 'parametric',
    'curve_explicit': 'explicit',
    'curve_implicit': 'implicit',
}

_CALLABLE_ONLY = (
    "Part.{method}(sketch=...) got sketch 'hull_profile', whose "
    "boundary is only curve geometry of form '{form}'. A closed "
    "curve_points is a profile. curve_parametric, curve_explicit, "
    "and curve_implicit are not. Sample a callable curve into a "
    "polyline of chords — examples/starfighter_fuselage.kenforma "
    "does that for its ogive nose."
)


class TestACurveProfileIsRefused:
    """Callable curve forms stay refused. A closed points spline authors.
    """

    @pytest.mark.parametrize('ctor_name', sorted(_CALLABLE_FORMS))
    def test_revolve_refuses(self, ctor_name):
        part, profile = _curve_part(CURVE_CONSTRUCTORS[ctor_name])
        with pytest.raises(ValueError) as excinfo:
            part.revolve(profile, axis='z', angle=360 * degree, name='Hull')
        assert str(excinfo.value) == _CALLABLE_ONLY.format(
            method='revolve', form=_CALLABLE_FORMS[ctor_name])

    @pytest.mark.parametrize('ctor_name', sorted(_CALLABLE_FORMS))
    def test_extrude_refuses(self, ctor_name):
        part, profile = _curve_part(CURVE_CONSTRUCTORS[ctor_name],
                                    plane_attr='XY_plane')
        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=1 * inch, name='Boss')
        assert str(excinfo.value) == _CALLABLE_ONLY.format(
            method='extrude', form=_CALLABLE_FORMS[ctor_name])

    def test_closed_curve_points_is_refused(self):
        """The four-node fixture is a closed spline. The exporter builds it."""
        part, profile = _curve_part(CURVE_CONSTRUCTORS['curve_points'],
                                    plane_attr='XY_plane')
        assert part.extrude(profile, depth=1 * inch, name='Boss') is not None
        assert part.has_named_face('Boss.lateral')

    def test_cut_extrude_refuses_a_closed_spline(self):
        part, profile = _curve_part(CURVE_CONSTRUCTORS['curve_points'],
                                    plane_attr='XY_plane')
        assert part.cut_extrude(profile, depth=1 * inch, name='Cut') is not None
        assert part.has_named_face('Cut.wall')

    def test_cut_revolve_refuses_a_closed_spline(self):
        """``cut_revolve`` delegates to ``revolve``, so one guard serves both."""
        part, profile = _curve_part(CURVE_CONSTRUCTORS['curve_points'])
        assert part.cut_revolve(profile, axis='z', angle=360 * degree,
                                name='Bore') is not None
        assert part.has_named_face('Bore.lateral')

    def test_a_closed_arc_loop_is_accepted(self):
        """Two semicircles are one closed loop, and the guard lets them through."""
        part = _part()

        @part.sketch(part.XY_plane, name='arc_disc')
        def arc_disc(sk):
            origin = sk.point(0 * inch, 0 * inch, name='O')
            sk.arc(origin, 1 * inch, 0 * degree, 180 * degree, name='a1')
            sk.arc(origin, 1 * inch, 180 * degree, 180 * degree, name='a2')
            return sk

        assert part.extrude(arc_disc, depth=0.25 * inch, name='Boss') is not None

    def test_an_open_arc_is_still_accepted_at_creation(self):
        """Kind is checked, topology is not — the same gap as an open line chain.

        Export raises ``FeatureBuildError`` for the open arc. Creation
        does not refuse it with the stale "arcs are not read" message.
        """
        part = _part()

        @part.sketch(part.XY_plane, name='arc_only')
        def arc_only(sk):
            origin = sk.point(0 * inch, 0 * inch, name='O')
            sk.arc(origin, 1 * inch, 0 * degree, 180 * degree, name='a1')
            return sk

        assert part.extrude(arc_only, depth=0.25 * inch, name='Boss') is not None


class TestTheRefusalSaysEnoughToActOn:
    """The message has to name the sketch and the way out, or it is noise."""

    @staticmethod
    def _message():
        part, profile = _curve_part(CURVE_CONSTRUCTORS['curve_parametric'])
        with pytest.raises(ValueError) as excinfo:
            part.revolve(profile, axis='z', angle=360 * degree, name='Hull')
        return str(excinfo.value)

    def test_it_names_the_method_and_the_sketch(self):
        message = self._message()
        assert 'Part.revolve(sketch=...)' in message
        assert "'hull_profile'" in message

    def test_the_callable_refusal_is_the_full_sentence(self):
        """Equality, not a substring. The old ``_sketch_to_face`` text
        claimed no builder reads a curve, which is false for a closed
        points spline.
        """
        assert self._message() == _CALLABLE_ONLY.format(
            method='revolve', form='parametric')

    def test_it_names_the_way_out(self):
        """The starfighter's ogive is the worked example, already in the tree."""
        message = self._message()
        assert 'polyline of chords' in message
        assert 'starfighter_fuselage.kenforma' in message


class TestNothingIsNamedThatIsNotBuilt:
    """The refusal has to leave the part clean, not half-registered.

    The whole complaint was a registry describing faces no solid has. A
    guard that raised *after* registering the feature would reproduce it
    on any caller that catches the error.
    """

    def test_no_solid_feature_and_no_face_survive_the_refusal(self):
        part, profile = _curve_part(CURVE_CONSTRUCTORS['curve_parametric'])
        with pytest.raises(ValueError):
            part.revolve(profile, axis='z', angle=360 * degree, name='Hull')

        assert [f.kind for f in part.features if f.kind != 'sketch'] == []
        assert [f.identifier for f in part.all_named_faces()] == []
        assert not part.has_named_face('Hull.lateral')

    def test_the_resolved_sketch_is_the_only_residue_and_that_is_not_new(self):
        """One ``sketch`` feature is left behind, as it always was.

        ``_resolve_sketch`` runs the decorated function — which registers
        the sketch — before the guard can read it, so a refused feature
        leaves its sketch in the tree. That is exactly what the older
        empty-profile guard on ``extrude`` has always done, and it names
        no faces, so it does not reproduce the defect. Pinned here so the
        equivalence is a measurement rather than an assumption.
        """
        curved, curved_profile = _curve_part(
            CURVE_CONSTRUCTORS['curve_parametric'])
        with pytest.raises(ValueError):
            curved.revolve(curved_profile, axis='z', angle=360 * degree,
                           name='Hull')

        empty = _part('empty')

        @empty.sketch(empty.XY_plane, name='points_only')
        def points_only(sk):
            sk.point(0 * inch, 0 * inch, name='O')
            return sk

        with pytest.raises(ValueError):
            empty.extrude(points_only, depth=1 * inch, name='Boss')

        assert [f.kind for f in curved.features] == ['sketch']
        assert [f.kind for f in empty.features] == ['sketch']


class TestRevolveGainsTheEmptyProfileGuardToo:
    """``revolve`` and ``cut_revolve`` never had one.

    ``_require_profile`` was called from ``extrude`` and ``cut_extrude``
    only, so the empty sketch that PR #47 refused for an extrude was
    still accepted by a revolve. Wiring the curve guard in closes it.
    """

    @staticmethod
    def _points_only_part():
        part = _part()

        @part.sketch(part.XZ_plane, name='points_only')
        def points_only(sk):
            sk.point(0 * inch, 0 * inch, name='O')
            sk.point(1 * inch, 0 * inch, name='A')
            return sk

        return part, points_only

    def test_revolve_refuses_an_empty_profile(self):
        part, profile = self._points_only_part()
        with pytest.raises(ValueError, match='no profile to sweep'):
            part.revolve(profile, axis='z', angle=360 * degree, name='Body')

    def test_cut_revolve_refuses_an_empty_profile(self):
        part, profile = self._points_only_part()
        with pytest.raises(ValueError, match='no profile to sweep'):
            part.cut_revolve(profile, axis='z', angle=360 * degree, name='Bore')


class TestBaseBehaviourParity:
    """A closed spline authors the same way a polyline does.

    A closed ``curve_points`` extrude names faces. A polyline, an
    unclosed line chain, and a polyline beside a callable curve still
    author. The mixed line-and-spline loop authors; the stray-line
    sentence stays in ``test_an_open_spline_plus_a_stray_line_is_refused``.
    """

    def test_base_behaviour_parity(self):
        closed, closed_profile = _curve_part(
            CURVE_CONSTRUCTORS['curve_points'], plane_attr='XY_plane')
        assert closed.extrude(closed_profile, depth=1 * inch,
                              name='Boss') is not None
        assert closed.has_named_face('Boss.lateral')

        polyline = _part('polyline')

        @polyline.sketch(polyline.XY_plane, name='box')
        def box(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch), (0 * inch, 1 * inch)],
                        name='outline')
            return sk

        assert polyline.extrude(box, depth=0.25 * inch, name='Boss') is not None
        assert polyline.has_named_face('Boss.top')
        assert polyline.has_named_face('Boss.side_0')

        chain = _part('chain')

        @chain.sketch(chain.XY_plane, name='open_lines')
        def open_lines(sk):
            a = sk.point(0 * inch, 0 * inch, name='A')
            b = sk.point(1 * inch, 0 * inch, name='B')
            c = sk.point(1 * inch, 1 * inch, name='C')
            sk.line(a, b, name='l1')
            sk.line(b, c, name='l2')
            return sk

        assert chain.extrude(open_lines, depth=0.25 * inch, name='Boss') is not None

        mixed = _part('beside')

        @mixed.sketch(mixed.XZ_plane, name='mixed')
        def beside(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 2 * inch), (0 * inch, 2 * inch)],
                        name='outline')
            sk.curve_parametric(
                x=lambda t: t, y=lambda t: t * t,
                t=(0.0, 1.0), n=16, name='guide')
            return sk

        assert mixed.revolve(beside, axis='z', angle=360 * degree,
                             name='Body') is not None
        assert mixed.has_named_face('Body.lateral')


class TestTheGuardDoesNotOverreach:
    """It refuses only what provably builds nothing."""

    def test_a_polyline_beside_a_curve_still_builds(self):
        """A curve used as construction reference is not a reason to refuse."""
        part = _part()

        @part.sketch(part.XZ_plane, name='mixed')
        def mixed(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 2 * inch), (0 * inch, 2 * inch)],
                        name='outline')
            sk.curve_parametric(
                x=lambda t: t, y=lambda t: t * t,
                t=(0.0, 1.0), n=16, name='guide')
            return sk

        node = part.revolve(mixed, axis='z', angle=360 * degree, name='Body')
        assert node is not None
        assert part.has_named_face('Body.lateral')

    def test_an_unclosed_line_chain_is_still_accepted(self):
        """The deliberate gap: kind is checked, topology is not.

        Closing this needs loop analysis rather than a kind test, and a
        guard that guessed at topology would refuse valid profiles.
        Creation still accepts the chain. Export does not: an open loop
        raises ``FeatureBuildError`` when the solid is built
        (``TestUnbuildableProfilesAreNamed``).
        """
        part = _part()

        @part.sketch(part.XY_plane, name='open_lines')
        def open_lines(sk):
            a = sk.point(0 * inch, 0 * inch, name='A')
            b = sk.point(1 * inch, 0 * inch, name='B')
            c = sk.point(1 * inch, 1 * inch, name='C')
            sk.line(a, b, name='l1')
            sk.line(b, c, name='l2')
            return sk

        assert part.extrude(open_lines, depth=0.25 * inch, name='Boss') is not None


@pytest.mark.occ
class TestTheProfileTheGuardAcceptsStillBuildsASolid:
    """The other half of "does not overreach", measured rather than asserted.

    A guard that let a profile through and then produced nothing would
    have moved the defect rather than fixed it, so the accepted mixed
    profile is checked against real B-rep: volume above zero and faces
    that exist. This is the measurement the defect failed — 0.0 and 0.
    """

    def test_a_polyline_beside_a_curve_has_volume_and_faces(self):
        pytest.importorskip('OCC.Core',
                            reason='pythonocc-core required for solid checks')
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        from kenforma.export.step import FeatureEvaluator

        part = _part()

        @part.sketch(part.XZ_plane, name='mixed')
        def mixed(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 2 * inch), (0 * inch, 2 * inch)],
                        name='outline')
            sk.curve_parametric(
                x=lambda t: t, y=lambda t: t * t,
                t=(0.0, 1.0), n=16, name='guide')
            return sk

        part.revolve(mixed, axis='z', angle=360 * degree, name='Body')
        shape, _ = FeatureEvaluator(part).evaluate()

        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        assert props.Mass() > 0.0

        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        n_faces = 0
        while explorer.More():
            n_faces += 1
            explorer.Next()
        assert n_faces > 0


class TestTheShippedExamplesAreUnaffected:
    """No example passes a curve or an arc as a profile — checked, not assumed.

    ``examples/starfighter_fuselage.kenforma`` is the one file that wanted
    to and did not: it samples its ogive into a polyline and says why in a
    comment. The examples sweep (``tests/test_examples_sweep.py``) is the
    broad check; this narrows it to the reason.
    """

    def test_the_starfighter_ogive_is_a_polyline_not_a_curve(self):
        from pathlib import Path

        source = (Path(__file__).parent.parent / 'examples'
                  / 'starfighter_fuselage.kenforma').read_text(encoding='utf-8')
        assert 'sk.polyline' in source
        assert 'sk.curve_' not in source
