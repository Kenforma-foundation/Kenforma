"""Background associative rebuild: report, scheduler, export notice.

Plain tier. The display test and the occ projection test are marked
and stay out of ``not occ and not display``.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.drawing import Drawing, PartRef, Sheet
from kenforma.drawing._abc import Annotation
from kenforma.drawing.backend._backend_base import AnchorUnresolved
from kenforma.drawing.backend.pdf import REBUILD_DRAFT_NOTICE
from kenforma.drawing.rebuild_report import (
    CANCELLED_STATUS,
    NOTHING_CHANGED,
    NO_REPORT_YET,
    STALE_REPORT_MESSAGE,
    UPDATING_HEADER,
    AnnotationIdentity,
    AddedAnnotation,
    BrokenAnnotation,
    BrokenView,
    ChangedAnnotation,
    ChangedView,
    ReboundAnnotation,
    RebuildReport,
    RebuildScheduler,
    RebuildSession,
    StaleRebuildReport,
    format_rebuild_report,
    preview_diff,
)
from kenforma.drawing.view.orthographic import (
    UnboundFaceError,
    UnknownEndpointError,
)
from kenforma.ui.drawing_buckets import (
    drawing_palette_titles,
    merged_strip_verbs,
    verbs_for_menu,
)
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from tests.test_drawing_annotation_pdf import _decode_pdf_content_stream


def _ann(kind, anchors, displayed, *, view_id='front', placed=True,
         skip_reason=None):
    return SimpleNamespace(
        kind=kind,
        anchor_refs=tuple(anchors),
        displayed=displayed,
        view_id=view_id,
        placed=placed,
        skip_reason=skip_reason,
    )


def _view(view_id, edges=(), error=None, part=None):
    return SimpleNamespace(
        view_id=view_id,
        projection=view_id,
        projected_edges=edges,
        project_error=error,
        part=part,
    )


def _edges(x1):
    return (('visible_sharp', ((0.0, 0.0), (float(x1), 0.0))),)


def _drawing():
    drawing = Drawing(sheet=Sheet.B())
    return drawing


def _wait_until(predicate, timeout_ms=2000) -> bool:
    """Wait until ``predicate`` is true.

    PyQt 6.11 does not wrap ``QTest.qWaitUntil``. This is that wait:
    process events until the predicate holds, or the timeout elapses.
    """
    from PyQt6.QtCore import QElapsedTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    timer = QElapsedTimer()
    timer.start()
    app = QApplication.instance()
    while timer.elapsed() < timeout_ms:
        if app is not None:
            app.processEvents()
        if predicate():
            return True
        QTest.qWait(10)
    if app is not None:
        app.processEvents()
    return bool(predicate())


def _overlaps(a, b) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    separated = (
        ax + aw <= bx or bx + bw <= ax
        or ay + ah <= by or by + bh <= ay
    )
    return not separated


def _notice_rect(box):
    return box[1:]


class TestOneChangedRow:

    def test_diameter_ten_to_twelve_is_one_changed_row(self):
        drawing = _drawing()
        ann = _ann('DiametralDimension', ('Hole.bore',), '⌀10')
        drawing.annotations.append(ann)
        assert drawing.rebuild_report().is_empty()
        ann.displayed = '⌀12'
        report = drawing.rebuild_report()
        assert len(report.changed) == 1
        row = report.changed[0]
        assert row.identity == AnnotationIdentity(
            'front', 'DiametralDimension', ('Hole.bore',), 0)
        assert row.old == '⌀10'
        assert row.new == '⌀12'
        assert report.broken == ()
        assert report.added == ()

    def test_count_change_is_one_changed_row(self):
        drawing = _drawing()
        ann = _ann('DiametralDimension', ('Hole.bore',), '4X ⌀10')
        drawing.annotations.append(ann)
        drawing.rebuild_report()
        ann.displayed = '6X ⌀10'
        report = drawing.rebuild_report()
        assert len(report.changed) == 1
        assert report.changed[0].old == '4X ⌀10'
        assert report.changed[0].new == '6X ⌀10'
        assert report.broken == ()
        assert report.added == ()

    def test_identity_only_after_is_added(self):
        drawing = _drawing()
        drawing.annotations.append(
            _ann('DiametralDimension', ('Hole.bore',), '⌀10'))
        drawing.rebuild_report()
        drawing.annotations.append(
            _ann('LinearDimension', ('Rib.top', 'Rib.bottom'), '20'))
        report = drawing.rebuild_report()
        assert len(report.added) == 1
        assert report.added[0].new == '20'
        assert report.added[0].identity.kind == 'LinearDimension'
        assert report.changed == ()
        assert report.broken == ()

    def test_inserted_linear_dimension_does_not_renumber(self):
        """Ordinal is per (kind, anchor refs) on the view."""
        drawing = _drawing()
        existing = _ann('LinearDimension', ('A.left', 'A.right'), '10')
        drawing.annotations.append(existing)
        drawing.rebuild_report()
        drawing.annotations.insert(
            0, _ann('LinearDimension', ('B.left', 'B.right'), '5'))
        report = drawing.rebuild_report()
        kept = AnnotationIdentity(
            'front', 'LinearDimension', ('A.left', 'A.right'), 0)
        listed = [row.identity for row in (
            *report.changed, *report.broken, *report.added, *report.rebound)]
        assert kept not in listed
        assert len(report.added) == 1
        assert report.added[0].identity.anchor_refs == ('B.left', 'B.right')
        assert report.added[0].identity.ordinal == 0
        assert report.changed == ()
        assert report.broken == ()

    def test_a_second_rebuild_keeps_the_change_until_repin(self):
        drawing = _drawing()
        ann = _ann('DiametralDimension', ('Hole.bore',), '⌀10')
        drawing.annotations.append(ann)
        assert drawing.rebuild_report().is_empty()
        ann.displayed = '⌀12'
        report = drawing.rebuild_report()
        again = drawing.rebuild_report()
        assert again.changed[0].old == '⌀10'
        assert again.changed[0].new == '⌀12'
        assert again.changed[0].identity == report.changed[0].identity
        baseline = drawing._rebuild_baseline
        drawing.repin_after_review(again)
        assert drawing._rebuild_baseline is not baseline
        assert drawing.last_rebuild_report is None
        assert drawing.rebuild_report().is_empty()

    def test_a_diff_the_worker_computes_does_not_store(self):
        drawing = _drawing()
        ann = _ann('DiametralDimension', ('Hole.bore',), '⌀10')
        drawing.annotations.append(ann)
        drawing.rebuild_report()
        baseline = drawing._rebuild_baseline
        stored = drawing.last_rebuild_report
        ann.displayed = '⌀12'
        report, _snapshot, fresh = preview_diff(drawing, baseline)
        assert fresh is False
        assert report.changed[0].new == '⌀12'
        assert drawing._rebuild_baseline is baseline
        assert drawing.last_rebuild_report is stored
        assert stored.is_empty()
        stop = threading.Event()
        stop.set()
        assert preview_diff(drawing, baseline, cancel=stop) is None
        assert drawing._rebuild_baseline is baseline
        assert drawing.last_rebuild_report is stored


class TestRebound:

    def _swap_part(self, drawing, before, after):
        drawing.part_refs.append(PartRef(
            path=Path('plate.kenforma'), part=before))
        drawing.rebuild_report()
        drawing.part_refs[-1].part = after

    def test_an_alias_that_moved_is_rebound_not_dropped(self):
        from kenforma.geometry.face import FaceStatus, NamedFace
        from tests.test_part_hole import _plate

        before = _plate()
        after = _plate()
        before._face_registry.set_alias('Slab.top', 'seat')
        after._face_registry.transition(
            'Slab.top', FaceStatus.REMOVED, 'cut')
        after._face_registry.add(NamedFace(
            identifier='Cap.top',
            status=FaceStatus.ACTIVE,
            created_by='Cap',
        ))
        after._face_registry.set_alias('Cap.top', 'seat')

        drawing = _drawing()
        drawing.annotations.append(
            _ann('LinearDimension', ('Slab.top', 'Slab.bottom'), '8'))
        self._swap_part(drawing, before, after)
        report = drawing.rebuild_report()

        assert len(report.rebound) == 1
        row = report.rebound[0]
        assert isinstance(row, ReboundAnnotation)
        assert row.identity == AnnotationIdentity(
            'front', 'LinearDimension', ('Slab.top', 'Slab.bottom'), 0)
        assert row.old_bound == 'Slab.top'
        assert row.new_bound == 'Cap.top'
        assert report.broken == ()
        assert report.changed == ()
        assert report.is_empty() is False
        assert format_rebuild_report(report) == (
            'Rebound\n'
            'front view, linear dimension: Slab.top -> Cap.top'
        )

    def test_a_removed_hole_wall_rebinds_to_the_bore(self):
        from kenforma.geometry.face import FaceStatus
        from tests.test_part_hole import _plate, _top
        from kenforma.units import mm

        before = _plate()
        before.hole(
            plane=_top(before), kind='simple', size=10 * mm,
            through=True, name='Clearance',
        )
        after = _plate()
        after.hole(
            plane=_top(after), kind='simple', size=10 * mm,
            through=True, name='Clearance',
        )
        after._face_registry.transition(
            'Clearance.wall', FaceStatus.REMOVED, 'edit')

        drawing = _drawing()
        drawing.annotations.append(
            _ann('DiametralDimension', ('Clearance.wall',), '⌀10'))
        self._swap_part(drawing, before, after)
        report = drawing.rebuild_report()

        assert len(report.rebound) == 1
        assert report.rebound[0].old_bound == 'Clearance.wall'
        assert report.rebound[0].new_bound == 'Clearance.bore'
        assert report.broken == ()
        assert report.changed == ()

    def test_two_part_drawing_rebuilds_clean_and_flags_part_two_missing(self):
        """Each part's anchors are checked on that part, not the first."""
        from kenforma.geometry.face import FaceStatus, NamedFace
        from tests.test_part_hole import _plate

        part1 = _plate(name='left')
        part2 = _plate(name='right')
        part2._face_registry.add(NamedFace(
            identifier='Boss.top',
            status=FaceStatus.ACTIVE,
            created_by='Boss',
        ))

        drawing = _drawing()
        drawing.views.append(_view('front', _edges(10), part=part1))
        drawing.views.append(_view('right', _edges(10), part=part2))
        drawing.annotations.append(
            _ann('LinearDimension', ('Slab.top',), '8', view_id='front'))
        drawing.annotations.append(
            _ann('LinearDimension', ('Boss.top',), '8', view_id='right'))

        assert drawing.rebuild_report().is_empty()
        clean = drawing.rebuild_report()
        assert clean.broken == ()
        assert clean.changed == ()
        assert clean.added == ()
        assert clean.rebound == ()
        assert clean.is_empty()

        part2._face_registry.transition('Boss.top', FaceStatus.REMOVED, 'cut')
        report = drawing.rebuild_report()
        assert len(report.broken) == 1
        row = report.broken[0]
        assert row.identity.view_id == 'right'
        assert row.identity.anchor_refs == ('Boss.top',)
        assert row.identity.kind == 'LinearDimension'


class TestBrokenAnnotations:

    @pytest.mark.parametrize('error', [
        AnchorUnresolved('anchor lost'),
        UnboundFaceError('face unbound'),
        UnknownEndpointError('endpoint unknown'),
    ])
    def test_placed_then_skipped_uses_the_exception_message(self, error):
        drawing = _drawing()
        ann = _ann('LinearDimension', ('Rib.top',), '10')
        drawing.annotations.append(ann)
        drawing.rebuild_report()
        ann.placed = False
        ann.skip_reason = error
        report = drawing.rebuild_report()
        assert len(report.broken) == 1
        assert report.broken[0].reason == str(error)
        assert report.changed == ()
        assert report.added == ()

    def test_already_skipped_stays_out(self):
        drawing = _drawing()
        ann = _ann(
            'LinearDimension', ('Rib.top',), '',
            placed=False, skip_reason=AnchorUnresolved('already'),
        )
        drawing.annotations.append(ann)
        drawing.rebuild_report()
        ann.skip_reason = AnchorUnresolved('still')
        report = drawing.rebuild_report()
        assert report.broken == ()
        assert report.changed == ()
        assert report.added == ()

    def test_unplaced_annotation_stays_broken_when_anchor_moved(self):
        """A successor must not hide a dimension that did not place."""
        from kenforma.geometry.face import FaceStatus, NamedFace
        from tests.test_part_hole import _plate

        before = _plate()
        after = _plate()
        before._face_registry.set_alias('Slab.top', 'seat')
        after._face_registry.transition(
            'Slab.top', FaceStatus.REMOVED, 'cut')
        after._face_registry.add(NamedFace(
            identifier='Cap.top',
            status=FaceStatus.ACTIVE,
            created_by='Cap',
        ))
        after._face_registry.set_alias('Cap.top', 'seat')

        drawing = _drawing()
        ann = _ann('LinearDimension', ('Slab.top', 'Slab.bottom'), '8')
        drawing.annotations.append(ann)
        drawing.part_refs.append(PartRef(
            path=Path('plate.kenforma'), part=before))
        drawing.rebuild_report()
        drawing.part_refs[-1].part = after
        ann.placed = False
        ann.skip_reason = AnchorUnresolved('anchor lost')
        report = drawing.rebuild_report()
        assert len(report.broken) == 1
        assert report.broken[0].reason == 'anchor lost'
        assert report.broken[0].identity.anchor_refs == (
            'Slab.top', 'Slab.bottom')
        assert report.changed == ()
        assert report.added == ()


class TestChangedViews:

    def test_only_the_view_whose_edges_moved_is_listed(self):
        drawing = _drawing()
        front = _view('front', _edges(10))
        top = _view('top', _edges(30))
        drawing.views.extend([front, top])
        assert drawing.rebuild_report().is_empty()
        assert drawing.rebuild_report().is_empty()
        front.projected_edges = _edges(12)
        report = drawing.rebuild_report()
        assert [row.view_id for row in report.changed_views] == ['front']
        assert report.broken_views == ()

    def test_projected_then_skipped_is_a_broken_view(self):
        drawing = _drawing()
        front = _view('front', _edges(10))
        drawing.views.append(front)
        drawing.rebuild_report()
        error = UnboundFaceError('front face missing')
        front.project_error = error
        report = drawing.rebuild_report()
        assert report.changed_views == ()
        assert len(report.broken_views) == 1
        assert report.broken_views[0].view_id == 'front'
        assert report.broken_views[0].reason == str(error)

    def test_already_skipped_view_stays_out(self):
        drawing = _drawing()
        front = _view('front', error=UnboundFaceError('already'))
        drawing.views.append(front)
        drawing.rebuild_report()
        front.project_error = UnboundFaceError('still')
        report = drawing.rebuild_report()
        assert report.changed_views == ()
        assert report.broken_views == ()


class TestScheduler:

    def test_caller_observes_a_flag_while_the_worker_sleeps(self):
        sched = RebuildScheduler()
        entered = threading.Event()
        release = threading.Event()
        seen = {}

        def work(cancel):
            seen['worker'] = threading.get_ident()
            entered.set()
            release.wait(2)
            seen['observed'] = seen.get('caller_flag')
            return 'done'

        caller = threading.get_ident()
        sched.schedule(work)
        assert entered.wait(1)
        assert seen['worker'] != caller
        seen['caller_flag'] = True
        release.set()
        deadline = time.time() + 2
        while 'observed' not in seen and time.time() < deadline:
            time.sleep(0.01)
        assert seen['observed'] is True

    def test_stale_mark_clears_when_the_generation_is_applied(self):
        session = RebuildSession()
        session.begin(['front', 'top'], 1)
        assert session.header == UPDATING_HEADER
        assert session.stale_views == {'front', 'top'}
        assert session.apply(1, RebuildReport.empty('sha256:x'), 'sheet')
        assert session.stale_views == set()
        assert session.header != UPDATING_HEADER
        assert session.sheet == 'sheet'

    def test_cancel_sets_status_before_the_sleeper_returns(self):
        sched = RebuildScheduler()
        session = RebuildSession()
        drawing = _drawing()
        drawing.pinned_relevance_hash = 'sha256:pin'
        entered = threading.Event()
        finished = threading.Event()

        def work(cancel):
            entered.set()
            time.sleep(0.4)
            finished.set()
            return 'late'

        generation = sched.schedule(work)
        assert entered.wait(1)
        session.begin(['front'], generation)
        session.pinned_relevance_hash = drawing.pinned_relevance_hash
        session.cancel()
        sched.cancel()
        assert session.status == CANCELLED_STATUS
        assert session.header != UPDATING_HEADER
        assert session.stale_views == set()
        assert session.sheet is None
        assert not finished.is_set()
        assert drawing.pinned_relevance_hash == 'sha256:pin'
        assert session.pinned_relevance_hash == 'sha256:pin'
        assert finished.wait(1)
        assert sched.accept(generation, 'late') is False
        assert sched.accepted is None

    def test_pending_generation_replaces_and_stays_one_worker(self):
        sched = RebuildScheduler()
        entered = threading.Event()
        results = []

        def listener(generation, outcome):
            results.append((generation, outcome))

        sched.listener = listener

        def slow(cancel):
            entered.set()
            time.sleep(0.35)
            return 'g1'

        def pending(label):
            def work(cancel):
                return label
            return work

        first = sched.schedule(slow)
        assert entered.wait(1)
        sched.schedule(pending('g2'))
        third = sched.schedule(pending('⌀12'))
        assert sched.running_count == 1
        deadline = time.time() + 2
        while len(results) < 2 and time.time() < deadline:
            time.sleep(0.02)
        assert len(results) == 2
        assert results[0][0] == first
        assert sched.accept(*results[0]) is False
        assert results[1] == (third, '⌀12')
        assert sched.accept(*results[1]) is True
        assert sched.accepted == '⌀12'

    @pytest.mark.timing
    def test_close_returns_without_joining(self):
        sched = RebuildScheduler()
        entered = threading.Event()

        def work(cancel):
            entered.set()
            time.sleep(0.4)
            return 'late'

        sched.schedule(work)
        assert entered.wait(1)
        started = time.perf_counter()
        sched.close()
        assert time.perf_counter() - started < 0.15

    def test_close_does_not_call_the_listener(self):
        sched = RebuildScheduler()
        calls = []
        entered = threading.Event()
        sched.listener = lambda generation, outcome: calls.append(outcome)

        def work(cancel):
            entered.set()
            cancel.wait(1)
            return 'late'

        sched.schedule(work)
        assert entered.wait(1)
        sched.close()
        assert entered.wait(1)
        deadline = time.time() + 2
        while sched.is_busy and time.time() < deadline:
            time.sleep(0.01)
        assert calls == []


class TestExportAndRepin:

    def _changed(self, drawing):
        identity = AnnotationIdentity(
            'front', 'DiametralDimension', ('Hole.bore',), 0)
        return RebuildReport(
            changed=(ChangedAnnotation(identity, '⌀10', '⌀12'),),
            broken=(),
            added=(),
            changed_views=(),
            broken_views=(),
            relevance_hash=drawing.relevance_hash(),
        )

    def test_export_warns_and_stacks_both_notices(self, tmp_path, caplog):
        class _Probe(Annotation):
            def uses_default_tolerance(self):
                return False

        drawing = _drawing()
        drawing.annotate(_Probe())
        drawing.last_rebuild_report = self._changed(drawing)
        out = tmp_path / 'both.pdf'
        with caplog.at_level(logging.WARNING, logger='kenforma'):
            drawing.export(out, backend='pdf')
        text = ' '.join(record.getMessage() for record in caplog.records)
        assert '⌀10' in text
        assert '⌀12' in text
        assert 'anchors Hole.bore' in text
        stream = _decode_pdf_content_stream(out)
        assert 'INCOMPLETE' in stream
        assert 'REBUILT FROM A CHANGED PART' in stream
        boxes = {
            box[0]: _notice_rect(box)
            for box in drawing.last_notice_boxes
        }
        assert set(boxes) == {'skip', 'rebuild'}
        assert not _overlaps(boxes['skip'], boxes['rebuild'])
        from kenforma.drawing.backend.svg import TITLE_BLOCK_MARGIN_MM
        from kenforma.drawing.layout.title_block import title_block_spec
        width, height, *_rest = title_block_spec(drawing.sheet)
        title = (
            drawing.sheet.width_mm - width - TITLE_BLOCK_MARGIN_MM,
            TITLE_BLOCK_MARGIN_MM,
            width,
            height,
        )
        view_frame = (60.0, 40.0, 80.0, 50.0)
        for rect in boxes.values():
            assert not _overlaps(rect, title)
            assert not _overlaps(rect, view_frame)

    def test_empty_report_adds_neither_warning_nor_notice(self, tmp_path,
                                                          caplog):
        drawing = _drawing()
        drawing.last_rebuild_report = RebuildReport.empty(
            drawing.relevance_hash())
        out = tmp_path / 'empty.pdf'
        with caplog.at_level(logging.WARNING, logger='kenforma'):
            drawing.export(out, backend='pdf')
        text = ' '.join(record.getMessage() for record in caplog.records)
        assert 'Rebuild report' not in text
        stream = _decode_pdf_content_stream(out)
        assert 'REBUILT FROM A CHANGED PART' not in stream
        assert getattr(drawing, 'last_notice_boxes', ()) == ()

    def test_repin_clears_the_draft_and_refuses_a_stale_report(self, tmp_path,
                                                               caplog):
        drawing = _drawing()
        ref = PartRef(
            path=Path('plate.kenforma'),
            geometry_hash='sha256:new',
            pinned_geometry_hash='sha256:old',
            geometry_changed=True,
        )
        drawing.part_refs.append(ref)
        drawing.pinned_relevance_hash = 'sha256:keep'
        report = self._changed(drawing)
        stale = replace(report, relevance_hash='sha256:not-current')
        with pytest.raises(StaleRebuildReport):
            drawing.repin_after_review(stale)
        assert drawing.pinned_relevance_hash == 'sha256:keep'
        assert ref.pinned_geometry_hash == 'sha256:old'
        assert ref.geometry_changed is True

        drawing.last_rebuild_report = report
        drawing.repin_after_review(report)
        assert drawing.pinned_relevance_hash == drawing.relevance_hash()
        assert ref.pinned_geometry_hash == 'sha256:new'
        assert ref.geometry_changed is False
        assert drawing.last_rebuild_report is None
        out = tmp_path / 'repinned.pdf'
        with caplog.at_level(logging.WARNING, logger='kenforma'):
            drawing.export(out, backend='pdf')
        text = ' '.join(record.getMessage() for record in caplog.records)
        assert '⌀10' not in text
        stream = _decode_pdf_content_stream(out)
        assert REBUILD_DRAFT_NOTICE not in stream
        assert 'REBUILT FROM A CHANGED PART' not in stream

    def test_fresh_drawing_keeps_the_stale_pin_warning(self, tmp_path, caplog):
        drawing = _drawing()
        drawing.part_refs.append(PartRef(
            path=Path('plate.kenforma'),
            geometry_hash='sha256:new',
            pinned_geometry_hash='sha256:old',
            geometry_changed=True,
        ))
        assert getattr(drawing, 'last_rebuild_report', None) is None
        out = tmp_path / 'fresh.pdf'
        with caplog.at_level(logging.WARNING, logger='kenforma'):
            drawing.export(out, backend='pdf')
        text = ' '.join(record.getMessage() for record in caplog.records)
        assert 'geometry has moved since this drawing pinned it' in text
        stream = _decode_pdf_content_stream(out)
        assert 'REBUILT FROM A CHANGED PART' not in stream


def test_import_kenforma_drawing_installs_public_api():
    """A fresh ``import kenforma.drawing`` stays lazy and still binds sheet methods.

    #2681 moved the package onto ``_LAZY`` / ``__getattr__``. This
    branch adds ``rebuild_report`` and ``repin_after_review`` to that
    map and does not import ``rebuild_report`` at package import time.
    Importing ``Drawing`` still installs ``auxiliary_view`` and the
    rebuild methods. Autodim and the runner stay out until touched.
    """
    import subprocess
    import sys

    script = r'''
import sys
import kenforma.drawing as d

assert "kenforma.drawing.rebuild_report" not in sys.modules
assert "kenforma.drawing.document" not in sys.modules
assert "kenforma.drawing._runner" not in sys.modules
assert "kenforma.drawing.autodim_api" not in sys.modules

from kenforma.drawing import Drawing, DrawingSheet

assert callable(getattr(Drawing, "rebuild_report", None)), (
    "Drawing.rebuild_report missing after import kenforma.drawing")
assert callable(getattr(Drawing, "repin_after_review", None)), (
    "Drawing.repin_after_review missing after import kenforma.drawing")
assert callable(getattr(Drawing, "auxiliary_view", None)), (
    "Drawing.auxiliary_view missing after import kenforma.drawing")
assert callable(getattr(DrawingSheet, "auxiliary_view", None)), (
    "DrawingSheet.auxiliary_view missing after import kenforma.drawing")

assert callable(d.rebuild_report)
assert callable(d.repin_after_review)

assert "kenforma.drawing._runner" not in sys.modules
assert "kenforma.drawing.autodim_api" not in sys.modules
print("ok")
'''
    out = subprocess.run(
        [sys.executable, '-c', script],
        capture_output=True, text=True, timeout=120,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == 'ok', out.stderr


def test_rebuild_report_is_on_the_check_menu_and_in_ctrl_k():
    labels = [
        verb.label for verb in verbs_for_menu(
            merged_strip_verbs(), 'check_export')
    ]
    assert 'Rebuild report' in labels
    titles = drawing_palette_titles(PALETTE_COMMANDS)
    assert 'Rebuild report' in titles


def test_every_heading_is_the_exact_line():
    changed = ChangedAnnotation(
        AnnotationIdentity('front', 'DiameterDimension', ('bore', 'bore'), 0),
        '⌀10', '⌀12',
    )
    broken = BrokenAnnotation(
        AnnotationIdentity('front', 'DiameterDimension', ('bore', 'bore'), 0),
        'face unbound',
    )
    added = AddedAnnotation(
        AnnotationIdentity('top', 'LinearDimension', ('Rib.top',), 0),
        '20',
    )
    report = RebuildReport(
        changed=(changed,),
        broken=(broken,),
        added=(added,),
        changed_views=(ChangedView('front'),),
        broken_views=(BrokenView('right', 'front face missing'),),
        relevance_hash='sha256:x',
    )
    assert format_rebuild_report(report) == (
        'Changed\n'
        'front view, diameter dimension: was ⌀10, now ⌀12\n'
        'Broken\n'
        'front view, diameter dimension: face unbound\n'
        'Added\n'
        'top view, linear dimension: 20\n'
        'Views changed\n'
        'front view\n'
        'Views broken\n'
        'right view: front face missing'
    )
    assert format_rebuild_report(None) == NO_REPORT_YET
    assert format_rebuild_report(RebuildReport.empty('sha256:x')) == (
        NOTHING_CHANGED
    )


def test_a_warning_names_the_anchors_and_a_nonzero_ordinal(caplog):
    drawing = _drawing()
    identity = AnnotationIdentity(
        'front', 'LinearDimension', ('A.left', 'A.right'), 1)
    drawing.last_rebuild_report = RebuildReport(
        changed=(ChangedAnnotation(identity, '10', '12'),),
        broken=(),
        added=(),
        changed_views=(),
        broken_views=(),
        relevance_hash=drawing.relevance_hash(),
    )
    from kenforma.drawing.rebuild_report import emit_export_warnings
    with caplog.at_level(logging.WARNING, logger='kenforma'):
        emit_export_warnings(drawing)
    text = ' '.join(record.getMessage() for record in caplog.records)
    assert 'anchors A.left, A.right' in text
    assert 'ordinal 1' in text


def _bore_drawing(length_mm: float):
    """DiameterDimension on the resolved-circle seam, span ``length_mm``."""
    from dataclasses import dataclass

    from kenforma.drawing import DiameterDimension, HiddenLineData, OrthographicView
    from kenforma.drawing.annotation.tolerance import Tolerance
    from tests.test_drawing_diameter_dimension import _MockFace, _MockPart

    @dataclass(frozen=True)
    class _Bare(Tolerance):
        def render_suffix(self, value, precision=3):
            return ''

        def upper_bound(self, value):
            return float(value)

        def lower_bound(self, value):
            return float(value)

    face = _MockFace('bore')
    view = OrthographicView(
        part=_MockPart(), projection='front', pos=(100.0, 100.0))
    data = HiddenLineData()
    run = [(0.0, 0.0), (float(length_mm), 0.0)]
    data.face_to_polylines[face] = [run]
    data.visible_sharp.append(run)
    data.recompute_bbox()
    view._hidden_line_data = data
    # Stable projected edges, so the row under test is the dimension.
    view.projected_edges = (('visible_sharp', ((0.0, 0.0), (1.0, 0.0))),)
    drawing = _drawing()
    drawing.view(view)
    drawing.annotate(DiameterDimension(
        from_=view.endpoint(face, at='corner_0'),
        to_=view.endpoint(face, at='corner_1'),
        pos=(100.0, 118.0),
        precision=0,
        tolerance=_Bare(),
    ))
    return drawing, face


def test_a_real_diameter_dimension_ten_to_twelve(tmp_path):
    before, face = _bore_drawing(10)
    before.export(tmp_path / 'bore-10.svg', backend='svg')
    assert before.rebuild_report().is_empty()
    after, _face = _bore_drawing(12)
    after.export(tmp_path / 'bore-12.svg', backend='svg')
    after._rebuild_baseline = before._rebuild_baseline
    report = after.rebuild_report()
    assert len(report.changed) == 1
    row = report.changed[0]
    assert row.old == '⌀10'
    assert row.new == '⌀12'
    assert row.identity.anchor_refs == (face.identifier, face.identifier)
    assert row.identity.kind == 'DiameterDimension'
    assert row.identity.view_id == 'front'
    assert row.identity.ordinal == 0
    assert report.broken == ()
    assert report.added == ()
    assert format_rebuild_report(report) == (
        'Changed\n'
        'front view, diameter dimension: was ⌀10, now ⌀12'
    )
    # The stored row stays, so the draft banner stays, until Accept changes.
    again = after.rebuild_report()
    assert format_rebuild_report(again) == format_rebuild_report(report)
    out = tmp_path / 'still-draft.pdf'
    after.export(out, backend='pdf')
    stream = _decode_pdf_content_stream(out)
    assert 'REBUILT FROM A CHANGED PART' in stream


def test_a_front_view_and_a_section_view_have_distinct_ids():
    from kenforma.drawing import OrthographicView
    from kenforma.drawing.view.section import SectionView
    from tests.test_drawing_diameter_dimension import _MockPart

    drawing = _drawing()
    front = OrthographicView(
        part=_MockPart(), projection='front', pos=(20.0, 20.0))
    section = SectionView(
        part=_MockPart(), projection='front', label='A', pos=(80.0, 20.0))
    front.projected_edges = (('visible_sharp', ((0.0, 0.0), (1.0, 0.0))),)
    section.projected_edges = (('visible_sharp', ((0.0, 0.0), (2.0, 0.0))),)
    drawing.view(front)
    drawing.view(section)
    report = drawing.rebuild_report()
    assert report.is_empty()
    assert [row.view_id for row in drawing._rebuild_baseline.views] == [
        'front', 'section A-A',
    ]


@pytest.mark.display
def test_cancel_click_sets_rebuild_cancelled_before_the_worker_finishes(tmp_path):
    from PyQt6.QtWidgets import QApplication, QWidget
    from tests._qt import require_qt
    require_qt(allow_module_level=False)
    from kenforma.ui.drawing_preview import DrawingPreviewPanel
    from kenforma.ui.drawing_rebuild_panel import (
        RebuildReportPanel,
        schedule_preview_rebuild,
    )
    from kenforma.ui.statusbar import KenformaStatusBar

    _app = QApplication.instance() or QApplication([])
    host = QWidget()
    preview = DrawingPreviewPanel(host)
    host._drawing_preview = preview
    host._statusbar = KenformaStatusBar()
    panel = RebuildReportPanel(host)
    host._rebuild_report_panel = panel
    sheet = tmp_path / 'sheet.kendraw'
    sheet.write_text('drawing', encoding='utf-8')

    class _Previous:
        ok = False
        error = 'previous sheet'
        skips = ()
        warnings = ()
        drawing = None

        def summary(self):
            return 'previous sheet'

    previous = _Previous()
    preview.show_result(previous, kendraw_path=sheet)
    hold = threading.Event()
    entered = threading.Event()
    finished = threading.Event()

    def fake_render(path, drawing=None):
        entered.set()
        hold.wait(2)
        finished.set()

        class _Late:
            ok = False
            error = 'late sheet'
            skips = ()
            warnings = ()
            drawing = None

            def summary(self):
                return 'late sheet'

        return _Late()

    import kenforma.ui.drawing_preview_controller as controller
    original = controller.render_drawing
    controller.render_drawing = fake_render
    host.show()
    try:
        schedule_preview_rebuild(host, sheet, drawing=None)
        assert entered.wait(1)
        assert preview._header.text() == UPDATING_HEADER
        assert panel._status.text() == ''
        _app.processEvents()
        preview._cancel_btn.click()
        assert panel._status.text() == CANCELLED_STATUS
        assert host._statusbar._msg_label.text() == CANCELLED_STATUS
        assert preview._header.text() != UPDATING_HEADER
        assert preview._result is previous
        assert not finished.is_set()
        hold.set()
        assert _wait_until(lambda: finished.is_set())
        _app.processEvents()
        assert preview._result is previous
        assert host._statusbar._msg_label.text() == CANCELLED_STATUS
    finally:
        hold.set()
        sched = getattr(host, '_rebuild_scheduler', None)
        if sched is not None:
            sched.close()
        controller.render_drawing = original
        host.close()
        panel.close()


@pytest.mark.display
def test_the_command_opens_the_stored_diameter_row(tmp_path):
    from PyQt6.QtWidgets import QApplication, QWidget
    from tests._qt import require_qt
    require_qt(allow_module_level=False)
    from kenforma.ui.drawing_rebuild_panel import (
        RebuildReportPanel,
        open_rebuild_report,
    )

    _app = QApplication.instance() or QApplication([])
    before, _face = _bore_drawing(10)
    before.export(tmp_path / 'ten.svg', backend='svg')
    before.rebuild_report()
    after, _face = _bore_drawing(12)
    after.export(tmp_path / 'twelve.svg', backend='svg')
    after._rebuild_baseline = before._rebuild_baseline
    after.rebuild_report()
    host = QWidget()
    host._drawing = after
    panel = RebuildReportPanel(host)
    host._rebuild_report_panel = panel
    try:
        open_rebuild_report(host)
        _app.processEvents()
        assert panel._body.text() == (
            'Changed\n'
            'front view, diameter dimension: was ⌀10, now ⌀12'
        )
        assert getattr(host, '_rebuild_scheduler', None) is None
    finally:
        host.close()
        panel.close()


@pytest.mark.display
def test_accept_changes_empties_the_panel_and_moves_the_baseline(tmp_path):
    from PyQt6.QtWidgets import QApplication, QWidget
    from tests._qt import require_qt
    require_qt(allow_module_level=False)
    from kenforma.ui.drawing_rebuild_panel import RebuildReportPanel

    _app = QApplication.instance() or QApplication([])
    before, _face = _bore_drawing(10)
    before.export(tmp_path / 'ten.svg', backend='svg')
    before.rebuild_report()
    after, _face = _bore_drawing(12)
    after.export(tmp_path / 'twelve.svg', backend='svg')
    after._rebuild_baseline = before._rebuild_baseline
    report = after.rebuild_report()
    host = QWidget()
    host._drawing = after
    host._file_path = tmp_path / 'sheet.kendraw'
    panel = RebuildReportPanel(host)
    host._rebuild_report_panel = panel
    panel.show_report(report)
    try:
        panel._accept.click()
        _app.processEvents()
        assert panel._body.text() == NO_REPORT_YET
        assert after.last_rebuild_report is None
        assert after.rebuild_report().is_empty()
        out = tmp_path / 'accepted.pdf'
        after.export(out, backend='pdf')
        stream = _decode_pdf_content_stream(out)
        assert 'REBUILT FROM A CHANGED PART' not in stream
    finally:
        host.close()
        panel.close()


@pytest.mark.occ
def test_plate_thickness_changes_the_front_projection_only():
    pytest.importorskip('OCC.Core.gp')
    from kenforma.drawing.rebuild_report import hash_projected_edges
    from kenforma.drawing.view._hidden_line import (
        HLRError,
        HLRUnavailableError,
        project_part,
    )
    from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS
    from tests.test_part_hole import _plate

    thin = _plate(10.0, name='thin')
    thick = _plate(12.0, name='thick')
    try:
        front_10 = project_part(thin, PROJECTION_DIRECTIONS['front'])
        front_12 = project_part(thick, PROJECTION_DIRECTIONS['front'])
        top_10 = project_part(thin, PROJECTION_DIRECTIONS['top'])
        top_12 = project_part(thick, PROJECTION_DIRECTIONS['top'])
    except HLRUnavailableError:
        pytest.skip('HLR unavailable')
    except HLRError as exc:
        pytest.skip(f'HLR failed: {exc}')
    assert hash_projected_edges(front_10) != hash_projected_edges(front_12)
    assert hash_projected_edges(top_10) == hash_projected_edges(top_12)


@pytest.mark.occ
def test_a_real_hole_prints_ten_then_twelve(tmp_path):
    """QA runs this. This environment has no OCC, so collection skips it."""
    pytest.importorskip('OCC.Core.gp')
    from kenforma.drawing import OrthographicView
    from kenforma.drawing.annotation.radial import DiametralDimension
    from kenforma.drawing.view._hidden_line import HLRError, HLRUnavailableError
    from kenforma.units import mm
    from tests.test_part_hole import _plate, _top

    def sheet(diameter):
        part = _plate()
        part.hole(
            plane=_top(part), kind='simple', size=diameter * mm,
            through=True, name='Hole',
        )
        view = OrthographicView(
            part=part, projection='top', pos=(80.0, 80.0))
        face = part.named_face('Hole.wall')
        from kenforma.drawing.annotation.tolerance import Tolerance
        from dataclasses import dataclass

        @dataclass(frozen=True)
        class _Bare(Tolerance):
            def render_suffix(self, value, precision=3):
                return ''

            def upper_bound(self, value):
                return float(value)

            def lower_bound(self, value):
                return float(value)

        drawing = _drawing()
        drawing.view(view)
        drawing.annotate(DiametralDimension(
            circle=view.circle(face),
            pos=(120.0, 140.0),
            precision=0,
            tolerance=_Bare(),
        ))
        try:
            drawing.export(tmp_path / f'hole-{diameter}.svg', backend='svg')
        except HLRUnavailableError:
            pytest.skip('HLR unavailable')
        except HLRError as exc:
            pytest.skip(f'HLR failed: {exc}')
        return drawing, face

    before, face = sheet(10)
    before.rebuild_report()
    after, _face = sheet(12)
    after._rebuild_baseline = before._rebuild_baseline
    report = after.rebuild_report()
    assert len(report.changed) == 1
    row = report.changed[0]
    assert row.old == '⌀10'
    assert row.new == '⌀12'
    assert face.identifier in row.identity.anchor_refs
    assert report.broken == ()
    assert report.added == ()


def _render_texts(drawing):
    from kenforma.drawing.render_state import render_record_for
    record = render_record_for(drawing)
    assert record is not None
    placed, skips = record
    texts = tuple(text for _annotation, text in placed)
    reasons = tuple(str(skip.reason) for skip in skips)
    return texts, reasons


def test_two_renders_of_the_same_dimensions_agree(tmp_path):
    """Two generations over one pair of dimensions place the same text.

    Gap spans are a follow-up after #2606 merges. This check is the
    placed text only.
    """
    from kenforma.drawing import DiameterDimension

    drawing, _face = _bore_drawing(10)
    view = drawing.views[0]
    first = drawing.annotations[0]
    drawing.annotate(DiameterDimension(
        from_=first.from_,
        to_=first.to_,
        pos=(100.0, 140.0),
        precision=0,
        tolerance=first.tolerance,
    ))
    drawing.export(tmp_path / 'single.svg', backend='svg')
    single = _render_texts(drawing)
    assert single[0] == ('⌀10', '⌀10')
    assert single[1] == ()

    found = []
    errors = []

    def run(index):
        try:
            drawing.export(tmp_path / f'gen-{index}.svg', backend='svg')
            found.append(_render_texts(drawing))
        except Exception as exc:
            errors.append(exc)

    threads = [
        threading.Thread(target=run, args=(index,)) for index in (0, 1)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert errors == []
    assert [thread.is_alive() for thread in threads] == [False, False]
    assert found == [single, single]
    assert view is drawing.views[0]


def test_export_lays_each_dimension_out_once(tmp_path, monkeypatch):
    """One export calls ``_layout`` or ``_resolve`` once per annotation."""
    from kenforma.drawing import HiddenLineData, OrthographicView
    from kenforma.drawing.annotation.dimension import LinearDimension
    from kenforma.drawing.annotation.radial import (
        DiametralDimension, _CircularDimension,
    )

    drawing, _face = _bore_drawing(10)
    counts: dict = {}
    original = LinearDimension._layout

    def wrapped(self, backend, drawing):
        counts[id(self)] = counts.get(id(self), 0) + 1
        return original(self, backend, drawing)

    monkeypatch.setattr(LinearDimension, '_layout', wrapped)
    drawing.export(tmp_path / 'once.svg', backend='svg')
    assert counts
    assert set(counts) == {id(annotation) for annotation in drawing.annotations}
    assert all(count == 1 for count in counts.values())

    class _Part:
        def __init__(self):
            self.name = 'fake'

        def named_faces(self):
            return []

    class _View(OrthographicView):
        def __post_init__(self):
            super().__post_init__()
            data = HiddenLineData()
            data.bbox = (-10.0, -10.0, 10.0, 10.0)
            self._hidden_line_data = data

    class _Circle:
        def __init__(self, view):
            self.view = view
            self.geom_ref = SimpleNamespace(identifier='bore')

        def resolve(self):
            return ((0.0, 0.0), 5.0)

    radial = _drawing()
    view = _View(part=_Part(), projection='front', pos=(200.0, 150.0))
    radial.view(view)
    radial.annotate(DiametralDimension(
        circle=_Circle(view), pos=(220.0, 170.0), precision=0,
    ))
    resolved: dict = {}
    original_resolve = _CircularDimension._resolve

    def wrapped_resolve(self, backend, drawing):
        resolved[id(self)] = resolved.get(id(self), 0) + 1
        return original_resolve(self, backend, drawing)

    monkeypatch.setattr(_CircularDimension, '_resolve', wrapped_resolve)
    radial.export(tmp_path / 'diametral.svg', backend='svg')
    assert resolved
    assert set(resolved) == {id(annotation) for annotation in radial.annotations}
    assert all(count == 1 for count in resolved.values())


def test_unique_view_key_advances_past_a_taken_suffix():
    from kenforma.drawing.rebuild_report import _unique_view_key

    view = SimpleNamespace(projection='front')
    used = {'front', '0', '0-1'}
    assert _unique_view_key(view, 0, used) == '0-2'
    assert '0-2' in used


def test_a_hole_callout_value_change_is_one_changed_row():
    """Diameter, depth, or thread on the callout is a changed row."""
    from kenforma.drawing.annotation.hole_callout import HoleCallout
    from kenforma.drawing.annotation._symbols import (
        DEPTH_SYMBOL, DIAMETER_SYMBOL, THRU_TEXT,
    )

    dia = DIAMETER_SYMBOL['svg']
    thru = THRU_TEXT['svg']
    depth = DEPTH_SYMBOL['svg']

    def callout(params):
        circle = SimpleNamespace(
            view=None,
            geom_ref=SimpleNamespace(identifier='Clearance.wall'),
        )
        return HoleCallout(circle=circle, feature=dict(params), pos=(120, 200))

    cases = (
        (
            {'hole_kind': 'simple', 'hole_diameter_si': 0.010,
             'hole_through': True},
            {'hole_kind': 'simple', 'hole_diameter_si': 0.012,
             'hole_through': True},
            f'{dia}10 {thru}',
            f'{dia}12 {thru}',
        ),
        (
            {'hole_kind': 'simple', 'hole_diameter_si': 0.010,
             'hole_through': True},
            {'hole_kind': 'simple', 'hole_diameter_si': 0.010,
             'hole_through': False, 'hole_depth_si': 0.006},
            thru,
            depth,
        ),
        (
            {'hole_kind': 'tapped', 'thread_spec': 'M8', 'hole_through': True},
            {'hole_kind': 'tapped', 'thread_spec': 'M10', 'hole_through': True},
            'M8',
            'M10',
        ),
    )
    for before_params, after_params, old_bit, new_bit in cases:
        drawing = _drawing()
        ann = callout(before_params)
        drawing.annotations.append(ann)
        assert drawing.rebuild_report().is_empty()
        ann.feature = dict(after_params)
        report = drawing.rebuild_report()
        assert len(report.changed) == 1, (old_bit, new_bit, report)
        assert old_bit in report.changed[0].old
        assert new_bit in report.changed[0].new
        assert report.broken == ()
        assert report.added == ()
        assert report.rebound == ()


def test_two_sheets_label_rows_by_sheet():
    drawing = _drawing()
    sheet2 = drawing.add_sheet()
    front = _ann('LinearDimension', ('A.top',), '10', view_id='front')
    top = _ann('LinearDimension', ('B.top',), '20', view_id='top')
    drawing.annotations.append(front)
    sheet2.annotations.append(top)
    assert drawing.rebuild_report().is_empty()
    front.displayed = '12'
    top.displayed = '22'
    report = drawing.rebuild_report()
    assert len(report.changed) == 2
    by_sheet = {row.identity.sheet_id: row for row in report.changed}
    assert set(by_sheet) == {'1', '2'}
    assert by_sheet['1'].old == '10'
    assert by_sheet['1'].new == '12'
    assert by_sheet['2'].old == '20'
    assert by_sheet['2'].new == '22'
    text = format_rebuild_report(report)
    assert 'sheet 1, front view, linear dimension: was 10, now 12' in text
    assert 'sheet 2, top view, linear dimension: was 20, now 22' in text


def test_adding_a_second_sheet_does_not_mark_sheet_one_added():
    """Sheet 1 keeps id '1' when sheet 2 is added, so it is not Added."""
    drawing = _drawing()
    drawing.annotations.append(
        _ann('LinearDimension', ('A.top',), '10'))
    assert drawing.rebuild_report().is_empty()
    drawing.add_sheet()
    report = drawing.rebuild_report()
    assert report.added == ()
    assert report.changed == ()
    assert report.broken == ()
    assert report.rebound == ()
    assert report.is_empty()


def test_sheet_two_front_view_is_not_labelled_zero():
    """View keys are unique per sheet, so sheet 2 may also be front."""
    from kenforma.drawing.rebuild_report import take_snapshot

    drawing = _drawing()
    drawing.views.append(_view('front', _edges(10)))
    sheet2 = drawing.add_sheet()
    sheet2.views.append(_view('front', _edges(12)))
    snap = take_snapshot(drawing)
    ids = [(row.view_id, row.sheet_id) for row in snap.views]
    assert ('front', '1') in ids
    assert ('front', '2') in ids
    assert all(row.view_id != '0' for row in snap.views)

    assert drawing.rebuild_report().is_empty()
    sheet2.views[0].projected_edges = _edges(20)
    report = drawing.rebuild_report()
    assert [row.view_id for row in report.changed_views] == ['front']
    assert report.changed_views[0].sheet_id == '2'
    text = format_rebuild_report(report)
    assert 'sheet 2, front view' in text
    assert '0 view' not in text


def test_a_callout_without_dimension_layout_makes_no_row():
    """Hole callouts have no ``_layout(backend, drawing)``. No row.

    A stand-in that is not an ``Annotation`` still makes a row.
    """
    from kenforma.drawing.rebuild_report import take_snapshot

    class _Callout(Annotation):
        def uses_default_tolerance(self):
            return False

        def _resolve(self, backend):
            return None, 'M6'

    drawing = _drawing()
    drawing.annotations.append(_Callout())
    drawing.annotations.append(
        _ann('LinearDimension', ('A.left',), '10'))
    snap = take_snapshot(drawing)
    assert len(snap.annotations) == 1
    assert snap.annotations[0].identity.kind == 'LinearDimension'
    assert snap.annotations[0].displayed == '10'


def test_a_three_arg_layout_outside_the_families_makes_no_row():
    """A wrapped ``_layout`` is not a row unless the class is one.

    Linear and circular dimensions are the families. Argument count
    is not the check.
    """
    from kenforma.drawing.rebuild_report import (
        _dimension_layout, _reports_as_dimension, placed_display,
        take_snapshot,
    )

    called = []

    class _Wrapped(Annotation):
        def uses_default_tolerance(self):
            return False

        def _layout(self, backend, drawing):
            called.append(self)
            return None, '99'

    wrapped = _Wrapped()
    drawing = _drawing()
    drawing.annotations.append(wrapped)
    snap = take_snapshot(drawing)
    assert snap.annotations == ()
    assert placed_display(wrapped, drawing, None) is None
    assert called == []
    assert _reports_as_dimension(wrapped) is False
    assert _dimension_layout(wrapped, drawing, None) is None
    bore, _face = _bore_drawing(10)
    assert _reports_as_dimension(bore.annotations[0]) is True


def test_repin_from_another_thread_pins_the_reviewed_text(tmp_path):
    """The GUI thread has no render record. It pins the worker snapshot."""
    from tests._qt import require_qt
    require_qt(allow_module_level=False)
    from kenforma.drawing.rebuild_report import preview_diff
    from kenforma.ui.drawing_rebuild_panel import _store_accepted

    drawing, _face = _bore_drawing(10)
    drawing.export(tmp_path / 'bore.svg', backend='svg')
    diffed = preview_diff(drawing, None)
    assert diffed is not None
    report, snapshot, fresh = diffed
    assert fresh
    assert snapshot.annotations[0].displayed == '⌀10'

    errors = []

    def accept():
        try:
            _store_accepted(
                SimpleNamespace(), drawing,
                {
                    'report': report,
                    'snapshot': snapshot,
                    'fresh_baseline': fresh,
                },
                None,
            )
            drawing.repin_after_review(report)
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=accept)
    thread.start()
    thread.join(5)
    assert errors == []
    assert thread.is_alive() is False
    pinned = drawing._rebuild_baseline
    assert pinned.annotations[0].displayed == '⌀10'
    assert drawing._rebuild_reviewed_snapshot is None
    assert drawing.last_rebuild_report is None
    again = drawing.rebuild_report()
    assert again.is_empty()


def test_clearing_the_report_drops_the_reviewed_snapshot():
    drawing = _drawing()
    drawing._rebuild_reviewed_snapshot = object()
    report = RebuildReport.empty(drawing.relevance_hash())
    drawing.last_rebuild_report = report
    drawing.repin_after_review(report)
    assert drawing.last_rebuild_report is None
    assert drawing._rebuild_reviewed_snapshot is None
