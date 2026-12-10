"""
tests/test_ui_drawing_check_panel.py
====================================
Drawing-check dock: Qt-free rows, then offscreen widget clicks.

``check_rows`` is the model. The widget paints it, Re-check re-runs
``check``, and a row with a ``source_span`` jumps the editor.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.commands import (
    Finding,
    REVISION_PLACEHOLDER,
    check,
    source_span,
)
from kenforma.drawing.document import Drawing, PartRef
from kenforma.drawing.sheet import Sheet
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Material, Part
from kenforma.ui.drawing_buckets import (
    CONTEXT_DRAWING, CONTEXT_PART, DRAWING_PALETTE_COUNT,
    command_allowed_in_context, drawing_palette_titles, merged_strip_verbs,
    verbs_for_menu,
)
from kenforma.ui.drawing_check_panel import (
    EMPTY_STATE,
    KIND_LABELS,
    RECHECK_LABEL,
    UNAVAILABLE_STATE,
    CheckRow,
    check_rows,
    refresh_after_rebuild,
    rows_with_spans,
    update_check_drawing_enabled,
)
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.units import UnitSystem, mm


REPO = Path(__file__).resolve().parent.parent
DRAWINGS = REPO / 'drawings'


def _plate():
    part = Part(
        name='plate',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base(sk):
        a = sk.point(0.0 * mm, 0.0 * mm)
        b = sk.point(40.0 * mm, 0.0 * mm)
        c = sk.point(40.0 * mm, 40.0 * mm)
        d = sk.point(0.0 * mm, 40.0 * mm)
        l1, l2 = sk.line(a, b), sk.line(b, c)
        l3, l4 = sk.line(c, d), sk.line(d, a)
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1), sk.horizontal(l3),
            sk.vertical(l2), sk.vertical(l4),
            sk.length(l1) == 40.0 * mm,
            sk.length(l2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


def _drawing_with_unshown_dim_and_placeholder_revision():
    part = _plate()
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    drawing = Drawing(sheet=Sheet.B())
    drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
    drawing.revise('A', REVISION_PLACEHOLDER)
    return drawing


def _linear(drawing, part):
    from kenforma.drawing.annotation.dimension import LinearDimension
    from kenforma.drawing import View

    class _SheetView(View):
        part = None
        pos = (0.0, 0.0)
        scale = None

        def endpoint(self, geom_ref, at: str = 'center'):
            return (geom_ref, at)

    view = _SheetView()
    view.part = part
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return LinearDimension(
        from_=_Point('Boss1.top'), to_=_Point('Boss1.bottom'),
        pos=(100.0, 80.0))


def _named_findings(drawing, *kinds):
    wanted = set(kinds)
    return [
        item for item in check(drawing) if item.kind in wanted
    ]


# ── Qt-free model ────────────────────────────────────────────────────────────

def test_kind_labels_are_pinned():
    assert KIND_LABELS == {
        'unshown_dimensions': 'Dimension not shown on sheet',
        'uncovered_declarations': 'Declaration not covered',
        'unshown_tolerances': 'Tolerance not shown',
        'stale_part_refs': 'Stale part reference',
        'duplicate_balloon_items': 'Duplicate balloon',
        'unballooned_items': 'Part not ballooned',
        'title_block_identifier': 'Title-block field too long',
        'title_block_cage': 'CAGE code longer than 5',
        'placeholder_note': 'Placeholder note',
        'placeholder_revision': 'Placeholder revision',
    }


def test_unshown_dimension_and_placeholder_revision_are_two_rows_in_check_order():
    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    kinds = [item.kind for item in check(drawing)]
    assert 'unshown_dimensions' in kinds
    assert 'placeholder_revision' in kinds
    assert kinds.index('unshown_dimensions') < kinds.index(
        'placeholder_revision')
    findings = _named_findings(
        drawing, 'unshown_dimensions', 'placeholder_revision')
    assert [item.kind for item in findings] == [
        'unshown_dimensions', 'placeholder_revision',
    ]
    rows = check_rows(findings)
    assert len(rows) == 2
    assert [row.kind_label for row in rows] == [
        'Dimension not shown on sheet',
        'Placeholder revision',
    ]
    assert rows[1].detail == REVISION_PLACEHOLDER
    assert all(row.source_span is None for row in rows)


def test_empty_findings_are_no_rows():
    assert check_rows([]) == []
    assert check_rows(None) == []
    assert check_rows(check(Drawing(sheet=Sheet.B()))) == []


def test_check_rows_keep_check_order_for_every_pinned_kind():
    findings = [
        Finding('unshown_dimensions', 'width'),
        Finding('uncovered_declarations', 'flatness'),
        Finding('unshown_tolerances', 'position'),
        Finding('stale_part_refs', SimpleNamespace(path='bolt.kenforma')),
        Finding('duplicate_balloon_items', SimpleNamespace(item='4')),
        Finding('unballooned_items', SimpleNamespace(item='2')),
        Finding('title_block_identifier', 'title'),
        Finding('title_block_cage', 'cage'),
        Finding('placeholder_note', '<note>'),
        Finding('placeholder_revision', REVISION_PLACEHOLDER),
    ]
    rows = check_rows(findings)
    assert [row.kind_label for row in rows] == list(KIND_LABELS.values())
    assert rows[3].detail == 'bolt.kenforma'
    assert rows[4].detail == '4'
    assert rows[5].detail == '2'


@pytest.mark.occ
def test_clean_example_drawing_is_empty_state(tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.drawing._runner import draw_kendraw_file

    path = DRAWINGS / 'coffee_mug.kendraw'
    result = draw_kendraw_file(path, out=tmp_path / 'coffee_mug.svg')
    assert result.success, result.errors
    rows = check_rows(check(result.drawing))
    assert rows == [], [row.kind_label for row in rows]


def test_check_drawing_is_on_the_check_menu_and_in_ctrl_k():
    labels = [
        verb.label for verb in verbs_for_menu(
            merged_strip_verbs(), 'check_export')
    ]
    assert 'Check Drawing' in labels
    titles = drawing_palette_titles(PALETTE_COMMANDS)
    assert 'Check Drawing' in titles
    assert len(titles) == DRAWING_PALETTE_COUNT
    cmd = next(row for row in PALETTE_COMMANDS if row.key == 'check_drawing')
    assert command_allowed_in_context(cmd, CONTEXT_DRAWING)
    assert not command_allowed_in_context(cmd, CONTEXT_PART)


def test_refresh_after_rebuild_rechecks_the_panel():
    calls = []

    class _Panel:
        def recheck(self):
            calls.append('recheck')

    refresh_after_rebuild(SimpleNamespace(_drawing_check_panel=_Panel()))
    refresh_after_rebuild(SimpleNamespace())
    assert calls == ['recheck']


# ── Offscreen widget ─────────────────────────────────────────────────────────

def _require_qt():
    from ._qt import require_qt
    require_qt(allow_module_level=False)


_QAPP = None


def _qapp():
    global _QAPP
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        app = QApplication(['test_ui_drawing_check_panel'])
    _QAPP = app
    return app


def test_empty_state_label_and_recheck_button():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    panel = DrawingCheckPanel()
    try:
        panel.show()
        panel.set_rows([])
        assert not panel._empty.isHidden()
        assert panel._empty.text() == EMPTY_STATE
        assert panel._list.isHidden()
        assert panel._recheck.text() == RECHECK_LABEL
        assert panel.rows() == []
    finally:
        panel.deleteLater()


def test_two_finding_rows_are_painted_in_order():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    findings = _named_findings(
        drawing, 'unshown_dimensions', 'placeholder_revision')
    panel = DrawingCheckPanel()
    try:
        panel.show()
        panel.set_rows(check_rows(findings))
        assert not panel._list.isHidden()
        assert panel._empty.isHidden()
        assert panel._list.count() == 2
        assert panel._list.item(0).text().startswith(
            'Dimension not shown on sheet')
        assert panel._list.item(1).text().startswith('Placeholder revision')
    finally:
        panel.deleteLater()


def test_clicking_a_row_with_a_span_moves_the_editor_cursor():
    _qapp()
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kenforma.drawing.commands import build
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    source = """\
from kenforma.drawing import Drawing, Sheet, OrthographicView, LinearDimension


class _Part:
    pass


part = _Part()
d = Drawing(sheet=Sheet.B())
top = d.view(OrthographicView(
    part=part,
    projection='top',
    pos=(200, 160),
))
d.annotate(LinearDimension(
    from_=top.endpoint(part, at='centroid'),
    to_=top.endpoint(part, at='centroid'),
    pos=(200, 220),
))
"""
    drawing = build(source)
    span = source_span(source, drawing, drawing.annotations[0])
    jumped = []

    host = SimpleNamespace(
        _drawing=drawing,
        _editor=SimpleNamespace(
            text=lambda: source,
            go_to_line=jumped.append,
        ),
    )
    panel = DrawingCheckPanel(host)
    try:
        panel.show()
        panel.set_rows([
            CheckRow('Dimension not shown on sheet', 'width', span),
            CheckRow('Placeholder revision', REVISION_PLACEHOLDER, None),
        ])
        item = panel._list.item(0)
        rect = panel._list.visualItemRect(item)
        QTest.mouseClick(
            panel._list.viewport(), Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, rect.center())
        assert jumped == [span.start_line]
        jumped.clear()
        other = panel._list.item(1)
        rect = panel._list.visualItemRect(other)
        QTest.mouseClick(
            panel._list.viewport(), Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, rect.center())
        assert jumped == []
        panel.activate_row(1)
        assert jumped == []
    finally:
        panel.deleteLater()


def test_panel_disabled_in_a_part_document():
    _qapp()
    from PyQt6.QtGui import QAction
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    panel = DrawingCheckPanel()
    action = QAction('Check Drawing')
    window = SimpleNamespace(
        _file_path=Path('part.kenforma'),
        _check_drawing_action=action,
        _drawing_check_panel=panel,
        _mate_result=None,
    )
    try:
        update_check_drawing_enabled(window)
        assert not action.isEnabled()
        assert not panel.isEnabled()
        window._file_path = Path('sheet.kendraw')
        update_check_drawing_enabled(window)
        assert action.isEnabled()
        assert panel.isEnabled()
    finally:
        panel.deleteLater()


def test_recheck_after_showing_the_dimension_clears_that_row():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    part = drawing.part_refs[0].part
    host = SimpleNamespace(
        _drawing=drawing,
        _editor=SimpleNamespace(text=lambda: ''),
    )
    panel = DrawingCheckPanel(host)
    try:
        panel.recheck()
        labels = [row.kind_label for row in panel.rows()]
        assert 'Dimension not shown on sheet' in labels
        drawing.annotate(_linear(drawing, part))
        panel.recheck()
        labels = [row.kind_label for row in panel.rows()]
        assert 'Dimension not shown on sheet' not in labels
        assert 'Placeholder revision' in labels
    finally:
        panel.deleteLater()


def test_rows_with_spans_fill_a_locateable_annotation():
    from kenforma.drawing.commands import build

    source = """\
from kenforma.drawing import Drawing, Sheet, OrthographicView, LinearDimension


class _Part:
    pass


part = _Part()
d = Drawing(sheet=Sheet.B())
top = d.view(OrthographicView(
    part=part,
    projection='top',
    pos=(200, 160),
))
d.annotate(LinearDimension(
    from_=top.endpoint(part, at='centroid'),
    to_=top.endpoint(part, at='centroid'),
    pos=(200, 220),
))
"""
    drawing = build(source)
    findings = [Finding('unshown_dimensions', drawing.annotations[0])]
    rows = rows_with_spans(findings, source, drawing)
    assert rows[0].source_span is not None
    assert rows[0].source_span.start_line == source_span(
        source, drawing, drawing.annotations[0]).start_line
    none_rows = rows_with_spans(
        [Finding('placeholder_revision', REVISION_PLACEHOLDER)],
        source, drawing)
    assert none_rows[0].source_span is None


def test_kendraw_host_with_no_built_drawing_is_unavailable():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    jumped = []
    host = SimpleNamespace(
        _file_path=Path('sheet.kendraw'),
        _drawing=None,
        _editor=SimpleNamespace(text=lambda: '', go_to_line=jumped.append),
    )
    panel = DrawingCheckPanel(host)
    try:
        panel.show()
        panel.recheck()
        assert panel._empty.text() == 'Drawing not built - check unavailable.'
        assert panel._empty.text() == UNAVAILABLE_STATE
        assert panel._empty.text() != EMPTY_STATE
        assert not panel._empty.isHidden()
        assert panel._list.isHidden()
        assert panel.rows() == []
        panel.activate_row(0)
        assert jumped == []
    finally:
        panel.deleteLater()


def test_failed_initial_build_is_unavailable():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    failed = SimpleNamespace(ok=False, drawing=None, error='build failed')
    preview = SimpleNamespace(
        result=failed, _result=failed, _path=Path('broken.kendraw'),
    )
    host = SimpleNamespace(
        _file_path=Path('broken.kendraw'),
        _viewport=SimpleNamespace(drawing_preview=preview),
        _drawing=None,
        _editor=SimpleNamespace(text=lambda: 'not a drawing'),
    )
    panel = DrawingCheckPanel(host)
    try:
        panel.show()
        panel.recheck()
        assert panel._empty.text() == 'Drawing not built - check unavailable.'
        assert panel._empty.text() == UNAVAILABLE_STATE
        assert panel._empty.text() != EMPTY_STATE
        assert panel.rows() == []
    finally:
        panel.deleteLater()


def test_document_switch_clears_stale_preview_findings():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    old_path = Path('old.kendraw')
    new_path = Path('new.kendraw')
    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    preview = SimpleNamespace(
        result=SimpleNamespace(ok=True, drawing=drawing),
        _result=SimpleNamespace(ok=True, drawing=drawing),
        _path=old_path,
    )
    jumped = []
    host = SimpleNamespace(
        _file_path=old_path,
        _viewport=SimpleNamespace(drawing_preview=preview),
        _drawing=drawing,
        _editor=SimpleNamespace(text=lambda: '', go_to_line=jumped.append),
        _check_drawing_action=None,
        _mate_result=None,
    )
    panel = DrawingCheckPanel(host)
    host._drawing_check_panel = panel
    try:
        panel.show()
        panel.recheck()
        assert panel.rows()
        assert panel._empty.isHidden()
        host._file_path = new_path
        update_check_drawing_enabled(host)
        assert panel._empty.text() == 'Drawing not built - check unavailable.'
        assert panel._empty.text() == UNAVAILABLE_STATE
        assert panel._empty.text() != EMPTY_STATE
        assert not panel._empty.isHidden()
        assert panel.rows() == []
        panel.activate_row(0)
        assert jumped == []
    finally:
        panel.deleteLater()


def test_drawing_from_window_path_checks_held_drawing_without_preview():
    from kenforma.ui.drawing_check_panel import drawing_from_window

    held = SimpleNamespace(source_path=Path('old.kendraw').resolve())
    host = SimpleNamespace(_file_path=Path('new.kendraw').resolve(), _drawing=held)
    assert drawing_from_window(host) is None
    host._file_path = Path('old.kendraw').resolve()
    assert drawing_from_window(host) is held
    unrecorded = SimpleNamespace(source_path=None)
    host._drawing = unrecorded
    assert drawing_from_window(host) is unrecorded


def test_held_drawing_from_another_document_is_unavailable_without_preview():
    """No preview at all: the host's ``_drawing`` from another file is not a check."""
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    drawing.source_path = Path('old.kendraw').resolve()
    jumped = []
    host = SimpleNamespace(
        _file_path=Path('new.kendraw').resolve(),
        _drawing=drawing,
        _editor=SimpleNamespace(text=lambda: '', go_to_line=jumped.append),
    )
    panel = DrawingCheckPanel(host)
    try:
        panel.show()
        panel.recheck()
        assert panel._empty.text() == 'Drawing not built - check unavailable.'
        assert panel._empty.text() == UNAVAILABLE_STATE
        assert panel.rows() == []
        panel.activate_row(0)
        assert jumped == []
        host._file_path = Path('old.kendraw').resolve()
        panel.recheck()
        assert panel.rows()
        assert panel._empty.isHidden()
    finally:
        panel.deleteLater()


def test_valid_drawing_with_zero_findings_is_empty_state():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    drawing = Drawing(sheet=Sheet.B())
    host = SimpleNamespace(
        _file_path=Path('blank.kendraw'),
        _drawing=drawing,
        _editor=SimpleNamespace(text=lambda: ''),
    )
    panel = DrawingCheckPanel(host)
    try:
        panel.show()
        panel.recheck()
        assert panel._empty.text() == 'No drawing problems found'
        assert panel._empty.text() == EMPTY_STATE
        assert panel._empty.text() != UNAVAILABLE_STATE
        assert not panel._empty.isHidden()
        assert panel._list.isHidden()
        assert panel.rows() == []
    finally:
        panel.deleteLater()


def _owner_host(drawing, current, *, preview_path=None, latest=None):
    preview = SimpleNamespace(
        result=SimpleNamespace(ok=True, drawing=drawing), _path=preview_path,
    )
    return SimpleNamespace(
        _file_path=current,
        _drawing=drawing,
        _viewport=SimpleNamespace(drawing_preview=preview),
        _mate_result=latest or SimpleNamespace(success=True, drawing=drawing),
        _editor=SimpleNamespace(text=lambda: ''),
    )


def test_failed_run_after_a_good_one_does_not_check_the_last_good_sheet():
    from kenforma.ui.drawing_check_panel import drawing_from_window

    drawing = Drawing(sheet=Sheet.B())
    same = Path('same.kendraw')
    host = _owner_host(drawing, same, preview_path=same)
    assert drawing_from_window(host) is drawing
    host._mate_result = SimpleNamespace(
        success=False, drawing=None, part=None, assembly=None,
    )
    assert drawing_from_window(host) is None


def test_failed_run_after_a_good_one_paints_unavailable_not_clean():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    drawing = Drawing(sheet=Sheet.B())
    same = Path('same.kendraw')
    host = _owner_host(drawing, same, preview_path=same)
    panel = DrawingCheckPanel(host)
    try:
        panel.recheck()
        assert panel._empty.text() == 'No drawing problems found'
        host._mate_result = SimpleNamespace(
            success=False, drawing=None, part=None, assembly=None,
        )
        panel.recheck()
        assert panel._empty.text() == 'Drawing not built - check unavailable.'
        assert panel.rows() == []
    finally:
        panel.deleteLater()


def test_failed_preview_result_is_unavailable_even_with_a_drawing():
    from kenforma.ui.drawing_check_panel import drawing_from_window

    drawing = Drawing(sheet=Sheet.B())
    same = Path('same.kendraw')
    host = _owner_host(drawing, same, preview_path=same)
    host._viewport.drawing_preview.result = SimpleNamespace(ok=False, drawing=drawing)
    assert drawing_from_window(host) is None


def test_unsaved_current_document_rejects_a_foreign_preview():
    from kenforma.ui.drawing_check_panel import drawing_from_window

    drawing = Drawing(sheet=Sheet.B())
    host = _owner_host(drawing, None, preview_path=Path('old.kendraw'))
    assert drawing_from_window(host) is None


def test_unsaved_current_document_rejects_a_path_bound_held_drawing():
    from kenforma.ui.drawing_check_panel import drawing_from_window

    drawing = Drawing(sheet=Sheet.B())
    drawing.source_path = Path('old.kendraw')
    host = SimpleNamespace(_file_path=None, _drawing=drawing)
    assert drawing_from_window(host) is None


def test_unsaved_document_with_unbound_drawing_still_checks():
    from kenforma.ui.drawing_check_panel import drawing_from_window

    drawing = Drawing(sheet=Sheet.B())
    host = SimpleNamespace(_file_path=None, _drawing=drawing)
    assert drawing_from_window(host) is drawing


def test_equivalent_unsaved_paths_match_without_the_file(tmp_path, monkeypatch):
    from kenforma.ui.drawing_check_panel import _paths_match, drawing_from_window

    monkeypatch.chdir(tmp_path)
    assert not (tmp_path / 'new.kendraw').exists()
    assert _paths_match(Path('new.kendraw'), tmp_path / 'new.kendraw')
    assert _paths_match(Path('sub/../new.kendraw'), tmp_path / 'new.kendraw')
    assert not _paths_match(Path('new.kendraw'), tmp_path / 'other.kendraw')
    assert not _paths_match(None, tmp_path / 'new.kendraw')
    drawing = Drawing(sheet=Sheet.B())
    host = _owner_host(
        drawing, tmp_path / 'new.kendraw', preview_path=Path('new.kendraw'),
    )
    assert drawing_from_window(host) is drawing


# ── Positive check signal: only a fresh successful build is checked ──────────
#
# Every way a build can end without a fresh successful drawing for the
# open document must paint UNAVAILABLE_STATE, before and after Re-check.
# These drive the real ``schedule_preview_rebuild`` / RebuildScheduler /
# ``deliver_rebuild_result``, with the Qt bridge replaced by a recorder.

class _Pipeline:
    """A host wired through the real rebuild pipeline, minus Qt signals."""

    def __init__(self, monkeypatch, drawing, path):
        import threading

        import kenforma.ui.drawing_preview_controller as controller
        import kenforma.ui.drawing_rebuild_panel as rebuild
        from kenforma.ui.drawing_check_panel import DrawingCheckPanel

        _qapp()
        self.drawing = drawing
        self.path = path
        self.payloads = []
        self.arrived = threading.Event()
        self.render = lambda path, drawing=None: SimpleNamespace(
            ok=True, drawing=self.drawing, skips=[], warnings=[])
        pipeline = self

        class _Signal:
            def emit(self, payload):
                pipeline.payloads.append(payload)
                pipeline.arrived.set()

        bridge = SimpleNamespace(result_ready=_Signal())
        monkeypatch.setattr(rebuild, '_bridge_for', lambda window: bridge)
        monkeypatch.setattr(
            controller, 'render_drawing',
            lambda path, drawing=None: pipeline.render(path, drawing=drawing))
        preview = SimpleNamespace(
            result=None, _path=None,
            begin_rebuild=lambda ids: None, finish_rebuild=lambda: None)

        def rendered(result):
            preview.result = result
            preview._path = path

        self.host = SimpleNamespace(
            _file_path=path,
            _drawing_check_basis=None,
            _viewport=SimpleNamespace(drawing_preview=preview),
            _mate_result=SimpleNamespace(success=True, drawing=drawing),
            _editor=SimpleNamespace(text=lambda: ''),
            _on_drawing_rendered=rendered,
        )
        self.panel = DrawingCheckPanel(self.host)
        self.host._drawing_check_panel = self.panel

    def schedule(self):
        from kenforma.ui.drawing_rebuild_panel import schedule_preview_rebuild
        self.arrived.clear()
        return schedule_preview_rebuild(self.host, self.path, None)

    def wait(self):
        assert self.arrived.wait(5)
        return self.payloads[-1]

    def deliver(self, payload):
        from kenforma.ui.drawing_rebuild_panel import deliver_rebuild_result
        deliver_rebuild_result(self.host, payload)

    def build_ok(self):
        self.schedule()
        self.deliver(self.wait())

    def label(self):
        return self.panel._empty.text()

    def after_recheck(self):
        self.panel.recheck()
        return self.label()


@pytest.fixture
def pipeline(monkeypatch):
    p = _Pipeline(monkeypatch, Drawing(sheet=Sheet.B()), Path('same.kendraw'))
    yield p
    p.panel.deleteLater()


def test_no_build_yet_is_unavailable_and_a_good_build_is_clean(pipeline):
    assert pipeline.after_recheck() == UNAVAILABLE_STATE
    pipeline.build_ok()
    assert pipeline.label() == EMPTY_STATE
    assert pipeline.after_recheck() == EMPTY_STATE


def test_worker_raises_then_recheck_shows_unavailable(pipeline):
    pipeline.build_ok()
    assert pipeline.label() == EMPTY_STATE

    def boom(path, drawing=None):
        raise RuntimeError('preview worker failed')

    pipeline.render = boom
    pipeline.schedule()
    generation, outcome = pipeline.wait()
    assert isinstance(outcome, RuntimeError)
    pipeline.deliver((generation, outcome))
    assert pipeline.label() == UNAVAILABLE_STATE
    assert pipeline.after_recheck() == UNAVAILABLE_STATE


def test_failed_render_result_is_unavailable_even_with_a_drawing(pipeline):
    pipeline.build_ok()
    pipeline.render = lambda path, drawing=None: SimpleNamespace(
        ok=False, drawing=pipeline.drawing, error='no', detail='',
        skips=[], warnings=[])
    pipeline.build_ok()
    assert pipeline.label() == UNAVAILABLE_STATE
    assert pipeline.after_recheck() == UNAVAILABLE_STATE


def test_build_in_flight_does_not_keep_the_last_clean_check(pipeline):
    import threading

    pipeline.build_ok()
    gate = threading.Event()
    first = pipeline.render

    def slow(path, drawing=None):
        gate.wait(5)
        return first(path, drawing=drawing)

    pipeline.render = slow
    pipeline.schedule()
    try:
        assert pipeline.label() == UNAVAILABLE_STATE
        assert pipeline.after_recheck() == UNAVAILABLE_STATE
    finally:
        gate.set()
    pipeline.deliver(pipeline.wait())
    assert pipeline.label() == EMPTY_STATE


def test_stale_superseded_result_does_not_restore_a_clean_check(pipeline):
    import threading

    pipeline.schedule()
    stale = pipeline.wait()
    pipeline.deliver(stale)
    assert pipeline.label() == EMPTY_STATE
    gate = threading.Event()
    first = pipeline.render

    def slow(path, drawing=None):
        gate.wait(5)
        return first(path, drawing=drawing)

    pipeline.render = slow
    pipeline.schedule()
    try:
        pipeline.deliver(stale)          # an old generation arriving late
        assert pipeline.label() == UNAVAILABLE_STATE
        assert pipeline.after_recheck() == UNAVAILABLE_STATE
    finally:
        gate.set()
    pipeline.wait()


def test_cancelled_build_is_unavailable_after_recheck(pipeline):
    import threading

    pipeline.build_ok()
    gate = threading.Event()
    first = pipeline.render

    def slow(path, drawing=None):
        gate.wait(5)
        return first(path, drawing=drawing)

    pipeline.render = slow
    pipeline.schedule()
    pipeline.host._rebuild_scheduler.cancel()
    gate.set()
    pipeline.deliver(pipeline.wait())
    assert pipeline.label() == UNAVAILABLE_STATE
    assert pipeline.after_recheck() == UNAVAILABLE_STATE


def test_accepted_cancelled_outcome_is_unavailable(pipeline):
    pipeline.build_ok()
    pipeline.render = lambda path, drawing=None: None
    pipeline.schedule()
    generation, _ = pipeline.wait()
    cancelled = {'cancelled': True, 'report': None, 'rendered': None}
    pipeline.deliver((generation, cancelled))
    assert pipeline.label() == UNAVAILABLE_STATE
    assert pipeline.after_recheck() == UNAVAILABLE_STATE


def test_failed_run_after_a_good_build_invalidates_the_basis(pipeline):
    from kenforma.ui.drawing_check_panel import invalidate_check_basis

    pipeline.build_ok()
    pipeline.host._mate_result = SimpleNamespace(success=False, drawing=None)
    invalidate_check_basis(pipeline.host)
    assert pipeline.host._drawing_check_basis is None
    assert pipeline.label() == UNAVAILABLE_STATE
    pipeline.host._mate_result = SimpleNamespace(
        success=True, drawing=pipeline.drawing)
    assert pipeline.after_recheck() == UNAVAILABLE_STATE


def test_stale_check_generation_never_sets_the_basis(pipeline):
    import threading

    from kenforma.ui.drawing_check_panel import invalidate_check_basis

    pipeline.build_ok()
    gate = threading.Event()
    first = pipeline.render

    def slow(path, drawing=None):
        gate.wait(5)
        return first(path, drawing=drawing)

    pipeline.render = slow
    pipeline.schedule()
    invalidate_check_basis(pipeline.host)      # e.g. an empty-buffer Run
    gate.set()
    pipeline.deliver(pipeline.wait())          # accepted by the scheduler
    assert pipeline.host._drawing_check_basis is None
    assert pipeline.label() == UNAVAILABLE_STATE
    assert pipeline.after_recheck() == UNAVAILABLE_STATE


def test_basis_for_another_document_is_unavailable(pipeline):
    pipeline.build_ok()
    pipeline.host._file_path = Path('other.kendraw')
    assert pipeline.after_recheck() == UNAVAILABLE_STATE
