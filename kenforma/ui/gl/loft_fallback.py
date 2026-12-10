"""OCC triangles for a loft the SDF walk refused.

Mesh the loft seed when it still reaches the final solid, or the
post-cut / boolean solid when a later feature edits it. Pattern and
mirror copies use ``T_pose @ T_placement``. Import overlay stays
depth-off; these meshes test depth against the ray-march hit.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.geometry.step_tessellate import (
    ImportedMeshSet,
    _transformed_overlay_mesh,
    tessellate_shape,
)


#: Prefix so the notice does not say ``Not drawn``.
MESH_DRAWN_PREFIX = 'drawn as a mesh'

_MARCH_COUNTED = 'float t = march_counted(ro, rd, primary_steps);'

# Hits only write a depth. Misses keep the fullscreen-quad depth
# unless the caller also writes 1.0 (paired with GL_LEQUAL).
_FRAG_DEPTH_BLOCK = """
#ifdef WRITE_FRAG_DEPTH
    if (t >= 0.0) {
        float _nd = max(0.001, _viewDist * 0.05);
        float _fd = max(_nd + 1.0, _viewDist * 20.0);
        float _ez = t * max(dot(_viewFwd, rd), 1e-6);
        float _cz = ((_fd + _nd) * (-_ez) + 2.0 * _fd * _nd) / (_nd - _fd);
        gl_FragDepth = (_cz / _ez) * 0.5 + 0.5;
    } else {
        gl_FragDepth = 1.0;
    }
#endif
"""

# 'hole', 'thread_hole' and 'thread_bolt' below are never a node kind:
# every Part.hole kind and the thread_hole bore are stored as
# 'cut_extrude' nodes (kenforma/part/_hole.py), which _is_cut_tool_node
# already accepts, and thread_bolt is an additive revolve. They stay
# only as harmless legacy names (#3394);
# tests/test_loft_fallback_hole_cut_nodes.py pins the hole path.
_SUBTRACTIVE = frozenset((
    'cut_extrude', 'cut_revolve', 'cut_sweep', 'cut_loft',
    'fillet', 'chamfer', 'shell', 'draft',
    'offset_face', 'delete_face',
    'hole', 'thread_hole', 'thread_bolt',
    'sae_port', 'oring_groove', 'oring_groove_radial',
    'difference', 'intersection', 'smooth_union',
))


def _is_cut_tool_node(node) -> bool:
    """True for a later cut tool, including hollow revolve/sweep/loft.

    ``Part.cut_revolve`` / ``Part.cut_sweep`` / ``Part.cut_loft``
    store ``kind='revolve'`` / ``'sweep'`` / ``'loft'`` with
    ``hollow=True``. Matching a kind list of ``cut_revolve``
    never sees them (#3387 KR-A B1).
    """
    kind = getattr(node, 'kind', None)
    params = getattr(node, 'params', None) or {}
    if kind == 'cut_extrude':
        return True
    return kind in ('revolve', 'sweep', 'loft') and bool(params.get('hollow'))


def _is_hollow_loft(node) -> bool:
    """True for ``Part.cut_loft`` (kind ``loft``, ``hollow=True``)."""
    return (
        getattr(node, 'kind', None) == 'loft'
        and bool((getattr(node, 'params', None) or {}).get('hollow'))
    )


def _iter_hollow_lofts(part):
    for node in getattr(part, 'features', ()) or ():
        if _is_hollow_loft(node):
            yield node


def part_has_cut_loft(part) -> bool:
    """True when the tree has a hollow loft (``Part.cut_loft``)."""
    return any(_iter_hollow_lofts(part))


def _hollow_loft_names(part) -> set:
    return {
        getattr(node, 'name', None)
        for node in _iter_hollow_lofts(part)
        if getattr(node, 'name', None)
    }


def loft_rows(undrawn) -> list:
    """``(name, kind, reason)`` rows whose kind is ``loft``."""
    return [item for item in (undrawn or []) if item[1] == 'loft']


def loft_reaches_final(part, loft_name: str) -> bool:
    """True when no later active feature consumes or edits this loft's solid.

    A hollow loft is the cut itself, not a body that reaches the
    screen. Meshing its seed would draw the tool.
    """
    features = list(getattr(part, 'features', ()) or ())
    index = next((
        i for i, node in enumerate(features)
        if getattr(node, 'name', None) == loft_name
        and getattr(node, 'kind', None) == 'loft'
    ), None)
    if index is None:
        return False
    if _is_hollow_loft(features[index]):
        return False
    # Only features the next rebuild includes can edit the loft: a
    # suppressed later cut, or one past the rollback bar, does not.
    from kenforma.part.active import active_feature_nodes
    active_ids = {id(node) for node in active_feature_nodes(part)}
    for later in features[index + 1:]:
        if id(later) not in active_ids:
            continue
        if _is_cut_tool_node(later) or getattr(later, 'kind', None) in _SUBTRACTIVE:
            return False
    return True


def meshable_loft_names(part, undrawn) -> set:
    """Loft rows that may be tessellated (seed or post-cut result).

    Hollow lofts are always included: the viewport mesh is the
    evaluated cut solid, not the SDF tool and not the seed.
    """
    names = {name for name, _kind, _reason in loft_rows(undrawn)}
    names.update(_hollow_loft_names(part))
    return names


def collect_loft_fallback_meshes(part, undrawn) -> ImportedMeshSet:
    """Mesh refused lofts as the solid that reaches the screen.

    A loft that later features leave alone is the cached seed plus
    pattern/mirror copies. That path applies the loft only — it does
    not evaluate the pattern fuse. Twelve overlapping pipe-shells
    otherwise sit in ``BRepAlgoAPI_Common`` past the occ 300s gate
    (pr-tier 37975752427 on 2b6a7a06). A cut or boolean that edits
    it is the post-cut / boolean solid, or each placed copy cut with
    the world-space tools when that mesh cannot be ``final``
    (evaluate failed, or an SDF-drawn hub would be double-drawn).
    Empty when there is no loft row — no B-rep evaluate. ``Not
    drawn`` stays only when that solid cannot be meshed.
    """
    wanted = meshable_loft_names(part, undrawn)
    if not wanted:
        return ImportedMeshSet()
    from kenforma.geometry.step_import import occ_available
    if not occ_available():
        return ImportedMeshSet()
    eval_error = None
    try:
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.brep_cache import copy_solid
        evaluator = FeatureEvaluator(part, posed=False)
        shapes = []
        try:
            if _fallback_needs_evaluate(part, wanted, undrawn):
                _compound, shapes = evaluator.evaluate()
            else:
                _cache_loft_seeds(evaluator, part, wanted)
        except Exception as exc:
            eval_error = exc
    except Exception:
        return ImportedMeshSet()
    final = shapes[0] if shapes else None

    meshes = []
    notice_names = set()
    product_names = set()
    refuse_notices = {}
    cut_failures = []
    cut_tool_failures = []
    replace_sdf = False
    seen_boolean = set()
    meshed_cut_result = False
    # Hollow cuts first. ``wanted`` is a set and the additive loft
    # is usually inserted first (tree / undrawn order), so walking
    # that set as-is would mesh the earlier loft and then the cut.
    hollow = _hollow_loft_names(part)
    ordered = [name for name in wanted if name in hollow]
    ordered.extend(name for name in wanted if name not in hollow)
    for name in ordered:
        if name in _hollow_loft_names(part):
            # The hollow loft is the cut. Mesh the evaluated solid,
            # never the cached tool seed. A refused cut (no body,
            # miss, empty) leaves ``final`` None — draw nothing extra.
            # A miss or empty result on an existing body is a
            # refuse notice (``Cut Loft {name} refused: …``). A
            # successful cut is the product display, not a fallback
            # notice.
            if final is None:
                if (eval_error is not None
                        and _body_before_cut_loft(part, name)):
                    refuse_notices[name] = _cut_loft_refuse_message(
                        name, eval_error)
                continue
            if meshed_cut_result:
                continue
            added = _mesh_one(
                part, copy_solid, final, name, [np.eye(4, dtype=float)])
            if not added:
                continue
            meshes.extend(added)
            replace_sdf = True
            meshed_cut_result = True
            product_names.add(name)
            continue
        if meshed_cut_result:
            # The replace_sdf mesh is already the finished solid.
            # An earlier additive loft must not draw a second body.
            continue
        boolean = _boolean_for_loft(part, name)
        if boolean is not None:
            if boolean.name in seen_boolean:
                notice_names.add(name)
                continue
            seed = evaluator._lookup_seed(boolean.name)
            if seed is None:
                continue
            added = _mesh_one(
                part, copy_solid, seed[0], name, [np.eye(4, dtype=float)])
            if not added:
                continue
            seen_boolean.add(boolean.name)
            notice_names.add(name)
            notice_names.add(boolean.name)
            meshes.extend(added)
            drawn = _sdf_drawn_names(part, undrawn)
            operands = set(_boolean_names(boolean))
            if drawn and drawn <= operands:
                replace_sdf = True
            continue
        seed = evaluator._lookup_seed(name)
        if seed is None:
            continue
        if not loft_reaches_final(part, name):
            shape = final
            # from_seed is True when evaluate failed *or* when an
            # SDF-drawn body (the hub) is also on screen. Meshing
            # ``final`` in that second case would redraw the hub as
            # triangles on top of the ray march. Cut each placed
            # loft copy instead so the hub stays SDF-only.
            from_seed = shape is None or bool(_sdf_drawn_names(part, undrawn))
            if from_seed:
                shape = seed[0]
            if shape is None:
                continue
            added, extra, failures, tool_failures = _mesh_edited_loft(
                part, copy_solid, evaluator, shape, name, from_seed=from_seed)
            cut_failures.extend((name, index) for index in failures)
            cut_tool_failures.extend((name, cut) for cut in tool_failures)
            if added:
                notice_names.add(name)
                notice_names.update(extra)
                meshes.extend(added)
            continue
        placements, extra = _placements_si(evaluator, part, name)
        added = _mesh_one(part, copy_solid, seed[0], name, placements)
        if not added:
            continue
        notice_names.add(name)
        notice_names.update(extra)
        meshes.extend(added)
    result = ImportedMeshSet(meshes=meshes)
    result.notice_names = notice_names
    result.product_names = product_names
    result.refuse_notices = refuse_notices
    result.cut_failures = cut_failures
    result.cut_tool_failures = cut_tool_failures
    result.replace_sdf = replace_sdf
    return result


def _fallback_needs_evaluate(part, wanted, undrawn) -> bool:
    """True when collect must walk the fused tree.

    An SDF-drawn hub means ``from_seed`` and per-copy world-space
    cuts. Evaluating the patterned fuse just to throw ``final``
    away is what timed out the off-axis pin (pr-tier 38007210752):
    two collects, each in ``_classify_points`` past 300 s. Cache
    the loft and cut-tool seeds instead.
    """
    if any(_boolean_for_loft(part, name) is not None for name in wanted):
        return True
    if any(name in _hollow_loft_names(part) for name in wanted):
        return True
    if any(not loft_reaches_final(part, name) for name in wanted):
        return not bool(_sdf_drawn_names(part, undrawn))
    return False


def _cache_loft_seeds(evaluator, part, wanted):
    """Apply each wanted loft (and later cut tools) so ``_lookup_seed`` hits.

    Pattern, mirror, and boolean fuses are not the seed. The
    fallback places that seed at ``_placements_si`` and cuts each
    copy with the cached tool. Evaluating those fuses just to
    discard the compound is what timed out the #3356
    pattern-of-pattern pin and the off-axis pin's second collect.
    """
    from kenforma.part.active import active_feature_nodes
    from kenforma.part._derived_sketch import (
        PROFILE_SKETCH_KINDS, sync_derived_sketches,
    )

    # Fail closed: a dangling or cyclic derived_from must not abort
    # the mesh fallback. The seed apply loop already swallows errors.
    sync_derived_sketches(part, fail_closed=True)
    evaluator._sketches_by_name = {}
    evaluator._path_by_name = {}
    for feat in getattr(part, '_features', ()) or ():
        kind = getattr(feat, 'kind', None)
        if kind in PROFILE_SKETCH_KINDS:
            params = feat.params or {}
            sk = params.get('sketch')
            plane_obj = params.get('plane_obj')
            if sk is not None:
                evaluator._sketches_by_name[sk.name] = (sk, plane_obj)
            evaluator._sketches_by_name[feat.name] = (sk, plane_obj)
        elif kind in ('helix', 'polyline_path', 'sketch_3d'):
            evaluator._path_by_name[feat.name] = feat
    remaining = set(wanted)
    need_cuts = any(not loft_reaches_final(part, name) for name in wanted)
    for node in active_feature_nodes(part):
        kind = node.kind
        apply = (
            (kind == 'loft' and node.name in remaining)
            or (need_cuts and _is_cut_tool_node(node))
        )
        if not apply:
            continue
        try:
            part._building_feature = node.name
            evaluator._apply_feature(node, None)
        except Exception:
            pass
        finally:
            part._building_feature = None
        if kind == 'loft':
            remaining.discard(node.name)


def empty_sdf_glsl() -> str:
    """A far field so a boolean-result mesh is the only solid on screen."""
    return '\nfloat sdf_scene(vec3 p) {\n    return 1e9;\n}\n'


def _mesh_one(part, copy_solid, shape, name, placements):
    try:
        mesh = tessellate_shape(copy_solid(shape))
    except Exception:
        return []
    if mesh.is_empty():
        return []
    mesh.feature_name = name
    out = []
    for index, matrix in enumerate(placements):
        copies = _apply_world(part, [mesh], matrix)
        for copy in copies:
            copy.feature_name = (
                name if index == 0 else f'{name}.instance_{index}')
        out.extend(copies)
    return out


def _mesh_edited_loft(part, copy_solid, evaluator, shape, name, *, from_seed):
    """Mesh a loft that a later cut, fillet, or boolean edits.

    The evaluated final solid already includes pattern copies, so that
    path stays a single identity. ``from_seed`` cuts each placed copy
    with the world-space tools (an off-axis hole hits one copy).
    Stamping a seed-local cut at every placement is the #3356 bug.
    """
    if from_seed:
        return _mesh_cut_copies(part, copy_solid, evaluator, shape, name)
    return (
        _mesh_one(part, copy_solid, shape, name, [np.eye(4, dtype=float)]),
        set(), (), ())


def _mesh_cut_copies(part, copy_solid, evaluator, seed, name):
    """Mesh each patterned copy after the world-space cuts."""
    shapes, extra, failures, tool_failures = _cut_placed_copies(
        evaluator, seed, part, name)
    meshes = []
    for index, shape in enumerate(shapes):
        if shape is None:
            continue
        added = _mesh_one(
            part, copy_solid, shape, name, [np.eye(4, dtype=float)])
        if not added:
            continue
        if index:
            for mesh in added:
                mesh.feature_name = f'{name}.instance_{index}'
        meshes.extend(added)
    return meshes, extra, failures, tool_failures


def _cut_placed_copies(evaluator, seed, part, loft_name):
    """Cut every pattern/mirror placement with the later world-space tools.

    The tools stay in part space. Transform the seed, then cut — do
    not cut the identity seed and stamp that result. A tool that
    raises must not leave that copy uncut: the placement is omitted
    and ``notice_after_fallback`` names it (``Not drawn``,
    placement index). Silent ``continue`` was #3380. A later cut
    that never built (raises or is refused while caching) is the
    same silent-uncut defect: omit every copy and name that cut.
    """
    placements, extra = _placements_si(evaluator, part, loft_name)
    missing = _later_cut_tool_failures(evaluator, part, loft_name)
    if missing:
        return [None] * len(placements), extra, [], tuple(missing)
    tools = _later_cut_tools(evaluator, part, loft_name)
    shapes = []
    failures = []
    for index, matrix in enumerate(placements):
        current = _place_seed(evaluator, seed, matrix)
        if current is None:
            shapes.append(None)
            continue
        failed = False
        for tool in tools:
            try:
                current = evaluator._cut(current, tool)
            except Exception:
                failed = True
                break
        if failed:
            failures.append(index)
            shapes.append(None)
            continue
        shapes.append(current)
    return shapes, extra, failures, ()


def _iter_later_cut_nodes(part, loft_name):
    """Active cut features after ``loft_name``, in tree order."""
    features = list(getattr(part, 'features', ()) or ())
    index = next((
        i for i, node in enumerate(features)
        if getattr(node, 'name', None) == loft_name
    ), None)
    if index is None:
        return
    from kenforma.part.active import active_feature_nodes
    active = {id(node) for node in active_feature_nodes(part)}
    for node in features[index + 1:]:
        if not _is_cut_tool_node(node):
            continue
        if id(node) not in active:
            continue
        yield node


def _later_cut_tools(evaluator, part, loft_name):
    tools = []
    for node in _iter_later_cut_nodes(part, loft_name):
        tool = evaluator._lookup_seed(node.name, node=node)
        if tool is None:
            continue
        tools.append(tool[0])
    return tools


def _later_cut_tool_failures(evaluator, part, loft_name):
    """Later cut features whose tool seed never built.

    ``_later_cut_tools`` used to ``continue`` on ``None``. Every
    copy was then meshed uncut and the banner said nothing (#3372
    KR-A S5). Name those cuts so ``notice_after_fallback`` can
    show them.
    """
    missing = []
    for node in _iter_later_cut_nodes(part, loft_name):
        if evaluator._lookup_seed(node.name, node=node) is None:
            missing.append(node.name)
    return missing


def _place_seed(evaluator, seed, matrix):
    from kenforma.geometry.brep_cache import copy_solid

    if matrix is None or np.allclose(matrix, np.eye(4)):
        try:
            return copy_solid(seed)
        except Exception:
            return seed
    try:
        return evaluator._apply_transform(
            seed, _si_to_gp_trsf(matrix), copy=True)
    except Exception:
        return None


def _si_to_gp_trsf(matrix):
    """Inverse of ``_gp_trsf_to_si``: SI metres → OCC millimetres."""
    from OCC.Core.gp import gp_Trsf

    matrix = np.asarray(matrix, dtype=float)
    trsf = gp_Trsf()
    trsf.SetValues(
        float(matrix[0, 0]), float(matrix[0, 1]), float(matrix[0, 2]),
        float(matrix[0, 3]) * 1000.0,
        float(matrix[1, 0]), float(matrix[1, 1]), float(matrix[1, 2]),
        float(matrix[1, 3]) * 1000.0,
        float(matrix[2, 0]), float(matrix[2, 1]), float(matrix[2, 2]),
        float(matrix[2, 3]) * 1000.0,
    )
    return trsf


def _sdf_drawn_names(part, undrawn) -> set:
    skipped = {item[0] for item in (undrawn or [])}
    names = set()
    for node in getattr(part, 'features', ()) or ():
        if getattr(node, 'kind', None) in (
                'extrude', 'revolve', 'sweep', 'loft'):
            if node.name not in skipped and not _is_hollow_loft(node):
                names.add(node.name)
    return names


def _boolean_names(node) -> list:
    from kenforma.geometry._propagation import boolean_operand_names
    return boolean_operand_names(node)


def _boolean_for_loft(part, loft_name):
    from kenforma.part.feature_names import resolve_feature
    features = list(getattr(part, 'features', ()) or ())
    index = next((
        i for i, node in enumerate(features)
        if getattr(node, 'name', None) == loft_name
        and getattr(node, 'kind', None) == 'loft'
    ), None)
    if index is None:
        return None
    for node in features[index + 1:]:
        if getattr(node, 'kind', None) not in ('difference', 'intersection'):
            continue
        for operand in _boolean_names(node):
            if operand == loft_name:
                return node
            feat = resolve_feature(part, operand, owner=node)
            if feat is not None and (
                    feat.name == loft_name or _chain_ends_at(
                        part, feat, loft_name, resolve_feature,
                        ('pattern_linear', 'pattern_circular', 'mirror'))):
                return node
    return None


def meshed_loft_names(meshes: ImportedMeshSet) -> set:
    """Seed feature names that produced at least one triangle."""
    names = set()
    for mesh in meshes or []:
        if mesh.is_empty():
            continue
        name = mesh.feature_name or ''
        names.add(name.split('.instance_', 1)[0] if name else name)
    return {name for name in names if name}


def _cut_failure_row(loft_name, index):
    """``Not drawn`` row that names the placement the cut dropped.

    Placement 0 is ``{loft}.instance_0``, never the bare loft name.
    The seed-copy mesh still uses the bare name when it is drawn;
    listing both as ``Blade`` put placement 0 in drawn and Not
    drawn (#3372 KR-A S6).
    """
    inst = f'{loft_name}.instance_{index}'
    return (inst, 'loft', f'per-copy cut failed at placement {index}')


def _cut_tool_failure_reason(cut_names):
    """User-visible reason that names the later cut that failed."""
    return f'later cut {", ".join(cut_names)} failed'


def _body_before_cut_loft(part, loft_name: str) -> bool:
    """True when a solid sits in the tree before this hollow loft."""
    for node in getattr(part, 'features', ()) or ():
        if getattr(node, 'name', None) == loft_name and _is_hollow_loft(node):
            return False
        kind = getattr(node, 'kind', None)
        if kind in (
                'extrude', 'import_step', 'import_iges',
                'union', 'difference', 'intersection'):
            return True
        if kind == 'loft' and not _is_hollow_loft(node):
            return True
        if kind in ('revolve', 'sweep') and not _is_cut_tool_node(node):
            return True
    return False


def _cut_loft_refuse_message(name, exc) -> str:
    """Banner sentence when evaluate refuses a cut on an existing body."""
    text = str(exc)
    if 'does not intersect' in text:
        reason = 'cut_loft does not intersect the body'
    elif 'produced no solid volume' in text:
        reason = 'cut_loft produced no solid volume'
    elif 'needs a solid to cut' in text:
        reason = 'cut_loft needs a solid to cut'
    else:
        reason = text.split('\n', 1)[0]
    return f'Cut Loft {name} refused: {reason}'


def notice_after_fallback(undrawn, meshes: ImportedMeshSet) -> list:
    """Reword only features that actually produced triangles.

    A per-copy cut that raised is not meshed. Those placements stay
    ``Not drawn`` and name the index so the banner is not a silent
    omission (#3380). A later cut tool that never built names that
    cut (KR-A S5). Placement 0 is ``.instance_0`` so it is not
    also listed as the drawn seed (KR-A S6). A hollow loft that
    missed an existing body is ``Cut Loft {name} refused: …``.
    """
    drawn = meshed_loft_names(meshes)
    extra = set(getattr(meshes, 'notice_names', ()) or ())
    product = set(getattr(meshes, 'product_names', ()) or ())
    refuse = dict(getattr(meshes, 'refuse_notices', {}) or {})
    failures = list(getattr(meshes, 'cut_failures', ()) or ())
    tool_failures = list(getattr(meshes, 'cut_tool_failures', ()) or ())
    failed_cuts = {}
    for loft_name, cut_name in tool_failures:
        failed_cuts.setdefault(loft_name, []).append(cut_name)
    out = []
    for name, kind, reason in undrawn or []:
        if name in refuse:
            out.append((name, kind, refuse.pop(name)))
            continue
        if name in product:
            continue
        if kind == 'loft' and name in failed_cuts:
            out.append((name, kind, _cut_tool_failure_reason(failed_cuts[name])))
            continue
        if kind == 'loft' and name in drawn:
            out.append((name, kind, f'{MESH_DRAWN_PREFIX} ({reason})'))
            continue
        if kind in ('pattern_circular', 'pattern_linear', 'mirror'):
            seed = _seed_from_undrawn_reason(reason)
            if name in extra or (seed in drawn and name in extra):
                out.append((name, kind, f'{MESH_DRAWN_PREFIX} ({reason})'))
                continue
        out.append((name, kind, reason))
    out.extend(_cut_failure_row(name, index) for name, index in failures)
    for loft_name, cut_names in failed_cuts.items():
        if any(item[0] == loft_name and item[1] == 'loft' for item in out):
            continue
        out.append((loft_name, 'loft', _cut_tool_failure_reason(cut_names)))
    for name, text in refuse.items():
        if any(item[0] == name for item in out):
            continue
        out.append((name, 'loft', text))
    return out


def inject_write_frag_depth(src: str) -> str:
    """Write ``gl_FragDepth`` from primary hit ``t``.

    Call when loft meshes or sketch pictures exist so the unclipped
    shader with neither stays identical to main. A miss writes 1.0.
    The define lands on the line after ``#version``, wherever that
    line is — ``_FRAG_TEMPLATE`` starts with a newline.
    """
    if 'WRITE_FRAG_DEPTH' in src:
        return src
    if _MARCH_COUNTED not in src:
        return src
    lines = src.split('\n')
    for index, line in enumerate(lines):
        if line.lstrip().startswith('#version'):
            lines.insert(index + 1, '#define WRITE_FRAG_DEPTH 1')
            src = '\n'.join(lines)
            break
    return src.replace(_MARCH_COUNTED, _MARCH_COUNTED + _FRAG_DEPTH_BLOCK, 1)


def sdf_perspective(fov_deg: float, aspect: float, near: float, far: float
                    ) -> np.ndarray:
    """Projection matching the ray marcher's ``uv ± 0.5`` (f = 2/tan)."""
    f = 2.0 / math.tan(math.radians(fov_deg) * 0.5)
    matrix = np.zeros((4, 4), dtype=np.float64)
    matrix[0, 0] = f / (aspect if aspect else 1.0)
    matrix[1, 1] = f
    matrix[2, 2] = (far + near) / (near - far)
    matrix[2, 3] = (2.0 * far * near) / (near - far)
    matrix[3, 2] = -1.0
    return matrix


def sdf_match_mvp(camera, width: int, height: int) -> np.ndarray:
    """MVP on the ray-marcher's pole-safe basis; SDF fov scale."""
    from kenforma.gpu.view_basis import pole_safe_basis
    from kenforma.ui.gl.camera import screen_up

    eye = np.asarray(camera.position(), dtype=np.float64)
    target = np.asarray(camera.target, dtype=np.float64)
    up = screen_up(camera) or (0.0, 0.0, 1.0)
    fwd, right, upv = pole_safe_basis(eye, target, up)
    view = np.eye(4, dtype=np.float64)
    view[0, 0:3] = right
    view[1, 0:3] = upv
    view[2, 0:3] = -fwd
    view[0, 3] = -float(np.dot(right, eye))
    view[1, 3] = -float(np.dot(upv, eye))
    view[2, 3] = float(np.dot(fwd, eye))
    aspect = float(width) / float(height) if height else 1.0
    fov = float(getattr(camera, 'fov', 45.0))
    near = max(0.001, float(getattr(camera, 'distance', 0.35)) * 0.05)
    far = max(near + 1.0, float(getattr(camera, 'distance', 0.35)) * 20.0)
    return (sdf_perspective(fov, aspect, near, far) @ view).astype(np.float32)


def expand_fit_aabb(box, meshes: ImportedMeshSet | None):
    """Union ``box`` with every fallback mesh bbox."""
    if box is None or meshes is None or meshes.is_empty():
        return box
    (xmin, ymin, zmin), (xmax, ymax, zmax) = box
    for mesh in meshes:
        bbox = getattr(mesh, 'bbox_si', None)
        if bbox is None:
            continue
        lo, hi = bbox
        xmin, ymin, zmin = min(xmin, lo[0]), min(ymin, lo[1]), min(zmin, lo[2])
        xmax, ymax, zmax = max(xmax, hi[0]), max(ymax, hi[1]), max(zmax, hi[2])
    return (xmin, ymin, zmin), (xmax, ymax, zmax)


def assemble_frag_sources(sdf_glsl: str, sdf_orbit=None, meshes=None):
    """Idle, clip, and optional orbit fragment sources (viewport path)."""
    from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
    from kenforma.gpu.face_highlight import face_highlight_glsl
    from kenforma.gpu.material_texture import material_fetch_glsl
    from kenforma.ui.gl.shaders import (
        _FRAG_TEMPLATE,
        apply_frag_template,
        instrument_leaf_passes,
        instrument_transparent_fraction,
        specialize_unclipped_frag,
    )

    stub = '\nint sdf_instance_id(vec3 p) { return 0; }\n'

    def one(sdf: str) -> str:
        src = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE': sdf,
            'SDF_INSTANCE_ID_STUB': stub,
            'BRICK_FETCH': BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT': face_highlight_glsl(),
            'MATERIAL_FETCH': material_fetch_glsl(n_instances=0),
        })
        src = instrument_leaf_passes(src, False)
        src = instrument_transparent_fraction(src, False)
        if meshes is not None and not meshes.is_empty():
            src = inject_write_frag_depth(src)
        return src

    frag = one(sdf_glsl)
    idle = specialize_unclipped_frag(frag)
    orbit = None
    if sdf_orbit:
        orbit = specialize_unclipped_frag(one(sdf_orbit))
    return idle, frag, orbit


def _seed_from_undrawn_reason(reason: str) -> str | None:
    prefix = 'seed '
    suffix = ' is not drawn'
    if reason.startswith(prefix) and reason.endswith(suffix):
        return reason[len(prefix):-len(suffix)]
    return None


def _placements_si(evaluator, part, seed_name):
    """Deduped SI placements and the pattern/mirror names that added copies."""
    from kenforma.part.feature_names import resolve_feature

    candidates = []
    for feat in getattr(part, 'features', ()) or ():
        kind = getattr(feat, 'kind', None)
        if kind in ('pattern_circular', 'pattern_linear'):
            if _chain_ends_at(part, feat, seed_name, resolve_feature,
                              ('pattern_linear', 'pattern_circular')):
                candidates.append(feat)
        elif kind == 'mirror':
            if _chain_ends_at(part, feat, seed_name, resolve_feature,
                              ('pattern_linear', 'pattern_circular', 'mirror')):
                candidates.append(feat)
    named = {feat.name for feat in candidates}
    outermost = []
    for feat in candidates:
        parented = False
        for other in candidates:
            if other is feat:
                continue
            if (other.params or {}).get('feature') == feat.name:
                parented = True
                break
        if not parented:
            outermost.append(feat)

    mats = [np.eye(4, dtype=float)]
    added_any = False
    for feat in outermost:
        try:
            if feat.kind == 'mirror':
                added = _mirror_matrices(evaluator, part, feat, seed_name)
            else:
                _shape, _add, placements = evaluator._flatten_pattern(feat)
                added = [_gp_trsf_to_si(trsf) for trsf in placements]
        except Exception:
            continue
        if added:
            added_any = True
            mats.extend(added)
    extra = named if added_any else set()
    return _dedupe_matrices(mats), extra


def _mirror_matrices(evaluator, part, node, seed_name):
    from kenforma.part.feature_names import resolve_feature

    feat_name = (node.params or {}).get('feature')
    seed_node = (
        resolve_feature(part, feat_name, owner=node) if feat_name else None)
    if seed_node is not None and seed_node.kind in (
            'pattern_linear', 'pattern_circular'):
        _shape, _add, placements = evaluator._flatten_pattern(seed_node)
    else:
        from OCC.Core.gp import gp_Trsf
        placements = [gp_Trsf()]
    reflect = evaluator._mirror_trsf(node.params or {})
    return [_gp_trsf_to_si(reflect.Multiplied(item)) for item in placements]


def _chain_ends_at(part, node, seed_name, resolve_feature, kinds) -> bool:
    current = node
    seen = set()
    while current is not None and current.kind in kinds:
        if id(current) in seen:
            return False
        seen.add(id(current))
        feat_name = (current.params or {}).get('feature')
        current = (
            resolve_feature(part, feat_name, owner=current)
            if feat_name else None)
    return current is not None and current.name == seed_name


def _gp_trsf_to_si(trsf) -> np.ndarray:
    """4×4 SI metres. OCC translations are millimetres."""
    matrix = np.eye(4, dtype=float)
    for i in range(3):
        for j in range(3):
            matrix[i, j] = float(trsf.Value(i + 1, j + 1))
        matrix[i, 3] = float(trsf.Value(i + 1, 4)) * 0.001
    return matrix


def _dedupe_matrices(mats):
    seen = set()
    out = []
    for matrix in mats:
        key = tuple(np.round(np.asarray(matrix, dtype=float).ravel(), 9))
        if key in seen:
            continue
        seen.add(key)
        out.append(np.asarray(matrix, dtype=float))
    return out


def _part_pose(part) -> np.ndarray:
    pose = getattr(part, '_pose', None)
    if pose is None:
        return np.eye(4, dtype=float)
    return np.asarray(pose, dtype=float)


def _world_matrix(part, placement) -> np.ndarray:
    """``T_pose @ T_placement`` in SI metres."""
    T_pl = np.eye(4, dtype=float) if placement is None else np.asarray(
        placement, dtype=float)
    T_pose = _part_pose(part)
    if np.allclose(T_pose, np.eye(4)):
        return T_pl
    return T_pose @ T_pl


def _apply_world(part, meshes, placement=None):
    matrix = _world_matrix(part, placement)
    if np.allclose(matrix, np.eye(4)):
        return list(meshes)
    return [
        _transformed_overlay_mesh(mesh, matrix[:3, :3], matrix[:3, 3])
        for mesh in meshes
    ]
