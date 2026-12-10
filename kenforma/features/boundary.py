"""
kenforma.features.boundary
==========================
Self-registering plugin for ``kind='boundary'`` (Monolith Burn-Down Wave 18).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def boundary(
    self,
    *dir1,
    dir2=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Boundary boss/base through direction-1 profile curves.

    SolidWorks Boundary Boss parity. ``dir1`` is two or more
    closed profile curves (sketches, sketch functions, or names).
    Optional ``dir2=`` is open guide curves that must touch every
    direction-1 profile.
    """
    from kenforma.geometry.boundary import (
        TOO_FEW_DIR1,
        check_dir1_profiles,
        check_dir2_touch,
        flatten_curves,
    )
    from kenforma.part import FeatureNode

    curves = []
    for item in dir1:
        curves.extend(flatten_curves(item))
    if len(curves) < 2:
        raise ValueError(TOO_FEW_DIR1)
    preview_name = name or self._next_auto_name('Boundary', curves, dir2)
    resolved = []
    for i, ref in enumerate(curves):
        sketch = self._require_profile(
            self._resolve_sketch_ref(
                ref, _method='Part.boundary', _arg_name=f'dir1[{i}]'),
            _method='Part.boundary',
            _arg_name=f'dir1[{i}]',
        )
        if sketch is None:
            raise TypeError(
                f"Part.boundary(dir1[{i}]=...) needs a Sketch or a "
                f"sketch function, got {type(ref).__name__}.")
        resolved.append(sketch)
    check_dir1_profiles(preview_name, resolved)
    guide_refs = flatten_curves(dir2)
    guide_pairs = []
    for i, ref in enumerate(guide_refs):
        sk = self._require_path(
            self._resolve_sketch_ref(
                ref, _method='Part.boundary', _arg_name=f'dir2[{i}]'),
            _method='Part.boundary',
            _arg_name=f'dir2[{i}]',
        )
        guide_pairs.append(sk)
    if guide_pairs:
        check_dir2_touch(self, preview_name, resolved, guide_pairs)
    feature_name = name or self._auto_name('Boundary', curves, dir2)
    params = {
        'dir1': [sketch.name for sketch in resolved],
    }
    if guide_pairs:
        params['dir2'] = [sk.name for sk in guide_pairs]
    node = FeatureNode(
        name=feature_name,
        kind='boundary',
        params=params,
    )
    return self._register_feature(node)


def propagate_boundary_plugin(reg, node, part):
    """Propagate named faces for ``kind='boundary'``."""
    from kenforma.geometry._propagation import propagate_boundary

    return propagate_boundary(reg, node, part)


def eval_boundary(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='boundary'``."""
    from kenforma.export._step.errors import FeatureBuildError
    from kenforma.geometry.boundary import BoundaryBuildError, build_boundary_solid

    try:
        new_solid = build_boundary_solid(evaluator, node, params)
    except BoundaryBuildError as exc:
        raise FeatureBuildError(str(exc)) from exc
    evaluator._cache_seed_shape(node.name, new_solid, additive=True, node=node)
    return evaluator._fuse(current_solid, new_solid)


BOUNDARY_SPEC = register_feature(FeatureSpec(
    kind='boundary',
    part_method='boundary',
    part_builder=boundary,
    propagate=propagate_boundary_plugin,
    occ_eval='kenforma.features.boundary:eval_boundary',
    format_spec_shipped=True,
    modifies_faces=False,
))
