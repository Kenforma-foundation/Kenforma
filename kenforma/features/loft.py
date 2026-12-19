"""
kenforma.features.loft
======================
Self-registering plugin for ``kind='loft'`` (Monolith Burn-Down Wave 21).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def loft(
    self,
    *sketches,
    name: Optional[str] = None,
    guides=None,
    smooth=None,
    continuity=None,
    max_degree=None,
    parametrisation=None,
    connectors=None,
    centerline=None,
) -> 'FeatureNode':
    """Loft a solid through two or more closed sketch profiles.

    Supports optional ``guides=`` (1 guide or 2 rails), ``connectors=``,
    ``centerline=``, ``smooth``, ``continuity`` (``C0``/``C1``/``C2``),
    ``max_degree``, and ``parametrisation`` (``iso``/``chord``/``centripetal``).
    """
    from kenforma.part import FeatureNode, Part

    if len(sketches) == 1 and isinstance(sketches[0], (list, tuple)):
        sketches = tuple(sketches[0])
    if len(sketches) < 2:
        raise ValueError(
            "Part.loft(...) needs at least two profiles — a loft "
            "through one section is an extrude with no depth."
        )
    feature_name = name or self._auto_name('Loft', sketches, guides)
    self._loft_feature_name = feature_name
    guide_refs = self._flatten_loft_guides(guides)
    if connectors is not None and guide_refs:
        raise ValueError(
            f"loft {feature_name}: connectors and guides "
            f"together are not supported yet."
        )
    if centerline is not None and guide_refs:
        raise ValueError(
            f"loft {feature_name}: centerline and guides "
            f"together are not supported yet."
        )
    if smooth is not None and not isinstance(smooth, bool):
        raise ValueError(
            f"Part.loft(...) smooth={smooth!r} must be a bool."
        )
    if continuity is not None and continuity not in ('C0', 'C1', 'C2'):
        raise ValueError(
            f"Part.loft(...) continuity={continuity!r} is not one "
            f"of C0, C1, C2."
        )
    if max_degree is not None and (
        not isinstance(max_degree, int)
        or isinstance(max_degree, bool)
        or max_degree < 1
    ):
        raise ValueError(
            f"Part.loft(...) max_degree={max_degree!r} must be a "
            f"positive int."
        )
    if parametrisation is not None and parametrisation not in (
        'iso', 'chord', 'centripetal'
    ):
        raise ValueError(
            f"Part.loft(...) parametrisation={parametrisation!r} "
            f"is not one of iso, chord, centripetal."
        )
    if parametrisation is not None and smooth is True:
        raise ValueError(
            "Part.loft(...) parametrisation cannot be set together "
            "with smooth=True."
        )
    resolved = []
    for i, sketch_or_func in enumerate(sketches):
        resolved.append(self._loft_section(sketch_or_func, index=i))
    any_wrapped = any(kind == 'wrapped' for kind, _section, _sketch in resolved)
    if any_wrapped and guide_refs:
        from kenforma.geometry.wrap_sketch import (
            WrapLoftError, guides_refusal,
        )
        raise WrapLoftError(guides_refusal(feature_name))
    if any_wrapped:
        self._check_wrapped_loft(feature_name, resolved)
    guide_pairs = []
    for i, ref in enumerate(guide_refs):
        sk = self._require_path(
            self._resolve_sketch_ref(
                ref, _method='Part.loft', _arg_name=f'guides[{i}]'),
            _method='Part.loft',
            _arg_name=f'guides[{i}]',
        )
        guide_pairs.append((sk.name, sk))
    guide_names = [gname for gname, _sk in guide_pairs]
    if len(guide_pairs) > 2:
        raise ValueError(
            Part._loft_too_many_guides_message(
                feature_name, len(guide_pairs)))
    if len(guide_pairs) == 2:
        if (
            smooth or continuity is not None
            or max_degree is not None
            or parametrisation is not None
        ):
            raise ValueError(
                f"'{feature_name}': a loft with 2 guides is "
                f"ruled and C0; unset smooth, continuity, "
                f"max_degree, and parametrisation (issue #3332)."
            )
        self._check_multi_loft_guides(feature_name, resolved, guide_pairs)
    params = {
        'sketches': [
            section.name if kind == 'wrapped' else sketch.name
            for kind, section, sketch in resolved
        ],
    }
    if guide_names:
        params['guides'] = guide_names
    if smooth is not None:
        params['smooth'] = smooth
    if continuity is not None:
        params['continuity'] = continuity
    if max_degree is not None:
        params['max_degree'] = max_degree
    if parametrisation is not None and parametrisation != 'chord':
        params['parametrisation'] = parametrisation
    if connectors is not None:
        params['connectors'] = self._normalize_loft_connectors(
            connectors, resolved)
    if centerline is not None:
        params['centerline'] = self._normalize_loft_centerline(
            centerline, resolved)
    if getattr(self, '_cut_loft_pending', False):
        params['hollow'] = True
    node = FeatureNode(
        name=feature_name,
        kind='loft',
        params=params,
    )
    return self._register_feature(node)


def propagate_loft_plugin(reg, node, part):
    """Propagate named faces for ``kind='loft'``."""
    from kenforma.geometry._propagation import propagate_loft

    return propagate_loft(reg, node, part)


def eval_loft(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='loft'``."""
    from kenforma.export._step.errors import FeatureBuildError

    hollow = bool(params.get('hollow', False))
    try:
        new_solid = evaluator._loft(node, params)
        new_solid = evaluator._loft_positive_orientation(new_solid)
        evaluator._require_loft_result_valid(node, new_solid)
    except FeatureBuildError:
        raise
    except Exception as exc:
        if hollow:
            raise FeatureBuildError(
                f"'{node.name}': cut_loft tool failed to "
                f"build: {type(exc).__name__}: {exc}. Raised "
                f"as a build error rather than a warning "
                f"because a lofted cut that does not "
                f"happen must never pass for one that did."
            ) from exc
        raise
    evaluator._cache_seed_shape(
        node.name, new_solid, additive=not hollow, node=node)
    if hollow:
        if current_solid is None and evaluator._imported_shapes:
            try:
                return evaluator._cut_imported_bodies(
                    node, new_solid, refuse_miss=True)
            except FeatureBuildError:
                raise
            except Exception as exc:
                raise FeatureBuildError(
                    f"'{node.name}': cut_loft of imported "
                    f"body failed: {type(exc).__name__}: "
                    f"{exc}."
                ) from exc
        if current_solid is None:
            raise FeatureBuildError(
                f"'{node.name}': cut_loft needs a solid to "
                f"cut. Add a body before this feature."
            )
        cut = evaluator._cut(current_solid, new_solid)
        evaluator._refuse_if_cut_loft_empty_or_miss(
            node, current_solid, cut)
        return cut
    return evaluator._fuse(current_solid, new_solid)


LOFT_SPEC = register_feature(FeatureSpec(
    kind='loft',
    part_method='loft',
    part_builder=loft,
    propagate=propagate_loft_plugin,
    occ_eval='kenforma.features.loft:eval_loft',
    format_spec_shipped=True,
    modifies_faces=False,
))
