"""
kenforma.ui.triad_session
=========================
One Move gesture: hover, handle, pending pose, Shift, Esc, Enter.

No Qt. Several handles in one session are one pending pose.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from kenforma.ui.triad_math import (
    ARROW_KEYS,
    PLANE_KEYS,
    RING_KEYS,
    arrow_delta_mm,
    axis_parameter,
    parse_numeric,
    pick_handle,
    plane_delta_mm,
    ray_plane_hit,
    readout,
    ring_delta_deg,
    AXIS,
    PLANE_AXES,
    PLANE_NORMAL,
)
import numpy as np

#: Status when a second ring axis joins the pending pose.
SET_POSE_STATUS = 'Move will write set_pose.'


@dataclass
class TriadSession:
    """Pending assembly move. ``active`` is false after Esc or commit."""

    name: str
    origin: tuple[float, float, float]
    kind: str = 'instance'
    active: bool = True
    handle: str | None = None
    hover: str | None = None
    shift: bool = False
    numeric: str = ''
    translate_mm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotate_deg: float = 0.0
    rotate_axis: str | None = None
    #: 3×3 world rotation when two ring axes share the session.
    pending_rotation: object = None
    _grab: dict = field(default_factory=dict)
    _base_translate: tuple[float, float, float] = (0.0, 0.0, 0.0)
    _base_rotate: float = 0.0
    _base_axis: str | None = None
    _base_rotation: object = None

    def cancel(self) -> None:
        """Esc. The caller writes nothing."""
        self.active = False
        self.handle = None
        self.hover = None
        self.numeric = ''
        self.translate_mm = (0.0, 0.0, 0.0)
        self.rotate_deg = 0.0
        self.rotate_axis = None
        self.pending_rotation = None
        self._base_translate = (0.0, 0.0, 0.0)
        self._base_rotate = 0.0
        self._base_axis = None
        self._base_rotation = None

    def _remember_base(self) -> None:
        """Motion already pending, before this handle's gesture."""
        self._base_translate = tuple(float(v) for v in self.translate_mm)
        self._base_rotate = float(self.rotate_deg)
        self._base_axis = self.rotate_axis
        if self.pending_rotation is None:
            self._base_rotation = None
        else:
            self._base_rotation = np.array(self.pending_rotation, copy=True)

    def _restore_base_rotation(self) -> None:
        self.rotate_deg = self._base_rotate
        self.rotate_axis = self._base_axis
        if self._base_rotation is None:
            self.pending_rotation = None
        else:
            self.pending_rotation = np.array(self._base_rotation, copy=True)

    def press(self, primitives, x: float, y: float, ray_origin, ray_dir) -> bool:
        """Start a drag. A hidden handle does not."""
        if not self.active:
            return False
        hit = pick_handle(primitives, x, y)
        if hit is None or not getattr(hit, 'hittable', False):
            return False
        key = hit.key
        self._remember_base()
        self.handle = key
        self.numeric = ''
        self._grab = {
            'key': key,
            'ray': (ray_origin, ray_dir),
        }
        if key in ARROW_KEYS:
            self._grab['start'] = axis_parameter(
                self.origin, AXIS[key], ray_origin, ray_dir)
        elif key in RING_KEYS:
            hit_point = ray_plane_hit(
                self.origin, AXIS[key], ray_origin, ray_dir)
            from kenforma.ui.triad_math import _plane_angle
            self._grab['start'] = (
                0.0 if hit_point is None
                else _plane_angle(hit_point, self.origin, AXIS[key]))
        elif key in PLANE_KEYS:
            point = ray_plane_hit(
                self.origin, PLANE_NORMAL[key], ray_origin, ray_dir)
            if point is None:
                self._grab['start'] = (0.0, 0.0)
            else:
                delta = np.asarray(point, dtype=np.float64) - np.asarray(
                    self.origin, dtype=np.float64)
                first, second = PLANE_AXES[key]
                self._grab['start'] = (
                    float(np.dot(delta, AXIS[first])) * 1000.0,
                    float(np.dot(delta, AXIS[second])) * 1000.0,
                )
        return True

    def drag(self, ray_origin, ray_dir) -> None:
        if not self.active or self.handle is None:
            return
        snap = not self.shift
        key = self.handle
        if key in ARROW_KEYS:
            delta = arrow_delta_mm(
                self.origin, key, ray_origin, ray_dir, self._grab['start'],
                snap=snap)
            base = self._base_translate
            self.translate_mm = (
                base[0] + delta[0], base[1] + delta[1], base[2] + delta[2])
            self._restore_base_rotation()
        elif key in RING_KEYS:
            delta = ring_delta_deg(
                self.origin, key, ray_origin, ray_dir, self._grab['start'],
                snap=snap)
            self._add_rotation(key[1], delta)
            self.translate_mm = tuple(self._base_translate)
        elif key in PLANE_KEYS:
            first, second = plane_delta_mm(
                self.origin, key, ray_origin, ray_dir, self._grab['start'],
                snap=snap)
            values = list(self._base_translate)
            a, b = PLANE_AXES[key]
            index = {'x': 0, 'y': 1, 'z': 2}
            values[index[a]] = self._base_translate[index[a]] + first
            values[index[b]] = self._base_translate[index[b]] + second
            self.translate_mm = (values[0], values[1], values[2])
            self._restore_base_rotation()
        self.numeric = ''

    def _add_rotation(self, axis: str, degrees: float) -> None:
        """Add a spin. The same axis sums. A second axis writes set_pose."""
        same = (
            self._base_rotation is None
            and (self._base_axis in (None, axis) or abs(self._base_rotate) <= 1e-12)
        )
        if same:
            extra = self._base_rotate if self._base_axis == axis else 0.0
            self.rotate_deg = extra + float(degrees)
            self.rotate_axis = axis
            self.pending_rotation = None
            return
        if self._base_rotation is not None:
            base = np.array(self._base_rotation, dtype=np.float64, copy=True)
        else:
            base = _axis_matrix(self._base_axis, self._base_rotate)
        self.pending_rotation = _axis_matrix(axis, degrees) @ base
        self.rotate_deg = 0.0
        self.rotate_axis = None

    def hover_at(self, primitives, x: float, y: float) -> None:
        if not self.active or self.handle and self._grab:
            # A drag owns the highlight.
            if self.handle:
                self.hover = self.handle
                return
        hit = pick_handle(primitives, x, y) if self.active else None
        self.hover = None if hit is None else hit.key

    def clear_hover(self) -> None:
        if self.handle is None:
            self.hover = None

    def type_numeric(self, text: str) -> bool:
        """Digits, ``-``, and ``.`` belong to the triad. True if taken."""
        if not self.active:
            return False
        if text not in '0123456789-.':
            return False
        if self.handle is None:
            self.handle = 'x'
            self._remember_base()
        if text == '-' and self.numeric not in ('',):
            if self.numeric.startswith('-'):
                return True
            return True
        if text == '-' and '-' in self.numeric:
            return True
        if text == '.' and '.' in self.numeric:
            return True
        if text == '-' and self.numeric:
            return True
        self.numeric += text
        self._apply_numeric()
        return True

    def _apply_numeric(self) -> None:
        value = parse_numeric(self.numeric)
        if value is None or self.handle is None:
            return
        key = self.handle
        if key in ARROW_KEYS:
            values = list(self._base_translate)
            values[ARROW_KEYS.index(key)] = (
                self._base_translate[ARROW_KEYS.index(key)] + value)
            self.translate_mm = (values[0], values[1], values[2])
            self._restore_base_rotation()
        elif key in RING_KEYS:
            self._add_rotation(key[1], value)
            self.translate_mm = tuple(self._base_translate)
        elif key in PLANE_KEYS:
            values = list(self._base_translate)
            first, _second = PLANE_AXES[key]
            index = {'x': 0, 'y': 1, 'z': 2}
            values[index[first]] = self._base_translate[index[first]] + value
            self.translate_mm = (values[0], values[1], values[2])
            self._restore_base_rotation()

    @property
    def status(self) -> str:
        if not self.active or self.handle is None:
            return ''
        if self.pending_rotation is not None:
            return SET_POSE_STATUS
        key = self.handle
        if key in PLANE_KEYS:
            first, second = PLANE_AXES[key]
            index = {'x': 0, 'y': 1, 'z': 2}
            return readout(
                key, self.translate_mm[index[first]],
                self.translate_mm[index[second]])
        if key in RING_KEYS:
            return readout(key, self.rotate_deg)
        return readout(key, self.translate_mm[ARROW_KEYS.index(key)])

    @property
    def moved(self) -> bool:
        if self.pending_rotation is not None:
            return True
        if any(abs(v) > 1e-12 for v in self.translate_mm):
            return True
        return abs(self.rotate_deg) > 1e-12


def _axis_matrix(axis: str | None, degrees: float) -> np.ndarray:
    if axis not in ('x', 'y', 'z') or abs(float(degrees)) <= 1e-15:
        return np.eye(3)
    angle = math.radians(float(degrees))
    c, s = math.cos(angle), math.sin(angle)
    if axis == 'x':
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float64)
    if axis == 'y':
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float64)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float64)
