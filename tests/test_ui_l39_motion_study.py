"""
tests/test_ui_l39_motion_study.py
=================================
Ctrl+K Motion Study… (l39_658) for the shipped ``Assembly.motion_study``
on a real KenformaMainWindow (no GL).

Pins: one discovered Assembly row; 'motion', 'motion study', 'study'
and every title prefix main has no leader for give Motion Study… top-1,
main's leader is kept elsewhere and 'animate' stays Exploded Views; the
Mate combo seeds from the real ``window.selection`` (non-first driving
mate preselected); refusals are plain copy with OK off; OK writes one
``asm.motion_study(...)`` line with ``MotionKey`` / unit imports once,
one undo step; Time / Play pose instances at ``study.sample(t)`` and
ask the viewport to repaint; Play is off with a plain note while an
exploded view is shown; close restores poses; Cancel / Esc write
nothing; unique mnemonics; 13 -> 26 -> 13 px live equals fresh (box and
DejaVu); DPI 144 / 533x533 note-reaches-hfw parked at the bottom edge,
buttons clear of the body, frame re-clamps after a note grows, live
grow on box and DejaVu fonts. Relaunched cells use ``L39_658_CHILD``.
No display marker.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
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
    QApplication, QDialog, QDialogButtonBox, QLabel, QPushButton,
)

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

import kenforma.ui.product_motion_study as M  # noqa: E402
from kenforma.ui.product_motion_study_dialog import (  # noqa: E402
    open_motion_study_dialog,
)

REPO = Path(__file__).resolve().parents[1]
DIALOG = 'kenforma.ui.product_motion_study_dialog'
CMD_MODULE = 'kenforma.ui.product_commands.cmd_86_motion_study'
CHILD = 'L39_658_CHILD'
FC_CACHE = '/tmp/fc-dejavu-only-l39-658'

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
lid = asm.insert('plate.kenforma', name='lid')
asm.mate_angle(base.face('+Z'), lid.face('+Z'), angle=0 * degree,
               name='hinge')
slider = asm.insert('plate.kenforma', name='slider')
asm.mate_parallel(base.face('+Y'), slider.face('+Y'), name='flat')
asm.mate_distance(base.face('+X'), slider.face('-X'), 20 * mm, name='lift')
"""
NO_DRIVING = ASM.split("asm.mate_angle(")[0]
LINE = ("asm.motion_study('Motion1', 2.0, [MotionKey(t=0.0, mate='lift', "
        "value=20.0 * mm), MotionKey(t=2.0, mate='lift', value=35.0 * mm)])")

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
    for bad in ('motion_study', 'MotionKey', 'MotionStudy', 'Traceback',
                'Error:', 'driving mate (distance', 'not found', 'sample('):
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
        conf = Path('/tmp/l39-658-dejavu.conf')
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
    return (dialog._study_combo, dialog._name, dialog._mate_combo,
            dialog._start, dialog._end, dialog._duration, dialog._speed,
            dialog._slider, dialog._play, dialog._loop)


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
    settings_file = tmp_path / 'l39-motion-study.ini'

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


def _open(window, qapp, picks=(('slider', '-X'),), end='35'):
    window.selection.clear()
    for i, (inst, face) in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            inst, face)
    _settle(qapp)
    dialog = open_motion_study_dialog(window)
    assert dialog is not None
    if end is not None:
        dialog._end.setText(end)
    _settle(qapp, 6)
    return dialog


def _spec(mate='lift', start=20.0, end=35.0, duration=2.0, name='Motion1'):
    return M.MotionStudySpec(name, mate, start, end, duration, 'mm')


def refusal_strings():
    return [M.PART_REFUSAL, M.NEED_RUN, M.NEED_DRIVING, M.NEED_MATE,
            M.NOT_DRIVING.format(name='flat'), M.NEED_NAME,
            M.NAME_TAKEN.format(name='Open'),
            M.BAD_VALUE.format(field='From', unit='mm'), M.BAD_DURATION,
            M.NO_SOLVE.format(at='1.2', unit='s'), M.EXPLODE_ACTIVE,
            M.UNCHANGED, M.NO_ASSEMBLY,
            M.EXPLODE_ACTIVE + '\n' + M.ready_note(
                _spec(name='a_rather_long_study_name'), None)]


# -- discovery / palette ---------------------------------------------------

class TestDiscovery:
    def test_one_row_and_palette(self):
        rows = _discovered()
        row = {r.spec.key: r for r in rows}[M.KEY_MOTION_STUDY]
        assert row.origin.endswith('.cmd_86_motion_study')
        assert (row.spec.title, row.spec.group, row.spec.contexts) == (
            'Motion Study\u2026', 'Assembly', frozenset(('assembly',)))
        specs = [r.spec for r in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_MOTION_STUDY]

        def top(query, pool=specs):
            return [r.title for r in filter_commands(query, pool)]

        for query in ('motion', 'motion study', 'study', 'Motion Study\u2026',
                      'keyframe', 'timeline', 'motion_study'):
            assert top(query)[:1] == [M.TITLE_MOTION_STUDY], (query, top(query))
        assert top('animate')[:1] == ['Exploded Views']
        assert top('explode')[:1] == ['Exploded Views']
        title = M.TITLE_MOTION_STUDY
        for n in range(1, len(title) + 1):
            query = title[:n].lower()
            before, after = top(query, main), top(query)
            want = before[0] if before else M.TITLE_MOTION_STUDY
            assert after[:1] == [want], (query, before[:2], after[:3])
            assert M.TITLE_MOTION_STUDY in after, query
        # 'mo': title-start rows (Modelled Thread…, Motion…) before mid-title.
        mo = top('mo')
        assert mo.index(M.TITLE_MOTION_STUDY) < 3, mo[:4]

    def test_disabled_reasons(self, window, qapp):
        row = {r.spec.key: r for r in _discovered()}[M.KEY_MOTION_STUDY]
        assert M.motion_study_disabled_reason(None) == M.NEED_RUN
        part = SimpleNamespace(_mate_result=None)
        assert M.motion_study_disabled_reason(part) == M.PART_REFUSAL
        _load(window, qapp)
        assert row.disabled_reason(window) == ''
        assert row.spec.enabled(window) is True
        _load(window, qapp, NO_DRIVING, sub='none')
        writes = _count_writes(window)
        assert row.disabled_reason(window) == M.NEED_DRIVING
        assert open_motion_study_dialog(window) is None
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
            'print("ok")\n')
        proc = subprocess.run([sys.executable, '-c', script], check=False,
                              capture_output=True, text=True, cwd=str(REPO))
        assert proc.stdout.strip() == 'ok', proc.stdout + proc.stderr

    def test_bind_does_not_import_dialog(self):
        saved = sys.modules.pop(DIALOG, None)
        try:
            assert callable(M.bind_motion_study(SimpleNamespace()))
            assert DIALOG not in sys.modules
        finally:
            if saved is not None:
                sys.modules[DIALOG] = saved


# -- model -----------------------------------------------------------------

class TestModel:
    def test_driving_mates_and_seed(self, window, qapp):
        assembly = _load(window, qapp)
        names = M.driving_mates(assembly)
        assert names == ('hinge', 'lift')
        seed = M.seed_mate_index
        assert seed(names, assembly, [('slider', '-X')]) == 1
        # An exact face match wins over an earlier instance-only pick.
        assert seed(names, assembly, [('slider', '+Y'), ('lid', '+Z')]) == 0
        assert seed(names, assembly, [('slider', '+Y'), ('lid', 'x')]) == 1
        assert seed(names, assembly, [('lid', '+Z'), ('slider', '-X')]) == 0
        assert seed(names, assembly, [('lid', 'Slab.side')]) == 0
        assert seed(names, assembly, []) == 0 and seed((), assembly, []) == -1

    def test_validate_refusals_plain(self, window, qapp):
        assembly = _load(window, qapp)

        def check(**kw):
            fields = dict(name='S', mate='lift', start='0', end='5',
                          duration='2', unit='mm', assembly=assembly)
            fields.update(kw)
            return M.validate_motion_study(**fields)

        assert check() == (M.MotionStudySpec('S', 'lift', 0.0, 5.0, 2.0), '')
        for kw, error in (
                ({'mate': ''}, M.NEED_MATE),
                ({'mate': 'flat'}, M.NOT_DRIVING.format(name='flat')),
                ({'mate': 'ground'}, M.NOT_DRIVING.format(name='ground')),
                ({'start': 'x'}, M.BAD_VALUE.format(field='From', unit='mm')),
                ({'mate': 'hinge', 'end': ''},
                 M.BAD_VALUE.format(field='To', unit='degree')),
                ({'duration': '0'}, M.BAD_DURATION),
                ({'duration': '-1'}, M.BAD_DURATION),
                ({'name': ' '}, M.NEED_NAME)):
            spec, got = check(**kw)
            assert spec is None and got == error, (kw, got)
            _plain(got)
        for text in refusal_strings():
            _plain(text)

    def test_emit_one_line_imports_once(self):
        edit = M.apply_motion_study(ASM, _spec())
        assert edit.text.count('\n' + LINE + '\n') == 1, edit.text
        assert edit.text.count('from kenforma.assembly import MotionKey\n') == 1
        assert edit.text.count('import Assembly') == 1
        again = M.apply_motion_study(edit.text, _spec(name='Two'))
        assert again.text.count('import MotionKey') == 1
        assert again.text.count('.motion_study(') == 2
        bare = ASM.replace(', degree, mm', '')
        added = M.apply_motion_study(bare, _spec()).text
        assert added.count('import mm') + added.count(', mm') == 1, added
        compile(added, 'rig', 'exec')


# -- dialog ----------------------------------------------------------------

class TestSeed:
    def test_seeds_non_first_driving_mate(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=(('base', '-Y'), ('slider', '-X')),
                       end=None)
        try:
            assert dialog._mate_combo.count() == 2
            assert dialog.chosen_mate() == 'lift'
            assert dialog._start.text() == '20'
            assert dialog._unit_label.text() == 'mm'
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.BAD_VALUE.format(
                field='To', unit='mm')
            assert not dialog._play.isEnabled()
            assert not dialog._slider.isEnabled()
            dialog._end.setText('35')
            _settle(qapp)
            assert dialog._ok.isEnabled() and dialog._play.isEnabled()
            assert dialog._note.text() == M.ready_note(_spec(), None)
        finally:
            _teardown(dialog)

    def test_no_pick_seeds_first(self, window, qapp):
        _load(window, qapp)
        dialog = _open(window, qapp, picks=(), end=None)
        try:
            assert dialog.chosen_mate() == 'hinge'
            assert dialog._unit_label.text() == 'degree'
            assert dialog._name.text() == 'Motion1'
        finally:
            _teardown(dialog)


class TestPreview:
    def test_scrub_and_play_pose_at_sample(self, window, qapp, monkeypatch):
        assembly = _load(window, qapp)
        authored = M.snapshot_poses(assembly)
        study = M.build_study(assembly, _spec())
        want = {t: study.sample(t) for t in (0.5, 1.0, 2.0)}
        painted = []
        monkeypatch.setattr(M, 'repaint', lambda w: painted.append(w) or 1)
        dialog = _open(window, qapp)
        try:
            dialog._slider.setValue(50)
            _settle(qapp)
            got = M.snapshot_poses(assembly)
            for name, pose in want[1.0].items():
                assert np.allclose(got[name], pose, atol=1e-9), name
            assert got['slider'][0, 3] == pytest.approx(
                authored['slider'][0, 3] + 0.0075, abs=1e-6)
            assert painted and painted[-1] is window
            dialog._toggle_play()
            assert dialog._play.text() == 'Pa&use'
            dialog.tick(0.5)
            got = M.snapshot_poses(assembly)
            assert np.allclose(got['slider'], want[0.5]['slider'], atol=1e-9)
            assert dialog._slider.value() == 25
            dialog.tick(9.0)
            assert dialog._timer is None and dialog._play.text() == '&Play'
            assert np.allclose(M.snapshot_poses(assembly)['slider'],
                               want[2.0]['slider'], atol=1e-9)
            assert assembly._motion_studies == {}
        finally:
            _teardown(dialog)
        for name, pose in M.snapshot_poses(assembly).items():
            assert np.array_equal(pose, authored[name]), name

    def test_pose_update_repaints_viewport(self, window, qapp, monkeypatch):
        assembly = _load(window, qapp)
        calls = []
        stub = SimpleNamespace(update=lambda: calls.append('gl'))
        monkeypatch.setattr(window._viewport, '_gl_widget', stub,
                            raising=False)
        monkeypatch.setattr(window._viewport, 'update',
                            lambda: calls.append('vp'), raising=False)
        gen = int(getattr(assembly, '_explode_generation', 0))
        M.put_poses(window, assembly, M.snapshot_poses(assembly))
        assert calls == ['gl', 'vp']
        assert int(assembly._explode_generation) == gen + 1

    def test_explode_active_disables_play(self, window, qapp):
        assembly = _load(window, qapp)
        authored = M.snapshot_poses(assembly)
        assembly._active_explode = 'View1'
        try:
            dialog = _open(window, qapp)
            try:
                assert not dialog._play.isEnabled()
                assert not dialog._slider.isEnabled()
                assert dialog._ok.isEnabled()
                assert dialog._note.text().startswith(M.EXPLODE_ACTIVE)
                _plain(dialog._note.text())
                assert dialog.preview_at(1.0) is None
                dialog._toggle_play()
                assert dialog._timer is None
            finally:
                _teardown(dialog)
        finally:
            assembly._active_explode = None
        for name, pose in M.snapshot_poses(assembly).items():
            assert np.array_equal(pose, authored[name]), name


class TestCommit:
    def test_ok_one_write_one_undo(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._slider.setValue(30)
            _settle(qapp)
            dialog._ok.click()
            _settle(qapp, 8)
            assert len(writes) == 1
            text = window._editor.text()
            assert text.rstrip().endswith(LINE), text
            assert text.count('.motion_study(') == 1
            assert text.count('import MotionKey') == 1
            assembly = M.current_assembly(window)
            assert list(assembly._motion_studies) == ['Motion1']
            window._undo()
            _settle(qapp, 8)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_non_driving_refused_writes_nothing(self, window, qapp):
        _load(window, qapp)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._mate_combo.addItem('flat', 'flat')
            dialog._mate_combo.setCurrentIndex(2)
            _settle(qapp)
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.NOT_DRIVING.format(name='flat')
            assert not dialog._play.isEnabled()
            refused = dialog._apply(dialog._selection())
            assert str(refused) == M.NOT_DRIVING.format(name='flat')
            assert writes == [] and window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_rebuild_failure_rolls_back(self, window, qapp, monkeypatch):
        import kenforma.ui.rebuild_after_edit as rebuild
        _load(window, qapp)
        before = window._editor.text()
        monkeypatch.setattr(rebuild, 'run_after_edit', lambda w: SimpleNamespace(
            should_roll_back=True, message='rebuild failed.'))
        refused = M.apply_motion_study_to_window(window, _spec())
        _settle(qapp, 8)
        assert str(refused) == M.UNCHANGED
        assert window._editor.text() == before

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_writes_nothing(self, window, qapp, how):
        assembly = _load(window, qapp)
        authored = M.snapshot_poses(assembly)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open(window, qapp)
        try:
            dialog._slider.setValue(80)
            _settle(qapp)
            assert dialog._ok.isEnabled()
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before and writes == []
            assert assembly._motion_studies == {}
            for name, pose in M.snapshot_poses(assembly).items():
                assert np.array_equal(pose, authored[name]), name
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
            dialog._name.setText('')
            _settle(qapp, 8)
            assert dialog._note.text() == M.NEED_NAME
            assert dialog.frameGeometry().bottom() == bottom
            dialog._name.setText('Motion1')
            _settle(qapp, 8)
            assert dialog.frameGeometry().bottom() == bottom
            check()
            return
        # Every live refusal the fields produce, then every apply string,
        # each with the frame parked at the bottom edge.
        for edit, text in ((dialog._end, 'x'), (dialog._start, ''),
                           (dialog._duration, '0'), (dialog._name, ''),
                           (dialog._name, 'Motion1'), (dialog._end, '35')):
            _park_bottom(dialog, qapp)
            edit.setText(text)
            check()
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
