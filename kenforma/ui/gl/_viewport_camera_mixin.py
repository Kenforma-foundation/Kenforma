"""Camera framing, box-select, and mouse/trackpad interaction methods for KenformaGLViewport."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from PyQt6.QtGui import QMouseEvent, QWheelEvent

import numpy as np

# Symbols bound by kenforma.ui.gl.viewport via _bind_host(globals()) after class
# creation (avoids circular imports when importing this mixin directly).
_HOST_SYMBOLS: tuple[str, ...] = (
    'KenformaGLViewport',
    'Qt',
    '_CAMERA_DRAG_UNSET',
    '_WHEEL_SETTLE_MS',
    '_compose_part_pose',
    '_gl_debug_enabled',
    '_modifiers_of',
    '_occ_edge_world_aabb',
    '_occ_edge_world_samples',
    '_optional_instance_attr',
    '_samples_meet_gl_rect',
    '_split_wheel_anchor',
    '_wheel_axis_deltas',
    '_wheel_widget_xy',
    'assembly_viewport_leaves',
    'box_select_overlay_geometry',
    'camera_drag_for',
    'glUniform1f',
    'glUniform1i',
    'glUniform1iv',
    'glUniform3f',
    'instance_pick_transform',
    'instance_world_transform',
    'part_fit_aabb',
    'screen_up',
)

KenformaGLViewport: object = None
Qt: object = None
_CAMERA_DRAG_UNSET: object = None
_WHEEL_SETTLE_MS: object = None
_compose_part_pose: object = None
_gl_debug_enabled: object = None
_modifiers_of: object = None
_occ_edge_world_aabb: object = None
_occ_edge_world_samples: object = None
_optional_instance_attr: object = None
_samples_meet_gl_rect: object = None
_split_wheel_anchor: object = None
_wheel_axis_deltas: object = None
_wheel_widget_xy: object = None
assembly_viewport_leaves: object = None
box_select_overlay_geometry: object = None
camera_drag_for: object = None
glUniform1f: object = None
glUniform1i: object = None
glUniform1iv: object = None
glUniform3f: object = None
instance_pick_transform: object = None
instance_world_transform: object = None
part_fit_aabb: object = None
screen_up: object = None


_HOST_NS: dict[str, object] = {}


def _bind_host(host_ns: dict[str, object]) -> None:
    """Populate host-module globals once the host module finishes loading."""
    global _HOST_NS
    _HOST_NS = host_ns
    ns = globals()
    for _name in _HOST_SYMBOLS:
        if _name in host_ns:
            ns[_name] = host_ns[_name]


class _ViewportCameraMixin:
    """Camera framing, box-select, and mouse/trackpad interaction methods for KenformaGLViewport."""

    # ── Framing the loaded scene ─────────────────────────────────────────────

    def _frame_assembly_camera(self, assembly, compiler) -> bool:
        """Fit the orbit camera to the assembly's solids.

        Returns whether a solid was framed. An assembly with no
        geometry gets :meth:`OrbitCamera.frame_empty_document` — the
        same target and distance File → New uses — so Fit and Home
        are not left on the sample-bracket target and are not inside
        a zero-size box.

        A featureless instance is skipped. Its distance field is
        empty, and the extent walker used to hand Fit a 100 mm box
        that nothing draws.

        ``compiler``, not ``self``: ``_part_world_bbox`` is
        ``GlslSdfCompiler``'s. ``self.`` raised ``AttributeError`` on
        every assembly ever loaded, the except below logged it, and
        the camera never fitted.
        """
        from kenforma.ui.gl.compiler import part_is_featureless

        try:
            all_x, all_y, all_z = [], [], []
            for inst in assembly_viewport_leaves(assembly):
                if inst.part is None or part_is_featureless(inst.part):
                    continue
                bbox = compiler._part_world_bbox(
                    inst.part, instance_world_transform(inst))
                all_x += [bbox.min[0], bbox.max[0]]
                all_y += [bbox.min[1], bbox.max[1]]
                all_z += [bbox.min[2], bbox.max[2]]
            for mesh in (self.__dict__.get('_imported_meshes') or ()):
                mbb = getattr(mesh, 'bbox_si', None)
                if mbb is not None:
                    all_x += [float(mbb[0][0]), float(mbb[1][0])]
                    all_y += [float(mbb[0][1]), float(mbb[1][1])]
                    all_z += [float(mbb[0][2]), float(mbb[1][2])]

            if all_x and all_y and all_z:
                self._camera.fit(
                    (min(all_x), min(all_y), min(all_z)),
                    (max(all_x), max(all_y), max(all_z)),
                    margin=2.0, min_distance=0.05,
                )
                return True
            self._camera.frame_empty_document()
            return False
        except (AttributeError, ValueError, TypeError) as e:
            import logging
            logging.getLogger('kenforma.viewport').warning(
                "Could not compute assembly bounding box for %r: %s; "
                "camera will not auto-fit.",
                getattr(assembly, 'name', '?'), e,
            )
            return False

    def scene_bounds(self):
        """``((xmin, ymin, zmin), (xmax, ymax, zmax))`` in metres for
        whatever is loaded, or None.

        Assembly first, because a viewport in assembly mode also holds a
        ``_part_ref`` (the first instance's part, kept for the
        single-part material fallback) and answering with that would
        frame one bracket out of a thousand.
        """
        instances = getattr(self, '_assembly_instances', None) or []
        parts = getattr(self, '_assembly_materials', None) or []
        if parts:
            from kenforma.ui.gl.compiler import (
                GlslSdfCompiler, part_is_featureless,
            )
            compiler = GlslSdfCompiler()
            lo = hi = None
            for inst in instances:
                part = getattr(inst, 'part', None)
                if part is None or part_is_featureless(part):
                    continue
                # The transform as first loaded, matching load_assembly:
                # a solved mate moves `transform`, and re-framing on a
                # mate would move the camera every time the solver ran.
                # Compose T_part_pose so a posed body is framed where
                # the shader draws it.
                try:
                    bbox = compiler._part_world_bbox(
                        part, instance_world_transform(inst))
                except (AttributeError, ValueError, TypeError):
                    continue
                bl = [float(v) for v in bbox.min]
                bh = [float(v) for v in bbox.max]
                lo = bl if lo is None else [min(a, b) for a, b in zip(lo, bl)]
                hi = bh if hi is None else [max(a, b) for a, b in zip(hi, bh)]
            if lo is None:
                return None
            return tuple(lo), tuple(hi)

        part = getattr(self, '_part_ref', None)
        if part is None:
            return None
        try:
            (xmin, ymin, zmin), (xmax, ymax, zmax) = part_fit_aabb(part)
            from kenforma.ui.gl.loft_fallback import expand_fit_aabb
            (xmin, ymin, zmin), (xmax, ymax, zmax) = expand_fit_aabb(
                ((xmin, ymin, zmin), (xmax, ymax, zmax)),
                _optional_instance_attr(self, '_loft_fallback_meshes', None))
        except (AttributeError, ValueError, TypeError, RuntimeError):
            return None
        return ((float(xmin), float(ymin), float(zmin)),
                (float(xmax), float(ymax), float(zmax)))

    #: Below this longest side, a "scene" is a rounding error and framing
    #: it puts the camera microns from the origin. The same floor
    #: `load_part` already applies.
    MIN_FITTABLE_SPAN_M = 1e-5

    def fit_bounds(self, bbox_min, bbox_max) -> bool:
        """Re-frame the camera on one AABB. Orbit is left alone.

        The DeCAD failed-feature jump uses this for a single feature
        box. ``fit_scene`` is the same framing for the whole load.
        False when the box is missing or smaller than
        :data:`MIN_FITTABLE_SPAN_M`.
        """
        if bbox_min is None or bbox_max is None:
            return False
        try:
            lo = tuple(float(v) for v in bbox_min)
            hi = tuple(float(v) for v in bbox_max)
        except (TypeError, ValueError):
            return False
        if len(lo) < 3 or len(hi) < 3:
            return False
        if max(hi[i] - lo[i] for i in range(3)) <= self.MIN_FITTABLE_SPAN_M:
            return False

        if getattr(self, '_assembly_materials', None):
            self._camera.fit(lo, hi, margin=2.0, min_distance=0.05)
        else:
            self._camera.fit(lo, hi, margin=2.2, min_span=0.005)

        try:
            self.update()
        except (AttributeError, RuntimeError):
            pass
        return True

    def fit_scene(self) -> bool:
        """Re-frame the camera on everything currently loaded.

        Returns whether it framed anything: False for an empty viewport,
        for a scene whose bounding box will not compute, and for one
        smaller than :data:`MIN_FITTABLE_SPAN_M`. The UI seat's context
        menu (#386) wants a Fit row that can be greyed out rather than
        one that silently does nothing.

        **The orbit is deliberately left alone.** ``load_part`` opens
        on ``home_angles()`` once, on load. Doing it again here would
        make "Fit"
        throw away the angle the user has orbited to — every CAD
        package's Zoom to Fit keeps the view direction and changes only
        the framing, and so does this. A separate "reset view" that does
        restore the load-time orbit is a different row, and a small one;
        say the word.

        Margins match the load paths exactly rather than approximately,
        because a Fit that framed a part slightly differently from the
        way it arrived would look like a bug in one of the two.
        """
        bounds = self.scene_bounds()
        if bounds is None:
            return False
        return self.fit_bounds(*bounds)

    def clear_clip_plane(self) -> bool:
        """Drop the section clip. Returns whether one was in effect."""
        if self._clip_plane is None:
            return False
        self._clip_plane = None
        self.update()
        return True

    @property
    def clip_plane(self):
        """The half-space in effect as ``(nx, ny, nz, offset_m)``, or
        None. The normal is unit, whatever was passed in."""
        return getattr(self, '_clip_plane', None)

    def _set_clip_uniforms(self, ul) -> None:
        """``uClipPlane`` and ``uClipEnabled``, every frame.

        Written unconditionally rather than only when a clip is set: a
        uniform left over from a previous program state is exactly the
        kind of thing that survives a clear and sections the scene on the
        next unrelated frame.
        """
        from OpenGL.GL import glUniform1i, glUniform4f
        plane = self._clip_plane
        # The idle program folds uClipEnabled to a constant, so the
        # location is -1. glUniform* ignores location -1, which is also
        # why the cap uniforms upload into the idle program. The guard
        # skips a call that would change nothing.
        enabled = ul('uClipEnabled')
        if enabled != -1:
            glUniform1i(enabled, 0 if plane is None else 1)
        plane_loc = ul('uClipPlane')
        if plane_loc != -1:
            glUniform4f(plane_loc, *(plane or (0.0, 0.0, 1.0, 0.0)))

    def set_section_style(self, style: int) -> None:
        """Shaded cap (0) or outline only (1).

        SOLID and shaded-with-edges are 0. Wireframe and hidden-line
        are 1. There is no toolbar for this; the UI seat owns that.
        """
        self._section_style = int(style)
        self.update()

    def clear_highlight_face(self) -> None:
        """Drop the face emphasis.

        In an assembly this returns to whole-instance tint. In a part
        run (no instance table) it also deselects: leaving
        ``_selected_instance == 0`` would keep the whole-part tint
        that #3546 made visible (UXC MEDIUM 1 / #3548).
        ``KenformaMainWindow._clear_highlight`` calls this.
        """
        instances = getattr(self, '_assembly_instances', None) or []
        part_run = (
            not instances and getattr(self, '_part_ref', None) is not None)
        if part_run:
            if getattr(self, '_selected_instance', -1) >= 0:
                self.set_selected_instance(-1)
            elif (self._highlight_face is not None
                  or getattr(self, '_highlight_faces', ())):
                self._highlight_face = None
                self._highlight_faces = ()
                self.update()
            return
        if (self._highlight_face is not None
                or getattr(self, '_highlight_faces', ())):
            self._highlight_face = None
            self._highlight_faces = ()
            self.update()

    def set_hover_face(self, instance_idx, face=None) -> bool:
        """Pre-select the face under the cursor: U2's third level.

        Takes exactly what :meth:`set_highlight_face` takes and resolves
        it the same way — the identifier `pick_face_at` returns, an
        ``expected_attrs`` dict, a ready-made
        :class:`~kenforma.gpu.face_highlight.HighlightFace`, or None to
        clear. Returns whether a face is now hovered.

        **It does not touch the selection.** That is the whole difference
        from `set_highlight_face`, which selects the instance first: a
        cursor passing over a part must not select it, and a hover that
        moved the selection would make the two levels impossible to tell
        apart. So there is no `set_selected_instance` call here, and the
        hovered face lights on whatever part it belongs to, selected or
        not — which is the point of a pre-selection cue.

        False for a face whose geometry cannot be placed, exactly as
        above. This runs on mouse-move; it must not raise.
        """
        resolved = self._resolve_face(instance_idx, face)
        if resolved != self._hover_face:
            self._hover_face = resolved
            self.update()
        return resolved is not None

    def clear_hover_face(self) -> bool:
        """Drop the pre-selection. Returns whether one was showing —
        so a mouse-move handler can skip the repaint when nothing
        changed, which at mouse-move rate is the difference between a
        redraw per event and a redraw per change."""
        if self._hover_face is None:
            return False
        self._hover_face = None
        self.update()
        return True

    @property
    def hover_face(self):
        """The pre-selected face, or None."""
        return getattr(self, '_hover_face', None)

    def highlight_face(self):
        """The highlighted surface, or None. Read by tests and by anyone
        who wants to know whether the last pick produced one."""
        return getattr(self, '_highlight_face', None)

    def highlight_faces(self) -> tuple:
        """The highlighted face set (a feature pick), or ()."""
        return tuple(getattr(self, '_highlight_faces', ()) or ())

    def _instance_at(self, idx):
        """The PartInstance at ``idx``, or None.

        None for a part run (``idx`` is None) as well as for an index
        with no instance — both mean "no instance transform", which is
        the same answer.
        """
        if idx is None:
            return None
        instances = getattr(self, '_assembly_instances', None) or []
        idx = int(idx)
        return instances[idx] if 0 <= idx < len(instances) else None

    def _face_attrs(self, instance_idx: int, identifier):
        """``expected_attrs`` for one named face of one instance, or None.

        Goes through the same cached FaceResolver the pick used, so
        resolving a face and then highlighting it does not walk the
        feature tree twice.
        """
        inst = self._instance_at(instance_idx)
        part = getattr(inst, 'part', None)
        if part is None and instance_idx is None:
            # Part run: the one loaded part is the only thing there is.
            part = getattr(self, '_part_ref', None)
        if part is None:
            return None
        resolver = self._face_resolver(part)
        try:
            resolver._ensure()
            for ident, attrs in resolver._faces:
                if ident == identifier:
                    return attrs
        except Exception:
            # A part whose faces cannot be derived is not a reason to
            # fail a click; the whole-instance emphasis still works.
            return None
        return None

    #: The three emphasis tints, as the shader's uniforms want them.
    #: Defaults come from :mod:`kenforma.ui.theme` (selection, hover,
    #: faces). All three are settable — :meth:`set_emphasis_colors` —
    #: because a house-style override should not need a shader change.
    #: ``set_current_theme`` refreshes this dict in place.
    DEFAULT_EMPHASIS_COLORS = __import__(
        'kenforma.ui.theme', fromlist=['emphasis_rgb']
    ).emphasis_rgb()

    def set_emphasis_colors(self, **colors) -> dict:
        """Override any of ``selected_face``, ``selected_part`` and
        ``hover_face``, returning the full set now in effect.

        Each value is an ``(r, g, b)`` in 0..1. An unknown name is a
        ValueError rather than a silent no-op: a colour that does not
        take is a UI bug that looks like a shader bug.
        """
        current = dict(getattr(self, '_emphasis_colors', None)
                       or self.DEFAULT_EMPHASIS_COLORS)
        for name, value in colors.items():
            if name not in self.DEFAULT_EMPHASIS_COLORS:
                raise ValueError(
                    f'unknown emphasis colour {name!r}; expected one of '
                    f'{sorted(self.DEFAULT_EMPHASIS_COLORS)}')
            rgb = tuple(float(c) for c in value)
            if len(rgb) != 3:
                raise ValueError(f'{name} needs three components, got {rgb}')
            current[name] = rgb
        self._emphasis_colors = current
        self.update()
        return dict(current)

    @property
    def emphasis_colors(self) -> dict:
        """The three tints in effect."""
        return dict(getattr(self, '_emphasis_colors', None)
                    or self.DEFAULT_EMPHASIS_COLORS)

    def _set_theme_uniforms(self, ul) -> None:
        """Sky gradient and ground-grid colours from the live theme."""
        from kenforma.ui.theme import current_theme
        theme = current_theme()
        cached = getattr(self, '_theme_uniform_cache', None)
        if cached is None or cached[0] is not theme:
            cached = (
                theme,
                theme.rgb01('gradient_top'),
                theme.rgb01('gradient_bottom'),
                theme.rgb01('grid_minor'),
                theme.rgb01('grid_major'),
            )
            self._theme_uniform_cache = cached
        _name, top, bottom, minor, major = cached
        glUniform3f(ul('uSkyTop'), *top)
        glUniform3f(ul('uSkyBottom'), *bottom)
        glUniform3f(ul('uGridMinor'), *minor)
        glUniform3f(ul('uGridMajor'), *major)

    def _set_highlight_uniforms(self, ul) -> None:
        """Send both emphasis surfaces and the tints, every frame.

        Sent unconditionally, like the brick samplers and for the same
        reason: a uniform that is only written on some frames is one that
        holds a stale surface on the others. With no face set this writes
        kind 0, which every arm of the shader's test reads as "nothing is
        on it".

        The hover slot is the same description under a different prefix —
        same resolver, same surface test — so there is one way to
        describe a face here and not two. Multi-tint uniforms (list,
        flag, derived colours) go out the same way so a leftover
        multi-selection cannot stick after a click that cleared it.
        """
        from kenforma.gpu.face_highlight import (HOVERED, NO_FACE, SELECTED,
                                                 tolerance_m)
        _glUniform1i = _HOST_NS['glUniform1i']
        _glUniform1f = _HOST_NS['glUniform1f']
        _glUniform3f = _HOST_NS['glUniform3f']
        _glUniform1iv = _HOST_NS['glUniform1iv']

        tol = float(tolerance_m(self.pick_depth_scale()))
        # A face set (a feature pick) also fills the single selected slot
        # with its first face, so every `uHighlightKind == 0` arm in
        # shaders.py reads "a face is resolved" without a shader edit;
        # onHighlightedFace then lights the whole set.
        face_set = getattr(self, '_highlight_faces', ()) or ()
        for slot, attr in ((SELECTED, '_highlight_face'),
                           (HOVERED, '_hover_face')):
            face = getattr(self, attr, None)
            if face is None and slot == SELECTED and face_set:
                face = face_set[0]
            face = face or NO_FACE
            u = face.uniforms_for(slot)
            _glUniform1i(ul(f'u{slot}Kind'), u[f'u{slot}Kind'])
            _glUniform3f(ul(f'u{slot}Origin'), *u[f'u{slot}Origin'])
            _glUniform3f(ul(f'u{slot}Axis'), *u[f'u{slot}Axis'])
            _glUniform1f(ul(f'u{slot}Radius'), u[f'u{slot}Radius'])
            _glUniform1f(ul(f'u{slot}Angle'), u[f'u{slot}Angle'])
            _glUniform1f(ul(f'u{slot}Tol'), tol)

        # The feature-pick face set (#4256 FU(b)): always the full array,
        # padded with kind 0, so a shorter set cannot leave a longer one's
        # tail lit. Element-wise for the vec3/float arrays.
        from kenforma.gpu.face_highlight import (HIGHLIGHT_SET,
                                                 MAX_HIGHLIGHT_FACES,
                                                 highlight_set_uniforms)
        us = highlight_set_uniforms(getattr(self, '_highlight_faces', ()))
        hs = HIGHLIGHT_SET
        _glUniform1i(ul(f'u{hs}Count'), us[f'u{hs}Count'])
        _glUniform1iv(ul(f'u{hs}Kind'), MAX_HIGHLIGHT_FACES,
                      np.asarray(us[f'u{hs}Kind'], dtype=np.int32))
        for i in range(MAX_HIGHLIGHT_FACES):
            _glUniform3f(ul(f'u{hs}Origin[{i}]'), *us[f'u{hs}Origin'][i])
            _glUniform3f(ul(f'u{hs}Axis[{i}]'), *us[f'u{hs}Axis'][i])
            _glUniform1f(ul(f'u{hs}Radius[{i}]'), us[f'u{hs}Radius'][i])
            _glUniform1f(ul(f'u{hs}Angle[{i}]'), us[f'u{hs}Angle'][i])

        colors = self.emphasis_colors
        _glUniform3f(ul('uSelFaceColor'), *colors['selected_face'])
        _glUniform3f(ul('uSelPartColor'), *colors['selected_part'])
        _glUniform3f(ul('uHoverFaceColor'), *colors['hover_face'])

        from kenforma.ui.emphasis import MAX_MULTI_SELECTED, multi_emphasis_rgb
        derived = multi_emphasis_rgb(colors['selected_face'],
                                     colors['selected_part'])
        _glUniform3f(ul('uMultiFaceColor'), *derived['multi_face'])
        _glUniform3f(ul('uMultiPartColor'), *derived['multi_part'])
        lst = list(getattr(self, '_selected_list', ()) or ())
        n = min(len(lst), MAX_MULTI_SELECTED)
        _glUniform1i(ul('uSelectedCount'), n)
        _glUniform1i(ul('uMultiEmphasis'),
                     1 if getattr(self, '_multi_emphasis', False) else 0)
        padded = (lst[:n] + [-1] * MAX_MULTI_SELECTED)[:MAX_MULTI_SELECTED]
        _glUniform1iv(ul('uSelectedList'), MAX_MULTI_SELECTED,
                      np.asarray(padded, dtype=np.int32))

    def get_selected_instance_name(self) -> 'Optional[str]':
        """Return the name of the currently selected PartInstance, or None."""
        idx = self._selected_instance
        if 0 <= idx < len(getattr(self, '_assembly_instances', [])):
            inst = self._assembly_instances[idx]
            if inst is not None:
                return inst.name
        return None

    def set_selected_instance_count(self, n: int) -> None:
        """How many instances the current selection holds.

        ``set_selected_instance`` sets this to 0 or 1. A box that
        grabbed several writes the real count afterwards, so the next
        rubber-band stays instance-grab. Filter-bar Auto only
        (#533 / #536). Multi-tint is :meth:`set_selected_list` /
        :meth:`set_multi_emphasis`.
        """
        try:
            self._selected_instance_count = max(0, int(n))
        except (TypeError, ValueError):
            self._selected_instance_count = 0

    def set_selected_list(self, indices) -> None:
        """The instances that share the multi-tint.

        Not the filter-bar count and not the latest chrome.
        ``set_selected_instance`` still writes those. Empty or a
        single index is the single-select list; the shader only uses
        this when :meth:`set_multi_emphasis` is on. Caps at
        :data:`~kenforma.ui.emphasis.MAX_MULTI_SELECTED`.
        """
        from kenforma.ui.emphasis import MAX_MULTI_SELECTED

        out = []
        seen = set()
        for idx in indices or ():
            try:
                i = int(idx)
            except (TypeError, ValueError):
                continue
            if i < 0 or i in seen:
                continue
            seen.add(i)
            out.append(i)
            if len(out) >= MAX_MULTI_SELECTED:
                break
        if out == getattr(self, '_selected_list', None):
            return
        self._selected_list = out
        self.update()

    def set_multi_emphasis(self, on) -> None:
        """True when more than one face or instance is selected.

        Drives the derived multi-tint. Does not change
        ``_selected_instance_count`` (Auto / #533).
        """
        flag = bool(on)
        if flag == getattr(self, '_multi_emphasis', False):
            return
        self._multi_emphasis = flag
        self.update()

    def _box_selected_instance_count(self) -> int:
        """How many instances the window currently holds as selected.

        Prefers the count the window wrote. Falls back to "the tint
        is one" so a click that only went through
        ``set_selected_instance`` still opens the face filter.
        """
        count = getattr(self, '_selected_instance_count', None)
        if count is not None:
            try:
                return int(count)
            except (TypeError, ValueError):
                pass
        idx = getattr(self, '_selected_instance', -1)
        return 1 if idx is not None and int(idx) >= 0 else 0

    def set_box_filter(self, mode) -> None:
        """Pin the rubber-band to Auto / Instances / Faces.

        Chrome, not a tint. ``auto`` is #533. ``faces`` names faces
        of every instance without first selecting one.
        """
        from kenforma.ui.box_select import normalize_filter

        self._box_filter = normalize_filter(mode)

    def _box_filter_mode(self) -> str:
        from kenforma.ui.box_select import normalize_filter

        return normalize_filter(getattr(self, '_box_filter', None))

    # ── Box-select ────────────────────────────────────────────────────────────

    def _drag_exceeds_click(self, pos) -> bool:
        """True when ``pos`` is past the click-vs-drag tolerance."""
        press = self._press_pos
        if press is None:
            return False
        dx = pos.x() - press.x()
        dy = pos.y() - press.y()
        return dx * dx + dy * dy > self._CLICK_VS_DRAG_TOLERANCE_PX_SQ

    def _ensure_box_band(self):
        """The rubber-band overlay, created on the first left-drag.

        A child QWidget, not a GL draw, so growing the rectangle does
        not re-trace the scene. Mouse-transparent: the GL widget keeps
        the drag. SketchOverlay is a sibling on top of the same parent;
        this one is raised so the band is visible over the sketches.
        """
        band = getattr(self, '_box_band', None)
        if band is not None:
            return band
        try:
            from PyQt6.QtWidgets import QWidget
            from PyQt6.QtGui import QPainter, QPen, QColor
            from PyQt6.QtCore import QRect
        except ImportError:
            return None

        class _Band(QWidget):
            def __init__(self, parent):
                super().__init__(parent)
                self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
                self._rect = QRect()
                self._crossing = False
                self._lasso = []
                self.hide()

            def set_band(self, x0, y0, x1, y1):
                from kenforma.ui.box_select import is_crossing
                self._lasso = []
                self._crossing = is_crossing(x0, x1)
                self._rect = QRect(int(min(x0, x1)), int(min(y0, y1)),
                                   int(abs(x1 - x0)), int(abs(y1 - y0)))
                self.show()
                self.update()

            def set_lasso(self, points):
                from kenforma.ui.box_select import is_crossing
                self._rect = QRect()
                xs = [p.x() for p in points]
                self._crossing = is_crossing(xs[0], xs[-1]) if len(xs) >= 2 else False
                self._lasso = [(int(p.x()), int(p.y())) for p in points]
                self.show()
                self.update()

            def clear_band(self):
                self._rect = QRect()
                self._lasso = []
                self._crossing = False

            def paintEvent(self, _event):
                if box_select_overlay_geometry(self) is None:
                    return
                if self._lasso and len(self._lasso) >= 2:
                    p = QPainter(self)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    if self._crossing:
                        pen = QPen(QColor(80, 200, 120, 220), 1,
                                   Qt.PenStyle.DashLine)
                    else:
                        pen = QPen(QColor(80, 160, 230, 220), 1,
                                   Qt.PenStyle.SolidLine)
                    p.setPen(pen)
                    from PyQt6.QtGui import QPolygon
                    from PyQt6.QtCore import QPoint
                    p.drawPolyline(QPolygon([QPoint(x, y) for x, y in self._lasso]))
                    return
                if self._rect.isNull() or self._rect.width() < 1 \
                        or self._rect.height() < 1:
                    return
                p = QPainter(self)
                p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                if self._crossing:
                    pen = QPen(QColor(80, 200, 120, 220), 1,
                               Qt.PenStyle.DashLine)
                    fill = QColor(80, 200, 120, 40)
                else:
                    pen = QPen(QColor(80, 160, 230, 220), 1,
                               Qt.PenStyle.SolidLine)
                    fill = QColor(80, 160, 230, 40)
                p.setPen(pen)
                p.setBrush(fill)
                p.drawRect(self._rect.adjusted(0, 0, -1, -1))

        try:
            band = _Band(self)
            band.resize(self.width(), self.height())
            band.raise_()
        except (AttributeError, RuntimeError, TypeError):
            return None
        self._box_band = band
        return band

    def _show_lasso_band(self, points) -> None:
        band = self._ensure_box_band()
        if band is None or not hasattr(band, 'set_lasso'):
            return
        try:
            band.set_lasso(points)
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _show_box_band(self, press, current) -> None:
        band = self._ensure_box_band()
        if band is None:
            return
        try:
            band.set_band(press.x(), press.y(), current.x(), current.y())
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _hide_box_band(self) -> None:
        """Clear the rubber-band overlay and request one overlay paint.

        Does not call ``self.update()``: that retraces the scene. The
        empty overlay paint is what erases the rectangle.
        """
        self._box_current = None
        self._lasso_points = None
        band = getattr(self, '_box_band', None)
        if band is None:
            return
        try:
            clearer = getattr(band, 'clear_band', None)
            if callable(clearer):
                clearer()
            else:
                if hasattr(band, '_rect'):
                    from PyQt6.QtCore import QRect
                    band._rect = QRect()
                if hasattr(band, '_lasso'):
                    band._lasso = []
            band.update()
            band.hide()
        except (AttributeError, RuntimeError):
            pass

    def _cancel_box_select(self) -> bool:
        """Drop an in-progress rubber-band. True when there was one."""
        active = getattr(self, '_box_current', None) is not None
        band = getattr(self, '_box_band', None)
        if not active and box_select_overlay_geometry(band) is not None:
            active = True
        if not active and band is not None:
            try:
                active = bool(band.isVisible())
            except (AttributeError, RuntimeError, TypeError):
                active = False
        if not active:
            return False
        self._hide_box_band()
        self._press_pos = None
        return True

    def keyPressEvent(self, e):
        if (Qt is not None
                and getattr(e, 'key', lambda: None)() == Qt.Key.Key_Escape
                and self._cancel_box_select()):
            try:
                e.accept()
            except (AttributeError, RuntimeError):
                pass
            return
        try:
            parent = super().keyPressEvent
        except TypeError:
            parent = None
        if callable(parent):
            parent(e)

    def _camera_for_box(self):
        """``(pos, target, fov)`` or None when the camera will not project."""
        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return None
        return pos, target, float(fov)

    def _box_targets(self):
        """Instance or face targets for the loaded scene, in widget pixels."""
        from kenforma.ui.box_select import (
            FILTER_FACES, face_targets, instance_is_drawn,
            instance_targets, selects_faces,
        )

        cam = self._camera_for_box()
        if cam is None:
            return []
        pos, target, fov = cam
        try:
            width, height = float(self.width()), float(self.height())
        except (AttributeError, TypeError):
            return []

        instances = getattr(self, '_assembly_instances', None) or []
        if instances:
            mode = self._box_filter_mode()
            if mode == FILTER_FACES:
                return self._face_targets_for_assembly(
                    pos, target, fov, width, height)
            if selects_faces(len(instances),
                             self._box_selected_instance_count(),
                             box_filter=mode):
                faces = self._face_targets_for_selected_instance(
                    pos, target, fov, width, height)
                if faces is not None:
                    return faces
            bounds = getattr(self, '_assembly_bounds', None) or []
            skip = getattr(self, '_lod_skip_instances', None)
            cache = getattr(self, '_orbit_fill_cache', None)
            # Live ids come from the orbit cache attribute, not an
            # import of kenforma.gpu.orbit_select — that import is
            # what failed Lead laptop proof on #702.
            live_ids = getattr(cache, 'live_ids', None) if cache is not None else None
            n = len(instances)
            if live_ids is not None:
                indices = (int(i) for i in live_ids if 0 <= int(i) < n)
            elif skip is not None:
                indices = (
                    i for i in range(n)
                    if not (i < len(skip) and skip[i])
                )
            else:
                indices = range(n)
            entries = []
            for i in indices:
                inst = instances[i]
                if not instance_is_drawn(inst):
                    continue
                box = bounds[i] if i < len(bounds) else None
                entries.append((i, getattr(inst, 'name', None), box))
            return instance_targets(entries, pos, target, fov, width, height)

        part = getattr(self, '_part_ref', None)
        if part is None:
            return []
        return face_targets(self._face_world_entries(part, None, None),
                            pos, target, fov, width, height)

    def _face_targets_for_selected_instance(self, pos, target, fov,
                                            width, height):
        """Projected face extents of the one selected instance, or None.

        None when the tint does not name a live part — the caller then
        falls back to instance-grab rather than emit an empty face
        list that would clear the selection as a miss.
        """
        from kenforma.ui.box_select import face_targets, instance_is_drawn

        inst = self._instance_at(getattr(self, '_selected_instance', -1))
        part = getattr(inst, 'part', None) if inst is not None else None
        if part is None:
            return None
        if not instance_is_drawn(inst):
            return []
        transform = getattr(inst, 'transform', None)
        name = getattr(inst, 'name', None)
        return face_targets(
            self._face_world_entries(part, name, transform, inst),
            pos, target, fov, width, height)

    def _face_targets_for_assembly(self, pos, target, fov, width, height):
        """Projected face extents of every loaded instance.

        The Faces filter: the box names faces without first selecting
        an instance. Same extents as a lone part / the one-instance
        Auto filter; the list is just every instance, not one.
        """
        from kenforma.ui.box_select import face_targets, instance_is_drawn

        instances = getattr(self, '_assembly_instances', None) or []
        entries = []
        for inst in instances:
            if not instance_is_drawn(inst):
                continue
            part = getattr(inst, 'part', None)
            if part is None:
                continue
            entries.extend(self._face_world_entries(
                part, getattr(inst, 'name', None),
                getattr(inst, 'transform', None), inst))
        return face_targets(entries, pos, target, fov, width, height)

    def _instance_named(self, name):
        """O(1) name → instance. Rebuilt when ``_assembly_instances`` changes."""
        if name is None:
            return None
        instances = _optional_instance_attr(self, '_assembly_instances')
        cached = _optional_instance_attr(self, '_instance_name_map')
        n = len(instances or ())
        if cached is None or cached[0] is not instances or cached[1] != n:
            built = {}
            for inst in instances or ():
                inst_name = getattr(inst, 'name', None) if inst is not None else None
                if inst_name is not None and inst_name not in built:
                    built[inst_name] = inst
            cached = (instances, n, built)
            self._instance_name_map = cached
        return cached[2].get(name)

    def _face_world_entries(self, part, instance_name, transform, inst=None):
        """``(instance_name, identifier, world_point, bbox)`` for ACTIVE faces.

        ``bbox`` is the face's world AABB, or None when the extent
        cannot be formed — the policy half then treats the face as a
        point at the origin.

        ``named_face_frame`` is unposed, so ``transform`` is composed
        with ``T_part_pose`` before the world map. Callers that already
        hold the instance pass it; otherwise the name map is O(1).
        """
        from kenforma.ui.box_select import (
            face_aabb_si, face_is_drawn, world_aabb, world_point,
        )
        if inst is None and instance_name is not None:
            inst = self._instance_named(instance_name)
        if inst is not None:
            transform = instance_pick_transform(inst)
        else:
            transform = _compose_part_pose(transform, part)

        faces = getattr(part, 'named_faces', None)
        if faces is None:
            return []
        try:
            named = list(faces())
        except (TypeError, ValueError):
            return []
        try:
            from kenforma.geometry.face_frame import named_face_frame
            from kenforma.geometry.registry import FaceNotActiveError
        except ImportError:
            return []
        out = []
        for face in named:
            identifier = getattr(face, 'identifier', None)
            if not identifier or not face_is_drawn(part, identifier):
                continue
            try:
                frame = named_face_frame(part, identifier)
            except FaceNotActiveError:
                continue
            except (TypeError, ValueError, AttributeError):
                continue
            if frame is None or getattr(frame, 'point', None) is None:
                continue
            box = face_aabb_si(part, identifier)
            if box is not None:
                box = world_aabb(box[0], box[1], transform)
            out.append((instance_name, identifier,
                        world_point(frame.point, transform), box))
        return out

    def _mask_pick_rgba(self, rgba, read_gx, read_gy, keep_mask):
        """Miss-sentinel every device pixel outside the lasso mask.

        ``keep_mask`` is ``(gx, gy, bool[gh, gw])`` from
        :func:`kenforma.ui.box_select.lasso_device_mask`, built once
        and reused for the second pass. Pixels outside the stroke
        become the miss sentinel in one array write.
        """
        import numpy as np
        from kenforma.gpu.face_pick import (
            PICK_ID_BITS_WIDE, pick_id_bits_for_count)

        out = np.array(rgba, copy=True)
        if keep_mask is None:
            return out
        try:
            mask_gx, mask_gy, mask = keep_mask
            mask = np.asarray(mask, dtype=bool)
        except (TypeError, ValueError):
            return out
        n = len(getattr(self, '_assembly_instances', None) or [])
        wide = pick_id_bits_for_count(n) == PICK_ID_BITS_WIDE
        miss = np.array(
            (255, 255, 0, 255) if wide else (255, 0, 0, 255), dtype=np.uint8)
        if (int(read_gx) == int(mask_gx) and int(read_gy) == int(mask_gy)
                and mask.shape == out.shape[:2]):
            out[~mask] = miss
            return out
        # The read and the mask share widget_rect_to_gl. A mismatch
        # still masks the overlap rather than walking pixels in Python.
        oy = int(read_gy) - int(mask_gy)
        ox = int(read_gx) - int(mask_gx)
        y0 = max(0, -oy)
        x0 = max(0, -ox)
        y1 = min(out.shape[0], mask.shape[0] - oy)
        x1 = min(out.shape[1], mask.shape[1] - ox)
        if y1 <= y0 or x1 <= x0:
            out[:] = miss
            return out
        keep = np.zeros(out.shape[:2], dtype=bool)
        keep[y0:y1, x0:x1] = mask[y0 + oy:y1 + oy, x0 + ox:x1 + ox]
        out[~keep] = miss
        return out

    def _pick_visible_for_box(self, x0, y0, x1, y1, targets, keep_mask=None):
        """What the pick-buffer saw inside the rubber-band, or None.

        None when there is no pick scene, no GL context, or the
        readback failed. The policy half then keeps the AABB occlusion
        form. A successful read — even an empty one — is pixel-accurate
        visible-only. A part run is a pick scene.

        The second pass, when the scene has a transparent body, is
        decoded on its own buffer. A housing id takes the second
        pass's depth, not the surface the first pass saw behind it.
        """
        from kenforma.ui.box_select import PickVisible

        reader = getattr(self, '_read_pick_rect', None)
        if reader is None:
            return None
        try:
            raw = reader(x0, y0, x1, y1)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        if raw is None:
            return None
        try:
            gx, gy, gw, gh, rgba = raw
        except (TypeError, ValueError):
            return None
        if keep_mask is not None:
            rgba = self._mask_pick_rgba(rgba, gx, gy, keep_mask)
        ids, faces, edges = self._visible_sets(gx, gy, gw, gh, rgba, targets)
        if (not getattr(self, '_select_through', False)
                and self._scene_has_transparent()):
            self._pick_keep_transparent = True
            try:
                raw2 = reader(x0, y0, x1, y1)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                raw2 = None
            finally:
                self._pick_keep_transparent = False
            if raw2 is not None:
                try:
                    gx2, gy2, gw2, gh2, rgba2 = raw2
                except (TypeError, ValueError):
                    gx2 = gy2 = gw2 = gh2 = rgba2 = None
                if rgba2 is not None:
                    if keep_mask is not None:
                        rgba2 = self._mask_pick_rgba(rgba2, gx2, gy2, keep_mask)
                    ids2, faces2, edges2 = self._visible_sets(
                        gx2, gy2, gw2, gh2, rgba2, targets)
                    ids = ids | ids2
                    faces = faces | faces2
                    edges = edges | edges2
        return PickVisible(instances=ids, faces=faces, edges=edges)

    def _visible_sets(self, gx, gy, gw, gh, rgba, targets):
        """Ids, faces, and edges from one pass's own depth."""
        from kenforma.gpu.face_pick import (
            instance_ids_from_rgba, pick_id_bits_for_count)
        from kenforma.ui.box_select import FILTER_EDGES

        bits = pick_id_bits_for_count(
            len(getattr(self, '_assembly_instances', None) or []))
        ids = instance_ids_from_rgba(rgba, bits=bits)
        from kenforma.ui.box_select import FaceTarget
        want_faces = any(isinstance(t, FaceTarget) for t in targets)
        faces = (self._faces_from_pick_rect(gx, gy, gw, gh, rgba)
                 if want_faces else frozenset())
        edges = frozenset()
        if self._box_filter_mode() == FILTER_EDGES:
            edges = self._edges_from_pick_rect(gx, gy, gw, gh, rgba)
        return ids, faces, edges

    def _faces_from_pick_rect(self, gx, gy, gw, gh, rgba):
        """Named faces under unique pick-buffer (instance, depth) pairs."""
        from kenforma.gpu.face_pick import (
            camera_ray, pick_id_bits_for_count, unique_pick_hits,
            world_to_local,
        )

        if not self._has_pick_scene():
            return frozenset()
        cam = getattr(self, '_camera', None)
        if cam is None:
            return frozenset()
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return frozenset()
        try:
            fb_w, fb_h = self.framebuffer_size()
            t_scale = self.pick_depth_scale()
        except (AttributeError, TypeError, ValueError):
            return frozenset()

        keys = set()
        n = len(getattr(self, '_assembly_instances', None) or [])
        bits = pick_id_bits_for_count(n)
        for idx, distance, lx, ly in unique_pick_hits(rgba, t_scale, bits=bits):
            part, transform, name = self._body_at_pick_index(idx)
            if part is None or transform is None:
                continue
            px = float(gx) + float(lx) + 0.5
            py = float(gy) + float(ly) + 0.5
            try:
                ro, rd = camera_ray(px, py, int(fb_w), int(fb_h),
                                    pos, target, float(fov),
                                    up=screen_up(cam) or (0.0, 0.0, 1.0))
                # N3: on the 8-bit pack a face within one step of the
                # plane is a cap, so it adds no face.
                if self._along_ray_is_cap(distance, ro, rd):
                    continue
                world = ro + rd * float(distance)
                local = world_to_local(world, transform)
            except (TypeError, ValueError, np.linalg.LinAlgError):
                continue
            face, _why = self._face_resolver(part).resolve(local)
            if not face:
                continue
            keys.add((name, str(face)))
        return frozenset(keys)

    def _edges_from_pick_rect(self, gx, gy, gw, gh, rgba):
        """Named edges whose projected samples match the full buffer.

        Candidate edges belong to bodies whose ids appear in this
        rectangle. A curved edge is ``curve.Value`` samples about
        every 2 px, not an 8-chord walk. A sample passes when the
        owner's id is in the 3×3 neighbourhood and the buffer depth
        is not closer than the sample by more than the footprint
        slack. A cap pixel adds nothing. The edge is kept only when
        a sample passes. No-OCC yields no segments, so no edges,
        same as a click.
        """
        from kenforma.gpu.face_pick import (
            instance_ids_from_rgba, pick_id_bits_for_count,
        )
        from kenforma.ui.box_select import visible_edge_keys

        if not self._has_pick_scene():
            return frozenset()
        cam = getattr(self, '_camera', None)
        if cam is None:
            return frozenset()
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return frozenset()
        try:
            fb_w, fb_h = self.framebuffer_size()
            t_scale = self.pick_depth_scale()
        except (AttributeError, TypeError, ValueError):
            return frozenset()
        n = len(getattr(self, '_assembly_instances', None) or [])
        bits = pick_id_bits_for_count(n)
        present = instance_ids_from_rgba(rgba, bits=bits)
        segments = []
        rect = (gx, gy, gw, gh)
        for idx in present:
            try:
                got = self._candidate_edge_segments(idx, rect)
            except TypeError:
                got = self._candidate_edge_segments(idx)
            segments.extend(got or [])
        return visible_edge_keys(
            segments, rgba, gx=gx, gy=gy, fb_w=fb_w, fb_h=fb_h,
            cam_pos=pos, cam_target=target, fov_deg=float(fov),
            t_scale=t_scale, depth_bits=self._depth_bits(), id_bits=bits,
            clip_plane=getattr(self, '_clip_plane', None))

    def _candidate_edge_segments(self, idx, gl_rect=None):
        """World samples of one body's named edges, or nothing.

        No-OCC, or a body with no solid edges, returns ``[]``. A
        test may replace this with straight ``(p0, p1)`` rows. That
        row is not live: an endpoint behind the eye drops the whole
        edge. The live path evaluates ``curve.Value`` at each
        sample, with the count chosen so the projected spacing is
        about 2 px and at least 8 samples, and skips a point that
        does not project. The screen box is still the ``Bnd_Box``.
        An edge whose projected samples miss ``gl_rect`` is left
        out before the depth test.
        """
        part, transform, name = self._body_at_pick_index(idx)
        if part is None:
            return []
        try:
            resolver = self._edge_resolver(part)
            resolver._ensure()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return []
        project = self._edge_project()
        rows = getattr(resolver, '_edges', None) or []
        out = []
        for ident, _face, _index, occ, _key in rows:
            points = _occ_edge_world_samples(occ, transform, project)
            if len(points) < 2:
                continue
            if (gl_rect is not None and project is not None
                    and not _samples_meet_gl_rect(points, project, *gl_rect)):
                continue
            out.append((int(idx), name, str(ident), tuple(points)))
        return out

    def _edge_project(self):
        """World point → GL pixels, or None when the camera is missing."""
        from kenforma.ui.box_select import project_gl

        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return None
        try:
            fb_w, fb_h = self.framebuffer_size()
        except (AttributeError, TypeError, ValueError):
            return None

        def project(point):
            return project_gl(point, pos, target, float(fov), fb_w, fb_h)

        return project

    def _edge_world_box(self, instance_name, identifier):
        """World AABB of one named edge, from its OCC ``Bnd_Box``.

        None when the edge cannot be boxed. The screen box is the
        projection of that AABB, a superset of the curve, so a window
        never keeps an edge that sticks out. No box means no proof.
        """
        part, transform = self._part_for_instance_name(instance_name)
        if part is None:
            return None
        try:
            resolver = self._edge_resolver(part)
            resolver._ensure()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        for ident, _face, _index, occ, _key in getattr(resolver, '_edges', None) or []:
            if str(ident) != str(identifier):
                continue
            return _occ_edge_world_aabb(occ, transform)
        return None

    def _part_for_instance_name(self, instance_name):
        instances = getattr(self, '_assembly_instances', None) or []
        if not instances:
            part = getattr(self, '_part_ref', None)
            if part is not None and instance_name is None:
                return part, _compose_part_pose(np.eye(4), part)
            return None, None
        for inst in instances:
            if inst is None:
                continue
            if getattr(inst, 'name', None) == instance_name:
                return (getattr(inst, 'part', None),
                        instance_pick_transform(inst))
        return None, None

    def _edge_screen_box(self, instance_name, identifier):
        """Projected widget-pixel AABB of the edge, or None.

        None when the edge has no box, or when any corner of that
        box is behind the eye. A dropped corner would shrink the
        box, so the edge is unproven (``screen_box_known`` False).
        """
        from kenforma.ui.box_select import project_edge_box

        try:
            bounds = self._edge_world_box(instance_name, identifier)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        if bounds is None:
            return None
        cam = getattr(self, '_camera', None)
        if cam is None:
            return None
        try:
            pos = cam.position()
        except TypeError:
            pos = getattr(cam, 'position', None)
        target = getattr(cam, 'target', None)
        fov = getattr(cam, 'fov', None)
        if pos is None or target is None or fov is None:
            return None
        try:
            width = float(self.width())
            height = float(self.height())
        except (AttributeError, TypeError, ValueError):
            return None
        try:
            lo, hi = bounds
        except (TypeError, ValueError):
            return None
        return project_edge_box(lo, hi, pos, target, float(fov), width, height)

    def _edge_targets_from_visible(self, visible):
        """Screen boxes for buffer-named edges. A missing box is unproven."""
        from kenforma.ui.box_select import EdgeTarget

        targets = []
        for name, ident in getattr(visible, 'edges', ()) or ():
            box = self._edge_screen_box(name, ident)
            if box is None:
                targets.append(EdgeTarget(
                    name, ident, 0.0, 0.0, 0.0, 0.0, screen_box_known=False))
            else:
                targets.append(EdgeTarget(name, ident, *box))
        return targets

    def _hit_kwargs(self):
        return {
            'select_through': bool(getattr(self, '_select_through', False)),
            'clip_plane': getattr(self, '_clip_plane', None),
        }

    def emit_box_pick(self, x0, y0, x1, y1):
        """Name what the rectangle covered and emit boxSelected.

        Returns the :class:`~kenforma.ui.box_select.BoxHit`. Faces
        when the scene is a part run, the Faces filter is on, or
        Auto has exactly one instance already selected; instances
        otherwise. A stub without the signal still gets the hit —
        the click-path tests already run the bound method against a
        stand-in.

        When the pick-buffer can be read, visibility is what that
        buffer wrote inside the rectangle. Otherwise the AABB
        occlusion form remains.
        """
        from kenforma.ui.box_select import hits as box_hits

        from kenforma.ui.box_select import selects_edges

        targets = self._box_targets()
        visible = None
        fn = getattr(self, '_pick_visible_for_box', None)
        if fn is not None:
            try:
                visible = fn(float(x0), float(y0), float(x1), float(y1),
                             targets)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                visible = None
        if selects_edges(self._box_filter_mode()):
            if visible is None:
                targets = []
            else:
                targets = self._edge_targets_from_visible(visible)
        hit = box_hits(float(x0), float(y0), float(x1), float(y1),
                       targets, visible=visible, **self._hit_kwargs())
        try:
            self.boxSelected.emit(hit)
        except (AttributeError, RuntimeError):
            pass
        return hit

    def emit_lasso_pick(self, points):
        """Name what the closed stroke covered and emit boxSelected.

        The pick read is the stroke's bounding rectangle at device-pixel
        resolution. The polygon masks that rectangle on the CPU.
        """
        from kenforma.ui.box_select import hits as box_hits

        pts = [(float(p[0]), float(p[1])) for p in points]
        if len(pts) < 3:
            return self.emit_box_pick(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1])
        from kenforma.ui.box_select import selects_edges

        targets = self._box_targets()
        visible = self._pick_visible_for_lasso(pts, targets)
        if selects_edges(self._box_filter_mode()):
            if visible is None:
                targets = []
            else:
                targets = self._edge_targets_from_visible(visible)
        hit = box_hits(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1],
                       targets, visible=visible, polygon=pts,
                       **self._hit_kwargs())
        try:
            self.boxSelected.emit(hit)
        except (AttributeError, RuntimeError):
            pass
        return hit

    def _pick_visible_for_lasso(self, points, targets):
        """Bounding-rectangle read, masked by one boolean grid.

        The mask is built once and reused for the transparent second
        pass. It is not a Python loop over device pixels.
        """
        from kenforma.ui.box_select import lasso_device_mask

        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        try:
            dpr = float(self.devicePixelRatioF())
            widget_h = float(self.height())
            fb_w, fb_h = self.framebuffer_size()
            keep = lasso_device_mask(points, widget_h, dpr, fb_w, fb_h)
        except (AttributeError, TypeError, ValueError):
            keep = None
        return self._pick_visible_for_box(
            min(xs), min(ys), max(xs), max(ys), targets, keep_mask=keep)

    def set_lasso(self, on) -> None:
        """Freehand stroke instead of a rectangle. Chrome, not a file edit."""
        self._lasso = bool(on)

    def set_select_through(self, on) -> None:
        """When on, a box or lasso also selects what is hidden behind the front."""
        self._select_through = bool(on)

    # ── Mouse interaction ─────────────────────────────────────────────────────

    def set_trackpad_right_drag_orbit(self, enabled: bool) -> None:
        """Toggle View → Trackpad Orbit mode (Right-drag orbits, Shift+Right pans)."""
        self._trackpad_right_drag_orbit = bool(enabled)

    def trackpad_right_drag_orbit(self) -> bool:
        """True when Trackpad Orbit (Right-Drag) mode is enabled."""
        return bool(_optional_instance_attr(
            self, '_trackpad_right_drag_orbit', False))

    def mousePressEvent(self, e: QMouseEvent):
        self._last_mouse = e.pos()
        self._mouse_btn  = e.button()
        action = camera_drag_for(
            e.button(),
            _modifiers_of(e),
            right_drag_orbit=bool(_optional_instance_attr(
                self, '_trackpad_right_drag_orbit', False)),
        )
        self._camera_drag = action
        # Track for click-vs-drag detection. Alt+left is orbit, so it
        # must not leave a press position that release would pick or
        # box-select.
        if e.button() == Qt.MouseButton.LeftButton and action is None:
            self._press_pos = e.pos()
            self._box_current = None
            self._lasso_points = [e.pos()] if getattr(self, '_lasso', False) else None
        else:
            self._press_pos = None
            self._lasso_points = None

    def mouseMoveEvent(self, e: QMouseEvent):
        if self._mouse_btn is None:
            return
        dx  = e.pos().x() - self._last_mouse.x()
        dy  = e.pos().y() - self._last_mouse.y()
        self._last_mouse = e.pos()

        recorded = _optional_instance_attr(
            self, '_camera_drag', _CAMERA_DRAG_UNSET)
        if recorded is _CAMERA_DRAG_UNSET:
            action = camera_drag_for(
                self._mouse_btn,
                _modifiers_of(e),
                right_drag_orbit=bool(_optional_instance_attr(
                    self, '_trackpad_right_drag_orbit', False)),
            )
        else:
            action = recorded
        if action == 'orbit':
            # Drag right → scene rotates right about world +Z.
            # Drag down → scene tips toward you (top tilts away).
            # Increasing azimuth moves the eye toward −X. At Front that
            # is screen-left, so the scene turns right.
            self._camera.orbit(dx * 0.4, dy * 0.4)
        elif action == 'pan':
            # Drag right with pan → view shifts right (target moves left).
            # OrbitCamera.pan adds (right * dx) to target, so flip both signs.
            self._camera.pan(-dx, -dy)
        else:
            # Left-drag is box-select. It does not move the camera. The
            # overlay paints the rectangle; the scene is not retraced.
            if (self._mouse_btn == Qt.MouseButton.LeftButton
                    and self._press_pos is not None
                    and self._drag_exceeds_click(e.pos())):
                self._box_current = e.pos()
                if getattr(self, '_lasso', False):
                    pts = getattr(self, '_lasso_points', None)
                    if pts is None:
                        pts = [self._press_pos]
                        self._lasso_points = pts
                    pts.append(e.pos())
                    self._show_lasso_band(pts)
                else:
                    self._show_box_band(self._press_pos, e.pos())
            return

        self.update()
        if getattr(self, '_overlay', None):
            self._overlay.update()

    def mouseReleaseEvent(self, e: QMouseEvent):
        was_btn = self._mouse_btn
        drag = _optional_instance_attr(self, '_camera_drag', None)
        orbiting = drag == 'orbit'
        if orbiting:
            self.use_loft_orbit_program(False)
        self._mouse_btn = None
        self._camera_drag = None
        if drag in ('orbit', 'pan'):
            KenformaGLViewport.end_dense_interactive_paint(self)
        # Click-vs-drag detection: if it was a left-click and the cursor
        # barely moved between press and release, treat as a pick.
        # Past the tolerance is a box-select: the rectangle, not the
        # pixel under the cursor. Alt+left is orbit for the whole
        # gesture, including a click that barely moved.
        if (was_btn == Qt.MouseButton.LeftButton
                and self._press_pos is not None
                and not orbiting):
            if self._drag_exceeds_click(e.pos()):
                press = self._press_pos
                pts = getattr(self, '_lasso_points', None)
                if getattr(self, '_lasso', False) and pts and len(pts) >= 3:
                    self.emit_lasso_pick([(p.x(), p.y()) for p in pts])
                else:
                    self.emit_box_pick(press.x(), press.y(),
                                       e.pos().x(), e.pos().y())
            else:
                # One pick pass, not two. emit_face_pick already renders
                # the pick pass and reads the pixel back, and its result
                # carries the instance index pick_at would have returned
                # — so calling pick_at as well would render the same
                # frame a second time to learn the same number.
                #
                # Nothing called this before, so faceSelected never fired
                # from a real click: the widget could resolve a face and
                # had no caller. The mate gesture is on the other end of
                # that signal.
                result = self.emit_face_pick(e.pos().x(), e.pos().y())
                self.set_selected_instance(result.instance_index)
        self._hide_box_band()
        self._press_pos = None

    def _refresh_overlay(self) -> None:
        overlay = getattr(self, '_overlay', None)
        if overlay is not None:
            overlay.update()

    def _log_wheel_pose(self, dy: float) -> None:
        """One pose line per wheel event, only when debug is on.

        ``KENFORMA_GL_DEBUG`` is read once for the process, same as the
        resident-texture log. Off, this returns before formatting.
        WARNING, not INFO: with the default logging config only
        WARNING and above reach stderr through ``logging.lastResort``.
        """
        if not _gl_debug_enabled():
            return
        import logging
        cam = self._camera
        w, h = self.framebuffer_size()
        eye = cam.position()
        tgt = cam.target
        logging.getLogger('kenforma.gl').warning(
            'kenforma.gl: wheel dy=%.6g az=%.6g el=%.6g dist=%.6g '
            'target=(%.6g,%.6g,%.6g) eye=(%.6g,%.6g,%.6g) '
            'size=%dx%d fov=%.6g',
            float(dy), cam.azimuth, cam.elevation, cam.distance,
            float(tgt[0]), float(tgt[1]), float(tgt[2]),
            float(eye[0]), float(eye[1]), float(eye[2]),
            int(w), int(h), cam.fov,
        )

    def _centre_surface_gap(self):
        """Eye-to-hit distance at the centre framebuffer pixel, or None.

        One extra 1×1 pick, used only when the cursor pick misses, so
        a dolly toward the bbox centre still stops short of the front
        face. The widget position is the inverse of ``_pick_gl_pixel``
        for pixel ``(fb_w // 2, fb_h // 2)`` — the centre pixel, which
        is not ``(width/2, height/2)`` after the top-left flip.
        """
        try:
            dpr = float(self.devicePixelRatioF())
            widget_h = float(self.height())
            fb_w, fb_h = self.framebuffer_size()
        except (AttributeError, TypeError, ValueError):
            return None
        if dpr <= 0.0 or widget_h < 1.0 or int(fb_w) < 1 or int(fb_h) < 1:
            return None
        gx = int(fb_w) // 2
        gy = int(fb_h) // 2
        mx = (gx + 0.5) / dpr
        my = widget_h - 1.0 - (gy + 0.5) / dpr
        hit = self.cursor_hit_point(mx, my)
        if hit is None:
            return None
        try:
            eye = self._camera._eye_f64()
        except AttributeError:
            eye = np.asarray(self._camera.position(), dtype=np.float64)
        gap = float(np.linalg.norm(
            np.asarray(hit, dtype=np.float64) - np.asarray(eye, dtype=np.float64)))
        if not math.isfinite(gap) or gap <= 1e-12:
            return None
        return gap

    def _wheel_cursor_anchor(self, event):
        """``(anchor, surface_gap)`` for one zoom-in.

        A cursor hit re-anchors the dolly on that point. A miss picks
        the centre pixel once and returns that gap so the target dolly
        scales the remaining gap, not the orbit radius. A centre miss
        too (far empty space) leaves the gap unset, and one notch
        stays ``0.9x``.
        """
        xy = _wheel_widget_xy(event)
        hit = None
        if xy is not None:
            try:
                hit = self.cursor_hit_point(xy[0], xy[1])
            except (AttributeError, TypeError, ValueError, RuntimeError):
                hit = None
        if hit is not None:
            return hit, None
        try:
            gap = self._centre_surface_gap()
        except (AttributeError, TypeError, ValueError, RuntimeError):
            gap = None
        return None, gap

    def _on_wheel_settled(self) -> None:
        """Clear burst wheel-anchor cache and restore full-quality idle paint."""
        self._wheel_anchor_cache = None
        try:
            KenformaGLViewport.end_dense_interactive_paint(self)
        except (AttributeError, RuntimeError, TypeError):
            self._dense_paint_interacting = False

    def _arm_wheel_settle_timer(self) -> None:
        """Start or restart the 150 ms wheel-burst settle timer (safe in stubs)."""
        timer = _optional_instance_attr(self, '_wheel_settle_timer', None)
        if timer is None:
            try:
                from PyQt6.QtCore import QCoreApplication, QTimer
                if QCoreApplication.instance() is None:
                    return
                # Parent to self so the timer is destroyed with the widget and
                # __new__ test stubs (without QObject.__init__) cleanly skip it.
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(
                    lambda: KenformaGLViewport._on_wheel_settled(self)
                )
                self._wheel_settle_timer = timer
            except (ImportError, RuntimeError, TypeError):
                return
        try:
            timer.start(_WHEEL_SETTLE_MS)
        except (AttributeError, RuntimeError, TypeError):
            pass

    def wheelEvent(self, e: QWheelEvent):
        dx, dy = _wheel_axis_deltas(e)
        mods = e.modifiers()

        # Enter interactive LOD on wheel bursts and arm the 150 ms settle timer.
        if dx != 0 or dy != 0:
            try:
                KenformaGLViewport.begin_dense_interactive_paint(self)
            except (AttributeError, RuntimeError, TypeError):
                pass
            KenformaGLViewport._arm_wheel_settle_timer(self)

        # Trackpad orbit: Ctrl/Alt + two-finger scroll orbits intuitively
        # without triggering Windows menu-bar Alt hijack or palm rejection.
        if mods & (Qt.KeyboardModifier.ControlModifier
                   | Qt.KeyboardModifier.AltModifier):
            if dx != 0 or dy != 0:
                self._camera.orbit(dx * 0.25, dy * 0.25)
            else:
                return
        # Two-finger trackpad pan: significant horizontal component
        # or Shift+scroll → pan instead of zoom
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            # Shift+scroll = horizontal pan (flipped to match drag-pan
            # convention: scroll right → view shifts right → target moves left)
            self._camera.pan(dx / 3.0, 0)
            self._camera.pan(0, -dy / 3.0)
        elif abs(dx) > abs(dy) * 0.3 and abs(dx) > 2:
            # Two-finger trackpad swipe (significant X component) → pan
            self._camera.pan(dx / 3.0, -dy / 3.0)
        elif abs(dy) > 0:
            # Pure vertical scroll → zoom. Scroll UP (dy > 0) = zoom IN.
            # One notch is 120 eighths of a degree; dy/120 is the notch
            # count, fractional for a trackpad or a pixel-delta wheel.
            # Zoom clamps |delta| to three notches so a 1200 angleDelta
            # is not ten steps. Zoom-in re-anchors on the cursor hit
            # (cached for the duration of a rapid wheel burst to avoid
            # per-tick CPU raymarch stalls). Zoom-out is uncapped and
            # does not pick.
            delta = dy / 120.0
            anchor = None
            surface_gap = None
            if delta > 0.0:
                cached = _optional_instance_attr(
                    self, '_wheel_anchor_cache', None
                )
                if cached is not None:
                    anchor, surface_gap = cached
                else:
                    finder = getattr(self, '_wheel_cursor_anchor', None)
                    if finder is not None:
                        anchor, surface_gap = _split_wheel_anchor(finder(e))
                        self._wheel_anchor_cache = (anchor, surface_gap)
            self._camera.zoom(delta, anchor=anchor, surface_gap=surface_gap)
        else:
            return
        self._log_wheel_pose(dy)
        self.update()
        self._refresh_overlay()
