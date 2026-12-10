"""
spikes/drawings/hidden_line_projection.py
==========================================
Drawings Spike 2 — OCC hidden-line projection (HLR).

The question
------------
The drawings module (docs/drawings-architecture.md) commits to a
pipeline that runs ``HLRBRep_Algo`` over OCC B-reps and classifies
the projected edges into visible/hidden × sharp/smooth categories.
Almost everything downstream depends on that working. This spike
validates it against four shipped STEP exports before any
production drawings code lands.

See hidden_line_projection_design.md (sibling file) for the full
design rationale, failure modes probed, predictions, and runtime
setup. This file is the spike code itself.

Pipeline per part
-----------------
1. Read STEP → TopoDS_Shape via STEPControl_Reader
2. Project → HLRBRep_Algo + axis-aligned HLRAlgo_Projector
3. Extract → HLRBRep_HLRToShape, four edge categories
4. Discretize → uniform parametric sampling, 32 segments/edge
5. Emit SVG → hand-written, Y14.2-flavoured styling

Output goes to spikes/drawings/hlr_spike_output/{part}_{view}.svg
plus a summary.txt with per-part edge counts and timing.

Not production code. Single file, no abstractions, no tests.
The findings sharpen the design; the code is incidental.

Run
---
Needs pythonocc-core installed (``conda install -c conda-forge
pythonocc-core``) and the STEP files from
``scripts/generate_step_round1.py`` already generated.

    python spikes/drawings/hidden_line_projection.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Optional


# ── Configuration ─────────────────────────────────────────────────────────────

# Parts to project + view direction. See design doc for rationale.
# Each tuple: (step_filename, output_suffix, view_direction)
# view_direction is the camera look-at direction in world coords; we project
# onto the plane perpendicular to it. Standard orthographic conventions:
#   top:   look down -Z, so direction = (0, 0, -1)
#   front: look toward +Y from -Y, so direction = (0, 1, 0)
#   side:  look toward +X from -X, so direction = (1, 0, 0)
# OCC's HLRAlgo_Projector wants the projection axis (the line of sight);
# we give it the direction the camera is looking AT the part.

CASES = [
    ('bracket',       'top',   (0.0, 0.0, -1.0)),
    ('coffee_mug',    'front', (0.0, 1.0,  0.0)),
    ('pipe_reducer',  'side',  (1.0, 0.0,  0.0)),
    ('b165_flange',   'top',   (0.0, 0.0, -1.0)),
]

# Where to find the STEP files (relative to repo root). The Round 1
# generator writes here by default.
STEP_INPUT_DIR = 'step_round1_output'

# Where this spike's SVGs go.
OUTPUT_DIR = 'spikes/drawings/hlr_spike_output'

# Edge sampling resolution.
EDGE_SAMPLES = 32

# SVG canvas. 6"x4" at 96 DPI = 576x384 px.
CANVAS_W_IN, CANVAS_H_IN = 6.0, 4.0
SVG_DPI = 96
MARGIN_IN = 0.5

# Y14.2-inspired line styles. Tuned for readability on screen rather
# than precise drafting compliance — the goal is "human can clearly
# see hidden lines at typical zoom levels."
#
# Pixels, not mm: at 96 DPI an "engineering thin line" of 0.35 mm
# would be ~1.3 px, but that's too thin for screen reading. Bumped
# to make visible lines 1.4 px and hidden lines 1.0 px — readable
# at default zoom and still maintaining the visible/hidden weight
# distinction (visible ≈ 1.4x hidden).
#
# Dash pattern '6 3' — 6 px on, 3 px off — is long enough to read
# as dashes rather than a fuzzy line.
LINE_STYLES = {
    'visible_sharp':   {'stroke': 'black',    'stroke_width': 1.4, 'dasharray': None},
    'visible_smooth':  {'stroke': '#222222',  'stroke_width': 1.0, 'dasharray': None},
    'visible_outline': {'stroke': 'black',    'stroke_width': 1.4, 'dasharray': None},
    'visible_curves':  {'stroke': '#222222',  'stroke_width': 1.0, 'dasharray': None},
    'visible_iso':     {'stroke': '#666666',  'stroke_width': 0.6, 'dasharray': None},
    'hidden_sharp':    {'stroke': '#111111',  'stroke_width': 1.0, 'dasharray': '6 3'},
    'hidden_smooth':   {'stroke': '#333333',  'stroke_width': 1.0, 'dasharray': '6 3'},
    'hidden_outline':  {'stroke': '#111111',  'stroke_width': 1.0, 'dasharray': '6 3'},
    'hidden_curves':   {'stroke': '#333333',  'stroke_width': 1.0, 'dasharray': '6 3'},
    'hidden_iso':      {'stroke': '#666666',  'stroke_width': 0.6, 'dasharray': '6 3'},
}


# ── OCC availability ──────────────────────────────────────────────────────────

def _check_occ() -> None:
    """Fail loudly if pythonocc-core isn't importable."""
    try:
        import OCC.Core.TopoDS  # noqa: F401
    except ImportError as exc:
        sys.exit(
            "pythonocc-core is required for this spike.\n"
            "Install with: conda install -c conda-forge pythonocc-core\n"
            f"Underlying error: {exc}"
        )


def _repo_root() -> Path:
    """Locate kenforma repo root from this script's location."""
    script = Path(__file__).resolve()
    # spikes/drawings/hidden_line_projection.py → repo root is two parents up
    candidate = script.parent.parent.parent
    if (candidate / 'kenforma').is_dir() and (candidate / 'examples').is_dir():
        return candidate
    raise SystemExit(f"Could not locate kenforma repo root from {script}")


# ── STEP read ─────────────────────────────────────────────────────────────────

def read_step(path: Path):
    """Read a STEP file and return its shape (single TopoDS_Shape).

    For multi-root STEP files (common when kenforma exports a part as
    a compound of multiple solids — e.g. a flange + its bolt-hole
    pattern), all transferred roots are wrapped in a fresh
    ``TopoDS_Compound``. For single-root files, ``OneShape()`` works
    fine — but we use the same compound path for both to keep things
    uniform.

    Raises RuntimeError if reading fails or no shapes are present.
    """
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    reader = STEPControl_Reader()
    status = reader.ReadFile(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f"STEPControl_Reader.ReadFile failed for {path}, status={status}")

    n_roots = reader.NbRootsForTransfer()
    if n_roots == 0:
        raise RuntimeError(f"No transferable roots in {path}")

    # Transfer everything, then iterate the per-root shapes and combine
    # into a single compound. ``TransferRoot(i)`` (1-indexed) transfers
    # one root and returns whether it succeeded; the resulting shape is
    # accessed via ``Shape(i)``.
    builder = BRep_Builder()
    combined = TopoDS_Compound()
    builder.MakeCompound(combined)

    n_added = 0
    for i in range(1, n_roots + 1):
        ok = reader.TransferRoot(i)
        if not ok:
            continue
        shp = reader.Shape(i)
        if shp is None or shp.IsNull():
            continue
        builder.Add(combined, shp)
        n_added += 1

    if n_added == 0:
        raise RuntimeError(
            f"No shapes transferred from {path} "
            f"(had {n_roots} roots, but none yielded non-null shapes)"
        )
    return combined


# ── Shape diagnostics ─────────────────────────────────────────────────────────

def describe_shape(shape) -> str:
    """Return a short human-readable summary of a TopoDS_Shape: count
    of solids/shells/faces/edges/vertices and the bounding box.
    Diagnostic only — for spotting empty or degenerate shapes."""
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import (
        TopAbs_SOLID, TopAbs_SHELL, TopAbs_FACE,
        TopAbs_EDGE, TopAbs_VERTEX,
    )
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    def _count(typ):
        explorer = TopExp_Explorer(shape, typ)
        n = 0
        while explorer.More():
            n += 1
            explorer.Next()
        return n

    n_solid  = _count(TopAbs_SOLID)
    n_shell  = _count(TopAbs_SHELL)
    n_face   = _count(TopAbs_FACE)
    n_edge   = _count(TopAbs_EDGE)
    n_vertex = _count(TopAbs_VERTEX)

    bbox = Bnd_Box()
    try:
        brepbndlib.Add(shape, bbox)
        if bbox.IsVoid():
            bbox_str = "void"
        else:
            xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
            bbox_str = (f"x=[{xmin:.3f},{xmax:.3f}] "
                        f"y=[{ymin:.3f},{ymax:.3f}] "
                        f"z=[{zmin:.3f},{zmax:.3f}]")
    except Exception as e:
        bbox_str = f"bbox error: {e}"

    return (f"solids={n_solid} shells={n_shell} faces={n_face} "
            f"edges={n_edge} verts={n_vertex} bbox=[{bbox_str}]")


# ── HLR projection ────────────────────────────────────────────────────────────

def project(shape, look_dir: tuple[float, float, float]):
    """Run HLR on ``shape`` projecting along ``look_dir``.

    Returns the populated HLRBRep_HLRToShape object, from which the
    caller pulls the four edge-category compounds.
    """
    from OCC.Core.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
    from OCC.Core.HLRAlgo import HLRAlgo_Projector
    from OCC.Core.gp import gp_Ax2, gp_Pnt, gp_Dir

    # The projector is defined by an Ax2 (right-handed coord system) at the
    # origin, with its Z axis along the look direction. OCC projects to the
    # XY plane of that Ax2 — i.e. the plane perpendicular to look_dir.
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*look_dir))
    projector = HLRAlgo_Projector(ax2)

    algo = HLRBRep_Algo()
    algo.Add(shape)
    algo.Projector(projector)
    algo.Update()
    algo.Hide()

    return HLRBRep_HLRToShape(algo)


def extract_edges(hlr_to_shape) -> dict:
    """Pull every HLR edge category separately for diagnostic purposes.

    OCC's HLRBRep_HLRToShape exposes ten edge categories (per the OCCT
    docs and pythonocc's own TopologyUtils.py):

      VCompound        - visible sharp edges (C0 only)
      Rg1LineVCompound - visible smooth edges (G1 continuity)
      RgNLineVCompound - visible curves on surfaces (sewn)
      OutLineVCompound - visible silhouettes (e.g. cylinder side seen edge-on)
      IsoLineVCompound - visible isoparameters
      HCompound        - hidden sharp edges
      Rg1LineHCompound - hidden smooth edges
      RgNLineHCompound - hidden curves on surfaces
      OutLineHCompound - hidden silhouettes
      IsoLineHCompound - hidden isoparameters

    For a "complete image" the visible and hidden buckets are
    unions of (sharp + smooth + outline) — RgN and IsoLine are
    typically rendering-helper categories, not drawing edges.

    Returns a dict with all categories so we can see exactly what
    HLR is producing for each part.
    """
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopoDS import topods

    def _iter_edges(compound):
        if compound is None or compound.IsNull():
            return
        explorer = TopExp_Explorer(compound, TopAbs_EDGE)
        while explorer.More():
            yield topods.Edge(explorer.Current())
            explorer.Next()

    categories = {}
    for name, method in [
        ('visible_sharp',     'VCompound'),
        ('visible_smooth',    'Rg1LineVCompound'),
        ('visible_curves',    'RgNLineVCompound'),
        ('visible_outline',   'OutLineVCompound'),
        ('visible_iso',       'IsoLineVCompound'),
        ('hidden_sharp',      'HCompound'),
        ('hidden_smooth',     'Rg1LineHCompound'),
        ('hidden_curves',     'RgNLineHCompound'),
        ('hidden_outline',    'OutLineHCompound'),
        ('hidden_iso',        'IsoLineHCompound'),
    ]:
        try:
            fn = getattr(hlr_to_shape, method, None)
            if fn is None:
                categories[name] = []
                continue
            categories[name] = list(_iter_edges(fn()))
        except Exception:
            # Some categories may raise on certain OCC builds — record empty
            categories[name] = []

    return categories


# ── Edge discretization ───────────────────────────────────────────────────────

def edge_to_polyline(edge, n_samples: int = EDGE_SAMPLES) -> list[tuple[float, float]]:
    """Sample an edge into a polyline of (x, y) points in the projected plane.

    The HLR output edges are already 2D (z component is the depth used for
    occlusion); we drop z and keep x, y. Uniform parametric sampling — the
    spike doesn't need deflection-based adaptive sampling.

    Returns an empty list if the edge is degenerate or can't be sampled,
    along with appending a diagnostic to ``_DISCRETIZATION_FAILURES`` for
    later inspection.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    try:
        curve = BRepAdaptor_Curve(edge)
    except Exception as e:
        _DISCRETIZATION_FAILURES.append(f"BRepAdaptor_Curve construction: {e}")
        return []

    try:
        u0 = curve.FirstParameter()
        u1 = curve.LastParameter()
    except Exception as e:
        _DISCRETIZATION_FAILURES.append(f"FirstParameter/LastParameter: {e}")
        return []

    if u1 <= u0:
        _DISCRETIZATION_FAILURES.append(
            f"u1<=u0: u0={u0:.6f}, u1={u1:.6f} (degenerate parametrization)"
        )
        return []

    pts = []
    for i in range(n_samples + 1):
        t = i / n_samples
        u = u0 + t * (u1 - u0)
        try:
            p = curve.Value(u)
            pts.append((p.X(), p.Y()))
        except Exception as e:
            _DISCRETIZATION_FAILURES.append(
                f"curve.Value({u:.6f}) failed: {e}"
            )
            return []
    return pts


# Module-level collector for diagnostic info; the per-case driver
# clears it before each part and dumps it after.
_DISCRETIZATION_FAILURES: list[str] = []


# ── Bounding box for SVG fit ──────────────────────────────────────────────────

def polylines_bbox(polylines_by_cat: dict) -> tuple[float, float, float, float]:
    """Compute (xmin, ymin, xmax, ymax) over all polylines, all categories."""
    inf = float('inf')
    xmin, ymin, xmax, ymax = inf, inf, -inf, -inf
    for pls in polylines_by_cat.values():
        for pl in pls:
            for x, y in pl:
                if x < xmin: xmin = x
                if y < ymin: ymin = y
                if x > xmax: xmax = x
                if y > ymax: ymax = y
    if xmin == inf:
        # Empty — return a unit box centred on origin
        return (-0.5, -0.5, 0.5, 0.5)
    return (xmin, ymin, xmax, ymax)


# ── SVG emit ──────────────────────────────────────────────────────────────────

def emit_svg(polylines_by_cat: dict, out_path: Path, title: str) -> None:
    """Write a single SVG with the four edge categories styled per Y14.2."""
    canvas_w_px = CANVAS_W_IN * SVG_DPI
    canvas_h_px = CANVAS_H_IN * SVG_DPI
    margin_px   = MARGIN_IN  * SVG_DPI

    drawable_w = canvas_w_px - 2 * margin_px
    drawable_h = canvas_h_px - 2 * margin_px

    xmin, ymin, xmax, ymax = polylines_bbox(polylines_by_cat)
    bbox_w = xmax - xmin
    bbox_h = ymax - ymin
    if bbox_w <= 0 or bbox_h <= 0:
        bbox_w = bbox_h = 1.0

    # Uniform scale preserving aspect ratio
    scale = min(drawable_w / bbox_w, drawable_h / bbox_h)
    # Centre the projected geometry inside the drawable area
    proj_w = bbox_w * scale
    proj_h = bbox_h * scale
    offset_x = margin_px + (drawable_w - proj_w) / 2 - xmin * scale
    offset_y = margin_px + (drawable_h - proj_h) / 2 + ymax * scale  # SVG Y inverted

    def project_pt(x, y):
        return (x * scale + offset_x, -y * scale + offset_y)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{canvas_w_px}" height="{canvas_h_px}" '
        f'viewBox="0 0 {canvas_w_px} {canvas_h_px}">',
        f'  <title>{title}</title>',
        f'  <rect x="0" y="0" width="{canvas_w_px}" height="{canvas_h_px}" '
        f'fill="white"/>',
    ]

    # Order: hidden behind visible (so visible draws on top). Within each
    # bucket: iso < curves < smooth < outline < sharp, so the most
    # important edges paint last on top.
    draw_order = [
        'hidden_iso', 'hidden_curves', 'hidden_smooth',
        'hidden_outline', 'hidden_sharp',
        'visible_iso', 'visible_curves', 'visible_smooth',
        'visible_outline', 'visible_sharp',
    ]

    for cat in draw_order:
        style = LINE_STYLES[cat]
        stroke = style['stroke']
        sw     = style['stroke_width']
        dash   = style['dasharray']
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ''
        lines.append(f'  <g stroke="{stroke}" stroke-width="{sw}" fill="none"'
                     f' stroke-linecap="round" stroke-linejoin="round"{dash_attr}>')
        for pl in polylines_by_cat.get(cat, []):
            if len(pl) < 2:
                continue
            d_parts = []
            for i, (x, y) in enumerate(pl):
                px, py = project_pt(x, y)
                d_parts.append(f'{"M" if i == 0 else "L"} {px:.2f} {py:.2f}')
            lines.append(f'    <path d="{" ".join(d_parts)}"/>')
        lines.append('  </g>')

    lines.append('</svg>')

    out_path.write_text('\n'.join(lines), encoding='utf-8')


# ── Driver ────────────────────────────────────────────────────────────────────

def run_one_case(repo_root: Path, step_dir: Path, out_dir: Path,
                  part_name: str, view: str, look_dir: tuple[float, float, float]) -> dict:
    """Process a single part. Returns a per-part stats dict."""
    step_path = step_dir / f'{part_name}.step'
    if not step_path.is_file():
        raise FileNotFoundError(
            f"STEP file not found: {step_path}\n"
            f"Did you run scripts/generate_step_round1.py first?"
        )

    t0 = time.time()
    print(f"  reading {step_path.name} ...", end='', flush=True)
    shape = read_step(step_path)
    t_read = time.time() - t0
    print(f" ({t_read*1000:.0f} ms)")
    print(f"  shape: {describe_shape(shape)}")

    print(f"  projecting along {look_dir} ...", end='', flush=True)
    t0 = time.time()
    hlr = project(shape, look_dir)
    edges_by_cat = extract_edges(hlr)
    t_project = time.time() - t0

    counts = {cat: len(edges) for cat, edges in edges_by_cat.items()}
    total = sum(counts.values())
    # Print only categories with nonzero edge counts so the output stays readable
    nonzero = {cat: n for cat, n in counts.items() if n > 0}
    if nonzero:
        breakdown = ', '.join(f'{cat}={n}' for cat, n in sorted(nonzero.items()))
    else:
        breakdown = '(no edges)'
    print(f" ({t_project*1000:.0f} ms) — {total} edges: {breakdown}")

    print("  discretizing + emitting SVG ...", end='', flush=True)
    t0 = time.time()

    # Reset and accumulate per-edge discretization failures so we can
    # see which edges HLR found but the SVG emitter couldn't render.
    _DISCRETIZATION_FAILURES.clear()

    polylines_by_cat = {
        cat: [edge_to_polyline(e) for e in edges]
        for cat, edges in edges_by_cat.items()
    }

    # Also count empty polylines (edges that discretized to nothing)
    # per category, since edge_to_polyline returns [] on failure
    empty_per_cat = {
        cat: sum(1 for pl in pls if len(pl) < 2)
        for cat, pls in polylines_by_cat.items()
    }
    n_empty = sum(empty_per_cat.values())
    n_failures = len(_DISCRETIZATION_FAILURES)

    # Per-category bbox to see WHERE each category's polylines live.
    # If hole circles are in hidden_sharp but their coordinates are
    # off-screen relative to the rectangle (in visible_sharp), we'd
    # see it here as widely separated bboxes.
    cat_bboxes = {}
    for cat, pls in polylines_by_cat.items():
        non_empty = [pl for pl in pls if len(pl) >= 2]
        if not non_empty:
            continue
        xs = [x for pl in non_empty for x, _ in pl]
        ys = [y for pl in non_empty for _, y in pl]
        cat_bboxes[cat] = (min(xs), min(ys), max(xs), max(ys),
                           len(non_empty),
                           sum(len(pl) for pl in non_empty))

    svg_path = out_dir / f'{part_name}_{view}.svg'
    emit_svg(polylines_by_cat, svg_path,
             title=f'{part_name} — {view} projection (Spike 2)')
    t_emit = time.time() - t0
    print(f" ({t_emit*1000:.0f} ms) → {svg_path.name}")

    # Print per-category bbox summary
    if cat_bboxes:
        print("  per-category polyline extents:")
        for cat, (xmn, ymn, xmx, ymx, n_pl, n_pts) in sorted(cat_bboxes.items()):
            print(f"      {cat:18s}: n={n_pl} polylines, {n_pts} pts, "
                  f"x=[{xmn:.2f},{xmx:.2f}] y=[{ymn:.2f},{ymx:.2f}]")

    # If anything failed to discretize, print a summary so it's visible
    if n_failures > 0 or n_empty > 0:
        nonzero_empty = {c: n for c, n in empty_per_cat.items() if n > 0}
        print(f"  ⚠ discretization: {n_failures} failure(s), "
              f"{n_empty} empty polyline(s) in {nonzero_empty}")
        # Print up to first 5 distinct failure messages
        seen: set[str] = set()
        for msg in _DISCRETIZATION_FAILURES:
            if msg not in seen:
                seen.add(msg)
                print(f"      {msg}")
                if len(seen) >= 5:
                    break

    return {
        'part':     part_name,
        'view':     view,
        'counts':   counts,
        'total':    total,
        't_read':   t_read,
        't_project': t_project,
        't_emit':   t_emit,
    }


def main() -> int:
    _check_occ()

    root     = _repo_root()
    step_dir = root / STEP_INPUT_DIR
    out_dir  = root / OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    if not step_dir.is_dir():
        print(f"STEP input dir not found: {step_dir}", file=sys.stderr)
        print("Run: python scripts/generate_step_round1.py", file=sys.stderr)
        return 1

    print("Spike 2 — OCC hidden-line projection")
    print(f"  STEP dir: {step_dir}")
    print(f"  Output:   {out_dir}\n")

    results = []
    failures = []
    for part_name, view, look_dir in CASES:
        print(f"[{part_name}] view={view}")
        try:
            r = run_one_case(root, step_dir, out_dir, part_name, view, look_dir)
            results.append(r)
        except Exception as exc:
            failures.append((part_name, exc))
            print(f"  FAILED: {type(exc).__name__}: {exc}\n")
            continue
        print()

    # Summary
    summary_path = out_dir / 'summary.txt'
    with summary_path.open('w', encoding='utf-8') as f:
        f.write("Spike 2 — OCC hidden-line projection — summary\n")
        f.write("=" * 60 + "\n\n")
        for r in results:
            f.write(f"{r['part']} ({r['view']})\n")
            f.write(f"  edges:  total={r['total']}\n")
            nonzero = {cat: n for cat, n in r['counts'].items() if n > 0}
            if nonzero:
                for cat in sorted(nonzero):
                    f.write(f"          {cat:18s} = {nonzero[cat]}\n")
            else:
                f.write("          (no edges)\n")
            f.write(f"  timing: read={r['t_read']*1000:.0f}ms, "
                    f"project={r['t_project']*1000:.0f}ms, "
                    f"emit={r['t_emit']*1000:.0f}ms\n\n")
        if failures:
            f.write("FAILURES\n--------\n")
            for part, exc in failures:
                f.write(f"{part}: {type(exc).__name__}: {exc}\n")

    print(f"Wrote summary to {summary_path}\n")
    if failures:
        print(f"{len(failures)} part(s) failed; see summary.txt", file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
