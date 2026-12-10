"""
kenforma.sketch._base
=====================
Base classes: SketchPlane, Point2D, ConstraintExpr, SketchEntity.
"""

from __future__ import annotations

import ast
import hashlib
import itertools
import math
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Optional, Union

import numpy as np
import pint

from kenforma.color import ColorRegistry, EntityType, RenderStyle
from kenforma.units import UnitSystem, Q_, inch, degree, meter, radian

# ── Sketch plane ──────────────────────────────────────────────────────────────

class SketchPlane(Enum):
    """Standard reference planes."""
    XY = 'XY'   # Z = 0
    XZ = 'XZ'   # Y = 0
    YZ = 'YZ'   # X = 0


# ── 2D Point (SI) ─────────────────────────────────────────────────────────────

@dataclass
class Point2D:
    """
    A 2D point in SI coordinates (meters).

    Used internally for solved/given geometry positions.
    Never exposed directly to users — they use SketchPoint.
    """
    x: float   # meters
    y: float   # meters

    def distance_to(self, other: 'Point2D') -> float:
        return math.sqrt((self.x - other.x)**2 + (self.y - other.y)**2)

    def midpoint(self, other: 'Point2D') -> 'Point2D':
        return Point2D((self.x + other.x) / 2, (self.y + other.y) / 2)

    def __add__(self, other: 'Point2D') -> 'Point2D':
        return Point2D(self.x + other.x, self.y + other.y)

    def __sub__(self, other: 'Point2D') -> 'Point2D':
        return Point2D(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> 'Point2D':
        return Point2D(self.x * scalar, self.y * scalar)

    def as_array(self) -> np.ndarray:
        return np.array([self.x, self.y])

    def __repr__(self) -> str:
        return f"Point2D({self.x:.6g}, {self.y:.6g})"

    @classmethod
    def origin(cls) -> 'Point2D':
        return cls(0.0, 0.0)


# ── Constraint source origin ──────────────────────────────────────────────────

@dataclass(frozen=True)
class ConstraintOrigin:
    """Where one ``constrain`` call was executed.

    Columns are 0-based UTF-8 byte offsets, not Python character
    indexes. ``call_index`` is the left-to-right index of
    ``.constrain`` on ``line``. ``span_digest`` is the SHA-256 hex of
    the UTF-8 bytes of that call in the string that was compiled. It
    is not a model hash.
    """
    file: str
    line: int
    column: int
    call_index: int
    end_line: int
    end_column: int
    span_digest: str

    def span_bytes(self, source: str) -> bytes | None:
        """UTF-8 bytes of this call in ``source``.

        ``None`` when a column splits a character or runs past the
        buffer. Does not raise ``UnicodeDecodeError`` or ``IndexError``,
        and does not modify ``source``.
        """
        start = _byte_index(source, self.line, self.column)
        end = _byte_index(source, self.end_line, self.end_column)
        if start is None or end is None or end < start:
            return None
        return source.encode('utf-8')[start:end]


def _byte_index(source: str, line: int, column: int) -> int | None:
    """Byte offset of ``(line, column)`` in ``source``, or None.

    ``column`` is a UTF-8 byte offset on that line. A column in the
    middle of a character, or past the line, is None.
    """
    if line < 1 or column < 0:
        return None
    lines = source.splitlines(keepends=True)
    if line > len(lines):
        return None
    line_bytes = lines[line - 1].encode('utf-8')
    if column > len(line_bytes):
        return None
    try:
        line_bytes[:column].decode('utf-8')
    except UnicodeDecodeError:
        return None
    prefix = b''.join(part.encode('utf-8') for part in lines[:line - 1])
    return len(prefix) + column


# Parsed ``.constrain`` calls, keyed by the source digest and the
# source text. The identity map skips the digest when the same
# string object is seen again.
_CONSTRAIN_CALLS: dict[tuple[str, str], tuple] = {}
_CONSTRAIN_BY_IDENTITY: dict[int, tuple] = {}


def _parse_constrain_calls(source: str) -> tuple:
    """``(line, column, end_line, end_column)`` of each ``.constrain`` call."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ()
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'constrain'):
            continue
        calls.append((
            int(node.lineno),
            int(node.col_offset),
            int(node.end_lineno if node.end_lineno is not None else node.lineno),
            int(node.end_col_offset if node.end_col_offset is not None else node.col_offset),
        ))
    return tuple(calls)


def _constrain_calls(source: str) -> tuple:
    """Parse ``source`` once. Later calls with the same text reuse it."""
    found = _CONSTRAIN_BY_IDENTITY.get(id(source))
    if found is not None and found[0] is source:
        return found[1]
    digest = hashlib.sha256(source.encode('utf-8')).hexdigest()
    key = (digest, source)
    calls = _CONSTRAIN_CALLS.get(key)
    if calls is None:
        calls = _parse_constrain_calls(source)
        _CONSTRAIN_CALLS[key] = calls
    _CONSTRAIN_BY_IDENTITY[id(source)] = (source, calls)
    return calls


def _constrain_call_index(source: str, line: int, column: int) -> int:
    """How many ``.constrain`` calls on ``line`` start before ``column``."""
    earlier = 0
    for call_line, call_column, _end_line, _end_column in _constrain_calls(source):
        if call_line == line and call_column < column:
            earlier += 1
    return earlier


def _span_at(frame) -> tuple | None:
    """``(line, end_line, column, end_column)`` of the caller's instruction.

    ``code.co_positions()`` is indexed by ``f_lasti // 2``, the same
    map ``inspect.getframeinfo`` uses for ``positions``. This does
    not read the source file.
    """
    lasti = frame.f_lasti
    if lasti is None or lasti < 0:
        return None
    code = frame.f_code
    positions = getattr(code, 'co_positions', None)
    if positions is None:
        return None
    return next(itertools.islice(positions(), lasti // 2, None), None)


def origin_from_frame(frame) -> ConstraintOrigin | None:
    """Origin of the ``constrain`` call on ``frame``, or None."""
    span = _span_at(frame)
    if span is None:
        return None
    line, end_line, column, end_column = span
    if None in (line, end_line, column, end_column):
        return None
    return constraint_origin(
        frame.f_code.co_filename,
        int(line),
        int(end_line),
        int(column),
        int(end_column),
    )


def constraint_origin(
    filename: str,
    line: int,
    end_line: int,
    column: int,
    end_column: int,
) -> ConstraintOrigin | None:
    """Origin of a ``constrain`` call, or None when it cannot be recorded.

    The digest is taken from the executed string
    ``matching_executed_source`` holds for ``filename``. Any other
    filename leaves the origin unset. Call positions are parsed once
    per source.
    """
    from kenforma.units import matching_executed_source
    source = matching_executed_source(filename)
    if source is None:
        return None
    probe = ConstraintOrigin(
        file=filename,
        line=int(line),
        column=int(column),
        call_index=0,
        end_line=int(end_line),
        end_column=int(end_column),
        span_digest='',
    )
    data = probe.span_bytes(source)
    if data is None:
        return None
    return ConstraintOrigin(
        file=filename,
        line=int(line),
        column=int(column),
        call_index=_constrain_call_index(source, int(line), int(column)),
        end_line=int(end_line),
        end_column=int(end_column),
        span_digest=hashlib.sha256(data).hexdigest(),
    )


# ── Constraint dataclasses ────────────────────────────────────────────────────

@dataclass
class ConstraintExpr:
    """
    A constraint expression — the result of calling constraint
    factory functions (coincident, length, angle, etc.).

    Passed to sk.constrain() to register the constraint.
    """
    kind:    str              # 'coincident', 'length', 'angle', etc.
    lhs:     object           # left-hand side entity or expression
    rhs:     object = None    # right-hand side (for == expressions)
    value:   object = None    # numeric value if applicable
    params:  dict   = field(default_factory=dict)
    # Source location of the ``constrain`` call. Not part of equality,
    # ``repr``, ``to_dict``, or any geometry hash. Copy, pickle, and
    # undo keep it. A second registration stores a copy so the two
    # origins do not overwrite each other.
    origin:  Optional[ConstraintOrigin] = field(
        default=None, compare=False, repr=False,
    )

    def __eq__(self, other) -> 'ConstraintExpr':
        """
        Override == to return a new ConstraintExpr carrying the value.

        This allows the natural syntax:
            sk.constrain(sk.length(L1) == 6.0 * inch)

        **``rhs`` is only filled when it is empty**, and that is the
        whole of this method's subtlety. Two families of constraint
        reach here:

        * ``length``, ``radius`` — one entity in ``lhs``, ``rhs`` unused.
          The value lands in both ``rhs`` and ``value``; the solver's
          ``_length`` and ``_radius`` read it from ``rhs``.
        * ``distance``, ``angle`` — **two** entities, the second already
          in ``rhs``. The value lands in ``value`` only.

        This used to assign ``rhs = other`` unconditionally, which threw
        the second entity away. The results were not symmetric, and
        neither failed:

        * ``sk.distance(a, b) == 5 * inch`` produced **no equation at
          all** — ``ConstraintBuilder._distance`` needs ``rhs`` to be a
          ``SketchPoint`` *and* ``value`` to be set, and the assignment
          that set one cleared the other — so the solver reported
          CONVERGED on a sketch where the distance was untouched.
        * ``sk.angle(a, b) == 45 * degree`` fell through ``_angle``'s
          ``isinstance(expr.rhs, SketchLine)`` test into its "angle of
          ``a`` from +X" branch, so it silently constrained a different
          thing.

        Found by the UI seat while deciding which constraint kinds can
        carry a draggable dimension (PR #280), which is why the two
        entity-carrying kinds were the ones missing from that list.
        """
        return ConstraintExpr(
            kind   = self.kind,
            lhs    = self.lhs,
            rhs    = other if self.rhs is None else self.rhs,
            value  = other,
            params = self.params,
            origin = self.origin,
        )

    @property
    def is_reference(self) -> bool:
        """True when this dimension is measured, not solved (K4)."""
        return bool(self.params.get('reference'))

    @property
    def label_at(self):
        """Optional ``at=(x, y)`` label offset, or ``None`` (K5 / D1)."""
        return self.params.get('at')

    def measured_value(self):
        """Quantity read from authored entity geometry, not a SolveResult.

        The solver never writes positions or radii back onto entities.
        A reference dimension therefore reports the authored state
        (including a fillet/chamfer virtual sharp). Driving dimensions
        keep their authored target on ``value``. Returns ``None`` for
        entity pairs the residual builder refuses.
        """
        from kenforma.sketch._entities_curve import SketchCircle
        from kenforma.sketch._entities_geom import (
            SketchArc, SketchLine, SketchPoint,
        )

        entity = _unwrap_entity(self.lhs)
        other = _unwrap_entity(self.rhs)
        kind = self.kind
        if kind == 'length':
            if not isinstance(entity, SketchLine):
                return None
            start, end = measured_line_ends(entity)
            return _length_between(start, end, entity._units)
        if kind == 'arc_length':
            if not isinstance(entity, SketchArc):
                return None
            return Q_(entity.arc_length, meter).to(entity._units.length)
        if kind == 'path_length':
            items = (
                self.lhs if isinstance(self.lhs, (list, tuple))
                else (self.lhs,)
            )
            total = 0.0
            units = None
            for item in items:
                geom = _unwrap_entity(item)
                if isinstance(geom, SketchLine):
                    start, end = measured_line_ends(geom)
                    part = _length_between(start, end, geom._units)
                    if part is None:
                        return None
                    total += float(part.to(meter).magnitude)
                    units = geom._units
                elif isinstance(geom, SketchArc):
                    total += geom.arc_length
                    units = geom._units
                else:
                    return None
            if units is None:
                return None
            return Q_(total, meter).to(units.length)
        if kind == 'radius':
            if not isinstance(entity, (SketchCircle, SketchArc)):
                return None
            return entity.radius_display
        if kind == 'distance':
            if not (isinstance(entity, SketchPoint)
                    and isinstance(other, SketchPoint)):
                return None
            return _length_between(entity, other, entity._units)
        if kind == 'angle':
            if not isinstance(entity, SketchLine):
                return None
            da = _measured_direction(entity)
            if da is None:
                return None
            units = entity._units
            if isinstance(other, SketchLine):
                db = _measured_direction(other)
                if db is None:
                    return None
                cross = da[0] * db[1] - da[1] * db[0]
                dot = da[0] * db[0] + da[1] * db[1]
                return Q_(_canonical_angle(math.atan2(cross, dot)),
                          radian).to(units.angle)
            return Q_(_canonical_angle(math.atan2(da[1], da[0])),
                      radian).to(units.angle)
        return None

    @property
    def reported_value(self):
        """Inspect path: authored measurement if reference, else the target."""
        if self.is_reference:
            return self.measured_value()
        raw = self.value if self.value is not None else self.rhs
        if getattr(raw, 'is_part_property', False):
            quantity = getattr(raw, 'quantity', None)
            if callable(quantity):
                return quantity()
        if self.value is not None:
            return self.value
        return self.rhs

    def __repr__(self) -> str:
        return f"ConstraintExpr({self.kind}, lhs={self.lhs}, rhs={self.rhs})"


def _unwrap_entity(entity):
    """Follow construction wrappers to the measured entity."""
    while getattr(entity, 'underlying', None) is not None:
        nxt = entity.underlying
        if nxt is entity:
            break
        entity = nxt
    return entity


def measured_line_ends(line):
    """Points a length or angle is measured along.

    A fillet or chamfer stores the virtual sharp on the end it
    trimmed (``_extent_start`` / ``_extent_end``). The driving
    ``_length`` residual and a reference ``measured_value`` both
    use this pair, so the two forms of the same dimension agree.
    A line that has not been trimmed measures its geometric ends.
    """
    start = getattr(line, '_extent_start', None)
    end = getattr(line, '_extent_end', None)
    if start is None:
        start = getattr(line, 'start', None)
    if end is None:
        end = getattr(line, 'end', None)
    return start, end


def _length_between(start, end, units):
    if start is None or end is None:
        return None
    return Q_(start.distance_to(end), meter).to(units.length)


def _measured_direction(line):
    """Unit direction along ``measured_line_ends``, or None if degenerate."""
    start, end = measured_line_ends(line)
    if start is None or end is None:
        return None
    dx = float(end.x) - float(start.x)
    dy = float(end.y) - float(start.y)
    mag = math.hypot(dx, dy)
    if mag < 1e-12:
        return None
    return (dx / mag, dy / mag)


def _canonical_angle(theta: float) -> float:
    """Map −π to +π so the range is (−180°, 180°]."""
    if theta <= -math.pi:
        return math.pi
    return theta


# ── Base entity ───────────────────────────────────────────────────────────────

class SketchEntity(ABC):
    """
    Abstract base class for all sketch entities.

    Every entity has:
    - A name (user-assigned or auto-generated)
    - A color registry binding (for bidirectional text-viewport linking)
    - An entity type (for color palette selection)
    - A pinned flag (pinned entities stay colored when sketch loses focus)
    - A list of constraints it participates in
    """

    def __init__(
        self,
        name:     str,
        registry: ColorRegistry,
        units:    UnitSystem,
    ):
        self._name        = name
        self._registry    = registry
        self._units       = units
        self._pinned      = False
        self._constraints: list[ConstraintExpr] = []
        self._id          = str(uuid.uuid4())[:8]
        # Live convert source. Omitted from to_dict unless live=True.
        self.convert_source = None
        self.convert_live = False

        # Register with color system
        self._registry.register(self.name, self.entity_type)

    @property
    def name(self) -> str:
        return self._name

    @property
    def id(self) -> str:
        return self._id

    @property
    @abstractmethod
    def entity_type(self) -> EntityType:
        """EntityType for color palette selection."""
        ...

    @property
    def style(self) -> RenderStyle:
        """Current RenderStyle from the color registry."""
        return self._registry.get_style(self.name, self.entity_type)

    @property
    def pinned(self) -> bool:
        return self._pinned

    def pin(self) -> 'SketchEntity':
        """Pin this entity — stays colored when sketch loses focus."""
        self._pinned = True
        return self

    def unpin(self) -> 'SketchEntity':
        self._pinned = False
        return self

    def set_color(self, color) -> 'SketchEntity':
        """Override the auto-assigned color."""
        from kenforma.color import Color
        if not isinstance(color, Color):
            raise TypeError(f"Expected Color, got {type(color)}")
        self._registry.override(self.name, self.entity_type, color)
        return self

    def _convert_dict(self) -> dict:
        """Live-convert keys. Empty for the pre-live / live=False form."""
        if self.convert_live and self.convert_source:
            return {'convert_source': str(self.convert_source), 'live': True}
        return {}

    @abstractmethod
    def to_dict(self) -> dict:
        """Serialize to dict for cache storage."""
        ...

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}('{self.name}')"


# ── SketchPoint ───────────────────────────────────────────────────────────────

