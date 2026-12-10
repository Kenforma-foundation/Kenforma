"""
kenforma.part._threads
======================
Threaded-fastener mixin for Part.

Adds four methods:

  - ``Part.thread(...)`` — modelled helical V-thread on a circular
    edge. New feature kind ``thread``. Cut or extrude.
  - ``Part.thread_hole(...)`` — tapped (female) hole. Geometric bore at
    tap-drill diameter; cosmetic-thread metadata for STEP cosmetic
    display in NX/SolidWorks/etc.
  - ``Part.thread_bolt(...)`` — male bolt geometry (head + shank +
    threaded portion). Threaded portion rendered at minor diameter
    (drawing convention); cosmetic-thread metadata for downstream
    display.
  - ``Part.cosmetic_thread(...)`` — tag an existing cylindrical face
    with the same ``thread_*`` metadata. Adds no solid and no new
    feature kind.

``thread_hole`` / ``thread_bolt`` / ``cosmetic_thread`` still do not
model the helix — they stamp spec tables. ``Part.thread`` builds the
helix. See the kenforma-author skill for the v1 limitations.

Lifted out of kenforma/part/__init__.py in the Tier 4 god-class split.
"""

from __future__ import annotations

import warnings
from typing import Optional, Union, TYPE_CHECKING

from kenforma.constants import INCH_TO_METER
from kenforma.part._through import through_clearance_amb
from kenforma.units     import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferencePlane


#: Subtractive kinds. A lone cylinder on one of these is a hole wall.
#: When the owner has two coaxial cylinders, the innermost is a pin
#: (external) and the outer is the pocket (internal).
_COSMETIC_SUBTRACTIVE_KINDS = frozenset({
    'cut_extrude', 'cut_revolve', 'cut_sweep', 'hole', 'thread_hole',
    'difference',
})
_KIND_WORDS = {
    'plane': 'planar',
    'cylinder': 'cylindrical',
}


def _cylinders_coaxial(a, b) -> bool:
    """True when two cylinder frames share an axis (either sense)."""
    ax, ay, az = a.axis
    bx, by, bz = b.axis
    if abs(ax * bx + ay * by + az * bz) < 1.0 - 1e-9:
        return False
    dx = b.point[0] - a.point[0]
    dy = b.point[1] - a.point[1]
    dz = b.point[2] - a.point[2]
    cx = dy * az - dz * ay
    cy = dz * ax - dx * az
    cz = dx * ay - dy * ax
    return (cx * cx + cy * cy + cz * cz) ** 0.5 <= 1e-9


class ThreadingMixin:
    """Adds ``cosmetic_thread`` to Part.

    ``thread``, ``thread_hole``, and ``thread_bolt`` are registered as
    ``@register_feature`` plugins in ``kenforma/features/``.
    """

    def cosmetic_thread(
        self,
        face,
        spec: str = 'M6x1',
        depth: Union[float, object] = None,
        *,
        hand: str = 'right',
        name: Optional[str] = None,
    ) -> FeatureNode:
        """Tag an existing cylindrical face with cosmetic-thread metadata.

        Adds no solid and no new feature kind. The same ``thread_*``
        keys ``thread_hole`` writes are stamped on the feature that
        owns ``face``. Internal vs external follows the face: a wall
        whose outward normal points toward the axis is a hole.

        ``face`` is a named cylindrical face or alias, resolved with
        :meth:`Part.named_face`. ``Boss1.side`` is accepted as the
        unique cylindrical wall of ``Boss1`` (``Boss1.lateral``).
        One owner carries one thread: a second tag on the same
        feature is refused even when the owner has two cylinders.

        Parameters
        ----------
        face : str or NamedFace
            Cylindrical face to tag.
        spec : str
            Thread spec (e.g. ``'M6x1'``, ``'1/4-20'``).
            ``thread_spec`` stores the canonical name (``'M6'``),
            matching ``thread_hole``; ``thread_spec_authored``
            stores the string that was passed in.
        depth : Quantity, optional
            Functional thread depth. ``None`` means through. A depth
            of zero or less, or longer than the face, is refused.
        hand : {'right', 'left'}
            Thread hand. Default ``'right'``.
        name : str, optional
            Must be omitted. The existing feature keeps its name; no
            node is created.

        Returns
        -------
        FeatureNode
            The feature that owns ``face``, after the stamp.
        """
        if name is not None:
            raise ValueError(
                'cosmetic_thread does not take name=; '
                'the existing feature keeps its name.'
            )
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.thread import thread_hand as _thread_hand
        from kenforma.thread import thread_spec as _thread_spec

        label, resolved = self._resolve_cosmetic_face(face)
        frame = named_face_frame(self, resolved.identifier)
        kind = _KIND_WORDS.get(
            getattr(frame, 'kind', None) or 'unknown',
            getattr(frame, 'kind', None) or 'unknown',
        )
        if frame is None or not frame.is_cylinder:
            raise ValueError(
                f'cosmetic_thread needs a cylindrical face; {label} is {kind}.'
            )

        node = self._cosmetic_thread_owner(resolved, label)
        existing = (
            node.params.get('thread_spec_authored')
            or node.params.get('thread_spec')
        )
        if existing:
            raise ValueError(
                f'{label} already has thread {existing}; remove it first.'
            )

        s = _thread_spec(spec)
        hand_stamp = _thread_hand(hand=hand)
        through = depth is None
        if through:
            depth_si = 0.0
        else:
            depth_si = self._to_si_length(
                depth, _method='Part.cosmetic_thread', _arg_name='depth')
            if depth_si <= 0.0:
                raise ValueError(
                    'cosmetic_thread depth must be greater than 0.'
                )
            face_len = self._cosmetic_face_length_si(resolved, node)
            if face_len is not None and depth_si > face_len + 1e-9:
                raise ValueError(
                    f'cosmetic_thread depth is longer than {label}.'
                )

        internal = self._cosmetic_thread_is_internal(
            resolved, node, frame, label=label)
        face_dia_si = 2.0 * float(frame.radius)
        if not self._cosmetic_thread_fits(s, face_dia_si, internal=internal):
            warnings.warn(
                f'{spec} does not fit {label} (Ø{self._format_face_dia_mm(face_dia_si)}).',
                UserWarning,
                stacklevel=2,
            )

        self._push_undo()

        node.params['thread_spec'] = s.name
        node.params['thread_spec_authored'] = spec
        node.params['thread_hand'] = hand_stamp
        node.params['thread_standard'] = s.standard
        node.params['thread_major_si'] = float(s.major_dia * INCH_TO_METER)
        node.params['thread_minor_si'] = float(s.minor_dia * INCH_TO_METER)
        node.params['thread_pitch_si'] = float(s.pitch * INCH_TO_METER)
        node.params['thread_depth_si'] = float(depth_si)
        node.params['thread_through'] = bool(through)
        node.params['thread_blind'] = bool(not through)
        node.params['thread_internal'] = bool(internal)
        node.params['thread_face'] = resolved.identifier
        # Presentation-only: hashing skips these keys so the solid pin
        # does not move. STEP / drawing still read the thread_* path.
        node.params['thread_cosmetic'] = True
        return node

    def _resolve_cosmetic_face(self, face):
        """``(label, NamedFace)``. ``label`` is what error strings quote."""
        if isinstance(face, str):
            label = face
            try:
                return label, self.named_face(face)
            except KeyError as err:
                if face.endswith('.side'):
                    try:
                        return label, self.named_face(face[:-5] + '.lateral')
                    except KeyError:
                        raise err
                raise
        identifier = getattr(face, 'identifier', None)
        if not identifier:
            raise TypeError(
                'cosmetic_thread(face=...) needs a named face or identifier.'
            )
        return identifier, self.named_face(identifier)

    def _cosmetic_thread_owner(self, resolved, label):
        """Feature that owns ``resolved``. Missing and ambiguous raise."""
        from kenforma.part.feature_names import (
            AmbiguousFeatureName, lookup_face_source, split_selector,
        )

        head, _rest = split_selector(resolved.identifier)
        by_stem = lookup_face_source(self, head)
        try:
            by_created = self.get_feature(resolved.created_by)
        except AmbiguousFeatureName:
            raise ValueError(
                f'cosmetic_thread cannot choose an owner for {label}.'
            ) from None
        if (
            by_stem is not None
            and by_created is not None
            and by_stem is not by_created
        ):
            raise ValueError(
                f'cosmetic_thread cannot choose an owner for {label}.'
            )
        node = by_stem or by_created
        if node is None:
            raise ValueError(
                f'cosmetic_thread cannot find the owner of {label}.'
            )
        return node

    def _cosmetic_thread_is_internal(self, face, node, frame, *, label=None) -> bool:
        """True when ``face`` is a hole wall (inward / toward the axis)."""
        occ_internal = self._cosmetic_thread_occ_internal(face)
        if occ_internal is not None:
            return occ_internal
        return self._cosmetic_thread_predicted_internal(
            face, node, frame, label=label)

    def _cosmetic_thread_occ_internal(self, face):
        """OCC convex sign: ``True`` hole, ``False`` pin, ``None`` if unknown."""
        getter = getattr(face, 'occ_face', None)
        if not callable(getter):
            return None
        try:
            occ = getter()
        except Exception:
            return None
        if occ is None:
            return None
        try:
            from kenforma.geometry.step_import import _cylinder_convex_sign
            sign = float(_cylinder_convex_sign(occ))
        except Exception:
            return None
        if sign < 0.0:
            return True
        if sign > 0.0:
            return False
        return None

    def _cosmetic_thread_predicted_internal(
            self, face, node, frame, *, label=None) -> bool:
        """Sketch-loop orientation when OCC is not available.

        An inner profile loop on an additive feature is a hole; on a
        subtractive feature it is a pin. An outer loop is the reverse.
        Two coaxial cylinders of different radii fall back to
        innermost-vs-outer. Anything else is refused rather than
        guessed (a plate with two non-coaxial holes, a counterbore).
        """
        subtractive = getattr(node, 'kind', None) in _COSMETIC_SUBTRACTIVE_KINDS
        role = self._cosmetic_thread_sketch_loop_role(node, frame)
        if role == 'inner':
            return not subtractive
        if role == 'outer':
            return subtractive
        siblings = self._cosmetic_owner_cylinders(face)
        if self._cosmetic_two_coaxial(siblings, frame):
            lo = min(float(other.radius) for _nf, other in siblings)
            this_r = float(frame.radius)
            innermost = this_r <= lo + 1e-9 * max(abs(lo), 1e-9)
            return (not subtractive) if innermost else subtractive
        quoted = label or getattr(face, 'identifier', 'face')
        raise ValueError(
            f'cosmetic_thread cannot tell whether {quoted} '
            f'is internal or external.'
        )

    def _cosmetic_thread_sketch_loop_role(self, node, frame):
        """``'inner'`` / ``'outer'`` when ``frame`` matches one sketch circle."""
        from kenforma.export.sketch_loops import classify_sketch_profile
        from kenforma.part.feature_names import lookup_sketch

        sketch_name = (getattr(node, 'params', None) or {}).get('sketch')
        sk_node = lookup_sketch(self, sketch_name)
        if sk_node is None:
            return None
        sk = (getattr(sk_node, 'params', None) or {}).get('sketch')
        if sk is None:
            return None
        try:
            groups = classify_sketch_profile(
                sk, feature=getattr(node, 'name', None) or '?')
        except Exception:
            return None
        this_r = float(frame.radius)
        inner = False
        outer = False
        for group in groups:
            if self._cosmetic_loop_radius_matches(group.outer, this_r):
                outer = True
            for hole in group.holes:
                if self._cosmetic_loop_radius_matches(hole, this_r):
                    inner = True
        if inner and not outer:
            return 'inner'
        if outer and not inner:
            return 'outer'
        return None

    @staticmethod
    def _cosmetic_loop_radius_matches(loop, radius: float) -> bool:
        circle = getattr(loop, 'circle', None)
        if not circle:
            return False
        other = float(circle[2])
        return abs(other - radius) <= 1e-9 * max(abs(radius), abs(other), 1e-9)

    def _cosmetic_owner_cylinders(self, face):
        from kenforma.geometry.face_frame import named_face_frame

        owner = getattr(face, 'created_by', None)
        found = []
        for other in self.named_faces():
            if getattr(other, 'created_by', None) != owner:
                continue
            other_frame = named_face_frame(self, other.identifier)
            if other_frame is None or not other_frame.is_cylinder:
                continue
            if getattr(other_frame, 'radius', None) is None:
                continue
            found.append((other, other_frame))
        return found

    @staticmethod
    def _cosmetic_two_coaxial(siblings, frame) -> bool:
        if len(siblings) != 2 or frame is None or frame.axis is None:
            return False
        radii = [float(other.radius) for _nf, other in siblings]
        if abs(radii[0] - radii[1]) <= 1e-9 * max(abs(radii[0]), abs(radii[1]), 1e-9):
            return False
        other_frame = next(
            (fr for _nf, fr in siblings
             if abs(float(fr.radius) - float(frame.radius))
             > 1e-9 * max(abs(float(fr.radius)), abs(float(frame.radius)), 1e-9)),
            None,
        )
        if other_frame is None or other_frame.axis is None:
            return False
        return _cylinders_coaxial(frame, other_frame)

    def _cosmetic_face_length_si(self, face, node):
        """Cylinder height in metres, or ``None`` when it cannot be told.

        A cut's ``depth_si`` can overshoot the stock, so it is not
        used as the face extent. Without OCC, only an additive
        owner's ``depth_si`` is the wall height.
        """
        getter = getattr(face, 'occ_face', None)
        if callable(getter):
            try:
                occ = getter()
            except Exception:
                occ = None
            if occ is not None:
                try:
                    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
                    adapt = BRepAdaptor_Surface(occ)
                    # Cylinder V is millimetres on the Kenforma B-rep.
                    return 1e-3 * abs(
                        float(adapt.LastVParameter())
                        - float(adapt.FirstVParameter())
                    )
                except Exception:
                    pass
        if getattr(node, 'kind', None) in _COSMETIC_SUBTRACTIVE_KINDS:
            return None
        params = getattr(node, 'params', None) or {}
        raw = params.get('depth_si')
        if raw is None:
            return None
        try:
            length = float(raw)
        except (TypeError, ValueError):
            return None
        return length if length > 0.0 else None

    @staticmethod
    def _cosmetic_thread_fits(spec, face_dia_si: float, *, internal: bool) -> bool:
        """True when the spec diameter is within 2% of the face diameter."""
        if face_dia_si <= 0.0:
            return False
        limit = 0.02 * face_dia_si
        if internal:
            minor = float(spec.minor_dia * INCH_TO_METER)
            tap = float(spec.tap_drill * INCH_TO_METER)
            return abs(minor - face_dia_si) <= limit or abs(tap - face_dia_si) <= limit
        major = float(spec.major_dia * INCH_TO_METER)
        return abs(major - face_dia_si) <= limit

    @staticmethod
    def _format_face_dia_mm(dia_si: float) -> str:
        text = f'{dia_si * 1000.0:.6f}'.rstrip('0').rstrip('.')
        return text or '0'

