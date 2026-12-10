"""
tests/test_circular_pattern_step.py
===================================
Where a circular instance is built, and where the drawings binder looks
for it, are one number.

They were two. ``_apply_pattern_circular`` split on whether the sweep is
a full revolution — ``angle / count`` when it is, ``angle / (count - 1)``
when it is not — while ``expected._apply_pattern_transform`` divided by
``count`` unconditionally. On a full revolution those agree, which is
every circular pattern in ``examples/``, and is exactly why nothing
caught it. On a **partial** sweep they do not:

===================  =========  ============
sweep x count        built      predicted
===================  =========  ============
180 deg x 4          60 deg     45 deg
90 deg x 3           45 deg     30 deg
270 deg x 5          67.5 deg   54 deg
===================  =========  ============

A binder that looks for a hole 45 degrees from where the solid has one
does not crash; it fails to bind, or binds to the wrong face, and a
sheet comes out with a dimension pointing at the wrong hole.

``circular_pattern_step`` is now the single definition both read — the
third of these, after ``linear_pattern_extent`` (#302) and
``circular_pattern_skips`` (#322), and the same lesson each time: an
answer worked out independently in two places is an answer those places
eventually disagree about.

**Why the OCC half measures angles rather than counting faces.** The
counts were never wrong — six holes were built and six named. It is
*where* they are that differed, so counting them proves nothing. These
tests read each cylinder's axis position off the solid and compare it
to what the binder predicts, which is the only comparison that could
have failed before and passes now.
"""

from __future__ import annotations

import math

import pytest

from kenforma.geometry._propagation import circular_pattern_step
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch


def ring(count=6, angle_deg=360.0, skip=None):
    """A disc with a circular pattern of through-holes at radius 2in."""
    part = Part(units=UnitSystem('inch', 'degree'), name='ring',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        sk.circle(sk.point(0 * inch, 0 * inch), radius=3 * inch)
        return sk

    part.extrude(disc, depth=0.5 * inch, name='Disc')

    @part.sketch(part.XY_plane, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(2 * inch, 0 * inch), radius=0.2 * inch)
        return sk

    cut = part.cut_extrude(hole_sk, depth=1.0 * inch, direction='+Z',
                           name='Hole')
    part.pattern_circular(cut, axis=part.axis.Z, count=count,
                          angle=angle_deg * degree, skip=skip or [],
                          name='Ring')
    return part


def _params(count, angle_deg):
    return {'count': count, 'angle_rad': math.radians(angle_deg)}


# ── The definition ───────────────────────────────────────────────────────────


class TestTheStepIsOneDefinition:

    @pytest.mark.parametrize('count,angle_deg,expected_deg', [
        (4, 180.0, 60.0),        # the case that disagreed
        (3, 90.0, 45.0),
        (5, 270.0, 67.5),
        (6, 360.0, 60.0),        # full revolution: divides by count
        (4, 360.0, 90.0),
    ])
    def test_the_step(self, count, angle_deg, expected_deg):
        step = circular_pattern_step(_params(count, angle_deg))
        assert math.degrees(step) == pytest.approx(expected_deg, abs=1e-9)

    def test_a_partial_sweep_ends_on_the_angle_asked_for(self):
        """The reason a partial sweep divides by ``count - 1``: the
        pattern is evenly spaced across the sweep *including endpoints*,
        so the last instance lands exactly on the angle. Dividing by
        ``count`` would stop short of it."""
        for count, angle_deg in [(4, 180.0), (3, 90.0), (5, 270.0)]:
            step = circular_pattern_step(_params(count, angle_deg))
            last = math.degrees(step) * (count - 1)
            assert last == pytest.approx(angle_deg, abs=1e-9)

    def test_a_full_revolution_does_not_double_up_on_the_seed(self):
        """And the reason a full revolution divides by ``count``
        instead: its endpoints coincide, so ``count - 1`` would put the
        last instance on top of instance 0."""
        step = circular_pattern_step(_params(6, 360.0))
        assert math.degrees(step) * 6 == pytest.approx(360.0, abs=1e-9)
        assert math.degrees(step) * 5 == pytest.approx(300.0, abs=1e-9)

    @pytest.mark.parametrize('params', [
        {'count': 1, 'angle_rad': math.pi},        # one instance
        {'count': 6, 'angle_rad': 0.0},            # no sweep
        {'count': 6},                              # no angle at all
        {'count': None, 'angle_rad': math.pi},
        {'count': 'four', 'angle_rad': math.pi},   # unparseable
    ])
    def test_nothing_to_step_is_zero(self, params):
        """Both callers treat 0.0 as "leave the seed alone", so the
        degenerate cases have to return it rather than raise."""
        assert circular_pattern_step(params) == 0.0


# ── Against the solid ────────────────────────────────────────────────────────


@pytest.mark.occ
class TestTheBinderLooksWhereTheSolidIs:
    """Both numbers from one feature tree by different routes: the
    angles off the OCC solid, the predictions through the binder.

    Counting faces would not have caught this — the counts always
    matched. Only the positions differed.
    """

    def _built_angles(self, part):
        """Each hole's angular position, read off the solid."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        shape, _solids = FeatureEvaluator(part).evaluate()
        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(shape, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()

        angles = []
        for i in range(1, seen.Size() + 1):
            surface = BRepAdaptor_Surface(topods.Face(seen.FindKey(i)))
            if surface.GetType() != GeomAbs_Cylinder:
                continue
            location = surface.Cylinder().Location()
            radius = math.hypot(location.X(), location.Y())
            if radius < 1.0:
                continue          # the disc's own wall, centred on the axis
            angles.append(round(
                math.degrees(math.atan2(location.Y(), location.X())) % 360.0,
                3))
        return sorted(angles)

    def _predicted_angles(self, part, count):
        from kenforma.drawing.binding.expected import _apply_pattern_transform

        node = part._feature_index['Ring']
        seed = {'kind': 'cylinder', 'point': (2 * 25.4, 0.0, 0.0)}
        angles = []
        for i in range(count):
            moved = _apply_pattern_transform(seed, node, i)
            x, y, _z = moved['point']
            angles.append(round(math.degrees(math.atan2(y, x)) % 360.0, 3))
        return sorted(angles)

    @pytest.mark.parametrize('count,angle_deg', [
        (4, 180.0),      # built 60, predicted 45 before this
        (3, 90.0),       # built 45, predicted 30
        (5, 270.0),      # built 67.5, predicted 54
        (6, 360.0),      # agreed before and still does
        (4, 360.0),
    ])
    def test_every_instance_is_predicted_where_it_was_built(
            self, count, angle_deg):
        part = ring(count=count, angle_deg=angle_deg)
        built = self._built_angles(part)
        predicted = self._predicted_angles(part, count)

        assert built == predicted, (
            f'{angle_deg}deg x {count}: solid has holes at {built}, '
            f'binder predicts {predicted}')

    def test_a_partial_sweep_reaches_its_stated_angle_on_the_solid(self):
        """Not just self-consistent — right. The last hole is where the
        caller asked for it, which is what makes ``count - 1`` the
        correct divisor rather than merely the agreed one."""
        built = self._built_angles(ring(count=4, angle_deg=180.0))

        assert built[0] == pytest.approx(0.0, abs=1e-3)
        assert built[-1] == pytest.approx(180.0, abs=1e-3)

    def test_it_still_agrees_when_instances_are_skipped(self):
        """``skip`` removes instances without renumbering (#322), so the
        survivors keep the angles their indices give them."""
        part = ring(count=4, angle_deg=180.0, skip=[1])
        built = self._built_angles(part)

        assert built == [0.0, 120.0, 180.0]
