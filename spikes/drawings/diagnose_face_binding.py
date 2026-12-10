"""
spikes/drawings/diagnose_face_binding.py
=========================================
Triage script for Commit 3.5's face-binding gap.

Runs on Andrew's pythonocc 7.9.3 machine. Tells us exactly which
of the two hypotheses is true:

  H1: pythonocc 7.9.3 doesn't wrap the per-source HLRBRep_HLRToShape
      overloads — calls raise, our try/except swallows, result is
      empty.

  H2: face_pairs is empty for shipped parts — either part._face_registry
      isn't there, or registry.active_faces() returns nothing, or
      the names of those methods/attrs are different than what we
      assumed.

Output: a few diagnostic prints. No assertions; just facts.

Run:
  python spikes/drawings/diagnose_face_binding.py
"""

from __future__ import annotations

from pathlib import Path
import sys


def main() -> int:
    repo_root = Path(__file__).parent.parent.parent
    sys.path.insert(0, str(repo_root))

    from kenforma.units import execute_kenforma_source

    print("=" * 72)
    print("Face-binding triage — Commit 3.5 follow-up")
    print("=" * 72)

    # Load bracket
    source = (repo_root / 'examples' / 'bracket.kenforma').read_text()
    ns = execute_kenforma_source(source)
    part = ns['part']

    print(f"\nLoaded part: {part.name}")
    print(f"  type(part): {type(part).__name__}")

    # ── H2 check: is _face_registry present and populated? ─────────────────
    print("\n--- Hypothesis H2: face_registry availability ---")
    reg = getattr(part, '_face_registry', None)
    print(f"  part._face_registry is None: {reg is None}")
    if reg is not None:
        print(f"  type(reg): {type(reg).__name__}")
        # Try the attribute access path used by _build_face_index
        has_active = hasattr(reg, 'active_faces')
        print(f"  hasattr(reg, 'active_faces'): {has_active}")
        if has_active:
            active = list(reg.active_faces())
            print(f"  len(reg.active_faces()): {len(active)}")
            for i, nf in enumerate(active[:5]):
                ident = getattr(nf, 'identifier', '?')
                print(f"    [{i}] identifier={ident!r} type={type(nf).__name__}")
            if len(active) > 5:
                print(f"    ... and {len(active) - 5} more")
        # Try other plausible APIs in case I guessed wrong
        for attr in ('faces', 'all_faces', 'named_faces', '_faces'):
            if hasattr(reg, attr):
                val = getattr(reg, attr)
                if callable(val):
                    try:
                        val = list(val())
                    except Exception:
                        val = '<callable raised>'
                print(f"  reg.{attr}: type={type(val).__name__} "
                      f"{'len=' + str(len(val)) if hasattr(val, '__len__') else val!r}")

    # Also try Part.named_faces() since that's the public API
    if hasattr(part, 'named_faces'):
        try:
            nfaces = part.named_faces()
            print(f"\n  part.named_faces(): len={len(nfaces)}")
            for i, nf in enumerate(nfaces[:5]):
                ident = getattr(nf, 'identifier', '?')
                print(f"    [{i}] identifier={ident!r} type={type(nf).__name__}")
        except Exception as e:
            print(f"\n  part.named_faces() raised: {type(e).__name__}: {e}")

    # ── H1 check: does the per-source overload exist & work? ───────────────
    print("\n--- Hypothesis H1: HLRBRep_HLRToShape per-source overload ---")
    try:
        from OCC.Core.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
        from OCC.Core.HLRAlgo import HLRAlgo_Projector
        from OCC.Core.gp import gp_Ax2, gp_Pnt, gp_Dir
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopoDS import topods
        from kenforma.export.step import FeatureEvaluator
    except ImportError as e:
        print(f"  OCC unavailable: {e}")
        return 1

    evaluator = FeatureEvaluator(part)
    compound, _ = evaluator.evaluate()

    occ_faces = []
    exp = TopExp_Explorer(compound, TopAbs_FACE)
    while exp.More():
        occ_faces.append(topods.Face(exp.Current()))
        exp.Next()
    print(f"  OCC faces in compound: {len(occ_faces)}")

    ax2 = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, -1))
    proj = HLRAlgo_Projector(ax2)
    algo = HLRBRep_Algo()
    algo.Add(compound)
    algo.Projector(proj)
    algo.Update()
    algo.Hide()
    hlr2s = HLRBRep_HLRToShape(algo)

    # Check 1: no-arg form works (we know it does — visible polylines exist).
    print(f"\n  No-arg VCompound() type: {type(hlr2s.VCompound()).__name__}")
    print(f"  No-arg VCompound().IsNull(): {hlr2s.VCompound().IsNull()}")

    # Check 2: per-source form. Try it on the first face directly.
    print("\n  Calling hlr2s.VCompound(face) on first OCC face:")
    if occ_faces:
        first_face = occ_faces[0]
        try:
            result = hlr2s.VCompound(first_face)
            print(f"    SUCCESS — returned {type(result).__name__}, IsNull={result.IsNull()}")
            # Count edges in the result
            from OCC.Core.TopAbs import TopAbs_EDGE
            from OCC.Core.TopExp import TopExp_Explorer as TE
            edge_exp = TE(result, TopAbs_EDGE)
            n_edges = 0
            while edge_exp.More():
                n_edges += 1
                edge_exp.Next()
            print(f"    Edges in the result: {n_edges}")
        except Exception as e:
            print(f"    FAILED: {type(e).__name__}: {e}")
            print("    >> This is H1: the overload isn't wrapped in this pythonocc build.")

    # Check 3: walk all faces, see how many succeed and how many edges total
    print(f"\n  Walking all {len(occ_faces)} faces, counting result edges per category:")
    method_names = ['VCompound', 'Rg1LineVCompound', 'OutLineVCompound',
                    'HCompound', 'Rg1LineHCompound']
    totals = {m: 0 for m in method_names}
    n_per_face_successes = 0
    n_per_face_failures = 0
    failure_msgs = set()

    for face in occ_faces:
        for m in method_names:
            fn = getattr(hlr2s, m, None)
            if fn is None:
                continue
            try:
                result = fn(face)
            except Exception as e:
                n_per_face_failures += 1
                failure_msgs.add(f"{m}: {type(e).__name__}: {e}")
                continue
            n_per_face_successes += 1
            if result is None or result.IsNull():
                continue
            from OCC.Core.TopAbs import TopAbs_EDGE
            edge_exp = TopExp_Explorer(result, TopAbs_EDGE)
            while edge_exp.More():
                totals[m] += 1
                edge_exp.Next()

    print(f"    per-face calls succeeded: {n_per_face_successes}")
    print(f"    per-face calls raised:    {n_per_face_failures}")
    if failure_msgs:
        print("    failure messages (unique):")
        for msg in sorted(failure_msgs)[:5]:
            print(f"      {msg}")
    print("    edges returned per category (summed across all faces):")
    for m in method_names:
        print(f"      {m}: {totals[m]}")

    # ── Verdict ────────────────────────────────────────────────────────────
    print("\n--- Verdict ---")
    if reg is None or (hasattr(reg, 'active_faces') and len(list(reg.active_faces())) == 0):
        print("  H2 likely: face registry empty or absent on this part.")
        print("  → fix: change _build_face_index to use part.named_faces() or")
        print("    use the right registry accessor.")
    elif n_per_face_successes == 0:
        print("  H1 confirmed: every per-source overload call raised.")
        print("  → fix: construct a single-face TopoDS_Shape (e.g. via")
        print("    BRep_Builder + MakeCompound, add the face) and pass *that*")
        print("    to the no-arg overload. Or use a different lookup strategy.")
    elif sum(totals.values()) == 0:
        print("  H1 partial: calls succeed but every result is empty.")
        print("  → the overload exists but doesn't filter the way the docs say.")
        print("  → fall back to coordinate matching against the no-arg result.")
    else:
        print("  Per-source overloads work and return edges. Face binding")
        print("  *should* be populating. Look at _build_face_index logic instead.")

    return 0


if __name__ == '__main__':
    sys.exit(main())
