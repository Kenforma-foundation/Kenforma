"""
tests/test_ui_l39_motion_timeline.py
====================================
l39_667: MotionManager-style timeline on Ctrl+K Motion Study… (#4658).

Pins: saved studies are read back from the source (the one-mate,
two-key shape reopens for edit; any other study plays only); reopening
seeds Study from the real ``window.selection`` (non-first study
preselected) or the newest study; OK on a saved study replaces its line
in place (one write, one undo), unchanged closes without a write, a
name already in the file is refused in plain words; Play / Pause resume
from Time, Speed scales an injected clock, Loop wraps, poses are cached
per slider step; Export frames writes PNGs from the viewport grab (stub)
or the API's pose files without GL, restores poses and never writes the
source; Cancel / Esc write nothing; unique mnemonics including Loop and
Export; the palette substring sweep only moves the ruled queries;
13 -> 26 -> 13 live equals fresh in edit mode; DPI 144 / 533x533 note
reaches hfw parked at the bottom edge with buttons clear of the body,
live grow on box and DejaVu fonts. Relaunched cells use the l39_658
helpers. No display marker.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from .test_ui_l39_motion_study import (  # noqa: F401  (fixtures)
    ASM, COMMAND_REGISTRY, M, QApplication, QDialogButtonBox, QKeySequence,
    QLabel, QPushButton, QRect, QScreen, Qt, QTest, _assert_buttons_clear_of_body,
    _assert_frame_and_buttons_on_screen, _assert_note_reaches_hfw, _chrome,
    _count_writes, _dejavu, _discovered, _load, _park_bottom, _plain,
    _process_dpi, _relaunch, _settle, _teardown, filter_commands,
    open_motion_study_dialog, qapp, window,
)

from PyQt6.QtGui import QImage  # noqa: E402
from PyQt6.QtWidgets import QCheckBox  # noqa: E402

import kenforma.ui.product_motion_study_dialog as D  # noqa: E402

SWING = ("asm.motion_study('Swing', 1.0, [MotionKey(t=0.0, mate='hinge', "
         "value=0.0 * degree), MotionKey(t=1.0, mate='hinge', "
         "value=30.0 * degree)])")
LIFT = ("asm.motion_study('Lift', 2.0, [MotionKey(t=0.0, mate='lift', "
        "value=20.0 * mm), MotionKey(t=2.0, mate='lift', value=35.0 * mm)])")
LIFT_40 = LIFT.replace('35.0 * mm', '40.0 * mm')
TOUR = ("asm.motion_study('Tour', 2.0, [MotionKey(t=0.0, mate='lift', "
        "value=20.0 * mm), MotionKey(t=1.0, mate='lift', value=30.0 * mm), "
        "MotionKey(t=2.0, mate='lift', value=25.0 * mm)])")
ASM2 = (ASM.replace('from kenforma.assembly import Assembly',
                    'from kenforma.assembly import Assembly, MotionKey')
        + SWING + '\n' + LIFT + '\n' + TOUR + '\n')
# Palette top-1 moves Motion Study… makes (all from #4658's title; this
# brief adds no keyword). Lead ruling item; 'stud' is UXC's MED.
MOVED = {'stu': 'Bolt\u2026', 'stud': 'Bolt\u2026', 'tud': 'Bolt\u2026',
         'ion s': 'Configure Component\u2026',
         'on s': 'Configure Component\u2026',
         'tion s': 'Configure Component\u2026',
         'n s': 'Open sample bracket', 'n st': 'Mounting Boss\u2026',
         'dy\u2026': 'Move/Copy Body\u2026', 'y\u2026': 'Move/Copy Body\u2026'}


def _open2(window, qapp, picks=(('slider', '-X'),)):
    window.selection.clear()
    for i, (inst, face) in enumerate(picks):
        (window.selection.replace if i == 0 else window.selection.add)(
            inst, face)
    _settle(qapp)
    dialog = open_motion_study_dialog(window)
    assert dialog is not None
    _settle(qapp, 6)
    return dialog


def _clock(dialog, start=0.0):
    now = [start]
    dialog._clock = lambda: now[0]
    return now


def _editing_note(name, body):
    return f'{M.EDITING.format(name=name)}\n{body}'


# -- model -----------------------------------------------------------------

class TestSavedModel:
    def test_saved_studies_shapes(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')
        saved = M.saved_studies(ASM2, assembly, 'mm')
        assert [s.name for s in saved] == ['Swing', 'Lift', 'Tour']
        first = ASM2.splitlines().index(SWING) + 1
        assert [(s.line, s.end_line) for s in saved] == [
            (first, first), (first + 1, first + 1), (first + 2, first + 2)]
        assert saved[0].spec == M.MotionStudySpec(
            'Swing', 'hinge', 0.0, 30.0, 1.0, 'mm')
        assert saved[1].spec == M.MotionStudySpec(
            'Lift', 'lift', 20.0, 35.0, 2.0, 'mm')
        assert saved[2].spec is None
        inch = ASM2.replace("value=35.0 * mm", "value=35.0 * inch")
        assert M.saved_studies(inch, assembly, 'mm')[1].spec is None
        late = ASM2.replace("t=2.0, mate='lift', value=35", "t=1.5, mate='lift', value=35")
        assert M.saved_studies(late, assembly, 'mm')[1].spec is None
        assert M.saved_studies('x = (', assembly) == ()
        assert M.saved_studies(ASM, assembly) == ()

    def test_seed_study_index(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')
        saved = M.saved_studies(ASM2, assembly, 'mm')
        seed = M.seed_study_index
        assert seed((), assembly, [('slider', '-X')]) == 0
        assert seed(saved, assembly, [('slider', '-X')]) == 2
        assert seed(saved, assembly, [('lid', '+Z')]) == 1
        # Exact face beats an earlier instance-only pick.
        assert seed(saved, assembly, [('slider', '+Y'), ('lid', '+Z')]) == 1
        assert seed(saved, assembly, []) == 3
        assert seed(saved, assembly, [('base', 'nowhere')]) == 1

    def test_time_helpers_literal(self):
        assert M.play_time(0.5, 2.0, loop=False) == (0.5, False)
        assert M.play_time(2.5, 2.0, loop=False) == (2.0, True)
        assert M.play_time(2.5, 2.0, loop=True) == (0.5, False)
        assert M.play_time(-1.0, 2.0, loop=True) == (0.0, False)
        assert M.play_time(1.0, 0.0, loop=True) == (0.0, True)
        assert M.snap_time(0.513, 2.0, 100) == pytest.approx(0.52)
        assert M.snap_time(9.0, 2.0, 100) == 2.0
        assert M.SPEEDS == (0.25, 0.5, 1.0, 2.0) and M.EXPORT_FPS == 30

    def test_replace_in_place_literal(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')
        saved = M.saved_studies(ASM2, assembly, 'mm')
        spec = M.MotionStudySpec('Lift', 'lift', 20.0, 40.0, 2.0, 'mm')
        edit = M.apply_motion_study(ASM2, spec, assembly=assembly,
                                    replace=saved[1])
        assert edit.text == ASM2.replace(LIFT, LIFT_40)
        assert edit.call_line == saved[1].line
        assert edit.summary == (
            f"Updated motion study 'Lift' (line {saved[1].line}).")
        renamed = M.apply_motion_study(
            ASM2, M.MotionStudySpec('Raise', 'lift', 20.0, 35.0, 2.0, 'mm'),
            assembly=assembly, replace=saved[1])
        assert renamed.text == ASM2.replace("'Lift'", "'Raise'")
        same = M.apply_motion_study(ASM2, saved[1].spec, assembly=assembly,
                                    replace=saved[1])
        assert str(same) == ('The study was not changed. The assembly file '
                             'is unchanged.')
        gone = M.apply_motion_study(ASM, spec, assembly=assembly,
                                    replace=saved[1])
        assert str(gone) == str(same)

    def test_name_in_file_refused_plain(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')

        def check(**kw):
            fields = dict(name='Swing', mate='lift', start='0', end='5',
                          duration='2', unit='mm', assembly=assembly,
                          in_file=('Swing', 'Lift', 'Tour'))
            fields.update(kw)
            return M.validate_motion_study(**fields)

        spec, error = check()
        assert spec is None and error == (
            "The file already has a study named 'Swing'. Pick it under "
            "Study to change it, or use another name.")
        _plain(error)
        assert check(editing='Swing')[1] == ''
        assert check(name='Motion1')[1] == ''


# -- reopen / edit ---------------------------------------------------------

class TestReopen:
    def test_pick_reopens_non_first_study_for_edit(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp, picks=(('base', '-Y'), ('slider', '-X')))
        try:
            combo = dialog._study_combo
            assert [combo.itemText(i) for i in range(combo.count())] == [
                'New study', 'Swing', 'Lift', 'Tour']
            assert combo.currentIndex() == 2 and dialog.saved().name == 'Lift'
            assert dialog.chosen_mate() == 'lift'
            assert (dialog._start.text(), dialog._end.text(),
                    dialog._duration.text(), dialog._name.text()) == (
                        '20', '35', '2', 'Lift')
            assert M.EDITING == 'Editing {name}'
            assert D.OK_TOOLTIP == (
                'Add the motion study to the assembly file (one undo step).')
            assert D.OK_TOOLTIP_EDIT == (
                'Replace the motion study in the assembly file (one undo step).')
            assert dialog.windowTitle() == 'Motion Study \u2014 Editing Lift'
            assert dialog._ok.toolTip() == D.OK_TOOLTIP_EDIT
            assert dialog._note.text() == _editing_note('Lift', (
                "'Lift' drives 'lift' from 20 to 35 mm over 2 s. Change a "
                "value to edit it; OK closes without changing the file."))
            assert dialog._ok.isEnabled() and dialog._play.isEnabled()
            dialog._end.setText('40')
            _settle(qapp)
            assert dialog._note.text() == _editing_note('Lift', (
                "Changes 'Lift': drives 'lift' from 20 to 40 mm over 2 s. "
                "OK replaces that study (one undo step)."))
        finally:
            _teardown(dialog)

    def test_no_pick_reopens_newest(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp, picks=())
        try:
            assert dialog.saved().name == 'Tour'
            assert dialog.windowTitle() == 'Motion Study \u2014 Editing Tour'
        finally:
            _teardown(dialog)

    def test_ok_replaces_line_one_write_one_undo(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open2(window, qapp)
        try:
            dialog._end.setText('40')
            _settle(qapp)
            dialog._slider.setValue(50)
            _settle(qapp)
            dialog._ok.click()
            _settle(qapp, 8)
            after = window._editor.text()
            assert len(writes) == 1
            assert after == before.replace(LIFT, LIFT_40), after
            assert after.count('.motion_study(') == 3
            assembly = M.current_assembly(window)
            assert set(assembly._motion_studies) == {'Swing', 'Lift', 'Tour'}
            window._editor.undo()
            _settle(qapp, 4)
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_ok_unchanged_writes_nothing(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open2(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp, 6)
            assert writes == [] and window._editor.text() == before
            assert dialog.result() == 1
        finally:
            _teardown(dialog)

    def test_new_study_appends_and_refuses_file_name(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open2(window, qapp)
        try:
            dialog._study_combo.setCurrentIndex(0)
            _settle(qapp)
            assert dialog.saved() is None and dialog._name.text() == 'Motion1'
            assert dialog.windowTitle() == 'Motion Study'
            assert dialog._ok.toolTip() == D.OK_TOOLTIP
            dialog._name.setText('Swing')
            _settle(qapp)
            assert not dialog._ok.isEnabled()
            assert dialog._note.text() == M.NAME_IN_FILE.format(name='Swing')
            dialog._name.setText('Motion1')
            _settle(qapp)
            dialog._ok.click()
            _settle(qapp, 8)
            after = window._editor.text()
            assert len(writes) == 1 and after.count('.motion_study(') == 4
            assert after.startswith(before.rstrip('\n'))
            assert after.rstrip('\n').endswith(
                "asm.motion_study('Motion1', 2.0, [MotionKey(t=0.0, "
                "mate='lift', value=20.0 * mm), MotionKey(t=2.0, "
                "mate='lift', value=35.0 * mm)])")
        finally:
            _teardown(dialog)

    def test_free_name_skips_names_in_file(self, window, qapp, monkeypatch):
        from .test_ui_l39_motion_study import LINE
        assembly = _load(window, qapp, ASM2.replace(TOUR, LINE), sub='m1')
        # QA2 F2: a study line the last run did not register still counts.
        monkeypatch.setattr(assembly, '_motion_studies', {})
        dialog = _open2(window, qapp, picks=(('lid', '+Z'),))
        try:
            assert dialog.saved().name == 'Swing'
            dialog._study_combo.setCurrentIndex(0)
            _settle(qapp)
            assert dialog._name.text() == 'Motion2'
        finally:
            _teardown(dialog)

    def test_play_only_study(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')
        authored = M.snapshot_poses(assembly)
        want = assembly._motion_studies['Tour'].sample(1.0)
        writes = _count_writes(window)
        dialog = _open2(window, qapp, picks=())
        try:
            assert dialog.saved().name == 'Tour'
            assert dialog.windowTitle() == 'Motion Study \u2014 Editing Tour'
            assert dialog._note.text() == _editing_note('Tour', (
                "'Tour' has more keys or tracks than this form edits. Play, "
                "Time and Export still work; edit its line in the editor."))
            assert not dialog._ok.isEnabled()
            for widget in (dialog._mate_combo, dialog._start, dialog._end,
                           dialog._duration, dialog._name):
                assert not widget.isEnabled()
            assert dialog._play.isEnabled() and dialog._export.isEnabled()
            dialog._slider.setValue(50)
            _settle(qapp)
            got = M.snapshot_poses(assembly)
            assert np.allclose(got['slider'], want['slider'], atol=1e-9)
            assert got['slider'][0, 3] == pytest.approx(
                authored['slider'][0, 3] + 0.010, abs=1e-6)
            dialog._ok.click()
            _settle(qapp)
            assert writes == []
        finally:
            _teardown(dialog)
        for name, pose in M.snapshot_poses(assembly).items():
            assert np.array_equal(pose, authored[name]), name

    def test_play_only_not_run_yet(self, window, qapp, monkeypatch):
        assembly = _load(window, qapp, ASM2, sub='saved')
        monkeypatch.setattr(assembly, '_motion_studies', {})
        dialog = _open2(window, qapp, picks=())
        try:
            assert dialog._note.text() == _editing_note(
                'Tour', "Run the assembly (F5) to play 'Tour'.")
            assert not dialog._play.isEnabled()
            assert not dialog._export.isEnabled()
        finally:
            _teardown(dialog)

    @pytest.mark.parametrize('how', ['click', 'escape'])
    def test_cancel_after_edit_writes_nothing(self, window, qapp, how):
        assembly = _load(window, qapp, ASM2, sub='saved')
        authored = M.snapshot_poses(assembly)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open2(window, qapp)
        try:
            dialog._end.setText('40')
            dialog._slider.setValue(70)
            _settle(qapp)
            if how == 'click':
                dialog._cancel.click()
            else:
                QTest.keyClick(dialog, Qt.Key.Key_Escape)
            _settle(qapp)
            assert window._editor.text() == before and writes == []
            for name, pose in M.snapshot_poses(assembly).items():
                assert np.array_equal(pose, authored[name]), name
        finally:
            _teardown(dialog)


# -- playback --------------------------------------------------------------

class TestPlayback:
    def test_play_pause_resume_speed_with_injected_clock(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp)
        try:
            study = dialog.current_study()
            want = {t: study.sample(t) for t in (0.5, 1.0, 1.5)}
            now = _clock(dialog)
            dialog._toggle_play()
            assert dialog._play.text() == 'Pa&use' and dialog._timer is not None
            now[0] = 0.5
            dialog.tick()
            assert dialog._slider.value() == 25
            assert np.allclose(M.snapshot_poses(assembly)['slider'],
                               want[0.5]['slider'], atol=1e-9)
            dialog._speed.setCurrentIndex(M.SPEEDS.index(2.0))
            now[0] = 0.75
            dialog.tick()
            assert dialog._slider.value() == 50
            dialog._toggle_play()
            assert dialog._play.text() == '&Play' and dialog._timer is None
            assert dialog._slider.value() == 50
            now[0] = 5.0
            dialog._toggle_play()
            now[0] = 5.25
            dialog.tick()
            assert dialog._slider.value() == 75
            assert np.allclose(M.snapshot_poses(assembly)['slider'],
                               want[1.5]['slider'], atol=1e-9)
            now[0] = 6.0
            dialog.tick()
            assert dialog._slider.value() == 100 and dialog._timer is None
        finally:
            _teardown(dialog)

    def test_loop_wraps_and_restarts_from_end(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp)
        try:
            dialog._slider.setValue(100)
            _settle(qapp)
            dialog._loop.setChecked(True)
            now = _clock(dialog, 10.0)
            dialog._toggle_play()
            assert dialog._slider.value() == 0
            now[0] = 12.5
            dialog.tick()
            assert dialog._slider.value() == 25 and dialog._timer is not None
            dialog.tick(9.0)
            assert dialog._slider.value() == 50 and dialog._timer is not None
        finally:
            _teardown(dialog)

    def test_frames_cached_per_step(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp)
        try:
            study = dialog.current_study()
            calls = []
            real = study.sample
            study.sample = lambda t: calls.append(t) or real(t)
            for value in (50, 0, 50, 0):
                dialog._slider.setValue(value)
                _settle(qapp)
            assert calls == [1.0, 0.0]
            dialog._loop.setChecked(True)
            dialog._toggle_play()
            dialog.tick(3.0)
            dialog.tick(5.0)
            assert calls == [1.0, 0.0]
            dialog._end.setText('41')
            _settle(qapp)
            assert dialog.current_study() is not study
        finally:
            _teardown(dialog)


    @pytest.mark.parametrize('exc', [ValueError, RuntimeError])
    def test_solve_failure_restores_and_says_so(self, window, qapp, exc):
        # QA2 F4 / F5 (m16, m29): any solve error stays in the slot.
        assembly = _load(window, qapp, ASM2, sub='saved')
        authored = M.snapshot_poses(assembly)
        dialog = _open2(window, qapp)
        try:
            dialog._slider.setValue(20)
            _settle(qapp)
            study = dialog.current_study()

            def boom(t):
                raise exc('no')

            study.sample = boom
            dialog._toggle_play()
            dialog.tick(1.3)
            assert dialog._timer is None and dialog._play.text() == '&Play'
            assert dialog._note.text() == (
                'The mates do not solve at 1.3 s. Change the From or To value.')
            for name, pose in M.snapshot_poses(assembly).items():
                assert np.array_equal(pose, authored[name]), name
        finally:
            _teardown(dialog)

    def test_tick_interval_literal(self):
        assert D.TICK_MS == 33 and D.SLIDER_STEPS == 100  # QA2 F7


# -- export ----------------------------------------------------------------

class TestExport:
    def test_no_gl_writes_api_pose_frames(self, window, qapp, tmp_path):
        assembly = _load(window, qapp, ASM2, sub='saved')
        authored = M.snapshot_poses(assembly)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open2(window, qapp)
        try:
            assert M.viewport_grabber(window) is None
            dialog._choose_folder = lambda: str(tmp_path / 'out')
            paths, note = dialog.export_frames()
            folder = tmp_path / 'out' / 'Lift'
            # File names are the API's (open #4509 renames them).
            assert len(paths) == 61
            assert all(Path(p).parent == folder and Path(p).suffix == '.json'
                       and Path(p).is_file() for p in paths)
            assert note == f'Wrote 61 pose frames (.json) to {folder}.'
            assert dialog._note.text() == note
            _plain(note)
        finally:
            _teardown(dialog)
        assert window._editor.text() == before and writes == []
        for name, pose in M.snapshot_poses(assembly).items():
            assert np.array_equal(pose, authored[name]), name

    def test_gl_grab_writes_pngs_at_sampled_poses(self, window, qapp,
                                                  tmp_path, monkeypatch):
        assembly = _load(window, qapp, ASM2, sub='saved')
        authored = M.snapshot_poses(assembly)
        seen = []

        def grab():
            seen.append(np.array(assembly.instances[2].transform))
            image = QImage(4, 4, QImage.Format.Format_RGB32)
            image.fill(0)
            return image

        monkeypatch.setattr(window._viewport, '_gl_widget',
                            type('GL', (), {'grabFramebuffer': staticmethod(grab),
                                            'update': lambda self: None})(),
                            raising=False)
        dialog = _open2(window, qapp)
        try:
            want = dialog.current_study().sample(1.0)
            dialog._choose_folder = lambda: str(tmp_path)
            paths, note = dialog.export_frames()
            assert len(paths) == 61 == len(seen)
            assert paths[30].name == 'frame_0030.png' and paths[30].is_file()
            assert np.allclose(seen[30], want['slider'], atol=1e-9)
            assert note == f"Wrote 61 images (.png) to {tmp_path / 'Lift'}."
        finally:
            _teardown(dialog)
        for name, pose in M.snapshot_poses(assembly).items():
            assert np.array_equal(pose, authored[name]), name

    def test_cancel_folder_and_bad_folder(self, window, qapp, tmp_path):
        _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp)
        try:
            dialog._choose_folder = lambda: ''
            assert dialog.export_frames() == ([], '')
            blocker = tmp_path / 'file'
            blocker.write_text('x', encoding='utf-8')
            dialog._choose_folder = lambda: str(blocker)
            paths, note = dialog.export_frames()
            assert paths == []
            assert note == (f'Could not write the frames to {blocker / "Lift"}. '
                            'Choose another folder.')
            assert dialog._note.text() == note
        finally:
            _teardown(dialog)

    def test_export_off_while_exploded(self, window, qapp):
        assembly = _load(window, qapp, ASM2, sub='saved')
        assembly._active_explode = 'View1'
        try:
            dialog = _open2(window, qapp)
            try:
                assert not dialog._export.isEnabled()
                assert not dialog._loop.isEnabled()
                dialog._choose_folder = lambda: pytest.fail('asked')
                assert dialog.export_frames() == ([], '')
            finally:
                _teardown(dialog)
        finally:
            assembly._active_explode = None

    def test_reexport_shorter_clears_stale_frames(self, window, qapp,
                                                 tmp_path, monkeypatch):
        _load(window, qapp, ASM2, sub='saved')

        def grab():
            image = QImage(4, 4, QImage.Format.Format_RGB32)
            image.fill(0)
            return image

        monkeypatch.setattr(window._viewport, '_gl_widget',
                            type('GL', (), {'grabFramebuffer': staticmethod(grab),
                                            'update': lambda self: None})(),
                            raising=False)
        dialog = _open2(window, qapp)
        try:
            dialog._choose_folder = lambda: str(tmp_path)
            paths, note = dialog.export_frames()
            folder = tmp_path / 'Lift'
            assert len(paths) == 61
            assert note == f'Wrote 61 images (.png) to {folder}.'
            (folder / 'notes.txt').write_text('keep', encoding='utf-8')
            dialog._duration.setText('1')
            _settle(qapp)
            paths, note = dialog.export_frames()
            pngs = sorted(p.name for p in folder.glob('frame_*.png'))
            assert len(paths) == 31 == len(pngs)
            assert pngs == [f'frame_{i:04d}.png' for i in range(31)]
            assert note == f'Wrote 31 images (.png) to {folder}.'
            assert dialog._note.text() == note
            assert (folder / 'notes.txt').read_text(encoding='utf-8') == 'keep'
        finally:
            _teardown(dialog)


# -- chrome ----------------------------------------------------------------

class TestChrome:
    def test_unique_mnemonics_with_loop_and_export(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp)
        try:
            texts = [lb.text() for lb in dialog.findChildren(QLabel)
                     if lb.buddy() is not None]
            texts += [b.text() for b in dialog.findChildren(QPushButton)]
            texts += [b.text() for b in dialog.findChildren(QCheckBox)]
            keys = [QKeySequence.mnemonic(t).toString() for t in texts]
            keys = [k for k in keys if k]
            assert len(keys) >= 11, texts
            assert len(keys) == len(set(keys)), texts
            assert {'Stud&y', 'Sp&eed', '&Loop', 'E&xport frames\u2026'} <= set(texts)
        finally:
            _teardown(dialog)

    def test_palette_substring_sweep_moves_only_ruled(self):
        rows = _discovered()
        specs = [r.spec for r in rows] + list(COMMAND_REGISTRY)
        main = [s for s in specs if s.key != M.KEY_MOTION_STUDY]
        words = [M.TITLE_MOTION_STUDY.lower(), *M.MOTION_STUDY_KEYWORDS]
        subs = {w[i:j].strip() for w in words for i in range(len(w))
                for j in range(i + 1, len(w) + 1)} - {''}
        moved = {}
        for query in subs:
            before = [c.title for c in filter_commands(query, main)]
            after = [c.title for c in filter_commands(query, specs)]
            assert M.TITLE_MOTION_STUDY in after, query
            if before and after[:1] != before[:1]:
                moved[query] = before[0]
        assert moved == MOVED
        assert M.MOTION_STUDY_KEYWORDS == (
            'motion study', 'keyframe', 'timeline', 'stroke')


# -- typography / on-screen ------------------------------------------------

def _live_equals_fresh_edit(window, qapp):
    _load(window, qapp, ASM2, sub='saved')

    def fresh(font_spec):
        _chrome(qapp, font_spec)
        dialog = _open2(window, qapp)
        try:
            _settle(qapp, 8)
            return dialog.size()
        finally:
            _teardown(dialog)

    sizes = {spec: fresh(spec) for spec in ('13px', '26px')}
    _chrome(qapp, '13px')
    dialog = _open2(window, qapp)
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


def timeline_strings(folder='/home/someone/Documents/exports/a_long_folder'):
    long = 'a_rather_long_study_name'
    ready_edit = M.READY_EDIT.format(study=long, mate='lift', a='20', b='40',
                                     unit='mm', s='2')
    same = M.SAME_AS_SAVED.format(study=long, mate='lift', a='20', b='35',
                                  unit='mm', s='2')
    play_only = M.PLAY_ONLY.format(name=long)
    return [M.NAME_IN_FILE.format(name=long), play_only,
            M.NOT_RUN_YET.format(name=long), ready_edit, same,
            M.EXPORTED.format(n=61, kind='images (.png)', folder=folder),
            M.NOT_EXPORTED.format(folder=folder),
            M.UPDATED.format(name=long, line=12), M.NOT_UPDATED,
            M.EXPLODE_ACTIVE + '\n' + ready_edit,
            _editing_note(long, play_only), _editing_note(long, same),
            _editing_note(long, ready_edit),
            _editing_note(long, M.NOT_RUN_YET.format(name=long))]


def _on_533_edit(window, qapp, monkeypatch, *, live_grow=False):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    _load(window, qapp, ASM2, sub='saved')
    _chrome(qapp, '26px')
    dialog = _open2(window, qapp)

    def check():
        _settle(qapp, 4)
        _plain(dialog._note.text())
        _assert_note_reaches_hfw(dialog)
        _assert_buttons_clear_of_body(dialog)
        _assert_frame_and_buttons_on_screen(dialog)
        box = dialog.findChild(QDialogButtonBox)
        assert box.isAncestorOf(dialog._export)

    try:
        _settle(qapp, 8)
        assert dialog.screen().availableGeometry().getRect() == (0, 0, 533, 533)
        _park_bottom(dialog, qapp)
        check()
        if live_grow:
            available = dialog.screen().availableGeometry()
            frame = dialog.frameGeometry()
            margin = max(0, min(60, available.height() - frame.height() - 40))
            dialog.move(dialog.x(), dialog.y() + (available.height() - margin)
                        - (frame.y() + frame.height()))
            _settle(qapp, 4)
            bottom = dialog.frameGeometry().bottom()
            dialog._study_combo.setCurrentIndex(3)
            _settle(qapp, 8)
            assert dialog._note.text() == _editing_note(
                'Tour', M.PLAY_ONLY.format(name='Tour'))
            assert dialog.frameGeometry().bottom() == bottom
            dialog._study_combo.setCurrentIndex(2)
            _settle(qapp, 8)
            assert dialog.frameGeometry().bottom() == bottom
            check()
            return
        # Every live step the timeline adds, then every new string.
        for step in (lambda: dialog._end.setText('40'),
                     lambda: dialog._study_combo.setCurrentIndex(3),
                     lambda: dialog._study_combo.setCurrentIndex(0),
                     lambda: dialog._name.setText('Swing'),
                     lambda: dialog._study_combo.setCurrentIndex(1),
                     lambda: dialog._loop.setChecked(True),
                     lambda: dialog._speed.setCurrentIndex(0)):
            _park_bottom(dialog, qapp)
            step()
            check()
        long_note = ' '.join([timeline_strings()[1]] * 6)
        for text in timeline_strings() + [long_note]:
            _park_bottom(dialog, qapp)
            dialog.set_status(text)
            check()
            dialog.move(dialog.x(), 533 - 10)
            dialog._keep_frame_on_screen()
            check()
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class TestTimelineTypography:
    def test_live_13_26_13_edit_this_cell(self, window, qapp):
        _live_equals_fresh_edit(window, qapp)

    def test_live_13_26_13_edit_dejavu(self, window, qapp, request):
        if not _dejavu():
            _relaunch(request.node.nodeid, dpi=_process_dpi(), dejavu=True)
            return
        _live_equals_fresh_edit(window, qapp)


class TestTimelineOnScreen:
    def test_every_note_dpi144_box(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533_edit(window, qapp, monkeypatch)

    def test_every_note_dpi144_dejavu(self, window, qapp, monkeypatch,
                                      request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533_edit(window, qapp, monkeypatch)

    def test_live_grow_dpi144_box(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _on_533_edit(window, qapp, monkeypatch, live_grow=True)

    def test_live_grow_dpi144_dejavu(self, window, qapp, monkeypatch, request):
        if _process_dpi() != 144 or not _dejavu():
            _relaunch(request.node.nodeid, dpi=144, dejavu=True)
            return
        _on_533_edit(window, qapp, monkeypatch, live_grow=True)

    def test_first_show_edit_buttons_clear(self, window, qapp):
        _load(window, qapp, ASM2, sub='saved')
        dialog = _open2(window, qapp)
        try:
            _settle(qapp, 8)
            _assert_buttons_clear_of_body(dialog)
            _assert_note_reaches_hfw(dialog)
        finally:
            _teardown(dialog)
