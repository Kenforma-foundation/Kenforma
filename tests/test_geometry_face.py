"""
tests/test_geometry_face.py
============================
Tests for ``kenforma.geometry`` data types (Phase D1 Commit 1).

Scope: the data layer in isolation. ``FaceStatus``, ``NamedFace``,
``FaceRegistry``, and the alias-validation helpers. No Part
integration (Commit 2), no OCC (Commit 3).
"""

from __future__ import annotations

import copy

import pytest

from kenforma.geometry import (
    FaceStatus,
    NamedFace,
    FaceRegistry,
    FaceNotActiveError,
    InvalidAliasError,
    ReservedAliasError,
    AliasInUseError,
    is_reserved_identifier,
    is_valid_alias,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _mk(identifier: str, *, created_by: str = None,
        status: FaceStatus = FaceStatus.ACTIVE) -> NamedFace:
    """Compact constructor for tests."""
    if created_by is None:
        # Default to the feature segment of the identifier
        # (everything before the first '.').
        created_by = identifier.split('.', 1)[0]
    return NamedFace(
        identifier=identifier,
        status=status,
        created_by=created_by,
    )


# ── is_reserved_identifier ────────────────────────────────────────────────────

class TestIsReservedIdentifier:

    @pytest.mark.parametrize('s', [
        'extrude_0',
        'extrude_0.top',
        'extrude_0.bottom',
        'extrude_0.side_3',
        'cut_extrude_3.wall_2',
        'pattern_circular_5.instance_2.extrude_0.top',
        'pattern_circular_5.instance_2.extrude_0.top.split_0',
        'boolean_union_7.merged(extrude_4.bottom,extrude_0.top.split_1)',
        'thread_hole_2.bore',
        'flange_1.disc_front',
    ])
    def test_matches_propagator_pattern(self, s):
        assert is_reserved_identifier(s) is True

    @pytest.mark.parametrize('s', [
        'mounting_face',       # human alias, no trailing digit on first segment
        'bolt_bore_1',         # last segment has digits but first segment doesn't end in _N
        'A',                   # single letter
        'top',                 # bare role name
        'Mounting_Face',       # capitals (aliases allow them)
        'extrude',             # no trailing _N
    ])
    def test_does_not_match_alias_shapes(self, s):
        assert is_reserved_identifier(s) is False


# ── is_valid_alias ────────────────────────────────────────────────────────────

class TestIsValidAlias:

    @pytest.mark.parametrize('s', [
        'mounting_face',
        'BoltBore',
        'gasket_seat_1',
        'A',
        'Z9',
        'a_b_c_d',
    ])
    def test_accepts_valid_aliases(self, s):
        assert is_valid_alias(s) is True

    @pytest.mark.parametrize('s', [
        '',                          # empty
        '1mounting',                 # leading digit
        'mounting face',             # space
        'mounting-face',             # hyphen
        'mounting.face',             # dot (reserved for identifier suffixes)
        'mounting_face!',            # punctuation
    ])
    def test_rejects_invalid_aliases(self, s):
        assert is_valid_alias(s) is False

    def test_rejects_aliases_matching_reserved_pattern(self):
        # ``extrude_0`` is syntactically alias-shaped (letters + underscore
        # + digits) but matches the reserved identifier pattern. Reject it.
        assert is_valid_alias('extrude_0') is False


# ── NamedFace construction ────────────────────────────────────────────────────

class TestNamedFaceConstruction:

    def test_minimal_construction(self):
        f = NamedFace(
            identifier='extrude_0.top',
            status=FaceStatus.ACTIVE,
            created_by='extrude_0',
        )
        assert f.identifier == 'extrude_0.top'
        assert f.status == FaceStatus.ACTIVE
        assert f.created_by == 'extrude_0'
        assert f.alias is None

    def test_provenance_defaults_to_created_by(self):
        f = _mk('extrude_0.top')
        assert f.provenance == ['extrude_0']

    def test_provenance_explicit_overrides_default(self):
        f = NamedFace(
            identifier='extrude_0.top',
            status=FaceStatus.REMOVED,
            created_by='extrude_0',
            provenance=['extrude_0', 'cut_extrude_3'],
        )
        assert f.provenance == ['extrude_0', 'cut_extrude_3']

    def test_display_name_falls_back_to_identifier(self):
        f = _mk('extrude_0.top')
        assert f.display_name == 'extrude_0.top'

    def test_display_name_uses_alias_when_set(self):
        f = _mk('extrude_0.top')
        f.alias = 'mounting_face'
        assert f.display_name == 'mounting_face'

    def test_repr_includes_identifier_and_status(self):
        f = _mk('extrude_0.top')
        r = repr(f)
        assert 'extrude_0.top' in r
        assert 'active' in r

    def test_repr_includes_alias_when_set(self):
        f = _mk('extrude_0.top')
        f.alias = 'mounting'
        r = repr(f)
        assert 'mounting' in r


# ── FaceRegistry: basic add / lookup ──────────────────────────────────────────

class TestFaceRegistryBasics:

    def test_empty_registry(self):
        reg = FaceRegistry()
        assert len(reg) == 0
        assert reg.active_faces() == []
        assert reg.all_faces() == []
        assert reg.aliases() == {}

    def test_add_returns_the_face(self):
        reg = FaceRegistry()
        f = _mk('extrude_0.top')
        returned = reg.add(f)
        assert returned is f

    def test_add_sets_registry_backref(self):
        reg = FaceRegistry()
        f = _mk('extrude_0.top')
        assert f._registry is None
        reg.add(f)
        assert f._registry is reg

    def test_add_appears_in_active_faces(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        active = reg.active_faces()
        assert len(active) == 1
        assert active[0].identifier == 'extrude_0.top'

    def test_add_duplicate_identifier_raises(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        with pytest.raises(ValueError, match='already exists'):
            reg.add(_mk('extrude_0.top'))

    def test_get_returns_face_regardless_of_status(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top', status=FaceStatus.REMOVED))
        # Should NOT raise — get is status-agnostic
        f = reg.get('extrude_0.top')
        assert f.status == FaceStatus.REMOVED

    def test_get_missing_raises_key_error(self):
        reg = FaceRegistry()
        with pytest.raises(KeyError):
            reg.get('nonexistent')

    def test_get_active_returns_active_face(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        f = reg.get_active('extrude_0.top')
        assert f.status == FaceStatus.ACTIVE

    def test_get_active_raises_when_inactive(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        with pytest.raises(FaceNotActiveError) as exc:
            reg.get_active('extrude_0.top')
        # Diagnostic should name the offending feature
        assert 'cut_extrude_1' in str(exc.value)
        assert 'REMOVED' in str(exc.value)

    def test_contains_via_in_operator(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        assert 'extrude_0.top' in reg
        assert 'nonexistent' not in reg

    def test_has_works_for_identifier_and_alias(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')
        assert reg.has('extrude_0.top') is True
        assert reg.has('mounting') is True
        assert reg.has('nonexistent') is False


# ── Status transitions ────────────────────────────────────────────────────────

class TestStatusTransitions:

    def test_transition_changes_status(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        assert reg.get('extrude_0.top').status == FaceStatus.REMOVED

    def test_transition_appends_to_provenance(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        assert reg.get('extrude_0.top').provenance == ['extrude_0', 'cut_extrude_1']

    def test_transition_missing_identifier_raises(self):
        reg = FaceRegistry()
        with pytest.raises(KeyError):
            reg.transition('nonexistent', FaceStatus.REMOVED, 'cut_extrude_1')

    def test_active_faces_excludes_transitioned_faces(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.add(_mk('extrude_0.bottom'))
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        active = reg.active_faces()
        assert len(active) == 1
        assert active[0].identifier == 'extrude_0.bottom'

    def test_all_faces_includes_inactive(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        assert len(reg.all_faces()) == 1


# ── Aliases ───────────────────────────────────────────────────────────────────

class TestAliases:

    def test_set_alias_updates_face_and_index(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')
        assert reg.get('extrude_0.top').alias == 'mounting'
        assert reg.aliases() == {'mounting': 'extrude_0.top'}

    def test_set_alias_to_missing_identifier_raises(self):
        reg = FaceRegistry()
        with pytest.raises(KeyError):
            reg.set_alias('nonexistent', 'foo')

    def test_set_alias_with_invalid_alias_raises(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        with pytest.raises(InvalidAliasError):
            reg.set_alias('extrude_0.top', '1bad')   # leading digit

    def test_set_alias_with_reserved_pattern_raises(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        with pytest.raises(ReservedAliasError):
            reg.set_alias('extrude_0.top', 'extrude_5.top')

    def test_set_alias_collision_raises(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.add(_mk('extrude_0.bottom'))
        reg.set_alias('extrude_0.top', 'mounting')
        with pytest.raises(AliasInUseError):
            reg.set_alias('extrude_0.bottom', 'mounting')

    def test_set_alias_change_clears_old_alias(self):
        """Renaming a face from alias A to alias B should drop A from
        the reverse index."""
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'first_name')
        reg.set_alias('extrude_0.top', 'second_name')
        assert reg.aliases() == {'second_name': 'extrude_0.top'}
        assert reg.by_alias('first_name') is None

    def test_set_alias_idempotent_on_same_face(self):
        """Setting the same alias twice on the same face is fine."""
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')
        reg.set_alias('extrude_0.top', 'mounting')
        assert reg.aliases() == {'mounting': 'extrude_0.top'}

    def test_clear_alias_via_alias(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')
        reg.clear_alias('mounting')
        assert reg.get('extrude_0.top').alias is None
        assert reg.aliases() == {}

    def test_clear_alias_via_identifier(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')
        reg.clear_alias('extrude_0.top')
        assert reg.get('extrude_0.top').alias is None

    def test_clear_alias_on_face_with_no_alias_is_noop(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        # Should NOT raise — clearing a face that has no alias.
        reg.clear_alias('extrude_0.top')

    def test_clear_alias_missing_raises(self):
        reg = FaceRegistry()
        with pytest.raises(KeyError):
            reg.clear_alias('nonexistent')

    def test_face_rename_shortcut(self):
        reg = FaceRegistry()
        f = reg.add(_mk('extrude_0.top'))
        f.rename('mounting')
        assert f.alias == 'mounting'
        assert reg.by_alias('mounting') is f

    def test_rename_on_unregistered_face_raises(self):
        f = _mk('extrude_0.top')
        with pytest.raises(RuntimeError, match='not attached to a FaceRegistry'):
            f.rename('mounting')

    def test_pre_set_alias_on_construction_is_indexed(self):
        """Constructing a NamedFace with alias= preset, then adding to
        the registry, should validate and index the alias."""
        reg = FaceRegistry()
        f = NamedFace(
            identifier='extrude_0.top',
            status=FaceStatus.ACTIVE,
            created_by='extrude_0',
            alias='mounting',
        )
        reg.add(f)
        assert reg.by_alias('mounting') is f

    def test_pre_set_invalid_alias_on_construction_raises(self):
        """A bad alias at construction time should fail loudly when added."""
        reg = FaceRegistry()
        f = NamedFace(
            identifier='extrude_0.top',
            status=FaceStatus.ACTIVE,
            created_by='extrude_0',
            alias='1bad_alias',
        )
        with pytest.raises(InvalidAliasError):
            reg.add(f)


# ── Relationship lookups: children / descendants / ancestors ──────────────────

class TestDiagnostics:

    def test_removed_diagnostic_names_feature(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        with pytest.raises(FaceNotActiveError) as exc:
            reg.get_active('extrude_0.top')
        assert 'REMOVED' in str(exc.value)
        assert 'cut_extrude_1' in str(exc.value)

    def test_interior_diagnostic(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.transition('extrude_0.top', FaceStatus.INTERIOR, 'boolean_union_2')
        with pytest.raises(FaceNotActiveError) as exc:
            reg.get_active('extrude_0.top')
        assert 'INTERIOR' in str(exc.value)
        assert 'boolean_union_2' in str(exc.value)

    def test_diagnostic_uses_alias_when_available(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        with pytest.raises(FaceNotActiveError) as exc:
            reg.get_active('extrude_0.top')
        # Should mention 'mounting' (the display name), not just the raw identifier.
        assert 'mounting' in str(exc.value)


# ── Deep copy (for snapshot-based undo in Commit 2) ───────────────────────────

class TestDeepCopy:
    """Phase D1 Commit 2 will fold the FaceRegistry into Part's undo
    snapshot machinery. Make sure deep-copy works correctly — fields
    are independent, back-refs are restored to point at the new
    registry, not the old one."""

    def test_deepcopy_produces_independent_registry(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')

        reg2 = copy.deepcopy(reg)

        # Mutating reg should not affect reg2
        reg.transition('extrude_0.top', FaceStatus.REMOVED, 'cut_extrude_1')
        assert reg.get('extrude_0.top').status == FaceStatus.REMOVED
        assert reg2.get('extrude_0.top').status == FaceStatus.ACTIVE

    def test_deepcopy_preserves_aliases(self):
        reg = FaceRegistry()
        reg.add(_mk('extrude_0.top'))
        reg.set_alias('extrude_0.top', 'mounting')

        reg2 = copy.deepcopy(reg)

        assert reg2.aliases() == {'mounting': 'extrude_0.top'}
        assert reg2.by_alias('mounting').identifier == 'extrude_0.top'

    def test_deepcopy_face_backref_points_to_new_registry(self):
        reg = FaceRegistry()
        f = reg.add(_mk('extrude_0.top'))

        reg2 = copy.deepcopy(reg)
        f2 = reg2.get('extrude_0.top')

        # The face in reg2 should have _registry pointing to reg2,
        # not to reg.
        assert f2._registry is reg2
        assert f._registry is reg


# ── Per-face colour (STEP CAF presentation) ──────────────────────────────────


class TestNamedFaceColor:

    def test_a_new_face_carries_no_colour(self):
        assert _mk('extrude_0.top').color is None

    def test_set_color_on_a_standalone_face(self):
        face = _mk('extrude_0.top')
        face.set_color((1.0, 0.0, 0.0))
        assert face.color == (1.0, 0.0, 0.0)

    def test_set_color_accepts_hex_and_clears(self):
        face = _mk('extrude_0.top')
        face.set_color('#00ff00')
        assert face.color == (0.0, 1.0, 0.0)
        face.set_color(None)
        assert face.color is None

    def test_set_color_rejects_out_of_range(self):
        face = _mk('extrude_0.top')
        with pytest.raises(ValueError, match='channel'):
            face.set_color((1.5, 0.0, 0.0))

    def test_registry_owns_the_colour(self):
        reg = FaceRegistry()
        face = reg.add(_mk('extrude_0.top'))
        face.set_color((0.2, 0.4, 0.8))
        assert reg.colors() == {'extrude_0.top': (0.2, 0.4, 0.8)}
        assert reg.get('extrude_0.top').color == (0.2, 0.4, 0.8)

    def test_colour_does_not_change_identity(self):
        a = _mk('extrude_0.top')
        b = _mk('extrude_0.top')
        a.set_color((1.0, 0.0, 0.0))
        assert a == b
        assert hash(a) == hash(b)

