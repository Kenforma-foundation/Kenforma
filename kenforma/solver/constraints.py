"""
kenforma.solver.constraints
============================
Converts ConstraintExpr objects from the sketch into Sympy residual
expressions that equal zero when the constraint is satisfied.

All inputs and outputs are in SI units. The builder uses the sketch's
unit system to convert ambient values (e.g. 6.0 inches) to SI (meters).

Supported constraints
---------------------
coincident, horizontal, vertical, length, distance, angle, radius
(circle ``{name}_r``; arc |start − centre|),
path_length (chained lines and arcs), arc_length (radius × |sweep|),
internal arc equal-radius and derived-end angle-ray,
parallel, collinear (two lines: one supporting line, drawn orientation),
perpendicular, equal (two lines: length; two circles /
arcs: radius), equal_angle (two line-pairs),
equal_point_line_distance (two point–line pairs),
length_ratio (two lines, unitless ratio),
length_difference (two lines, authored length Quantity),
merge (in-sketch alias of coincident; cross-sketch pins
the first point to the second's projected position),
equal_curve_length (line / arc / spline length equality),
curvature (G2 at a shared end; refuses unless already
G0+G1 at authoring, then keeps G0+G1+G2 in the residual),
fixed_point,
midpoint, concentric,
symmetric, horizontally_symmetric (two points across the
sketch v-axis / Y-axis), vertically_symmetric (two
points across the sketch h-axis / X-axis), tangent,
on_curve, pierce, above, left_of,
taller, inside, centered

``above`` / ``left_of`` are AIDL compositional inequalities
(Jones et al.): a hinge residual, not an equality. Two-arg is
the flush hinge (no invented gap). An authored length Quantity
is a min-gap (``ay ≥ by + gap`` / ``ax + gap ≤ bx``). Two
points only — mixed / line-circle pairs stay empty
(``solve_aidl`` refuses; a line or circle bbox is not this
hinge). ``taller`` is two lines (Y-span) or two circles
(radius); an authored length is a min size-delta
(``ha ≥ hb + delta`` / ``r_a ≥ r_b + delta``). ``inside`` is
two circles (``d + r_inner + clearance ≤ r_outer``); two-arg
stays the flush nest. ``centered`` is an equality
(HorizontallyCentered + VerticallyCentered): two circles share
a centre, or two lines share a midpoint — no size-distance
(AIDL ``has_val=False``). Mixed / point / line-circle pairs
stay empty (``solve_aidl`` refuses; no AABB invent).

Equation-driven ``SketchCurve`` entities produce an ``on_curve``
residual against the free parameter ``{name}_t`` the registry emits.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import sympy as sp

from kenforma.sketch import (
    SketchPoint, SketchLine, SketchArc, SketchCircle,
    SketchConstruction, SketchCurve, SketchConic, SketchParabola,
    ConstraintExpr,
    SketchStyleSpline,
)
from kenforma.sketch._a4 import (
    contact_and_tangency, curve_end_frames, curve_length_si,
)
from kenforma.sketch._base import measured_line_ends
from kenforma.units import Q_, meter, radian

if TYPE_CHECKING:
    from kenforma.sketch import Sketch
    from kenforma.solver.variables import VariableRegistry

# Absolute 1e-12 m. NaN guard for line(a, a) only — not a tolerance,
# and not a sketch-scale quantity. Never fall back to the un-normalised
# cross(dA, ·) form below this floor: that re-opens the #2835 collapse.
_COLLINEAR_EPS_M = 1e-12
_COLLINEAR_EPS2 = _COLLINEAR_EPS_M ** 2

# Relative tie band for the angle-orientation sign. ``|align|`` at or
# below ``1e-12 · |a||b|`` (including a zero-length operand) is a tie
# and takes the asked-for sign ``+1``. At a 90° target, ``cos(π/2)``
# is a ~1e-16 leftover, so collinear-forward and collinear-reversed
# are both true ties; without the band that leftover picks opposite
# signs (#3253 / KR-A S2).
_ANGLE_ALIGN_TIE_REL = 1e-12
# Relative disc / open-ray floor for free-length distance and
# zero-radius coincident (#3265 R2 / KR-A N1).
_RAY_HIT_REL = 1e-12


def _unwrap_sketch_geom(entity):
    """Unwrap construction wrappers. Same walk as ConstraintBuilder._geom."""
    while isinstance(entity, SketchConstruction):
        entity = entity.underlying
    return entity


def oriented_arc_sweep(cross, dot, ccw: bool):
    """Sweep from start to end about the centre, from the arc direction.

    ``cross`` / ``dot`` are the 2-D cross and dot of
    ``(start − centre)`` and ``(end − centre)``. ``atan2(cross, dot)``
    is the principal sweep in (−π, π]. This remaps it every
    evaluation so a solve can cross ±π:

    * CCW: ``atan2(−cross, −dot) + π`` ∈ (0, 2π]
    * CW: ``−atan2(cross, −dot) − π`` ∈ [−2π, 0)

    Each form is one ``atan2`` plus a constant, so the Jacobian is
    the same ∇atan2 the rest of the solver already uses. Accepts
    floats or Sympy expressions.
    """
    symbolic = isinstance(cross, sp.Basic) or isinstance(dot, sp.Basic)
    atan2 = sp.atan2 if symbolic else math.atan2
    pi = sp.pi if symbolic else math.pi
    if ccw:
        return atan2(-cross, -dot) + pi
    return -atan2(cross, -dot) - pi


def _line_is_zero_length(line) -> bool:
    """Drawn length is exactly zero (same point, or both ends at one place)."""
    if not isinstance(line, SketchLine):
        return False
    start, end = line.start, line.end
    if start is end:
        return True
    return float(start.x) == float(end.x) and float(start.y) == float(end.y)


def collinear_involves_zero_length(sketch) -> bool:
    """True when a collinear constraint names a drawn zero-length line.

    KR-A B1: a zero-length L1 or L2 must diagnose OVERCONSTRAINED,
    never raise, never emit NaN, and never snap the other line
    horizontal. Exact zero only — a 10 nm line is S2 (not this).
    """
    for expr in getattr(sketch, 'constraints', ()):
        if getattr(expr, 'kind', None) != 'collinear':
            continue
        if (
            _line_is_zero_length(_unwrap_sketch_geom(expr.lhs))
            or _line_is_zero_length(_unwrap_sketch_geom(expr.rhs))
        ):
            return True
    return False


def collinear_zero_length_line_ids(sketch) -> set:
    """Entity ids of zero-length lines that participate in collinear."""
    ids: set = set()
    for expr in getattr(sketch, 'constraints', ()):
        if getattr(expr, 'kind', None) != 'collinear':
            continue
        for side in (expr.lhs, expr.rhs):
            geom = _unwrap_sketch_geom(side)
            if _line_is_zero_length(geom):
                ids.add(geom.id)
    return ids


def constraint_line_pair_ids(expr) -> frozenset | None:
    """``{L1.id, L2.id}`` for a two-line constraint, else ``None``."""
    lhs = _unwrap_sketch_geom(getattr(expr, 'lhs', None))
    rhs = _unwrap_sketch_geom(getattr(expr, 'rhs', None))
    if not (isinstance(lhs, SketchLine) and isinstance(rhs, SketchLine)):
        return None
    if lhs is rhs:
        return None
    return frozenset((lhs.id, rhs.id))


def _expr_mentions(expr: ConstraintExpr, entity) -> bool:
    """True when ``expr`` names ``entity`` (construction unwraps)."""
    def walk(value) -> bool:
        if value is entity:
            return True
        if isinstance(value, SketchConstruction):
            return walk(value.underlying)
        if isinstance(value, dict):
            return any(walk(item) for item in value.values())
        if isinstance(value, (list, tuple, set, frozenset)):
            return any(walk(item) for item in value)
        return False

    return (
        walk(getattr(expr, 'lhs', None))
        or walk(getattr(expr, 'rhs', None))
        or walk(getattr(expr, 'params', None))
    )


def _is_derived_arc_end(sketch, point) -> bool:
    if not isinstance(point, SketchPoint):
        return False
    for arc in getattr(sketch, '_arcs', {}).values():
        if not isinstance(arc, SketchArc):
            continue
        if getattr(arc, 'ends_authored', False):
            continue
        if point is arc.start or point is arc.end:
            return True
    return False


def _point_mentioned_by_user(sketch, point) -> bool:
    for expr in sketch.constraints:
        if getattr(expr, 'is_reference', False):
            continue
        if _expr_mentions(expr, point):
            return True
    return False


def _arc_has_angle_locks(sketch, arc) -> bool:
    """True when the user locked both start angle and sweep on ``arc``."""
    has_start = False
    has_sweep = False
    for expr in getattr(sketch, 'constraints', ()):
        if getattr(expr, 'is_reference', False):
            continue
        if expr.rhs is None:
            continue
        if not _expr_mentions(expr, arc):
            continue
        if expr.kind == 'start_angle':
            has_start = True
        elif expr.kind == 'sweep_angle':
            has_sweep = True
    return has_start and has_sweep


def _arc_has_user_constraint(sketch, arc) -> bool:
    centre = getattr(arc, 'center', None)
    for expr in sketch.constraints:
        if getattr(expr, 'is_reference', False):
            continue
        if _expr_mentions(expr, arc) or (
            centre is not None and _expr_mentions(expr, centre)
        ):
            return True
    return False


def derived_end_angle_hold_count(sketch) -> int:
    """Unreferenced derived ends on an already-constrained arc.

    Each such end is one leftover angular DOF under the 6-variable
    model. Diagnosis holds it on the authored ray; the numeric
    solve does not. ``SolveResult.dof_after`` subtracts this count
    so fillet / split sketches that were fully constrained stay 0.
    """
    n = 0
    for arc in getattr(sketch, '_arcs', {}).values():
        if not isinstance(arc, SketchArc):
            continue
        if getattr(arc, 'ends_authored', False):
            continue
        if not _arc_has_user_constraint(sketch, arc):
            continue
        if _arc_has_angle_locks(sketch, arc):
            continue
        for point in (arc.start, arc.end):
            if not _point_mentioned_by_user(sketch, point):
                n += 1
    return n


class ConstraintBuilder:
    """
    Converts ConstraintExpr objects into Sympy residual expressions.

    Each constraint becomes one or more scalar residual expressions
    that should equal zero when the constraint is satisfied.

    All numeric values are converted to SI (meters, radians) before
    entering the symbolic system.

    Parameters
    ----------
    var_reg : VariableRegistry
        Variable registry with all point symbols registered.
    sketch : Sketch
        The sketch being solved (used for unit system access).
    """

    def __init__(
        self,
        var_reg: 'VariableRegistry',
        sketch: 'Sketch',
        *,
        hinge_lock: str | frozenset | set | None = None,
        rank_rows: bool = False,
    ):
        self._reg    = var_reg
        # Rank-only build (diagnosis, DOF, solve status): a line–arc
        # tangent at a shared end uses the full-rank contact row.
        # Solve rows keep ``dist² − R²`` so saved points never move.
        self._rank_rows = rank_rows
        self._sketch = sketch
        self._syms   = var_reg.symbol_dict()
        self._coinc_adj: dict[int, list] | None = None
        self._direct_fixed: set[int] | None = None
        self._chain_fixed: set[int] | None = None
        # None: detector may yield. ``drawn`` locks every angle to
        # the authored winding. A frozenset of ``id(expr)`` flips
        # only those angles (#3280 r3). ``flip`` inverts every
        # angle (kept for the builder; the product no longer uses
        # it).
        self._hinge_lock = hinge_lock
        self._current_expr = None
        # Derived-end coincident pairs already emitted this build.
        # A second identical pair is one constraint, not a left-null
        # OVER (A1 ends were not in the registry).
        self._emitted_derived_coincidents: set[frozenset[int]] = set()

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _point_syms(
        self, point: SketchPoint
    ) -> tuple[sp.Expr, sp.Expr]:
        """Get Sympy symbols for a point's x and y."""
        x = self._syms.get(f'{point.name}_x')
        y = self._syms.get(f'{point.name}_y')
        if x is None or y is None:
            raise KeyError(
                f"Point '{point.name}' not in variable registry. "
                f"Ensure all points are registered before building constraints."
            )
        return x, y

    def _to_si_length(self, val) -> float:
        """Convert a length value to SI meters, applying ambient unit if bare float."""
        resolve = getattr(val, 'resolve_for', None)
        if callable(resolve) and getattr(val, 'is_part_property', False):
            val = resolve('length')
        if hasattr(val, 'to'):  # pint Quantity
            return float(val.to(meter).magnitude)
        qty = self._sketch._units.wrap_float(float(val))
        return float(qty.to(meter).magnitude)

    def _to_si_angle(self, val) -> float:
        """Convert an angle value to SI radians, applying ambient unit if bare float."""
        resolve = getattr(val, 'resolve_for', None)
        if callable(resolve) and getattr(val, 'is_part_property', False):
            val = resolve('angle')
        if hasattr(val, 'to'):
            return float(val.to(radian).magnitude)
        qty = Q_(float(val), self._sketch._units.angle)
        return float(qty.to(radian).magnitude)

    def _geom(self, entity):
        """Unwrap construction wrappers so handlers see the underlying entity."""
        while isinstance(entity, SketchConstruction):
            entity = entity.underlying
        return entity

    def _radius2_expr(self, entity) -> sp.Expr:
        """Squared SI radius. An arc derives it from centre and start."""
        if isinstance(entity, SketchArc):
            sx, sy = self._point_syms(entity.start)
            cx, cy = self._point_syms(entity.center)
            return (sx - cx)**2 + (sy - cy)**2
        radius = self._radius_expr(entity)
        return radius**2

    def _radius_expr(self, entity) -> sp.Expr:
        """Circle radius as ``{name}_r``; arc radius as |start − centre|.

        Circles keep the free SI scalar ``{name}_r``. An arc's radius
        is derived from the 6-variable centre/start/end model
        (#2529 A2), so a radius dimension can still drive it.
        """
        if isinstance(entity, SketchArc):
            return sp.sqrt(self._radius2_expr(entity))
        r_sym = self._syms.get(f'{entity.name}_r')
        if r_sym is not None:
            return r_sym
        return sp.Float(entity.radius)

    def _arc_equal_radius_residual(self, arc: SketchArc) -> sp.Expr:
        """Implicit |start − centre|² − |end − centre|² for one arc."""
        sx, sy = self._point_syms(arc.start)
        ex, ey = self._point_syms(arc.end)
        cx, cy = self._point_syms(arc.center)
        return (
            (sx - cx)**2 + (sy - cy)**2
            - ((ex - cx)**2 + (ey - cy)**2)
        )

    def implicit_arc_equal_radius_residuals(
        self,
    ) -> list[tuple[ConstraintExpr, list]]:
        """Equal-radius rows for every arc. Used by the numeric solve."""
        rows: list[tuple[ConstraintExpr, list]] = []
        for arc in getattr(self._sketch, '_arcs', {}).values():
            if not isinstance(arc, SketchArc):
                continue
            try:
                residual = self._arc_equal_radius_residual(arc)
            except (KeyError, AttributeError):
                continue
            expr = ConstraintExpr(kind='arc_equal_radius', lhs=arc)
            rows.append((expr, [residual]))
        return rows

    def implicit_arc_angle_residuals(
        self,
    ) -> list[tuple[ConstraintExpr, list]]:
        """Angle-ray rows for unreferenced derived ends.

        Diagnosis only. A free arc stays 5 DOF. When the arc (or
        its centre) already has a user constraint, each derived end
        that no user residual names is held on its authored ray so
        fillet / split sketches report leftover 0.
        ``_angles_unmodelled`` still withholds WELL. Authored ends
        are already user points. The numeric solve does not see
        these rows (a tangent + fixed centre would count-OVER).
        """
        rows: list[tuple[ConstraintExpr, list]] = []
        sketch = self._sketch
        for arc in getattr(sketch, '_arcs', {}).values():
            if not isinstance(arc, SketchArc):
                continue
            if getattr(arc, 'ends_authored', False):
                continue
            if not _arc_has_user_constraint(sketch, arc):
                continue
            if _arc_has_angle_locks(sketch, arc):
                continue
            for role, point in (('start', arc.start), ('end', arc.end)):
                if _point_mentioned_by_user(sketch, point):
                    continue
                try:
                    angle_residual = self._arc_end_angle_residual(arc, role)
                except (KeyError, AttributeError):
                    continue
                angle_expr = ConstraintExpr(
                    kind='arc_end_angle', lhs=arc, params={'role': role},
                )
                rows.append((angle_expr, [angle_residual]))
        return rows

    def implicit_arc_residuals(self) -> list[tuple[ConstraintExpr, list]]:
        """Equal-radius plus diagnosis angle-rays. Not a public kind."""
        return (
            self.implicit_arc_equal_radius_residuals()
            + self.implicit_arc_angle_residuals()
        )

    def _parabola_point_residual(self, point, focus, vertex) -> sp.Expr:
        """Metre residual: ``local_x − local_y² / (4f)``.

        Keeps a point on the focus/vertex parabola. Length-normalised
        so a 1 µm miss is order ``1e-6``, not a y²−4fx floor in m².
        """
        px, py = self._point_syms(point)
        fx, fy = self._point_syms(focus)
        vx, vy = self._point_syms(vertex)
        dx = fx - vx
        dy = fy - vy
        f2 = dx * dx + dy * dy
        along = (px - vx) * dx + (py - vy) * dy
        cross = (py - vy) * dx - (px - vx) * dy
        focal = sp.sqrt(f2)
        return (4 * f2 * along - cross ** 2) / (4 * f2 * focal)

    def implicit_parabola_end_residuals(
        self,
    ) -> list[tuple[ConstraintExpr, list]]:
        """Point-on-parabola rows for every start and end. Always."""
        rows: list[tuple[ConstraintExpr, list]] = []
        for para in getattr(self._sketch, '_parabolas', {}).values():
            if not isinstance(para, SketchParabola):
                continue
            for role, point in (('start', para.start), ('end', para.end)):
                try:
                    residual = self._parabola_point_residual(
                        point, para.focus, para.vertex)
                except (KeyError, AttributeError):
                    continue
                expr = ConstraintExpr(
                    kind='on_parabola', lhs=point, rhs=para,
                    params={'role': role},
                )
                rows.append((expr, [residual]))
        return rows

    def _on_parabola(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Rebuild the implicit start/end-on-parabola residual."""
        point = self._geom(expr.lhs)
        curve = self._geom(expr.rhs)
        if not (isinstance(point, SketchPoint)
                and isinstance(curve, SketchParabola)):
            return []
        return [self._parabola_point_residual(
            point, curve.focus, curve.vertex)]

    def _arc_end_angle_residual(self, arc: SketchArc, role: str) -> sp.Expr:
        """(P − C) × u_θ = 0: derived end stays on the authored ray."""
        start = float(getattr(arc, '_start_rad', 0.0))
        sweep = float(getattr(arc, '_sweep_rad', 0.0))
        theta = start if role == 'start' else start + sweep
        return self._arc_ray_residual(arc, role, theta)

    def _arc_ray_residual(self, arc: SketchArc, role: str, theta: float):
        """(P − C) × u_θ = 0 for the start or end ray at ``theta``."""
        point = arc.start if role == 'start' else arc.end
        px, py = self._point_syms(point)
        cx, cy = self._point_syms(arc.center)
        return (
            (px - cx) * math.sin(theta)
            - (py - cy) * math.cos(theta)
        )

    def _start_angle(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """User start-angle lock: derived start stays on the given ray."""
        entity = self._geom(expr.lhs)
        if not isinstance(entity, SketchArc) or expr.rhs is None:
            return []
        return [self._arc_ray_residual(
            entity, 'start', self._to_si_angle(expr.rhs))]

    def _sweep_angle(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """User sweep lock: derived end stays on start + sweep."""
        entity = self._geom(expr.lhs)
        if not isinstance(entity, SketchArc) or expr.rhs is None:
            return []
        start = float(getattr(entity, '_start_rad', 0.0))
        for item in self._sketch.constraints:
            if getattr(item, 'is_reference', False):
                continue
            if item.kind != 'start_angle' or item.rhs is None:
                continue
            if self._geom(item.lhs) is not entity:
                continue
            start = self._to_si_angle(item.rhs)
            break
        sweep = self._to_si_angle(expr.rhs)
        return [self._arc_ray_residual(entity, 'end', start + sweep)]

    def _is_derived_arc_end(self, point) -> bool:
        return _is_derived_arc_end(self._sketch, point)

    def _skip_duplicate_derived_end_coincident(self, a, b) -> bool:
        if not (
            self._is_derived_arc_end(a) or self._is_derived_arc_end(b)
        ):
            return False
        pair = frozenset((id(a), id(b)))
        if pair in self._emitted_derived_coincidents:
            return True
        self._emitted_derived_coincidents.add(pair)
        return False

    def _is_circle_like(self, entity) -> bool:
        return isinstance(entity, (SketchCircle, SketchArc))

    # ── Public API ────────────────────────────────────────────────────────────

    def build(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """
        Convert a ConstraintExpr to a list of Sympy residual expressions.

        Each expression evaluates to zero when the constraint is satisfied.
        Returns an empty list for unhandled or unimplemented constraint types.

        Parameters
        ----------
        expr : ConstraintExpr
            Constraint expression from sk.constrain(...).

        Returns
        -------
        list of sp.Expr
            Zero or more symbolic residuals.
        """
        if getattr(expr, 'is_reference', False):
            return []
        kind = expr.kind
        dispatch = {
            'coincident':    self._coincident,
            'merge':         self._merge,
            'horizontal':    self._horizontal,
            'vertical':      self._vertical,
            'length':        self._length,
            'path_length':   self._path_length,
            'arc_length':    self._arc_length,
            'distance':      self._distance,
            'angle':         self._angle,
            'radius':        self._radius,
            'start_angle':   self._start_angle,
            'sweep_angle':   self._sweep_angle,
            'arc_equal_radius': self._arc_equal_radius,
            'arc_end_angle': self._arc_end_angle,
            'parallel':      self._parallel,
            'collinear':     self._collinear,
            'perpendicular': self._perpendicular,
            'equal':         self._equal,
            'equal_curve_length': self._equal_curve_length,
            'equal_angle':   self._equal_angle,
            'equal_point_line_distance': self._equal_point_line_distance,
            'length_ratio':  self._length_ratio,
            'length_difference': self._length_difference,
            'fixed_point':   self._fixed_point,
            'midpoint':      self._midpoint,
            'concentric':    self._concentric,
            'symmetric':     self._symmetric,
            'horizontally_symmetric': self._horizontally_symmetric,
            'vertically_symmetric': self._vertically_symmetric,
            'tangent':       self._tangent,
            'curvature':     self._curvature,
            'on_curve':      self._on_curve,
            'pierce':        self._pierce,
            'on_parabola':   self._on_parabola,
            'above':         self._above,
            'left_of':       self._left_of,
            'taller':        self._taller,
            'inside':        self._inside,
            'centered':      self._centered,
            'block_along':   self._block_along,
            'block_across':  self._block_across,
        }
        handler = dispatch.get(kind)
        if handler is None:
            return []
        self._current_expr = expr
        try:
            return handler(expr)
        except (KeyError, AttributeError):
            return []
        finally:
            self._current_expr = None

    # ── Constraint implementations ────────────────────────────────────────────

    def _coincident(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two points occupy the same position: ax=bx, ay=by.

        Construction wrappers unwrap. Mixed line/circle is not a
        residual. A pair that starts apart and never sees this stays
        apart.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        if self._skip_duplicate_derived_end_coincident(a, b):
            return []
        ax, ay = self._point_syms(a)
        bx, by = self._point_syms(b)
        return [ax - bx, ay - by]

    def _merge(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """In-sketch merge is the coincident residual.

        Same two rows as ``_coincident`` (``ax − bx``, ``ay − by``),
        including the derived-end skip so a merge + coincident pair
        does not double-count. Across sketches, ``reference_xy``
        pins the first point to the second's projected SI position
        (a frozen reference, not a live variable).
        """
        target = expr.params.get('reference_xy')
        if target is not None:
            a = self._geom(expr.lhs)
            if not isinstance(a, SketchPoint):
                return []
            ax, ay = self._point_syms(a)
            return [ax - float(target[0]), ay - float(target[1])]
        return self._coincident(expr)

    def _horizontal(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Line is horizontal: start_y == end_y.

        Linear, so the reducer usually finishes it. Construction
        wrappers unwrap. A sloped start that never sees this residual
        stays sloped.
        """
        line = self._geom(expr.lhs)
        if not isinstance(line, SketchLine):
            return []
        start, end = self._measured_line_ends(line)
        _, ay = self._point_syms(start)
        _, by = self._point_syms(end)
        return [ay - by]

    def _vertical(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Line is vertical: start_x == end_x.

        Same unwrap and linear form as ``_horizontal``.
        """
        line = self._geom(expr.lhs)
        if not isinstance(line, SketchLine):
            return []
        start, end = self._measured_line_ends(line)
        ax, _ = self._point_syms(start)
        bx, _ = self._point_syms(end)
        return [ax - bx]

    def _measured_line_ends(self, line: SketchLine):
        """Points a trimmed line is measured along.

        Shared with ``ConstraintExpr.measured_value`` via
        :func:`kenforma.sketch._base.measured_line_ends`. A fillet or
        chamfer stores the virtual sharp on the end it trimmed
        (``_extent_start`` / ``_extent_end``). Length, direction, and
        point-on-line use that sharp-to-sharp support, so a short
        visible segment cannot collapse and make the residual vanish.
        A line that has not been trimmed measures its geometric ends,
        which is the same pair.
        """
        return measured_line_ends(line)

    def _length(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """
        Line has specified length.

        Uses squared form for smoothness:
            (bx-ax)² + (by-ay)² - target² = 0
        """
        line = expr.lhs
        if not isinstance(line, SketchLine) or expr.rhs is None:
            return []
        target = self._to_si_length(expr.rhs)
        start, end = self._measured_line_ends(line)
        ax, ay = self._point_syms(start)
        bx, by = self._point_syms(end)
        dx, dy = bx - ax, by - ay
        return [dx**2 + dy**2 - target**2]

    def _arc_sweep_expr(self, arc: SketchArc) -> sp.Expr:
        """Signed sweep from the arc direction, remapped every evaluation.

        CCW arcs use (0, 2π]; clockwise arcs use [−2π, 0). The
        sense is the authored sweep sign (a stored zero is CCW).
        """
        sx, sy = self._point_syms(arc.start)
        ex, ey = self._point_syms(arc.end)
        cx, cy = self._point_syms(arc.center)
        vx, vy = sx - cx, sy - cy
        wx, wy = ex - cx, ey - cy
        ccw = float(arc.sweep_angle) >= 0.0
        return oriented_arc_sweep(
            vx * wy - vy * wx, vx * wx + vy * wy, ccw,
        )

    def _entity_length_expr(self, entity) -> sp.Expr | None:
        """Symbolic SI length of one path segment, or None if unsupported."""
        geom = self._geom(entity)
        if isinstance(geom, SketchLine):
            start, end = self._measured_line_ends(geom)
            ax, ay = self._point_syms(start)
            bx, by = self._point_syms(end)
            # ε² keeps ∇sqrt finite if a segment collapses mid-solve.
            return sp.sqrt((bx - ax)**2 + (by - ay)**2 + _COLLINEAR_EPS2)
        if isinstance(geom, SketchArc):
            # Lock the authored sign so the residual stays smooth
            # (no Abs) and lambdifies with the existing atan2 map.
            sign = 1.0 if float(geom.sweep_angle) >= 0.0 else -1.0
            radius = sp.sqrt(self._radius2_expr(geom) + _COLLINEAR_EPS2)
            return radius * (sign * self._arc_sweep_expr(geom))
        return None

    def _path_length(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Chained line/arc path has a specified SI length.

        Residual is ``Σ length(eᵢ) − target``. One row, one DOF.
        Construction wrappers unwrap. An empty or unsupported path
        is not a residual (the factory already refuses those).
        """
        items = expr.lhs
        if isinstance(items, (list, tuple)):
            seq = items
        elif isinstance(self._geom(items), (SketchLine, SketchArc)):
            seq = (items,)
        else:
            return []
        if expr.rhs is None:
            return []
        parts = []
        for item in seq:
            length = self._entity_length_expr(item)
            if length is None:
                return []
            parts.append(length)
        if not parts:
            return []
        target = self._to_si_length(expr.rhs)
        total = parts[0]
        for part in parts[1:]:
            total = total + part
        return [total - target]

    def _arc_length(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Arc length ``radius × |sweep|`` equals the authored Quantity.

        One row, one DOF. Construction wrappers unwrap. A non-arc
        operand is not a residual (the factory already refuses it).
        """
        entity = self._geom(expr.lhs)
        if not isinstance(entity, SketchArc) or expr.rhs is None:
            return []
        target = self._to_si_length(expr.rhs)
        return [self._entity_length_expr(entity) - target]

    def _distance(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Distance between two points (squared form).

        ``sk.distance(a, b) == value``. Construction wrappers unwrap.
        Mixed line/circle is not a residual. A pair that starts off
        the target and never sees this stays where it was.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        if expr.value is None:
            return []
        target = self._to_si_length(expr.value)
        ax, ay = self._point_syms(a)
        bx, by = self._point_syms(b)
        dx, dy = bx - ax, by - ay
        return [dx**2 + dy**2 - target**2]

    def _block_frame(self, expr: ConstraintExpr):
        """Point / origin / axis symbols and the stored target scalar."""
        point = self._geom(expr.lhs)
        origin = self._geom(expr.rhs)
        axis = self._geom(expr.params.get('axis'))
        if not (
            isinstance(point, SketchPoint)
            and isinstance(origin, SketchPoint)
            and isinstance(axis, SketchPoint)
        ):
            return None
        target = expr.params.get('target')
        if target is None:
            return None
        return (
            self._point_syms(point),
            self._point_syms(origin),
            self._point_syms(axis),
            float(target),
        )

    def _block_along(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """(P − O) · (A − O) = target in the block baseline frame."""
        frame = self._block_frame(expr)
        if frame is None:
            return []
        (px, py), (ox, oy), (ax, ay), target = frame
        return [(px - ox) * (ax - ox) + (py - oy) * (ay - oy) - target]

    def _block_across(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """(P − O) × (A − O) = target. Signed; a mirror flips the sign."""
        frame = self._block_frame(expr)
        if frame is None:
            return []
        (px, py), (ox, oy), (ax, ay), target = frame
        return [(px - ox) * (ay - oy) - (py - oy) * (ax - ox) - target]

    def _drawn_dir(self, line: SketchLine) -> tuple[float, float]:
        """Authored direction of ``line`` (SI). Build-time constant."""
        start, end = self._measured_line_ends(line)
        return (float(end.x) - float(start.x), float(end.y) - float(start.y))

    @staticmethod
    def _angle_align_sign(
        dax: float, day: float, dbx: float, dby: float, target: float,
    ) -> int:
        """Which 180° root the drawn geometry is closer to.

        ``sin(θ − target)`` is zero at ``θ = target`` and at
        ``θ = target + π``. A 90° target is the textbook case: ``-dot``
        vanishes at both +90° and −90°, so L-BFGS can take either. The
        sign is locked from the authored directions: ``+1`` keeps
        ``θ = target`` (Q starts above a +X line → +90°); ``−1`` keeps
        the antipode when that is the nearer root.

        A relative tie band (``|align| ≤ 1e-12·|a||b|``, including a
        zero-length operand) takes the asked-for sign ``+1``. At 90°,
        ``cos(π/2)`` leftover would otherwise give collinear-forward
        ``+1`` and collinear-reversed ``−1`` though both are ties.
        """
        cross = dax * dby - day * dbx
        dot = dax * dbx + day * dby
        align = dot * math.cos(target) + cross * math.sin(target)
        scale = math.hypot(dax, day) * math.hypot(dbx, dby)
        if scale == 0.0 or abs(align) <= _ANGLE_ALIGN_TIE_REL * scale:
            return 1
        return 1 if align > 0.0 else -1

    @staticmethod
    def _entity_sort_name(entity) -> str:
        """Stable lex name for the side-constraint scan (#3259 / KR-B N1)."""
        return getattr(_unwrap_sketch_geom(entity), 'name', '') or ''

    def _ensure_side_cache(self) -> None:
        """Coincident adjacency and fixed sets, once per builder."""
        if self._chain_fixed is not None:
            return
        adj: dict[int, list] = {}
        id_to_pt: dict[int, SketchPoint] = {}
        for item in self._sketch.constraints:
            if item.kind != 'coincident':
                continue
            a, b = self._geom(item.lhs), self._geom(item.rhs)
            if isinstance(a, SketchPoint) and isinstance(b, SketchPoint):
                adj.setdefault(id(a), []).append(b)
                adj.setdefault(id(b), []).append(a)
                id_to_pt[id(a)] = a
                id_to_pt[id(b)] = b
        self._coinc_adj = adj
        direct: set[int] = set()
        origin = getattr(self._sketch, 'origin', None)
        if isinstance(origin, SketchPoint):
            direct.add(id(origin))
        for name, point in getattr(self._sketch, '_points', {}).items():
            if not isinstance(point, SketchPoint):
                continue
            if name == 'origin':
                direct.add(id(point))
            var = self._reg.get(f'{point.name}_x')
            if var is not None and var.fixed:
                direct.add(id(point))
        for item in self._sketch.constraints:
            if item.kind != 'fixed_point':
                continue
            point = self._geom(item.lhs)
            if isinstance(point, SketchPoint):
                direct.add(id(point))
        self._direct_fixed = direct
        chain = set(direct)
        seen: set[int] = set()
        for seed in id_to_pt.values():
            if id(seed) in seen:
                continue
            comp: list[SketchPoint] = []
            stack = [seed]
            while stack:
                point = stack.pop()
                pid = id(point)
                if pid in seen:
                    continue
                seen.add(pid)
                comp.append(point)
                stack.extend(adj.get(pid, ()))
            if any(id(point) in direct for point in comp):
                chain.update(id(point) for point in comp)
        self._chain_fixed = chain

    def _walk_coincident(self, seed: SketchPoint) -> list[SketchPoint]:
        """``seed`` and every point joined to it by ``coincident``."""
        self._ensure_side_cache()
        seen: list[SketchPoint] = []
        seen_ids: set[int] = set()
        stack = [seed]
        adj = self._coinc_adj or {}
        while stack:
            point = stack.pop()
            if point is None or id(point) in seen_ids:
                continue
            seen_ids.add(id(point))
            seen.append(point)
            stack.extend(adj.get(id(point), ()))
        return seen

    def _points_joined(self, a: SketchPoint, b: SketchPoint) -> bool:
        return a is b or any(p is b for p in self._walk_coincident(a))

    def _point_is_dimension_held(self, point: SketchPoint) -> bool:
        """True when H/V + length on a line through ``point`` pins it.

        The other end must already be fixed or chain-fixed. That is
        the NA3 / KR-B B3 case: A is placed by ``horizontal`` +
        ``length``, not ``fixed_point``.
        """
        self._ensure_side_cache()
        if id(point) in (self._chain_fixed or ()):
            return True
        for item in self._sketch.constraints:
            if item.kind not in ('horizontal', 'vertical'):
                continue
            if getattr(item, 'is_reference', False):
                continue
            line = self._geom(item.lhs)
            if not isinstance(line, SketchLine):
                continue
            start = self._geom(line.start)
            end = self._geom(line.end)
            if not (isinstance(start, SketchPoint) and isinstance(end, SketchPoint)):
                continue
            if point is not start and point is not end:
                continue
            other = end if point is start else start
            if id(other) not in (self._chain_fixed or ()):
                continue
            if self._constrained_length_si(line) is not None:
                return True
            # Distance between the two ends is the same pin (KR-B S1).
            for dist in self._sketch.constraints:
                if dist.kind != 'distance' or getattr(dist, 'is_reference', False):
                    continue
                a, b = self._geom(dist.lhs), self._geom(dist.rhs)
                if (
                    (a is start and b is end)
                    or (a is end and b is start)
                    or (a is point and b is other)
                    or (a is other and b is point)
                ):
                    return True
        return False

    def _point_is_fixed(self, point: SketchPoint) -> bool:
        """True when ``point`` cannot move.

        Origin, a registry-fixed variable, and ``fixed_point`` count.
        So does a ``coincident`` chain that reaches any of those
        (#3265 / KR-A B1). Built once per builder (#3265 R2).
        A line end placed by horizontal/vertical + length on a held
        partner is held too (#3280 KR-B B3 / S1).
        """
        self._ensure_side_cache()
        if id(point) in (self._chain_fixed or ()):
            return True
        return self._point_is_dimension_held(point)

    def _pivot_of(
        self,
        rot: SketchLine,
        other: SketchLine | None,
    ) -> SketchPoint | None:
        """Pivot of ``rot``, or ``None`` when the two-mover fallback applies.

        1. The end shared with ``other`` (same object or ``coincident``).
        2. The unique end that is fixed / origin / coincident to one.
        3. ``None`` — ambiguous; caller uses main's two-mover scan
           (#3265 / KR-A B1).
        """
        start = self._geom(rot.start)
        end = self._geom(rot.end)
        if not (isinstance(start, SketchPoint) and isinstance(end, SketchPoint)):
            return None
        if other is not None:
            o0 = self._geom(other.start)
            o1 = self._geom(other.end)
            shared = [
                cand for cand in (start, end)
                if (
                    isinstance(o0, SketchPoint) and self._points_joined(cand, o0)
                ) or (
                    isinstance(o1, SketchPoint) and self._points_joined(cand, o1)
                )
            ]
            if len(shared) == 1:
                return shared[0]
        start_fixed = self._point_is_fixed(start)
        end_fixed = self._point_is_fixed(end)
        if start_fixed and not end_fixed:
            return start
        if end_fixed and not start_fixed:
            return end
        return None

    def _constrained_length_si(self, line: SketchLine) -> float | None:
        """Authored ``length`` on ``line`` in SI, or ``None`` if free."""
        for item in self._sketch.constraints:
            if item.kind != 'length' or getattr(item, 'is_reference', False):
                continue
            if self._geom(item.lhs) is line and item.rhs is not None:
                return self._to_si_length(item.rhs)
        return None

    @staticmethod
    def _placed_xy(point, mover, placed) -> tuple[float, float]:
        if point is mover:
            return placed
        return (float(point.x), float(point.y))

    @staticmethod
    def _equality_prefers_asked(asked_res: float, anti_res: float) -> bool:
        """Asked residual is ≥4× smaller than a real antipode violation.

        Equalities are compared this way (not ``== 0``) because the
        detector holds the drawn length when no ``length`` is
        authored, so the asked placement can miss a constrained
        length by a few percent (#3259 / KR-A N2).
        """
        return anti_res > 1e-12 and asked_res * 4.0 <= anti_res

    @staticmethod
    def _ray_hits_circle(
        ox: float, oy: float, ux: float, uy: float,
        cx: float, cy: float, radius: float,
    ) -> bool:
        """True when the open ray ``O + t u`` (``t > 0``) meets the circle."""
        wx, wy = ox - cx, oy - cy
        mid = wx * ux + wy * uy
        const = wx * wx + wy * wy - radius * radius
        disc = mid * mid - const
        scale = max(wx * wx + wy * wy, radius * radius, 1.0)
        if disc < -_RAY_HIT_REL * scale:
            return False
        if disc < 0.0:
            disc = 0.0
        root = math.sqrt(disc)
        t_min = _RAY_HIT_REL * math.sqrt(scale)
        return (-mid - root) > t_min or (-mid + root) > t_min

    def _side_scan_items(self):
        """``above`` / ``left_of`` / cheap equalities, lex-sorted."""
        kinds = (
            'above', 'left_of', 'coincident', 'distance',
            'on_curve', 'horizontal', 'vertical',
        )
        items = [
            item for item in self._sketch.constraints
            if item.kind in kinds and not getattr(item, 'is_reference', False)
        ]
        items.sort(key=lambda item: (
            item.kind,
            self._entity_sort_name(item.lhs),
            self._entity_sort_name(item.rhs),
        ))
        return items

    def _circle_radius_locked(self, curve) -> bool:
        """True when the curve's radius cannot move independently.

        Circles use ``{name}_r``: absent, registry-fixed, or a
        driving ``radius`` dimension. An arc derives radius from
        centre and start, so it is locked by a radius dimension or
        when the centre and one end are held.
        """
        if isinstance(curve, SketchArc):
            for item in self._sketch.constraints:
                if getattr(item, 'is_reference', False):
                    continue
                if item.kind == 'radius' and self._geom(item.lhs) is curve:
                    return True
            return (
                self._point_is_fixed(curve.center)
                and (
                    self._point_is_fixed(curve.start)
                    or self._point_is_fixed(curve.end)
                )
            )
        var = self._reg.get(f'{curve.name}_r')
        if var is None or var.fixed:
            return True
        for item in self._sketch.constraints:
            if getattr(item, 'is_reference', False):
                continue
            if item.kind == 'radius' and self._geom(item.lhs) is curve:
                return True
        return False

    def _partner_is_held(self, partner, pivot) -> bool:
        """Fixed, or the same coincident component as the unique pivot."""
        if partner is None or not isinstance(partner, SketchPoint):
            return False
        if self._point_is_fixed(partner):
            return True
        return pivot is not None and self._points_joined(partner, pivot)

    def _partners_are_fixed(self, item, mover: SketchPoint, pivot) -> bool:
        """Equality kinds only: partner is fixed or joined to the pivot.

        ``above`` / ``left_of`` never call this (#3265 R2). When the
        pivot is ambiguous (``None``) only a chain-fixed partner
        counts — main's two-mover fallback.
        """
        kind = item.kind
        if kind in ('coincident', 'distance'):
            a, b = self._geom(item.lhs), self._geom(item.rhs)
            if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
                return False
            partner = b if mover is a else a if mover is b else None
            return self._partner_is_held(partner, pivot)
        if kind in ('horizontal', 'vertical'):
            line = self._geom(item.lhs)
            if not isinstance(line, SketchLine):
                return False
            a0, a1 = self._geom(line.start), self._geom(line.end)
            if mover is a0:
                return self._partner_is_held(a1, pivot)
            if mover is a1:
                return self._partner_is_held(a0, pivot)
            return False
        if kind == 'on_curve':
            curve = self._geom(item.rhs)
            if isinstance(curve, SketchLine):
                a0, a1 = self._geom(curve.start), self._geom(curve.end)
                return (
                    self._partner_is_held(a0, pivot)
                    and self._partner_is_held(a1, pivot)
                )
            if self._is_circle_like(curve):
                return (
                    self._partner_is_held(curve.center, pivot)
                    and self._circle_radius_locked(curve)
                )
        return False

    @staticmethod
    def _ray_meets_halfplane(
        ox: float, oy: float, ux: float, uy: float,
        kind: str, mover_is_lhs: bool,
        partner_x: float, partner_y: float, gap: float,
    ) -> bool:
        """True when some open-ray ``t > 0`` meets ``above`` / ``left_of``.

        ``t → 0+`` is the pivot itself (zero-length) and does not
        count: both roots share that point (#3266 / S1 rebuild).
        """
        t_min = 1e-9
        if kind == 'above':
            if mover_is_lhs:
                target = partner_y + gap
                if uy > 1e-15:
                    return True
                return oy + t_min * uy >= target
            target = partner_y - gap
            if uy < -1e-15:
                return True
            return oy + t_min * uy <= target
        if mover_is_lhs:
            target = partner_x - gap
            if ux < -1e-15:
                return True
            return ox + t_min * ux <= target
        target = partner_x + gap
        if ux > 1e-15:
            return True
        return ox + t_min * ux >= target

    def _side_halfplane_prefers(
        self,
        item,
        mover: SketchPoint,
        a: SketchPoint,
        b: SketchPoint,
        asked_a: tuple[float, float],
        asked_b: tuple[float, float],
        anti_a: tuple[float, float],
        anti_b: tuple[float, float],
        pivot_xy: tuple[float, float],
        asked_unit: tuple[float, float],
        constrained_length: float | None,
        *,
        prefer_anti: bool,
    ) -> bool:
        """Asked (or anti) half-plane is feasible and the other is not."""
        kind = item.kind
        gap = self._min_gap_si(item)
        if constrained_length is None:
            partner = b if mover is a else a
            asked_ok = self._ray_meets_halfplane(
                pivot_xy[0], pivot_xy[1], asked_unit[0], asked_unit[1],
                kind, mover is a, float(partner.x), float(partner.y), gap,
            )
            anti_ok = self._ray_meets_halfplane(
                pivot_xy[0], pivot_xy[1], -asked_unit[0], -asked_unit[1],
                kind, mover is a, float(partner.x), float(partner.y), gap,
            )
        else:
            ax, ay = asked_a
            bx, by = asked_b
            ax_n, ay_n = anti_a
            bx_n, by_n = anti_b
            if kind == 'above':
                asked_ok = (by + gap - ay) <= 0.0
                anti_ok = (by_n + gap - ay_n) <= 0.0
            else:
                asked_ok = (ax + gap - bx) <= 0.0
                anti_ok = (ax_n + gap - bx_n) <= 0.0
        if prefer_anti:
            return anti_ok and not asked_ok
        return asked_ok and not anti_ok

    def _side_constraint_prefers_asked(
        self,
        item,
        mover: SketchPoint,
        asked_xy: tuple[float, float],
        anti_xy: tuple[float, float],
        *,
        pivot_xy: tuple[float, float],
        asked_unit: tuple[float, float],
        constrained_length: float | None,
        pivot=None,
        prefer_anti: bool = False,
    ) -> bool:
        """True when ``item`` is met at the asked placement and broken at the antipode."""
        kind = item.kind
        if kind in ('above', 'left_of', 'coincident', 'distance'):
            a = self._geom(item.lhs)
            b = self._geom(item.rhs)
            if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
                return False
            if mover is not a and mover is not b:
                return False
            if kind in ('coincident', 'distance') and not self._partners_are_fixed(
                item, mover, pivot,
            ):
                return False
            if (
                kind in ('coincident', 'distance')
                and constrained_length is None
            ):
                partner = b if mover is a else a
                px, py = float(partner.x), float(partner.y)
                radius = 0.0
                if kind == 'distance':
                    if item.value is None:
                        return False
                    radius = self._to_si_length(item.value)
                ox, oy = pivot_xy
                ux, uy = asked_unit
                asked_hit = self._ray_hits_circle(
                    ox, oy, ux, uy, px, py, radius,
                )
                anti_hit = self._ray_hits_circle(
                    ox, oy, -ux, -uy, px, py, radius,
                )
                if prefer_anti:
                    return anti_hit and not asked_hit
                return asked_hit and not anti_hit
            ax, ay = self._placed_xy(a, mover, asked_xy)
            bx, by = self._placed_xy(b, mover, asked_xy)
            ax_n, ay_n = self._placed_xy(a, mover, anti_xy)
            bx_n, by_n = self._placed_xy(b, mover, anti_xy)
            if kind in ('above', 'left_of'):
                partner = b if mover is a else a
                if not self._point_is_fixed(partner):
                    return False
                return self._side_halfplane_prefers(
                    item, mover, a, b,
                    (ax, ay), (bx, by), (ax_n, ay_n), (bx_n, by_n),
                    pivot_xy, asked_unit, constrained_length,
                    prefer_anti=prefer_anti,
                )
            asked = math.hypot(ax - bx, ay - by)
            anti = math.hypot(ax_n - bx_n, ay_n - by_n)
            if kind == 'distance':
                if item.value is None:
                    return False
                target = self._to_si_length(item.value)
                asked = abs(asked - target)
                anti = abs(anti - target)
            if prefer_anti:
                asked, anti = anti, asked
            return self._equality_prefers_asked(asked, anti)

        if kind in ('horizontal', 'vertical'):
            line = self._geom(item.lhs)
            if not isinstance(line, SketchLine):
                return False
            # Geometric ends, not virtual sharps: a fillet stores the
            # sharp on ``_extent_*``, and matching those would skip a
            # constraint written on the visible start/end (#3265 N).
            a0, a1 = self._geom(line.start), self._geom(line.end)
            if not (isinstance(a0, SketchPoint) and isinstance(a1, SketchPoint)):
                return False
            if mover is not a0 and mover is not a1:
                return False
            if not self._partners_are_fixed(item, mover, pivot):
                return False
            ax, ay = self._placed_xy(a0, mover, asked_xy)
            bx, by = self._placed_xy(a1, mover, asked_xy)
            ax_n, ay_n = self._placed_xy(a0, mover, anti_xy)
            bx_n, by_n = self._placed_xy(a1, mover, anti_xy)
            if kind == 'horizontal':
                asked, anti = abs(ay - by), abs(ay_n - by_n)
            else:
                asked, anti = abs(ax - bx), abs(ax_n - bx_n)
            if prefer_anti:
                asked, anti = anti, asked
            return self._equality_prefers_asked(asked, anti)

        if kind == 'on_curve':
            point = self._geom(item.lhs)
            curve = self._geom(item.rhs)
            if not isinstance(point, SketchPoint) or point is not mover:
                return False
            if not self._partners_are_fixed(item, mover, pivot):
                return False
            if self._is_circle_like(curve) and constrained_length is None:
                cx, cy = float(curve.center.x), float(curve.center.y)
                radius = float(curve.radius)
                ox, oy = pivot_xy
                ux, uy = asked_unit
                asked_hit = self._ray_hits_circle(
                    ox, oy, ux, uy, cx, cy, radius,
                )
                anti_hit = self._ray_hits_circle(
                    ox, oy, -ux, -uy, cx, cy, radius,
                )
                if prefer_anti:
                    return anti_hit and not asked_hit
                return asked_hit and not anti_hit
            px, py = asked_xy
            px_n, py_n = anti_xy
            if isinstance(curve, SketchLine):
                c0, c1 = self._geom(curve.start), self._geom(curve.end)
                if not (isinstance(c0, SketchPoint) and isinstance(c1, SketchPoint)):
                    return False
                ax, ay = float(c0.x), float(c0.y)
                bx, by = float(c1.x), float(c1.y)
                asked = abs((px - ax) * (by - ay) - (py - ay) * (bx - ax))
                anti = abs((px_n - ax) * (by - ay) - (py_n - ay) * (bx - ax))
                if prefer_anti:
                    asked, anti = anti, asked
                return self._equality_prefers_asked(asked, anti)
            if self._is_circle_like(curve):
                cx, cy = float(curve.center.x), float(curve.center.y)
                r = float(curve.radius)
                asked = abs((px - cx)**2 + (py - cy)**2 - r**2)
                anti = abs((px_n - cx)**2 + (py_n - cy)**2 - r**2)
                if prefer_anti:
                    asked, anti = anti, asked
                return self._equality_prefers_asked(asked, anti)
        return False

    def _line_dir_at_pivot(
        self,
        line: SketchLine,
        pivot: SketchPoint,
        ox: float,
        oy: float,
    ) -> tuple[float, float]:
        """Direction of ``line`` with ``pivot`` placed at ``(ox, oy)``."""
        start = self._geom(line.start)
        end = self._geom(line.end)
        if not (isinstance(start, SketchPoint) and isinstance(end, SketchPoint)):
            return 0.0, 0.0

        def _xy(point):
            if point is pivot or self._points_joined(point, pivot):
                return ox, oy
            return float(point.x), float(point.y)

        x0, y0 = _xy(start)
        x1, y1 = _xy(end)
        return x1 - x0, y1 - y0

    def _angle_target_si(
        self,
        line_a: SketchLine,
        line_b: SketchLine | None,
    ) -> float | None:
        for item in self._sketch.constraints:
            if item.kind != 'angle' or item.value is None:
                continue
            if getattr(item, 'is_reference', False):
                continue
            lhs = self._geom(item.lhs)
            if lhs is line_a and (
                line_b is None or self._geom(item.rhs) is line_b
            ):
                return self._to_si_angle(item.value)
            if lhs is line_b and self._geom(item.rhs) is line_a:
                return self._to_si_angle(item.value)
        return None

    @staticmethod
    def _inscribed_angle_circles(
        px: float, py: float, qx: float, qy: float, alpha: float,
    ) -> list[tuple[float, float, float]]:
        """Circles on which chord PQ subtends inscribed angle ``alpha``."""
        dx, dy = qx - px, qy - py
        span = math.hypot(dx, dy)
        sine = math.sin(alpha)
        if span < 1e-15 or abs(sine) < 1e-15:
            return []
        mx, my = 0.5 * (px + qx), 0.5 * (py + qy)
        radius = span / (2.0 * abs(sine))
        height = radius * math.cos(alpha)
        nx, ny = -dy / span, dx / span
        first = (mx + height * nx, my + height * ny, radius)
        second = (mx - height * nx, my - height * ny, radius)
        if math.hypot(first[0] - second[0], first[1] - second[1]) < 1e-12 * radius:
            return [first]
        return [first, second]

    @staticmethod
    def _circle_circle_intersections(
        c0: tuple[float, float],
        r0: float,
        c1: tuple[float, float],
        r1: float,
    ) -> list[tuple[float, float]]:
        """Intersection points of two circles, or empty when they miss."""
        x0, y0 = c0
        x1, y1 = c1
        dx, dy = x1 - x0, y1 - y0
        dist = math.hypot(dx, dy)
        if dist < 1e-15 or r0 < 0.0 or r1 < 0.0:
            return []
        if dist > r0 + r1 + 1e-12 or dist < abs(r0 - r1) - 1e-12:
            return []
        along = (r0 * r0 - r1 * r1 + dist * dist) / (2.0 * dist)
        height_sq = r0 * r0 - along * along
        if height_sq < -1e-16:
            return []
        mx = x0 + along * dx / dist
        my = y0 + along * dy / dist
        if height_sq < 1e-28:
            return [(mx, my)]
        height = math.sqrt(max(height_sq, 0.0))
        rx, ry = -dy / dist * height, dx / dist * height
        return [(mx + rx, my + ry), (mx - rx, my - ry)]

    def _held_base_drawn_root_meets_side(
        self,
        item,
        shared: SketchPoint,
        rotating_line: SketchLine,
        other_line: SketchLine | None,
        *,
        far_align: bool = True,
    ) -> bool:
        """True when a held-base pivot placement still meets ``item``.

        Both far ends are held (the two-mover / Thales case). Sample
        the inscribed-angle locus. ``far_align`` True keeps the
        drawn-far winding (``align < 0``, the yield path); False
        keeps the asked winding. If any sample satisfies the side
        constraint, flipping would abandon a still-valid root
        (#3266).
        """
        if other_line is None or item.kind not in ('above', 'left_of'):
            return False
        far_a = self._other_far_end(rotating_line, shared)
        far_b = self._other_far_end(other_line, shared)
        if far_a is None or far_b is None:
            return False
        if not (self._point_is_fixed(far_a) and self._point_is_fixed(far_b)):
            return False
        target = self._angle_target_si(rotating_line, other_line)
        if target is None:
            return False
        px, py = float(far_a.x), float(far_a.y)
        qx, qy = float(far_b.x), float(far_b.y)
        a = self._geom(item.lhs)
        b = self._geom(item.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return False
        gap = self._min_gap_si(item)
        length = self._constrained_length_si(rotating_line)
        other_len = self._constrained_length_si(other_line)
        ct, st = math.cos(target), math.sin(target)
        # Primary uses (line_a, line_b) order. When this scan is on
        # line_b, asked_dir was built from line_a; swap dirs to match.
        expr_lhs = None
        for cand in self._sketch.constraints:
            if cand.kind != 'angle' or getattr(cand, 'is_reference', False):
                continue
            lhs = self._geom(cand.lhs)
            rhs = self._geom(cand.rhs)
            if lhs is rotating_line and (
                other_line is None or rhs is other_line
            ):
                expr_lhs = lhs
                break
            if lhs is other_line and rhs is rotating_line:
                expr_lhs = lhs
                break
        samples: list[tuple[float, float]] = []
        for cx, cy, radius in self._inscribed_angle_circles(
            px, py, qx, qy, target,
        ):
            if length is None and other_len is None:
                for k in range(48):
                    ang = 2.0 * math.pi * k / 48.0
                    samples.append((
                        cx + radius * math.cos(ang),
                        cy + radius * math.sin(ang),
                    ))
                continue
            # Length-constrained: the 48-sample 1e-4 filter misses the
            # two analytic roots and the gate fails open (#3280 B2).
            if length is not None:
                hits = self._circle_circle_intersections(
                    (cx, cy), radius, (px, py), length,
                )
            else:
                hits = self._circle_circle_intersections(
                    (cx, cy), radius, (qx, qy), other_len,
                )
            for ox, oy in hits:
                if other_len is not None and length is not None:
                    if abs(math.hypot(ox - qx, oy - qy) - other_len) > 1e-9:
                        continue
                samples.append((ox, oy))
        for ox, oy in samples:
            if math.hypot(ox - px, oy - py) < 1e-9:
                continue
            if math.hypot(ox - qx, oy - qy) < 1e-9:
                continue
            dax, day = self._line_dir_at_pivot(
                rotating_line, shared, ox, oy,
            )
            dbx, dby = self._line_dir_at_pivot(
                other_line, shared, ox, oy,
            )
            if expr_lhs is other_line:
                dax, day, dbx, dby = dbx, dby, dax, day
            cross = dax * dby - day * dbx
            dot = dax * dbx + day * dby
            primary = cross * ct - dot * st
            scale = math.hypot(dax, day) * math.hypot(dbx, dby)
            if scale < 1e-15 or abs(primary) > 1e-6 * max(scale, 1.0):
                continue
            align = dot * ct + cross * st
            if far_align:
                if align >= 0.0:
                    continue
            elif align < 0.0:
                continue

            def _xy(point):
                if point is shared or self._points_joined(point, shared):
                    return ox, oy
                return float(point.x), float(point.y)

            ax, ay = _xy(a)
            bx, by = _xy(b)
            if item.kind == 'above' and (by + gap - ay) <= 1e-9:
                return True
            if item.kind == 'left_of' and (ax + gap - bx) <= 1e-9:
                return True
        return False

    def _other_far_end(
        self,
        other_line: SketchLine | None,
        pivot: SketchPoint | None,
    ) -> SketchPoint | None:
        """Far end of ``other_line`` relative to ``pivot``.

        Used to gate the two-mover yield: a pivot-only side
        constraint must not flip the drawn root unless both
        far ends are held (#3266).
        """
        if other_line is None or pivot is None:
            return None
        start = self._geom(other_line.start)
        end = self._geom(other_line.end)
        if not (isinstance(start, SketchPoint) and isinstance(end, SketchPoint)):
            return None
        start_join = self._points_joined(start, pivot)
        end_join = self._points_joined(end, pivot)
        if start_join and not end_join:
            return end
        if end_join and not start_join:
            return start
        return None

    def _angle_side_forces_asked_target(
        self,
        rotating_line: SketchLine,
        asked_dir: tuple[float, float],
        other_line: SketchLine | None = None,
        prefer_anti: bool = False,
    ) -> bool:
        """True when another constraint already requires the asked root.

        The orientation hinge otherwise forbids the whole opposite
        half-plane. A sketch drawn on the far side (align < 0) whose
        other constraints hold the free end on the asked-target side
        then cannot converge (#3253 / KR-A S1). Narrow the far-side
        lock: if a point–point ``above`` / ``left_of`` on the free
        end of ``rotating_line`` is satisfied at the asked-target
        placement and violated at the antipode, take the asked-for
        sign so that root stays feasible.

        The pivot is ``_pivot_of``: the end shared with ``other_line``,
        else the unique fixed / origin-coincident end. Both ends
        fixed yields nothing. If the pivot is still ambiguous the
        scan is main's two-mover fallback — it does not claim a
        unique free end (#3265 / KR-A B1).

        Endpoints are the geometric start/end for mover identity
        (that is what ``above(q, o)`` names). Coordinates come from
        ``_measured_line_ends`` so a trimmed line uses the same
        virtual sharps as ``_drawn_dir`` (#3259 / KR-A N1). A
        ``length`` on the rotating line is used for both spots;
        otherwise the drawn length is kept (#3259 / KR-A N2,
        #3265 / KR-A S1-new). A constraint on the visible end of a
        filleted line is matched to ``line.start`` / ``line.end``,
        not the virtual sharp.

        Point–point ``coincident`` / ``distance``, ``on_curve`` on
        a line or circle, and ``horizontal`` / ``vertical`` on a
        line that includes the free end also yield when the asked
        residual is at least 4× smaller than a real antipode
        violation (or, with free length, when the asked ray can
        satisfy a distance / circle and the antipode ray cannot).
        Equality partners must be fixed or joined to the unique
        pivot. ``above`` / ``left_of`` yield only on a held
        base (pivot + other far, or both fars / Thales) so a
        free arm cannot force an unauthorized flip (#3266).
        ``prefer_anti`` (+1 → −1) is honoured on every kind: H/V,
        on_curve, and the free-length ray swap asked/anti the same
        way above/left_of and held coincident/distance do (#3280).
        A directly-fixed end is never a mover (#3265 R3 / NA3).
        A chain-fixed (not direct) mover is scanned only for
        ``coincident`` (#3265 R4 / KR-B). If the far end is
        directly fixed and the pivot is not, fall back to
        two-mover only when the other line's far end is also
        held (Thales / both-base-fixed). A pivot-only
        ``above`` / ``left_of`` is then met by moving the free
        pivot; yielding would flip a still-feasible drawn root
        (#3266). A start-mover free-length ray uses ``−u``
        (#3265 R4 / QA2 NA4).
        The scan is lex-sorted by ``(kind, lhs name, rhs name)``
        (#3259 / KR-B N1).
        """
        start = self._geom(rotating_line.start)
        end = self._geom(rotating_line.end)
        if not (isinstance(start, SketchPoint) and isinstance(end, SketchPoint)):
            return False
        self._ensure_side_cache()
        if (
            id(start) in (self._direct_fixed or ())
            and id(end) in (self._direct_fixed or ())
        ):
            return False
        meas_start, meas_end = self._measured_line_ends(rotating_line)
        if not (isinstance(meas_start, SketchPoint)
                and isinstance(meas_end, SketchPoint)):
            return False
        sx, sy = float(meas_start.x), float(meas_start.y)
        ex, ey = float(meas_end.x), float(meas_end.y)
        drawn = math.hypot(ex - sx, ey - sy)
        nx, ny = asked_dir
        norm = math.hypot(nx, ny)
        if drawn == 0.0 or norm == 0.0:
            return False
        ux, uy = nx / norm, ny / norm
        constrained = self._constrained_length_si(rotating_line)
        length = constrained if constrained is not None else drawn
        pivot = self._pivot_of(rotating_line, other_line)
        shared = pivot
        far = (
            end if pivot is start else
            start if pivot is end else None
        )
        # Far end directly fixed and pivot not: two-mover only
        # when the other line's far end is also held (#3266).
        if (
            far is not None
            and id(far) in (self._direct_fixed or ())
            and id(pivot) not in (self._direct_fixed or ())
        ):
            other_far = self._other_far_end(other_line, pivot)
            if other_far is not None and self._point_is_fixed(other_far):
                pivot = None
        if pivot is start:
            movers = (
                (end, (sx + length * ux, sy + length * uy),
                 (sx - length * ux, sy - length * uy), (sx, sy), (ux, uy)),
            )
        elif pivot is end:
            movers = (
                (start, (ex - length * ux, ey - length * uy),
                 (ex + length * ux, ey + length * uy), (ex, ey), (-ux, -uy)),
            )
        else:
            # Ambiguous: main's two-mover scan (#3265 / KR-A B1).
            if self._point_is_fixed(start) and self._point_is_fixed(end):
                return False
            movers = (
                (end, (sx + length * ux, sy + length * uy),
                 (sx - length * ux, sy - length * uy), (sx, sy), (ux, uy)),
                (start, (ex - length * ux, ey - length * uy),
                 (ex + length * ux, ey + length * uy), (ex, ey), (-ux, -uy)),
            )
        for item in self._side_scan_items():
            for mover, asked_xy, anti_xy, pivot_xy, unit in movers:
                if mover is pivot:
                    continue
                # Directly-fixed points do not move (#3265 R3 / QA2 NA3).
                if id(mover) in (self._direct_fixed or ()):
                    continue
                # Chain-fixed (not direct) only for coincident (#3265 R4).
                if (
                    id(mover) in (self._chain_fixed or ())
                    and item.kind != 'coincident'
                ):
                    continue
                # Dimension-placed (H/V + length) is held, not a mover
                # (#3280 KR-B B3).
                if (
                    self._point_is_dimension_held(mover)
                    and id(mover) not in (self._chain_fixed or ())
                ):
                    continue
                if not self._side_constraint_prefers_asked(
                    item, mover, asked_xy, anti_xy,
                    pivot_xy=pivot_xy, asked_unit=unit,
                    constrained_length=constrained,
                    pivot=pivot,
                    prefer_anti=prefer_anti,
                ):
                    continue
                if item.kind in ('above', 'left_of'):
                    if (
                        pivot is None
                        and shared is not None
                        and self._held_base_drawn_root_meets_side(
                            item, shared, rotating_line, other_line,
                            far_align=not prefer_anti,
                        )
                    ):
                        continue
                    # Antipode force (+1 → −1) only on a held base.
                    # A free arm can meet the side without a root
                    # flip; the one-way S1 yield stays ungated.
                    if prefer_anti:
                        other_far = self._other_far_end(other_line, shared)
                        if not (
                            shared is not None
                            and self._point_is_fixed(shared)
                            and other_far is not None
                            and self._point_is_fixed(other_far)
                        ):
                            continue
                return True
        return False

    def _angle_hinge_sign(
        self,
        dax: float,
        day: float,
        dbx: float,
        dby: float,
        target: float,
        rotating_line: SketchLine,
        asked_dir: tuple[float, float],
        alt_line: SketchLine | None = None,
        alt_dir: tuple[float, float] | None = None,
    ) -> int:
        """Drawn-winding sign, flipped when a held-base side forces the other root."""
        sign = self._angle_align_sign(dax, day, dbx, dby, target)
        lock = self._hinge_lock
        if isinstance(lock, (set, frozenset)):
            expr = getattr(self, '_current_expr', None)
            if expr is not None and id(expr) in lock:
                return -1 if sign >= 0 else 1
            return 1 if sign >= 0 else -1
        if lock == 'drawn':
            return 1 if sign >= 0 else -1
        if lock == 'flip':
            return -1 if sign >= 0 else 1
        if sign >= 0:
            if self._angle_side_forces_asked_target(
                rotating_line, asked_dir, other_line=alt_line,
                prefer_anti=True,
            ):
                return -1
            if alt_line is not None and alt_dir is not None:
                if self._angle_side_forces_asked_target(
                    alt_line, alt_dir, other_line=rotating_line,
                    prefer_anti=True,
                ):
                    return -1
            return sign
        if self._angle_side_forces_asked_target(
            rotating_line, asked_dir, other_line=alt_line,
        ):
            return 1
        if alt_line is not None and alt_dir is not None:
            if self._angle_side_forces_asked_target(
                alt_line, alt_dir, other_line=rotating_line,
            ):
                return 1
        return sign

    def _angle_orientation_hinge(
        self,
        cross: sp.Expr,
        dot: sp.Expr,
        target: float,
        sign: int,
    ) -> sp.Expr:
        """Inactive on the preferred half-plane; pulls off the antipode.

        ``align = |a||b|·cos(θ − target)`` is ``+|a||b|`` at the
        preferred root and ``−|a||b|`` at the reflected one. The hinge
        is a ``max(0, ·)`` like ``above`` / ``left_of``, so a satisfied
        preferred root does not add Jacobian rank.
        """
        align = dot * sp.cos(target) + cross * sp.sin(target)
        return self._inequality_hinge(-float(sign) * align)

    def _angle(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """
        Angle constraint.

        If rhs is None: angle of line from +X axis.
        If rhs is a SketchLine: angle between two lines.

        The sin residual is zero at ``target`` and ``target + π``. A
        second hinge, locked from the drawn geometry, keeps the
        orientation of the initial guess so a re-solve cannot flip a
        dimension to the other side (#3046). The far-side lock yields
        to an ``above`` / ``left_of`` that already requires the
        asked-target half-plane, so that sketch converges as it did
        before the hinge (#3253 / KR-A S1). The yield also covers
        point–point ``coincident`` / ``distance``, ``on_curve`` on a
        line or circle, and ``horizontal`` / ``vertical`` on a line
        that includes the free end (#3259). Two-line ``sk.angle``
        scans ``line_b`` and ``line_a``. ``sk.perpendicular`` is
        still unsigned ``−dot`` and is not this hinge.

        A held-base side constraint that is only feasible on the
        antipode flips ``+1 → −1`` (reverse + ``above`` /
        ``left_of``). Equation-driven ``SketchCurve`` ``on_curve``
        is still not scanned (#3266). A pivot-only side
        constraint no longer flips a still-feasible drawn root
        (#3266). Two-mover yield stays for the both-base-fixed
        (Thales) case, where the drawn configuration is not on a
        valid side.
        """
        line_a = expr.lhs
        if not isinstance(line_a, SketchLine) or expr.value is None:
            return []
        target = self._to_si_angle(expr.value)
        a0, a1 = self._measured_line_ends(line_a)
        ax, ay = self._point_syms(a0)
        bx, by = self._point_syms(a1)
        dx_a   = bx - ax
        dy_a   = by - ay

        if expr.rhs is None or not isinstance(expr.rhs, SketchLine):
            # Angle from +X: dy * cos(θ) - dx * sin(θ) = 0
            primary = dy_a * sp.cos(target) - dx_a * sp.sin(target)
            dax, day = self._drawn_dir(line_a)
            asked_dir = (math.cos(target), math.sin(target))
            sign = self._angle_hinge_sign(
                1.0, 0.0, dax, day, target, line_a, asked_dir,
            )
            return [primary, self._angle_orientation_hinge(
                dy_a, dx_a, target, sign,
            )]
        else:
            line_b = expr.rhs
            b0, b1 = self._measured_line_ends(line_b)
            cx, cy = self._point_syms(b0)
            dx2, dy2 = self._point_syms(b1)
            dx_b = dx2 - cx
            dy_b = dy2 - cy
            # |a||b|·sin(θ) and |a||b|·cos(θ) for θ measured from line
            # a to line b, which is the order the call reads in:
            # sk.angle(a, b) == 45 * degree puts b 45 degrees off a.
            # The old form had these two the other way round, which no
            # test could catch while tan() was throwing the sign away.
            cross = dx_a * dy_b - dy_a * dx_b
            dot   = dx_a * dx_b + dy_a * dy_b
            # sin(θ − target), scaled by |a||b|. Was `cross - dot*tan(target)`,
            # which is the same root set but two things worse, and neither
            # was visible until ConstraintExpr.__eq__ stopped discarding
            # `rhs` and made this branch reachable at all:
            #
            #   * `tan(90°)` is ~1.6e16 in floating point, so asking for a
            #     perpendicular by angle produced a residual that swamped
            #     every other equation in the system. This form is just
            #     `-dot` there, which is the textbook perpendicularity
            #     residual.
            #   * dividing the sine out lost the sign: `tan` has period π,
            #     so +45° and -45° are the same root. They still are here —
            #     θ and θ+180° name the same pair of lines, which is
            #     inherent to an unsigned angle between two lines and not
            #     something a residual can decide — but the *sign* of the
            #     45° is now pinned, and the solver converges on the target
            #     rather than on its reflection.
            #
            # #3046: the two roots are still in the sin residual. The
            # hinge below selects the one nearer the authored winding
            # so L-BFGS cannot flip +90° to −90° on a re-solve.
            dax, day = self._drawn_dir(line_a)
            dbx, dby = self._drawn_dir(line_b)
            ct, st = math.cos(target), math.sin(target)
            asked_dir = (dax * ct - day * st, dax * st + day * ct)
            # Inverse rotation: asked direction of line_a if line_b is
            # the fixed operand (#3259 / KR-A S2, side on line_a).
            asked_dir_a = (dbx * ct + dby * st, -dbx * st + dby * ct)
            sign = self._angle_hinge_sign(
                dax, day, dbx, dby, target, line_b, asked_dir,
                line_a, asked_dir_a,
            )
            primary = cross * sp.cos(target) - dot * sp.sin(target)
            return [primary, self._angle_orientation_hinge(
                cross, dot, target, sign,
            )]

    def _arc_equal_radius(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Internal equal-radius row: |start − centre| = |end − centre|."""
        entity = self._geom(expr.lhs)
        if not isinstance(entity, SketchArc):
            return []
        return [self._arc_equal_radius_residual(entity)]

    def _arc_end_angle(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Internal angle-ray row for one unreferenced derived end."""
        entity = self._geom(expr.lhs)
        if not isinstance(entity, SketchArc):
            return []
        role = (expr.params or {}).get('role', 'start')
        return [self._arc_end_angle_residual(entity, role)]

    def _radius(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Circle or arc has specified radius.

        Circles keep ``{name}_r − target``. An arc uses the squared
        derived radius ``|start − centre|² − target²`` so a dimension
        can still drive the 6-variable model.
        """
        entity = self._geom(expr.lhs)
        if expr.rhs is None:
            return []
        if not self._is_circle_like(entity):
            return []
        target = self._to_si_length(expr.rhs)
        if isinstance(entity, SketchArc):
            return [self._radius2_expr(entity) - target**2]
        return [self._radius_expr(entity) - target]

    def _parallel(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two lines are parallel: cross product of directions = 0.

        Construction wrappers unwrap. Mixed line/circle is not a
        residual. A pair that starts off-parallel and never sees this
        stays that way.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchLine) and isinstance(b, SketchLine)):
            return []
        da_x, da_y = self._line_dir(a)
        db_x, db_y = self._line_dir(b)
        return [da_x * db_y - da_y * db_x]

    def _collinear(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two lines share one supporting line.

        Residual rows (the #2706 scaler then divides each by a
        characteristic step). Collinear preserves the drawn
        orientation: a pair drawn parallel stays parallel, and a
        pair drawn anti-parallel stays anti-parallel.

        1. Direction, orientation-preserving. At build time
           ``s = sign(dot(dA, dB))`` is locked from the drawn
           geometry; a ``dot == 0`` tie is ``s = +1``. The row is
           ``atan2(cross(dA, dB), s·dot(dA, dB) + s·ε²)``. Its
           only stationary point is 180° from the locked target,
           so an exact-perpendicular start is rank 2 (not the
           ``sin Δ`` saddle that read OVER).
        2. Distance: ``cross(dA, B.start − A.start) / n_a`` with
           ``n_a = sqrt(|dA|² + ε²)``. ``ε`` is the absolute
           1e-12 m NaN guard for ``line(a, a)`` only — not a
           tolerance, and never a fall-back to the un-normalised
           ``cross(dA, ·)`` form (that re-opens the #2835
           collapse). A zero-length operand keeps both rows
           finite (no 0/0, no NaN, no ``ValueError``). Diagnosis
           then flags the degeneracy ``OVERCONSTRAINED``; the
           direction row is ``atan2(0, s·ε²) = 0`` and does not
           snap the other line horizontal.

        The un-normalised length² form ``cross(dA, ·)`` is a root
        whenever ``dA = 0``, so a least-squares step on a bare
        pair drove the free line to zero length.

        When the lines already share an endpoint — the same point
        entity, any start/end pairing, or a ``coincident`` that
        already joins an endpoint of A to an endpoint of B — row 2
        is implied and this returns ``[direction]`` only. Otherwise
        a chain ``line(a, b)`` / ``line(b, c)`` is order-dependent:
        ``collinear(L2, L1)`` duplicates the direction row and
        reports a false OVERCONSTRAINED.

        Construction wrappers unwrap. Mixed line/circle, the same
        line twice, or any non line-line pair, returns ``[]``.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchLine) and isinstance(b, SketchLine)):
            return []
        if a is b:
            return []
        da_x, da_y = self._line_dir(a)
        db_x, db_y = self._line_dir(b)
        sign = self._collinear_orientation_sign(a, b)
        cross = da_x * db_y - da_y * db_x
        dot = da_x * db_x + da_y * db_y
        eps2 = _COLLINEAR_EPS2
        direction = sp.atan2(cross, sign * dot + sign * eps2)
        a0, a1 = self._measured_line_ends(a)
        b0, b1 = self._measured_line_ends(b)
        if self._collinear_share_an_endpoint(a0, a1, b0, b1):
            return [direction]
        as_x, as_y = self._point_syms(a0)
        bs_x, bs_y = self._point_syms(b0)
        n_a = sp.sqrt(da_x**2 + da_y**2 + eps2)
        on_line = (da_x * (bs_y - as_y) - da_y * (bs_x - as_x)) / n_a
        return [direction, on_line]

    def _collinear_orientation_sign(self, a: SketchLine, b: SketchLine) -> int:
        """Lock ``s = sign(dot(dA, dB))`` from the drawn geometry.

        ``dot == 0`` (exact perpendicular, or a zero-length line)
        is ``s = +1``. The sign is a build-time constant so the
        direction row keeps the authored parallel / anti-parallel
        sense and has no saddle at 90°.
        """
        a0, a1 = self._measured_line_ends(a)
        b0, b1 = self._measured_line_ends(b)
        dax = float(a1.x) - float(a0.x)
        day = float(a1.y) - float(a0.y)
        dbx = float(b1.x) - float(b0.x)
        dby = float(b1.y) - float(b0.y)
        dot = dax * dbx + day * dby
        if dot == 0.0:
            return 1
        return 1 if dot > 0.0 else -1

    def _collinear_share_an_endpoint(self, a0, a1, b0, b1) -> bool:
        """True when the on-line row is already implied.

        Same registered point (solver symbols match) for any
        start/start, start/end, end/start, or end/end pairing.
        A ``coincident`` already joining an endpoint of A to an
        endpoint of B is the same meeting, read at build time.
        """
        a_syms = {self._point_syms(a0), self._point_syms(a1)}
        if self._point_syms(b0) in a_syms or self._point_syms(b1) in a_syms:
            return True
        a_ends = (a0, a1)
        b_ends = (b0, b1)
        for expr in getattr(self._sketch, 'constraints', ()):
            if getattr(expr, 'kind', None) != 'coincident':
                continue
            lhs = self._geom(expr.lhs)
            rhs = self._geom(expr.rhs)
            for ap in a_ends:
                for bp in b_ends:
                    if ((lhs is ap and rhs is bp)
                            or (lhs is bp and rhs is ap)):
                        return True
        return False

    def _perpendicular(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two lines are perpendicular: dot product of directions = 0.

        Same unwrap and two-line gate as ``_parallel``. This is still
        the unsigned ``−dot`` residual: both +90° and −90° are roots.
        The #3046 / #3253 orientation hinge is ``sk.angle`` only;
        ``sk.perpendicular`` does not lock a winding.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchLine) and isinstance(b, SketchLine)):
            return []
        da_x, da_y = self._line_dir(a)
        db_x, db_y = self._line_dir(b)
        return [da_x * db_x + da_y * db_y]

    def _equal(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two lines have equal length, or two circles/arcs equal radius.

        Lines use squared lengths (same scale as ``_length``).
        Circles use ``{name}_r``. An arc uses the derived
        ``|start − centre|²`` so equal-radius still matches the
        6-variable model. Construction wrappers unwrap. A miss
        that never sees this residual stays unequal. Mixed
        line/circle is not a residual — consume of EqualLength /
        EqualRadius refuses that pair (no invented
        circumference-as-length).
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if isinstance(a, SketchLine) and isinstance(b, SketchLine):
            a0, a1 = self._measured_line_ends(a)
            b0, b1 = self._measured_line_ends(b)
            ax, ay = self._point_syms(a0)
            bx, by = self._point_syms(a1)
            cx, cy = self._point_syms(b0)
            dx, dy = self._point_syms(b1)
            len2_a = (bx - ax)**2 + (by - ay)**2
            len2_b = (dx - cx)**2 + (dy - cy)**2
            return [len2_a - len2_b]
        if self._is_circle_like(a) and self._is_circle_like(b):
            if isinstance(a, SketchArc) or isinstance(b, SketchArc):
                return [self._radius2_expr(a) - self._radius2_expr(b)]
            return [self._radius_expr(a) - self._radius_expr(b)]
        return []

    def _curve_length_expr(self, entity) -> sp.Expr:
        """Symbolic SI length. Arc sweep is rebuilt each iteration."""
        geom = self._geom(entity)
        if isinstance(geom, SketchLine):
            a0, a1 = self._measured_line_ends(geom)
            ax, ay = self._point_syms(a0)
            bx, by = self._point_syms(a1)
            return sp.sqrt((bx - ax)**2 + (by - ay)**2)
        if isinstance(geom, SketchArc):
            length = self._entity_length_expr(geom)
            if length is None:
                raise TypeError(
                    f'equal_curve_length cannot take the length of '
                    f'{type(geom).__name__}'
                )
            return length
        if isinstance(geom, SketchCurve):
            return sp.Float(curve_length_si(geom))
        raise TypeError(
            f'equal_curve_length expected a line, arc, or spline, '
            f'got {type(geom).__name__}'
        )

    def _equal_curve_length(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two curves have the same SI length. One residual.

        Lines use ``|end − start|``. Arcs use ``r · |sweep|`` with
        the sweep rebuilt from the solver's start/end/centre
        (``atan2``, same as ``arc_length``). Splines use the sampled
        polyline length (a constant — control points are not solver
        variables). Construction wrappers unwrap. Mixed
        line/arc/spline is this residual. Circles and points are
        refused by the factory.
        """
        return [self._curve_length_expr(expr.lhs)
                - self._curve_length_expr(expr.rhs)]

    def _curve_end_point_syms(self, geom, end: str):
        """Solver xy of a line/arc end, or the built spline end."""
        if end not in ('start', 'end'):
            raise ValueError(
                f'curve end must be start or end, got {end!r}'
            )
        if isinstance(geom, (SketchLine, SketchArc)):
            point = geom.start if end == 'start' else geom.end
            return self._point_syms(point)
        if isinstance(geom, SketchCurve):
            idx = 0 if end == 'start' else 1
            xy = curve_end_frames(geom)[idx][0]
            return sp.Float(xy[0]), sp.Float(xy[1])
        raise TypeError(
            f'curvature end point expected a line, arc, or spline, '
            f'got {type(geom).__name__}'
        )

    def _curve_end_tangent_expr(self, geom, end: str):
        """Interior tangent at ``end`` (not necessarily unit)."""
        if end not in ('start', 'end'):
            raise ValueError(
                f'curve end must be start or end, got {end!r}'
            )
        if isinstance(geom, SketchLine):
            sx, sy = self._point_syms(geom.start)
            ex, ey = self._point_syms(geom.end)
            if end == 'start':
                return (ex - sx, ey - sy)
            return (sx - ex, sy - ey)
        if isinstance(geom, SketchArc):
            sx, sy = self._point_syms(geom.start)
            ex, ey = self._point_syms(geom.end)
            cx, cy = self._point_syms(geom.center)
            sign = 1.0 if float(geom.sweep_angle) >= 0.0 else -1.0
            if end == 'start':
                return (sign * -(sy - cy), sign * (sx - cx))
            return (sign * (ey - cy), sign * -(ex - cx))
        if isinstance(geom, SketchCurve):
            idx = 0 if end == 'start' else 1
            tan = curve_end_frames(geom)[idx][1]
            return (sp.Float(tan[0]), sp.Float(tan[1]))
        raise TypeError(
            f'curvature tangent expected a line, arc, or spline, '
            f'got {type(geom).__name__}'
        )

    def _curvature_contact_ends(self, expr, spline, curve):
        """Authored contact ends, or recompute. Missing ends refuse."""
        frames = expr.params or {}
        s_end = frames.get('spline_end')
        c_end = frames.get('curve_end')
        if s_end in ('start', 'end') and c_end in ('start', 'end'):
            return s_end, c_end
        contact = contact_and_tangency(self._sketch, spline, curve)
        return contact['spline_end'], contact['curve_end']

    @staticmethod
    def _curvature_orientation(s_end: str, c_end: str) -> float:
        """+1 when the joint runs through; −1 when one side is reversed.

        Mixed start/end (or end/start) walks both curves forward
        through the joint, so G2 is ``κ_s = sign/r``. Start/start
        and end/end reverse one side, so G2 is ``κ_s = −sign/r``.
        """
        if s_end not in ('start', 'end') or c_end not in ('start', 'end'):
            raise ValueError(
                f'curve end must be start or end, got {s_end!r} and {c_end!r}'
            )
        return 1.0 if s_end != c_end else -1.0

    def _curvature_kappa_row(self, spline, curve, s_end, c_end):
        """G2: ``κ_spline − σ·κ_curve = 0`` (``κ·r − σ·sign`` for an arc)."""
        idx = 0 if s_end == 'start' else 1
        spline_kappa = curve_end_frames(spline)[idx][2]
        sigma = self._curvature_orientation(s_end, c_end)
        if isinstance(curve, SketchLine):
            return [sp.Float(spline_kappa)]
        if isinstance(curve, SketchArc):
            radius = self._radius_expr(curve)
            sign = 1.0 if float(curve.sweep_angle) >= 0.0 else -1.0
            return [sp.Float(spline_kappa) * radius - sigma * sign]
        if isinstance(curve, SketchCurve):
            other_idx = 0 if c_end == 'start' else 1
            other = curve_end_frames(curve)[other_idx][2]
            return [sp.Float(spline_kappa - sigma * other)]
        raise TypeError(
            f'curvature expected a line, arc, or spline, '
            f'got {type(curve).__name__}'
        )

    def _curvature_arc_g1g2(self, spline, arc, s_end, c_end):
        """Centre placement that keeps G1 and G2 without an r→0 attractor.

        Interior tangents antiparallel and ``κ_arc = σ·κ_spline``
        put the centre at ``contact − (sign/(σ·κ)) · n``. Two rows.
        A vanishing spline κ cannot match a finite arc; that case
        keeps the separate G1/G2 rows so diagnose still sees them.
        """
        idx = 0 if s_end == 'start' else 1
        _xy, s_tan, spline_kappa = curve_end_frames(spline)[idx]
        if abs(float(spline_kappa)) < 1e-15:
            return None
        sigma = self._curvature_orientation(s_end, c_end)
        inv = 1.0 / (sigma * float(spline_kappa))
        stx, sty = float(s_tan[0]), float(s_tan[1])
        px, py = self._curve_end_point_syms(arc, c_end)
        cx, cy = self._point_syms(arc.center)
        if c_end == 'start':
            return [
                (px - cx) + sty * inv,
                (py - cy) - stx * inv,
            ]
        return [
            (px - cx) - sty * inv,
            (py - cy) + stx * inv,
        ]

    def _curvature(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """G0 + G1 + G2 at the shared end. Four residuals.

        The factory already refused unless the pair is G0+G1 at
        authoring. Those contact rows stay in the residual so a
        later solve cannot open the joint. An arc with nonzero
        spline κ uses a centre-placement pair for G1+G2 so the
        residual cannot collapse to r = 0. A line is κ = 0. A
        spline contributes the built-curve end curvature.
        """
        spline = self._geom(expr.lhs)
        curve = self._geom(expr.rhs)
        if not isinstance(spline, SketchCurve):
            raise TypeError(
                f'curvature lhs must be a spline, got '
                f'{type(spline).__name__}'
            )
        s_end, c_end = self._curvature_contact_ends(expr, spline, curve)
        sx, sy = self._curve_end_point_syms(spline, s_end)
        cx, cy = self._curve_end_point_syms(curve, c_end)
        g0 = [sx - cx, sy - cy]
        if isinstance(curve, SketchArc):
            placed = self._curvature_arc_g1g2(spline, curve, s_end, c_end)
            if placed is not None:
                return g0 + placed
        stx, sty = self._curve_end_tangent_expr(spline, s_end)
        ctx, cty = self._curve_end_tangent_expr(curve, c_end)
        mag_s = sp.sqrt(stx**2 + sty**2 + _COLLINEAR_EPS2)
        mag_c = sp.sqrt(ctx**2 + cty**2 + _COLLINEAR_EPS2)
        return [
            *g0,
            stx * ctx + sty * cty + mag_s * mag_c,
            *self._curvature_kappa_row(spline, curve, s_end, c_end),
        ]

    def _equal_angle(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two line-pairs have equal signed angle.

        Residual is ``|a1||b1||a2||b2| · sin(θ1 − θ2)`` —
        ``cross1·dot2 − dot1·cross2``. Same scale idea as
        ``_angle`` (no invented numeric target). Construction
        wrappers unwrap. Mixed / point / circle is not a
        residual — consume of EqualAngle refuses those
        forms (no AABB invent; EqualAngle is not Angle /
        Equal / EqualLength / EqualRadius).
        """
        a1 = self._geom(expr.lhs)
        b1 = self._geom(expr.rhs)
        a2 = self._geom(expr.params.get('a2'))
        b2 = self._geom(expr.params.get('b2'))
        lines = (a1, b1, a2, b2)
        if not all(isinstance(line, SketchLine) for line in lines):
            return []
        dirs = [self._line_dir(line) for line in lines]
        (dx1, dy1), (dx2, dy2), (dx3, dy3), (dx4, dy4) = dirs
        cross1 = dx1 * dy2 - dy1 * dx2
        dot1 = dx1 * dx2 + dy1 * dy2
        cross2 = dx3 * dy4 - dy3 * dx4
        dot2 = dx3 * dx4 + dy3 * dy4
        return [cross1 * dot2 - dot1 * cross2]

    def _equal_point_line_distance(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two point–line pairs have equal signed distance.

        Residual is ``cross1·|L2| − cross2·|L1|`` — the same
        signed-distance equality as deGravity/aidl
        ``EqualPointLineDistance`` (no invented numeric
        target). Construction wrappers unwrap. Mixed /
        two-line / point / circle is not a residual —
        consume of EqualPointLineDistance refuses those
        forms (no AABB invent; EqualPointLineDistance is
        not Distance / OnCurve / Equal / EqualLength /
        Length / Angle).
        """
        point_a = self._geom(expr.lhs)
        line_a = self._geom(expr.rhs)
        point_b = self._geom(expr.params.get('point_b'))
        line_b = self._geom(expr.params.get('line_b'))
        if not (
            isinstance(point_a, SketchPoint)
            and isinstance(line_a, SketchLine)
            and isinstance(point_b, SketchPoint)
            and isinstance(line_b, SketchLine)
        ):
            return []
        cross1, len1_sq = self._point_line_cross_len(point_a, line_a)
        cross2, len2_sq = self._point_line_cross_len(point_b, line_b)
        return [cross1 * sp.sqrt(len2_sq) - cross2 * sp.sqrt(len1_sq)]

    def _length_ratio(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two lines have a fixed length ratio.

        Residual is ``|L2|² − ratio²·|L1|²`` — the same
        squared-length scale as ``_equal`` / ``_length``,
        matching deGravity/aidl ``LengthRatio(L1, L2,
        ratio)`` (length of L2 is ratio times L1).
        Construction wrappers unwrap. Mixed / point /
        circle / missing or non-positive ratio is not a
        residual — consume of LengthRatio refuses those
        forms (no AABB invent; LengthRatio is not Equal /
        EqualLength / Length).
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchLine) and isinstance(b, SketchLine)):
            return []
        ratio = expr.value
        if ratio is None:
            ratio = expr.params.get('ratio')
        try:
            ratio_f = float(ratio)
        except (TypeError, ValueError):
            return []
        if not math.isfinite(ratio_f) or ratio_f <= 0.0:
            return []
        a0, a1 = self._measured_line_ends(a)
        b0, b1 = self._measured_line_ends(b)
        ax, ay = self._point_syms(a0)
        bx, by = self._point_syms(a1)
        cx, cy = self._point_syms(b0)
        dx, dy = self._point_syms(b1)
        len2_a = (bx - ax)**2 + (by - ay)**2
        len2_b = (dx - cx)**2 + (dy - cy)**2
        return [len2_b - (ratio_f ** 2) * len2_a]

    def _length_difference(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two lines have a fixed signed length difference.

        Residual is ``|L1| − |L2| − difference`` — the same
        SolveSpace ``length_diff`` as deGravity/aidl
        ``LengthDifference(L1, L2, difference)``. Construction
        wrappers unwrap. Mixed / point / circle / missing,
        unitless, or zero difference is not a residual —
        consume of LengthDifference refuses those forms
        (no AABB invent; LengthDifference is not Equal /
        EqualLength / Length / LengthRatio). A zero
        difference does not invent Equal.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchLine) and isinstance(b, SketchLine)):
            return []
        difference = expr.value
        if difference is None:
            difference = expr.params.get('difference')
        if difference is None:
            return []
        try:
            delta = self._to_si_length(difference)
        except (TypeError, ValueError):
            return []
        if not math.isfinite(delta) or delta == 0.0:
            return []
        a0, a1 = self._measured_line_ends(a)
        b0, b1 = self._measured_line_ends(b)
        ax, ay = self._point_syms(a0)
        bx, by = self._point_syms(a1)
        cx, cy = self._point_syms(b0)
        dx, dy = self._point_syms(b1)
        len2_a = (bx - ax)**2 + (by - ay)**2
        len2_b = (dx - cx)**2 + (dy - cy)**2
        return [sp.sqrt(len2_a) - sp.sqrt(len2_b) - delta]

    def _point_line_cross_len(
        self, point: SketchPoint, line: SketchLine,
    ) -> tuple[sp.Expr, sp.Expr]:
        px, py = self._point_syms(point)
        start, end = self._measured_line_ends(line)
        ax, ay = self._point_syms(start)
        bx, by = self._point_syms(end)
        dx, dy = bx - ax, by - ay
        cross = (px - ax) * dy - (py - ay) * dx
        return cross, dx**2 + dy**2

    def _line_dir(self, line: SketchLine) -> tuple[sp.Expr, sp.Expr]:
        start, end = self._measured_line_ends(line)
        ax, ay = self._point_syms(start)
        bx, by = self._point_syms(end)
        return bx - ax, by - ay

    def _fixed_point(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Fix a point at its current SI position."""
        point = expr.lhs
        if not isinstance(point, SketchPoint):
            return []
        px, py = self._point_syms(point)
        return [px - point.x, py - point.y]

    def _pierce(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Point sits at the 3D curve / model-edge pierce (2 DOF)."""
        point = self._geom(expr.lhs)
        if not isinstance(point, SketchPoint):
            return []
        params = getattr(expr, 'params', None) or {}
        if 'u' not in params or 'v' not in params:
            return []
        px, py = self._point_syms(point)
        return [px - float(params['u']), py - float(params['v'])]

    def _midpoint(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Point lies at the midpoint of a segment (between its two points).

        ``sk.midpoint(P, line)`` pins P to the average of the
        measured ends (the virtual sharps, when a trim stored them).
        Construction wrappers unwrap. Mixed line/circle is
        not a residual. A point that starts off the midpoint and never
        sees this stays where it was.
        """
        point = self._geom(expr.lhs)
        line = self._geom(expr.rhs)
        if not (isinstance(point, SketchPoint) and isinstance(line, SketchLine)):
            return []
        px, py = self._point_syms(point)
        start, end = self._measured_line_ends(line)
        ax, ay = self._point_syms(start)
        bx, by = self._point_syms(end)
        return [px - (ax + bx) / 2, py - (ay + by) / 2]

    def _concentric(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two circles/arcs share the same center.

        An arc's centre is one of its six solver variables; this
        residual still equates those centre coordinates. Construction
        wrappers unwrap. Mixed line/circle is not a residual. A pair
        that starts off-center and never sees this stays that way.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (self._is_circle_like(a) and self._is_circle_like(b)):
            return []
        ax, ay = self._point_syms(a.center)
        bx, by = self._point_syms(b.center)
        return [ax - bx, ay - by]

    def _symmetric(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two points are symmetric about a line.

        ``sk.symmetric(a, b, about=line)``. Midpoint of AB on the
        line, AB perpendicular to it. Construction wrappers unwrap,
        including the ``about`` line. Mixed line/circle is not a
        residual. A pair that starts off-mirror and never sees this
        stays that way.
        """
        a    = self._geom(expr.lhs)
        b    = self._geom(expr.rhs)
        line = self._geom(expr.params.get('about'))
        if not (isinstance(a, SketchPoint) and
                isinstance(b, SketchPoint) and
                isinstance(line, SketchLine)):
            return []
        ax, ay   = self._point_syms(a)
        bx, by   = self._point_syms(b)
        start, end = self._measured_line_ends(line)
        lx1, ly1 = self._point_syms(start)
        lx2, ly2 = self._point_syms(end)
        mx, my   = (ax + bx) / 2, (ay + by) / 2
        ldx, ldy = lx2 - lx1, ly2 - ly1
        # Midpoint must lie on line
        mid_on_line = (mx - lx1) * ldy - (my - ly1) * ldx
        # AB must be perpendicular to line
        ab_perp = (bx - ax) * ldx + (by - ay) * ldy
        return [mid_on_line, ab_perp]

    def _horizontally_symmetric(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two points are symmetric across the sketch v-axis.

        ``sk.horizontally_symmetric(a, b)``. deGravity/aidl
        HorizontallySymmetric is mirror across the Structure
        v-axis — Kenforma's Y-axis (``x=0``). Residuals are
        ``ax + bx`` and ``ay − by``. Construction wrappers
        unwrap. Mixed / line / circle is not a residual —
        consume of HorizontallySymmetric refuses those
        forms (no AABB invent; HorizontallySymmetric is
        not Symmetric / Coincident / Horizontal /
        Vertical). An about-line is not invented — that
        is Symmetric.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        ax, ay = self._point_syms(a)
        bx, by = self._point_syms(b)
        return [ax + bx, ay - by]

    def _vertically_symmetric(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two points are symmetric across the sketch h-axis.

        ``sk.vertically_symmetric(a, b)``. deGravity/aidl
        VerticallySymmetric is mirror across the Structure
        h-axis — Kenforma's X-axis (``y=0``). Residuals are
        ``ay + by`` and ``ax − bx``. Construction wrappers
        unwrap. Mixed / line / circle is not a residual —
        consume of VerticallySymmetric refuses those
        forms (no AABB invent; VerticallySymmetric is
        not Symmetric / Coincident / Horizontal /
        Vertical / HorizontallySymmetric). An about-line
        is not invented — that is Symmetric.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        ax, ay = self._point_syms(a)
        bx, by = self._point_syms(b)
        return [ay + by, ax - bx]

    def _tangent(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Two primitives are tangent.

        These used to return no residual at all — the factory accepted
        the call and the solver reported CONVERGED with the geometry
        unmoved. Circle–line is the case that has to move something:
        the distance from the centre to the supporting line equals the
        radius. Circle–circle is the same idea with d = |r1 ± r2|.

        The line is treated as infinite. Contact falling on the segment
        is a later inequality, not a residual.         Mixed unsupported pairs
        — including an equation-driven ``SketchCurve`` — stay empty.
        An arc's R is the derived |start − centre|. A style spline
        and a line that share an endpoint are tangent when the
        line is parallel to that end's control-polygon leg.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if self._is_circle_like(a) and isinstance(b, SketchLine):
            return self._circle_line_tangent(a, b)
        if isinstance(a, SketchLine) and self._is_circle_like(b):
            return self._circle_line_tangent(b, a)
        if self._is_circle_like(a) and self._is_circle_like(b):
            return self._circle_circle_tangent(a, b)
        if isinstance(a, SketchLine) and self._is_conic_like(b):
            return self._line_conic_end_tangent(a, b)
        if self._is_conic_like(a) and isinstance(b, SketchLine):
            return self._line_conic_end_tangent(b, a)
        if isinstance(a, SketchStyleSpline) and isinstance(b, SketchLine):
            return self._style_spline_line_tangent(a, b)
        if isinstance(a, SketchLine) and isinstance(b, SketchStyleSpline):
            return self._style_spline_line_tangent(b, a)
        return []

    def _is_conic_like(self, entity) -> bool:
        return isinstance(entity, (SketchConic, SketchParabola))

    def _line_conic_end_tangent(self, line, curve) -> list[sp.Expr]:
        """Line is parallel to the conic / parabola tangent at a shared end.

        Ends take tangent: the residual is the 2-D cross of the line
        direction and the curve's end tangent. No shared end is not
        a residual (same as unsupported mixed pairs).
        """
        role = self._shared_end_role(line, curve)
        if role is None:
            return []
        start, end = self._measured_line_ends(line)
        lx, ly = self._point_syms(start)
        mx, my = self._point_syms(end)
        dx, dy = mx - lx, my - ly
        tx, ty = self._curve_end_tangent(curve, role)
        return [dx * ty - dy * tx]

    def _shared_end_role(self, line, curve) -> str | None:
        for role, point in (('start', curve.start), ('end', curve.end)):
            if (self._points_joined(line.start, point)
                    or self._points_joined(line.end, point)):
                return role
        return None

    def _curve_end_tangent(self, curve, role: str):
        """Symbolic end-tangent of a conic or parabola."""
        if isinstance(curve, SketchConic):
            if role == 'start':
                ax, ay = self._point_syms(curve.apex)
                sx, sy = self._point_syms(curve.start)
                return ax - sx, ay - sy
            ex, ey = self._point_syms(curve.end)
            ax, ay = self._point_syms(curve.apex)
            return ex - ax, ey - ay
        # Parabola: dP/dU = (U/(2f)) axis + normal.
        fx, fy = self._point_syms(curve.focus)
        vx, vy = self._point_syms(curve.vertex)
        ax, ay = fx - vx, fy - vy
        focal2 = ax * ax + ay * ay
        nx, ny = -ay, ax
        point = curve.start if role == 'start' else curve.end
        px, py = self._point_syms(point)
        # U = local Y = (P−V) · normal / |axis|.
        # dP/dU ∝ (U/(2f)) axis + normal, and normal = rot90(axis)
        # so 2f * dP = U axis + 2f normal. Cross with the line
        # is homogeneous in that vector.
        u_times_len = (px - vx) * nx + (py - vy) * ny
        # 2f * tangent * |axis|² : U * axis * |axis| + 2 |axis|² normal
        # U = local_y = ((P-V)·n) / |axis|, n = rot90(axis)
        # U * axis = ((P-V)·n / |axis|) axis
        # Use the length-free form: ((P-V)·n) axis + 2 |axis|² n / |axis|
        # = ((P-V)·n) axis + 2 |axis| n * |axis|
        # = ((P-V)·n) axis + 2 focal * |axis| * n
        # Still has |axis|. Cross product only needs a parallel vector:
        # ((P-V)·n) axis + 2 |axis|² n
        return (u_times_len * ax + 2 * focal2 * nx,
                u_times_len * ay + 2 * focal2 * ny)

    def _style_spline_line_tangent(self, spline, line) -> list[sp.Expr]:
        """End handle parallel to the line when they share that end.

        A clamped style spline's tangent at ``t=0`` is ``P1 − P0``
        and at ``t=1`` is ``Pn − P{n−1}``. The residual is the same
        cross product ``sk.parallel`` uses. No shared endpoint is
        not a residual (same empty as an unsupported pair).
        """
        start, end = self._measured_line_ends(line)
        use_start = start is spline.start or end is spline.start
        use_end = start is spline.end or end is spline.end
        if use_end and not use_start:
            handle_a, handle_b = spline.control_points[-2], spline.control_points[-1]
        elif use_start:
            handle_a, handle_b = spline.control_points[0], spline.control_points[1]
        else:
            return []
        ax, ay = self._point_syms(handle_a)
        bx, by = self._point_syms(handle_b)
        lx0, ly0 = self._point_syms(start)
        lx1, ly1 = self._point_syms(end)
        return [(bx - ax) * (ly1 - ly0) - (by - ay) * (lx1 - lx0)]

    def _circle_line_tangent(self, circle, line) -> list[sp.Expr]:
        """dist² − R² = 0, the supporting-line distance.

        The polynomial ``((C−A)×(B−A))² − R²|B−A|²`` is the same zero
        set multiplied by |B−A|². On an inch-scale line that factor is
        ~0.02, the residual at a 1-inch miss is ~4e-5, and L-BFGS's
        ``gtol`` (the solver default of 1e-6) sees a vanishing
        gradient and takes no step. Dividing out |B−A|² puts this on
        the same length² scale as ``_length``. An arc uses derived R².
        """
        cx, cy = self._point_syms(circle.center)
        start, end = self._measured_line_ends(line)
        ax, ay = self._point_syms(start)
        bx, by = self._point_syms(end)
        dx, dy = bx - ax, by - ay
        shared = (self._arc_line_shared_end(circle, line)
                  if self._rank_rows else None)
        if shared is not None:
            px, py = self._point_syms(shared)
            return [((cx - px) * dx + (cy - py) * dy)
                    / sp.sqrt(dx**2 + dy**2 + _COLLINEAR_EPS2)]
        r2 = self._radius2_expr(circle)
        cross = (cx - ax) * dy - (cy - ay) * dx
        return [cross**2 / (dx**2 + dy**2 + _COLLINEAR_EPS2) - r2]

    def _arc_line_shared_end(self, circle, line):
        """Arc end that is a line end, or coincident with one.

        With the arc end already on the line, ``dist² − R²`` peaks
        (zero gradient) at tangency: the end is on the circle, so the
        centre-to-line distance can only fall short of R. Jacobian
        rank drops and ``diagnose_sketch`` reports OVERCONSTRAINED for
        a plain tangent arc, refusing every later link. The
        radius-at-contact form ``(C − P)·(B − A) / |B − A| = 0`` has
        the same zero set on that manifold and full rank. Structural
        only (shared object or a direct ``coincident``), never by
        current coordinates. Used for rank rows only (``rank_rows``):
        the numeric solve keeps ``dist² − R²`` so a saved sketch
        solves to exactly the positions it did before.
        """
        if not isinstance(circle, SketchArc):
            return None
        self._ensure_side_cache()
        adj = self._coinc_adj or {}
        line_ends = [p for p in (getattr(line, 'start', None),
                                 getattr(line, 'end', None))
                     if isinstance(p, SketchPoint)]
        for arc_end in (getattr(circle, 'start', None),
                        getattr(circle, 'end', None)):
            if not isinstance(arc_end, SketchPoint):
                continue
            for lp in line_ends:
                if lp is arc_end or any(
                        q is lp for q in adj.get(id(arc_end), ())):
                    return arc_end
        return None

    def _circle_circle_tangent(self, a, b) -> list[sp.Expr]:
        """External tangency: d² − (r1 + r2)² = 0.

        Internal (d = |r1 − r2|) is a later case — the two-sided
        product residual is length⁴ and has the same inch-scale
        vanishing-gradient problem as the un-normalised circle–line
        form. An arc's r is |start − centre|.
        """
        ax, ay = self._point_syms(a.center)
        bx, by = self._point_syms(b.center)
        r1 = self._radius_expr(a)
        r2 = self._radius_expr(b)
        d2 = (ax - bx)**2 + (ay - by)**2
        return [d2 - (r1 + r2)**2]

    def _on_curve(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """Point lies on a line or on a circle/arc's supporting circle.

        Same no-op history as ``tangent``. A point on a line is
        collinear with the endpoints (the supporting line, not the
        segment). A point on a circle or arc is at radius from the
        centre; an arc uses derived |start − centre|². An
        equation-driven ``SketchCurve`` is the point coinciding with
        the curve at the free parameter ``{name}_t``. Construction
        wrappers unwrap on both sides. An ellipse or points-form
        curve is not a residual. ``on_curve`` on an arc end is the
        same residual — the end is a SketchPoint in the registry.
        """
        point = self._geom(expr.lhs)
        curve = self._geom(expr.rhs)
        if not isinstance(point, SketchPoint):
            return []
        if isinstance(curve, SketchLine):
            px, py = self._point_syms(point)
            start, end = self._measured_line_ends(curve)
            ax, ay = self._point_syms(start)
            bx, by = self._point_syms(end)
            return [(px - ax) * (by - ay) - (py - ay) * (bx - ax)]
        if self._is_circle_like(curve):
            px, py = self._point_syms(point)
            cx, cy = self._point_syms(curve.center)
            return [
                (px - cx)**2 + (py - cy)**2 - self._radius2_expr(curve)
            ]
        if isinstance(curve, SketchCurve):
            return self._point_on_sketch_curve(point, curve)
        if isinstance(curve, SketchParabola):
            return [self._parabola_point_residual(
                point, curve.focus, curve.vertex)]
        return []

    def _point_on_sketch_curve(self, point, curve) -> list[sp.Expr]:
        """Point equals the equation-driven curve at free parameter ``t``.

        Parametric: ``(x(t), y(t))`` in SI. Explicit: ``t`` is the
        ambient abscissa and ``y = f(t)``. Implicit: ``f(x, y) = 0``
        in ambient coordinates; ``t`` is unused. Functions that cannot
        accept a Sympy symbol (``math.sin`` and friends) return
        nothing — same as the old no-op, rather than a residual the
        solver cannot differentiate.
        """
        t_sym = self._syms.get(f'{curve.name}_t')
        if t_sym is None:
            return []
        px, py = self._point_syms(point)
        scale = self._to_si_length(1.0)

        if curve.form == 'parametric':
            x_amb = self._eval_curve_callable(curve._x_func, t_sym)
            y_amb = self._eval_curve_callable(curve._y_func, t_sym)
            if x_amb is None or y_amb is None:
                return []
            return [px - self._ambient_expr_to_si(x_amb, scale),
                    py - self._ambient_expr_to_si(y_amb, scale)]

        if curve.form == 'explicit':
            y_amb = self._eval_curve_callable(curve._f_func, t_sym)
            if y_amb is None:
                return []
            return [px - t_sym * scale,
                    py - self._ambient_expr_to_si(y_amb, scale)]

        if curve.form == 'implicit':
            g = self._eval_curve_callable(
                curve._g_func, px / scale, py / scale)
            if g is None:
                return []
            return [g]

        return []

    def _min_gap_si(self, expr: ConstraintExpr) -> float:
        """Authored third-arg length in SI meters. Missing / non-length is 0.

        Two-arg Above / LeftOf stay the flush hinge. Two-arg
        Taller / Inside stay the flush size / nest hinge. A bare
        number is not wrapped — that would invent an ambient unit.
        """
        value = expr.value
        if value is None or not hasattr(value, 'to'):
            return 0.0
        try:
            return float(value.to(meter).magnitude)
        except Exception:
            return 0.0

    def _above(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """A sits above B: ``ay ≥ by + gap``. Hinge, not an equality.

        AIDL compositional (Jones et al.). Two-arg is the flush
        hinge. An authored length Quantity is a min-gap. Two
        points only — a line or circle bbox is not this hinge
        (consume refuses; no AABB invent). Construction wrappers
        unwrap. Mixed / line-circle pairs stay empty, same as
        tangent's unsupported pairs.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        _ax, ay = self._point_syms(a)
        _bx, by = self._point_syms(b)
        return [self._inequality_hinge(by + self._min_gap_si(expr) - ay)]

    def _left_of(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """A sits left of B: ``ax + gap ≤ bx``. Same hinge as ``_above``.

        Two points only. Construction unwraps. Mixed / line-circle
        pairs stay empty (consume refuses; no AABB invent).
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
            return []
        ax, _ay = self._point_syms(a)
        bx, _by = self._point_syms(b)
        return [self._inequality_hinge(ax + self._min_gap_si(expr) - bx)]

    def _taller(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """A is taller than B. Hinge, not an equality.

        AIDL compositional (Jones et al.). Two-arg is the flush
        size hinge. An authored length Quantity is a min
        size-delta. Two lines: Y-span ``|ay2 − ay1| ≥ |by2 − by1|
        + delta`` (bbox height, not chord length — a long
        horizontal is not taller). Two-arg uses squared heights
        so existing goldens keep the same residual. Two circles:
        ``r_a ≥ r_b + delta``. Construction unwraps. Points,
        mixed pairs, and line/circle bbox stay empty (consume
        refuses — no AABB invent), same as ``above``'s
        unsupported pairs.
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        delta = self._min_gap_si(expr)
        if isinstance(a, SketchLine) and isinstance(b, SketchLine):
            _ax, ay1 = self._point_syms(a.start)
            _bx, ay2 = self._point_syms(a.end)
            _cx, by1 = self._point_syms(b.start)
            _dx, by2 = self._point_syms(b.end)
            if delta == 0.0:
                ha2 = (ay2 - ay1)**2
                hb2 = (by2 - by1)**2
                return [self._inequality_hinge(hb2 - ha2)]
            ha = sp.Abs(ay2 - ay1)
            hb = sp.Abs(by2 - by1)
            return [self._inequality_hinge(hb + delta - ha)]
        if self._is_circle_like(a) and self._is_circle_like(b):
            return [self._inequality_hinge(
                self._radius_expr(b) + delta - self._radius_expr(a),
            )]
        return []

    def _inside(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """A sits inside B: ``d + r_a + clearance ≤ r_b``. Hinge.

        AIDL planar ``Inside`` (HorizontallyInside + VerticallyInside)
        on two circles. Two-arg is the flush nest. An authored
        length Quantity is a min clearance. Squared form: inner
        radius plus clearance may not exceed outer, and
        ``d² ≤ (r_b − r_a − clearance)²``. Construction unwraps.
        Lines, points, and mixed pairs stay empty — a line bbox
        is not inferred (consume refuses).
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if not (self._is_circle_like(a) and self._is_circle_like(b)):
            return []
        ax, ay = self._point_syms(a.center)
        bx, by = self._point_syms(b.center)
        ra = self._radius_expr(a)
        rb = self._radius_expr(b)
        clearance = self._min_gap_si(expr)
        d2 = (ax - bx)**2 + (ay - by)**2
        return [
            self._inequality_hinge(ra + clearance - rb),
            self._inequality_hinge(d2 - (rb - ra - clearance)**2),
        ]

    def _centered(self, expr: ConstraintExpr) -> list[sp.Expr]:
        """A is centered with B. Equality, not a hinge.

        AIDL planar ``Centered`` (HorizontallyCentered +
        VerticallyCentered). Two circles: centres coincide
        (``ax − bx``, ``ay − by`` — same residual as concentric).
        Two lines: midpoints coincide (bbox midplanes, not an
        inferred AABB of mixed entities). Construction unwraps.
        A size-distance is not this residual — AIDL Centered
        has no value (``has_val=False``). Points and mixed pairs
        stay empty — a point has no midplane, and a line–circle
        pair is not this combo (consume refuses).
        """
        a = self._geom(expr.lhs)
        b = self._geom(expr.rhs)
        if self._is_circle_like(a) and self._is_circle_like(b):
            ax, ay = self._point_syms(a.center)
            bx, by = self._point_syms(b.center)
            return [ax - bx, ay - by]
        if isinstance(a, SketchLine) and isinstance(b, SketchLine):
            ax1, ay1 = self._point_syms(a.start)
            ax2, ay2 = self._point_syms(a.end)
            bx1, by1 = self._point_syms(b.start)
            bx2, by2 = self._point_syms(b.end)
            return [
                (ax1 + ax2) / 2 - (bx1 + bx2) / 2,
                (ay1 + ay2) / 2 - (by1 + by2) / 2,
            ]
        return []

    @staticmethod
    def _inequality_hinge(delta: sp.Expr) -> sp.Expr:
        """``max(0, delta)`` as ``(delta + |delta|) / 2``.

        Zero when the inequality already holds; ``delta`` when
        violated. Does not invent a gap — the feasible set is
        ``delta ≤ 0``, and the solver may land on the boundary.
        ``Abs`` is already in the variational lambdify modules.
        """
        return (delta + sp.Abs(delta)) / 2

    def _eval_curve_callable(self, func, *args):
        """Call a user curve function with Sympy symbols.

        Returns the raw value (number, Quantity, or Expr) or ``None``
        when the callable cannot take a symbol.
        """
        if func is None:
            return None
        try:
            return func(*args)
        except (TypeError, ValueError, AttributeError):
            return None

    def _ambient_expr_to_si(self, val, scale: float) -> sp.Expr:
        """Curve-function output in ambient length → SI expression."""
        if hasattr(val, 'to'):
            mag = val.to(meter).magnitude
            return mag if isinstance(mag, sp.Expr) else sp.Float(float(mag))
        return val * scale
