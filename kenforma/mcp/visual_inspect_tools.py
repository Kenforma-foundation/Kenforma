"""MCP visual inspection tools: ``inspect_part`` and ``render_annotated_views``.

Provides shaded multi-view PNGs with 2D projected named-face callouts and a
structured geometry summary in a single JSON-RPC tool call. Workspace-jailed
via ``WorkspaceJail``.

Zero eager OCC, PyQt6, OpenGL, or Pillow imports at module load.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Callable

from kenforma.render.annotated_views import (
    DEFAULT_VIEWS,
    inspect_part_visual,
    render_annotated_views,
)

VISUAL_INSPECT_TOOL_NAMES: tuple[str, ...] = (
    'inspect_part',
    'render_annotated_views',
)


def visual_inspect_tool_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for visual inspection tools."""
    return [
        {
            'name': 'inspect_part',
            'description': (
                'Build a workspace .kenforma part and return shaded multi-view PNGs '
                '(base64) with 2D named-face callout projections plus bbox, volume, '
                'mass, feature count, named faces, and B-Rep validity.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'views': {
                        'type': 'array',
                        'items': {'type': 'string'},
                        'default': list(DEFAULT_VIEWS),
                    },
                    'width': {'type': 'integer', 'default': 320},
                    'height': {'type': 'integer', 'default': 240},
                    'section_z_mm': {'type': ['number', 'null'], 'default': None},
                    'use_occ': {'type': 'boolean', 'default': True},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
        {
            'name': 'render_annotated_views',
            'description': (
                'Render shaded multi-view PNGs (iso, front, top, right, section_z) '
                'with projected 2D named-face callout labels for a workspace .kenforma part.'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'path': {'type': 'string'},
                    'views': {
                        'type': 'array',
                        'items': {'type': 'string'},
                        'default': list(DEFAULT_VIEWS),
                    },
                    'width': {'type': 'integer', 'default': 320},
                    'height': {'type': 'integer', 'default': 240},
                    'section_z_mm': {'type': ['number', 'null'], 'default': None},
                    'use_occ': {'type': 'boolean', 'default': True},
                },
                'required': ['path'],
                'additionalProperties': False,
            },
        },
    ]


def _clamp_dim(val: Any, default: int) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        return default
    return max(64, min(1024, n))


def _coerce_views(raw: Any) -> tuple[str, ...]:
    if not raw:
        return DEFAULT_VIEWS
    if isinstance(raw, str):
        parts = tuple(v.strip().lower() for v in raw.split(',') if v.strip())
        return parts or DEFAULT_VIEWS
    if isinstance(raw, (list, tuple)):
        parts = tuple(str(v).strip().lower() for v in raw if str(v).strip())
        return parts or DEFAULT_VIEWS
    return DEFAULT_VIEWS


def _load_part(
    jail: Any,
    run_file: Callable[[Path], Any],
    args: dict[str, Any],
) -> tuple[Any | None, Any | None, dict[str, Any] | None]:
    path = jail.resolve(args['path'])
    if not path.is_file():
        return None, None, {'ok': False, 'error': f'File not found: {path.name}'}
    res = run_file(path)
    if not res.success or res.part is None:
        return None, res, {
            'ok': False,
            'error': 'File did not build a Part',
            'errors': [str(e) for e in (getattr(res, 'errors', ()) or ())],
            'warnings': [str(w) for w in (getattr(res, 'warnings', ()) or ())],
        }
    return res.part, res, None


def visual_inspect_dispatch(
    *,
    jail: Any,
    run_file: Callable[[Path], Any],
    allow_occ: bool = False,
) -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return MCP tool handlers for ``inspect_part`` and ``render_annotated_views``."""

    def _handle_inspect_part(args: dict[str, Any]) -> dict[str, Any]:
        part, res, err = _load_part(jail, run_file, args)
        if err is not None:
            return err
        views = _coerce_views(args.get('views'))
        width = _clamp_dim(args.get('width', 320), 320)
        height = _clamp_dim(args.get('height', 240), 240)
        section_z = args.get('section_z_mm')
        section_z_mm = float(section_z) if section_z is not None else None
        use_occ = bool(args.get('use_occ', True)) and bool(allow_occ)
        report = inspect_part_visual(
            part,
            views=views,
            width=width,
            height=height,
            use_occ=use_occ,
            section_z_mm=section_z_mm,
            warnings=[str(w) for w in (getattr(res, 'warnings', ()) or ())],
            errors=[str(e) for e in (getattr(res, 'errors', ()) or ())],
        )
        return {'ok': True, **report.to_dict()}

    def _handle_render_annotated_views(args: dict[str, Any]) -> dict[str, Any]:
        part, _res, err = _load_part(jail, run_file, args)
        if err is not None:
            return err
        views = _coerce_views(args.get('views'))
        width = _clamp_dim(args.get('width', 320), 320)
        height = _clamp_dim(args.get('height', 240), 240)
        section_z = args.get('section_z_mm')
        section_z_mm = float(section_z) if section_z is not None else None
        use_occ = bool(args.get('use_occ', True)) and bool(allow_occ)
        png_map, labels_map, bbox_mm, used_occ = render_annotated_views(
            part,
            views=views,
            width=width,
            height=height,
            use_occ=use_occ,
            section_z_mm=section_z_mm,
        )
        return {
            'ok': True,
            'views_base64': {k: base64.b64encode(v).decode('ascii') for k, v in png_map.items()},
            'face_labels_2d': labels_map,
            'bbox_mm': bbox_mm,
            'used_occ': used_occ,
        }

    return {
        'inspect_part': _handle_inspect_part,
        'render_annotated_views': _handle_render_annotated_views,
        'kenforma_inspect_part': _handle_inspect_part,
        'kenforma_render_annotated_views': _handle_render_annotated_views,
    }


__all__ = [
    'VISUAL_INSPECT_TOOL_NAMES',
    'visual_inspect_dispatch',
    'visual_inspect_tool_definitions',
]
