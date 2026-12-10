"""
spikes/drawings/audit_face_binding.py
======================================
Measure face binding across the shipped examples.

For each part: how many ``NamedFace``s the registry holds, how many OCC
faces the solid actually has, how many names bind, how many *distinct*
OCC faces that covers, and — for everything unbound — what the predictor
said and why.

"Why" has two halves. A name whose prediction is ``unknown`` or
``nonexistent`` never reached the matcher and carries its own reason. A
name that predicted a real surface and still lost was rejected by one of
the matcher's gates, and ``binding.diagnose`` names which: see the
"Unbound predictions, by the gate that rejected them" table. §3 of
``docs/face-binding-status.md`` is ranked from that table.

Distinct targets matter as much as the bound count. Two names on one
face is not two bindings; it means at least one dimension would anchor
to the wrong feature. ``assign_matches`` awards each face once, so this
number should equal the bound count; if it ever doesn't, that's a bug.

Produces the numbers in ``docs/face-binding-status.md``.

Run::

    python spikes/drawings/audit_face_binding.py                 # all
    python spikes/drawings/audit_face_binding.py bracket bolt    # some
    python spikes/drawings/audit_face_binding.py -v bracket      # + reasons

Needs pythonocc-core.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path


REPO_ROOT = Path(__file__).parent.parent.parent


def _occ_faces(compound) -> list:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        faces.append(topods.Face(explorer.Current()))
        explorer.Next()
    return faces


def audit_part(path: Path) -> dict:
    """Bind one example and return a summary dict.

    ``error`` is set instead of the counts when the file doesn't build —
    several shipped examples don't, which is worth reporting rather than
    hiding, but isn't a binding failure. A shipped assembly that builds
    returns ``assembly=True`` instead: it has no ``part`` of its own,
    and used to be reported as a build failure only because ``__file__``
    was not injected.
    """
    from kenforma.drawing.binding import (
        assign_matches_multi,
        classify_unbound,
        expected_attrs,
        refine_cut_floors,
    )
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs,
        seam_split_groups,
    )
    from kenforma.export.step import FeatureEvaluator
    from kenforma.units import execute_kenforma_source

    try:
        # Same names the runner injects so assembly insert() can resolve
        # a path relative to the file being run (STATUS.md §4 item 19).
        # Without __file__, every shipped assembly raises and this audit
        # prints "did not build" for files that do build.
        namespace = execute_kenforma_source(
            path.read_text(),
            extra_globals={
                '__file__': str(path),
                '__kenforma_base__': str(path.parent),
            },
            filename=str(path),
        )
        part = namespace.get('part')
        if part is None:
            # An assembly file has no `part`. Face binding is measured on
            # the inserted parts, which are their own example files; the
            # file still built, and must not be reported as a failure.
            if namespace.get('assembly') is not None:
                return {'name': path.stem, 'assembly': True}
            return {'name': path.stem, 'error': 'no top-level part'}
        compound, _ = FeatureEvaluator(part).evaluate()
    except Exception as exc:                      # noqa: BLE001 — report, don't raise
        return {'name': path.stem, 'error': f'{type(exc).__name__}: {exc}'}

    occ_faces = _occ_faces(compound)
    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    # Refined against the solid, because that is what the render path
    # does: a predicted cut floor with no material behind it does not
    # exist, and the audit would otherwise report phantom competitors
    # the production pipeline no longer offers the matcher.
    from kenforma.geometry.step_import import identity_import_assignments

    # Identity bindings (import_step) are the face's own measured
    # attributes. They must not enter the scored matcher or the
    # percentage this script exists to keep honest (S1 outline §3).
    identity = identity_import_assignments(part, compound)
    scored_named = [nf for nf in named if nf not in identity]
    predictions = refine_cut_floors(
        [(nf, expected_attrs(nf, part)) for nf in scored_named], compound)
    groups = seam_split_groups(occ_faces)
    assignments = assign_matches_multi(predictions, occ_with_attrs,
                                       groups=groups)

    unbound = []
    for named_face, attrs in sorted(predictions, key=lambda t: t[0].identifier):
        if named_face in assignments:
            continue
        unbound.append((named_face.identifier,
                        attrs.get('kind', '?'),
                        attrs.get('reason', 'predicted, but no confident match')))

    return {
        'name':      path.stem,
        'named':     len(scored_named),
        'occ':       len(occ_with_attrs),
        'kinds':     Counter(a['kind'] for _, a in occ_with_attrs),
        'bound':     len(assignments),
        # Distinct counts *faces*, and one name can own several when a
        # boolean split its surface — the whole bore, both pieces.
        'distinct':  len({id(f) for faces in assignments.values()
                          for f in faces}),
        'identity':  len(identity),
        'groups':    len(groups),
        'unbound':   unbound,
        # Why each *predicted* face missed, by the gate that rejected
        # it. The reasons above cover names that never reached the
        # matcher ('unknown', 'nonexistent'); these cover the ones that
        # did. Together they account for every unbound name.
        'verdicts':  classify_unbound(predictions, occ_with_attrs,
                                      groups=groups),
    }


def main(argv: list) -> int:
    sys.path.insert(0, str(REPO_ROOT))

    verbose = False
    names = []
    for arg in argv:
        if arg in ('-v', '--verbose'):
            verbose = True
        else:
            names.append(arg)

    if names:
        paths = [REPO_ROOT / 'examples' / f'{n}.kenforma' for n in names]
        missing = [p for p in paths if not p.exists()]
        if missing:
            print('no such example: ' + ', '.join(p.stem for p in missing))
            return 1
        verbose = True          # naming a part means you want its detail
    else:
        paths = sorted((REPO_ROOT / 'examples').glob('*.kenforma'))

    results = [audit_part(p) for p in paths]

    print(f"{'part':<24}{'named':>7}{'occ':>6}{'bound':>7}{'distinct':>10}{'ident':>7}")
    print('-' * 61)
    totals = Counter()
    for r in results:
        if 'error' in r:
            print(f"  {r['name']:<22}{'— did not build':>30}")
            continue
        if r.get('assembly'):
            print(f"  {r['name']:<22}{'— assembly':>30}")
            continue
        print(f"  {r['name']:<22}{r['named']:>7}{r['occ']:>6}"
              f"{r['bound']:>7}{r['distinct']:>10}{r.get('identity', 0):>7}")
        for key in ('named', 'occ', 'bound', 'distinct', 'identity'):
            totals[key] += r.get(key, 0)
    print('-' * 61)
    pct = 100.0 * totals['distinct'] / totals['named'] if totals['named'] else 0.0
    print(f"  {'TOTAL':<22}{totals['named']:>7}{totals['occ']:>6}"
          f"{totals['bound']:>7}{totals['distinct']:>10}{totals['identity']:>7}"
          f"   ({pct:.1f}% of scored names)")
    if totals['identity']:
        print(f"  identity bindings (import_step) counted separately: "
              f"{totals['identity']}")
    if totals['distinct'] < totals['bound']:
        print(f"\n  !! {totals['bound'] - totals['distinct']} binding(s) share an "
              f"OCC face with another name — assign_matches should prevent this")
    seam = sum(r.get('groups', 0) for r in results if 'error' not in r)
    if seam:
        print(f"\n  {seam} seam-split surface(s); distinct exceeds bound by "
              f"{totals['distinct'] - totals['bound']} because a split surface "
              f"is one name over several faces")

    # ── Why the rest didn't bind ─────────────────────────────────────────────
    reasons = Counter()
    for r in results:
        for _, kind, reason in r.get('unbound', ()):
            reasons[reason if kind in ('unknown', 'nonexistent')
                    else f'predicted {kind}, but no confident match'] += 1
    if reasons:
        print('\nUnbound, by reason:')
        for reason, count in reasons.most_common():
            print(f"  {count:>4}  {reason[:100]}")

    # ── Which gate rejected the ones that did reach the matcher ──────────────
    verdicts = [v for r in results for v in r.get('verdicts', ())]
    if verdicts:
        print('\nUnbound predictions, by the gate that rejected them:')
        by_gate = Counter((v.category, v.kind) for v in verdicts)
        for (category, kind), count in sorted(by_gate.items()):
            print(f"  {count:>4}  {category:<14} predicted {kind}")
        outbid = [v for v in verdicts if v.category == 'outbid']
        if outbid:
            recoverable = sum(1 for v in outbid if v.recoverable)
            print(f"\n  Of the {len(outbid)} outbid in pass two, {recoverable} "
                  f"would clear both gates against a surface nobody claimed.")
            print("  That is the upper bound on what a global assignment could "
                  "recover — a\n  free candidate that passes the gates is not "
                  "thereby the right face.")

    if verbose:
        for r in results:
            if 'error' in r:
                print(f"\n## {r['name']}: {r['error']}")
                continue
            if r.get('assembly'):
                print(f"\n## {r['name']}: assembly "
                      f"(inserted parts are audited as their own files)")
                continue
            print(f"\n## {r['name']}: {r['named']} named, {r['occ']} OCC "
                  f"{dict(r['kinds'])}, {r['bound']} bound")
            for identifier, kind, reason in r['unbound']:
                print(f"   {identifier:<50} {kind:<20} {reason[:90]}")
            for v in sorted(r.get('verdicts', ()), key=lambda v: v.identifier):
                print(f"   {v.identifier:<50} {v.kind:<20} "
                      f"{v.category} (best {v.best:.2f}, "
                      f"runner-up {v.runner_up:.2f})"
                      + ('  [a free surface would pass]' if v.recoverable
                         else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
