"""
kenforma.assembly.dof
=====================
Read-only rigid-body freedom of one instance at its current pose.

The drag case: every other instance stays where it is. Freedom is the
nullity of the mate-residual Jacobian for a world twist ``(v, w)`` on
this instance. The perturbed pose is ``R' = Rot(w) @ R`` and
``t' = t + v``, with central differences of step ``1e-6``. An SVD
supplies the rank. A singular value at or below ``1e-9`` times the
largest counts as zero.

``free_translations`` are the pure slides (null motions with no spin).
``free_rotations`` are the spin-axis directions in that nullspace.
They are world-frame unit vectors, orthonormal within each group, and
``len(free_translations) + len(free_rotations) == n_free``. A rotation
axis need not pass through the instance origin. ``free_twists`` is an
orthonormal basis of the null-space 6-vectors ``(v, w)``, so a
proposed motion can be tested against the whole screw and not only
its axis direction.

Nothing here changes a pose, runs a solve, or writes the warm-start
cache or any other solver state. The query returns a result for every
pose, including a hinge, an off-axis bolt, and ``ry = ±90°``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

_RELATIVE = 1e-9
_STEP = 1e-6


@dataclass(frozen=True)
class InstanceDof:
    """Free motions of one instance, as world-frame unit directions.

    ``free_translations`` is an orthonormal basis of the pure slides.
    ``free_rotations`` is an orthonormal basis of the spin axes. A
    spin axis may miss the instance origin (a screw, or a bolt circle
    away from that origin) and is still reported as a rotation.
    ``len(free_translations) + len(free_rotations) == n_free``.
    ``n_free`` is the Jacobian nullity, 0 through 6.

    ``free_twists`` is an orthonormal basis of world twists ``(v, w)``
    in that same convention (``v`` then ``w``, metres and radians).
    ``len(free_twists) == n_free``. A column is not always a pure
    slide or a spin about the origin: an offset hinge is one twist
    with both parts nonzero. ``free_translations`` and
    ``free_rotations`` stay for callers that only need the directions.
    """

    n_free: int
    free_translations: tuple[tuple[float, float, float], ...]
    free_rotations: tuple[tuple[float, float, float], ...]
    free_twists: tuple[tuple[float, float, float, float, float, float], ...] = ()


def instance_dof(assembly, instance) -> InstanceDof:
    """Freedom of ``instance`` with every other instance held fixed.

    A ``MateType.FIXED`` instance, and an instance the solver would
    treat as the inferred ground, returns ``n_free == 0``. An instance
    no mate residual depends on returns 6. A missing assembly or
    instance is reported as fully free. This does not raise when the
    nullspace has no pure translation.
    """
    if assembly is None or instance is None:
        return _fully_free()
    if _is_grounded(assembly, instance):
        return _locked()
    jacobian = _jacobian(assembly, instance)
    return _from_jacobian(jacobian)


def _locked() -> InstanceDof:
    return InstanceDof(0, (), (), ())


def _fully_free() -> InstanceDof:
    axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    twists = (
        (1.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0, 0.0, 0.0),
        (0.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 0.0, 0.0, 1.0),
    )
    return InstanceDof(6, axes, axes, twists)


def _solve_graph_for_dof(assembly):
    """Return ``(instances, mates)`` matching ``solve_assembly`` (incl. subassemblies)."""
    from kenforma.assembly.subassembly import collect_solve_graph

    try:
        instances, mates, _conflicts = collect_solve_graph(assembly)
        return list(instances), list(mates)
    except Exception:
        return (
            list(getattr(assembly, 'instances', ()) or ()),
            list(getattr(assembly, 'mates', ()) or ()),
        )


def _is_grounded(assembly, instance) -> bool:
    """True when the solver would not put this instance in the free set.

    Reads ``MateType.FIXED`` and, when no mate is fixed, the same
    identity-pose inference ``solve_assembly`` uses. Does not remember
    that inference on the assembly.
    """
    from kenforma.assembly import MateType

    if getattr(instance, '_follows_host', None):
        return True
    name = getattr(instance, 'name', None)
    instances, mates = _solve_graph_for_dof(assembly)
    fixed: set[str] = set()
    for mate in mates:
        if getattr(mate, 'kind', None) != MateType.FIXED:
            continue
        entity = getattr(mate, 'entity_a', None)
        anchored = getattr(entity, 'instance', None)
        anchored_name = getattr(anchored, 'name', None)
        if anchored_name:
            fixed.add(anchored_name)
    if fixed:
        return name in fixed
    remembered = getattr(assembly, '_inferred_fixed_names', None)
    if remembered is not None:
        return name in remembered
    identity = [
        item for item in instances
        if np.allclose(np.asarray(item.transform, dtype=float), np.eye(4))
    ]
    moved = [
        item for item in instances
        if not np.allclose(np.asarray(item.transform, dtype=float), np.eye(4))
    ]
    if identity and moved:
        return name in {item.name for item in identity}
    return False


def _jacobian(assembly, instance) -> np.ndarray:
    """Residual rows by the six world-twist columns.

    Column order is ``(vx, vy, vz, wx, wy, wz)``. Other transforms stay
    put. Euler angles are not the variables: at ``ry = ±90°`` those
    columns collapse and a locked instance would look free.
    """
    from kenforma.assembly.solver import _compute_residuals

    instances, mates = _solve_graph_for_dof(assembly)
    held = {
        item.name: np.array(item.transform, dtype=float, copy=True)
        for item in instances
    }
    current = np.array(
        getattr(instance, 'transform', np.eye(4)), dtype=float, copy=True)
    held[getattr(instance, 'name', '')] = current
    rotation = np.array(current[:3, :3], dtype=float, copy=True)
    origin = np.array(current[:3, 3], dtype=float, copy=True)

    def residuals(xi: np.ndarray) -> np.ndarray:
        posed = dict(held)
        posed[instance.name] = _twist_transform(rotation, origin, xi)
        return _compute_residuals(np.zeros(0), [], posed, mates)

    base = residuals(np.zeros(6, dtype=float))
    if base.size == 0:
        return np.zeros((0, 6), dtype=float)
    columns = np.zeros((base.size, 6), dtype=float)
    for index in range(6):
        delta = np.zeros(6, dtype=float)
        delta[index] = _STEP
        ahead = residuals(delta)
        behind = residuals(-delta)
        columns[:, index] = (ahead - behind) / (2.0 * _STEP)
    return columns


def _twist_transform(rotation, origin, xi) -> np.ndarray:
    """``Rot(w) @ R`` and ``t + v`` for a world twist ``xi = (v, w)``."""
    from scipy.spatial.transform import Rotation

    transform = np.eye(4, dtype=float)
    transform[:3, :3] = Rotation.from_rotvec(xi[3:]).as_matrix() @ rotation
    transform[:3, 3] = origin + xi[:3]
    return transform


def _from_jacobian(jacobian: np.ndarray) -> InstanceDof:
    if jacobian.shape[0] == 0:
        return _fully_free()
    nullspace = _right_nullspace(jacobian)
    n_free = int(nullspace.shape[1])
    if n_free == 0:
        return _locked()
    translations, rotations = _split_screws(nullspace)
    return InstanceDof(n_free, translations, rotations, _as_twists(nullspace))


def _split_screws(nullspace: np.ndarray):
    """Pure slides, then the spin axes of whatever rotation remains.

    ``V @ nullspace(W)`` is the ω = 0 part. The left singular vectors
    of ``W`` are the rotation-axis directions. Together they span the
    whole nullspace, including a spin whose axis misses the origin.
    """
    velocity = nullspace[:3, :]
    spin = nullspace[3:, :]
    slides = velocity @ _right_nullspace(spin)
    axes = _column_space(spin)
    return _as_axes(slides), _as_axes(axes)


def _right_nullspace(matrix: np.ndarray) -> np.ndarray:
    """Orthonormal columns ``c`` with ``matrix @ c = 0``. Shape ``(n, k)``."""
    columns = int(matrix.shape[1])
    if columns == 0:
        return np.zeros((0, 0), dtype=float)
    if matrix.shape[0] == 0:
        return np.eye(columns)
    _u, singular, vt = np.linalg.svd(matrix, full_matrices=True)
    largest = float(singular[0]) if singular.size else 0.0
    cutoff = _RELATIVE * largest if largest > 0.0 else 0.0
    rows = []
    for index, value in enumerate(singular):
        if largest <= 0.0 or value <= cutoff:
            rows.append(vt[index])
    for index in range(len(singular), vt.shape[0]):
        rows.append(vt[index])
    if not rows:
        return np.zeros((columns, 0), dtype=float)
    return np.stack(rows, axis=1)


def _column_space(matrix: np.ndarray) -> np.ndarray:
    """Left singular vectors whose singular value clears the cutoff."""
    if matrix.size == 0 or matrix.shape[1] == 0:
        rows = int(matrix.shape[0]) if matrix.ndim == 2 else 0
        return np.zeros((rows, 0), dtype=float)
    left, singular, _vt = np.linalg.svd(matrix, full_matrices=True)
    if singular.size == 0:
        return np.zeros((matrix.shape[0], 0), dtype=float)
    largest = float(singular[0])
    if largest <= 0.0:
        return np.zeros((matrix.shape[0], 0), dtype=float)
    cutoff = _RELATIVE * largest
    rank = int(np.sum(singular > cutoff))
    return left[:, :rank]


def _as_twists(matrix: np.ndarray):
    """Columns of ``(v, w)`` as tuples. Empty when nothing is free."""
    twists = []
    for index in range(matrix.shape[1]):
        vector = np.asarray(matrix[:, index], dtype=float).reshape(6)
        length = float(np.linalg.norm(vector))
        if length > 0.0:
            vector = vector / length
        twists.append(tuple(float(component) for component in vector))
    return tuple(twists)


def _as_axes(matrix: np.ndarray) -> tuple[tuple[float, float, float], ...]:
    axes = []
    for index in range(matrix.shape[1]):
        vector = np.asarray(matrix[:, index], dtype=float)
        length = float(np.linalg.norm(vector))
        if length > 0.0:
            vector = vector / length
        axes.append((float(vector[0]), float(vector[1]), float(vector[2])))
    return tuple(axes)
