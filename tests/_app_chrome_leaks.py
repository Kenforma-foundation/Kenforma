"""Per-test top-level leak pin for ``xdist_group('app_chrome')``.

Loaded as a pytest plugin by the l9 and oring test modules via
``pytest_plugins`` (not ``tests/conftest.py``). Each guarded test
snapshots live top-levels at **setup**. Teardown asserts no NEW
top-levels versus that snapshot **before** any restore flush in the
next test. A leak from an unmarked earlier test is already in the
snapshot, so it is not blamed on this test. A widget this test created
and did not close fails here.

``flush_pre_test_leaks`` only hides widgets that existed *before* the
current test (earlier-test leaks, marked or not). It never ``close()``s
— a dirty ``KenformaMainWindow`` would open a modal Unsaved Changes box.
"""

from __future__ import annotations

import pytest

APP_CHROME = 'app_chrome'

# Identity of wrappers is kept (a later topLevelWidgets() rebuilds them).
_CURRENT_BEFORE = None


def should_guard(item) -> bool:
    marker = item.get_closest_marker('xdist_group')
    return bool(marker and marker.args and marker.args[0] == APP_CHROME)


def widget_alive(widget) -> bool:
    try:
        widget.objectName()
    except RuntimeError:
        return False
    return True


def widget_label(widget) -> str:
    try:
        name = widget.objectName() or ''
    except RuntimeError:
        name = '<deleted>'
    return f'{type(widget).__name__}:{name}'


def live_top_levels(app=None):
    from PyQt6.QtWidgets import QApplication

    if app is None:
        app = QApplication.instance()
    if app is None:
        return []
    return [widget for widget in app.topLevelWidgets() if widget_alive(widget)]


def new_top_levels(app, baseline):
    return [
        widget for widget in live_top_levels(app)
        if not any(widget is old for old in baseline)
    ]


def assert_no_new_top_levels(app, baseline) -> None:
    leftover = new_top_levels(app, baseline)
    assert leftover == [], (
        'unexpected top-level windows survived: '
        + ', '.join(widget_label(widget) for widget in leftover)
    )


def flush_pre_test_leaks(app=None, before=None, *, held=None) -> None:
    """Hide and delete earlier-test leaks. Never ``close()`` (no modals).

    Only widgets in *before* (start of this test) that are not in *held*
    are touched. The current test's dialog is not in *before*, so it is
    left alone. Foreign leaks that predate this test are in *before*
    and are flushed so the next restore cannot polish them.
    """
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    if app is None:
        app = QApplication.instance()
    if app is None:
        return
    if before is None:
        before = _CURRENT_BEFORE or ()
    held_list = list(held if held is not None else ())
    for widget in list(before):
        if not widget_alive(widget):
            continue
        if any(widget is old for old in held_list):
            continue
        try:
            widget._dirty = False
        except (AttributeError, RuntimeError, TypeError):
            pass
        try:
            widget.setWindowModified(False)
        except (AttributeError, RuntimeError, TypeError):
            pass
        try:
            widget.hide()
        except RuntimeError:
            pass
        try:
            widget.deleteLater()
        except RuntimeError:
            pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


@pytest.fixture(autouse=True)
def app_chrome_top_level_guard(request):
    """Per-test: no NEW top-levels at teardown versus this test's setup."""
    global _CURRENT_BEFORE
    if not should_guard(request.node):
        yield
        return
    qapp = None
    if 'qapp' in request.fixturenames:
        qapp = request.getfixturevalue('qapp')
    else:
        from PyQt6.QtWidgets import QApplication
        qapp = QApplication.instance()
    if qapp is None:
        yield
        return
    _CURRENT_BEFORE = live_top_levels(qapp)
    before = list(_CURRENT_BEFORE)
    try:
        yield
        # Only windows this test created. Before any later restore flush.
        assert_no_new_top_levels(qapp, before)
    finally:
        _CURRENT_BEFORE = None
