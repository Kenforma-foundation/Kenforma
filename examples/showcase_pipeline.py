"""End-to-end Kenforma v0.4.0 showcase pipeline.

Demonstrates building a parametric ``Part``, exporting multi-format artifacts
(GLB PBR, 3MF AM package, OpenUSD ``.usda``), and running coupled DFM, CNC cycle
costing, and PLM release-gate analysis directly via ``Part.*`` methods.

Run directly::

    python examples/showcase_pipeline.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def build_showcase_bracket() -> Part:
    """Build a parametric aluminum mounting bracket with a central bore and top fillet."""
    part = Part(
        name='ShowcaseBracket',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    width = 80.0 * mm
    depth = 50.0 * mm
    thick = 16.0 * mm

    @part.sketch(part.XY_plane)
    def base_profile(sk):
        sk.polyline(
            [(zero, zero), (width, zero), (width, depth), (zero, depth)],
            name='base_outline',
        )
        return sk

    part.extrude(base_profile, depth=thick, name='BasePad')

    @part.sketch(part.plane_from_face('BasePad.top'))
    def bore_profile(sk):
        center = sk.point(width / 2, depth / 2)
        sk.circle(center, 10.0 * mm, name='center_bore')
        return sk

    part.cut_extrude(bore_profile, depth=thick + 2.0 * mm, name='CenterBore')
    part.fillet(part.named_face('BasePad.top'), radius=2.0 * mm, name='TopEdgeRound')
    return part


def run_showcase(out_dir: str | Path, *, use_occ: bool = False) -> dict[str, Any]:
    """Execute the full build -> export -> analyze showcase and return a summary dict."""
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)

    part = build_showcase_bracket()

    glb_path = dest / 'showcase_bracket.glb'
    mf_path = dest / 'showcase_bracket.3mf'
    usda_path = dest / 'showcase_bracket.usda'

    part.export_glb(glb_path)
    part.export_3mf(mf_path)
    part.export_usda(usda_path)

    dfm = part.analyze_dfm(process='cnc_3axis', min_wall_mm=1.5, use_occ=use_occ)
    cnc = part.analyze('cnc_cycle', use_occ=use_occ)
    gate = part.release_gate(stage='CDR', revision='A', use_occ=use_occ)

    return {
        'part_name': part.name,
        'n_features': len(part.features),
        'exports': {
            'glb_bytes': glb_path.stat().st_size,
            'threemf_bytes': mf_path.stat().st_size,
            'usda_bytes': usda_path.stat().st_size,
        },
        'dfm_passed': bool(dfm.passed),
        'dfm_score': float(dfm.score_0_100),
        'cnc_unit_cost_usd': round(float(cnc.total_unit_cost_usd), 2),
        'release_verdict': str(gate.verdict),
        'release_seal': str(gate.sha256_seal),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Run the Kenforma v0.4.0 showcase pipeline.')
    parser.add_argument('--out-dir', default='out/showcase', help='Output directory for exports')
    parser.add_argument('--use-occ', action='store_true', help='Use live OCC B-Rep evaluation')
    args = parser.parse_args(argv)

    summary = run_showcase(args.out_dir, use_occ=args.use_occ)
    print(f"Built {summary['part_name']} ({summary['n_features']} features)")
    print(
        f"Exports: GLB={summary['exports']['glb_bytes']} B, "
        f"3MF={summary['exports']['threemf_bytes']} B, "
        f"USDA={summary['exports']['usda_bytes']} B"
    )
    print(
        f"Analysis: DFM passed={summary['dfm_passed']} (score={summary['dfm_score']:.1f}), "
        f"CNC=${summary['cnc_unit_cost_usd']:.2f}/unit, "
        f"Release Gate={summary['release_verdict']}"
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
