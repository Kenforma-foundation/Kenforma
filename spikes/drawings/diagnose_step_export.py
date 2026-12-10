"""
spikes/drawings/diagnose_step_export.py
==========================================
One-off diagnostic: run the STEP exporter on the four Spike 2 parts
and dump every warning, error, and shape-count statistic.

Designed to surface why the bracket and pipe_reducer exports came
out empty. The generator script (``scripts/generate_step_round1.py``)
hides per-feature warnings inside its phase-success path; this
script just prints everything raw.

Usage::

    python spikes/drawings/diagnose_step_export.py
"""

from __future__ import annotations

import sys
from pathlib import Path


PARTS = ['bracket', 'coffee_mug', 'pipe_reducer', 'b165_flange']


def main() -> int:
    # Locate kenforma repo root from this script's location
    script = Path(__file__).resolve()
    repo_root = script.parent.parent.parent
    if not ((repo_root / 'kenforma').is_dir() and (repo_root / 'examples').is_dir()):
        print(f"Couldn't locate kenforma repo root from {script}", file=sys.stderr)
        return 1
    sys.path.insert(0, str(repo_root))

    from kenforma.runner import KenformaRunner
    from kenforma.export.step import export_step

    for part_name in PARTS:
        print(f"\n{'='*70}")
        print(f"  {part_name}")
        print('='*70)

        # 1. Run the .kenforma file to get the Part
        kf_path = repo_root / 'examples' / f'{part_name}.kenforma'
        if not kf_path.is_file():
            print(f"  MISSING: {kf_path}")
            continue

        rr = KenformaRunner().run(str(kf_path))
        if not rr.success or not rr.namespace.get('part'):
            print(f"  RUN FAILED: success={rr.success}")
            for e in (rr.errors or []):
                print(f"    error: {e}")
            for w in (rr.warnings or []):
                print(f"    warning: {w}")
            continue

        part = rr.namespace['part']
        print(f"  Part: {part.name}")
        print(f"  Features ({len(part._features)}):")
        for f in part._features:
            print(f"    {f.kind:>20s} : {f.name}")

        # 2. Run the STEP exporter and dump every detail
        out_path = repo_root / 'step_round1_output' / f'{part_name}.step'
        out_path.parent.mkdir(exist_ok=True)
        result = export_step(part, str(out_path), allow_itar=True)

        print("\n  Export:")
        print(f"    success: {result.success}")
        print(f"    n_faces: {getattr(result, 'n_faces', '?')}")
        if result.errors:
            print(f"    errors ({len(result.errors)}):")
            for e in result.errors:
                print(f"      ⨯ {e}")
        if result.warnings:
            print(f"    warnings ({len(result.warnings)}):")
            for w in result.warnings:
                print(f"      ⚠ {w}")
        if not result.errors and not result.warnings:
            print("    (no errors or warnings)")

    return 0


if __name__ == '__main__':
    sys.exit(main())
