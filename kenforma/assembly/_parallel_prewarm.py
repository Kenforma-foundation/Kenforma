"""Parallel cold unique-part pre-warm for large Kenforma assemblies.

Before an assembly executes its serial ``Assembly.insert()`` /
``insert_assembly()`` sequence on a cold cache, :func:`discover_assembly_part_paths`
statically discovers literal ``.kenforma`` part files referenced by the assembly
(and its direct subassemblies), and :func:`prewarm_assembly_parts` evaluates
the cold unique parts in parallel via ``ThreadPoolExecutor``, populating both
the active ``run_memo_scope()`` nested-run cache and the HMAC-signed on-disk
part cache (``kenforma.assembly._part_disk_cache``).

Env controls:
- ``KENFORMA_PARALLEL_PREWARM=0`` (or ``false``/``no``/``off``) disables pre-warm.
- Also disabled automatically when ``KENFORMA_INSERT_MEMO=0`` or
  ``KENFORMA_DISABLE_RUN_MEMO=1``.

Zero eager OCC, PyQt6, or SymPy imports at module load.
"""

from __future__ import annotations

import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
from typing import Any, Optional, Sequence

PARALLEL_PREWARM_ENV = 'KENFORMA_PARALLEL_PREWARM'
_MAX_DISCOVERY_DEPTH = 2


def parallel_prewarm_enabled() -> bool:
    """True unless disabled by ``KENFORMA_PARALLEL_PREWARM=0`` or run-memo opt-out."""
    from kenforma.assembly.insert_memo import run_memo_enabled

    if not run_memo_enabled():
        return False
    raw = os.environ.get(PARALLEL_PREWARM_ENV, '1').strip().lower()
    return raw not in {'0', 'false', 'no', 'off'}


def _looks_like_assembly_source(source: str) -> bool:
    return (
        'Assembly(' in source
        or '.insert(' in source
        or '.insert_assembly(' in source
    )


def _extract_literal_kenforma_refs(source: str) -> tuple[list[str], list[str]]:
    """Return ``(part_refs, subassembly_refs)`` literal ``.kenforma`` paths from AST.

    Skips ``.insert(...)`` calls that pass ``parameters=`` or ``context=`` since
    those require parent-supplied bindings to execute standalone.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return [], []

    part_refs: list[str] = []
    sub_refs: list[str] = []
    seen_parts: set[str] = set()
    seen_subs: set[str] = set()
    skipped_consts: set[int] = set()

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        attr = func.attr if isinstance(func, ast.Attribute) else ''
        if attr not in ('insert', 'insert_assembly'):
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant):
            continue
        val = node.args[0].value
        if not isinstance(val, str) or not val.endswith('.kenforma'):
            continue
        kw_names = {kw.arg for kw in node.keywords if kw.arg}
        if 'parameters' in kw_names or 'context' in kw_names:
            skipped_consts.add(id(node.args[0]))
            continue
        if attr == 'insert_assembly':
            if val not in seen_subs:
                seen_subs.add(val)
                sub_refs.append(val)
        else:
            if val not in seen_parts:
                seen_parts.add(val)
                part_refs.append(val)

    # Also pick up standalone string literals ending in '.kenforma' (e.g. table-driven
    # part lists) that were not explicitly skipped as parameterized/context inserts.
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.endswith('.kenforma')
            and id(node) not in skipped_consts
        ):
            val = node.value
            if val not in seen_parts and val not in seen_subs:
                seen_parts.add(val)
                part_refs.append(val)

    return part_refs, sub_refs


def _resolve_ref(base_dir: Path, raw_ref: str) -> Optional[Path]:
    p = Path(raw_ref)
    if not p.is_absolute():
        p = base_dir / p
    try:
        resolved = p.resolve()
    except OSError:
        return None
    return resolved if resolved.is_file() else None


def discover_assembly_part_paths(
    assembly_path: str | Path,
    *,
    max_depth: int = _MAX_DISCOVERY_DEPTH,
) -> list[Path]:
    """Statically discover unique ``.kenforma`` part files referenced by an assembly.

    Walks ``assembly_path`` and up to ``max_depth`` levels of referenced
    subassemblies without executing any Python code. Returns resolved
    ``.kenforma`` part paths in deterministic discovery order (excluding
    assembly/subassembly files themselves).
    """
    try:
        root = Path(assembly_path).resolve()
    except OSError:
        return []
    if not root.is_file():
        return []

    visited_files: set[Path] = {root}
    discovered_parts: list[Path] = []
    seen_parts: set[Path] = set()

    def _scan(file_path: Path, depth: int) -> None:
        try:
            src = file_path.read_text(encoding='utf-8')
        except OSError:
            return
        if not _looks_like_assembly_source(src):
            return
        part_refs, sub_refs = _extract_literal_kenforma_refs(src)
        base_dir = file_path.parent

        for raw in sub_refs:
            resolved = _resolve_ref(base_dir, raw)
            if resolved is None or resolved in visited_files:
                continue
            visited_files.add(resolved)
            if depth < max_depth:
                _scan(resolved, depth + 1)

        for raw in part_refs:
            resolved = _resolve_ref(base_dir, raw)
            if resolved is None or resolved == root or resolved in seen_parts:
                continue
            try:
                child_src = resolved.read_text(encoding='utf-8')
            except OSError:
                continue
            if _looks_like_assembly_source(child_src):
                if resolved not in visited_files and depth < max_depth:
                    visited_files.add(resolved)
                    _scan(resolved, depth + 1)
                continue
            seen_parts.add(resolved)
            discovered_parts.append(resolved)

    _scan(root, 0)
    return discovered_parts


def prewarm_assembly_parts(
    part_paths: Sequence[str | Path],
    *,
    runner: Any = None,
    nested_cache: Optional[dict] = None,
    max_workers: Optional[int] = None,
) -> int:
    """Evaluate cold unique ``.kenforma`` part files in parallel.

    Filters out paths already present in ``nested_cache`` or the on-disk part
    cache, builds the remaining cold paths via ``ThreadPoolExecutor`` (when
    ``len(cold_paths) >= 2``), and stores successful ``Part`` results into both
    ``nested_cache`` and ``_part_disk_cache`` on the calling thread.

    Returns the number of parts newly built and cached.
    """
    if not parallel_prewarm_enabled():
        return 0

    from kenforma.assembly._part_disk_cache import (
        _get_or_create_hmac_key,
        compute_part_disk_cache_key,
        load_part_snapshot,
        part_disk_cache_enabled,
        save_part_snapshot,
        sha256_file,
    )
    from kenforma.assembly.insert_memo import (
        current_nested_run_cache,
        nested_run_cache_key,
        runner_fingerprint,
    )
    from kenforma.parameters import current_param_overrides
    from kenforma.runner import KenformaRunner

    if runner is None:
        runner = KenformaRunner()
    if nested_cache is None:
        nested_cache = current_nested_run_cache()

    disk_on = part_disk_cache_enabled()
    if disk_on:
        # Ensure HMAC key exists on the main thread before spawning workers.
        _get_or_create_hmac_key(create=True)

    child_runner = KenformaRunner(
        solver_config=getattr(runner, '_solver_config', None),
        solve_sketches=getattr(runner, '_solve_sketches', True),
        solve_assembly=True,
        build_idle_sketches=getattr(runner, '_build_idle_sketches', False),
    )
    active_params = current_param_overrides() or None
    rfp = runner_fingerprint(child_runner)

    # Deduplicate and filter to truly cold paths.
    cold_jobs: list[tuple[Path, Optional[tuple], Optional[str]]] = []
    seen: set[Path] = set()
    for raw_path in part_paths:
        try:
            resolved = Path(raw_path).resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)

        c_key = nested_run_cache_key(child_runner, str(resolved))
        if nested_cache is not None and c_key is not None and c_key in nested_cache:
            continue

        d_key: Optional[str] = None
        if disk_on:
            src_sha = sha256_file(resolved)
            d_key = compute_part_disk_cache_key(
                resolved,
                source_sha256=src_sha,
                parameters=None,
                params=active_params,
                configuration=None,
                runner_fp=rfp,
            )
            if d_key is not None and load_part_snapshot(d_key) is not None:
                continue

        cold_jobs.append((resolved, c_key, d_key))

    if len(cold_jobs) < 2:
        return 0

    if max_workers is None:
        workers = min(os.cpu_count() or 4, 8, len(cold_jobs))
    else:
        workers = max(1, min(int(max_workers), len(cold_jobs)))

    def _build_one(job: tuple[Path, Optional[tuple], Optional[str]]):
        path, c_key, d_key = job
        try:
            worker_runner = KenformaRunner(
                solver_config=getattr(child_runner, '_solver_config', None),
                solve_sketches=getattr(child_runner, '_solve_sketches', True),
                solve_assembly=True,
                build_idle_sketches=getattr(child_runner, '_build_idle_sketches', False),
            )
            res = worker_runner._run_body(str(path))
            return path, c_key, d_key, res
        except Exception:
            return path, c_key, d_key, None

    warmed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_build_one, job) for job in cold_jobs]
        for fut in as_completed(futures):
            try:
                path, c_key, d_key, res = fut.result()
            except Exception:
                continue
            if (
                res is None
                or not getattr(res, 'success', False)
                or getattr(res, 'part', None) is None
                or getattr(res, 'assembly', None) is not None
            ):
                continue
            if nested_cache is not None and c_key is not None:
                nested_cache[c_key] = res
            if d_key is not None and not res.errors:
                save_part_snapshot(
                    d_key,
                    res.part,
                    path,
                    errors=tuple(res.errors),
                    warnings=tuple(res.warnings),
                    classification=res.classification,
                    sketch_results=tuple(res.sketch_results),
                    idle_sketches=dict(res.idle_sketches),
                )
            warmed += 1

    return warmed


__all__ = [
    'PARALLEL_PREWARM_ENV',
    'discover_assembly_part_paths',
    'parallel_prewarm_enabled',
    'prewarm_assembly_parts',
]
