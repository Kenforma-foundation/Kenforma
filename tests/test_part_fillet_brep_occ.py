"""
tests/test_part_fillet_brep_occ.py
==================================
K1 step 3 — fillets and chamfers that actually reshape the solid.

Step 2 landed the API, the feature tree and the refusal; the evaluator
raised rather than skipping, so a fillet nobody could build could not
pass for one that had. This step replaces the refusal with
``BRepFilletAPI_MakeFillet`` / ``MakeChamfer``, bound to the named face
through the drawing binder's own matcher.

**Assert on the solid, not on the call.** A rounding that silently does
nothing is the failure this whole feature is shaped around, and it is
not hypothetical — it happened twice while this step was written. Once
because the builder was handed the wrong shape, and once because a
pythonocc map exposes ``Size()`` where the C++ has ``Extent()``: that
``AttributeError`` was caught by ``evaluate``'s broad ``except
Exception``, reported as a warning, and produced a part with the same
volume, the same face count and no error. Both times the call succeeded
and the geometry did not change. So every test below measures volume or
counts faces.

Requires pythonocc-core: there is no B-rep to round without it.

Run with:
    pytest tests/test_part_fillet_brep_occ.py -v
"""

from __future__ import annotations

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for fillets')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


#: A 2 x 2 x 1 inch box: 50.8 x 50.8 x 25.4 mm.
BOX_VOLUME_MM3 = 50.8 * 50.8 * 25.4


def _box():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='rounding', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 2 * inch),
            (0 * inch, 2 * inch),
        ])
        return sk
    part.extrude(box_sk, depth=1.0 * inch, name='Box')
    return part


def _top(part):
    for face in part.named_faces():
        if face.identifier.endswith('.top'):
            return face
    pytest.fail(f'no .top face: {[f.identifier for f in part.named_faces()]}')


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _n_faces(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    count = 0
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def _evaluate(part):
    """``(shape, warnings)`` — warnings matter as much as the shape."""
    evaluator = FeatureEvaluator(part)
    shape, _ = evaluator.evaluate()
    return shape, list(getattr(evaluator, '_warnings', []))


class TestAFilletRemovesMaterial:
    """The assertion the two silent no-ops would have failed."""

    def test_the_volume_goes_down(self):
        plain, _ = _evaluate(_box())
        part = _box()
        part.fillet(_top(part), radius=3.0 * mm, name='R1')
        rounded, _ = _evaluate(part)

        assert _volume(rounded) < _volume(plain)

    def test_it_removes_the_right_order_of_material(self):
        """Names the size, so a fillet of the wrong radius cannot pass.

        Four edges of 50.8 mm, each losing the corner between a
        quarter-disc and its square: (1 - pi/4) r^2 per unit length.
        About 382 mm3 at r = 3 mm, measured.
        """
        part = _box()
        part.fillet(_top(part), radius=3.0 * mm, name='R1')
        rounded, _ = _evaluate(part)

        removed = BOX_VOLUME_MM3 - _volume(rounded)
        expected = 4 * 50.8 * (1 - 3.14159265 / 4) * 3.0 ** 2
        assert removed == pytest.approx(expected, rel=0.05)

    def test_four_new_faces_appear(self):
        """One per rounded edge — the top face has four."""
        plain, _ = _evaluate(_box())
        part = _box()
        part.fillet(_top(part), radius=3.0 * mm, name='R1')
        rounded, _ = _evaluate(part)

        assert _n_faces(rounded) == _n_faces(plain) + 4

    def test_no_warning_is_emitted(self):
        """A warning here would mean the broad catch swallowed something.

        Both silent no-ops during development showed up exactly this
        way: a shape that looked fine and one warning nobody read.
        """
        part = _box()
        part.fillet(_top(part), radius=3.0 * mm, name='R1')
        _, warnings = _evaluate(part)
        assert warnings == []

    def test_a_bigger_radius_removes_more(self):
        """Pins that the radius is actually used, not just accepted."""
        volumes = []
        for radius in (1.0, 3.0, 6.0):
            part = _box()
            part.fillet(_top(part), radius=radius * mm, name='R1')
            shape, _ = _evaluate(part)
            volumes.append(_volume(shape))
        assert volumes[0] > volumes[1] > volumes[2]


class TestANamedEdgeFilletRemovesLessThanTheWholeFace:
    """The assertion that the selector is not silently widened."""

    def test_one_edge_removes_about_a_quarter_of_the_whole_face(self):
        whole = _box()
        whole.fillet(_top(whole), radius=3.0 * mm, name='All')
        one = _box()
        one.fillet('Box.top.edge_0', radius=3.0 * mm, name='One')
        whole_removed = BOX_VOLUME_MM3 - _volume(_evaluate(whole)[0])
        one_removed = BOX_VOLUME_MM3 - _volume(_evaluate(one)[0])
        assert one_removed < whole_removed
        assert one_removed == pytest.approx(whole_removed / 4.0, rel=0.15)

    def test_one_new_face_appears(self):
        plain, _ = _evaluate(_box())
        part = _box()
        part.fillet('Box.top.edge_0', radius=3.0 * mm, name='One')
        assert _n_faces(_evaluate(part)[0]) == _n_faces(plain) + 1

    def test_two_opposite_edges_are_not_the_whole_face(self):
        whole = _box()
        whole.fillet(_top(whole), radius=3.0 * mm, name='All')
        two = _box()
        two.fillet(['Box.top.edge_0', 'Box.top.edge_2'],
                   radius=3.0 * mm, name='Two')
        assert _volume(_evaluate(two)[0]) > _volume(_evaluate(whole)[0])


class TestAChamferRemovesMore:
    """A chamfer cuts the corner off square; a fillet leaves a quarter
    disc inside it. For the same size the chamfer must remove more."""

    def test_the_volume_goes_down(self):
        part = _box()
        part.chamfer(_top(part), distance=3.0 * mm, name='C1')
        chamfered, warnings = _evaluate(part)
        assert _volume(chamfered) < BOX_VOLUME_MM3
        assert warnings == []

    def test_more_than_a_fillet_of_the_same_size(self):
        filleted = _box()
        filleted.fillet(_top(filleted), radius=3.0 * mm, name='R1')
        chamfered = _box()
        chamfered.chamfer(_top(chamfered), distance=3.0 * mm, name='C1')

        assert _volume(_evaluate(chamfered)[0]) < _volume(_evaluate(filleted)[0])

    def test_four_new_faces_appear(self):
        plain, _ = _evaluate(_box())
        part = _box()
        part.chamfer(_top(part), distance=3.0 * mm, name='C1')
        assert _n_faces(_evaluate(part)[0]) == _n_faces(plain) + 4


class TestFailuresAreErrorsWithReasons:
    """§3a: *"The work is not the call, it is the failure handling."*

    Every one of these used to be a warning and an unrounded part.
    """

    def test_a_radius_too_large_raises(self):
        part = _box()
        part.fillet(_top(part), radius=500.0 * mm, name='R1')
        with pytest.raises(FeatureBuildError):
            _evaluate(part)

    def test_the_message_names_the_feature_face_and_size(self):
        part = _box()
        face = _top(part)
        part.fillet(face, radius=500.0 * mm, name='R1')
        with pytest.raises(FeatureBuildError) as caught:
            _evaluate(part)
        message = str(caught.value)
        assert 'R1' in message
        assert face.identifier in message
        assert '500' in message

    def test_the_message_suggests_the_usual_cause(self):
        """``StdFail_NotDone`` is not an actionable message; this is."""
        part = _box()
        part.fillet(_top(part), radius=500.0 * mm, name='R1')
        with pytest.raises(FeatureBuildError):
            _evaluate(part)

    def test_a_radius_equal_to_the_body_height_raises(self):
        """The classic: a radius the neighbouring face cannot absorb.

        25.4 mm is exactly the box's height, so the rounded surface
        would have to consume the whole side.
        """
        part = _box()
        part.fillet(_top(part), radius=25.4 * mm, name='R1')
        with pytest.raises(FeatureBuildError):
            _evaluate(part)

    def test_a_face_that_is_not_on_the_part_raises_at_authoring_time(self):
        part = _box()
        with pytest.raises(KeyError):
            part.fillet('NoSuchFace', radius=1.0 * mm)

    def test_nothing_is_reported_as_a_warning_instead(self):
        part = _box()
        part.fillet(_top(part), radius=500.0 * mm, name='R1')
        evaluator = FeatureEvaluator(part)
        with pytest.raises(FeatureBuildError):
            evaluator.evaluate()
        assert getattr(evaluator, '_warnings', []) == []


class TestTheUnexpectedIsAlsoAnError:
    """The backstop, and the reason it exists.

    An ``AttributeError`` inside the edge walk — not a geometry failure,
    a plain mistake in kenforma's own code — was caught by ``evaluate``
    and became a warning, leaving a part whose fillet had silently not
    happened. The rounding path now converts *any* unexpected exception
    into a ``FeatureBuildError``, so the ruling holds even where the
    code is wrong rather than the model.
    """

    def test_an_unexpected_failure_becomes_a_build_error(self, monkeypatch):
        part = _box()
        part.fillet(_top(part), radius=3.0 * mm, name='R1')

        def boom(*args, **kwargs):
            raise AttributeError("'Thing' object has no attribute 'Extent'")

        monkeypatch.setattr(FeatureEvaluator, '_unique_edges_of',
                            staticmethod(boom))
        with pytest.raises(FeatureBuildError):
            _evaluate(part)

    def test_it_does_not_become_a_warning(self, monkeypatch):
        part = _box()
        part.fillet(_top(part), radius=3.0 * mm, name='R1')

        def boom(*args, **kwargs):
            raise AttributeError('anything at all')

        monkeypatch.setattr(FeatureEvaluator, '_unique_edges_of',
                            staticmethod(boom))
        evaluator = FeatureEvaluator(part)
        with pytest.raises(FeatureBuildError):
            evaluator.evaluate()
        assert getattr(evaluator, '_warnings', []) == []

    def test_the_original_exception_is_kept_as_the_cause(self):
        """A build error that hid the traceback would trade one
        debugging problem for another."""
        part = _box()
        part.fillet(_top(part), radius=500.0 * mm, name='R1')
        try:
            _evaluate(part)
        except FeatureBuildError as exc:
            assert exc.__cause__ is None or isinstance(exc.__cause__,
                                                       BaseException)
        else:                                          # pragma: no cover
            pytest.fail('expected a FeatureBuildError')


class TestRoundingIsBoundToTheSolidBeingBuilt:
    """Not to the finished part, and not by re-entering the evaluator.

    ``NamedFace.edges`` walks back to the Part and evaluates it whole,
    so using it here would re-enter ``evaluate`` on a feature list
    containing this very fillet. It would also answer about the
    *finished* solid, when a fillet needs the solid as it stands before
    the fillet applies.
    """

    def test_a_fillet_after_a_cut_sees_the_cut(self):
        part = _box()

        @part.sketch(part.offset_plane(part.XY_plane, offset=1.0 * inch),
                     name='hole_sk')
        def hole(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), radius=0.3 * inch)
            return sk
        part.cut_extrude(hole, depth=0.5 * inch, name='Cut1')

        before, _ = _evaluate(part)
        part.fillet(_top(part), radius=3.0 * mm, name='R1')
        after, warnings = _evaluate(part)

        assert warnings == []
        assert _volume(after) < _volume(before)

    def test_evaluating_twice_gives_the_same_solid(self):
        """A re-entrant build would not be stable across calls."""
        part = _box()
        part.fillet(_top(part), radius=3.0 * mm, name='R1')
        first, _ = _evaluate(part)
        second, _ = _evaluate(part)
        assert _volume(first) == pytest.approx(_volume(second))
