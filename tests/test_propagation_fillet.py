"""
tests/test_propagation_fillet.py
================================
K1 step 4a — what rounding does to the named-face registry.

The answer is *nothing, deliberately*, and this file is where that stops
being an accident and becomes a contract.

**The property that matters is the one that is easy to lose.** K1's
outline §2 states it loudly: ``Boss1.top`` is still ``Boss1.top`` after
its corner is rounded, so a drawing that dimensioned it keeps working.
Rounding shrinks the two faces either side of an edge rather than
replacing them, which is why fillets need none of the ``SPLIT``
machinery D1 specified. Until step 3 landed there was nothing to test —
a fillet changed no geometry, so of course every name survived. Now the
solid really does change, and "the names survive" is a claim about a
B-rep that is genuinely different.

So the load-bearing test here builds the solid, binds the whole registry
against it with the drawing binder's own matcher, and asserts every name
still finds its face. Asserting that the registry is unchanged would
pass just as well if the fillet had quietly done nothing — which is
precisely the failure mode step 3 was written around.

**The faces a rounding creates are named in step 4b**, as
``<face>.side_<i>.fillet`` / ``.chamfer`` — Andrew's decision on the
question 4a raised. That scheme and its one-to-one binding are pinned in
``tests/test_rounding_face_names.py``; what this file keeps is the
neighbour property above, plus the rule that a *new* face is never
claimed by an *existing* name.
"""

from __future__ import annotations

import pytest

from kenforma.geometry._propagation import registered_kinds
from kenforma.geometry.face import is_reserved_identifier, is_valid_alias
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


@pytest.fixture
def boxed():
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


def _bind_everything(part):
    """``(bound, unbound, n_occ_faces)`` for the whole registry.

    The same matcher a drawing uses, so "the name still works" means
    what it means to the code that actually consumes names.
    """
    from kenforma.drawing.binding import assign_matches_multi, expected_attrs
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    shape, _ = FeatureEvaluator(part).evaluate()
    faces = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    named = part.named_faces()
    matched = assign_matches_multi(
        [(nf, expected_attrs(nf, part)) for nf in named],
        [(f, occ_face_attrs(f)) for f in faces],
        groups=seam_split_groups(faces),
    )
    bound = sorted(nf.identifier for nf in matched)
    unbound = sorted(nf.identifier for nf in named if nf not in matched)
    return bound, unbound, len(faces)


class TestTheKindIsHandledRatherThanUnknown:
    """Registered, so the diagnostics stop saying kenforma is ignorant.

    An unregistered kind lands in ``reg._skipped_kinds``, which reads as
    "kenforma does not know what this feature does". Since step 3 that
    is false: the evaluator builds it and the solid changes. Being
    silent about names is a different statement from not knowing what
    the feature is, and only one of them is true.
    """

    @pytest.mark.parametrize('kind', ['fillet', 'chamfer'])
    def test_a_propagator_is_registered(self, kind):
        assert kind in registered_kinds()

    @pytest.mark.parametrize('kind', ['fillet', 'chamfer'])
    def test_the_kind_is_not_reported_as_skipped(self, boxed, kind):
        getattr(boxed, kind)(
            _top(boxed),
            **({'radius': 2.0 * mm} if kind == 'fillet'
               else {'distance': 2.0 * mm}))
        skipped = getattr(boxed._face_registry, '_skipped_kinds', set())
        assert kind not in skipped


class TestTheKindsAreReservedIdentifiers:
    """``face.py``'s own rule: *"Adding a new feature kind requires
    adding it to this set."*

    Not bookkeeping. The reserved set is what stops a user alias
    colliding with a propagator-generated identifier, so a kind missing
    from it means ``fillet_1`` is accepted as an alias today and
    collides the moment the propagator starts emitting names.
    """

    @pytest.mark.parametrize('identifier', ['fillet_0', 'chamfer_3',
                                            'fillet_12.top'])
    def test_a_rounding_identifier_is_reserved(self, identifier):
        assert is_reserved_identifier(identifier)

    @pytest.mark.parametrize('alias', ['fillet_0', 'chamfer_3'])
    def test_it_is_therefore_refused_as_an_alias(self, alias):
        assert not is_valid_alias(alias)

    def test_an_ordinary_name_that_merely_contains_the_word_is_fine(self):
        """The reserved check is a whitelist of kinds, not a substring
        search — ``fillet_radius_note`` is a perfectly good alias."""
        assert is_valid_alias('fillet_radius_note')
        assert is_valid_alias('chamfered_edge')


class TestTheNeighboursKeepTheirNames:
    """§2's load-bearing property, against a solid that really changed."""

    def test_no_existing_name_is_lost_or_changed(self, boxed):
        """The registry *grows* — step 4b names the rounding faces — but
        nothing that was there before may move."""
        before = sorted(f.identifier for f in boxed.named_faces())
        boxed.fillet(_top(boxed), radius=3.0 * mm, name='R1')
        after = sorted(f.identifier for f in boxed.named_faces())
        assert set(before) <= set(after)
        assert sorted(set(after) - set(before)) == [
            f'Box.top.side_{i}.fillet' for i in range(4)]

    def test_nothing_is_retired(self, boxed):
        from kenforma.geometry import FaceStatus

        boxed.fillet(_top(boxed), radius=3.0 * mm, name='R1')
        assert all(f.status == FaceStatus.ACTIVE
                   for f in boxed.all_named_faces())

    def test_every_name_still_binds_to_the_rounded_solid(self, boxed):
        """The one that needed step 3 to be worth writing.

        Asserting the registry is unchanged would pass just as well if
        the fillet had quietly done nothing. This binds every name
        against the *built* solid, so it only passes if the names
        survived a B-rep that genuinely moved.
        """
        pytest.importorskip('OCC.Core', reason='needs the built solid')

        plain_bound, plain_unbound, plain_faces = _bind_everything(boxed)
        assert plain_unbound == []

        boxed.fillet(_top(boxed), radius=3.0 * mm, name='R1')
        bound, unbound, faces = _bind_everything(boxed)

        assert faces > plain_faces, 'the fillet did not change the solid'
        assert unbound == []
        # A subset rather than equality: step 4b contributes four names
        # of its own. What must hold is that every name that bound
        # before still binds.
        assert set(plain_bound) <= set(bound)

    def test_the_rounded_face_itself_still_binds(self, boxed):
        """The face that lost its corners is the one most at risk."""
        pytest.importorskip('OCC.Core', reason='needs the built solid')

        identifier = _top(boxed).identifier
        boxed.fillet(_top(boxed), radius=3.0 * mm, name='R1')
        bound, _, _ = _bind_everything(boxed)
        assert identifier in bound

    def test_a_chamfer_behaves_the_same(self, boxed):
        pytest.importorskip('OCC.Core', reason='needs the built solid')

        boxed.chamfer(_top(boxed), distance=3.0 * mm, name='C1')
        _, unbound, _ = _bind_everything(boxed)
        assert unbound == []


class TestTheNewFacesArriveNamed:
    """Step 4b: four new faces, four new names, and each one binds.

    The naming scheme and its one-to-one binding are pinned in
    ``tests/test_rounding_face_names.py``, which is where Andrew's
    decision lives. What this class keeps is the property it has had
    since 4a — that a new face is never claimed by an *existing* name,
    which would mean a drawing anchored to that name had silently moved
    onto the rounding.
    """

    def test_four_new_faces_arrive_and_all_are_named(self, boxed):
        pytest.importorskip('OCC.Core', reason='needs the built solid')

        before_bound, _, before = _bind_everything(boxed)
        boxed.fillet(_top(boxed), radius=3.0 * mm, name='R1')
        bound, unbound, after = _bind_everything(boxed)

        assert after - before == 4
        assert unbound == []
        assert len(bound) == before + 4
        # Every pre-existing name still binds, so the four extra
        # bindings are the new faces and not a reshuffle.
        assert set(before_bound) <= set(bound)
