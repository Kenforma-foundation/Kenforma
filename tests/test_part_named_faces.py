"""
tests/test_part_named_faces.py
================================
Integration tests for Phase D1 Commit 2 — named-face propagation
wired into Part.

These test the public Part API (``named_faces``, ``named_face``,
``rename_face``, etc.) on real Part instances built through normal
kenforma DSL calls. The propagator unit tests in
``test_geometry_propagation.py`` exercise the propagators in
isolation; these tests exercise the integration with Part's
existing machinery (undo, suppress, _register_feature dispatch).
"""

from __future__ import annotations

import pytest

from kenforma.units import UnitSystem, inch, degree, mm
from kenforma.part import Part, Material
from kenforma.geometry import (
    FaceStatus,
    FaceNotActiveError,
    InvalidAliasError,
    ReservedAliasError,
    AliasInUseError,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units():
    return UnitSystem(length=inch, angle=degree)


@pytest.fixture
def part(units):
    return Part(units=units, name='test_named_faces',
                material=Material.aluminum())


@pytest.fixture
def part_with_box(part):
    """Part with a single rectangular extrude named 'Box'."""
    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0*inch, 0*inch),
            (1*inch, 0*inch),
            (1*inch, 1*inch),
            (0*inch, 1*inch),
        ])
        return sk
    part.extrude(box_sk, depth=0.5*inch, name='Box')
    return part


# ── Basic listing + lookup ───────────────────────────────────────────────────

class TestBasicListing:

    def test_empty_part_has_no_named_faces(self, part):
        assert part.named_faces() == []
        assert part.all_named_faces() == []

    def test_extrude_creates_named_faces(self, part_with_box):
        faces = part_with_box.named_faces()
        ids = {f.identifier for f in faces}
        assert ids == {'Box.top', 'Box.bottom',
                       'Box.side_0', 'Box.side_1',
                       'Box.side_2', 'Box.side_3'}

    def test_named_face_returns_active_face(self, part_with_box):
        f = part_with_box.named_face('Box.top')
        assert f.identifier == 'Box.top'
        assert f.status == FaceStatus.ACTIVE

    def test_named_face_missing_raises_key_error(self, part_with_box):
        with pytest.raises(KeyError):
            part_with_box.named_face('NotARealFace')

    def test_has_named_face(self, part_with_box):
        assert part_with_box.has_named_face('Box.top') is True
        assert part_with_box.has_named_face('NotARealFace') is False

    def test_named_faces_sorted_by_identifier(self, part_with_box):
        faces = part_with_box.named_faces()
        ids = [f.identifier for f in faces]
        assert ids == sorted(ids)

    def test_all_named_faces_includes_everything(self, part_with_box):
        # In Commit 2 without cuts, everything's ACTIVE — so the count
        # equals named_faces() count.
        assert len(part_with_box.all_named_faces()) == len(
            part_with_box.named_faces())


# ── Aliases ───────────────────────────────────────────────────────────────────

class TestAliases:

    def test_rename_face_sets_alias(self, part_with_box):
        part_with_box.rename_face('Box.top', 'mounting')
        f = part_with_box.named_face('Box.top')
        assert f.alias == 'mounting'

    def test_lookup_via_alias_works(self, part_with_box):
        part_with_box.rename_face('Box.top', 'mounting')
        f = part_with_box.named_face('mounting')
        assert f.identifier == 'Box.top'

    def test_aliases_returns_mapping(self, part_with_box):
        part_with_box.rename_face('Box.top', 'mounting')
        part_with_box.rename_face('Box.bottom', 'base')
        assert part_with_box.aliases() == {
            'mounting': 'Box.top',
            'base': 'Box.bottom',
        }

    def test_clear_alias_via_identifier(self, part_with_box):
        part_with_box.rename_face('Box.top', 'mounting')
        part_with_box.clear_alias('Box.top')
        assert part_with_box.named_face('Box.top').alias is None
        assert part_with_box.aliases() == {}

    def test_clear_alias_via_alias_name(self, part_with_box):
        part_with_box.rename_face('Box.top', 'mounting')
        part_with_box.clear_alias('mounting')
        assert part_with_box.aliases() == {}

    def test_invalid_alias_raises(self, part_with_box):
        with pytest.raises(InvalidAliasError):
            part_with_box.rename_face('Box.top', '1bad')

    def test_reserved_alias_raises(self, part_with_box):
        with pytest.raises(ReservedAliasError):
            part_with_box.rename_face('Box.top', 'extrude_5.top')

    def test_alias_collision_raises(self, part_with_box):
        part_with_box.rename_face('Box.top', 'mounting')
        with pytest.raises(AliasInUseError):
            part_with_box.rename_face('Box.bottom', 'mounting')

    def test_aliases_survive_subsequent_features(self, part_with_box, units):
        """Adding another feature triggers a registry rebuild. Aliases
        on faces that still exist must survive the rebuild."""
        part_with_box.rename_face('Box.top', 'mounting')

        # Now add a second extrude
        @part_with_box.sketch(part_with_box.XY_plane, name='boss_sk')
        def boss_sk(sk):
            sk.circle(sk.point(0.5*inch, 0.5*inch), radius=0.1*inch)
            return sk
        part_with_box.extrude(boss_sk, depth=0.2*inch, name='Pin')

        # Alias still works
        f = part_with_box.named_face('mounting')
        assert f.identifier == 'Box.top'
        assert f.alias == 'mounting'


# ── Cuts (placeholder behavior — full status transitions in Commit 3) ───────

class TestCutBehavior:

    def test_cut_adds_its_own_faces(self, part_with_box, units):
        """Adding a cut should expose the cut's own faces in
        named_faces() — wall_<i> and bottom."""
        @part_with_box.sketch(part_with_box.XY_plane, name='hole_sk')
        def hole_sk(sk):
            sk.polyline([
                (0.3*inch, 0.3*inch),
                (0.7*inch, 0.3*inch),
                (0.7*inch, 0.7*inch),
                (0.3*inch, 0.7*inch),
            ])
            return sk
        part_with_box.cut_extrude(hole_sk, depth=0.2*inch, name='Hole')

        ids = {f.identifier for f in part_with_box.named_faces()}
        # Cut faces present
        assert 'Hole.wall_0' in ids
        assert 'Hole.wall_1' in ids
        assert 'Hole.wall_2' in ids
        assert 'Hole.wall_3' in ids
        assert 'Hole.bottom' in ids

    def test_cut_does_not_mark_host_faces_yet(self, part_with_box, units):
        """Commit 2 deferral: cut doesn't yet mark host faces as
        SPLIT/REMOVED. That's Commit 3 with OCC integration."""
        @part_with_box.sketch(part_with_box.XY_plane, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0.5*inch, 0.5*inch), radius=0.1*inch)
            return sk
        part_with_box.cut_extrude(hole_sk, depth=0.2*inch, name='Hole')

        # Box.top should still be ACTIVE (in Commit 3 this becomes SPLIT)
        f = part_with_box.named_face('Box.top')
        assert f.status == FaceStatus.ACTIVE


# ── Undo / redo integration ──────────────────────────────────────────────────

class TestUndoIntegration:

    def test_undo_removes_feature_faces_from_registry(self, part_with_box):
        # Box currently has its faces. Undo the extrude.
        part_with_box.undo()
        assert part_with_box.named_faces() == []

    def test_redo_brings_faces_back(self, part_with_box):
        part_with_box.undo()
        part_with_box.redo()
        ids = {f.identifier for f in part_with_box.named_faces()}
        assert 'Box.top' in ids
        assert 'Box.side_0' in ids

    def test_undo_preserves_aliases_in_snapshot(self, part_with_box, units):
        """Aliases set on an existing face must survive undo of a
        LATER feature. If I alias Box.top, then add Pin, then undo
        Pin, the alias should still be on Box.top."""
        part_with_box.rename_face('Box.top', 'mounting')

        @part_with_box.sketch(part_with_box.XY_plane, name='pin_sk')
        def pin_sk(sk):
            sk.circle(sk.point(0.5*inch, 0.5*inch), radius=0.1*inch)
            return sk
        part_with_box.extrude(pin_sk, depth=0.2*inch, name='Pin')

        part_with_box.undo()  # roll back Pin

        # Box.top should still have its alias
        assert part_with_box.named_face('mounting').identifier == 'Box.top'

    def test_undo_alias_change(self, part_with_box):
        """Undo should also undo alias changes (since rename_face
        was preceded by a feature add that pushed a snapshot)."""
        # Initial: Box has its faces, no aliases
        # Note: rename_face does NOT itself push an undo snapshot in this
        # commit's design — only feature mutations do. So undoing here
        # will undo the prior extrude (Box.top will not exist).
        # This test documents that behavior; a future commit may
        # revisit whether alias changes should themselves be undoable.
        part_with_box.rename_face('Box.top', 'mounting')
        assert part_with_box.aliases() == {'mounting': 'Box.top'}
        part_with_box.undo()  # undoes the extrude
        # After undo, no faces exist, hence no aliases
        assert part_with_box.aliases() == {}


# ── Suppression ──────────────────────────────────────────────────────────────

class TestSuppression:

    def test_suppress_removes_face_from_active(self, part_with_box):
        # Suppress the Box extrude
        box_node = part_with_box.get_feature('Box')
        assert box_node is not None
        part_with_box.suppress(box_node)
        # Box's faces no longer appear
        assert part_with_box.named_faces() == []

    def test_unsuppress_restores_faces(self, part_with_box):
        box_node = part_with_box.get_feature('Box')
        part_with_box.suppress(box_node)
        part_with_box.unsuppress(box_node)
        ids = {f.identifier for f in part_with_box.named_faces()}
        assert 'Box.top' in ids


# ── Multiple features ────────────────────────────────────────────────────────

class TestMultipleFeatures:

    def test_two_extrudes_have_independent_namespaces(self, units):
        part = Part(units=units, name='two_boxes',
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='s1')
        def s1(sk):
            sk.polyline([(0*inch, 0*inch), (1*inch, 0*inch),
                         (1*inch, 1*inch), (0*inch, 1*inch)])
            return sk
        part.extrude(s1, depth=0.5*inch, name='A')

        @part.sketch(part.XY_plane, name='s2')
        def s2(sk):
            sk.polyline([(2*inch, 0*inch), (3*inch, 0*inch),
                         (3*inch, 1*inch), (2*inch, 1*inch)])
            return sk
        part.extrude(s2, depth=0.5*inch, name='B')

        ids = {f.identifier for f in part.named_faces()}
        # Both features' faces are present, in their own namespaces
        for role in ('top', 'bottom', 'side_0', 'side_1', 'side_2', 'side_3'):
            assert f'A.{role}' in ids
            assert f'B.{role}' in ids
        # 12 faces total
        assert len(part.named_faces()) == 12


# ── Repeated rebuild is stable ───────────────────────────────────────────────

class TestRebuildStability:
    """The from-scratch rebuild approach: rebuilding many times should
    produce identical registries."""

    def test_multiple_rebuilds_give_same_identifiers(self, part_with_box):
        ids1 = {f.identifier for f in part_with_box.named_faces()}
        # Trigger a few rebuilds by adding+undoing
        part_with_box._rebuild_face_registry()
        ids2 = {f.identifier for f in part_with_box.named_faces()}
        part_with_box._rebuild_face_registry()
        ids3 = {f.identifier for f in part_with_box.named_faces()}
        assert ids1 == ids2 == ids3
