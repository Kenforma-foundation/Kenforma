"""
tests/test_ui_l39_intersect_bodies.py
=====================================
Ctrl+K Intersect\u2026 (l39_637) for the shipped ``Part.intersect`` on a
real KenformaMainWindow (no GL).

Pins: one discovered row that changes no top-1 main already answers
(the l39_635 / l39_636 'bod' / 'body' sibling order included); Qt-free
import and bind; Bodies lists ``Part.named_bodies()`` in feature order
and ticks the bodies the picks in the real ``window.selection`` lie on
(a non-first body is preselected); a part with fewer than two bodies
greys the row; every refusal is plain copy (no ``'<name>':`` prefix,
no API name) with OK off, and OK is on exactly when the API accepts the
call; the note names the bodies replaced by their overlap and the ones
that stay; OK is one write, one undo step, and the overlap is one body;
an empty overlap is refused by the rebuild, rolled back, and explained
in plain words; Cancel / Esc write nothing; unique mnemonics; 13 -> 26
-> 13 px live == fresh on box and DejaVu fonts; DPI 144 / 533x533
note-reaches-hfw, buttons clear of the body and live-grow cells. DPI 144
and DejaVu-only cells relaunch this file's own node (``L39_637_CHILD``).
No display marker.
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

import kenforma.ui.product_intersect_bodies as M  # noqa: E402
from kenforma.ui.product_intersect_bodies_dialog import (  # noqa: E402
    READY_NOTE,
    open_intersect_bodies_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_intersect_bodies_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_81_intersect_bodies'
CHILD = 'L39_637_CHILD'
# Main had no keep-common command; these queries now lead with it.
LEADS = ('keep common', 'common only', 'keep c', 'common o')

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
part.move_body('Halves.positive', translate=(-10 * mm, 0 * mm, 0 * mm),
               copy=True, name='Spare')
"""

ONE_BODY_SOURCE = SOURCE.split('part.split(')[0]
BODIES = ('Halves.positive', 'Halves.negative', 'Spare')
# Halves.positive is x 0..20, Halves.negative x -20..0 (they only touch),
# Spare is Halves.positive moved to x -10..10: it overlaps both halves.
TWO_BODY_SOURCE = SOURCE.split('part.move_body(')[0]

DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-637</cachedir>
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
    for bad in ('Part.', 'Part.intersect', "'Keep':", "'Intersect1':",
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
        conf = Path('/tmp/l39-637-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-637').mkdir(parents=True, exist_ok=True)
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
        first_r = _mapped_rect(dialog._bodies, dialog)
        assert body_r.intersects(first_r), (
            body_r.getRect(), first_r.getRect())
        return
    for field in (dialog._bodies, dialog._name):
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
    assert 'intersect_common' not in text and 'snake' not in text


def _assert_duplicate_warning(dialog, host, name='Pad'):
    text = dialog._note.text()
    assert f"Another feature is already named {name!r}" in text, text
    assert 'OK will still add this feature' in text, text
    assert 'Keeps only the volume ' in text, text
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
    settings_file = tmp_path / 'l39-intersect-bodies.ini'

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


def _open(window, qapp, edges=('Halves.negative.body', 'Spare.body')):
    window.selection.clear()
    for i, edge in enumerate(edges):
        if i == 0:
            window.selection.replace(None, edge)
        else:
            window.selection.add(None, edge)
    _settle(qapp)
    dialog = open_intersect_bodies_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _ns(source=SOURCE):
    ns: dict = {}
    exec(compile(source, '<l39_637>', 'exec'), ns)
    return ns


def _tick(dialog, bodies):
    for row in range(dialog._bodies.count()):
        item = dialog._bodies.item(row)
        name = item.data(Qt.ItemDataRole.UserRole)
        item.setCheckState(Qt.CheckState.Checked if name in bodies
                           else Qt.CheckState.Unchecked)


def _set(dialog, qapp, bodies=None, name=None):
    if bodies is not None:
        _tick(dialog, bodies)
    if name is not None:
        dialog._name.setText(name)
    _settle(qapp, 4)


def _kernel(source, bodies, name=''):
    """``''`` when ``Part.intersect`` and (with OCC) the B-rep build
    accept the call, else the kernel's text."""
    part = _ns(source)['part']
    try:
        part.intersect(*bodies, name=name or None)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    if not _has_occ():
        return ''
    from kenforma.export.step import FeatureBuildError, FeatureEvaluator
    try:
        FeatureEvaluator(part, posed=False).evaluate(use_cache=False)
    except FeatureBuildError as exc:
        return str(exc) or type(exc).__name__
    return ''


KERNEL_CASES = (
    (SOURCE, ('Halves.negative', 'Spare')),
    (SOURCE, ('Halves.positive', 'Spare')),
    (SOURCE, ('Halves.positive', 'Halves.negative')),
    (SOURCE, BODIES),
    (SOURCE, ('Spare', 'Nope')),
    (SOURCE, ('Pad', 'Spare')),
    (TWO_BODY_SOURCE, ('Halves.positive', 'Halves.negative')),
    (ONE_BODY_SOURCE, ('Pad', 'Nope')),
)

EMPTY_OVERLAP = (
    'Halves.positive and Halves.negative have no volume in common, so '
    'there is nothing to keep. Tick bodies that overlap.'
)


def refusal_strings():
    """Every refusal the form can show: its own plus the kernel's."""
    out = [M.NEED_TWO, M.NEED_RUN, M.UNCHANGED,
           M.NEED_TWO_LIVE.format(count='one body'), EMPTY_OVERLAP]
    for source, bodies in KERNEL_CASES:
        spec = M.IntersectBodiesSpec(bodies)
        refusal = M.preflight_intersect_bodies(_ns(source)['part'], spec)
        if refusal:
            out.append(refusal)
    return tuple(dict.fromkeys(out))


# ── discovery / hygiene ─────────────────────────────────────────────────

class TestDiscovery:
    def test_one_row(self):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_INTERSECT_BODIES]
        assert row.spec.title == M.TITLE_INTERSECT_BODIES == 'Intersect\u2026'
        assert row.spec.group == 'Features'
        assert row.spec.contexts == frozenset(('part',))
        assert row.origin.endswith('.cmd_81_intersect_bodies')

    def test_palette_top1_and_main_parity(self):
        import string
        rows = _discovered()
        specs = [row.spec for row in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_INTERSECT_BODIES]
        for query in LEADS:
            titles = [r.title for r in filter_commands(query, specs)]
            assert titles and titles[0] == M.TITLE_INTERSECT_BODIES, (
                query, titles[:3])
        # No 'bod', 'sol', 'lu' or 'overlap' in the key, title or keywords:
        # every query main answers keeps its top-1. That covers the
        # l39_635 / l39_636 'bod' / 'body' sibling order (body commands,
        # then Move) whichever of them is on main, and 'intersect' keeps
        # Intersection Curve\u2026 first.
        queries = {
            'bod', 'body', 'bodies', 'sol', 'so', 'lu', 'overlap', 'inter',
            'intersect', 'intersection', 'common', 'keep', 'split body',
            'delete body', 'move body', 'interference', 'boolean',
        }
        for spec in main:
            for word in [spec.title.lower(), spec.key,
                         *(k.lower() for k in spec.keywords)]:
                for i in range(1, len(word) + 1):
                    queries.add(word[:i])
        for a in string.ascii_lowercase:
            queries.add(a)
            for b in string.ascii_lowercase:
                queries.add(a + b)
        for query in sorted(queries):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            if before:
                assert after and after[0] == before[0], (
                    query, before[:3], after[:3])
        # 'bool' / 'boolean' find Intersect…, after Hour path (#4636 FU).
        for query in ('bool', 'boolean', 'boo'):
            before = [r.title for r in filter_commands(query, main)]
            after = [r.title for r in filter_commands(query, specs)]
            assert M.TITLE_INTERSECT_BODIES not in before, query
            assert M.TITLE_INTERSECT_BODIES in after, (query, after)
            assert after[:len(before)] == before, (query, after)
        body_keys = ('delete_body', 'move_body')
        body_titles = {s.title for s in specs if s.key in body_keys}
        for query in ('bod', 'body'):
            after = [r.title for r in filter_commands(query, specs)]
            n = len(body_titles)
            if n:
                assert set(after[:n]) == body_titles, (query, after[:n + 1])
            assert after[n:n + 1] == ['Move'], (query, after[:n + 1])

    def test_disabled_reasons(self, window, qapp):
        found = {cmd.spec.key: cmd for cmd in _discovered()}
        row = found[M.KEY_INTERSECT_BODIES]
        assert M.intersect_bodies_disabled_reason(None) == M.NEED_RUN
        _load(window, qapp, ONE_BODY_SOURCE)
        only = row.disabled_reason(window)
        assert only == (
            'Intersect needs two or more bodies. This part has one body. '
            'Split it or add a separate body first.')
        _plain(only)
        assert row.spec.enabled(window) is False
        writes = _count_writes(window)
        assert open_intersect_bodies_dialog(window) is None
        assert writes == []
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        asm = SimpleNamespace(_mate_result=SimpleNamespace(assembly=object()))
        assert M.intersect_bodies_disabled_reason(asm) == M.ASSEMBLY_REFUSAL
        assert M.intersect_bodies_disabled_reason(
            SimpleNamespace(_last_part=SimpleNamespace(_features=[]))
        ) == M.NEED_TWO_LIVE.format(count='no body')
        window._last_part = None
        assert row.disabled_reason(window) == M.NEED_RUN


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
            assert callable(M.bind_intersect_bodies(SimpleNamespace()))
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
        done = _ns(SOURCE + "part.intersect('Halves.negative', 'Spare', "
                   "name='Keep')\n")['part']
        assert M.live_body_names(done) == ('Halves.positive', 'Keep')

    def test_validate_fields(self):
        part = _ns()['part']
        v = M.validate_intersect_bodies_input
        assert v(bodies=(), part=part)[1:] == (M.NEED_TWO, M.FIELD_BODIES)
        assert v(bodies=('Spare',), part=part)[1:] == (
            M.NEED_TWO, M.FIELD_BODIES)
        assert v(bodies=('Spare', ' Spare '), part=part)[1:] == (
            M.NEED_TWO, M.FIELD_BODIES)
        assert v(bodies=('Spare', '  '), part=part)[1:] == (
            M.NEED_TWO, M.FIELD_BODIES)
        spec, error, field = v(bodies=(' Spare ', 'Halves.negative'),
                               name=' Keep ', part=part)
        assert (error, field) == ('', '')
        assert spec == M.IntersectBodiesSpec(('Spare', 'Halves.negative'),
                                             'Keep')

    def test_emit_round_trip(self):
        spec = M.IntersectBodiesSpec(('Halves.negative', 'Spare'), 'Keep')
        assert M.format_intersect_bodies_call('part', spec) == (
            "part.intersect('Halves.negative', 'Spare', name='Keep')")
        assert M.format_intersect_bodies_call(
            'part', M.IntersectBodiesSpec(BODIES)) == (
                "part.intersect('Halves.positive', 'Halves.negative', "
                "'Spare')")
        edit = M.apply_intersect_bodies(SOURCE, spec, check=False)
        assert not isinstance(edit, M.Refusal)
        assert edit.text.endswith(
            "part.intersect('Halves.negative', 'Spare', name='Keep')\n")
        assert edit.text.startswith(SOURCE)
        assert M.live_body_names(_ns(edit.text)['part']) == (
            'Halves.positive', 'Keep')
        refused = M.apply_intersect_bodies('x = 1\n', spec, check=False)
        assert isinstance(refused, M.Refusal)
        refused = M.apply_intersect_bodies(
            SOURCE, M.IntersectBodiesSpec(('Spare', 'Nope')),
            part=_ns()['part'])
        assert isinstance(refused, M.Refusal)
        assert M.apply_intersect_bodies(SOURCE, None) == M.Refusal(
            M.UNCHANGED)

    def test_plain_copy_strips_prefix_and_api_name(self):
        assert M.plain_copy(ValueError("'Keep': bad body")) == 'Bad body'
        assert M.plain_copy('Part.intersect needs at least two bodies.') == (
            M.NEED_TWO)
        assert M.plain_copy(
            "'Keep': intersect of 'Halves.positive', 'Halves.negative' "
            'is empty. The bodies do not overlap.') == EMPTY_OVERLAP
        assert M.plain_copy(
            "'K': intersect of 'A', 'B', 'C' is empty. The bodies do not "
            'overlap.') == (
                'A, B and C have no volume in common, so there is nothing '
                'to keep. Tick bodies that overlap.')
        assert M.plain_copy(
            "Part.intersect: body 'Nope' was not found.") == (
                "Body 'Nope' was not found.")
        # An API name mid-message becomes the command name (#4636 QA2 FU).
        assert M.plain_copy(
            "'Keep': bodies for Part.intersect must be live.") == (
                'Bodies for Intersect must be live.')
        for raw in refusal_strings():
            _plain(raw)

    @pytest.mark.parametrize('exc', [RuntimeError('sync failed'),
                                     KeyError('A'), ValueError('x')])
    def test_overlap_refusal_never_raises(self, monkeypatch, exc):
        # Runs in a Qt slot per tick: a non-feature build error must not
        # escape (#4636 QA2 FU). The window rebuild stays the backstop.
        step = pytest.importorskip('kenforma.export.step')

        class _Boom:
            def __init__(self, *_a, **_k):
                pass

            def evaluate(self, **_k):
                raise exc

        monkeypatch.setattr(step, 'FeatureEvaluator', _Boom)
        assert M.overlap_refusal(object()) == ''

    def test_overlap_refusal_keeps_the_feature_refusal(self, monkeypatch):
        step = pytest.importorskip('kenforma.export.step')
        raw = ("'Keep': intersect of 'Halves.positive', 'Halves.negative' "
               'is empty. The bodies do not overlap.')

        class _Refuse:
            def __init__(self, *_a, **_k):
                pass

            def evaluate(self, **_k):
                raise step.FeatureBuildError(raw)

        monkeypatch.setattr(step, 'FeatureEvaluator', _Refuse)
        assert M.overlap_refusal(object()) == EMPTY_OVERLAP

    def test_ok_iff_kernel_accepts(self):
        seen = {}
        for source, bodies in KERNEL_CASES:
            part = _ns(source)['part']
            ours = M.preflight_intersect_bodies(
                part, M.IntersectBodiesSpec(bodies))
            kernel = _kernel(source, bodies)
            assert bool(ours) == bool(kernel), (bodies, ours, kernel)
            if ours:
                _plain(ours)
            # The copy is untouched: the live part keeps its bodies.
            assert M.live_body_names(part) == M.live_body_names(
                _ns(source)['part'])
            seen[(source is SOURCE, bodies)] = ours
        # Call-time accepts every pair of live bodies; an empty overlap is
        # found by the B-rep build, so OK is off for it live (OCC only).
        assert seen[(True, ('Halves.negative', 'Spare'))] == ''
        assert seen[(True, ('Halves.positive', 'Spare'))] == ''
        if _has_occ():
            assert seen[(True, ('Halves.positive', 'Halves.negative'))] == (
                EMPTY_OVERLAP)
            assert seen[(True, BODIES)].startswith(
                'Halves.positive, Halves.negative and Spare have no volume')
        else:
            assert seen[(True, ('Halves.positive', 'Halves.negative'))] == ''
        assert seen[(True, ('Spare', 'Nope'))].startswith(
            "Body 'Nope' was not found"), seen[(True, ('Spare', 'Nope'))]
        assert M.preflight_intersect_bodies(
            None, M.IntersectBodiesSpec(BODIES)) == M.NEED_RUN
        assert M.preflight_intersect_bodies(_ns()['part'], None) == (
            M.UNCHANGED)

    def test_preflight_spy_calls_kernel_on_a_copy(self, monkeypatch):
        from kenforma.part import Part
        calls = []
        real = Part.intersect

        def spy(self, *bodies, name=None):
            calls.append((id(self), bodies, name))
            return real(self, *bodies, name=name)

        monkeypatch.setattr(Part, 'intersect', spy)
        part = _ns()['part']
        n = len(part._features)
        assert M.preflight_intersect_bodies(
            part, M.IntersectBodiesSpec(('Spare', 'Halves.negative'),
                                        'Keep')) == ''
        assert calls == [(calls[0][0], ('Spare', 'Halves.negative'), 'Keep')]
        assert calls[0][0] != id(part)
        assert len(part._features) == n

    def test_duplicate_name_is_host_warning_not_refusal(self):
        part = _ns()['part']
        spec, error, field = M.validate_intersect_bodies_input(
            bodies=('Spare', 'Halves.negative'), name='Pad', part=part)
        assert spec is not None and field == ''
        assert error == M.duplicate_name_note(part, 'Pad')
        assert 'Pad' in error


# ── seed / live ─────────────────────────────────────────────────────────

class TestSeed:
    def test_seeds_picked_bodies_from_real_selection(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp,
                       edges=('Spare.body', 'Halves.negative.body'))
        try:
            # Ticks follow the picks; the list keeps feature order, and
            # the current row is the first ticked one (a non-first row).
            assert dialog.chosen_bodies() == ('Halves.negative', 'Spare')
            assert dialog._bodies.currentRow() == 1
            assert [dialog._bodies.item(i).text()
                    for i in range(dialog._bodies.count())] == list(BODIES)
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_seed_rules(self, window, qapp):
        _load(window, qapp)
        window.selection.clear()
        window.selection.replace(None, 'Pad.top')
        window.selection.add(None, 'Spare.body')
        window.selection.add(None, 'Spare.top')
        _settle(qapp)
        assert M.seed_bodies(BODIES, window) == ('Spare',)
        window.selection.clear()
        _settle(qapp)
        assert M.seed_bodies(BODIES, window) == ()
        two = ('Halves.positive', 'Halves.negative')
        assert M.seed_bodies(two, window) == two
        assert M.seed_bodies((), window) == ()
        # The longest listed name wins ('Halves' vs 'Halves.negative').
        window.selection.replace(None, 'Halves.negative.body')
        _settle(qapp)
        assert M.seed_bodies(('Halves', 'Halves.negative'), window) == (
            'Halves.negative',)

    def test_no_pick_ticks_nothing_on_three_bodies(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, edges=())
        try:
            assert dialog.chosen_bodies() == ()
            assert dialog._bodies.currentRow() == 0
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.NEED_TWO
            assert dialog._name.placeholderText()
        finally:
            _teardown(dialog)

    def test_no_pick_ticks_both_of_two_bodies(self, window, qapp):
        _load(window, qapp, TWO_BODY_SOURCE)
        dialog = _open(window, qapp, edges=())
        try:
            assert dialog.chosen_bodies() == (
                'Halves.positive', 'Halves.negative')
            # The halves only touch: the seed is right, the overlap empty.
            if _has_occ():
                assert dialog._note.text() == EMPTY_OVERLAP
                assert not dialog._ok.isEnabled()
            else:
                assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)


class TestLive:
    def test_ready_note_names_used_and_kept(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            assert dialog._note.text() == (
                'Keeps only the volume Halves.negative and Spare share; '
                'they become one body. If they do not overlap, OK is '
                'refused and nothing changes. Halves.positive stays as '
                'it is.')
            _set(dialog, qapp, bodies=('Halves.positive', 'Spare'))
            assert dialog._note.text() == (
                READY_NOTE.format(used='Halves.positive and Spare')
                + ' Halves.negative stays as it is.')
            assert dialog._ok.isEnabled()
            _plain(dialog._note.text())
        finally:
            _teardown(dialog)

    def test_kernel_refusal_shows_plain_and_ok_off(
            self, window, qapp, monkeypatch):
        import kenforma.ui.product_intersect_bodies_dialog as DM
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            assert dialog._ok.isEnabled(), dialog._note.text()
            refused = "Body 'Spare' was not found."
            monkeypatch.setattr(DM, 'preflight_intersect_bodies',
                                lambda part, spec: refused)
            _set(dialog, qapp, bodies=('Halves.positive', 'Spare'))
            assert dialog._note.text() == refused
            assert not dialog._ok.isEnabled()
            # One body ticked: the form's own hint, OK off.
            _set(dialog, qapp, bodies=('Spare',))
            assert dialog._note.text() == M.NEED_TWO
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
            dialog._name.setText('Keep')
            _settle(qapp, 4)
            assert dialog._ok.isEnabled()
            assert 'Another feature' not in dialog._note.text()
            assert 'font-weight: 400' in dialog._note.styleSheet()
        finally:
            _teardown(dialog)


class TestCommit:
    def test_ok_one_write_one_undo_builds(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, name='Keep')
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert re.search(
                r"^part\.intersect\('Halves\.negative', 'Spare', "
                r"name='Keep'\)$", text, re.M), text
            assert M.live_body_names(window._last_part) == (
                'Halves.positive', 'Keep')
            if _has_occ():
                result = getattr(window, '_last_run', None)
                assert getattr(result, 'success', True), result
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_empty_overlap_is_refused_live_and_at_apply(self, window, qapp):
        if not _has_occ():
            pytest.skip('an empty overlap is found by the OCC build')
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, bodies=('Halves.positive', 'Halves.negative'),
                 name='Keep')
            assert dialog._note.text() == EMPTY_OVERLAP
            assert not dialog._ok.isEnabled()
            _set(dialog, qapp, bodies=('Halves.positive', 'Spare'))
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)
        refused = M.apply_intersect_bodies_to_window(
            window, M.IntersectBodiesSpec(
                ('Halves.positive', 'Halves.negative'), 'Keep'))
        assert isinstance(refused, M.Refusal)
        assert refused.message == EMPTY_OVERLAP
        _settle(qapp, 4)
        assert window._editor.text() == before
        assert writes == []
        assert M.live_body_names(window._last_part) == BODIES

    def test_rebuild_failure_rolls_back_with_plain_reason(
            self, window, qapp, monkeypatch):
        import kenforma.ui.rebuild_after_edit as RB
        _load(window, qapp)
        before = window._editor.text()
        outcome = SimpleNamespace(
            should_roll_back=True,
            message="'Keep': intersect of 'Halves.negative', 'Spare' is "
                    'empty. The bodies do not overlap.')
        def fake_run(w):
            # The real rebuild lands the write, then reports a failure.
            w._run_now_after_edit()
            _settle(qapp, 6)
            assert M.live_body_names(w._last_part) == (
                'Halves.positive', 'Keep')
            return outcome

        monkeypatch.setattr(RB, 'run_after_edit', fake_run)
        refused = M.apply_intersect_bodies_to_window(
            window, M.IntersectBodiesSpec(('Halves.negative', 'Spare'),
                                          'Keep'), check=False)
        _settle(qapp, 8)
        assert isinstance(refused, M.Refusal)
        assert refused.message.startswith(
            'Halves.negative and Spare have no volume in common'), refused
        _plain(refused.message)
        assert window._editor.text() == before
        # The rollback rebuilds: the live model is back to three bodies.
        assert M.live_body_names(window._last_part) == BODIES

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            _set(dialog, qapp, bodies=BODIES, name='Keep')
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
            # then a kernel refusal grows the note upward.
            _set(dialog, qapp, bodies=('Halves.positive', 'Spare'))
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
            summary = READY_NOTE.format(used='Halves.negative and Spare')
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
        for bodies in (('Halves.negative', 'Spare'),
                       ('Halves.positive', 'Spare')):
            _park_bottom_right(dialog, qapp)
            _set(dialog, qapp, bodies=bodies)
            after()
            assert dialog._ok.isEnabled()
            _plain(dialog._note.text())
        _park_bottom_right(dialog, qapp)
        _set(dialog, qapp, bodies=('Spare',))
        after()
        assert not dialog._ok.isEnabled()
        assert dialog._note.text() == M.NEED_TWO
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

