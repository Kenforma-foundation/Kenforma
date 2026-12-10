"""
tests/test_part_fillet_chamfer.py
=================================
K1 step 2 — ``Part.fillet`` / ``Part.chamfer``: the text API, the feature
tree entry, and the refusal.

**Scope.** This file owns the authoring side: the feature is recorded,
the selector validated, the size checked, and the build order enforced.
That a fillet actually reshapes the solid is K1 step 3, asserted on
volume and face counts in ``tests/test_part_fillet_brep_occ.py``.

The one evaluator behaviour kept here is the one that is about the
*mechanism* rather than the geometry: a fillet which cannot be built
**raises** rather than quietly exporting an unrounded part, and the
broad ``except Exception`` in ``evaluate`` does not swallow it. The
messages those failures carry belong with the B-rep tests.

That is Andrew's ruling on the outline's question 2, and it is the ruling
this step exists to apply. ``'fillet'`` and ``'chamfer'`` sat in
``FeatureEvaluator._apply_feature``'s stub list, warning and leaving the
solid unchanged — a live instance of exactly the behaviour the ruling
forbids, and the same shape as the ``thread_blind`` metadata that shipped
describing a hole the solid did not have (PR #100). A part exported
without a fillet somebody asked for is wrong, and goes to a vendor as
wrong.

A face still means every edge of that face. A named edge, or a list
of named edges, selects those edges only — the same feature kind,
stored as identifiers and resolved late (K1 §1).
"""

from __future__ import annotations

import pytest

from kenforma.build_order import check_build_order
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


@pytest.fixture
def part():
    return Part(units=UnitSystem(length=inch, angle=degree),
                name='rounding', material=Material.aluminum())


@pytest.fixture
def boxed(part):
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
    """The extrude's top face, whatever the propagator called it."""
    for face in part.named_faces():
        if face.identifier.endswith('.top'):
            return face
    pytest.fail(f'no .top face: {[f.identifier for f in part.named_faces()]}')


class TestTheFeatureIsRecorded:
    """A fillet is a FeatureNode like any other."""

    def test_fillet_appears_in_the_feature_tree(self, boxed):
        node = boxed.fillet(_top(boxed), radius=2.0 * mm, name='TopRound')
        assert node.kind == 'fillet'
        assert node.name == 'TopRound'
        assert boxed.get_feature('TopRound') is node

    def test_chamfer_appears_too(self, boxed):
        node = boxed.chamfer(_top(boxed), distance=0.5 * mm, name='Lead')
        assert node.kind == 'chamfer'
        assert boxed.get_feature('Lead') is node

    def test_the_size_is_stored_in_si(self, boxed):
        node = boxed.fillet(_top(boxed), radius=2.0 * mm)
        assert node.params['radius_si'] == pytest.approx(0.002)

    def test_a_chamfer_stores_its_distance_not_a_radius(self, boxed):
        node = boxed.chamfer(_top(boxed), distance=0.5 * mm)
        assert node.params['distance_si'] == pytest.approx(0.0005)
        assert 'radius_si' not in node.params

    def test_names_are_auto_generated_when_omitted(self, boxed):
        first = boxed.fillet(_top(boxed), radius=1.0 * mm)
        second = boxed.fillet(_top(boxed), radius=1.0 * mm)
        assert first.name != second.name


class TestItRecordsTheSelectorNotTheEdges:
    """The outline's §1 decision, asserted rather than assumed.

    Resolving edges eagerly would bake in whatever the current tier
    could see — and on a tier without OpenCASCADE that is *nothing*, so
    the same ``.kenforma`` would build a zero-edge fillet on CI and a
    real one on a laptop. Storing the selector is what makes the file
    mean the same thing in both places.
    """

    def test_the_stored_selector_is_the_face_identifier(self, boxed):
        face = _top(boxed)
        node = boxed.fillet(face, radius=1.0 * mm)
        assert node.params['selector'] == face.identifier
        assert node.params['selector_kind'] == 'face'

    def test_no_resolved_edge_list_is_stored(self, boxed):
        """Whole-face still stores the face, not an OCC edge walk."""
        node = boxed.fillet(_top(boxed), radius=1.0 * mm)
        assert 'selectors' not in node.params
        assert node.params['selector_kind'] == 'face'

    def test_an_alias_is_canonicalised(self, boxed):
        """Two spellings of one face must not make two different features."""
        face = _top(boxed)
        boxed.rename_face(face.identifier, 'MountFace')
        try:
            node = boxed.fillet('MountFace', radius=1.0 * mm)
            assert node.params['selector'] == face.identifier
        finally:
            boxed.clear_alias('MountFace')

    def test_the_whole_face_scope_is_recorded_on_the_node(self, boxed):
        """So a later reader can tell a v1 fillet from a selective one
        without inferring it from the absence of an edge list."""
        node = boxed.fillet(_top(boxed), radius=1.0 * mm)
        assert node.params['whole_face'] is True


class TestTheFaceIsValidatedNow:
    """A typo is an error where the author can see it."""

    def test_an_unknown_face_raises(self, boxed):
        with pytest.raises(KeyError):
            boxed.fillet('NoSuchFace', radius=1.0 * mm)

    def test_a_named_face_object_works(self, boxed):
        assert boxed.fillet(_top(boxed), radius=1.0 * mm) is not None

    def test_an_identifier_string_works(self, boxed):
        assert boxed.fillet(_top(boxed).identifier, radius=1.0 * mm) is not None


class TestNamedEdgesAreAccepted:
    """Named-edge rounding is the same feature kind, stored as identifiers."""

    def test_an_edge_identifier_is_recorded(self, boxed):
        node = boxed.fillet('Box.top.edge_0', radius=1.0 * mm, name='One')
        assert node.kind == 'fillet'
        assert node.params['selector'] == 'Box.top.edge_0'
        assert node.params['selector_kind'] == 'edge'
        assert node.params['whole_face'] is False
        assert node.params['selectors'] == ['Box.top.edge_0']

    def test_a_list_of_edge_identifiers_is_recorded(self, boxed):
        node = boxed.fillet(
            ['Box.top.edge_0', 'Box.top.edge_2'],
            radius=1.0 * mm, name='Two')
        assert node.params['selector_kind'] == 'edges'
        assert node.params['selectors'] == [
            'Box.top.edge_0', 'Box.top.edge_2']
        assert node.params['whole_face'] is False

    def test_a_collection_of_faces_is_still_refused(self, boxed):
        with pytest.raises(TypeError, match='one face'):
            boxed.fillet([_top(boxed), _top(boxed)], radius=1.0 * mm)

    def test_mixing_a_face_and_an_edge_is_refused(self, boxed):
        with pytest.raises(TypeError, match='not both'):
            boxed.fillet([_top(boxed), 'Box.top.edge_0'], radius=1.0 * mm)

    def test_something_that_is_not_a_face_or_edge_is_refused(self, boxed):
        with pytest.raises(TypeError, match='NamedFace'):
            boxed.fillet(42, radius=1.0 * mm)

    def test_an_unknown_edge_face_raises_now(self, boxed):
        with pytest.raises(KeyError):
            boxed.fillet('NoSuch.top.edge_0', radius=1.0 * mm)

    def test_a_named_edge_object_is_recorded(self, boxed):
        from kenforma.geometry.edge import NamedEdge

        face = boxed.named_face('Box.top')
        edge = NamedEdge(identifier='Box.top.edge_1',
                         parent_face=face, index=1)
        node = boxed.fillet(edge, radius=1.0 * mm, name='FromHandle')
        assert node.params['selectors'] == ['Box.top.edge_1']
        assert node.params['whole_face'] is False


class TestAChamferTakesNamedEdgesToo:

    def test_a_chamfer_stores_edge_selectors(self, boxed):
        node = boxed.chamfer('Box.top.edge_1', distance=0.5 * mm)
        assert node.kind == 'chamfer'
        assert node.params['selector'] == 'Box.top.edge_1'
        assert node.params['whole_face'] is False
        assert 'radius_si' not in node.params


class TestTheSizeIsAStrictQuantity:
    """Tier 1.5, same as every other dimensional argument."""

    def test_a_bare_number_raises(self, boxed):
        with pytest.raises(TypeError, match='length Quantity'):
            boxed.fillet(_top(boxed), radius=2.0)

    def test_a_missing_radius_raises(self, boxed):
        with pytest.raises(TypeError, match='requires radius='):
            boxed.fillet(_top(boxed))

    def test_a_missing_distance_names_the_chamfers_own_argument(self, boxed):
        """The message must not tell a chamfer author to pass a radius."""
        with pytest.raises(TypeError, match='requires distance='):
            boxed.chamfer(_top(boxed))

    @pytest.mark.parametrize('bad', [0.0 * mm, -1.0 * mm])
    def test_a_non_positive_size_raises(self, boxed, bad):
        with pytest.raises(ValueError, match='must be positive'):
            boxed.fillet(_top(boxed), radius=bad)


class TestAnUnbuiltRoundingRefusesRatherThanSkipping:
    """The ruling, asserted at the place that used to violate it.

    Before this step, evaluating a part with a fillet appended a warning
    to ``_warnings`` and returned the solid untouched — so a STEP file
    came out looking complete and was missing a feature the file asked
    for.

    Two things had to change, and the second was the surprise.
    ``_apply_feature`` had ``'fillet'`` in its warn-and-skip stub list,
    which is the obvious half. But ``evaluate`` also wraps *every*
    feature in a broad ``except Exception`` that turns any failure into a
    warning — so simply raising from the dispatch would have been caught
    one level up and turned back into the same quiet skip. Under that
    catch, no feature failure could be an error at all.

    Hence ``FeatureBuildError``, which ``evaluate`` re-raises. The broad
    catch is still right for OCC's barely-importable exception zoo; what
    it is not right for is a feature whose absence makes the part a
    different part.

    The vehicle is a radius far larger than the body — the classic
    unbuildable fillet — rather than an unimplemented feature, which is
    what these tests used before step 3 landed the B-rep. What is being
    pinned is the *mechanism*, so any reliably-failing rounding will do.
    """

    #: Larger than the whole box, so OCC cannot build it under any
    #: tolerance. Not a boundary case on purpose: a test of the failure
    #: *channel* should not also be a test of where the failure begins.
    UNBUILDABLE = 500.0 * mm

    def _evaluator(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator
        return FeatureEvaluator(part)

    def test_an_unbuildable_fillet_raises(self, boxed):
        from kenforma.export.step import FeatureBuildError

        boxed.fillet(_top(boxed), radius=self.UNBUILDABLE, name='R1')
        with pytest.raises(FeatureBuildError):
            self._evaluator(boxed).evaluate()

    def test_it_is_not_reported_as_a_warning(self, boxed):
        """A warning is what it used to do, and the whole thing wrong."""
        from kenforma.export.step import FeatureBuildError

        boxed.fillet(_top(boxed), radius=self.UNBUILDABLE, name='R1')
        evaluator = self._evaluator(boxed)
        with pytest.raises(FeatureBuildError):
            evaluator.evaluate()
        assert [w for w in getattr(evaluator, '_warnings', [])
                if 'R1' in w] == []

    def test_the_broad_catch_does_not_swallow_it(self, boxed):
        """The half that would have silently defeated the ruling.

        Asserted by type rather than by message: a ``FeatureBuildError``
        arriving intact proves it travelled through ``evaluate``'s
        ``except Exception`` unchanged. Had the catch won, this would be
        a warning string and the call would return a solid.
        """
        from kenforma.export.step import FeatureBuildError

        boxed.fillet(_top(boxed), radius=self.UNBUILDABLE, name='R1')
        try:
            self._evaluator(boxed).evaluate()
        except FeatureBuildError:
            pass
        except Exception as exc:                       # pragma: no cover
            pytest.fail(f'reached as {type(exc).__name__}, not '
                        f'FeatureBuildError: {exc}')
        else:                                          # pragma: no cover
            pytest.fail('evaluate() returned a solid for a part whose '
                        'fillet could not be built')

    def test_a_buildable_fillet_does_not_raise(self, boxed):
        """The other half of the channel, and the one step 3 added.

        Without this, every assertion above would still pass if
        ``_apply_rounding`` raised unconditionally — which is exactly
        what it did before step 3, and exactly what these tests used to
        be pinning.
        """
        boxed.fillet(_top(boxed), radius=3.0 * mm, name='R1')
        evaluator = self._evaluator(boxed)
        shape, _ = evaluator.evaluate()
        assert shape is not None
        assert getattr(evaluator, '_warnings', []) == []

    def test_an_ordinary_feature_failure_still_only_warns(self, boxed):
        """The catch must keep doing its job for everything else.

        ``FeatureBuildError`` is narrow on purpose: one bad OCC feature
        should not abort an export that is otherwise fine. Pinned so a
        later widening of the re-raise is a visible decision.
        """
        from kenforma.part import FeatureNode

        evaluator = self._evaluator(boxed)
        boxed._register_feature(
            FeatureNode(name='Mystery', kind='no_such_kind', params={}))
        shape, _ = evaluator.evaluate()
        assert shape is not None
        assert any('no_such_kind' in w for w in evaluator._warnings)

    def test_a_part_without_rounding_still_evaluates(self, boxed):
        """The refusal must be about the fillet, not about the part."""
        shape, _ = self._evaluator(boxed).evaluate()
        assert shape is not None


class TestRoundingBelongsLast:
    """Outline §7, narrowed to a later feature that meets the seam.

    A hole through the middle of the face does not meet a 1 mm edge
    break, so it is not a warning. A hole through the filleted edge
    is. The reach test is the viewport's.
    """

    def _cut_after(self, part, name='Cut1', at=(1.0 * inch, 1.0 * inch)):
        @part.sketch(part.offset_plane(part.XY_plane, offset=1.0 * inch),
                     name=f'{name}_sk')
        def hole(sk):
            c = sk.point(at[0], at[1])
            sk.circle(c, radius=0.2 * inch)
            return sk
        return part.cut_extrude(hole, depth=0.5 * inch, name=name)

    def test_a_hole_clear_of_the_seam_does_not_warn(self, boxed):
        boxed.fillet(_top(boxed), radius=1.0 * mm, name='R1')
        self._cut_after(boxed)
        assert check_build_order(boxed) == []

    def test_a_hole_through_the_filleted_edge_warns(self, boxed):
        boxed.fillet(_top(boxed), radius=1.0 * mm, name='R1')
        # The box runs from x = 0. The circle is centered on that edge.
        self._cut_after(boxed, at=(0.0 * inch, 1.0 * inch))
        assert any('R1' in w and 'Rounding belongs last' in w
                   for w in check_build_order(boxed))

    def test_later_features_ok_skips_that_one_rounding(self, boxed):
        """The opt-in is per rounding. The castle inlet chamfer uses it
        because the crenels are meant to cut the rim."""
        boxed.fillet(
            _top(boxed), radius=1.0 * mm, name='R1', later_features_ok=True,
        )
        self._cut_after(boxed, at=(0.0 * inch, 1.0 * inch))
        assert check_build_order(boxed) == []
        assert boxed.get_feature('R1').params.get('later_features_ok') is True

    def test_a_fillet_after_everything_does_not_warn(self, boxed):
        self._cut_after(boxed)
        boxed.fillet(_top(boxed), radius=1.0 * mm, name='R1')
        assert not [w for w in check_build_order(boxed) if 'R1' in w]

    def test_a_chamfer_warns_the_same_way(self, boxed):
        boxed.chamfer(_top(boxed), distance=0.5 * mm, name='C1')
        self._cut_after(boxed, at=(0.0 * inch, 1.0 * inch))
        assert any('C1' in w and 'chamfer' in w
                   for w in check_build_order(boxed))

    def test_a_boss_far_from_the_seam_does_not_warn(self, boxed):
        boxed.fillet(_top(boxed), radius=1.0 * mm, name='R1')

        @boxed.sketch(boxed.XY_plane, name='boss_sk')
        def boss(sk):
            sk.circle(sk.point(8.0 * inch, 1.0 * inch), radius=0.25 * inch)
            return sk
        boxed.extrude(boss, depth=1.0 * inch, name='Boss')
        assert check_build_order(boxed) == []

    def test_the_count_of_later_features_is_reported(self, boxed):
        boxed.fillet(_top(boxed), radius=1.0 * mm, name='R1')
        self._cut_after(boxed, name='Cut1', at=(0.0 * inch, 1.0 * inch))
        self._cut_after(boxed, name='Cut2', at=(2.0 * inch, 1.0 * inch))
        warning = next(w for w in check_build_order(boxed) if 'R1' in w)
        assert '1 more after it' in warning

    def test_one_warning_per_rounding_not_per_pair(self, boxed):
        """The remedy does not change with the count, so neither should
        the number of times the user is told about it."""
        boxed.fillet(_top(boxed), radius=1.0 * mm, name='R1')
        self._cut_after(boxed, name='Cut1', at=(0.0 * inch, 1.0 * inch))
        self._cut_after(boxed, name='Cut2', at=(2.0 * inch, 1.0 * inch))
        self._cut_after(boxed, name='Cut3', at=(1.0 * inch, 0.0 * inch))
        assert len([w for w in check_build_order(boxed) if 'R1' in w]) == 1

    def test_a_part_with_no_rounding_is_unaffected(self, boxed):
        self._cut_after(boxed)
        assert not [w for w in check_build_order(boxed)
                    if 'Rounding belongs last' in w]

    def test_a_feature_that_cannot_be_bounded_counts_as_reaching(self, boxed):
        """Same rule as the viewport: no box means it is not shown clear."""
        from kenforma.part import FeatureNode

        boxed.fillet(_top(boxed), radius=1.0 * mm, name='R1')
        boxed._register_feature(
            FeatureNode(name='Sweep1', kind='sweep', params={}))
        assert any('R1' in w and 'Sweep1' in w
                   for w in check_build_order(boxed))


def _xz_plate_with_rim_notch(part, *, notch_before_fillet):
    """XZ plate, +Y, and a same-plane cut across the world-z=0 rim.

    That edge is the +Y cap's rim. World z of the cut sits inside the
    plate, so a cap test that reads world zmax would call it clear.
    """
    @part.sketch(part.XZ_plane, name='plate_sk')
    def plate(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(plate, depth=0.5 * inch, direction='+Y', name='Plate')

    def notch():
        @part.sketch(part.XZ_plane, name='notch_sk')
        def cut(sk):
            sk.polyline([
                (0.6 * inch, -0.15 * inch),
                (1.2 * inch, -0.15 * inch),
                (1.2 * inch, 0.15 * inch),
                (0.6 * inch, 0.15 * inch),
            ])
            return sk
        part.cut_extrude(cut, depth=0.5 * inch, direction='+Y', name='Notch')

    if notch_before_fillet:
        notch()
    part.fillet(part.named_face('Plate.top'), radius=1.0 * mm, name='RimFillet')
    if not notch_before_fillet:
        notch()
    return part


class TestANonXYHostIsNotCleared:
    """The cap test is world z. An XZ host does not get that clearance."""

    def test_an_xz_rim_notch_is_warned_and_refused(self):
        """A later same-plane cut across the +Y cap rim. The checker
        warns, and the viewport's blocker refuses. A world-z cap test
        would have cleared it."""
        from kenforma.geometry.rounding_reach import sketch_map_of
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        warned = _xz_plate_with_rim_notch(
            Part(units=UnitSystem(length=inch, angle=degree),
                 name='xz_warn', material=Material.aluminum()),
            notch_before_fillet=False,
        )
        assert any('RimFillet' in w and 'Notch' in w
                   and 'Rounding belongs last' in w
                   for w in check_build_order(warned))

        refused = _xz_plate_with_rim_notch(
            Part(units=UnitSystem(length=inch, angle=degree),
                 name='xz_refuse', material=Material.aluminum()),
            notch_before_fillet=True,
        )
        order = [f for f in refused.active_features if f.kind != 'sketch']
        host = refused.get_feature('Plate')
        node = refused.get_feature('RimFillet')
        between = order[order.index(host) + 1:order.index(node)]
        blocker = GlslSdfCompiler()._rounding_blocker(
            refused, node, host, between, 'top',
            float(node.params['radius_si']),
            sketch_map_of(refused),
        )
        assert blocker is not None
        assert blocker[0] == 'Notch'

    def test_an_xz_centred_through_hole_is_cleared(self):
        """A hole on the plate's own plane, inside the profile by more
        than the radius, cannot meet either cap rim. The checker stays
        quiet and the viewport does not refuse."""
        from kenforma.geometry.rounding_reach import sketch_map_of
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        def build(*, hole_before_fillet):
            part = Part(units=UnitSystem(length=inch, angle=degree),
                        name='xz_hole', material=Material.aluminum())

            @part.sketch(part.XZ_plane, name='plate_sk')
            def plate(sk):
                sk.polyline([
                    (0 * inch, 0 * inch),
                    (2 * inch, 0 * inch),
                    (2 * inch, 1 * inch),
                    (0 * inch, 1 * inch),
                ])
                return sk
            part.extrude(plate, depth=0.5 * inch, direction='+Y', name='Plate')

            def hole():
                @part.sketch(part.XZ_plane, name='hole_sk')
                def cut(sk):
                    sk.circle(sk.point(1.0 * inch, 0.5 * inch), 0.15 * inch)
                    return sk
                part.cut_extrude(
                    cut, depth=0.5 * inch, direction='+Y', name='Hole',
                )

            if hole_before_fillet:
                hole()
            part.fillet(
                part.named_face('Plate.top'), radius=1.0 * mm, name='RimFillet',
            )
            if not hole_before_fillet:
                hole()
            return part

        warned = build(hole_before_fillet=False)
        assert not [w for w in check_build_order(warned)
                    if 'Rounding belongs last' in w]

        refused = build(hole_before_fillet=True)
        order = [f for f in refused.active_features if f.kind != 'sketch']
        host = refused.get_feature('Plate')
        node = refused.get_feature('RimFillet')
        between = order[order.index(host) + 1:order.index(node)]
        blocker = GlslSdfCompiler()._rounding_blocker(
            refused, node, host, between, 'top',
            float(node.params['radius_si']),
            sketch_map_of(refused),
        )
        assert blocker is None


class TestU3ChamferAndSets:
    """Authoring refusals and stored params. No OCC."""

    def test_u3_distance2_with_angle_is_a_type_error(self, boxed):
        with pytest.raises(TypeError):
            boxed.chamfer('Box.top.edge_0', distance=1 * mm,
                          distance2=2 * mm, angle=30 * degree)

    def test_u3_distance2_without_distance_is_a_type_error(self, boxed):
        with pytest.raises(TypeError):
            boxed.chamfer('Box.top.edge_0', distance2=2 * mm)

    def test_u3_angle_without_distance_is_a_type_error(self, boxed):
        with pytest.raises(TypeError):
            boxed.chamfer('Box.top.edge_0', angle=30 * degree)

    def test_u3_a_bare_float_angle_is_a_type_error(self, boxed):
        with pytest.raises(TypeError):
            boxed.chamfer('Box.top.edge_0', distance=1 * mm, angle=0.5)

    def test_u3_an_empty_set_is_a_type_error(self, boxed):
        with pytest.raises(TypeError):
            boxed.fillet(sets=[])

    def test_u3_whole_face_mixed_with_sets_is_a_type_error(self, boxed):
        with pytest.raises(TypeError):
            boxed.fillet('Box.top', radius=2 * mm,
                         sets=[(2 * mm, ['Box.top.edge_0'])])

    def test_u3_a_non_positive_distance_is_a_value_error(self, boxed):
        with pytest.raises(ValueError):
            boxed.chamfer('Box.top', distance=0 * mm)

    def test_u3_a_non_positive_distance2_is_a_value_error(self, boxed):
        with pytest.raises(ValueError):
            boxed.chamfer('Box.top.edge_0', distance=1 * mm, distance2=0 * mm)

    def test_u3_an_angle_outside_the_open_range_is_a_value_error(self, boxed):
        with pytest.raises(ValueError):
            boxed.chamfer('Box.top.edge_0', distance=1 * mm, angle=0 * degree)
        with pytest.raises(ValueError):
            boxed.chamfer('Box.top.edge_0', distance=1 * mm, angle=90 * degree)

    def test_u3_thirty_degrees_is_stored_in_radians(self, boxed):
        node = boxed.chamfer(
            'Box.top.edge_0', distance=2 * mm, angle=30 * degree, name='Lead')
        assert node.params['angle_rad'] == pytest.approx(0.5235987756, abs=1e-10)

    def test_u3_tangent_chain_is_stored_only_when_written(self, boxed):
        omitted = boxed.fillet('Box.top.edge_0', radius=2 * mm, name='A')
        assert 'tangent_chain' not in omitted.params
        yes = boxed.fillet('Box.top.edge_2', radius=2 * mm,
                           tangent_chain=True, name='B')
        assert yes.params['tangent_chain'] is True
        no = boxed.fillet('Box.top.edge_1', radius=2 * mm,
                          tangent_chain=False, name='C')
        assert no.params['tangent_chain'] is False

    def test_u3_the_five_examples_keep_their_params_and_hash(self):
        from pathlib import Path

        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.runner import KenformaRunner

        expected = {
            'filleted_block': (
                'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1',
                {'radius_si', 'selector', 'selector_kind', 'whole_face'},
            ),
            'chamfered_block': (
                'sha256:58a15461f2d6b18e6c4d326de0205d5377218072aeb80ead715ced783d84b86c',
                {'distance_si', 'selector', 'selector_kind', 'whole_face'},
            ),
            'sae_manifold': (
                'sha256:018025f674701cbde9943bcd32048dd157a46121c5313cef1262113b1fd86919',
                {'radius_si', 'selector', 'selector_kind', 'whole_face'},
            ),
            'castle_dice_tower': (
                'sha256:8ed55c3431685b743d839b453c4109b9c7b4cd9c31e4b02ed8713df52fa832f8',
                None,
            ),
            'open_box': (
                'sha256:6267b925c503cf8d5ee88b60cf867b8ad4a7e6224016549e643310bb0edb89fd',
                {'radius_si', 'selector', 'selector_kind', 'selectors', 'whole_face'},
            ),
        }
        root = Path(__file__).parent.parent / 'examples'
        runner = KenformaRunner()
        for name, (digest, keys) in expected.items():
            source = (root / f'{name}.kenforma').read_text(encoding='utf-8')
            part = runner.run_source(source).part
            assert part_geometry_hash(part) == digest
            for feature in part.features:
                if feature.kind not in ('fillet', 'chamfer'):
                    continue
                assert 'tangent_chain' not in feature.params
                assert 'distance2_si' not in feature.params
                assert 'angle_rad' not in feature.params
                assert 'sets' not in feature.params
                assert 'flip' not in feature.params
                if keys is not None and feature.kind == 'fillet':
                    assert set(feature.params) == keys

    def test_u3_a_refused_multi_face_call_does_not_take_a_name(self, boxed):
        from kenforma.export.step import FeatureBuildError

        assert boxed._counters.get('Fillet', 0) == 0
        with pytest.raises(FeatureBuildError) as caught:
            boxed.fillet(['Box.top.edge_0', 'Box.side_1.edge_0'], radius=2 * mm)
        import linecache
        call_line = None
        for entry in reversed(caught.traceback):
            if getattr(entry.path, 'name', '') != 'test_part_fillet_chamfer.py':
                continue
            for lineno in (entry.lineno, entry.lineno + 1):
                text = linecache.getline(str(entry.path), lineno)
                if 'fillet(' in text:
                    call_line = lineno
                    break
            if call_line is not None:
                break
        assert call_line is not None
        assert str(caught.value) == (
            f'Fillet at line {call_line} names more than one face: '
            f'Box.top, Box.side_1.')
        assert caught.value.faces == ('Box.top', 'Box.side_1')
        assert boxed._counters.get('Fillet', 0) == 0
        with pytest.raises(FeatureBuildError) as cross:
            boxed.fillet(sets=[
                (2 * mm, ['Box.top.edge_0']),
                (4 * mm, ['Box.side_1.edge_0']),
            ])
        assert 'Box.top, Box.side_1' in str(cross.value)
        assert boxed._counters.get('Fillet', 0) == 0

    def test_u3_two_radius_sets_take_one_auto_name(self, boxed):
        node = boxed.fillet(sets=[
            (2 * mm, ['Box.top.edge_0']),
            (4 * mm, ['Box.top.edge_2']),
        ])
        assert node.name == 'Fillet1'
        assert boxed._counters.get('Fillet', 0) == 1
        assert len(node.params['sets']) == 2
        assert 'radius_si' not in node.params

    def test_u3_a_face_inside_sets_keeps_the_set_and_the_radius(self, boxed):
        node = boxed.fillet(sets=[(2 * mm, ['Box.top'])], name='Rim')
        assert node.params['whole_face'] is True
        assert node.params['radius_si'] == pytest.approx(0.002)
        assert node.params['sets'][0]['radius_si'] == pytest.approx(0.002)
        assert node.params['sets'][0]['edges'] == ['Box.top']

    def test_u3_equal_distance_refuses_flip(self, boxed):
        with pytest.raises(TypeError, match='flip'):
            boxed.chamfer('Box.top', distance=1 * mm, flip=True)

    def test_u3_a_non_finite_size_is_refused(self, boxed):
        with pytest.raises(ValueError):
            boxed.chamfer('Box.top', distance=float('nan') * mm)
        with pytest.raises(ValueError):
            boxed.chamfer('Box.top', distance=1 * mm,
                          distance2=float('inf') * mm)

    def test_u3_sets_and_the_lateral_setback_are_the_reach(self, boxed):
        from kenforma.build_order import _rounding_reach_si
        node = boxed.fillet(sets=[
            (2 * mm, ['Box.top.edge_0']),
            (16 * mm, ['Box.top.edge_2']),
        ], name='Rim')
        assert 'radius_si' not in node.params
        assert _rounding_reach_si(node) == pytest.approx(0.016)
        lead = boxed.chamfer(
            'Box.top.edge_1', distance=1 * mm, distance2=8 * mm, name='Lead')
        assert _rounding_reach_si(lead) == pytest.approx(0.008)
        flipped = boxed.chamfer(
            'Box.top.edge_3', distance=8 * mm, distance2=1 * mm,
            flip=True, name='Flipped')
        assert _rounding_reach_si(flipped) == pytest.approx(0.008)
