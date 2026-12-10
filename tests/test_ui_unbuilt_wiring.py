"""
The unbuilt-features notice, wired to a run. Display tier.

``tests/test_ui_unbuilt_notice.py`` decides what the notice says and
needs no display. This checks when the window shows it, and — the part
worth reading — when it must not.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


def feature(name, kind, *, suppressed=False):
    return SimpleNamespace(name=name, kind=kind, suppressed=suppressed)


def part_run(*features, success=True):
    return SimpleNamespace(
        part=SimpleNamespace(features=list(features)),
        assembly=None, success=success, errors=[],
    )


def assembly_run(**instances):
    return SimpleNamespace(
        part=None, success=True, errors=[],
        assembly=SimpleNamespace(instances=[
            SimpleNamespace(name=name,
                            part=SimpleNamespace(features=list(features)))
            for name, features in instances.items()
        ]),
    )


class Warned:
    """Records what the error panel was asked to show."""

    def __init__(self):
        self.warnings = []

    def __call__(self, messages):
        self.warnings.append(list(messages))


class TestWhenItShows:

    def test_a_part_using_smooth_union_is_named(self, window):
        """smooth_union stays unbuilt. Union / Difference /
        Intersection left that set when Fuse / Cut / Common started
        building (Decision 9 superseded)."""
        warned = Warned()
        window._error_panel.show_warning = warned
        window._warn_about_unbuilt(part_run(feature('Blend', 'smooth_union')))
        assert len(warned.warnings) == 1
        assert 'Blend' in warned.warnings[0][0]

    def test_a_real_union_says_nothing_at_all(self, window):
        """Hour-path honesty: a Wave 209 union is a solid, not a
        stub warning. The panel must stay quiet."""
        warned = Warned()
        window._error_panel.show_warning = warned
        window._warn_about_unbuilt(part_run(feature('Join', 'union')))
        assert warned.warnings == []

    def test_a_clean_part_says_nothing_at_all(self, window):
        """Not an empty warning — no warning. A panel that turns yellow
        to say "nothing is wrong" is worse than one that stays quiet."""
        warned = Warned()
        window._error_panel.show_warning = warned
        window._warn_about_unbuilt(part_run(feature('Boss', 'extrude')))
        assert warned.warnings == []

    def test_an_assembly_is_called_an_assembly(self, window):
        warned = Warned()
        window._error_panel.show_warning = warned
        window._warn_about_unbuilt(
            assembly_run(arm=[feature('S', 'smooth_union')]))
        assert 'This assembly contains' in warned.warnings[0][0]
        assert 'arm.S' in warned.warnings[0][0]

    def test_it_reaches_the_real_panel(self, window):
        """The stub above proves the wiring; this proves the panel
        accepts what the wiring hands it, which is the half a stub
        cannot show."""
        window._warn_about_unbuilt(part_run(feature('Blend', 'smooth_union')))
        assert window._error_panel._state == 'warning'
        assert 'Blend' in window._error_panel._title.text()


class TestWhenItMustNot:

    def test_it_is_not_shown_on_a_failed_run(self, window):
        """A failed run's errors are what the user has to fix first,
        and this would replace them in the same panel. The run path
        only calls this on success; asserted here so a later edit that
        moves the call has to think about it."""
        import inspect

        source = inspect.getsource(KenformaMainWindow._run)
        call = source.index('_warn_about_unbuilt')
        guard = source.index('if result.success:')
        assert guard < call, '_warn_about_unbuilt moved out of the success arm'

    def test_a_suppressed_feature_leaves_the_panel_quiet(self, window):
        warned = Warned()
        window._error_panel.show_warning = warned
        window._warn_about_unbuilt(
            part_run(feature('Join', 'union', suppressed=True)))
        assert warned.warnings == []
