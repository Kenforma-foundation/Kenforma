"""
The DeCAD prefix report, wired to a run. Display tier.

``tests/test_ui_edit_debug.py`` decides what the notice says and needs
no display. This checks that the window shows it on the status bar
after a second successful part run, and that a new document does not
compare two files.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.color import ColorRegistry                   # noqa: E402
from kenforma.part import Material, Part                   # noqa: E402
from kenforma.ui.edit_debug import (                       # noqa: E402
    MARK_FAILED,
    MARK_FIRST_DIVERGENCE,
    snapshot_tree,
)
from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.units import UnitSystem, degree, mm          # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


def _slab(depth):
    part = Part(name='p', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 20 * mm), (0 * mm, 20 * mm)], name='p')
        return sk

    part.extrude(outline, depth=depth * mm, name='Body')
    return part


def _slab_with_hole(radius=3.0, *, depth=10.0):
    part = _slab(depth)

    @part.sketch(part.XY_plane, name='hole')
    def hole(sk):
        sk.circle(sk.point(10 * mm, 10 * mm, name='c'),
                  radius * mm, name='hc')
        return sk

    part.cut_extrude(hole, depth=depth * mm, name='Hole')
    return part


def part_run(part, *, success=True):
    return SimpleNamespace(part=part, assembly=None, success=success)


def failed_run(feature, part=None):
    return SimpleNamespace(
        part=part,
        assembly=None,
        success=False,
        errors=[f"Execution error: '{feature}': fillet radius too large"],
        exception=f"FeatureBuildError: '{feature}': fillet radius too large",
    )


class Recorded:
    def __init__(self):
        self.messages = []

    def __call__(self, text):
        self.messages.append(text)


class TestTheWindowReportsASecondRun:

    def test_the_first_run_is_quiet(self, window):
        recorded = Recorded()
        window._statusbar.show_message = recorded
        window._report_edit_debug(part_run(_slab(10.0)))
        assert recorded.messages == []
        assert window._edit_debug_snapshot is not None

    def test_an_edit_lands_on_the_status_bar(self, window):
        recorded = Recorded()
        window._statusbar.show_message = recorded
        window._report_edit_debug(part_run(_slab(10.0)))
        window._report_edit_debug(part_run(_slab(20.0)))
        assert len(recorded.messages) == 1
        assert 'Body' in recorded.messages[0]
        assert 'diverged' in recorded.messages[0]

    def test_an_assembly_clears_rather_than_compares(self, window):
        window._edit_debug_snapshot = snapshot_tree(_slab(10.0))
        recorded = Recorded()
        window._statusbar.show_message = recorded
        window._report_edit_debug(SimpleNamespace(
            part=None, assembly=object(), success=True))
        assert recorded.messages == []
        assert window._edit_debug_snapshot is None

    def test_new_document_forgets_the_previous_file(self, window):
        window._edit_debug_snapshot = snapshot_tree(_slab(10.0))
        window.new_document()
        assert window._edit_debug_snapshot is None

    def test_it_is_only_called_on_a_successful_run(self):
        import inspect

        source = inspect.getsource(KenformaMainWindow._run)
        call = source.index('_report_edit_debug')
        guard = source.index('if result.success:')
        assert guard < call, '_report_edit_debug moved out of the success arm'


def _tree(window):
    return getattr(window._viewport, '_feature_tree_widget', None)


class TestTheWindowPaintsTreeRows:

    def test_the_first_run_does_not_mark_rows(self, window):
        part = _slab(10.0)
        window._viewport.load_part(part)
        window._report_edit_debug(part_run(part))
        tree = _tree(window)
        assert tree is not None
        assert tree.edit_mark('Body') is None

    def test_an_edit_marks_the_first_divergence(self, window):
        window._viewport.load_part(_slab(20.0))
        window._report_edit_debug(part_run(_slab(10.0)))
        window._report_edit_debug(part_run(_slab(20.0)))
        tree = _tree(window)
        assert tree.edit_mark('Body') == MARK_FIRST_DIVERGENCE
        assert window._edit_debug_jump == 'Body'
        assert window._statusbar._message_clickable is True

    def test_a_click_jumps_to_the_feature(self, window):
        window._viewport.load_part(_slab(20.0))
        window._report_edit_debug(part_run(_slab(10.0)))
        window._report_edit_debug(part_run(_slab(20.0)))
        tree = _tree(window)
        selected = []
        tree.feature_selected.connect(selected.append)
        window._statusbar.message_clicked.emit()
        assert selected == ['Body']
        assert tree.selected_feature_name() == 'Body'
        assert window._viewport._focused_feature == 'Body'

    def test_new_document_clears_the_marks(self, window):
        window._viewport.load_part(_slab(20.0))
        window._report_edit_debug(part_run(_slab(10.0)))
        window._report_edit_debug(part_run(_slab(20.0)))
        window.new_document()
        tree = _tree(window)
        assert window._edit_debug_jump is None
        assert tree is None or tree.edit_mark('Body') is None

    def test_an_assembly_clears_marks_too(self, window):
        window._viewport.load_part(_slab(20.0))
        window._report_edit_debug(part_run(_slab(10.0)))
        window._report_edit_debug(part_run(_slab(20.0)))
        window._report_edit_debug(SimpleNamespace(
            part=None, assembly=object(), success=True))
        tree = _tree(window)
        assert window._edit_debug_jump is None
        assert tree.edit_mark('Body') is None


class TestAFailedRunMarksTheFeature:

    def test_a_failed_run_paints_the_red_mark(self, window):
        part = _slab(10.0)
        window._viewport.load_part(part)
        window._last_part = part
        window._report_failed_feature(failed_run('Body'))
        tree = _tree(window)
        assert tree.edit_mark('Body') == MARK_FAILED
        assert window._edit_debug_jump == 'Body'
        assert window._statusbar._message_clickable is True
        assert 'Run failed at Body' in window._statusbar._msg_label.text()

    def test_a_failed_mark_keeps_the_silent_interior(self, window):
        window._viewport.load_part(_slab_with_hole(6.0))
        window._report_edit_debug(part_run(_slab_with_hole(3.0)))
        window._report_edit_debug(part_run(_slab_with_hole(6.0)))
        window._last_part = _slab_with_hole(6.0)
        window._report_failed_feature(failed_run('Hole'))
        tree = _tree(window)
        mark = tree.edit_mark('Hole')
        assert mark is not None and mark.startswith(MARK_FAILED)
        assert window._edit_debug_jump == 'Hole'
        notice = window._statusbar._msg_label.text()
        assert 'Run failed at Hole' in notice

    def test_a_click_jumps_to_the_failed_feature(self, window):
        part = _slab_with_hole()
        window._viewport.load_part(part)
        window._last_part = part
        window._report_failed_feature(failed_run('Hole'))
        tree = _tree(window)
        selected = []
        tree.feature_selected.connect(selected.append)
        window._statusbar.message_clicked.emit()
        assert selected == ['Hole']
        assert tree.selected_feature_name() == 'Hole'
        assert window._viewport._focused_feature == 'Hole'

    def test_focus_feature_frames_the_gl_widget(self, window):
        part = _slab(10.0)
        window._viewport.load_part(part)
        framed = []

        class StubGL:
            def fit_bounds(self, lo, hi):
                framed.append((tuple(lo), tuple(hi)))
                return True

        window._viewport._gl_widget = StubGL()
        assert window._viewport.focus_feature('Body') is True
        assert window._viewport._focused_feature == 'Body'
        assert framed
        lo, hi = framed[0]
        assert hi[0] > lo[0]

    def test_activating_the_mark_focuses_the_row(self, window):
        part = _slab(10.0)
        window._viewport.load_part(part)
        window._last_part = part
        window._report_failed_feature(failed_run('Body'))
        tree = _tree(window)
        selected = []
        tree.feature_selected.connect(selected.append)
        tree.edit_mark_activated.emit('Body')
        assert selected == ['Body']
        assert tree.selected_feature_name() == 'Body'
        assert window._viewport._focused_feature == 'Body'

    def test_an_error_without_a_feature_leaves_marks_alone(self, window):
        window._viewport.load_part(_slab(20.0))
        window._report_edit_debug(part_run(_slab(10.0)))
        window._report_edit_debug(part_run(_slab(20.0)))
        window._report_failed_feature(SimpleNamespace(
            part=None, assembly=None, success=False,
            errors=['Syntax error: invalid syntax'],
            exception='SyntaxError: invalid syntax',
        ))
        tree = _tree(window)
        assert tree.edit_mark('Body') == MARK_FIRST_DIVERGENCE
        assert window._edit_debug_jump == 'Body'

    def test_it_is_called_on_a_failed_run(self):
        import inspect

        source = inspect.getsource(KenformaMainWindow._run)
        success = source.index('_report_edit_debug')
        failed = source.index('_report_failed_feature')
        assert success < failed
        between = source[success:failed]
        assert 'else:' in between, (
            '_report_failed_feature must sit on the error path, '
            'not inside the success arm'
        )
