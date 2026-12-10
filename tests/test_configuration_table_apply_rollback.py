"""
tests/test_configuration_table_apply_rollback.py
================================================
Late-application failure of the standalone configuration-table
transaction.

``_install_configuration_rows`` commits rows and the active name,
then ``apply_configuration`` writes factory + overrides onto the
live tree and rebuilds the face registry. Existing tests pin early
validation refusal and a successful one-step undo. This file injects
a one-shot exception from ``_rebuild_face_registry`` *after* a real
target parameter has already changed, and asserts the undo-group
restores the table and the geometry together.

The injected fault disarms before it raises so rollback / rebuild
can restore. Scope is standalone Part, not assembly coordination
or source-run fallback. No OCC, no Qt, no CSV files.

Production configuration modules are not edited.
"""

from __future__ import annotations

from contextlib import contextmanager, nullcontext

import pytest

from kenforma.part import Material, Part
from kenforma.part.configuration import (
    CONFIGURATION_TABLE_VERSION,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.units import UnitSystem, degree, mm


# Independently known millimetre / SI values. Not snapshots of opaque
# part state: each assertion below compares against these constants.
SIDE_MM = 10.0
OLD_DEPTH_MM = 10.0
WIDE_DEPTH_MM = 20.0
NEW_DEPTH_MM = 4.0
SIDE_SI = 0.010
OLD_DEPTH_SI = 0.010
WIDE_DEPTH_SI = 0.020
NEW_DEPTH_SI = 0.004

OLD_ACTIVE = DEFAULT_CONFIGURATION_NAME
NEW_ACTIVE = 'Thin'
WIDE_NAME = 'Wide'
SEED_LABEL = 'seed configuration'
APPLY_TABLE_LABEL = 'apply configuration table'
APPLY_DESIGN_LABEL = 'apply design table'

# Analytic AABB of a SIDE_MM × SIDE_MM XY square extruded OLD / NEW
# millimetres along +Z. Subtractive Hole does not shrink bbox_si.
OLD_BBOX = ((0.0, 0.0, 0.0), (SIDE_SI, SIDE_SI, OLD_DEPTH_SI))
NEW_BBOX = ((0.0, 0.0, 0.0), (SIDE_SI, SIDE_SI, NEW_DEPTH_SI))

LATE_APPLY_FAULT = 'late configuration-table apply failure'


class LateApplyFault(RuntimeError):
    """One-shot injected failure after live parameters have changed."""


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, size=SIDE_MM, depth=OLD_DEPTH_MM, name='Pad', hole=False):
    zero = 0.0 * mm
    side = size * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    pad = part.extrude(profile, depth=depth * mm, name=name)
    hole_feat = None
    if hole:
        r = 2.0 * mm

        @part.sketch(part.XY_plane, name=f'{name}_hole')
        def hole_profile(sk, r=r):
            o = sk.point(5.0 * mm, 5.0 * mm, name='O')
            sk.circle(o, radius=r, name='C')
            return sk

        hole_feat = part.cut_extrude(
            hole_profile, depth=depth * mm, name='Hole')
    return pad, hole_feat


def _standalone_part_with_wide_row():
    """Default + Wide, live Default, independently known depths.

    Wide is an alternate row that a wholesale table replace drops,
    and that a design-table apply (keep_unlisted) keeps.
    """
    part = _part()
    _box(part, depth=OLD_DEPTH_MM, hole=True)
    part.add_configuration(WIDE_NAME)
    part.set_override(WIDE_NAME, 'Pad', 'depth', WIDE_DEPTH_MM * mm)
    return part


def _thin_configuration_table():
    return {
        'version': CONFIGURATION_TABLE_VERSION,
        'active': NEW_ACTIVE,
        'rows': [
            {
                'name': DEFAULT_CONFIGURATION_NAME,
                'params': {},
                'suppress': {},
            },
            {
                'name': NEW_ACTIVE,
                'params': {'Pad': {'depth': NEW_DEPTH_MM * mm}},
                'suppress': {'Hole': True},
            },
        ],
    }


def _thin_design_grid():
    return [
        ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
        [DEFAULT_CONFIGURATION_NAME, OLD_DEPTH_MM * mm, 'U'],
        [NEW_ACTIVE, NEW_DEPTH_MM * mm, 'S'],
    ]


def _clear_history(part):
    part._undo_stack.clear()
    part._undo_labels.clear()
    part._redo_stack.clear()
    part._redo_labels.clear()


def _seed_redo_branch(part):
    """Leave a labelled redo entry that a rejected apply must not clear."""
    _clear_history(part)
    with part.undo_group(SEED_LABEL):
        part.add_configuration('Scratch')
    assert part.configurations == (
        DEFAULT_CONFIGURATION_NAME, WIDE_NAME, 'Scratch')
    assert part.undo() is True
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, WIDE_NAME)
    assert part.redo_history == (SEED_LABEL,)
    assert part.can_redo is True
    return part.undo_history, part.redo_history


def _assert_bbox(part, expected):
    lo, hi = part.bbox_si()
    exp_lo, exp_hi = expected
    assert lo == pytest.approx(exp_lo)
    assert hi == pytest.approx(exp_hi)


def assert_old_state(part):
    """Live Default + Wide row; factory pad depth; Hole unsuppressed."""
    assert part.active_configuration == OLD_ACTIVE
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, WIDE_NAME)
    assert part.get_feature('Pad').params['depth_si'] == pytest.approx(
        OLD_DEPTH_SI)
    assert part.get_feature('Hole').suppressed is False
    assert part.resolved_param(
        'Pad', 'depth', config=DEFAULT_CONFIGURATION_NAME
    ) == pytest.approx(OLD_DEPTH_SI)
    assert part.resolved_param(
        'Pad', 'depth', config=WIDE_NAME
    ) == pytest.approx(WIDE_DEPTH_SI)
    assert part.resolved_suppressed(
        'Hole', config=DEFAULT_CONFIGURATION_NAME) is False
    assert part.resolved_suppressed('Hole', config=WIDE_NAME) is False
    wide = part.configuration_overrides(WIDE_NAME)
    assert list(wide['params'].values())[0]['depth_si'] == pytest.approx(
        WIDE_DEPTH_SI)
    assert wide['suppress'] == {}
    default = part.configuration_overrides(DEFAULT_CONFIGURATION_NAME)
    assert default == {'params': {}, 'suppress': {}}
    assert part._applying_configuration is False
    _assert_bbox(part, OLD_BBOX)


def assert_new_state(part, *, keep_unlisted: bool):
    """Thin is active; live pad is 4 mm; Hole suppressed."""
    assert part.active_configuration == NEW_ACTIVE
    if keep_unlisted:
        assert part.configurations == (
            DEFAULT_CONFIGURATION_NAME, WIDE_NAME, NEW_ACTIVE)
        assert part.resolved_param(
            'Pad', 'depth', config=WIDE_NAME
        ) == pytest.approx(WIDE_DEPTH_SI)
    else:
        assert part.configurations == (
            DEFAULT_CONFIGURATION_NAME, NEW_ACTIVE)
    assert part.get_feature('Pad').params['depth_si'] == pytest.approx(
        NEW_DEPTH_SI)
    assert part.get_feature('Hole').suppressed is True
    assert part.resolved_param(
        'Pad', 'depth', config=NEW_ACTIVE
    ) == pytest.approx(NEW_DEPTH_SI)
    assert part.resolved_param(
        'Pad', 'depth', config=DEFAULT_CONFIGURATION_NAME
    ) == pytest.approx(OLD_DEPTH_SI)
    assert part.resolved_suppressed('Hole', config=NEW_ACTIVE) is True
    assert part.resolved_suppressed(
        'Hole', config=DEFAULT_CONFIGURATION_NAME) is False
    assert part._applying_configuration is False
    _assert_bbox(part, NEW_BBOX)


class OneShotLateRebuildFault:
    """Raise once from ``_rebuild_face_registry`` after live params moved.

    Disarms before raising so a subsequent rollback rebuild is not
    itself blocked by the injected fault.
    """

    def __init__(
        self,
        part,
        *,
        expected_depth_si,
        expected_hole_suppressed,
        expected_active,
        old_depth_si,
    ):
        self.part = part
        self.expected_depth_si = expected_depth_si
        self.expected_hole_suppressed = expected_hole_suppressed
        self.expected_active = expected_active
        self.old_depth_si = old_depth_si
        self.original = part._rebuild_face_registry
        self.armed = True
        self.fired = 0
        self.observed_depth_si = None
        self.exception = LateApplyFault(LATE_APPLY_FAULT)

    def install(self):
        self.part._rebuild_face_registry = self

    def remove(self):
        self.part._rebuild_face_registry = self.original

    def __call__(self, *args, **kwargs):
        if self.armed:
            depth = self.part.get_feature('Pad').params['depth_si']
            assert depth == pytest.approx(self.expected_depth_si)
            assert depth != pytest.approx(self.old_depth_si)
            assert (
                self.part.get_feature('Hole').suppressed
                is self.expected_hole_suppressed
            )
            assert self.part.active_configuration == self.expected_active
            self.observed_depth_si = depth
            self.fired += 1
            self.armed = False
            raise self.exception
        return self.original(*args, **kwargs)


@contextmanager
def late_rebuild_fault(part):
    fault = OneShotLateRebuildFault(
        part,
        expected_depth_si=NEW_DEPTH_SI,
        expected_hole_suppressed=True,
        expected_active=NEW_ACTIVE,
        old_depth_si=OLD_DEPTH_SI,
    )
    fault.install()
    try:
        yield fault
    finally:
        fault.remove()


def _assert_rejected_late_apply(part, apply):
    undo_before, redo_before = _seed_redo_branch(part)
    assert_old_state(part)
    with late_rebuild_fault(part) as fault:
        with pytest.raises(LateApplyFault) as caught:
            apply(part)
        assert caught.value is fault.exception
        assert str(caught.value) == LATE_APPLY_FAULT
        assert fault.fired == 1
        assert fault.observed_depth_si == pytest.approx(NEW_DEPTH_SI)
        assert fault.armed is False
        assert_old_state(part)
        assert part.undo_history == undo_before
        assert part.redo_history == redo_before
        assert part.can_redo is True
        assert APPLY_TABLE_LABEL not in part.undo_history
        assert APPLY_DESIGN_LABEL not in part.undo_history
    assert_old_state(part)
    return undo_before, redo_before


def _assert_success_undo_redo(part, apply, *, keep_unlisted, commit_label):
    apply(part)
    assert_new_state(part, keep_unlisted=keep_unlisted)
    assert part.undo_history[-1] == commit_label
    assert part.can_redo is False
    assert part.redo_history == ()
    assert part.undo() is True
    assert_old_state(part)
    assert part.redo_history[-1] == commit_label
    assert part.redo() is True
    assert_new_state(part, keep_unlisted=keep_unlisted)


class TestApplyConfigurationTableLateFailure:
    def test_late_rebuild_fault_restores_table_live_params_flag_and_bbox(self):
        part = _standalone_part_with_wide_row()
        payload = _thin_configuration_table()
        _assert_rejected_late_apply(
            part, lambda p: p.apply_configuration_table(payload))

    def test_rejected_apply_then_success_undo_redo_round_trip(self):
        part = _standalone_part_with_wide_row()
        payload = _thin_configuration_table()

        def apply(p):
            return p.apply_configuration_table(payload)

        _assert_rejected_late_apply(part, apply)
        _assert_success_undo_redo(
            part, apply, keep_unlisted=False, commit_label=APPLY_TABLE_LABEL,
        )


class TestDesignTableLateFailure:
    def test_late_rebuild_fault_restores_table_live_params_flag_and_bbox(self):
        part = _standalone_part_with_wide_row()
        grid = _thin_design_grid()
        _assert_rejected_late_apply(
            part, lambda p: p.design_table(grid, active=NEW_ACTIVE))

    def test_rejected_apply_then_success_undo_redo_round_trip(self):
        part = _standalone_part_with_wide_row()
        grid = _thin_design_grid()

        def apply(p):
            return p.design_table(grid, active=NEW_ACTIVE)

        _assert_rejected_late_apply(part, apply)
        _assert_success_undo_redo(
            part, apply, keep_unlisted=True, commit_label=APPLY_DESIGN_LABEL,
        )


class TestUndoGroupMutationSensitivity:
    def test_bypassing_installer_undo_group_leaves_mutated_live_state(
            self, monkeypatch):
        """Without the installer's undo_group, a late fault leaks.

        Production wraps ``_apply`` in ``undo_group``. Replacing that
        wrap with a no-op leaves the already-written live parameters
        in place when ``_rebuild_face_registry`` raises. The
        restoration tests above fail under this same bypass; this
        case records the leaked new values directly.
        """
        part = _standalone_part_with_wide_row()
        _seed_redo_branch(part)
        assert_old_state(part)
        monkeypatch.setattr(
            Part, 'undo_group', lambda self, label: nullcontext())
        payload = _thin_configuration_table()
        with late_rebuild_fault(part) as fault:
            with pytest.raises(LateApplyFault) as caught:
                part.apply_configuration_table(payload)
            assert caught.value is fault.exception
            assert fault.fired == 1
            assert part.active_configuration == NEW_ACTIVE
            assert part.configurations == (
                DEFAULT_CONFIGURATION_NAME, NEW_ACTIVE)
            assert part.get_feature('Pad').params['depth_si'] == pytest.approx(
                NEW_DEPTH_SI)
            assert part.get_feature('Hole').suppressed is True
            _assert_bbox(part, NEW_BBOX)
            assert part._applying_configuration is False
