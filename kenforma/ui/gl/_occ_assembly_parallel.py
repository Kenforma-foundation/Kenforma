"""Parallel cold OCC tessellation & pre-OCC instance prediction for assemblies.

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from typing import Any, Callable, Sequence

from kenforma.ui.gl._viewport_mesh_disk_cache import (
    _occ_available_cached,
    has_angled_datum_cut_extrude,
    should_route_complex_leaf_to_occ,
)


def _instance_hidden(obj: Any) -> bool:
    if getattr(obj, 'visible', True) is False:
        return True
    return bool(getattr(obj, 'hidden', False))


def _instance_alpha(obj: Any) -> float:
    try:
        val = float(getattr(obj, 'transparency', 1.0))
    except (TypeError, ValueError):
        return 1.0
    if val < 0.0:
        return 0.0
    if val > 1.0:
        return 1.0
    return val


def iter_all_assembly_leaves_with_visibility(
    assembly: Any,
    _prefix: str = '',
    _parent_hidden: bool = False,
    _parent_alpha: float = 1.0,
):
    """Yield ``(qualified_name, instance, hidden, alpha)`` for every non-suppressed leaf.

    Propagates ancestor subassembly ``hidden`` / ``visible`` and ``transparency``
    flags down to all descendant leaves.
    """
    for inst in getattr(assembly, 'instances', ()) or ():
        if inst is None or getattr(inst, 'part', None) is None:
            continue
        if bool(getattr(inst, 'suppressed', False)):
            continue
        raw = str(getattr(inst, 'name', '') or '')
        qual = f'{_prefix}.{raw}' if (_prefix and raw and not raw.startswith(f'{_prefix}.')) else (raw or _prefix)
        eff_hidden = _parent_hidden or _instance_hidden(inst)
        eff_alpha = min(_parent_alpha, _instance_alpha(inst))
        yield qual, inst, eff_hidden, eff_alpha
    for nested in getattr(assembly, 'subassemblies', ()) or ():
        if bool(getattr(nested, 'suppressed', False)):
            continue
        child = getattr(nested, 'assembly', None)
        if child is None:
            continue
        sname = str(getattr(nested, 'name', '') or '')
        nxt = f'{_prefix}.{sname}' if (_prefix and sname and not sname.startswith(f'{_prefix}.')) else (sname or _prefix)
        sub_hidden = _parent_hidden or _instance_hidden(nested)
        sub_alpha = min(_parent_alpha, _instance_alpha(nested))
        yield from iter_all_assembly_leaves_with_visibility(
            child, nxt, sub_hidden, sub_alpha,
        )


def iter_visible_assembly_leaves(assembly: Any, _prefix: str = ''):
    """Yield ``(qualified_name, instance)`` for every active visible leaf in ``assembly``."""
    for qual, inst, hidden, _alpha in iter_all_assembly_leaves_with_visibility(assembly, _prefix):
        if not hidden:
            yield qual, inst


def predict_assembly_occ_instances(assembly: Any) -> frozenset[str]:
    """Return instance names guaranteed to route to OCC before the first SDF compile."""
    leaves = list(iter_visible_assembly_leaves(assembly))
    if not leaves:
        return frozenset()
    multi = len(leaves) > 1
    predicted: set[str] = set()
    for idx, (qual_name, inst) in enumerate(leaves):
        part = getattr(inst, 'part', None)
        if part is None:
            continue
        raw_name = str(getattr(inst, 'name', None) or f'instance{idx}')
        inst_name = qual_name or raw_name
        has_native_mesh = any(
            not bool(getattr(f, 'suppressed', False))
            and getattr(f, 'kind', None) in ('import_step', 'subd_hull')
            for f in (getattr(part, 'features', ()) or ())
        )
        if (
            has_native_mesh
            or (multi and should_route_complex_leaf_to_occ(inst, part))
            or (_occ_available_cached() and has_angled_datum_cut_extrude(part))
        ):
            predicted.add(inst_name)
    return frozenset(predicted)


def tessellate_unique_parts_parallel(
    work_items: Sequence[tuple[str, Any, Any, str, float]],
    *,
    tessellate_fn: Callable[..., Any],
) -> dict[tuple[str, float], Any]:
    """Deduplicate unique ``(content_key, defl)`` parts and tessellate in parallel.

    ``work_items`` elements are ``(inst_name, inst, part, content_key, defl_mm)``.
    Returns ``{(content_key, round(defl_mm, 4)): ViewportOccMesh | None}`` with
    safe serial fallback if the thread pool cannot be created.
    """
    unique_jobs: dict[tuple[str, float], tuple[Any, float]] = {}
    for _inst_name, _inst, part, content_key, defl in work_items:
        ckey = (content_key, round(float(defl), 4))
        if ckey not in unique_jobs:
            unique_jobs[ckey] = (part, float(defl))

    if not unique_jobs:
        return {}
    if len(unique_jobs) == 1:
        (ckey, (part, defl)), = unique_jobs.items()
        return {ckey: tessellate_fn(part, linear_deflection_mm=defl)}

    max_workers = min(4, len(unique_jobs), max(1, os.cpu_count() or 2))
    results: dict[tuple[str, float], Any] = {}
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                ckey: pool.submit(tessellate_fn, part, linear_deflection_mm=defl)
                for ckey, (part, defl) in unique_jobs.items()
            }
            for ckey, fut in futures.items():
                try:
                    results[ckey] = fut.result()
                except Exception:
                    results[ckey] = None
        for ckey, (part, defl) in unique_jobs.items():
            if results.get(ckey) is None:
                try:
                    results[ckey] = tessellate_fn(part, linear_deflection_mm=defl)
                except Exception:
                    results[ckey] = None
    except Exception:
        for ckey, (part, defl) in unique_jobs.items():
            try:
                results[ckey] = tessellate_fn(part, linear_deflection_mm=defl)
            except Exception:
                results[ckey] = None
    return results
