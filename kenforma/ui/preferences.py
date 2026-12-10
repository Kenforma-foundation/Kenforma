"""
kenforma.ui.preferences
=======================
Edit ▸ Preferences. One dialog, the same QSettings store the
rest of the UI uses.

The adaptive interaction-resolution switch lives here. On
(the default) the GPU controller may drop the shaded scene
below native resolution while the camera moves. Off pins
every paint at 1.0. Target / floor keys stay hidden; this
is the user-facing escape hatch.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QVBoxLayout, QWidget,
)

from kenforma.ui.gl.adaptive_scale import (
    INTERACTION_SCALE_ENABLED_KEY,
    load_interaction_scale_enabled,
)


ADAPTIVE_INTERACTION_SCALE_LABEL = 'Adaptive interaction resolution'


class PreferencesDialog(QDialog):
    """Persisted viewport / paint switches."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 store=None):
        super().__init__(parent)
        self.setWindowTitle('Preferences')
        self.setObjectName('preferencesDialog')
        self._store = store

        self._adaptive = QCheckBox(
            ADAPTIVE_INTERACTION_SCALE_LABEL, self)
        self._adaptive.setObjectName('adaptiveInteractionScale')
        self._adaptive.setChecked(load_interaction_scale_enabled(store))
        self._adaptive.setToolTip(
            'When on, orbit and zoom may drop the shaded scene below '
            'native resolution to hold the frame rate. Off keeps every '
            'paint at full resolution and also keeps shadows/AO on.')

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self._adaptive)
        layout.addWidget(buttons)

    def adaptive_interaction_scale(self) -> bool:
        """Current checkbox. True is the default (adaptive on)."""
        return bool(self._adaptive.isChecked())

    def save(self) -> None:
        """Write the checkbox into ``store``. No store is a no-op."""
        from kenforma.ui.gl.adaptive_scale import (
            invalidate_interaction_scale_settings_cache,
        )

        store = self._store
        if store is None:
            return
        setter = getattr(store, 'setValue', None)
        if not callable(setter):
            return
        setter(
            INTERACTION_SCALE_ENABLED_KEY,
            self.adaptive_interaction_scale(),
        )
        invalidate_interaction_scale_settings_cache()
