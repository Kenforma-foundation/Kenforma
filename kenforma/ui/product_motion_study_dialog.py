"""
kenforma.ui.product_motion_study_dialog
=======================================
Ctrl+K Motion Study… form on :class:`ClearDialogBase`.

Mate (driving distance / angle mates only, seeded from the first
``window.selection`` pick on one of its faces), From / To values in the
mate's unit, Duration (s) and Name. The real ``MotionStudy`` is built
against the live assembly on every edit, so OK is on exactly when the
line it writes lands. Time scrubs and Play animates the preview from
``MotionStudy.sample(t)``; both are off while an exploded view is
shown. Poses are display-only and restored when the form closes. The
note sits in a scroll area so OK / Cancel stay on screen while the
note keeps heightForWidth. OK is the only write (one undo step);
Cancel / Esc write nothing.

l39_667 (MotionManager-style timeline): Study lists New study plus the
studies already in the file. Reopening the form opens the study whose
mate the selection picks, else the newest one, and OK replaces that
line instead of adding a new study. Play / Pause resume from the Time
position, Loop wraps, Speed scales playback (display only, not
written), and Export frames writes one PNG per frame (or the API's
pose files without GL). Playback reads an injectable ``_clock`` and
caches sampled poses per slider step, so a loop does not re-solve.
"""

from __future__ import annotations

import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QPushButton,
    QSizePolicy, QSlider,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_motion_study import (
    EDITING, EXPLODE_ACTIVE, NEED_MATE, NEW_STUDY, NO_SOLVE, NOT_RUN_YET,
    PLAY_ONLY, SPEEDS, TITLE_MOTION_STUDY,
    apply_motion_study_to_window, build_study, current_assembly,
    driving_mates, explode_active, export_study, motion_study_disabled_reason,
    put_poses, ready_note, runtime_study, saved_studies, seed_mate_index,
    seed_study_index, show_frame, snap_time, play_time, snapshot_poses,
    study_duration, validate_motion_study, value_unit, viewport_grabber,
    window_unit,
)
from kenforma.ui.product_pipe_run import unit_label

OBJECT_NAME = 'MotionStudyDialog'
OK_TOOLTIP = 'Add the motion study to the assembly file (one undo step).'
OK_TOOLTIP_EDIT = (
    'Replace the motion study in the assembly file (one undo step).')
PLAY, PAUSE = '&Play', 'Pa&use'
EXPORT = 'E&xport frames\u2026'
EXPORT_TOOLTIP = ('Write one image per frame of the study to a folder '
                  '(pose files when the viewport cannot render).')
SLIDER_STEPS = 100
TICK_MS = 33
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 380


def _expanding(widget):
    widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return widget


class MotionStudyDialog(ClearDialogBase):
    """One ``asm.motion_study(...)`` line: add one, or edit a saved one."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._assembly = current_assembly(window)
        self._unit = window_unit(window)
        self._authored = snapshot_poses(self._assembly)
        self._previewed = False
        self._timer = None
        self._t0 = 0.0
        self._t_from = 0.0
        self._clock = time.monotonic
        self._choose_folder = self._ask_folder
        self._cache_key = None
        self._frames = {}
        self._study = None
        self._saved = saved_studies(current_source(window), self._assembly,
                                    self._unit)
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_MOTION_STUDY.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        # Study / Name share the first row (picking a saved study fills
        # Name); Duration / Speed share one, so the five rows fit 533 px
        # at 26 px / DPI 144 without a body scroll.
        self._study_combo = _expanding(ElidedComboBox())
        self._study_combo.setObjectName(OBJECT_NAME + 'Study')
        self._study_combo.setAccessibleName('Study')
        self._study_combo.addItem(NEW_STUDY, -1)
        for i, saved in enumerate(self._saved):
            self._study_combo.addItem(saved.name, i)
        self._name = QLineEdit()
        first = QHBoxLayout()
        first.setContentsMargins(0, 0, 0, 0)
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        first.addWidget(self._study_combo, 3)
        first.addWidget(name_label)
        first.addWidget(_expanding(self._name), 2)
        study_label = QLabel('Stud&y')
        study_label.setBuddy(self._study_combo)
        form.addRow(study_label, first)

        self._names = driving_mates(self._assembly)
        index = seed_mate_index(self._names, self._assembly,
                                getattr(window, 'selection', ()))
        self._mate_combo = _expanding(ElidedComboBox())
        self._mate_combo.setObjectName(OBJECT_NAME + 'Mate')
        self._mate_combo.setAccessibleName('Mate')
        for name in self._names:
            self._mate_combo.addItem(name, name)
        self._mate_combo.setCurrentIndex(index)
        mate_label = QLabel('&Mate')
        mate_label.setBuddy(self._mate_combo)
        form.addRow(mate_label, self._mate_combo)

        # From / To share a row, and Duration / Name share one, so the
        # form fits 533 px at 26 px / DPI 144 without a body scroll.
        self._start, self._end = QLineEdit('0'), QLineEdit()
        self._from_label, self._to_label = QLabel('&From'), QLabel('&To')
        self._unit_label = QLabel('')
        values = QHBoxLayout()
        values.setContentsMargins(0, 0, 0, 0)
        self._to_label.setBuddy(self._end)
        values.addWidget(_expanding(self._start), 1)
        values.addWidget(self._to_label)
        values.addWidget(_expanding(self._end), 1)
        values.addWidget(self._unit_label)
        self._from_label.setBuddy(self._start)
        form.addRow(self._from_label, values)

        self._duration = QLineEdit('2')
        self._name.setText(self._free_name())
        self._speed = QComboBox()
        self._speed.setObjectName(OBJECT_NAME + 'Speed')
        self._speed.setAccessibleName('Speed')
        for factor in SPEEDS:
            self._speed.addItem(f'{factor:g}\u00d7', factor)
        self._speed.setCurrentIndex(SPEEDS.index(1.0))
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        speed_label = QLabel('Sp&eed')
        speed_label.setBuddy(self._speed)
        row.addWidget(_expanding(self._duration), 1)
        row.addWidget(speed_label)
        row.addWidget(self._speed)
        duration_label = QLabel('&Duration (s)')
        duration_label.setBuddy(self._duration)
        form.addRow(duration_label, row)
        for edit, key in ((self._start, 'From'), (self._end, 'To'),
                          (self._duration, 'Duration'), (self._name, 'Name')):
            edit.setObjectName(OBJECT_NAME + key)
            edit.setAccessibleName(key)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setObjectName(OBJECT_NAME + 'Time')
        self._slider.setAccessibleName('Time')
        self._slider.setRange(0, SLIDER_STEPS)
        self._play = QPushButton(PLAY)
        self._play.setObjectName(OBJECT_NAME + 'Play')
        self._play.setAutoDefault(False)
        scrub = QHBoxLayout()
        scrub.setContentsMargins(0, 0, 0, 0)
        self._loop = QCheckBox('&Loop')
        self._loop.setObjectName(OBJECT_NAME + 'Loop')
        scrub.addWidget(_expanding(self._slider), 1)
        scrub.addWidget(self._play)
        scrub.addWidget(self._loop)
        time_label = QLabel('T&ime')
        time_label.setBuddy(self._slider)
        form.addRow(time_label, scrub)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_MOTION_STUDY.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        box = self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._export = box.addButton(
            EXPORT, QDialogButtonBox.ButtonRole.ActionRole)
        self._export.setObjectName(OBJECT_NAME + 'Export')
        self._export.setAutoDefault(False)
        self._export.setToolTip(EXPORT_TOOLTIP)
        self._export.clicked.connect(self.export_frames)
        self._speed.currentIndexChanged.connect(self._speed_changed)
        self._mate_combo.currentIndexChanged.connect(self._mate_changed)
        for edit in (self._start, self._end, self._duration, self._name):
            edit.textChanged.connect(self._refresh_validity)
        self._slider.valueChanged.connect(self._scrubbed)
        self._play.clicked.connect(self._toggle_play)
        self._study_combo.setCurrentIndex(seed_study_index(
            self._saved, self._assembly, getattr(window, 'selection', ())))
        self._load_study()
        self._study_combo.currentIndexChanged.connect(self._load_study)
        self._mate_changed()
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- state ---------------------------------------------------------------

    def chosen_mate(self) -> str:
        return str(self._mate_combo.currentData() or '')

    def saved(self):
        """The saved study being edited or played, else ``None``."""
        index = self._study_combo.currentData()
        if index is None or int(index) < 0:
            return None
        return self._saved[int(index)]

    def _free_name(self) -> str:
        taken = set(getattr(self._assembly, '_motion_studies', None) or {})
        taken.update(s.name for s in getattr(self, '_saved', ()))
        n = 1
        while f'Motion{n}' in taken:
            n += 1
        return f'Motion{n}'

    def _load_study(self, *_args) -> None:
        """Fill the fields from the picked study (New study keeps them)."""
        saved = self.saved()
        editable = saved is None or saved.spec is not None
        for widget in (self._mate_combo, self._start, self._end,
                       self._duration, self._name):
            widget.setEnabled(editable)
        widgets = (self._mate_combo, self._start, self._end, self._duration,
                   self._name)
        for widget in widgets:
            widget.blockSignals(True)
        try:
            if saved is None:
                if self._name.text() in {s.name for s in self._saved}:
                    self._name.setText(self._free_name())
            elif saved.spec is not None:
                spec = saved.spec
                at = self._mate_combo.findData(spec.mate)
                if at >= 0:
                    self._mate_combo.setCurrentIndex(at)
                self._start.setText(format(spec.start, '.6g'))
                self._end.setText(format(spec.end, '.6g'))
                self._duration.setText(format(spec.duration, '.6g'))
                self._name.setText(spec.name)
            else:
                self._name.setText(saved.name)
        finally:
            for widget in widgets:
                widget.blockSignals(False)
        self._apply_mode_chrome()
        self._mate_changed()

    def _mate_changed(self, *_args) -> None:
        unit = unit_label(value_unit(self._assembly, self.chosen_mate(),
                                     self._unit))
        self._unit_label.setText(unit)
        mate = next((m for m in getattr(self._assembly, 'mates', ())
                     if m.name == self.chosen_mate()), None)
        if mate is not None and not self._end.text():
            from kenforma.assembly import MateType
            now = (mate.angle_rad * 57.29577951308232
                   if mate.kind == MateType.ANGLE else None)
            if now is None:
                from kenforma.ui.product_pipe_run import si_per_unit
                now = mate.offset_si / si_per_unit(self._unit)
            self._start.setText(format(float(now) + 0.0, '.6g'))
        self._refresh_validity()

    def _apply_mode_chrome(self) -> None:
        """Window title and OK tooltip: add vs replace the saved study."""
        saved = self.saved()
        base = TITLE_MOTION_STUDY.rstrip('\u2026')
        if saved is None:
            self.setWindowTitle(base)
            tip = OK_TOOLTIP
        else:
            self.setWindowTitle(
                f'{base} \u2014 {EDITING.format(name=saved.name)}')
            tip = OK_TOOLTIP_EDIT
        ok = getattr(self, '_ok', None)
        if ok is not None:
            ok.setToolTip(tip)

    def _note_for_saved(self, note: str) -> str:
        saved = self.saved()
        if saved is None:
            return note
        heading = EDITING.format(name=saved.name)
        return f'{heading}\n{note}' if note else heading

    def _parsed(self):
        """``(spec, note, ok)``. ``ok`` means OK may write."""
        saved = self.saved()
        if saved is not None and saved.spec is None:
            return None, self._note_for_saved(
                PLAY_ONLY.format(name=saved.name)), False
        spec, error = validate_motion_study(
            name=self._name.text(), mate=self.chosen_mate(),
            start=self._start.text(), end=self._end.text(),
            duration=self._duration.text(), unit=self._unit,
            assembly=self._assembly,
            in_file=tuple(s.name for s in self._saved),
            editing=saved.name if saved is not None else '')
        if spec is None:
            return None, self._note_for_saved(error or NEED_MATE), False
        note = ready_note(spec, self._assembly, saved)
        if explode_active(self._assembly):
            note = f'{EXPLODE_ACTIVE}\n{note}'
        return spec, self._note_for_saved(note), True

    def current_study(self):
        """The study Time / Play / Export show, built once per edit."""
        saved = self.saved()
        if saved is not None and saved.spec is None:
            key = ('saved', saved.name)
        else:
            spec, _note, ok = self._parsed()
            key = ('spec', spec) if ok else None
        if key != self._cache_key:
            self._cache_key, self._frames, self._study = key, {}, None
            if key is not None and key[0] == 'saved':
                self._study = runtime_study(self._assembly, key[1])
            elif key is not None:
                try:
                    self._study = build_study(self._assembly, key[1])
                except ValueError:
                    self._study = None
        return self._study

    def can_preview(self) -> bool:
        if explode_active(self._assembly):
            return False
        return self.current_study() is not None

    def _refresh_validity(self, *_args) -> None:
        self._stop()
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            spec, note, ok = self._parsed()
            saved = self.saved()
            preview = self.can_preview()
            if (saved is not None and saved.spec is None
                    and self.current_study() is None):
                note = self._note_for_saved(
                    NOT_RUN_YET.format(name=saved.name))
            self.set_status(note or '', informational=bool(ok) or preview)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._slider.setEnabled(preview)
            self._play.setEnabled(preview)
            self._loop.setEnabled(preview)
            if getattr(self, '_export', None) is not None:
                self._export.setEnabled(preview)
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    # -- preview -------------------------------------------------------------

    def preview_at(self, t: float):
        """Show the study at ``t`` seconds. Refusal text when it cannot.

        Poses are cached per slider step: a loop or a re-scrub shows the
        cached frame instead of solving again.
        """
        if not self.can_preview():
            return None
        study = self.current_study()
        t = snap_time(float(t), study_duration(study), SLIDER_STEPS)
        poses = self._frames.get(t)
        try:
            if poses is None:
                poses = show_frame(self._window, self._assembly, study, t)
                self._frames[t] = poses
            else:
                put_poses(self._window, self._assembly, poses)
        except Exception:  # noqa: BLE001 - a Qt slot must not raise (QA2 F4)
            self.restore_poses()
            self.set_status(NO_SOLVE.format(at=format(t, '.3g'), unit='s'))
            return None
        self._previewed = True
        return poses

    def restore_poses(self) -> None:
        if self._previewed:
            put_poses(self._window, self._assembly, self._authored)
            self._previewed = False

    def _duration_s(self) -> float:
        study = self.current_study()
        return study_duration(study) if study is not None else 0.0

    def speed(self) -> float:
        return float(self._speed.currentData() or 1.0)

    def _speed_changed(self, *_args) -> None:
        """Keep the shown position when the rate changes mid-play."""
        if self._timer is not None:
            self._t_from = self._duration_s() * (
                self._slider.value() / SLIDER_STEPS)
            self._t0 = self._clock()

    def _scrubbed(self, value: int) -> None:
        if self._timer is None:
            self.preview_at(self._duration_s() * value / SLIDER_STEPS)

    def _toggle_play(self, *_args) -> None:
        if self._timer is not None:
            self._stop()
            return
        if not self.can_preview():
            return
        # Resume from the Time position; at the end, start over.
        at = self._slider.value()
        self._t_from = (0.0 if at >= SLIDER_STEPS
                        else self._duration_s() * at / SLIDER_STEPS)
        self._t0 = self._clock()
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._play.setText(PAUSE)
        self._timer.start()
        self.tick()

    def tick(self, elapsed: float | None = None) -> None:
        """Advance playback. ``elapsed`` is study time in seconds; by
        default ``_clock()`` since Play, times Speed, from the resume
        point."""
        duration = self._duration_s()
        if elapsed is None:
            elapsed = self._t_from + (self._clock() - self._t0) * self.speed()
        t, finished = play_time(elapsed, duration,
                                loop=self._loop.isChecked())
        self._slider.blockSignals(True)
        self._slider.setValue(round(SLIDER_STEPS * t / duration)
                              if duration else 0)
        self._slider.blockSignals(False)
        if self.preview_at(t) is None or finished:
            self._stop()

    # -- export --------------------------------------------------------------

    def _ask_folder(self) -> str:
        return QFileDialog.getExistingDirectory(self, 'Export frames')

    def export_frames(self, *_args):
        """Ask for a folder, then write the frames. ``(paths, note)``.

        Runs on the UI thread: ``MotionStudy.sample`` writes the live
        mates and instance transforms (restored afterwards) and the PNG
        grab paints the live viewport, so a worker thread would race
        paint. A wait cursor shows meanwhile.
        """
        self._stop()
        study = self.current_study() if self.can_preview() else None
        if study is None:
            return [], ''
        folder = self._choose_folder()
        if not folder:
            return [], ''
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.restore_poses()
            paths, note = export_study(self._window, self._assembly, study,
                                       folder,
                                       grab=viewport_grabber(self._window))
        finally:
            QApplication.restoreOverrideCursor()
        self.set_status(note, informational=bool(paths))
        return paths, note

    def _stop(self) -> None:
        timer, self._timer = getattr(self, '_timer', None), None
        if timer is not None:
            timer.stop()
            timer.deleteLater()
        play = getattr(self, '_play', None)
        if play is not None:
            play.setText(PLAY)

    def done(self, result) -> None:
        self._stop()
        self.restore_poses()
        super().done(result)

    def _keep_bottom_edge(self) -> None:
        """Grow upward while a typed value re-fits the note (OK stays put)."""
        bottom = getattr(self, '_anchored_bottom', None)
        if bottom is None or not self.isVisible():
            return
        frame = self.frameGeometry()
        dy = bottom - (frame.y() + frame.height())
        if dy:
            self.move(self.x(), self.y() + dy)
        self._keep_frame_on_screen()

    # -- fit -----------------------------------------------------------------

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_motion_frame', False):
            return
        self._keeping_motion_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_motion_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_motion_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_motion_frame = True
        try:
            available = screen.availableGeometry()
            frame = self.frameGeometry()
            chrome_w = max(0, int(frame.width()) - int(self.width()))
            chrome_h = max(0, int(frame.height()) - int(self.height()))
            max_w = max(1, int(available.width()) - chrome_w)
            max_h = max(1, int(available.height()) - chrome_h)
            new_w = min(int(self.width()), max_w)
            new_h = min(max(int(self.height()),
                            int(self.minimumSizeHint().height())), max_h)
            if new_h < int(self.minimumHeight() or 0):
                self.setMinimumHeight(new_h)
            if new_w < int(self.minimumWidth() or 0):
                self.setMinimumWidth(new_w)
            if (new_w, new_h) != (int(self.width()), int(self.height())):
                root = self.layout()
                if root is not None:
                    root.setSizeConstraint(
                        QLayout.SizeConstraint.SetNoConstraint)
                self.resize(new_w, new_h)
                self._cap_note_scroll_to_screen()
            body = getattr(self, '_body_scroll', None)
            if body is not None:
                mx = int(body.maximumHeight())
                if int(body.minimumHeight()) > mx:
                    body.setMinimumHeight(max(0, mx))
            frame = self.frameGeometry()
            dx = dy = 0
            avail_right = available.x() + available.width()
            avail_bottom = available.y() + available.height()
            if frame.x() + frame.width() > avail_right:
                dx = avail_right - (frame.x() + frame.width())
            if frame.x() + dx < available.x():
                dx = available.x() - frame.x()
            if frame.y() + frame.height() > avail_bottom:
                dy = avail_bottom - (frame.y() + frame.height())
            if frame.y() + dy < available.y():
                dy = available.y() - frame.y()
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
        finally:
            self._clamping_motion_frame = False

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        body = getattr(self, '_body_scroll', None)
        if body is not None:
            mx = int(body.maximumHeight())
            if int(body.minimumHeight()) > mx:
                body.setMinimumHeight(max(0, mx))

    def _cap_note_scroll_to_screen(self) -> None:
        """Shrink the note scroller, never the label, so OK/Cancel stay on screen."""
        if getattr(self, '_capping_note_scroll', False):
            return
        scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        if scroll is None or note is None or not self.isVisible():
            return
        self._capping_note_scroll = True
        try:
            note.setMaximumHeight(16777215)
            needed = 0
            if note.text():
                needed = int(self.note_needed_height() or 0)
                if needed:
                    note.setMinimumHeight(max(int(note.minimumHeight()), needed))
            _max_w, max_h = self._available_client_size()
            buttons = self._button_box()
            root = self.layout()
            pad_h = 0
            if root is not None:
                margins = root.contentsMargins()
                pad_h = (int(margins.top()) + int(margins.bottom())
                         + int(root.spacing()))
            btn_h = 0
            if buttons is not None:
                btn_h = int(buttons.sizeHint().height())
                pad_h += int(root.spacing()) if root is not None else 8
            form_h = 0
            if root is not None:
                for i in range(root.count()):
                    item = root.itemAt(i)
                    widget = item.widget() if item is not None else None
                    layout = item.layout() if item is not None else None
                    if widget is scroll or widget is buttons:
                        continue
                    if widget is not None:
                        form_h += int(widget.sizeHint().height())
                    elif layout is not None:
                        form_h += int(layout.sizeHint().height())
            leftover = max(1, int(max_h) - form_h - btn_h - pad_h)
            if needed > leftover:
                scroll.setMinimumHeight(leftover)
                scroll.setMaximumHeight(leftover)
            elif needed:
                scroll.setMinimumHeight(needed)
                scroll.setMaximumHeight(16777215)
            else:
                scroll.setMinimumHeight(0)
                scroll.setMaximumHeight(0)
        finally:
            self._capping_note_scroll = False


    # -- commit --------------------------------------------------------------

    def _selection(self):
        spec, _note, ok = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok = self._parsed()
            return Refusal(note or NEED_MATE)
        self._stop()
        self.restore_poses()
        saved = self.saved()
        if saved is not None and saved.spec == selection:
            return selection  # nothing changed: close, write nothing
        return apply_motion_study_to_window(self._window, selection,
                                            replace=saved)


def open_motion_study_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = motion_study_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = MotionStudyDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'MotionStudyDialog', 'open_motion_study_dialog')
