#!/usr/bin/env python3
"""
scripts/generate_step_round1.py
================================
STEP Export Round 1 — generate validation artifacts for NX testing.

Picks a representative subset of 8 example parts covering kenforma's
feature surface area (extrudes, revolves, sweeps, flanges, ports,
o-ring grooves, tapped holes) and exports each to STEP. Prints per-
file diagnostics (feature count, bounding box, classification,
metadata-tagged faces) so the caller can verify the export ran clean
before opening in NX.

The actual STEP validation — opening each file in NX and confirming
the B-rep structure, units, face tags, and cosmetic-thread metadata —
is documented in docs/step_round1_checklist.md.

Usage
-----
From a kenforma checkout where ``pythonocc-core`` is installed
(``conda install -c conda-forge pythonocc-core``)::

    python scripts/generate_step_round1.py

Writes output to ``step_round1_output/`` (relative to repo root).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path


# ── Representative subset ─────────────────────────────────────────────────────
# Picks chosen to cover every feature class once without overlap. See
# docs/step_round1_checklist.md for the rationale per pick.

PICKS = [
    ('bracket.kenforma',          'Flat extrude + linear hole pattern'),
    ('pipe_reducer.kenforma',     'Sweep frustums + through-bore (cut_sweep)'),
    ('coffee_mug.kenforma',       'Mixed: revolve + extrude + cut_revolve + cut_extrude'),
    ('b165_flange.kenforma',      'ASME B16.5 RF flange (standards method)'),
    ('b165_rtj_flange.kenforma',  'ASME B16.5 RTJ flange (RTJ groove metadata)'),
    ('tapped_flange.kenforma',    'thread_hole() — cosmetic-thread metadata'),
    ('sae_manifold.kenforma',     'sae_port() — counterbore + thread + tap-drill'),
    ('oring_endcap.kenforma',     'oring_groove() — AS568 face seal metadata'),
]


# ── Repo discovery ────────────────────────────────────────────────────────────

def _repo_root() -> Path:
    """Locate kenforma repo root from script location."""
    script_dir = Path(__file__).resolve().parent
    candidate = script_dir.parent
    if (candidate / 'kenforma').is_dir() and (candidate / 'examples').is_dir():
        return candidate
    raise SystemExit(f"Could not locate kenforma repo root from {script_dir}")


# ── Diagnostics ───────────────────────────────────────────────────────────────

def _feature_counts(part) -> dict:
    """Group feature kinds → counts for the diagnostic banner."""
    counts: dict[str, int] = {}
    for f in part._features:
        counts[f.kind] = counts.get(f.kind, 0) + 1
    return counts


def _format_bbox_si(bbox) -> str:
    """Format an SI bbox in mm with one decimal place."""
    (lo, hi) = bbox
    return (f"({lo[0]*1000:.1f}, {lo[1]*1000:.1f}, {lo[2]*1000:.1f}) → "
            f"({hi[0]*1000:.1f}, {hi[1]*1000:.1f}, {hi[2]*1000:.1f}) mm")


def _count_tagged_metadata(part) -> dict:
    """Count features that carry cosmetic-thread / port / groove metadata.

    The STEP exporter reads these tags during face emission so NX shows
    cosmetic threads and groove dimensions correctly.

    Detection ordering matters: SAE-port and o-ring-groove features
    carry both ``port_*``/``oring_*`` keys AND ``thread_*`` keys (since
    the port is internally threaded). Pick the most specific tag first.
    """
    # Ordered most-specific first: a feature matching an earlier rule
    # is not also counted under a later, more generic, rule.
    rules = [
        ('sae_port',     ('port_spec', 'port_dash', 'sae_dash')),
        ('flange_rtj',   ('flange_rtj_',)),
        ('flange',       ('flange_class', 'flange_nps')),
        ('oring_groove', ('oring_spec',)),
        ('thread_spec',  ('thread_spec',)),
    ]
    tagged: dict[str, int] = {}
    for f in part._features:
        params = f.params or {}
        for label, key_prefixes in rules:
            if any(k.startswith(p) for k in params.keys() for p in key_prefixes):
                tagged[label] = tagged.get(label, 0) + 1
                break
    return tagged


# ── STEP export ───────────────────────────────────────────────────────────────

def _export_one(
    src_path:    Path,
    out_path:    Path,
    description: str,
) -> dict:
    """Export a single .kenforma to STEP and return a diagnostic dict.

    Diagnostic includes feature counts, bbox, metadata tag counts,
    classification, run time, and success/error. Caller prints the
    formatted version.
    """
    from kenforma.runner       import KenformaRunner
    from kenforma.export.step  import export_step, _occ_available

    t0 = time.perf_counter()
    diag: dict = {
        'name':        src_path.name,
        'description': description,
        'src':         str(src_path),
        'out':         str(out_path),
    }

    # Run the .kenforma file to build the Part
    run_result = KenformaRunner().run(str(src_path))
    if not run_result.success or run_result.errors:
        diag['phase']  = 'run'
        diag['errors'] = run_result.errors
        return diag

    part = run_result.part
    if part is None:
        diag['phase']  = 'run'
        diag['errors'] = ['No Part object produced by .kenforma file']
        return diag

    diag['feature_count']  = len(part._features)
    diag['feature_kinds']  = _feature_counts(part)
    diag['classification'] = run_result.classification.value
    diag['warnings_count'] = len(run_result.warnings)
    diag['tagged_metadata'] = _count_tagged_metadata(part)
    try:
        diag['bbox_si'] = part.bbox_si()
    except (AttributeError, ValueError, TypeError) as _e:
        diag['bbox_si'] = None

    # Try export — bail with phase=occ_unavailable if pythonocc-core is missing
    if not _occ_available():
        diag['phase'] = 'occ_unavailable'
        diag['errors'] = [
            'pythonocc-core not installed. '
            'Install with: conda install -c conda-forge pythonocc-core'
        ]
        return diag

    try:
        result = export_step(part, out_path)
        diag['phase']           = 'export'
        diag['export_success']  = result.success
        diag['export_errors']   = list(result.errors)
        diag['export_warnings'] = list(result.warnings)
        if hasattr(result, 'n_faces'):
            diag['n_faces'] = result.n_faces
    except Exception as e:
        diag['phase']  = 'export'
        diag['errors'] = [f'{type(e).__name__}: {e}']

    diag['elapsed_s'] = time.perf_counter() - t0
    return diag


# ── Formatting ────────────────────────────────────────────────────────────────

def _print_diag(d: dict) -> None:
    print(f"\n── {d['name']}")
    print(f"   {d['description']}")
    if d.get('feature_count') is not None:
        kinds_str = ', '.join(f"{n}×{k}" for k, n in sorted(d['feature_kinds'].items()))
        print(f"   features:       {d['feature_count']:>3}   ({kinds_str})")
    if d.get('bbox_si') is not None:
        print(f"   bbox:           {_format_bbox_si(d['bbox_si'])}")
    if d.get('classification') is not None:
        print(f"   classification: {d['classification']}")
    if d.get('tagged_metadata'):
        tags = ', '.join(f"{n}×{k}" for k, n in sorted(d['tagged_metadata'].items()))
        print(f"   metadata tags:  {tags}")
    if d.get('warnings_count'):
        print(f"   warnings:       {d['warnings_count']}")
    phase = d.get('phase', '?')
    if phase == 'run':
        print("   STATUS: ⨯ run failed")
        for e in d.get('errors', []):
            print(f"     {e}")
    elif phase == 'occ_unavailable':
        print("   STATUS: ⚠ skipped — pythonocc-core not installed")
    elif phase == 'export':
        if d.get('export_success'):
            extra = f" ({d['n_faces']} faces)" if d.get('n_faces') else ''
            print(f"   STATUS: ✓ exported → {d['out']}{extra}")
        else:
            print("   STATUS: ⨯ export failed")
            for e in d.get('export_errors', []):
                print(f"     {e}")
        if d.get('export_warnings'):
            for w in d['export_warnings']:
                print(f"     warn: {w}")


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> int:
    repo = _repo_root()
    sys.path.insert(0, str(repo))

    out_dir = repo / 'step_round1_output'
    out_dir.mkdir(exist_ok=True)

    print("="*72)
    print("STEP Export Round 1 — generating validation artifacts")
    print("="*72)
    print(f"Repo:      {repo}")
    print(f"Output:    {out_dir}")
    print(f"Examples:  {len(PICKS)}")

    diags = []
    for filename, description in PICKS:
        src = repo / 'examples' / filename
        if not src.is_file():
            print(f"\n── {filename}: SKIP — file not found at {src}")
            continue
        out = out_dir / src.with_suffix('.step').name
        diags.append(_export_one(src, out, description))

    print("\n" + "="*72)
    print("Per-file diagnostics")
    print("="*72)
    for d in diags:
        _print_diag(d)

    # Summary
    print("\n" + "="*72)
    print("Summary")
    print("="*72)
    ok      = sum(1 for d in diags if d.get('phase') == 'export' and d.get('export_success'))
    skipped = sum(1 for d in diags if d.get('phase') == 'occ_unavailable')
    failed  = len(diags) - ok - skipped
    print(f"  Exported successfully:   {ok} / {len(diags)}")
    print(f"  Skipped (no pythonocc):  {skipped}")
    print(f"  Failed:                  {failed}")

    if skipped > 0:
        print("\nNext step: install pythonocc-core in your kenforma environment, then re-run:")
        print("  conda install -c conda-forge pythonocc-core")
        print("  python scripts/generate_step_round1.py")
        return 2   # distinguish "skipped" from "failed"
    if failed > 0:
        return 1
    print("\nNext step: open each .step file in NX and work through")
    print("  docs/step_round1_checklist.md")
    return 0


if __name__ == '__main__':
    sys.exit(main())
