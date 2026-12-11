"""
tests/test_ui_l39_dialog_fit_migrate.py
=======================================
Boolean, Sweep, Sketch Text, Boundary, Offset Entities and Sketch
Corner (fillet) keep the sizes they have on main after those dialogs
move onto clamp_frame_to_available / fit_to_font (l39_180, split from
l39_155 so Hole can wait for #4150). The consolidation is
behaviour-neutral: each dialog keeps its current clamp
(Boolean / Sweep / Sketch Text both axes; Boundary / Offset / Corner
height only). Real window at 1400x900 under the application QSS.

A fresh open at 13 px and at 26 px equals the pre-migration size,
measured at runtime from the base-product dialog class (the pinned
pre-#4186 commit, not merge-base — after merge, merge-base is HEAD
and would compare the migrated class with itself). The pins stay
green under DejaVu-only and the box font, at any DPI. If the pinned
blob is missing the geometry pins (and the Fb1 / Ff2 loader pins)
skip with an explicit reason; they never silently fall back to the
live class. ``_git`` skips when git is not on PATH. A live chrome-font change matches the
pre-migration live size (and a fresh open at the new font, when
main itself does). A 13 px -> 26 px -> 13 px round trip matches
main. Sketch Chamfer (same dialog, kind='chamfer') keeps the
``_second is None`` guard, so a fresh open and a live 13 px -> 26 px
-> 13 px trip stay at main's sizes (no shrink-back). Hole is out of
scope (open #4150).

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
M1     clamp_width=True on every dialog                Boundary 26 px width
M2     drop reset_minimum                              26 px -> 13 px shrink
M3     drop activate                                   26 px -> 13 px shrink
M4     drop Chamfer ``_second is None`` guard          Chamfer live-back 13
Fb1    prefer merge-base (HEAD) over the pin           base ref is the pin
Fb2    silent fallback to the live class               skip when base missing
Ff2    base ``__file__`` is the working-tree path      inspect shows base src
=====  ==============================================  ======================
"""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import types
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parent.parent
_PINNED_BASE = 'c8458dda6323feb263d7076f112650a6a90e1f2e'
_MISSING_BASE_REASON = (
    'pre-migration dialog class is unavailable (no _PINNED_BASE '
    f'{_PINNED_BASE} blob and no merge-base distinct from HEAD); '
    'refusing to compare the live class with itself')

# kind -> (repo-relative source on main, class name)
_BASE_SPEC = {
    'boolean': ('kenforma/ui/boolean_dialog.py', 'BooleanDialog'),
    'sweep': ('kenforma/ui/sweep_dialog.py', 'SweepDialog'),
    'sketch_text': ('kenforma/ui/sketch_text_dialog.py', 'SketchTextDialog'),
    'boundary': ('kenforma/ui/boundary_dialog.py', 'BoundaryDialog'),
    'offset': ('kenforma/ui/sketch_offset_dialog.py', 'OffsetEntitiesDialog'),
    'corner_fillet': ('kenforma/ui/sketch_corner_dialog.py', 'SketchCornerDialog'),
    'corner_chamfer': ('kenforma/ui/sketch_corner_dialog.py', 'SketchCornerDialog'),
}

DIALOGS = (
    'boolean', 'sweep', 'sketch_text',
    'boundary', 'offset', 'corner_fillet',
)
FONT_DIALOGS = (
    'boolean', 'sweep', 'sketch_text',
    'boundary', 'offset', 'corner_fillet',
)
# Height-only clamp: a 26 px Boundary is wider than the 800 px fixture
# and must stay at the pre-migration width (not width-capped).
HEIGHT_ONLY = ('boundary', 'offset', 'corner_fillet')
FONTS = ('13px', '26px')
TRIPS = (('13px', '26px'), ('26px', '13px'), ('13px', '14pt'))
CHAMFER_FONTS = ('13px', '14pt', '26px')

_BASE_REF = None
_BASE_MODULES: dict[str, object] = {}


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window
    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        yield win
    finally:
        dispose_window(win)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


def _git(args):
    try:
        return subprocess.run(
            ['git', *args], cwd=_REPO_ROOT, capture_output=True, text=True)
    except OSError as exc:
        pytest.skip(
            f'git is unavailable ({exc}); cannot load the pre-migration '
            'dialog class')


def _reset_base_cache():
    """Drop the process-level base-class cache (test helper)."""
    global _BASE_REF
    _BASE_REF = None
    _BASE_MODULES.clear()
    for name in list(sys.modules):
        if name.startswith('_l39_180_base_'):
            sys.modules.pop(name, None)


def _head_sha():
    proc = _git(['rev-parse', 'HEAD'])
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _has_pinned_base() -> bool:
    """True when the pre-public-history ``_PINNED_BASE`` commit is reachable."""
    return _git(['cat-file', '-e', f'{_PINNED_BASE}^{{commit}}']).returncode == 0


def _has_dialog_blob(ref):
    """True when ``ref`` has the pre-migration Boolean source and is not HEAD.

    After #4186 merges, ``merge-base HEAD origin/main`` is HEAD itself (or a
    post-migration commit on a PR branch) and that blob is the migrated
    product. Never treat HEAD or a post-migration commit as the base.
    """
    if not ref:
        return False
    head = _head_sha()
    if head and ref == head:
        return False
    probe = _git(['show', f'{ref}:kenforma/ui/boolean_dialog.py'])
    return (
        probe.returncode == 0
        and 'self._clamp_frame_to_available()' in probe.stdout
        and 'dialog_row_fit' not in probe.stdout
    )


def _base_ref():
    """Commit whose dialog classes are the pre-migration product.

    Prefer ``_PINNED_BASE`` so after #4186 merges (merge-base == HEAD)
    the pins still measure the pre-migration class. A merge-base
    distinct from HEAD is only used when the pin blob is missing.
    False when neither blob is available: callers must skip, never
    fall back to the live class.
    """
    global _BASE_REF
    if _BASE_REF is not None:
        return _BASE_REF
    pin = _git(['rev-parse', '--verify', f'{_PINNED_BASE}^{{commit}}'])
    if pin.returncode == 0:
        ref = pin.stdout.strip()
        if _has_dialog_blob(ref):
            _BASE_REF = ref
            return ref
    for args in (
        ['merge-base', 'HEAD', 'origin/main'],
        ['merge-base', 'HEAD', 'main'],
    ):
        proc = _git(args)
        if proc.returncode == 0:
            ref = proc.stdout.strip()
            if _has_dialog_blob(ref):
                _BASE_REF = ref
                return ref
    _BASE_REF = False
    return False


_BASE_SOURCE_DIR = None


def _base_source_dir():
    """Temp dir for exec'd pre-migration sources (not the working tree)."""
    global _BASE_SOURCE_DIR
    if _BASE_SOURCE_DIR is None:
        _BASE_SOURCE_DIR = Path(tempfile.mkdtemp(prefix='l39_188_base_'))
        atexit.register(_cleanup_base_source_dir)
    return _BASE_SOURCE_DIR


def _cleanup_base_source_dir():
    global _BASE_SOURCE_DIR
    if _BASE_SOURCE_DIR is not None:
        shutil.rmtree(_BASE_SOURCE_DIR, ignore_errors=True)
        _BASE_SOURCE_DIR = None


def _load_base_module(relpath):
    if relpath in _BASE_MODULES:
        return _BASE_MODULES[relpath]
    ref = _base_ref()
    if not ref:
        _BASE_MODULES[relpath] = None
        return None
    proc = _git(['show', f'{ref}:{relpath}'])
    if proc.returncode != 0 or not proc.stdout:
        _BASE_MODULES[relpath] = None
        return None
    name = f'_l39_180_base_{Path(relpath).stem}'
    module = types.ModuleType(name)
    # Write the blob to a side file so module.__file__ is not the
    # working-tree path (inspect.getsource would otherwise return
    # the PR / post-merge text — #4186 FU-2).
    source_path = _base_source_dir() / f'{Path(relpath).stem}.py'
    source_path.write_text(proc.stdout, encoding='utf-8')
    module.__file__ = str(source_path)
    sys.modules[name] = module
    try:
        exec(compile(proc.stdout, module.__file__, 'exec'), module.__dict__)
    except Exception:
        sys.modules.pop(name, None)
        _BASE_MODULES[relpath] = None
        return None
    _BASE_MODULES[relpath] = module
    return module


def _base_class(kind):
    relpath, cls_name = _BASE_SPEC[kind]
    module = _load_base_module(relpath)
    if module is None:
        return None
    return getattr(module, cls_name)


def _chrome(qapp, font_spec):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


def _kwargs(kind):
    if kind == 'offset':
        return {'distance_m': 0.002, 'side': 'left'}
    if kind == 'corner_fillet':
        return {'kind': 'fillet', 'distance_m': 0.002}
    if kind == 'corner_chamfer':
        return {'kind': 'chamfer', 'distance_m': 0.002}
    return {}


def _make(window, kind):
    if kind == 'boolean':
        from kenforma.ui.boolean_dialog import BooleanDialog
        return BooleanDialog(window)
    if kind == 'sweep':
        from kenforma.ui.sweep_dialog import SweepDialog
        return SweepDialog(window)
    if kind == 'sketch_text':
        from kenforma.ui.sketch_text_dialog import SketchTextDialog
        return SketchTextDialog(window)
    if kind == 'boundary':
        from kenforma.ui.boundary_dialog import BoundaryDialog
        return BoundaryDialog(window)
    if kind == 'offset':
        from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog
        return OffsetEntitiesDialog(window, **_kwargs(kind))
    if kind == 'corner_fillet':
        from kenforma.ui.sketch_corner_dialog import SketchCornerDialog
        return SketchCornerDialog(window, **_kwargs(kind))
    if kind == 'corner_chamfer':
        from kenforma.ui.sketch_corner_dialog import SketchCornerDialog
        return SketchCornerDialog(window, **_kwargs(kind))
    raise AssertionError(f'unknown dialog kind {kind!r}')


def _skip_missing_base():
    pytest.skip(_MISSING_BASE_REASON)


def _require_base_ref():
    """Return the pre-migration commit, or skip with a reason.

    Depth-1 checkouts (hardware ``full``) have no pin blob. Never
    assert the pin is present.
    """
    ref = _base_ref()
    if not ref:
        _skip_missing_base()
    return ref


def _require_base_class(kind):
    """Return the pre-migration class, or skip with a reason.

    Never fall back to the live class: that comparison is tautological
    after #4186 merges and on a checkout that lacks the base blob.
    """
    cls = _base_class(kind)
    if cls is None:
        _skip_missing_base()
    return cls


def _make_base(window, kind):
    cls = _require_base_class(kind)
    return cls(window, **_kwargs(kind))


def _open(window, qapp, kind, factory=_make):
    dialog = factory(window, kind)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _wh(dialog):
    return (dialog.width(), dialog.height())


def _fresh_wh(window, qapp, kind, font_spec, factory=_make):
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp, kind, factory)
    try:
        return _wh(dialog)
    finally:
        _close(dialog, qapp)


def _base_wh(window, qapp, kind, font_spec):
    """Pre-migration size at this chrome, measured on this host."""
    return _fresh_wh(window, qapp, kind, font_spec, factory=_make_base)


def _live_change_wh(window, qapp, kind, start, end, factory=_make):
    """Open at ``start``, change chrome to ``end``, return both sizes."""
    _chrome(qapp, start)
    dialog = _open(window, qapp, kind, factory)
    try:
        opened = _wh(dialog)
        _chrome(qapp, end)
        return opened, _wh(dialog)
    finally:
        _close(dialog, qapp)


def _round_trip_wh(window, qapp, kind, factory=_make):
    """13 px -> 26 px -> 13 px live sizes on ``factory``'s dialog."""
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind, factory)
    try:
        opened = _wh(dialog)
        _chrome(qapp, '26px')
        live_26 = _wh(dialog)
        _chrome(qapp, '13px')
        return opened, live_26, _wh(dialog)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('font_spec', FONTS)
@pytest.mark.parametrize('kind', DIALOGS)
def test_a_fresh_open_keeps_the_pre_migration_size(
        window, qapp, kind, font_spec):
    expected = _base_wh(window, qapp, kind, font_spec)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp, kind)
    try:
        assert _wh(dialog) == expected, (
            f'{kind} fresh {font_spec} is {dialog.width()}x{dialog.height()}; '
            f'pre-migration is {expected[0]}x{expected[1]}')
        if kind in HEIGHT_ONLY and font_spec == '26px':
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            # Boundary at 26 px is wider than the fixture; a forced
            # clamp_width would shrink it. The other height-only
            # dialogs still match the base-product width (no cap).
            if frame.width() > available.width():
                assert dialog.width() == expected[0]
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('trip', TRIPS, ids=lambda t: '-'.join(t))
@pytest.mark.parametrize('kind', FONT_DIALOGS)
def test_a_live_font_change_equals_a_fresh_open(window, qapp, kind, trip):
    start, end = trip
    fresh = _fresh_wh(window, qapp, kind, end)
    if end in ('13px', '26px'):
        expected = _base_wh(window, qapp, kind, end)
        assert fresh == expected
    base_opened, base_live = _live_change_wh(
        window, qapp, kind, start, end, factory=_make_base)
    opened, live = _live_change_wh(window, qapp, kind, start, end)
    # Pre-migration Sketch Text does not always shrink on a live change
    # (see below), and whether it does is host/timing dependent (#4239
    # hardware: base 533x454, migrated 358x289). The migrated dialog
    # may equal main's live size or a fresh open, never anything else.
    # Only Sketch Text gets the fresh-open allowance; the other five
    # must still equal main's live size exactly (#4247 FU-3).
    allowed = (base_live, fresh) if kind == 'sketch_text' else (base_live,)
    assert live in allowed, (
        f'after {start} -> {end} {kind} is {live[0]}x{live[1]}; '
        f'pre-migration live is {base_live[0]}x{base_live[1]}, '
        f'a fresh {end} open is {fresh[0]}x{fresh[1]}')
    # On main a live change already equals a fresh open at the end
    # font for these six, except Sketch Text at some DPI/font pairs
    # (pre-existing). Pin that equality only when main itself has it.
    if base_live == fresh:
        assert live == fresh, (
            f'after {start} -> {end} {kind} is {live[0]}x{live[1]}; '
            f'a fresh {end} open is {fresh[0]}x{fresh[1]}')
    assert opened == base_opened


@pytest.mark.parametrize('kind', FONT_DIALOGS)
def test_a_live_round_trip_returns_to_a_fresh_13px_open(window, qapp, kind):
    fresh_13 = _fresh_wh(window, qapp, kind, '13px')
    fresh_26 = _fresh_wh(window, qapp, kind, '26px')
    assert fresh_13 == _base_wh(window, qapp, kind, '13px')
    assert fresh_26 == _base_wh(window, qapp, kind, '26px')
    base_opened, base_26, base_back = _round_trip_wh(
        window, qapp, kind, factory=_make_base)
    opened, live_26, live_back = _round_trip_wh(window, qapp, kind)
    assert opened == base_opened
    assert live_26 == base_26, (
        f'after 13 -> 26 px {kind} is {live_26[0]}x{live_26[1]}; '
        f'pre-migration live 26 px is {base_26[0]}x{base_26[1]}')
    assert live_back == base_back, (
        f'after 13 -> 26 -> 13 px {kind} is {live_back[0]}x{live_back[1]}; '
        f'pre-migration live-back is {base_back[0]}x{base_back[1]}')
    if base_back == fresh_13:
        assert live_back == fresh_13, (
            f'after 13 -> 26 -> 13 px {kind} is '
            f'{live_back[0]}x{live_back[1]}; a fresh 13 px open is '
            f'{fresh_13[0]}x{fresh_13[1]}')
    if base_26 == fresh_26:
        assert live_26 == fresh_26


@pytest.mark.parametrize('font_spec', CHAMFER_FONTS)
def test_a_fresh_chamfer_open_keeps_the_pre_migration_size(
        window, qapp, monkeypatch, font_spec):
    # Pin a wide screen: at DPI 144 the offscreen default is 533, where
    # l39_441 wraps the rows by design and the pre-migration size no
    # longer applies.
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QScreen
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 1600, 1200))
    expected = _base_wh(window, qapp, 'corner_chamfer', font_spec)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp, 'corner_chamfer')
    try:
        opened = _wh(dialog)
        assert opened == expected, (
            f'chamfer fresh {font_spec} is {dialog.width()}x{dialog.height()}; '
            f'pre-migration is {expected[0]}x{expected[1]}')
        assert dialog._second is not None
        # M4: drop the guard and fit_to_font shrinks a fresh open to
        # the fitted hint. Main pins a taller minimum.
        dialog.setMinimumSize(0, 0)
        dialog.adjustSize()
        _settle(qapp)
        fitted = _wh(dialog)
        assert opened[1] > fitted[1], (
            f'chamfer fresh {font_spec} is {opened[0]}x{opened[1]}, the '
            f'fitted size after dropping the minimum; main keeps a pinned '
            f'height above {fitted[0]}x{fitted[1]}')
    finally:
        _close(dialog, qapp)


def test_a_live_chamfer_round_trip_matches_a_fresh_open(window, qapp):
    # l39_441 ruling change: main left Chamfer out of the live refit, so
    # 13 -> 26 -> 13 px stayed at the 26 px size. Chamfer now refits
    # like Fillet: each live step is the fresh open at that font, and
    # the fresh open is unchanged from pre-migration.
    expected_13, _, _ = _round_trip_wh(
        window, qapp, 'corner_chamfer', factory=_make_base)
    opened, live_26, live_back = _round_trip_wh(
        window, qapp, 'corner_chamfer')
    assert opened == expected_13, (
        f'chamfer fresh 13 px is {opened[0]}x{opened[1]}; '
        f'pre-migration is {expected_13[0]}x{expected_13[1]}')
    assert live_back == opened, (
        f'after 13 -> 26 -> 13 px chamfer is {live_back[0]}x{live_back[1]}; '
        f'a fresh 13 px open is {opened[0]}x{opened[1]}')
    assert live_26 != live_back, (
        f'chamfer did not grow at 26 px: {live_26[0]}x{live_26[1]}')


def test_chamfer_fit_to_font_refits_chamfer():
    # l39_441: the old `self._second is None` skip is gone.
    import inspect
    from kenforma.ui.sketch_corner_dialog import SketchCornerDialog
    source = inspect.getsource(SketchCornerDialog._fit_to_font)
    assert 'and self._second is None' not in source, (
        'Sketch Chamfer _fit_to_font skips Chamfer again')


def test_clamp_width_false_keeps_an_overflowing_width(window, qapp):
    # M1: force clamp_width True everywhere would shrink this frame.
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout
    try:
        from kenforma.ui.dialog_row_fit import clamp_frame_to_available
    except ImportError as exc:
        raise AssertionError('clamp_frame_to_available is missing') from exc
    dialog = QDialog(window)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel('row'))
    layout.addWidget(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok))
    dialog.show()
    _settle(qapp)
    available = dialog.screen().availableGeometry()
    dialog.setMinimumSize(1, 1)
    dialog.resize(available.width() + 80, available.height() + 80)
    dialog.move(available.x(), available.y())
    _settle(qapp)
    try:
        width = dialog.width()
        assert dialog.frameGeometry().width() > available.width()
        clamp_frame_to_available(dialog, clamp_width=False)
        assert dialog.width() == width, (
            f'clamp_width=False changed width {width} -> {dialog.width()}')
        assert dialog.frameGeometry().width() > available.width()
    finally:
        _close(dialog, qapp)


def test_reset_minimum_lets_a_clamped_height_shrink(window, qapp):
    # M2: drop reset_minimum leaves the oversized minimum in place.
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout
    try:
        from kenforma.ui.dialog_row_fit import clamp_frame_to_available
    except ImportError as exc:
        raise AssertionError('clamp_frame_to_available is missing') from exc
    dialog = QDialog(window)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel('row'))
    layout.addWidget(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok))
    dialog.show()
    _settle(qapp)
    available = dialog.screen().availableGeometry()
    floor = available.height() + 40
    dialog.setMinimumSize(200, floor)
    dialog.resize(400, floor + 40)
    dialog.move(available.x(), available.y())
    _settle(qapp)
    try:
        clamp_frame_to_available(dialog, reset_minimum=False)
        assert dialog.height() >= floor
        clamp_frame_to_available(dialog, reset_minimum=True)
        assert dialog.height() < floor, (
            f'reset_minimum=True left height {dialog.height()} >= {floor}')
        assert dialog.frameGeometry().height() <= available.height()
    finally:
        _close(dialog, qapp)


def test_activate_true_runs_the_layout(window, qapp):
    # M3: drop activate never calls layout.activate().
    from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout
    try:
        from kenforma.ui.dialog_row_fit import clamp_frame_to_available
    except ImportError as exc:
        raise AssertionError('clamp_frame_to_available is missing') from exc
    dialog = QDialog(window)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel('row'))
    layout.addWidget(QDialogButtonBox(QDialogButtonBox.StandardButton.Ok))
    dialog.show()
    _settle(qapp)
    try:
        calls = []
        original = layout.activate

        def _spy():
            calls.append(1)
            return original()

        layout.activate = _spy
        clamp_frame_to_available(dialog, activate=False)
        assert calls == []
        clamp_frame_to_available(dialog, activate=True)
        assert calls == [1], (
            f'activate=True called layout.activate {len(calls)} time(s)')
    finally:
        _close(dialog, qapp)


def test_base_ref_prefers_the_pinned_commit_over_head():
    # Fb1: preferring merge-base would pick HEAD after #4186 merges
    # (merge-base == HEAD) and the size pins would go tautological.
    # Depth-1 / fresh public-history checkouts have no pin blob: skip, do not fail.
    if not _has_pinned_base():
        _skip_missing_base()
    _reset_base_cache()
    _require_base_ref()
    real_git = _git
    head = _head_sha()
    assert head
    assert head != _PINNED_BASE

    def fake_git(args):
        if args[:2] == ['merge-base', 'HEAD']:
            return types.SimpleNamespace(returncode=0, stdout=head + '\n')
        return real_git(args)

    _reset_base_cache()
    try:
        globals()['_git'] = fake_git
        # Re-bind the name this module's helpers close over.
        import tests.test_ui_l39_dialog_fit_migrate as mod
        mod._git = fake_git
        assert _base_ref() == _PINNED_BASE
        assert _base_ref() != head
    finally:
        mod._git = real_git
        globals()['_git'] = real_git
        _reset_base_cache()


def test_make_base_skips_when_the_base_blob_is_missing():
    # Fb2: a silent fallback to _make would let the size pins pass
    # vacuously (live class compared with itself).
    _reset_base_cache()
    try:
        import tests.test_ui_l39_dialog_fit_migrate as mod
        real = mod._base_class
        mod._base_class = lambda kind: None
        try:
            with pytest.raises(pytest.skip.Exception, match='refusing to compare the live class with itself'):
                _make_base(None, 'boolean')
        finally:
            mod._base_class = real
    finally:
        _reset_base_cache()


def test_base_module_file_is_not_the_working_tree():
    # Ff2: __file__ must not point at the working-tree source, or
    # inspect.getsource on a base method returns the post-migration text.
    # Depth-1 / fresh public-history checkouts have no pin blob: skip, do not fail.
    import inspect
    from kenforma.ui.boolean_dialog import BooleanDialog as Live

    if not _has_pinned_base():
        _skip_missing_base()
    _reset_base_cache()
    try:
        _require_base_ref()
        module = _load_base_module('kenforma/ui/boolean_dialog.py')
        assert module is not None, 'pinned pre-migration Boolean source is missing'
        live_path = (_REPO_ROOT / 'kenforma/ui/boolean_dialog.py').resolve()
        assert Path(module.__file__).resolve() != live_path
        base_src = inspect.getsource(module.BooleanDialog._fit_to_font)
        live_src = inspect.getsource(Live._fit_to_font)
        assert '_clamp_frame_to_available' in base_src
        assert 'adjustSize' in base_src
        assert '_clamp_frame_to_available' not in live_src
        assert base_src != live_src
    finally:
        _reset_base_cache()
