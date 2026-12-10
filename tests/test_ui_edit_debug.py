"""
DeCAD-style prefix report — cloud tier, no Qt.

``kenforma.ui.edit_debug`` decides which feature first diverged after
an edit, and whether the change is silent (hash moved, AABB did not).
The window only shows the sentence. These tests are the claim.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.ui.edit_debug import (
    FeaturePrefix,
    TreeSnapshot,
    MARK_BOTH,
    MARK_FAILED,
    MARK_FIRST_DIVERGENCE,
    MARK_SILENT_INTERIOR,
    chart_rows,
    compare_rebuild,
    diff_trees,
    failed_feature_name,
    failed_notice,
    feature_frame_si,
    jump_target,
    known_feature_names,
    notice,
    report_rebuild,
    row_marks,
    snapshot_tree,
    with_failed_mark,
)
from kenforma.units import UnitSystem, degree, mm


def _part(name: str = 'p') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _slab(depth: float = 10.0, *, side: float = 20.0, name: str = 'Body'):
    part = _part()

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (side * mm, 0 * mm),
                     (side * mm, side * mm), (0 * mm, side * mm)],
                    name='p')
        return sk

    part.extrude(outline, depth=depth * mm, name=name)
    return part


def _slab_with_hole(radius: float = 3.0, *, depth: float = 10.0):
    part = _slab(depth)

    @part.sketch(part.XY_plane, name='hole')
    def hole(sk):
        sk.circle(sk.point(10 * mm, 10 * mm, name='c'),
                  radius * mm, name='hc')
        return sk

    part.cut_extrude(hole, depth=depth * mm, name='Hole')
    return part


def _row(name, kind, index, *,
         digest='h', bbox=0.0, prefix=0.0, suppressed=False):
    return FeaturePrefix(
        name=name, kind=kind, index=index, hash=digest,
        bbox_volume_m3=bbox, prefix_volume_m3=prefix,
        suppressed=suppressed,
    )


def _snap(*rows, part_hash='p', part_volume=0.0):
    return TreeSnapshot(
        features=tuple(rows),
        part_hash=part_hash,
        part_volume_m3=part_volume,
    )


class TestSnapshotWalksTheTree:

    def test_none_is_not_an_error(self):
        assert snapshot_tree(None) is None

    def test_empty_part_has_zero_volume(self):
        snap = snapshot_tree(_part())
        assert snap.features == ()
        assert snap.part_volume_m3 == 0.0

    def test_a_slab_has_one_body_and_a_sketch(self):
        snap = snapshot_tree(_slab(10.0, side=20.0))
        names = [row.name for row in snap.features]
        assert names == ['outline', 'Body']
        body = snap.features[1]
        assert body.kind == 'extrude'
        # 20 × 20 × 10 mm = 4e-6 m³
        assert body.prefix_volume_m3 == pytest.approx(4.0e-6)
        assert snap.part_volume_m3 == body.prefix_volume_m3

    def test_a_deeper_slab_has_a_larger_prefix_volume(self):
        shallow = snapshot_tree(_slab(10.0))
        deep = snapshot_tree(_slab(20.0))
        assert deep.features[-1].prefix_volume_m3 > \
            shallow.features[-1].prefix_volume_m3

    def test_a_cut_does_not_shrink_the_prefix_aabb(self):
        """The bbox approximation DeCAD would have replaced with a
        boolean: subtractive features do not reduce ``bbox_si``."""
        solid = snapshot_tree(_slab())
        holed = snapshot_tree(_slab_with_hole())
        assert holed.features[-1].prefix_volume_m3 == \
            solid.features[-1].prefix_volume_m3
        assert holed.part_hash != solid.part_hash


class TestDiffFindsTheFirstDivergence:

    def test_identical_snapshots_are_quiet(self):
        snap = snapshot_tree(_slab())
        report = diff_trees(snap, snap)
        assert report.first_divergence is None
        assert notice(report) is None

    def test_a_deeper_extrude_diverges_at_the_body(self):
        report = diff_trees(snapshot_tree(_slab(10.0)),
                            snapshot_tree(_slab(20.0)))
        first = report.first_divergence
        assert first is not None
        assert first.name == 'Body'
        assert first.status == 'changed'
        assert first.bbox_changed
        assert first.hash_changed
        assert not first.silent_interior

    def test_a_wider_hole_is_a_silent_interior_change(self):
        """The DeCAD case: the solid still rebuilds, the AABB is the
        same, and the hash is the only thing that moved."""
        report = diff_trees(snapshot_tree(_slab_with_hole(3.0)),
                            snapshot_tree(_slab_with_hole(6.0)))
        hole = next(d for d in report.deltas if d.name == 'Hole')
        assert hole.hash_changed
        assert not hole.bbox_changed
        assert hole.silent_interior
        # The sketch is earlier in the tree and also silent (same AABB,
        # new radius). First divergence lands there; Hole is the cut.
        assert report.first_silent_interior is not None
        assert report.first_silent_interior.silent_interior
        text = notice(report)
        assert 'silent interior' in text
        assert report.first_divergence.name in ('hole', 'Hole')

    def test_an_added_feature_is_the_divergence(self):
        report = diff_trees(snapshot_tree(_slab()),
                            snapshot_tree(_slab_with_hole()))
        assert report.first_divergence.status == 'added'
        assert report.first_divergence.name == 'hole' \
            or report.first_divergence.name == 'Hole'
        # The sketch is registered before the cut.
        names = [d.name for d in report.deltas if d.status == 'added']
        assert 'Hole' in names

    def test_a_removed_feature_is_reported_when_nothing_else_moved(self):
        before = _snap(_row('A', 'extrude', 0, digest='1', prefix=1.0))
        after = _snap()
        report = diff_trees(before, after)
        assert report.first_divergence.status == 'removed'
        assert report.first_divergence.name == 'A'
        assert 'removed' in notice(report)

    def test_increasing_marks_a_growing_volume_delta(self):
        before = _snap(
            _row('A', 'extrude', 0, digest='a1', prefix=1.0),
            _row('B', 'extrude', 1, digest='b1', prefix=1.0),
        )
        after = _snap(
            _row('A', 'extrude', 0, digest='a2', prefix=2.0),
            _row('B', 'extrude', 1, digest='b2', prefix=5.0),
        )
        report = diff_trees(before, after)
        by_name = {d.name: d for d in report.deltas}
        assert by_name['A'].increasing
        assert by_name['B'].increasing
        assert by_name['B'].volume_delta_m3 == 4.0

    def test_chart_rows_keep_unchanged_features_for_the_tree(self):
        before = _snap(
            _row('A', 'sketch', 0, digest='a'),
            _row('B', 'extrude', 1, digest='b1', prefix=1.0),
        )
        after = _snap(
            _row('A', 'sketch', 0, digest='a'),
            _row('B', 'extrude', 1, digest='b2', prefix=2.0),
        )
        rows = list(chart_rows(diff_trees(before, after)))
        assert [r.name for r in rows] == ['A', 'B']
        assert rows[0].status == 'unchanged'
        assert rows[1].status == 'changed'


class TestCompareRebuildIsWhatTheWindowCalls:

    def test_first_run_is_quiet_and_remembers(self):
        message, snap = compare_rebuild(None, _slab())
        assert message is None
        assert snap is not None
        assert len(snap.features) == 2

    def test_a_second_identical_run_is_quiet(self):
        _, previous = compare_rebuild(None, _slab(10.0))
        message, _ = compare_rebuild(previous, _slab(10.0))
        assert message is None

    def test_an_edit_returns_the_sentence_and_the_new_snapshot(self):
        _, previous = compare_rebuild(None, _slab(10.0))
        message, after = compare_rebuild(previous, _slab(20.0))
        assert message is not None
        assert 'Body' in message
        assert 'diverged' in message
        assert after.part_volume_m3 > previous.part_volume_m3

    def test_a_missing_part_clears_the_memory(self):
        _, previous = compare_rebuild(None, _slab())
        message, after = compare_rebuild(previous, None)
        assert message is None
        assert after is None

    def test_notice_none_on_no_report(self):
        assert notice(None) is None

    def test_report_rebuild_matches_compare_rebuild(self):
        """The window now takes the report; the sentence must not drift."""
        _, previous = compare_rebuild(None, _slab(10.0))
        message, after = compare_rebuild(previous, _slab(20.0))
        report, after_again = report_rebuild(previous, _slab(20.0))
        assert notice(report) == message
        assert after_again.part_volume_m3 == after.part_volume_m3


class TestRowMarksAreWhatTheTreePaints:

    def test_a_quiet_report_has_no_marks(self):
        snap = snapshot_tree(_slab())
        assert row_marks(diff_trees(snap, snap)) == {}
        assert row_marks(None) == {}
        assert jump_target(None) is None

    def test_a_deeper_extrude_marks_the_body(self):
        report = diff_trees(snapshot_tree(_slab(10.0)),
                            snapshot_tree(_slab(20.0)))
        assert row_marks(report) == {'Body': MARK_FIRST_DIVERGENCE}
        assert jump_target(report) == 'Body'

    def test_a_wider_hole_marks_the_first_silent_row(self):
        report = diff_trees(snapshot_tree(_slab_with_hole(3.0)),
                            snapshot_tree(_slab_with_hole(6.0)))
        marks = row_marks(report)
        first = report.first_divergence
        silent = report.first_silent_interior
        assert first is not None and silent is not None
        if first.name == silent.name:
            assert marks[first.name] == MARK_BOTH
        else:
            assert marks[first.name] == MARK_FIRST_DIVERGENCE
            assert marks[silent.name] == MARK_SILENT_INTERIOR
        assert jump_target(report) == first.name

    def test_added_and_later_silent_are_two_marks(self):
        before = _snap(
            _row('Keep', 'extrude', 0, digest='k', prefix=1.0),
            _row('Hole', 'cut', 1, digest='h1', prefix=1.0),
        )
        after = _snap(
            _row('Keep', 'extrude', 0, digest='k', prefix=1.0),
            _row('NewSketch', 'sketch', 1, digest='n', prefix=1.0),
            _row('Hole', 'cut', 2, digest='h2', prefix=1.0),
        )
        report = diff_trees(before, after)
        assert row_marks(report) == {
            'NewSketch': MARK_FIRST_DIVERGENCE,
            'Hole': MARK_SILENT_INTERIOR,
        }
        assert jump_target(report) == 'NewSketch'

    def test_a_removal_has_no_after_tree_row_to_mark(self):
        before = _snap(_row('A', 'extrude', 0, digest='1', prefix=1.0))
        after = _snap()
        report = diff_trees(before, after)
        assert row_marks(report) == {}
        assert jump_target(report) is None


class TestFailedFeatureIsTheSymptom:

    def test_a_quoted_feature_build_error_is_the_name(self):
        assert failed_feature_name(
            ["Execution error: 'Hole': fillet radius too large"],
            names=('outline', 'Body', 'Hole'),
        ) == 'Hole'

    def test_a_traceback_path_is_not_a_feature(self):
        tb = (
            'Traceback (most recent call last):\n'
            '  File "/tmp/part.kenforma", line 12, in <module>\n'
            "FeatureBuildError: 'Cut1': the seed is missing\n"
        )
        assert failed_feature_name(
            ['Execution error: the seed is missing'],
            tb,
            names=('Boss1', 'Cut1'),
        ) == 'Cut1'

    def test_unknown_quoted_names_are_ignored(self):
        assert failed_feature_name(
            ["Execution error: 'mm' is not defined"],
            names=('Body', 'Hole'),
        ) is None

    def test_a_quoted_name_is_the_failed_feature(self):
        """A FeatureBuildError quote wins over an earlier mention."""
        assert failed_feature_name(
            ["Hole referenced Body; 'Hole': cut failed"],
            names=('Body', 'Hole'),
        ) == 'Hole'

    def test_tree_order_wins_when_two_names_are_quoted(self):
        """The first red feature is the symptom, not the last mention."""
        assert failed_feature_name(
            ["'Hole' after 'Body': both named"],
            names=('Body', 'Hole'),
        ) == 'Body'

    def test_empty_errors_are_none(self):
        assert failed_feature_name([], names=('Body',)) is None
        assert failed_feature_name(None) is None

    def test_known_names_come_from_the_part_and_the_snapshot(self):
        part = _slab()
        snap = snapshot_tree(part)
        assert known_feature_names(part) == ('outline', 'Body')
        assert known_feature_names(None, snap) == ('outline', 'Body')
        assert known_feature_names(None, None) == ()

    def test_the_notice_names_the_silent_interior_cause(self):
        report = diff_trees(snapshot_tree(_slab_with_hole(3.0)),
                            snapshot_tree(_slab_with_hole(6.0)))
        silent = report.first_silent_interior
        assert silent is not None
        text = failed_notice('Body', report)
        assert text.startswith('Run failed at Body')
        if silent.name != 'Body':
            assert f'first silent interior at {silent.name}' in text

    def test_the_notice_is_quiet_without_a_name(self):
        assert failed_notice(None) is None
        assert failed_notice('') is None

    def test_failed_mark_overlays_the_prefix_report(self):
        marks = {'Hole': MARK_SILENT_INTERIOR, 'Body': MARK_FIRST_DIVERGENCE}
        assert with_failed_mark(marks, 'Hole') == {
            'Hole': f'{MARK_FAILED}+{MARK_SILENT_INTERIOR}',
            'Body': MARK_FIRST_DIVERGENCE,
        }
        assert with_failed_mark({}, 'Hole') == {'Hole': MARK_FAILED}
        assert with_failed_mark(None, None) == {}

    def test_a_feature_has_a_frame_box(self):
        part = _slab(10.0, side=20.0)
        box = feature_frame_si(part, 'Body')
        assert box is not None
        lo, hi = box
        assert hi[0] - lo[0] == pytest.approx(0.020)
        assert feature_frame_si(part, 'no-such') is None
        assert feature_frame_si(None, 'Body') is None
        # A cut still has a volume to look at (include_subtractive).
        holed = _slab_with_hole()
        cut = feature_frame_si(holed, 'Hole')
        assert cut is not None
        assert cut[1][0] > cut[0][0]
