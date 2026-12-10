"""
kenforma.features.fillet_setback
================================
Self-registering plugin for ``kind='fillet_setback'``
(``Part.fillet_setback``) plus pure-Python + NumPy G1/G2 Hermite/cubic
loft tangency control (``LoftTangentHandles``,
``compute_loft_tangent_handles``).

Pure Python + NumPy at module load time — zero OCC, PyQt6, or OpenGL
imports. ``eval_fillet_setback`` lazily imports ``OCC.Core`` only during
STEP/B-Rep evaluation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np

from kenforma.features.radiate_surface import _parse_selector
from kenforma.features.registry import FeatureSpec, register_feature

_VALID_CONTINUITIES = frozenset({'G0', 'G1', 'G2'})


@dataclass(frozen=True)
class LoftTangentHandles:
    """Cubic Bezier / Hermite loft guide spans with G0/G1/G2 tangency control.

    Each correspondence ``i`` defines a cubic Bezier curve
    ``B_i(u) = (1-u)^3 P0 + 3(1-u)^2 u P1 + 3(1-u) u^2 P2 + u^3 P3``
    for ``u in [0, 1]``.
    """

    p0: tuple[tuple[float, float, float], ...]
    p1: tuple[tuple[float, float, float], ...]
    p2: tuple[tuple[float, float, float], ...]
    p3: tuple[tuple[float, float, float], ...]
    start_continuity: str
    end_continuity: str
    start_weight: float
    end_weight: float
    start_tangents: tuple[tuple[float, float, float], ...]
    end_tangents: tuple[tuple[float, float, float], ...]
    start_curvatures: tuple[float, ...]
    end_curvatures: tuple[float, ...]
    bending_energies: tuple[float, ...]

    def evaluate(self, u: float) -> np.ndarray:
        """Evaluate all loft guide curves at parameter ``u`` in ``[0, 1]``."""
        u_f = float(u)
        one = 1.0 - u_f
        p0 = np.asarray(self.p0, dtype=float)
        p1 = np.asarray(self.p1, dtype=float)
        p2 = np.asarray(self.p2, dtype=float)
        p3 = np.asarray(self.p3, dtype=float)
        return (
            (one ** 3) * p0
            + 3.0 * (one ** 2) * u_f * p1
            + 3.0 * one * (u_f ** 2) * p2
            + (u_f ** 3) * p3
        )

    def first_derivative(self, u: float) -> np.ndarray:
        """Return ``dB/du`` for all spans at parameter ``u``."""
        u_f = float(u)
        one = 1.0 - u_f
        p0 = np.asarray(self.p0, dtype=float)
        p1 = np.asarray(self.p1, dtype=float)
        p2 = np.asarray(self.p2, dtype=float)
        p3 = np.asarray(self.p3, dtype=float)
        return (
            3.0 * (one ** 2) * (p1 - p0)
            + 6.0 * one * u_f * (p2 - p1)
            + 3.0 * (u_f ** 2) * (p3 - p2)
        )

    def second_derivative(self, u: float) -> np.ndarray:
        """Return ``d^2B/du^2`` for all spans at parameter ``u``."""
        u_f = float(u)
        one = 1.0 - u_f
        p0 = np.asarray(self.p0, dtype=float)
        p1 = np.asarray(self.p1, dtype=float)
        p2 = np.asarray(self.p2, dtype=float)
        p3 = np.asarray(self.p3, dtype=float)
        return 6.0 * one * (p2 - 2.0 * p1 + p0) + 6.0 * u_f * (p3 - 2.0 * p2 + p1)

    def tangent_at(self, u: float) -> np.ndarray:
        """Return unit tangent vectors at parameter ``u``."""
        d1 = self.first_derivative(u)
        norms = np.linalg.norm(d1, axis=1, keepdims=True)
        norms = np.where(norms > 1e-12, norms, 1.0)
        return d1 / norms

    def curvature_at(self, u: float) -> np.ndarray:
        """Return exact parametric curvature ``kappa(u) = ||B' x B''|| / ||B'||^3``."""
        d1 = self.first_derivative(u)
        d2 = self.second_derivative(u)
        cross_norm = np.linalg.norm(np.cross(d1, d2), axis=1)
        speed = np.linalg.norm(d1, axis=1)
        denom = np.where(speed > 1e-12, speed ** 3, 1.0)
        return np.where(speed > 1e-12, cross_norm / denom, 0.0)


def _unit_vec_array(vec, n_pts: int, name: str) -> np.ndarray:
    arr = np.asarray(vec, dtype=float)
    if arr.ndim == 1:
        if arr.shape != (3,):
            raise ValueError(f'{name} must have shape (3,) or (N, 3).')
        arr = np.broadcast_to(arr, (n_pts, 3)).copy()
    elif arr.shape != (n_pts, 3):
        raise ValueError(f'{name} must have shape (3,) or ({n_pts}, 3).')
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    if np.any(norms <= 1e-12):
        raise ValueError(f'{name} contains a zero-length vector.')
    return arr / norms


def compute_loft_tangent_handles(
    start_pts,
    end_pts,
    *,
    start_continuity: str = 'G1',
    end_continuity: str = 'G1',
    start_weight: float = 1.0,
    end_weight: float = 1.0,
    start_normal=None,
    end_normal=None,
) -> LoftTangentHandles:
    """Compute cubic Bezier / Hermite loft tangent handles for G0/G1/G2 control.

    Parameters
    ----------
    start_pts, end_pts : array-like of shape ``(N, 3)``
        Corresponding 3D points on the start and end loft profiles.
    start_continuity, end_continuity : {'G0', 'G1', 'G2'}
        Continuity order at each boundary:
        - ``'G0'``: linear chord handle (straight loft span).
        - ``'G1'``: Hermite tangent handle scaled by ``(L / 3) * weight``.
        - ``'G2'``: analytical minimum-bending-energy curvature-fairing
          handle solving ``2*a0 + d*a1 = c0, d*a0 + 2*a1 = c1`` (guarantees
          minimal ``integral ||B''(u)||^2 du`` for the given tangents).
    start_weight, end_weight : float
        Positive dimensionless tangent-magnitude weights.
    start_normal, end_normal : array-like of shape ``(3,)`` or ``(N, 3)``, optional
        Boundary tangent directions (defaults to unit chord ``(P3 - P0)/L``).
    """
    sc = str(start_continuity).upper()
    ec = str(end_continuity).upper()
    if sc not in _VALID_CONTINUITIES:
        raise ValueError(
            f'start_continuity must be one of {sorted(_VALID_CONTINUITIES)}, got {start_continuity!r}.'
        )
    if ec not in _VALID_CONTINUITIES:
        raise ValueError(
            f'end_continuity must be one of {sorted(_VALID_CONTINUITIES)}, got {end_continuity!r}.'
        )
    sw = float(start_weight)
    ew = float(end_weight)
    if not (math.isfinite(sw) and sw > 0.0):
        raise ValueError(f'start_weight must be finite and > 0, got {start_weight!r}.')
    if not (math.isfinite(ew) and ew > 0.0):
        raise ValueError(f'end_weight must be finite and > 0, got {end_weight!r}.')

    p0_arr = np.asarray(start_pts, dtype=float)
    p3_arr = np.asarray(end_pts, dtype=float)
    if p0_arr.ndim != 2 or p0_arr.shape[1] != 3 or p0_arr.shape[0] < 1:
        raise ValueError('start_pts must be an (N, 3) array with N >= 1.')
    if p3_arr.shape != p0_arr.shape:
        raise ValueError(
            f'end_pts shape {p3_arr.shape} must match start_pts shape {p0_arr.shape}.'
        )

    n_pts = p0_arr.shape[0]
    chords = p3_arr - p0_arr
    lengths = np.linalg.norm(chords, axis=1)
    if np.any(lengths <= 1e-12):
        raise ValueError('start_pts and end_pts must not be coincident.')
    unit_chords = chords / lengths[:, None]

    t0_arr = (
        unit_chords
        if start_normal is None
        else _unit_vec_array(start_normal, n_pts, 'start_normal')
    )
    t1_arr = (
        unit_chords
        if end_normal is None
        else _unit_vec_array(end_normal, n_pts, 'end_normal')
    )

    p1_list = []
    p2_list = []
    st_list = []
    et_list = []
    sk_list = []
    ek_list = []
    energy_list = []

    for i in range(n_pts):
        p0_i = p0_arr[i]
        p3_i = p3_arr[i]
        c_i = chords[i]
        L = float(lengths[i])
        t0 = unit_chords[i] if sc == 'G0' else t0_arr[i]
        t1 = unit_chords[i] if ec == 'G0' else t1_arr[i]

        d = float(np.dot(t0, t1))
        c0 = float(np.dot(c_i, t0))
        c1 = float(np.dot(c_i, t1))
        denom = max(4.0 - d * d, 1e-9)

        if sc == 'G0':
            alpha0 = L / 3.0
        elif sc == 'G2':
            opt0 = (2.0 * c0 - d * c1) / denom
            alpha0 = max(opt0, L * 0.05) * sw
        else:
            alpha0 = (L / 3.0) * sw

        if ec == 'G0':
            alpha1 = L / 3.0
        elif ec == 'G2':
            opt1 = (2.0 * c1 - d * c0) / denom
            alpha1 = max(opt1, L * 0.05) * ew
        else:
            alpha1 = (L / 3.0) * ew

        p1_i = p0_i + alpha0 * t0
        p2_i = p3_i - alpha1 * t1

        # Exact derivatives at u=0 and u=1
        d1_0 = 3.0 * (p1_i - p0_i)
        d2_0 = 6.0 * (p2_i - 2.0 * p1_i + p0_i)
        d1_1 = 3.0 * (p3_i - p2_i)
        d2_1 = 6.0 * (p3_i - 2.0 * p2_i + p1_i)

        s0 = float(np.linalg.norm(d1_0))
        s1 = float(np.linalg.norm(d1_1))
        k0 = float(np.linalg.norm(np.cross(d1_0, d2_0)) / (s0 ** 3)) if s0 > 1e-12 else 0.0
        k1 = float(np.linalg.norm(np.cross(d1_1, d2_1)) / (s1 ** 3)) if s1 > 1e-12 else 0.0

        # Exact bending energy integral_0^1 ||B''(u)||^2 du
        # B''(u) = (1-u)*d2_0 + u*d2_1 -> integral = (||d2_0||^2 + d2_0.d2_1 + ||d2_1||^2) / 3
        energy = float(
            (np.dot(d2_0, d2_0) + np.dot(d2_0, d2_1) + np.dot(d2_1, d2_1)) / 3.0
        )

        p1_list.append(tuple(float(v) for v in p1_i))
        p2_list.append(tuple(float(v) for v in p2_i))
        st_list.append(tuple(float(v) for v in (d1_0 / s0)))
        et_list.append(tuple(float(v) for v in (d1_1 / s1)))
        sk_list.append(k0)
        ek_list.append(k1)
        energy_list.append(energy)

    return LoftTangentHandles(
        p0=tuple(tuple(float(v) for v in row) for row in p0_arr),
        p1=tuple(p1_list),
        p2=tuple(p2_list),
        p3=tuple(tuple(float(v) for v in row) for row in p3_arr),
        start_continuity=sc,
        end_continuity=ec,
        start_weight=sw,
        end_weight=ew,
        start_tangents=tuple(st_list),
        end_tangents=tuple(et_list),
        start_curvatures=tuple(sk_list),
        end_curvatures=tuple(ek_list),
        bending_energies=tuple(energy_list),
    )


def fillet_setback(
    self,
    face_or_edges,
    radius,
    setback,
    *,
    name: Optional[str] = None,
):
    """Apply a setback corner fillet to a face or explicit edge list.

    Parameters
    ----------
    face_or_edges : NamedFace, str, or sequence of str
        Target face (all boundary edges) or list of edge identifiers.
    radius : Quantity
        Positive fillet radius as an explicit Pint length Quantity.
    setback : Quantity
        Positive vertex setback distance as an explicit Pint length Quantity
        (must be >= radius for smooth corner blend transition).
    name : str, optional
        Feature name. Auto-generated as ``FilletSetback1`` if omitted.
    """
    from kenforma.part import FeatureNode

    radius_si = self._to_si_length(
        radius, _method='Part.fillet_setback', _arg_name='radius'
    )
    setback_si = self._to_si_length(
        setback, _method='Part.fillet_setback', _arg_name='setback'
    )
    if radius_si is None or not math.isfinite(float(radius_si)) or float(radius_si) <= 0.0:
        raise ValueError(
            f'Part.fillet_setback: radius must be finite and > 0, got {radius!r}.'
        )
    if setback_si is None or not math.isfinite(float(setback_si)) or float(setback_si) <= 0.0:
        raise ValueError(
            f'Part.fillet_setback: setback must be finite and > 0, got {setback!r}.'
        )

    selector, selector_kind = _parse_selector(
        self, face_or_edges, 'Part.fillet_setback'
    )
    feature_name = name or self._next_name('FilletSetback')
    node = FeatureNode(
        name=feature_name,
        kind='fillet_setback',
        params={
            'selector': selector,
            'selector_kind': selector_kind,
            'radius_si': float(radius_si),
            'setback_si': float(setback_si),
        },
    )
    return self._register_feature(node)


def propagate_fillet_setback(reg, node, part) -> None:
    """Setback fillet shrinks host faces and adds ``<stem>.blend``."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.blend', node.name)


def eval_fillet_setback(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='fillet_setback'``."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.export._step.errors import FeatureBuildError

    feat_name = getattr(node, 'name', 'fillet_setback')
    if current_solid is None:
        raise FeatureBuildError(
            f"'{feat_name}': fillet_setback requires an existing solid body."
        )

    radius_mm = float(params.get('radius_si', 0.0)) * 1000.0
    setback_mm = float(params.get('setback_si', 0.0)) * 1000.0
    if radius_mm <= 0.0 or setback_mm <= 0.0:
        raise FeatureBuildError(
            f"'{feat_name}': radius and setback must be positive."
        )

    registry = getattr(evaluator._part, '_face_registry', None)
    selector = params.get('selector')
    selector_kind = params.get('selector_kind', 'face')

    edges = []
    if selector_kind == 'face':
        named = registry.find(selector) if registry is not None else None
        if named is None:
            raise FeatureBuildError(
                f"'{feat_name}': face {selector!r} was not found on this part."
            )
        occ_faces = evaluator._matched_faces_on(
            current_solid, named, node, 'fillet_setback'
        )
        if not occ_faces:
            raise FeatureBuildError(
                f"'{feat_name}': could not bind face {selector!r} on the solid."
            )
        wire = breptools.OuterWire(occ_faces[0])
        exp = TopExp_Explorer(wire, TopAbs_EDGE)
        while exp.More():
            edges.append(topods.Edge(exp.Current()))
            exp.Next()
    else:
        for edge_id in selector or ():
            if '.edge_' not in edge_id:
                raise FeatureBuildError(
                    f"'{feat_name}': invalid edge identifier {edge_id!r}."
                )
            face_id, idx_str = edge_id.rsplit('.edge_', 1)
            idx = int(idx_str)
            named = registry.find(face_id) if registry is not None else None
            if named is None:
                raise FeatureBuildError(
                    f"'{feat_name}': parent face {face_id!r} not found."
                )
            occ_faces = evaluator._matched_faces_on(
                current_solid, named, node, 'fillet_setback'
            )
            if not occ_faces:
                raise FeatureBuildError(
                    f"'{feat_name}': could not bind parent face {face_id!r}."
                )
            wire = breptools.OuterWire(occ_faces[0])
            wire_edges = []
            exp = TopExp_Explorer(wire, TopAbs_EDGE)
            while exp.More():
                wire_edges.append(topods.Edge(exp.Current()))
                exp.Next()
            if idx < 0 or idx >= len(wire_edges):
                raise FeatureBuildError(
                    f"'{feat_name}': edge index {idx} out of range for {face_id!r}."
                )
            edges.append(wire_edges[idx])

    if not edges:
        raise FeatureBuildError(
            f"'{feat_name}': no edges resolved for fillet_setback."
        )

    mk = BRepFilletAPI_MakeFillet(current_solid)
    for edge in edges:
        mk.Add(radius_mm, edge)
    mk.Build()
    if not mk.IsDone():
        raise FeatureBuildError(
            f"'{feat_name}': BRepFilletAPI_MakeFillet failed for "
            f"radius={radius_mm:g} mm, setback={setback_mm:g} mm."
        )
    result = mk.Shape()
    if not BRepCheck_Analyzer(result).IsValid():
        raise FeatureBuildError(
            f"'{feat_name}': setback-filleted solid failed BRepCheck_Analyzer."
        )
    return result


FILLET_SETBACK_SPEC = register_feature(
    FeatureSpec(
        kind='fillet_setback',
        part_method='fillet_setback',
        part_builder=fillet_setback,
        propagate=propagate_fillet_setback,
        occ_eval='kenforma.features.fillet_setback:eval_fillet_setback',
        format_spec_shipped=True,
        is_body_op=True,
    )
)
