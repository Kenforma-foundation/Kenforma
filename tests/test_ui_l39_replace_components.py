"""
tests/test_ui_l39_replace_components.py
=======================================
Ctrl+K Replace Components… over the shipped ``Assembly.insert``.

Point one component, or all instances of its part, at another part
file. Mates re-attach by face name. Live preflight builds the edited
assembly (cache off) so OK stays off with a plain reason until it
builds and the mates settle. OK swaps the insert line's path string
(one undo step).

Real KenformaMainWindow at 1400x900 (no GL). DPI and font-env cells
relaunch this file's own node in a subprocess (``L39_676_CHILD``)
with ``FONTCONFIG_FILE=ci/probe/dejavu-only.conf`` passed explicitly
when the child is the exclusive DejaVu set. No display marker.
One-line captions are pinned by grab at 13 px and 26 px.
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

from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.primary_chrome import (  # noqa: E402
    COMMAND_REGISTRY, filter_commands, spec_should_grey,
)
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
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QLabel, QPushButton,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_replace_components as M  # noqa: E402
import kenforma.ui.product_replace_components_dialog as D  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CMD_MODULE = 'kenforma.ui.product_commands.cmd_97_replace_components'
CHILD = 'L39_676_CHILD'
TITLE = M.TITLE
# cmd_91 display states, cmd_94 static study, cmd_95 equation curve,
# cmd_96 sweep 3d are open siblings; keep them out of the MOVED pin.
OPEN_SIBLINGS = ('cmd_91_', 'cmd_94_', 'cmd_95_', 'cmd_96_')
LEADS = (
    'replace components', 'replace component', 'swap component',
    'replace part', 'swap part',
)
KEEP = (
    ('replace face', 'Replace Face\u2026'),
    ('change', 'Set Material\u2026'),
    ('chang', 'Set Material\u2026'),
    ('hang', 'Set Material\u2026'),
    ('hange', 'Set Material\u2026'),
    ('sketch', ''),
    ('fillet', ''),
)
# Filled from the palette sweep on origin/main (b23b6621) plus this row.
# Bare 'change' / 'chang' / 'hang' / 'hange' stay Set Material… (no
# 'change' stem on this command).
MOVED = {
    'ce co': 'Configure Component\u2026',
    'components': 'Component Circular Pattern\u2026',
    'e part': 'Delete Component\u2026',
    'ents': 'Component Circular Pattern\u2026',
    'epl': 'Replace Face\u2026',
    'epla': 'Replace Face\u2026',
    'eplac': 'Replace Face\u2026',
    'eplace': 'Replace Face\u2026',
    'mponents': 'Component Circular Pattern\u2026',
    'nents': 'Component Circular Pattern\u2026',
    'omponents': 'Component Circular Pattern\u2026',
    'onents': 'Component Circular Pattern\u2026',
    'ponents': 'Component Circular Pattern\u2026',
    'repl': 'Replace Face\u2026',
    'repla': 'Replace Face\u2026',
    'replac': 'Replace Face\u2026',
    'replace': 'Replace Face\u2026',
}

PLATE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(outline, depth=8.0 * mm, name='Slab')
"""
LONG_PLATE = PLATE.replace("name='plate'", "name='long_plate'")
THIN_PLATE = PLATE.replace("name='plate'", "name='thin_plate'").replace(
    'depth=8.0 * mm', 'depth=4.0 * mm')
BLOCK = PLATE.replace("name='plate'", "name='block'").replace(
    "name='Slab'", "name='Block'")
HELPER = """\
# helper, not a part
def helper():
    return 1
"""
FILES = {
    'plate.kenforma': PLATE,
    'long_plate.kenforma': LONG_PLATE,
    'lib/thin_plate.kenforma': THIN_PLATE,
    'block.kenforma': BLOCK,
    'helper.kenforma': HELPER,
    'notes.txt': 'notes\n',
}
ASM = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm
asm = Assembly(
    name='rig',
    units=UnitSystem('mm', 'degree'),
)
base = asm.insert('plate.kenforma', name='base')
top = asm.insert('plate.kenforma', name='top')
side = asm.insert("plate.kenforma", name='side')
asm.mate_fixed(base, name='ground')
asm.mate_coincident(base.face('Slab.top'), top.face('Slab.bottom'), name='stack')
asm.mate_coincident(top.face('+Z'), side.face('-Z'), name='lay')
"""
LOOP = ASM + """\
for i in range(2):
    asm.insert('plate.kenforma', name=f'bolt_{i}')
"""
MANY = ASM + """\
for i in range(7):
    asm.mate_coincident(top.face('+Z'), side.face('-Z'), name=f'x_{i}')
"""
READY_TOP = (
    'top: plate.kenforma \u2192 long_plate.kenforma. It keeps its '
    'name, place and its 2 mates (stack, lay). OK replaces it in '
    'the file (one undo step).'
)


def _plain(text: str) -> None:
    body = text or ''
    for bad in ('Execution error', 'Traceback', 'FeatureBuildError',
                'PartInstance', 'Assembly.insert', 'ValueError',
                'TypeError', 'NoneType'):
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
    if os.environ.get('L39_676_FULL_DEJAVU'):
        font.setFamily('DejaVu Sans')
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)
    assert qapp.font().pixelSize() == int(font_spec[:-2]) or \
        qapp.font().pointSize() == int(font_spec[:-2]), font_spec


def _dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _fontconfig_file() -> str:
    Path('/tmp/kf-probe-fc-dejavu').mkdir(parents=True, exist_ok=True)
    return str(REPO / 'ci' / 'probe' / 'dejavu-only.conf')


def _font_env() -> str:
    if os.environ.get('FONTCONFIG_FILE'):
        return 'only'
    if os.environ.get('L39_676_FULL_DEJAVU'):
        return 'full'
    return 'box'


def _relaunch(nodeid, *, dpi=None, dejavu=False, font_env=None,
              timeout: int = 400):
    env = os.environ.copy()
    env.pop('QT_FONT_DPI', None)
    if dpi is not None:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    env.pop('FONTCONFIG_FILE', None)
    env.pop('L39_676_FULL_DEJAVU', None)
    if font_env is None:
        font_env = 'only' if dejavu else 'box'
    if font_env == 'only':
        env['FONTCONFIG_FILE'] = _fontconfig_file()
    elif font_env == 'full':
        env['L39_676_FULL_DEJAVU'] = '1'
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         '-p', 'no:pytestqt', '-o', 'addopts=', nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True,
        timeout=timeout)
    combined = proc.stdout + proc.stderr
    # Qt offscreen spam drowns the real assertion; keep pytest's summary.
    lines = [ln for ln in combined.splitlines()
             if 'propagateSizeHints' not in ln]
    out = '\n'.join(lines)[-4000:]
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


def _viewport_rect(scroll, host):
    view = scroll.viewport()
    return QRect(view.mapTo(host, view.rect().topLeft()), view.size())


def _overlap_rects(dialog):
    named = []
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        named.append(('body', _viewport_rect(body, dialog)))
    else:
        for widget in dialog._body_fields():
            named.append((widget.accessibleName() or widget.objectName(),
                          _rect(widget, dialog)))
    note = getattr(dialog, '_note_scroll', None)
    if note is not None and int(note.height()) > 1:
        named.append(('note', _viewport_rect(note, dialog)))
    box = dialog.findChild(QDialogButtonBox)
    named.append(('buttons', _rect(box, dialog)))
    return named


def _assert_buttons_clear(dialog):
    box = _rect(dialog.findChild(QDialogButtonBox), dialog)
    for name, r in _overlap_rects(dialog):
        if name == 'buttons':
            continue
        assert box.intersected(r).isEmpty(), (
            name, box.getRect(), r.getRect())


def _assert_pairwise_clear(dialog):
    """Fields (clipped to the body viewport), note, and buttons."""
    named = []
    body = getattr(dialog, '_body_scroll', None)
    vp = _viewport_rect(body, dialog) if body is not None else None
    for widget in dialog._body_fields():
        r = _rect(widget, dialog)
        if vp is not None:
            r = r.intersected(vp)
            if r.isEmpty():
                continue
        named.append((widget.accessibleName() or widget.objectName(), r))
    note = getattr(dialog, '_note_scroll', None)
    if note is not None and int(note.height()) > 1:
        named.append(('note', _viewport_rect(note, dialog)))
    box = dialog.findChild(QDialogButtonBox)
    named.append(('buttons', _rect(box, dialog)))
    for i, (a, ra) in enumerate(named):
        for b, rb in named[i + 1:]:
            hit = ra.intersected(rb)
            assert hit.isEmpty(), (
                a, b, ra.getRect(), rb.getRect(), hit.getRect())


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


def _assert_one_painted_line(widget, shown=None):
    """Grab the widget: one ink band, full caption. Not heightForWidth."""
    shown = shown if shown is not None else str(widget.text()).replace('&', '')
    assert shown
    if isinstance(widget, QLabel):
        assert not widget.wordWrap(), (shown, widget.wordWrap())
    grab = widget.grab(widget.rect())
    image = grab.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert image.width() > 0 and image.height() > 0, shown
    ratio = (image.width() / max(int(widget.width()), 1)
             if int(widget.width()) else 1.0)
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
    settings_file = tmp_path / 'l39-replace-components.ini'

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
    built._viewport.load_part = lambda *a, **k: None
    built._viewport.load_assembly = lambda *a, **k: None
    built._auto_run_cb.setChecked(False)
    built._l39_tmp = tmp_path
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


def _folder(window):
    return window._l39_tmp / 'asm'


def _load(window, qapp, asm: str = ASM):
    folder = _folder(window)
    for rel, text in FILES.items():
        dest = folder / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding='utf-8')
    (folder / 'sub.kenforma').write_text(ASM, encoding='utf-8')
    (folder.parent / 'outside.kenforma').write_text(
        FILES['plate.kenforma'], encoding='utf-8')
    dest = folder / 'rig.kenforma'
    dest.write_text(asm, encoding='utf-8')
    window._load_file(dest)
    _settle(qapp, 8)
    if M.current_assembly(window) is None:
        window._run_now_after_edit()
        _settle(qapp, 8)
    assembly = M.current_assembly(window)
    assert assembly is not None
    return assembly


def _open(window, qapp, picks=(('top', 'Slab.bottom'),), path=None):
    window.selection.clear()
    for i, (inst, face) in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            inst, face)
    _settle(qapp)
    dialog = D.open_replace_components_dialog(window)
    assert dialog is not None
    if path is not None:
        dialog._path.setText(path)
    _settle(qapp, 6)
    return dialog


def _fill(dialog, qapp, *, component=None, all_instances=None, path=None):
    if component is not None:
        dialog._component.setCurrentIndex(
            dialog._component.findData(component))
    if all_instances is not None:
        dialog._all.setChecked(all_instances)
    if path is not None:
        dialog._path.setText(path)
    _settle(qapp, 4)


def _built(window):
    from kenforma.runner import KenformaRunner
    path = _folder(window) / 'rig.kenforma'
    result = KenformaRunner().run(str(path), source=window._editor.text())
    assert result.success, result.errors
    return {i.name: Path(i.source_path).name for i in result.assembly.instances}


def _assert_row_labels_one_line(dialog):
    labels = _row_labels(dialog)
    texts = {lab.text().replace('&', '') for lab in labels}
    assert texts == {'Component', 'With part', 'Mates'}, texts
    for lab in labels:
        shown = lab.text().replace('&', '')
        need = QFontMetricsF(lab.font()).horizontalAdvance(shown)
        assert need <= lab.width() + 1, (shown, need, lab.width())
        _assert_one_painted_line(lab)
    for widget in (dialog._all, dialog._browse):
        _assert_one_painted_line(widget, widget.text().replace('&', ''))


def _assert_rows_keep_hint(dialog):
    for widget in dialog._body_fields():
        hint = int(widget.sizeHint().height())
        assert widget.height() >= hint, (
            widget.accessibleName(), widget.height(), hint)
    for lab in _row_labels(dialog):
        hint = int(lab.sizeHint().height())
        assert lab.height() >= hint, (lab.text(), lab.height(), hint)


def _assert_fields_in_viewport(dialog):
    body = getattr(dialog, '_body_scroll', None)
    if body is None:
        return
    vp = _viewport_rect(body, dialog)
    for widget in dialog._body_fields():
        r = _rect(widget, dialog)
        assert r.right() <= vp.right() + 1, (
            widget.accessibleName(), r.getRect(), vp.getRect())
    assert body.horizontalScrollBar().maximum() == 0
    assert body.widget().width() <= body.viewport().width()


def _assert_value_cells_grabbed(dialog, font_spec):
    """No numeric cells on this form. Both text fields paint their typical
    value in full (grab: one ink band >= 85 % of the advance) and the
    advance fits the field's text rect, at every font size (QA2 #4673 A1)."""
    shown = dialog._path.text()
    assert shown == D.PATH_SAMPLE and '/' in shown, shown
    # The base re-lays a checkbox out from its accessible name at big
    # fonts: the caption must stay 'All instances' at every size.
    assert dialog._all.text().replace('&', '') == 'All instances', (
        font_spec, dialog._all.text())
    assert dialog._path.toolTip() == shown
    _assert_one_painted_line(dialog._path, shown)
    margins = dialog._path.textMargins()
    room = dialog._path.contentsRect().width() - margins.left() \
        - margins.right() - 4
    need = QFontMetricsF(dialog._path.font()).horizontalAdvance(shown)
    assert need <= room, (font_spec, shown, need, room)
    combo = dialog._component
    text = combo.currentText()
    assert text == D.COMPONENT_SAMPLE, text
    assert combo.displayed_text() == text, (font_spec, combo.displayed_text())
    need = QFontMetricsF(combo.font()).horizontalAdvance(text)
    assert need <= combo._edit_field_width(), (
        font_spec, text, need, combo._edit_field_width())
    _assert_one_painted_line(combo, text)


LIVE_REFUSALS = (
    (dict(path=''), M.NEED_PATH),
    (dict(path='notes.txt'), M.NOT_KENFORMA.format(path='notes.txt')),
    (dict(path='gone.kenforma'), M.NO_FILE.format(path='gone.kenforma')),
    (dict(path='rig.kenforma'), M.SELF_FILE.format(path='rig.kenforma')),
    (dict(path='../outside.kenforma'),
     M.OUTSIDE.format(path='../outside.kenforma')),
    (dict(path='sub.kenforma'), M.IS_ASSEMBLY.format(path='sub.kenforma')),
    (dict(path='helper.kenforma'),
     M.NOT_A_PART.format(path='helper.kenforma')),
    (dict(path='plate.kenforma'),
     M.SAME_FILE.format(name='top', path='plate.kenforma')),
    (dict(path='block.kenforma'),
     M.MISSING_FACE.format(name='top', face='Slab.bottom',
                           path='block.kenforma')),
    (dict(path='block.kenforma', all_instances=True),
     M.MISSING_FACE_ALL.format(face='Slab.top', path='block.kenforma')),
)


def every_refusal():
    return tuple(dict.fromkeys(
        [text for _f, text in LIVE_REFUSALS]
        + [M.NEED_COMPONENT, M.NEED_RUN, M.UNSAVED, M.ASSEMBLY_ONLY,
           M.NO_COMPONENTS, M.UNKNOWN_COMPONENT.format(name='x'),
           M.NO_LINE.format(name='x'),
           M.SHARED_LINE.format(name='bolt_0', others='bolt_1'),
           M.NOT_SETTLED.format(path='a.kenforma', mate='m'),
           M.NOT_BUILT.format(path='a.kenforma', error='boom'),
           M.LOST_COMPONENT.format(path='a.kenforma', name='x')]))


# -- discovery / hygiene -----------------------------------------------------

class TestDiscovery:
    def test_one_row(self):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_REPLACE_COMPONENTS]
        assert row.spec.title == TITLE
        assert row.spec.group == 'Assembly'
        assert row.spec.contexts == frozenset(('assembly',))
        assert row.origin.endswith('.cmd_97_replace_components')
        assert M.KEY_REPLACE_COMPONENTS not in {s.key for s in COMMAND_REGISTRY}

    def test_palette_leads_and_keeps(self):
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        for query in LEADS:
            top = [r.title for r in filter_commands(query, specs)]
            assert top[0] == TITLE, (query, top[:3])
        old = [s for s in specs if s.key != M.KEY_REPLACE_COMPONENTS]
        for query, keep in KEEP:
            top = [r.title for r in filter_commands(query, specs)]
            want = keep or filter_commands(query, old)[0].title
            assert top[0] == want, (query, top[:3])

    def test_palette_sweep_moves_exactly_the_moved_table(self):
        rows = [r for r in _discovered()
                if not r.origin.rsplit('.', 1)[-1].startswith(OPEN_SIBLINGS)]
        new = [r.spec for r in rows] + list(COMMAND_REGISTRY)
        old = [s for s in new if s.key != M.KEY_REPLACE_COMPONENTS]
        title = TITLE.rstrip('\u2026').lower()
        queries = {title[:i].strip() for i in range(1, len(title) + 1)}
        for text in (title,) + M.KEYWORDS:
            queries |= {text[i:j].strip() for i in range(len(text))
                        for j in range(i + 1, len(text) + 1)}
        moved = {}
        for query in sorted(queries - {''}):
            before = filter_commands(query, old)
            after = filter_commands(query, new)
            if before and after[0].title != before[0].title:
                assert after[0].title == TITLE, (query, after[:3])
                assert after[1].title == before[0].title, (query, after[:3])
                moved[query] = before[0].title
        assert moved == MOVED

    def test_change_in_part_doc_is_set_material(self, window, qapp):
        folder = _folder(window)
        dest = folder / 'plate.kenforma'
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(FILES['plate.kenforma'], encoding='utf-8')
        window._load_file(dest)
        _settle(qapp, 8)
        assert M.current_assembly(window) is None
        specs = [r.spec for r in _discovered()] + list(COMMAND_REGISTRY)
        ranked = filter_commands('change', specs)
        assert ranked[0].title == 'Set Material\u2026', [
            r.title for r in ranked[:4]]
        assert spec_should_grey(ranked[0], window) is False
        window._open_command_palette()
        pal = window._command_palette
        try:
            pal._query.setText('change')
            _settle(qapp, 6)
            item = pal._list.item(0)
            assert item is not None
            assert item.text().startswith('Set Material'), item.text()
            assert item.data(Qt.ItemDataRole.UserRole + 1) is not False
            row = pal._visible[0]
            assert row.spec.title == 'Set Material\u2026'
            assert spec_should_grey(row.spec, window) is False
        finally:
            pal.hide()

    def test_disabled_reasons(self, window, qapp):
        row = {c.spec.key: c for c in _discovered()}[M.KEY_REPLACE_COMPONENTS]
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        assert M.replace_components_disabled_reason(None) == M.NEED_RUN
        part = SimpleNamespace(_mate_result=None)
        assert M.replace_components_disabled_reason(part) == M.ASSEMBLY_ONLY
        unsaved = SimpleNamespace(
            _mate_result=window._mate_result, _file_path=None)
        assert M.replace_components_disabled_reason(unsaved) == M.UNSAVED
        empty = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=SimpleNamespace(
                instances=[])), _file_path=window._file_path)
        assert M.replace_components_disabled_reason(empty) == M.NO_COMPONENTS
        writes = _count_writes(window)
        window._mate_result = None
        assert row.disabled_reason(window) == M.ASSEMBLY_ONLY
        assert D.open_replace_components_dialog(window) is None
        assert writes == []

    def test_import_is_qt_and_occ_free(self):
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'assert len(cmd.PRODUCT_COMMANDS) == 1\n'
            f'assert {D.__name__!r} not in sys.modules\n'
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            "assert 'kenforma.runner' not in sys.modules\n"
            'print("ok")\n')
        proc = subprocess.run([sys.executable, '-c', script], cwd=str(REPO),
                              capture_output=True, text=True, timeout=120,
                              env={**os.environ, 'PYTHONPATH': str(REPO)})
        assert proc.returncode == 0 and proc.stdout.strip() == 'ok', (
            proc.stdout + proc.stderr)


# -- model -------------------------------------------------------------------

class TestModel:
    def test_insert_sites(self):
        sites = M.insert_sites(LOOP)
        assert [(s.path, s.name, s.in_loop) for s in sites] == [
            ('plate.kenforma', 'base', False),
            ('plate.kenforma', 'top', False),
            ('plate.kenforma', 'side', False),
            ('plate.kenforma', '', True)]
        for s in sites:
            assert LOOP[s.start:s.end] in ("'plate.kenforma'",
                                           '"plate.kenforma"')
        assert M.insert_sites('def (') == ()
        assert M.insert_sites("a = asm.insert(path_var, name='a')\n") == ()

    def test_plan_swaps_only_the_literal_and_keeps_quotes(self):
        spans = tuple((s.start, s.end) for s in M.insert_sites(ASM))
        spec = M.ReplaceSpec('side', False, 'lib/thin_plate.kenforma',
                             'plate.kenforma', ('side',), (spans[2],))
        edit = M.plan_replace(ASM, spec)
        assert edit.text == ASM.replace(
            'side = asm.insert("plate.kenforma"',
            'side = asm.insert("lib/thin_plate.kenforma"')
        assert edit.call_line == 9
        assert edit.summary == M.REPLACED.format(
            names='side', path='lib/thin_plate.kenforma')
        every = M.ReplaceSpec('top', True, 'long_plate.kenforma',
                              'plate.kenforma', ('base', 'top', 'side'), spans)
        text = M.plan_replace(ASM, every).text
        assert text.count('long_plate.kenforma') == 3
        assert text.replace('long_plate', 'plate') == ASM
        stale = M.ReplaceSpec('top', False, 'x.kenforma', 'plate.kenforma',
                              ('top',), ((0, 4),))
        assert isinstance(M.plan_replace(ASM, stale), Refusal)

    def test_kernel_copy_is_plain(self):
        spec = M.ReplaceSpec('top', False, 'block.kenforma', 'plate.kenforma',
                             ('top',), ())
        kernel = ("Execution error: PartInstance.face('Slab.bottom'): not a "
                  "canonical direction, and 'block' has no face of that name "
                  "whose position can be predicted.")
        assert M.plain_build_error(kernel, spec) == M.MISSING_FACE.format(
            name='top', face='Slab.bottom', path='block.kenforma')
        assert M.plain_build_error(
            "Execution error: Assembly.insert: boom.", spec) == (
            M.NOT_BUILT.format(path='block.kenforma', error='boom'))
        for text in every_refusal():
            _plain(text)

    def test_check_result_settles_and_keeps_components(self):
        spec = M.ReplaceSpec('top', False, 'a.kenforma', 'plate.kenforma',
                             ('top',), ())
        inst = SimpleNamespace(name='top')
        ref = SimpleNamespace(instance=inst, name='+Z')
        mate = SimpleNamespace(name='lay', entity_a=ref, entity_b=None)
        asm = SimpleNamespace(instances=[inst], mates=[mate],
                              mate_residuals=lambda: {'lay': 0.5})
        ok = SimpleNamespace(success=True, assembly=asm)
        assert M.check_result(ok, spec) == M.NOT_SETTLED.format(
            path='a.kenforma', mate='lay')
        asm.mate_residuals = lambda: {'lay': 0.0}
        assert M.check_result(ok, spec) == ''
        asm.instances = []
        assert M.check_result(ok, spec) == M.LOST_COMPONENT.format(
            path='a.kenforma', name='top')
        assert M.check_result(None, spec).startswith('With a.kenforma')

    def test_validate_checks_in_form_order(self, window, qapp):
        assembly = _load(window, qapp)
        folder = _folder(window).resolve()
        args = (ASM, assembly, folder)
        assert M.validate_replace(*args, '', False, '') == (
            None, M.NEED_COMPONENT)
        assert M.validate_replace(*args, 'nope', False, '') == (
            None, M.UNKNOWN_COMPONENT.format(name='nope'))
        assert M.validate_replace(ASM, None, folder, 'top', False, 'x') == (
            None, M.NEED_RUN)
        assert M.validate_replace(ASM, assembly, None, 'top', False, 'x') == (
            None, M.UNSAVED)
        spec, err = M.validate_replace(*args, 'top', False,
                                       ' long_plate.kenforma ')
        assert err == '' and spec.new_path == 'long_plate.kenforma'
        assert spec.old_path == 'plate.kenforma' and spec.components == (
            'top',)
        spec, err = M.validate_replace(*args, 'top', True,
                                       'lib\\thin_plate.kenforma')
        assert err == '' and spec.components == ('base', 'top', 'side')
        assert spec.new_path == 'lib/thin_plate.kenforma'
        assert len(spec.spans) == 3

    def test_loop_line_needs_all_instances(self, window, qapp):
        assembly = _load(window, qapp, LOOP)
        folder = _folder(window).resolve()
        spec, err = M.validate_replace(LOOP, assembly, folder, 'bolt_0', False,
                                       'long_plate.kenforma')
        assert spec is None and err == M.SHARED_LINE.format(
            name='bolt_0', others='base, top, side, bolt_1')
        spec, err = M.validate_replace(LOOP, assembly, folder, 'bolt_0', True,
                                       'long_plate.kenforma')
        assert err == '' and len(spec.spans) == 4
        assert spec.components == ('base', 'top', 'side', 'bolt_0', 'bolt_1')


# -- seed / live -------------------------------------------------------------

class TestSeed:
    def test_non_first_pick_preselects_its_component(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=(('side', '-Z'), ('top', '+Z')))
        try:
            assert dialog._component.currentIndex() == 2
            assert dialog.component() == 'side'
            assert dialog._component.currentText() == (
                'side \u2014 plate.kenforma')
            assert dialog.mate_texts() == ('lay: -Z on side',)
        finally:
            _teardown(dialog)
        dialog = _open(window, qapp)
        try:
            assert dialog.component() == 'top'
            assert dialog._component.currentIndex() == 1
            assert dialog.mate_texts() == ('stack: Slab.bottom on top',
                                           'lay: +Z on top')
        finally:
            _teardown(dialog)

    def test_no_pick_or_unknown_pick_takes_the_first(self, window, qapp):
        _load(window, qapp)
        for picks in ((), (('ghost', '+Z'),)):
            dialog = _open(window, qapp, picks=picks)
            try:
                assert dialog.component() == 'base'
                assert dialog._path.text() == ''
                assert dialog._note.text() == M.NEED_PATH
                assert not dialog._ok.isEnabled()
                assert not dialog._all.isChecked()
            finally:
                _teardown(dialog)


class TestLive:
    def test_ready_note_and_scope(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, path='long_plate.kenforma')
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == READY_TOP
            _fill(dialog, qapp, all_instances=True)
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == (
                '3 components (base, top, side): plate.kenforma \u2192 '
                'long_plate.kenforma. They keep their names, places and '
                'their 3 mates (ground, stack, lay). OK replaces them in '
                'the file (one undo step).')
            assert dialog.mate_texts() == (
                'ground: Z axis on base', 'stack: Slab.top on base, '
                'Slab.bottom on top', 'lay: +Z on top, -Z on side')
            _fill(dialog, qapp, all_instances=False, component='side',
                  path='block.kenforma')
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text().startswith(
                'side: plate.kenforma \u2192 block.kenforma. It keeps its '
                'name, place and its 1 mate (lay).')
            _plain(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_every_refusal_keeps_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            for fields, text in LIVE_REFUSALS:
                _fill(dialog, qapp, **{'all_instances': False, **fields})
                assert dialog._note.text() == text, (fields, dialog._note.text())
                assert not dialog._ok.isEnabled(), fields
                _plain(dialog._note.text())
            _fill(dialog, qapp, all_instances=False,
                  path='long_plate.kenforma')
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_build_runs_once_per_new_spec(self, window, qapp, monkeypatch):
        _load(window, qapp)
        calls = []
        real = D.preflight_replace
        monkeypatch.setattr(D, 'preflight_replace',
                            lambda *a, **k: calls.append(a) or real(*a, **k))
        dialog = _open(window, qapp, path='long_plate.kenforma')
        try:
            n = len(calls)
            assert n == 1
            for _ in range(3):
                dialog._refresh_validity()
            assert len(calls) == n
            _fill(dialog, qapp, all_instances=True)
            assert len(calls) == n + 1
            _fill(dialog, qapp, all_instances=False)
            assert len(calls) == n + 1
        finally:
            _teardown(dialog)

    def test_browse_writes_a_relative_path(self, window, qapp, monkeypatch):
        _load(window, qapp)
        seen = {}
        target = str(_folder(window) / 'lib' / 'thin_plate.kenforma')

        def fake(parent, title, start, flt):
            seen.update(title=title, start=start, flt=flt)
            return target, flt

        monkeypatch.setattr(QFileDialog, 'getOpenFileName', staticmethod(fake))
        dialog = _open(window, qapp)
        try:
            dialog._browse.click()
            _settle(qapp, 6)
            assert dialog._path.text() == 'lib/thin_plate.kenforma'
            assert seen == dict(title=D.BROWSE_TITLE,
                                start=str(_folder(window).resolve()),
                                flt=D.PART_FILTER)
            assert dialog._ok.isEnabled(), dialog._note.text()
            monkeypatch.setattr(QFileDialog, 'getOpenFileName',
                                staticmethod(lambda *a: ('', '')))
            dialog._browse.click()
            assert dialog._path.text() == 'lib/thin_plate.kenforma'
        finally:
            _teardown(dialog)


# -- commit ------------------------------------------------------------------

class TestCommit:
    def test_ok_one_write_round_trips_and_undoes(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp, path='long_plate.kenforma')
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text == before.replace(
                "top = asm.insert('plate.kenforma'",
                "top = asm.insert('long_plate.kenforma'")
            assert _built(window) == {
                'base': 'plate.kenforma', 'top': 'long_plate.kenforma',
                'side': 'plate.kenforma'}
            live = {i.name: Path(i.source_path).name
                    for i in M.current_assembly(window).instances}
            assert live['top'] == 'long_plate.kenforma'
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_all_instances_is_one_write(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp, path='lib/thin_plate.kenforma')
        try:
            _fill(dialog, qapp, all_instances=True)
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            assert set(_built(window).values()) == {'thin_plate.kenforma'}
            assert window._editor.text().replace(
                'lib/thin_plate', 'plate') == before
        finally:
            _teardown(dialog)

    def test_rebuild_error_rolls_back(self, window, qapp, monkeypatch):
        from kenforma.ui import rebuild_after_edit as R
        _load(window, qapp)
        before = window._editor.text()
        failed = R.RebuildOutcome(
            state=R._FAILED, result=None, message='ValueError: boom')
        monkeypatch.setattr(R, 'run_after_edit', lambda w: failed)
        dialog = _open(window, qapp, path='long_plate.kenforma')
        try:
            dialog._ok.click()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_cache_off_verify_mismatch_rolls_back(self, window, qapp,
                                                  monkeypatch):
        assembly = _load(window, qapp)
        before = window._editor.text()
        dialog = _open(window, qapp, path='long_plate.kenforma')
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            # The rebuild passes, but the cache-off re-run still makes top
            # from the old file: the edit must not stand.
            stale = SimpleNamespace(success=True, assembly=assembly)
            monkeypatch.setattr(M, '_verify_edited_source',
                                lambda *a, **k: stale)
            dialog._ok.click()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_stale_spec_refuses_without_a_write(self, window, qapp):
        assembly = _load(window, qapp)
        writes = _count_writes(window)
        spec, _e = M.validate_replace(
            window._editor.text(), assembly, _folder(window).resolve(),
            'top', False, 'long_plate.kenforma', window._file_path)
        out = M.apply_replace_components_to_window(window, spec)
        assert not isinstance(out, Refusal) and len(writes) == 1
        again = M.apply_replace_components_to_window(window, spec)
        assert isinstance(again, Refusal)
        assert str(again) == str(Refusal(M.NOT_WRITTEN.format(
            error=M.SAME_FILE.format(
                name='top', path='long_plate.kenforma').rstrip('.'))))
        assert len(writes) == 1

    def test_missing_face_refuses_at_ok_too(self, window, qapp):
        assembly = _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        spec, _e = M.validate_replace(
            before, assembly, _folder(window).resolve(), 'top', False,
            'block.kenforma', window._file_path)
        out = M.apply_replace_components_to_window(window, spec)
        assert isinstance(out, Refusal) and writes == []
        assert 'Slab.bottom' in str(out)
        assert window._editor.text() == before

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp, path='long_plate.kenforma')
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

    def test_mnemonics_unique_and_five_rows(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            texts.append(dialog._all.text())
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) == 5 and len(keys) == len(set(keys)), texts
            from PyQt6.QtWidgets import QFormLayout
            form = [f for f in dialog.findChildren(QFormLayout)][0]
            assert form.rowCount() == 5
            for lb in dialog.findChildren(QLabel):
                if lb.buddy() is not None:
                    assert lb.buddy().accessibleName()
        finally:
            _teardown(dialog)


# -- Mates list: five rows, then scroll (#4667 rule) -------------------------

def _complete_rows(view) -> int:
    viewport_h = view.viewport().height()
    shown = 0
    for i in range(view.count()):
        r = view.visualItemRect(view.item(i))
        if r.top() >= 0 and r.bottom() < viewport_h:
            shown += 1
    return shown


class TestMatesList:
    def test_five_rows_then_scroll(self, window, qapp):
        _load(window, qapp, MANY)
        dialog = _open(window, qapp)
        try:
            assert dialog._mates.count() == 9
            assert _complete_rows(dialog._mates) == D.MATE_ROWS
            assert dialog._mates.verticalScrollBar().maximum() > 0
            assert dialog._mates.horizontalScrollBar().maximum() == 0
            h9 = dialog._mates.height()
            _fill(dialog, qapp, component='base')
            assert dialog._mates.count() == 2
            assert _complete_rows(dialog._mates) == 2
            assert dialog._mates.height() < h9
            _fill(dialog, qapp, component='top')
            assert dialog._mates.height() == h9
        finally:
            _teardown(dialog)

    def test_no_mates_row(self, window, qapp):
        _load(window, qapp, ASM.replace(
            "asm.mate_coincident(top.face('+Z'), side.face('-Z'), "
            "name='lay')\n", ''))
        dialog = _open(window, qapp, picks=(('side', '+Z'),),
                       path='long_plate.kenforma')
        try:
            assert dialog.mate_texts() == (D.NO_MATE_ROW,)
            assert dialog._note.text() == (
                'side: plate.kenforma \u2192 long_plate.kenforma. It keeps '
                'its name and place. OK replaces it in the file (one undo '
                'step).')
        finally:
            _teardown(dialog)


# -- typography / on-screen ----------------------------------------------------

LONG_PATH = D.PATH_SAMPLE
#: Adds a component whose row text is exactly D.COMPONENT_SAMPLE, with
#: nine mates so the list is full (five rows, then scroll).
BOLT = ("""\
bolt_12 = asm.insert('plate.kenforma', name='bolt_12')
for i in range(9):
    asm.mate_coincident(top.face('+Z'), bolt_12.face('-Z'), name=f'b_{i}')
""")
TYPICAL_PICK = (('bolt_12', '+Z'),)


def test_typical_fixture_row_text():
    assert D.COMPONENT_SAMPLE == 'bolt_12 \u2014 plate.kenforma'


def _live_equals_fresh(window, qapp):
    _load(window, qapp, MANY + BOLT)

    def fresh(font_spec, *, grab=False):
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp, picks=TYPICAL_PICK, path=LONG_PATH)
        try:
            _settle(qapp, 8)
            if grab:
                _assert_row_labels_one_line(dialog)
                _assert_value_cells_grabbed(dialog, font_spec)
            return dialog.size()
        finally:
            _teardown(dialog)

    fresh_13, fresh_20, fresh_26 = (fresh('13px', grab=True),
                                    fresh('20px', grab=True),
                                    fresh('26px', grab=True))
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, picks=TYPICAL_PICK, path=LONG_PATH)
    try:
        _settle(qapp, 8)
        assert dialog.size() == fresh_13, (dialog.size(), fresh_13)
        _chrome(qapp, '20px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_20.width(), (dialog.size(), fresh_20)
        _assert_value_cells_grabbed(dialog, '20px live')
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert dialog.width() == fresh_26.width(), (dialog.size(), fresh_26)
        assert _complete_rows(dialog._mates) == D.MATE_ROWS
        _assert_value_cells_grabbed(dialog, '26px live')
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


def _on_533(window, qapp, monkeypatch, *, live_grow=False, many=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp, (MANY if many else ASM) + ('' if live_grow else BOLT))
    _chrome(qapp, '26px')
    dialog = (_open(window, qapp, path='long_plate.kenforma') if live_grow
              else _open(window, qapp, picks=TYPICAL_PICK, path=LONG_PATH))
    try:
        _settle(qapp, 8)
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear(dialog)
        _assert_pairwise_clear(dialog)
        _assert_on_screen(dialog)
        _assert_rows_keep_hint(dialog)
        _assert_fields_in_viewport(dialog)
        body = getattr(dialog, '_body_scroll', None)
        if body is not None:
            assert body.horizontalScrollBar().maximum() == 0
            assert body.viewport().width() >= 1
            assert body.widget().width() <= body.viewport().width()
        if not live_grow:
            _assert_row_labels_one_line(dialog)
            _assert_value_cells_grabbed(dialog, '26px/533')
        if many:
            shown = _complete_rows(dialog._mates)
            assert 3 <= shown <= D.MATE_ROWS, shown
            assert dialog._mates.verticalScrollBar().maximum() > 0
            assert dialog._mates.horizontalScrollBar().maximum() == 0
        if live_grow:
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() - margin)
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            _fill(dialog, qapp, path='block.kenforma')
            assert dialog._note.text() == M.MISSING_FACE.format(
                name='top', face='Slab.bottom', path='block.kenforma')
            assert not dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            _assert_on_screen(dialog)
            _assert_buttons_clear(dialog)
            _assert_pairwise_clear(dialog)
            _assert_note_reaches_hfw(dialog)
            return
        long_note = ' '.join([M.SHARED_LINE.format(
            name='bolt_0', others='bolt_1')] * 12)
        for text in every_refusal() + (long_note,):
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            _settle(qapp, 6)
            _assert_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear(dialog)
            _assert_pairwise_clear(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    @pytest.mark.parametrize('many', [False, True])
    @pytest.mark.parametrize('live_grow', [False, True])
    @pytest.mark.parametrize('dejavu', [False, True])
    def test_533_dpi144(self, window, qapp, monkeypatch, request, dejavu,
                        live_grow, many):
        if _dpi() != 144 or dejavu != _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=dejavu)
            return
        _on_533(window, qapp, monkeypatch, live_grow=live_grow, many=many)

    def test_533_dpi96_many(self, window, qapp, monkeypatch, request):
        if _dpi() != 96 or _dejavu():
            _relaunch(request.node.nodeid, dpi=96)
            return
        _on_533(window, qapp, monkeypatch, many=True)


def _assert_note_minheight_is_hfw(dialog):
    note = dialog._note
    assert note.text()
    span = max(int(note.width()), 1)
    hfw = int(note.heightForWidth(span) or 0)
    assert int(note.minimumHeight()) >= hfw, (
        note.minimumHeight(), hfw, span, note.text()[:80])


class TestNoteHeight:
    @pytest.mark.parametrize('font_spec', ['13px', '14pt'])
    def test_minheight_is_hfw(self, window, qapp, font_spec):
        _load(window, qapp)
        _chrome(qapp, font_spec)
        dialog = _open(window, qapp, path='block.kenforma')
        try:
            _settle(qapp, 8)
            _assert_note_minheight_is_hfw(dialog)
            long_note = ' '.join([M.SHARED_LINE.format(
                name='bolt_0', others='bolt_1')] * 12)
            dialog.set_status(long_note)
            _settle(qapp, 6)
            dialog.resize(dialog.width(), dialog.height())
            _settle(qapp, 4)
            _assert_note_minheight_is_hfw(dialog)
            _assert_note_reaches_hfw(dialog)
        finally:
            _teardown(dialog)
            _chrome(qapp, '13px')


class TestButtonOverlap:
    @pytest.mark.parametrize('dpi', [96, 120, 144])
    @pytest.mark.parametrize('font_env', ['box', 'full', 'only'])
    def test_no_widget_intersects_buttons(
            self, window, qapp, monkeypatch, request, dpi, font_env):
        if _dpi() != dpi or _font_env() != font_env:
            _relaunch(request.node.nodeid, dpi=dpi, font_env=font_env)
            return
        boxed = [False]
        real = QScreen.availableGeometry

        def _geom(self):
            if boxed[0]:
                return QRect(0, 0, 533, 533)
            return real(self)

        monkeypatch.setattr(QScreen, 'availableGeometry', _geom)
        _load(window, qapp, MANY + BOLT)
        try:
            for font_spec in ('13px', '20px', '26px'):
                for use_533 in (False, True):
                    boxed[0] = use_533
                    _chrome(qapp, font_spec)
                    dialog = _open(
                        window, qapp, picks=TYPICAL_PICK, path=LONG_PATH)
                    try:
                        _settle(qapp, 8)
                        _assert_buttons_clear(dialog)
                        _assert_pairwise_clear(dialog)
                        _assert_on_screen(dialog)
                        _assert_note_minheight_is_hfw(dialog)
                        _assert_rows_keep_hint(dialog)
                        _assert_fields_in_viewport(dialog)
                        _assert_row_labels_one_line(dialog)
                        body = getattr(dialog, '_body_scroll', None)
                        if body is not None:
                            assert body.horizontalScrollBar().maximum() == 0
                            assert body.widget().width() <= (
                                body.viewport().width())
                        long_note = ' '.join([M.SHARED_LINE.format(
                            name='bolt_0', others='bolt_1')] * 8)
                        dialog.set_status(long_note)
                        _settle(qapp, 6)
                        _assert_buttons_clear(dialog)
                        _assert_pairwise_clear(dialog)
                        _assert_note_minheight_is_hfw(dialog)
                        _assert_rows_keep_hint(dialog)
                        _assert_fields_in_viewport(dialog)
                    finally:
                        _teardown(dialog)
        finally:
            _chrome(qapp, '13px')
