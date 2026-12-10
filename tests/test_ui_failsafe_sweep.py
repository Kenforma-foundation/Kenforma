"""Every Ctrl+K e2e drive arms an owned failsafe that stops when it returns.

hw quick flake class (l24 #4122, l25/l23 #4178): a bare
``QTimer.singleShot(8000, failsafe)`` cannot be stopped, outlives its
drive and rejects the next test's command palette or dialog on the same
worker (``pal_visible`` False). These files now arm
``tests/_failsafe.owned_failsafe``; this file pins the sweep and the
helper. l24 inside-facing (#4122's own guard) joined once #4122 merged;
l22 component linear pattern joins here (l39_261, in place of
#4179's private copy, which the one-timeout rule now refuses); l23
delete-feature and l25 delete-component lines, fixed by #4178 with a
private copy of the helper, now use the shared one (#4263 FU-2), and
l17 drawing revision's own 5 s guard wraps the shared arm/disarm.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ._failsafe import (
    FAILSAFE_MS,
    FAILSAFE_OBJECT_NAME,
    arm_failsafe,
    disarm_failsafe,
    owned_failsafe,
)

_TESTS = Path(__file__).resolve().parent

# File -> number of e2e drives that arm ``owned_failsafe(failsafe)``.
SWEPT = {
    'test_ui_l18_clear_tolerance.py': 1,
    'test_ui_l19_clear_dialog_base.py': 2,
    'test_ui_l19_clear_dimension.py': 2,
    'test_ui_l19_clear_mate_override.py': 2,
    'test_ui_l20_delete_mate.py': 1,
    'test_ui_l21_inside_mate.py': 1,
    'test_ui_l22_component_circular_pattern.py': 1,
    'test_ui_l22_component_linear_pattern.py': 1,
    'test_ui_l22_delete_component.py': 2,
    'test_ui_l23_component_circular_skip.py': 1,
    'test_ui_l23_component_linear_grid.py': 1,
    'test_ui_l23_delete_feature.py': 1,
    'test_ui_l24_inside_facing.py': 1,
    'test_ui_l25_delete_component_lines.py': 1,
    'test_ui_l25_linear_total.py': 1,
    'test_ui_l26_clear_tolerance_copy.py': 1,
    'test_ui_l26_fix_component.py': 1,
}


def _calls(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            got = fn.attr if isinstance(fn, ast.Attribute) else getattr(
                fn, 'id', None)
            if got == name:
                yield node


def _bare_failsafes(tree):
    """``singleShot(<ms>, failsafe)`` calls: an unstoppable failsafe."""
    return [
        node.lineno for node in _calls(tree, 'singleShot')
        if len(node.args) == 2
        and isinstance(node.args[1], ast.Name)
        and node.args[1].id == 'failsafe'
    ]


def _owned_drives(tree):
    """``with owned_failsafe(failsafe):`` blocks, with their bodies."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        for item in node.items:
            call = item.context_expr
            if (isinstance(call, ast.Call)
                    and getattr(call.func, 'id', None) == 'owned_failsafe'
                    and [getattr(a, 'id', None) for a in call.args]
                    == ['failsafe']):
                out.append(node)
    return out


@pytest.mark.parametrize('name', sorted(SWEPT))
def test_drive_arms_an_owned_failsafe_not_a_bare_single_shot(name):
    tree = ast.parse((_TESTS / name).read_text(encoding='utf-8'))
    assert _bare_failsafes(tree) == []
    drives = _owned_drives(tree)
    assert len(drives) == SWEPT[name]
    for block in drives:
        # The palette key press and the pump that runs the drive sit
        # inside the block, so the failsafe is live while it runs and
        # stopped once it returns.
        body = ast.unparse(block)
        assert 'QTest.keyClick(pal._query, Qt.Key.Key_Return)' in body
        assert '_pump(qapp, ' in body


def _any_owned_with(tree):
    """``with owned_failsafe(...)`` blocks, whatever the callback is."""
    return [
        node for node in ast.walk(tree) if isinstance(node, ast.With)
        and any(isinstance(item.context_expr, ast.Call)
                and getattr(item.context_expr.func, 'id', None)
                == 'owned_failsafe' for item in node.items)
    ]


def _other_test_files():
    """Every test module but this one (which drives the helper with
    short timeouts on purpose)."""
    here = Path(__file__).name
    for path in sorted(_TESTS.glob('test_*.py')):
        if path.name != here:
            yield path, ast.parse(path.read_text(encoding='utf-8'))


def _owned_files():
    """Files with any ``with owned_failsafe(...)`` block, not only the
    literal ``owned_failsafe(failsafe)`` text (#4269 UI FU-2): a drive
    whose callback has another name is still found, and then fails the
    per-file count above, which only counts ``failsafe``."""
    return {path.name for path, tree in _other_test_files()
            if _any_owned_with(tree)}


def test_every_file_with_an_owned_drive_is_swept():
    """SWEPT is complete: a file that arms ``owned_failsafe(failsafe)``
    but is missing here would keep its drive count unpinned (#4263 FU-1)."""
    assert _owned_files() == set(SWEPT)


def test_no_test_file_sets_its_own_failsafe_timeout():
    """One timeout for every e2e failsafe (#4263 FU-2): no test module
    assigns a literal ``_FAILSAFE_MS``; importing the shared
    ``FAILSAFE_MS`` under that name is fine."""
    own = []
    for path in sorted(_TESTS.glob('test_*.py')):
        text = path.read_text(encoding='utf-8')
        if 'FAILSAFE_MS' not in text:
            continue
        for node in ast.parse(text).body:
            if (isinstance(node, (ast.Assign, ast.AnnAssign))
                    and isinstance(node.value, ast.Constant)
                    and any(getattr(t, 'id', None) == '_FAILSAFE_MS'
                            for t in (node.targets if isinstance(
                                node, ast.Assign) else [node.target]))):
                own.append(f'{path.name}:{node.lineno}')
    assert own == []


def _targets(node):
    if isinstance(node, ast.Assign):
        return node.targets
    return [node.target]


def _target_name(target):
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    return ''


def test_no_test_file_keeps_a_failsafe_timeout_under_any_name():
    """#4269 UI FU-1: the pin above keys on the literal module-level
    ``_FAILSAFE_MS``. Any scope, any name with "failsafe" in it, bound to
    a literal millisecond count (>= 1000) is a private timeout too."""
    own = []
    for path, tree in _other_test_files():
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            value = node.value
            if not (isinstance(value, ast.Constant)
                    and isinstance(value.value, int)
                    and not isinstance(value.value, bool)
                    and value.value >= 1000):
                continue
            for target in _targets(node):
                if 'failsafe' in _target_name(target).lower():
                    own.append(f'{path.name}:{node.lineno}')
    assert own == []


def test_no_test_file_passes_its_own_timeout_to_the_shared_failsafe():
    """#4269 UI FU-1: whatever a timeout is called, it cannot reach the
    shared helper. ``owned_failsafe`` and ``arm_failsafe`` take the
    callback only, so every failsafe runs on ``FAILSAFE_MS``."""
    extra = []
    for path, tree in _other_test_files():
        for name in ('owned_failsafe', 'arm_failsafe'):
            for call in _calls(tree, name):
                if len(call.args) != 1 or call.keywords:
                    extra.append(f'{path.name}:{call.lineno}')
    assert extra == []


def test_no_test_file_arms_a_bare_failsafe_anywhere():
    """A bare ``singleShot(<ms>, failsafe)`` in a file outside SWEPT
    would dodge the per-file check and keep its own timeout."""
    bare = []
    for path, tree in _other_test_files():
        bare += [f'{path.name}:{line}' for line in _bare_failsafes(tree)]
    assert bare == []


def test_helper_matches_the_4122_and_4178_failsafe():
    assert FAILSAFE_MS == 8000
    assert FAILSAFE_OBJECT_NAME == 'e2e_dialog_failsafe'


def _live(qapp):
    from PyQt6.QtCore import QTimer

    return [t for t in qapp.findChildren(QTimer, FAILSAFE_OBJECT_NAME)
            if t.isActive()]


def test_owned_failsafe_is_live_inside_and_stopped_after(qapp):
    fired = []
    before = len(_live(qapp))
    with owned_failsafe(lambda: fired.append(1)) as timer:
        assert timer.isActive() and timer.isSingleShot()
        assert timer.interval() == 8000
        assert timer.objectName() == 'e2e_dialog_failsafe'
        assert timer.parent() is qapp
        assert len(_live(qapp)) == before + 1
    assert not timer.isActive()
    assert len(_live(qapp)) == before
    assert fired == []


def test_owned_failsafe_stops_when_the_drive_raises(qapp):
    fired = []
    with pytest.raises(RuntimeError, match='drive broke'):
        with owned_failsafe(lambda: fired.append(1), timeout_ms=30) as timer:
            raise RuntimeError('drive broke')
    assert not timer.isActive()
    from PyQt6.QtTest import QTest

    QTest.qWait(120)
    assert fired == []


def test_failsafe_still_fires_when_the_drive_hangs(qapp):
    from PyQt6.QtTest import QTest

    fired = []
    with owned_failsafe(lambda: fired.append(1), timeout_ms=30):
        QTest.qWait(200)
    assert fired == [1]


def test_disarmed_failsafe_never_fires(qapp):
    from PyQt6.QtTest import QTest

    fired = []
    timer = arm_failsafe(lambda: fired.append(1), timeout_ms=30)
    disarm_failsafe(timer)
    QTest.qWait(120)
    assert fired == []
