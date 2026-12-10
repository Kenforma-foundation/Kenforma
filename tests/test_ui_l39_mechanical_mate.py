"""
tests/test_ui_l39_mechanical_mate.py
====================================
Ctrl+K Mechanical Mate… (l39_666) for the gear, screw and limit mates
``Assembly.mate_gear`` / ``mate_screw`` / ``mate_limit_distance`` /
``mate_limit_angle`` (#4661), on a real KenformaMainWindow (no GL).

Pins: one discovered Assembly row from cmd_88; 'mechanical', 'gear',
'gear mate', 'screw mate', 'lead screw', 'limit', 'limit distance',
'limit angle' and 'travel limit' give Mechanical Mate… top-1; every
other prefix of the title and keywords keeps main's leader ('me' is the
one ruled move, from Clear Dimension…); 'screw', 'thread' and 'bolt'
keep main's leader. First / Second component and their axis / face
seed from the real ``window.selection`` (non-first components picked,
pick order kept); refusals are plain copy with OK off, including the
kernel's build-only check (a flat face has no axis); OK writes one
line per kind (unit import once), one undo step, and the mate settles;
preflight and rebuild failures write nothing / roll back; Cancel / Esc
write nothing; unique mnemonics for every Type; 13 -> 26 -> 13 px live
equals fresh (box and DejaVu); DPI 144 / 533x533 note-reaches-hfw
parked at the bottom edge, buttons clear of the body, frame re-clamps
after a note grows, live grow on box and DejaVu fonts. Relaunched cells
use ``L39_666_CHILD``. No display marker.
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
    _clear_product_command_cache, discover_product_commands,
)

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QKeySequence, QPalette, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QLabel, QPushButton,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_mechanical_mate as M  # noqa: E402
from kenforma.ui.product_mechanical_mate_dialog import (  # noqa: E402
    open_mechanical_mate_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_mechanical_mate_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_88_mechanical_mate'
CHILD = 'L39_666_CHILD'
FC_CACHE = '/tmp/fc-dejavu-only-l39-666'

PLATE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(name='plate', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())


@part.sketch(part.XY_plane)
def plate_profile(sk):
    sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                 (40 * mm, 20 * mm), (0 * mm, 20 * mm)], name='outline')
    return sk


part.extrude(plate_profile, depth=5 * mm, name='Slab')
"""
ASM = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, degree, mm

asm = Assembly(name='rig', units=UnitSystem('mm', 'degree'))
base = asm.insert('plate.kenforma', name='base')
asm.mate_fixed(base, name='ground')
pinion = asm.insert('plate.kenforma', name='pinion')
wheel = asm.insert('plate.kenforma', name='wheel')
"""
ONE_PART = ASM.split('pinion = ')[0]
GEAR_LINE = "asm.mate_gear(wheel.axis('Z'), pinion.axis('Z'), 20, 40, name='gear')"
LINES = {
    M.GEAR: GEAR_LINE,
    M.SCREW: ("asm.mate_screw(wheel.axis('Z'), pinion.axis('Z'), 2 * mm, "
              "reverse=True, name='screw')"),
    M.LIMIT_DISTANCE: ("asm.mate_limit_distance(wheel.face('+Z'), "
                       "pinion.face('-Z'), -10 * mm, 10 * mm, "
                       "name='limit_distance')"),
    M.LIMIT_ANGLE: ("asm.mate_limit_angle(wheel.face('+Z'), "
                    "pinion.face('+Z'), 0 * degree, 30 * degree, "
                    "name='limit_angle')"),
}
VALUES = {
    M.GEAR: ('20', '40', False), M.SCREW: ('2', '', True),
    M.LIMIT_DISTANCE: ('-10', '10', False), M.LIMIT_ANGLE: ('0', '30', False),
}
REFS = {
    M.GEAR: ('Z', 'Z'), M.SCREW: ('Z', 'Z'),
    M.LIMIT_DISTANCE: ('+Z', '-Z'), M.LIMIT_ANGLE: ('+Z', '+Z'),
}

DEJAVU_CONF = f"""\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>{FC_CACHE}</cachedir>
  <alias><family>sans-serif</family><prefer><family>DejaVu Sans</family></prefer></alias>
</fontconfig>
"""


def _plain(text: str) -> None:
    for bad in ('mate_gear', 'mate_screw', 'mate_limit', 'AxisRef', 'FaceRef',
                'Assembly.', 'Traceback', 'Error:', 'entities', 'None'):
        assert bad not in (text or ''), (bad, text)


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
    font.setPixelSize(int(font_spec[:-2]))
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
    env.pop('QT_FONT_DPI', None)
    if dpi is not None:
        env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env[CHILD] = '1'
    env.pop('FONTCONFIG_FILE', None)
    if dejavu:
        conf = Path('/tmp/l39-666-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path(FC_CACHE).mkdir(parents=True, exist_ok=True)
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
    return QRect(widget.mapTo(host, widget.rect().topLeft()), widget.size())


def _fields(dialog):
    return (dialog._kind, dialog._comp_a, dialog._ref_a, dialog._comp_b,
            dialog._ref_b, dialog._value_a, dialog._value_b, dialog._reverse)


def _assert_buttons_clear_of_body(dialog):
    box_r = _mapped_rect(dialog.findChild(QDialogButtonBox), dialog)
    scroll = dialog._note_scroll
    note_r = _mapped_rect(scroll, dialog)
    if int(scroll.height()) > 1:
        assert box_r.intersected(note_r).isEmpty(), (
            box_r.getRect(), note_r.getRect())
    body = getattr(dialog, '_body_scroll', None)
    if body is not None:
        body_r = _mapped_rect(body, dialog)
        assert box_r.intersected(body_r).isEmpty(), (
            box_r.getRect(), body_r.getRect())
        return
    for field in _fields(dialog):
        f = _mapped_rect(field, dialog)
        assert box_r.intersected(f).isEmpty(), (box_r.getRect(), f.getRect())


def _assert_frame_and_buttons_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    assert available.contains(dialog.frameGeometry()), (
        dialog.frameGeometry().getRect(), available.getRect())
    for widget in (dialog._ok, dialog._cancel):
        corner = widget.mapToGlobal(widget.rect().topLeft())
        assert available.contains(QRect(corner, widget.size())), (
            widget.objectName(), corner, available.getRect())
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
    scroll = dialog._note_scroll
    top = scroll.mapToGlobal(scroll.rect().topLeft())
    assert dialog.screen().availableGeometry().contains(
        QRect(top, scroll.size()))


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
    settings_file = tmp_path / 'l39-mechanical-mate.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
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
    qapp.setStyleSheet(saved[0])
    qapp.setPalette(saved[1])
    qapp.setFont(saved[2])
    qapp.processEvents()


def _load(window, qapp, asm: str = ASM, sub: str = 'asm'):
    folder = window._l39_tmp / sub
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'plate.kenforma').write_text(PLATE, encoding='utf-8')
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


def _open(window, qapp, picks=(('wheel', '+Z'), ('pinion', '+Z')),
          values=('20', '40')):
    window.selection.clear()
    for i, (inst, face) in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            inst, face)
    _settle(qapp)
    dialog = open_mechanical_mate_dialog(window)
    assert dialog is not None
    if values is not None:
        dialog._value_a.setText(values[0])
        dialog._value_b.setText(values[1])
    _settle(qapp, 6)
    return dialog


def _spec(kind=M.GEAR, a=20.0, b=40.0, reverse=False, refs=None):
    ra, rb = refs or REFS[kind]
    return M.MechanicalMateSpec(kind, 'wheel', ra, 'pinion', rb, a, b,
                                reverse, 'mm')


def refusal_strings():
    return [M.ASSEMBLY_ONLY, M.NEED_RUN, M.NEED_TWO_PARTS, M.NEED_COMPONENTS,
            M.SAME_PART.format(name='a_long_component_name'), M.NEED_AXIS,
            M.NEED_FACE,
            M.UNKNOWN_REF.format(name='pinion', what='face', ref='Slab.x'),
            M.NOT_CYLINDER.format(ref='Slab.top_face', name='pinion'),
            M.NEED_TEETH, M.BAD_TEETH, M.BAD_PITCH.format(unit='mm'),
            M.BAD_LIMIT.format(field='Max', unit='degree'), M.LIMIT_ORDER,
            M.ANGLE_RANGE,
            M.NOT_BUILT.format(kind='limit angle', error='both entities '
                               'are on the same part'.replace(' entities', '')),
            M.NOT_WRITTEN.format(error='the solve did not converge'),
            M.UNCHANGED.format(error='rebuild failed'),
            M.NOT_SETTLED.format(kind='screw', a='wheel', b='pinion'),
            M.NO_ASSEMBLY] + [M.ready_note(_spec(k)) for k in LINES]


#: (kind, field getter, text) for every live refusal the fields produce.
LIVE_STEPS = (
    (M.GEAR, lambda d: d._value_a, ''),
    (M.GEAR, lambda d: d._value_a, '2.5'),
    (M.GEAR, lambda d: d._value_a, '20'),
    (M.SCREW, lambda d: d._value_a, '0'),
    (M.SCREW, lambda d: d._value_a, '2'),
    (M.LIMIT_DISTANCE, lambda d: d._value_b, 'x'),
    (M.LIMIT_DISTANCE, lambda d: d._value_a, '20'),
    (M.LIMIT_DISTANCE, lambda d: d._value_b, '30'),
    (M.LIMIT_ANGLE, lambda d: d._value_b, '200'),
    (M.LIMIT_ANGLE, lambda d: d._value_b, '30'),
)


# -- discovery / palette ---------------------------------------------------

#: Queries Mechanical Mate… now leads; main had no row for any of them
#: except 'me' (Clear Dimension…), the one ruled move.
NEW_LEADS = ('mechanical', 'mechanical mate', 'gear', 'gear mate',
             'screw mate', 'lead screw', 'limit', 'limit distance',
             'limit angle', 'travel limit', 'Mechanical Mate\u2026')
RULED_MOVES = {'me': 'Clear Dimension\u2026'}


class TestDiscovery:
    def test_one_row_and_palette(self):
        rows = _discovered()
        row = {r.spec.key: r for r in rows}[M.KEY_MECHANICAL_MATE]
        assert row.origin.endswith('.cmd_88_mechanical_mate')
        assert (row.spec.title, row.spec.group, row.spec.contexts) == (
            'Mechanical Mate\u2026', 'Assembly', frozenset(('assembly',)))
        specs = [r.spec for r in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_MECHANICAL_MATE]

        def top(query, pool=specs):
            return [r.title for r in filter_commands(query, pool)]

        for query in NEW_LEADS:
            assert top(query)[:1] == [M.TITLE], (query, top(query)[:3])
        for query in ('screw', 'thread', 'bolt', 'mate', 'm', 'mo'):
            assert top(query)[:1] == top(query, main)[:1], (
                query, top(query, main)[:2], top(query)[:3])
        moved = {}
        for word in (M.TITLE,) + M.KEYWORDS:
            for n in range(1, len(word) + 1):
                query = word[:n].lower()
                before, after = top(query, main), top(query)
                assert M.TITLE in after, query
                if before and after[:1] != before[:1]:
                    moved[query] = before[0]
                elif not before:
                    assert after[:1] == [M.TITLE], (query, after[:3])
        assert moved == RULED_MOVES, moved

    def test_disabled_reasons(self, window, qapp):
        row = {r.spec.key: r for r in _discovered()}[M.KEY_MECHANICAL_MATE]
        assert M.mechanical_mate_disabled_reason(None) == (
            'Run the assembly (F5) so its components are known.')
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        _load(window, qapp, ONE_PART, sub='one')
        writes = _count_writes(window)
        assert row.disabled_reason(window) == M.NEED_TWO_PARTS
        assert row.spec.enabled(window) is False
        assert open_mechanical_mate_dialog(window) is None
        assert writes == []


class TestImportHygiene:
    def test_import_and_rows_leave_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            f'import {CMD_MODULE} as cmd\n'
            "assert 'PyQt6.QtWidgets' not in sys.modules\n"
            'assert len(cmd.PRODUCT_COMMANDS) == 1\n'
            f'assert {DIALOG!r} not in sys.modules\n'
            "assert not any(m.startswith('OCC') for m in sys.modules)\n"
            "assert 'kenforma.assembly.mechanical' not in sys.modules\n"
            'print("ok")\n')
        proc = subprocess.run([sys.executable, '-c', script], check=False,
                              capture_output=True, text=True, cwd=str(REPO))
        assert proc.stdout.strip() == 'ok', proc.stdout + proc.stderr

    def test_bind_does_not_import_dialog(self):
        saved = sys.modules.pop(DIALOG, None)
        try:
            assert callable(M.bind_mechanical_mate(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# -- model -----------------------------------------------------------------

class TestModel:
    def test_seed_from_selection(self):
        rows = (('base', 'base'), ('pinion', 'pinion'), ('wheel', 'wheel'))
        seed = M.seed_from_selection
        assert seed([('wheel', '+Z'), ('pinion', '-Y')], rows) == (
            'wheel', '+Z', 'pinion', '-Y')
        # One face per component (its first pick); unknown names dropped.
        assert seed([('wheel', '+Z'), ('wheel', '-X'), ('ghost', '+X'),
                     ('pinion', 'Slab.side')], rows) == (
            'wheel', '+Z', 'pinion', 'Slab.side')
        # One pick: the Second is the first other component.
        assert seed([('pinion', '+X')], rows) == ('pinion', '+X', 'base', '')
        assert seed([], rows) == ('base', '', 'pinion', '')
        assert seed(None, ()) == ('', '', '', '')
        assert M.axis_for_face('-Z') == 'Z' and M.axis_for_face('+x') == '+x'
        assert M.ref_rows(M.GEAR, '+Y') == ('X', 'Y', 'Z')
        assert M.ref_rows(M.SCREW, 'Bore.wall') == ('X', 'Y', 'Z', 'Bore.wall')
        assert M.ref_rows(M.LIMIT_ANGLE, '')[0] == '+X'
        assert M.default_ref(M.GEAR, '-X') == 'X'
        assert M.default_ref(M.LIMIT_DISTANCE, '') == '+Z'

    def test_validate_refusals_plain(self, window, qapp):
        assembly = _load(window, qapp)

        def check(**kw):
            fields = dict(kind=M.GEAR, inst_a='wheel', ref_a='Z',
                          inst_b='pinion', ref_b='Z', value_a='20',
                          value_b='40', unit='mm', assembly=assembly)
            fields.update(kw)
            return M.validate_mechanical_mate(**fields)

        assert M.NEED_RUN == (
            'Run the assembly (F5) so its components are known.')
        assert M.NEED_AXIS == 'Choose an axis on each component.'
        assert M.NEED_TEETH == 'Type the number of teeth on each gear.'
        assert M.BAD_TEETH == (
            'Tooth counts must be whole numbers of 1 or more.')
        assert check() == (_spec(), '')
        assert check(reverse=True)[0].reverse is True
        assert check(kind=M.LIMIT_ANGLE, reverse=True, ref_a='+Z',
                     ref_b='+Z', value_a='0', value_b='30')[0].reverse is False
        face = dict(ref_a='+Z', ref_b='-Z')
        for kw, error in (
                ({'inst_b': ''}, M.NEED_COMPONENTS),
                ({'inst_b': 'wheel'}, M.SAME_PART.format(name='wheel')),
                ({'ref_b': ''}, 'Choose an axis on each component.'),
                ({'kind': M.LIMIT_DISTANCE, 'ref_a': ''}, M.NEED_FACE),
                ({'value_a': ''}, 'Type the number of teeth on each gear.'),
                ({'value_b': 'x'}, 'Type the number of teeth on each gear.'),
                ({'value_a': '2.5'},
                 'Tooth counts must be whole numbers of 1 or more.'),
                ({'value_b': '0'},
                 'Tooth counts must be whole numbers of 1 or more.'),
                ({'value_a': '-3'},
                 'Tooth counts must be whole numbers of 1 or more.'),
                ({'kind': M.SCREW, 'value_a': '0'},
                 M.BAD_PITCH.format(unit='mm')),
                ({'kind': M.SCREW, 'value_a': 'inf'},
                 M.BAD_PITCH.format(unit='mm')),
                ({'kind': M.LIMIT_DISTANCE, 'value_b': '', **face},
                 M.BAD_LIMIT.format(field='Max', unit='mm')),
                ({'kind': M.LIMIT_DISTANCE, 'value_a': '50', **face},
                 M.LIMIT_ORDER),
                ({'kind': M.LIMIT_ANGLE, 'value_a': 'x', **face},
                 M.BAD_LIMIT.format(field='Min', unit='degree')),
                ({'kind': M.LIMIT_ANGLE, 'value_b': '181', **face},
                 M.ANGLE_RANGE),
                ({'kind': M.LIMIT_ANGLE, 'value_a': '-1', **face},
                 M.ANGLE_RANGE),
                ({'kind': M.LIMIT_ANGLE, 'value_a': '90', 'value_b': '30',
                  **face}, M.LIMIT_ORDER),
                ({'ref_a': 'Slab.nope'}, M.UNKNOWN_REF.format(
                    name='wheel', what='axis', ref='Slab.nope')),
                ({'kind': M.LIMIT_DISTANCE, 'ref_a': 'Slab.nope',
                  'ref_b': '-Z'}, M.UNKNOWN_REF.format(
                    name='wheel', what='face', ref='Slab.nope')),
                ({'assembly': None},
                 'Run the assembly (F5) so its components are known.')):
            spec, got = check(**kw)
            assert spec is None and got == error, (kw, got)
            _plain(got)
        for text in refusal_strings():
            _plain(text)

    def test_build_check_flat_face_has_no_axis(self, window, qapp):
        assembly = _load(window, qapp)
        spec, got = M.validate_mechanical_mate(
            kind=M.GEAR, inst_a='wheel', ref_a='Slab.top', inst_b='pinion',
            ref_b='Z', value_a='20', value_b='40', assembly=assembly)
        assert spec is None
        assert got == M.NOT_CYLINDER.format(ref='Slab.top', name='wheel'), got
        _plain(got)
        spec, got = M.validate_mechanical_mate(
            kind=M.LIMIT_DISTANCE, inst_a='wheel', ref_a='Slab.top',
            inst_b='pinion', ref_b='-Z', value_a='-10', value_b='10',
            assembly=assembly)
        assert got == '' and spec.ref_a == 'Slab.top'
        # Build only: nothing is recorded on the live assembly.
        assert [m.name for m in assembly.mates] == ['ground']

    def test_emit_each_kind_one_line_unit_once(self):
        for kind, line in LINES.items():
            a, b, rev = VALUES[kind]
            spec = _spec(kind, float(a), float(b or 0), rev)
            edit = M.plan_mechanical_mate(ASM, spec)
            assert edit.text == ASM + line + '\n', edit.text
            assert edit.call_line == ASM.count('\n') + 1
            compile(edit.text, 'rig', 'exec')
        again = M.plan_mechanical_mate(ASM + GEAR_LINE + '\n', _spec())
        assert again.text.endswith("name='gear_2')\n"), again.text
        bare = ASM.replace(', degree, mm', '')
        added = M.plan_mechanical_mate(bare, _spec(M.SCREW, 2.0, 0.0)).text
        assert added.count('import mm') + added.count(', mm') == 1, added
        angle = M.plan_mechanical_mate(
            bare, _spec(M.LIMIT_ANGLE, 0.0, 30.0)).text
        assert angle.count(' * degree') == 2, angle
        assert 'from kenforma.units import UnitSystem, degree\n' in angle
        compile(angle, 'rig', 'exec')
        assert str(M.plan_mechanical_mate('x = 1\n', _spec())) == M.NO_ASSEMBLY


# -- dialog ----------------------------------------------------------------

class TestSeed:
    def test_seeds_non_first_components_in_pick_order(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, values=None)
        try:
            assert dialog._comp_a.count() == 3
            assert dialog._comp_a.currentData() == 'wheel'
            assert dialog._comp_a.currentIndex() == 2
            assert dialog._comp_b.currentData() == 'pinion'
            assert dialog.chosen_kind() == M.GEAR
            assert (dialog._ref_a.currentData(),
                    dialog._ref_b.currentData()) == ('Z', 'Z')
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == (
                'Type the number of teeth on each gear.')
            dialog._value_a.setText('20')
            dialog._value_b.setText('40')
            _settle(qapp)
            assert dialog._ok.isEnabled()
            assert dialog._note.text() == M.ready_note(_spec())
            # Limit kinds take the picked faces themselves.
            dialog.set_kind(M.LIMIT_DISTANCE)
            _settle(qapp)
            assert (dialog._ref_a.currentData(),
                    dialog._ref_b.currentData()) == ('+Z', '+Z')
            assert dialog._unit_label.text() == 'mm'
            assert not dialog._reverse.isVisible()
        finally:
            _teardown(dialog)

    def test_no_pick_seeds_first_two(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=(), values=None)
        try:
            assert dialog._comp_a.currentData() == 'base'
            assert dialog._comp_b.currentData() == 'pinion'
            assert dialog._ref_a.currentData() == 'Z'
        finally:
            _teardown(dialog)

    def test_type_switch_relabels_and_keeps_values(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            dialog._reverse.setChecked(True)
            dialog.set_kind(M.SCREW)
            _settle(qapp)
            assert dialog._value_label.text() == '&Pitch'
            assert dialog._reverse.text() == '&Left-hand'
            assert not dialog._reverse.isChecked()
            assert dialog._value_b.isHidden() and dialog._and_label.isHidden()
            assert dialog._note.text() == M.BAD_PITCH.format(unit='mm')
            dialog._value_a.setText('2')
            _settle(qapp)
            assert dialog._ok.isEnabled()
            dialog.set_kind(M.LIMIT_ANGLE)
            _settle(qapp)
            assert dialog._value_label.text() == '&Min'
            assert dialog._unit_label.text() == 'degree'
            assert dialog._ref_a.currentData() == '+Z'
            dialog.set_kind(M.GEAR)
            _settle(qapp)
            assert (dialog._value_a.text(), dialog._value_b.text()) == (
                '20', '40')
            assert dialog._ok.isEnabled()
        finally:
            _teardown(dialog)

    def test_flat_face_pick_refused_for_gear_live(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=(('wheel', 'Slab.top'),
                                            ('pinion', '+Z')))
        try:
            assert dialog._ref_a.currentData() == 'Slab.top'
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.NOT_CYLINDER.format(
                ref='Slab.top', name='wheel')
            dialog.set_kind(M.LIMIT_DISTANCE)
            dialog._value_a.setText('-10')
            dialog._value_b.setText('10')
            _settle(qapp)
            assert dialog._ref_a.currentData() == 'Slab.top'
            assert dialog._ok.isEnabled(), dialog._note.text()
        finally:
            _teardown(dialog)

    def test_same_component_refused_live(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            dialog._comp_b.setCurrentIndex(dialog._comp_b.findData('wheel'))
            _settle(qapp)
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.SAME_PART.format(name='wheel')
        finally:
            _teardown(dialog)


class TestCommit:
    def test_ok_gear_one_write_one_undo(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text == before + GEAR_LINE + '\n', text
            assembly = M.current_assembly(window)
            assert [m.name for m in assembly.mates] == ['ground', 'gear']
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('kind', [M.SCREW, M.LIMIT_DISTANCE, M.LIMIT_ANGLE])
    def test_ok_each_kind_writes_and_settles(self, window, qapp, kind):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp, values=None)
        try:
            dialog.set_kind(kind)
            a, b, rev = VALUES[kind]
            ra, rb = REFS[kind]
            dialog._ref_a.setCurrentIndex(dialog._ref_a.findData(ra))
            dialog._ref_b.setCurrentIndex(dialog._ref_b.findData(rb))
            dialog._value_a.setText(a)
            dialog._value_b.setText(b)
            dialog._reverse.setChecked(rev)
            _settle(qapp)
            assert dialog._ok.isEnabled(), dialog._note.text()
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            assert window._editor.text() == before + LINES[kind] + '\n'
            assembly = M.current_assembly(window)
            assert [m.name for m in assembly.mates] == ['ground', kind]
        finally:
            _teardown(dialog)

    def test_preflight_refusal_writes_nothing(self, window, qapp, monkeypatch):
        import kenforma.assembly.solver as solver
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)

        def boom(*_a, **_k):
            raise RuntimeError('Assembly.solve: the solve did not converge.')

        monkeypatch.setattr(solver, 'solve_assembly', boom)
        refused = M.apply_mechanical_mate_to_window(window, _spec())
        assert str(refused) == M.NOT_WRITTEN.format(
            error='the solve did not converge')
        _plain(str(refused))
        assert writes == [] and window._editor.text() == before

    def test_rebuild_failure_rolls_back(self, window, qapp, monkeypatch):
        import kenforma.ui.rebuild_after_edit as rebuild
        _load(window, qapp)
        before = window._editor.text()
        monkeypatch.setattr(rebuild, 'run_after_edit', lambda w: SimpleNamespace(
            should_roll_back=True, message='rebuild failed.'))
        refused = M.apply_mechanical_mate_to_window(window, _spec())
        _settle(qapp, 8)
        assert str(refused) == M.UNCHANGED.format(error='rebuild failed')
        assert window._editor.text() == before

    def test_unsettled_mate_rolls_back(self, window, qapp, monkeypatch):
        _load(window, qapp)
        before = window._editor.text()
        monkeypatch.setattr(M, 'did_not_settle', lambda result, name: True)
        refused = M.apply_mechanical_mate_to_window(
            window, _spec(M.SCREW, 2.0, 0.0))
        _settle(qapp, 8)
        assert str(refused) == M.NOT_SETTLED.format(
            kind='screw', a='wheel', b='pinion')
        assert window._editor.text() == before

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        assembly = _load(window, qapp)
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
            assert [m.name for m in assembly.mates] == ['ground']
        finally:
            _teardown(dialog)


class TestMnemonics:
    @pytest.mark.parametrize('kind', [k for _l, k in M.KINDS])
    def test_unique(self, window, qapp, kind):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            dialog.set_kind(kind)
            _settle(qapp)
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None and not lb.isHidden()
                     and lb.text()]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            texts += [c.text() for c in dialog.findChildren(QCheckBox)
                      if not c.isHidden()]
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) >= 7, texts
            assert len(keys) == len(set(keys)), texts
        finally:
            _teardown(dialog)


# -- typography / on-screen ------------------------------------------------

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

    sizes = {spec: fresh(spec) for spec in ('13px', '26px')}
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _settle(qapp, 8)
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            _settle(qapp, 8)
            assert dialog.size() == sizes[spec], (
                spec, dialog.size(), sizes[spec])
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

    def check():
        _settle(qapp, 4)
        _plain(dialog._note.text())
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)

    try:
        _settle(qapp, 8)
        assert dialog.screen().availableGeometry().getRect() == (0, 0, 533, 533)
        assert dialog._ok.isEnabled()
        _park_bottom(dialog, qapp)
        check()
        if live_grow:
            # A field refusal re-fits upward: the bottom edge stays put.
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() + (available.height() - margin)
                        - (frame.y() + frame.height()))
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            dialog._value_b.setText('2.5')
            _settle(qapp, 8)
            assert dialog._note.text() == (
                'Tooth counts must be whole numbers of 1 or more.')
            assert dialog.frameGeometry().bottom() == bottom
            dialog._value_b.setText('40')
            _settle(qapp, 8)
            assert dialog.frameGeometry().bottom() == bottom
            check()
            return
        # Every live refusal the fields produce, then every apply string,
        # each with the frame parked at the bottom edge.
        for kind, edit, text in LIVE_STEPS:
            _park_bottom(dialog, qapp)
            dialog.set_kind(kind)
            edit(dialog).setText(text)
            check()
        dialog.set_kind(M.GEAR)
        long_note = ' '.join([refusal_strings()[-1]] * 6)
        for text in refusal_strings() + [long_note]:
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            check()
            # The note grew: the frame is clamped back on screen.
            dialog.move(dialog.x(), 533 - 10)
            dialog._keep_frame_on_screen()
            check()
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestOnScreen:
    def test_every_note_dpi144_box(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch)

    def test_every_note_dpi144_dejavu(self, window, qapp, monkeypatch,
                                      request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch)

    def test_live_grow_dpi144_box(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)

    def test_live_grow_dpi144_dejavu(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533(window, qapp, monkeypatch, live_grow=True)

    def test_first_show_buttons_clear(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_buttons_clear_of_body(dialog)
            _assert_note_reaches_hfw(dialog)
        finally:
            _teardown(dialog)
