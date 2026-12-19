"""CLI subcommands for Issue #70: `kenforma reverse-engineer` and `kenforma render`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def register_issue70_subparsers(subparsers: Any) -> None:
    """Register `reverse-engineer` and `render` subcommands on the CLI parser."""
    re_parser = subparsers.add_parser(
        "reverse-engineer",
        help="Reverse-engineer a mesh hull (.glb/.stl/.obj) into manufacturable sheet-metal panels",
    )
    re_parser.add_argument("hull", help="Path to input mesh hull (.glb, .stl, .obj)")
    re_parser.add_argument(
        "--split",
        default=None,
        help="Optional JSON file specifying cut_curves and/or alignment frame (wheelbase_x, track_y, floor_z)",
    )
    re_parser.add_argument(
        "--out",
        required=True,
        help="Output directory for panel report JSON, DXF pack, and optional STEP",
    )
    re_parser.add_argument("--thickness", type=float, default=1.2, help="Sheet thickness in mm (default: 1.2)")
    re_parser.add_argument("--shutline-gap", type=float, default=3.0, help="Panel shutline gap in mm (default: 3.0)")
    re_parser.add_argument("--hem-return", type=float, default=8.0, help="Panel hem return in mm (default: 8.0)")
    re_parser.add_argument("--max-dev", type=float, default=1.5, help="Max allowed fit RMS deviation in mm (default: 1.5)")
    re_parser.add_argument("--yup-to-zup", action="store_true", help="Convert Y-up glTF/OBJ hull to Z-up CAD frame")
    re_parser.add_argument("--export-glb", action="store_true", help="Also export split panels to <out>/body_panels.glb")
    re_parser.add_argument("--json", action="store_true", help="Print JSON summary to stdout")

    render_parser = subparsers.add_parser(
        "render",
        help="Headless multi-view render and optional silhouette/edge overlay diff against a reference photo",
    )
    render_parser.add_argument("part", help="Path to .kenforma part file")
    render_parser.add_argument(
        "--views",
        default="front_34,side,rear_34",
        help="Comma-separated camera views (default: front_34,side,rear_34)",
    )
    render_parser.add_argument("--overlay", default=None, help="Optional reference image (.png/.jpg) for silhouette diff")
    render_parser.add_argument(
        "--mode",
        choices=("silhouette", "shaded_edges"),
        default="silhouette",
        help="Comparison mode: silhouette or shaded_edges (default: silhouette)",
    )
    render_parser.add_argument(
        "--include-interior-edges",
        action="store_true",
        help="Score interior crease/recess edges in addition to outer silhouette",
    )
    render_parser.add_argument(
        "--no-tight-crop",
        action="store_true",
        help="Disable tight-crop bounding alignment on padded reference images",
    )
    render_parser.add_argument("--out", default=None, help="Output PNG path for rendered view or diff overlay")
    render_parser.add_argument("--metrics-json", default=None, help="Optional JSON path for silhouette diff metrics")


def _load_split_config(split_path: str | None) -> tuple[Any, dict[str, Any]]:
    if not split_path:
        return None, {}
    raw = json.loads(Path(split_path).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        cuts = raw.get("cut_curves", raw.get("cuts"))
        return cuts, raw
    return raw, {}


def run_reverse_engineer_subcommand(args: argparse.Namespace) -> int:
    """Execute `kenforma reverse-engineer` and write panel report + DXF pack."""
    from kenforma.sheet_metal.from_hull import MasterHull

    hull_path = Path(args.hull)
    if not hull_path.is_file():
        print(f"error: hull mesh not found: {hull_path}")
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    cut_curves, cfg = _load_split_config(args.split)

    hull = MasterHull.from_mesh(hull_path, yup_to_zup=bool(getattr(args, "yup_to_zup", False)))
    if "wheelbase_x" in cfg and "track_y" in cfg:
        hull = hull.align_to_frame(
            wheelbase_x=cfg["wheelbase_x"],
            track_y=cfg["track_y"],
            floor_z=cfg.get("floor_z", 0.0),
        )

    panels = hull.split_panels(
        cut_curves=cut_curves,
        shutline_gap=float(args.shutline_gap),
        hem_return=float(args.hem_return),
    )
    fit_report = panels.fit_manufacturable(
        thickness=float(args.thickness),
        max_deviation_mm=float(args.max_dev),
        build_occ=False,
    )
    dxf_paths = panels.export_dxf_pack(out_dir / "dxf")
    report_path = panels.write_report_json(out_dir / "panel_report.json")
    glb_path_str: str | None = None
    if getattr(args, "export_glb", False):
        glb_path = panels.export_glb(out_dir / "body_panels.glb")
        glb_path_str = str(glb_path)

    summary = {
        "ok": True,
        "hull": str(hull_path),
        "out_dir": str(out_dir),
        "panel_count": len(panels.panels),
        "max_rms_deviation_mm": float(fit_report.max_deviation_mm),
        "all_within_tolerance": bool(fit_report.all_within_tolerance),
        "report_json": str(report_path),
        "dxf_files": {k: str(v) for k, v in dxf_paths.items()},
        "glb_path": glb_path_str,
    }
    if getattr(args, "json", False):
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        print(
            f"Reverse-engineered {summary['panel_count']} panels "
            f"(max RMS dev {summary['max_rms_deviation_mm']:.3f} mm) -> {out_dir}"
        )
    return 0


def _save_rgb_png(rgb: Any, path: Path) -> None:
    import struct
    import zlib

    import numpy as np

    arr = np.asarray(rgb, dtype=np.uint8)
    h, w, _ = arr.shape
    raw = b"".join(b"\x00" + arr[y].tobytes() for y in range(h))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def run_render_subcommand(args: argparse.Namespace) -> int:
    """Execute `kenforma render` with optional `--overlay`, `--out`, and `--metrics-json`."""
    from kenforma.gpu.silhouette_diff import compare_part_silhouette, render_part_views
    from kenforma.runner import KenformaRunner

    part_path = Path(args.part)
    if not part_path.is_file():
        print(f"error: part file not found: {part_path}")
        return 2

    res = KenformaRunner().run(str(part_path))
    if not res.success or res.part is None:
        print(f"error: failed to build part: {'; '.join(res.errors or ['unknown error'])}")
        return 1

    from kenforma.export._step.errors import FeatureBuildError

    views = tuple(v.strip() for v in str(args.views).split(",") if v.strip()) or ("front_34",)
    try:
        if args.overlay:
            mode = str(getattr(args, "mode", "silhouette"))
            include_interior = bool(getattr(args, "include_interior_edges", False))
            tight_crop = not bool(getattr(args, "no_tight_crop", False))
            report = compare_part_silhouette(
                res.part,
                args.overlay,
                views=views,
                overlay_out=args.out,
                metrics_json=args.metrics_json,
                use_occ=True,
                mode=mode,
                include_interior_edges=include_interior,
                tight_crop_reference=tight_crop,
                propagate_build_errors=True,
            )
            payload = {
                "ok": True,
                "part": str(part_path),
                "views": list(views),
                "mode": mode,
                "include_interior_edges": include_interior,
                "tight_crop_reference": tight_crop,
                "iou": float(report.iou),
                "chamfer_edge_px": float(report.chamfer_edge_px),
                "max_contour_err_mm": float(report.max_contour_err_mm),
                "interior_edge_chamfer_px": float(report.interior_edge_chamfer_px),
                "interior_edge_f1": float(report.interior_edge_f1),
                "composite_score": float(report.composite_score),
                "overlay_path": report.overlay_path,
                "metrics_json_path": report.metrics_json_path,
            }
        else:
            rendered = render_part_views(
                res.part, views=views, use_occ=True, propagate_build_errors=True
            )
            out_path_str: str | None = None
            if args.out and views:
                first_rgb = rendered[views[0]].rgb
                out_p = Path(args.out)
                _save_rgb_png(first_rgb, out_p)
                out_path_str = str(out_p)
            payload = {
                "ok": True,
                "part": str(part_path),
                "views": list(views),
                "rendered_views": {
                    k: {"shape": list(v.rgb.shape), "mm_per_px": float(v.mm_per_px)}
                    for k, v in rendered.items()
                },
                "out_path": out_path_str,
            }
            if args.metrics_json:
                mp = Path(args.metrics_json)
                mp.parent.mkdir(parents=True, exist_ok=True)
                mp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    except FeatureBuildError as exc:
        err_payload = {
            "ok": False,
            "part": str(part_path),
            "error": str(exc),
        }
        if args.metrics_json:
            mp = Path(args.metrics_json)
            mp.parent.mkdir(parents=True, exist_ok=True)
            mp.write_text(json.dumps(err_payload, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps(err_payload, indent=2, sort_keys=True))
        return 1

    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0
