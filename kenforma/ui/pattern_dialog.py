"""
kenforma.ui.pattern_dialog
==========================
The small Edit-pattern forms.

Linear: spacing, plus the seed / direction / count the call
already names (chrome; they stay put). Circular: count, plus
the seed / axis / angle (chrome). Curve: count and align, plus
the seed / curve / equal-spacing the call already names.
Sketch: a read-only point count, plus the seed / sketch.
Fill: spacing, plus the seed / sketch / derived count. Not a
SolidWorks Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.PatternLinearEdit` /
:class:`~kenforma.ui.feature_edit.PatternCircularEdit` /
:class:`~kenforma.ui.feature_edit.PatternCurveEdit` /
:class:`~kenforma.ui.feature_edit.PatternSketchEdit` /
:class:`~kenforma.ui.feature_edit.PatternFillEdit`; these
widgets only collect the magnitude. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_pattern_linear_edit`` /
``_ask_pattern_circular_edit`` /
``_ask_pattern_curve_edit`` /
``_ask_pattern_sketch_edit`` /
``_ask_pattern_fill_edit``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)
from kenforma.ui.form_gap import follow_chrome_gap


class PatternLinearDialog(QDialog):
    """Spacing plus the existing seed / direction / count, pre-filled."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', spacing: Optional[float] = None,
                 feature: str = '', direction: str = '',
                 count=None, title: str = 'Edit pattern'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit

        from kenforma.ui.feature_edit import (
            format_pattern_count, format_pattern_direction,
            format_pattern_seed,
        )
        self._feature = QLabel(format_pattern_seed(feature))
        self._feature.setWordWrap(True)
        self._feature.setObjectName('patternFeatureNote')
        self._feature.setTextFormat(Qt.TextFormat.PlainText)

        self._direction = QLabel(format_pattern_direction(direction))
        self._direction.setWordWrap(True)
        self._direction.setObjectName('patternDirectionNote')
        self._direction.setTextFormat(Qt.TextFormat.PlainText)

        self._count = QLabel(format_pattern_count(count))
        self._count.setWordWrap(True)
        self._count.setObjectName('patternCountNote')

        self._spacing = QLineEdit()
        self._spacing.setPlaceholderText(f'Spacing ({unit})')
        if spacing is not None:
            self._spacing.setText(f'{spacing:g}')

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('patternSpacingNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Feature', self._feature)
        form.addRow('Direction', self._direction)
        form.addRow('Count', self._count)
        form.addRow(f'Spacing ({unit})', self._spacing)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def spacing_magnitude(self) -> Optional[float]:
        text = self._spacing.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value <= 0.0:
            return None
        return value

    def accept(self) -> None:
        if self.spacing_magnitude() is None:
            self._note.setText(
                f'Pattern needs a spacing in {self._unit}.')
            return
        super().accept()


class PatternCircularDialog(QDialog):
    """Count plus the existing seed / axis / angle, pre-filled."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 count: Optional[int] = None, feature: str = '',
                 axis: str = '', angle=None, angle_unit: str = 'degree',
                 title: str = 'Edit circular pattern'):
        super().__init__(parent)
        self.setWindowTitle(title)

        from kenforma.ui.feature_edit import (
            format_pattern_angle, format_pattern_axis, format_pattern_seed,
        )
        self._feature = QLabel(format_pattern_seed(feature))
        self._feature.setWordWrap(True)
        self._feature.setObjectName('circularPatternFeatureNote')
        self._feature.setTextFormat(Qt.TextFormat.PlainText)

        self._axis = QLabel(format_pattern_axis(axis))
        self._axis.setWordWrap(True)
        self._axis.setObjectName('circularPatternAxisNote')
        self._axis.setTextFormat(Qt.TextFormat.PlainText)

        self._angle = QLabel(format_pattern_angle(angle, angle_unit))
        self._angle.setWordWrap(True)
        self._angle.setObjectName('circularPatternAngleNote')

        self._count = QLineEdit()
        self._count.setPlaceholderText('Count')
        if count is not None:
            self._count.setText(str(int(count)))

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('circularPatternCountNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Feature', self._feature)
        form.addRow('Axis', self._axis)
        form.addRow('Angle', self._angle)
        form.addRow('Count', self._count)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def count_value(self) -> Optional[int]:
        text = self._count.text().strip()
        if not text:
            return None
        try:
            value = int(text)
        except ValueError:
            return None
        if value < 2:
            return None
        return value

    def accept(self) -> None:
        if self.count_value() is None:
            self._note.setText('Circular pattern needs a count of at least 2.')
            return
        super().accept()


def ask_pattern_linear_edit(parent: Optional[QWidget], edit, *,
                            unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.PatternLinearEdit`.
    The returned record keeps the feature's name, seed, direction,
    and count; the form only collects spacing.
    """
    from kenforma.ui.feature_edit import PatternLinearEdit

    dialog = PatternLinearDialog(
        parent,
        unit=unit,
        spacing=getattr(edit, 'spacing', None),
        feature=getattr(edit, 'feature', '') or '',
        direction=getattr(edit, 'direction', '') or '',
        count=getattr(edit, 'count', None),
        title=f"Edit {getattr(edit, 'name', 'pattern')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return PatternLinearEdit(
        name=edit.name,
        spacing=dialog.spacing_magnitude(),
        feature=getattr(edit, 'feature', '') or '',
        direction=getattr(edit, 'direction', '') or '',
        count=getattr(edit, 'count', None),
    )


def ask_pattern_circular_edit(parent: Optional[QWidget], edit, *,
                              unit: str = 'degree'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.PatternCircularEdit`.
    The returned record keeps the feature's name, seed, axis, and
    angle; the form only collects count.
    """
    from kenforma.ui.feature_edit import PatternCircularEdit

    del unit
    dialog = PatternCircularDialog(
        parent,
        count=getattr(edit, 'count', None),
        feature=getattr(edit, 'feature', '') or '',
        axis=getattr(edit, 'axis', '') or '',
        angle=getattr(edit, 'angle', None),
        angle_unit=getattr(edit, 'angle_unit', 'degree') or 'degree',
        title=f"Edit {getattr(edit, 'name', 'circular pattern')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return PatternCircularEdit(
        name=edit.name,
        count=dialog.count_value(),
        feature=getattr(edit, 'feature', '') or '',
        axis=getattr(edit, 'axis', '') or '',
        angle=getattr(edit, 'angle', None),
        angle_unit=getattr(edit, 'angle_unit', 'degree') or 'degree',
    )


_ALIGN_ROWS = (
    ('none', 'None'),
    ('tangent', 'Tangent'),
)


class _DrivenOptionsMixin:
    """Pattern references/options… on an existing curve / sketch / fill form."""

    _consumed = False

    def _attach_driven_options(self, form, *, kind, edit, host, unit):
        from kenforma.ui.product_driven_patterns import (
            OPTIONS_LABEL, host_supports_driven_pattern_retarget,
            missing_host_reason,
        )

        self._driven_kind = kind
        self._driven_edit = edit
        self._driven_host = host
        self._driven_unit = unit or 'mm'
        self._consumed = False
        button = QPushButton(OPTIONS_LABEL)
        button.setObjectName('patternReferencesOptions')
        supported = host_supports_driven_pattern_retarget(host)
        button.setEnabled(supported)
        if supported:
            button.setToolTip(
                'Retarget the seed, path, count, alignment, or spacing.')
        else:
            button.setToolTip(missing_host_reason())
        button.clicked.connect(self.open_references_options)
        self._options = button
        form.addRow('', button)

    def open_references_options(self):
        from kenforma.ui.product_driven_patterns_dialog import (
            open_driven_pattern_options,
        )

        count = self.count_value() if hasattr(self, 'count_value') else None
        align = self.align_value() if hasattr(self, 'align_value') else 'none'
        spacing = (
            self.spacing_magnitude() if hasattr(self, 'spacing_magnitude')
            else None)
        dialog = open_driven_pattern_options(
            self,
            getattr(self, '_driven_edit', None),
            kind=getattr(self, '_driven_kind', 'pattern_curve'),
            unit=getattr(self, '_driven_unit', 'mm'),
            host=getattr(self, '_driven_host', None),
            count=count,
            align=align or 'none',
            spacing=spacing,
        )
        if dialog.consumed:
            self._consumed = True
            self.reject()
        return dialog


class PatternCurveDialog(_DrivenOptionsMixin, QDialog):
    """Count and align, plus the existing seed / curve / equal spacing."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 count: Optional[int] = None, align: str = 'none',
                 feature: str = '', curve: str = '',
                 title: str = 'Edit curve pattern',
                 edit=None, host=None, unit: str = 'mm'):
        super().__init__(parent)
        self.setWindowTitle(title)

        from kenforma.ui.feature_edit import (
            format_pattern_curve, format_pattern_equal_spacing,
            format_pattern_seed,
        )
        self._feature = QLabel(format_pattern_seed(feature))
        self._feature.setWordWrap(True)
        self._feature.setObjectName('curvePatternFeatureNote')
        self._feature.setTextFormat(Qt.TextFormat.PlainText)

        self._curve = QLabel(format_pattern_curve(curve))
        self._curve.setWordWrap(True)
        self._curve.setObjectName('curvePatternCurveNote')
        self._curve.setTextFormat(Qt.TextFormat.PlainText)

        self._spacing = QLabel(format_pattern_equal_spacing())
        self._spacing.setWordWrap(True)
        self._spacing.setObjectName('curvePatternSpacingNote')

        self._count = QLineEdit()
        self._count.setPlaceholderText('Count')
        if count is not None:
            self._count.setText(str(int(count)))

        self._align = QComboBox()
        self._align.setObjectName('curvePatternAlign')
        for key, label in _ALIGN_ROWS:
            self._align.addItem(label, key)
        align_index = self._align.findData(align or 'none')
        if align_index >= 0:
            self._align.setCurrentIndex(align_index)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('curvePatternCountNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Feature', self._feature)
        form.addRow('Curve', self._curve)
        form.addRow('Spacing', self._spacing)
        form.addRow('Count', self._count)
        form.addRow('Align', self._align)
        form.addRow('', self._note)
        self._attach_driven_options(
            form, kind='pattern_curve',
            edit=edit, host=host if host is not None else parent, unit=unit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def count_value(self) -> Optional[int]:
        text = self._count.text().strip()
        if not text:
            return None
        try:
            value = int(text)
        except ValueError:
            return None
        if value < 2:
            return None
        return value

    def align_value(self) -> str:
        return str(self._align.currentData() or 'none')

    def accept(self) -> None:
        if self.count_value() is None:
            from kenforma.geometry.pattern_driven import COUNT_LT_2
            self._note.setText(COUNT_LT_2)
            return
        super().accept()


class PatternSketchDialog(_DrivenOptionsMixin, QDialog):
    """Read-only point count plus the existing seed / sketch (chrome)."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 count: Optional[int] = None, feature: str = '',
                 sketch: str = '', title: str = 'Edit sketch pattern',
                 edit=None, host=None, unit: str = 'mm'):
        super().__init__(parent)
        self.setWindowTitle(title)

        from kenforma.ui.feature_edit import (
            format_pattern_count, format_pattern_seed, format_pattern_sketch,
        )
        self._feature = QLabel(format_pattern_seed(feature))
        self._feature.setWordWrap(True)
        self._feature.setObjectName('sketchPatternFeatureNote')
        self._feature.setTextFormat(Qt.TextFormat.PlainText)

        self._sketch = QLabel(format_pattern_sketch(sketch))
        self._sketch.setWordWrap(True)
        self._sketch.setObjectName('sketchPatternSketchNote')
        self._sketch.setTextFormat(Qt.TextFormat.PlainText)

        self._count = QLabel(format_pattern_count(count))
        self._count.setWordWrap(True)
        self._count.setObjectName('sketchPatternCountNote')

        self._note = QLabel(
            'Sketch pattern has no count or spacing to rewrite. '
            'Feature, sketch, and point count stay put.')
        self._note.setWordWrap(True)
        self._note.setObjectName('sketchPatternEditNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Feature', self._feature)
        form.addRow('Sketch', self._sketch)
        form.addRow('Count', self._count)
        form.addRow('', self._note)
        self._attach_driven_options(
            form, kind='pattern_sketch',
            edit=edit, host=host if host is not None else parent, unit=unit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)


class PatternFillDialog(_DrivenOptionsMixin, QDialog):
    """Spacing plus the existing seed / sketch / derived count, pre-filled."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', spacing: Optional[float] = None,
                 feature: str = '', sketch: str = '',
                 count=None, title: str = 'Edit fill pattern',
                 edit=None, host=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit

        from kenforma.ui.feature_edit import (
            format_pattern_count, format_pattern_seed, format_pattern_sketch,
        )
        self._feature = QLabel(format_pattern_seed(feature))
        self._feature.setWordWrap(True)
        self._feature.setObjectName('fillPatternFeatureNote')
        self._feature.setTextFormat(Qt.TextFormat.PlainText)

        self._sketch = QLabel(format_pattern_sketch(sketch))
        self._sketch.setWordWrap(True)
        self._sketch.setObjectName('fillPatternSketchNote')
        self._sketch.setTextFormat(Qt.TextFormat.PlainText)

        self._count = QLabel(format_pattern_count(count))
        self._count.setWordWrap(True)
        self._count.setObjectName('fillPatternCountNote')

        self._spacing = QLineEdit()
        self._spacing.setPlaceholderText(f'Spacing ({unit})')
        if spacing is not None:
            self._spacing.setText(f'{spacing:g}')

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('fillPatternSpacingNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Feature', self._feature)
        form.addRow('Sketch', self._sketch)
        form.addRow('Count', self._count)
        form.addRow(f'Spacing ({unit})', self._spacing)
        form.addRow('', self._note)
        self._attach_driven_options(
            form, kind='pattern_fill',
            edit=edit, host=host if host is not None else parent, unit=unit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def spacing_magnitude(self) -> Optional[float]:
        text = self._spacing.text().strip()
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value <= 0.0:
            return None
        return value

    def accept(self) -> None:
        if self.spacing_magnitude() is None:
            from kenforma.geometry.pattern_driven import FILL_SPACING
            self._note.setText(FILL_SPACING)
            return
        super().accept()


def ask_pattern_curve_edit(parent: Optional[QWidget], edit, *,
                           unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.PatternCurveEdit`.
    The returned record keeps the feature's name, seed, and curve;
    the form collects count and align. Spacing is equal along the
    curve — the kernel has no spacing kwarg.
    """
    from kenforma.ui.feature_edit import PatternCurveEdit

    dialog = PatternCurveDialog(
        parent,
        count=getattr(edit, 'count', None),
        align=getattr(edit, 'align', 'none') or 'none',
        feature=getattr(edit, 'feature', '') or '',
        curve=getattr(edit, 'curve', '') or '',
        title=f"Edit {getattr(edit, 'name', 'curve pattern')}",
        edit=edit,
        host=parent,
        unit=unit,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    if getattr(dialog, '_consumed', False):
        return None
    return PatternCurveEdit(
        name=edit.name,
        count=dialog.count_value(),
        align=dialog.align_value(),
        feature=getattr(edit, 'feature', '') or '',
        curve=getattr(edit, 'curve', '') or '',
    )


def ask_pattern_sketch_edit(parent: Optional[QWidget], edit, *,
                            unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.PatternSketchEdit`.
    The form shows the derived point count; the kernel takes no
    count or spacing kwargs, so OK only confirms the chrome.
    """
    from kenforma.ui.feature_edit import PatternSketchEdit

    dialog = PatternSketchDialog(
        parent,
        count=getattr(edit, 'count', None),
        feature=getattr(edit, 'feature', '') or '',
        sketch=getattr(edit, 'sketch', '') or '',
        title=f"Edit {getattr(edit, 'name', 'sketch pattern')}",
        edit=edit,
        host=parent,
        unit=unit,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    if getattr(dialog, '_consumed', False):
        return None
    return PatternSketchEdit(
        name=edit.name,
        count=getattr(edit, 'count', None),
        feature=getattr(edit, 'feature', '') or '',
        sketch=getattr(edit, 'sketch', '') or '',
    )


def ask_pattern_fill_edit(parent: Optional[QWidget], edit, *,
                          unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.PatternFillEdit`.
    The returned record keeps the feature's name, seed, sketch, and
    derived count; the form only collects spacing.
    """
    from kenforma.ui.feature_edit import PatternFillEdit

    dialog = PatternFillDialog(
        parent,
        unit=unit,
        spacing=getattr(edit, 'spacing', None),
        feature=getattr(edit, 'feature', '') or '',
        sketch=getattr(edit, 'sketch', '') or '',
        count=getattr(edit, 'count', None),
        title=f"Edit {getattr(edit, 'name', 'fill pattern')}",
        edit=edit,
        host=parent,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    if getattr(dialog, '_consumed', False):
        return None
    return PatternFillEdit(
        name=edit.name,
        spacing=dialog.spacing_magnitude(),
        feature=getattr(edit, 'feature', '') or '',
        sketch=getattr(edit, 'sketch', '') or '',
        count=getattr(edit, 'count', None),
    )
