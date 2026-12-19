"""
kenforma.assembly
=================
Assembly DSL — place and constrain multiple Part files together.

Overview
--------
An Assembly is a collection of PartInstances, each backed by a
.kenforma file and positioned via a 4×4 homogeneous transform.
Instances are connected by MateConstraints that express geometric
relationships: coincident faces, aligned axes, concentric cylinders,
fixed offsets, and angles.

Round 1: explicit placement (user supplies transforms directly)
Round 2: variational mate solver (same approach as sketch solver)

Transform convention
--------------------
All instance transforms are 4×4 homogeneous matrices (numpy float64):

    T = [ R | t ]    R ∈ SO(3)  (3×3 rotation)
        [ 0 | 1 ]    t ∈ R³     (translation, SI metres)

The DSL accepts:
    inst.translate(x, y, z)          — pint Quantities or bare floats
    inst.rotate_x/y/z(angle)         — pint Quantity or bare float
    inst.set_transform(T_4x4)        — raw 4×4 matrix
    inst.set_pose(tx,ty,tz,rx,ry,rz) — 6-vector convenience

    assembly.pattern_linear(inst, direction='+X', spacing=S, count=N)
    assembly.pattern_circular(inst, axis='Z', count=N)
        — copies of a PartInstance. Instance 0 keeps the seed's name;
          1..N-1 are ``'<pattern>.instance_<i>'``. Placement is a
          transform, not a new mate kind.

Mate types (Round 1: stored, Round 2: solved)
----------------------------------------------
    FIXED       — anchor to assembly origin (identity transform)
    COINCIDENT  — two planes share the same plane (flushes faces)
    ALIGNED     — two axes are parallel and co-directed
    CONCENTRIC  — two cylindrical axes share the same axis
    OFFSET      — coincident + a signed distance perpendicular to face
    ANGLE       — two directions (face normals or axis/edge directions)
                  at a specified angle
    PARALLEL    — two planes parallel, at any separation
    PERPENDICULAR — two planes at 90°, at any separation
    HINGE       — one-sided plane gap (AIDL Inside; already-inside inactive;
                  optional authored nest clearance, never invented)
    MIDPLANE    — midplanes coincide on one axis (AIDL Centered; no invented size)
    WIDTH       — a tab centred between two parallel faces (SolidWorks Width)
    SYMMETRIC   — two faces symmetric about a plane on a third instance

Configurations
--------------
    assembly.add_configuration('Collapsed')
    assembly.configure(
        'Collapsed',
        components={'bracket_1': 'Thin'},
        suppress=['plate_1'],
        suppress_mates=['bolt_concentric'],
        mate_overrides={'gap': {'offset': 2 * mm}},
    )
    assembly.activate_configuration('Collapsed')
        — named rows that pick, per instance, the referenced part
          configuration and suppression, plus optional mate
          suppression or overrides. Old files load as Default.

Explode views
-------------
    assembly.explode_view(name).step(instances, direction=..., distance=...)
    assembly.apply_explode(name)
    assembly.clear_explode()
        — ordered display translations, stored beside the mates. The
          solved ``transform`` is not written. The viewport overlay
          follows the active view. STEP and drawing HLR stay on the
          solved poses unless the caller opts in (``exploded=True``).

Motion study
------------
    assembly.motion_study(name, duration, keys)
        — runtime-only keyframes of driving distance / angle mate
          values and explode fractions (``MotionKey``). Not written
          to :meth:`to_dict`. ``study.sample(t)`` returns instance
          poses; ``study.export_frames(dir, fps)`` writes per-frame
          pose JSON.

Interference
------------
    clash(a, b)          — volume overlap of two PartInstances, or None
    assembly.clashes()   — every interfering pair

    B-rep proximity plus a point strictly inside both solids. Face-to-
    face contact is not a clash. Not a boolean, not an AABB test. Needs
    pythonocc-core. See kenforma.assembly.clash.

Classification propagation
--------------------------
An assembly is as controlled as the most controlled thing in it: the
most restrictive of its own ``# Classification:`` header and the headers
of every part it inserts, with CLASSIFIED outranking ITAR outranking
UNCONTROLLED. See ``Assembly.classification``.

This was a filename heuristic until 2026-09 — it looked for "itar" in the
inserted files' *names* and never read a header — so it was wrong in both
directions. The runner hands the assembly its own file's header after
resolving the parts.

Example usage
-------------
    # engine_mount.kenforma
    from kenforma.assembly import Assembly
    from kenforma.units import UnitSystem

    units    = UnitSystem('inch', 'degree')
    assembly = Assembly(name='engine_mount', units=units)

    bracket = assembly.insert('bracket.kenforma',     name='bracket_1')
    plate   = assembly.insert('mount_plate.kenforma', name='plate_1')

    # Fix bracket at origin
    bracket.fixed()

    # Place plate 0.375 in below bracket in Z
    plate.translate(0.0, 0.0, -0.375)

    # Declare a concentric mate between bolt holes (Round 2 will solve it)
    assembly.mate_concentric(
        bracket.axis('bolt_hole_axis'),
        plate.axis('bolt_hole_axis'),
        name='bolt_concentric',
    )
"""

from __future__ import annotations

import ast
import hashlib
from collections import OrderedDict
import math
import numbers
import re as _re
import uuid
from collections.abc import Mapping
import dataclasses
from dataclasses import dataclass, field
import warnings
from enum import Enum, auto
from pathlib import Path
from typing import Optional, TYPE_CHECKING

import numpy as np
import pint

from kenforma.assembly.external import (
    ASSEMBLY_READER_VERSION,
    ExternalReference,
    ExternalReferenceError,
    rebuild_external_references,
)

if TYPE_CHECKING:
    from kenforma.part import Part
    from kenforma.units import UnitSystem
    # Only under TYPE_CHECKING: this module and kenforma.assembly.solver
    # import each other, and solver.py defers its half the same way
    # (its own TYPE_CHECKING block imports Assembly, PartInstance and
    # MateConstraint from here). A runtime import either way would close
    # the cycle; a checker-only one cannot, because the block never runs.
    from kenforma.assembly.solver import MateSolveResult
    from kenforma.assembly.explode import ExplodeView
    from kenforma.assembly.motion import MotionStudy
    from kenforma.assembly.subassembly import SubassemblyInstance


_MATE_WATCH_MISSING = object()


def _mate_owning_assembly(mate):
    """The Assembly that owns ``mate``, via either end's instance."""
    for ent in (getattr(mate, 'entity_a', None), getattr(mate, 'entity_b', None)):
        inst = getattr(ent, 'instance', None) if ent is not None else None
        if inst is None:
            continue
        assembly = getattr(inst, '_assembly', None)
        if assembly is not None:
            return assembly
    return None


# ── Mate types ────────────────────────────────────────────────────────────────

WIDTH_NEEDS_FACES = (
    'Assembly.mate_width needs four faces: two on one instance, '
    'two on another.'
)
WIDTH_PAIR_SAME_INSTANCE = (
    'Assembly.mate_width: each face pair must be on one instance '
    '(face_a1 with face_a2, face_b1 with face_b2).'
)
WIDTH_PAIRS_DIFFERENT_INSTANCES = (
    'Assembly.mate_width: the two face pairs must be on different '
    'instances.'
)
WIDTH_PAIR_NOT_PARALLEL = (
    'Assembly.mate_width: {a!r} and {b!r} are not parallel. A width '
    'pair is two parallel faces.'
)
WIDTH_PAIR_ONE_PLANE = (
    'Assembly.mate_width: {a!r} and {b!r} lie in one plane. A width '
    'pair needs two faces a distance apart.'
)
WIDTH_MISSING_SECOND_FACES = (
    'WIDTH mate {name!r} is missing entity_a2/entity_b2. '
    'A width row cannot be skipped.'
)
SYMMETRIC_NEEDS_FACES = (
    'Assembly.mate_symmetric needs three faces: two to mirror '
    'and a plane on a third instance.'
)
SYMMETRIC_FACES_DIFFERENT_INSTANCES = (
    'Assembly.mate_symmetric: face_a and face_b must be on '
    'different instances.'
)
SYMMETRIC_PLANE_THIRD_INSTANCE = (
    'Assembly.mate_symmetric: the plane must be on a third '
    'instance, not on face_a or face_b.'
)
SYMMETRIC_MISSING_PLANE = (
    'SYMMETRIC mate {name!r} is missing entity_plane. '
    'A symmetric row cannot be skipped.'
)
FACE_DEGENERATE_NORMAL = (
    'PartInstance.face: the normal is degenerate '
    '(zero length or not finite).'
)
AXIS_DEGENERATE_DIRECTION = (
    'PartInstance.axis: the direction is degenerate '
    '(zero length or not finite).'
)
SYMMETRIC_DEGENERATE_NORMAL = (
    'Assembly.mate_symmetric: a face normal is degenerate '
    '(zero length or not finite).'
)
PATH_NEEDS_VERTEX_AND_PATH = (
    'Assembly.mate_path needs a VertexRef and a PathRef.'
)
PATH_DIFFERENT_INSTANCES = (
    'Assembly.mate_path: the point and the path must be on '
    'different instances.'
)
PATH_LINE_SEGMENT_ONLY = (
    'Assembly.mate_path: this slice accepts a line segment '
    '(exactly two points).'
)
PATH_PERCENT_OR_DISTANCE = (
    'Assembly.mate_path: pass percent or distance, not both.'
)
PATH_DISTANCE_RANGE = (
    'Assembly.mate_path: distance must be between 0 and the segment length.'
)
PATH_PERCENT_RANGE = (
    'Assembly.mate_path: percent must be between 0 and 1.'
)
PATH_FINITE_GEOMETRY = (
    'Assembly.mate_path: point and path coordinates must be finite.'
)
PATH_MISSING_ENTITIES = (
    'PATH mate {name!r} is missing its vertex or path. '
    'A path row cannot be skipped.'
)
PATH_DEGENERATE_SEGMENT = (
    'Assembly.mate_path: the path segment is degenerate '
    '(zero length).'
)
#: Below this length (SI metres) a two-point path is a point, not a segment.
_PATH_MIN_LENGTH_SI = 1e-15
#: |cos| of a width pair's normals must be within this of 1.
_WIDTH_PARALLEL_TOL = 1e-6
#: A pair closer than this along its normal is one plane (metres).
_WIDTH_ZERO_GAP_SI = 1e-12
#: Below this length a face normal has no direction. Same floor as
#: ``_direction_vector``.
_NORMAL_MIN_LENGTH = 1e-12


class MateType(Enum):
    FIXED       = auto()   # instance anchored to assembly origin
    COINCIDENT  = auto()   # two planes flush (face-to-face or face-to-plane)
    ALIGNED     = auto()   # two axes parallel and co-directed
    CONCENTRIC  = auto()   # two cylindrical axes share the same line
    OFFSET      = auto()   # coincident + perpendicular distance
    ANGLE       = auto()   # two directions at a fixed angle (faces or axes)
    PARALLEL      = auto()   # two planes parallel, at any separation
    PERPENDICULAR = auto()   # two planes at 90°, at any separation
    TANGENT       = auto()   # a plane tangent to a cylinder
    HINGE         = auto()   # one-sided plane gap: max(0, sep - offset)
    MIDPLANE      = auto()   # midplanes coincide along one canonical axis
    WIDTH         = auto()   # midplane of one face pair on another's
    SYMMETRIC     = auto()   # two faces mirrored about a third plane
    PATH          = auto()   # a point follows a line path on another instance
    GEAR          = auto()   # two parts turn about their axes in a tooth ratio
    SCREW         = auto()   # concentric + nut travel = pitch × relative turn
    LIMIT_DISTANCE = auto()  # OFFSET separation kept inside [min, max]
    LIMIT_ANGLE   = auto()   # face/axis angle kept inside [min, max]
    FRAME         = auto()   # two CoordinateSystem frames coincide (6 DOF)


#: The six directions ``PartInstance.face`` has always understood, and
#: the three ``axis`` has. Checked before a named-face lookup, so a name
#: that could be either keeps the meaning it has always had.
_CANONICAL_FACE_NAMES = frozenset({'+X', '-X', '+Y', '-Y', '+Z', '-Z'})
_CANONICAL_AXIS_NAMES = frozenset({'X', 'Y', 'Z'})


def _axis_from_canonical_face(name: str) -> Optional[str]:
    """``'+X'`` → ``'X'``. None when the name is not a canonical face."""
    if name not in _CANONICAL_FACE_NAMES:
        return None
    return name[1]


def _midplane_faces(instance: 'PartInstance', axis: str):
    """``(+axis, −axis)`` FaceRefs on *instance* for midplane residual.

    Each point is the instance's AABB centre with the axis component
    set to the plus / minus extent. A Part-less instance (or a part
    with no finite extent) falls back to the origin, matching
    ``PartInstance._bounding_face_point``.
    """
    plus_name, minus_name = f'+{axis}', f'-{axis}'
    part = instance.part
    bbox = getattr(part, 'bbox_si', None) if part is not None else None
    if bbox is None:
        return instance.face(plus_name), instance.face(minus_name)
    lo, hi = bbox()
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    if lo.shape != (3,) or hi.shape != (3,):
        return instance.face(plus_name), instance.face(minus_name)
    if not (np.isfinite(lo).all() and np.isfinite(hi).all()):
        return instance.face(plus_name), instance.face(minus_name)
    if np.all(hi <= lo):
        return instance.face(plus_name), instance.face(minus_name)
    centre = 0.5 * (lo + hi)
    idx = {'X': 0, 'Y': 1, 'Z': 2}[axis]
    point_plus = centre.copy()
    point_minus = centre.copy()
    point_plus[idx] = hi[idx]
    point_minus[idx] = lo[idx]
    return (
        instance.face(plus_name, point=point_plus),
        instance.face(minus_name, point=point_minus),
    )


def _midplane_transl_points(instance: 'PartInstance', axis: str, R0):
    """World plus-normal and AABB-centre offset at rotation ``R0``.

    The solver residual is ``dot((R_b mid_b + t_b) − (R_a mid_a + t_a),
    R_a n₊)`` evaluated at the **current** rotation, with no rotation
    gradient (``stop_gradient`` / zero J_R) so MIDPLANE cannot tilt
    the part. A flat sheet (zero thickness on one axis, extent on the
    others) still returns the AABB centre, not the origin.
    """
    plus, minus = _midplane_faces(instance, axis)
    R0 = np.asarray(R0, dtype=float)[:3, :3]
    na = R0 @ plus.normal_local
    mid = R0 @ (0.5 * (plus.point_local + minus.point_local))
    return na, mid


def _midplane_residual(face_a: 'FaceRef', face_b: 'FaceRef') -> float:
    """``dot(mid_b − mid_a, n₊)`` along the axis named by *face_a*.

    ``mid`` is the AABB centre of that instance — the midpoint of
    its AABB-centre ``+axis`` / ``−axis`` faces. The stored FaceRefs
    name the instances and the axis; the residual always re-reads
    both extents so a size gap is not baked into the mate. The
    solver evaluates the same gap at the current rotation with no
    rotation gradient, so another mate may rotate the part and
    MIDPLANE cannot tilt it.
    """
    axis = _axis_from_canonical_face(face_a.name)
    if axis is None:
        return 0.0
    plus_a, minus_a = _midplane_faces(face_a.instance, axis)
    plus_b, minus_b = _midplane_faces(face_b.instance, axis)
    mid_a = 0.5 * (plus_a.point_world + minus_a.point_world)
    mid_b = 0.5 * (plus_b.point_world + minus_b.point_world)
    return float(np.dot(mid_b - mid_a, plus_a.normal_world))


def _width_faces(mc) -> Optional[tuple]:
    """``(a1, a2, b1, b2)`` for a WIDTH mate, or None when unresolved."""
    faces = (
        getattr(mc, 'entity_a', None), getattr(mc, 'entity_a2', None),
        getattr(mc, 'entity_b', None), getattr(mc, 'entity_b2', None),
    )
    if not all(isinstance(f, FaceRef) for f in faces):
        return None
    return faces


def _midplane_pair_faces(mc) -> Optional[tuple]:
    """``(plus_a, minus_a, plus_b, minus_b)`` for MIDPLANE or WIDTH.

    MIDPLANE reads each instance's AABB ``±axis`` faces. WIDTH reads
    the four authored faces. Either way the residual is
    ``dot(mid_b − mid_a, n)`` with ``mid`` the midpoint of a pair and
    ``n`` the first face's normal, at the current rotation with no
    rotation gradient. None means no row (the same skip as before).
    """
    kind = getattr(mc, 'kind', None)
    if kind == MateType.WIDTH:
        faces = _width_faces(mc)
        if faces is None:
            raise ValueError(WIDTH_MISSING_SECOND_FACES.format(
                name=getattr(mc, 'name', None) or '<unnamed>'))
        return faces
    if kind != MateType.MIDPLANE:
        return None
    ea, eb = mc.entity_a, mc.entity_b
    if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)):
        return None
    axis = _axis_from_canonical_face(ea.name)
    if axis is None:
        return None
    plus_a, minus_a = _midplane_faces(ea.instance, axis)
    plus_b, minus_b = _midplane_faces(eb.instance, axis)
    return plus_a, minus_a, plus_b, minus_b


# ── Geometric entity references ───────────────────────────────────────────────

def _symmetric_entities(mc) -> tuple:
    """``(face_a, face_b, plane)`` for a SYMMETRIC mate.

    Raises ``SYMMETRIC_MISSING_PLANE`` when any of the three faces is
    missing, so a solver path cannot skip the row and report CONVERGED.
    """
    ea = getattr(mc, 'entity_a', None)
    eb = getattr(mc, 'entity_b', None)
    plane = getattr(mc, 'entity_plane', None)
    if not (isinstance(ea, FaceRef) and isinstance(eb, FaceRef)
            and isinstance(plane, FaceRef)):
        raise ValueError(SYMMETRIC_MISSING_PLANE.format(
            name=getattr(mc, 'name', None) or '<unnamed>'))
    return ea, eb, plane


def _coerce_point_local_si(pt) -> np.ndarray:
    """Convert a 3-point (float SI meters or Pint length Quantities) to float64 SI meters."""
    if isinstance(pt, np.ndarray) and pt.dtype != object:
        return pt.astype(np.float64, copy=False)
    vals = []
    for c in pt:
        if isinstance(c, pint.Quantity):
            vals.append(float(c.to('meter').magnitude))
        else:
            vals.append(float(c))
    return np.asarray(vals, dtype=np.float64)


@dataclass
class FaceRef:
    """
    Reference to a named or directional face on a PartInstance.

    name : str
        Human-readable identifier, e.g. '+Z', '-Z', 'top_face', 'flange'.
    normal_local : np.ndarray
        Unit normal of the face in the part's local coordinate system.
    point_local : np.ndarray
        A point on the face in local coordinates (SI metres, or Pint length Quantities).
    """
    instance:     'PartInstance'
    name:         str
    normal_local: np.ndarray = field(default_factory=lambda: np.array([0.,0.,1.]))
    point_local:  np.ndarray = field(default_factory=lambda: np.zeros(3))

    def __post_init__(self) -> None:
        self.normal_local = np.asarray(self.normal_local, dtype=np.float64)
        self.point_local = _coerce_point_local_si(self.point_local)

    @property
    def normal_world(self) -> np.ndarray:
        """Face normal in assembly (world) coordinates."""
        R = self.instance.transform[:3, :3]
        return R @ self.normal_local

    @property
    def point_world(self) -> np.ndarray:
        """Face point in assembly (world) coordinates."""
        T = self.instance.transform
        return (T @ np.append(self.point_local, 1.0))[:3]


#: Slot keys on ``insert(..., context=)``. Same shape as a Python name.
_CONTEXT_SLOT_KEY = _re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_OCC_INDEX = _re.compile(r'(^|\.)occ_\d+(\.|$)')
_EDGE_INDEX = _re.compile(r'(^|\.)edge_\d+(\.|$)')
_DATUM_PLANES = frozenset({'XY_plane', 'XZ_plane', 'YZ_plane', 'XY', 'XZ', 'YZ'})
#: Trailing comment on a writer-emitted ``set_pose`` that is not an opt-out.
#: Grammar is ``# kenforma: host-snapshot <host>``; ``<host>`` must equal
#: the instance's ``_follows_host``.
HOST_SNAPSHOT_MARKER = 'kenforma: host-snapshot'
_HOST_SNAPSHOT_RE = _re.compile(
    r'#\s*'
    + _re.escape(HOST_SNAPSHOT_MARKER).replace(r'\ ', r'\s+')
    + r'\s+(?P<host>[A-Za-z_]\w*)\s*$'
)


@dataclass(frozen=True)
class ContextHandle:
    """A host face or plane bound by ``insert(..., context=)``.

    Values are names, not OCC shapes and not dumped planes.
    ``plane_from_face`` resolves the live host ``Part`` on this
    assembly. ``host`` is the part at insert time (the child run
    only); it is not stored on a ``FeatureNode``.
    """
    instance_name: str
    stable_id: str
    kind: str
    host: Optional[object] = field(default=None, repr=False, compare=False)
    host_part_name: Optional[str] = field(default=None, repr=False, compare=False)

    def __iter__(self):
        yield self.instance_name
        yield self.stable_id
        yield self.kind


def pose_frame(part, frame):
    """Map a face or sketch-plane frame into the host's posed part frame.

    ``FaceFrame``: point ← ``T_pose · p``; normal/axis ← ``R_pose · n``.
    ``SketchPlaneFrame``: full pose on the origin, rotation only on
    the axes (N-1). Identity (or a missing ``_pose``) returns
    ``frame`` unchanged.
    """
    from kenforma.part import Part
    if frame is None:
        return None
    if not hasattr(Part, 'set_pose'):
        return frame
    origin = getattr(frame, 'origin', None)
    ax_x = getattr(frame, 'ax_x', None)
    ax_y = getattr(frame, 'ax_y', None)
    if origin is not None and ax_x is not None and ax_y is not None:
        pose = getattr(part, '_pose', None)
        if pose is None or np.array_equal(np.asarray(pose, dtype=float), np.eye(4)):
            return frame
        T = np.asarray(pose, dtype=float)
        R = T[:3, :3]
        posed_origin = (T @ np.array((*origin, 1.0), dtype=float))[:3]
        posed_ax_x = R @ np.asarray(ax_x, dtype=float)
        posed_ax_y = R @ np.asarray(ax_y, dtype=float)
        normal = getattr(frame, 'normal', None)
        if normal is None:
            posed_normal = np.cross(posed_ax_x, posed_ax_y)
        else:
            posed_normal = R @ np.asarray(normal, dtype=float)

        def _dir(vec):
            n = float(np.linalg.norm(vec))
            if n == 0.0:
                return tuple(float(v) for v in vec)
            return tuple(float(v) / n for v in vec)

        from kenforma.geometry.sketch_frame import SketchPlaneFrame
        return SketchPlaneFrame(
            origin=tuple(float(v) for v in posed_origin),
            ax_x=_dir(posed_ax_x),
            ax_y=_dir(posed_ax_y),
            normal=_dir(posed_normal),
        )
    try:
        from kenforma.geometry import face_frame as _ff
    except ImportError:
        return frame
    helper = getattr(_ff, 'pose_frame', None)
    if helper is None or helper is pose_frame:
        return frame
    return helper(part, frame)


def _find_instance(assembly, name: str):
    for inst in getattr(assembly, '_instances', ()) or ():
        if inst.name == name:
            return inst
    return None


def _is_identity_transform(transform) -> bool:
    T = np.asarray(transform, dtype=np.float64)
    return T.shape == (4, 4) and bool(np.allclose(T, np.eye(4), atol=0.0, rtol=0.0))


def _euler_rx_ry_rz(rotation) -> tuple[float, float, float]:
    """Radians for ``R = Rx @ Ry @ Rz``, matching ``PartInstance.set_pose``."""
    sy = float(np.clip(rotation[0, 2], -1.0, 1.0))
    ry = math.atan2(sy, math.hypot(rotation[0, 0], rotation[0, 1]))
    cy = math.cos(ry)
    if abs(cy) > 1e-12:
        rz = math.atan2(-rotation[0, 1], rotation[0, 0])
        rx = math.atan2(-rotation[1, 2], rotation[2, 2])
    else:
        rz = math.atan2(rotation[1, 0], rotation[1, 1])
        rx = 0.0
    return (rx, ry, rz)


# Pint's default ``~P`` print is the short symbol (``in``, ``m``,
# ``°``). Those are not ``kenforma.units`` exports — ``in`` is a
# keyword — so a ``set_pose`` line that used them would not run.
_UNIT_TOKEN_ALIASES = {
    'in': 'inch',
    'inch': 'inch',
    'm': 'meter',
    'meter': 'meter',
    'metre': 'meter',
    'mm': 'mm',
    'millimeter': 'mm',
    'millimetre': 'mm',
    'cm': 'cm',
    'centimeter': 'cm',
    'centimetre': 'cm',
    'ft': 'ft',
    'foot': 'ft',
    'yd': 'yard',
    'yard': 'yard',
    'degree': 'degree',
    'deg': 'degree',
    '°': 'degree',
    'radian': 'radian',
    'rad': 'radian',
}


def _unit_token(unit) -> str:
    """The ``kenforma.units`` export a ``.kenforma`` file can import."""
    from kenforma import units as units_mod

    candidates = []
    pretty = str(unit)
    if pretty:
        candidates.append(pretty)
    name = getattr(unit, 'name', None)
    if name:
        candidates.append(str(name))
    token = None
    for candidate in candidates:
        token = _UNIT_TOKEN_ALIASES.get(candidate)
        if token is not None:
            break
    if token is None:
        token = pretty or (str(name) if name else '')
    if token not in units_mod.__all__ or not hasattr(units_mod, token):
        raise ValueError(
            f'{token!r} is not a kenforma.units export. '
            f'Write a unit the file can import.'
        )
    return token


def _pose_component(value) -> float:
    """``float`` for ``repr``, with ``-0.0`` collapsed."""
    number = float(value)
    if number == 0.0:
        return 0.0
    return number


def host_solved_placement(assembly, host_name: str, *, dirty: bool = False):
    """Copy of the host's last-run solved ``transform`` (R1).

    Reads ``host.transform`` on *assembly* — the assembly the last
    run returned. Never ``_initial_transform`` or authored literals.
    """
    if getattr(assembly, '_last_solve_error', False):
        raise ValueError(
            f'{host_name} is not solved (the mate solver did not converge). '
            f'Fix the mates, then insert a new part on it.'
        )
    if dirty or getattr(assembly, '_last_solve', None) is None:
        raise ValueError(
            f'Run the assembly first, then insert a new part on {host_name}.'
        )
    last = assembly._last_solve
    if (
        not getattr(last, 'converged', False)
        or getattr(last, 'cancelled', False)
    ):
        raise ValueError(
            f'{host_name} is not solved (the mate solver did not converge). '
            f'Fix the mates, then insert a new part on it.'
        )
    host = _find_instance(assembly, host_name)
    if host is None:
        raise ValueError(
            f'{host_name} is not solved (the mate solver did not converge). '
            f'Fix the mates, then insert a new part on it.'
        )
    return np.array(host.transform, dtype=np.float64, copy=True)


def _context_host_name(context) -> Optional[str]:
    """The single host an insert context names, or None."""
    if not context:
        return None
    hosts = []
    for _slot, (inst_name, _stable_id, _kind) in context.items():
        if inst_name not in hosts:
            hosts.append(inst_name)
    if not hosts:
        return None
    return hosts[0]


def _follower_host(inst) -> Optional[str]:
    name = getattr(inst, '_follows_host', None)
    return name or None


def _instance_from_mate_entity(entity):
    if entity is None:
        return None
    nested = getattr(entity, 'instance', None)
    if nested is not None:
        return nested
    if hasattr(entity, 'transform') and hasattr(entity, 'name'):
        return entity
    return None


def _refuse_follower_entity(entity) -> None:
    inst = _instance_from_mate_entity(entity)
    if inst is None:
        return
    host = _follower_host(inst)
    if not host:
        return
    raise ValueError(
        f'{inst.name} follows {host}. A mate cannot constrain a follower. '
        f'Use an explicit set_pose to place {inst.name} independently.'
    )


def refuse_mates_on_followers(assembly) -> None:
    """Raise if any mate names a host-following instance."""
    for mate in getattr(assembly, 'mates', ()) or ():
        _refuse_follower_entity(getattr(mate, 'entity_a', None))
        _refuse_follower_entity(getattr(mate, 'entity_b', None))


#: Note added to a failed solve's error when a follow-up step also fails.
FOLLOW_AFTER_FAILED_SOLVE = (
    '{step} after the failed solve also raised {kind}: {detail}'
)


def _follow_after_solve(assembly, primary) -> None:
    """Host follow, then the external-reference rebuild, after a solve.

    On success (``primary is None``) a follow-up error propagates as
    before. After a failed solve both steps still run, and an error in
    either is added to the solve error as a note instead of replacing
    it, so the caller sees why the solve failed (#3724 N5).
    """
    if primary is None:
        apply_host_follow(assembly)
        rebuild_external_references(assembly)
        update_in_context_graphs(assembly)
        return
    for step in (apply_host_follow, rebuild_external_references, update_in_context_graphs):
        try:
            step(assembly)
        except Exception as exc:
            primary.add_note(FOLLOW_AFTER_FAILED_SOLVE.format(
                step=step.__name__, kind=type(exc).__name__, detail=exc))


def apply_host_follow(assembly) -> None:
    """Copy each follower's placement from its host, hosts before children.

    Insert order is hosts-before-children (the cycle rule). A missing
    host is skipped so a delete cannot crash the follow pass; the
    child keeps its last transform.
    """
    instances = list(getattr(assembly, '_instances', None) or getattr(
        assembly, 'instances', ()) or ())
    by_name = {inst.name: inst for inst in instances}
    for inst in instances:
        host_name = _follower_host(inst)
        if not host_name:
            continue
        host = by_name.get(host_name)
        if host is None:
            continue
        inst.transform = np.array(host.transform, dtype=np.float64, copy=True)
        host_init = getattr(host, '_initial_transform', None)
        if host_init is not None:
            inst._initial_transform = np.array(
                host_init, dtype=np.float64, copy=True)
        else:
            # Keep pick and draw on the same matrix: leaving a stale
            # snapshot ``_initial_transform`` lets
            # ``_effective_world_transform`` and
            # ``instance_world_transform`` diverge.
            inst._initial_transform = inst.transform.copy()


def _is_host_snapshot_call(host: str) -> bool:
    """True when the calling ``set_pose`` carries ``# kenforma: host-snapshot <host>``.

    The marker is honoured only in ``.kenforma`` source that the runner
    executes. An unmarked ``set_pose`` from ``.py`` code opts out of
    following, by contract.
    """
    import inspect
    from kenforma.units import matching_executed_source

    frame = inspect.currentframe()
    try:
        caller = None if frame is None else frame.f_back
        if caller is not None and caller.f_code.co_name == 'set_pose':
            caller = caller.f_back
        if caller is None:
            return False
        filename = caller.f_code.co_filename
        lineno = int(caller.f_lineno)
    finally:
        del frame

    source = matching_executed_source(filename)
    if source is None:
        if not str(filename).endswith('.kenforma'):
            return False
        try:
            source = Path(filename).read_text(encoding='utf-8')
        except OSError:
            return False
    return _source_has_snapshot_on_call(source, lineno, host)


def _innermost_call_at(source: str, lineno: int):
    """Innermost ``ast.Call`` whose span covers *lineno*, or None."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    found = None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        start = getattr(node, 'lineno', None)
        end = getattr(node, 'end_lineno', None)
        if start is None or end is None:
            continue
        if not (start <= lineno <= end):
            continue
        if found is None:
            found = node
            continue
        if start > found.lineno or (
                start == found.lineno and end < found.end_lineno):
            found = node
        elif (start == found.lineno and end == found.end_lineno
                and getattr(node, 'col_offset', 0)
                > getattr(found, 'col_offset', 0)):
            found = node
    return found


def _source_has_snapshot_on_call(source: str, lineno: int, host: str) -> bool:
    """True iff the Call covering *lineno* has the exact host marker on its last line.

    Tokenize the full *source* once. A last-line-only tokenize of a
    wrapped ``set_pose(...)`` starts with ``)`` and raises
    ``tokenize.TokenError`` on Python 3.12, which fails safe as an
    opt-out. COMMENT tokens are kept only when ``tok.start[0]`` is
    the Call's ``end_lineno``.
    """
    import io
    import tokenize

    node = _innermost_call_at(source, lineno)
    if node is None:
        return False
    end_lineno = node.end_lineno
    if end_lineno is None:
        return False
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        for tok in tokens:
            if tok.type != tokenize.COMMENT:
                continue
            if tok.start[0] != end_lineno:
                continue
            match = _HOST_SNAPSHOT_RE.search(tok.string)
            if match is not None and match.group('host') == host:
                return True
    except tokenize.TokenError:
        return False
    return False


def format_set_pose_source(instance_name: str, transform, units) -> Optional[str]:
    """``cover_1.set_pose(...)`` with ``repr(float)`` literals, or None.

    Omitted when *transform* is identity. Uses *units* (assembly
    length and angle). Not ``format_magnitude``.
    """
    T = np.asarray(transform, dtype=np.float64)
    if T.shape != (4, 4):
        raise ValueError(f"Transform must be (4,4), got {T.shape}")
    if _is_identity_transform(T):
        return None
    from kenforma.units import meter, radian
    tx, ty, tz = (float(v) for v in T[:3, 3])
    rx, ry, rz = _euler_rx_ry_rz(T[:3, :3])
    length = units.length
    angle = units.angle
    tx_u = _pose_component((tx * meter).to(length).magnitude)
    ty_u = _pose_component((ty * meter).to(length).magnitude)
    tz_u = _pose_component((tz * meter).to(length).magnitude)
    rx_u = _pose_component((rx * radian).to(angle).magnitude)
    ry_u = _pose_component((ry * radian).to(angle).magnitude)
    rz_u = _pose_component((rz * radian).to(angle).magnitude)
    len_tok = _unit_token(length)
    ang_tok = _unit_token(angle)
    return (
        f'{instance_name}.set_pose('
        f'{repr(float(tx_u))} * {len_tok}, '
        f'{repr(float(ty_u))} * {len_tok}, '
        f'{repr(float(tz_u))} * {len_tok}, '
        f'{repr(float(rx_u))} * {ang_tok}, '
        f'{repr(float(ry_u))} * {ang_tok}, '
        f'{repr(float(rz_u))} * {ang_tok})'
    )


def _as_context_tuple(value) -> tuple[str, str, str]:
    if isinstance(value, ContextHandle):
        return (value.instance_name, value.stable_id, value.kind)
    if isinstance(value, (list, tuple)) and len(value) == 3:
        inst, sid, kind = value
        return (str(inst), str(sid), str(kind))
    raise TypeError(
        "Assembly.insert(context=...) values must be "
        "(instance_name, stable_id, kind) tuples."
    )


def _insert_context(context):
    """A copy of an insert context mapping, or None."""
    if context is None:
        return None
    if not isinstance(context, Mapping):
        raise TypeError(
            "Assembly.insert(context=...) must be a mapping or None, "
            f"got {type(context).__name__}."
        )
    out = {}
    for key, value in context.items():
        slot = str(key)
        if _CONTEXT_SLOT_KEY.match(slot) is None:
            raise ValueError(
                f"context slot {slot!r} is not a name "
                f"([A-Za-z_][A-Za-z0-9_]*)."
            )
        out[slot] = _as_context_tuple(value)
    return out


def _context_handles(assembly, context) -> Optional[dict]:
    if not context:
        return None
    handles = {}
    for slot, (inst_name, stable_id, kind) in context.items():
        host = _find_instance(assembly, inst_name)
        part = getattr(host, 'part', None) if host is not None else None
        handles[slot] = ContextHandle(
            instance_name=inst_name,
            stable_id=stable_id,
            kind=kind,
            host=part,
            host_part_name=getattr(part, 'name', None),
        )
    return handles


def _context_owner_id(part, stable_id: str, published) -> str:
    """Face identifier for the R2 owner, even when the user typed an alias.

    ``find`` returns the published face (rollback still lists it). After
    suppress the published registry is empty and the alias is retired
    onto ``Part._inactive_face_aliases`` so the owner is still Boss1.
    """
    if published is not None:
        return published.identifier
    inactive = getattr(part, '_inactive_face_aliases', None) or {}
    return inactive.get(stable_id, stable_id)


def _host_inactive_cause(host_part, owner) -> Optional[str]:
    """``is suppressed`` / ``is skipped`` / ``is past the rollback bar``."""
    from kenforma.part.active import active_feature_nodes, skipped_dependents

    if owner is None:
        return None
    active = active_feature_nodes(host_part)
    if any(node is owner for node in active):
        return None
    if getattr(owner, 'suppressed', False):
        return 'is suppressed'
    bar = getattr(host_part, '_rollback_index', None)
    if bar is not None:
        features = list(getattr(host_part, '_features', ()) or ())
        try:
            idx = next(i for i, feat in enumerate(features) if feat is owner)
        except StopIteration:
            idx = None
        if idx is not None and idx > bar:
            return 'is past the rollback bar'
    skipped = skipped_dependents(host_part)
    if any(node is owner for node, _reason in skipped):
        return 'is skipped'
    if bar is not None:
        return 'is past the rollback bar'
    return 'is skipped'


def _prefix_host(instance_name: str, part) -> str:
    part_name = getattr(part, 'name', None) or instance_name
    return f'{instance_name} ({part_name})'


def _refuse_context_id(child_name, host, stable_id: str, kind: str) -> None:
    """K3 / N3 / N4 / R2 / cylinder refusals. Raise or return."""
    from kenforma.export.step import FeatureBuildError
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.registry import FaceNotActiveError
    from kenforma.part.feature_names import (
        OccurrenceFeatureIndex,
        lookup_face_source,
        split_selector,
    )

    host_name = host.name
    part = host.part
    prefix = _prefix_host(host_name, part)

    if kind == 'edge' or _EDGE_INDEX.search(stable_id):
        raise ValueError(
            'Edges cannot be bound yet: every edge id is a list index.'
        )
    if kind not in {'face', 'plane'}:
        raise ValueError(
            f'{kind} cannot be bound yet: bind a named face or a datum plane.'
        )
    if stable_id in _CANONICAL_FACE_NAMES:
        raise ValueError(
            f'{stable_id} is the bounding-box face. Bind a named face '
            f'(Boss1.top), not a canonical direction.'
        )
    if _OCC_INDEX.search(stable_id):
        raise ValueError(
            f'{stable_id} is an occurrence index. It renumbers when the '
            f'host changes. Bind a named face, not occ_N.'
        )

    if part is None:
        return

    if kind == 'plane':
        datum = stable_id if stable_id.endswith('_plane') else f'{stable_id}_plane'
        if stable_id in _DATUM_PLANES or getattr(part, datum, None) is not None:
            return

    index = getattr(part, '_feature_index', None)
    user_stem, _rest = split_selector(stable_id)
    if isinstance(index, OccurrenceFeatureIndex) and index.is_ambiguous(user_stem):
        raise ValueError(
            f'{user_stem} names more than one feature on {host_name}. It '
            f'rebinds if another {user_stem} is added before it. Bind a '
            f'named face, not a repeated name.'
        )

    registry = getattr(part, '_face_registry', None)
    published = registry.find(stable_id) if registry is not None else None
    owner_id = _context_owner_id(part, stable_id, published)
    stem, _rest = split_selector(owner_id)
    owner = lookup_face_source(part, stem)
    cause = _host_inactive_cause(part, owner)
    if cause is not None:
        raise ValueError(
            f"{prefix}: Face '{stable_id}' is not on the solid; "
            f"feature '{getattr(owner, 'name', stem)}' {cause}."
        )

    if published is None:
        raise ValueError(f'{prefix} has no face {stable_id}.')

    try:
        face_frame = named_face_frame(
            part, published.identifier, registry=registry,
        )
    except FaceNotActiveError as exc:
        raise FaceNotActiveError(f'{prefix}: {exc}') from exc
    if face_frame is None:
        raise FeatureBuildError(
            f"{prefix}: {stable_id} has no plane a sketch can sit on. "
            f"Name a planar face (Boss.top), not a guessed id."
        )
    if not getattr(face_frame, 'is_plane', False):
        surface = getattr(face_frame, 'kind', 'non-planar surface')
        raise FeatureBuildError(
            f"{prefix}: {stable_id} is a {surface}, not a plane. "
            f"A sketch has to sit on a planar face — a cylinder has "
            f"an axis, not a plane."
        )


def _validate_insert_context(assembly, child_name: str, context) -> None:
    """Cycle rule, one host, K3 / N3 / N4 / R2. Raise; write nothing."""
    hosts = []
    for _slot, (inst_name, _stable_id, _kind) in context.items():
        if inst_name == child_name:
            raise ValueError(
                f'{child_name} cannot bind itself. '
                f'The host insert must precede the child.'
            )
        if inst_name not in hosts:
            hosts.append(inst_name)
        host = _find_instance(assembly, inst_name)
        if host is None:
            raise ValueError(
                f'{child_name} cannot bind {inst_name}: {inst_name} is '
                f'not inserted above {child_name}. The host insert must '
                f'precede the child.'
            )
        if getattr(host, 'remote', None) is not None:
            raise ValueError(
                f'{child_name} cannot bind {inst_name}: '
                f'{inst_name} is a remote part.'
            )
    if len(hosts) > 1:
        raise ValueError(
            f'{child_name} binds {hosts[0]} and {hosts[1]}. '
            f'Bind one host per new part.'
        )
    for _slot, (inst_name, stable_id, kind) in context.items():
        host = _find_instance(assembly, inst_name)
        _refuse_context_id(child_name, host, stable_id, kind)


def _canonical_host_frame(host, stable_id: str, kind: str):
    """Resolved posed frame as ``_num(round(v, 9))`` triples, or None."""
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.hashing import _num
    from kenforma.geometry.sketch_frame import sketch_frame_from_face

    part = getattr(host, 'part', None)
    if part is None:
        return None
    if kind == 'plane':
        datum = stable_id if str(stable_id).endswith('_plane') else f'{stable_id}_plane'
        plane = getattr(part, datum, None)
        frame = getattr(plane, 'frame', None)
        if frame is None and plane is not None:
            from kenforma.geometry.sketch_frame import sketch_plane_frame
            frame = sketch_plane_frame(
                getattr(plane.plane, 'value', plane.plane),
                getattr(plane, 'offset', 0.0) or 0.0,
            )
        if frame is None:
            return None
        posed = pose_frame(part, frame)
        origin, normal, x_axis = posed.origin, posed.normal, posed.ax_x
    else:
        face_frame = named_face_frame(part, stable_id)
        if face_frame is None:
            return None
        posed = pose_frame(part, face_frame)
        placed = sketch_frame_from_face(posed)
        if placed is None:
            return None
        origin, normal, x_axis = placed.origin, placed.normal, placed.ax_x

    def trip(vec):
        return tuple(_num(round(float(v), 9), where='host') for v in vec)

    return (trip(origin), trip(normal), trip(x_axis))


def _host_identity_chain(assembly, context):
    """Host identity for the insert memo: path + sha + params + hash + frames.

    Walks chained in-context hosts. The instance-name string is not a key.
    """
    from kenforma.assembly.insert_memo import UNCACHEABLE, freeze_parameters
    from kenforma.geometry.hashing import GeometryHashError, part_geometry_hash

    if not context:
        return ()
    seen: set[str] = set()
    parts = []
    uncacheable = False

    def walk(ctx):
        nonlocal uncacheable
        if not ctx:
            return
        for slot, triple in sorted(ctx.items()):
            inst_name, stable_id, kind = triple
            host = _find_instance(assembly, inst_name)
            if host is None:
                continue
            if inst_name not in seen:
                seen.add(inst_name)
                path = host.source_path
                sha = _source_sha256(path)
                frozen_p = freeze_parameters(
                    getattr(host, '_insert_parameters', None),
                )
                try:
                    hhash = (
                        part_geometry_hash(host.part)
                        if host.part is not None else None
                    )
                except GeometryHashError:
                    uncacheable = True
                    hhash = None
                parts.append((
                    str(path),
                    sha,
                    frozen_p,
                    hhash,
                    _canonical_host_frame(host, stable_id, kind),
                    slot,
                    stable_id,
                    kind,
                ))
                walk(getattr(host, '_insert_context', None))
            else:
                parts.append((
                    'frame',
                    inst_name,
                    slot,
                    stable_id,
                    kind,
                    _canonical_host_frame(host, stable_id, kind),
                ))

    walk(context)
    if uncacheable:
        return UNCACHEABLE
    return tuple(parts)


@dataclass
class AxisRef:
    """
    Reference to a named axis on a PartInstance.

    name : str
        Human-readable identifier, e.g. 'X', 'Y', 'Z', 'bolt_hole_axis'.
    direction_local : np.ndarray
        Unit direction vector in local coordinates.
    point_local : np.ndarray
        A point on the axis in local coordinates (SI metres).
    """
    instance:       'PartInstance'
    name:           str
    direction_local: np.ndarray = field(default_factory=lambda: np.array([0.,0.,1.]))
    point_local:     np.ndarray = field(default_factory=lambda: np.zeros(3))

    def __post_init__(self) -> None:
        self.direction_local = np.asarray(self.direction_local, dtype=np.float64)
        self.point_local = _coerce_point_local_si(self.point_local)

    @property
    def direction_world(self) -> np.ndarray:
        R = self.instance.transform[:3, :3]
        return R @ self.direction_local

    @property
    def point_world(self) -> np.ndarray:
        T = self.instance.transform
        return (T @ np.append(self.point_local, 1.0))[:3]


@dataclass
class VertexRef:
    """A named point on a PartInstance, in the part frame (SI metres)."""
    instance:    'PartInstance'
    name:        str
    point_local: np.ndarray = field(default_factory=lambda: np.zeros(3))

    @property
    def point_world(self) -> np.ndarray:
        T = self.instance.transform
        return (T @ np.append(self.point_local, 1.0))[:3]


@dataclass
class PathRef:
    """A line segment, polyline, arc, or spline on a PartInstance (SI metres)."""
    instance:     'PartInstance'
    name:         str
    points_local: np.ndarray = field(
        default_factory=lambda: np.zeros((2, 3)))
    curve:        object = None

    @property
    def points_world(self) -> np.ndarray:
        T = self.instance.transform
        pts = np.asarray(self.points_local, dtype=float)
        ones = np.ones((len(pts), 1))
        return (T @ np.hstack([pts, ones]).T).T[:, :3]


@dataclass
class FrameRef:
    """Reference to a right-handed coordinate frame on a PartInstance (SI metres)."""
    instance:     'PartInstance'
    name:         str
    origin_local: np.ndarray = field(default_factory=lambda: np.zeros(3))
    x_dir_local:  np.ndarray = field(default_factory=lambda: np.array([1.0, 0.0, 0.0]))
    y_dir_local:  np.ndarray = field(default_factory=lambda: np.array([0.0, 1.0, 0.0]))
    z_dir_local:  np.ndarray = field(default_factory=lambda: np.array([0.0, 0.0, 1.0]))

    @property
    def origin_world(self) -> np.ndarray:
        T = self.instance.transform
        return (T @ np.append(self.origin_local, 1.0))[:3]

    @property
    def x_dir_world(self) -> np.ndarray:
        return self.instance.transform[:3, :3] @ self.x_dir_local

    @property
    def y_dir_world(self) -> np.ndarray:
        return self.instance.transform[:3, :3] @ self.y_dir_local

    @property
    def z_dir_world(self) -> np.ndarray:
        return self.instance.transform[:3, :3] @ self.z_dir_local

    @property
    def transform_local(self) -> np.ndarray:
        T = np.eye(4, dtype=float)
        T[:3, 0] = self.x_dir_local
        T[:3, 1] = self.y_dir_local
        T[:3, 2] = self.z_dir_local
        T[:3, 3] = self.origin_local
        return T

    @property
    def transform_world(self) -> np.ndarray:
        return self.instance.transform @ self.transform_local


def _resolve_mate_sense(
    sense: object = None,
    flip: bool = False,
    *,
    default: Optional[int] = None,
) -> Optional[int]:
    """Normalise ``sense`` / ``flip`` options to ``+1``, ``-1``, or ``None``.

    - ``+1``: co-directed (``va · vb = +1``, residual ``va - vb``).
    - ``-1``: anti-aligned / facing (``va · vb = -1``, residual ``va + vb``).
    - ``None``: unsigned parallel/antiparallel (residual ``cross(va, vb)``).
    """
    if sense is None:
        resolved = default
    elif isinstance(sense, bool):
        raise ValueError(f'sense must be +1, -1, or a sense string, not bool ({sense!r}).')
    elif isinstance(sense, (int, np.integer)):
        if int(sense) not in (1, -1):
            raise ValueError(f'sense must be +1 or -1, got {sense!r}.')
        resolved = int(sense)
    elif isinstance(sense, str):
        key = sense.strip().lower().replace('-', '_')
        if key in ('aligned', 'parallel', 'same', 'co_directed', 'codirected', '+1', '1'):
            resolved = 1
        elif key in ('anti_aligned', 'antialigned', 'antiparallel', 'anti_parallel',
                     'opposite', 'facing', 'flipped', '-1'):
            resolved = -1
        elif key in ('any', 'either', 'unsigned'):
            resolved = None
        else:
            raise ValueError(
                f"Unknown mate sense {sense!r}. Expected 'aligned', 'anti_aligned' "
                f"('facing'/'opposite'), 'any', +1, or -1."
            )
    else:
        raise ValueError(f'Invalid mate sense {sense!r}.')

    if flip:
        if resolved is None:
            resolved = -1
        else:
            resolved = -resolved
    return resolved


def _path_entities(mc) -> tuple:
    """``(point, path)`` for a PATH mate.

    Raises ``PATH_MISSING_ENTITIES`` when either end is missing,
    so a solver path cannot skip the row and report CONVERGED.
    """
    ea = getattr(mc, 'entity_a', None)
    eb = getattr(mc, 'entity_b', None)
    if not (isinstance(ea, VertexRef) and isinstance(eb, PathRef)):
        raise ValueError(PATH_MISSING_ENTITIES.format(
            name=getattr(mc, 'name', None) or '<unnamed>'))
    return ea, eb


def _path_parameter(mc) -> tuple:
    """``(lock, target)``: lock 0 free, 1 percent, 2 distance (SI)."""
    percent = getattr(mc, 'path_percent', None)
    distance = getattr(mc, 'path_distance_si', None)
    if percent is not None:
        return 1, float(percent)
    if distance is not None:
        return 2, float(distance)
    return 0, 0.0


def _require_finite_normal(normal, error: str) -> np.ndarray:
    """Refuse a zero, near-zero, or non-finite face normal.

    Used by ``PartInstance._canonical_normal`` / ``face()`` and
    ``Assembly.mate_symmetric`` so a degenerate plane cannot be
    authored, and a raw ``FaceRef`` cannot slip through as a
    false-zero residual.
    """
    v = np.asarray(normal, dtype=float)
    if not np.isfinite(v).all():
        raise ValueError(error)
    # Scale by the largest component before the norm so a huge finite
    # normal (1e200, 1e300) cannot overflow to inf and unitize to zero.
    big = float(np.max(np.abs(v))) if v.size else 0.0
    if big == 0.0:
        raise ValueError(error)
    if big * float(np.linalg.norm(v / big)) < _NORMAL_MIN_LENGTH:
        raise ValueError(error)
    return v


def _unit_normal(normal, error: str) -> np.ndarray:
    """``normal`` scaled to unit length, refusing it like
    ``_require_finite_normal``. Overflow-safe for huge components."""
    v = _require_finite_normal(normal, error)
    w = v / float(np.max(np.abs(v)))
    return w / float(np.linalg.norm(w))


def _path_require_length(p0, p1) -> None:
    """Refuse a zero-length path segment so residuals never become NaN."""
    d = (np.asarray(p1, dtype=np.float64).reshape(3)
         - np.asarray(p0, dtype=np.float64).reshape(3))
    if float(np.linalg.norm(d)) <= _PATH_MIN_LENGTH_SI:
        raise ValueError(PATH_DEGENERATE_SEGMENT)


def _path_real_in_range(value, lo, hi, error):
    """Refuse bool, non-numeric, NaN, and out-of-range values."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(error)
    v = float(value)
    if not (lo <= v <= hi):
        raise ValueError(error)
    return v


def _path_validate(mc, pts=None) -> np.ndarray:
    """Refuse incomplete / out-of-range PATH rows so they cannot skip.

    Called at authoring, load, pack, sparse build, and residual
    evaluation: percent in [0, 1], distance in [0, L], not both,
    finite coordinates, and a non-degenerate segment/curve.
    """
    point, path = _path_entities(mc)
    pitch = getattr(mc, 'path_pitch_control', 'free') or 'free'
    if pitch not in ('free', 'follow_tangent'):
        raise ValueError(
            f"Assembly.mate_path: pitch_control must be 'free' or "
            f"'follow_tangent', got {pitch!r}."
        )
    pl = np.asarray(getattr(point, 'point_local', None), dtype=np.float64)
    if pl.shape != (3,) or not np.isfinite(pl).all():
        raise ValueError(PATH_FINITE_GEOMETRY)

    curve = getattr(path, 'curve', None)
    if curve is not None:
        seg = float(curve.total_length)
        if not math.isfinite(seg) or seg <= _PATH_MIN_LENGTH_SI:
            raise ValueError(PATH_DEGENERATE_SEGMENT)
        pts_out = np.asarray(curve.control_points, dtype=np.float64)
    else:
        if pts is None:
            pts = getattr(path, 'points_local', None)
        pts_out = np.asarray(pts, dtype=np.float64)
        if pts_out.ndim != 2 or pts_out.shape[0] != 2 or pts_out.shape[1] != 3:
            raise ValueError(PATH_LINE_SEGMENT_ONLY)
        if not np.isfinite(pts_out).all():
            raise ValueError(PATH_FINITE_GEOMETRY)
        _path_require_length(pts_out[0], pts_out[1])
        seg = float(np.linalg.norm(pts_out[1] - pts_out[0]))

    percent = getattr(mc, 'path_percent', None)
    distance = getattr(mc, 'path_distance_si', None)
    if percent is not None and distance is not None:
        raise ValueError(PATH_PERCENT_OR_DISTANCE)
    if percent is not None:
        _path_real_in_range(percent, 0.0, 1.0, PATH_PERCENT_RANGE)
    if distance is not None:
        _path_real_in_range(distance, 0.0, seg, PATH_DISTANCE_RANGE)
    return pts_out


def _path_residual_vector(point_w, p0_w, p1_w, lock, target) -> np.ndarray:
    """PATH residual as a 3-vector, evaluated at the current placement.

    Free: clamped projection ``(p - p0) - clip(t, 0, 1) * d`` in metres.
    Locked: ``p - q`` with ``q = p0 + s d``.
    """
    p = np.asarray(point_w, dtype=np.float64).reshape(3)
    p0 = np.asarray(p0_w, dtype=np.float64).reshape(3)
    p1 = np.asarray(p1_w, dtype=np.float64).reshape(3)
    _path_require_length(p0, p1)
    d = p1 - p0
    if int(lock) == 0:
        t = float(np.dot(p - p0, d) / np.dot(d, d))
        return (p - p0) - min(max(t, 0.0), 1.0) * d
    if int(lock) == 2:
        length = float(np.linalg.norm(d))
        s = (float(target) / length) if length > 1e-15 else 0.0
    else:
        s = float(target)
    return p - (p0 + s * d)


def _angle_direction_local(entity):
    """Unit direction ``mate_angle`` reads.

    A face contributes its normal; an axis (or an edge direction
    spelled as an ``AxisRef``) contributes its direction. Same
    vector the residual dots, in the part frame. ``None`` if the
    entity is neither — the residual then reports 0.0 rather than
    inventing a direction, matching the other mate kinds' gate.
    """
    if isinstance(entity, FaceRef):
        return np.asarray(entity.normal_local, dtype=float)
    if isinstance(entity, AxisRef):
        return np.asarray(entity.direction_local, dtype=float)
    return None


#: |cos θ − 1| below this is treated as ANGLE at 0° or 180°.
#: 1e-12 in cosine is ~1.4e-6 rad of angle, inside the 1e-8 rad tilt
#: pin; a 0.1° mate stays on the general cos-form.
_ANGLE_ALIGN_COS_TOL = 1e-12


def angle_align_sense(angle_rad: float) -> float | None:
    """Sense for an AXIS-ALIGNED angle mate, or ``None``.

    Returns ``+1.0`` when ``angle_rad`` is 0 (mod 2π) and ``-1.0``
    when it is π: the two roots where ``dot(na, nb) − cos(θ)`` is
    quadratic in the misalignment (energy ~ φ⁴) and L-BFGS-B stops
    short. The linear residual is then ``na − s·nb``, PARALLEL's
    cross product with the anti/parallel sense enforced — zero only
    at the intended sense, smooth at the root (no ``|na × nb|`` or
    ``atan2`` cusp).

    General angles return ``None`` and keep the cos-form, which is
    well-conditioned away from 0/180 (near 90° the residual is
    already ~linear). Cosine, not a wrapped radian compare, so
    ``360°`` and ``−180°`` classify with ``0°`` and ``180°``.
    """
    c = math.cos(float(angle_rad))
    if abs(abs(c) - 1.0) <= _ANGLE_ALIGN_COS_TOL:
        return 1.0 if c > 0.0 else -1.0
    return None


def angle_residual_components(na, nb, angle_rad: float) -> np.ndarray:
    """ANGLE residual as a 1- or 3-vector, matching the solver rows.

    At 0/180: ``na − s·nb`` (3). Elsewhere: ``dot(na, nb) − cos(θ)``
    (1). ``MateConstraint.residual`` reports the scalar (the 3-vector
    as its Euclidean norm, same shape PARALLEL uses for the cross).
    """
    na = np.asarray(na, dtype=np.float64).reshape(3)
    nb = np.asarray(nb, dtype=np.float64).reshape(3)
    sense = angle_align_sense(angle_rad)
    if sense is not None:
        return na - sense * nb
    return np.array(
        [float(np.dot(na, nb)) - math.cos(float(angle_rad))],
        dtype=np.float64,
    )


# ── Mate constraint ───────────────────────────────────────────────────────────

@dataclass
class MateConstraint:
    """
    A geometric constraint between two entities on two part instances.

    Round 1: stored for documentation / Round 2 solver.
    Round 2: variational solver drives instance transforms to satisfy
             the constraint residual (similar to sketch constraint solver).

    Attributes
    ----------
    kind : MateType
    entity_a : FaceRef | AxisRef | VertexRef | None
    entity_b : FaceRef | AxisRef | PathRef | None
    offset_si : float
        Signed offset distance in SI metres (OFFSET, ANGLE, and HINGE).
    angle_rad : float
        Angle in radians (ANGLE mate).
    radius_si : float
        Cylinder radius in SI metres (TANGENT mate). The plane sits this
        far from the cylinder's axis, so it is not interchangeable with
        ``offset_si``: an OFFSET separates two *planes*, and this
        separates a plane from a *line*.
    name : str
        Optional label for the constraint.
    suppressed : bool
        Product suppress. A suppressed mate is not solved. Assembly
        configurations store this per named row.
    entity_a2 : FaceRef | None
        WIDTH only: the second face of the first pair (same instance as
        ``entity_a``).
    entity_b2 : FaceRef | None
        WIDTH only: the second face of the second pair (same instance as
        ``entity_b``).
    entity_plane : FaceRef | None
        SYMMETRIC only: the mirror plane, on a third instance.
    path_percent : float | None
        PATH only: a locked parameter in [0, 1]. None means the
        point may slide. Mutually exclusive with path_distance_si.
    path_distance_si : float | None
        PATH only: a locked arc length from the first endpoint,
        in SI metres. None means the point may slide.
    mech : MechanicalParams | None
        GEAR, SCREW, LIMIT_DISTANCE and LIMIT_ANGLE only: tooth
        counts, pitch, limits and authored references
        (``kenforma.assembly.mechanical``). GEAR and SCREW also keep
        a body-fixed reference direction per part in ``entity_a2`` /
        ``entity_b2``.
    """
    kind:      MateType
    entity_a:  object        = None    # FaceRef | AxisRef | None
    entity_b:  object        = None
    offset_si: float         = 0.0
    angle_rad: float         = 0.0
    radius_si: float         = 0.0
    name:      str           = ''
    suppressed: bool         = False
    entity_a2: object        = None
    entity_b2: object        = None
    entity_plane: object     = None
    path_percent: object     = None
    path_distance_si: object = None
    path_pitch_control: str  = 'free'
    path_follower_axis: object = None
    mech: object             = None
    sense: Optional[int]     = None

    def __setattr__(self, name, value):
        watched = name in ('suppressed', 'offset_si', 'angle_rad', 'radius_si')
        if (not watched
                or not bool(getattr(self, '_mate_watch', False))
                or name.startswith('_')):
            object.__setattr__(self, name, value)
            return
        old = getattr(self, name, _MATE_WATCH_MISSING)
        if old is not _MATE_WATCH_MISSING and old == value:
            return
        assembly = _mate_owning_assembly(self)
        applying = bool(
            getattr(assembly, '_applying_configuration', False)
        ) if assembly is not None else False
        if assembly is not None and not applying:
            push = getattr(assembly, '_maybe_push_config_undo', None)
            if callable(push):
                push()
        object.__setattr__(self, name, value)
        if assembly is None:
            return
        record = getattr(assembly, '_record_active_mate_edit', None)
        if callable(record):
            record(self, name, value)

    def residual(self) -> float:
        """
        Scalar constraint violation (0 = satisfied).

        Round 1: approximate residuals — exact values computed by
        the Round 2 variational solver.
        """
        if self.kind == MateType.FIXED:
            return 0.0   # always satisfied by construction

        if self.kind in (MateType.GEAR, MateType.SCREW,
                         MateType.LIMIT_DISTANCE, MateType.LIMIT_ANGLE):
            from kenforma.assembly import mechanical as _mech
            return _mech.residual(self)

        if self.kind == MateType.COINCIDENT:
            if isinstance(self.entity_a, FaceRef) and \
               isinstance(self.entity_b, FaceRef):
                # Coincident planes enforce BOTH point-on-plane separation AND
                # normal alignment (either parallel/antiparallel when sense is
                # None, or signed co-directed/facing when sense is +1/-1).
                na = self.entity_a.normal_world
                nb = self.entity_b.normal_world
                d = self.entity_b.point_world - self.entity_a.point_world
                gap = float(np.dot(d, na))
                if self.sense is None:
                    orient = float(np.linalg.norm(np.cross(na, nb)))
                else:
                    orient = float(np.linalg.norm(na - float(self.sense) * nb))
                return gap if orient == 0.0 else float(math.hypot(gap, orient))
            return 0.0

        if self.kind == MateType.OFFSET:
            if isinstance(self.entity_a, FaceRef) and \
               isinstance(self.entity_b, FaceRef):
                # Sign convention: a positive offset separates the faces in
                # the direction of face a's normal — b sits `offset` along
                # +normal_a from a.
                d = self.entity_b.point_world - self.entity_a.point_world
                sep = float(np.dot(d, self.entity_a.normal_world))
                return sep - self.offset_si
            return 0.0

        if self.kind == MateType.ALIGNED:
            if isinstance(self.entity_a, AxisRef) and \
               isinstance(self.entity_b, AxisRef):
                da = self.entity_a.direction_world
                db = self.entity_b.direction_world
                if self.sense is not None:
                    return float(np.linalg.norm(da - float(self.sense) * db))
                # Unsigned parallel/antiparallel when sense='any'
                return float(np.linalg.norm(np.cross(da, db)))
            return 0.0

        if self.kind == MateType.CONCENTRIC:
            if isinstance(self.entity_a, AxisRef) and \
               isinstance(self.entity_b, AxisRef):
                da = self.entity_a.direction_world
                db = self.entity_b.direction_world
                offset = self.entity_b.point_world - self.entity_a.point_world
                parallel = np.cross(da, db)
                coaxial  = np.cross(offset, da)
                base = float(math.hypot(np.linalg.norm(parallel),
                                        np.linalg.norm(coaxial)))
                if self.sense is not None:
                    align = float(np.linalg.norm(da - float(self.sense) * db))
                    return float(math.hypot(base, align))
                return base
            return 0.0

        if self.kind == MateType.FRAME:
            if isinstance(self.entity_a, FrameRef) and \
               isinstance(self.entity_b, FrameRef):
                dp = self.entity_b.origin_world - self.entity_a.origin_world
                dx = self.entity_a.x_dir_world - self.entity_b.x_dir_world
                dy = self.entity_a.y_dir_world - self.entity_b.y_dir_world
                return float(math.sqrt(
                    float(np.dot(dp, dp))
                    + float(np.dot(dx, dx))
                    + float(np.dot(dy, dy))
                ))
            return 0.0

        if self.kind == MateType.PARALLEL:
            if isinstance(self.entity_a, FaceRef) and \
               isinstance(self.entity_b, FaceRef):
                # Normals parallel, either sense. A parallel mate is
                # *not* a coincident one with the separation dropped:
                # coincident reports a signed gap and says nothing about
                # orientation, this reports orientation and says nothing
                # about the gap. Anti-parallel counts as parallel, which
                # is what two plates facing each other are.
                cross = np.cross(self.entity_a.normal_world,
                                 self.entity_b.normal_world)
                return float(np.linalg.norm(cross))
            return 0.0

        if self.kind == MateType.PERPENDICULAR:
            if isinstance(self.entity_a, FaceRef) and \
               isinstance(self.entity_b, FaceRef):
                # |dot(na, nb)| — zero when the normals are perpendicular.
                # Parallel and anti-parallel are both 1.0, which is the
                # property that keeps this from reporting a satisfied
                # mate for two plates that still face the same way.
                # Separation stays free, same as PARALLEL.
                na = self.entity_a.normal_world
                nb = self.entity_b.normal_world
                return float(abs(np.dot(na, nb)))
            return 0.0

        if self.kind == MateType.TANGENT:
            if isinstance(self.entity_a, FaceRef) and \
               isinstance(self.entity_b, AxisRef):
                # Two conditions, reported as the norm of the pair the
                # solver minimises — the same shape CONCENTRIC uses, and
                # for the same reason: reporting one of two says 0.0 for
                # a configuration that is not satisfied.
                #
                #   1. the axis lies parallel to the plane, or an
                #      infinite cylinder crosses it and "tangent" has no
                #      meaning;
                #   2. the axis stands `radius` off the plane, along the
                #      plane's +normal — so the cylinder rests on the
                #      face's front, the same sign convention OFFSET
                #      uses for b relative to a.
                na = self.entity_a.normal_world
                db = self.entity_b.direction_world
                offset = self.entity_b.point_world - self.entity_a.point_world
                skew = float(np.dot(db, na))
                gap  = float(np.dot(offset, na)) - self.radius_si
                return float(math.hypot(skew, gap))
            return 0.0

        if self.kind == MateType.HINGE:
            if isinstance(self.entity_a, FaceRef) and \
               isinstance(self.entity_b, FaceRef):
                # One-sided OFFSET: max(0, sep - offset). Flush nest
                # is offset = 0. An authored nest clearance stores
                # offset = −clearance. Already on the feasible side
                # (sep ≤ offset) is inactive — no invented gap. A
                # miss (sep > offset) is pulled back to the touching
                # boundary after the solve; this residual stays
                # max(0, sep - offset).
                d = self.entity_b.point_world - self.entity_a.point_world
                sep = float(np.dot(d, self.entity_a.normal_world))
                return max(0.0, sep - self.offset_si)
            return 0.0

        if self.kind == MateType.MIDPLANE:
            if isinstance(self.entity_a, FaceRef) and \
               isinstance(self.entity_b, FaceRef):
                # Midplanes of the two instances coincide on this axis.
                # Different spans stay free — the plus-face gap is not
                # invented (same honesty as Taller keeping only −Z).
                return _midplane_residual(self.entity_a, self.entity_b)
            return 0.0

        if self.kind == MateType.WIDTH:
            faces = _width_faces(self)
            if faces is None:
                raise ValueError(WIDTH_MISSING_SECOND_FACES.format(
                    name=self.name or '<unnamed>'))
            a1, a2, b1, b2 = faces
            mid_a = 0.5 * (a1.point_world + a2.point_world)
            mid_b = 0.5 * (b1.point_world + b2.point_world)
            return float(np.dot(mid_b - mid_a, a1.normal_world))

        if self.kind == MateType.SYMMETRIC:
            fa, fb, plane = _symmetric_entities(self)
            mid = 0.5 * (fa.point_world + fb.point_world)
            return float(np.dot(mid - plane.point_world, plane.normal_world))

        if self.kind == MateType.PATH:
            _path_validate(self)
            point, path = _path_entities(self)
            lock, target = _path_parameter(self)
            curve = getattr(path, 'curve', None)
            pitch = getattr(self, 'path_pitch_control', 'free') or 'free'
            if curve is not None or pitch == 'follow_tangent':
                from kenforma.assembly.path_and_holes import (
                    PathCurve, curve_path_residual_vector,
                )
                c_obj = (
                    curve if curve is not None
                    else PathCurve.from_polyline(path.points_local)
                )
                r = curve_path_residual_vector(
                    point.point_world,
                    path.instance.transform,
                    point.instance.transform,
                    c_obj,
                    lock,
                    target,
                    pitch_control=pitch,
                    follower_axis_local=getattr(self, 'path_follower_axis', None),
                )
                return float(np.linalg.norm(r))
            pts = np.asarray(path.points_world, dtype=float)
            r = _path_residual_vector(
                point.point_world, pts[0], pts[1], lock, target)
            return float(np.linalg.norm(r))

        if self.kind == MateType.ANGLE:
            da = _angle_direction_local(self.entity_a)
            db = _angle_direction_local(self.entity_b)
            if da is None or db is None:
                return 0.0
            # 0/180: ||na − s·nb|| (linear near the root). Elsewhere
            # the cos-form, matching the solver rows. Face normals or
            # axis/edge directions — the residual does not care which.
            Ra = self.entity_a.instance.transform[:3, :3]
            Rb = self.entity_b.instance.transform[:3, :3]
            r = angle_residual_components(Ra @ da, Rb @ db, self.angle_rad)
            if r.size == 1:
                return float(r[0])
            return float(np.linalg.norm(r))

        return 0.0


# ── PartInstance ──────────────────────────────────────────────────────────────

class _VisibilityClock:
    """Generation for who ``instance_is_drawn`` still paints.

    One clock per assembly. An eye flip, a ``hidden`` flip, or a
    transparency that crosses 0 bumps it. The viewport reads
    ``generation`` without walking the instances. ``_dirty_indices``
    are the slots that bump touched; a bump with no index marks
    ``_dirty_unknown`` so the hide walk cannot patch and must
    scan N.
    """

    __slots__ = ('generation', '_dirty_indices', '_dirty_unknown')

    def __init__(self) -> None:
        self.generation = 0
        self._dirty_indices: set[int] = set()
        self._dirty_unknown = False

    def bump(self, index: int | None = None) -> None:
        self.generation += 1
        if index is None:
            self._dirty_unknown = True
        else:
            self._dirty_indices.add(int(index))


class PartInstance:
    """
    A single Part placed in an Assembly.

    Wraps a resolved Part object with a 4×4 world transform.
    Provides a fluent API for positioning:
        inst.fixed()
        inst.translate(x, y, z)
        inst.rotate_z(90 * degree)
        inst.set_pose(tx, ty, tz, rx, ry, rz)

    Provides entity references for mate declarations:
        inst.face('+Z')
        inst.axis('Z')
    """

    def __init__(
        self,
        name:        str,
        source_path: Path,
        part:        Optional['Part'],
        units:       Optional['UnitSystem'],
    ):
        self.name        = name
        self.source_path = source_path
        self.part        = part
        self._units      = units
        self.instance_id = uuid.uuid4().hex
        self.transform   = np.eye(4, dtype=np.float64)   # identity = at origin
        # The RemotePart this instance came from, when it came from
        # another repo (phase C1.c). None for a local path.
        self.remote      = None
        # Transparency: 1.0 = fully opaque (default), 0.0 = invisible.
        # When < 1.0, the renderer alpha-blends this instance over whatever
        # the ray hits behind it. Single-layer only — see set_transparency.
        # Stored beside the eye and the hidden flag so a setter can tell
        # when ``instance_is_drawn`` changed.
        self._transparency: float = 1.0
        self._visible: bool = True
        self._hidden: bool = False
        # Assembly._bind_visibility_clock fills this. None until then,
        # so a bare PartInstance does not need an owner.
        self._visibility_clock: Optional['_VisibilityClock'] = None
        # Slot in ``Assembly._instances`` at bind time. The hide
        # walk uses it to patch O(k) dirty indices instead of N.
        self._slot_index: Optional[int] = None
        # Last insert() kwargs. Memo walks chained hosts from these.
        self._insert_parameters = None
        self._insert_context = None
        # Host this instance follows after each solve, or None.
        self._follows_host = None
        # Owning assembly, so explode overlay / export can find views.
        self._assembly = None
        # Product suppress. Display hide is ``hidden`` / ``visible``.
        self._suppressed: bool = False
        # Child part load errors captured by Assembly.insert(), if any.
        self._load_errors: tuple[str, ...] = ()

    def _product_hidden(self) -> bool:
        """True when a part-bearing instance would not be painted.

        Matches ``instance_is_drawn`` for ``visible``, ``hidden``,
        ``suppressed``, and transparency <= 0. A part-less slot is
        not a product hide.
        """
        if self.part is None:
            return False
        if (bool(getattr(self, '_suppressed', False))
                or not self._visible or self._hidden):
            return True
        return self._transparency <= 0.0

    @property
    def suppressed(self) -> bool:
        """Product suppress. True means the instance is not in the product."""
        return bool(getattr(self, '_suppressed', False))

    @suppressed.setter
    def suppressed(self, value: bool) -> None:
        value = bool(value)
        if value == bool(getattr(self, '_suppressed', False)):
            return
        assembly = getattr(self, '_assembly', None)
        applying = bool(
            getattr(assembly, '_applying_configuration', False)
        ) if assembly is not None else False
        if assembly is not None and not applying:
            push = getattr(assembly, '_maybe_push_config_undo', None)
            if callable(push):
                push()
        was = self._product_hidden()
        self._suppressed = value
        self._bump_draw_state(was)
        record = getattr(assembly, '_record_active_instance_suppress', None)
        if callable(record):
            record(self, value)

    def _bump_draw_state(self, was_hidden: bool) -> None:
        if self._product_hidden() == was_hidden:
            return
        clock = self._visibility_clock
        if clock is not None:
            clock.bump(getattr(self, '_slot_index', None))

    @property
    def transparency(self) -> float:
        return self._transparency

    @transparency.setter
    def transparency(self, alpha: float) -> None:
        alpha = float(alpha)
        was = self._product_hidden()
        self._transparency = alpha
        self._bump_draw_state(was)

    @property
    def visible(self) -> bool:
        """Eye-button flag. False is a product hide."""
        return self._visible

    @visible.setter
    def visible(self, value: bool) -> None:
        value = bool(value)
        if value == self._visible:
            return
        was = self._product_hidden()
        self._visible = value
        self._bump_draw_state(was)

    @property
    def hidden(self) -> bool:
        """Hide flag. True is a product hide."""
        return self._hidden

    @hidden.setter
    def hidden(self, value: bool) -> None:
        value = bool(value)
        if value == self._hidden:
            return
        was = self._product_hidden()
        self._hidden = value
        self._bump_draw_state(was)

    # ── Placement (fluent API) ────────────────────────────────────────────────

    @property
    def display_transform(self) -> np.ndarray:
        """Solved ``transform`` plus the active explode overlay, if any."""
        from kenforma.assembly.explode import (
            instance_display_transform as _display_transform,
        )
        return _display_transform(self)

    def fixed(self) -> 'PartInstance':
        """Anchor at assembly origin — identity transform."""
        self.transform = np.eye(4, dtype=np.float64)
        return self

    def set_transparency(self, alpha: float) -> 'PartInstance':
        """
        Set this instance's alpha blending factor.

        Parameters
        ----------
        alpha : float
            0.0 = invisible (effectively a hidden shell), 0.3 = mostly
            see-through, 1.0 = fully opaque (default).

        Returns
        -------
        self, to allow chaining: inst.translate(...).set_transparency(0.3)

        Notes
        -----
        Single-layer alpha — when a ray hits this instance, the renderer
        continues marching past it once and alpha-blends the result over
        whatever opaque part the ray hits behind it. This works well for
        the "outer shell over inner parts" use case (a casing showing
        what's encased).

        Limitations of single-layer alpha:
        - Multiple overlapping transparent instances do not stack
          correctly. Only the front-most transparent surface gets
          blended; deeper transparent surfaces are treated as opaque.
        - No specular highlight on the transparent surface itself.
        - No refraction (rays continue straight through, no bending).
        """
        # Alpha is a dimensionless ratio, so a bare float is the right
        # spelling — but a Quantity is accepted too rather than rejected
        # over a formality. (This used to credit the AST transformer for
        # producing those Quantities; it was deleted in Tier 1.5 Phase E.)
        try:
            alpha = float(alpha.magnitude)   # pint Quantity
        except AttributeError:
            alpha = float(alpha)
        if not 0.0 <= alpha <= 1.0:
            raise ValueError(f"alpha must be in [0, 1], got {alpha}")
        self.transparency = alpha
        return self

    def translate(self, x, y=None, z=None) -> 'PartInstance':
        """
        Translate the instance.

        Accepts:
            translate(x, y, z)         — three length Quantities
            translate(np.array([x,y,z]) * inch) — 3-vector Quantity
            translate((x, y, z) * inch)         — tuple Quantity
        """
        from kenforma.units import meter as _m

        if y is None and z is None:
            # Single-arg form: must be a length Quantity (vector or array)
            if not isinstance(x, pint.Quantity):
                raise TypeError(
                    "PartInstance.translate(vec) requires a length "
                    "Quantity (e.g. (1, 2, 3) * inch)."
                )
            mag = x.magnitude
            unit = x.units
            # x might be Quantity[(3,)] (e.g. (1,2,3)*inch), or per-component Quantity
            t_si = np.array([float((float(mag[i])*unit).to(_m).magnitude)
                              for i in range(3)])
        else:
            def _to_si(v, _name):
                if not isinstance(v, pint.Quantity):
                    raise TypeError(
                        f"PartInstance.translate({_name}=...) requires a length "
                        f"Quantity (e.g. 1.0 * inch), got {type(v).__name__}."
                    )
                return float(v.to(_m).magnitude)
            t_si = np.array([_to_si(x, 'x'),
                             _to_si(y, 'y'),
                             _to_si(z, 'z')], dtype=float)

        T          = np.eye(4)
        T[:3, 3]   = t_si
        self.transform = T @ self.transform
        self._initial_transform = self.transform.copy()
        return self

    def rotate_x(self, angle) -> 'PartInstance':
        """Rotate around X axis. angle: pint Quantity (angle units)."""
        rad = self._to_radians(angle, _method='PartInstance.rotate_x')
        R   = _rot_x(rad)
        self.transform = self._apply_rotation(R)
        self._initial_transform = self.transform.copy()
        return self

    def rotate_y(self, angle) -> 'PartInstance':
        """Rotate around Y axis."""
        rad = self._to_radians(angle, _method='PartInstance.rotate_y')
        R   = _rot_y(rad)
        self.transform = self._apply_rotation(R)
        self._initial_transform = self.transform.copy()
        return self

    def rotate_z(self, angle) -> 'PartInstance':
        """Rotate around Z axis."""
        rad = self._to_radians(angle, _method='PartInstance.rotate_z')
        R   = _rot_z(rad)
        self.transform = self._apply_rotation(R)
        self._initial_transform = self.transform.copy()
        return self

    def set_transform(self, T: np.ndarray) -> 'PartInstance':
        """Set the full 4×4 homogeneous transform directly (SI units)."""
        T = np.asarray(T, dtype=np.float64)
        if T.shape != (4, 4):
            raise ValueError(f"Transform must be (4,4), got {T.shape}")
        self.transform = T.copy()
        return self

    def set_pose(self, tx, ty, tz, rx=None, ry=None, rz=None) -> 'PartInstance':
        """
        Set pose from 6 scalars: translation (ambient units) + rotation (ambient angle).

        Parameters
        ----------
        tx, ty, tz : pint.Quantity
            Translation. Must be length Quantities (e.g. ``1.0 * inch``).
        rx, ry, rz : pint.Quantity, optional
            Rotation angles applied Z→Y→X, extrinsic. Pass explicit
            angle Quantities (e.g. ``90 * degree``). When omitted,
            each defaults to zero rotation.

        An unmarked ``set_pose`` from ``.py`` code opts out of host
        following, by contract. The ``# kenforma: host-snapshot <host>``
        marker is honoured only in ``.kenforma`` source that the runner
        executes.
        """
        # Translation: each component must be a length Quantity.
        from kenforma.units import meter as _m, radian as _rad

        def _len_to_si(v, name):
            if not isinstance(v, pint.Quantity):
                raise TypeError(
                    f"PartInstance.set_pose({name}=...) requires a length "
                    f"Quantity (e.g. 1.0 * inch), got {type(v).__name__}."
                )
            return float(v.to(_m).magnitude)

        t_si = np.array([_len_to_si(tx, 'tx'), _len_to_si(ty, 'ty'), _len_to_si(tz, 'tz')])

        # ``None`` defaults to zero rotation. _to_radians enforces angle units.
        zero_rad = 0.0 * _rad
        rx_rad = self._to_radians(zero_rad if rx is None else rx,
                                   _method='PartInstance.set_pose(rx)')
        ry_rad = self._to_radians(zero_rad if ry is None else ry,
                                   _method='PartInstance.set_pose(ry)')
        rz_rad = self._to_radians(zero_rad if rz is None else rz,
                                   _method='PartInstance.set_pose(rz)')

        R = _rot_x(rx_rad) @ _rot_y(ry_rad) @ _rot_z(rz_rad)

        T = np.eye(4)
        T[:3, :3] = R
        T[:3,  3] = t_si
        host = getattr(self, '_follows_host', None)
        if host and _is_host_snapshot_call(host):
            # Writer snapshot: not an opt-out. Follow owns placement.
            return self
        self.transform = T
        # Cache initial transform so GL compiler can use it if solver produces identity
        self._initial_transform = T.copy()
        self._follows_host = None
        return self

    # ── Entity references ─────────────────────────────────────────────────────

    def face(self, name: str, *,
             normal: Optional[np.ndarray] = None,
             point:  Optional[np.ndarray] = None) -> FaceRef:
        """
        Return a FaceRef for mate declarations.

        Three forms:

        - **Canonical**: ``'+X'``, ``'-X'``, ``'+Y'``, ``'-Y'``,
          ``'+Z'``, ``'-Z'`` — the part's bounding face in that
          direction. The point is the part origin projected onto that
          AABB plane, in SI metres, so a mate without an explicit
          ``point=`` is a face-plane mate, not an origin-plane mate.
          A Part-less instance (and a part with no extent) still sits
          at the origin: there is nothing else to read. Checked first.
        - **A named face**: ``'Boss1.bottom'``, or a user alias, or a
          ``NamedFace``. Its normal and point come from
          ``kenforma.geometry.named_face_frame`` — the drawings binder's
          own prediction, in SI metres.
        - **Explicit**: pass ``normal=`` and ``point=`` yourself.
          ``point=`` still wins on a canonical name.

        The canonical names win a collision, so a part that aliases a
        face ``'+Z'`` cannot change what ``face('+Z')`` has always
        meant. (``is_valid_alias`` forbids that alias anyway; the
        precedence is stated so it does not depend on that.)

        Raises
        ------
        ValueError
            When the name is neither canonical nor a face this part
            knows, or when it names a *cylinder* — a cylinder has no
            single normal, and the mate that wants one is
            ``axis()``.
        FaceNotActiveError
            When a later feature consumed the face.
        """
        if name in _CANONICAL_FACE_NAMES:
            normal_local = self._canonical_normal(name, normal)
            point_local  = (np.asarray(point, float) if point is not None
                            else self._bounding_face_point(name))
            return FaceRef(
                instance     = self,
                name         = name,
                normal_local = normal_local,
                point_local  = point_local,
            )

        if normal is not None:
            # Explicit form: a caller-supplied normal, origin unless
            # they also pass a point. Kept as its own branch so a
            # custom name with normal= cannot fall through into
            # named-face lookup — that was the previous short-circuit.
            normal_local = self._canonical_normal(name, normal)
            point_local  = (np.zeros(3) if point is None
                            else np.asarray(point, float))
            return FaceRef(
                instance     = self,
                name         = name,
                normal_local = normal_local,
                point_local  = point_local,
            )

        identifier, frame = self._named_face_frame(name, _method='face')
        if frame.kind != 'plane':
            raise ValueError(
                f"PartInstance.face({name!r}) names a {frame.kind}, which "
                f"has no single normal. Use axis({name!r}) for a "
                f"concentric or aligned mate, or name a planar face."
            )
        return FaceRef(
            instance     = self,
            name         = identifier,
            normal_local = np.asarray(frame.normal, float),
            point_local  = (np.asarray(frame.point, float) if point is None
                            else np.asarray(point, float)),
        )

    def frame(
        self,
        name: object = 'ORIGIN',
        *,
        origin: Optional[object] = None,
        x_dir:  Optional[object] = None,
        y_dir:  Optional[object] = None,
        z_dir:  Optional[object] = None,
    ) -> FrameRef:
        """Return a :class:`FrameRef` for direct 6-DOF frame mating.

        Accepts:
        - A named ``CoordinateSystem`` registered on ``self.part`` via
          ``part.coordinate_system(...)`` (or a ``CoordinateSystem`` object).
        - ``'ORIGIN'`` / ``'WORLD'`` / ``'DEFAULT'`` for the part's local origin frame.
        - Explicit ``origin=`` / ``x_dir=`` / ``y_dir=`` / ``z_dir=`` vectors.
        """
        def _vec3(v, label: str, *, is_point: bool = False) -> np.ndarray:
            out = []
            for comp in v:
                if is_point and hasattr(comp, 'to'):
                    out.append(float(comp.to('m').magnitude))
                else:
                    out.append(float(comp))
            arr = np.asarray(out, dtype=float)
            if arr.shape != (3,) or not np.all(np.isfinite(arr)):
                raise ValueError(f'PartInstance.frame {label} must be a finite 3-vector.')
            return arr

        def _unit3(v, label: str) -> np.ndarray:
            arr = _vec3(v, label)
            n = float(np.linalg.norm(arr))
            if n < 1e-12:
                raise ValueError(f'PartInstance.frame {label} must be non-zero.')
            return arr / n

        if hasattr(name, 'origin') and hasattr(name, 'x_dir') and hasattr(name, 'y_dir') and hasattr(name, 'z_dir'):
            return FrameRef(
                instance     = self,
                name         = str(getattr(name, 'name', 'frame')),
                origin_local = np.asarray(name.origin, dtype=float),
                x_dir_local  = _unit3(name.x_dir, 'x_dir'),
                y_dir_local  = _unit3(name.y_dir, 'y_dir'),
                z_dir_local  = _unit3(name.z_dir, 'z_dir'),
            )

        frame_name = str(name)
        if origin is not None or x_dir is not None or y_dir is not None or z_dir is not None:
            o = np.zeros(3, dtype=float) if origin is None else _vec3(origin, 'origin', is_point=True)
            xd = np.array([1.0, 0.0, 0.0]) if x_dir is None else _unit3(x_dir, 'x_dir')
            if y_dir is not None:
                yd_raw = _unit3(y_dir, 'y_dir')
                zd = np.cross(xd, yd_raw)
                zn = float(np.linalg.norm(zd))
                if zn < 1e-10:
                    raise ValueError('PartInstance.frame x_dir and y_dir must not be parallel.')
                zd = zd / zn
                yd = np.cross(zd, xd)
            elif z_dir is not None:
                zd = _unit3(z_dir, 'z_dir')
                yd = np.cross(zd, xd)
                yn = float(np.linalg.norm(yd))
                if yn < 1e-10:
                    raise ValueError('PartInstance.frame x_dir and z_dir must not be parallel.')
                yd = yd / yn
                xd = np.cross(yd, zd)
            else:
                ref = np.array([0.0, 1.0, 0.0]) if abs(xd[1]) < 0.9 else np.array([0.0, 0.0, 1.0])
                zd = np.cross(xd, ref)
                zd = zd / float(np.linalg.norm(zd))
                yd = np.cross(zd, xd)
            return FrameRef(
                instance=self, name=frame_name,
                origin_local=o, x_dir_local=xd, y_dir_local=yd, z_dir_local=zd,
            )

        csys_map = getattr(self.part, '_datum_csys', None) if self.part is not None else None
        if isinstance(csys_map, dict) and frame_name in csys_map:
            csys = csys_map[frame_name]
            return FrameRef(
                instance     = self,
                name         = csys.name,
                origin_local = np.asarray(csys.origin, dtype=float),
                x_dir_local  = _unit3(csys.x_dir, 'x_dir'),
                y_dir_local  = _unit3(csys.y_dir, 'y_dir'),
                z_dir_local  = _unit3(csys.z_dir, 'z_dir'),
            )

        if frame_name.upper() in ('ORIGIN', 'WORLD', 'DEFAULT'):
            return FrameRef(instance=self, name=frame_name)

        avail = sorted(csys_map.keys()) if isinstance(csys_map, dict) else []
        raise ValueError(
            f"PartInstance.frame({frame_name!r}) not found on {self.name!r}. "
            f"Available CoordinateSystems: {avail}."
        )

    def _named_face_frame(self, name, *, _method: str):
        """``(identifier, FaceFrame)`` for a named face on this instance.

        Shared by ``face`` and ``axis`` so the two cannot disagree about
        what a name resolves to, or about how they explain a failure.
        """
        from kenforma.geometry import named_face_frame

        identifier = getattr(name, 'identifier', name)

        if self.part is None:
            # The canonical raiser owns this wording. An instance with no
            # Part can resolve nothing but canonical names, so "Unknown
            # face name" is still the headline and the missing Part is
            # only the reason why; saying it the other way round would
            # have changed a message callers already read.
            canonical = {'face': self._canonical_normal,
                         'axis': self._canonical_direction}[_method]
            try:
                canonical(identifier, None)
            except ValueError as exc:
                message = (f"{exc} (This instance carries no Part, so a "
                           f"named face cannot be resolved either.)")
            else:
                message = (f"PartInstance.{_method}({identifier!r}): this "
                           f"instance carries no Part, so a named face "
                           f"cannot be resolved.")
            load_errs = getattr(self, '_load_errors', ()) or ()
            if load_errs:
                src_label = (
                    self.source_path.name
                    if self.source_path is not None
                    else self.name
                )
                detail = '; '.join(str(err) for err in load_errs)
                message = f"{message} — failed to load {src_label!r}: {detail}"
            raise ValueError(message)

        frame = named_face_frame(self.part, identifier)
        if frame is not None:
            from kenforma.geometry.face_frame import pose_frame
            frame = pose_frame(self.part, frame)
        if frame is None:
            known = ', '.join(sorted(
                f.identifier for f in self.part.named_faces())[:6])
            raise ValueError(
                f"PartInstance.{_method}({identifier!r}): not a canonical "
                f"direction, and {self.part.name!r} has no face of that name "
                f"whose position can be predicted. Canonical names are "
                f"'+X'/'-X'/'+Y'/'-Y'/'+Z'/'-Z'; named faces on this part "
                f"start {known}. See part.named_faces()."
            )
        return identifier, frame

    def axis(self, name: str, *,
             direction: Optional[np.ndarray] = None,
             point:     Optional[np.ndarray] = None) -> AxisRef:
        """
        Return an AxisRef for mate declarations.

        Three forms, mirroring :meth:`face`:

        - **Canonical**: ``'X'``, ``'Y'``, ``'Z'`` through the part
          origin. Unchanged, and checked first.
        - **A named face**: ``'Hole1.wall'``, an alias, or a
          ``NamedFace``. The face must be cylindrical; its axis and a
          point on it come from ``named_face_frame``, in SI metres. This
          is the form a bolt-in-a-hole mate wants.
        - **Explicit**: pass ``direction=`` and ``point=`` yourself.

        Raises
        ------
        ValueError
            When the name is neither canonical nor a face this part
            knows, or when it names a *plane* — a plane has no axis, and
            the mate that wants its normal is ``face()``.
        FaceNotActiveError
            When a later feature consumed the face.
        """
        if direction is not None or name in _CANONICAL_AXIS_NAMES:
            dir_local   = self._canonical_direction(name, direction)
            point_local = (np.zeros(3) if point is None
                           else np.asarray(point, float))
            return AxisRef(
                instance        = self,
                name            = name,
                direction_local = dir_local,
                point_local     = point_local,
            )

        try:
            identifier, frame = self._named_face_frame(name, _method='axis')
        except ValueError:
            found = self._axis_from_datum(name, point=point)
            if found is not None:
                return found
            raise

        if frame.kind != 'cylinder':
            found = self._axis_from_datum(name, point=point)
            if found is not None:
                return found
            raise ValueError(
                f"PartInstance.axis({name!r}) names a {frame.kind}, which "
                f"has no axis. Use face({name!r}) for a coincident or "
                f"distance mate, or name a cylindrical face."
            )
        return AxisRef(
            instance        = self,
            name            = identifier,
            direction_local = np.asarray(frame.axis, float),
            point_local     = (np.asarray(frame.point, float) if point is None
                               else np.asarray(point, float)),
        )

    def _axis_from_datum(self, name: str, *, point=None):
        """AxisRef for a named ``reference_axis`` datum, or None."""
        part = self.part
        if part is None:
            return None
        tables = getattr(part, '_datum_axes', None) or {}
        axis = tables.get(name)
        if axis is None:
            return None
        direction = np.asarray(axis.direction, float).reshape(3)
        mag = float(np.linalg.norm(direction))
        if mag < 1e-12:
            return None
        origin = np.asarray(
            getattr(axis, 'origin', (0.0, 0.0, 0.0)), float).reshape(3)
        return AxisRef(
            instance        = self,
            name            = name,
            direction_local = direction / mag,
            point_local     = (origin if point is None
                               else np.asarray(point, float)),
        )

    def hole_axis(self, name: str) -> AxisRef:
        """AxisRef for a named ``Part.hole`` feature.

        Tries ``{name}.bore`` then ``{name}.wall``.
        """
        for ident in (f'{name}.bore', f'{name}.wall'):
            try:
                return self.axis(ident)
            except (ValueError, KeyError):
                continue
            except Exception as exc:
                from kenforma.geometry.registry import FaceNotActiveError
                if not isinstance(exc, FaceNotActiveError):
                    raise
                continue
        raise ValueError(
            f"PartInstance.hole_axis({name!r}): no cylindrical hole axis. "
            f"Tried {name}.bore, {name}.wall."
        )

    def hole_entry_face(self, name: str) -> FaceRef:
        """FaceRef for the seating face of a named hole.

        A counterbore uses the pocket floor
        (``{name}_counterbore.counterbore_floor`` / ``.bottom``).
        Simple and countersink holes fall back to the cut's start
        plane as ``{name}.entry``: the hole centre on that plane,
        normal pointing out of the material.
        """
        candidates = (
            f'{name}_counterbore.counterbore_floor',
            f'{name}_counterbore.bottom',
            f'{name}.counterbore_floor',
            f'{name}.bottom',
        )
        # ``{name}.bottom`` is the bore floor of a blind simple /
        # countersink cut, not the entry. Counterbore seating hits
        # one of the first three names; keep ``.bottom`` in the
        # tried list for the same miss message plus ``.entry``.
        for ident in candidates[:-1]:
            try:
                return self.face(ident)
            except (ValueError, KeyError):
                continue
            except Exception as exc:
                from kenforma.geometry.registry import FaceNotActiveError
                if not isinstance(exc, FaceNotActiveError):
                    raise
                continue
        found = self._cut_plane_entry_face(name)
        if found is not None:
            return found
        tried = candidates + (f'{name}.entry',)
        raise ValueError(
            f"PartInstance.hole_entry_face({name!r}): no hole entry face. "
            f"Tried {', '.join(tried)}."
        )

    def _cut_plane_entry_face(self, name: str):
        """FaceRef on the hole cut's start plane, or None.

        Source: the hole helper's composed ``cut_extrude`` (feature
        ``{name}``). Sketch plane from that cut's sketch node;
        direction from ``params['direction']``; centre from the
        sketch's circle, in SI metres.
        """
        part = self.part
        if part is None:
            return None
        getter = getattr(part, 'get_feature', None)
        if not callable(getter):
            return None
        try:
            node = getter(name)
        except Exception:
            return None
        if node is None:
            return None
        params = getattr(node, 'params', None) or {}
        if params.get('hole_kind') is None and params.get('hole_role') is None:
            return None

        from kenforma.geometry.sketch_frame import sketch_frame_for_node
        from kenforma.part.feature_names import lookup_sketch

        sketch_node = lookup_sketch(part, params.get('sketch'))
        frame = sketch_frame_for_node(sketch_node)
        if frame is None:
            return None
        frame = pose_frame(part, frame)

        sk = None
        if sketch_node is not None:
            sk = (getattr(sketch_node, 'params', None) or {}).get('sketch')
        circles = list((getattr(sk, '_circles', None) or {}).values())
        if len(circles) != 1:
            return None
        try:
            cx = float(circles[0].center.x)
            cy = float(circles[0].center.y)
        except (AttributeError, TypeError, ValueError):
            return None

        origin = np.asarray(frame.origin, float)
        ax_x = np.asarray(frame.ax_x, float)
        ax_y = np.asarray(frame.ax_y, float)
        point = origin + cx * ax_x + cy * ax_y

        normal = np.asarray(frame.normal, float)
        mag = float(np.linalg.norm(normal))
        if mag < 1e-12:
            return None
        normal = normal / mag
        # cut_extrude '-Z' (default) travels along the plane's
        # negative normal; '+Z' along the positive. Out of the
        # material is the opposite of that cut direction.
        from kenforma.geometry._propagation import _prism_sign
        direction = params.get('direction') or '-Z'
        sign = _prism_sign(direction, normal)
        if sign is None:
            sign = -1.0 if str(direction).strip().startswith('-') else 1.0
        normal = -sign * normal
        return FaceRef(
            instance=self,
            name=f'{name}.entry',
            normal_local=normal,
            point_local=point,
        )

    def vertex(self, name: str, *, point) -> VertexRef:
        """A named point on this instance, in the part frame (SI metres)."""
        return VertexRef(
            instance=self,
            name=name,
            point_local=np.asarray(point, dtype=float).reshape(3),
        )

    def path(self, name: str, *, points=None, curve=None) -> PathRef:
        """A line segment, polyline, arc, or spline on this instance (SI metres)."""
        if curve is not None:
            return PathRef(
                instance=self,
                name=name,
                points_local=np.asarray(curve.control_points, dtype=float),
                curve=curve,
            )
        pts = np.asarray(points, dtype=float)
        c_obj = None
        if pts.ndim == 2 and pts.shape[0] > 2 and pts.shape[1] == 3:
            from kenforma.assembly.path_and_holes import PathCurve
            c_obj = PathCurve.from_polyline(pts)
        return PathRef(
            instance=self,
            name=name,
            points_local=pts,
            curve=c_obj,
        )

    # ── Geometry helpers ──────────────────────────────────────────────────────

    def _bounding_face_point(self, name: str) -> np.ndarray:
        """Origin projected onto the AABB face in ``name``'s direction.

        SI metres. ``face('+Z')`` promises the part's bounding face;
        the in-plane position stays the origin so an under-constrained
        mate cannot satisfy itself by rotating a face-centre around.
        A Part-less instance (or a part with no extent) has only the
        origin, which is also the historical default. An explicit
        ``point=`` never reaches here; ``face()`` applies that override
        first.
        """
        part = self.part
        if part is None:
            return np.zeros(3)
        bbox = getattr(part, 'bbox_si', None)
        if bbox is None:
            return np.zeros(3)
        lo, hi = bbox()
        lo = np.asarray(lo, dtype=float)
        hi = np.asarray(hi, dtype=float)
        if lo.shape != (3,) or hi.shape != (3,):
            return np.zeros(3)
        if not (np.isfinite(lo).all() and np.isfinite(hi).all()):
            return np.zeros(3)
        if np.all(hi <= lo):
            return np.zeros(3)
        point = np.zeros(3)
        axis = {'X': 0, 'Y': 1, 'Z': 2}[name[1]]
        point[axis] = hi[axis] if name[0] == '+' else lo[axis]
        return point

    @staticmethod
    def _canonical_normal(name: str, override) -> np.ndarray:
        if override is not None:
            return _unit_normal(override, FACE_DEGENERATE_NORMAL)
        canonical = {
            '+X': np.array([ 1., 0., 0.]),
            '-X': np.array([-1., 0., 0.]),
            '+Y': np.array([ 0., 1., 0.]),
            '-Y': np.array([ 0.,-1., 0.]),
            '+Z': np.array([ 0., 0., 1.]),
            '-Z': np.array([ 0., 0.,-1.]),
        }
        if name in canonical:
            return canonical[name]
        raise ValueError(
            f"Unknown face name '{name}'. "
            f"Use '+X'/'-X'/'+Y'/'-Y'/'+Z'/'-Z' or supply normal= kwarg."
        )

    @staticmethod
    def _canonical_direction(name: str, override) -> np.ndarray:
        if override is not None:
            return _unit_normal(override, AXIS_DEGENERATE_DIRECTION)
        canonical = {
            'X': np.array([1., 0., 0.]),
            'Y': np.array([0., 1., 0.]),
            'Z': np.array([0., 0., 1.]),
        }
        if name in canonical:
            return canonical[name]
        raise ValueError(
            f"Unknown axis name '{name}'. Use 'X'/'Y'/'Z' or supply direction= kwarg."
        )

    def _ambient_to_si(self) -> float:
        """Scale factor: ambient length unit → metres."""
        if self._units is None:
            return 1.0
        from kenforma.units import meter
        qty = self._units.wrap_float(1.0)
        return float(qty.to(meter).magnitude)

    def _to_radians(self, angle, *, _method: str = '?') -> float:
        """
        Convert an angle Quantity to radians.

        ``angle`` MUST be a pint Quantity with angle units. A bare
        float / int raises TypeError, as does a Quantity with
        non-angle dimensionality.
        """
        return _angle_to_radians(angle, _method=_method)

    @staticmethod
    def _strip(v) -> float:
        """Strip pint magnitude or return bare float."""
        if hasattr(v, 'magnitude'):
            return float(v.magnitude)
        return float(v)

    def _apply_rotation(self, R: np.ndarray) -> np.ndarray:
        """Apply a 3×3 rotation to current transform (rotates in place)."""
        T      = np.eye(4)
        T[:3, :3] = R
        return T @ self.transform

    def __setstate__(self, state) -> None:
        self.__dict__.update(state)
        ident = getattr(self, 'instance_id', None)
        if not (isinstance(ident, str) and ident):
            self.instance_id = uuid.uuid4().hex

    # ── Repr ──────────────────────────────────────────────────────────────────

    def __repr__(self) -> str:
        t = self.transform[:3, 3]
        return (
            f"PartInstance('{self.name}', "
            f"src='{self.source_path.name}', "
            f"t=[{t[0]:.4g},{t[1]:.4g},{t[2]:.4g}] m)"
        )


# ── Component pattern ─────────────────────────────────────────────────────────
#
# Feature patterns (#410) already repeat a feature inside a Part. This
# is the assembly-side counterpart: repeat a PartInstance. Instance 0
# is the seed and keeps the name it was inserted under; instances
# 1..n-1 are ``'<pattern>.instance_<i>'``. Same asymmetry as a feature
# pattern, same reason — existing mates and placements on the seed
# stay valid.
#
# Placement is a transform, not a new mate kind. The copies sit where
# the pattern put them; an author who wants them constrained uses the
# mates that already exist, on the instance the pattern named.


class ComponentPattern:
    """A pattern of PartInstances. Obtained from
    :meth:`Assembly.pattern_linear`, :meth:`Assembly.pattern_circular`,
    or :meth:`Assembly.pattern`.
    """

    def __init__(
        self,
        name: str,
        kind: str,
        seed: PartInstance,
        members: dict[int, PartInstance],
        params: dict,
    ):
        self.name = name
        self.kind = kind
        self.seed = seed
        self.params = params
        self._members = members

    def instance(self, index: int) -> PartInstance:
        """The PartInstance at this pattern index.

        Negative indices count from the end of the *extent* (including
        a circular pattern's skipped slots), the same way
        ``PatternRef.instance`` does. A skipped circular index, or one
        outside the extent, is ``IndexError`` rather than a missing
        name — the name was never built.
        """
        extent = self.count
        if index < 0:
            index = extent + index
        if index < 0 or index >= extent:
            raise IndexError(
                f"ComponentPattern {self.name!r} has {extent} instance"
                f"{'' if extent == 1 else 's'} (0..{extent - 1}); "
                f"got {index}."
            )
        try:
            return self._members[index]
        except KeyError:
            raise IndexError(
                f"ComponentPattern {self.name!r} instance {index} was "
                f"skipped — it was not built and has no name."
            ) from None

    @property
    def instances(self) -> list[PartInstance]:
        """Built instances in index order. Skipped circular slots omitted."""
        return [self._members[i] for i in sorted(self._members)]

    @property
    def count(self) -> int:
        """How many slots the pattern's parameters call for.

        Reads ``linear_pattern_extent`` / the circular ``count`` rather
        than ``len(self._members)``, so a circular ``skip`` does not
        shrink the extent — skipping is by index and does not renumber.
        """
        if self.kind == 'pattern_linear':
            from kenforma.geometry._propagation import linear_pattern_extent
            count_1, count_2 = linear_pattern_extent(self.params)
            return count_1 * count_2
        return int(self.params.get('count') or 1)

    def __repr__(self) -> str:
        return (
            f"<ComponentPattern {self.name!r} "
            f"({self.kind}, {len(self._members)} built)>"
        )


# ── Rotation helpers ──────────────────────────────────────────────────────────

def _angle_to_radians(angle, *, _method: str = '?') -> float:
    """Convert an angle Quantity to radians.

    Shared by :meth:`PartInstance.set_pose` and :meth:`Part.set_pose`.
    """
    from kenforma.units import radian
    if not isinstance(angle, pint.Quantity):
        raise TypeError(
            f"{_method} requires an angle Quantity (e.g. 90 * degree), "
            f"got {type(angle).__name__}."
        )
    try:
        return float(angle.to(radian).magnitude)
    except pint.DimensionalityError:
        raise TypeError(
            f"{_method} requires an angle Quantity (e.g. 90 * degree); "
            f"got a Quantity with non-angle dimensionality."
        )


def _rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1,0,0],[0,c,-s],[0,s,c]], dtype=np.float64)

def _rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c,0,s],[0,1,0],[-s,0,c]], dtype=np.float64)

def _rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c,-s,0],[s,c,0],[0,0,1]], dtype=np.float64)


def _direction_vector(direction) -> np.ndarray:
    """Parse a kenforma direction / axis string into a unit vector.

    Accepts the same spellings feature patterns store: ``'+X'``,
    ``'-Y'``, ``'Z'``, and ``ReferenceAxis('Z')``. A 3-vector is
    normalised and passed through.
    """
    if not isinstance(direction, str):
        try:
            vec = np.asarray(direction, dtype=float).reshape(3)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"unrecognized direction {direction!r}") from exc
        mag = float(np.linalg.norm(vec))
        if mag < 1e-12:
            raise ValueError(f"direction {direction!r} has zero magnitude")
        return vec / mag

    text = direction.strip()
    if '(' in text and text.endswith(')'):
        text = text[text.index('(') + 1:-1].strip().strip("'\"")
    sign = 1.0
    if text.startswith('+'):
        text = text[1:]
    elif text.startswith('-'):
        sign = -1.0
        text = text[1:]
    text = text.upper().strip()
    axes = {
        'X': np.array([1.0, 0.0, 0.0]),
        'Y': np.array([0.0, 1.0, 0.0]),
        'Z': np.array([0.0, 0.0, 1.0]),
    }
    if text not in axes:
        raise ValueError(f"unrecognized direction {direction!r}")
    return sign * axes[text]


def _user_axis_token(name) -> str:
    """``user:<name>`` for every part axis, never a bare principal string."""
    text = str(name or '').strip()
    if text.startswith('ReferenceAxis(') and text.endswith(')'):
        text = text[len('ReferenceAxis('):-1].strip().strip("'\"")
    if text.startswith('user:'):
        text = text[5:]
    return f'user:{text}'


def _part_axis_in_instance(instance, axis) -> tuple:
    """World ``(point, direction)`` of a part axis after instance placement."""
    R = np.asarray(instance.transform[:3, :3], dtype=float)
    t = np.asarray(instance.transform[:3, 3], dtype=float)
    direction = R @ np.asarray(axis.direction, dtype=float).reshape(3)
    origin = t + R @ np.asarray(
        getattr(axis, 'origin', (0.0, 0.0, 0.0)), dtype=float).reshape(3)
    mag = float(np.linalg.norm(direction))
    if mag < 1e-12:
        raise ValueError(f"reference axis {getattr(axis, 'name', axis)!r} "
                         f"has zero direction after placement")
    return origin, direction / mag


def _instance_user_axis(instance, axis):
    """Look up a named part datum on ``instance.part`` and place it."""
    if not isinstance(axis, str):
        return None
    part = getattr(instance, 'part', None)
    if part is None:
        return None
    text = axis.strip()
    if text.startswith('ReferenceAxis(') and text.endswith(')'):
        text = text[len('ReferenceAxis('):-1].strip().strip("'\"")
    if text.startswith('user:'):
        text = text[5:]
    tables = getattr(part, '_datum_axes', None) or {}
    found = tables.get(text)
    if found is None:
        return None
    origin, direction = _part_axis_in_instance(instance, found)
    return origin, direction, found.name


def _rotation_about_axis(axis: np.ndarray, angle: float,
                         point: np.ndarray) -> np.ndarray:
    """4×4 transform rotating ``angle`` radians about ``axis`` through ``point``."""
    axis = np.asarray(axis, dtype=float)
    mag = float(np.linalg.norm(axis))
    if mag < 1e-12:
        raise ValueError('rotation axis has zero magnitude')
    axis = axis / mag
    kx, ky, kz = axis
    K = np.array([[0.0, -kz, ky], [kz, 0.0, -kx], [-ky, kx, 0.0]])
    R = (np.eye(3) + math.sin(angle) * K
         + (1.0 - math.cos(angle)) * (K @ K))
    origin = np.asarray(point, dtype=float)
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = R
    T[:3, 3] = origin - R @ origin
    return T


# ── Assembly ──────────────────────────────────────────────────────────────────

from kenforma.assembly._configurations import ConfigurationMixin


def _instance_origin(inst) -> str:
    """Where one instance came from, for :meth:`Assembly.summary`.

    A local part is its file name, as it always was. A part pulled from
    another repository is its pin — ``parts/l_bracket.kenforma from
    acme/brackets.git@db88fa419f`` — because the cached file's name is
    an implementation detail of the cache and says nothing about which
    repository or which commit the assembly was built against. That is
    the one thing a reader of a cross-repo assembly needs, and the pin
    is the only place it exists.

    Falls back to the ref when a pin carries no commit; an instance only
    exists once the pin resolved, so that is defensive rather than
    expected.
    """
    remote = getattr(inst, 'remote', None)
    if remote is None:
        return inst.source_path.name
    tail  = remote.url.rstrip('/').split('/')[-2:]
    where = '/'.join(tail) if len(tail) == 2 else remote.url
    at    = remote.commit[:10] if remote.commit else remote.ref
    return f'{remote.path} from {where}@{at}'


#: ``_copy_cached_part`` returns this when the memoised part cannot be
#: copied. The insert then executes the file instead of sharing it.
_COPY_FAILED = object()


def _insert_parameters(parameters):
    """A shallow copy of an insert parameter mapping, or None.

    ``None`` means the part file is not given a ``parameters`` name.
    An empty mapping is injected as ``{}`` and does not share a memo
    entry with ``None``.
    """
    if parameters is None:
        return None
    if not isinstance(parameters, Mapping):
        raise TypeError(
            "Assembly.insert(parameters=...) must be a mapping or None, "
            f"got {type(parameters).__name__}."
        )
    return dict(parameters)


def _source_sha256(path: Path):
    """sha256 of the part file's bytes, or None if it cannot be read."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _record_part_diagnostics(assembly, path: Path, errors, warnings) -> None:
    """Report one part run at this insert site.

    The same strings are recorded for a memo hit as for the execution
    that filled the entry, so a repeated insert does not go quiet.
    """
    if errors:
        assembly._errors.append(f"{path.name}: {errors[0]}")
    if warnings:
        assembly._warnings.extend(f"{path.name}: {w}" for w in warnings)


_CROSS_SUBASM_PART_MEMO: OrderedDict = OrderedDict()
_CROSS_SUBASM_PART_MEMO_MAX: int = 256


def clear_cross_subasm_part_memo() -> None:
    """Clear the process-level cross-subassembly part-parse cache."""
    _CROSS_SUBASM_PART_MEMO.clear()


def _cross_subasm_cache_key(path: Path, key: tuple):
    try:
        st = path.stat()
        return (str(path.resolve()), int(st.st_mtime_ns), int(st.st_size), key)
    except OSError:
        return None


def _copy_cached_part(part):
    """An independent copy of a memoised part, or None if there was none."""
    if part is None:
        return None
    try:
        return part.independent_copy()
    except Exception:
        return _COPY_FAILED


class Assembly(ConfigurationMixin):
    """
    A collection of Part instances positioned in a shared coordinate frame.

    Usage::

        assembly = Assembly(name='engine_mount', units=units)

        bracket = assembly.insert('bracket.kenforma',     name='bracket_1')
        plate   = assembly.insert('mount_plate.kenforma', name='plate_1')

        bracket.fixed()
        plate.translate(0.0, 0.0, -0.375)

        assembly.mate_concentric(
            bracket.axis('Z'), plate.axis('Z'), name='bolt_align'
        )

    Parameters
    ----------
    name : str
        Assembly name.
    units : UnitSystem
        Ambient unit system — used when converting bare floats in
        translate/rotate calls.
    base_path : Path, optional
        Directory from which part file paths are resolved.
        Defaults to cwd.
    """

    def __init__(
        self,
        name:      str                     = 'assembly',
        units:     Optional['UnitSystem']  = None,
        base_path: Optional[Path]          = None,
    ):
        self.name       = name
        self._units     = units
        # The globals of the .kenforma file being executed. The runner
        # injects what an assembly needs to know about its own file
        # before running it, because the file's first statements — an
        # `insert()` among them — run before the runner gets the object
        # back and can tell it anything.
        import sys
        _caller_globals = sys._getframe(1).f_globals
        # Accept either a directory path or a file path (__file__ from .kenforma)
        if base_path is not None:
            bp = Path(base_path)
            self._base = bp.parent if bp.is_file() else bp
        else:
            # Auto-detect base from caller's globals (__kenforma_base__ injected
            # by the runner so relative insert() paths resolve correctly)
            kb = (_caller_globals.get('__kenforma_base__')
                  or _caller_globals.get('__file__'))
            if kb:
                bp = Path(kb)
                self._base = bp.parent if bp.is_file() else bp
            else:
                self._base = Path('.')

        self._instances:  list[PartInstance]   = []
        self._subassemblies: list = []
        self._mates:      list[MateConstraint] = []
        self._patterns:   dict[str, ComponentPattern] = {}
        self._name_counters: dict[str, int] = {}
        self._errors:     list[str]            = []
        self._warnings:   list[str]            = []
        # Eye, hidden, and transparency <= 0 on a watched instance
        # bump this. The GL viewport reads it from the paint gate.
        self._visibility_clock = _VisibilityClock()
        # Named explode views, insertion order. The active name is
        # display state; it is not a mate and does not rewrite transforms.
        self._explode_views: dict[str, 'ExplodeView'] = {}
        self._active_explode: Optional[str] = None
        # Runtime-only motion studies. Not written to to_dict.
        self._motion_studies: dict[str, 'MotionStudy'] = {}
        # Display-only tween ``(name, t)``. Not committed state; a
        # save reads ``_active_explode`` only. Cleared by apply/clear.
        self._explode_tween = None
        self._solve_generation: int = 0
        self._explode_offset_cache = None
        # Apply/clear increment this. Hide / eye / transparency do not.
        # The viewport keys live GPU placement refresh on it.
        self._explode_generation: int = 0

        # Part-file memo for this load. A KenformaRunner.run installs
        # one dict and every Assembly constructed during that run
        # shares it; an Assembly built on its own gets a private dict.
        # See kenforma.assembly.insert_memo. Not a disk cache.
        from kenforma.assembly.insert_memo import current_run_memo
        shared = current_run_memo()
        self._part_memo: dict = shared if shared is not None else {}

        # Which backend this assembly's own ``solve()`` last used, if it
        # called one. ``None`` means the file never solved itself and the
        # runner is free to pick ``auto``. See ``Assembly.solve``.
        self._preferred_backend: Optional[str] = None

        # The assembly *file's own* `# Classification:` header. Read from
        # the globals the runner injected before executing the file, and
        # re-asserted by the runner afterwards with the same value.
        #
        # Reading it here rather than only afterwards is what makes the
        # C1.d boundary check work at all: `insert()` runs *during*
        # execution, so a value attached after the file finishes arrives
        # too late for the gate inside it. Set late, the gate saw None on
        # every assembly and refused a controlled part even when the file
        # declared itself cleared to hold one — the one way through the
        # rule, unusable.
        #
        # None still means nobody has told us — an Assembly constructed
        # directly in a test, say — in which case only the inserted parts
        # speak. See `classification`.
        self._file_classification = _caller_globals.get(
            '__kenforma_classification__',
        )

        # Last mate-solve this assembly recorded (runner or ``solve()``).
        # R1 reads ``host.transform`` here; dirty / unsolved refuse.
        self._last_solve = None
        self._last_solve_error = False

        self._init_configurations()
        self._external_references: list = []

    # ── Insert parts ──────────────────────────────────────────────────────────

    def insert(
        self,
        source,
        name:   Optional[str] = None,
        *,
        parameters: Optional[Mapping] = None,
        context: Optional[Mapping] = None,
        configuration: Optional[str] = None,
    ) -> PartInstance:
        """
        Insert a Part into the assembly, from this repo or another one.

        Runs the file through KenformaRunner to resolve the Part.
        The returned PartInstance can be positioned via translate/rotate/set_pose.

        Parameters
        ----------
        source : str or RemotePart
            A path to a .kenforma file relative to ``base_path``, or a
            :class:`kenforma.collab.RemotePart` pinning a file in another
            git repository (phase C1.c).
        name : str, optional
            Instance name (defaults to the filename stem + index). For a
            RemotePart carrying its own ``name``, that is the default.
        parameters : mapping, optional
            Values injected into the part file as ``parameters``. They
            are part of the per-run memo key, together with the resolved
            path, the sha256 of the source bytes, and the runner
            settings that can change the solved part. The same file with
            the same parameters executes once per assembly load. A
            different mapping does not share that entry. Each insert
            still receives its own :meth:`Part.independent_copy`, so
            mutating one instance's part does not change the others.
            Warnings and errors from the part run are reported at every
            insert site, including the ones served from the memo.
            ``KenformaRunner.run(..., parameters=)`` is the same
            injection. The authoring skill ("Assemblies") shows a
            part file that reads ``parameters['side']``.
        context : mapping, optional
            Host binds as ``{slot: (instance_name, stable_id, kind)}``
            with ``kind`` in ``{'face', 'plane'}``. Injected into the
            child run as ``context`` (``ContextHandle`` values) the
            same way ``parameters`` is injected. No ``pose=`` keyword.
            One host records ``inst._follows_host``; after each solve
            the child's instance transform copies the host's. An
            unmarked ``set_pose`` opts out — including an unmarked
            ``set_pose`` from ``.py`` code, by contract. A
            ``# kenforma: host-snapshot <host>`` line in ``.kenforma``
            source does not.
        configuration : str, optional
            Activate this part configuration on the inserted Part
            after the file runs. The as-inserted row is the factory
            snapshot for assembly configurations. An unknown name
            refuses. ``None`` leaves whatever the part file activated
            (Default on an old file).

        Remote parts
        ------------
        A ``RemotePart`` is resolved through
        :func:`kenforma.collab.resolve_cached_part`, which reads the local
        cache and **never fetches**: resolving a part at run time must not
        be a surprise network call, so an uncached pin raises and names
        ``kenforma pull``. That call also re-verifies the cached file's
        content hash and its recorded classification on every load —
        Andrew's decision 5 — because the cache is the only copy the
        runner ever reads and the pull-time check cannot see a cache
        edited afterwards.

        A controlled part is **refused** unless this assembly declares
        itself at least as controlled — phase C1.d's boundary rule,
        ``docs/phase-c1-collaboration-design.md``. The check is on the
        assembly's own ``# Classification:`` header, never on its
        escalated :attr:`classification_level`, or the first controlled
        part through would unlock every one after it. There is no flag
        (Andrew's decision 1): the way through is the author declaring
        the assembly, which is a diff rather than shell history.

        The refusal happens *before* the part's source is executed and
        before the instance is recorded, so a refused insert leaves
        nothing behind.

        Escalation still applies to what passes. An ITAR assembly that
        inserts an ITAR part is ITAR, and the STEP export gate reads
        that — see :attr:`classification_level`. The boundary is
        cross-repo only: a local path is a file the author already
        holds in this repo, so it escalates as it always has.
        """
        remote = None
        if not isinstance(source, (str, Path)):
            remote, path = self._resolve_remote(source)
            self._check_boundary(remote, path)
            if name is None:
                name = remote.name
        else:
            path = (self._base / source).resolve()

        # Resolve name
        if name is None:
            count = sum(1 for i in self._instances
                        if i.source_path.stem == path.stem)
            name  = f'{path.stem}_{count + 1}'

        # Check for duplicates, including qualified nested names.
        from kenforma.assembly.subassembly import name_taken
        if name_taken(self, name):
            raise ValueError(f"Instance '{name}' already exists in assembly.")
        self._refuse_reserved_config_name(name)

        context = _insert_context(context)
        if context:
            _validate_insert_context(self, name, context)

        # Run the part file (or reuse this load's memo entry).
        part = self._resolve_part(
            path, parameters=parameters, context=context,
        )
        if configuration is not None and part is not None:
            from kenforma.part.configuration import require_configuration_name
            wanted = require_configuration_name(configuration)
            names = getattr(part, 'configurations', None) or ()
            if wanted not in names:
                raise ValueError(
                    f"Part of insert {path.name!r} has no configuration "
                    f"named {wanted!r}."
                )
            part.activate_configuration(wanted)

        inst = PartInstance(
            name        = name,
            source_path = path,
            part        = part,
            units       = self._units,
        )
        inst.remote = remote
        inst._load_errors = tuple(getattr(self, '_last_resolve_errors', ()) or ())
        inst._insert_parameters = parameters
        inst._insert_context = context
        inst._follows_host = _context_host_name(context)
        self._bind_visibility_clock(inst)
        inst._slot_index = len(self._instances)
        inst._assembly = self
        if remote is not None:
            self._verify_geometry_pin(remote, part)
        self._instances.append(inst)
        self._record_instance_factory(inst)
        return inst

    def insert_fastener(
        self,
        standard,
        *,
        size,
        length=None,
        hole,
        name: Optional[str] = None,
    ) -> PartInstance:
        """Insert a catalogue fastener and auto-mate it to a hole.

        ``standard`` is ``ISO4762``, ``ISO7380``, ``ISO7089``, or
        ``ISO7092``. ``size`` is ``M2``–``M6``. Screws take
        ``length=`` in millimetres (ISO 888 preferred). ``hole`` is
        ``(host_instance, hole_name)``. Concentric on the fastener
        axis and the hole axis; coincident on the under-head face
        (washer: bottom) and the hole entry face. A later fastener
        on the same hole seats on the previous fastener's top
        (entry + washer thickness). A washer whose outer diameter,
        or a screw whose head diameter, exceeds the hole's
        counterbore diameter raises ``ValueError``.
        """
        from kenforma.fasteners import insert_fastener as _insert_fastener
        return _insert_fastener(
            self, standard, size=size, length=length, hole=hole, name=name,
        )

    def insert_assembly(
        self,
        path,
        name: Optional[str] = None,
        *,
        flexible: bool = False,
    ) -> 'SubassemblyInstance':
        """
        Insert a child assembly file as a :class:`SubassemblyInstance`.

        ``flexible=False`` (the default) freezes the child's relative
        poses and gives the insert 6 DOF in this assembly. ``True``
        joins the child's mates to this assembly's solve. Parent mates
        may reference child faces via ``sub.instance('base').face('+X')``
        or ``sub.face('base', '+X')``. Toggling ``sub.flexible``
        re-solves as one undo step. Undo drops the insert and does
        not touch parent mates. Redo is atomic: it re-reads the
        child and resolves every parent mate's part, face, and axis
        without changing the post-undo assembly. A missing part,
        renamed or removed face, or axis that cannot be refreshed
        raises :class:`SubassemblyLoadError` and leaves the
        assembly as undo left it. Insert and rebind run only after
        that pass succeeds.

        Parameters
        ----------
        path : str or Path
            A ``.kenforma`` assembly file, resolved like :meth:`insert`.
        name : str, optional
            Instance name (defaults to the filename stem + index).
        flexible : bool
            Join child mates to the parent solve. Default ``False``.
        """
        from kenforma.assembly.subassembly import insert_assembly as _insert
        return _insert(self, path, name=name, flexible=flexible)

    def _bind_visibility_clock(self, inst: PartInstance) -> None:
        """Hide setters on ``inst`` advance this assembly's clock.

        Does not guess ``_slot_index``. ``insert`` and
        ``_clone_instance`` set it to the upcoming slot before
        append. A bind without a slot (tests that never record the
        instance) leaves it unset so a later bump marks the clock
        unknown and the hide walk scans N.
        """
        inst._visibility_clock = self._visibility_clock

    @staticmethod
    def _verify_geometry_pin(remote, part) -> None:
        """Check a pin's ``geometry_hash`` against the part just built.

        The pull cannot do this: computing the hash means building the
        part, and pulling never executes a pulled file. Here the Part is
        in hand, so this is the first moment the check is possible — the
        same load-time shape as the content and classification re-checks
        (Andrew's decision 5).

        Silent when the pin records no geometry hash, which is every pin
        written before round 9.
        """
        from kenforma.collab import PinVerificationError
        from kenforma.geometry import part_geometry_hash

        pinned = getattr(remote, 'geometry_hash', None)
        if not pinned or part is None:
            return
        actual = part_geometry_hash(part)
        if actual != pinned:
            raise PinVerificationError(
                f'the geometry of {remote.path} does not match its pin.\n'
                f'  pinned: {pinned}\n'
                f'  actual: {actual}\n'
                f'The source hash matched, so this is not a reformat: '
                f'the evaluated geometry moved. Not auto-corrected — '
                f'an assembly built against a part that changed shape '
                f'is exactly what a pin is for. If the new shape is the '
                f'one you want, accept it with `kenforma pull <assembly> '
                f'--record-geometry --rerecord`.'
            )

    def _resolve_remote(self, source):
        """Resolve a ``RemotePart`` to the cached file it pins.

        Returns ``(remote_part, path)``. Raises whatever
        ``resolve_cached_part`` raises — an unpinned or uncached part, or
        a cache that no longer matches its pin — unchanged, because those
        messages already name the command that fixes them and wrapping
        them would only bury that.
        """
        from kenforma.collab import RemotePart, resolve_cached_part

        if not isinstance(source, RemotePart):
            raise TypeError(
                f"Assembly.insert(source=...) takes a path or a "
                f"kenforma.collab.RemotePart, got "
                f"{type(source).__name__}."
            )
        return source, Path(resolve_cached_part(source))

    def _check_boundary(self, remote, path: Path) -> None:
        """Phase C1.d: refuse a controlled part this assembly may not hold.

        Called after ``resolve_cached_part`` (so the cached file has
        already been re-verified against its pin) and before the file is
        executed or an instance is appended.

        The part's classification is detected from the bytes on disk
        rather than read off the pin. ``resolve_cached_part`` has just
        proved the two agree, so this is the same answer — but taking it
        from the source means the gate does not depend on a field the
        pin could have omitted.
        """
        from kenforma.collab import check_classification_boundary
        from kenforma.runner import detect_classification

        source = path.read_text(encoding='utf-8', errors='replace')
        check_classification_boundary(
            detect_classification(source),
            self._file_classification,
            part_description=f'{remote.path} from {remote.url}@{remote.ref}',
            assembly_description=f'assembly {self.name!r}',
        )

    @property
    def remote_parts(self) -> list:
        """Every ``RemotePart`` this assembly resolved, in insert order.

        The pins actually used to build, as opposed to the pins written
        in the file: an assembly that inserts the same remote twice
        reports it twice, and one whose pin never resolved is not here
        at all because the insert raised.
        """
        return [i.remote for i in self._instances if i.remote is not None]

    # ── Component patterns ────────────────────────────────────────────────────

    def pattern_linear(
        self,
        instance:    PartInstance,
        direction:   str                    = '+X',
        spacing=None,
        count:       int                    = 2,
        direction_2: Optional[str]          = None,
        spacing_2=None,
        count_2:     Optional[int]          = None,
        name:        Optional[str]          = None,
    ) -> ComponentPattern:
        """Linear pattern of a PartInstance.

        Instance 0 is ``instance`` and keeps the name it was inserted
        under. Instances 1..n-1 are built as new PartInstances named
        ``'<name>.instance_<i>'``, sharing the seed's Part, and placed
        by a world-space translation of ``i * spacing`` along
        ``direction`` (and ``j * spacing_2`` along ``direction_2``
        when the second axis is fully specified).

        The grid is ``linear_pattern_extent``'s — the same definition
        a feature pattern uses — so a partial second axis (a direction
        with no spacing, say) stays 1-D rather than naming copies that
        are not there.

        Returns the :class:`ComponentPattern`. Address a copy later
        with :meth:`pattern` / :meth:`ComponentPattern.instance`.
        """
        params = {
            'direction':    direction,
            'spacing_si':   (self._to_si_length(
                spacing, _method='Assembly.pattern_linear',
                _arg_name='spacing') if spacing else None),
            'count':        count,
            'direction_2':  direction_2,
            'spacing_2_si': (self._to_si_length(
                spacing_2, _method='Assembly.pattern_linear',
                _arg_name='spacing_2') if spacing_2 else None),
            'count_2':      count_2,
        }
        from kenforma.geometry._propagation import (
            linear_pattern_cell, linear_pattern_extent,
        )
        count_1, count_2_n = linear_pattern_extent(params)
        step_1 = float(params['spacing_si'] or 0.0)
        step_2 = float(params['spacing_2_si'] or 0.0)
        d1 = (_direction_vector(direction) if count_1 > 1
              else np.zeros(3))
        d2 = (_direction_vector(direction_2) if count_2_n > 1
              else np.zeros(3))

        def placement(index: int) -> np.ndarray:
            i, j = linear_pattern_cell(index, count_1)
            offset = np.eye(4, dtype=np.float64)
            offset[:3, 3] = i * step_1 * d1 + j * step_2 * d2
            return offset @ instance.transform

        return self._build_component_pattern(
            instance, name=name, kind='pattern_linear',
            params=params, prefix='Pat',
            indices=range(count_1 * count_2_n),
            placement=placement,
        )

    def pattern_circular(
        self,
        instance: PartInstance,
        axis=None,
        count: int = 4,
        angle=None,
        skip: Optional[list[int]] = None,
        name: Optional[str] = None,
    ) -> ComponentPattern:
        """Circular pattern of a PartInstance.

        ``angle`` defaults to a full revolution (360°), matching
        :meth:`kenforma.part.Part.pattern_circular`. The per-instance
        step is ``circular_pattern_step``'s, and ``skip`` is
        ``circular_pattern_skips``' — the same definitions a feature
        pattern uses, so a skipped index is not built and is not named.

        ``axis`` is a direction string (``'Z'``, ``'+X'``), a part
        :class:`~kenforma.part.ReferenceAxis`, or an :class:`AxisRef`.
        An AxisRef rotates about that axis in world coordinates. A
        part ``ReferenceAxis`` is transformed by this instance's
        placement (origin and direction) rather than stringified and
        spun about the assembly origin.
        """
        from kenforma.units import degree
        if angle is None:
            angle = 360 * degree
        axis_point = np.zeros(3)
        if isinstance(axis, AxisRef):
            axis_dir = np.asarray(axis.direction_world, dtype=float)
            axis_point = np.asarray(axis.point_world, dtype=float)
            axis_stored = (
                f"AxisRef({axis.name!r} on {axis.instance.name!r})"
            )
        elif axis is not None and hasattr(axis, 'direction') and hasattr(
                axis, 'origin'):
            placed = _part_axis_in_instance(instance, axis)
            axis_dir = placed[1]
            axis_point = placed[0]
            axis_stored = _user_axis_token(getattr(axis, 'name', None)
                                           or str(axis))
        else:
            found = _instance_user_axis(instance, axis)
            if found is not None:
                axis_dir = found[1]
                axis_point = found[0]
                axis_stored = _user_axis_token(found[2])
            else:
                axis_stored = str(axis) if axis is not None else 'Z'
                axis_dir = _direction_vector(axis_stored)

        params = {
            'axis':      axis_stored,
            'count':     count,
            'angle_rad': self._to_si_angle(
                angle, _method='Assembly.pattern_circular',
                _arg_name='angle'),
            'skip':      list(skip or []),
        }
        if isinstance(axis, AxisRef) or (
                axis is not None and hasattr(axis, 'direction')
                and hasattr(axis, 'origin')) or (
                isinstance(axis, str) and _instance_user_axis(
                    instance, axis) is not None):
            params['axis_point'] = [float(c) for c in axis_point]
            params['axis_dir'] = [float(c) for c in axis_dir]
        from kenforma.geometry._propagation import (
            circular_pattern_skips, circular_pattern_step,
        )
        step = circular_pattern_step(params)
        skipped = circular_pattern_skips(params)
        n = int(params['count'] or 1)
        indices = [i for i in range(n) if i not in skipped]

        def placement(index: int) -> np.ndarray:
            if index == 0 or abs(step) < 1e-12:
                return instance.transform.copy()
            rot = _rotation_about_axis(axis_dir, index * step, axis_point)
            return rot @ instance.transform

        return self._build_component_pattern(
            instance, name=name, kind='pattern_circular',
            params=params, prefix='CPat',
            indices=indices,
            placement=placement,
        )

    def pattern(self, name: str) -> ComponentPattern:
        """Address a component pattern by the name it was created under.

            assembly.pattern('Bolts').instance(2)

        Raises ``KeyError`` if no pattern has this name.
        """
        found = self._patterns.get(name)
        if found is None:
            raise KeyError(
                f"No component pattern named {name!r} on assembly "
                f"{self.name!r}."
            )
        return found

    def _build_component_pattern(
        self,
        seed: PartInstance,
        *,
        name: Optional[str],
        kind: str,
        params: dict,
        prefix: str,
        indices,
        placement,
    ) -> ComponentPattern:
        """Clone the seed at every index except 0; record the pattern.

        Shared by linear and circular so the two cannot disagree about
        how a copy is named, what it shares with the seed, or when a
        name collides.
        """
        if not any(inst is seed for inst in self._instances):
            raise ValueError(
                f"Assembly.{kind}: {seed.name!r} is not an instance of "
                f"assembly {self.name!r}."
            )
        pattern_name = name or self._auto_name(prefix)
        if pattern_name in self._patterns:
            raise ValueError(
                f"Pattern {pattern_name!r} already exists in assembly "
                f"{self.name!r}."
            )

        members: dict[int, PartInstance] = {0: seed}
        for index in indices:
            if index == 0:
                continue
            copy_name = f'{pattern_name}.instance_{index}'
            if any(i.name == copy_name for i in self._instances):
                raise ValueError(
                    f"Instance {copy_name!r} already exists in assembly "
                    f"{self.name!r}."
                )
            members[index] = self._clone_instance(
                seed, copy_name, placement(index),
            )

        pattern = ComponentPattern(
            name=pattern_name, kind=kind, seed=seed,
            members=members, params=params,
        )
        self._patterns[pattern_name] = pattern
        return pattern

    def _clone_instance(
        self,
        seed: PartInstance,
        name: str,
        transform: np.ndarray,
    ) -> PartInstance:
        """A new PartInstance sharing the seed's Part, at ``transform``.

        The file is not re-run. Four bolts on a plate are four
        placements of one Part, which is what ``insert`` four times
        would have built more slowly and what the renderer already
        walks on ``assembly.instances``.
        """
        self._refuse_reserved_config_name(name)
        inst = PartInstance(
            name=name,
            source_path=seed.source_path,
            part=seed.part,
            units=seed._units,
        )
        inst.remote = seed.remote
        inst._insert_parameters = getattr(seed, '_insert_parameters', None)
        inst._insert_context = getattr(seed, '_insert_context', None)
        # Bind before the alpha copy so a hidden seed bumps the clock.
        self._bind_visibility_clock(inst)
        inst._slot_index = len(self._instances)
        inst._assembly = self
        inst.transparency = seed.transparency
        inst.transform = np.asarray(transform, dtype=np.float64).copy()
        inst._initial_transform = inst.transform.copy()
        self._instances.append(inst)
        self._record_instance_factory(inst)
        return inst

    def _auto_name(self, prefix: str) -> str:
        n = self._name_counters.get(prefix, 0) + 1
        self._name_counters[prefix] = n
        return f'{prefix}{n}'

    def _resolve_part(
        self, path: Path, parameters=None, context=None,
    ) -> Optional['Part']:
        """Run a .kenforma file and return its Part object.

        Within one assembly load (or one ``KenformaRunner.run``), the
        same resolved path, source bytes, parameters, context, host
        identity chain, and runner settings execute once. Later
        inserts receive an ``independent_copy`` of that part and still
        record the run's warnings and errors against this insert.
        ``KENFORMA_INSERT_MEMO=0`` executes every insert, which is the
        previous behaviour.
        """
        from kenforma.assembly.insert_memo import (
            UNCACHEABLE, check_name_stability, freeze_context,
            freeze_parameters, memo_enabled, runner_fingerprint,
        )
        from kenforma.geometry.brep_cache import install
        from kenforma.geometry.hashing import GeometryHashError
        from kenforma.runner import KenformaRunner

        # So a later export or clash of these instances reuses solids.
        install()
        self._last_resolve_errors: tuple[str, ...] = ()

        parameters = _insert_parameters(parameters)
        runner = KenformaRunner()
        handles = _context_handles(self, context)
        host_uncacheable = False
        key = None
        if memo_enabled():
            frozen = freeze_parameters(parameters)
            frozen_ctx = freeze_context(context)
            digest = _source_sha256(path)
            host_chain = _host_identity_chain(self, context)
            if host_chain is UNCACHEABLE:
                host_uncacheable = True
            if (
                digest is not None
                and frozen is not UNCACHEABLE
                and frozen_ctx is not UNCACHEABLE
                and host_chain is not UNCACHEABLE
            ):
                key = (
                    str(path),
                    digest,
                    frozen,
                    runner_fingerprint(runner),
                    frozen_ctx,
                    host_chain,
                )
                cached = self._part_memo.get(key)
                if cached is None and not context and not host_uncacheable:
                    cross_key = _cross_subasm_cache_key(path, key)
                    if cross_key is not None:
                        cached = _CROSS_SUBASM_PART_MEMO.get(cross_key)
                        if cached is not None:
                            _CROSS_SUBASM_PART_MEMO.move_to_end(cross_key)
                            self._part_memo[key] = cached
                if cached is not None:
                    part = _copy_cached_part(cached[0])
                    if part is not _COPY_FAILED:
                        self._last_resolve_errors = tuple(cached[1] or ())
                        _record_part_diagnostics(
                            self, path, cached[1], cached[2],
                        )
                        return part

        try:
            result = runner.run(
                str(path), parameters=parameters, context=handles,
            )
        except (OSError, ImportError, AttributeError) as e:
            # OSError: filesystem access. ImportError: KenformaRunner module
            # missing (broken install). AttributeError: API drift between
            # the assembly and the runner. Anything else escaping here is
            # a kenforma bug that should propagate.
            err_msg = f"{path.name}: {e}"
            self._last_resolve_errors = (err_msg,)
            self._errors.append(err_msg)
            return None

        errors = (result.errors[0],) if result.errors else ()
        self._last_resolve_errors = tuple(errors)
        warnings = tuple(result.warnings or ())
        part = result.part
        name_frozen = freeze_parameters(parameters)
        name_digest = _source_sha256(path)
        if (
            part is not None
            and name_digest is not None
            and name_frozen is not UNCACHEABLE
        ):
            extra = check_name_stability(
                (str(path), name_digest, name_frozen), part,
            )
            if extra:
                warnings = warnings + (extra,)
        _record_part_diagnostics(self, path, errors, warnings)
        if host_uncacheable and part is not None:
            part._host_geometry_uncacheable = True
        elif part is not None and context:
            try:
                from kenforma.geometry.hashing import part_geometry_hash
                for _slot, (inst_name, _sid, _kind) in context.items():
                    host = _find_instance(self, inst_name)
                    if host is None or host.part is None:
                        continue
                    part_geometry_hash(host.part)
            except GeometryHashError:
                part._host_geometry_uncacheable = True
        if key is None:
            return part
        if part is None:
            self._part_memo[key] = (None, errors, warnings)
            return None
        try:
            # Prototype plus the object this insert receives. Returning
            # the runner Part left instance 1's NamedEdge endpoints a
            # ULP off a copy (drawing assembly view), so both sites
            # are independent_copy — each marked to share B-rep.
            prototype = part.independent_copy()
            returned = prototype.independent_copy()
        except Exception:
            # A part we cannot copy must not be shared. Re-running next
            # time is the safe behaviour; this insert keeps the object
            # the runner just built.
            return part
        self._part_memo[key] = (prototype, errors, warnings)
        if not context and not host_uncacheable and not errors:
            ck = _cross_subasm_cache_key(path, key)
            if ck is not None:
                _CROSS_SUBASM_PART_MEMO[ck] = (prototype, errors, warnings)
                _CROSS_SUBASM_PART_MEMO.move_to_end(ck)
                while len(_CROSS_SUBASM_PART_MEMO) > _CROSS_SUBASM_PART_MEMO_MAX:
                    _CROSS_SUBASM_PART_MEMO.popitem(last=False)
        return returned

    # ── Mate declarations ─────────────────────────────────────────────────────

    def _record_mate(self, mc: MateConstraint) -> MateConstraint:
        """Append a mate. Follower mates are refused at solve time."""
        mate_name = getattr(mc, 'name', '') or ''
        if mate_name:
            self._refuse_reserved_config_name(mate_name)
        self._mates.append(mc)
        self._record_mate_factory(mc)
        return mc

    def mate_fixed(self, instance,
                   name: str = '',
                   *,
                   at_origin: bool = False) -> MateConstraint:
        """Anchor a part or subassembly instance at its current pose (or origin when ``at_origin=True``)."""
        from kenforma.assembly.subassembly import SubassemblyInstance
        if at_origin:
            instance.fixed()
        elif isinstance(instance, SubassemblyInstance):
            saved = np.array(instance.transform, dtype=np.float64, copy=True)
            instance.fixed()
            instance.transform = saved
        # SubassemblyInstance.fixed already records FIXED. Reuse
        # that one mate so mate_fixed(sub) does not double-ground.
        # PartInstance.fixed only parks; repeated mate_fixed on a
        # part still appends (scale tests pad to 256 that way).
        if isinstance(instance, SubassemblyInstance):
            for mate in self._mates:
                if getattr(mate, 'kind', None) != MateType.FIXED:
                    continue
                entity = getattr(mate, 'entity_a', None)
                if getattr(entity, 'instance', None) is instance:
                    if name:
                        mate.name = name
                    return mate
        # Store instance name in the mate so the solver can identify it
        # entity_a is a lightweight holder — we use an AxisRef as a proxy
        axis_ref = instance.axis('Z')  # arbitrary — solver only needs instance name
        mc = MateConstraint(
            kind     = MateType.FIXED,
            entity_a = axis_ref,
            name     = name or instance.name,
        )
        return self._record_mate(mc)

    def mate_coincident(self, face_a: FaceRef, face_b: FaceRef,
                        name: str = '', *,
                        sense: object = None,
                        flip: bool = False) -> MateConstraint:
        """Two faces flush (coplanar, zero gap, parallel or anti-parallel normals).

        Pass ``sense='anti_aligned'`` (or ``'facing'`` / ``-1`` / ``flip=True``)
        to enforce opposing outward normals, or ``sense='aligned'`` (``+1``)
        for co-directed normals.
        """
        resolved = _resolve_mate_sense(sense, flip=flip, default=None)
        mc = MateConstraint(kind=MateType.COINCIDENT,
                            entity_a=face_a, entity_b=face_b,
                            name=name, sense=resolved)
        return self._record_mate(mc)

    def mate_aligned(self, axis_a: AxisRef, axis_b: AxisRef,
                     name: str = '', *,
                     sense: object = None,
                     flip: bool = False) -> MateConstraint:
        """Two axes parallel and co-directed (``da · db = +1`` by default).

        Pass ``flip=True`` or ``sense='anti_aligned'`` (``-1``) for
        antiparallel alignment, or ``sense='any'`` for unsigned parallelism.
        """
        resolved = _resolve_mate_sense(sense, flip=flip, default=1)
        mc = MateConstraint(kind=MateType.ALIGNED,
                            entity_a=axis_a, entity_b=axis_b,
                            name=name, sense=resolved)
        return self._record_mate(mc)

    def mate_concentric(self, axis_a: AxisRef, axis_b: AxisRef,
                        name: str = '', *,
                        sense: object = None,
                        flip: bool = False) -> MateConstraint:
        """
        Two cylindrical axes share the same line.

        Concentric = aligned (same direction) + coincident (same line origin).
        Pass ``sense='aligned'`` (``+1``) or ``sense='anti_aligned'`` /
        ``flip=True`` (``-1``) to lock axis direction sense and prevent
        180-degree flipped poses.
        """
        resolved = _resolve_mate_sense(sense, flip=flip, default=None)
        mc = MateConstraint(kind=MateType.CONCENTRIC,
                            entity_a=axis_a, entity_b=axis_b,
                            name=name, sense=resolved)
        return self._record_mate(mc)

    def mate_frame(self, frame_a: FrameRef, frame_b: FrameRef,
                   name: str = '') -> MateConstraint:
        """Mate two right-handed coordinate frames rigidly (fixes all 6 DOF)."""
        if not (isinstance(frame_a, FrameRef) and isinstance(frame_b, FrameRef)):
            raise TypeError(
                'mate_frame requires two FrameRef instances (from inst.frame(...)).'
            )
        mc = MateConstraint(kind=MateType.FRAME,
                            entity_a=frame_a, entity_b=frame_b, name=name)
        return self._record_mate(mc)

    def mate_parallel(self, face_a: FaceRef, face_b: FaceRef,
                      name: str = '') -> MateConstraint:
        """Two planes parallel, at whatever separation they end up with.

        Orientation only. Use :meth:`mate_coincident` to close the gap
        as well, or :meth:`mate_distance` to hold it at a value — this
        one deliberately leaves the separation free, which is what makes
        it useful for a cover that must stay flat to a housing while
        something else decides how far off it sits.

        Anti-parallel counts as parallel, because two plates facing each
        other are parallel in every sense a drawing means it. If you need
        them co-directed, that is :meth:`mate_aligned` on their axes.
        """
        mc = MateConstraint(kind=MateType.PARALLEL,
                            entity_a=face_a, entity_b=face_b, name=name)
        return self._record_mate(mc)

    def mate_perpendicular(self, face_a: FaceRef, face_b: FaceRef,
                           name: str = '') -> MateConstraint:
        """Two planes at 90°, at whatever separation they end up with.

        Orientation only — the same shape as :meth:`mate_parallel`,
        with residual ``|dot(na, nb)|``. That is zero when the face
        normals are perpendicular, and 1.0 when they are parallel or
        anti-parallel. Use :meth:`mate_angle` when the angle is not a
        right angle; this one is the 90° spelling that does not take
        an ``angle=`` argument.

        Separation stays free. Closing the gap is
        :meth:`mate_coincident` or :meth:`mate_distance`.
        """
        mc = MateConstraint(kind=MateType.PERPENDICULAR,
                            entity_a=face_a, entity_b=face_b, name=name)
        return self._record_mate(mc)

    def mate_tangent(self, face: FaceRef, axis: AxisRef, radius,
                     name: str = '') -> MateConstraint:
        """A plane tangent to a cylinder — a shaft resting in a vee, a
        roller on a track, a dowel against a face.

        ``face`` is the plane and ``axis`` the cylinder's centreline;
        ``radius`` is a pint Quantity, like every other dimension that
        crosses this API. The cylinder rests on the face's **+normal**
        side, which is ``mate_distance``'s sign convention for b
        relative to a, kept so there is one rule rather than two.

        Two conditions, not one: the axis parallel to the plane, and the
        axis ``radius`` off it. An axis that is not parallel makes an
        infinite cylinder cross the plane, where "tangent" means nothing
        — so the mate constrains both and reports both.
        """
        radius_si = self._to_si_length(
            radius, _method='Assembly.mate_tangent', _arg_name='radius')
        if radius_si <= 0.0:
            raise ValueError(
                f'Assembly.mate_tangent: radius must be positive, got '
                f'{radius_si} m. A zero radius is a line on the plane, '
                f'which is a coincidence rather than a tangency.')
        mc = MateConstraint(kind=MateType.TANGENT,
                            entity_a=face, entity_b=axis,
                            radius_si=radius_si, name=name)
        return self._record_mate(mc)

    def mate_hinge(self, face_a: FaceRef, face_b: FaceRef,
                   name: str = '', clearance=None) -> MateConstraint:
        """One-sided plane gap: ``face_b`` is on or behind ``face_a``.

        Residual ``max(0, sep − offset)`` with OFFSET's sign
        (``sep = dot(b − a, n_a)``). Two-arg is the flush nest
        (``offset = 0``): already-satisfied (``sep ≤ 0``) is
        inactive — no invented gap. A miss drives to the touching
        boundary (an apart start is pulled back to first contact;
        an already-inside start is left alone). An authored
        ``clearance`` Quantity is one nest inward distance
        (``offset = −clearance``); it is never invented. AIDL
        Assembly Inside consume uses this on the four planar
        faces (``±X`` / ``±Z``). Not a flush coincident.
        """
        offset_si = 0.0
        if clearance is not None:
            clearance_si = self._to_si_length(
                clearance, _method='Assembly.mate_hinge',
                _arg_name='clearance')
            offset_si = -clearance_si
        mc = MateConstraint(kind=MateType.HINGE,
                            entity_a=face_a, entity_b=face_b,
                            offset_si=offset_si, name=name)
        return self._record_mate(mc)

    def mate_midplane(self, face_a: FaceRef, face_b: FaceRef,
                      name: str = '') -> MateConstraint:
        """Midplanes of two instances coincide along one canonical axis.

        Residual ``dot(mid_b − mid_a, n₊)`` where ``mid`` is the
        AABB centre of each instance (the midpoint of that
        instance's AABB-centre ``+axis`` / ``−axis`` faces) and
        ``n₊`` is the plus-face normal. The solver evaluates that
        gap at the current rotation with no rotation gradient, so
        the mate is translational: another mate may rotate the
        part, MIDPLANE cannot tilt it.
        Both faces must name the same axis (``+X``/``-X``, ``+Y``/``-Y``,
        or ``+Z``/``-Z``).
        Different spans stay free — AIDL has no size argument, so the
        plus-face gap is not invented. AIDL Assembly Centered consume
        uses this on ``+X`` and ``+Z`` (planar combo). Not a flush
        coincident.
        """
        axis_a = _axis_from_canonical_face(face_a.name)
        axis_b = _axis_from_canonical_face(face_b.name)
        if axis_a is None or axis_b is None or axis_a != axis_b:
            raise ValueError(
                f'Assembly.mate_midplane: both faces must be the same '
                f'canonical axis (+X/-X, +Y/-Y, or +Z/-Z), got '
                f'{face_a.name!r} and {face_b.name!r}'
            )
        mc = MateConstraint(kind=MateType.MIDPLANE,
                            entity_a=face_a, entity_b=face_b, name=name)
        return self._record_mate(mc)

    def mate_width(self, face_a1: FaceRef, face_a2: FaceRef,
                   face_b1: FaceRef, face_b2: FaceRef,
                   name: str = '') -> MateConstraint:
        """Centre one face pair between another (SolidWorks Width mate).

        ``face_a1`` / ``face_a2`` are two parallel faces on one instance
        (for example the walls of a slot); ``face_b1`` / ``face_b2`` are
        two parallel faces on another instance (the sides of a tab).
        Residual ``dot(mid_b − mid_a, n_a1)`` where ``mid`` is the
        midpoint of a pair's two face points. Like MIDPLANE it is
        evaluated at the current rotation with no rotation gradient, so
        it centres along ``n_a1`` and does not tilt the part: add a
        PARALLEL or COINCIDENT mate to hold the orientation. The two
        widths may differ (a tab narrower than its slot stays centred
        with equal gaps); no size is stored.
        """
        faces = (face_a1, face_a2, face_b1, face_b2)
        if not all(isinstance(f, FaceRef) for f in faces):
            raise TypeError(WIDTH_NEEDS_FACES)
        if face_a2.instance is not face_a1.instance or \
                face_b2.instance is not face_b1.instance:
            raise ValueError(WIDTH_PAIR_SAME_INSTANCE)
        if face_a1.instance is face_b1.instance:
            raise ValueError(WIDTH_PAIRS_DIFFERENT_INSTANCES)
        for f1, f2 in ((face_a1, face_a2), (face_b1, face_b2)):
            n1 = np.asarray(f1.normal_local, dtype=float)
            n2 = np.asarray(f2.normal_local, dtype=float)
            if abs(abs(float(np.dot(n1, n2))) - 1.0) > _WIDTH_PARALLEL_TOL:
                raise ValueError(WIDTH_PAIR_NOT_PARALLEL.format(
                    a=f1.name, b=f2.name))
            gap = float(np.dot(
                np.asarray(f2.point_local, dtype=float)
                - np.asarray(f1.point_local, dtype=float), n1))
            if abs(gap) <= _WIDTH_ZERO_GAP_SI:
                raise ValueError(WIDTH_PAIR_ONE_PLANE.format(
                    a=f1.name, b=f2.name))
        mc = MateConstraint(kind=MateType.WIDTH,
                            entity_a=face_a1, entity_b=face_b1,
                            entity_a2=face_a2, entity_b2=face_b2,
                            name=name)
        return self._record_mate(mc)

    def mate_symmetric(self, face_a: FaceRef, face_b: FaceRef,
                       plane: FaceRef, name: str = '') -> MateConstraint:
        """Two faces symmetric about a plane on a third instance.

        Residual ``dot((p_a + p_b)/2 − p_plane, n_plane)`` at the
        current rotation, with no rotation gradient. The two face
        points end equidistant from the plane along its normal.
        Like WIDTH it does not tilt the part: add PARALLEL or
        ANGLE to hold the mirrored orientation. ``face_a`` and
        ``face_b`` must be on different instances; ``plane`` must
        be on a third.
        """
        faces = (face_a, face_b, plane)
        if not all(isinstance(f, FaceRef) for f in faces):
            raise TypeError(SYMMETRIC_NEEDS_FACES)
        if face_a.instance is face_b.instance:
            raise ValueError(SYMMETRIC_FACES_DIFFERENT_INSTANCES)
        if plane.instance is face_a.instance or \
                plane.instance is face_b.instance:
            raise ValueError(SYMMETRIC_PLANE_THIRD_INSTANCE)
        for face in faces:
            _require_finite_normal(face.normal_local, SYMMETRIC_DEGENERATE_NORMAL)
        # The residual dots the offset with the plane normal as stored,
        # so a raw FaceRef with a tiny normal would scale the residual
        # under the solver tolerance (false CONVERGED). Store a unit one.
        unit = _unit_normal(plane.normal_local, SYMMETRIC_DEGENERATE_NORMAL)
        if not np.allclose(unit, np.asarray(plane.normal_local, dtype=float),
                           rtol=0.0, atol=1e-12):
            plane = dataclasses.replace(plane, normal_local=unit)
        mc = MateConstraint(kind=MateType.SYMMETRIC,
                            entity_a=face_a, entity_b=face_b,
                            entity_plane=plane, name=name)
        return self._record_mate(mc)

    def mate_path(self, point: VertexRef, path: PathRef,
                  name: str = '', percent=None, distance=None,
                  *, pitch_control: str = 'free',
                  follower_axis=None) -> MateConstraint:
        """A point on one instance follows a line or curve path on another.

        Supports 2-point line segments as well as :class:`PathCurve`
        polylines, circular arcs, and smooth cubic splines. With
        ``pitch_control='follow_tangent'``, the point instance's
        ``follower_axis`` (default ``+X``) aligns with the path tangent.
        """
        if not (isinstance(point, VertexRef) and isinstance(path, PathRef)):
            raise TypeError(PATH_NEEDS_VERTEX_AND_PATH)
        if point.instance is path.instance:
            raise ValueError(PATH_DIFFERENT_INSTANCES)
        path_percent = None
        path_distance_si = None
        if percent is not None:
            path_percent = percent
        if distance is not None:
            path_distance_si = self._to_si_length(
                distance, _method='Assembly.mate_path',
                _arg_name='distance')
        f_axis = (
            None if follower_axis is None
            else np.asarray(follower_axis, dtype=np.float64).reshape(3)
        )
        mc = MateConstraint(
            kind=MateType.PATH, entity_a=point, entity_b=path,
            name=name, path_percent=path_percent,
            path_distance_si=path_distance_si,
            path_pitch_control=str(pitch_control),
            path_follower_axis=f_axis,
        )
        _path_validate(mc)
        return self._record_mate(mc)

    def hole_series(self, components, **kwargs):
        """Build and record a top-down aligned :class:`HoleSeries` across components."""
        hs = build_hole_series(components, **kwargs)
        series_list = getattr(self, '_hole_series', None)
        if series_list is None:
            series_list = []
            self._hole_series = series_list
        series_list.append(hs)
        return hs

    @property
    def hole_series_list(self) -> list:
        """All :class:`HoleSeries` recorded on this assembly."""
        return list(getattr(self, '_hole_series', ()))

    def mate_gear(self, axis_a: AxisRef, axis_b: AxisRef, teeth_a: int,
                  teeth_b: int, reverse: bool = False,
                  name: str = '') -> MateConstraint:
        """Two parts turn about their own axes in a tooth ratio.

        ``axis_b``'s part turns ``teeth_a / teeth_b`` times as far as
        ``axis_a``'s: ``Δθb = −s·(Na/Nb)·Δθa``, with ``s = +1`` for an external mesh (the gears turn in
        opposite senses) and ``s = −1`` when ``reverse`` (internal
        gear or belt: same sense). Turns are right-handed about each
        picked axis, in the assembly frame, from the pose at this
        call. It couples rotation only: add a concentric mate per
        gear to hold its axis. See ``kenforma.assembly.mechanical``.
        """
        from kenforma.assembly import mechanical as _mech
        return self._record_mate(_mech.build_gear(
            axis_a, axis_b, teeth_a, teeth_b, bool(reverse), name))

    def mate_screw(self, axis_a: AxisRef, axis_b: AxisRef, pitch,
                   reverse: bool = False, name: str = '') -> MateConstraint:
        """A nut on ``axis_b``'s part travels ``pitch`` per turn on a screw.

        Holds the two axes concentric (CONCENTRIC's rows) and couples
        the nut's turn relative to the screw with its travel along
        ``axis_a``: one right-handed turn moves it ``pitch`` along
        ``+axis_a`` (``reverse=True`` is a left-hand thread). The pose
        at this call is the zero. ``pitch`` is a length Quantity per
        turn.
        """
        from kenforma.assembly import mechanical as _mech
        pitch_si = self._to_si_length(
            pitch, _method='Assembly.mate_screw', _arg_name='pitch')
        return self._record_mate(_mech.build_screw(
            axis_a, axis_b, pitch_si, bool(reverse), name))

    def mate_limit_distance(self, face_a: FaceRef, face_b: FaceRef,
                            minimum, maximum,
                            name: str = '') -> MateConstraint:
        """Keep two faces' separation between ``minimum`` and ``maximum``.

        Separation is OFFSET's ``dot(b − a, n_a)``. Inside the range
        the mate is inactive (the part may move freely); outside, the
        row is ``sep − clip(sep, minimum, maximum)`` and a start that
        is out of range is pulled to the nearer touching limit.
        """
        from kenforma.assembly import mechanical as _mech
        lo = self._to_si_length(minimum, _method='Assembly.mate_limit_distance',
                                _arg_name='minimum')
        hi = self._to_si_length(maximum, _method='Assembly.mate_limit_distance',
                                _arg_name='maximum')
        return self._record_mate(_mech.build_limit_distance(
            face_a, face_b, lo, hi, name))

    def mate_limit_angle(self, face_a: 'FaceRef | AxisRef',
                         face_b: 'FaceRef | AxisRef', minimum, maximum,
                         name: str = '') -> MateConstraint:
        """Keep the angle between two faces / axes inside a range.

        The angle is unsigned, 0°–180°, between face normals or axis
        directions (the vectors ``mate_angle`` reads). Inside the
        range the mate is inactive; outside, the row is
        ``θ − clip(θ, minimum, maximum)``.
        """
        from kenforma.assembly import mechanical as _mech
        lo = self._to_si_angle(minimum, _method='Assembly.mate_limit_angle',
                               _arg_name='minimum')
        hi = self._to_si_angle(maximum, _method='Assembly.mate_limit_angle',
                               _arg_name='maximum')
        return self._record_mate(_mech.build_limit_angle(
            face_a, face_b, lo, hi, name))

    def mate_distance(self, face_a: FaceRef, face_b: FaceRef,
                      distance, name: str = '') -> MateConstraint:
        """
        Two faces held a signed distance apart.

        distance : pint Quantity
            Gap between the faces. Positive means the faces are separated in
            the direction of ``face_a``'s normal — i.e. ``face_b`` sits
            ``distance`` along ``+normal_a`` from ``face_a``. Negative means
            ``face_b`` is on the other side of ``face_a``'s plane.

            Residual: ``dot(b.point - a.point, a.normal) - distance``.

        Was called ``mate_offset`` until 2026-09; that spelling still works
        but warns. The mate kind on the constraint stays ``MateType.OFFSET``.
        """
        distance_si = self._to_si_length(
            distance, _method='Assembly.mate_distance', _arg_name='distance')
        return self._add_distance_mate(face_a, face_b, distance_si, name)

    def mate_offset(self, face_a: FaceRef, face_b: FaceRef,
                    offset, name: str = '') -> MateConstraint:
        """
        Deprecated alias for :meth:`mate_distance`.

        Kept for one release so existing ``.kenforma`` files keep building.
        """
        warnings.warn(
            "Assembly.mate_offset() is deprecated and will be removed in a "
            "future release; use Assembly.mate_distance(face_a, face_b, "
            "distance=...) instead. The sign convention is unchanged: a "
            "positive value separates the faces along face_a's normal.",
            DeprecationWarning,
            stacklevel=2,
        )
        offset_si = self._to_si_length(
            offset, _method='Assembly.mate_offset', _arg_name='offset')
        return self._add_distance_mate(face_a, face_b, offset_si, name)

    def _add_distance_mate(self, face_a: FaceRef, face_b: FaceRef,
                           distance_si: float, name: str) -> MateConstraint:
        """Shared body of mate_distance and its deprecated alias."""
        mc = MateConstraint(kind=MateType.OFFSET,
                            entity_a=face_a, entity_b=face_b,
                            offset_si=distance_si, name=name)
        return self._record_mate(mc)

    def mate_angle(self, face_a: 'FaceRef | AxisRef',
                   face_b: 'FaceRef | AxisRef',
                   angle, name: str = '') -> MateConstraint:
        """
        Two directed entities at a specified angle.

        ``face_a`` / ``face_b`` keep the names the public API has always
        used. Each side is a :class:`FaceRef` (the face normal) or an
        :class:`AxisRef` (an axis or edge direction). At 0° / 180° the
        residual is the three-vector ``dir_a − s·dir_b`` (s = ±1),
        linear in the misalignment and unique at the intended sense.
        Elsewhere it is the unsigned-angle cos-form:

            ``dot(dir_a, dir_b) − cos(angle)``

        Same zero set as ``arccos(dir_a·dir_b) − angle``. The cos-form
        is well-conditioned away from parallel; the 0/180 form is the
        one that is not quartic in the tilt.

        angle : pint.Quantity
            Angle between the two directions. Must be an angle
            Quantity (e.g. ``90 * degree``).
        """
        from kenforma.units import radian
        if (_angle_direction_local(face_a) is None
                or _angle_direction_local(face_b) is None):
            raise TypeError(
                "Assembly.mate_angle(...) takes two FaceRef or AxisRef "
                "entities (face normals or axis/edge directions), got "
                f"{type(face_a).__name__} and {type(face_b).__name__}."
            )
        if not isinstance(angle, pint.Quantity):
            raise TypeError(
                f"Assembly.mate_angle(angle=...) requires an angle "
                f"Quantity (e.g. 90 * degree), got {type(angle).__name__}."
            )
        try:
            angle_rad = float(angle.to(radian).magnitude)
        except pint.DimensionalityError:
            raise TypeError(
                "Assembly.mate_angle(angle=...) requires an angle "
                "Quantity (e.g. 90 * degree); got a Quantity with "
                "non-angle dimensionality."
            )

        mc = MateConstraint(kind=MateType.ANGLE,
                            entity_a=face_a, entity_b=face_b,
                            angle_rad=angle_rad, name=name)
        return self._record_mate(mc)

    # ── Diagnostics ───────────────────────────────────────────────────────────

    @property
    def instances(self) -> list[PartInstance]:
        return list(self._instances)

    @property
    def subassemblies(self) -> list:
        """Inserted child assemblies, in insert order."""
        return list(self._subassemblies)

    @property
    def mates(self) -> list[MateConstraint]:
        return list(self._mates)

    @property
    def n_instances(self) -> int:
        return len(self._instances)

    @property
    def n_mates(self) -> int:
        return len(self._mates)

    @property
    def errors(self) -> list[str]:
        return list(self._errors)

    @property
    def warnings(self) -> list[str]:
        return list(self._warnings)

    @property
    def classification(self) -> str:
        """
        This assembly's export-control classification, as a short string:
        ``'UNCONTROLLED'``, ``'ITAR'`` or ``'CLASSIFIED'``.

        These are the *names* of the
        :class:`kenforma.runner.Classification` members, so
        ``Classification[assembly.classification]`` round-trips. The
        string form is what this property has always returned and what
        the UI interpolates into its status line; :attr:`classification_level`
        is the typed form.

        This used to be a filename heuristic — it returned ITAR if any
        inserted file's *name* contained "itar", and never read the
        ``# Classification:`` header the runner parses. So an assembly of
        genuinely controlled parts was reported UNCONTROLLED unless
        somebody had named the files helpfully, and an uncontrolled part
        in a file called ``itar_bracket.kenforma`` was reported ITAR.
        """
        return self.classification_level.name

    @property
    def classification_level(self):
        """The same answer as :attr:`classification`, typed.

        Returns a :class:`kenforma.runner.Classification`: the most
        restrictive of this assembly file's own header and the headers of
        every part it inserts. An assembly is as controlled as the most
        controlled thing in it.

        Parts inside inserted subassemblies count at every depth,
        suppressed ones included (as suppressed direct parts are).
        A nested subassembly file's own header counts too, at every
        depth, suppressed ones included.

        Each inserted part's classification comes from the Part the
        runner built, which carries its file's header. Where that part
        failed to build — a missing or broken file, already reported in
        :attr:`errors` — the header is read from the source file
        directly, since detection never needs the file to run.
        """
        from kenforma.assembly.subassembly import (
            iter_subassemblies, iter_world_leaves,
        )
        from kenforma.runner import (
            Classification, most_restrictive, read_classification_header,
        )

        leaves = list(iter_world_leaves(self, include_suppressed=True))
        levels = [self._file_classification]
        # A subassembly file's own header counts too, at every depth.
        nested_headers = [
            getattr(getattr(sub, 'assembly', None), '_file_classification', None)
            for sub in iter_subassemblies(self)
        ]
        levels.extend(nested_headers)
        for inst in leaves:
            part = inst.part
            level = getattr(part, 'classification', None) if part else None
            if level is None:
                # No Part (it failed to build) or an object without the
                # attribute: fall back to the file's own header.
                level = read_classification_header(inst.source_path)
            levels.append(level)

        if (not leaves and self._file_classification is None
                and all(level is None for level in nested_headers)):
            return Classification.UNCONTROLLED
        return most_restrictive(*levels)

    def clashes(self, *, thin: bool = True, multithread: bool = True) -> list:
        """Interfering instance pairs.

        Volume overlap only: a point strictly inside both solids. Face-
        to-face contact is not a clash. Instances with no ``Part`` are
        skipped. See :func:`kenforma.assembly.clash.clash`.

        A pair whose boundary distance is missing raises
        ``NoBoundaryDistance`` from :func:`kenforma.assembly.clash.find_clashes`.

        ``thin=False`` skips the face-crossing probe. ``report_clashes``
        leaves the probe on unless the caller passes ``thin=False``.
        A direct check leaves the probe on. The pool worker calls
        ``clash_placed_solids`` with the probe on, not this method.

        ``multithread`` is passed to :func:`find_clashes` (default
        True). In-process extrema may then use ``SetMultiThread``.
        ``clash_placed_solids`` itself defaults that keyword off.
        """
        from kenforma.assembly.clash import find_clashes
        return find_clashes(self, thin=thin, multithread=multithread)

    def clearances(self, *, min_clearance,
                   ignore_mated: bool = True) -> list:
        """Pairs closer than ``min_clearance`` (a length, e.g. ``10 * mm``).

        Each item is a
        :class:`~kenforma.assembly.clearances.ClearanceViolation`:
        sorted instance names, the boundary distance in mm, and one
        closest point pair. Contact and interference sit at 0 and
        are listed; :meth:`clashes` tells them apart. A part buried
        in another part's material is listed at 0 even when
        BRepExtrema reports a shell gap.
        ``ignore_mated=True`` skips pairs that share a live mate,
        including a pair that really overlaps; that interference is
        reported only by :meth:`clashes`.
        Only the first evaluated solid of a multi-body part is
        checked, the same as :meth:`clashes`.
        Needs pythonocc-core. See :mod:`kenforma.assembly.clearances`.
        """
        from kenforma.assembly.clearances import find_clearances
        return find_clearances(self, min_clearance=min_clearance,
                               ignore_mated=ignore_mated)

    def mate_residuals(self) -> dict[str, float]:
        """
        Return the residual (constraint violation) for each named mate.
        Values close to 0 mean the constraint is satisfied.
        Used for debugging placement in Round 1.
        """
        return {
            (m.name or f'mate_{i}'): m.residual()
            for i, m in enumerate(self._mates)
        }

    def summary(self) -> str:
        lines = [
            f"Assembly '{self.name}'",
            f"  Configurations: {', '.join(self.configurations)} "
            f"(active {self.active_configuration})",
            f"  Instances:  {self.n_instances}",
        ]
        for inst in self._instances:
            t = inst.transform[:3, 3]
            lines.append(
                f"    {inst.name:20s}  ← {_instance_origin(inst)}"
                f"  t=[{t[0]:.4g},{t[1]:.4g},{t[2]:.4g}]m"
            )
        lines.append(f"  Mates:      {self.n_mates}")
        for m in self._mates:
            r = m.residual()
            lines.append(
                f"    {(m.name or '?'):20s}  {m.kind.name:<12s}"
                f"  residual={r:.3e}"
            )
        if self._errors:
            lines.append(f"  Errors ({len(self._errors)}):")
            for e in self._errors:
                lines.append(f"    {e}")
        if self._warnings:
            lines.append(f"  Warnings ({len(self._warnings)}):")
            for w in self._warnings:
                lines.append(f"    {w}")
        return '\n'.join(lines)

    # ── Explode views (display overlay; mates stay solved) ───────────────────

    def explode_view(self, name: str, steps=None) -> 'ExplodeView':
        """Create or return a named explode view.

        Each step moves a set of instances along a direction, or
        radially, by a length. The view is authored state. Call
        :meth:`apply_explode` to show it.
        """
        from kenforma.assembly.explode import explode_view as _explode_view
        return _explode_view(self, name, steps=steps)

    def motion_study(self, name, duration, keys) -> 'MotionStudy':
        """Record a runtime-only motion study.

        ``keys`` are :class:`~kenforma.assembly.motion.MotionKey`
        frames on a driving distance or angle mate, or on an explode
        view. The study is not written to :meth:`to_dict`.
        """
        from kenforma.assembly.motion import motion_study as _motion_study
        return _motion_study(self, name, duration, keys)

    def apply_explode(self, name: str) -> None:
        """Show ``name``. Solved ``transform`` values are not written."""
        from kenforma.assembly.explode import apply_explode as _apply
        _apply(self, name)

    def clear_explode(self) -> None:
        """Hide the active explode view. Solved poses are unchanged."""
        from kenforma.assembly.explode import clear_explode as _clear
        _clear(self)

    def collapse_explode(self) -> None:
        """Alias of :meth:`clear_explode`."""
        self.clear_explode()

    def auto_explode(
        self,
        name: str = 'auto',
        *,
        mode: str = 'radial',
        distance,
        axis=None,
    ) -> 'ExplodeView':
        """Radial from the geometric-centre centroid, or radial about a mate axis."""
        from kenforma.assembly.explode import auto_explode as _auto
        return _auto(self, name, mode=mode, distance=distance, axis=axis)

    def load_explode_state(self, payload) -> None:
        """Restore authored views and the active name from :meth:`to_dict`."""
        from kenforma.assembly.explode import load_explode_state as _load
        _load(self, payload)

    @property
    def explode_views(self) -> list:
        return list(self._explode_views.values())

    @property
    def active_explode(self) -> Optional[str]:
        return self._active_explode

    def rebuild_external_references(self) -> None:
        rebuild_external_references(self)

    def to_dict(self) -> dict:
        from kenforma.assembly.explode import explode_state
        from kenforma.assembly.external import (
            _instance_key,
            dump_assembly_external_references,
            dump_assembly_min_reader,
        )
        payload = {
            'name':       self.name,
            'configurations': list(self.configurations),
            'active_configuration': self.active_configuration,
            'n_instances': self.n_instances,
            'n_mates':    self.n_mates,
            'instances':  [
                {
                    'name':        i.name,
                    'source':      str(i.source_path),
                    'transform':   i.transform.tolist(),
                    'instance_id': _instance_key(i),
                }
                for i in self._instances
            ],
            'mates': [],
        }
        payload.update(explode_state(self))
        from kenforma.assembly.subassembly import (
            mates_to_dict, subassemblies_to_dict,
        )
        payload['mates'] = mates_to_dict(self)
        payload['subassemblies'] = subassemblies_to_dict(self)
        refs = dump_assembly_external_references(self)
        if refs:
            payload['external_references'] = refs
        needed = dump_assembly_min_reader(self)
        if needed is not None:
            payload['min_reader'] = needed
        return payload

    @classmethod
    def from_dict(cls, payload, *, units=None, base_path=None) -> 'Assembly':
        """Rebuild from :meth:`to_dict`.

        A missing ``subassemblies`` key is an old file and loads as
        no nested inserts (rigid default). An omitted ``flexible``
        on a row is rigid. An unknown mate kind, a missing first or
        second part, or a missing face normal or point raises
        :class:`SubassemblyLoadError`.
        """
        from kenforma.assembly.subassembly import assembly_from_dict
        return assembly_from_dict(
            cls, payload, units=units, base_path=base_path,
        )

    def _snapshot_configurations(self) -> dict:
        snap = super()._snapshot_configurations()
        from kenforma.assembly.subassembly import snapshot_subassemblies
        snap.update(snapshot_subassemblies(self))
        return snap

    def _restore_configurations(self, snapshot) -> None:
        super()._restore_configurations(snapshot)
        from kenforma.assembly.subassembly import restore_subassemblies
        restore_subassemblies(self, snapshot)

    def solve(
        self,
        tol:     float = 1e-8,
        max_iter: int  = 500,
        verbose: bool  = False,
        backend: str   = 'auto',
    ) -> 'MateSolveResult':
        """
        Solve all mate constraints by optimizing free instance transforms.

        Drives each non-fixed PartInstance transform until all MateConstraint
        residuals are below tolerance. Modifies instance transforms in place.

        Parameters
        ----------
        tol : float
            Convergence tolerance on RMS residual.
        max_iter : int
            Maximum optimizer iterations.
        verbose : bool
            Print iteration progress.
        backend : str
            Which inner minimisation to use: ``'auto'`` (the default;
            dense L-BFGS-B below the large-assembly threshold, sparse
            Jacobian / LM at or above it when every mate kind is one
            the sparse path implements), ``'dense'`` (L-BFGS-B at
            every size, no silent reroute), ``'numpy'`` (the same
            loop with an analytic NumPy gradient and no JAX),
            ``'sparse'`` (Levenberg-Marquardt over an analytic sparse
            Jacobian) or ``'osqp'`` (the same Jacobian, trust-region
            step by OSQP, needs the optional ``osqp`` package; stays
            opt-in). An unknown name is a ValueError from
            :func:`~kenforma.assembly.solver.solve_assembly`, which
            owns the list.

            Only the minimisation changes. Fixed-instance detection, the
            warm / cold / nudged start sequence, the convergence
            threshold, the per-mate residuals and the returned
            :class:`MateSolveResult` are shared, so two backends cannot
            disagree about what a solve means — see
            ``docs/phase-g1-sparse-mate-solver-design.md``. On an
            under-constrained model the contract is residual and
            ``converged`` parity; poses may differ along free DOF.

        Returns
        -------
        MateSolveResult
            Solve diagnostics. Check result.converged.

        Example::

            assembly = Assembly(...)
            bracket  = assembly.insert('bracket.kenforma')
            plate    = assembly.insert('mount_plate.kenforma')
            bracket.fixed()
            plate.translate(0.1, 0.0, 0.0)  # deliberately wrong
            assembly.mate_coincident(bracket.face('+Z'), plate.face('-Z'))

            result = assembly.solve()
            print(result.summary())
            # plate.transform is now updated to satisfy the coincident mate
        """
        from kenforma.assembly.solver import solve_assembly
        # Remember the choice. A .kenforma file that solves itself has
        # picked a backend deliberately, and the runner re-solves every
        # assembly after executing the file — without this the runner's
        # default silently replaced that choice, which on a 13-instance
        # model is the difference between 9 ms and 11 s. See
        # KenformaRunner._run_assembly_solve.
        self._preferred_backend = backend
        try:
            if backend == 'sparse_se3':
                result = self._solve_via_sparse_se3(tol=tol, max_iter=max_iter)
            else:
                result = solve_assembly(self, tol=tol, max_iter=max_iter,
                                        verbose=verbose, backend=backend)
            self._last_solve = result
            self._last_solve_error = False
            self._solve_generation = int(self._solve_generation) + 1
            self._explode_offset_cache = None
            from kenforma.assembly.explode import _bump_explode_clock
            _bump_explode_clock(self)
        except BaseException as primary:
            _follow_after_solve(self, primary)
            raise
        _follow_after_solve(self, None)
        return result

    def _build_sparse_se3_problem(self):
        """Translate active instances and supported mates into SE(3) solver inputs.

        Supports top-level ``PartInstance``s as well as rigid and flexible
        ``SubassemblyInstance``s via :func:`collect_solve_graph`.
        Returns ``(instances, initial_poses, se3_mates)`` or ``None`` if any
        active mate uses a kind not supported by ``sparse_se3_solver`` (storing
        exact diagnostic reasons in ``self._last_sparse_se3_unsupported``).
        """
        from kenforma.assembly.sparse_se3_solver import MateConstraintSE3, SE3Pose
        from kenforma.assembly.subassembly import collect_solve_graph

        self._last_sparse_se3_unsupported = []
        raw_insts, active_mates, _sub_conflicts = collect_solve_graph(self)
        active_insts = [
            inst for inst in raw_insts
            if not bool(getattr(inst, 'suppressed', False))
        ]
        inst_index = {id(inst): idx for idx, inst in enumerate(active_insts)}
        poses: list[SE3Pose] = []
        se3_mates: list[MateConstraintSE3] = []

        for idx, inst in enumerate(active_insts):
            t_mat = np.asarray(inst.transform, dtype=np.float64)
            rot = t_mat[:3, :3].copy()
            trans = t_mat[:3, 3].copy()
            poses.append(SE3Pose(rotation=rot, translation=trans))
            if bool(getattr(inst, 'is_fixed', False)):
                se3_mates.append(
                    MateConstraintSE3(
                        kind='ground',
                        body1=idx,
                        p1=(float(trans[0]), float(trans[1]), float(trans[2])),
                        target_rotation=rot.copy(),
                        weight=10.0,
                    )
                )

        def _entity_pt_axis(ent):
            pt = getattr(ent, 'point_local', None)
            p_tup = (
                (float(pt[0]), float(pt[1]), float(pt[2]))
                if pt is not None
                else (0.0, 0.0, 0.0)
            )
            ax = getattr(ent, 'normal_local', getattr(ent, 'direction_local', None))
            a_tup = (
                (float(ax[0]), float(ax[1]), float(ax[2]))
                if ax is not None
                else (0.0, 0.0, 1.0)
            )
            return p_tup, a_tup

        unsupported: list[str] = []
        for mate in active_mates:
            if bool(getattr(mate, 'suppressed', False)):
                continue
            kind = getattr(mate, 'kind', None)
            kind_label = getattr(kind, 'name', str(kind))
            if kind == MateType.FIXED:
                ent_a = getattr(mate, 'entity_a', None)
                inst_a = getattr(ent_a, 'instance', ent_a)
                if id(inst_a) in inst_index:
                    b1 = inst_index[id(inst_a)]
                    tr = poses[b1].translation
                    se3_mates.append(
                        MateConstraintSE3(
                            kind='ground',
                            body1=b1,
                            p1=(float(tr[0]), float(tr[1]), float(tr[2])),
                            target_rotation=poses[b1].rotation.copy(),
                            weight=10.0,
                        )
                    )
                continue

            ent_a = getattr(mate, 'entity_a', None)
            ent_b = getattr(mate, 'entity_b', None)
            inst_a = getattr(ent_a, 'instance', None)
            inst_b = getattr(ent_b, 'instance', None)
            if id(inst_a) not in inst_index or id(inst_b) not in inst_index:
                unsupported.append(f'{kind_label}(unresolved_instance)')
                continue
            b1 = inst_index[id(inst_a)]
            b2 = inst_index[id(inst_b)]
            p1, a1 = _entity_pt_axis(ent_a)
            p2, a2 = _entity_pt_axis(ent_b)

            if kind == MateType.COINCIDENT:
                if isinstance(ent_a, FaceRef) and isinstance(ent_b, FaceRef):
                    se3_mates.append(
                        MateConstraintSE3(
                            kind='plane_distance', body1=b1, body2=b2,
                            p1=p1, p2=p2, axis1=a1, value=0.0,
                        )
                    )
                else:
                    se3_mates.append(
                        MateConstraintSE3(kind='coincident_point', body1=b1, body2=b2, p1=p1, p2=p2)
                    )
                se3_mates.append(
                    MateConstraintSE3(kind='parallel_axis', body1=b1, body2=b2, axis1=a1, axis2=a2)
                )
            elif kind == MateType.CONCENTRIC:
                se3_mates.append(
                    MateConstraintSE3(kind='coaxial', body1=b1, body2=b2, p1=p1, p2=p2, axis1=a1)
                )
                se3_mates.append(
                    MateConstraintSE3(kind='parallel_axis', body1=b1, body2=b2, axis1=a1, axis2=a2)
                )
            elif kind == MateType.ALIGNED:
                se3_mates.append(
                    MateConstraintSE3(kind='parallel_axis', body1=b1, body2=b2, axis1=a1, axis2=a2)
                )
            elif kind == MateType.PARALLEL:
                se3_mates.append(
                    MateConstraintSE3(kind='parallel_axis', body1=b1, body2=b2, axis1=a1, axis2=a2)
                )
            elif kind == MateType.OFFSET:
                se3_mates.append(
                    MateConstraintSE3(
                        kind='plane_distance',
                        body1=b1,
                        body2=b2,
                        p1=p1,
                        p2=p2,
                        axis1=a1,
                        value=float(getattr(mate, 'offset_si', 0.0)),
                    )
                )
            elif kind == MateType.PERPENDICULAR:
                se3_mates.append(
                    MateConstraintSE3(
                        kind='angle',
                        body1=b1,
                        body2=b2,
                        axis1=a1,
                        axis2=a2,
                        value=math.pi * 0.5,
                    )
                )
            elif kind == MateType.ANGLE:
                se3_mates.append(
                    MateConstraintSE3(
                        kind='angle',
                        body1=b1,
                        body2=b2,
                        axis1=a1,
                        axis2=a2,
                        value=float(getattr(mate, 'angle_rad', 0.0)),
                    )
                )
            elif kind == MateType.LIMIT_ANGLE:
                mech = getattr(mate, 'mech', None)
                lo_rad = float(getattr(mech, 'lo', 0.0)) if mech is not None else 0.0
                hi_rad = float(getattr(mech, 'hi', math.pi)) if mech is not None else math.pi
                se3_mates.append(
                    MateConstraintSE3(
                        kind='limit_angle',
                        body1=b1,
                        body2=b2,
                        axis1=a1,
                        axis2=a2,
                        min_limit=lo_rad,
                        max_limit=hi_rad,
                    )
                )
            elif kind == MateType.LIMIT_DISTANCE:
                mech = getattr(mate, 'mech', None)
                lo_m = float(getattr(mech, 'lo', 0.0)) if mech is not None else 0.0
                hi_m = float(getattr(mech, 'hi', 1e9)) if mech is not None else 1e9
                se3_mates.append(
                    MateConstraintSE3(
                        kind='axis_limit',
                        body1=b1,
                        body2=b2,
                        p1=p1,
                        p2=p2,
                        axis1=a1,
                        min_limit=lo_m,
                        max_limit=hi_m,
                    )
                )
            elif kind == MateType.GEAR:
                mech = getattr(mate, 'mech', None)
                if mech is not None and getattr(mech, 'teeth_a', 0) > 0 and getattr(mech, 'teeth_b', 0) > 0:
                    ratio = float(mech.teeth_b) / float(mech.teeth_a)
                    sign = float(getattr(mech, 'sign', 1.0))
                    gear_val = -sign * ratio
                else:
                    ratio = float(getattr(mech, 'ratio', 1.0)) if mech is not None else 1.0
                    rev = -1.0 if bool(getattr(mech, 'reverse', False)) else 1.0
                    gear_val = ratio * rev
                se3_mates.append(
                    MateConstraintSE3(
                        kind='gear',
                        body1=b1,
                        body2=b2,
                        axis1=a1,
                        axis2=a2,
                        value=gear_val,
                    )
                )
            elif kind == MateType.SCREW:
                mech = getattr(mate, 'mech', None)
                pitch_si = float(getattr(mech, 'pitch_si', 0.0)) if mech is not None else 0.0
                sign = float(getattr(mech, 'sign', 1.0)) if mech is not None else 1.0
                s0 = float(getattr(mech, 's0', 0.0)) if mech is not None else 0.0
                _, ref1 = _entity_pt_axis(getattr(mate, 'entity_a2', None))
                _, ref2 = _entity_pt_axis(getattr(mate, 'entity_b2', None))
                se3_mates.append(
                    MateConstraintSE3(kind='coaxial', body1=b1, body2=b2, p1=p1, p2=p2, axis1=a1)
                )
                se3_mates.append(
                    MateConstraintSE3(kind='parallel_axis', body1=b1, body2=b2, axis1=a1, axis2=a2)
                )
                se3_mates.append(
                    MateConstraintSE3(
                        kind='screw',
                        body1=b1,
                        body2=b2,
                        p1=p1,
                        p2=p2,
                        axis1=a1,
                        axis2=a2,
                        value=sign * pitch_si / (2.0 * math.pi),
                        ref_axis1=ref1,
                        ref_axis2=ref2,
                        offset=s0,
                    )
                )
            else:
                unsupported.append(kind_label)

        if unsupported:
            self._last_sparse_se3_unsupported = sorted(set(unsupported))
            return None

        has_ground = any(m.kind == 'ground' for m in se3_mates)
        if not has_ground and active_insts:
            tr0 = poses[0].translation
            se3_mates.append(
                MateConstraintSE3(
                    kind='ground',
                    body1=0,
                    p1=(float(tr0[0]), float(tr0[1]), float(tr0[2])),
                    weight=10.0,
                )
            )
        return active_insts, poses, se3_mates

    def _solve_via_sparse_se3(
        self,
        *,
        tol: float = 1e-8,
        max_iter: int = 80,
    ) -> 'MateSolveResult':
        """Solve assembly mates using ``kenforma.assembly.sparse_se3_solver``."""
        import time as _time
        from kenforma.assembly.solver import MateSolveResult
        from kenforma.assembly.sparse_se3_solver import solve_sparse_se3_mates
        from kenforma.assembly.subassembly import apply_rigid_child_poses

        t0 = _time.perf_counter()
        built = self._build_sparse_se3_problem()
        if built is None:
            reasons = getattr(self, '_last_sparse_se3_unsupported', None) or []
            detail = f": {', '.join(reasons)}" if reasons else ""
            raise ValueError(
                f"Assembly contains mates not supported by the 'sparse_se3' backend{detail}"
            )
        active_insts, init_poses, se3_mates = built
        grounded_indices = {m.body1 for m in se3_mates if m.kind == 'ground'}
        n_free = sum(
            1 for idx, inst in enumerate(active_insts)
            if not bool(getattr(inst, 'is_fixed', False)) and idx not in grounded_indices
        )
        if not active_insts or not se3_mates:
            return MateSolveResult(
                converged=True,
                residual=0.0,
                n_iter=0,
                solve_time_ms=0.0,
                n_free_instances=n_free,
                n_constraints=len(se3_mates),
                gradient_backend='sparse-se3',
            )

        se3_res = solve_sparse_se3_mates(
            init_poses,
            se3_mates,
            max_iterations=max(1, int(max_iter)),
            tol=float(tol),
        )
        for idx, (inst, pose) in enumerate(zip(active_insts, se3_res.poses)):
            if not bool(getattr(inst, 'is_fixed', False)) and idx not in grounded_indices:
                mat = np.eye(4, dtype=np.float64)
                mat[:3, :3] = pose.rotation
                mat[:3, 3] = pose.translation
                inst.transform = mat
        apply_rigid_child_poses(self)

        elapsed_ms = (_time.perf_counter() - t0) * 1000.0
        return MateSolveResult(
            converged=bool(se3_res.converged),
            residual=float(se3_res.residual_norm),
            n_iter=int(se3_res.iterations),
            solve_time_ms=elapsed_ms,
            n_free_instances=n_free,
            n_constraints=int(se3_res.num_equations),
            gradient_backend='sparse-se3',
            message=f"sparse-se3 (scipy={se3_res.used_scipy}, max_err={se3_res.max_error:.2e})",
        )

    def solve_mates(
        self,
        *,
        tol: float = 1e-8,
        max_iter: int = 500,
        verbose: bool = False,
        backend: str = 'auto',
        sparse_se3_threshold: int = 20,
    ) -> 'MateSolveResult':
        """Solve assembly mates, auto-routing large mate graphs to ``sparse_se3_solver``.

        When ``backend == 'sparse_se3'`` or when ``backend == 'auto'`` and the
        assembly has at least ``sparse_se3_threshold`` active mates supported by
        :func:`kenforma.assembly.sparse_se3_solver.solve_sparse_se3_mates`, runs
        the block-sparse Lie-algebra SE(3) solver. Otherwise delegates to
        :meth:`solve`.
        """
        if backend == 'sparse_se3':
            return self.solve(tol=tol, max_iter=max_iter, verbose=verbose, backend='sparse_se3')

        active_mates = [m for m in self._mates if not bool(getattr(m, 'suppressed', False))]
        if backend == 'auto' and len(active_mates) >= int(sparse_se3_threshold):
            if self._build_sparse_se3_problem() is not None:
                res = self.solve(
                    tol=tol,
                    max_iter=min(max_iter, 80),
                    verbose=verbose,
                    backend='sparse_se3',
                )
                if res.converged:
                    return res
        return self.solve(tol=tol, max_iter=max_iter, verbose=verbose, backend=backend)

    def export_glb(
        self,
        path: str | Path,
        *,
        linear_deflection_mm: float = 0.25,
        use_occ: bool = True,
    ):
        """Export this assembly (including nested subassemblies) to instanced GLB 2.0."""
        from kenforma.assembly._instanced_export import export_assembly_glb_instanced

        return export_assembly_glb_instanced(
            self,
            path,
            linear_deflection_mm=linear_deflection_mm,
            use_occ=use_occ,
        )

    def export_step(self, path: str | Path):
        """Export this assembly to STEP with deduplicated ``PartEvalCache`` evaluation."""
        from kenforma.assembly._instanced_export import export_assembly_step_dedup

        dest, _n_inst, _n_unique = export_assembly_step_dedup(self, path)
        return dest

    def __setstate__(self, state) -> None:
        self.__dict__.update(state)
        self.__dict__.setdefault('_external_references', [])
        migrate = getattr(self, '_migrate_configurations', None)
        if callable(migrate):
            migrate()
        rebind = getattr(self, '_rebind_configuration_watches', None)
        if callable(rebind):
            rebind()
        from kenforma.assembly.subassembly import rebind_subassemblies
        rebind_subassemblies(self)

    def __repr__(self) -> str:
        return (
            f"Assembly('{self.name}', "
            f"instances={self.n_instances}, "
            f"mates={self.n_mates})"
        )

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _to_si_length(self, val, *, _method: str = '?', _arg_name: str = '?') -> float:
        if not isinstance(val, pint.Quantity):
            raise TypeError(
                f"{_method}({_arg_name}=...) requires a length Quantity "
                f"(e.g. 1.0 * inch), got {type(val).__name__}."
            )
        from kenforma.units import meter
        return float(val.to(meter).magnitude)

    def _to_si_angle(self, val, *, _method: str = '?', _arg_name: str = '?') -> float:
        if not isinstance(val, pint.Quantity):
            raise TypeError(
                f"{_method}({_arg_name}=...) requires an angle Quantity "
                f"(e.g. 360 * degree), got {type(val).__name__}."
            )
        from kenforma.units import radian
        try:
            return float(val.to(radian).magnitude)
        except pint.DimensionalityError:
            raise TypeError(
                f"{_method}({_arg_name}=...) requires an angle Quantity "
                f"(e.g. 360 * degree); got a Quantity with non-angle "
                f"dimensionality."
            )


from kenforma.assembly.clash import (  # noqa: E402
    Clash,
    ClashUnavailableError,
    clash,
)
from kenforma.assembly.explode import (  # noqa: E402
    ExplodeError,
    ExplodeStep,
    ExplodeView,
    apply_explode_translation,
    explode_state_hash,
    instance_display_bbox,
    instance_display_transform,
    instance_export_transform,
    instance_solved_transform,
)
from kenforma.assembly.motion import (  # noqa: E402
    MotionKey,
    MotionStudy,
)
from kenforma.assembly.path_and_holes import (  # noqa: E402
    ComponentHoleEntry,
    HoleSeries,
    HoleStageSpec,
    PathCurve,
    build_hole_series,
)
from kenforma.assembly.configuration import (  # noqa: E402
    AssemblyConfiguration,
    StaleAssemblyOverride,
)
from kenforma.assembly.subassembly import (  # noqa: E402
    SUBASSEMBLY_RIGID,
    SubassemblyInstance,
    SubassemblyLoadError,
    SubassemblyRigidConflict,
)
from kenforma.assembly.in_context import (  # noqa: E402
    BoxEnvelope,
    CylinderEnvelope,
    EnvelopeComponentStatus,
    EnvelopeQueryResult,
    InContextGraph,
    InContextReference,
    ResolvedInContextGeometry,
    query_envelope,
    update_in_context_graphs,
)
from kenforma.assembly.motion_kinematics import (  # noqa: E402
    KinematicCoupling,
    MotionCollisionEvent,
    MotionStudyEngine,
    MotionTrajectoryResult,
    MotorDriver,
    SweptVolumeEnvelope,
)
