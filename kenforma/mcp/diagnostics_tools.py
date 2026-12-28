"""MCP tool schemas and handlers for actionable CAD recovery hints.

Exposes ``diagnose_part`` and ``diagnose_assembly`` with zero eager OCC,
PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from kenforma.diagnostics.recovery_hints import (
    diagnose_assembly_source,
    diagnose_part_source,
)

DIAGNOSTICS_TOOL_NAMES: tuple[str, ...] = (
    'diagnose_part',
    'diagnose_assembly',
)


def diagnostics_tool_definitions() -> list[dict[str, Any]]:
    """Return MCP ``tools/list`` definitions for diagnostics tools."""
    return [
        {
            'name': 'diagnose_part',
            'description': (
                'Analyze a .kenforma part file or source string and return structured JSON '
                'recovery hints (fillet max radius probe, boolean/cut diagnostics, sketch DOF '
                'and Pint unit fixes with ready-to-apply patch snippets).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'source': {'type': 'string', 'description': 'Inline .kenforma Python source.'},
                    'path': {'type': 'string', 'description': 'Path to a .kenforma file.'},
                    'use_occ': {'type': 'boolean', 'default': False},
                },
            },
        },
        {
            'name': 'diagnose_assembly',
            'description': (
                'Analyze a .kenforma assembly file or source string and return structured JSON '
                'recovery hints (pairwise clash penetration depth + unit separation vector, '
                'mate residuals, and child-part/sketch errors).'
            ),
            'inputSchema': {
                'type': 'object',
                'properties': {
                    'source': {'type': 'string', 'description': 'Inline assembly .kenforma source.'},
                    'path': {'type': 'string', 'description': 'Path to an assembly .kenforma file.'},
                },
            },
        },
    ]


def _load_source(args: dict[str, Any]) -> str:
    src = args.get('source')
    if isinstance(src, str) and src.strip():
        return src
    path = args.get('path')
    if isinstance(path, str) and path.strip():
        return Path(path).read_text(encoding='utf-8')
    raise ValueError("Provide either non-empty 'source' or 'path'.")


def handle_diagnose_part(args: dict[str, Any]) -> dict[str, Any]:
    """Execute ``diagnose_part`` and return a JSON-serializable report dict."""
    source = _load_source(args)
    use_occ = bool(args.get('use_occ', False))
    return diagnose_part_source(source, use_occ=use_occ).to_dict()


def handle_diagnose_assembly(args: dict[str, Any]) -> dict[str, Any]:
    """Execute ``diagnose_assembly`` and return a JSON-serializable report dict."""
    source = _load_source(args)
    return diagnose_assembly_source(source).to_dict()


def diagnostics_tool_handlers() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return mapping of diagnostics tool names to handler callables."""
    return {
        'diagnose_part': handle_diagnose_part,
        'diagnose_assembly': handle_diagnose_assembly,
    }


def dispatch_diagnostics_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Dispatch a diagnostics MCP tool call by name."""
    handlers = diagnostics_tool_handlers()
    if name not in handlers:
        raise KeyError(f'Unknown diagnostics tool {name!r}; expected one of {DIAGNOSTICS_TOOL_NAMES}')
    return handlers[name](dict(arguments or {}))
