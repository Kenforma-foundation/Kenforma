"""
spikes/drawings/inspect_face_binding.py
========================================
Diagnostic for the C6-failure follow-up. The bracket OCC tests
pass (face_to_polylines non-empty), but bracket.kendraw fails to
resolve Cut1.wall on a top view.

Hypothesis: the OCC test asserts >=3 faces bind, but doesn't check
WHICH ones. Probably Boss1.top binds most polylines (huge bbox)
and the smaller hole faces aren't getting their share.

This script:
  1. Loads bracket
  2. Runs HLR top view
  3. Prints every NamedFace identifier and how many polylines it bound
  4. Prints the 2D-projected bbox of each face (the binding key)
  5. Lists polylines that didn't bind to any face
  6. For each unbound polyline, prints its midpoint and shows which
     face bboxes are nearest
"""

from __future__ import annotations

from pathlib import Path
import sys


def main() -> int:
    repo_root = Path(__file__).parent.parent.parent
    sys.path.insert(0, str(repo_root))

    from kenforma.units import execute_kenforma_source
    from kenforma.drawing.view import OrthographicView
    from kenforma.drawing.view._hidden_line import (
        _build_face_index,
        _project_face_bboxes,
        _run_hlr,
        _polyline_midpoint,
    )

    print("=" * 72)
    print("Face-binding inspection — bracket top view")
    print("=" * 72)

    source = (repo_root / 'examples' / 'bracket.kenforma').read_text()
    ns = execute_kenforma_source(source)
    part = ns['part']

    v = OrthographicView(part=part, projection='top', pos=(0, 0))
    data = v.hidden_line_data()

    print("\n--- Bound faces ---")
    print(f"Total faces in face_to_polylines: {len(data.face_to_polylines)}")
    for face in sorted(data.face_to_polylines, key=lambda f: f.identifier):
        n_pl = len(data.face_to_polylines[face])
        print(f"  {face.identifier:<55} : {n_pl} polylines")

    # ── All faces in the part, including unbound ones ─────────────────────
    all_named = part.named_faces()
    bound_ids = {f.identifier for f in data.face_to_polylines}
    unbound = [f for f in all_named if f.identifier not in bound_ids]
    print("\n--- Unbound faces ---")
    print(f"Faces in part registry not bound: {len(unbound)} of {len(all_named)}")
    for f in unbound:
        print(f"  {f.identifier}")

    # ── 2D bboxes computed by the binder ──────────────────────────────────
    from kenforma.export.step import FeatureEvaluator
    compound, _ = FeatureEvaluator(part).evaluate()
    face_pairs = _build_face_index(part, compound)
    hlr_to_shape, projector = _run_hlr(compound, look_dir=(0.0, 0.0, -1.0))
    face_bboxes = _project_face_bboxes(face_pairs, projector)

    print("\n--- 2D projected face bboxes (the binding key) ---")
    print(f"  {len(face_bboxes)} faces have non-degenerate 2D bboxes")
    print("  (faces with degenerate 2D bboxes are perpendicular to look_dir)")
    print()
    for nf, xmin, ymin, xmax, ymax, cx, cy in face_bboxes:
        area = (xmax - xmin) * (ymax - ymin)
        print(f"  {nf.identifier:<55}")
        print(f"      bbox=({xmin:>8.2f}, {ymin:>8.2f}) → ({xmax:>8.2f}, {ymax:>8.2f})")
        print(f"      center=({cx:>8.2f}, {cy:>8.2f})   area={area:.2f}")

    # ── For each unbound polyline, show its midpoint + candidate bboxes ───
    # Pull polylines from each category that are NOT in face_to_polylines
    print("\n--- Unbound polylines (those not assigned to any face) ---")
    bound_polyline_ids = set()
    for pls in data.face_to_polylines.values():
        for pl in pls:
            bound_polyline_ids.add(id(pl))

    n_unbound = 0
    for category in ('visible_sharp', 'visible_smooth', 'visible_outline',
                     'hidden_sharp', 'hidden_smooth'):
        for pl in getattr(data, category):
            if id(pl) in bound_polyline_ids:
                continue
            n_unbound += 1
            mp = _polyline_midpoint(pl)
            # First 3 unbound get full detail
            if n_unbound <= 5:
                print(f"\n  Polyline #{n_unbound} ({category}): n_pts={len(pl)}")
                print(f"    First point: {pl[0]}")
                print(f"    Midpoint:    {mp}")
                print(f"    Last point:  {pl[-1]}")
                # Find which bboxes contain (or near-contain) the midpoint
                eps = 0.1
                containing = [
                    (nf.identifier, xmin, ymin, xmax, ymax)
                    for nf, xmin, ymin, xmax, ymax, _, _ in face_bboxes
                    if (xmin - eps) <= mp[0] <= (xmax + eps)
                    and (ymin - eps) <= mp[1] <= (ymax + eps)
                ]
                print(f"    Bboxes containing midpoint: {len(containing)}")
                for ident, xmin, ymin, xmax, ymax in containing[:4]:
                    print(f"      - {ident:<50} "
                          f"({xmin:.1f}, {ymin:.1f}) → ({xmax:.1f}, {ymax:.1f})")
    print(f"\n  Total unbound polylines: {n_unbound}")

    print("\n=" * 36)
    print("Diagnosis:")
    if 'Cut1.wall' in bound_ids:
        print("  Cut1.wall IS in face_to_polylines.")
    else:
        # Look for it in face_bboxes
        in_bboxes = any(nf.identifier == 'Cut1.wall'
                        for nf, *_ in face_bboxes)
        if in_bboxes:
            print("  Cut1.wall has a 2D bbox but no polyline midpoints fall")
            print("  inside it. Most likely the hole's circular polyline is")
            print("  being attributed to Boss1.top (larger, also contains).")
            print("  Tiebreaker should pick Cut1.wall (smaller area). If it")
            print("  doesn't, the bug is in _bin_polyline_to_face.")
        else:
            print("  Cut1.wall has NO 2D bbox — its 3D face projects to a")
            print("  degenerate (zero-area) shape in this view. Need a")
            print("  different binding strategy for perpendicular cylinders.")
    return 0


if __name__ == '__main__':
    sys.exit(main())
