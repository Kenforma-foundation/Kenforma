"""
kenforma.features.sweep
=======================
Self-registering plugin for ``kind='sweep'`` (Monolith Burn-Down Wave 22).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import meter

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def sweep(
    self,
    sketch_start: object,
    sketch_end: object = None,
    length: object = None,
    name: Optional[str] = None,
    start_offset: object = None,
    spine: object = None,
    path_feature: object = None,
    orientation: object = None,
    twist_rad: object = None,
    twist_law=None,
    scale=None,
    binormal=None,
    guides=None,
    thin=None,
    thin_dir: str = 'both',
) -> 'FeatureNode':
    """Sweep a closed profile along a spine, helix, or 3D polyline.

    Supports straight concentric reducers, curved ``spine=`` sketches,
    ``path_feature=`` (helix/polyline/3D sketch), ``orientation``,
    ``twist_rad``/``twist_law``, ``scale``, ``binormal``, ``guides``,
    and ``thin``/``thin_dir``.
    """
    from kenforma.geometry.sweep_path import (
        THIN_DIRS,
        THIN_NONPOSITIVE,
        extension_params,
        profile_has_circle,
        refuse_twist_on_multi_edge,
    )
    from kenforma.part import FeatureNode

    _ = start_offset
    thin_si, thin_dir_stored, thin_display = self._sweep_thin_si(
        thin, thin_dir, _method='Part.sweep')
    if thin is not None and thin_si is not None and thin_si <= 0.0:
        shown = thin_display if thin_display is not None else (
            f'{float(thin_si) * 1000.0:g} mm')
        raise ValueError(THIN_NONPOSITIVE.format(t=shown))
    if thin is not None and thin_dir_stored not in THIN_DIRS:
        raise ValueError(
            "Part.sweep(thin_dir=...) must be 'inside', "
            f"'outside', or 'both', got {thin_dir!r}."
        )
    feature_name = self._name_planar_feature(
        name, 'Sweep', sketch_start, sketch_end, spine, path_feature,
        refs=(sketch_start, sketch_end), verb='sweep')
    sk_start = self._resolve_sketch(sketch_start)
    if sk_start is None:
        raise TypeError(
            "Part.sweep(sketch_start=...) needs a Sketch or a "
            f"sketch function, got {type(sketch_start).__name__}."
        )
    if spine is not None and path_feature is not None:
        raise ValueError(
            "Part.sweep(...) takes spine= or path_feature=, not both."
        )
    path_node = self._resolve_path_feature(path_feature)
    spine_sk = None
    if spine is not None:
        spine_sk = self._require_path(
            self._resolve_sketch_ref(
                spine, _method='Part.sweep', _arg_name='spine'),
            _method='Part.sweep',
            _arg_name='spine',
        )

    extras = any(
        value is not None
        for value in (
            orientation, twist_rad, twist_law, scale, binormal, guides, thin,
        )
    )
    if sketch_end is None:
        if spine_sk is None and path_node is None:
            if profile_has_circle(sk_start, 'straight') and not extras:
                raise TypeError(
                    "Part.sweep(...) needs sketch_end, or spine= / "
                    "path_feature= for a constant-section sweep "
                    "along a path."
                )
        sk_end = sk_start
    else:
        sk_end = self._resolve_sketch(sketch_end)
        if sk_end is None:
            raise TypeError(
                "Part.sweep(sketch_end=...) needs a Sketch or a "
                f"sketch function, got {type(sketch_end).__name__}."
            )

    if path_node is not None:
        path_kind = 'helix' if path_node.kind == 'helix' else 'polyline'
    elif spine_sk is not None:
        path_kind = 'sketch'
    else:
        path_kind = 'straight'

    if twist_rad is not None or twist_law is not None:
        refuse_twist_on_multi_edge(
            path_kind=path_kind,
            path_node=path_node,
            spine_sk=spine_sk,
        )
    start_circle = profile_has_circle(sk_start, path_kind)
    end_circle = profile_has_circle(sk_end, path_kind)
    legacy = start_circle and end_circle and not extras and path_node is None

    length_si = None
    if length is not None:
        if not hasattr(length, 'to'):
            raise TypeError(
                f"Part.sweep(length=...) requires a length Quantity "
                f"(e.g. 1.0 * inch), got {type(length).__name__}."
            )
        length_si = float(length.to(meter).magnitude)
    elif spine_sk is None and path_node is None:
        raise TypeError(
            "Part.sweep(length=...) requires a length Quantity "
            "(e.g. 1.0 * inch), got None."
        )

    z_offset = self._current_z_offset()
    params = {
        'sketch_start': sk_start.name,
        'sketch_end': sk_end.name,
        'z_offset': z_offset,
        'hollow': False,
    }
    if length_si is not None:
        params['length_si'] = length_si
    if spine_sk is not None:
        params['spine'] = spine_sk.name

    guide_names = self._sweep_guide_names(
        feature_name, sk_start, guides, path_kind, path_node, spine_sk,
    )
    self._refuse_sweep_thin_too_thick(
        feature_name, sk_start, thin_si, thin_dir_stored, thin_display)

    if legacy:
        def _circle_radius_si(sk):
            circles = list(sk._circles.values())
            if not circles:
                raise ValueError(
                    f"sweep() sketch '{sk.name}' has no circle — "
                    "each end sketch must contain exactly one circle"
                )
            return float(circles[0].radius)

        params['r_start'] = _circle_radius_si(sk_start)
        params['r_end'] = _circle_radius_si(sk_end)
    else:
        self._require_profile(
            sk_start, _method='Part.sweep', _arg_name='sketch_start')
        self._require_profile(
            sk_end, _method='Part.sweep', _arg_name='sketch_end')
        stored = extension_params(
            path_kind,
            profile_has_circle=start_circle and end_circle,
            orientation=orientation,
            binormal=binormal,
            twist_rad=twist_rad,
            twist_law=twist_law,
            scale=scale,
            path_feature=None if path_node is None else path_node.name,
            guides=guide_names or None,
            thin_si=thin_si,
            thin_dir=thin_dir_stored,
        )
        self._check_sweep_binormal(
            path_kind, path_node, spine_sk, orientation, binormal, stored,
        )
        params.update(stored)

    node = FeatureNode(
        name=feature_name,
        kind='sweep',
        params=params,
    )
    node = self._register_feature(node)
    if length_si is not None:
        self._advance_z_stack(length_si)
    return node


def propagate_sweep_plugin(reg, node, part):
    """Propagate named faces for ``kind='sweep'``."""
    from kenforma.geometry._propagation import propagate_sweep

    return propagate_sweep(reg, node, part)


def eval_sweep(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='sweep'``."""
    from kenforma.export._step.errors import FeatureBuildError

    hollow = bool(params.get('hollow', False))
    try:
        new_solid = evaluator._sweep(node, params)
    except FeatureBuildError:
        raise
    except Exception as exc:
        if hollow:
            raise FeatureBuildError(
                f"'{node.name}': cut_sweep tool failed to "
                f"build: {type(exc).__name__}: {exc}. Raised "
                f"as a build error rather than a warning "
                f"because a swept cut that does not "
                f"happen must never pass for one that did."
            ) from exc
        raise
    evaluator._cache_seed_shape(
        node.name, new_solid, additive=not hollow, node=node)
    if hollow:
        if current_solid is None and evaluator._imported_shapes:
            try:
                return evaluator._cut_imported_bodies(node, new_solid)
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': cut_sweep of imported "
                    f"body failed: {type(exc).__name__}: "
                    f"{exc}."
                ) from exc
        return evaluator._cut(current_solid, new_solid)
    return evaluator._fuse(current_solid, new_solid)


SWEEP_SPEC = register_feature(FeatureSpec(
    kind='sweep',
    part_method='sweep',
    part_builder=sweep,
    propagate=propagate_sweep_plugin,
    occ_eval='kenforma.features.sweep:eval_sweep',
    format_spec_shipped=True,
    modifies_faces=False,
))
