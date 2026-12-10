"""
tests/test_geometry_hash_feature_identity.py
============================================
A feature's identity in the geometry hash is its place in the tree,
not its name.

``geometry_hash_components`` (GEOMETRY_HASH_VERSION 1) stores each
feature digest in a dict keyed by ``node.name``, then writes one
``feature|<name>|<digest>`` line per node by looking that dict up by
name. Only sketch names are unique (``Part.sketch`` refuses a repeat);
``_register_feature`` accepts any name, and an explicit ``name='Boss1'``
can meet a later auto-named ``Boss1``. When two features share a name,
every one of them is hashed as the *last*, so:

* two parts that differ only in an earlier same-named feature hash
  equal (2600 mm³ vs 5100 mm³ below), and
* suppressing the first ``Rib`` or the second ``Rib`` of the same part
  gives one hash (5100 mm³ vs 600 mm³).

Every consumer of ``part_geometry_hash`` inherits that: the geometry
pin in a ``.kendraw``, the collab pin, the example golden table, the
viewport's instance fingerprint, and (pending #2571) the B-rep reuse
key.

The positive controls pin what must not change in the fix: the same
part rebuilt hashes equal, and a rename still moves the hash (face
identifiers derive from the feature name, and drawings bind to them).

Run with:
    pytest tests/test_geometry_hash_feature_identity.py -v
    pytest tests/test_geometry_hash_feature_identity.py -v -m occ
"""

from __future__ import annotations

import pytest

from kenforma.geometry.hashing import (
    feature_geometry_hash,
    geometry_hash_components,
    part_geometry_hash,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _units():
    return UnitSystem(length=mm, angle=degree)


def _ribs(depths, *, name='Rib', suppress=None, names=None) -> Part:
    """Pads 10×10 mm at x = 0, 20, 40, one extrude each.

    Every sketch has its own name (the one uniqueness rule Part has).
    The extrudes share ``name`` unless ``names`` gives one per pad.
    ``suppress`` is the index of the pad to suppress, by position.
    """
    part = Part(units=_units(), name='ribs', material=Material.aluminum())
    nodes = []
    for i, depth in enumerate(depths):
        x0 = 20.0 * i

        @part.sketch(part.XY_plane, name=f'Rib{i}Sk')
        def pad(sk, x0=x0):
            sk.polyline([(x0 * mm, 0 * mm), ((x0 + 10) * mm, 0 * mm),
                         ((x0 + 10) * mm, 10 * mm), (x0 * mm, 10 * mm)])
            return sk

        feature_name = names[i] if names else name
        nodes.append(part.extrude(pad, depth=depth * mm, name=feature_name))
    if suppress is not None:
        part.suppress(nodes[suppress])
    return part


def _volume(part) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shapes[0], props)
    return float(props.Mass())


# ── (a) different parts, repeated names, nothing suppressed ──────────────────


class TestRepeatedNamesDoNotHideGeometry:

    def test_duplicate_names_are_accepted_today(self):
        """The precondition: Part does not refuse a repeated feature name."""
        part = _ribs((5, 20, 1))
        extrudes = [f.name for f in part._features if f.kind != 'sketch']
        assert extrudes == ['Rib', 'Rib', 'Rib']

    def test_an_earlier_same_named_feature_moves_the_hash(self):
        """First Rib 5 mm vs 30 mm; the other two identical."""
        short = _ribs((5, 20, 1))
        tall = _ribs((30, 20, 1))
        assert part_geometry_hash(short) != part_geometry_hash(tall)

    def test_a_middle_same_named_feature_moves_the_hash(self):
        assert part_geometry_hash(_ribs((5, 20, 1))) != part_geometry_hash(
            _ribs((5, 45, 1)))

    def test_an_explicit_name_that_meets_an_auto_name(self):
        """``name='Boss1'`` then an unnamed extrude.

        ``_auto_name`` skips a name a feature or sketch already holds,
        so the unnamed extrude is ``Boss2`` rather than a second
        ``Boss1``. The first feature's depth still moves the part hash.
        """
        def build(first_depth):
            part = Part(units=_units(), name='auto', material=Material.aluminum())

            @part.sketch(part.XY_plane, name='A')
            def a(sk):
                sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                             (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
                return sk

            @part.sketch(part.XY_plane, name='B')
            def b(sk):
                sk.polyline([(20 * mm, 0 * mm), (30 * mm, 0 * mm),
                             (30 * mm, 10 * mm), (20 * mm, 10 * mm)])
                return sk

            part.extrude(a, depth=first_depth * mm, name='Boss1')
            part.extrude(b, depth=10 * mm)            # auto-named
            return part

        low, high = build(5), build(30)
        assert [f.name for f in low._features if f.kind != 'sketch'] == [
            'Boss1', 'Boss2']
        assert part_geometry_hash(low) != part_geometry_hash(high)

    @pytest.mark.occ
    def test_those_parts_really_are_different_solids(self):
        assert _volume(_ribs((5, 20, 1))) == pytest.approx(2600.0)
        assert _volume(_ribs((30, 20, 1))) == pytest.approx(5100.0)


# ── (b) one part, a different same-named feature suppressed ──────────────────


class TestWhichRibIsSuppressed:

    def test_suppressing_the_first_or_second_rib_hashes_differently(self):
        first_off = _ribs((5, 50, 1), suppress=0)
        second_off = _ribs((5, 50, 1), suppress=1)
        assert part_geometry_hash(first_off) != part_geometry_hash(second_off)

    def test_suppressing_the_last_rib_already_differs(self):
        """Control: the last same-named node is the one v1 does see."""
        assert part_geometry_hash(_ribs((5, 50, 1), suppress=0)) != (
            part_geometry_hash(_ribs((5, 50, 1), suppress=2)))

    def test_those_suppression_states_really_are_different_active_sets(self):
        """What the viewport compiler builds (``Part.active_features``)."""
        def active_depths(part):
            return [round(f.params['depth_si'], 6)
                    for f in part.active_features if f.kind != 'sketch']

        assert active_depths(_ribs((5, 50, 1), suppress=0)) == [0.05, 0.001]
        assert active_depths(_ribs((5, 50, 1), suppress=1)) == [0.005, 0.001]

    @pytest.mark.occ
    def test_those_suppression_states_really_are_different_solids(self):
        """5100 vs 600 mm³ once the OCC evaluator honours suppression.

        Main's ``FeatureEvaluator`` ignores ``suppressed`` (both build
        5600 mm³); #2574 fixes that. Skipped until then.
        """
        full = _volume(_ribs((5, 50, 1)))
        if _volume(_ribs((5, 50, 1), suppress=0)) == pytest.approx(full):
            pytest.skip('FeatureEvaluator ignores suppression (pre-#2574)')
        assert _volume(_ribs((5, 50, 1), suppress=0)) == pytest.approx(5100.0)
        assert _volume(_ribs((5, 50, 1), suppress=1)) == pytest.approx(600.0)


# ── (c) positive controls ────────────────────────────────────────────────────


class TestWhatMustNotChange:

    def test_the_same_part_rebuilt_hashes_equal(self):
        assert part_geometry_hash(_ribs((5, 20, 1))) == part_geometry_hash(
            _ribs((5, 20, 1)))

    def test_the_same_part_rebuilt_with_unique_names_hashes_equal(self):
        names = ['RibA', 'RibB', 'RibC']
        assert part_geometry_hash(_ribs((5, 20, 1), names=names)) == (
            part_geometry_hash(_ribs((5, 20, 1), names=names)))

    def test_a_rename_without_a_geometry_change_still_moves_the_hash(self):
        """Decision for v2: a rename is a change.

        Face identifiers are ``<feature name>.<role>`` and drawings,
        datums and tolerances bind to them, so a renamed feature
        renames its faces. v1 already moves on a rename
        (``test_geometry_hash.py::test_a_renamed_feature``); v2 keeps
        that. Position is what makes two same-named features
        distinct; the name stays in each feature's own digest.
        """
        before = _ribs((5, 20, 1), names=['RibA', 'RibB', 'RibC'])
        after = _ribs((5, 20, 1), names=['RibA', 'RibX', 'RibC'])
        assert part_geometry_hash(before) != part_geometry_hash(after)

    def test_giving_repeated_names_unique_ones_moves_the_hash(self):
        assert part_geometry_hash(_ribs((5, 20, 1))) != part_geometry_hash(
            _ribs((5, 20, 1), names=['RibA', 'RibB', 'RibC']))


# ── name-keyed consumers of the same fixture ─────────────────────────────────


class TestTheNameKeyedViewMovesWithAnyOccurrence:
    """Faces, references and ``feature_geometry_hash`` are asked for by
    name. A repeated name has to move when any occurrence moves; a
    unique name stays that feature's own digest.

    The part hash above already writes one line per occurrence. These
    cover the name-keyed map the draft folds with ``_combine``, on the
    same 10×10 mm pads.
    """

    def test_the_name_keyed_rib_digest_moves_with_the_first_rib(self):
        short = geometry_hash_components(_ribs((5, 20, 1)))['features']
        tall = geometry_hash_components(_ribs((30, 20, 1)))['features']
        assert short['Rib'] != tall['Rib']
        assert short['Rib2Sk'] == tall['Rib2Sk']

    def test_the_last_rib_moves_the_same_name_keyed_digest(self):
        short = geometry_hash_components(_ribs((5, 20, 1)))['features']
        tall = geometry_hash_components(_ribs((5, 20, 30)))['features']
        assert short['Rib'] != tall['Rib']

    def test_rib_faces_move_when_the_first_rib_does(self):
        short = geometry_hash_components(_ribs((5, 20, 1)))['faces']
        tall = geometry_hash_components(_ribs((30, 20, 1)))['faces']
        assert short['Rib.top'] != tall['Rib.top']
        assert set(short) == set(tall)

    def test_feature_geometry_hash_is_the_name_keyed_view(self):
        part = _ribs((5, 20, 1))
        ribs = [f for f in part._features if f.kind != 'sketch']
        view = geometry_hash_components(part)['features']['Rib']
        assert feature_geometry_hash(ribs[0], part) == view
        assert feature_geometry_hash(ribs[2], part) == view

    def test_a_reference_to_the_shared_name_sees_every_occurrence(self):
        def build(first):
            part = _ribs((first, 20, 1))
            ribs = [f for f in part._features if f.kind != 'sketch']
            part.union(ribs[0], ribs[1], name='Both')
            return part

        short = geometry_hash_components(build(5))['features']
        tall = geometry_hash_components(build(30))['features']
        assert short['Both'] != tall['Both']
