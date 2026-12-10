"""
tests/test_ui_l39_linked_curves.py
==================================
Ctrl+K Intersection Curve… / Silhouette Entities… — linked curves into
the open used sketch (body sources). Face Curves… is the third row of
the same module; its own pins are in tests/test_ui_l39_face_curves.py.

Pins: Sketch rows; destination is the sitting used sketch; source
bodies made before that sketch; seed from the real ``window.selection``
(non-first preselect, unknown pick refused); live ``resolve_linked_curves``
count or a plain refusal; cache-off rerun preflight before write;
Cancel / Esc write nothing; unique mnemonics; 13 → 26 → 13 live ==
fresh (no 420 px floor); note ≥ hfw and buttons clear of the body at
26 px / DPI 144 / 533 parked at the bottom edge (box and DejaVu).

Real KenformaMainWindow at 1400x900 under the application QSS. DPI 144
and DejaVu-only cells relaunch this file's own node in a subprocess
(``L39_293_CHILD``). No display marker. No widget grabs.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.sketch._linked import LinkedError  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QPen, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QLabel, QWidget,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

try:
    from kenforma.ui.product_linked_curves import (  # noqa: E402
        ALL_SUPPRESSED,
        ASSEMBLY_REFUSAL,
        CYCLE,
        FAILED,
        KEY_INTERSECTION,
        KEY_SILHOUETTE,
        KINDS,
        MISSING,
        NEED_BODY,
        NO_CURVES,
        NO_INTERSECTION,
        NO_SILHOUETTE,
        NO_SKETCH,
        NOT_CHANGED,
        NOT_USED,
        OCC_REQUIRED_PLAIN,
        ORDER,
        SOURCE_LABEL,
        SUPPRESSED,
        TITLE_INTERSECTION,
        TITLE_SILHOUETTE,
        apply_linked_to_window,
        bind_intersection,
        bind_silhouette,
        not_listed,
        plain_error_text,
        linked_preview_chains,
        preview_count,
        preview_curves,
        rebuild_failed_message,
        refusal_strings,
        seed_source,
        sketch_command_enabled,
        sketch_disabled_reason,
        source_rows,
        will_add,
    )
    from kenforma.ui.product_linked_curves_dialog import (  # noqa: E402
        LinkedCurvesDialog, open_linked,
    )
    from kenforma.ui.sketch_emit import (  # noqa: E402
        apply_linked_curve, linked_curve_call,
    )
    _API = True
except ImportError:
    _API = False
    ALL_SUPPRESSED = ''
    ASSEMBLY_REFUSAL = (
        'Intersection Curve and Silhouette Entities draw in a part sketch.')
    CYCLE = MISSING = FAILED = NEED_BODY = NO_CURVES = NO_INTERSECTION = ''
    NO_SILHOUETTE = NO_SKETCH = NOT_CHANGED = NOT_USED = ''
    OCC_REQUIRED_PLAIN = ORDER = ''
    SOURCE_LABEL = 'Source body'
    SUPPRESSED = ''
    KEY_INTERSECTION = 'sketch_intersection_curve'
    KEY_SILHOUETTE = 'sketch_silhouette'
    KINDS = ('intersection_curve', 'silhouette')
    TITLE_INTERSECTION = 'Intersection Curve…'
    TITLE_SILHOUETTE = 'Silhouette Entities…'
    apply_linked_to_window = bind_intersection = bind_silhouette = None
    not_listed = plain_error_text = preview_count = None
    rebuild_failed_message = refusal_strings = seed_source = None
    sketch_command_enabled = sketch_disabled_reason = source_rows = None
    will_add = None
    LinkedCurvesDialog = open_linked = None
    apply_linked_curve = linked_curve_call = None


REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_linked_curves_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_73_linked_curves'
CHILD = 'L39_293_CHILD'

USED = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='block')
z = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline([(z, z), (side, z), (side, side), (z, side)], name='pad')
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')

@part.sketch(part.plane_from_face('Pad.top'))
def boss_profile(sk):
    sk.polyline(
        [(z, z), (20.0 * mm, z), (20.0 * mm, 20.0 * mm), (z, 20.0 * mm)],
        name='boss',
    )
    return sk

part.extrude(boss_profile, depth=10.0 * mm, name='Boss')

@part.sketch(part.XZ_plane)
def cut_profile(sk):
    sk.polyline(
        [(z, z), (side, z), (side, 8.0 * mm), (z, 8.0 * mm)], name='cut')
    return sk

part.cut_extrude(cut_profile, depth=side, name='Cut1')
"""

IDLE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='idle')
z = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def loose(sk):
    sk.polyline([(z, z), (side, z), (side, side), (z, side)], name='box')
    return sk
"""

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-293</cachedir>
</fontconfig>
"""


def _require_api():
    assert _API, 'Intersection Curve… / Silhouette Entities… are missing on this pin'


def _plain(text: str) -> None:
    body = text or ''
    for bad in (
            'sk.', 'LinkedError', 'intersection_curve:', 'silhouette:',
            'Execution error:', 'face_curves'):
        assert bad not in body, body


def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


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


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 300):
    env = os.environ.copy()
    if dpi is None:
        env.pop('QT_FONT_DPI', None)
    else:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    if dejavu:
        conf = Path('/tmp/l39-293-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-293').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         '-p', 'no:pytestqt', '-o', 'addopts=', nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True,
        timeout=timeout)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _count_writes(window):
    writes = []
    real = window._apply_text_source_edit

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._apply_text_source_edit = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _run_part(source: str):
    result = KenformaRunner().run_source(source, '<unsaved>')
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _stub_preview(monkeypatch, n=4, err='', boss_err=''):
    boss_err = boss_err or NO_INTERSECTION.format(ident='Boss')

    def fake(_part, _kind, ident, _sketch):
        if err:
            return None, err
        if ident == 'Boss':
            return None, boss_err
        return n, ''

    def fake_curves(_part, _kind, ident, _sketch):
        got, note = fake(_part, _kind, ident, _sketch)
        if got is None:
            return None, note
        if int(got) <= 0:
            return (), NO_CURVES.format(ident=ident)
        return _stub_curves(int(got)), ''

    monkeypatch.setattr(
        'kenforma.ui.product_linked_curves.preview_count', fake)
    monkeypatch.setattr(
        'kenforma.ui.product_linked_curves.preview_curves', fake_curves)
    monkeypatch.setattr(
        'kenforma.ui.product_linked_curves_dialog.preview_curves',
        fake_curves)
    return fake


def _stub_curves(n: int) -> tuple:
    from kenforma.sketch._linked import LinkedCurve

    return tuple(
        LinkedCurve(kind='line', start=(0.0, 0.002 * k),
                    end=(0.01, 0.002 * k))
        for k in range(n))


def _stub_verify(monkeypatch, *, ok=True, error='Execution error: boom'):
    calls = []

    class _Result:
        def __init__(self, success, errors):
            self.success = success
            self.errors = errors
            self.part = object() if success else None

    def fake(text, *, file_path='<unsaved>', use_cache=False):
        calls.append({
            'text': text, 'file_path': file_path, 'use_cache': use_cache,
        })
        if ok:
            return _Result(True, ())
        return _Result(False, (error,))

    monkeypatch.setattr(
        'kenforma.ui.product_linked_curves._verify_edited_source', fake)
    return calls


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _assert_buttons_clear_of_body(dialog):
    box = dialog.findChild(QDialogButtonBox)
    box_r = _mapped_rect(box, dialog)
    body_scroll = getattr(dialog, '_body_scroll', None)
    if body_scroll is not None:
        r = _mapped_rect(body_scroll, dialog)
        assert box_r.intersected(r).isEmpty(), (box_r.getRect(), r.getRect())
        return
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None and int(scroll.height()) > 1:
        r = _mapped_rect(scroll, dialog)
        assert box_r.intersected(r).isEmpty(), (box_r.getRect(), r.getRect())


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for widget in (dialog._ok, dialog._cancel):
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert available.contains(QRect(corner, widget.size()))
        assert widget.isVisible()


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note.text(), 'expected a note'
    hfw = int(note.heightForWidth(max(int(note.width()), 1)) or 0)
    inner = dialog._note_scroll.widget()
    content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert int(note.height()) >= hfw or content_h >= hfw, (
        note.height(), content_h, hfw, note.text())
    assert int(note.maximumHeight()) >= hfw
    available = dialog.screen().availableGeometry()
    scroll = dialog._note_scroll
    top = scroll.mapToGlobal(scroll.rect().topLeft())
    assert available.contains(QRect(top, scroll.size()))


def _park_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dy = (available.y() + available.height()) - (frame.y() + frame.height())
    if dy:
        dialog.move(dialog.x(), dialog.y() + dy)
    _settle(qapp, 4)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-linked-curves.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    try:
        from kenforma.ui.theme import current_theme
        theme = current_theme()
    except Exception:
        theme = None
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    if theme is not None:
        from kenforma.ui.theme import set_current_theme
        set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


def _sit_used(window, qapp, source=USED, name='cut_profile'):
    part = _run_part(source)
    window._editor.setText(source)
    window._last_part = part
    window._viewport._part = part
    assert window._edit_feature(name) is True
    _settle(qapp, 6)
    assert window._viewport.sketch_plane is not None
    assert window._sitting_feature_pin() is not None
    return part


def _sit_idle(window, qapp):
    part = _run_part(IDLE)
    window._editor.setText(IDLE)
    window._last_part = part
    window._viewport._part = part
    window._sketch_on_standard('xy')
    _settle(qapp, 6)
    assert window._viewport.sketch_plane is not None
    return part


def _open(window, qapp, kind='intersection_curve'):
    _require_api()
    dialog = open_linked(window, kind)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _combo_index(combo, value) -> int:
    for index in range(combo.count()):
        if combo.itemData(index) == value:
            return index
    raise AssertionError(value)


# ── literals / emit (no window) ──────────────────────────────────────────

class TestLiterals:
    def test_titles_keys_and_kinds(self):
        _require_api()
        assert KINDS == ('intersection_curve', 'silhouette', 'face_curves')
        assert KEY_INTERSECTION == 'sketch_intersection_curve'
        assert KEY_SILHOUETTE == 'sketch_silhouette'
        assert TITLE_INTERSECTION == 'Intersection Curve…'
        assert TITLE_SILHOUETTE == 'Silhouette Entities…'
        assert SOURCE_LABEL == 'Source body'

    def test_refusal_strings_are_plain(self):
        _require_api()
        texts = refusal_strings()
        assert NO_SKETCH in texts and NOT_USED in texts
        assert NO_CURVES.format(ident='Pad') in texts
        assert NOT_USED == (
            'Intersection Curve and Silhouette Entities need a sketch '
            'that a feature uses.')
        assert NEED_BODY == (
            'This sketch has no body made before it. Make a solid first, '
            'then run this command again.')
        assert ALL_SUPPRESSED == (
            'Every body made before this sketch is suppressed. '
            'Unsuppress one, then run this command again.')
        assert ALL_SUPPRESSED in texts
        assert SUPPRESSED == (
            "'{ident}' is suppressed. Unsuppress it to use it here.")
        assert SUPPRESSED.format(ident='Pad') in texts
        assert OCC_REQUIRED_PLAIN == (
            'Intersection Curve and Silhouette Entities need Open CASCADE.')
        for text in texts:
            _plain(text)

    def test_plain_error_text_mappings(self):
        _require_api()
        cases = (
            ('missing_source', MISSING.format(ident='Pad')),
            ('cycle', CYCLE.format(ident='Pad')),
            ('order', ORDER.format(ident='Pad')),
            ('suppressed', SUPPRESSED.format(ident='Pad')),
            ('empty', NO_INTERSECTION.format(ident='Pad')),
            ('occ_required', OCC_REQUIRED_PLAIN),
            ('section_failed', FAILED.format(ident='Pad')),
        )
        for code, expected in cases:
            got = plain_error_text(
                LinkedError('kernel ' + code, code=code), 'Pad',
                'intersection_curve')
            assert got == expected, (code, got)
            _plain(got)
        sil = plain_error_text(
            LinkedError('sk.silhouette: x', code='empty'), 'Pad', 'silhouette')
        assert sil == NO_SILHOUETTE.format(ident='Pad')
        _plain(sil)

    def test_rebuild_failed_strips_execution_error(self):
        _require_api()
        text = rebuild_failed_message('Execution error: boom')
        assert 'Execution error:' not in text
        assert 'boom' in text
        assert 'Nothing was written.' in text
        _plain(text)

    def test_will_add_count(self):
        _require_api()
        one = will_add(1, 'Pad')
        four = will_add(4, 'Pad')
        assert one == "Adds 1 curve that follows 'Pad' when it changes."
        assert four == "Adds 4 curves that follow 'Pad' when it changes."
        _plain(one)
        _plain(four)

    def test_linked_curve_call(self):
        _require_api()
        assert linked_curve_call(
            'intersection_curve', 'Pad') == "sk.intersection_curve('Pad')"
        assert linked_curve_call(
            'silhouette', 'Boss') == "sk.silhouette('Boss')"

    def test_linked_curve_call_quotes_any_body_name(self):
        """A body name with a quote or backslash still writes valid source."""
        import ast
        for name in ("Dave's pad", 'say "hi"', 'a\\b', 'Pad'):
            for kind in KINDS:
                line = linked_curve_call(kind, name)
                call = ast.parse(line).body[0].value
                assert call.func.attr == kind
                assert ast.literal_eval(call.args[0]) == name


class TestEmit:
    def test_apply_writes_intersection(self):
        _require_api()
        edit = apply_linked_curve(
            USED, place_on_standard('xz'), 'intersection_curve', 'Pad')
        assert isinstance(edit, SourceEdit), edit
        assert "sk.intersection_curve('Pad')" in edit.text
        body = edit.text.split('def cut_profile(sk):\n', 1)[1]
        assert "sk.intersection_curve('Pad')" in body.split('return sk', 1)[0]
        assert 'Drew an intersection curve' in edit.summary

    def test_apply_writes_silhouette(self):
        _require_api()
        edit = apply_linked_curve(
            USED, place_on_standard('xz'), 'silhouette', 'Pad')
        assert isinstance(edit, SourceEdit), edit
        assert "sk.silhouette('Pad')" in edit.text
        assert 'Drew a silhouette' in edit.summary


# ── discovery / import ───────────────────────────────────────────────────

class TestDiscovery:
    def test_two_rows_one_module(self):
        _require_api()
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key, title in (
                (KEY_INTERSECTION, TITLE_INTERSECTION),
                (KEY_SILHOUETTE, TITLE_SILHOUETTE)):
            assert key in found, f'{title} is missing on this pin'
            spec = found[key].spec
            assert spec.title == title
            assert spec.group == 'Sketch'
            assert spec.contexts == frozenset(('part',))
            assert found[key].origin.endswith('.cmd_73_linked_curves')

    def test_palette_keywords(self):
        _require_api()
        found = _discovered()
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        firsts = {}
        for query, title in (
                ('intersection curve', TITLE_INTERSECTION),
                ('silhouette', TITLE_SILHOUETTE),
                ('linked curve', TITLE_INTERSECTION)):
            rows = filter_commands(query, specs)
            firsts[query] = (rows[0].title if rows else None, title)
        assert all(a == b for a, b in firsts.values()), firsts

    def test_disabled_until_used_sketch(self, window, qapp):
        _require_api()
        window._editor.setText(USED)
        _settle(qapp)
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        for key in (KEY_INTERSECTION, KEY_SILHOUETTE):
            assert found[key].disabled_reason(window) == NO_SKETCH
            assert found[key].spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_linked(window, 'intersection_curve') is None
        assert writes == []
        _sit_idle(window, qapp)
        for key in (KEY_INTERSECTION, KEY_SILHOUETTE):
            assert found[key].disabled_reason(window) == NOT_USED
            assert found[key].spec.enabled(window) is False
        _sit_used(window, qapp)
        for key in (KEY_INTERSECTION, KEY_SILHOUETTE):
            assert found[key].disabled_reason(window) == ''
            assert found[key].spec.enabled(window) is True
        asm = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _viewport=SimpleNamespace(sketch_plane=object()),
            _sitting_feature_pin=lambda: object(),
        )
        assert sketch_disabled_reason(asm) == ASSEMBLY_REFUSAL
        assert sketch_command_enabled(asm) is False


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        _require_api()
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'rows = cmd.PRODUCT_COMMANDS\n'
            'assert len(rows) == 3\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            'print("ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script], check=False,
            capture_output=True, text=True, cwd=str(REPO))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'

    def test_bind_does_not_import_dialog(self):
        _require_api()
        saved = sys.modules.pop(DIALOG, None)
        try:
            assert callable(bind_intersection(SimpleNamespace()))
            assert callable(bind_silhouette(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── source / seed ────────────────────────────────────────────────────────

class TestSource:
    def test_source_rows_before_sitting(self, window, qapp):
        _require_api()
        _sit_used(window, qapp)
        rows = source_rows(window)
        assert [value for _label, value in rows] == ['Pad', 'Boss']
        _sit_used(window, qapp, name='boss_profile')
        rows = source_rows(window)
        assert [value for _label, value in rows] == ['Pad']

    def test_empty_rows_when_sitting_first_sketch(self, window, qapp):
        _require_api()
        _sit_used(window, qapp, name='pad_profile')
        assert source_rows(window) == ()

    def test_first_sketch_empty_combo_is_need_body(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp, name='pad_profile')
        dialog = _open(window, qapp)
        try:
            assert dialog._source.count() == 0
            assert dialog._ok.isEnabled() is False
            note = dialog._error or dialog._note.text()
            assert note == NEED_BODY
            assert note != ALL_SUPPRESSED
        finally:
            _teardown(dialog)

    def test_seed_from_face_stem_non_first(self, window, qapp):
        _require_api()
        _sit_used(window, qapp)
        rows = source_rows(window)
        window.selection.replace(None, 'Pad.top')
        window.selection.add(None, 'Boss.top')
        chosen, unknown = seed_source(window, rows)
        assert (chosen, unknown) == ('Boss', '')
        window.selection.replace(None, 'Boss.top')
        window.selection.add(None, 'Pad.side_0')
        chosen, unknown = seed_source(window, rows)
        assert (chosen, unknown) == ('Pad', '')

    def test_unknown_pick_not_listed(self, window, qapp):
        _require_api()
        _sit_used(window, qapp)
        rows = source_rows(window)
        window.selection.replace(None, 'Later.top')
        chosen, unknown = seed_source(window, rows)
        assert chosen == '' and unknown == 'Later'
        text = not_listed(unknown)
        assert 'Later' in text
        _plain(text)

    def test_source_rows_skip_suppressed(self, window, qapp):
        _require_api()
        part = _sit_used(window, qapp)
        part.get_feature('Pad').suppressed = True
        rows = source_rows(window)
        assert [value for _label, value in rows] == ['Boss']
        part.get_feature('Boss').suppressed = True
        assert source_rows(window) == ()


class TestPreselect:
    def test_non_first_on_direct_open(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        window.selection.add(None, 'Boss.top')
        dialog = _open(window, qapp)
        try:
            assert dialog._source.currentData() == 'Boss'
            assert dialog._unknown == ''
        finally:
            _teardown(dialog)

    def test_non_first_via_ctrl_k(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        window.selection.add(None, 'Boss.top')
        trigger = bind_intersection(window)
        dialog = trigger()
        _settle(qapp, 6)
        try:
            assert dialog is not None
            assert dialog._source.currentData() == 'Boss'
        finally:
            _teardown(dialog)


# ── live form / apply ────────────────────────────────────────────────────

class TestLive:
    def test_ok_disabled_on_refusal(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Later.top')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled() is False
            assert 'Later' in (dialog._error or dialog._note.text())
            _plain(dialog._error)
        finally:
            _teardown(dialog)

    def test_suppressed_preselect_uses_suppressed_copy(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        part = _sit_used(window, qapp)
        part.get_feature('Pad').suppressed = True
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            assert [dialog._source.itemData(i)
                    for i in range(dialog._source.count())] == ['Boss']
            assert dialog._unknown == 'Pad'
            assert dialog._ok.isEnabled() is False
            note = dialog._error or dialog._note.text()
            assert note == SUPPRESSED.format(ident='Pad')
            assert 'not a body made before' not in note
            _plain(note)
        finally:
            _teardown(dialog)

    def test_all_earlier_bodies_suppressed_note(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        part = _sit_used(window, qapp)
        part.get_feature('Pad').suppressed = True
        part.get_feature('Boss').suppressed = True
        dialog = _open(window, qapp)
        try:
            assert dialog._source.count() == 0
            assert dialog._ok.isEnabled() is False
            note = dialog._error or dialog._note.text()
            assert note == ALL_SUPPRESSED
            assert note != NEED_BODY
            _plain(note)
        finally:
            _teardown(dialog)

    def test_will_add_keeps_ok_on(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            assert dialog._source.currentData() == 'Pad'
            assert dialog._ok.isEnabled()
            assert dialog._note.text() == will_add(4, 'Pad')
            assert dialog._error == ''
        finally:
            _teardown(dialog)

    def test_zero_count_disables_ok(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=0)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled() is False
            assert dialog._error == NO_CURVES.format(ident='Pad')
            assert dialog._note.text() == NO_CURVES.format(ident='Pad')
            _plain(dialog._error)
        finally:
            _teardown(dialog)

    def test_note_body_name_is_plain_text(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp)
        dialog = _open(window, qapp)
        try:
            ident = '<b>'
            dialog.set_status(will_add(4, ident), informational=True)
            _settle(qapp)
            assert dialog._note.textFormat() == Qt.TextFormat.PlainText
            assert ident in dialog._note.text()
            assert dialog._note.text() == will_add(4, ident)
        finally:
            _teardown(dialog)

    def test_live_refresh_on_source_change(self, window, qapp, monkeypatch):
        _require_api()
        calls = []

        def fake(_part, kind, ident, _sketch):
            calls.append((kind, ident))
            if ident == 'Boss':
                return None, NO_INTERSECTION.format(ident='Boss')
            return _stub_curves(4), ''

        monkeypatch.setattr(
            'kenforma.ui.product_linked_curves_dialog.preview_curves', fake)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            dialog._source.setCurrentIndex(_combo_index(dialog._source, 'Boss'))
            _settle(qapp, 4)
            assert ('intersection_curve', 'Boss') in calls
            assert dialog._ok.isEnabled() is False
            assert dialog._error == NO_INTERSECTION.format(ident='Boss')
            _plain(dialog._error)
        finally:
            _teardown(dialog)

    def test_unknown_pick_dropped_when_user_picks_row(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Later.top')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled() is False
            dialog._source.setCurrentIndex(_combo_index(dialog._source, 'Pad'))
            dialog._source.activated.emit(dialog._source.currentIndex())
            _settle(qapp, 4)
            assert dialog._unknown == ''
            assert dialog._ok.isEnabled()
            assert dialog._note.text() == will_add(4, 'Pad')
        finally:
            _teardown(dialog)


class TestApply:
    def test_ok_writes_once_after_cache_off_preflight(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        calls = _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp, 6)
            assert calls and calls[0]['use_cache'] is False
            assert len(writes) == 1
            assert "sk.intersection_curve('Pad')" in window._editor.text()
            assert window._editor.text() != before
        finally:
            _teardown(dialog)

    def test_preflight_failure_writes_nothing(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _stub_verify(monkeypatch, ok=False, error='Execution error: boom')
        _sit_used(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        refused = apply_linked_to_window(window, 'intersection_curve', 'Pad')
        assert isinstance(refused, Refusal)
        assert 'Execution error:' not in str(refused)
        assert 'boom' in str(refused)
        assert writes == []
        assert window._editor.text() == before
        _plain(str(refused))

    def test_not_changed_when_apply_does_not_stick(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window._apply_text_source_edit = lambda *_a, **_k: None
        refused = apply_linked_to_window(window, 'intersection_curve', 'Pad')
        assert isinstance(refused, Refusal)
        assert str(refused) == NOT_CHANGED
        _plain(str(refused))

    def test_empty_ident_is_need_body(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        writes = _count_writes(window)
        refused = apply_linked_to_window(window, 'intersection_curve', '')
        assert isinstance(refused, Refusal)
        assert str(refused) == NEED_BODY
        assert writes == []
        _plain(str(refused))

    def test_zero_count_apply_writes_nothing(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=0)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        writes = _count_writes(window)
        refused = apply_linked_to_window(window, 'intersection_curve', 'Pad')
        assert isinstance(refused, Refusal)
        assert str(refused) == NO_CURVES.format(ident='Pad')
        assert writes == []
        _plain(str(refused))


class TestCancel:
    def test_cancel_writes_nothing(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._cancel.click()
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
        finally:
            _teardown(dialog)

    def test_escape_writes_nothing(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
        finally:
            _teardown(dialog)


class TestMnemonics:
    def test_source_body_unique(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp)
        dialog = _open(window, qapp)
        try:
            labels = [
                lb for lb in dialog.findChildren(QLabel) if lb.buddy() is not None]
            assert len(labels) == 1
            assert labels[0].text() == '&' + SOURCE_LABEL
            keys = [QKeySequence.mnemonic(labels[0].text()).toString()]
            assert keys[0]
            for button in (dialog._ok, dialog._cancel):
                seq = QKeySequence.mnemonic(button.text())
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert len(keys) == len(set(keys)), keys
        finally:
            _teardown(dialog)


class TestFirstShow:
    def test_informational_note_does_not_overlap_buttons(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        _sit_used(window, qapp)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._note_scroll is not None
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)


# ── typography / on-screen ───────────────────────────────────────────────

def _live_equals_fresh(window, qapp, monkeypatch):
    _stub_preview(monkeypatch, n=4)
    _sit_used(window, qapp)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13 = fresh('13px')
    fresh_26 = fresh('26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width(), (
            f'after 13 -> 26 px is {dialog.width()}x{dialog.height()}; '
            f'a fresh 26 px open is {fresh_26.width()}x{fresh_26.height()}')
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (
            f'after 13 -> 26 -> 13 px is '
            f'{dialog.width()}x{dialog.height()}; a fresh 13 px open is '
            f'{fresh_13.width()}x{fresh_13.height()}')
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    def test_live_13_26_13_this_cell(self, window, qapp, monkeypatch):
        _require_api()
        _live_equals_fresh(window, qapp, monkeypatch)

    def test_live_13_26_13_dejavu(self, window, qapp, monkeypatch, request):
        _require_api()
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh(window, qapp, monkeypatch)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _stub_preview(monkeypatch, n=4)
    _sit_used(window, qapp)
    _chrome(qapp, '26px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if live_grow:
            dialog._source.setCurrentIndex(
                _combo_index(dialog._source, 'Boss'))
            _settle(qapp, 8)
            assert NO_INTERSECTION.format(ident='Boss') in (
                dialog._error or dialog._note.text())
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            for text in refusal_strings():
                dialog.set_status(text)
                _park_bottom(dialog, qapp)
                _settle(qapp, 4)
                _plain(dialog._error or dialog._note.text())
                _assert_note_reaches_hfw(dialog)
                _assert_buttons_clear_of_body(dialog)
                _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    def test_notes_stay_inside_available_box(
            self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)

    def test_notes_stay_inside_available_dejavu(
            self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)


class TestLiveGrow:
    def test_live_grow_box_dpi144(
            self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)

    def test_live_grow_dejavu_dpi144(
            self, window, qapp, monkeypatch, request):
        _require_api()
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)


# ── #4306 follow-ups: viewport ghost, derived styling, title / apply pins ──


def _install_overlay(window, monkeypatch):
    """A real SketchOverlay behind the GL-less viewport (no GL context)."""
    from kenforma.ui.sketch_overlay import SketchOverlay

    gl = QWidget()
    gl._overlay = SketchOverlay()
    monkeypatch.setattr(window._viewport, '_gl_widget', gl, raising=False)
    window._l39_fu_gl = gl
    return gl._overlay


def _ghost(window):
    overlay = window._viewport._sketch_overlay()
    assert overlay is not None, 'no sketch overlay on the sitting viewport'
    return overlay


class TestGhost:
    """FU-3: OK's curves show as a dashed ghost before anything is written."""

    def test_valid_preview_shows_the_ghost(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=3)
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        before = window._editor.text()
        dialog = _open(window, qapp)
        try:
            assert dialog._note.text() == will_add(3, 'Pad')
            ghost = _ghost(window).linked_preview
            assert ghost == linked_preview_chains(_stub_curves(3))
            assert len(ghost) == 3
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_refusal_clears_the_ghost(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=3)
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            assert _ghost(window).linked_preview
            row = dialog._source.findData('Boss')
            assert row >= 0
            dialog._source.setCurrentIndex(row)
            _settle(qapp)
            assert dialog._error
            assert _ghost(window).linked_preview == ()
        finally:
            _teardown(dialog)

    def test_zero_count_shows_no_ghost(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=0)
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        dialog = _open(window, qapp)
        try:
            assert dialog._error == NO_CURVES.format(ident='Pad')
            assert _ghost(window).linked_preview == ()
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ['cancel', 'escape', 'ok'])
    def test_close_clears_the_ghost(self, window, qapp, monkeypatch, how):
        _require_api()
        _stub_preview(monkeypatch, n=2)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            assert _ghost(window).linked_preview
            if how == 'cancel':
                dialog._cancel.click()
            elif how == 'escape':
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            else:
                dialog._ok.click()
            _settle(qapp, 6)
            assert _ghost(window).linked_preview == ()
        finally:
            _teardown(dialog)


class TestPreviewChains:
    """FU-3 sampler: every LinkedCurve kind becomes a UV polyline in SI."""

    def test_every_kind_samples(self):
        _require_api()
        import math

        from kenforma.sketch._linked import LinkedCurve

        curves = (
            LinkedCurve(kind='line', start=(0.0, 0.0), end=(0.01, 0.0)),
            LinkedCurve(kind='arc', center=(0.0, 0.0), radius=0.01,
                        start_angle=0.0, sweep=math.pi / 2),
            LinkedCurve(kind='circle', center=(0.0, 0.0), radius=0.005),
            LinkedCurve(kind='ellipse', center=(0.0, 0.0), major=0.02,
                        minor=0.01, angle=0.3),
            LinkedCurve(kind='bspline',
                        poles=((0.0, 0.0), (0.01, 0.01), (0.02, 0.0)),
                        knots=(0.0, 1.0), multiplicities=(3, 3), degree=2),
            LinkedCurve(kind='polyline',
                        points_si=((0.0, 0.0), (0.01, 0.0), (0.01, 0.01)),
                        closed=True),
        )
        chains = linked_preview_chains(curves)
        assert len(chains) == 6
        line, arc, circle, ellipse, spline, poly = chains
        assert line == ((0.0, 0.0), (0.01, 0.0))
        assert arc[0] == pytest.approx((0.01, 0.0))
        assert arc[-1] == pytest.approx((0.0, 0.01), abs=1e-12)
        assert len(circle) > 8 and circle[0] == pytest.approx(
            circle[-1], abs=1e-12)
        assert max(math.hypot(*p) for p in ellipse) == pytest.approx(
            0.02, rel=1e-3)
        assert spline[0] == pytest.approx((0.0, 0.0), abs=1e-12)
        assert spline[-1] == pytest.approx((0.02, 0.0), abs=1e-12)
        assert len(spline) > 3
        assert poly == ((0.0, 0.0), (0.01, 0.0), (0.01, 0.01), (0.0, 0.0))

    def test_bad_curve_is_skipped_not_raised(self):
        _require_api()
        from kenforma.sketch._linked import LinkedCurve

        chains = linked_preview_chains((
            LinkedCurve(kind='line', start=(), end=()),
            LinkedCurve(kind='line', start=(0.0, 0.0), end=(0.01, 0.0)),
        ))
        assert chains == (((0.0, 0.0), (0.01, 0.0)),)

    def test_preview_count_wraps_preview_curves(self, monkeypatch):
        _require_api()
        monkeypatch.setattr(
            'kenforma.sketch._linked.resolve_linked_curves',
            lambda *a, **k: _stub_curves(5))
        found, note = preview_curves(None, 'intersection_curve', 'Pad', None)
        assert note == '' and len(found) == 5
        assert preview_count(None, 'intersection_curve', 'Pad', None) == (5, '')
        monkeypatch.setattr(
            'kenforma.sketch._linked.resolve_linked_curves',
            lambda *a, **k: ())
        assert preview_curves(None, 'intersection_curve', 'Pad', None) == (
            (), NO_CURVES.format(ident='Pad'))
        assert preview_count(None, 'intersection_curve', 'Pad', None) == (
            0, NO_CURVES.format(ident='Pad'))


def _linked_sketch():
    from kenforma.part import Material, Part
    from kenforma.sketch._linked import (
        LinkedCurve, LinkedSource, intersection_curve_into,
    )
    from kenforma.units import UnitSystem, mm

    part = Part(name='linked_pen', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        sk.line(a, b, name='L1')
        return sk

    sketch = profile()
    (linked,) = intersection_curve_into(sketch, LinkedSource(
        kind='body', identifier='Pad',
        curves=(LinkedCurve(kind='line', start=(0.0, 0.01),
                            end=(0.01, 0.01)),)))
    return sketch, linked


def _pen_rgba(pen):
    c = pen.color()
    return (c.red(), c.green(), c.blue(), c.alpha())


class TestDerivedPen:
    """FU-4: a linked curve draws in reference ink, never a DOF colour."""

    def _overlay(self):
        from kenforma.ui.sketch_overlay import SketchOverlay

        overlay = SketchOverlay()
        overlay.resize(400, 300)
        return overlay

    def test_linked_curve_is_solid_reference_ink(self, qapp):
        _require_api()
        from kenforma.ui.sketch_entity_feedback import NORMAL_STROKE_WIDTH
        from kenforma.ui.sketch_overlay import sketch_color

        sketch, linked = _linked_sketch()
        assert linked.link_kind and linked.link_source == 'Pad'
        overlay = self._overlay()
        try:
            pen = overlay._entity_pen(sketch, linked, suppressed=False)
            ink = sketch_color('driven')
            assert _pen_rgba(pen) == (
                ink.red(), ink.green(), ink.blue(), ink.alpha())
            assert pen.widthF() == NORMAL_STROKE_WIDTH
            assert pen.style() == Qt.PenStyle.SolidLine
            plain = overlay._entity_pen(
                sketch, sketch.get_entity('L1'), suppressed=False)
            assert _pen_rgba(plain) != _pen_rgba(pen)
        finally:
            overlay.deleteLater()

    def test_selection_still_wins(self, qapp):
        _require_api()
        from kenforma.ui.sketch_overlay import _SKETCH_RGBA

        sketch, linked = _linked_sketch()
        overlay = self._overlay()
        try:
            overlay.set_selected_names([linked.name])
            pen = overlay._entity_pen(sketch, linked, suppressed=False)
            assert _pen_rgba(pen) == _SKETCH_RGBA['selected']
        finally:
            overlay.deleteLater()

    def test_suppressed_sketch_stays_inactive(self, qapp):
        _require_api()
        from kenforma.ui.sketch_overlay import sketch_color

        sketch, linked = _linked_sketch()
        overlay = self._overlay()
        try:
            pen = overlay._entity_pen(sketch, linked, suppressed=True)
            plain = overlay._entity_pen(
                sketch, sketch.get_entity('L1'), suppressed=True)
            ink = sketch_color('driven')
            assert _pen_rgba(pen) != (
                ink.red(), ink.green(), ink.blue(), ink.alpha())
            assert _pen_rgba(pen) == _pen_rgba(plain)
        finally:
            overlay.deleteLater()


class TestTitleAndApplyNote:
    """#4306 UI MEDIUMs: E1/E2 title ellipsis, Z4 specific apply refusal."""

    @pytest.mark.parametrize('kind,title', [
        ('intersection_curve', 'Intersection Curve'),
        ('silhouette', 'Silhouette Entities'),
    ])
    def test_title_and_note_name_drop_the_ellipsis(
            self, window, qapp, monkeypatch, kind, title):
        _require_api()
        _stub_preview(monkeypatch, n=2)
        _sit_used(window, qapp)
        dialog = _open(window, qapp, kind=kind)
        try:
            assert dialog.windowTitle() == title
            assert dialog._note.accessibleName() == title + ' status'
        finally:
            _teardown(dialog)

    def test_apply_returns_the_preview_error(self, window, qapp, monkeypatch):
        _require_api()
        err = 'Pad is made after this sketch. Pick a body made before it.'
        _stub_preview(monkeypatch, err=err)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        writes = _count_writes(window)
        refused = apply_linked_to_window(window, 'intersection_curve', 'Pad')
        assert isinstance(refused, Refusal)
        assert str(refused) == err
        assert str(refused) != NO_CURVES.format(ident='Pad')
        assert writes == []


class TestOccLive:
    """Unstubbed: the real resolve feeds the note, the ghost and the pen.

    QA2 FU-7: a preview_count mutant that always returns zero survives
    the stubbed pins. Needs Open CASCADE; skipped where it is absent.
    """

    def test_real_preview_note_ghost_and_linked_pen(
            self, window, qapp, monkeypatch):
        _require_api()
        pytest.importorskip('OCC')
        from kenforma.ui.product_linked_curves import (
            current_part, sitting_live_sketch,
        )
        from kenforma.ui.sketch_overlay import sketch_color

        _sit_used(window, qapp)
        _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        curves, err = preview_curves(
            current_part(window), 'intersection_curve', 'Pad',
            sitting_live_sketch(window))
        assert err == '' and len(curves) > 0
        assert preview_count(
            current_part(window), 'intersection_curve', 'Pad',
            sitting_live_sketch(window)) == (len(curves), '')
        dialog = _open(window, qapp)
        try:
            assert dialog._note.text() == will_add(len(curves), 'Pad')
            assert dialog._ok.isEnabled()
            ghost = _ghost(window).linked_preview
            assert ghost == linked_preview_chains(curves)
            assert len(ghost) == len(curves)
            for chain in ghost:
                for u, v in chain:
                    assert -1e-6 <= u <= 0.040 + 1e-6
                    assert -1e-6 <= v <= 0.008 + 1e-6
        finally:
            _teardown(dialog)

        sketch = sitting_live_sketch(window)
        from kenforma.sketch._linked import LinkedSource, intersection_curve_into

        made = intersection_curve_into(sketch, LinkedSource(
            kind='body', identifier='Pad', curves=tuple(curves)))
        ink = sketch_color('driven')
        overlay = _ghost(window)
        for entity in made:
            pen = overlay._entity_pen(sketch, entity, suppressed=False)
            assert _pen_rgba(pen) == (
                ink.red(), ink.green(), ink.blue(), ink.alpha())


class TestSingleResolve:
    """OK reuses the live note's resolve; the kernel is not asked twice."""

    def test_open_then_ok_resolves_once(self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        seen = []
        from kenforma.ui import product_linked_curves as plc
        from kenforma.ui import product_linked_curves_dialog as pld

        inner_curves = pld.preview_curves
        inner_count = plc.preview_count

        def counting_curves(*args):
            seen.append('curves')
            return inner_curves(*args)

        def counting_count(*args):
            seen.append('count')
            return inner_count(*args)

        monkeypatch.setattr(pld, 'preview_curves', counting_curves)
        monkeypatch.setattr(plc, 'preview_count', counting_count)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            opened = len(seen)
            assert opened >= 1
            dialog._ok.click()
            _settle(qapp, 6)
            assert len(writes) == 1
            assert len(seen) == opened
        finally:
            _teardown(dialog)

    def test_direct_apply_still_resolves(self, window, qapp, monkeypatch):
        _require_api()
        fake = _stub_preview(monkeypatch, n=0)
        seen = []
        from kenforma.ui import product_linked_curves as plc

        def counting_count(*args):
            seen.append(args[2])
            return fake(*args)

        monkeypatch.setattr(plc, 'preview_count', counting_count)
        _sit_used(window, qapp)
        refused = apply_linked_to_window(window, 'intersection_curve', 'Pad')
        assert isinstance(refused, Refusal)
        assert seen == ['Pad']

    @pytest.mark.parametrize('edit', ['ident', 'part', 'source', 'sketch'])
    def test_model_edit_before_ok_resolves_again(
            self, window, qapp, monkeypatch, edit):
        """#4308 LOW FU: the cache is keyed on more than the pick, so a
        model edit between the last refresh and OK is resolved afresh."""
        _require_api()
        _stub_preview(monkeypatch, n=4)
        seen = []
        from kenforma.ui import product_linked_curves as plc
        from kenforma.ui import product_linked_curves_dialog as pld

        inner_count = plc.preview_count

        def counting_count(*args):
            seen.append(args[2])
            return inner_count(*args)

        monkeypatch.setattr(plc, 'preview_count', counting_count)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            pick = 'Pad'
            if edit == 'ident':
                pick = 'Boss'
            elif edit == 'part':
                monkeypatch.setattr(pld, 'current_part', lambda w: object())
            elif edit == 'source':
                monkeypatch.setattr(
                    pld, 'current_source',
                    lambda w: plc.current_source(w) + '\n# edited\n')
            else:
                monkeypatch.setattr(
                    pld, 'sitting_live_sketch', lambda w: object())
            assert seen == []
            dialog._apply(pick)
            assert seen == [pick]
        finally:
            _teardown(dialog)

    def test_unchanged_model_reuses_the_resolve(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=4)
        seen = []
        from kenforma.ui import product_linked_curves as plc

        inner_count = plc.preview_count

        def counting_count(*args):
            seen.append(args[2])
            return inner_count(*args)

        monkeypatch.setattr(plc, 'preview_count', counting_count)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        window.selection.replace(None, 'Pad.top')
        dialog = _open(window, qapp)
        try:
            dialog._apply('Pad')
            assert seen == []
        finally:
            _teardown(dialog)


class _Painter:
    def __init__(self):
        self.pens, self.lines = [], 0

    def setPen(self, pen):
        self.pens.append(QPen(pen))

    def setBrush(self, _brush):
        pass

    def pen(self):
        return self.pens[-1] if self.pens else QPen()

    def drawLine(self, *_a):
        self.lines += 1

    def fillRect(self, *_a):
        # A curve collapsed to one pixel is one filled mark (#4344 FU).
        self.lines += 1

    def drawPolyline(self, poly):
        # A real painter paints nothing for a polyline of identical
        # points (#4337 UI r756_ M1), so neither does the fake.
        if len({(point.x(), point.y()) for point in poly}) > 1:
            self.lines += 1


class TestGhostSlot:
    """#4308 LOW FU: the linked ghost has its own dashed sage slot."""

    CHAIN = (((0.0, 0.0), (0.01, 0.0)),)

    def _draw(self, monkeypatch, which):
        from kenforma.ui import sketch_draw
        from kenforma.ui import sketch_overlay as so

        overlay = so.SketchOverlay()
        monkeypatch.setattr(so, '_project', lambda *a: (1.0, 2.0))
        monkeypatch.setattr(
            sketch_draw, 'world_from_uv', lambda f, u, v: (u, v, 0.0))
        overlay._active_frame = object()
        getattr(overlay, 'set_%s_preview' % which)(self.CHAIN)
        painter = _Painter()
        overlay._draw_offset_preview(painter, None, 100, 100)
        overlay._draw_linked_preview(painter, None, 100, 100)
        overlay.deleteLater()
        return painter

    @pytest.mark.parametrize('which,key', [
        ('linked', 'driven'), ('offset', 'active')])
    def test_each_ghost_draws_dashed_in_its_ink(
            self, qapp, monkeypatch, which, key):
        _require_api()
        from kenforma.ui.sketch_overlay import sketch_color

        painter = self._draw(monkeypatch, which)
        assert len(painter.pens) == 1
        assert painter.lines == 1
        ink = sketch_color(key)
        pen = painter.pens[0]
        assert _pen_rgba(pen) == (
            ink.red(), ink.green(), ink.blue(), ink.alpha())
        assert pen.style() == Qt.PenStyle.DashLine
        assert pen.widthF() == 1.5

    def test_paint_draws_the_linked_ghost(self, qapp, monkeypatch):
        _require_api()
        from kenforma.ui import sketch_overlay as so

        overlay = so.SketchOverlay()
        overlay.resize(100, 100)
        called = []
        for name in dir(so.SketchOverlay):
            if name.startswith('_draw_'):
                setattr(overlay, name,
                        lambda *a, _n=name: called.append(_n))
        monkeypatch.setattr(so, '_build_projection', lambda *a: None)
        overlay._enabled = True
        overlay._camera = object()
        overlay._active_frame = object()
        overlay.set_linked_preview(self.CHAIN)
        try:
            overlay._paint_labels(None)
            assert '_draw_linked_preview' in called
            assert called.index('_draw_linked_preview') > called.index(
                '_draw_offset_preview')
        finally:
            overlay.deleteLater()

    def test_sketch_frame_change_clears_the_linked_ghost(self, qapp):
        _require_api()
        from kenforma.ui.sketch_overlay import SketchOverlay

        overlay = SketchOverlay()
        try:
            for reset in ('clear', 'clear_sketch_frame'):
                overlay.set_linked_preview(self.CHAIN)
                assert overlay.linked_preview
                getattr(overlay, reset)()
                assert overlay.linked_preview == (), reset
        finally:
            overlay.deleteLater()

    def test_init_assigns_the_linked_slot(self, qapp):
        _require_api()
        from kenforma.ui.sketch_overlay import SketchOverlay

        overlay = SketchOverlay()
        try:
            # Own attribute from __init__, not the getattr default.
            assert vars(overlay)['_linked_preview'] == ()
        finally:
            overlay.deleteLater()

    def test_paint_guard_lets_a_lone_linked_ghost_through(
            self, qapp, monkeypatch):
        _require_api()
        from kenforma.ui import sketch_overlay as so

        overlay = so.SketchOverlay()
        overlay.resize(100, 100)
        called = []
        for name in dir(so.SketchOverlay):
            if name.startswith('_draw_'):
                setattr(overlay, name,
                        lambda *a, _n=name: called.append(_n))
        monkeypatch.setattr(so, '_build_projection', lambda *a: None)
        overlay._enabled = True
        overlay._camera = object()
        # Nothing else on the overlay: only the linked slot is set.
        assert overlay._part is None and overlay._active_frame is None
        assert overlay.offset_preview == ()
        overlay.set_linked_preview(self.CHAIN)
        try:
            overlay._paint_labels(None)
            assert '_draw_linked_preview' in called
        finally:
            overlay.deleteLater()

    @pytest.mark.parametrize(
        'how', ['cancel', 'escape', 'window_close', 'ok'])
    def test_closing_leaves_an_offset_ghost_alone(
            self, window, qapp, monkeypatch, how):
        _require_api()
        _stub_preview(monkeypatch, n=2)
        _stub_verify(monkeypatch, ok=True)
        _sit_used(window, qapp)
        overlay = _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        overlay.set_offset_preview(self.CHAIN)
        dialog = _open(window, qapp)
        try:
            assert overlay.linked_preview
            assert overlay.offset_preview == self.CHAIN
            if how == 'cancel':
                dialog._cancel.click()
            elif how == 'escape':
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            elif how == 'window_close':
                dialog.close()
            else:
                dialog._ok.click()
            _settle(qapp, 6)
            assert overlay.linked_preview == ()
            assert overlay.offset_preview == self.CHAIN
        finally:
            _teardown(dialog)

    def test_zero_count_leaves_an_offset_ghost_alone(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=0)
        _sit_used(window, qapp)
        overlay = _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        overlay.set_offset_preview(self.CHAIN)
        dialog = _open(window, qapp)
        try:
            assert dialog._error == NO_CURVES.format(ident='Pad')
            assert not dialog._ok.isEnabled()
            assert overlay.linked_preview == ()
            assert overlay.offset_preview == self.CHAIN
        finally:
            _teardown(dialog)

    def test_refused_repick_leaves_an_offset_ghost_alone(
            self, window, qapp, monkeypatch):
        _require_api()
        _stub_preview(monkeypatch, n=2)
        _sit_used(window, qapp)
        overlay = _install_overlay(window, monkeypatch)
        window.selection.replace(None, 'Pad.top')
        overlay.set_offset_preview(self.CHAIN)
        dialog = _open(window, qapp)
        try:
            assert overlay.linked_preview
            row = dialog._source.findData('Boss')
            assert row >= 0
            dialog._source.setCurrentIndex(row)
            _settle(qapp)
            assert dialog._error == NO_INTERSECTION.format(ident='Boss')
            assert not dialog._ok.isEnabled()
            assert overlay.linked_preview == ()
            assert overlay.offset_preview == self.CHAIN
        finally:
            _teardown(dialog)
