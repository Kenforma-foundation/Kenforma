"""
Ctrl+K Sheet Metal Flat Pattern\u2026 (l39_665) over the ``kenforma.sheet_metal``
unfold API (#4662) on a real KenformaMainWindow (no GL). Pins: discovery and
palette parity, Width x Length seeded from the real ``window.selection``
(latest planar pick, not the first), plain refusals with OK off, flat view
== the API's ``unfold()``, one-write / one-undo round trip, Cancel / Esc,
mnemonics, font refit and DPI 144 / 533x533 fit cells (relaunched via
``L39_665_CHILD``).
"""

from __future__ import annotations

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
from PyQt6.QtGui import (  # noqa: E402
    QFont, QFontMetricsF, QImage, QKeySequence, QPalette, QScreen,
)
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QLabel, QPushButton,
    QWidget,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

from kenforma.sheet_metal import SheetMetalPart  # noqa: E402
import kenforma.ui.product_sheet_metal as M  # noqa: E402
import kenforma.ui.product_sheet_metal_dialog as D  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CMD_MODULE = 'kenforma.ui.product_commands.cmd_89_sheet_metal'
CHILD = 'L39_665_CHILD'
TITLE = 'Sheet Metal Flat Pattern\u2026'
LEADS = ('sheet', 'sheet metal', 'flat', 'flat pattern', 'base flange',
         'edge flange', 'flatten', 'unfold', 'k-factor', 'k factor',
         'bend allowance')
# Main's top-1 for these moves to second place (Lead ruling item).
MOVED = ('sh', 'she', 'shee', 'sheet', 'allo', 't me', 'flat', 'l f',
         't pat', 't patt', 't patte', 't patter', 't pattern')
KEEP = (('flange', 'Pipe Flange\u2026'), ('bend', 'Flex\u2026'))
SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='block')


@part.sketch(part.XY_plane, name='Base')
def base(sk):
    sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                 (40 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk


part.extrude(base, depth=10 * mm, name='Box')
"""
BLOCK = (
    "sheet_metal1 = SheetMetalPart(1.0 * mm, 1.0 * mm, k_factor=0.44, "
    "name='SheetMetal1')\n"
    "sheet_metal1.base_flange(100.0 * mm, 50.0 * mm)\n"
    "sheet_metal1.edge_flange('front', 20.0 * mm, angle_deg=90.0, "
    "direction='up')\n")
# Hand calc (t = R = 1, K = 0.44, 90 deg): BA = pi/2 * 1.44 = 2.2619,
# OSSB = 2, BD = 1.7381; flat 50 + 20 - 1.7381 = 68.2619.
FLAT_H = 68.261947
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-665</cachedir>
  <alias><family>sans-serif</family>
    <prefer><family>DejaVu Sans</family></prefer></alias>
  <alias><family>serif</family>
    <prefer><family>DejaVu Serif</family></prefer></alias>
  <alias><family>monospace</family>
    <prefer><family>DejaVu Sans Mono</family></prefer></alias>
</fontconfig>
"""


def _has_occ() -> bool:
    try:
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except Exception:
        return False
    return True


def _plain(text: str) -> None:
    for bad in ('SheetMetalPart', 'edge_flange', 'base_flange', 'unfold()',
                'outside setback', 'Traceback', 'Error:', "'"):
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
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid, *, dpi=None, dejavu=False, timeout: int = 400):
    env = os.environ.copy()
    env.pop('QT_FONT_DPI', None)
    if dpi is not None:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    env.pop('FONTCONFIG_FILE', None)
    if dejavu:
        conf = Path('/tmp/l39-665-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-665').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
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


def _assert_buttons_clear(dialog):
    box = _rect(dialog.findChild(QDialogButtonBox), dialog)
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        vp = body.viewport()
        r = QRect(vp.mapTo(dialog, vp.rect().topLeft()), vp.size())
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())
        return
    parts = [dialog._thickness, dialog._width, dialog._flange, dialog._flat]
    parts += list(dialog._edges.values())
    if int(dialog._note_scroll.height()) > 1:
        parts.append(dialog._note_scroll)
    for widget in parts:
        r = _rect(widget, dialog)
        assert box.intersected(r).isEmpty(), (box.getRect(), r.getRect())


def _assert_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for button in (dialog._ok, dialog._cancel):
        corner = button.mapToGlobal(button.rect().topLeft())
        assert available.contains(QRect(corner, button.size()))
        assert button.isVisible()


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    assert note.text()
    hfw = int(note.heightForWidth(max(int(note.width()), 1)) or 0)
    inner = dialog._note_scroll.widget()
    content_h = max(int(inner.height()), int(inner.minimumHeight()))
    assert int(note.height()) >= hfw or content_h >= hfw, (
        note.height(), content_h, hfw, note.text())
    assert int(note.maximumHeight()) >= hfw


def _park_bottom(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dialog.move(dialog.x(), dialog.y() + (
        available.y() + available.height()) - (frame.y() + frame.height()))
    _settle(qapp, 4)


def _assert_preview_tall(dialog):
    line = max(1, dialog._flat.fontMetrics().height())
    assert int(dialog._flat.height()) >= D.PREVIEW_LINES * line, (
        dialog._flat.height(), line, dialog._flat.sizeHint())
    assert D.BEND_WIDTH == 2.0
    assert set(dialog._flat.label_anchors()) == {'L', 'R', 'F', 'B'}
    anchors = dialog._flat.label_anchors()
    assert anchors['L'].x() < anchors['R'].x()
    assert anchors['B'].y() < anchors['F'].y()
    base = dialog._flat.base_rect()
    margin = D.BEND_WIDTH
    if int(base.width()) > 8 and int(base.height()) > 8:
        for letter, pos in anchors.items():
            assert base.contains(pos.toPoint()), (letter, pos, base.getRect())
        for letter, box in dialog._flat.letter_rects().items():
            assert box.left() >= base.left() + margin, (letter, box, base)
            assert box.right() <= base.right() - margin, (letter, box, base)
            assert box.top() >= base.top() + margin, (letter, box, base)
            assert box.bottom() <= base.bottom() - margin, (letter, box, base)


def _assert_fields_unclipped(dialog):
    fields = (dialog._thickness, dialog._radius, dialog._k,
              dialog._width, dialog._length, dialog._flange, dialog._angle)
    for edit in fields:
        need = (int(edit.fontMetrics().horizontalAdvance(edit.text()))
                + D._edit_chrome(edit))
        assert int(edit.width()) >= need, (
            edit.accessibleName(), edit.text(), edit.width(), need)


def _assert_note_visible(dialog):
    """At least two note lines, or the body-scroll path; never a 1 px strip."""
    note_h = int(dialog._note_scroll.height())
    assert note_h > 1, note_h
    line = max(1, int(dialog._note.fontMetrics().height()))
    assert (note_h >= 2 * line
            or getattr(dialog, '_body_scroll', None) is not None), (
        note_h, line, getattr(dialog, '_body_scroll', None))


def _form_widgets(dialog):
    widgets = [
        dialog._thickness, dialog._radius, dialog._k, dialog._width,
        dialog._length, dialog._flange, dialog._angle, dialog._direction,
        dialog._edges_label,
    ]
    widgets += list(dialog._edges.values())
    widgets += [lb for lb in dialog.findChildren(QLabel)
                if lb.buddy() is not None and lb is not dialog._note]
    return widgets


def _row_labels(dialog):
    """One-line form captions (not the wrapping note)."""
    labels = []
    for lab in dialog.findChildren(QLabel):
        try:
            if lab is dialog._note or lab.buddy() is None:
                continue
            if not lab.text().replace('&', ''):
                continue
            labels.append(lab)
        except RuntimeError:
            continue
    return labels


def _assert_one_painted_line(label):
    """Grab the label: one ink band, full caption. Not heightForWidth."""
    shown = label.text().replace('&', '')
    assert shown
    assert not label.wordWrap(), (shown, label.wordWrap())
    grab = label.grab()
    image = grab.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert image.width() > 0 and image.height() > 0, shown
    ratio = (image.width() / max(int(label.width()), 1)
             if int(label.width()) else 1.0)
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
    assert xs and ys, (shown, image.width(), image.height(), label.size())
    ink_h = max(ys) - min(ys) + 1
    ink_w = max(xs) - min(xs) + 1
    line = max(1.0, label.fontMetrics().height() * ratio)
    assert ink_h <= 1.45 * line, (shown, ink_h, line, image.height())
    need = QFontMetricsF(label.font()).horizontalAdvance(shown) * ratio
    assert ink_w >= 0.85 * need, (shown, ink_w, need, label.width())


def _assert_row_labels_one_line(dialog):
    labels = _row_labels(dialog)
    assert labels
    texts = {lab.text().replace('&', '') for lab in labels}
    joined = ' '.join(texts)
    assert 'K-factor' in joined, texts
    assert any('Width' in text for text in texts), texts
    assert any('Bend radius' in text and '(' in text for text in texts), texts
    assert any(text.startswith('Length') and '(' in text for text in texts), (
        texts)
    for lab in labels:
        _assert_one_painted_line(lab)


def _assert_letters_clear(dialog):
    view = dialog._flat
    strokes = view.stroke_segments()
    for letter, box in view.letter_rects().items():
        assert not view.box_hits_strokes(box, strokes), (letter, box)


def _assert_form_inside_viewport(dialog):
    """At 533 / 26 px, labels and fields sit in the body viewport (no h-clip)."""
    scroll = getattr(dialog, '_body_scroll', None)
    widgets = _form_widgets(dialog)
    if scroll is not None:
        vp = scroll.viewport()
        body = scroll.widget()
        assert int(body.width()) <= int(vp.width()) + 1, (
            body.width(), vp.width())
        assert int(body.minimumSizeHint().width()) <= int(vp.width()) + 1, (
            body.minimumSizeHint().width(), vp.width())
        host = vp
        right = int(vp.width())
    else:
        host = dialog
        right = int(dialog.width())
    for widget in widgets:
        try:
            if widget is None or not widget.isVisible():
                continue
        except RuntimeError:
            continue
        r = QRect(widget.mapTo(host, widget.rect().topLeft()), widget.size())
        assert r.left() >= -1, (widget, r.getRect())
        assert r.right() <= right + 1, (widget, r.getRect(), right)


def _assert_flange_sides(dialog, qapp):
    """Left vs right and front vs back occupy different widget regions."""
    _fill(dialog, qapp, **SIZE, edges=('left',))
    left = dict(dialog._flat.flange_rects())
    base = dialog._flat.base_rect()
    assert set(left) == {'left'}
    assert left['left'].center().x() < base.center().x(), (
        left['left'].getRect(), base.getRect())
    _fill(dialog, qapp, edges=('right',))
    right = dict(dialog._flat.flange_rects())
    base = dialog._flat.base_rect()
    assert set(right) == {'right'}
    assert right['right'].center().x() > base.center().x(), (
        right['right'].getRect(), base.getRect())
    assert left['left'].center().x() != right['right'].center().x()
    _fill(dialog, qapp, edges=('front',))
    front = dict(dialog._flat.flange_rects())
    base = dialog._flat.base_rect()
    assert set(front) == {'front'}
    assert front['front'].center().y() > base.center().y(), (
        front['front'].getRect(), base.getRect())
    _fill(dialog, qapp, edges=('back',))
    back = dict(dialog._flat.flange_rects())
    base = dialog._flat.base_rect()
    assert set(back) == {'back'}
    assert back['back'].center().y() < base.center().y(), (
        back['back'].getRect(), base.getRect())
    assert front['front'].center().y() != back['back'].center().y()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-sheet-metal.ini'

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


def _open(window, qapp, picks=('Box.top',)):
    window.selection.clear()
    for i, ident in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            None, ident)
    _settle(qapp)
    dialog = D.open_sheet_metal_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _fill(dialog, qapp, **texts):
    fields = {'thickness': dialog._thickness, 'radius': dialog._radius,
              'k_factor': dialog._k, 'width': dialog._width,
              'length': dialog._length, 'flange_length': dialog._flange,
              'angle': dialog._angle}
    for key, value in texts.items():
        if key == 'edges':
            for edge, box in dialog._edges.items():
                box.setChecked(edge in value)
        elif key == 'direction':
            dialog._direction.setCurrentIndex(0 if value == 'up' else 1)
        else:
            fields[key].setText(value)
    _settle(qapp, 4)


SIZE = dict(width='100', length='50')
GOOD = dict(SIZE, edges=('front',))
LIVE_REFUSALS = (
    (dict(thickness='0'), 'Thickness must be more than 0 mm.'),
    (dict(thickness='one'), 'Thickness must be a number in mm.'),
    (dict(radius='-1'), 'Bend radius must be 0 mm or more.'),
    (dict(k_factor='1.5'), M.K_RANGE),
    (dict(width=''), 'Width must be a number in mm.'),
    (dict(length='-5'), 'Length must be more than 0 mm.'),
    (dict(flange_length='0'), 'Flange length must be more than 0 mm.'),
    (dict(angle='180'), M.ANGLE),
    (dict(angle='0'), M.ANGLE),
    (dict(flange_length='1.5'), M.FLANGE_SHORT.format(need='2', unit='mm')),
)
APPLY_REFUSALS = (M.UNCHANGED, M.NO_PART, M.ASSEMBLY_REFUSAL, M.UNAVAILABLE,
                  str(M.Refusal(M.SOLID_FAILED, M.UNCHANGED)),
                  M.NAME_TAKEN.format(name='SheetMetal1'))


def every_refusal():
    return tuple(dict.fromkeys(
        [text for _f, text in LIVE_REFUSALS] + list(APPLY_REFUSALS)))


# -- discovery / hygiene -----------------------------------------------------

class TestDiscovery:
    def test_one_row(self):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SHEET_METAL]
        assert row.spec.title == TITLE
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_89_sheet_metal')

    def test_palette_top1_and_main_parity(self):
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_SHEET_METAL]
        for query in LEADS:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == TITLE, (query, top[:3])
        for query, keep in KEEP:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[:2] == [keep, TITLE], (query, top[:3])
        title = TITLE.rstrip('\u2026').lower()
        queries = {title[:i].strip() for i in range(1, len(title) + 1)}
        for text in (title,) + M.SHEET_METAL_KEYWORDS:
            queries |= {text[i:j].strip() for i in range(len(text))
                        for j in range(i + 1, len(text) + 1)}
        changed = set()
        for query in sorted(queries - {''}):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before and after[0] != before[0]:
                assert after[:2] == [TITLE, before[0]], (query, after[:3])
                changed.add(query)
        assert changed == set(MOVED), sorted(changed ^ set(MOVED))

    def test_disabled_reasons(self, window, qapp, monkeypatch):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_SHEET_METAL]
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.sheet_metal_disabled_reason(asm) == M.ASSEMBLY_REFUSAL
        writes = _count_writes(window)
        monkeypatch.setattr(M, 'sheet_metal_available', lambda: False)
        assert row.disabled_reason(window) == M.UNAVAILABLE
        assert D.open_sheet_metal_dialog(window) is None
        assert writes == []

    def test_import_is_qt_and_occ_free(self):
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'assert len(cmd.PRODUCT_COMMANDS) == 1\n'
            f'assert {D.__name__!r} not in sys.modules\n'
            "assert 'kenforma.sheet_metal' not in sys.modules\n"
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            'print("ok")\n')
        proc = subprocess.run([sys.executable, '-c', script], cwd=str(REPO),
                              capture_output=True, text=True, timeout=120,
                              env={**os.environ, 'PYTHONPATH': str(REPO)})
        assert proc.returncode == 0 and proc.stdout.strip() == 'ok', (
            proc.stdout + proc.stderr)


# -- model -------------------------------------------------------------------

def _spec(**over):
    base = dict(thickness=1.0, radius=1.0, k_factor=0.44, width=100.0,
                length=50.0, flange_length=20.0, angle=90.0, direction='up',
                edges=('front',), name='SheetMetal1', unit='mm')
    base.update(over)
    return M.SheetMetalSpec(**base)


class TestModel:
    def test_lines_mm_and_inch(self):
        assert '\n'.join(M.format_sheet_metal_lines(_spec())) + '\n' == BLOCK
        inch = _spec(thickness=0.06, radius=0.06, width=4.0, length=2.0,
                     flange_length=0.75, edges=('left', 'back'), unit='inch',
                     direction='down', angle=45.0, name='Cover')
        assert M.format_sheet_metal_lines(inch) == [
            "cover = SheetMetalPart(0.06 * inch, 0.06 * inch, "
            "k_factor=0.44, name='Cover')",
            'cover.base_flange(4.0 * inch, 2.0 * inch)',
            "cover.edge_flange('left', 0.75 * inch, angle_deg=45.0, "
            "direction='down')",
            "cover.edge_flange('back', 0.75 * inch, angle_deg=45.0, "
            "direction='down')"]

    def test_flat_is_the_api_unfold(self):
        fp, err = M.flat_pattern(_spec())
        assert err == ''
        direct = SheetMetalPart(1.0, 1.0, 0.44).base_flange(100.0, 50.0)
        direct.edge_flange('front', 20.0)
        assert fp.to_dict() == direct.unfold().to_dict()
        assert fp.height == pytest.approx(FLAT_H, abs=1e-6)
        summary = M.flat_summary(_spec(unit='inch', thickness=1 / 25.4,
                                       radius=1 / 25.4, width=100 / 25.4,
                                       length=50 / 25.4,
                                       flange_length=20 / 25.4), fp)
        assert summary['height'] == pytest.approx(FLAT_H / 25.4, rel=1e-9)
        assert summary['bends'][0][2] == pytest.approx(1.7380533 / 25.4,
                                                       rel=1e-6)

    def test_api_refusal_is_plain(self):
        _fp, err = M.flat_pattern(_spec(flange_length=1.5))
        assert err == M.FLANGE_SHORT.format(need='2', unit='mm')
        _fp, err = M.flat_pattern(_spec(flange_length=0.05, unit='inch',
                                        thickness=0.04, radius=0.04))
        assert err == M.FLANGE_SHORT.format(need='0.08', unit='in'), err
        _plain(err)

    def test_names(self):
        assert M.variable_for('SheetMetal12') == 'sheet_metal12'
        assert M.next_name(SOURCE) == 'SheetMetal1'
        assert M.next_name(SOURCE + BLOCK) == 'SheetMetal2'
        texts = M.default_texts('mm')
        assert M.validate_sheet_metal(texts, 'mm', SOURCE + BLOCK)[1] == (
            M.NAME_TAKEN.format(name='SheetMetal1'))
        for name, err in (('', M.NAME_EMPTY), ('9 sheets', M.NAME_BAD)):
            bad = M.SheetMetalTexts(**{**texts.__dict__, 'name': name})
            assert M.validate_sheet_metal(bad, 'mm', SOURCE) == (None, err)


# -- seed / live -------------------------------------------------------------

class TestSeed:
    def test_non_first_pick_seeds_the_base(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=('Box.top', 'Box.side_1'))
        try:
            # Box.top is 40 x 20; the latest pick Box.side_1 is 20 x 10.
            assert (dialog._width.text(), dialog._length.text()) == ('20', '10')
            assert D.SEEDED.format(face='Box.side_1') in dialog._note.text()
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)
        dialog = _open(window, qapp, picks=('Box.side_1', 'Box.top.edge_0'))
        try:
            assert (dialog._width.text(), dialog._length.text()) == ('40', '20')
            _fill(dialog, qapp, width='41')
            assert 'Size from' not in dialog._note.text()
        finally:
            _teardown(dialog)

    def test_no_run_uses_defaults(self, window, qapp):
        window._editor.setText(SOURCE)
        window._last_part = None
        dialog = _open(window, qapp, picks=('Box.top',))
        try:
            assert dialog.texts() == M.default_texts('mm')
        finally:
            _teardown(dialog)


class TestLive:
    def test_every_refusal_keeps_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, **GOOD)
            good = dialog.texts()
            assert dialog._ok.isEnabled(), dialog._note.text()
            for fields, text in LIVE_REFUSALS:
                _fill(dialog, qapp, **fields)
                assert dialog._note.text() == text
                assert not dialog._ok.isEnabled()
                assert dialog._flat.contour() == () or 'Flange' not in text
                _plain(text)
                _fill(dialog, qapp, **{k: getattr(good, k) for k in fields})
                assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_flat_view_and_note_track_the_api(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, **GOOD)
            direct = SheetMetalPart(1.0, 1.0, 0.44).base_flange(100.0, 50.0)
            direct.edge_flange('front', 20.0)
            fp = direct.unfold()
            assert dialog._flat.contour() == tuple(fp.outer_contour)
            assert len(dialog._flat.bend_segments()) == 1
            assert dialog._note.text() == (
                'Flat pattern 100 x 68.2619 mm, 1 bend.\n'
                'Each bend: allowance 2.2619 mm, deduction 1.7381 mm.\n'
                + D.STANDALONE + '\n' + D.NOT_DRAWN)
            _fill(dialog, qapp, edges=('front', 'left'))
            assert D.CORNER in dialog._note.text()
            assert len(dialog._flat.bend_segments()) == 2
            # #4662 (511cc3a8) refuses a relief at a two-flange corner; the
            # form offers no relief control and says so in plain words.
            corner = SheetMetalPart(1.0, 1.0).base_flange(100.0, 50.0)
            corner.edge_flange('front', 20.0).edge_flange('left', 20.0)
            with pytest.raises(ValueError, match='corner shared'):
                corner.bend_relief('front')
            assert not [w for w in dialog.findChildren(QWidget)
                        if 'relief' in (w.accessibleName() or '').lower()]
            assert 'relief' in D.CORNER and 'not available' in D.CORNER
            _plain(D.CORNER)
            _fill(dialog, qapp, edges=('front', 'back'))
            assert D.CORNER not in dialog._note.text()
            _fill(dialog, qapp, edges=())
            assert dialog._note.text().startswith(
                'Flat pattern 100 x 50 mm, no bends.')
            # Flange fields are not read with no edge ticked.
            _fill(dialog, qapp, angle='999')
            assert dialog._ok.isEnabled()
            contour = dialog._flat.contour()
            assert contour
            dialog._flat.set_pattern(
                SimpleNamespace(outer_contour=contour, bend_lines=()), None)
            assert dialog._flat.contour() == ()
            assert dialog._flat.flange_rects() == {}
        finally:
            _teardown(dialog)


# -- commit ------------------------------------------------------------------

def _ns(source):
    ns: dict = {}
    exec(compile(source, '<l39_665>', 'exec'), ns)
    return ns


class TestCommit:
    def test_ok_one_write_round_trips_and_undoes(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, **GOOD)
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text == before.replace(
                'from kenforma.part import Part\n',
                'from kenforma.part import Part\n' + M.IMPORT_LINE + '\n'
            ) + BLOCK, text
            assert window._last_part is not None
            smp = _ns(text)['sheet_metal1']
            assert smp.unfold().height == pytest.approx(FLAT_H, abs=1e-6)
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_second_part_imports_once(self, window, qapp):
        _load(window, qapp, SOURCE.replace(
            'from kenforma.part import Part\n',
            'from kenforma.part import Part\n' + M.IMPORT_LINE + '\n') + BLOCK)
        dialog = _open(window, qapp)
        try:
            assert dialog._name == 'SheetMetal2'
            dialog._ok.click()
            _settle(qapp, 8)
            text = window._editor.text()
            assert text.count(M.IMPORT_LINE) == 1
            assert "sheet_metal2 = SheetMetalPart(" in text
        finally:
            _teardown(dialog)

    def test_solid_failure_refuses_without_write(self, window, qapp,
                                                 monkeypatch):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        calls = []

        def boom(self):
            calls.append(1)
            raise RuntimeError('BRepAlgoAPI_Fuse failed')
        monkeypatch.setattr(SheetMetalPart, 'build_solid', boom)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, **GOOD)
            assert dialog._ok.isEnabled() and calls == []
            dialog._ok.click()
            _settle(qapp, 4)
            if _has_occ():
                assert calls == [1]
                assert dialog._note.text() == M.SOLID_FAILED
                _plain(dialog._note.text())
                assert not dialog._ok.isEnabled() and dialog.isVisible()
                assert writes == [] and window._editor.text() == before
            else:
                assert calls == []
                assert len(writes) == 1
        finally:
            _teardown(dialog)

    def test_rebuild_error_rolls_back(self, window, qapp, monkeypatch):
        from kenforma.ui import rebuild_after_edit as R
        _load(window, qapp)
        before = window._editor.text()
        monkeypatch.setattr(R, 'run_after_edit', lambda w: SimpleNamespace(
            should_roll_back=True, message='boom'))
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, **GOOD)
            dialog._ok.click()
            _settle(qapp, 8)
            assert window._editor.text() == before
            assert dialog.isVisible()
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _fill(dialog, qapp, **GOOD)
            assert dialog._ok.isEnabled()
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before and writes == []
        finally:
            _teardown(dialog)

    def test_mnemonics_unique(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            texts += [b.text() for b in dialog.findChildren(QCheckBox)]
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) >= 11 and len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


# -- typography / on-screen ----------------------------------------------------

def _live_equals_fresh(window, qapp):
    _load(window, qapp)

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13, fresh_26 = fresh('13px'), fresh('26px')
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
        if dejavu != _dejavu():
            _relaunch(request.node.nodeid, dpi=_dpi(), dejavu=dejavu)
            return
        _live_equals_fresh(window, qapp)


def _on_533(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, '26px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _park_bottom(dialog, qapp)
        # The eight-line preview may body-scroll on 533 at 26 px; the
        # note still keeps a visible scroll of its own (not a 1 px strip)
        # and the button box stays clear of the form.
        _assert_note_visible(dialog)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        _assert_preview_tall(dialog)
        _assert_form_inside_viewport(dialog)
        _assert_fields_unclipped(dialog)
        if live_grow:
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() - margin)
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            _fill(dialog, qapp, edges=('front', 'left'))
            assert D.CORNER in dialog._note.text()
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(
                dialog._ok.rect().topLeft()).y() == ok_y
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            _assert_note_reaches_hfw(dialog)
            _fill(dialog, qapp, flange_length='1.5')
            assert not dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_note_visible(dialog)
            _assert_form_inside_viewport(dialog)
            return
        long_note = ' '.join([D.CORNER] * 12)
        for text in every_refusal() + (long_note,):
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            _settle(qapp, 6)
            _assert_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear(dialog)
            _assert_note_visible(dialog)
            _assert_form_inside_viewport(dialog)
        _fill(dialog, qapp, **SIZE, edges=('left', 'right', 'front', 'back'))
        _park_bottom(dialog, qapp)
        dialog.set_status(long_note)
        _settle(qapp, 6)
        _assert_on_screen(dialog)
        _assert_buttons_clear(dialog)
        _assert_preview_tall(dialog)
        _assert_note_reaches_hfw(dialog)
        _assert_note_visible(dialog)
        _assert_form_inside_viewport(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    @pytest.mark.parametrize('live_grow', [False, True])
    @pytest.mark.parametrize('dejavu', [False, True])
    def test_533_dpi144(self, window, qapp, monkeypatch, request, dejavu,
                        live_grow):
        if _dpi() != 144 or dejavu != _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        _on_533(window, qapp, monkeypatch, live_grow=live_grow)


def _preview_on_533(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        _park_bottom(dialog, qapp)
        _assert_preview_tall(dialog)
        _assert_flange_sides(dialog, qapp)
        _fill(dialog, qapp, **SIZE, edges=('left', 'right', 'front', 'back'))
        long_note = ' '.join([D.CORNER] * 12)
        dialog.set_status(long_note)
        _settle(qapp, 6)
        _park_bottom(dialog, qapp)
        _assert_preview_tall(dialog)
        _assert_buttons_clear(dialog)
        _assert_on_screen(dialog)
        _assert_note_reaches_hfw(dialog)
        _assert_note_visible(dialog)
        _assert_form_inside_viewport(dialog)
        assert len(dialog._flat.flange_rects()) == 4
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestPreview:
    @pytest.mark.parametrize('font_spec', ['13px', '26px'])
    @pytest.mark.parametrize('dpi', [96, 144])
    def test_533_flange_sides(self, window, qapp, monkeypatch, request,
                              font_spec, dpi):
        if _dpi() != dpi:
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        _preview_on_533(window, qapp, monkeypatch, font_spec)


class TestFields:
    @pytest.mark.parametrize('font_spec', ['13px', '20px', '26px'])
    @pytest.mark.parametrize('dpi', [96, 144])
    def test_numbers_are_not_clipped(self, window, qapp, request, font_spec,
                                     dpi):
        if _dpi() != dpi:
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        _load(window, qapp)
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_fields_unclipped(dialog)
            _fill(dialog, qapp, thickness='1.5', radius='0.75',
                  k_factor='0.44', width='120.5', length='60.25')
            _assert_fields_unclipped(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


class TestHClip:
    @pytest.mark.parametrize('dpi', [96, 144])
    def test_533_26px_form_fits_viewport(self, window, qapp, monkeypatch,
                                         request, dpi):
        if _dpi() != dpi:
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        monkeypatch.setattr(
            QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
        _load(window, qapp)
        _chrome(qapp, '26px')
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _park_bottom(dialog, qapp)
            _assert_note_visible(dialog)
            _assert_form_inside_viewport(dialog)
            _assert_fields_unclipped(dialog)
            _fill(dialog, qapp, thickness='1.5', radius='0.75',
                  k_factor='0.44', width='120.5', length='60.25',
                  flange_length='12.75', angle='135.5')
            _settle(qapp, 6)
            _assert_fields_unclipped(dialog)
            _assert_form_inside_viewport(dialog)
            _assert_note_visible(dialog)
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


class TestRowLabels:
    @pytest.mark.parametrize('font_spec', ['13px', '14pt', '20px', '26px'])
    @pytest.mark.parametrize('dpi', [96, 144])
    @pytest.mark.parametrize('screen', ['default', '533'])
    def test_one_painted_line(self, window, qapp, monkeypatch, request,
                              font_spec, dpi, screen):
        if _dpi() != dpi:
            _relaunch(request.node.nodeid, dpi=dpi)
            return
        if screen == '533':
            monkeypatch.setattr(
                QScreen, 'availableGeometry',
                lambda self: QRect(0, 0, 533, 533))
        _load(window, qapp)
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_row_labels_one_line(dialog)
            _assert_form_inside_viewport(dialog)
            _assert_fields_unclipped(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


THIN_BASES = (
    ('20', '10', '15'),
    ('200', '20', '5'),
    ('10', '120', '30'),
)


class TestLetters:
    @pytest.mark.parametrize('base', THIN_BASES)
    @pytest.mark.parametrize('font_spec', ['13px', '26px'])
    def test_letters_clear_strokes(self, window, qapp, base, font_spec):
        _load(window, qapp)
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp)
        try:
            width, length, flange = base
            _fill(dialog, qapp, width=width, length=length,
                  flange_length=flange,
                  edges=('left', 'right', 'front', 'back'))
            _settle(qapp, 6)
            _assert_letters_clear(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')
