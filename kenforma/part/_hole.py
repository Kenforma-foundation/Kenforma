"""
kenforma.part._hole
===================
Parametric hole mixin for Part — first Hole Wizard–class slice.

Adds ``Part.hole(...)``: one feature that carries type / size / thread
metadata and composes the geometry from the helpers that already exist
(        ``cut_extrude`` for simple / counterbore / countersink / Hole Wizard
        slots, ``cut_loft`` for a tapered ``countersink_slot``,
        ``thread_hole`` for tapped). Slots are a stadium
        (centre-to-centre ``length``); ``kind='advanced'`` stacks near-side
        elements and measures every stack depth from the same entry
        face. A circular countersink stamps cone angle / diameters on that
        ``cut_extrude`` so the viewport emits ``sdf_frustum`` rather than a
        shallow cylinder. It does not invent a second boolean path (Decision 9)
        and it does not mint a new feature kind — circular holes still show
        ``cut_extrude``, with the wizard fields on ``feature.params``.
"""

from __future__ import annotations

import math
from typing import Optional, Union, TYPE_CHECKING

from kenforma.constants import INCH_TO_METER
from kenforma.part._through import through_clearance_amb
from kenforma.units import Q_, degree, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferencePlane


_HOLE_PREFIX = {
    'simple':            'Hole',
    'tapped':            'Tap',
    'counterbore':       'CBore',
    'countersink':       'CSink',
    'slot':              'Slot',
    'counterbore_slot':  'CBoreSlot',
    'countersink_slot':  'CSinkSlot',
    'advanced':          'AdvHole',
}

#: Sibling-cut suffixes concatenated onto a wizard feature name.
#: ``Part.hole`` and ``Part.sae_port`` register those siblings;
#: ``kenforma.ui.feature_rename`` rewrites literals of the same
#: names. The drawing callout keeps its own role map
#: (``kenforma.drawing.autodim._hole_callout._SIBLING_ROLES``);
#: a Drawings follow-up will switch it onto this tuple.
COUNTERBORE_SUFFIX = '_counterbore'
COUNTERSINK_SUFFIX = '_countersink'
DERIVED_FEATURE_SUFFIXES: tuple[str, ...] = (
    COUNTERBORE_SUFFIX,
    COUNTERSINK_SUFFIX,
)


def derived_feature_name(base: str, suffix: str) -> str:
    """The sibling name the wizard registers for ``base``.

    ``suffix`` is one of :data:`DERIVED_FEATURE_SUFFIXES`. A rename
    of ``base`` rewrites string literals of this name and of
    ``{name}.{face}``.
    """
    if suffix not in DERIVED_FEATURE_SUFFIXES:
        raise ValueError(
            f'Unknown derived feature suffix {suffix!r}. '
            f'Use one of {DERIVED_FEATURE_SUFFIXES}.')
    return f'{base}{suffix}'


def derived_companion_names(base: str) -> tuple[str, ...]:
    """Every sibling name the wizard may register for ``base``."""
    return tuple(derived_feature_name(base, suffix)
                 for suffix in DERIVED_FEATURE_SUFFIXES)


class HoleMixin:
    """Adds ``hole`` to Part."""

    # ``hole`` is registered as a ``@register_feature`` plugin in ``kenforma/features/hole.py``.

    def _resolve_hole_spec(self, size, *, kind: str, thread: Optional[str],
                           fit: Optional[str] = None) -> dict:
        """Chart row plus ambient diameters. Custom Quantity sizes skip the chart."""
        from kenforma.hole import (
            ADVANCED_HOLE_KIND, HOLE_WIZARD_KINDS, countersink_cone,
            hole_spec,
        )

        if kind not in HOLE_WIZARD_KINDS or kind == ADVANCED_HOLE_KIND:
            raise ValueError(
                f"Unknown hole kind {kind!r}. "
                f"Use {', '.join(k for k in HOLE_WIZARD_KINDS if k != ADVANCED_HOLE_KIND)}."
            )

        u = self._units

        def _amb(inches: float) -> float:
            return float(Q_(inches, inch).to(u.length).magnitude)

        if _is_length_quantity(size):
            if kind not in ('simple', 'slot'):
                raise ValueError(
                    "A custom diameter is only valid for kind='simple' "
                    "or kind='slot'. "
                    "Pass a fastener size (M8, 1/4-20) for tapped / "
                    "counterbore / countersink."
                )
            if fit is not None and str(fit).strip() == '':
                fit = None
            if fit is not None and str(fit).strip().lower() != 'custom':
                raise ValueError(
                    "A Quantity size= accepts only an omitted fit or "
                    "fit='custom'."
                )
            dia_si = self._to_si_length(
                size, _method='Part.hole', _arg_name='size')
            dia_amb = float(Q_(dia_si, 'meter').to(u.length).magnitude)
            dia_in = dia_si / INCH_TO_METER
            return {
                'size': f'{dia_amb:g}',
                'size_token': _size_token(f'{dia_amb:g}'),
                'kind': kind,
                'standard': 'custom',
                'fit': 'custom',
                'bore_amb': dia_amb,
                'clearance_si': dia_si,
                'bore_si': dia_si,
                'thread_name': thread,
                'thread': None,
                'cbore_dia_amb': None,
                'cbore_depth_amb': None,
                'csk_dia_amb': None,
                'csk_depth_amb': None,
                'csk_angle_deg': None,
                'clearance_in': dia_in,
            }

        row = hole_spec(str(size), kind=kind, thread=thread, fit=fit)
        bore_in = row.bore_dia
        csk_depth_in = None
        if (row.kind in ('countersink', 'countersink_slot')
                and row.countersink_dia is not None):
            csk_depth_in, _, _ = countersink_cone(
                row.countersink_dia, bore_in,
                row.countersink_angle_deg or 90.0,
            )
        return {
            'size': row.size,
            'size_token': _size_token(row.size),
            'kind': row.kind,
            'standard': row.standard,
            'fit': row.fit,
            'bore_amb': _amb(bore_in),
            'clearance_si': float(row.clearance_dia * INCH_TO_METER),
            'bore_si': float(bore_in * INCH_TO_METER),
            'thread_name': (row.thread.name if row.thread is not None
                            else thread),
            'thread': row.thread,
            'cbore_dia_amb': (
                _amb(row.counterbore_dia)
                if row.counterbore_dia is not None else None),
            'cbore_depth_amb': (
                _amb(row.counterbore_depth)
                if row.counterbore_depth is not None else None),
            'csk_dia_amb': (
                _amb(row.countersink_dia)
                if row.countersink_dia is not None else None),
            'csk_depth_amb': (
                _amb(csk_depth_in) if csk_depth_in is not None else None),
            'csk_angle_deg': row.countersink_angle_deg,
            'clearance_in': row.clearance_dia,
        }

    def _hole_depths(self, plane, *, spec: dict, through: bool, depth,
                     direction: Optional[str] = None):
        """``(functional_amb, functional_si, cut_amb)``.

        Functional depth is what the caller named, or the measured
        slab thickness when ``through=True`` and ``depth`` is omitted.
        The modelled cut adds ``THROUGH_CLEARANCE_SI`` (1 mm) when
        ``through=True`` so the exit face breaks — the same
        clearance on both paths, never a half inch (#1496).
        """
        u = self._units
        if depth is None:
            if not through:
                raise ValueError(
                    "hole requires depth= when through=False. Pass a "
                    "length Quantity, or through=True to clear the slab."
                )
            depth_amb = self._measured_through_depth_amb(
                plane, direction=direction)
            depth_si = float(Q_(depth_amb, u.length).to('meter').magnitude)
        else:
            depth_si = self._to_si_length(
                depth, _method='Part.hole', _arg_name='depth')
            depth_amb = float(Q_(depth_si, 'meter').to(u.length).magnitude)

        cut_amb = depth_amb
        if through:
            # Honour the caller's (or measured) travel; add the shared
            # millimetre clearance so a through flag cannot leave a
            # membrane, and cannot bore 12.7 mm past a thin part.
            cut_amb = depth_amb + through_clearance_amb(u)
        return depth_amb, depth_si, cut_amb

    def _measured_through_depth_amb(self, plane,
                                    direction: Optional[str] = None) -> float:
        """Material under the entry face, without through-clearance.

        Same bounding-box bound ``_blind_hole_fit_warning`` uses. A
        part that has no geometry yet cannot be measured — the caller
        has to name ``depth=``. The 1 mm through-clearance is added
        by ``_hole_depths`` (and by ``thread_hole`` when composing a
        tapped hole) so both through paths share one overshoot.
        ``direction=`` / a flipped plane look the other way along
        the plane's axis.
        """
        from kenforma.geometry import sketch_plane_frame

        frame = sketch_plane_frame(plane)
        u = self._units
        if frame is None:
            raise ValueError(
                "hole(through=True) needs depth= when the entry plane "
                "is not one sketch_plane_frame can place."
            )
        axis = max(range(3), key=lambda i: abs(frame.normal[i]))
        if abs(frame.normal[axis]) < 0.5:
            raise ValueError(
                "hole(through=True) needs depth= on a plane that is "
                "not axis-aligned — thickness cannot be read from the box."
            )
        cut_dir = self._entry_cut_direction(plane, direction)
        lo, hi = self._unposed_bbox_si()
        if lo == (0.0, 0.0, 0.0) and hi == (0.0, 0.0, 0.0):
            raise ValueError(
                "hole(through=True) needs depth= before any solid exists "
                "to measure. Build the body first, or pass depth=."
            )
        entry_si = frame.origin[axis]
        far_si = lo[axis] if cut_dir.startswith('-') else hi[axis]
        available_si = abs(entry_si - far_si)
        return float(Q_(available_si, 'meter').to(u.length).magnitude)

    def _countersink_viewport_params(self, spec: dict) -> dict:
        """Cone fields the GLSL compiler needs on the countersink cut."""
        u = self._units
        extra = {
            'hole_kind': 'countersink',
            'hole_diameter_si': spec['bore_si'],
            'hole_countersink_modelled': True,
        }
        if spec.get('csk_dia_amb') is not None:
            extra['hole_countersink_dia_si'] = float(
                Q_(spec['csk_dia_amb'], u.length).to('meter').magnitude)
            extra['hole_countersink_angle_deg'] = spec['csk_angle_deg']
        if spec.get('csk_depth_amb') is not None:
            extra['hole_countersink_depth_si'] = float(
                Q_(spec['csk_depth_amb'], u.length).to('meter').magnitude)
        return extra

    def _cut_hole_circle(self, plane, cx, cy, radius_amb, depth_amb, *,
                         name: str, hole_role: str,
                         extra: Optional[dict] = None,
                         direction: Optional[str] = None):
        u = self._units
        sk_name = f'{name}_sk'
        cut_dir = self._entry_cut_direction(plane, direction)

        radius = Q_(radius_amb, u.length)

        @self.sketch(plane, name=sk_name)
        def _hole_sk(sk):
            o = sk.point(Q_(cx, u.length), Q_(cy, u.length),
                         name=f'{name}_ctr')
            circ = sk.circle(o, radius, name=f'{name}_circ')
            # A free circle is 3 DOF (centre + radius). fixed_point
            # alone clears the runner warning; entity_dof still sees
            # the radius column. Pin both, as cut_plate does (#2711).
            sk.constrain(sk.fixed_point(o), sk.radius(circ) == radius)
            return sk

        node = self.cut_extrude(
            _hole_sk,
            depth=Q_(depth_amb, u.length),
            direction=cut_dir,
            name=name,
        )
        node.params['hole_role'] = hole_role
        if extra:
            node.params.update(extra)
        return node

    def _stamp_hole_params(self, node, *, spec: dict, through: bool,
                           depth_si: float, extra: Optional[dict] = None
                           ) -> None:
        node.params['hole_kind'] = spec['kind']
        node.params['hole_size'] = spec['size']
        node.params['hole_standard'] = spec['standard']
        node.params['hole_fit'] = spec['fit']
        node.params['hole_diameter_si'] = spec['bore_si']
        node.params['hole_clearance_si'] = spec['clearance_si']
        node.params['hole_through'] = bool(through)
        node.params['hole_blind'] = not bool(through)
        node.params['hole_depth_si'] = float(depth_si)
        thread = spec.get('thread')
        if thread is not None:
            node.params.setdefault('thread_spec', thread.name)
            node.params.setdefault('thread_standard', thread.standard)
            node.params.setdefault(
                'thread_major_si', float(thread.major_dia * INCH_TO_METER))
            node.params.setdefault(
                'thread_minor_si', float(thread.minor_dia * INCH_TO_METER))
            node.params.setdefault(
                'thread_pitch_si', float(thread.pitch * INCH_TO_METER))
        elif spec.get('thread_name'):
            node.params.setdefault('thread_spec', spec['thread_name'])
        if spec.get('cbore_dia_amb') is not None:
            node.params['hole_counterbore_dia_si'] = float(
                Q_(spec['cbore_dia_amb'], self._units.length).to('meter').magnitude)
            node.params['hole_counterbore_depth_si'] = float(
                Q_(spec['cbore_depth_amb'], self._units.length).to('meter').magnitude)
        if spec.get('csk_dia_amb') is not None:
            node.params['hole_countersink_dia_si'] = float(
                Q_(spec['csk_dia_amb'], self._units.length).to('meter').magnitude)
            node.params['hole_countersink_angle_deg'] = spec['csk_angle_deg']
        if extra:
            node.params.update(extra)
        node.params.setdefault('hole_role', 'bore')

    def _resolve_hole_entry(self, plane, center, *, face, at):
        """``face`` / ``at`` are aliases for ``plane`` / ``center``."""
        if face is not None:
            if plane is not None:
                raise TypeError(
                    "Part.hole accepts plane= or face=, not both."
                )
            plane = face
        if at is not None:
            if center is not None:
                raise TypeError(
                    "Part.hole accepts center= or at=, not both."
                )
            center = at
        if plane is not None and not _is_reference_plane(plane):
            plane = self.plane_from_face(plane)
        return plane, center

    def _slot_length_angle(self, length, angle):
        """``(length_si, length_amb, angle_deg, angle_rad)`` for a slot."""
        from kenforma.hole import SLOT_HOLE_KINDS

        if length is None:
            raise ValueError(
                "hole(kind='slot') requires length= (centre-to-centre). "
                f"Slot kinds: {', '.join(SLOT_HOLE_KINDS)}."
            )
        length_si = self._to_si_length(
            length, _method='Part.hole', _arg_name='length')
        if length_si <= 0.0:
            raise ValueError('hole length must be greater than 0.')
        u = self._units
        length_amb = float(Q_(length_si, 'meter').to(u.length).magnitude)
        if angle is None:
            return length_si, length_amb, 0.0, 0.0
        if hasattr(angle, 'to') and hasattr(angle, 'magnitude'):
            angle_rad = float(angle.to('radian').magnitude)
            angle_deg = float(angle.to('degree').magnitude)
        else:
            angle_deg = float(angle)
            angle_rad = math.radians(angle_deg)
        return length_si, length_amb, angle_deg, angle_rad

    def _cut_slot_hole(
        self, plane, center, *, kind, spec, through, depth_si,
        cut_depth_amb, cut_dir, feature_name, length, angle,
        hand, left_handed,
    ) -> 'FeatureNode':
        from kenforma.geometry.hole_slot import require_occ_for_slots

        if hand is not None or left_handed is not None:
            raise ValueError(
                "hand= / left_handed= is only valid for kind='tapped'. "
                "Simple / counterbore / countersink holes are not threads."
            )
        length_si, length_amb, angle_deg, angle_rad = self._slot_length_angle(
            length, angle)
        require_occ_for_slots()
        cx, cy = self._extract_center(center, _method='Part.hole')
        u = self._units
        depth_amb = float(Q_(depth_si, 'meter').to(u.length).magnitude)
        layers, taper = self._slot_fit_layers(kind, spec, depth_amb)
        self._refuse_if_slot_cut_misses(
            plane, cx, cy, length_si, angle_rad,
            layers_amb=layers, taper_amb=taper, direction=cut_dir,
        )

        extra_slot = {
            'hole_slot_length_si': float(length_si),
            'hole_slot_angle_deg': float(angle_deg),
        }
        if kind == 'counterbore_slot':
            self._cut_hole_slot(
                plane, cx, cy, spec['cbore_dia_amb'] / 2.0, length_amb,
                spec['cbore_depth_amb'], angle_rad,
                name=derived_feature_name(feature_name, COUNTERBORE_SUFFIX),
                hole_role='counterbore',
                direction=cut_dir,
            )
        elif kind == 'countersink_slot':
            # Real conical-sided frustum-stadium, not a prism of the
            # large-end stadium. hole_role stays slot_countersink so
            # STEP does not take the circular MakeCone path.
            self._cut_hole_slot_taper(
                plane, cx, cy,
                spec['csk_dia_amb'] / 2.0, spec['bore_amb'] / 2.0,
                length_amb, spec['csk_depth_amb'], angle_rad,
                name=derived_feature_name(feature_name, COUNTERSINK_SUFFIX),
                hole_role='slot_countersink',
                extra=self._countersink_viewport_params(spec),
                direction=cut_dir,
            )

        bore_radius_amb = spec['bore_amb'] / 2.0
        bore = self._cut_hole_slot(
            plane, cx, cy, bore_radius_amb, length_amb,
            cut_depth_amb, angle_rad,
            name=feature_name,
            hole_role='slot',
            direction=cut_dir,
        )
        extra = dict(extra_slot)
        if kind == 'countersink_slot':
            viewport = self._countersink_viewport_params(spec)
            viewport.pop('hole_kind', None)
            extra.update(viewport)
        self._stamp_hole_params(
            bore, spec=spec, through=through, depth_si=depth_si,
            extra=extra)
        self._rebuild_face_registry()
        return bore

    def _cut_hole_slot(
        self, plane, cx, cy, radius_amb, length_amb, depth_amb, angle_rad, *,
        name: str, hole_role: str,
        extra: Optional[dict] = None,
        direction: Optional[str] = None,
    ):
        u = self._units
        cut_dir = self._entry_cut_direction(plane, direction)
        sketch = self._register_slot_sketch(
            plane, cx, cy, radius_amb, length_amb, angle_rad, name)
        node = self.cut_extrude(
            sketch,
            depth=Q_(depth_amb, u.length),
            direction=cut_dir,
            name=name,
        )
        node.params['hole_role'] = hole_role
        if extra:
            node.params.update(extra)
        return node

    def _cut_hole_slot_taper(
        self, plane, cx, cy, radius_start_amb, radius_end_amb,
        length_amb, depth_amb, angle_rad, *,
        name: str, hole_role: str,
        extra: Optional[dict] = None,
        direction: Optional[str] = None,
    ):
        """Conical-sided stadium: loft the large end to the bore end."""
        cut_dir = self._entry_cut_direction(plane, direction)
        start = self._register_slot_sketch(
            plane, cx, cy, radius_start_amb, length_amb, angle_rad, name)
        far = self._plane_shifted_along_cut(plane, depth_amb, cut_dir)
        end = self._register_slot_sketch(
            far, cx, cy, radius_end_amb, length_amb, angle_rad,
            f'{name}_end')
        node = self.cut_loft(start, end, name=name)
        node.params['hole_role'] = hole_role
        if extra:
            node.params.update(extra)
        return node

    def _register_slot_sketch(
        self, plane, cx, cy, radius_amb, length_amb, angle_rad, name,
    ):
        u = self._units
        radius = Q_(radius_amb, u.length)
        half = length_amb / 2.0
        ca = math.cos(angle_rad)
        sa = math.sin(angle_rad)
        px, py = -sa, ca
        c1x, c1y = cx - half * ca, cy - half * sa
        c2x, c2y = cx + half * ca, cy + half * sa
        t1x, t1y = c1x + radius_amb * px, c1y + radius_amb * py
        t2x, t2y = c2x + radius_amb * px, c2y + radius_amb * py
        b1x, b1y = c1x - radius_amb * px, c1y - radius_amb * py
        b2x, b2y = c2x - radius_amb * px, c2y - radius_amb * py
        left_start = Q_(math.degrees(angle_rad) + 90.0, degree)
        right_start = Q_(math.degrees(angle_rad) - 90.0, degree)
        sweep = 180.0 * degree

        @self.sketch(plane, name=f'{name}_sk')
        def _slot_sk(sk):
            c1 = sk.point(Q_(c1x, u.length), Q_(c1y, u.length),
                          name=f'{name}_c1')
            c2 = sk.point(Q_(c2x, u.length), Q_(c2y, u.length),
                          name=f'{name}_c2')
            top1 = sk.point(Q_(t1x, u.length), Q_(t1y, u.length),
                            name=f'{name}_t1')
            top2 = sk.point(Q_(t2x, u.length), Q_(t2y, u.length),
                            name=f'{name}_t2')
            bot1 = sk.point(Q_(b1x, u.length), Q_(b1y, u.length),
                            name=f'{name}_b1')
            bot2 = sk.point(Q_(b2x, u.length), Q_(b2y, u.length),
                            name=f'{name}_b2')
            sk.line(top2, top1, name=f'{name}_top')
            sk.line(bot1, bot2, name=f'{name}_bot')
            left = sk.arc(c1, radius, left_start, sweep, name=f'{name}_left')
            right = sk.arc(c2, radius, right_start, sweep, name=f'{name}_right')
            sk.constrain(
                sk.fixed_point(c1), sk.fixed_point(c2),
                sk.fixed_point(top1), sk.fixed_point(top2),
                sk.fixed_point(bot1), sk.fixed_point(bot2),
                sk.radius(left) == radius,
                sk.radius(right) == radius,
            )
            return sk

        return _slot_sk

    def _plane_shifted_along_cut(self, plane, depth_amb, direction):
        """Entry plane copied and moved along the cut by ``depth_amb``.

        Used so a countersink loft's small end sits at the sink
        depth measured from the same entry face.
        """
        from kenforma.geometry.sketch_frame import (
            SketchPlaneFrame, sketch_plane_frame,
        )
        from kenforma.part import ReferencePlane

        frame = sketch_plane_frame(plane)
        if frame is None:
            raise ValueError(
                "countersink_slot needs an entry plane "
                "sketch_plane_frame can place."
            )
        depth_si = float(
            Q_(depth_amb, self._units.length).to('meter').magnitude)
        cut_dir = self._entry_cut_direction(plane, direction)
        sign = -1.0 if cut_dir.startswith('-') else 1.0
        ox, oy, oz = frame.origin
        nx, ny, nz = frame.normal
        shifted = SketchPlaneFrame(
            (ox + sign * depth_si * nx,
             oy + sign * depth_si * ny,
             oz + sign * depth_si * nz),
            frame.ax_x, frame.ax_y, frame.normal,
        )
        inner = getattr(plane, 'plane', plane)
        offset = (
            shifted.origin[0] * shifted.normal[0]
            + shifted.origin[1] * shifted.normal[1]
            + shifted.origin[2] * shifted.normal[2]
        )
        return ReferencePlane(
            name=self._auto_name('Plane'),
            plane=inner,
            offset=float(offset),
            frame=shifted,
            flipped=bool(getattr(plane, 'flipped', False)),
            source_face=getattr(plane, 'source_face', None),
        )

    def _refuse_if_slot_cut_misses(
        self, plane, cx, cy, length_si, angle_rad, *,
        layers_amb, taper_amb=None, direction=None,
    ):
        """Refuse when the 3D cut (stack / taper) leaves the entry face."""
        from kenforma.geometry.hole_slot import (
            refuse_if_slot_misses_face, slot_cut_volume_uvd_si,
        )

        u = self._units

        def _si(value):
            return float(Q_(value, u.length).to('meter').magnitude)

        cx_si = _si(cx)
        cy_si = _si(cy)
        layers = [(_si(radius), _si(depth)) for radius, depth in layers_amb]
        taper = None
        if taper_amb is not None:
            taper = (_si(taper_amb[0]), _si(taper_amb[1]), _si(taper_amb[2]))
        refuse_if_slot_misses_face(
            self, plane,
            slot_cut_volume_uvd_si(
                cx_si, cy_si, length_si, angle_rad, layers, taper=taper),
            direction=direction,
        )

    def _slot_fit_layers(self, kind, spec, depth_amb):
        """Bore + counterbore / countersink layers for the 3D fit check."""
        layers = [(spec['bore_amb'] / 2.0, 0.0),
                  (spec['bore_amb'] / 2.0, depth_amb)]
        taper = None
        if kind == 'counterbore_slot' and spec.get('cbore_dia_amb') is not None:
            layers.extend((
                (spec['cbore_dia_amb'] / 2.0, 0.0),
                (spec['cbore_dia_amb'] / 2.0, spec['cbore_depth_amb']),
            ))
        elif kind == 'countersink_slot' and spec.get('csk_dia_amb') is not None:
            layers.extend((
                (spec['csk_dia_amb'] / 2.0, 0.0),
                (spec['bore_amb'] / 2.0, spec['csk_depth_amb']),
            ))
            taper = (
                spec['csk_dia_amb'] / 2.0,
                spec['bore_amb'] / 2.0,
                spec['csk_depth_amb'],
            )
        return layers, taper

    def _advanced_pocket_only(self, index, n_elements, item) -> bool:
        return (
            index < n_elements - 1
            and item['kind'] in (
                'counterbore', 'countersink',
                'counterbore_slot', 'countersink_slot',
            )
            and not item.get('through')
            and item.get('depth') is None
        )

    def _validate_advanced_stack_element(
        self, plane, center, item, *, index, n_elements, cut_dir, angle,
    ):
        """Every per-element refusal, with no cut and no auto-name."""
        from kenforma.hole import SLOT_HOLE_KINDS

        elem_kind = item['kind']
        spec = self._resolve_hole_spec(
            item['size'], kind=elem_kind,
            thread=item.get('thread'), fit=item.get('fit'))
        pocket_only = self._advanced_pocket_only(index, n_elements, item)
        self._extract_center(center, _method='Part.hole')
        depth_si = None
        if not pocket_only:
            _depth_amb, depth_si, _cut = self._hole_depths(
                plane, spec=spec, through=bool(item.get('through')),
                depth=item.get('depth'), direction=cut_dir)
        if elem_kind not in SLOT_HOLE_KINDS:
            return
        length_si, _length_amb, _angle_deg, angle_rad = (
            self._slot_length_angle(
                item.get('length'), item.get('angle', angle)))
        if pocket_only:
            layers, taper = self._stack_pocket_fit_layers(elem_kind, spec)
        else:
            depth_amb = float(
                Q_(depth_si, 'meter').to(self._units.length).magnitude)
            layers, taper = self._slot_fit_layers(elem_kind, spec, depth_amb)
        cx, cy = self._extract_center(center, _method='Part.hole')
        self._refuse_if_slot_cut_misses(
            plane, cx, cy, length_si, angle_rad,
            layers_amb=layers, taper_amb=taper, direction=cut_dir,
        )

    def _stack_pocket_fit_layers(self, kind, spec):
        if kind == 'counterbore_slot':
            radius_amb = spec['cbore_dia_amb'] / 2.0
            depth_amb = spec['cbore_depth_amb']
            return ((radius_amb, 0.0), (radius_amb, depth_amb)), None
        radius_amb = spec['csk_dia_amb'] / 2.0
        bore_amb = spec['bore_amb'] / 2.0
        depth_amb = spec['csk_depth_amb']
        return (
            ((radius_amb, 0.0), (bore_amb, depth_amb)),
            (radius_amb, bore_amb, depth_amb),
        )

    def _cut_advanced_hole(
        self, plane, center, *, stack, through, depth, thread, hand,
        left_handed, direction, name, fit, length, angle,
    ) -> 'FeatureNode':
        """Stack near-side elements, each depth from the same entry face."""
        from kenforma.geometry.hole_slot import require_occ_for_slots
        from kenforma.hole import HOLE_KINDS, SLOT_HOLE_KINDS

        if length is not None:
            raise ValueError(
                "length= on kind='advanced' belongs on a slot element "
                "inside stack=, not on the advanced hole itself."
            )
        if hand is not None or left_handed is not None:
            raise ValueError(
                "hand= / left_handed= is only valid for kind='tapped'. "
                "Simple / counterbore / countersink holes are not threads."
            )
        require_occ_for_slots()
        rows = list(stack or ())
        if not rows:
            raise ValueError(
                "hole(kind='advanced') requires stack= "
                "(near-to-far hole elements)."
            )
        elements = []
        for index, raw in enumerate(rows):
            if not isinstance(raw, dict):
                raise TypeError(
                    "hole(kind='advanced') stack= items must be mappings "
                    f"with kind= / size=, got {type(raw).__name__}."
                )
            item = dict(raw)
            elem_kind = (item.get('kind') or 'simple').strip().lower()
            if elem_kind not in HOLE_KINDS and elem_kind not in SLOT_HOLE_KINDS:
                raise ValueError(
                    f"Unknown hole kind {elem_kind!r}. "
                    f"Use {', '.join(HOLE_KINDS + SLOT_HOLE_KINDS)}."
                )
            item['kind'] = elem_kind
            item.setdefault('size', 'M8')
            item.setdefault('fit', fit)
            item.setdefault('thread', thread)
            item.setdefault('through', False)
            last_item = index == len(rows) - 1
            if last_item and through and 'through' not in raw:
                item['through'] = True
            if last_item and depth is not None and 'depth' not in raw:
                item['depth'] = depth
            elements.append(item)

        for index, item in enumerate(elements):
            self._validate_advanced_stack_element(
                plane, center, item, index=index,
                n_elements=len(elements), cut_dir=direction, angle=angle,
            )

        # Every stack element is cut from this same entry plane.
        # Depths are from the entry face, not sequential offsets.
        feature_name = name or self._auto_name('AdvHole')
        last = None
        dump_stack = []
        for index, item in enumerate(elements):
            elem_kind = item['kind']
            elem_name = (
                feature_name if index == len(elements) - 1
                else f'{feature_name}_{elem_kind}_{index}'
            )
            kwargs = {
                'plane': plane,
                'center': center,
                'kind': elem_kind,
                'size': item['size'],
                'through': bool(item.get('through')),
                'depth': item.get('depth'),
                'thread': item.get('thread'),
                'direction': direction,
                'name': elem_name,
                'fit': item.get('fit'),
            }
            if elem_kind in SLOT_HOLE_KINDS:
                kwargs['length'] = item['length']
                kwargs['angle'] = item.get('angle', angle)
            pocket_only = self._advanced_pocket_only(
                index, len(elements), item)
            if pocket_only:
                last = self._cut_stack_pocket(
                    plane, center, kind=elem_kind, spec=self._resolve_hole_spec(
                        item['size'], kind=elem_kind,
                        thread=item.get('thread'), fit=item.get('fit')),
                    cut_dir=direction, name=elem_name,
                    length=item.get('length'),
                    angle=item.get('angle', angle),
                )
            else:
                last = self.hole(**kwargs)
            dump_stack.append({
                'kind': elem_kind,
                'size': str(item['size']),
                'through': bool(item.get('through')),
            })
        if last is None:
            raise ValueError(
                "hole(kind='advanced') requires stack= "
                "(near-to-far hole elements)."
            )
        last.params['hole_kind'] = 'advanced'
        last.params['hole_stack'] = dump_stack
        return last

    def _cut_stack_pocket(
        self, plane, center, *, kind, spec, cut_dir, name,
        length, angle,
    ) -> 'FeatureNode':
        """Near-side counterbore / countersink: pocket only, no bore.

        Pocket depth is measured from the same entry face as the
        rest of the stack.
        """
        from kenforma.geometry.hole_slot import require_occ_for_slots
        from kenforma.hole import SLOT_HOLE_KINDS

        cx, cy = self._extract_center(center, _method='Part.hole')
        if kind in SLOT_HOLE_KINDS:
            require_occ_for_slots()
            length_si, length_amb, _angle_deg, angle_rad = (
                self._slot_length_angle(length, angle))
            if kind == 'counterbore_slot':
                radius_amb = spec['cbore_dia_amb'] / 2.0
                depth_amb = spec['cbore_depth_amb']
                self._refuse_if_slot_cut_misses(
                    plane, cx, cy, length_si, angle_rad,
                    layers_amb=((radius_amb, 0.0), (radius_amb, depth_amb)),
                    direction=cut_dir,
                )
                return self._cut_hole_slot(
                    plane, cx, cy, radius_amb, length_amb, depth_amb,
                    angle_rad, name=name, hole_role='counterbore',
                    direction=cut_dir,
                )
            radius_amb = spec['csk_dia_amb'] / 2.0
            bore_amb = spec['bore_amb'] / 2.0
            depth_amb = spec['csk_depth_amb']
            self._refuse_if_slot_cut_misses(
                plane, cx, cy, length_si, angle_rad,
                layers_amb=((radius_amb, 0.0), (bore_amb, depth_amb)),
                taper_amb=(radius_amb, bore_amb, depth_amb),
                direction=cut_dir,
            )
            return self._cut_hole_slot_taper(
                plane, cx, cy, radius_amb, bore_amb, length_amb, depth_amb,
                angle_rad, name=name, hole_role='slot_countersink',
                extra=self._countersink_viewport_params(spec),
                direction=cut_dir,
            )
        if kind == 'counterbore':
            return self._cut_hole_circle(
                plane, cx, cy, spec['cbore_dia_amb'] / 2.0,
                spec['cbore_depth_amb'],
                name=name, hole_role='counterbore', direction=cut_dir,
            )
        extra = self._countersink_viewport_params(spec)
        return self._cut_hole_circle(
            plane, cx, cy, spec['csk_dia_amb'] / 2.0,
            spec['csk_depth_amb'],
            name=name, hole_role='countersink', extra=extra,
            direction=cut_dir,
        )


def _is_reference_plane(value) -> bool:
    return (
        hasattr(value, 'plane')
        and hasattr(value, 'offset')
        and getattr(value, 'identifier', None) is None
    )


def _is_length_quantity(value) -> bool:
    return hasattr(value, 'to') and hasattr(value, 'magnitude')


def _size_token(size: str) -> str:
    return (size.replace('/', '_')
                .replace('.', '_')
                .replace(' ', '')
                .replace('#', 'n'))
