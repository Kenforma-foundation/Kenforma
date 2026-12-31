"""
kenforma.ui._mw_analysis_docks
==============================
Right-hand analysis, inspector, sketch-relations, explode, and
configurations dock mixin for :class:`KenformaMainWindow`.

Extracted from :mod:`kenforma.ui.mainwindow` to keep the primary window
module well below the repository file-size ceiling with zero behavioral
change.
"""

from __future__ import annotations

try:
    from PyQt6.QtWidgets import QDockWidget, QMessageBox
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QAction
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6 PyQt6-QScintilla")

from kenforma.ui.primary_chrome import (
    CHORD_INTERFERENCE,
    CHORD_MATE_DISTANCE,
    CHORD_PMI,
)

#: Sentinel so the first findings callback (including ``None``) refreshes.
_FINDINGS_UNSET = object()


class _AnalysisDocksMixin:
    """Analysis, inspector, and sketch-relations docks for KenformaMainWindow."""

    def _remember_hour_path_visibility(self, visible: bool) -> None:
        from kenforma.ui.hour_path import VISIBLE_KEY
        self._settings().setValue(VISIBLE_KEY, bool(visible))

    def _setup_interference_dock(self):
        """Create the Interference dock, tabbed with Named faces.

        Same right-hand dock area as the face inspector and the Feature
        DAG: an assembly finding belongs next to the other chrome that
        describes what is on screen, not in a second column. Hidden
        behind the Named faces tab by default; View ▸ Interference
        raises it. A run that finds pairs raises it too.
        """
        from kenforma.ui.interference_panel import InterferencePanel
        from kenforma.ui.clearance_panel import ClearancePanel, build_analysis_host
        from kenforma.ui.clearance_check import ClearanceChecker

        self._interference_panel = InterferencePanel(self)
        self._interference_panel.pair_selected.connect(
            self._on_clash_pair_selected)
        from kenforma.ui.interference_check import InterferenceChecker
        self._interference_checker = InterferenceChecker(
            self._interference_panel, parent=self)
        self._interference_checker.report_ready.connect(
            self._on_interference_report)
        self._interference_checker.job_finished.connect(
            lambda delivery: self._release_occ_job('interference', delivery))

        self._clearance_panel = ClearancePanel(self)
        self._clearance_panel.pair_selected.connect(
            self._on_clearance_pair_selected)
        self._clearance_checker = ClearanceChecker(
            self._clearance_panel, parent=self)
        self._clearance_checker.report_ready.connect(
            self._on_clearance_report)
        self._clearance_checker.job_finished.connect(
            lambda delivery: self._release_occ_job('clearance', delivery))

        host, mode, _stack = build_analysis_host(
            self._interference_panel, self._clearance_panel, parent=self)
        self._analysis_mode = mode
        mode.currentIndexChanged.connect(self._on_analysis_mode_changed)

        from kenforma.ui.clearance import DOCK_TITLE, OccWorkGate

        self._occ_work = OccWorkGate(on_error=self._on_occ_work_error)
        self._occ_jobs = {}
        self._clearance_from_pair_click = False

        dock = QDockWidget(DOCK_TITLE, self)
        dock.setObjectName('interferenceDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(host)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._interference_dock = dock

        visible = self._settings().value('interferenceVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._interference_action = dock.toggleViewAction()
        self._interference_action.setText('&Interference')
        self._interference_action.setShortcut(CHORD_INTERFERENCE)
        self._interference_action.toggled.connect(
            self._remember_interference_visibility)

    def _remember_interference_visibility(self, visible: bool) -> None:
        self._settings().setValue('interferenceVisible', bool(visible))

    def _setup_draft_analysis_dock(self):
        """Create the Draft analysis dock. Hidden until View ▸ Draft Analysis.

        Session-only: the overlay is not written to the part file and
        the dock visibility is not stored in QSettings. Unchecking
        (or closing the dock) restores ``compiler.draft_overlay`` to
        None.
        """
        from kenforma.ui.draft_analysis_panel import (
            ACTION_TOOLTIP, DraftAnalysisPanel,
        )

        self._draft_analysis_panel = DraftAnalysisPanel(self)
        self._draft_analysis_panel.settings_changed.connect(
            self._refresh_draft_analysis)
        self._draft_analysis_panel.pick_requested.connect(
            self._start_draft_analysis_pick)
        self._draft_analysis_panel.pick_cancelled.connect(
            self._cancel_draft_analysis_pick)

        dock = QDockWidget('Draft analysis', self)
        dock.setObjectName('draftAnalysisDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._draft_analysis_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        dock.setVisible(False)
        self._draft_analysis_dock = dock

        action = QAction('&Draft Analysis', self)
        action.setCheckable(True)
        action.setChecked(False)
        action.setToolTip(ACTION_TOOLTIP)
        action.toggled.connect(self._toggle_draft_analysis)
        self._draft_analysis_action = action
        dock.visibilityChanged.connect(
            self._on_draft_analysis_dock_visibility)

    def _toggle_draft_analysis(self, on: bool) -> None:
        dock = getattr(self, '_draft_analysis_dock', None)
        if dock is None:
            return
        if on:
            dock.show()
            dock.raise_()
            self._refresh_draft_analysis()
            return
        self._clear_draft_analysis()
        if dock.isVisible():
            dock.hide()

    def _on_draft_analysis_dock_visibility(self, visible: bool) -> None:
        """Tab switch emits ``visibilityChanged(False)``; the dock is
        off only when it is hidden (``_dock_is_open``)."""
        del visible
        dock = getattr(self, '_draft_analysis_dock', None)
        on = self._dock_is_open(dock)
        action = getattr(self, '_draft_analysis_action', None)
        if action is not None and action.isChecked() != on:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        if on:
            self._refresh_draft_analysis()
        else:
            self._clear_draft_analysis()

    def _start_draft_analysis_pick(self) -> None:
        """Arm pick mode, or cancel it on a second press."""
        from kenforma.ui.draft_analysis_panel import PICK_PROMPT

        if getattr(self, '_draft_analysis_picking', False):
            self._cancel_draft_analysis_pick()
            return
        self._draft_analysis_picking = True
        self._statusbar.show_message(PICK_PROMPT)

    def _cancel_draft_analysis_pick(self) -> bool:
        """Leave pick mode. True when a pick was armed."""
        from kenforma.ui.draft_analysis_panel import PICK_CANCELLED

        if not getattr(self, '_draft_analysis_picking', False):
            return False
        self._draft_analysis_picking = False
        self._statusbar.show_message(PICK_CANCELLED)
        return True

    def _on_draft_analysis_pick(self, payload) -> None:
        """A viewport click while draft-analysis pick is armed.

        PyQt6 aborts on an uncaught exception in a slot, so every
        refusal stays inside this method. An invalid pick keeps the
        previous overlay and stays in pick mode.
        """
        from kenforma.geometry.registry import FaceNotActiveError
        from kenforma.ui.draft_analysis_panel import (
            NEED_PART, PULL_FROM_FACE_MSG, log_refusal,
        )
        from kenforma.ui.picking import Refusal, as_face_pick

        try:
            pick = as_face_pick(payload)
            if isinstance(pick, Refusal):
                log_refusal(pick)
                self._statusbar.show_error(str(pick))
                return
            part = getattr(self, '_last_part', None)
            panel = getattr(self, '_draft_analysis_panel', None)
            if part is None or panel is None:
                log_refusal(NEED_PART)
                self._statusbar.show_error(NEED_PART)
                return
            try:
                panel.apply_picked_face(part, pick.face_identifier)
            except (TypeError, ValueError, FaceNotActiveError) as exc:
                log_refusal(exc)
                self._statusbar.show_error(str(exc))
                return
            self._draft_analysis_picking = False
            self._refresh_draft_analysis()
            self._statusbar.show_message(
                PULL_FROM_FACE_MSG.format(identifier=pick.face_identifier))
        except (TypeError, ValueError, FaceNotActiveError) as exc:
            log_refusal(exc)
            self._statusbar.show_error(str(exc))

    def _refresh_draft_analysis(self) -> None:
        """Re-run analysis and arm the overlay when the toggle is on.

        ``Part.draft_analysis`` raises ``TypeError`` / ``ValueError``
        on bad input. This slot must not let those escape — PyQt6
        aborts the process. Fail closed: show the error and clear
        the overlay. A picked face is re-read so a rebuild cannot
        freeze the pull vector.
        """
        from kenforma.analysis.clearance import AnalysisUnavailableError
        from kenforma.geometry.registry import FaceNotActiveError
        from kenforma.ui.draft_analysis_panel import log_refusal

        action = getattr(self, '_draft_analysis_action', None)
        if action is None or not action.isChecked():
            return
        panel = getattr(self, '_draft_analysis_panel', None)
        if panel is None:
            return
        part = getattr(self, '_last_part', None)
        if part is None:
            self._disarm_draft_overlay()
            return
        try:
            panel.sync_pull_from_part(part)
            analyze = getattr(panel, 'analyze', None)
            if callable(analyze):
                report = analyze(part)
            else:
                report = part.draft_analysis(pull=panel.pull, angle=panel.angle)
            panel.set_report(report)
            self._viewport.set_draft_overlay(report)
        except (TypeError, ValueError, FaceNotActiveError,
                AnalysisUnavailableError) as exc:
            log_refusal(exc)
            self._statusbar.show_error(str(exc))
            self._disarm_draft_overlay()

    def _disarm_draft_overlay(self) -> None:
        """Clear the legend and the compiler overlay. Pick stays as-is."""
        panel = getattr(self, '_draft_analysis_panel', None)
        if panel is not None:
            panel.clear()
        self._viewport.set_draft_overlay(None)

    def _clear_draft_analysis(self) -> None:
        """Disarm the overlay and empty the legend. Fail-closed."""
        self._draft_analysis_picking = False
        self._disarm_draft_overlay()

    def _setup_configuration_dock(self):
        """Create the Configuration manager dock, tabbed with Named faces.

        Same right-hand dock area as Interference and the face
        inspector: the live ``configuration_table`` belongs next to
        the other chrome that describes what is on screen. Hidden
        by default; View ▸ Configurations shows and raises it.
        """
        from kenforma.ui.configuration_panel import ConfigurationPanel

        self._configuration_panel = ConfigurationPanel(self)
        editor = getattr(self, '_editor', None)
        if editor is not None:
            self._configuration_panel.bind_source(editor.text)
        self._configuration_panel.bind_apply(
            self._apply_configuration_source)
        self._configuration_panel.activated.connect(
            self._on_configuration_changed)
        self._configuration_panel.added.connect(
            self._on_configuration_added)
        self._configuration_panel.status_message.connect(
            self._statusbar.show_message)

        dock = QDockWidget('Configurations', self)
        dock.setObjectName('configurationDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._configuration_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._configuration_dock = dock

        visible = self._settings().value('configurationsVisible', False)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        # Checkable show-and-raise: View ▸ Configurations raises the
        # dock when it is not the front tab, and hides it only when
        # it already is.
        self._configuration_action = QAction('&Configurations', self)
        self._configuration_action.setCheckable(True)
        self._configuration_action.setChecked(bool(visible))
        self._configuration_action.triggered.connect(
            self._show_configurations_dock)
        dock.visibilityChanged.connect(
            self._on_configuration_dock_visibility)

    def _remember_configuration_visibility(self, visible: bool) -> None:
        self._settings().setValue('configurationsVisible', bool(visible))

    def _configuration_tab_is_front(self) -> bool:
        """True when Configurations is the current tab (or the only pane)."""
        from PyQt6.QtWidgets import QTabBar
        dock = getattr(self, '_configuration_dock', None)
        if dock is None or dock.isHidden():
            return False
        title = dock.windowTitle()
        for bar in self.findChildren(QTabBar):
            for i in range(bar.count()):
                if bar.tabText(i) == title:
                    return bar.currentIndex() == i
        return bool(dock.isVisible())

    def _show_configurations_dock(self, checked=None) -> None:
        """View ▸ Configurations: raise if not front; hide only if front."""
        dock = getattr(self, '_configuration_dock', None)
        if dock is None:
            return
        if checked is False and self._configuration_tab_is_front():
            dock.hide()
            self._remember_configuration_visibility(False)
            return
        dock.show()
        dock.raise_()
        action = getattr(self, '_configuration_action', None)
        if action is not None and not action.isChecked():
            action.blockSignals(True)
            action.setChecked(True)
            action.blockSignals(False)
        self._remember_configuration_visibility(True)

    def _on_configuration_dock_visibility(self, visible: bool) -> None:
        action = getattr(self, '_configuration_action', None)
        if action is not None and action.isChecked() != bool(visible):
            action.blockSignals(True)
            action.setChecked(bool(visible))
            action.blockSignals(False)
        self._remember_configuration_visibility(bool(visible))

    def _apply_configuration_source(self, edit) -> bool:
        """Evaluate the proposed source, then one editor undo, then run."""
        before = self._editor.text()
        after = getattr(edit, 'text', None)
        if not isinstance(after, str):
            return False
        if after == before:
            return True

        def _refuse(shown: str) -> bool:
            panel = getattr(self, '_configuration_panel', None)
            if panel is not None:
                show = getattr(panel, '_show_caption', None)
                if callable(show):
                    show(shown)
            return False

        from kenforma.ui.runner import run_editor_buffer
        file_path = getattr(self, '_file_path', None)
        result = run_editor_buffer(
            after,
            file_path=None if file_path is None else str(file_path),
            should_cancel=self._make_cancel_callback(),
            _warm_document_id=getattr(self, '_warm_document_id', None),
        )
        if not result.success:
            errors = list(result.errors or ())
            return _refuse(errors[0] if errors else (
                'The configuration change did not run.'))
        label = getattr(edit, 'summary', '') or 'Configuration'
        if not self._replace_feature_source(after, label=label):
            shown = getattr(self, '_last_source_replace_error', None) or (
                'Could not write the configuration into the file.')
            return _refuse(shown)
        self._dirty = True
        self._update_title()
        self._run_now_after_edit()
        rebuilt = getattr(self, '_mate_result', None)
        if rebuilt is not None and not getattr(rebuilt, 'success', False):
            errors = list(getattr(rebuilt, 'errors', None) or ())
            return _refuse(errors[0] if errors else (
                'The configuration change did not run.'))
        return True

    def _on_configuration_changed(self, name: str) -> None:
        """A dock switch. Status is the panel's ``status_message``.

        A source apply already ran; only an in-memory fallback
        (no editor write) still needs a viewport rebuild.
        """
        panel = getattr(self, '_configuration_panel', None)
        if panel is not None:
            select = getattr(panel, 'select_row', None)
            if callable(select):
                select(name)
        if panel is not None and getattr(panel, 'uses_source_apply', False):
            return
        self._refresh_configuration_viewport()

    def _on_configuration_added(self, name: str) -> None:
        """Add… copied the active row. Select the new name."""
        panel = getattr(self, '_configuration_panel', None)
        if panel is not None:
            select = getattr(panel, 'select_row', None)
            if callable(select):
                select(name)
        self._refresh_undo_redo_actions()

    def _refresh_configuration_viewport(self) -> None:
        """Re-upload after a configuration switch. Camera stays put."""
        panel = getattr(self, '_configuration_panel', None)
        target = getattr(panel, 'target', None) if panel is not None else None
        assembly = getattr(self._viewport, '_assembly', None)
        if assembly is not None:
            self._reload_program_part(target)
        elif target is not None:
            self._last_part = target
            self._reload_program_part(target)
        self._reload_named_faces(getattr(self, '_last_part', None))
        self._reload_feature_dag(getattr(self, '_last_part', None))
        self._refresh_undo_redo_actions()

    def _update_configurations(self, result) -> None:
        """Fill or keep the Configuration dock from a RunResult.

        A failed run greys the last good list instead of clearing it.
        """
        panel = getattr(self, '_configuration_panel', None)
        if panel is None:
            return
        if not getattr(result, 'success', False):
            mark = getattr(panel, 'mark_last_good', None)
            if callable(mark):
                mark()
            else:
                panel.clear()
            return
        assembly = getattr(result, 'assembly', None)
        part = getattr(result, 'part', None)
        if assembly is not None:
            panel.load(assembly)
        elif part is not None:
            panel.load(part)
        else:
            panel.clear()

    def _reload_configurations(self, target=None) -> None:
        """Re-list after undo / redo, or from the run on screen."""
        panel = getattr(self, '_configuration_panel', None)
        if panel is None:
            return
        if target is None:
            viewport = getattr(self, '_viewport', None)
            target = (
                getattr(viewport, '_assembly', None)
                if viewport is not None else None)
            if target is None:
                target = getattr(self, '_last_part', None)
        if target is None:
            panel.clear()
        else:
            panel.load(target)

    def _setup_explode_dock(self):
        """Create the Exploded Views dock, tabbed with Named faces.

        Same right-hand dock area as Configurations: the live
        ``assembly.explode_views`` list belongs next to the other
        chrome that describes what is on screen. Hidden by default;
        View ▸ Exploded Views shows and raises it. Apply / clear /
        animate do not write the source. Auto Explode… inserts
        ``auto_explode`` after the last explode_view / mate line.
        """
        from kenforma.ui.explode_panel import ExplodePanel, PART_ONLY_TOOLTIP

        self._explode_panel = ExplodePanel(self)
        editor = getattr(self, '_editor', None)
        if editor is not None:
            self._explode_panel.bind_source(editor.text)
        self._explode_panel.bind_apply(self._apply_explode_source)
        self._explode_panel.bind_chrome(self._chrome_undo_stack())
        self._explode_panel.status_message.connect(
            self._statusbar.show_message)
        self._explode_panel.applied.connect(
            lambda _name: self._refresh_undo_redo_actions())
        self._explode_panel.cleared.connect(
            self._refresh_undo_redo_actions)

        dock = QDockWidget('Exploded Views', self)
        dock.setObjectName('explodeDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._explode_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._explode_dock = dock

        visible = self._settings().value('explodedViewsVisible', False)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._explode_action = QAction('&Exploded Views', self)
        self._explode_action.setCheckable(True)
        self._explode_action.setChecked(bool(visible))
        self._explode_action.triggered.connect(self._show_explode_dock)
        dock.visibilityChanged.connect(self._on_explode_dock_visibility)
        self._explode_part_only_tooltip = PART_ONLY_TOOLTIP

    def _explode_tab_is_front(self) -> bool:
        """True when Exploded Views is the current tab (or the only pane)."""
        from PyQt6.QtWidgets import QTabBar
        dock = getattr(self, '_explode_dock', None)
        if dock is None or dock.isHidden():
            return False
        title = dock.windowTitle()
        for bar in self.findChildren(QTabBar):
            for i in range(bar.count()):
                if bar.tabText(i) == title:
                    return bar.currentIndex() == i
        return bool(dock.isVisible())

    def _show_explode_dock(self, checked=None) -> None:
        """View ▸ Exploded Views: raise if not front; hide only if front."""
        dock = getattr(self, '_explode_dock', None)
        if dock is None:
            return
        if checked is False and self._explode_tab_is_front():
            dock.hide()
            self._remember_explode_visibility(False)
            return
        dock.show()
        dock.raise_()
        action = getattr(self, '_explode_action', None)
        if action is not None and not action.isChecked():
            action.blockSignals(True)
            action.setChecked(True)
            action.blockSignals(False)
        self._remember_explode_visibility(True)

    def _on_explode_dock_visibility(self, visible: bool) -> None:
        action = getattr(self, '_explode_action', None)
        if action is not None and action.isChecked() != bool(visible):
            action.blockSignals(True)
            action.setChecked(bool(visible))
            action.blockSignals(False)
        self._remember_explode_visibility(bool(visible))

    def _remember_explode_visibility(self, visible: bool) -> None:
        self._settings().setValue('explodedViewsVisible', bool(visible))

    def _set_explode_dock_enabled(self, enabled: bool, *, tooltip: str) -> None:
        dock = getattr(self, '_explode_dock', None)
        if dock is None:
            return
        dock.setEnabled(bool(enabled))
        dock.setToolTip('' if enabled else tooltip)
        action = getattr(self, '_explode_action', None)
        if action is not None:
            action.setToolTip('' if enabled else tooltip)

    def _apply_explode_source(self, edit) -> bool:
        """Write Auto Explode… into the buffer. Chrome owns the undo step."""
        editor = getattr(self, '_editor', None)
        after = getattr(edit, 'text', None)
        if editor is None or not isinstance(after, str):
            return False
        before = editor.text()
        if after == before:
            return True
        from kenforma.ui.hole_emit import replacement_span
        span = replacement_span(before, after)
        if span is None:
            return True
        writer = getattr(editor, 'replace_spans', None)
        if not callable(writer):
            return False
        label = getattr(edit, 'summary', '') or 'Auto explode'
        message = writer([span], label=label)
        if message:
            self._last_source_replace_error = message
            self._statusbar.show_error(message)
            panel = getattr(self, '_explode_panel', None)
            show = getattr(panel, '_show_caption', None) if panel else None
            if callable(show):
                show(message)
            return False
        self._last_source_replace_error = None
        self._dirty = True
        self._update_title()
        self._refresh_undo_redo_actions()
        return True

    def _update_explode_views(self, result) -> None:
        """Fill or disable the Exploded Views dock from a RunResult."""
        panel = getattr(self, '_explode_panel', None)
        if panel is None:
            return
        from kenforma.ui.explode_panel import PART_ONLY_TOOLTIP
        if not getattr(result, 'success', False):
            return
        assembly = getattr(result, 'assembly', None)
        part = getattr(result, 'part', None)
        if assembly is not None:
            self._set_explode_dock_enabled(True, tooltip='')
            panel.load(assembly)
            return
        if part is not None:
            self._set_explode_dock_enabled(False, tooltip=PART_ONLY_TOOLTIP)
            panel.load_part(part)
            return
        self._set_explode_dock_enabled(True, tooltip='')
        panel.clear()

    def _reload_explode_views(self, target=None) -> None:
        """Re-list after undo / redo, or from the run on screen."""
        panel = getattr(self, '_explode_panel', None)
        if panel is None:
            return
        from kenforma.ui.explode_panel import PART_ONLY_TOOLTIP
        if target is None:
            viewport = getattr(self, '_viewport', None)
            target = (
                getattr(viewport, '_assembly', None)
                if viewport is not None else None)
            if target is None:
                target = getattr(self, '_last_part', None)
        if target is None:
            self._set_explode_dock_enabled(True, tooltip='')
            panel.clear()
            return
        if getattr(target, 'instances', None) is not None:
            self._set_explode_dock_enabled(True, tooltip='')
            panel.load(target)
            return
        self._set_explode_dock_enabled(False, tooltip=PART_ONLY_TOOLTIP)
        panel.load_part(target)

    def _setup_pmi_dock(self):
        """Create the PMI dock, tabbed with Named faces.

        First D7 product-UI slice: the same ``Part.tolerances`` table
        STEP 4e writes and ``Drawing.declared_tolerances`` already
        reads (#580), listed next to the other chrome that describes
        what is on screen. Hidden behind the Named faces tab by
        default; View ▸ PMI raises it. The 3D overlay is
        View ▸ Presentation PMI — this dock is still the inspector.
        """
        from kenforma.ui.pmi_panel import PmiPanel

        self._pmi_panel = PmiPanel(self)
        self._pmi_panel.status_message.connect(
            self._statusbar.show_message)
        self._pmi_panel.insert_requested.connect(self._insert_pmi_snippet)
        self._pmi_panel.selection_changed.connect(
            self._highlight_selected_row)

        dock = QDockWidget('PMI', self)
        dock.setObjectName('pmiDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._pmi_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._pmi_dock = dock
        self._pmi_session_hidden = False

        visible = self._settings().value('pmiVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._pmi_action = dock.toggleViewAction()
        self._pmi_action.setText('&PMI')
        self._pmi_action.setShortcut(CHORD_PMI)
        self._pmi_action.toggled.connect(self._remember_pmi_visibility)

    def _remember_pmi_visibility(self, visible: bool) -> None:
        if getattr(self, '_pmi_session_hidden', False):
            return
        self._settings().setValue('pmiVisible', bool(visible))

    def set_pmi_session_hidden(self, hidden: bool) -> None:
        """Sketch-entry hide of View ▸ PMI (Ctrl+Shift+T). Does not write pmiVisible."""
        self._pmi_session_hidden = bool(hidden)
        dock = getattr(self, '_pmi_dock', None)
        if dock is None:
            return
        action = getattr(self, '_pmi_action', None)
        if action is not None:
            action.blockSignals(True)
        try:
            if hidden:
                dock.setVisible(False)
            else:
                stored = self._settings().value('pmiVisible', True)
                if isinstance(stored, str):
                    stored = stored.lower() not in ('false', '0', '')
                dock.setVisible(bool(stored))
        finally:
            if action is not None:
                action.blockSignals(False)

    def _insert_pmi_snippet(self, snippet: str) -> None:
        """Put a FeatureControlFrame.of call where the cursor is."""
        if not snippet:
            return
        self._editor.insert(snippet)
        self._editor.setFocus()
        self._statusbar.show_message(f'Inserted PMI snippet: {snippet}')

    def _update_pmi(self, result) -> None:
        """Refresh the PMI inspector from a RunResult.

        A ``.kendraw`` prefers the drawing — that consume already
        joins ``Part.tolerances`` to the sheet frames. A part run
        lists the declarations as coverage ``part``. A failed run
        or an assembly with neither a part nor a drawing clears.
        """
        panel = getattr(self, '_pmi_panel', None)
        if panel is None:
            return
        if not getattr(result, 'success', False):
            panel.clear()
            return
        drawing = getattr(result, 'drawing', None)
        part = getattr(result, 'part', None)
        if drawing is None and part is None:
            panel.clear()
            return
        panel.load(part=part, drawing=drawing)

    def _setup_axis_triad_action(self):
        """View ▸ Show Axis Triad. On by default, remembered in QSettings.

        No keyboard chord. The triad is the corner widget, not a
        world-origin marker.
        """
        from kenforma.ui.axis_triad import (
            AXIS_TRIAD_MENU_LABEL, AXIS_TRIAD_VISIBLE_KEY, coerce_visible,
        )

        action = QAction(AXIS_TRIAD_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip(
            'Show the red, green, and blue X Y Z triad beside the '
            'ViewCube. World up is +Y.')
        visible = coerce_visible(
            self._settings().value(AXIS_TRIAD_VISIBLE_KEY, True),
            default=True,
        )
        # Checked before the slot is connected, so opening the window
        # does not write QSettings. Only the toggle persists.
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_axis_triad)
        self._axis_triad_action = action
        setter = getattr(self._viewport, 'set_axis_triad_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _remember_axis_triad_visibility(self, visible: bool) -> None:
        from kenforma.ui.axis_triad import AXIS_TRIAD_VISIBLE_KEY

        settings = self._settings()
        settings.setValue(AXIS_TRIAD_VISIBLE_KEY, bool(visible))
        settings.sync()

    def _toggle_axis_triad(self, visible: bool) -> None:
        self._remember_axis_triad_visibility(bool(visible))
        setter = getattr(self._viewport, 'set_axis_triad_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _setup_sketch_dimensions_action(self):
        """View ▸ Sketch Dimensions. Off by default; sitting still shows them."""
        from kenforma.ui.sketch_dimension import (
            SKETCH_DIMENSIONS_MENU_LABEL, SKETCH_DIMENSIONS_MENU_TOOLTIP,
            SKETCH_DIMENSIONS_VISIBLE_KEY,
        )
        from kenforma.ui.sketch_relations import coerce_visible

        action = QAction(SKETCH_DIMENSIONS_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip(SKETCH_DIMENSIONS_MENU_TOOLTIP)
        visible = coerce_visible(
            self._settings().value(SKETCH_DIMENSIONS_VISIBLE_KEY, False),
            default=False,
        )
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_sketch_dimensions)
        self._sketch_dimensions_action = action
        setter = getattr(self._viewport, 'set_sketch_dimensions_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _remember_sketch_dimensions_visibility(self, visible: bool) -> None:
        from kenforma.ui.sketch_dimension import SKETCH_DIMENSIONS_VISIBLE_KEY

        settings = self._settings()
        settings.setValue(SKETCH_DIMENSIONS_VISIBLE_KEY, bool(visible))
        settings.sync()

    def _toggle_sketch_dimensions(self, visible: bool) -> None:
        self._remember_sketch_dimensions_visibility(bool(visible))
        setter = getattr(self._viewport, 'set_sketch_dimensions_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _setup_sketches_visibility_actions(self) -> None:
        """View ▸ Sketches. One checkable Show / Hide All (#3416 item 2)."""
        from kenforma.ui.sketch_normal_to import SKETCHES_MENU_LABEL

        action = QAction(SKETCHES_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip('Show unconsumed sketches in the viewport')
        action.setChecked(True)
        action.toggled.connect(self._toggle_sketches_visible)
        self._sketches_visible_action = action
        self._sketches_show_all_action = action
        self._sketches_hide_all_action = action

    def _toggle_sketches_visible(self, visible: bool) -> None:
        from kenforma.ui.sketch_normal_to import set_all_sketch_visibility

        set_all_sketch_visibility(self, bool(visible))

    def _show_all_sketches(self) -> None:
        from kenforma.ui.sketch_normal_to import set_all_sketch_visibility

        set_all_sketch_visibility(self, True)
        self._sync_sketches_visible_action()

    def _hide_all_sketches(self) -> None:
        from kenforma.ui.sketch_normal_to import set_all_sketch_visibility

        set_all_sketch_visibility(self, False)
        self._sync_sketches_visible_action()

    def _sync_sketches_visible_action(self) -> None:
        from kenforma.ui.sketch_normal_to import unconsumed_sketches_visible

        action = getattr(self, '_sketches_visible_action', None)
        if action is None:
            return
        shown = unconsumed_sketches_visible(self)
        action.blockSignals(True)
        action.setChecked(bool(shown))
        action.blockSignals(False)

    def _setup_sketch_relations_action(self):
        """View ▸ Sketch Relations. On by default, remembered in QSettings."""
        from kenforma.ui.sketch_relations import (
            SKETCH_RELATIONS_MENU_LABEL, SKETCH_RELATIONS_VISIBLE_KEY,
            coerce_visible,
        )

        action = QAction(SKETCH_RELATIONS_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip(
            'Show relation glyphs on the sketch you are editing')
        visible = coerce_visible(
            self._settings().value(SKETCH_RELATIONS_VISIBLE_KEY, True),
            default=True,
        )
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_sketch_relations)
        self._sketch_relations_action = action
        setter = getattr(self._viewport, 'set_sketch_relations_visible', None)
        if callable(setter):
            setter(bool(visible))
        signal = getattr(self._viewport, 'sketchRelationSelected', None)
        if signal is not None:
            try:
                signal.connect(self._on_sketch_relation_selected)
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _remember_sketch_relations_visibility(self, visible: bool) -> None:
        from kenforma.ui.sketch_relations import SKETCH_RELATIONS_VISIBLE_KEY

        settings = self._settings()
        settings.setValue(SKETCH_RELATIONS_VISIBLE_KEY, bool(visible))
        settings.sync()

    def _toggle_sketch_relations(self, visible: bool) -> None:
        self._remember_sketch_relations_visibility(bool(visible))
        setter = getattr(self._viewport, 'set_sketch_relations_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _on_sketch_relation_selected(self, hit) -> None:
        """Code-first: a glyph click jumps to the constrain() line."""
        lineno = int(getattr(hit, 'lineno', 0) or 0)
        editor = getattr(self, '_editor', None)
        goto = getattr(editor, 'go_to_line', None)
        if lineno > 0 and callable(goto):
            goto(lineno)
        if getattr(self, '_relations_syncing', False):
            return
        if hit is None:
            from kenforma.ui.sketch_relations import selected_entity_names
            dock = getattr(self, '_relations_dock', None)
            try:
                open_dock = self._dock_is_open(dock)
            except (AttributeError, RuntimeError, TypeError):
                open_dock = False
            if open_dock and selected_entity_names(self._viewport):
                return
        self._select_relations_panel_row(hit)

    def _setup_relations_dock(self):
        """Sketch ▸ Display/Delete Relations. Hidden until a sketch sits."""
        from kenforma.ui.primary_icons import icon_for
        from kenforma.ui.sketch_relation_panel import SketchRelationsPanel
        from kenforma.ui.sketch_relations import (
            ADD_RELATIONS_AUTOMATICALLY_LABEL, DISPLAY_DELETE_RELATIONS_LABEL,
            PANEL_TITLE, TIP_ADD_RELATIONS_AUTOMATICALLY,
        )
        from kenforma.ui.sketch_repair import (
            REPAIR_SKETCH_LABEL, TIP_REPAIR_SKETCH,
        )

        self._relations_syncing = False
        self._relations_panel = SketchRelationsPanel(self)
        self._relations_panel.row_hovered.connect(
            self._on_relations_panel_hover)
        self._relations_panel.entity_hovered.connect(
            self._on_relations_entity_hover)
        self._relations_panel.selection_changed.connect(
            self._on_relations_panel_selection)
        self._relations_panel.delete_requested.connect(
            self._delete_panel_relations)
        self._relations_panel.delete_all_requested.connect(
            self._delete_all_panel_relations)
        self._relations_panel.suppress_requested.connect(
            self._suppress_panel_relations)
        self._relations_panel.replace_requested.connect(
            self._replace_panel_relation)
        viewport = getattr(self, '_viewport', None)
        if viewport is not None:
            viewport._relations_findings_callback = (
                self._on_relations_findings_chrome)
        dock = QDockWidget(PANEL_TITLE, self)
        dock.setObjectName('relationsDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._relations_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
        dock.setVisible(False)
        self._relations_dock = dock

        action = QAction(DISPLAY_DELETE_RELATIONS_LABEL, self)
        action.setIcon(icon_for('display_delete_relations'))
        action.setToolTip(DISPLAY_DELETE_RELATIONS_LABEL)
        action.setEnabled(False)
        action.triggered.connect(lambda: self._show_relations_panel())
        self._display_delete_relations_action = action

        add_auto = QAction(ADD_RELATIONS_AUTOMATICALLY_LABEL, self)
        add_auto.setIcon(icon_for('add_relations_automatically'))
        add_auto.setToolTip(TIP_ADD_RELATIONS_AUTOMATICALLY)
        add_auto.setEnabled(False)
        add_auto.triggered.connect(
            lambda: self._add_relations_automatically())
        self._add_relations_automatically_action = add_auto

        repair = QAction(REPAIR_SKETCH_LABEL, self)
        repair.setIcon(icon_for('repair_sketch'))
        repair.setToolTip(TIP_REPAIR_SKETCH)
        repair.setEnabled(False)
        repair.triggered.connect(lambda: self._repair_sketch())
        self._repair_sketch_action = repair

    def _ensure_relations_on_sketch_toolbar(self) -> None:
        action = getattr(self, '_display_delete_relations_action', None)
        tb = getattr(self, '_sketch_toolbar', None)
        if action is None or tb is None:
            return
        if action not in tb.actions():
            tb.addSeparator()
            tb.addAction(action)

    def _on_overlay_or_relation_selection_changed(self) -> None:
        self._refresh_sketch_entity_properties()
        self._refresh_relations_panel(keep_scope=True)

    def _relations_for_panel(self):
        from kenforma.ui.sketch_relations import (
            list_relations, unique_relations,
        )

        try:
            sketch = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError):
            sketch = None
        source = ''
        editor = getattr(self, '_editor', None)
        if editor is not None:
            try:
                source = editor.text()
            except (AttributeError, RuntimeError, TypeError):
                source = ''
        placed = getattr(self._viewport, 'sketch_plane', None)
        if sketch is not None:
            return list_relations(
                sketch, self._relations_findings(sketch),
                source=source, placed=placed)
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        hits = getattr(overlay, 'relation_hits', ()) or ()
        from kenforma.ui.sketch_relation_edit import suppressed_relation_rows
        from kenforma.ui.sketch_relations import relation_source_key

        rows = list(unique_relations(hits)) + list(
            suppressed_relation_rows(source, placed, None))
        rows.sort(key=relation_source_key)
        return rows

    def _relations_findings(self, sketch):
        from kenforma.ui.sketch_relations import live_findings

        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        lookup = getattr(overlay, '_sketch_dof_lookup', None)
        if not callable(lookup):
            return None
        try:
            session, report = lookup(sketch, suppressed=False)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        return live_findings(session, report, sketch)

    def _sketch_status_overconstrained(self) -> bool:
        """True when the run or status bar still says the sketch is over-defined."""
        bar = getattr(self, '_statusbar', None)
        label = getattr(bar, '_msg_label', None)
        try:
            text = str(label.text() or '')
        except (AttributeError, RuntimeError, TypeError):
            text = ''
        lowered = text.lower()
        if 'overconstrained' in lowered or 'over-defined' in lowered:
            return True
        result = getattr(self, '_sketch_run', None)
        for warning in getattr(result, 'warnings', ()) or ():
            if 'overconstrained' in str(warning).lower():
                return True
        return False

    def _request_sitting_findings(self) -> None:
        """Arm a new K6 request after a SourceEdit or undo (issue 3464 S1)."""
        note = getattr(self._viewport, 'note_dof_remove', None)
        if callable(note):
            note()

    def _hold_deleted_status(self, summary: str) -> None:
        """Show a Deleted sentence and keep it over DOF for ~3 s."""
        from kenforma.ui.sketch_relations import PANEL_DELETED_HOLD_S

        self._statusbar.show_message(summary)
        self._statusbar.hold_message(
            over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)

    def _apply_current_sketch_status(self) -> None:
        """Show the live DOF line after a relation edit. Never plain OK."""
        bar = getattr(self, '_statusbar', None)
        if bar is None:
            return
        holds = getattr(bar, 'holds_over_dof', None)
        if callable(holds) and holds():
            return
        if getattr(bar, '_hold_error', False):
            return
        try:
            current = str(bar._msg_label.text() or '')
        except (AttributeError, RuntimeError, TypeError):
            return
        if current.startswith('✗ '):
            return
        from kenforma.ui.sketch_relations import (
            holds_status_over_dof, sketch_status_after_relation_edit,
        )

        if holds_status_over_dof(current):
            return
        status = sketch_status_after_relation_edit(self)
        if status:
            bar.show_message(status)

    def _on_relations_findings_chrome(self) -> None:
        """Refresh the panel when live findings appear or go stale."""
        panel = getattr(self, '_relations_panel', None)
        if panel is None:
            return
        try:
            sketch = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError):
            sketch = None
        findings = (
            self._relations_findings(sketch) if sketch is not None else None
        )
        prev = getattr(self, '_relations_findings_obj', _FINDINGS_UNSET)
        if prev is not _FINDINGS_UNSET and findings is prev:
            return
        self._relations_findings_obj = findings
        self._refresh_relations_panel(keep_scope=True)

    def _add_relations_automatically(self, *, chosen=None, preview=True) -> None:
        """Infer relations, preview, then write one undoable source edit.

        Proposals come from the current editor buffer, not the last-run
        sketch. Apply re-checks if the buffer changed during the preview.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_relations import (
            EMPTY_AUTO_RELATIONS, TIP_ADD_RELATIONS_NEED_SKETCH,
            apply_auto_relations, auto_relations_digest,
            live_sketch_from_source, propose_auto_relations,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_error(TIP_ADD_RELATIONS_NEED_SKETCH)
            return
        editor = getattr(self, '_editor', None)
        if editor is None:
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        digest = auto_relations_digest(source)
        try:
            fallback = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            fallback = None
        sketch = live_sketch_from_source(source, placed, fallback=fallback)
        if isinstance(sketch, Refusal):
            self._statusbar.show_error(str(sketch))
            return
        if sketch is None:
            self._statusbar.show_error(TIP_ADD_RELATIONS_NEED_SKETCH)
            return
        if chosen is None:
            proposals = propose_auto_relations(sketch)
            if not proposals:
                self._statusbar.show_message(EMPTY_AUTO_RELATIONS)
                return
            if preview:
                from kenforma.ui.sketch_relation_panel import (
                    AddRelationsAutomaticallyDialog,
                )
                dialog = AddRelationsAutomaticallyDialog(proposals, self)
                if dialog.exec() != dialog.DialogCode.Accepted:
                    return
                chosen = dialog.checked_proposals()
            else:
                chosen = proposals
        chosen = tuple(chosen or ())
        if not chosen:
            self._statusbar.show_message(EMPTY_AUTO_RELATIONS)
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        edit = apply_auto_relations(
            source, placed, chosen, preview_digest=digest,
            fallback=fallback)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        summary = getattr(edit, 'summary', '') or 'Add relations'
        if getattr(edit, 'text', None) == source:
            self._statusbar.show_message(summary)
            return
        if not self._write_sketch_source_edit(edit, label=summary):
            return
        if getattr(edit, 'call_line', 0):
            goto = getattr(editor, 'go_to_line', None)
            if callable(goto):
                goto(edit.call_line)
        self._dirty = True
        self._update_title()
        self._hold_deleted_status(summary)
        self._refresh_overlay_lines()
        note = getattr(self._viewport, 'note_dof_constraint', None)
        if callable(note):
            note()
        request = getattr(self, '_request_sitting_findings', None)
        if callable(request):
            request()
        self._run_now_after_sketch_edit()
        self._apply_current_sketch_status()
        self._refresh_relations_panel(keep_scope=True)
        self._refresh_sketch_on_plane_actions()

    def _repair_sketch(self, *, preview=True) -> None:
        """List sketch defects, then write one undoable source edit."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_relations import live_sketch_from_source
        from kenforma.ui.sketch_repair import (
            EMPTY_REPAIR, TIP_REPAIR_NEED_SKETCH, apply_sketch_repair,
            list_repair_issues,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_error(TIP_REPAIR_NEED_SKETCH)
            return
        editor = getattr(self, '_editor', None)
        if editor is None:
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        try:
            fallback = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            fallback = None
        sketch = live_sketch_from_source(source, placed, fallback=fallback)
        if isinstance(sketch, Refusal):
            self._statusbar.show_error(str(sketch))
            return
        if sketch is None:
            self._statusbar.show_error(TIP_REPAIR_NEED_SKETCH)
            return
        issues = list_repair_issues(sketch)
        if preview:
            from kenforma.ui.sketch_repair import RepairSketchDialog
            dialog = RepairSketchDialog(issues, self)
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
        if not issues:
            self._statusbar.show_message(EMPTY_REPAIR)
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        edit = apply_sketch_repair(
            source, placed, issues, fallback=fallback)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        summary = getattr(edit, 'summary', '') or 'Repair sketch'
        if getattr(edit, 'text', None) == source:
            self._statusbar.show_message(summary)
            return
        if not self._write_sketch_source_edit(edit, label=summary):
            return
        if getattr(edit, 'call_line', 0):
            goto = getattr(editor, 'go_to_line', None)
            if callable(goto):
                goto(edit.call_line)
        self._dirty = True
        self._update_title()
        self._hold_deleted_status(summary)
        self._refresh_overlay_lines()
        note = getattr(self._viewport, 'note_dof_constraint', None)
        if callable(note):
            note()
        request = getattr(self, '_request_sitting_findings', None)
        if callable(request):
            request()
        self._run_now_after_sketch_edit()
        self._apply_current_sketch_status()
        self._refresh_relations_panel(keep_scope=True)
        self._refresh_sketch_on_plane_actions()

    def _show_relations_panel(self, hit=None) -> None:
        from kenforma.ui.sketch_relations import (
            default_scope, selected_entity_names,
        )

        if getattr(self._viewport, 'sketch_plane', None) is None:
            return
        dock = getattr(self, '_relations_dock', None)
        panel = getattr(self, '_relations_panel', None)
        if dock is None or panel is None:
            return
        names = selected_entity_names(self._viewport)
        if hit is not None and not names:
            names = frozenset(getattr(hit, 'entity_names', ()) or ())
        panel.set_scope(default_scope(names))
        dock.setVisible(True)
        dock.raise_()
        self._refresh_relations_panel(keep_scope=True, hit=hit)

    def _close_relations_panel(self) -> None:
        panel = getattr(self, '_relations_panel', None)
        if panel is not None:
            panel.clear()
        dock = getattr(self, '_relations_dock', None)
        if dock is not None:
            dock.setVisible(False)

    def _refresh_relations_panel(self, *, keep_scope=True, hit=None) -> None:
        from kenforma.ui.sketch_relations import (
            default_scope, selected_entity_names,
        )

        dock = getattr(self, '_relations_dock', None)
        panel = getattr(self, '_relations_panel', None)
        if dock is None or panel is None:
            return
        try:
            if not self._dock_is_open(dock):
                return
        except RuntimeError:
            return
        names = selected_entity_names(self._viewport)
        if not keep_scope:
            panel.set_scope(default_scope(names))
        stale = False
        overconstrained = False
        try:
            sketch = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError):
            sketch = None
        if sketch is not None:
            stale = self._relations_findings(sketch) is None
            overconstrained = self._sketch_status_overconstrained()
        setter = getattr(panel, 'set_sketch_active', None)
        if callable(setter):
            setter(getattr(self._viewport, 'sketch_plane', None) is not None)
        panel.set_rows(
            self._relations_for_panel(),
            selected_names=names,
            findings_stale=stale,
            overconstrained=overconstrained,
        )
        target = hit
        if target is None:
            target = getattr(self._viewport, 'selected_relation', None)
        if target is not None:
            self._relations_syncing = True
            try:
                panel.select_relation(target)
            finally:
                self._relations_syncing = False
        self._sync_relations_replacement_pick(panel)

    def _sync_relations_replacement_pick(self, panel) -> None:
        """Canvas picks that are not on the selected row arm Replace."""
        from kenforma.ui.sketch_relations import selected_entity_names

        setter = getattr(panel, 'set_replacement_pick', None)
        if not callable(setter):
            return
        rows = panel.selected_rows() if panel is not None else ()
        names = set()
        if len(rows) == 1:
            names = set(getattr(rows[0], 'entity_names', ()) or ())
        fresh = [
            name for name in selected_entity_names(self._viewport)
            if name and name not in names]
        setter(fresh[0] if fresh else '')

    def _select_relations_panel_row(self, hit) -> None:
        dock = getattr(self, '_relations_dock', None)
        panel = getattr(self, '_relations_panel', None)
        if dock is None or panel is None:
            return
        try:
            if not self._dock_is_open(dock):
                return
        except RuntimeError:
            return
        self._relations_syncing = True
        try:
            panel.select_relation(hit)
        finally:
            self._relations_syncing = False

    def _on_relations_panel_hover(self, row) -> None:
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        setter = getattr(overlay, 'set_relation_hover', None)
        if callable(setter):
            setter(row)

    def _on_relations_entity_hover(self, name) -> None:
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        setter = getattr(overlay, 'set_relation_entity_hover', None)
        if callable(setter):
            setter(name)

    def _on_relations_panel_selection(self, rows) -> None:
        if getattr(self, '_relations_syncing', False):
            return
        self._relations_syncing = True
        try:
            hits = tuple(rows or ())
            setter = getattr(self._viewport, 'set_selected_relation', None)
            if callable(setter):
                setter(hits if hits else None)
            if hits:
                lineno = int(getattr(hits[0], 'lineno', 0) or 0)
                editor = getattr(self, '_editor', None)
                goto = getattr(editor, 'go_to_line', None)
                if lineno > 0 and callable(goto):
                    goto(lineno)
        finally:
            self._relations_syncing = False
        panel = getattr(self, '_relations_panel', None)
        if panel is not None:
            self._sync_relations_replacement_pick(panel)

    def _delete_all_panel_relations(self) -> None:
        """Delete all rows in the current filter view as one undo."""
        from kenforma.ui.sketch_relations import should_confirm_delete_all

        panel = getattr(self, '_relations_panel', None)
        rows = [
            row for row in (panel.visible_rows() if panel is not None else ())
            if not getattr(row, 'suppressed', False)
        ]
        kind = panel.type_kind() if panel is not None else ''
        status_fn = getattr(panel, 'status_kind', None)
        status = status_fn() if callable(status_fn) else ''
        if should_confirm_delete_all(len(rows), kind, status):
            if not self._confirm_delete_all_relations(len(rows)):
                return
        self._delete_panel_relations(rows)

    def _confirm_delete_all_relations(self, count: int) -> bool:
        from kenforma.ui.sketch_relations import (
            CONFIRM_DELETE_ALL_TITLE, confirm_delete_all_message,
        )

        answer = QMessageBox.question(
            self,
            CONFIRM_DELETE_ALL_TITLE,
            confirm_delete_all_message(count),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _delete_panel_relations(self, rows=None) -> None:
        """Panel Delete / Delete all: one undo, then re-solve.

        Reuses ``sketch_relation_delete.delete_relation`` and the
        chip's ``column`` / ``call_index``. Refused rows (loop,
        stale) are skipped and counted. Canvas chip Delete keeps
        ``Deleted Horizontal (L1)``.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import SourceEdit
        from kenforma.ui.sketch_relation_delete import delete_relation
        from kenforma.ui.sketch_relations import panel_deleted_status

        panel = getattr(self, '_relations_panel', None)
        if rows is None:
            rows = panel.selected_rows() if panel is not None else ()
        rows = tuple(rows or ())
        placed = getattr(self._viewport, 'sketch_plane', None)
        if not rows or placed is None:
            return
        source = self._editor.text()
        current = source
        removed = 0
        skipped = 0
        last_refusal = None
        applied = []

        def _source_key(row):
            def _int(name, default):
                raw = getattr(row, name, default)
                if raw is None:
                    return default
                try:
                    return int(raw)
                except (TypeError, ValueError):
                    return default

            return (
                _int('lineno', 0),
                _int('column', -1),
                _int('arg_index', 0),
            )

        # Descending source order so a removed line / ';' call / arg
        # does not shift a later row's lineno, column, or arg_index.
        # Each call still goes through delete_relation (no second writer).
        for row in sorted(rows, key=_source_key, reverse=True):
            edit = delete_relation(current, placed, row)
            if isinstance(edit, Refusal):
                last_refusal = edit
                skipped += 1
                continue
            current = getattr(edit, 'text', current)
            removed += 1
            applied.append(row)
        if removed == 0:
            if last_refusal is not None:
                self._statusbar.show_error(str(last_refusal))
            return
        summary = panel_deleted_status(removed, skipped)
        first = min(applied, key=_source_key)
        edit = SourceEdit(
            text=current,
            call_line=int(getattr(first, 'lineno', 1) or 1),
            summary=summary,
            base=source,
        )
        if not self._write_sketch_source_edit(edit, label=summary):
            return
        self._dirty = True
        self._update_title()
        self._hold_deleted_status(summary)
        clearer = getattr(self._viewport, 'clear_relation_selection', None)
        if callable(clearer):
            clearer()
        self._refresh_overlay_lines()
        self._request_sitting_findings()
        self._run_now_after_sketch_edit()
        self._refresh_relations_panel(keep_scope=True)

    def _relations_refusal_status(self, refusal) -> None:
        """Show a Suppress / Replace refusal unless a real held error owns the bar."""
        from kenforma.ui.sketch_relations import PANEL_DELETED_HOLD_S

        bar = getattr(self, '_statusbar', None)
        if bar is None:
            return
        if getattr(bar, '_hold_error', False):
            return
        bar.show_message(str(refusal), error=True)
        bar.hold_message(over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)

    def _apply_panel_relation_edits(self, rows, apply_one, *, label_fn):
        """Apply ``apply_one`` to each row as one undo, or refuse with no write."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import SourceEdit
        from kenforma.ui.sketch_relations import PANEL_DELETED_HOLD_S

        try:
            panel = getattr(self, '_relations_panel', None)
            if rows is None:
                rows = panel.selected_rows() if panel is not None else ()
            rows = tuple(rows or ())
            placed = getattr(self._viewport, 'sketch_plane', None)
            if not rows or placed is None:
                return
            source = self._editor.text()
            current = source
            applied = []
            last_refusal = None

            def _source_key(row):
                def _int(name, default):
                    raw = getattr(row, name, default)
                    if raw is None:
                        return default
                    try:
                        return int(raw)
                    except (TypeError, ValueError):
                        return default

                return (
                    _int('lineno', 0),
                    _int('column', -1),
                    _int('arg_index', 0),
                )

            for row in sorted(rows, key=_source_key, reverse=True):
                edit = apply_one(current, placed, row)
                if isinstance(edit, Refusal):
                    last_refusal = edit
                    continue
                current = getattr(edit, 'text', current)
                applied.append((row, edit))
            if not applied:
                if last_refusal is not None:
                    self._relations_refusal_status(last_refusal)
                return
            summary = label_fn(applied)
            first = min((row for row, _edit in applied), key=_source_key)
            edit = SourceEdit(
                text=current,
                call_line=int(getattr(first, 'lineno', 1) or 1),
                summary=summary,
                base=source,
            )
            if not self._write_sketch_source_edit(edit, label=summary):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(summary)
            self._statusbar.hold_message(
                over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)
            self._refresh_overlay_lines()
            self._request_sitting_findings()
            self._run_now_after_sketch_edit()
            self._statusbar.show_message(summary)
            self._statusbar.hold_message(
                over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)
            self._refresh_relations_panel(keep_scope=True)
        except Exception:
            return

    def _suppress_panel_relations(self, rows=None) -> None:
        """Panel Suppress: comment or uncomment, one undo, then re-solve."""
        try:
            from kenforma.ui.sketch_relation_edit import suppress_relations
            from kenforma.ui.sketch_relations import panel_suppress_status

            panel = getattr(self, '_relations_panel', None)
            if rows is None:
                rows = panel.selected_rows() if panel is not None else ()
            rows = tuple(rows or ())
            if not rows:
                return

            def _apply(current, placed, _row):
                return suppress_relations(current, placed, rows)

            def _label(applied):
                _row, edit = applied[0]
                summary = str(getattr(edit, 'summary', '') or '')
                return summary or panel_suppress_status(len(rows), 0)

            self._apply_panel_relation_edits(
                (rows[0],), _apply, label_fn=_label)
        except Exception:
            return

    def _replace_panel_relation(self) -> None:
        """Panel Replace: swap one operand of the selected row, one undo."""
        try:
            from kenforma.ui.picking import Refusal
            from kenforma.ui.sketch_relation_edit import (
                MSG_NO_REPLACEMENT, replace_relation,
            )
            from kenforma.ui.sketch_relations import (
                panel_replaced_status, selected_entity_names,
            )

            panel = getattr(self, '_relations_panel', None)
            rows = panel.selected_rows() if panel is not None else ()
            if len(rows) != 1:
                return
            row = rows[0]
            operand = ''
            getter = getattr(panel, 'selected_entity_name', None)
            if callable(getter):
                operand = getter() or ''
            if not operand:
                names = tuple(getattr(row, 'entity_names', ()) or ())
                operand = names[0] if names else ''
            picked = selected_entity_names(self._viewport)
            relation_names = set(getattr(row, 'entity_names', ()) or ())
            fresh = [
                name for name in picked if name and name not in relation_names]
            if not fresh:
                extra = ''
                getter = getattr(panel, 'replacement_pick', None)
                if callable(getter):
                    extra = getter() or ''
                if extra and extra not in relation_names:
                    fresh = [extra]
            if not fresh:
                self._relations_refusal_status(Refusal(MSG_NO_REPLACEMENT))
                return
            new_name = fresh[0]

            def _apply(current, placed, target):
                return replace_relation(
                    current, placed, target, new_name, operand_name=operand)

            def _label(applied):
                _row, edit = applied[0]
                summary = getattr(edit, 'summary', '') or ''
                if summary.startswith('Replaced '):
                    return panel_replaced_status(operand, new_name)
                return summary or panel_replaced_status(operand, new_name)

            self._apply_panel_relation_edits(
                (row,), _apply, label_fn=_label)
        except Exception:
            return

    def _setup_mate_distance_action(self):
        """View ▸ Mate distances — gap line + label on the 3D overlay.

        #658 already rewrites a named ``mate_distance`` by dragging.
        This is the picture of that gap. Hidden with the same checkable
        action presentation PMI uses. Not a triad.
        """
        action = QAction('Mate &distances', self)
        action.setCheckable(True)
        action.setShortcut(CHORD_MATE_DISTANCE)
        visible = self._settings().value('mateDistanceVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_mate_distance)
        self._remember_mate_distance_visibility(bool(visible))
        self._mate_distance_action = action
        setter = getattr(self._viewport, 'set_mate_distance_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _remember_mate_distance_visibility(self, visible: bool) -> None:
        self._settings().setValue('mateDistanceVisible', bool(visible))

    def _toggle_mate_distance(self, visible: bool) -> None:
        self._remember_mate_distance_visibility(visible)
        setter = getattr(self._viewport, 'set_mate_distance_visible', None)
        if callable(setter):
            setter(bool(visible))
        reader = getattr(self._viewport, 'mate_distance_marks', None)
        n = len(reader() if callable(reader) else ())
        if visible:
            self._statusbar.show_message(
                f'Showing {n} mate-distance gap{"s" if n != 1 else ""} in 3D'
                if n else
                'Mate distances on — no distance mates on this run')
        else:
            self._statusbar.show_message('Mate distances hidden')

    def _update_mate_distance(self, result) -> None:
        """Refresh mate-distance marks from a RunResult."""
        setter = getattr(self._viewport, 'set_mate_distance_from_assembly', None)
        if not callable(setter):
            return
        if not getattr(result, 'success', False):
            setter(None)
            return
        setter(
            getattr(result, 'assembly', None),
            selected_name=self._selected_mate_name,
        )

    def _refresh_mate_distance_overlay(self) -> None:
        """Re-emphasise the selected mate without a new run."""
        setter = getattr(self._viewport, 'set_mate_distance_from_assembly', None)
        if not callable(setter):
            return
        assembly = getattr(self._mate_result, 'assembly', None)
        setter(assembly, selected_name=self._selected_mate_name)

    def _mate_distance_status(self, mate) -> str:
        """One-line status for the selected distance mate."""
        from kenforma.ui.mate_overlay import length_unit_name, mark_from_mate

        assembly = getattr(self._mate_result, 'assembly', None)
        mark = mark_from_mate(
            mate, unit=length_unit_name(assembly), selected=True)
        if mark is None:
            return 'distance mate'
        faces = ' — '.join(p for p in (mark.face_a, mark.face_b) if p)
        if faces:
            return f'{mark.label} between {faces}'
        return mark.label

    def _feature_tree_is_scrubbing(self) -> bool:
        """True during a yellow-bar drag or a history-strip scrub."""
        tree = getattr(getattr(self, '_viewport', None),
                       '_feature_tree_widget', None)
        if tree is None:
            return False
        if getattr(tree, 'is_timeline_scrubbing', False):
            return True
        return bool(getattr(tree, 'is_rollback_dragging', False))

    def _bind_interference_gestures(self) -> None:
        """Hear drag-start and drag-end once the feature tree exists."""
        tree = getattr(getattr(self, '_viewport', None),
                       '_feature_tree_widget', None)
        if tree is None or tree is self._interference_gesture_tree:
            return
        self._interference_gesture_tree = tree
        started = getattr(tree, 'rollback_gesture_started', None)
        finished = getattr(tree, 'rollback_gesture_finished', None)
        if started is not None:
            started.connect(self._on_rollback_scrub_started)
        if finished is not None:
            finished.connect(self._on_rollback_gesture_finished)
