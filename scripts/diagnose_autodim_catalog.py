"""
scripts/diagnose_autodim_catalog.py
====================================
D4.2.a diagnostic: dump every NamedFace's OCC classification for a
given .kenforma part, then build a feature catalog and show what
``build_feature_catalog`` produced.

Use when ``build_feature_catalog`` returns surprising counts (e.g.
fewer linear edges than expected on a slab-like part) — the per-face
classification dump tells you whether the missing features are
missing because the named-face inventory is sparse, because the
matcher dropped some faces, or because the catalog grouping rules
have a bug.

Usage::

    python scripts/diagnose_autodim_catalog.py examples/bracket.kenforma

Requires OCC (the script touches OCC.Core directly).
"""

from __future__ import annotations

import sys
from pathlib import Path

from kenforma.runner import KenformaRunner
from kenforma.drawing.binding.occ_attrs import occ_face_attrs
from kenforma.drawing.binding import expected_attrs, assign_matches
from kenforma.export.step import FeatureEvaluator
from kenforma.drawing.autodim import build_feature_catalog
from OCC.Core.TopExp import TopExp_Explorer
from OCC.Core.TopAbs import TopAbs_FACE
from OCC.Core.TopoDS import topods


def _fmt_vec(v: tuple) -> str:
    return '(' + ', '.join(f'{x:+8.3f}' for x in v) + ')'


def main():
    if len(sys.argv) != 2:
        print(f'Usage: {sys.argv[0]} <path/to/part.kenforma>', file=sys.stderr)
        sys.exit(2)

    part_path = sys.argv[1]
    if not Path(part_path).is_file():
        print(f'No such file: {part_path}', file=sys.stderr)
        sys.exit(2)

    result = KenformaRunner().run(part_path)
    if not result.success or result.part is None:
        print(f'Failed to load part: {result.errors}', file=sys.stderr)
        sys.exit(1)
    part = result.part

    # ── OCC face enumeration ─────────────────────────────────────────────────
    compound, _ = FeatureEvaluator(part).evaluate()
    occ_faces = []
    exp = TopExp_Explorer(compound, TopAbs_FACE)
    while exp.More():
        occ_faces.append(topods.Face(exp.Current()))
        exp.Next()

    named_faces = list(part.named_faces())
    nf_with_exp    = [(nf, expected_attrs(nf, part)) for nf in named_faces]
    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    assignments    = assign_matches(nf_with_exp, occ_with_attrs)

    # ── Header ───────────────────────────────────────────────────────────────
    print(f'Part: {part.name}')
    print(f'NamedFaces: {len(named_faces)}, OCC faces: {len(occ_faces)}, '
          f'matched: {sum(1 for nf in named_faces if nf in assignments)}')
    print()

    # ── Per-face dump ────────────────────────────────────────────────────────
    print(f'{"NamedFace":<28} {"kind":<10} parameters')
    print('-' * 95)
    for nf in named_faces:
        name = nf.display_name
        if nf not in assignments:
            print(f'{name:<28} <unmatched>')
            continue
        attrs = occ_face_attrs(assignments[nf])
        kind = attrs.get('kind', '?')
        if kind == 'plane':
            n = attrs.get('normal', (0, 0, 0))
            p = attrs.get('point', (0, 0, 0))
            print(f'{name:<28} {kind:<10} normal={_fmt_vec(n)} point={_fmt_vec(p)}')
        elif kind == 'cylinder':
            ax = attrs.get('axis', (0, 0, 0))
            pt = attrs.get('point', (0, 0, 0))
            radius = attrs.get('radius', 0)
            print(
                f'{name:<28} {kind:<10} axis={_fmt_vec(ax)} '
                f'point={_fmt_vec(pt)} r={radius:.4f}'
            )
        else:
            print(f'{name:<28} {kind:<10}')

    # ── OCC faces that DIDN'T match any NamedFace ────────────────────────────
    matched_occ = set(id(f) for f in assignments.values())
    unmatched_occ = [f for f in occ_faces if id(f) not in matched_occ]
    if unmatched_occ:
        print()
        print(f'Unmatched OCC faces: {len(unmatched_occ)}')
        for f in unmatched_occ:
            attrs = occ_face_attrs(f)
            kind = attrs.get('kind', '?')
            if kind == 'plane':
                n = attrs.get('normal', (0, 0, 0))
                p = attrs.get('point', (0, 0, 0))
                print(f'  {kind:<10} normal={_fmt_vec(n)} point={_fmt_vec(p)}')
            elif kind == 'cylinder':
                ax = attrs.get('axis', (0, 0, 0))
                radius = attrs.get('radius', 0)
                print(f'  {kind:<10} axis={_fmt_vec(ax)} r={radius:.4f}')
            else:
                print(f'  {kind:<10}')

    # ── Catalog output ───────────────────────────────────────────────────────
    print()
    print('=' * 95)
    print('build_feature_catalog output:')
    print('=' * 95)
    catalog = build_feature_catalog(part)
    print(f'Bbox: {catalog.bbox}')
    print(f'Cylinders: {len(catalog.cylinders)}')
    for c in catalog.cylinders:
        print(
            f'  {c.count}x diam {2 * c.radius_mm:.3f} mm, '
            f'axis={_fmt_vec(c.axis)}, faces={c.named_faces}'
        )
    print(f'Linear edges: {len(catalog.linear_edges)}')
    for le in catalog.linear_edges:
        print(f'  {le.axis}: {le.distance_mm:.3f} mm, faces={le.named_faces}')
    print(f'Hole patterns: {len(catalog.hole_patterns)}')
    for hp in catalog.hole_patterns:
        print(
            f'  axis={hp.pattern_axis}, spacings={hp.spacings_mm}, '
            f'even={hp.is_evenly_spaced}'
        )


if __name__ == '__main__':
    main()
