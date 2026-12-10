"""
kenforma.ui.box_filter
======================
The box-select filter bar — chrome that picks instance-grab vs
face-filter without first selecting an instance.

Policy lives in ``kenforma.ui.box_select`` (no Qt). This is the
widget half: exclusive Auto / Instances / Faces / Edges, plus
Select through and Lasso. Auto is #533 (faces only when exactly
one instance is already selected). Faces grabs named-face extents
of every instance in the box. Instances always grabs components.
Edges names visible edges.

Chrome, not a program edit: switching the filter does not touch
the file or the undo stack. DeCAD comic / overlay / occlusion
are not this widget.
"""

from __future__ import annotations

from kenforma.ui.box_select import (
    FILTER_AUTO, FILTER_EDGES, FILTER_FACES, FILTER_INSTANCES, normalize_filter,
)

try:
    from PyQt6.QtCore import QSize, pyqtSignal
    from PyQt6.QtWidgets import (
        QButtonGroup, QHBoxLayout, QLabel, QSizePolicy, QToolButton, QWidget,
    )
except ImportError:                                         # pragma: no cover
    raise ImportError('PyQt6 required — pip install PyQt6')


#: (mode, button label, tooltip) — Auto first so it is the default.
_BUTTONS = (
    (FILTER_AUTO, 'Auto',
     'Box-select follows the picking model: instances, unless '
     'exactly one instance is already selected, then that part\'s faces'),
    (FILTER_INSTANCES, 'Instances',
     'Box-select grabs assembly instances, even if one is already selected'),
    (FILTER_FACES, 'Faces',
     'Box-select grabs named faces, without first selecting an instance'),
    (FILTER_EDGES, 'Edges',
     'Box or lasso selects visible edges'),
)

def _bar_stylesheet(tokens=None) -> str:
    """QSS for the filter bar from :func:`kenforma.ui.theme.chrome_tokens`."""
    from kenforma.ui.theme import chrome_tokens

    c = tokens or chrome_tokens()
    return f"""
QWidget#boxSelectFilterBar {{
    background-color: {c['surface']};
}}
QLabel#boxSelectFilterLabel {{
    color: {c['muted']};
    font-size: 11px;
    font-family: 'JetBrains Mono', monospace;
    padding: 0 4px 0 8px;
}}
QToolButton {{
    background-color: transparent;
    border: 1px solid {c['line']};
    border-radius: 3px;
    color: {c['secondary']};
    font-size: 11px;
    font-family: 'JetBrains Mono', monospace;
    padding: 2px 8px;
}}
QToolButton:hover {{
    color: {c['hover_fg']};
    background-color: {c['hover_bg']};
}}
QToolButton:checked {{
    color: {c['checked_fg']};
    background-color: {c['checked_bg']};
    border-color: {c['accent']};
}}
"""


class BoxSelectFilterBar(QWidget):
    """Exclusive Auto / Instances / Faces / Edges, plus two checks."""

    filterChanged = pyqtSignal(str)
    selectThroughChanged = pyqtSignal(bool)
    lassoChanged = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('boxSelectFilterBar')
        self.apply_theme()
        # Preferred width is the full Auto / Instances / Faces / Edges
        # row (~560). That hint used to propagate to KenformaViewport
        # (~1031 with the feature tree) and QSplitter treated it as
        # the 3D pane's floor, so the code editor could not drag to
        # 320 (#3039). Shrink and clip; there is no overflow menu.
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._filter = FILTER_AUTO
        self._buttons = {}
        self._building = True

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 8, 2)
        row.setSpacing(4)

        label = QLabel('Box')
        label.setObjectName('boxSelectFilterLabel')
        label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        label.setMinimumWidth(label.fontMetrics().horizontalAdvance(label.text()))
        row.addWidget(label)

        group = QButtonGroup(self)
        group.setExclusive(True)
        for mode, text, tip in _BUTTONS:
            btn = QToolButton(self)
            btn.setText(text)
            btn.setToolTip(tip)
            btn.setCheckable(True)
            btn.setAutoRaise(False)
            btn.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            btn.setMinimumWidth(btn.fontMetrics().horizontalAdvance(text))
            btn.setProperty('box_filter', mode)
            group.addButton(btn)
            self._buttons[mode] = btn
            row.addWidget(btn)
        self._buttons[FILTER_AUTO].setChecked(True)
        group.buttonClicked.connect(self._on_clicked)

        self._through = QToolButton(self)
        self._through.setText('Select through')
        self._through.setToolTip(
            'Select through: a box or lasso also selects hidden bodies, '
            'faces, and edges behind the front ones. A click still picks '
            'only what you can see. Geometry cut away by the section '
            'plane stays unselectable.')
        self._through.setCheckable(True)
        self._through.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._through.setMinimumWidth(
            self._through.fontMetrics().horizontalAdvance(self._through.text()))
        self._through.toggled.connect(self.selectThroughChanged.emit)

        self._lasso = QToolButton(self)
        self._lasso.setText('Lasso')
        self._lasso.setToolTip(
            'Lasso: a freehand stroke instead of a rectangle. '
            'Window versus crossing follows the stroke.')
        self._lasso.setCheckable(True)
        self._lasso.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._lasso.setMinimumWidth(
            self._lasso.fontMetrics().horizontalAdvance(self._lasso.text()))
        self._lasso.toggled.connect(self.lassoChanged.emit)
        row.addWidget(self._through)
        row.addWidget(self._lasso)
        self._building = False

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def _on_clicked(self, button) -> None:
        self.set_filter(button.property('box_filter'))

    def set_filter(self, mode) -> None:
        """Pin the bar to ``mode`` and emit :attr:`filterChanged` if it moved."""
        mode = normalize_filter(mode)
        already = (mode == self._filter
                   and self._buttons[mode].isChecked())
        self._filter = mode
        btn = self._buttons[mode]
        if not btn.isChecked():
            btn.setChecked(True)
        if already or self._building:
            return
        self.filterChanged.emit(mode)

    @property
    def filter(self) -> str:
        return self._filter

    def button(self, mode):
        """The tool button for ``mode`` — tests click it."""
        return self._buttons[normalize_filter(mode)]

    @property
    def select_through(self) -> bool:
        return bool(self._through.isChecked())

    @property
    def lasso(self) -> bool:
        return bool(self._lasso.isChecked())

    def set_select_through(self, on: bool) -> None:
        self._through.setChecked(bool(on))

    def set_lasso(self, on: bool) -> None:
        self._lasso.setChecked(bool(on))

    def apply_theme(self, theme=None) -> None:
        """Rebuild the bar QSS from the live (or given) palette."""
        from kenforma.ui.theme import chrome_tokens

        self.setStyleSheet(_bar_stylesheet(chrome_tokens(theme)))
