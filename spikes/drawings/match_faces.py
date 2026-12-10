"""
spikes/drawings/match_faces.py
==============================
V1 validation for Phase D3 Thread A: face-matcher confidence check.

Before writing the 300 lines of kenforma/drawing/binding/ production
code, run this spike on every shipped part to see how the
attribute-matching strategy actually behaves.

Strategy
--------
For each Part:

  1. Extract attributes from every OCC face in the compound:
     surface kind (Plane / Cylinder / Cone / etc.) and key geometric
     parameters (normal + base point for planes, axis + radius for
     cylinders, etc.).

  2. Derive expected attributes for every NamedFace from the part's
     feature tree (read node.kind + node.params for the feature that
     created this face, plus any pattern instances that transform it).

  3. Score every (NamedFace, OCC face) pair. The score is:
       - 0 if surface kinds don't match (hard reject)
       - small (penalty) for each attribute that differs
       - large (penalty) if attributes are in different orders of
         magnitude
     Lower is better. A clear winner has score < 1.0; ambiguous
     pairings score within 10% of each other.

  4. Print the score matrix and the "best match" per NamedFace.

What success looks like
-----------------------
- Every NamedFace has a unique winner.
- Score gaps between the winner and the second-best are large
  (>= 2x), so small numerical noise doesn't flip the choice.
- No two NamedFaces want the same OCC face.

What failure looks like
-----------------------
- Two NamedFaces tie for the same OCC face (collision -> ambiguous).
- A NamedFace has no surface-kind-matching OCC face (e.g. through-cut
  bottom face doesn't exist in the geometry).
- All scores are similar (matcher lacks discrimination).

Each of these tells us something specific about what the production
code needs to handle that the design doc didn't anticipate.

Run
---
  python spikes/drawings/match_faces.py [part_name ...]

With no args, runs over all of:
  bracket, coffee_mug, pipe_reducer, b165_flange
"""

from __future__ import annotations

import math
import sys
from pathlib import Path


# ── Plumbing ──────────────────────────────────────────────────────────────────

REPO_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))


SHIPPED_PARTS = ['bracket', 'coffee_mug', 'pipe_reducer', 'b165_flange']


def _load_part(name: str):
    """Run a shipped .kenforma file and return the constructed Part."""
    from kenforma.units import execute_kenforma_source
    src = (REPO_ROOT / 'examples' / f'{name}.kenforma').read_text()
    ns = execute_kenforma_source(src)
    part = ns.get('part')
    assert part is not None, f'{name}.kenforma did not define a `part`'
    return part


# ── Attribute extraction from OCC ─────────────────────────────────────────────

def _occ_face_attrs(occ_face) -> dict:
    """Extract attributes from a TopoDS_Face. Returns a dict with the
    surface kind and geometric parameters.

    Surface kinds we handle in D3:
      - 'plane':    normal vector + a point on the plane
      - 'cylinder': axis (point + direction) + radius
      - 'cone':     apex + axis + half-angle (we don't dimension these
                    in D2/D3 but extract so they can match if propagated)
      - 'sphere':   center + radius
      - 'torus':    center + axis + major/minor radii
      - 'other':    every other surface (BSpline/Bezier/etc.) — match
                    only against expected 'other' kinds.

    For 'plane', a non-degenerate 3D bbox is required so we can use
    bbox center as the in-plane reference point.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import (
        GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
        GeomAbs_Sphere, GeomAbs_Torus,
    )
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    surf = BRepAdaptor_Surface(occ_face)
    kind = surf.GetType()

    # Always compute the 3D bbox
    bnd = Bnd_Box()
    brepbndlib.Add(occ_face, bnd)
    if not bnd.IsVoid():
        x0, y0, z0, x1, y1, z1 = bnd.Get()
        bbox = (x0, y0, z0, x1, y1, z1)
    else:
        bbox = None

    if kind == GeomAbs_Plane:
        plane = surf.Plane()
        loc = plane.Location()
        axis = plane.Axis().Direction()
        return {
            'kind':   'plane',
            'point':  (loc.X(), loc.Y(), loc.Z()),
            'normal': (axis.X(), axis.Y(), axis.Z()),
            'bbox':   bbox,
        }
    if kind == GeomAbs_Cylinder:
        cyl = surf.Cylinder()
        axis = cyl.Axis()
        loc = axis.Location()
        dir_ = axis.Direction()
        return {
            'kind':   'cylinder',
            'point':  (loc.X(), loc.Y(), loc.Z()),
            'axis':   (dir_.X(), dir_.Y(), dir_.Z()),
            'radius': cyl.Radius(),
            'bbox':   bbox,
        }
    if kind == GeomAbs_Cone:
        cone = surf.Cone()
        apex = cone.Apex()
        axis = cone.Axis().Direction()
        return {
            'kind':       'cone',
            'apex':       (apex.X(), apex.Y(), apex.Z()),
            'axis':       (axis.X(), axis.Y(), axis.Z()),
            'half_angle': cone.SemiAngle(),
            'bbox':       bbox,
        }
    if kind == GeomAbs_Sphere:
        sph = surf.Sphere()
        loc = sph.Location()
        return {
            'kind':   'sphere',
            'center': (loc.X(), loc.Y(), loc.Z()),
            'radius': sph.Radius(),
            'bbox':   bbox,
        }
    if kind == GeomAbs_Torus:
        tor = surf.Torus()
        loc = tor.Location()
        axis = tor.Axis().Direction()
        return {
            'kind':         'torus',
            'center':       (loc.X(), loc.Y(), loc.Z()),
            'axis':         (axis.X(), axis.Y(), axis.Z()),
            'major_radius': tor.MajorRadius(),
            'minor_radius': tor.MinorRadius(),
            'bbox':         bbox,
        }
    return {'kind': 'other', 'bbox': bbox}


def _enumerate_occ_faces(compound):
    """Walk a TopoDS compound and yield (index, occ_face) for each face."""
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopoDS import topods
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    i = 0
    while explorer.More():
        yield i, topods.Face(explorer.Current())
        explorer.Next()
        i += 1


# ── Expected-attribute derivation from the kenforma feature tree ─────────────

# Direction strings used in extrude/cut_extrude → unit vectors.
_DIRECTION_VECTORS = {
    '+X': (1.0, 0.0, 0.0),  '-X': (-1.0, 0.0, 0.0),
    '+Y': (0.0, 1.0, 0.0),  '-Y': (0.0, -1.0, 0.0),
    '+Z': (0.0, 0.0, 1.0),  '-Z': (0.0, 0.0, -1.0),
}


def _expected_attrs(named_face, part) -> dict:
    """Derive expected attributes for a NamedFace from the feature tree.

    Returns a dict in the same shape as _occ_face_attrs (so scoring is
    apples-to-apples). May return ``{'kind': 'unknown'}`` if we don't
    know how to predict this face — those are flagged in the output and
    will need different handling (or no expected attribute, in which
    case the matcher should fall back to identifier-based heuristics).
    """
    identifier = named_face.identifier

    # Decompose identifier:
    #   simple feature: 'Boss1.top' → ('Boss1', '', 'top')
    #   pattern instance: 'HolePattern.instance_2.Cut1.wall'
    #                      → ('Cut1', 'instance_2', 'wall'), prefixed by
    #                        the pattern feature 'HolePattern'
    pattern_feature, pattern_idx, src_feature, suffix = _decompose_identifier(identifier)

    if src_feature is None:
        return {'kind': 'unknown', 'reason': 'could not decompose identifier'}

    feature_node = part._feature_index.get(src_feature)
    if feature_node is None:
        return {'kind': 'unknown', 'reason': f'feature {src_feature!r} not in index'}

    # Compute the expected attributes for the *base* (no pattern) case
    if feature_node.kind == 'extrude':
        attrs = _expected_extrude_attrs(feature_node, suffix, part)
    elif feature_node.kind == 'revolve':
        attrs = _expected_revolve_attrs(feature_node, suffix, part)
    elif feature_node.kind == 'cut_extrude':
        attrs = _expected_cut_extrude_attrs(feature_node, suffix, part)
    elif feature_node.kind == 'cut_revolve':
        attrs = _expected_cut_revolve_attrs(feature_node, suffix, part)
    elif feature_node.kind == 'sweep':
        attrs = _expected_sweep_attrs(feature_node, suffix, part)
    else:
        return {'kind': 'unknown',
                'reason': f'no derivation for feature kind {feature_node.kind!r}'}

    # If this is a pattern instance, translate by the pattern offset.
    if pattern_feature and pattern_idx is not None:
        pat_node = part._feature_index.get(pattern_feature)
        if pat_node is not None:
            attrs = _apply_pattern_transform(attrs, pat_node, pattern_idx)

    return attrs


def _decompose_identifier(identifier: str):
    """Decompose a NamedFace identifier into (pattern_feat, idx, src_feat, suffix).

    Patterns:
      'Boss1.top'                              → (None, None, 'Boss1', 'top')
      'Cut1.wall'                              → (None, None, 'Cut1', 'wall')
      'HolePattern.instance_2.Cut1.wall'        → ('HolePattern', 2, 'Cut1', 'wall')
      'Cut1.bottom'                            → (None, None, 'Cut1', 'bottom')
      'Boss1.side_3'                           → (None, None, 'Boss1', 'side_3')

    For pattern instances, the leading segment is the pattern feature
    name; the second segment is 'instance_<N>'; the third is the
    source feature; the rest is the suffix.
    """
    parts = identifier.split('.')
    if len(parts) >= 4 and parts[1].startswith('instance_'):
        try:
            idx = int(parts[1].split('_', 1)[1])
        except ValueError:
            return (None, None, None, None)
        pattern_feat = parts[0]
        src_feat = parts[2]
        suffix = '.'.join(parts[3:])
        return (pattern_feat, idx, src_feat, suffix)
    if len(parts) >= 2:
        return (None, None, parts[0], '.'.join(parts[1:]))
    return (None, None, None, None)


def _expected_extrude_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for an extrude's faces.

    extrude with direction='+Z' and depth d creates:
      - top:    plane, normal=+Z, at z=z_base+d
      - bottom: plane, normal=-Z, at z=z_base
      - side_N: plane, perpendicular to +Z, position depends on sketch
                (we can compute from sketch profile if needed; for V1
                we just record kind+axis and leave position vague)
      - lateral: combined side surface, kind='plane' but multiple faces
                — V1 marks as 'unknown' for now (single .lateral
                identifier vs. multiple OCC plane faces; the matcher
                needs special handling)
    """
    depth_si = node.params.get('depth_si')   # meters
    direction = node.params.get('direction', '+Z')
    extrude_dir = _DIRECTION_VECTORS.get(direction, (0.0, 0.0, 1.0))

    if depth_si is None:
        return {'kind': 'unknown', 'reason': 'extrude has no depth'}

    depth_mm = depth_si * 1000.0   # meters → mm
    # z_base for the extrude is determined by the sketch plane. For
    # simplicity in V1, assume z_base = 0 unless sketch records otherwise.
    z_base = 0.0
    sketch_name = node.params.get('sketch')
    if sketch_name:
        sk_node = part._feature_index.get(sketch_name)
        if sk_node is not None:
            # offset_plane sketches record their offset; XY/YZ/XZ_plane
            # sketches have offset 0.
            z_base = sk_node.params.get('plane_offset_si', 0.0) * 1000.0

    if suffix == 'top':
        top_point = tuple(c * depth_mm + (0 if i != 2 else z_base)
                          for i, c in enumerate(extrude_dir))
        # Cleaner: top is at z_base + depth along the extrude_dir axis
        top_point = (
            extrude_dir[0] * depth_mm,
            extrude_dir[1] * depth_mm,
            z_base + extrude_dir[2] * depth_mm,
        )
        return {
            'kind':   'plane',
            'normal': extrude_dir,
            'point':  top_point,
        }
    if suffix == 'bottom':
        bot_point = (0.0, 0.0, z_base)
        neg_dir = tuple(-c for c in extrude_dir)
        return {
            'kind':   'plane',
            'normal': neg_dir,
            'point':  bot_point,
        }
    if suffix.startswith('side_') or suffix == 'lateral':
        # We can't predict individual side positions without parsing
        # the sketch profile. Return a generic "planar, perpendicular
        # to extrude_dir" attribute.
        return {
            'kind':                'plane',
            'normal_perpendicular_to': extrude_dir,
            'note':                'side face — position derives from sketch',
        }
    return {'kind': 'unknown', 'reason': f'unknown extrude suffix {suffix!r}'}


def _expected_revolve_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a revolve's faces."""
    axis_point = node.params.get('axis_point')
    axis_dir = node.params.get('axis_dir')
    if axis_point is None or axis_dir is None:
        return {'kind': 'unknown', 'reason': 'revolve missing axis params'}

    # Coerce to numeric 3-tuples. Some parts (pipe_reducer) author axes
    # via ReferenceAxis names where axis_point/axis_dir may be strings or
    # custom objects, not numeric sequences. Skip those rather than crash.
    try:
        ap_t = (float(axis_point[0]), float(axis_point[1]), float(axis_point[2]))
        ad_t = (float(axis_dir[0]),   float(axis_dir[1]),   float(axis_dir[2]))
    except (TypeError, ValueError, IndexError):
        return {'kind': 'unknown',
                'reason': f'non-numeric axis on revolve {node.name!r}'}

    if suffix == 'lateral':
        # Could be cylinder, cone, sphere, or BSpline depending on the
        # profile. V1 records it as 'revolution_surface' and matches
        # against any non-planar curved surface.
        return {
            'kind':       'revolution_surface',
            'axis_point': ap_t,
            'axis':       ad_t,
        }
    if suffix in ('start_cap', 'end_cap'):
        return {
            'kind':   'plane',
            'axis':   ad_t,
            'note':   'cap of partial revolution',
        }
    return {'kind': 'unknown', 'reason': f'unknown revolve suffix {suffix!r}'}


def _expected_cut_extrude_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a cut_extrude's faces.

    For a circular hole cut (sketch is a single circle), the wall is
    a cylinder. We can derive the center + radius from the sketch.
    """
    sketch_name = node.params.get('sketch')
    direction = node.params.get('direction', '-Z')
    depth_si = node.params.get('depth_si')
    cut_dir = _DIRECTION_VECTORS.get(direction, (0.0, 0.0, -1.0))

    sketch_circle = _extract_circle_from_sketch(sketch_name, part) if sketch_name else None

    if suffix == 'wall':
        if sketch_circle is None:
            return {'kind': 'unknown',
                    'reason': 'cut_extrude wall but sketch has no circle'}
        cx, cy, radius_si = sketch_circle
        # Sketch is on a plane; the circle's (cx, cy) are 2D-on-plane
        # coords. For a sketch on XY (z=0) cut downward, the cylinder
        # axis is at (cx_mm, cy_mm, *) with direction cut_dir.
        z_base = _sketch_plane_offset_mm(sketch_name, part)
        return {
            'kind':   'cylinder',
            'point':  (cx * 1000.0, cy * 1000.0, z_base),
            'axis':   cut_dir,
            'radius': radius_si * 1000.0,
        }
    if suffix == 'bottom':
        # For a through-cut (depth = host thickness), the bottom face
        # is degenerate and won't have a corresponding OCC face. For
        # a blind cut, it's a planar disc.
        if depth_si is None:
            return {'kind': 'unknown', 'reason': 'cut_extrude has no depth'}
        if sketch_circle is None:
            return {'kind': 'unknown', 'reason': 'cut_extrude has no circle'}
        z_base = _sketch_plane_offset_mm(sketch_name, part)
        cut_depth_mm = depth_si * 1000.0
        z_bottom = z_base + cut_dir[2] * cut_depth_mm
        cx, cy, _ = sketch_circle
        return {
            'kind':       'plane',
            'normal':     tuple(-c for c in cut_dir),
            'point':      (cx * 1000.0, cy * 1000.0, z_bottom),
            'maybe_degenerate_for_through_cut': True,
        }
    return {'kind': 'unknown', 'reason': f'unknown cut_extrude suffix {suffix!r}'}


def _expected_cut_revolve_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a cut_revolve's faces."""
    axis_point = node.params.get('axis_point')
    axis_dir = node.params.get('axis_dir')
    if axis_point is None or axis_dir is None:
        return {'kind': 'unknown', 'reason': 'cut_revolve missing axis params'}
    try:
        ap_t = (float(axis_point[0]), float(axis_point[1]), float(axis_point[2]))
        ad_t = (float(axis_dir[0]),   float(axis_dir[1]),   float(axis_dir[2]))
    except (TypeError, ValueError, IndexError):
        return {'kind': 'unknown',
                'reason': f'non-numeric axis on cut_revolve {node.name!r}'}
    if suffix == 'lateral':
        return {
            'kind':       'revolution_surface',
            'axis_point': ap_t,
            'axis':       ad_t,
        }
    if suffix in ('start_cap', 'end_cap'):
        return {'kind': 'plane', 'axis': ad_t}
    return {'kind': 'unknown', 'reason': f'unknown cut_revolve suffix {suffix!r}'}


def _expected_sweep_attrs(node, suffix: str, part) -> dict:
    """Expected attrs for a sweep's faces."""
    if suffix == 'top':
        return {'kind': 'plane', 'note': 'sweep end cap'}
    if suffix == 'bottom':
        return {'kind': 'plane', 'note': 'sweep start cap'}
    if suffix == 'lateral':
        return {'kind': 'revolution_surface', 'note': 'swept lateral'}
    return {'kind': 'unknown', 'reason': f'unknown sweep suffix {suffix!r}'}


def _apply_pattern_transform(attrs: dict, pat_node, instance_idx: int) -> dict:
    """Translate the expected attributes by the pattern's offset."""
    if pat_node.kind == 'pattern_linear':
        direction = pat_node.params.get('direction', '+X')
        spacing_si = pat_node.params.get('spacing_si') or pat_node.params.get('spacing')
        if spacing_si is None:
            return attrs
        offset_mm = spacing_si * 1000.0 * instance_idx
        offset_vec = _DIRECTION_VECTORS.get(direction, (1.0, 0.0, 0.0))
        translation = tuple(c * offset_mm for c in offset_vec)
        return _translate_attrs(attrs, translation)
    if pat_node.kind == 'pattern_circular':
        # Circular patterns rotate around an axis. V1 punts; production
        # binding would handle this for parts that use it.
        return attrs   # base attrs without rotation — will mismatch
    return attrs


def _translate_attrs(attrs: dict, translation: tuple) -> dict:
    """Translate position-bearing attrs (point/center/apex) by a 3D vector."""
    out = dict(attrs)
    tx, ty, tz = translation
    for key in ('point', 'center', 'apex', 'axis_point'):
        if key in out and isinstance(out[key], tuple) and len(out[key]) == 3:
            ox, oy, oz = out[key]
            out[key] = (ox + tx, oy + ty, oz + tz)
    return out


def _extract_circle_from_sketch(sketch_name: str, part) -> tuple | None:
    """If the sketch contains a single circle, return (cx, cy, radius)
    in meters (sketch-frame). Else None."""
    sk_node = part._feature_index.get(sketch_name)
    if sk_node is None:
        return None
    sk = sk_node.params.get('sketch')
    if sk is None:
        return None
    circles = getattr(sk, '_circles', None)
    if circles is None or len(circles) != 1:
        return None
    c = next(iter(circles.values()))
    # Extract center and radius. The sketch uses pint quantities;
    # convert to SI floats.
    try:
        cx = float(getattr(c.center.x, 'magnitude', c.center.x))
        cy = float(getattr(c.center.y, 'magnitude', c.center.y))
        r  = float(getattr(c.radius, 'magnitude', c.radius))
        # Detect units. If sketch authored in inches, cx/cy/r are in
        # inches but we need meters. Look at the units attribute on the
        # quantity. Easiest path: assume the sketch's _to_si returns
        # SI; lacking that, convert if the unit string is inches.
        for name, val in (('cx', c.center.x), ('cy', c.center.y), ('r', c.radius)):
            unit = str(getattr(val, 'units', '')).lower()
            if 'inch' in unit or 'in' == unit:
                # convert to meters
                if name == 'cx': cx = cx * 0.0254
                if name == 'cy': cy = cy * 0.0254
                if name == 'r':  r  = r  * 0.0254
        return (cx, cy, r)
    except Exception:
        return None


def _sketch_plane_offset_mm(sketch_name: str, part) -> float:
    """The z-offset of a sketch plane in mm (for sketches on XY or
    offset planes)."""
    sk_node = part._feature_index.get(sketch_name)
    if sk_node is None:
        return 0.0
    return float(sk_node.params.get('plane_offset_si', 0.0)) * 1000.0


# ── Scoring ───────────────────────────────────────────────────────────────────

def _score_match(expected: dict, actual: dict) -> float:
    """Score how well an actual OCC face matches expected attributes.

    Lower is better. ``inf`` means hard reject (kind mismatch).
    A clear winner scores < 1.0; ambiguous matches score similarly.
    """
    if expected.get('kind') == 'unknown':
        return float('inf')

    # Kind-level matching with some flexibility:
    #   expected 'revolution_surface' matches actual {cylinder, cone, sphere, torus, other}
    #   expected 'plane' matches actual 'plane'
    #   expected 'cylinder' matches actual 'cylinder'
    e_kind = expected['kind']
    a_kind = actual.get('kind')
    if e_kind == 'plane' and a_kind != 'plane':
        return float('inf')
    if e_kind == 'cylinder' and a_kind != 'cylinder':
        return float('inf')
    if e_kind == 'revolution_surface' and a_kind not in (
        'cylinder', 'cone', 'sphere', 'torus', 'other', 'plane',
    ):
        return float('inf')

    score = 0.0

    # Normal direction agreement for planes
    if e_kind == 'plane' and 'normal' in expected and 'normal' in actual:
        dot = sum(e * a for e, a in zip(expected['normal'], actual['normal']))
        # Normals can be anti-parallel due to OCC orientation conventions
        # — accept either sign as a match.
        score += 1.0 - abs(dot)   # 0 for parallel/anti-parallel, 1 for perpendicular

    # Position agreement
    if 'point' in expected and 'point' in actual:
        ep = expected['point']
        ap = actual['point']
        dist = math.sqrt(sum((e - a) ** 2 for e, a in zip(ep, ap)))
        # Position penalty: normalize by 1 mm — every mm off adds 1 to the score
        score += dist

    # Radius agreement for cylinders
    if e_kind == 'cylinder':
        if 'radius' in expected and 'radius' in actual:
            score += abs(expected['radius'] - actual['radius']) * 10  # mm radius error scaled
        if 'axis' in expected and 'axis' in actual:
            dot = sum(e * a for e, a in zip(expected['axis'], actual['axis']))
            score += 1.0 - abs(dot)
        # Cylinder position: the cylinder's anchor point can be ANYWHERE
        # along the axis (OCC's choice). So position match needs to be
        # measured PERPENDICULAR to the axis, not absolute distance.
        if 'point' in expected and 'point' in actual and 'axis' in expected:
            ep = expected['point']
            ap = actual['point']
            ax = expected['axis']
            # Vector from expected anchor to actual anchor
            d = tuple(a - e for e, a in zip(ep, ap))
            # Component along axis
            dot_along = sum(c * a for c, a in zip(d, ax))
            # Perpendicular distance
            perp = tuple(c - dot_along * a for c, a in zip(d, ax))
            perp_dist = math.sqrt(sum(c * c for c in perp))
            # Re-score: replace the gross position penalty (added above)
            # with this perpendicular-only one.
            gross = math.sqrt(sum(c * c for c in d))
            score -= gross   # undo the gross 'point' penalty
            score += perp_dist

    return score


# ── Main report ───────────────────────────────────────────────────────────────

def _report_part(name: str) -> None:
    print('=' * 76)
    print(f'PART: {name}')
    print('=' * 76)

    part = _load_part(name)

    # Build the OCC compound
    from kenforma.export.step import FeatureEvaluator
    compound, _ = FeatureEvaluator(part).evaluate()

    # Collect OCC face attrs
    occ_attrs = []
    for i, f in _enumerate_occ_faces(compound):
        occ_attrs.append((i, _occ_face_attrs(f)))
    print(f'\nOCC faces: {len(occ_attrs)}')
    for i, a in occ_attrs:
        kind = a['kind']
        if kind == 'plane':
            n = a.get('normal', (0, 0, 0))
            p = a.get('point', (0, 0, 0))
            print(f'  [{i:2d}] plane    normal=({n[0]:+.2f}, {n[1]:+.2f}, {n[2]:+.2f}) '
                  f'point=({p[0]:+.2f}, {p[1]:+.2f}, {p[2]:+.2f})')
        elif kind == 'cylinder':
            p = a.get('point', (0, 0, 0))
            x = a.get('axis', (0, 0, 0))
            r = a.get('radius', 0)
            print(f'  [{i:2d}] cylinder anchor=({p[0]:+.2f}, {p[1]:+.2f}, {p[2]:+.2f}) '
                  f'axis=({x[0]:+.2f}, {x[1]:+.2f}, {x[2]:+.2f}) r={r:.3f}')
        else:
            print(f'  [{i:2d}] {kind}')

    # Collect expected attrs per NamedFace
    named_faces = part.named_faces()
    print(f'\nNamedFaces: {len(named_faces)}')
    for nf in named_faces:
        exp = _expected_attrs(nf, part)
        if exp['kind'] == 'unknown':
            reason = exp.get('reason', '?')
            print(f'  [{nf.identifier}] expected=UNKNOWN ({reason})')
        elif exp['kind'] == 'plane':
            n = exp.get('normal', exp.get('normal_perpendicular_to', ('?',)*3))
            p = exp.get('point', None)
            extras = exp.get('note', '')
            p_str = f'point=({p[0]:+.2f}, {p[1]:+.2f}, {p[2]:+.2f})' if p else '(no position)'
            n_str = f'normal=({n[0]:+.2f}, {n[1]:+.2f}, {n[2]:+.2f})' if isinstance(n, tuple) else f'normal_perp_to={n}'
            print(f'  [{nf.identifier}] plane {n_str} {p_str} {extras}')
        elif exp['kind'] == 'cylinder':
            p = exp.get('point', (0, 0, 0))
            x = exp.get('axis', (0, 0, 0))
            r = exp.get('radius', 0)
            print(f'  [{nf.identifier}] cylinder anchor=({p[0]:+.2f}, {p[1]:+.2f}, {p[2]:+.2f}) '
                  f'axis=({x[0]:+.2f}, {x[1]:+.2f}, {x[2]:+.2f}) r={r:.3f}')
        elif exp['kind'] == 'revolution_surface':
            ap = exp.get('axis_point', (0, 0, 0))
            ax = exp.get('axis', (0, 0, 0))
            print(f'  [{nf.identifier}] revolution axis_pt=({ap[0]:+.2f}, {ap[1]:+.2f}, {ap[2]:+.2f}) '
                  f'axis=({ax[0]:+.2f}, {ax[1]:+.2f}, {ax[2]:+.2f})')
        else:
            print(f'  [{nf.identifier}] {exp["kind"]}')

    # Score every (NamedFace, OCC face) pair and report best matches
    print('\nBest match per NamedFace:')
    occ_winners: dict[int, list[str]] = {}   # OCC idx → [NamedFace ids that picked it]
    for nf in named_faces:
        exp = _expected_attrs(nf, part)
        if exp['kind'] == 'unknown':
            print(f'  {nf.identifier:<55} -> SKIP ({exp.get("reason", "?")})')
            continue
        scores = []
        for i, attrs in occ_attrs:
            s = _score_match(exp, attrs)
            scores.append((s, i))
        scores.sort()
        best = scores[0]
        runner = scores[1] if len(scores) > 1 else (float('inf'), -1)

        # Quality summary. Two thresholds:
        #   gap_to_runner = how much better than the next-best
        #   absolute      = the winner's own score, regardless of gap
        # A "good" match has both: small absolute (near 0 = close fit)
        # AND large gap (winner discrimates clearly from runner-up).
        gap = (runner[0] - best[0]) if best[0] < float('inf') else 0.0
        if best[0] == float('inf'):
            quality = 'NO MATCH'
        elif best[0] > 10.0:
            # "Best" is far from anything — winner is best-of-bad.
            # Typically through-cut bottoms (face doesn't exist) or
            # patterned faces where transform isn't applied.
            quality = f'BEST-OF-BAD (abs: {best[0]:.2f})'
        elif gap < 0.5:
            quality = f'AMBIG (next: {runner[0]:.2f})'
        elif gap < 2.0:
            quality = f'OK    (gap: {gap:.2f})'
        else:
            quality = f'CLEAR (gap: {gap:.2f})'

        winner_str = f'occ_face[{best[1]:2d}]' if best[1] >= 0 else 'NONE'
        print(f'  {nf.identifier:<55} -> {winner_str:14s} score={best[0]:6.2f}  {quality}')

        if best[1] >= 0:
            occ_winners.setdefault(best[1], []).append(nf.identifier)

    # Detect collisions
    collisions = {i: nfs for i, nfs in occ_winners.items() if len(nfs) > 1}
    print(f'\nCollisions (one OCC face claimed by multiple NamedFaces): {len(collisions)}')
    for i, nfs in collisions.items():
        print(f'  occ_face[{i}]: {nfs}')


def main():
    parts = sys.argv[1:] or SHIPPED_PARTS
    for name in parts:
        try:
            _report_part(name)
        except Exception as e:
            print(f'!! {name}: failed with {type(e).__name__}: {e}')
        print()


if __name__ == '__main__':
    main()
