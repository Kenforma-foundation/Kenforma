"""
tests/test_ui_drawing_check_epoch.py
====================================
Drawing-check freshness is document-epoch-aware.

A→B→A must not revive a basis by path, a queued A worker must not
certify reopened A, and empty-state ink meets 4.5:1 on both dock
backgrounds. Hosts without ``document_changed`` / ``_warm_document_id``
keep path + generation identity.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet
from kenforma.ui.drawing_check_panel import (
    EMPTY_STATE,
    RECHECK_LABEL,
    UNAVAILABLE_STATE,
    _BG,
    _SURFACE,
    _TEXT,
    _empty_state_ink,
    check_generation,
    drawing_from_window,
    mark_check_basis,
    open_drawing_check,
)
from kenforma.ui.icon_ink import SUBTEXT0, contrast_ratio
from kenforma.ui.theme import (
    PALETTE_A,
    PALETTE_B,
    chrome_tokens,
    current_theme,
    set_current_theme,
)
from tests.test_ui_drawing_check_panel import (
    _drawing_with_unshown_dim_and_placeholder_revision,
    _named_findings,
    _qapp,
)


PATH_A = Path('a.kendraw')
PATH_B = Path('b.kendraw')
UNAVAILABLE_LITERAL = 'Drawing not built - check unavailable.'
CLEAN_LITERAL = 'No drawing problems found'
RECHECK_LITERAL = 'Re-check'
NO_SPAN_TIP = 'No source location on the sheet'


def _literals(panel, *, unavailable=None, clean=None):
    assert panel._recheck.text() == RECHECK_LITERAL
    assert panel._recheck.text() == RECHECK_LABEL
    if unavailable:
        assert panel._empty.text() == UNAVAILABLE_LITERAL
        assert panel._empty.text() == UNAVAILABLE_STATE
        assert panel._empty.text() != CLEAN_LITERAL
        assert panel._empty.text() != EMPTY_STATE
    if clean:
        assert panel._empty.text() == CLEAN_LITERAL
        assert panel._empty.text() == EMPTY_STATE
        assert panel._empty.text() != UNAVAILABLE_LITERAL
        assert panel._empty.text() != UNAVAILABLE_STATE


class _EpochHost:
    """QObject host with the real document_changed signal and token."""

    _cls = None

    @classmethod
    def make(cls):
        _qapp()
        from PyQt6.QtCore import QObject, pyqtSignal

        if cls._cls is None:
            class _Host(QObject):
                document_changed = pyqtSignal(object)

            cls._cls = _Host
        return cls._cls()


class _EpochPipeline:
    """Rebuild pipeline on a signal-capable host that carries a token."""

    def __init__(self, monkeypatch, drawing, path=PATH_A, token='token-a1'):
        import kenforma.ui.drawing_preview_controller as controller
        import kenforma.ui.drawing_rebuild_panel as rebuild
        from kenforma.ui.drawing_check_panel import DrawingCheckPanel

        _qapp()
        self.drawing = drawing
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
            preview._path = getattr(self.host, '_file_path', path)

        host = _EpochHost.make()
        host._file_path = path
        host._warm_document_id = token
        host._drawing_check_basis = None
        host._viewport = SimpleNamespace(drawing_preview=preview)
        host._mate_result = SimpleNamespace(success=True, drawing=drawing)
        host._editor = SimpleNamespace(text=lambda: '', go_to_line=lambda n: None)
        host._on_drawing_rendered = rendered
        host._check_drawing_action = None
        self.host = host
        self.panel = DrawingCheckPanel(host)
        host._drawing_check_panel = self.panel
        self.preview = preview
        self._recheck_paths = []
        real = self.panel.recheck

        def watched():
            self._recheck_paths.append(host._file_path)
            return real()

        self.panel.recheck = watched
        dock = SimpleNamespace(
            setVisible=self.panel.setVisible,
            raise_=lambda: None,
            isVisible=self.panel.isVisible,
        )
        host._drawing_check_dock = dock

    def schedule(self):
        from kenforma.ui.drawing_rebuild_panel import schedule_preview_rebuild
        self.arrived.clear()
        return schedule_preview_rebuild(
            self.host, self.host._file_path, None)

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

    def switch(self, path, token, *, emit=True):
        self.host._file_path = path
        self.host._warm_document_id = token
        if emit:
            self.host.document_changed.emit(path)

    def close(self):
        self.panel.deleteLater()


@pytest.fixture
def epoch(monkeypatch):
    p = _EpochPipeline(monkeypatch, Drawing(sheet=Sheet.B()))
    yield p
    p.close()


def test_unavailable_clean_and_button_literals_are_pinned():
    assert UNAVAILABLE_STATE == UNAVAILABLE_LITERAL
    assert EMPTY_STATE == CLEAN_LITERAL
    assert RECHECK_LABEL == RECHECK_LITERAL
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    panel = DrawingCheckPanel()
    try:
        panel.show()
        _literals(panel, unavailable=True)
        panel.set_rows([])
        _literals(panel, clean=True)
        assert panel._recheck.text() == 'Re-check'
    finally:
        panel.deleteLater()


def test_a_b_a_without_build_never_revives_basis(epoch):
    epoch.build_ok()
    _literals(epoch.panel, clean=True)
    epoch.switch(PATH_B, 'token-b1', emit=True)
    _literals(epoch.panel, unavailable=True)
    assert drawing_from_window(epoch.host) is None
    epoch.switch(PATH_A, 'token-a2', emit=True)
    _literals(epoch.panel, unavailable=True)
    assert epoch.after_recheck() == UNAVAILABLE_LITERAL
    assert epoch.after_recheck() == UNAVAILABLE_STATE
    assert drawing_from_window(epoch.host) is None
    assert epoch.host._drawing_check_basis is None
    assert epoch.panel.rows() == []


def test_queued_a_worker_after_switchback_is_rejected(epoch):
    """Existing schedule/capture/accept seam, not a string mock."""
    from kenforma.ui.drawing_rebuild_panel import (
        deliver_rebuild_result,
        schedule_preview_rebuild,
    )

    epoch.build_ok()
    _literals(epoch.panel, clean=True)
    captured_at = check_generation(epoch.host)
    epoch.arrived.clear()
    schedule_preview_rebuild(epoch.host, PATH_A, None)
    stale = epoch.wait()
    captured = epoch.host._rebuild_check_generations.get(stale[0])
    assert captured == captured_at or captured == check_generation(epoch.host)
    epoch._recheck_paths.clear()
    epoch.switch(PATH_B, 'token-b1', emit=False)
    epoch.switch(PATH_A, 'token-a2', emit=False)
    assert PATH_B not in epoch._recheck_paths
    generation_before = check_generation(epoch.host)
    deliver_rebuild_result(epoch.host, stale)
    assert check_generation(epoch.host) != captured
    assert check_generation(epoch.host) >= generation_before
    assert epoch.host._drawing_check_basis is None
    assert drawing_from_window(epoch.host) is None
    _literals(epoch.panel, unavailable=True)
    assert epoch.after_recheck() == UNAVAILABLE_STATE


def test_same_path_new_document_token_is_not_same_epoch(epoch):
    epoch.build_ok()
    assert drawing_from_window(epoch.host) is epoch.drawing
    _literals(epoch.panel, clean=True)
    epoch.host._warm_document_id = 'token-a-reopened'
    assert drawing_from_window(epoch.host) is None
    assert epoch.after_recheck() == UNAVAILABLE_LITERAL
    assert epoch.after_recheck() == UNAVAILABLE_STATE
    assert epoch.panel.rows() == []


def test_new_a_build_restores_clean_only_after_accept(epoch):
    epoch.build_ok()
    epoch.switch(PATH_B, 'token-b1', emit=True)
    epoch.switch(PATH_A, 'token-a2', emit=True)
    _literals(epoch.panel, unavailable=True)
    assert epoch.after_recheck() == UNAVAILABLE_STATE
    epoch.schedule()
    assert epoch.label() == UNAVAILABLE_LITERAL
    assert epoch.after_recheck() == UNAVAILABLE_STATE
    epoch.deliver(epoch.wait())
    _literals(epoch.panel, clean=True)
    assert epoch.after_recheck() == EMPTY_STATE
    assert epoch.after_recheck() == CLEAN_LITERAL


def test_switch_while_dock_hidden_and_reopen(epoch):
    epoch.build_ok()
    _literals(epoch.panel, clean=True)
    epoch.panel.hide()
    assert epoch.panel.isHidden()
    epoch.switch(PATH_B, 'token-b1', emit=True)
    epoch.switch(PATH_A, 'token-a2', emit=True)
    assert drawing_from_window(epoch.host) is None
    open_drawing_check(epoch.host)
    assert not epoch.panel.isHidden()
    _literals(epoch.panel, unavailable=True)
    assert epoch.panel.rows() == []


def test_signal_connection_is_not_duplicated(epoch):
    epoch.panel._observe_document_changes()
    epoch.panel._observe_document_changes()
    before = check_generation(epoch.host)
    epoch.host.document_changed.emit(PATH_A)
    after = check_generation(epoch.host)
    assert after == before + 1
    epoch.host.document_changed.emit(PATH_A)
    assert check_generation(epoch.host) == after + 1
    _literals(epoch.panel, unavailable=True)


def test_host_without_token_or_signal_keeps_path_identity():
    _qapp()
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    drawing = Drawing(sheet=Sheet.B())
    host = SimpleNamespace(
        _file_path=PATH_A,
        _drawing_check_basis=None,
        _editor=SimpleNamespace(text=lambda: ''),
        _mate_result=SimpleNamespace(success=True),
    )
    panel = DrawingCheckPanel(host)
    host._drawing_check_panel = panel
    try:
        mark_check_basis(host, drawing, PATH_A, check_generation(host))
        _literals(panel, clean=True)
        host._file_path = PATH_B
        panel.recheck()
        _literals(panel, unavailable=True)
        host._file_path = PATH_A
        panel.recheck()
        _literals(panel, clean=True)
        assert drawing_from_window(host) is drawing
    finally:
        panel.deleteLater()


def test_recheck_does_not_run_source_undo_or_write(epoch, monkeypatch, tmp_path):
    calls = []

    def boom(*args, **kwargs):
        calls.append(args)
        raise AssertionError('source must not run')

    monkeypatch.setattr('kenforma.runner.KenformaRunner.run', boom)
    monkeypatch.setattr('kenforma.units.execute_kenforma_source', boom)
    undo = SimpleNamespace(
        push=lambda *a, **k: calls.append('undo-push'),
        undo=lambda *a, **k: calls.append('undo'),
        redo=lambda *a, **k: calls.append('redo'),
    )
    epoch.host._source_undo = undo
    epoch.host._chrome_undo = undo
    writes = []

    def no_write(self, *args, **kwargs):
        writes.append(str(self))
        raise AssertionError('Re-check must not write')

    monkeypatch.setattr(Path, 'write_text', no_write)
    epoch.switch(PATH_B, 'token-b1', emit=True)
    epoch.switch(PATH_A, 'token-a2', emit=True)
    _literals(epoch.panel, unavailable=True)
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    QTest.mouseClick(epoch.panel._recheck, Qt.MouseButton.LeftButton)
    _literals(epoch.panel, unavailable=True)
    assert calls == []
    assert writes == []
    assert list(tmp_path.iterdir()) == []
    assert epoch.panel.rows() == []


def test_findings_order_and_no_span_tooltip_after_fresh_accept(epoch):
    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    epoch.drawing = drawing
    epoch.render = lambda path, drawing=None: SimpleNamespace(
        ok=True, drawing=epoch.drawing, skips=[], warnings=[])
    epoch.host._mate_result = SimpleNamespace(success=True, drawing=drawing)
    epoch.build_ok()
    findings = _named_findings(
        drawing, 'unshown_dimensions', 'placeholder_revision')
    assert [item.kind for item in findings] == [
        'unshown_dimensions', 'placeholder_revision',
    ]
    labels = [row.kind_label for row in epoch.panel.rows()]
    assert 'Dimension not shown on sheet' in labels
    assert 'Placeholder revision' in labels
    assert labels.index('Dimension not shown on sheet') < labels.index(
        'Placeholder revision')
    for index in range(epoch.panel._list.count()):
        item = epoch.panel._list.item(index)
        assert item.toolTip() == NO_SPAN_TIP
        assert epoch.panel.rows()[index].source_span is None
    epoch.panel.activate_row(0)


def test_empty_state_ink_meets_wcag_on_both_backgrounds():
    ink = _empty_state_ink()
    assert ink != '#6c7086'
    for bg in (_BG, _SURFACE):
        ratio = contrast_ratio(ink, bg)
        assert ratio >= 4.5, f'{ink} on {bg} is {ratio:.3f}:1'
    assert contrast_ratio(SUBTEXT0, _BG) >= 4.5
    assert contrast_ratio(SUBTEXT0, _SURFACE) >= 4.5
    assert contrast_ratio(_TEXT, _BG) >= 4.5
    button = contrast_ratio(_TEXT, '#181825')
    assert button >= 4.5, f'Re-check ink is {button:.3f}:1'


def _shot(widget, name: str) -> str:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    path = f'/tmp/fu_3747_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _panel_for_theme(theme):
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    set_current_theme(theme, settings=None)
    panel = DrawingCheckPanel()
    panel.resize(360, 280)
    return panel


def test_offscreen_shots_unavailable_clean_findings_both_themes():
    _qapp()
    previous = current_theme()
    panels = []
    try:
        for key, theme in (('a', PALETTE_A), ('b', PALETTE_B)):
            panel = _panel_for_theme(theme)
            panels.append(panel)
            tokens = chrome_tokens(theme)
            ink = _empty_state_ink()
            assert ink == tokens['text']
            for bg in (_BG, _SURFACE):
                ratio = contrast_ratio(ink, bg)
                assert ratio >= 4.5, f'{theme.name} {ink} on {bg}: {ratio:.3f}'
            panel.show()
            panel.set_unavailable()
            _literals(panel, unavailable=True)
            _shot(panel, f'{key}_unavailable')
            panel.set_rows([])
            _literals(panel, clean=True)
            _shot(panel, f'{key}_clean')
            drawing = _drawing_with_unshown_dim_and_placeholder_revision()
            findings = _named_findings(
                drawing, 'unshown_dimensions', 'placeholder_revision')
            from kenforma.ui.drawing_check_panel import check_rows
            panel.set_rows(check_rows(findings))
            assert panel._list.item(0).toolTip() == NO_SPAN_TIP
            _shot(panel, f'{key}_findings')
    finally:
        set_current_theme(previous, settings=None)
        for panel in panels:
            panel.deleteLater()


@pytest.mark.xdist_group('real_display_focus')
def test_offscreen_focus_shots_both_themes():
    _qapp()
    from PyQt6.QtWidgets import QApplication

    previous = current_theme()
    panels = []
    try:
        for key, theme in (('a', PALETTE_A), ('b', PALETTE_B)):
            panel = _panel_for_theme(theme)
            panels.append(panel)
            panel.show()
            panel.set_unavailable()
            panel._recheck.setFocus()
            QApplication.processEvents()
            _shot(panel, f'{key}_focus')
            assert panel._recheck.text() == RECHECK_LITERAL
            assert contrast_ratio(_TEXT, '#181825') >= 4.5
    finally:
        set_current_theme(previous, settings=None)
        for panel in panels:
            panel.deleteLater()
