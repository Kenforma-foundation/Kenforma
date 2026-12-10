"""
tests/test_ui_l39_move_body.py
==============================
Ctrl+K Move/Copy Body\u2026 (l39_636) for the shipped ``Part.move_body``
on a real KenformaMainWindow (no GL).

Pins: one discovered row whose palette queries leave main's top-1
unchanged except 'bod' / 'body'; Qt-free import and bind; Body lists
``Part.named_bodies()`` in feature order and seeds from the body the
first pick in the real ``window.selection`` lies on (a non-first body
is preselected); a fresh form asks for a move with OK off; every
refusal is plain copy (no ``'<name>':`` prefix, no API name) with OK
off, and OK is on exactly when the API accepts the call; a copy named
like a live body is refused (the kernel would replace that body); the
note says what moves, how, and what a copy is called; OK is one write,
one undo step; Cancel / Esc write nothing; unique mnemonics; 13 -> 26
-> 13 px live == fresh on box and DejaVu fonts; DPI 144 / 533x533
note-reaches-hfw, buttons clear of the body and live-grow cells. DPI
144 and DejaVu-only cells relaunch this file's own node
(``L39_636_CHILD``). No display marker.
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
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QLabel, QPushButton,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_move_body as M  # noqa: E402
from kenforma.ui.product_move_body_dialog import (  # noqa: E402
    COPY_READY,
    MOVE_READY,
    open_move_body_dialog,
    ready_note,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_move_body_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_80_move_body'
CHILD = 'L39_636_CHILD'
# Main had no move-body command; these queries now lead with it.
LEADS = ('move body', 'copy body', 'rotate body', 'translate body',
         'move/copy body')

SOURCE = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='block')


@part.sketch(part.XY_plane, name='Base')
def base(sk):
    sk.polyline([(-20 * mm, -10 * mm), (20 * mm, -10 * mm),
                 (20 * mm, 10 * mm), (-20 * mm, 10 * mm)])
    return sk


pad = part.extrude(base, depth=10 * mm, name='Pad')
part.split(part.YZ_plane, name='Halves')
part.move_body('Halves.negative', translate=(0 * mm, 40 * mm, 0 * mm),
               copy=True, name='Spare')
"""

ONE_BODY_SOURCE = SOURCE.split('part.split(')[0]
BODIES = ('Halves.positive', 'Halves.negative', 'Spare')

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-636</cachedir>
  <alias>
    <family>sans-serif</family>
    <prefer><family>DejaVu Sans</family></prefer>
  </alias>
  <alias>
    <family>serif</family>
    <prefer><family>DejaVu Serif</family></prefer>
  </alias>
  <alias>
    <family>monospace</family>
    <prefer><family>DejaVu Sans Mono</family></prefer>
  </alias>
</fontconfig>
"""


def _plain(text: str) -> None:
    for bad in ('Part.', 'move_body', "'Mv':", "'Move1':", "'Copy1':",
                'Execution error:', 'Traceback'):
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


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _has_occ() -> bool:
    try:
        import OCC.Core.BRepBuilderAPI  # noqa: F401
    except Exception:
        return False
    return True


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
        conf = Path('/tmp/l39-636-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-636').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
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
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _count_writes(window):
    writes = []
    real = window._replace_feature_source

    def wrapped(*a, **k):
        writes.append(a)
        return real(*a, **k)

    window._replace_feature_source = wrapped
    return writes


def _discovered():
    _clear_product_command_cache()
    return discover_product_commands(force=True)


def _mapped_rect(widget, host):
    top = widget.mapTo(host, widget.rect().topLeft())
    return QRect(top, widget.size())


def _assert_buttons_clear_of_body(dialog):
    box = dialog.findChild(QDialogButtonBox)
    box_r = _mapped_rect(box, dialog)
    scroll = dialog._note_scroll
    assert scroll is not None
    note_r = _mapped_rect(scroll, dialog)
    if int(scroll.height()) > 1:
        assert box_r.intersected(note_r).isEmpty(), (
            box_r.getRect(), note_r.getRect())
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            box_r.getRect(), body_r.getRect())
        first_r = _mapped_rect(dialog._body_combo, dialog)
        assert body_r.intersects(first_r), (
            body_r.getRect(), first_r.getRect())
        return
    for field in (dialog._body_combo, dialog._name):
        f = _mapped_rect(field, dialog)
        assert box_r.intersected(f).isEmpty(), (box_r.getRect(), f.getRect())


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for widget in (dialog._ok, dialog._cancel):
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert available.contains(QRect(corner, widget.size())), (
            widget.objectName(), corner, widget.size(), available.getRect(),
            dialog.frameGeometry().getRect())
        assert widget.isVisible()
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        assert int(body.minimumHeight()) <= int(body.maximumHeight()), (
            body.minimumHeight(), body.maximumHeight())


def _park_bottom_right(dialog, qapp):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    x = available.x() + available.width() - frame.width()
    y = available.y() + available.height() - frame.height()
    dialog.move(max(available.x(), x), max(available.y(), y))
    _settle(qapp, 4)


def _assert_host_duplicate_copy(text: str, host) -> None:
    n_feat = len(list(getattr(host, '_features', None) or host.features))
    positions = [int(n) for n in re.findall(r'position (\d+)', text)]
    assert positions and max(positions) <= n_feat, (positions, n_feat, text)
    assert not re.search(r'\b[a-z]+(?:_[a-z]+)+\b', text), text
    assert 'OK will still add this feature' in text
    assert 'move_body' not in text and 'snake' not in text


def _assert_duplicate_warning(dialog, host, name='Pad'):
    text = dialog._note.text()
    assert f"Another feature is already named {name!r}" in text, text
    assert 'OK will still add this feature' in text, text
    assert ' moved by ' in text or 'Adds body ' in text, text
    _assert_host_duplicate_copy(text, host)
    sheet = dialog._note.styleSheet()
    from kenforma.ui.product_clear_dialog_base import theme_colors
    from kenforma.ui.product_name_warning import warning_ink
    # The label keeps the neutral note sheet; only the warning line is
    # painted (amber, 600), and the line after it keeps the neutral ink.
    assert theme_colors()['subtext'].lower() in sheet.lower(), sheet
    assert 'font-weight: 400' in sheet, sheet
    line = dialog.warning_line()
    assert line.startswith('Another feature is already named'), line
    ink = warning_ink(dialog)
    head, sep, rest = text.partition('</span><br>')
    assert sep and head.startswith(
        f'<span style="color:{ink}; font-weight:600;">'), text
    assert 'OK will still add' in head and '<span' not in rest, text
    assert line in dialog._note.toolTip(), dialog._note.toolTip()
    assert dialog._ok.isEnabled()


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
    settings_file = tmp_path / 'l39-move-body.ini'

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


def _load(window, qapp, source=SOURCE):
    window._editor.setText(source)
    window._run_now_after_edit()
    _settle(qapp, 6)
    assert window._last_part is not None
    return window._last_part


def _open(window, qapp, edges=('Halves.negative.body',), move='10'):
    window.selection.clear()
    for i, edge in enumerate(edges):
        if i == 0:
            window.selection.replace(None, edge)
        else:
            window.selection.add(None, edge)
    _settle(qapp)
    dialog = open_move_body_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    if move:
        dialog._values['tx'].setText(move)
        _settle(qapp, 4)
    return dialog




def _ns(source=SOURCE):
    ns: dict = {}
    exec(compile(source, '<l39_636>', 'exec'), ns)
    return ns


def _set(dialog, qapp, body=None, name=None, copy=None, **values):
    if body is not None:
        dialog._body_combo.setCurrentIndex(dialog._body_combo.findData(body))
    for field, text in values.items():
        dialog._values[field].setText(text)
    if copy is not None:
        dialog._copy.setChecked(copy)
    if name is not None:
        dialog._name.setText(name)
    _settle(qapp, 4)


def _spec(body, translate=(0.0, 0.0, 0.0), rotate=(0.0, 0.0, 0.0),
          copy=False, name=''):
    return M.MoveBodySpec(body, tuple(float(v) for v in translate),
                          tuple(float(v) for v in rotate), copy, name)


def _kernel(source, spec):
    """``''`` when ``Part.move_body`` accepts the call, else its text."""
    from kenforma.units import Q_
    part = _ns(source)['part']
    try:
        part.move_body(
            spec.body,
            translate=tuple(Q_(v, 'mm') for v in spec.translate)
            if spec.moves else None,
            rotate=tuple(Q_(v, 'degree') for v in spec.rotate)
            if spec.turns else None,
            copy=spec.copy, name=spec.name or None)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return ''


KERNEL_CASES = (
    (SOURCE, _spec('Halves.positive', (10, 0, 0))),
    (SOURCE, _spec('Halves.negative', (0, 0, 0), (0, 0, 90))),
    (SOURCE, _spec('Spare', (1, 2, 3), (4, 5, 6), copy=True)),
    (SOURCE, _spec('Spare', (5, 0, 0), copy=True, name='S2')),
    (SOURCE, _spec('Nope', (1, 0, 0))),
    (SOURCE, _spec('Pad', (1, 0, 0))),
    (ONE_BODY_SOURCE, _spec('Pad', (0, 0, 1), copy=True)),
    (ONE_BODY_SOURCE, _spec('Halves.negative', (1, 0, 0))),
)


def refusal_strings():
    """Every refusal the form can show: its own plus the kernel's."""
    out = [M.NEED_BODY, M.NEED_RUN, M.NEED_ONE, M.UNCHANGED, M.NEED_MOVE,
           M.COPY_NAME_TAKEN.format(name='Halves.positive')]
    for field in M.TRANSLATE_FIELDS + M.ROTATE_FIELDS:
        out.append(M.parse_value('abc', field, 'mm')[1])
    for source, spec in KERNEL_CASES:
        refusal, _name = M.preflight_move_body(_ns(source)['part'], spec)
        if refusal:
            out.append(refusal)
    return tuple(dict.fromkeys(out))


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_MOVE_BODY]
        assert row.spec.title == M.TITLE_MOVE_BODY
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_80_move_body')

    def test_palette_top1_and_main_parity(self):
        rows = _discovered()
        specs = [row.spec for row in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_MOVE_BODY]
        for query in LEADS:
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_MOVE_BODY, (
                query, titles[:3])
        # Only the 'bod' / 'body' word-start hits move, and they move here
        # (main's 'Move' stays after the body commands).
        # Delete Whole Body… (l39_635) and Move/Copy Body… (l39_636) are
        # sibling briefs. _RANK_TITLE can put Move/Copy first; title-sort
        # would put Delete first. Pin the set of body titles, then Move,
        # so the pin is independent of merge order (#4633 / this PR).
        body_keys = ('delete_body', 'move_body')
        bare = [s for s in specs if s.key not in body_keys]
        body_titles = {s.title for s in specs if s.key in body_keys}
        assert M.TITLE_MOVE_BODY in body_titles
        for query, was in (('bod', 'Move'), ('body', 'Move')):
            before = [r.title for r in filter_commands(query, bare)]
            after = [r.title for r in filter_commands(query, specs)]
            assert before[0] == was, (query, before[:3])
            n = len(body_titles)
            assert set(after[:n]) == body_titles, (query, after[:n + 1])
            assert after[n:n + 1] == [was], (query, after[:n + 1])
        for query in ('m', 'mo', 'mov', 'move', 'move ', 'move c', 'move co',
                      'move f', 'c', 'co', 'cop', 'copy', 'r', 'ro', 'rot',
                      'rotate', 't', 'tr', 'tra', 'translate', 'du', 'dup',
                      'duplicate', 'duplicate ', 'b', 'bo', 'bodies',
                      'split body', 'mirror body', 'delete', 'del', 'move face',
                      'move component', 'copy component', 'move/copy'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])

    def test_disabled_reasons(self, window, qapp):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_MOVE_BODY]
        assert M.move_body_disabled_reason(None) == M.NEED_RUN
        # A one-body part can move its only body (no only-body rule).
        _load(window, qapp, ONE_BODY_SOURCE)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.move_body_disabled_reason(asm) == M.ASSEMBLY_REFUSAL
        empty = SimpleNamespace(_last_part=SimpleNamespace(_features=[]))
        assert M.move_body_disabled_reason(empty) == M.NEED_ONE
        writes = _count_writes(window)
        window._last_part = None
        assert row.disabled_reason(window) == M.NEED_RUN
        assert open_move_body_dialog(window) is None
        assert writes == []


class TestImportHygiene:
    def test_subprocess_import_leaves_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'rows = cmd.PRODUCT_COMMANDS\n'
            'assert len(rows) == 1\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            'print("ok")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script], check=False,
            capture_output=True, text=True, cwd=str(REPO))
        assert proc.returncode == 0, proc.stdout + proc.stderr
        assert proc.stdout.strip() == 'ok'

    def test_bind_does_not_import_dialog(self):
        saved = sys.modules.pop(DIALOG, None)
        try:
            assert callable(M.bind_move_body(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# ── model / parity ──────────────────────────────────────────────────────

class TestModel:
    def test_bodies_in_feature_order(self):
        assert M.live_body_names(_ns()['part']) == BODIES
        assert M.live_body_names(_ns(ONE_BODY_SOURCE)['part']) == ('Pad',)
        assert M.live_body_names(None) == ()

    def test_validate_fields(self):
        part = _ns()['part']
        v = M.validate_move_body_input
        assert v(body='', part=part)[1:] == (M.NEED_BODY, M.FIELD_BODY)
        assert v(body='  ', values={'tx': '1'}, part=part)[1:] == (
            M.NEED_BODY, M.FIELD_BODY)
        assert v(body='Spare', part=part)[1:] == (M.NEED_MOVE, '')
        assert v(body='Spare', values={f: ' 0 ' for f in M.FIELD_LABELS},
                 part=part)[1:] == (M.NEED_MOVE, '')
        assert v(body='Spare', values={'tx': 'abc'}, part=part)[1:] == (
            'Move X must be a number in mm.', 'tx')
        assert v(body='Spare', values={'rz': '9x'}, part=part)[1:] == (
            'Rotate about Z must be a number in degrees.', 'rz')
        spec, error, field = v(
            body=' Spare ', values={'tx': '10', 'rz': '-90'}, copy=True,
            name=' S2 ', names=BODIES, part=part)
        assert (error, field) == ('', '')
        assert spec == _spec('Spare', (10, 0, 0), (0, 0, -90), True, 'S2')
        assert spec.moves and spec.turns

    def test_copy_named_like_a_body_is_refused(self):
        part = _ns()['part']
        for name in BODIES:
            spec, error, field = M.validate_move_body_input(
                body='Spare', values={'tx': '5'}, copy=True, name=name,
                names=BODIES, part=part)
            assert spec is None and field == M.FIELD_NAME
            assert error == M.COPY_NAME_TAKEN.format(name=name)
            _plain(error)
        # A move (not a copy) may reuse a body name as its feature name.
        spec, _error, field = M.validate_move_body_input(
            body='Spare', values={'tx': '5'}, copy=False,
            name='Halves.positive', names=BODIES, part=part)
        assert spec is not None and field == ''

    def test_kernel_would_overwrite_the_named_body(self):
        """Why the form refuses: ``Part.move_body`` accepts a copy named
        like a live body, and the build then replaces that body."""
        spec = _spec('Spare', (5, 0, 0), copy=True, name='Halves.positive')
        assert _kernel(SOURCE, spec) == ''

    def test_emit_round_trip(self):
        spec = _spec('Halves.negative', (10, 0, 0), (0, 0, 90), name='Mv')
        line = M.format_move_body_call('part', spec)
        assert line == (
            "part.move_body('Halves.negative', "
            "translate=(10.0 * mm, 0.0 * mm, 0.0 * mm), "
            "rotate=(0.0 * degree, 0.0 * degree, 90.0 * degree), "
            "name='Mv')")
        assert M.format_move_body_call('part', _spec('Spare', (1, 2, 3))) == (
            "part.move_body('Spare', translate=(1.0 * mm, 2.0 * mm, 3.0 * mm))")
        assert M.format_move_body_call(
            'part', _spec('Spare', rotate=(0, 45, 0), copy=True)) == (
            "part.move_body('Spare', rotate=(0.0 * degree, 45.0 * degree, "
            "0.0 * degree), copy=True)")
        edit = M.apply_move_body(SOURCE, spec, check=False)
        assert not isinstance(edit, M.Refusal)
        assert edit.text.rstrip().endswith(line)
        assert 'degree' in edit.text.split('part = Part(')[0]
        assert M.live_body_names(_ns(edit.text)['part']) == BODIES
        copied = M.apply_move_body(
            SOURCE, _spec('Spare', (0, 0, 5), copy=True, name='S2'),
            check=False)
        assert M.live_body_names(_ns(copied.text)['part']) == BODIES + ('S2',)
        moved = M.apply_move_body(SOURCE, _spec('Spare', (0, 0, 5)),
                                  check=False)
        assert 'degree' not in moved.text
        refused = M.apply_move_body('x = 1\n', spec, check=False)
        assert isinstance(refused, M.Refusal)
        refused = M.apply_move_body(SOURCE, _spec('Nope', (1, 0, 0)),
                                    part=_ns()['part'])
        assert isinstance(refused, M.Refusal)
        assert M.apply_move_body(SOURCE, None) == M.Refusal(M.UNCHANGED)

    def test_plain_copy_strips_prefix_and_api_name(self):
        assert M.plain_copy(ValueError("'Mv': bad body")) == 'Bad body'
        assert M.plain_copy(
            "Part.move_body: body 'X' was not found.") == (
                "Body 'X' was not found.")
        assert M.plain_copy('Part.move_body needs a body.') == (
            'Needs a body.')
        for raw in refusal_strings():
            _plain(raw)

    def test_ok_iff_kernel_accepts(self):
        seen = {}
        for source, spec in KERNEL_CASES:
            part = _ns(source)['part']
            ours, name = M.preflight_move_body(part, spec)
            kernel = _kernel(source, spec)
            assert bool(ours) == bool(kernel), (spec, ours, kernel)
            if ours:
                _plain(ours)
            else:
                assert name
            seen[(source is SOURCE, spec.body, spec.name)] = (ours, name)
            # The copy is untouched: the live part keeps its bodies.
            assert M.live_body_names(part) == M.live_body_names(
                _ns(source)['part'])
        assert seen[(True, 'Halves.positive', '')] == ('', 'Move1')
        assert seen[(True, 'Spare', 'S2')] == ('', 'S2')
        assert seen[(True, 'Spare', '')] == ('', 'Copy1')
        assert seen[(True, 'Nope', '')][0].startswith(
            "Body 'Nope' was not found")
        assert M.preflight_move_body(None, _spec('X', (1, 0, 0))) == (
            M.NEED_RUN, '')
        assert M.preflight_move_body(_ns()['part'], None) == (M.UNCHANGED, '')

    def test_preflight_passes_the_rotation_to_the_kernel(self, monkeypatch):
        from kenforma.part import Part

        seen = []
        real = Part.move_body

        def spy(self, body, translate=None, rotate=None, **kw):
            seen.append((translate, rotate))
            return real(self, body, translate, rotate, **kw)

        monkeypatch.setattr(Part, 'move_body', spy)
        part = _ns()['part']
        assert M.preflight_move_body(
            part, _spec('Spare', rotate=(0.0, 0.0, 90.0)))[0] == ''
        assert seen and seen[-1][0] is None
        assert seen[-1][1] is not None
        assert [round(float(v.to('degree').magnitude), 9)
                for v in seen[-1][1]] == [0.0, 0.0, 90.0]

    def test_duplicate_name_is_host_warning_not_refusal(self):
        part = _ns()['part']
        spec, error, field = M.validate_move_body_input(
            body='Spare', values={'tx': '1'}, name='Pad', names=BODIES,
            part=part)
        assert spec is not None and field == ''
        assert error == M.duplicate_name_note(part, 'Pad')
        assert 'Pad' in error

    def test_ready_note(self):
        spec = _spec('Halves.negative', (10, 0, 0), (0, 0, 90))
        assert ready_note(spec, 'Move1') == (
            'Halves.negative is rotated by (0\u00b0, 0\u00b0, 90\u00b0) '
            'about the world origin (R = Rx\u00b7Ry\u00b7Rz), then moved by '
            '(10, 0, 0) mm.')
        assert ready_note(_spec('Spare', (2.5, 0, -1)), 'Move1') == (
            'Spare is moved by (2.5, 0, -1) mm.')
        assert ready_note(_spec('Spare', rotate=(0, 45, 0), copy=True),
                          'Copy1') == (
            'Adds body Copy1: a copy of Spare rotated by (0\u00b0, '
            '45\u00b0, 0\u00b0) about the world origin '
            '(R = Rx\u00b7Ry\u00b7Rz). Spare stays.')


# ── seed / live ─────────────────────────────────────────────────────────

class TestSeed:
    def test_seeds_non_first_body_from_real_pick(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, edges=('Halves.negative.body',))
        try:
            assert dialog._body_combo.currentIndex() == 1
            assert dialog.chosen_body() == 'Halves.negative'
            assert [dialog._body_combo.itemData(i)
                    for i in range(dialog._body_combo.count())] == list(BODIES)
        finally:
            _teardown(dialog)

    def test_seed_rules(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Pad.top')
        window.selection.add(None, 'Spare.body')
        _settle(qapp)
        assert M.seed_body_index(BODIES, window) == 2
        window.selection.clear()
        window.selection.replace(None, 'Pad.top')
        _settle(qapp)
        assert M.seed_body_index(BODIES, window) == 0
        window.selection.clear()
        assert M.seed_body_index(BODIES, window) == 0
        assert M.seed_body_index((), window) == -1
        # The longest listed name wins ('Halves' vs 'Halves.negative').
        window.selection.replace(None, 'Halves.negative.body')
        _settle(qapp)
        assert M.seed_body_index(('Halves', 'Halves.negative'), window) == 1

    def test_fresh_form_asks_for_a_move_with_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, edges=(), move='')
        try:
            assert dialog.chosen_body() == 'Halves.positive'
            assert dialog._note.text() == M.NEED_MOVE
            assert not dialog._ok.isEnabled()
            assert dialog._name.placeholderText() == 'Move (automatic)'
            assert not dialog._copy.isChecked()
            assert all(e.text() == '' and e.placeholderText() == '0'
                       for e in dialog._values.values())
        finally:
            _teardown(dialog)


class TestLive:
    def test_ready_notes(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == (
                'Halves.negative is moved by (10, 0, 0) mm.')
            _set(dialog, qapp, rz='90')
            assert dialog._note.text() == ready_note(
                _spec('Halves.negative', (10, 0, 0), (0, 0, 90)), 'Move1')
            _set(dialog, qapp, copy=True)
            assert dialog._name.placeholderText() == 'Copy (automatic)'
            assert dialog._note.text() == COPY_READY.format(
                copy='Copy1', body='Halves.negative',
                how='rotated by (0\u00b0, 0\u00b0, 90\u00b0) about the '
                    'world origin (R = Rx\u00b7Ry\u00b7Rz), then moved by '
                    '(10, 0, 0) mm')
            _set(dialog, qapp, name='S2', tx='', rz='-45')
            assert dialog._note.text().startswith(
                'Adds body S2: a copy of Halves.negative rotated by '
                '(0\u00b0, 0\u00b0, -45\u00b0)')
            assert dialog._ok.isEnabled()
            _set(dialog, qapp, copy=False, name='')
            assert dialog._note.text() == MOVE_READY.format(
                body='Halves.negative',
                how='rotated by (0\u00b0, 0\u00b0, -45\u00b0) about the '
                    'world origin (R = Rx\u00b7Ry\u00b7Rz)')
            _plain(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_bad_number_and_zero_refuse_with_ok_off(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, ty='ten')
            assert dialog._note.text() == 'Move Y must be a number in mm.'
            assert not dialog._ok.isEnabled()
            _set(dialog, qapp, ty='', rx='a')
            assert dialog._note.text() == (
                'Rotate about X must be a number in degrees.')
            assert not dialog._ok.isEnabled()
            _set(dialog, qapp, rx='0', tx='0')
            assert dialog._note.text() == M.NEED_MOVE
            assert not dialog._ok.isEnabled()
            _set(dialog, qapp, tx='3')
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_copy_named_like_a_body_refuses(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, copy=True, name='Halves.positive')
            assert dialog._note.text() == M.COPY_NAME_TAKEN.format(
                name='Halves.positive')
            assert not dialog._ok.isEnabled()
            _plain(dialog._note.text())
            _set(dialog, qapp, copy=False)
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_kernel_refusal_shows_plain_and_ok_off(
            self, window, qapp, monkeypatch):
        import kenforma.ui.product_move_body_dialog as DM
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            refused = "Body 'Spare' cannot be moved."
            monkeypatch.setattr(DM, 'preflight_move_body',
                                lambda part, spec: (refused, ''))
            _set(dialog, qapp, body='Spare')
            assert dialog._note.text() == refused
            assert not dialog._ok.isEnabled()
            dialog._body_combo.setCurrentIndex(-1)
            _settle(qapp, 4)
            assert dialog._note.text() == M.NEED_BODY
            assert not dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_taken_name_warns_from_host_part(self, window, qapp):
        part = _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, name='Pad')
            _assert_duplicate_warning(dialog, part, 'Pad')
            _plain(dialog._note.text())
            dialog._name.setText('Mv')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled()
            assert 'Another feature' not in dialog._note.text()
            assert 'font-weight: 400' in dialog._note.styleSheet()
        finally:
            _teardown(dialog)


class TestCommit:
    def test_ok_move_one_write_one_undo_builds(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, rz='90', name='Mv')
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert re.search(
                r"^part\.move_body\('Halves\.negative', "
                r"translate=\(10\.0 \* mm, 0\.0 \* mm, 0\.0 \* mm\), "
                r"rotate=\(0\.0 \* degree, 0\.0 \* degree, "
                r"90\.0 \* degree\), name='Mv'\)$", text, re.M), text
            assert M.live_body_names(window._last_part) == BODIES
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_ok_copy_adds_named_body(self, window, qapp):
        _load(window, qapp)
        writes = _count_writes(window)
        dialog = _open(window, qapp, edges=('Spare.body',))
        try:
            assert dialog.chosen_body() == 'Spare'
            _set(dialog, qapp, copy=True, name='S2', tx='', tz='5')
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            assert re.search(
                r"^part\.move_body\('Spare', translate=\(0\.0 \* mm, "
                r"0\.0 \* mm, 5\.0 \* mm\), copy=True, name='S2'\)$",
                window._editor.text(), re.M), window._editor.text()
            assert M.live_body_names(window._last_part) == BODIES + ('S2',)
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, body='Spare', copy=True, name='S2', rz='30')
            assert dialog._ok.isEnabled()
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before
            assert writes == []
            assert M.live_body_names(window._last_part) == BODIES
        finally:
            _teardown(dialog)

class TestMnemonics:
    def test_unique(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            keys = []
            for text in texts:
                seq = QKeySequence.mnemonic(text)
                if not seq.isEmpty():
                    keys.append(seq.toString())
            assert len(keys) >= 2, texts
            assert len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


class TestFirstShow:
    def test_note_does_not_overlap_buttons(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            assert dialog._note.text()
            _assert_buttons_clear_of_body(dialog)
        finally:
            _teardown(dialog)

# ── typography / on-screen ───────────────────────────────────────────────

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
    def test_live_13_26_13_this_cell(self, window, qapp):
        _live_equals_fresh(window, qapp)

    def test_live_13_26_13_dejavu(self, window, qapp, request):
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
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
        available = dialog.screen().availableGeometry()
        assert (available.width(), available.height()) == (533, 533)
        # Move and Rotate are one row each, so the form fits without a
        # body scroll (OK / Cancel and the note stay in view).
        assert getattr(dialog, '_body_scroll', None) is None
        assert dialog._values['ty'].y() == dialog._values['tx'].y()
        assert dialog._values['rz'].y() == dialog._values['rx'].y()
        _park_bottom(dialog, qapp)
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        if live_grow:
            # Grows upward: the bottom edge (and OK / Cancel) stay put.
            frame = dialog.frameGeometry()
            # Leave room above for the refusal to grow into (40 px).
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() + (
                available.y() + available.height() - margin) - (
                frame.y() + frame.height()))
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            ok_y = dialog._ok.mapToGlobal(dialog._ok.rect().topLeft()).y()
            # A body change re-fits the note and keeps the bottom edge,
            # then a refusal grows the note upward.
            _set(dialog, qapp, body='Spare')
            assert dialog._ok.isEnabled()
            assert dialog.frameGeometry().bottom() == bottom
            held = dialog.frameGeometry()
            dialog._anchored_bottom = held.y() + held.height()
            try:
                dialog.set_status(refusal_strings()[-1])
                dialog._keep_bottom_edge()
            finally:
                dialog._anchored_bottom = None
            _settle(qapp, 8)
            assert dialog.frameGeometry().bottom() == bottom
            assert dialog._ok.mapToGlobal(
                dialog._ok.rect().topLeft()).y() == ok_y
            _park_bottom(dialog, qapp)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        else:
            long_note = ' '.join([refusal_strings()[-1]] * 12)
            summary = ready_note(
                _spec('Halves.negative', (10, 0, 0), (0, 0, 90), True,
                      'Spare2'), 'Spare2')
            for text in refusal_strings() + (summary, long_note):
                dialog.set_status(text)
                _park_bottom_right(dialog, qapp)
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
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)

    def test_notes_stay_inside_available_dejavu(
            self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=False)


class TestLiveGrow:
    def test_live_grow_box_dpi144(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)

    def test_live_grow_dejavu_dpi144(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)


def _park_every_note(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    part = _load(window, qapp)
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)

        def after():
            _settle(qapp, 8)
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_buttons_clear_of_body(dialog)

        _park_bottom_right(dialog, qapp)
        _set(dialog, qapp, name='Pad')
        after()
        _assert_duplicate_warning(dialog, part, 'Pad')
        dialog._name.setText('')
        for body in BODIES:
            _park_bottom_right(dialog, qapp)
            _set(dialog, qapp, body=body)
            after()
            assert dialog._ok.isEnabled()
            _plain(dialog._note.text())
        _park_bottom_right(dialog, qapp)
        dialog._body_combo.setCurrentIndex(-1)
        after()
        assert not dialog._ok.isEnabled()
        assert dialog._note.text() == M.NEED_BODY
        long_note = ' '.join([refusal_strings()[-1]] * 12)
        for text in refusal_strings() + (long_note,):
            _park_bottom_right(dialog, qapp)
            dialog.set_status(text)
            after()
            _plain(dialog._error or dialog._note.text())
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestParkBottomRight:
    @pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
    def test_every_note_this_cell(self, window, qapp, monkeypatch, font_spec):
        _park_every_note(window, qapp, monkeypatch, font_spec)

    @pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
    def test_every_note_dpi144(self, window, qapp, monkeypatch, request,
                               font_spec):
        if _process_dpi() != 144:
            _relaunch(request.node.nodeid, dpi=144, dejavu=_dejavu())
            return
        _park_every_note(window, qapp, monkeypatch, font_spec)

