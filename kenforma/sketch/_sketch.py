"""kenforma.sketch._sketch — Sketch class."""

from __future__ import annotations

import copy
import math
import sys
import uuid
import weakref
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional, Union

import numpy as np
import pint

from kenforma.color import ColorRegistry, EntityType, RenderStyle
from kenforma.units import UnitSystem, Q_, inch, meter, radian

from kenforma.sketch._base import (
    SketchPlane, Point2D, ConstraintExpr, SketchEntity, origin_from_frame,
)
from kenforma.sketch._entities_geom import (
    SketchPoint, SketchLine, SketchArc
)
from kenforma.sketch._infinite_line import SketchInfiniteLine
from kenforma.sketch._entities_curve import (
    SketchCircle, SketchConstruction, SketchCurve, SketchEllipse,
    SketchPolyline,
)
from kenforma.sketch._conic import (
    SketchConic, SketchParabola,
    refuse_conic_geometry, refuse_parabola_geometry,
)
from kenforma.sketch._style_spline import (
    SketchStyleSpline,
    coerce_degree,
    refuse_degenerate,
    too_few_points_message,
)
from kenforma.sketch._entities_text import (
    SketchText, parse_text_args, resolve_along,
)
from kenforma.sketch._entities_picture import (
    MSG_CONSTRAINT, SKETCH_READER_VERSION,
    SketchPicture, is_sketch_picture, parse_picture_args,
)
from kenforma.sketch._trim import apply_trim as _apply_trim
from kenforma.sketch._corner import (
    apply_chamfer as _apply_chamfer,
    apply_fillet as _apply_fillet,
)
from kenforma.sketch._a4 import (
    MERGE_FIRST_OWNED,
    contact_and_tangency,
    is_unresolved as is_unresolved_a4,
    merge_pair_already_coincident,
    owns_point,
    project_point_uv,
    require_curvature_pair,
    require_length_pair,
    require_point_pair,
    unwrap as unwrap_a4,
)


def _as_label_offset(at):
    """``at=(x, y)`` is a pair of length Quantities (K5 / D1)."""
    if not isinstance(at, (tuple, list)) or len(at) != 2:
        raise TypeError(
            'at= is a (x, y) offset from the measured midpoint '
            '(e.g. at=(4 * mm, 6 * mm))'
        )
    x, y = at
    for name, val in (('x', x), ('y', y)):
        if not isinstance(val, pint.Quantity):
            raise TypeError(
                f'at= {name} requires a length Quantity '
                f'(e.g. 4 * mm), got {type(val).__name__}.'
            )
        try:
            ok = val.check('[length]')
        except (pint.DimensionalityError, ValueError):
            ok = False
        if not ok:
            raise TypeError(
                f'at= {name} requires a length Quantity '
                f'(e.g. 4 * mm), got {val.dimensionality}.'
            )
    return (x, y)


def _owning_part(sketch):
    """The Part a live ``@part.sketch`` wrapper attached, if any.

    Stored as a :class:`weakref.ref` so the sketch does not pin the
    whole feature tree. A test may assign the Part directly.
    """
    raw = getattr(sketch, '_part', None)
    if isinstance(raw, weakref.ref):
        return raw()
    return raw


def _estimator_rows(expr) -> int:
    """Rows the static DOF estimator charges for one constraint.

    Most factories are one row. Pierce pins both axes of a point
    (2 DOF), same residual count as ``fixed_point`` / ``coincident``.
    """
    if getattr(expr, 'kind', None) == 'pierce':
        return 2
    return 1


def _dimension_params(*, at=None, reference=False) -> dict:
    """Optional K4 / K5 keywords stored on the constraint, not the residual."""
    params = {}
    if at is not None:
        params['at'] = _as_label_offset(at)
    if reference:
        params['reference'] = True
    return params


# Exact-string refusals for path / arc-length dimensions (Kernel A2).
EMPTY_PATH = 'empty path'
UNCONNECTED_PATH = 'non-connected/non-chained path entities'
UNSUPPORTED_ENTITY_TYPE = 'unsupported entity type'
NONPOSITIVE_LENGTH = 'nonpositive length'
ZERO_LENGTH_ENTITY = 'zero-length path entity'
_PATH_DIM_KINDS = frozenset({'path_length', 'arc_length'})


def _unwrap_path_geom(entity):
    """Construction unwrap; unresolved operands stay as themselves."""
    from kenforma.sketch._unresolved import is_unresolved_operand
    if is_unresolved_operand(entity):
        return entity
    while getattr(entity, 'underlying', None) is not None:
        nxt = entity.underlying
        if nxt is entity:
            break
        entity = nxt
    return entity


def _is_zero_length_path_geom(geom) -> bool:
    """True for a drawn zero-length line or a zero-radius arc."""
    if isinstance(geom, SketchLine):
        start, end = geom.start, geom.end
        if start is end:
            return True
        return float(start.x) == float(end.x) and float(start.y) == float(end.y)
    if isinstance(geom, SketchArc):
        return float(geom.radius) == 0.0
    return False


def _path_ends(geom):
    """Start/end points of a path segment, or None when unsupported."""
    if isinstance(geom, SketchLine):
        return (geom.start, geom.end)
    if isinstance(geom, SketchArc):
        return (geom.start, geom.end)
    return None


def _normalize_path_entities(entities):
    """Sequence form of ``sk.path_length`` operands. Empty is refused."""
    if entities is None:
        items = []
    elif isinstance(entities, (list, tuple)):
        items = list(entities)
    else:
        items = [entities]
    if not items:
        raise ValueError(EMPTY_PATH)
    return items


def _validate_path_chain(items) -> None:
    """Refuse unsupported types and a path that is not an endpoint chain."""
    from kenforma.sketch._unresolved import is_unresolved_operand
    geoms = []
    for item in items:
        geom = _unwrap_path_geom(item)
        if is_unresolved_operand(geom):
            geoms.append(None)
            continue
        if _path_ends(geom) is None:
            raise TypeError(UNSUPPORTED_ENTITY_TYPE)
        if _is_zero_length_path_geom(geom):
            raise ValueError(ZERO_LENGTH_ENTITY)
        geoms.append(geom)
    if any(geom is None for geom in geoms):
        return
    for left, right in zip(geoms, geoms[1:]):
        if set(_path_ends(left)).isdisjoint(_path_ends(right)):
            raise ValueError(UNCONNECTED_PATH)


def _require_path_dim_target(expr: ConstraintExpr):
    """Driving path / arc-length needs a positive length Quantity."""
    if expr.kind not in _PATH_DIM_KINDS:
        return
    if expr.is_reference:
        return
    raw = expr.value if expr.value is not None else expr.rhs
    if raw is None:
        raise TypeError(
            f'sk.{expr.kind} requires a length Quantity '
            f'(e.g. 30 * mm)'
        )
    if not isinstance(raw, pint.Quantity):
        raise TypeError(
            f'sk.{expr.kind} requires a length Quantity '
            f'(e.g. 30 * mm), got {type(raw).__name__}.'
        )
    try:
        metres = float(raw.to(meter).magnitude)
    except (pint.DimensionalityError, TypeError, ValueError):
        raise TypeError(
            f'sk.{expr.kind} requires a length Quantity '
            f'(e.g. 30 * mm); got a Quantity with non-length '
            f'dimensionality.'
        ) from None
    if not math.isfinite(metres) or metres <= 0.0:
        raise ValueError(NONPOSITIVE_LENGTH)


def _refuse_picture_constraint(expr) -> None:
    """Pictures are reference-only: they are not constraint operands."""
    slots = [getattr(expr, 'lhs', None), getattr(expr, 'rhs', None)]
    extra = slots[0] if isinstance(slots[0], (list, tuple)) else ()
    for item in list(slots) + list(extra):
        if is_sketch_picture(item):
            raise TypeError(MSG_CONSTRAINT)


class Sketch:
    """A 2D parametric sketch on a reference plane."""


    def __init__(
        self,
        plane:    SketchPlane = SketchPlane.XY,
        units:    Optional[UnitSystem]    = None,
        registry: Optional[ColorRegistry] = None,
        name:     str = 'sketch',
    ):
        self._plane       = plane
        self._units       = units or UnitSystem()
        self._registry    = registry or ColorRegistry()
        self._name        = name

        # Entity storage — ordered dict preserves registration order
        self._points:        dict[str, SketchPoint]       = self._Points(self.bind_origin)
        self._lines:         dict[str, SketchLine]        = {}
        self._arcs:          dict[str, SketchArc]         = {}
        self._circles:       dict[str, SketchCircle]      = {}
        self._ellipses:      dict[str, 'SketchEllipse']     = {}
        self._polylines:     dict[str, 'SketchPolyline']    = {}
        self._conics:        dict[str, SketchConic]         = {}
        self._parabolas:     dict[str, SketchParabola]      = {}
        self._style_splines: dict[str, SketchStyleSpline] = {}
        self._constructions: dict[str, SketchConstruction]= {}
        self._curves:        dict[str, SketchCurve]       = {}
        self._texts:         dict[str, SketchText]        = {}
        self._infinite_lines: dict[str, SketchInfiniteLine] = {}
        self._close_to_model_edges: list[str] = []
        self._close_to_model_validated = False
        self._pictures:      dict[str, SketchPicture]     = {}

        # All entities in registration order. Pictures live in
        # ``_pictures`` (source of truth for the drawer / save form)
        # and are also appended here so ``entities``, ``get_entity``,
        # and the overlay iterator see them. Loop walkers and the
        # geometry hash read the typed stores (``_lines``,
        # ``_polylines``, …) and never this list, so a picture cannot
        # enter a profile or a hash.
        self._entities:     list[SketchEntity]            = []

        # Accumulated constraints
        self._constraints:  list[ConstraintExpr]          = []

        # Split and extend fill this. Trim does not. A refused apply
        # restores the previous tuple via ``_snapshot``.
        self.constraint_report = ()

        # Auto-name counters
        self._counters: dict[str, int] = {
            'P': 0, 'L': 0, 'A': 0, 'C': 0, 'CL': 0, 'E': 0,
            'CN': 0, 'PB': 0, 'SS': 0, 'T': 0, 'IL': 0,
            'PIC': 0,
        }

        # Named block definitions and the instances they place.
        self._blocks: dict[str, object] = {}
        self._block_instances: list = []

        self._external_references: list = []
        self._owning_part_ref = None

        # Replace-entity ops. Written on to_dict only when set.
        self._replace_ops: list = []

        # Sketch origin point (always exists)
        self._origin = self._make_origin()

    @property
    def owning_part(self):
        """The Part that created this sketch, or None."""
        ref = getattr(self, '_owning_part_ref', None)
        return ref() if ref is not None else None

    @owning_part.setter
    def owning_part(self, part) -> None:
        self._owning_part_ref = weakref.ref(part) if part is not None else None

    def _make_origin(self) -> SketchPoint:
        """Create the implicit sketch origin point."""
        # Use Quantity-typed zero so the strict-units check accepts this
        # internal call. The ambient length unit is taken from self._units.
        zero = Q_(0.0, self._units.length)
        pt = SketchPoint(
            x=zero, y=zero,
            name='origin',
            registry=self._registry,
            units=self._units,
        )
        pt._plane = self._plane
        self._points['origin'] = pt
        self._entities.append(pt)
        return pt

    def _auto_name(self, prefix: str, taken=None) -> str:
        """Next P0 / L0 / … . Skip only names already in ``taken`` (same store)."""
        n = self._counters.get(prefix, 0)
        names = getattr(taken, 'keys', lambda: taken)()
        while names is not None and (f'{prefix}{n}' in names or f'{prefix}{n}' in ('origin', 'sk.origin')):
            n += 1
        self._counters[prefix] = n + 1
        return f'{prefix}{n}'

    def _require_point(self, value, *, _method: str, _arg_name: str) -> SketchPoint:
        """Reject anything but a ``SketchPoint`` where one is declared.

        ``sk.circle((0 * inch, 0 * inch), R)`` used to be accepted, and
        the part built: ``Disc.bottom``, ``Disc.lateral`` and ``Disc.top``
        all named, the solid correct. Then ``part.geometry_hash()`` raised
        ``AttributeError: 'tuple' object has no attribute '_x_si'``, so a
        part that looked entirely valid had **no obtainable hash** — and
        the hash is what pins a drawing to its part and drives change
        detection, so the failure surfaces far from its cause.

        All seven of this class's ``SketchPoint`` parameters took a bare
        tuple the same way; ``circle``, ``ellipse``, ``arc`` and ``line``
        all reached the same ``AttributeError``. Refusing here, where the
        author can see which argument is wrong, is the fix: the check
        belongs at the boundary, not in the hasher, which would only be
        guessing at what the tuple was meant to be.

        Kept deliberately narrow. A tuple is *not* silently converted into
        a point. A converted point would be nameless and unconstrainable,
        so it would build a sketch the solver cannot reason about — the
        same class of quiet wrongness, one step later.
        """
        from kenforma.sketch._unresolved import UnresolvedOperand
        if isinstance(value, UnresolvedOperand):
            return value
        if isinstance(value, SketchPoint):
            return value
        raise TypeError(
            f"{_method}({_arg_name}=...) requires a SketchPoint, got "
            f"{type(value).__name__}. Create the point first and pass it: "
            f"o = sk.point(0 * inch, 0 * inch, name='O'); "
            f"{_method}({_arg_name}=o, ...). A bare tuple used to be "
            f"accepted here and built a part whose geometry_hash() then "
            f"raised."
        )

    def _require_point_operand(self, value, *, _method: str, _arg_name: str):
        """``SketchPoint``, or a construction wrapper around one.

        AIDL residuals (HorizontallySymmetric / VerticallySymmetric /
        EqualPointLineDistance) unwrap ``sk.construction`` in the
        solver. The wrapper must survive this boundary so that unwrap
        still sees it. A bare tuple is still refused — same defect
        as ``_require_point``, same message.
        """
        raw = value
        while isinstance(raw, SketchConstruction):
            raw = raw.underlying
        if isinstance(raw, SketchPoint):
            return value
        return self._require_point(value, _method=_method, _arg_name=_arg_name)

    def _optional_min_gap(self, value, *, _method: str):
        """Authored sketch length, or ``None`` for the two-arg hinge.

        Paper AIDL Above / LeftOf / Taller / Inside are two-arg.
        Kenforma carries an authored length Quantity only: min-gap
        on Above / LeftOf, min size-delta on Taller, min clearance
        on Inside. A missing third argument stays two-arg — the
        length is never invented. A present argument that is not a
        length Quantity is refused (no ambient wrap).
        """
        if value is None:
            return None
        if not isinstance(value, pint.Quantity):
            raise TypeError(
                f"{_method} third argument requires a length Quantity "
                f"(e.g. 0.375 * inch), got {type(value).__name__}."
            )
        try:
            value.to(meter)
        except pint.DimensionalityError:
            raise TypeError(
                f"{_method} third argument requires a length Quantity "
                f"(e.g. 0.375 * inch); got a Quantity with non-length "
                f"dimensionality."
            ) from None
        return value

    # ── Entity constructors ───────────────────────────────────────────────────

    @property
    def origin(self) -> SketchPoint:
        """The sketch origin point (0, 0) — always exists."""
        return self._origin

    @property
    def plane(self) -> SketchPlane:
        return self._plane

    @property
    def name(self) -> str:
        return self._name

    def point(
        self,
        x: Union[float, pint.Quantity],
        y: Union[float, pint.Quantity],
        name: Optional[str] = None,
    ) -> SketchPoint:
        """Create a point in the sketch."""

        if name in ('origin', 'sk.origin'):
            raise ValueError(
                "The name 'origin' is reserved for the sketch origin. "
                "Choose another name, or constrain to sk.origin.")
        name = name or self._auto_name('P', self._points)
        if name in self._points:
            raise ValueError(f"Point '{name}' already exists in sketch")
        pt = SketchPoint(x, y, name=name,
                         registry=self._registry, units=self._units)
        pt._plane = self._plane
        self._points[name] = pt
        self._entities.append(pt)
        return pt

    #: ``sk.fixed_point(sk.origin)`` and a hand-built Fix of the origin.
    #: Same Kenforma ``ValueError`` class as the reserved-name refuse
    #: at ``sk.point(..., name='origin')`` (N2, lines 241–244).
    ORIGIN_FIXED_REFUSAL = (
        'The sketch origin cannot be fixed. It is already held at (0, 0).'
    )
    #: Generated-code reload must re-bind ``sk.origin`` by identity (#3235).
    ORIGIN_BIND_REFUSAL = (
        'Origin bind missed. Re-bind to sk.origin by identity; '
        'a name fallback is refused.'
    )

    def is_origin(self, entity) -> bool:
        """True when ``entity`` is this sketch's origin object.

        Identity only. A point that happens to sit at (0, 0), or
        one whose name is ``origin``, is not the origin.
        """
        return entity is self._origin

    def bind_origin(self, ref):
        """Re-bind a generated origin write to this sketch's origin.

        Accepts this sketch's origin object, or the write ``sk.origin``.
        Wired into ``get_entity`` and ``_points`` so a name lookup
        (``origin``, ``sk._points['origin']``, ``.get``,
        ``.setdefault``, ``.pop``) is refused — #3235, never guess
        names. The AI tool path maps the token ``origin`` to
        ``sk.origin`` by identity.
        """
        if ref is self._origin or ref == 'sk.origin':
            return self._origin
        raise ValueError(self.ORIGIN_BIND_REFUSAL)

    class _Points(dict):
        """Point table whose name lookup of ``origin`` is refused.

        The datum is held for identity (``.values()``, ``in``,
        ``.items()``) but is not a C-level dict key, so ``list()``,
        ``.keys()``, ``len()``, ``set()`` and ``dict(sk._points)``
        omit it. Generated code binds through ``sk.origin`` /
        :meth:`bind_origin`.
        """

        def __init__(self, bind_origin):
            super().__init__()
            self._bind_origin = bind_origin
            self._datum = None

        def __setitem__(self, key, value):
            if key == 'origin':
                self._datum = value
                return
            super().__setitem__(key, value)

        def __getitem__(self, key):
            if key == 'origin':
                return self._bind_origin(key)
            return super().__getitem__(key)

        def get(self, key, default=None):
            if key == 'origin':
                return self._bind_origin(key)
            return super().get(key, default)

        def setdefault(self, key, default=None):
            if key == 'origin':
                return self._bind_origin(key)
            return super().setdefault(key, default)

        def pop(self, key, *args):
            if key == 'origin':
                return self._bind_origin(key)
            return super().pop(key, *args)

        def __delitem__(self, key):
            if key == 'origin':
                self._bind_origin(key)
            super().__delitem__(key)

        def update(self, other=(), /, **kwargs):
            if isinstance(other, dict):
                pairs = list(other.items())
            else:
                pairs = list(other)
            for key, value in pairs:
                self[key] = value
            for key, value in kwargs.items():
                self[key] = value

        def clear(self):
            self._datum = None
            super().clear()

        def copy(self):
            other = type(self)(self._bind_origin)
            other._datum = self._datum
            super(type(self), other).update(super().items())
            return other

        def __contains__(self, key):
            if key == 'origin':
                return self._datum is not None
            return super().__contains__(key)

        def __bool__(self):
            # len() omits the datum, so a polyline sketch (origin
            # only) would be falsy and ``(_points or {})`` would
            # drop ``point|origin|(0,0)`` from the geometry hash.
            return self._datum is not None or super().__len__() > 0

        def values(self):
            pts = [self._datum] if self._datum is not None else []
            pts.extend(super().values())
            return pts

        def items(self):
            pairs = (
                [('origin', self._datum)] if self._datum is not None else []
            )
            pairs.extend(super().items())
            return pairs

    def line(
        self,
        start: SketchPoint,
        end:   SketchPoint,
        name:  Optional[str] = None,
    ) -> SketchLine:
        """Create a line segment between two points."""

        start = self._require_point(start, _method='sk.line',
                                    _arg_name='start')
        end   = self._require_point(end, _method='sk.line', _arg_name='end')
        name = name or self._auto_name('L', self._lines)
        if name in self._lines:
            raise ValueError(f"Line '{name}' already exists in sketch")
        ln = SketchLine(start, end, name=name,
                        registry=self._registry, units=self._units)
        self._lines[name] = ln
        self._entities.append(ln)
        return ln

    def arc(
        self,
        center:      SketchPoint,
        radius:      Union[float, pint.Quantity],
        start_angle: Union[float, pint.Quantity] = 0.0,
        sweep_angle: Union[float, pint.Quantity] = 90.0,
        name:        Optional[str] = None,
    ) -> SketchArc:
        """Create a circular arc.

        Start and end ``SketchPoint``s are derived from centre, radius,
        and the angles. They are not registered on the sketch, so an
        existing ``sk.arc`` call emits unchanged.
        """

        center = self._require_point(center, _method='sk.arc',
                                     _arg_name='center')
        name = name or self._auto_name('A', self._arcs)
        if name in self._arcs:
            raise ValueError(f"Arc '{name}' already exists in sketch")
        a = SketchArc(center, radius, start_angle, sweep_angle,
                      name=name, registry=self._registry, units=self._units)
        self._arcs[name] = a
        self._entities.append(a)
        return a

    def circle(
        self,
        center: SketchPoint,
        radius: Union[float, pint.Quantity],
        name:   Optional[str] = None,
    ) -> SketchCircle:
        """Create a full circle."""

        center = self._require_point(center, _method='sk.circle',
                                     _arg_name='center')
        name = name or self._auto_name('C', self._circles)
        if name in self._circles:
            raise ValueError(f"Circle '{name}' already exists in sketch")
        c = SketchCircle(center, radius, name=name,
                         registry=self._registry, units=self._units)
        self._circles[name] = c
        self._entities.append(c)
        return c

    def ellipse(
        self,
        center:     SketchPoint,
        semi_major: Union[float, 'pint.Quantity'],
        semi_minor: Union[float, 'pint.Quantity'],
        angle:      float = 0.0,
        name:       Optional[str] = None,
    ) -> 'SketchEllipse':
        """
        Create an ellipse.

        Parameters
        ----------
        center     : SketchPoint — centre of ellipse
        semi_major : float — half-length of major axis (ambient units)
        semi_minor : float — half-length of minor axis (ambient units)
        angle      : float — rotation of major axis from +X in degrees (default 0)
        name       : str   — optional name
        """
        center = self._require_point(center, _method='sk.ellipse',
                                     _arg_name='center')
        name = name or self._auto_name('E', self._ellipses)
        if name in self._ellipses:
            raise ValueError(f"Ellipse '{name}' already exists in sketch")
        # Strip Pint quantity from angle if AST transformer wrapped it
        import pint as _pint
        _angle = float(angle.magnitude) if isinstance(angle, _pint.Quantity) else float(angle)
        e = SketchEllipse(center, semi_major, semi_minor, _angle,
                          name=name, registry=self._registry, units=self._units)
        self._ellipses[name] = e
        self._entities.append(e)
        return e

    def conic(
        self,
        start: SketchPoint,
        end:   SketchPoint,
        apex:  SketchPoint,
        rho:   float = 0.5,
        name:  Optional[str] = None,
    ) -> SketchConic:
        """Rational quadratic Bézier from ``start`` to ``end``.

        ``apex`` is the middle control point. ``rho`` is the shoulder
        weight in ``(0, 1)``; the Bézier weight is ``rho / (1 - rho)``.
        ``rho = 0.5`` is a parabola. The three points are solver
        points. Ends take coincident and tangent.
        """
        start = self._require_point(start, _method='sk.conic',
                                    _arg_name='start')
        end = self._require_point(end, _method='sk.conic', _arg_name='end')
        apex = self._require_point(apex, _method='sk.conic',
                                   _arg_name='apex')
        refuse_conic_geometry(start, end, apex, rho, name=name)
        name = name or self._auto_name('CN', self._conics)
        if name in self._conics:
            raise ValueError(f"Conic '{name}' already exists in sketch")
        entity = SketchConic(
            start, end, apex, rho, name=name,
            registry=self._registry, units=self._units,
        )
        self._conics[name] = entity
        self._entities.append(entity)
        return entity

    def parabola(
        self,
        focus:  SketchPoint,
        vertex: SketchPoint,
        start:  SketchPoint,
        end:    SketchPoint,
        name:   Optional[str] = None,
    ) -> SketchParabola:
        """Parabola from ``focus`` and ``vertex``, trimmed ``start`` → ``end``.

        Start and end must lie on the parabola. The four points are
        solver points. Ends take coincident and tangent.
        """
        focus = self._require_point(focus, _method='sk.parabola',
                                    _arg_name='focus')
        vertex = self._require_point(vertex, _method='sk.parabola',
                                     _arg_name='vertex')
        start = self._require_point(start, _method='sk.parabola',
                                    _arg_name='start')
        end = self._require_point(end, _method='sk.parabola',
                                  _arg_name='end')
        refuse_parabola_geometry(focus, vertex, start, end, name=name)
        name = name or self._auto_name('PB', self._parabolas)
        if name in self._parabolas:
            raise ValueError(f"Parabola '{name}' already exists in sketch")
        entity = SketchParabola(
            focus, vertex, start, end, name=name,
            registry=self._registry, units=self._units,
        )
        self._parabolas[name] = entity
        self._entities.append(entity)
        return entity

    def polyline(
        self,
        points: list,
        name:   str = None,
        closed: bool = True,
    ) -> 'SketchPolyline':
        """
        Create a closed polyline from a list of (x, y) points.

        Points are in ambient units (inches or mm, as set by UnitSystem).
        Each point is a 2-tuple or 2-list of floats.

        Parameters
        ----------
        points : list of (float, float)
            Sequence of (x, y) coordinates in ambient length units.
        name   : str, optional
        closed : bool
            ``True`` (default) is a closed section. ``False`` is an
            open chain — a rib path of two or more points.

        Returns
        -------
        SketchPolyline
        """
        name = name or self._auto_name('PL', self._polylines)
        if name in self._polylines:
            raise ValueError(f"Polyline '{name}' already exists in sketch")

        # Convert each point from a Quantity to SI metres. Two valid forms:
        #   1. list of tuples of Quantities:  [(0*inch, 0*inch), (1*inch, 0*inch)]
        #   2. list of tuples × unit:         [(0, 0), (1, 0)] * inch
        #      → comes through here as a pint Quantity with shape (N, 2)
        import pint as _pint

        # Detect form 2: the whole `points` is a single Quantity (from `[...] * inch`)
        if isinstance(points, _pint.Quantity):
            mag = points.magnitude
            try:
                rows = list(mag)
            except TypeError:
                rows = mag
            unit = points.units
            # Convert via the Quantity's own units to meters
            si_pts = []
            for row in rows:
                x_q = float(row[0]) * unit
                y_q = float(row[1]) * unit
                si_pts.append((float(x_q.to('meter').magnitude),
                               float(y_q.to('meter').magnitude)))
            pl = SketchPolyline(
                si_pts, name=name, registry=self._registry,
                units=self._units, closed=closed)
            self._polylines[name] = pl
            self._entities.append(pl)
            return pl

        def _coord_to_si(v):
            if not isinstance(v, _pint.Quantity):
                raise TypeError(
                    f"Sketch.polyline expects each point to contain length "
                    f"Quantities (e.g. (0*inch, 0*inch)), or pass the whole "
                    f"list times a unit ([(0,0), (1,0)] * inch). "
                    f"Got bare {type(v).__name__}."
                )
            return float(v.to('meter').magnitude)

        si_pts = []
        for pt in points:
            x_si = _coord_to_si(pt[0])
            y_si = _coord_to_si(pt[1])
            si_pts.append((x_si, y_si))
        pl = SketchPolyline(
            si_pts, name=name, registry=self._registry,
            units=self._units, closed=closed)
        self._polylines[name] = pl
        self._entities.append(pl)
        return pl

    def style_spline(
        self,
        points,
        degree: int = 3,
        name: Optional[str] = None,
    ) -> SketchStyleSpline:
        """SolidWorks style spline: control-polygon Bezier / B-spline.

        ``degree`` is ``3``, ``5``, or ``7``. A single span is
        ``degree + 1`` control points (a Bezier). More points are a
        clamped uniform B-spline of that degree (``n`` poles give
        ``n - degree`` spans). Each control point is a sketch point
        (2 solver DOF). Ends take coincident and tangent.

        ``points`` is a sequence of ``SketchPoint``s, or the same
        Quantity coordinate forms ``sk.polyline`` accepts.
        """
        name = name or self._auto_name('SS', self._style_splines)
        if name in self._style_splines:
            raise ValueError(
                f"Style spline '{name}' already exists in sketch"
            )
        degree = coerce_degree(degree, name=name)
        parsed = self._parse_style_spline_points(points, name=name)
        if len(parsed) < degree + 1:
            raise ValueError(
                too_few_points_message(name, degree, len(parsed))
            )
        refuse_degenerate(
            np.asarray(
                [self._style_spline_si(item) for item in parsed],
                dtype=float,
            ),
            name=name,
        )
        ctrl = self._materialize_style_spline_points(parsed)
        spline = SketchStyleSpline(
            ctrl, degree, name=name,
            registry=self._registry, units=self._units,
        )
        self._style_splines[name] = spline
        self._entities.append(spline)
        return spline

    def _parse_style_spline_points(self, points, *, name: str) -> list:
        """Resolve control-point specs without creating sketch points."""
        import pint as _pint
        from kenforma.sketch._entities_geom import SketchPoint as _Pt

        if isinstance(points, _pint.Quantity):
            mag = points.magnitude
            try:
                rows = list(mag)
            except TypeError:
                rows = mag
            unit = points.units
            parsed = []
            for row in rows:
                parsed.append((float(row[0]) * unit, float(row[1]) * unit))
            return parsed

        if not isinstance(points, (list, tuple)):
            raise TypeError(
                f"sk.style_spline '{name}' expects a sequence of "
                f"SketchPoints or Quantity coordinates, got "
                f"{type(points).__name__}."
            )
        if points and all(isinstance(pt, _Pt) for pt in points):
            return list(points)

        def _coord_to_qty(v):
            if not isinstance(v, _pint.Quantity):
                raise TypeError(
                    f"sk.style_spline '{name}' expects each point to "
                    f"contain length Quantities (e.g. (0*mm, 0*mm)), "
                    f"or SketchPoints, or the whole list times a unit "
                    f"([(0, 0), (1, 0)] * mm). Got bare "
                    f"{type(v).__name__}."
                )
            return v

        parsed = []
        for pt in points:
            if isinstance(pt, _Pt):
                parsed.append(pt)
                continue
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise TypeError(
                    f"sk.style_spline '{name}' expects (x, y) Quantity "
                    f"pairs or SketchPoints."
                )
            parsed.append((_coord_to_qty(pt[0]), _coord_to_qty(pt[1])))
        return parsed

    @staticmethod
    def _style_spline_si(item) -> tuple[float, float]:
        from kenforma.sketch._entities_geom import SketchPoint as _Pt

        if isinstance(item, _Pt):
            return (float(item.x), float(item.y))
        x_q, y_q = item
        return (
            float(x_q.to('meter').magnitude),
            float(y_q.to('meter').magnitude),
        )

    def _materialize_style_spline_points(self, parsed) -> list:
        from kenforma.sketch._entities_geom import SketchPoint as _Pt

        ctrl = []
        for item in parsed:
            if isinstance(item, _Pt):
                ctrl.append(item)
            else:
                ctrl.append(self.point(item[0], item[1]))
        return ctrl

    def construction(
        self,
        entity: SketchEntity,
        name:   Optional[str] = None,
    ) -> SketchConstruction:
        """Mark an entity as construction geometry."""

        name = name or self._auto_name('CL', self._constructions)
        if name in self._constructions:
            raise ValueError(f"Construction '{name}' already exists")
        cl = SketchConstruction(entity, name=name,
                                registry=self._registry, units=self._units)
        self._constructions[name] = cl
        self._entities.append(cl)
        return cl

    def infinite_line(
        self,
        p: SketchPoint,
        dir,
        name: Optional[str] = None,
    ) -> SketchInfiniteLine:
        """Create an infinite construction line through ``p`` along ``dir``.

        ``dir`` is a ``(dx, dy)`` pair of length Quantities. The line
        is not a profile edge.
        """
        from kenforma.sketch._infinite_line import (
            MSG_DUP, parse_direction,
        )
        p = self._require_point(p, _method='sk.infinite_line', _arg_name='p')
        dir_si = parse_direction(dir)
        name = name or self._auto_name('IL', self._infinite_lines)
        if name in self._infinite_lines:
            raise ValueError(MSG_DUP.format(name=name))
        entity = SketchInfiniteLine(
            p, dir_si, name=name,
            registry=self._registry, units=self._units,
        )
        self._infinite_lines[name] = entity
        self._entities.append(entity)
        return entity

    def close_to_model(self, edges):
        """Close this open profile using projected model edges."""
        from kenforma.sketch._close_to_model import close_to_model
        return close_to_model(self, edges)

    def block(self, entities, name, insertion=None):
        """Register a named block definition.

        ``sk.block([ents], name='B', insertion=(0 * mm, 0 * mm))``
        keeps ``ents`` as the live definition. An empty list, a
        missing name, a name that is already a block, an ellipse or
        polyline, or two or more coincident points is refused. A
        single distinct point is allowed and has 2 DOF on insert.
        """
        from kenforma.sketch._blocks import define_block
        return define_block(self, entities, name, insertion=insertion)

    def insert_block(self, block, at, angle=0, scale=1):
        """Place one rigid instance of a block.

        ``sk.insert_block(blk, at=(x, y), angle=0, scale=1)`` copies
        the definition through translation and rotation. ``scale`` is
        fixed (not a DOF) and must be greater than 0. Two or more
        distinct points give 3 DOF (x, y, angle). A single distinct
        point has 2 DOF. Ellipse and polyline entities are refused.
        """
        from kenforma.sketch._blocks import insert_block
        return insert_block(self, block, at, angle=angle, scale=scale)

    def text(
        self,
        content,
        *,
        at,
        height,
        font: str = 'DejaVu Sans',
        angle=0,
        along=None,
        construction: bool = False,
        name: Optional[str] = None,
    ) -> SketchText:
        """Create sketch text whose glyph outlines are closed profiles.

        ``construction=True`` registers the entity but emits no
        extrude/cut profiles. ``along`` a sketch curve places the
        baseline on that path; a non-curve is refused.
        """
        params = parse_text_args(
            content, at, height, font, angle, along, construction,
        )
        along_name, along_path = resolve_along(params['along'], self)
        name = name or self._auto_name('T', self._texts)
        if name in self._texts:
            raise ValueError(f"Text '{name}' already exists in sketch")
        entity = SketchText(
            text=params['text'],
            at_si=params['at_si'],
            height_si=params['height_si'],
            font=params['font'],
            angle_rad=params['angle_rad'],
            name=name,
            registry=self._registry,
            units=self._units,
            along_name=along_name,
            along_path=along_path,
            construction=params['construction'],
            font_id=params['font_id'],
        )
        self._texts[name] = entity
        self._entities.append(entity)
        return entity

    def picture(
        self,
        path,
        origin,
        width,
        angle=0,
        *,
        transparency=None,
        name: Optional[str] = None,
    ) -> SketchPicture:
        """Insert a PNG/JPEG underlay on this sketch plane.

        ``origin`` is the lower-left of the unrotated image in sketch
        coordinates. ``width`` sets the image width; height follows the
        pixel aspect ratio. ``angle`` rotates about ``origin``. A bare
        number is degrees; a Quantity must have angle dimensionality.
        The picture is reference only: not a profile, not a solver
        unknown, and not exported to STEP. ``transparency`` (0 opaque
        … 1 clear) is stored only when set.

        ``path`` is a POSIX path. Relative paths resolve against the
        design file's folder. An unsaved buffer refuses with "save
        the design first". Absolute paths and paths outside that
        folder are accepted with a warning. A missing image places
        the picture with a warning and draws an outline labelled
        ``missing``.
        """
        params = parse_picture_args(
            path, origin, width, angle, transparency,
        )
        name = name or self._auto_name('PIC', self._pictures)
        if name in self._pictures:
            raise ValueError(f"Picture '{name}' already exists in sketch")
        entity = SketchPicture(
            path=params['path'],
            origin_si=params['origin_si'],
            width_si=params['width_si'],
            height_si=params['height_si'],
            angle_rad=params['angle_rad'],
            name=name,
            registry=self._registry,
            units=self._units,
            content_hash=params['content_hash'],
            pixel_size=params['pixel_size'],
            transparency=params.get('transparency'),
            placeholder=bool(params.get('missing')),
            warnings=params.get('warnings'),
        )
        self._pictures[name] = entity
        self._entities.append(entity)
        return entity

    def curve_parametric(
        self,
        x:    Callable[[float], float],
        y:    Callable[[float], float],
        t:    tuple,
        n:    int = 512,
        name: Optional[str] = None,
    ) -> SketchCurve:
        """Create a parametric curve x(t), y(t) for t ∈ [t0, t1]."""

        name = name or self._auto_name('E', self._curves)
        cv = SketchCurve(form='parametric', name=name,
                         registry=self._registry, units=self._units,
                         n=n, x_func=x, y_func=y, t_range=t)
        self._curves[name] = cv
        self._entities.append(cv)
        return cv

    def curve_explicit(
        self,
        f:    Callable[[float], float],
        x:    tuple,
        n:    int = 512,
        name: Optional[str] = None,
    ) -> SketchCurve:
        """Create an explicit curve y = f(x) for x ∈ [x0, x1]."""

        name = name or self._auto_name('E', self._curves)
        cv = SketchCurve(form='explicit', name=name,
                         registry=self._registry, units=self._units,
                         n=n, f_func=f, x_range=x)
        self._curves[name] = cv
        self._entities.append(cv)
        return cv

    def curve_implicit(
        self,
        f:    Callable[[float, float], float],
        n:    int = 512,
        name: Optional[str] = None,
    ) -> SketchCurve:
        """Create an implicit curve f(x, y) = 0."""

        name = name or self._auto_name('E', self._curves)
        cv = SketchCurve(form='implicit', name=name,
                         registry=self._registry, units=self._units,
                         n=n, g_func=f)
        self._curves[name] = cv
        self._entities.append(cv)
        return cv

    def _curve_points_to_ambient(self, points) -> np.ndarray:
        """Convert curve points to bare magnitudes in the ambient unit.

        Length arguments must be pint Quantities, the same as
        ``Sketch.polyline``'s. The two point-taking constructors now
        state one contract and enforce it one way, rather than one
        converting what the other reinterprets.

        Two spellings are accepted, both of them ``polyline``'s:

            sk.curve_points(np.array([[0.0, 0.0], [1.0, 0.0]]) * inch)
            sk.curve_points([(0.0 * inch, 0.0 * inch),
                             (1.0 * inch, 0.0 * inch)])

        **Bare numbers are refused.** They used to mean ambient units,
        which read plausibly and was the more dangerous half of the
        defect this completes: ``np.asarray(points, dtype=float)`` also
        stripped the units off a caller who *had* written
        ``np.array([[1.0, 0.0]]) * inch``, so in a millimetre sketch that
        bare ``1.0`` came back as one **millimetre** — silently wrong by
        25.4x, with nothing but pint's generic ``UnitStrippedWarning`` to
        say so. #187 fixed the stripping; requiring the Quantity closes
        the other half, so no spelling of this call is left whose unit
        you have to infer from the sketch.

        **The callable curve forms are the documented exemption**, since
        ``curve_parametric``'s ``x(t)``, ``curve_explicit``'s ``f(x)``
        and ``curve_implicit``'s ``f(x, y)`` return bare floats and a
        function cannot carry a unit. Their range tuples stay bare with
        them: making ``curve_explicit``'s domain strict while its
        function stayed bare would pair a united input against a unitless
        output, which is less coherent than either end alone.
        ``docs/tier-1.5-strict-units-design.md`` records this.
        """
        if isinstance(points, pint.Quantity):
            return np.asarray(
                points.to(self._units.length).magnitude, dtype=float)

        try:
            rows = list(points)
        except TypeError:
            raise TypeError(
                f"Sketch.curve_points expects a sequence of (x, y) points, "
                f"got {type(points).__name__}."
            ) from None

        ambient = self._units.length
        converted = []
        for row in rows:
            coordinates = []
            for coordinate in row:
                if not isinstance(coordinate, pint.Quantity):
                    raise TypeError(
                        f"Sketch.curve_points expects each point to contain "
                        f"length Quantities (e.g. (0*inch, 0*inch)), or pass "
                        f"the whole array times a unit "
                        f"(np.array([[0, 0], [1, 0]]) * inch). "
                        f"Got bare {type(coordinate).__name__}. "
                        f"The callable forms — curve_parametric, "
                        f"curve_explicit, curve_implicit — are exempt, "
                        f"because a float-returning function cannot carry a "
                        f"unit."
                    )
                coordinates.append(float(coordinate.to(ambient).magnitude))
            converted.append(coordinates)
        return np.array(converted, dtype=float)

    def curve_points(
        self,
        points: np.ndarray,
        closed: bool = False,
        name:   Optional[str] = None,
    ) -> SketchCurve:
        """Create a curve from an (n, 2) array of (x, y) points.

        Points carry units, as ``Sketch.polyline``'s do: either the whole
        array times a unit, or a sequence of pairs of Quantities. Bare
        numbers raise ``TypeError`` rather than being read as ambient
        units. The callable forms — ``curve_parametric``,
        ``curve_explicit``, ``curve_implicit`` — are exempt, because a
        float-returning function cannot carry a unit. See
        ``_curve_points_to_ambient``.
        """

        points = self._curve_points_to_ambient(points)
        name = name or self._auto_name('E', self._curves)
        cv = SketchCurve(form='points', name=name,
                         registry=self._registry, units=self._units,
                         n=len(points), points=points,
                         closed=closed)
        self._curves[name] = cv
        self._entities.append(cv)
        return cv

    def trim(self, target, pick_point):
        """Remove the portion of ``target`` that contains ``pick_point``.

        ``target`` is a line, an arc, or a circle on this sketch.
        ``pick_point`` is a ``SketchPoint``, a ``Point2D`` (SI metres),
        or a pair of length Quantities. It is projected onto the
        target and selects one span: the dangling end past the first
        or last crossing, or the middle span between two crossings.
        A circle has no end — the span between the neighbouring
        crossings becomes the part that is removed, and the rest is
        one arc.

        The target is deleted and the replacement curves take its
        place in registration order. The first piece keeps the
        target's name. Constraints on geometry this does not touch
        are kept; constraints on the removed piece are dropped or
        re-anchored. The rule, and ``plan_trim`` (the same edit
        without writing it), live in :mod:`kenforma.sketch._trim`.

        Returns the new line and arc entities in parameter order
        along the original curve.
        """
        return _apply_trim(self, target, pick_point)

    def extend(self, target, pick_point):
        """Grow the nearer end of ``target`` to the nearest boundary.

        ``target`` is a line or an arc on this sketch. A circle has
        no end. Line boundaries are infinite supporting lines; arc
        boundaries are the finite arc; circle boundaries are the
        whole circle. The rule lives in :mod:`kenforma.sketch._extend`.

        Returns the new curve. The old endpoint object is not moved.
        """
        from kenforma.sketch._extend import apply_extend
        return apply_extend(self, target, pick_point)

    def split(self, target, point, point_b=None):
        """Break ``target`` at ``point``.

        A circle needs ``point_b`` as well. The first piece keeps
        the name and is a new object. The rule lives in
        :mod:`kenforma.sketch._split`.

        Returns the new curves in parameter order.
        """
        from kenforma.sketch._split import apply_split
        return apply_split(self, target, point, point_b)

    def intersection_curve(self, face_or_body, name=None):
        """Intersect a face or body with this sketch plane.

        The resulting curves stay linked to ``face_or_body`` and
        re-derive when the model changes. The rule lives in
        :mod:`kenforma.sketch._linked`.
        """
        from kenforma.sketch._linked import intersection_curve_into
        return intersection_curve_into(self, face_or_body, name=name)

    def silhouette(self, body, name=None):
        """Project a body's silhouette onto this sketch plane.

        The resulting curves stay linked to ``body`` and re-derive
        when the model changes. The rule lives in
        :mod:`kenforma.sketch._linked`.
        """
        from kenforma.sketch._linked import silhouette_into
        return silhouette_into(self, body, name=name)

    def face_curves(self, face, u=1, v=1, name=None):
        """UV isolines of a face, projected onto this sketch plane.

        ``u`` and ``v`` are isoline counts (integers ≥ 0). Each
        isoline is trimmed to the face, so it stops at the face's
        boundary and at its holes. The curves stay linked to ``face``
        and re-derive when the model changes. The rule lives in
        :mod:`kenforma.sketch._linked`.
        """
        from kenforma.sketch._linked import face_curves_into
        return face_curves_into(self, face, u=u, v=v, name=name)

    def fillet(self, line_a, line_b, radius, name=None):
        """Trim two lines back to a tangent arc at their corner.

        ``line_a`` and ``line_b`` meet at a shared endpoint or cross.
        Both are shortened to the tangent points and a tangent arc of
        ``radius`` is inserted on the smaller wedge. Coincident
        constraints tie the arc-end points to the trim points, tangent
        constraints keep the arc against each line, and perpendicular
        constraints on two construction radii keep each trim point at
        the tangent point, so a later solve stays rounded when a
        dimension changes. Arc start and sweep stay authored
        constants, the same as every other arc. Two fillets that eat
        the wall between them become one arc, with no radius
        dimension of its own: the wall's length is the diameter.

        Returns the new arc. The maths live in
        :mod:`kenforma.sketch._corner`.
        """
        return _apply_fillet(self, line_a, line_b, radius, name=name)

    def chamfer(
        self, line_a, line_b, distance, distance2=None, angle=None, name=None,
    ):
        """Trim two lines and insert a chamfer line at their corner.

        Equal distance when ``distance2`` and ``angle`` are omitted.
        Two distances when ``distance2`` is a length. Distance along
        ``line_a`` and an angle from that line toward ``line_b`` when
        ``angle`` is an angle. A second distance and an angle together
        are refused.

        Returns the new line. The maths live in
        :mod:`kenforma.sketch._corner`.
        """
        return _apply_chamfer(
            self, line_a, line_b, distance, distance2=distance2,
            angle=angle, name=name,
        )

    def replace_entity(self, old, new):
        """Replace ``old`` with ``new`` and keep downstream references.

        Constraints, construction wrappers, block tables, and
        start / end / centre slots that named ``old`` now name
        ``new``. ``old`` is removed. The sketch origin cannot be
        replaced. ``old`` and ``new`` must be the same kind
        (after unwrapping construction). An unresolved relation
        operand may be repaired by a real entity of the kind
        each mentioning constraint expects for that slot.

        Returns ``new``. A refused call leaves the sketch
        unchanged. The rule lives in :mod:`kenforma.sketch._replace`.
        """
        from kenforma.sketch._replace import apply_replace
        return apply_replace(self, old, new)

    def check(self, tol=1e-5):
        """Detect gaps, overlaps, zero-length, and duplicate geometry.

        ``tol`` is metres (default 1e-5, 0.01 mm). Returns a list of
        :class:`~kenforma.sketch._repair.SketchIssue`.
        """
        from kenforma.sketch._repair import check as check_sketch
        return check_sketch(self, tol=tol)

    def repair(self, issues=None):
        """Fix sketch defects reported by :meth:`check`.

        A gap becomes ``sk.coincident``. A duplicate or collinear
        overlap is merged through :meth:`replace_entity`. A
        zero-length entity is removed. Returns the issues that
        were fixed.
        """
        from kenforma.sketch._repair import repair as repair_sketch
        return repair_sketch(self, issues=issues)

    # ── Constraint factory methods ────────────────────────────────────────────

    def coincident(
        self,
        a: SketchEntity,
        b: SketchEntity,
    ) -> ConstraintExpr:
        """Two points are coincident (same position)."""
        return ConstraintExpr(kind='coincident', lhs=a, rhs=b)

    def parallel(
        self,
        a: SketchLine,
        b: SketchLine,
    ) -> ConstraintExpr:
        """Two lines are parallel."""
        return ConstraintExpr(kind='parallel', lhs=a, rhs=b)

    def collinear(
        self,
        a: SketchLine,
        b: SketchLine,
    ) -> ConstraintExpr:
        """Two lines share one supporting line.

        Residual rows live in ``ConstraintBuilder._collinear``.
        Collinear preserves the drawn orientation: a pair drawn
        parallel stays parallel, and a pair drawn anti-parallel
        stays anti-parallel. The direction row is
        ``atan2(cross(dA, dB), s·dot(dA, dB) + s·ε²)`` with
        ``s = sign(dot)`` locked at build (``dot == 0`` → ``s = +1``).
        The on-line row is ``cross(dA, B.start − A.start) / n_a``
        with ``n_a = sqrt(|dA|² + ε²)``. ``ε`` keeps both rows
        finite when a line has zero length; that degeneracy
        reads OVERCONSTRAINED and does not snap the other line
        horizontal. A shared endpoint implies the on-line row,
        so that case keeps the direction row only. A non
        line-line pair is not a residual. The same line twice
        is refused.
        """
        if a is b:
            raise ValueError(
                'sk.collinear needs two distinct lines; '
                'the same line twice is not a residual'
            )
        return ConstraintExpr(kind='collinear', lhs=a, rhs=b)

    def perpendicular(
        self,
        a: SketchLine,
        b: SketchLine,
    ) -> ConstraintExpr:
        """Two lines are perpendicular."""
        return ConstraintExpr(kind='perpendicular', lhs=a, rhs=b)

    def tangent(
        self,
        a: SketchEntity,
        b: SketchEntity,
    ) -> ConstraintExpr:
        """Two curves/lines are tangent at their intersection."""
        return ConstraintExpr(kind='tangent', lhs=a, rhs=b)

    def horizontal(self, line: SketchLine) -> ConstraintExpr:
        """Line is horizontal (parallel to X axis)."""
        return ConstraintExpr(kind='horizontal', lhs=line)

    def vertical(self, line: SketchLine) -> ConstraintExpr:
        """Line is vertical (parallel to Y axis)."""
        return ConstraintExpr(kind='vertical', lhs=line)

    def symmetric(
        self,
        a:     SketchEntity,
        b:     SketchEntity,
        about: SketchLine,
    ) -> ConstraintExpr:
        """Two entities are symmetric about a line."""
        return ConstraintExpr(kind='symmetric', lhs=a, rhs=b,
                              params={'about': about})

    def horizontally_symmetric(
        self,
        a: SketchPoint,
        b: SketchPoint,
    ) -> ConstraintExpr:
        """Two points are horizontally symmetric (AIDL ``HorizontallySymmetric``).

        ``HorizontallySymmetric(A, B)`` mirrors A and B across
        the sketch v-axis (Kenforma Y-axis / ``x=0``):
        ``ax + bx = 0`` and ``ay = by``. Mixed / line /
        circle / unary / valued / three-arg forms are not
        this residual (``solve_aidl`` refuses; no AABB
        invent). An about-line is not invented — that is
        ``sk.symmetric``. AIDL emit of this kind stays
        skipped — ``HorizontallySymmetric()`` is not
        invented from Kenforma ``sk.symmetric``.
        """
        a = self._require_point_operand(
            a, _method='sk.horizontally_symmetric', _arg_name='a')
        b = self._require_point_operand(
            b, _method='sk.horizontally_symmetric', _arg_name='b')
        return ConstraintExpr(kind='horizontally_symmetric', lhs=a, rhs=b)

    def vertically_symmetric(
        self,
        a: SketchPoint,
        b: SketchPoint,
    ) -> ConstraintExpr:
        """Two points are vertically symmetric (AIDL ``VerticallySymmetric``).

        ``VerticallySymmetric(A, B)`` mirrors A and B across
        the sketch h-axis (Kenforma X-axis / ``y=0``):
        ``ay + by = 0`` and ``ax = bx``. Mixed / line /
        circle / unary / valued / three-arg forms are not
        this residual (``solve_aidl`` refuses; no AABB
        invent). An about-line is not invented — that is
        ``sk.symmetric``. AIDL emit of this kind stays
        skipped — ``VerticallySymmetric()`` is not
        invented from Kenforma ``sk.symmetric``.
        """
        a = self._require_point_operand(
            a, _method='sk.vertically_symmetric', _arg_name='a')
        b = self._require_point_operand(
            b, _method='sk.vertically_symmetric', _arg_name='b')
        return ConstraintExpr(kind='vertically_symmetric', lhs=a, rhs=b)

    def concentric(
        self,
        a: Union[SketchCircle, SketchArc],
        b: Union[SketchCircle, SketchArc],
    ) -> ConstraintExpr:
        """Two circles/arcs share the same center."""
        return ConstraintExpr(kind='concentric', lhs=a, rhs=b)

    def length(
        self,
        line: SketchLine,
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Length constraint on a line — use with == for dimensional constraint.

        ``reference=True`` (K4) is measured, not solved. ``at=(x, y)``
        (K5 / D1) stores the label offset and never enters the residual.
        """
        return ConstraintExpr(
            kind='length', lhs=line,
            params=_dimension_params(at=at, reference=reference),
        )

    def distance(
        self,
        a: SketchEntity,
        b: SketchEntity,
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Distance constraint between two entities.

        ``reference=True`` (K4) is measured, not solved. ``at=(x, y)``
        (K5 / D1) stores the label offset and never enters the residual.
        """
        return ConstraintExpr(
            kind='distance', lhs=a, rhs=b,
            params=_dimension_params(at=at, reference=reference),
        )

    def angle(
        self,
        a: SketchLine,
        b: Optional[SketchLine] = None,
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Angle constraint. If b is given, angle between two lines.

        ``reference=True`` (K4) is measured, not solved. ``at=(x, y)``
        (K5 / D1) stores the label offset and never enters the residual.
        """
        return ConstraintExpr(
            kind='angle', lhs=a, rhs=b,
            params=_dimension_params(at=at, reference=reference),
        )

    def radius(
        self,
        entity: Union[SketchCircle, SketchArc],
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Radius constraint on a circle or arc.

        ``reference=True`` (K4) is measured, not solved. ``at=(x, y)``
        (K5 / D1) stores the label offset and never enters the residual.
        """
        return ConstraintExpr(
            kind='radius', lhs=entity,
            params=_dimension_params(at=at, reference=reference),
        )

    def path_length(
        self,
        entities,
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Path-length dimension on a chained sequence of lines and arcs.

        ``sk.constrain(sk.path_length([e1, e2, ...]) == 120 * mm)``.
        Each driving constraint removes 1 DOF. ``reference=True`` is
        measured, not solved. ``at=(x, y)`` stores the label offset
        and never enters the residual. An empty path, a
        non-connected chain, an unsupported entity type, and a
        nonpositive length are refused.
        """
        items = _normalize_path_entities(entities)
        _validate_path_chain(items)
        return ConstraintExpr(
            kind='path_length', lhs=tuple(items),
            params=_dimension_params(at=at, reference=reference),
        )

    def arc_length(
        self,
        entity: SketchArc,
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Arc-length dimension (radius × |sweep|) on one arc.

        ``sk.constrain(sk.arc_length(arc) == 30 * mm)``. Each
        driving constraint removes 1 DOF. ``reference=True`` is
        measured, not solved. ``at=(x, y)`` stores the label
        offset and never enters the residual. A non-arc operand
        and a nonpositive length are refused.
        """
        from kenforma.sketch._unresolved import is_unresolved_operand
        geom = _unwrap_path_geom(entity)
        if not is_unresolved_operand(geom) and not isinstance(geom, SketchArc):
            raise TypeError(UNSUPPORTED_ENTITY_TYPE)
        if not is_unresolved_operand(geom) and _is_zero_length_path_geom(geom):
            raise ValueError(ZERO_LENGTH_ENTITY)
        return ConstraintExpr(
            kind='arc_length', lhs=entity,
            params=_dimension_params(at=at, reference=reference),
        )

    def start_angle(
        self,
        entity: SketchArc,
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Start-angle lock on an arc (from +X).

        ``reference=True`` is measured, not solved. ``at=(x, y)``
        stores the label offset and never enters the residual.
        """
        return ConstraintExpr(
            kind='start_angle', lhs=entity,
            params=_dimension_params(at=at, reference=reference),
        )

    def sweep_angle(
        self,
        entity: SketchArc,
        *,
        at=None,
        reference: bool = False,
    ) -> ConstraintExpr:
        """Sweep-angle lock on an arc (CCW positive).

        ``reference=True`` is measured, not solved. ``at=(x, y)``
        stores the label offset and never enters the residual.
        """
        return ConstraintExpr(
            kind='sweep_angle', lhs=entity,
            params=_dimension_params(at=at, reference=reference),
        )

    def equal(
        self,
        a: SketchEntity,
        b: SketchEntity,
    ) -> ConstraintExpr:
        """Two entities have equal length/radius."""
        return ConstraintExpr(kind='equal', lhs=a, rhs=b)

    def equal_angle(
        self,
        a1: SketchLine,
        b1: SketchLine,
        a2: SketchLine,
        b2: SketchLine,
    ) -> ConstraintExpr:
        """Two line-pairs have equal angle (AIDL ``EqualAngle``).

        ``EqualAngle(A1, B1, A2, B2)`` is the signed angle
        between A1 and B1 equal to the signed angle between
        A2 and B2. Mixed / point / circle / two-line /
        unary / valued forms are not this residual
        (``solve_aidl`` refuses; no AABB invent). AIDL emit
        of this kind stays skipped — ``EqualAngle()`` is
        not invented from Kenforma ``sk.angle``.
        """
        return ConstraintExpr(
            kind='equal_angle',
            lhs=a1,
            rhs=b1,
            params={'a2': a2, 'b2': b2},
        )

    def equal_point_line_distance(
        self,
        point_a: SketchPoint,
        line_a: SketchLine,
        point_b: SketchPoint,
        line_b: SketchLine,
    ) -> ConstraintExpr:
        """Two point–line pairs have equal distance (AIDL ``EqualPointLineDistance``).

        ``EqualPointLineDistance(P1, L1, P2, L2)`` is the signed
        distance from P1 to L1 equal to the signed distance from
        P2 to L2. Mixed / two-line / point / circle / unary /
        valued / two-arg forms are not this residual
        (``solve_aidl`` refuses; no AABB invent). A two-arg
        point–line pair does not invent Distance or OnCurve.
        AIDL emit of this kind stays skipped —
        ``EqualPointLineDistance()`` is not invented from
        Kenforma ``sk.distance``.
        """
        point_a = self._require_point_operand(
            point_a, _method='sk.equal_point_line_distance',
            _arg_name='point_a')
        point_b = self._require_point_operand(
            point_b, _method='sk.equal_point_line_distance',
            _arg_name='point_b')
        return ConstraintExpr(
            kind='equal_point_line_distance',
            lhs=point_a,
            rhs=line_a,
            params={'point_b': point_b, 'line_b': line_b},
        )

    def length_ratio(
        self,
        line_a: SketchLine,
        line_b: SketchLine,
        ratio: float,
    ) -> ConstraintExpr:
        """Two lines have a fixed length ratio (AIDL ``LengthRatio``).

        ``LengthRatio(L1, L2, ratio)`` is the length of L2
        equal to ``ratio`` times the length of L1. Mixed /
        point / circle / unary / two-line-without-ratio /
        valued-length / four-point forms are not this
        residual (``solve_aidl`` refuses; no AABB invent).
        A two-line pair does not invent Equal or
        EqualLength. Four-point forms do not invent
        unnamed lines. AIDL emit of this kind stays
        skipped — ``LengthRatio()`` is not invented from
        Kenforma ``sk.equal`` or ``sk.length``.
        """
        return ConstraintExpr(
            kind='length_ratio',
            lhs=line_a,
            rhs=line_b,
            value=float(ratio),
        )

    def length_difference(
        self,
        line_a: SketchLine,
        line_b: SketchLine,
        difference,
    ) -> ConstraintExpr:
        """Two lines have a fixed length difference (AIDL ``LengthDifference``).

        ``LengthDifference(L1, L2, difference)`` is the length of L1
        minus the length of L2 equal to the authored length
        Quantity (SolveSpace ``length_diff``; deGravity/aidl).
        Mixed / point / circle / unary / two-line-without-
        difference / unitless / four-point / zero-difference
        forms are not this residual (``solve_aidl`` refuses;
        no AABB invent). A two-line pair does not invent
        Equal or EqualLength. A unitless number does not
        invent LengthRatio. A zero difference does not
        invent Equal. Four-point forms do not invent
        unnamed lines. AIDL emit of this kind stays
        skipped — ``LengthDifference()`` is not invented
        from Kenforma ``sk.equal`` or ``sk.length``.
        """
        return ConstraintExpr(
            kind='length_difference',
            lhs=line_a,
            rhs=line_b,
            value=difference,
        )

    def merge(
        self,
        a: SketchEntity,
        b: SketchEntity,
    ) -> ConstraintExpr:
        """Merge two points (A4).

        Within one sketch this is the coincident residual
        (``ax − bx``, ``ay − by``): two DOF, or zero when a
        coincident / merge already names the pair (flagged
        redundant; no duplicate DOF accounting). The kind stays
        ``merge`` — the hash need not match coincident.

        Across sketches, the first point is pinned to the second
        point's position projected into this sketch, like a
        converted reference. Self-merge and non-points refuse.
        """
        require_point_pair(a, b)
        params = {}
        if not (is_unresolved_a4(a) or is_unresolved_a4(b)):
            if not owns_point(self, a):
                raise ValueError(MERGE_FIRST_OWNED)
            if not owns_point(self, b):
                params['reference_xy'] = project_point_uv(self, unwrap_a4(b))
        return ConstraintExpr(kind='merge', lhs=a, rhs=b, params=params)

    def equal_curve_length(
        self,
        a: SketchEntity,
        b: SketchEntity,
    ) -> ConstraintExpr:
        """Two curves have the same length (A4).

        Lines, arcs, and splines (points / parametric / explicit
        ``SketchCurve``). Style splines are not on main. Mixed
        pairs are one residual. Circles, points, and the same
        curve twice refuse. One DOF.
        """
        require_length_pair(a, b)
        return ConstraintExpr(kind='equal_curve_length', lhs=a, rhs=b)

    def curvature(
        self,
        spline: SketchEntity,
        curve: SketchEntity,
    ) -> ConstraintExpr:
        """G2 curvature continuity at a shared end (A4).

        ``spline`` is a ``SketchCurve``; ``curve`` is a line, arc,
        or spline. Endpoint contact and tangency must already
        hold at authoring — this factory refuses rather than
        inventing a joint. The residual then keeps G0, G1, and
        G2 (four rows / four DOF) so a later solve cannot open
        the joint. Self-pairs and wrong entity types refuse.
        """
        require_curvature_pair(spline, curve)
        params = {}
        if not (is_unresolved_a4(spline) or is_unresolved_a4(curve)):
            params.update(contact_and_tangency(self, spline, curve))
        return ConstraintExpr(
            kind='curvature', lhs=spline, rhs=curve, params=params,
        )

    def fixed_point(self, point: SketchPoint) -> ConstraintExpr:
        """Fix a point at its current position (fully constrains position)."""
        point = self._require_point(point, _method='sk.fixed_point',
                                    _arg_name='point')
        if point is self._origin:
            raise ValueError(self.ORIGIN_FIXED_REFUSAL)
        return ConstraintExpr(kind='fixed_point', lhs=point)

    def midpoint(
        self,
        point: SketchPoint,
        line:  SketchLine,
    ) -> ConstraintExpr:
        """Point lies at the midpoint of a line."""
        point = self._require_point(point, _method='sk.midpoint',
                                    _arg_name='point')
        return ConstraintExpr(kind='midpoint', lhs=point, rhs=line)

    def on_curve(
        self,
        point: SketchPoint,
        curve: SketchEntity,
    ) -> ConstraintExpr:
        """Point lies on a curve/line/circle/arc."""
        point = self._require_point(point, _method='sk.on_curve',
                                    _arg_name='point')
        return ConstraintExpr(kind='on_curve', lhs=point, rhs=curve)

    def pierce(self, point: SketchPoint, curve3d_or_edge) -> ConstraintExpr:
        """Constrain a point to where a 3D curve or model edge pierces this plane.

        SolidWorks Pierce. The point loses 2 DOF. ``curve3d_or_edge`` is
        a :class:`~kenforma.geometry.model_curve.ModelCurve`, a
        :class:`~kenforma.geometry.edge.NamedEdge`, or an edge
        identifier resolved through the Convert Entities model-
        reference path (``part.named_edge`` + ``EdgeFrame``).

        When the curve meets the plane more than once, the pierce
        nearest the point's current position is used. Ties break
        toward the smaller curve parameter. That pick is
        deterministic; multiple crossings are not a refusal.

        Refuses when the curve is parallel to the sketch plane, does
        not cross it, or the edge reference cannot be resolved.
        """
        from kenforma.geometry.model_curve import (
            PierceError, pierce_target_uv, resolve_model_curve,
        )
        from kenforma.geometry.sketch_frame import sketch_plane_frame
        from kenforma.sketch._unresolved import is_unresolved_operand

        point = self._require_point(
            point, _method='sk.pierce', _arg_name='point')
        if (
            is_unresolved_operand(point)
            or is_unresolved_operand(curve3d_or_edge)
        ):
            return ConstraintExpr(kind='pierce', lhs=point, rhs=curve3d_or_edge)
        plane = getattr(self, '_reference_plane', None) or self._plane
        frame = sketch_plane_frame(plane)
        if frame is None:
            raise PierceError(
                'sk.pierce: edge reference \'that edge\' cannot be resolved',
                'unresolved',
            )
        curve, ident = resolve_model_curve(
            curve3d_or_edge, part=_owning_part(self),
        )
        near = (float(point.x), float(point.y))
        u, v = pierce_target_uv(curve, frame, near=near)
        return ConstraintExpr(
            kind='pierce',
            lhs=point,
            rhs=ident or curve,
            params={'u': u, 'v': v, 'identifier': ident},
        )

    def above(
        self,
        a: SketchEntity,
        b: SketchEntity,
        gap=None,
    ) -> ConstraintExpr:
        """A sits above B (AIDL ``Above``; Jones et al., arXiv:2502.09819).

        Two points: hinge residual ``max(0, by + gap − ay)``. Two-arg
        is the flush hinge ``ay ≥ by``. An authored length Quantity
        is a min-gap (``ay ≥ by + gap``). Already satisfied stays
        put; a miss drives to that boundary. The gap is never
        invented — a missing third argument stays flush. Paper AIDL
        has no offset; Kenforma carries the authored Quantity only.
        Lines / circles have no residual (``solve_aidl`` refuses;
        no AABB invent).
        """
        return ConstraintExpr(
            kind='above', lhs=a, rhs=b,
            value=self._optional_min_gap(gap, _method='sk.above'),
        )

    def left_of(
        self,
        a: SketchEntity,
        b: SketchEntity,
        gap=None,
    ) -> ConstraintExpr:
        """A sits left of B (AIDL ``LeftOf``; Jones et al., arXiv:2502.09819).

        Two points: hinge residual ``max(0, ax + gap − bx)``. Two-arg
        is the flush hinge ``ax ≤ bx``. An authored length Quantity
        is a min-gap (``ax + gap ≤ bx``). Same inequality rules as
        ``above``. Lines / circles have no residual
        (``solve_aidl`` refuses; no AABB invent).
        """
        return ConstraintExpr(
            kind='left_of', lhs=a, rhs=b,
            value=self._optional_min_gap(gap, _method='sk.left_of'),
        )

    def taller(
        self,
        a: SketchEntity,
        b: SketchEntity,
        delta=None,
    ) -> ConstraintExpr:
        """A is taller than B (AIDL ``Taller``; Jones et al., arXiv:2502.09819).

        Two lines: hinge on Y-span ``|Δay| ≥ |Δby| + delta``. Two
        circles: hinge ``r_a ≥ r_b + delta``. Two-arg is the flush
        size hinge (AIDL ``Taller`` is two-ref, ``has_val=False``).
        An authored length Quantity is a min size-delta. Already
        satisfied stays put; a miss drives to that boundary. The
        delta is never invented — a missing third argument stays
        two-arg. Points / mixed pairs have no residual
        (``solve_aidl`` refuses; no AABB invent).
        """
        return ConstraintExpr(
            kind='taller', lhs=a, rhs=b,
            value=self._optional_min_gap(delta, _method='sk.taller'),
        )

    def inside(
        self,
        a: SketchEntity,
        b: SketchEntity,
        clearance=None,
    ) -> ConstraintExpr:
        """A sits inside B (AIDL ``Inside``; Jones et al., arXiv:2502.09819).

        Two circles: hinge ``d + r_a + clearance ≤ r_b`` (planar
        combo HorizontallyInside + VerticallyInside). Two-arg is
        the flush nest (AIDL ``Inside`` is two-ref). An authored
        length Quantity is a min clearance. Already satisfied
        stays put. The clearance is never invented. Lines /
        points / mixed pairs have no residual (``solve_aidl``
        refuses; no AABB invent).
        """
        return ConstraintExpr(
            kind='inside', lhs=a, rhs=b,
            value=self._optional_min_gap(clearance, _method='sk.inside'),
        )

    def centered(
        self,
        a: SketchEntity,
        b: SketchEntity,
        size=None,
    ) -> ConstraintExpr:
        """A is centered with B (AIDL ``Centered``; Jones et al., arXiv:2502.09819).

        Planar combo: HorizontallyCentered + VerticallyCentered
        (deGravity/aidl). Two circles: centre coincidence
        (``ax = bx``, ``ay = by``). Two lines: midpoint
        coincidence (bbox midplanes). Already aligned stays
        put. Points / mixed pairs have no residual
        (``solve_aidl`` refuses; no AABB invent).

        AIDL ``Centered`` is midplane equality (``has_val=False``).
        A third argument would invent a size / offset the ctor
        does not author, so it is refused.
        """
        if size is not None:
            raise TypeError(
                'sk.centered is AIDL planar Centered '
                '(HorizontallyCentered + VerticallyCentered); '
                'a size-distance is not invented'
            )
        return ConstraintExpr(kind='centered', lhs=a, rhs=b)

    # ── Constraint registration ───────────────────────────────────────────────

    def constrain(self, *exprs: ConstraintExpr) -> 'Sketch':
        """Register one or more constraint expressions.

        Records the caller's source origin from ``code.co_positions()``
        at ``f_lasti`` and the executed span. The span is parsed once
        per source. A second registration of the same object stores a
        copy. A shared object that already has an origin keeps that
        first origin. When the executed-source map does not hold this
        filename, ``origin`` stays unset.
        """
        origin = origin_from_frame(sys._getframe(1))
        stored = {id(item) for item in self._constraints}
        for expr in exprs:
            if not isinstance(expr, ConstraintExpr):
                raise TypeError(
                    f"Expected ConstraintExpr, got {type(expr)}. "
                    f"Did you forget to call a constraint factory method?"
                )
            if expr.kind == 'fixed_point' and expr.lhs is self._origin:
                raise ValueError(self.ORIGIN_FIXED_REFUSAL)
            _refuse_picture_constraint(expr)
            for slot in (expr.value, expr.rhs):
                require = getattr(slot, 'require_dimension', None)
                if callable(require):
                    require(expr.kind)
            _require_path_dim_target(expr)
            already = id(expr) in stored
            if already:
                expr = copy.copy(expr)
                if origin is not None:
                    expr.origin = origin
            elif expr.origin is None:
                expr.origin = origin
            self._constraints.append(expr)
            stored.add(id(expr))
        return self

    # ── Entity access ─────────────────────────────────────────────────────────

    @property
    def entities(self) -> list[SketchEntity]:
        """All entities in registration order."""
        return list(self._entities)

    @property
    def constraints(self) -> list[ConstraintExpr]:
        """All accumulated constraints."""
        return list(self._constraints)

    @property
    def n_entities(self) -> int:
        return len(self._entities)

    @property
    def n_constraints(self) -> int:
        return len(self._constraints)

    def get_entity(self, name: str) -> Optional[SketchEntity]:
        """Find any entity by name.

        The origin is not a name. ``get_entity('origin')`` goes
        through :meth:`bind_origin` and is refused (#3235).
        """
        if name == 'origin':
            return self.bind_origin(name)
        for store in [self._points, self._lines, self._arcs,
                      self._circles, self._ellipses, self._polylines,
                      self._conics, self._parabolas,
                      self._constructions, self._curves,
                      self._style_splines, self._texts,
                      self._infinite_lines,
                      getattr(self, '_pictures', {})]:
            if name in store:
                return store[name]
        from kenforma.sketch._replace import resolve_replacement
        return resolve_replacement(self, name)

    def degrees_of_freedom(self) -> int:
        """Estimate degrees of freedom (DOF) of the sketch.

        A reference (non-driving) dimension adds no residual and is
        not charged here. ``at=`` label placement is display-only.
        Existing kinds still charge 1. A4 ``merge`` charges 2, or
        0 when a coincident / merge already names the pair (no
        duplicate DOF accounting). ``equal_curve_length``
        charges 1. ``curvature`` charges 4 (G0 + G1 + G2).
        ``pierce`` charges 2 (both axes of the point).
        """
        dof = 0
        # ``len(_points)`` omits the datum; identity ``values()``
        # still holds origin (2 DOF at (0, 0)).
        dof += 2 * len(self._points.values())    # each point: x, y
        dof += 1 * len(self._circles)   # each circle: radius
        dof += 2 * len(self._arcs)      # each arc: start angle, sweep
        seen_merge = set()
        for expr in self._constraints:
            if expr.is_reference:
                continue
            if expr.kind == 'merge':
                pair = frozenset((
                    id(unwrap_a4(expr.lhs)), id(unwrap_a4(expr.rhs)),
                ))
                if merge_pair_already_coincident(self, expr) or pair in seen_merge:
                    continue
                seen_merge.add(pair)
                dof -= 2
                continue
            if expr.kind == 'coincident':
                seen_merge.add(frozenset((
                    id(unwrap_a4(expr.lhs)), id(unwrap_a4(expr.rhs)),
                )))
            if expr.kind == 'curvature':
                dof -= 4
                continue
            dof -= _estimator_rows(expr)
        return dof

    def summary(self) -> str:
        """Human-readable sketch summary."""
        lines = [
            f"Sketch '{self._name}' on {self._plane.value} plane",
            f"  Points:        {len(self._points)}",
            f"  Lines:         {len(self._lines)}",
            f"  Arcs:          {len(self._arcs)}",
            f"  Circles:       {len(self._circles)}",
            f"  Conics:        {len(self._conics)}",
            f"  Parabolas:     {len(self._parabolas)}",
            f"  Construction:  {len(self._constructions)}",
            f"  Curves:        {len(self._curves)}",
            f"  Style splines: {len(self._style_splines)}",
            f"  Texts:         {len(self._texts)}",
            f"  Pictures:      {len(self._pictures)}",
            f"  Constraints:   {len(self._constraints)}",
            f"  Est. DOF:      {self.degrees_of_freedom()}",
        ]
        return '\n'.join(lines)

    def convert_external(self, assembly, component, entity):
        from kenforma.assembly.external import convert_external
        return convert_external(self, assembly, component, entity)

    def convert(self, source, live: bool = False, name: Optional[str] = None):
        """Project a model edge into this sketch.

        ``sk.convert(part.edge('Pad.top.edge_0'))`` (``live=False``,
        the default) writes fixed geometry: a line, arc, or circle
        plus the same locks a hand-built convert would carry.
        ``to_dict`` and the geometry hash stay byte-identical to that
        form.

        ``live=True`` also persists the source identifier. A later
        :func:`~kenforma.sketch._convert.rebuild_live_converts` (the
        part rebuild path) re-derives from the current edge. A
        missing source raises
        :class:`~kenforma.sketch._convert.ConvertError` with
        :data:`~kenforma.sketch._convert.LIVE_CONVERT_SOURCE_MISSING`
        — no silent stale geometry.
        """
        from kenforma.sketch._convert import convert_into_sketch
        return convert_into_sketch(self, source, live=bool(live), name=name)

    @classmethod
    def from_dict(cls, payload, registry=None, units=None, *, root=None, part=None):
        """Load a :meth:`to_dict` dump. Geometry, blocks, pictures, and replacements.

        Pre-block dumps load unchanged. User constraints are not
        restored (``to_dict`` stores ``n_constraints``, not the
        expressions). Unknown planes, newer ``min_reader`` or
        ``block_format``, and unknown entity kinds are refused.
        Pre-live dumps load unchanged.
        """
        from kenforma.sketch._convert import sketch_from_dict
        from kenforma.sketch._replace import (
            require_replace_format, restore_replacements,
        )
        require_replace_format(payload)
        sketch = sketch_from_dict(
            payload, units=units, registry=registry, root=root, part=part,
        )
        restore_replacements(sketch, payload)
        return sketch

    def to_dict(self) -> dict:
        """Serialize sketch to dict for cache storage.

        A live convert adds ``convert_format`` and per-entity
        ``convert_source`` / ``live``. Dumps without those keys are
        the pre-live form and stay byte-identical.
        ``property_format`` / ``property_links`` are omitted when no
        constraint is linked to a part property, so a dump without
        A14 links stays byte-identical to the pre-A14 form. A reader
        that sees ``property_format`` greater than 1 refuses.

        A sketch that has a block adds ``block_format`` and the
        definition / instance tables. Dumps without those keys are
        the pre-block form and stay byte-identical.

        A sketch that has a replace-entity op adds ``replace_format``
        and ``replacements``. Dumps without those keys stay
        byte-identical to the pre-replace form.
        """
        from kenforma.sketch._blocks import dump_blocks
        from kenforma.sketch._convert import (
            SKETCH_CONVERT_FORMAT, live_convert_entities,
        )
        dumped = {
            'name':  self._name,
            'plane': self._plane.value,
            'entities': [e.to_dict() for e in self._entities
                         if e.name != 'origin'],
            'n_constraints': len(self._constraints),
        }
        if live_convert_entities(self):
            dumped['convert_format'] = SKETCH_CONVERT_FORMAT
        if self._pictures:
            dumped['min_reader'] = SKETCH_READER_VERSION
        links = []
        for index, expr in enumerate(self._constraints):
            for slot in (expr.value, expr.rhs):
                if getattr(slot, 'is_part_property', False):
                    links.append({'index': int(index), 'name': slot.name})
                    break
        if links:
            dumped['property_format'] = 1
            dumped['property_links'] = links
        from kenforma.sketch._linked import attach_linked_dump
        attach_linked_dump(self, dumped)
        dumped.update(dump_blocks(self))
        from kenforma.sketch._close_to_model import dump_close_to_model
        dumped.update(dump_close_to_model(self))
        from kenforma.assembly.external import dump_sketch_external_references
        refs = dump_sketch_external_references(self)
        if refs:
            dumped['external_references'] = refs
        from kenforma.sketch._replace import dump_replacements
        dumped.update(dump_replacements(self))
        return dumped

    def __getstate__(self):
        """Pickle without the solver warm-start token (#3489 / #3491)."""
        state = self.__dict__.copy()
        state.pop('_solve_cache_id', None)
        # Back-ref for pierce / named-edge resolve. A cycle through
        # the Part would deepcopy the whole tree.
        state.pop('_part', None)
        state.pop('_owning_part_ref', None)
        state.pop('_part_ref', None)
        state.pop('_plane_ref', None)
        state.pop('_close_to_model_validated', None)
        return state

    def __setstate__(self, state):
        state = dict(state)
        state.pop('_solve_cache_id', None)
        state.pop('_part', None)
        state.pop('_owning_part_ref', None)
        state.pop('_part_ref', None)
        state.pop('_close_to_model_validated', None)
        self.__dict__.update(state)
        self.__dict__.setdefault('_external_references', [])
        self.__dict__.setdefault('_owning_part_ref', None)
        for attr in ('_pictures', '_conics', '_parabolas', '_style_splines',
                     '_infinite_lines'):
            if not hasattr(self, attr):
                setattr(self, attr, {})
        if not hasattr(self, '_close_to_model_edges'):
            self._close_to_model_edges = []

    def __copy__(self):
        """Shallow on purpose: share containers as ``copy.copy`` did; drop the token."""
        clone = type(self).__new__(type(self))
        clone.__dict__.update(self.__dict__)
        clone.__dict__.pop('_solve_cache_id', None)
        clone.__dict__.pop('_part', None)
        clone.__dict__.pop('_owning_part_ref', None)
        clone.__dict__.pop('_part_ref', None)
        clone.__dict__.pop('_plane_ref', None)
        clone.__dict__.pop('_close_to_model_validated', None)
        return clone

    def __deepcopy__(self, memo):
        from kenforma.part._part_rollback_copy import _fast_deepcopy
        clone = type(self).__new__(type(self))
        memo[id(self)] = clone
        clone.__dict__.update(_fast_deepcopy(self.__getstate__(), memo))
        return clone

    def __repr__(self) -> str:
        return (f"Sketch('{self._name}', plane={self._plane.value}, "
                f"entities={self.n_entities}, "
                f"constraints={self.n_constraints}, "
                f"dof={self.degrees_of_freedom()})")
