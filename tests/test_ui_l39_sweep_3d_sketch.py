"""
Ctrl+K Swept Boss Along 3D Sketch\u2026 (l39_675): SolidWorks' Swept Boss with a
Circular Profile along a 3D sketch, over the shipped ``Part.sweep(
path_feature=...)``, on a real KenformaMainWindow (no GL). Pins:
discovery, palette leads and the MOVED table, the path seeded from the
real ``window.selection`` (non-first preselect), plain refusals with OK
off, the kernel check, one-write / one-undo round trip, the OCC volume of
the written rod and tube, rollback, Cancel / Esc, import hygiene, unique
mnemonics, font refit with painted one-line captions and numeric cells,
DPI 144 / 533x533 fit cells (relaunched via ``L39_675_CHILD`` with an
explicit DejaVu-sans-only FONTCONFIG_FILE), pairwise widget non-intersection
on a fresh open and filled, and a 36-char typed name that scrolls inside
the field without widening the dialog.
"""

from __future__ import annotations

import math
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands  # noqa: E402
from kenforma.ui.product_command_loader import (  # noqa: E402
    _clear_product_command_cache,
    discover_product_commands,
)

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QFontMetricsF, QImage, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QLineEdit, QPushButton, QStyle,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_sweep_3d_sketch as M  # noqa: E402
import kenforma.ui.product_sweep_3d_sketch_dialog as D  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CMD_MODULE = 'kenforma.ui.product_commands.cmd_96_sweep_3d_sketch'
CHILD = 'L39_675_CHILD'
TITLE = 'Swept Boss Along 3D Sketch\u2026'
LEADS = ('swept', 'swept boss', 'sweep along', 'sweep along 3d sketch',
         'circular profile', 'tube along path', 'wire along 3d sketch')
KEEP = (('sweep', 'Sweep\u2026'), ('swe', 'Sweep\u2026'), ('3d sketch', '3D Sketch\u2026'),
        ('path', 'Hour path'), ('bolt', 'Bolt\u2026'))
# Open sibling commands left out of the sweep so MOVED is measured against
# main alone. cmd_90 (Insert Block) and cmd_93 (Style Spline) are on main
# and stay in the baseline; 't b' does not move (Insert Block leads it).
OPEN_SIBLINGS = ('cmd_91_', 'cmd_94_', 'cmd_95_', 'cmd_97_')
MOVED = {
    'alo': 'Path Mate\u2026',
    'alon': 'Path Mate\u2026',
    'along': 'Path Mate\u2026',
    'lon': 'Path Mate\u2026',
    'long': 'Path Mate\u2026',
    'ong': 'Path Mate\u2026',
    't bo': 'Bolt\u2026',
}
LEG = (40.0, 30.0, 25.0)
SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='frame')

sketch3d1 = part.sketch_3d(name='Sketch3D1')
sketch3d1_points = [sketch3d1.point(xyz) for xyz in [
    (0 * mm, 0 * mm, 0 * mm),
    (40 * mm, 0 * mm, 0 * mm),
    (40 * mm, 0 * mm, 30 * mm),
    (40 * mm, 25 * mm, 30 * mm),
]]
sketch3d1_lines = [sketch3d1.line(a, b)
                   for a, b in zip(sketch3d1_points, sketch3d1_points[1:])]
sketch3d2 = part.sketch_3d(name='Sketch3D2')
sketch3d2.spline([
    (0 * mm, 50 * mm, 0 * mm),
    (20 * mm, 60 * mm, 5 * mm),
    (40 * mm, 50 * mm, 20 * mm),
])
"""
BLOCK = """\


sweep1_plane = part.plane_through_points(
    (0.0 * mm, 0.0 * mm, 0.0 * mm),
    (0.0 * mm, 1.0 * mm, 0.0 * mm),
    (0.0 * mm, 0.0 * mm, 1.0 * mm),
    name='Sweep1Plane')


@part.sketch(sweep1_plane, name='Sweep1Profile')
def sweep1_profile(sk):
    centre = sk.point(0.0 * mm, 0.0 * mm, name='O')
    sk.circle(centre, radius=3.0 * mm, name='outer')
    sk.constrain(sk.fixed_point(centre))
    return sk


part.sweep(sweep1_profile, path_feature='Sketch3D1', name='Sweep1')
"""
THIRTY_SIX = 'abcdefghijklmnopqrstuvwxyz0123456789'
FONTS = ('13px', '14pt', '20px', '26px')


def _plain(text: str) -> None:
    for bad in ('Part.', 'path_feature', 'plane_through_points', 'Error:',
                'Traceback', 'kenforma.', 'sk3.', 'thin_dir',
                'BRep', 'Message_', 'className', 'Standard_'):
        assert bad not in (text or ''), text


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
    if font_spec.endswith('pt'):
        font.setPointSize(int(font_spec[:-2]))
    else:
        font.setPixelSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _fontconfig_file() -> str:
    conf = REPO / 'ci' / 'probe' / 'dejavu-only.conf'
    Path('/tmp/kf-probe-fc-dejavu').mkdir(parents=True, exist_ok=True)
    return str(conf)


def _cell_ready(dpi: int) -> bool:
    """True when this process is the FONTCONFIG_FILE child at *dpi*."""
    return _dpi() == dpi and bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid, *, dpi=None, dejavu=True, timeout: int = 400):
    env = os.environ.copy()
    env.pop('QT_FONT_DPI', None)
    if dpi is not None:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    # DejaVu cells (and every DPI-144 relaunch that does not opt out)
    # pass the hardware runner's DejaVu-only conf. Box-font cells pass
    # dejavu=False and must not inherit a parent FONTCONFIG_FILE.
    if dejavu:
        env['FONTCONFIG_FILE'] = _fontconfig_file()
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         '-p', 'no:pytestqt', '-o', 'addopts=', nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True,
        timeout=timeout)
    out = (proc.stdout + proc.stderr)[-4000:]
    assert proc.returncode == 0, out
    assert re.search(r'^1 passed in [0-9.]+s', proc.stdout, re.M), out


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QApplication.instance().processEvents()


def _count_writes(window):
    writes, real = [], window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _rect(widget, host):
    return QRect(widget.mapTo(host, widget.rect().topLeft()), widget.size())


def _visible_clip(widget, dialog):
    if widget is None or not widget.isVisible():
        return None
    note_scroll = getattr(dialog, '_note_scroll', None)
    # The note label is taller than its scroller; painted ink is the
    # viewport, not the unclipped QLabel. Measuring the label (or
    # clipping it to the body) false-overlaps Honesty.
    if widget is note_scroll or widget is getattr(dialog, '_note', None):
        if note_scroll is None or not note_scroll.isVisible():
            return None
        view = note_scroll.viewport() or note_scroll
        r = _rect(view, dialog).intersected(dialog.rect())
        return None if r.isEmpty() else r
    r = _rect(widget, dialog)
    body_scroll = getattr(dialog, '_body_scroll', None)
    body = getattr(dialog, '_body', None)
    if (body_scroll is not None and body is not None
            and widget is not body_scroll
            and (body is widget or body.isAncestorOf(widget))):
        view = body_scroll.viewport() or body_scroll
        r = r.intersected(_rect(view, dialog))
    r = r.intersected(dialog.rect())
    return None if r.isEmpty() else r


def _assert_pairwise_no_overlap(dialog):
    """Every visible form widget plus the button box, clipped to the host."""
    items = []
    note = getattr(dialog, '_note', None)
    for label in dialog.findChildren(QLabel):
        if label is note:
            continue
        if not label.isVisible() or not str(label.text()).strip():
            continue
        items.append(label)
    for edit in dialog.findChildren(QLineEdit):
        if edit.isVisible():
            items.append(edit)
    for combo in dialog.findChildren(QComboBox):
        if combo.isVisible():
            items.append(combo)
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None and scroll.isVisible() and int(scroll.height()) > 1:
        items.append(scroll)
    honesty = getattr(dialog, '_honesty', None)
    if honesty is not None and honesty.isVisible() and honesty not in items:
        items.append(honesty)
    box = dialog.findChild(QDialogButtonBox)
    if box is not None:
        items.append(box)
    seen = []
    for widget in items:
        r = _visible_clip(widget, dialog)
        if r is None:
            continue
        for other, or_ in seen:
            if (widget is other or widget.isAncestorOf(other)
                    or other.isAncestorOf(widget)):
                continue
            inter = r.intersected(or_)
            assert inter.isEmpty(), (
                widget.objectName() or widget.__class__.__name__,
                r.getRect(),
                other.objectName() or other.__class__.__name__,
                or_.getRect(),
                inter.getRect())
        seen.append((widget, r))
    assert box is not None and box.isVisible()
    box_r = _rect(box, dialog)
    assert dialog.rect().contains(box_r), box_r.getRect()


def _assert_rows_keep_hint(dialog):
    """On 533 no form row shrinks below its sizeHint."""
    form = dialog.findChildren(QFormLayout)[0]
    for row in range(form.rowCount()):
        for role in (QFormLayout.ItemRole.LabelRole,
                     QFormLayout.ItemRole.FieldRole):
            item = form.itemAt(row, role)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None and widget.isVisible():
                assert int(widget.height()) >= int(widget.sizeHint().height()) - 1, (
                    widget.objectName() or widget.__class__.__name__,
                    widget.height(), widget.sizeHint().height())
                continue
            layout = item.layout()
            if layout is None:
                continue
            for i in range(layout.count()):
                child = layout.itemAt(i)
                w = child.widget() if child is not None else None
                if w is None or not w.isVisible():
                    continue
                assert int(w.height()) >= int(w.sizeHint().height()) - 1, (
                    w.objectName() or w.__class__.__name__,
                    w.height(), w.sizeHint().height())


def _assert_buttons_clear(dialog):
    box = _rect(dialog.findChild(QDialogButtonBox), dialog)
    parts = list(dialog._body_fields())
    if int(dialog._note_scroll.height()) > 1:
        parts.append(dialog._note_scroll)
    honesty = getattr(dialog, '_honesty', None)
    if honesty is not None:
        parts.append(honesty)
    body = getattr(dialog, '_body_scroll', None)
    for widget in ([body] if body is not None else parts):
        r = _rect(widget, dialog)
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())
    if honesty is not None and honesty.isVisible():
        r = _rect(honesty, dialog)
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())
        assert honesty.text() == (
            'The 3D view cannot draw a sweep along a 3D sketch yet; the '
            'body is still built and exported.')


def _assert_body_fits_viewport(dialog):
    """No sideways scroll: the body is never wider than its viewport."""
    body = getattr(dialog, '_body_scroll', None)
    if body is not None and body.widget() is not None:
        assert int(body.widget().width()) <= int(body.viewport().width()), (
            body.widget().width(), body.viewport().width())
        assert int(body.horizontalScrollBar().maximum()) == 0
    for field in dialog._body_fields():
        r = _rect(field, dialog)
        assert r.right() <= dialog.rect().right(), (r.getRect(), dialog.rect())


def _assert_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for button in (dialog._ok, dialog._cancel):
        corner = button.mapToGlobal(button.rect().topLeft())
        assert available.contains(QRect(corner, button.size()))
        assert button.isVisible()
    honesty = getattr(dialog, '_honesty', None)
    if honesty is not None and honesty.isVisible():
        top = honesty.mapToGlobal(honesty.rect().topLeft())
        assert available.contains(QRect(top, honesty.size()))


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note.text()
    hfw = int(note.heightForWidth(max(int(note.width()), 1)) or 0)
    inner = dialog._note_scroll.widget()
    content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert int(note.height()) >= hfw or content_h >= hfw, (
        note.height(), content_h, hfw, note.text())
    assert int(note.maximumHeight()) >= hfw


def _assert_honesty_hfw(dialog):
    line = dialog._honesty
    assert line is not None and line.isVisible()
    assert line.text() == (
        'The 3D view cannot draw a sweep along a 3D sketch yet; the '
        'body is still built and exported.')
    span = max(1, int(line.width()))
    hfw = int(line.heightForWidth(span) or 0)
    assert int(line.minimumHeight()) >= hfw, (
        line.minimumHeight(), hfw, line.width())
    assert int(line.height()) >= hfw, (line.height(), hfw, line.width())


def _assert_note_viewport_two_lines(dialog):
    scroll = dialog._note_scroll
    note = dialog._note
    assert scroll is not None and note is not None
    view = scroll.viewport() or scroll
    floor = 2 * int(note.fontMetrics().lineSpacing())
    assert int(view.height()) >= floor, (
        view.height(), floor, note.text(), scroll.height())


def _row_labels(dialog):
    """One-line form captions (not the wrapping note or honesty line)."""
    labels = []
    for lab in dialog.findChildren(QLabel):
        try:
            if lab is dialog._note or lab.buddy() is None:
                continue
            if lab is getattr(dialog, '_honesty', None):
                continue
            if not lab.text().replace('&', ''):
                continue
            labels.append(lab)
        except RuntimeError:
            continue
    return labels


def _glyph_grab_rect(widget):
    """Glyph region: contentsRect minus text margins, not the focus frame."""
    inner = widget.contentsRect()
    if isinstance(widget, QLineEdit):
        tm = widget.textMargins()
        inner = inner.adjusted(tm.left(), tm.top(), -tm.right(), -tm.bottom())
    return inner if not inner.isEmpty() else widget.contentsRect()


def _assert_one_painted_line(widget, shown=None):
    """Grab the glyph region: one ink band, full caption. Not heightForWidth."""
    shown = shown if shown is not None else str(widget.text()).replace('&', '')
    assert shown
    if isinstance(widget, QLabel):
        assert not widget.wordWrap(), (shown, widget.wordWrap())
    # The focused name field's blue focus ring is not glyph ink (A2).
    widget.clearFocus()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    grab_rect = _glyph_grab_rect(widget)
    grab = widget.grab(grab_rect)
    image = grab.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert image.width() > 0 and image.height() > 0, shown
    ratio = (image.width() / max(int(grab_rect.width()), 1)
             if int(grab_rect.width()) else 1.0)
    samples = [
        image.pixelColor(0, 0),
        image.pixelColor(image.width() - 1, 0),
        image.pixelColor(0, image.height() - 1),
        image.pixelColor(image.width() - 1, image.height() - 1),
    ]
    bg = samples[0]
    for colour in samples[1:]:
        if colour.alpha() >= bg.alpha():
            bg = colour

    def ink(colour):
        if colour.alpha() < 40:
            return False
        delta = (abs(colour.red() - bg.red())
                 + abs(colour.green() - bg.green())
                 + abs(colour.blue() - bg.blue()))
        return delta > 120

    xs, ys = [], []
    for y in range(image.height()):
        for x in range(image.width()):
            if ink(image.pixelColor(x, y)):
                xs.append(x)
                ys.append(y)
    assert xs and ys, (shown, image.width(), image.height(), widget.size())
    ink_h = max(ys) - min(ys) + 1
    ink_w = max(xs) - min(xs) + 1
    line = max(1.0, widget.fontMetrics().height() * ratio)
    assert ink_h <= 1.45 * line, (shown, ink_h, line, image.height())
    need = QFontMetricsF(widget.font()).horizontalAdvance(shown) * ratio
    assert ink_w >= 0.85 * need, (shown, ink_w, need, widget.width())


def _assert_row_labels_one_line(dialog):
    labels = _row_labels(dialog)
    texts = {lab.text().replace('&', '') for lab in labels}
    assert texts == {'Name', 'Path', 'Diameter', 'Wall'}, texts
    for lab in labels:
        _assert_one_painted_line(lab)
    for lab in getattr(dialog, '_unit_labels', ()):
        shown = str(lab.text() or '')
        assert shown
        assert not lab.wordWrap()
        _assert_one_painted_line(lab, shown)


def _assert_numeric_cells_grabbed(dialog):
    for edit in (dialog._diameter, dialog._wall):
        shown = edit.text()
        assert any(ch.isdigit() for ch in shown) and len(shown) >= 4, shown
        _assert_one_painted_line(edit, shown)


def _assert_fields_show_full_values(dialog):
    """Every text / number field shows its whole typical value (QA2 #4673
    A1): the text advance fits the field's contents rect."""
    from PyQt6.QtWidgets import QStyle, QStyleOptionComboBox
    for edit in (dialog._name, dialog._diameter, dialog._wall):
        shown = edit.text() or edit.placeholderText()
        assert shown, edit.objectName()
        room = edit.contentsRect().width() - (
            edit.textMargins().left() + edit.textMargins().right())
        need = math.ceil(QFontMetricsF(edit.font()).horizontalAdvance(shown))
        assert need <= room, (edit.objectName(), shown, need, room)
    combo = dialog._path
    opt = QStyleOptionComboBox()
    combo.initStyleOption(opt)
    field = combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, opt,
        QStyle.SubControl.SC_ComboBoxEditField, combo)
    need = math.ceil(QFontMetricsF(combo.font()).horizontalAdvance(
        combo.currentText()))
    assert combo.currentText() and need <= field.width(), (
        combo.currentText(), need, field.width())


def _park_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dialog.move(dialog.x(), dialog.y() + (
        available.y() + available.height()) - (frame.y() + frame.height()))
    _settle(qapp, 4)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-sweep-3d-sketch.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    from kenforma.ui.theme import current_theme, set_current_theme
    theme = current_theme()
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


def _load(window, qapp, source=SOURCE):
    window._editor.setText(source)
    window._run_now_after_edit()
    _settle(qapp, 6)
    assert window._last_part is not None
    return window._last_part


def _open(window, qapp, picks=()):
    window.selection.clear()
    for i, ident in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            None, ident)
    _settle(qapp)
    dialog = D.open_sweep_3d_sketch_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _fill(dialog, qapp, *, name=None, path=None, diameter=None, wall=None):
    if path is not None:
        dialog._path.setCurrentIndex(dialog._path.findData(path))
    for edit, text in ((dialog._name, name), (dialog._diameter, diameter),
                       (dialog._wall, wall)):
        if text is not None:
            edit.setText(text)
    _settle(qapp, 4)


def _ns(source):
    ns: dict = {}
    exec(compile(source, '<l39_675>', 'exec'), ns)
    return ns


def _circle_radius_m(part, name='Sweep1Profile'):
    hits = [f for f in part._features if f.kind == 'sketch' and f.name == name]
    assert len(hits) == 1
    sketch = hits[0].params['sketch']
    radii = [e.radius for e in sketch.entities
             if type(e).__name__ == 'SketchCircle']
    assert len(radii) == 1
    return float(getattr(radii[0], 'magnitude', radii[0]))


def _sweep(part, name='Sweep1'):
    hits = [f for f in part._features
            if f.kind == 'sweep' and f.name == name]
    assert len(hits) == 1, [(f.kind, f.name) for f in part._features]
    return hits[0]


LIVE_REFUSALS = (
    (dict(name=''), 'Type a name for the sweep.'),
    (dict(name='   '), 'Type a name for the sweep.'),
    (dict(name='Sketch3D1'),
     "There is already a feature called 'Sketch3D1'. Type another name."),
    (dict(diameter=''), 'Diameter must be a number more than 0 mm.'),
    (dict(diameter='0'), 'Diameter must be a number more than 0 mm.'),
    (dict(diameter='-4'), 'Diameter must be a number more than 0 mm.'),
    (dict(diameter='wide'), 'Diameter must be a number more than 0 mm.'),
    (dict(wall='0'),
     'Wall must be a number more than 0 mm, or empty for a solid rod.'),
    (dict(wall='-1'),
     'Wall must be a number more than 0 mm, or empty for a solid rod.'),
    (dict(wall='thin'),
     'Wall must be a number more than 0 mm, or empty for a solid rod.'),
    (dict(wall='3'),
     'A 3 mm wall fills a 6 mm tube. Make the wall less than 3 mm.'),
    (dict(wall='4.5'),
     'A 4.5 mm wall fills a 6 mm tube. Make the wall less than 3 mm.'),
)
BASE_FIELDS = dict(name='Sweep1', path='Sketch3D1', diameter='6', wall='')


def every_refusal():
    return tuple(dict.fromkeys(
        [text for _f, text in LIVE_REFUSALS]
        + ['The sweep was not added. The feature tree is unchanged.',
           'This file has no Part to add a sweep to.',
           'Open a part document first.',
           'Run the file (F5) so the part is known.',
           'Add a 3D sketch first (Ctrl+K 3D Sketch\u2026), then run the file.',
           'Choose the 3D sketch to sweep along.',
           'Sketch3D1 cannot be swept along: two points in a row are in the '
           'same place.']))


# -- discovery / hygiene -----------------------------------------------------

class TestDiscovery:
    def test_one_row(self):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SWEEP_3D_SKETCH]
        assert row.spec.title == TITLE
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_96_sweep_3d_sketch')
        assert M.KEY_SWEEP_3D_SKETCH not in {s.key for s in COMMAND_REGISTRY}

    def test_palette_leads_and_keeps(self):
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        for query in LEADS:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == TITLE, (query, top[:3])
        for query, keep in KEEP:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == keep, (query, top[:3])

    def test_palette_sweep_moves_exactly_the_moved_table(self):
        rows = [r for r in _discovered()
                if not r.origin.rsplit('.', 1)[-1].startswith(OPEN_SIBLINGS)]
        new = [r.spec for r in rows] + list(COMMAND_REGISTRY)
        old = [s for s in new if s.key != M.KEY_SWEEP_3D_SKETCH]
        title = TITLE.rstrip('\u2026').lower()
        queries = {title[:i].strip() for i in range(1, len(title) + 1)}
        for text in (title,) + M.SWEEP_3D_SKETCH_KEYWORDS:
            queries |= {text[i:j].strip() for i in range(len(text))
                        for j in range(i + 1, len(text) + 1)}
        moved = {}
        for query in sorted(queries - {''}):
            before = filter_commands(query, old)
            after = filter_commands(query, new)
            if before and after[0].title != before[0].title:
                assert after[:2][0].title == TITLE, (query, after[:3])
                assert after[1].title == before[0].title, (query, after[:3])
                moved[query] = before[0].title
        assert moved == MOVED

    def test_disabled_reasons(self, window, qapp):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SWEEP_3D_SKETCH]
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.sweep_3d_sketch_disabled_reason(asm) == (
            'Open a part document first.')
        assert M.sweep_3d_sketch_disabled_reason(None) == (
            'Run the file (F5) so the part is known.')
        writes = _count_writes(window)
        _load(window, qapp, "from kenforma.part import Part\n"
                            "part = Part(name='bare')\n")
        assert row.disabled_reason(window) == (
            'Add a 3D sketch first (Ctrl+K 3D Sketch\u2026), then run the file.')
        assert D.open_sweep_3d_sketch_dialog(window) is None
        window._last_part = None
        assert row.disabled_reason(window) == (
            'Run the file (F5) so the part is known.')
        assert D.open_sweep_3d_sketch_dialog(window) is None
        assert writes == []

    def test_import_is_qt_and_occ_free(self):
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'assert len(cmd.PRODUCT_COMMANDS) == 1\n'
            f'assert {D.__name__!r} not in sys.modules\n'
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            'print("ok")\n')
        proc = subprocess.run([sys.executable, '-c', script], cwd=str(REPO),
                              capture_output=True, text=True, timeout=120,
                              env={**os.environ, 'PYTHONPATH': str(REPO)})
        assert proc.returncode == 0 and proc.stdout.strip() == 'ok', (
            proc.stdout + proc.stderr)


# -- model -------------------------------------------------------------------

class TestModel:
    def _part(self, source=SOURCE):
        return _ns(source)['part']

    def test_block_is_exact(self):
        spec = M.Sweep3DSketchSpec('Sweep1', 'Sketch3D1', 6.0)
        edit = M.apply_sweep_3d_sketch(SOURCE, spec, part=self._part())
        assert not isinstance(edit, M.Refusal), edit
        assert edit.text == SOURCE + BLOCK, edit.text
        assert edit.text.splitlines()[edit.call_line - 1].startswith(
            "part.sweep(sweep1_profile, path_feature='Sketch3D1'")
        tube = M.apply_sweep_3d_sketch(
            SOURCE, M.Sweep3DSketchSpec('Sweep1', 'Sketch3D1', 6.0, 1.0),
            part=self._part())
        tail = tube.text.splitlines()[tube.call_line - 1:]
        assert tail == ['part.sweep(', '    sweep1_profile,',
                        "    path_feature='Sketch3D1',", "    name='Sweep1',",
                        '    thin=1.0 * mm,', "    thin_dir='inside')"], tail

    def test_plane_is_square_to_the_first_segment_at_its_start(self):
        part = self._part()
        for path in ('Sketch3D1', 'Sketch3D2'):
            pts = M.path_points(part, path)
            origin, radial, second = M.start_frame(pts)
            tangent = [b - a for a, b in zip(pts[0], pts[1])]
            assert origin == pytest.approx(pts[0])
            for v in (radial, second):
                assert math.hypot(*v) == pytest.approx(1.0)
                assert sum(a * b for a, b in zip(v, tangent)) == (
                    pytest.approx(0.0, abs=1e-12))
            assert sum(a * b for a, b in zip(radial, second)) == (
                pytest.approx(0.0, abs=1e-12))

    def test_written_block_builds_the_same_nodes(self):
        spec = M.Sweep3DSketchSpec('Sweep1', 'Sketch3D2', 4.0, 0.5)
        edit = M.apply_sweep_3d_sketch(SOURCE, spec, part=self._part())
        written = _sweep(_ns(edit.text)['part'])
        direct_part = self._part()
        direct = M.build_on(direct_part, spec)
        assert written.params.get('path_feature') == 'Sketch3D2'
        assert written.params == direct.params
        assert written.params['thin_si'] == pytest.approx(0.0005)
        assert _circle_radius_m(_ns(edit.text)['part']) == pytest.approx(0.002)
        assert _circle_radius_m(direct_part) == pytest.approx(0.002)
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        frame = sketch_plane_frame(_ns(edit.text)['sweep1_plane'])
        pts = M.path_points(direct_part, 'Sketch3D2')
        assert tuple(frame.origin) == pytest.approx(pts[0], abs=1e-9)
        tangent = [b - a for a, b in zip(pts[0], pts[1])]
        cos = abs(sum(a * b for a, b in zip(frame.normal, tangent))) / (
            math.hypot(*tangent))
        assert cos == pytest.approx(1.0, abs=1e-6)

    @pytest.mark.parametrize('wall,expect', [
        ('', math.pi * 3.0 ** 2 * sum(LEG)),
        ('1', math.pi * (3.0 ** 2 - 2.0 ** 2) * sum(LEG)),
    ])
    def test_occ_volume_of_rod_and_tube(self, wall, expect):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import FeatureEvaluator
        spec, err = M.validate_sweep_3d_sketch(
            'Sweep1', 'Sketch3D1', '6', wall)
        assert err == ''
        edit = M.apply_sweep_3d_sketch(SOURCE, spec, part=self._part())
        _c, solids = FeatureEvaluator(_ns(edit.text)['part']).evaluate()
        assert len(solids) == 1
        assert FeatureEvaluator._solid_volume(solids[0]) == pytest.approx(
            expect, rel=1e-6)

    def test_self_intersecting_diameter_refuses(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        spec, err = M.validate_sweep_3d_sketch(
            'Sweep1', 'Sketch3D1', '100')
        assert err == ''
        part = self._part()
        n = len(part._features)
        out = M.preflight_sweep_3d_sketch(part, spec)
        assert out == 'The sweep intersects itself.'
        _plain(out)
        assert len(part._features) == n

    @pytest.mark.parametrize('diameter, wall', [('100', '10'),
                                                 ('1250.75', '12.50')])
    def test_self_intersecting_tube_refuses_plainly(self, diameter, wall):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        spec, err = M.validate_sweep_3d_sketch(
            'Sweep1', 'Sketch3D1', diameter, wall)
        assert err == ''
        out = M.preflight_sweep_3d_sketch(self._part(), spec)
        assert out == 'The sweep intersects itself.', out
        _plain(out)
        for bad in ('BRep', 'Message_', 'className'):
            assert bad not in out, out

    def test_copy_constants_are_user_visible_sentences(self):
        assert M.UNCHANGED == (
            'The sweep was not added. The feature tree is unchanged.')
        assert M.NO_PART == 'This file has no Part to add a sweep to.'
        assert M.ASSEMBLY_REFUSAL == 'Open a part document first.'
        assert M.NEED_RUN == 'Run the file (F5) so the part is known.'
        assert M.NO_PATH == (
            'Add a 3D sketch first (Ctrl+K 3D Sketch\u2026), then run the file.')
        assert M.NEED_PATH == 'Choose the 3D sketch to sweep along.'
        assert M.PATH_BROKEN == '{path} cannot be swept along: {why}'
        assert M.NOT_DRAWN == (
            'The 3D view cannot draw a sweep along a 3D sketch yet; the '
            'body is still built and exported.')
        assert M.AT_START == (
            'The circle sits square to {path} at its first point. If that '
            'point moves later, make the sweep again.')
        assert M.IGNORED == (
            'Ignored: {pick} (only a picked 3D sketch becomes the path).')

    def test_occ_generic_exception_is_plain(self, monkeypatch):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        spec, err = M.validate_sweep_3d_sketch('Sweep1', 'Sketch3D1', '6')
        assert err == ''

        def boom(*_a, **_k):
            raise RuntimeError('kernel exploded')

        monkeypatch.setattr(
            'kenforma.export.step.FeatureEvaluator.evaluate', boom)
        out = M.preflight_sweep_3d_sketch(self._part(), spec)
        assert out == 'Kernel exploded.', out
        _plain(out)

        def noisy(*_a, **_k):
            raise RuntimeError(
                'BRepAlgoAPI_Cut failed: {"className": "Message_Report"}')

        monkeypatch.setattr(
            'kenforma.export.step.FeatureEvaluator.evaluate', noisy)
        out = M.preflight_sweep_3d_sketch(self._part(), spec)
        assert out == (
            'The sweep was not added. The feature tree is unchanged.'), out
        _plain(out)
        for bad in ('BRep', 'Message_', 'className'):
            assert bad not in out, out

    def test_existing_sweep_edit_round_trips_the_written_call(self):
        # Double-click opens the shipped Sweep edit path (feature_edit.py,
        # not touched here). An unchanged OK there must leave this block
        # byte-identical and keep the 3D sketch as the path.
        from kenforma.ui import feature_edit as F
        text = SOURCE + BLOCK
        part = _ns(text)['part']
        edit = F.sweep_edit_from_source(text, 'Sweep1', _sweep(part))
        assert edit.path_feature == 'Sketch3D1'
        assert edit.sketch_start == 'sweep1_profile'
        out = F._apply_sweep_edit(text, edit, unit='mm')
        assert not isinstance(out, M.Refusal), out
        assert out.text == text

    def test_inch_file_writes_inch(self):
        src = SOURCE.replace('import mm', 'import inch').replace('* mm', '* inch')
        spec, err = M.validate_sweep_3d_sketch(
            'Sweep1', 'Sketch3D1', '0.25', '', 'inch')
        assert err == ''
        edit = M.apply_sweep_3d_sketch(src, spec, part=_ns(src)['part'])
        assert 'radius=0.125 * inch' in edit.text
        assert '(0.0 * inch, 1.0 * inch, 0.0 * inch)' in edit.text
        assert M.readback(spec).startswith('Sweep1: a 0.25 in circle')

    def test_inch_start_off_origin_and_missing_mm_import(self):
        src = SOURCE.replace('import mm', 'import inch').replace('* mm', '* inch')
        spec = M.Sweep3DSketchSpec('Sweep1', 'Sketch3D2', 0.25, unit='inch')
        edit = M.apply_sweep_3d_sketch(src, spec, part=_ns(src)['part'])
        assert '    (0.0 * inch, 50.0 * inch, 0.0 * inch),' in edit.text
        bare = ("from kenforma.part import Part\n"
                "from kenforma.units import Q_\n\npart = Part(name='bare')\n"
                "z = Q_(0.0, 'meter')\n"
                "path = part.sketch_3d(name='Sketch3D1')\n"
                "a = path.point((z, z, z))\n"
                "b = path.point((Q_(0.04, 'meter'), z, z))\n"
                "path.line(a, b)\n")
        spec = M.Sweep3DSketchSpec('Sweep1', 'Sketch3D1', 6.0)
        edit = M.apply_sweep_3d_sketch(bare, spec, part=_ns(bare)['part'])
        assert 'from kenforma.units import Q_, mm\n' in edit.text
        assert _sweep(_ns(edit.text)['part']).params['path_feature'] == (
            'Sketch3D1')
        assert _circle_radius_m(_ns(edit.text)['part']) == pytest.approx(0.003)

    def test_names_and_helpers(self):
        part = self._part()
        assert M.sketch_3d_names(part) == ('Sketch3D1', 'Sketch3D2')
        assert M.next_name(part, SOURCE) == 'Sweep1'
        taken_src = SOURCE + "x = part.helix(name='Sweep1Plane')\n"
        assert M.next_name(part, taken_src) == 'Sweep2'
        assert M.helper_names('Rail') == ('RailPlane', 'RailProfile')
        assert M.variable_for('Sweep1', 'sweep1_plane = 1\n', '_plane') == (
            'sweep1_plane_2')
        assert M.variable_for('2 x', '', '') == 'sweep_2_x'
        assert M.variable_for('class', '', '') == 'class_2'

    def test_validate_checks_in_form_order(self):
        _s, err = M.validate_sweep_3d_sketch('', '', 'x', 'y')
        assert err == M.NEED_NAME
        _s, err = M.validate_sweep_3d_sketch('A', '', 'x', 'y')
        assert err == 'Choose the 3D sketch to sweep along.'
        _s, err = M.validate_sweep_3d_sketch('A', 'P', 'x', 'y', paths=('Q',))
        assert err == 'Choose the 3D sketch to sweep along.'
        _s, err = M.validate_sweep_3d_sketch('A', 'P', 'x', 'y')
        assert err == M.DIAMETER_INVALID.format(unit='mm')
        for helper in ('RailPlane', 'RailProfile'):
            _s, err = M.validate_sweep_3d_sketch(
                'Rail', 'P', '6', '', taken=frozenset({helper}))
            assert err == M.NAME_TAKEN.format(name=helper)
        spec, err = M.validate_sweep_3d_sketch('A', 'P', '6', ' ')
        assert err == '' and spec.wall == 0.0

    def test_kernel_copy_is_plain_and_part_untouched(self):
        mixed = SOURCE + "sketch3d1.spline([(0 * mm, 0 * mm, 0 * mm), " \
            "(1 * mm, 2 * mm, 3 * mm), (4 * mm, 5 * mm, 9 * mm)])\n"
        part = _ns(mixed)['part']
        n = len(part._features)
        spec = M.Sweep3DSketchSpec('Sweep1', 'Sketch3D1', 6.0)
        out = M.preflight_sweep_3d_sketch(part, spec)
        assert out == (
            'Sketch3D1 cannot be swept along: it mixes lines and a spline. '
            'Keep one kind.')
        _plain(out)
        assert len(part._features) == n
        good = self._part()
        n = len(good._features)
        assert M.preflight_sweep_3d_sketch(good, spec) == ''
        assert len(good._features) == n
        from kenforma.sketch3d import _sketch as S
        for raw, why in (
                (S.PATH_NOT_CONVERGED.format(name='A', status='X'),
                 'its locks cannot all hold at once.'),
                (S.PATH_DISCONNECTED.format(name='A', line='L1'),
                 'its lines do not join up into one chain.'),
                (S.PATH_BRANCHING.format(name='A', point='P'),
                 'it branches. Make it one chain of lines.'),
                (S.PATH_MIXED.format(name='A'),
                 'it mixes lines and a spline. Keep one kind.'),
                (S.PATH_MANY_SPLINES.format(name='A', n=2),
                 'it has more than one spline. Keep one.'),
                (S.PATH_EMPTY.format(name='A'),
                 'it has no line or spline yet.'),
                (S.PATH_ZERO_LENGTH.format(name='A'),
                 'two points in a row are in the same place.'),
        ):
            assert M.path_why(ValueError(raw)) == why, raw
            _plain(why)
        assert M.path_why(ValueError("3D sketch 'A' is odd")) == 'is odd.'
        assert M.plain_copy(ValueError('ValueError: x')) == 'X.'
        assert M.plain_copy(None) == ''
        for text in every_refusal():
            _plain(text)


# -- seed / live -------------------------------------------------------------

class TestSeed:
    def test_newest_sketch_preselects_non_first(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._path.count() == 2
            assert dialog._path.currentIndex() == 1
            assert dialog.path() == 'Sketch3D2'
            assert dialog._name.text() == 'Sweep1'
            assert dialog._diameter.text() == '6'
            assert dialog._wall.text() == ''
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._honesty.text() == (
                'The 3D view cannot draw a sweep along a 3D sketch yet; the '
                'body is still built and exported.')
        finally:
            _teardown(dialog)

    def test_picked_sketch_seeds_the_path(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=('Sketch3D1', 'Frame.top'))
        try:
            assert dialog.path() == 'Sketch3D1'
            assert dialog._path.currentIndex() == 0
            assert dialog._ignored == ('Frame.top',)
            assert (
                'Ignored: Frame.top (only a picked 3D sketch becomes the '
                'path).') in dialog._note.text()
        finally:
            _teardown(dialog)
        dialog = _open(window, qapp, picks=('Sketch3D1', 'Sketch3D2.S1'))
        try:
            assert dialog.path() == 'Sketch3D2'
            assert dialog._ignored == ()
        finally:
            _teardown(dialog)

    def test_taken_name_moves_on(self, window, qapp):
        _load(window, qapp, SOURCE + "part.helix(radius=5 * mm, pitch=2 * mm, "
                                     "turns=1, name='Sweep1Profile')\n")
        dialog = _open(window, qapp)
        try:
            assert dialog._name.text() == 'Sweep2'
        finally:
            _teardown(dialog)


class TestLive:
    def test_ready_note(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, path='Sketch3D1')
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == (
                'Sweep1: a 6 mm circle swept along Sketch3D1 (95 mm long), '
                'a solid rod.\nThe circle sits square to Sketch3D1 at its '
                'first point. If that point moves later, make the sweep '
                'again.')
            assert dialog._honesty.text() == (
                'The 3D view cannot draw a sweep along a 3D sketch yet; the '
                'body is still built and exported.')
            assert (
                'The 3D view cannot draw a sweep along a 3D sketch yet; the '
                'body is still built and exported.') not in dialog._note.text()
            _fill(dialog, qapp, wall='1')
            assert dialog._note.text().splitlines()[0] == (
                'Sweep1: a 6 mm circle swept along Sketch3D1 (95 mm long), '
                'a tube with a 1 mm wall.')
            _plain(dialog._note.text())
            _plain(dialog._honesty.text())
        finally:
            _teardown(dialog)

    def test_every_refusal_keeps_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            for fields, text in LIVE_REFUSALS:
                _fill(dialog, qapp, **{**BASE_FIELDS, **fields})
                assert dialog._note.text() == text, (fields, dialog._note.text())
                assert not dialog._ok.isEnabled(), fields
                _plain(dialog._note.text())
            _fill(dialog, qapp, **BASE_FIELDS)
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_kernel_runs_once_per_new_spec(self, window, qapp, monkeypatch):
        _load(window, qapp)
        calls = []
        real = D.preflight_sweep_3d_sketch
        monkeypatch.setattr(D, 'preflight_sweep_3d_sketch',
                            lambda *a: calls.append(a) or real(*a))
        dialog = _open(window, qapp)
        try:
            n = len(calls)
            for _ in range(3):
                dialog._refresh_validity()
            assert len(calls) == n
            _fill(dialog, qapp, diameter='7')
            assert len(calls) == n + 1
        finally:
            _teardown(dialog)

    def test_self_intersecting_diameter_keeps_ok_off(self, window, qapp):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, path='Sketch3D1', diameter='100')
            assert dialog._note.text() == 'The sweep intersects itself.'
            assert not dialog._ok.isEnabled()
            _plain(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_kernel_refusal_keeps_ok_off(self, window, qapp, monkeypatch):
        _load(window, qapp)
        monkeypatch.setattr(
            D, 'preflight_sweep_3d_sketch',
            lambda *a: 'The sweep was not added. The feature tree is unchanged.')
        dialog = _open(window, qapp)
        try:
            assert dialog._note.text() == (
                'The sweep was not added. The feature tree is unchanged.')
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)


# -- commit ------------------------------------------------------------------

class TestCommit:
    def test_ok_one_write_round_trips_and_undoes(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, path='Sketch3D1')
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text == before.rstrip('\n') + '\n' + BLOCK, text
            assert window._last_part is not None
            node = _sweep(window._last_part)
            assert node.params.get('path_feature') == 'Sketch3D1'
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_second_sweep_takes_the_next_name(self, window, qapp):
        _load(window, qapp)
        for expect in ('Sweep1', 'Sweep2'):
            dialog = _open(window, qapp)
            try:
                assert dialog._name.text() == expect
                _fill(dialog, qapp, path='Sketch3D1')
                dialog._ok.click()
                _settle(qapp, 8)
            finally:
                _teardown(dialog)
        text = window._editor.text()
        assert text.count('part.sweep(') == 2
        assert 'def sweep2_profile(sk):' in text
        assert len(window._last_part._features) >= 4

    def test_rebuild_error_rolls_back(self, window, qapp, monkeypatch):
        from kenforma.ui import rebuild_after_edit as R
        _load(window, qapp)
        before = window._editor.text()
        failed = R.RebuildOutcome(
            state=R._FAILED, result=None, message='ValueError: boom')
        monkeypatch.setattr(R, 'run_after_edit', lambda w: failed)
        dialog = _open(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_assembly_and_stale_refuse_without_a_write(self, window, qapp):
        _load(window, qapp)
        writes = _count_writes(window)
        spec, _e = M.validate_sweep_3d_sketch('Sweep1', 'Sketch3D1', '6')
        out = M.apply_sweep_3d_sketch_to_window(window, spec)
        assert not isinstance(out, M.Refusal) and len(writes) == 1
        again = M.apply_sweep_3d_sketch_to_window(window, spec)
        assert isinstance(again, M.Refusal)
        assert len(writes) == 1
        assert M.apply_sweep_3d_sketch('x = 1\n', spec,
                                       part=window._last_part).message
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert str(M.apply_sweep_3d_sketch_to_window(asm, spec)) == str(
            M.Refusal('Open a part document first.'))

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled()
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before and writes == []
        finally:
            _teardown(dialog)

    def test_mnemonics_unique_and_two_rows(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) == 4 and len(keys) == len(set(keys)), texts
            form = dialog.findChildren(QFormLayout)[0]
            assert form.rowCount() == 2
            for lb in dialog.findChildren(QLabel):
                if lb.buddy() is not None:
                    assert lb.buddy().accessibleName()
        finally:
            _teardown(dialog)


# -- typography / on-screen ----------------------------------------------------

def _live_equals_fresh(window, qapp):
    _load(window, qapp)

    def fresh(font_spec, *, grab=False):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_honesty_hfw(dialog)
            if grab:
                _assert_row_labels_one_line(dialog)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13, fresh_26 = fresh('13px', grab=True), fresh('26px', grab=True)
    for font_spec in ('20px', '26px'):
        _chrome(qapp, font_spec)
        typical = _open(window, qapp)
        try:
            _fill(typical, qapp, name='Sweep12', path='Sketch3D2',
                  diameter='12.5', wall='1.25')
            _settle(qapp, 8)
            assert typical._ok.isEnabled(), typical._note.text()
            _assert_fields_show_full_values(typical)
            for edit in (typical._name, typical._diameter, typical._wall):
                _assert_one_painted_line(edit, edit.text())
        finally:
            _teardown(typical)
    _chrome(qapp, '26px')
    numeric = _open(window, qapp)
    try:
        _fill(numeric, qapp, diameter=D.DIAMETER_SAMPLE, wall=D.WALL_SAMPLE)
        _settle(qapp, 8)
        # The width sample is not buildable on this short path when OCC is
        # present; it only has to paint in full and speak plainly.
        _plain(numeric._note.text())
        _assert_row_labels_one_line(numeric)
        _assert_numeric_cells_grabbed(numeric)
        _assert_fields_show_full_values(numeric)
    finally:
        _teardown(numeric)
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width(), (dialog.size(), fresh_26)
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (dialog.size(), fresh_13)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTypography:
    @pytest.mark.parametrize('dejavu', [False, True])
    def test_live_13_26_13(self, window, qapp, request, dejavu):
        if _dpi() == 144:
            if not dejavu:
                pytest.skip('DPI 144 cells always pass FONTCONFIG_FILE')
            if not _dejavu():
                _relaunch(request.node.nodeid, dpi=144)
                return
        elif dejavu:
            if not _dejavu():
                _relaunch(request.node.nodeid, dpi=_dpi(), dejavu=True)
                return
        elif _dejavu():
            pytest.skip('parent cell; FONTCONFIG child covers DejaVu')
        _live_equals_fresh(window, qapp)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, picks=('Sketch3D1', 'Frame.top', 'Frame.side'))
    try:
        _settle(qapp, 8)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_note_viewport_two_lines(dialog)
        _assert_honesty_hfw(dialog)
        _assert_buttons_clear(dialog)
        _assert_body_fits_viewport(dialog)
        _assert_on_screen(dialog)
        _assert_fields_show_full_values(dialog)
        _assert_pairwise_no_overlap(dialog)
        _assert_rows_keep_hint(dialog)
        if live_grow:
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() - margin)
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            _fill(dialog, qapp, wall='3')
            assert not dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(
                dialog._ok.rect().topLeft()).y() == ok_y
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_pairwise_no_overlap(dialog)
            return
        long_note = ' '.join(
            ['Add a 3D sketch first (Ctrl+K 3D Sketch\u2026), then run the '
             'file.'] * 12)
        for text in every_refusal() + (long_note,):
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            _settle(qapp, 6)
            _assert_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear(dialog)
            _assert_body_fits_viewport(dialog)
            _assert_pairwise_no_overlap(dialog)
        _park_bottom(dialog, qapp)
        _fill(dialog, qapp, wall='4.5')
        _assert_on_screen(dialog)
        _assert_buttons_clear(dialog)
        _assert_pairwise_no_overlap(dialog)
        _assert_rows_keep_hint(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    @pytest.mark.parametrize('live_grow', [False, True])
    def test_533_dpi144(self, window, qapp, monkeypatch, request, live_grow):
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=live_grow)


def _layout_cell(window, qapp, monkeypatch, font, screen):
    """Fresh open (wall empty) then 36-char name then filled: pairwise + hint."""
    assert len(THIRTY_SIX) == 36
    if screen == '533':
        monkeypatch.setattr(
            QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, font)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        if screen == '533':
            _park_bottom(dialog, qapp)
            available = dialog.screen().availableGeometry()
            assert (available.width(), available.height()) == (533, 533)
            _assert_rows_keep_hint(dialog)
        assert dialog._wall.text() == ''
        _assert_pairwise_no_overlap(dialog)
        _assert_fields_show_full_values(dialog)
        _assert_buttons_clear(dialog)
        if font in ('13px', '14pt'):
            _assert_honesty_hfw(dialog)
        before = int(dialog.width())
        dialog._name.setText(THIRTY_SIX)
        _settle(qapp, 8)
        assert int(dialog.width()) == before, (font, screen, before, dialog.width())
        name_r = _rect(dialog._name, dialog)
        assert name_r.right() <= dialog.rect().right(), (
            font, screen, name_r.getRect(), dialog.rect().getRect())
        _assert_pairwise_no_overlap(dialog)
        _fill(dialog, qapp, name='Sweep12', path='Sketch3D2',
              diameter='12.5', wall='1.25')
        _settle(qapp, 8)
        _assert_pairwise_no_overlap(dialog)
        _assert_fields_show_full_values(dialog)
        if screen == '533':
            _assert_rows_keep_hint(dialog)
            _assert_on_screen(dialog)
            _assert_body_fits_viewport(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestLayoutPins:
    """Pairwise non-intersection and 36-char typed name (#4673 / #4674)."""

    @pytest.mark.parametrize('font', FONTS)
    @pytest.mark.parametrize('screen', ['default', '533'])
    def test_fresh_and_filled_dpi96(self, window, qapp, monkeypatch, request,
                                    font, screen):
        if not _cell_ready(96):
            _relaunch(request.node.nodeid, dpi=96)
            return
        _layout_cell(window, qapp, monkeypatch, font, screen)

    @pytest.mark.parametrize('font', FONTS)
    @pytest.mark.parametrize('screen', ['default', '533'])
    def test_fresh_and_filled_dpi144(self, window, qapp, monkeypatch, request,
                                     font, screen):
        if not _cell_ready(144):
            _relaunch(request.node.nodeid, dpi=144)
            return
        _layout_cell(window, qapp, monkeypatch, font, screen)


class TestHonestyWholeAt13px:
    """The 3D-view honesty line wraps whole at the default 13 px open."""

    def test_fresh_13px_honesty_reaches_hfw(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _assert_honesty_hfw(dialog)
            line = dialog._honesty
            assert not _rect(line, dialog).intersects(
                _rect(dialog._buttons, dialog))
        finally:
            _teardown(dialog)


class TestHonestyHfw:
    """Honesty height >= heightForWidth at 13 px and 14 pt, both faces."""

    @pytest.mark.parametrize('font', ('13px', '14pt'))
    @pytest.mark.parametrize('dejavu', [False, True])
    def test_honesty_reaches_hfw(self, window, qapp, request, font, dejavu):
        if dejavu != _dejavu():
            _relaunch(request.node.nodeid, dpi=_dpi(), dejavu=dejavu)
            return
        _load(window, qapp)
        _chrome(qapp, font)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_honesty_hfw(dialog)
            _assert_pairwise_no_overlap(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


class TestNoteViewportFloor:
    """Box-font 26 px: note viewport stays two lines; wall-fills is visible."""

    def _wall_fills(self, window, qapp, monkeypatch, *, screen_533):
        if screen_533:
            monkeypatch.setattr(
                QScreen, 'availableGeometry',
                lambda self: QRect(0, 0, 533, 533))
        _load(window, qapp)
        _chrome(qapp, '26px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            if screen_533:
                _park_bottom(dialog, qapp)
            _fill(dialog, qapp, diameter='6', wall='3')
            _settle(qapp, 8)
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == (
                'A 3 mm wall fills a 6 mm tube. Make the wall less than 3 mm.')
            _assert_note_viewport_two_lines(dialog)
            seen = dialog._note.visibleRegion().boundingRect().height()
            lines = dialog._note.fontMetrics().lineSpacing()
            assert seen >= min(dialog._note.height(), 2 * lines), (
                seen, dialog._note.height())
            _assert_honesty_hfw(dialog)
            _assert_pairwise_no_overlap(dialog)
            _assert_on_screen(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')

    def test_533_26px_dpi96_box_fonts(self, window, qapp, monkeypatch, request):
        if _dpi() != 96 or _dejavu():
            _relaunch(request.node.nodeid, dpi=96, dejavu=False)
            return
        self._wall_fills(window, qapp, monkeypatch, screen_533=True)

    def test_533_26px_dpi144_box_fonts(self, window, qapp, monkeypatch, request):
        if _dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=False)
            return
        self._wall_fills(window, qapp, monkeypatch, screen_533=True)

    def test_default_26px_dpi144_box_fonts(
            self, window, qapp, monkeypatch, request):
        if _dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=False)
            return
        self._wall_fills(window, qapp, monkeypatch, screen_533=False)


class TestStatusReadableOn533At26px:
    """A refusal behind a grey OK stays readable on a 533 screen at 26 px."""

    def test_wall_refusal_visible(self, window, qapp, monkeypatch):
        monkeypatch.setattr(QScreen, 'availableGeometry',
                            lambda self: QRect(0, 0, 533, 533))
        _load(window, qapp)
        _chrome(qapp, '26px')
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, diameter='6', wall='3')
            _settle(qapp, 8)
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.WALL_TOO_THICK.format(
                wall='3', unit='mm', diameter='6', half='3')
            _assert_note_viewport_two_lines(dialog)
            seen = dialog._note.visibleRegion().boundingRect().height()
            lines = dialog._note.fontMetrics().lineSpacing()
            assert seen >= min(dialog._note.height(), 2 * lines), (
                seen, dialog._note.height())
            _assert_on_screen(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


class TestFooterHonestyNoteFloor:
    """QA2 FU3: `_pin_honesty`, `_reserve_footer`, and the note floor
    are not no-ops."""

    def test_pin_honesty_puts_the_line_above_ok(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            root = dialog.layout()
            line, buttons = dialog._honesty, dialog._buttons
            root.removeWidget(line)
            root.addWidget(line)
            assert root.indexOf(line) != root.indexOf(buttons) - 1
            dialog._pin_honesty()
            _settle(qapp, 4)
            assert line.parent() is dialog and line.isVisible()
            assert root.indexOf(line) == root.indexOf(buttons) - 1
            _assert_honesty_hfw(dialog)
        finally:
            _teardown(dialog)

    def test_floor_note_viewport_restores_two_lines(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            scroll, note = dialog._note_scroll, dialog._note
            floor = dialog._note_two_line_floor()
            assert floor >= 2 * int(note.fontMetrics().lineSpacing())
            scroll.setMinimumHeight(1)
            scroll.setMaximumHeight(1)
            assert int(scroll.minimumHeight()) < floor
            dialog._floor_note_viewport()
            assert int(scroll.minimumHeight()) >= floor
            assert int(scroll.maximumHeight()) >= floor
        finally:
            _teardown(dialog)

    def test_reserve_footer_reapplies_honesty_hfw(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            line = dialog._honesty
            span = max(1, int(line.width()))
            hfw = int(line.heightForWidth(span) or 0)
            assert hfw > 1
            line.setMinimumHeight(1)
            line.resize(int(line.width()), 1)
            assert int(line.minimumHeight()) < hfw
            dialog._reserve_footer()
            _settle(qapp, 4)
            _assert_honesty_hfw(dialog)
            assert _rect(dialog._note_scroll, dialog).intersected(
                _rect(line, dialog)).isEmpty()
            assert _rect(line, dialog).intersected(
                _rect(dialog._buttons, dialog)).isEmpty()
        finally:
            _teardown(dialog)

