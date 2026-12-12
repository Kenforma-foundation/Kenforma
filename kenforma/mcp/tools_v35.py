"""Pure-Python sandboxed MCP v35 tools (Issue #70 — 206 -> 209 Tools!).

Exposes 3 deterministic, zero-OCC MCP tools for reverse-engineering, silhouette
comparison, and creased Sub-D hull construction:
1. ``kenforma_reverse_engineer_hull``
2. ``kenforma_compare_silhouette_overlay``
3. ``kenforma_build_subd_crease_hull``

Zero OCC, PyQt6, OpenGL, or LLM/HTTP imports at module load.
"""

from __future__ import annotations

from typing import Any, Callable

TOOLS_V35_NAMES = (
    "kenforma_reverse_engineer_hull",
    "kenforma_compare_silhouette_overlay",
    "kenforma_build_subd_crease_hull",
)


def tools_v35_definitions() -> list[dict[str, Any]]:
    """MCP ``tools/list`` schema entries for the 3 Issue #70 tools."""
    return [
        {
            "name": "kenforma_reverse_engineer_hull",
            "description": (
                "Reverse-engineer a 3D mesh hull (vertices/faces or mesh path) into "
                "manufacturable sheet-metal panels with curvature classification and fit RMS error."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "vertices": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                    "faces": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
                    "thickness_mm": {"type": "number", "default": 1.2},
                    "shutline_gap_mm": {"type": "number", "default": 3.0},
                    "hem_return_mm": {"type": "number", "default": 8.0},
                    "max_deviation_mm": {"type": "number", "default": 1.5},
                },
                "required": ["vertices", "faces"],
            },
        },
        {
            "name": "kenforma_compare_silhouette_overlay",
            "description": (
                "Render a headless silhouette of a mesh/box proxy and compute IoU and "
                "Chamfer edge distance against a reference silhouette or self-check view."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "length_mm": {"type": "number", "default": 4800.0},
                    "width_mm": {"type": "number", "default": 1950.0},
                    "height_mm": {"type": "number", "default": 1650.0},
                    "view": {"type": "string", "default": "front_34"},
                },
            },
        },
        {
            "name": "kenforma_build_subd_crease_hull",
            "description": (
                "Subdivide a control cage with Catmull-Clark weighted edge creases "
                "and optional XZ symmetry, returning watertight mesh & crease telemetry."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "vertices": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                    "faces": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
                    "edge_creases": {"type": "array", "items": {"type": "array"}},
                    "subdivisions": {"type": "integer", "default": 2},
                    "symmetry_plane": {"type": "string"},
                },
                "required": ["vertices", "faces"],
            },
        },
    ]


def _tool_reverse_engineer_hull(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.sheet_metal.from_hull import MasterHull

    verts = np.asarray(args["vertices"], dtype=np.float64)
    faces = np.asarray(args["faces"], dtype=np.int32)
    hull = MasterHull.from_mesh((verts, faces))
    panels = hull.split_panels(
        shutline_gap=float(args.get("shutline_gap_mm", 3.0)),
        hem_return=float(args.get("hem_return_mm", 8.0)),
    )
    fit = panels.fit_manufacturable(
        thickness=float(args.get("thickness_mm", 1.2)),
        max_deviation_mm=float(args.get("max_deviation_mm", 1.5)),
        build_occ=False,
    )
    return {
        "ok": True,
        "panel_count": len(panels.panels),
        "panel_names": [p.name for p in panels.panels],
        "max_rms_deviation_mm": float(fit.max_deviation_mm),
        "all_within_tolerance": bool(fit.all_within_tolerance),
    }


def _tool_compare_silhouette_overlay(args: dict[str, Any]) -> dict[str, Any]:
    from kenforma.color import ColorRegistry
    from kenforma.gpu.silhouette_diff import compare_part_silhouette, render_part_views
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    length = float(args.get("length_mm", 4800.0))
    width = float(args.get("width_mm", 1950.0))
    height = float(args.get("height_mm", 1650.0))
    view = str(args.get("view", "front_34"))

    part = Part(
        name="silhouette_probe",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline(
            [
                (0.0 * mm, 0.0 * mm),
                (length * mm, 0.0 * mm),
                (length * mm, width * mm),
                (0.0 * mm, width * mm),
            ],
            name="outline",
        )
        return sk

    part.extrude(base_sk, depth=height * mm, name="Body")
    rendered = render_part_views(part, views=(view,), use_occ=False)
    ref_rgb = rendered[view].rgb
    report = compare_part_silhouette(part, ref_rgb, views=(view,), use_occ=False)
    return {
        "ok": True,
        "view": view,
        "iou": float(report.iou),
        "chamfer_edge_px": float(report.chamfer_edge_px),
        "max_contour_err_mm": float(report.max_contour_err_mm),
    }


def _tool_build_subd_crease_hull(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    from kenforma.geometry.subd_crease import subdivide_creased_catmull_clark

    verts = np.asarray(args["vertices"], dtype=np.float64)
    faces = [list(map(int, f)) for f in args["faces"]]
    creases: dict[tuple[int, int], float] = {}
    for entry in args.get("edge_creases") or ():
        u, v, w = int(entry[0]), int(entry[1]), float(entry[2])
        creases[(min(u, v), max(u, v))] = w
    sub = subdivide_creased_catmull_clark(
        verts,
        faces,
        edge_creases=creases,
        subdivisions=int(args.get("subdivisions", 2)),
        symmetry_plane=args.get("symmetry_plane"),
    )
    return {
        "ok": True,
        "n_vertices": int(sub.vertices.shape[0]),
        "n_faces": int(len(sub.faces)),
        "watertight": bool(sub.is_watertight),
    }


def tools_v35_dispatch() -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return dispatch map for the 3 Issue #70 MCP v35 tools."""
    return {
        "kenforma_reverse_engineer_hull": _tool_reverse_engineer_hull,
        "kenforma_compare_silhouette_overlay": _tool_compare_silhouette_overlay,
        "kenforma_build_subd_crease_hull": _tool_build_subd_crease_hull,
    }
