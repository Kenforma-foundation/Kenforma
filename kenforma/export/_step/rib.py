"""OCC builder for ``kind='rib'``.

An open sketch profile is thickened (one side / both sides /
mid-plane) and extruded parallel or normal to the sketch until it
meets the existing body, then fused. A profile that does not reach
a face raises :class:`FeatureBuildError` rather than leaving the
solid unchanged.
"""

from __future__ import annotations

from kenforma.export._step.errors import FeatureBuildError, RibBuildError
from kenforma.export._step.occ_util import _translate_shape
from kenforma.part.rib import (
    MIN_THICKNESS_SI,
    NO_BODY,
    NO_REACH,
    NO_SKETCH,
    NO_STRIP,
    NO_TOOL,
    TOO_THIN,
    choose_fill_direction,
    sketch_is_closed_rib_profile,
    thickness_offsets_mm,
)

_REACH_DIST_MM = 1e-3
_ADDED_VOLUME_EPS_MM3 = 1e-4
_NEAR_STRIP_MM = 1.0
_RAY_EPS_MM = 0.05
_RAY_LENGTH_MM = 1.0e4
# Kissing faces (one-side strip against the L) leave two solids
# on an exact fuse. Retry: extract the solid from the Compound
# wrapper, GlueShift / GlueFull, then ``union`` at this fuzzy.
# Do not raise the fuzzy: 0.25 / 1.0 mm silently move geometry
# (the same class as growing T). ``run_boolean_op`` takes the
# public kind ``union``, not the native name.
_FUSE_TOUCH_FUZZY_MM = 0.05
_FUSE_VOLUME_TOL_MM3 = 1.0
ONE_SIDE_NORMAL_JOIN = (
    "'{name}': one-sided normal rib could not be joined to the part; "
    "try Both sides or a parallel rib"
)


def build_rib_tool(evaluator, node, params, current_solid):
    """The rib solid to fuse, in millimetres, or raise.

    ``current_solid`` is the accumulator the rib must reach. The
    returned shape is the added material only — the caller fuses.
    """
    name = getattr(node, 'name', 'rib')
    if current_solid is None:
        raise RibBuildError(NO_BODY.format(name=name), feature=name)

    sk, plane_obj = evaluator._resolve_sketch(params)
    if sk is None:
        raise RibBuildError(NO_SKETCH.format(
            name=name, sketch=params.get('sketch')), feature=name)
    if sketch_is_closed_rib_profile(sk):
        raise RibBuildError(
            f"'{name}': rib needs an open sketch profile (a line, an "
            f"open chain of lines, or an open arc). Sketch "
            f"{getattr(sk, 'name', '?')!r} is a closed section.",
            feature=name,
        )

    wire = evaluator._open_wire(sk, plane_obj, node, role='rib profile')
    thickness_si = params.get('thickness_si')
    if thickness_si is None or float(thickness_si) <= 0.0:
        raise RibBuildError(
            f"'{name}': rib thickness is missing or not positive.",
            feature=name,
        )
    if float(thickness_si) < MIN_THICKNESS_SI:
        raise RibBuildError(f"'{name}': {TOO_THIN}", feature=name)
    thickness_mm = float(thickness_si) * 1000.0
    side = str(params.get('thickness_side') or 'midplane')
    direction = str(params.get('direction') or 'parallel')
    flip = bool(params.get('flip'))
    fill_flip = bool(params.get('fill_flip'))
    t_neg, t_pos = thickness_offsets_mm(thickness_mm, side, flip)
    total_t = t_neg + t_pos
    if total_t <= 0.0:
        raise RibBuildError(
            f"'{name}': rib thickness is missing or not positive.",
            feature=name,
        )

    nx, ny, nz = evaluator._plane_normal(plane_obj)
    normal = _unit((float(nx), float(ny), float(nz)))
    pts, tangent = _wire_points_and_tangent_mm(wire)
    if len(pts) < 2:
        raise RibBuildError(
            f"'{name}': rib profile has fewer than two points, so "
            f"there is no path to thicken.",
            feature=name,
        )
    if _length(tangent) <= 1e-15:
        raise RibBuildError(
            f"'{name}': rib profile is degenerate — the path has no "
            f"length to thicken.",
            feature=name,
        )
    in_plane = _unit(_cross(normal, tangent))
    if in_plane == (0.0, 0.0, 0.0):
        raise RibBuildError(
            f"'{name}': rib profile is parallel to the sketch normal, "
            f"so a thickness direction cannot be formed.",
            feature=name,
        )

    _require_endpoints_on_body(name, pts, current_solid)

    if direction == 'normal':
        thick_dir = in_plane
        fill_axis = normal
    else:
        thick_dir = normal
        fill_axis = in_plane
    fill_dir, ambiguous = _toward_body(
        fill_axis, pts, current_solid, fill_flip, name=name)
    # Normal must hit both bounding faces (a mid-span web). Parallel
    # retries the opposite fill only when the ray is ambiguous —
    # both-way fill on parallel is a bbox slab (B8 / far-wall).
    both_bounds = direction == 'normal' and not fill_flip
    retry_opposite = both_bounds or (ambiguous and not fill_flip)

    if t_neg > 0.0:
        wire = _translate_shape(
            wire,
            -thick_dir[0] * t_neg,
            -thick_dir[1] * t_neg,
            -thick_dir[2] * t_neg,
        )
    strip = _prism(wire, thick_dir, total_t, NO_STRIP.format(name=name))
    extent = _fill_extent_mm(evaluator, current_solid, name)
    added = _added_along_fill(
        evaluator, strip, fill_dir, extent, current_solid, name,
        retry_opposite=retry_opposite,
        pts=pts if direction == 'normal' else None)
    if direction == 'normal':
        added = _overlap_into_walls(
            evaluator, added, current_solid, pts, name, thick_dir)
    return added


def _prism(base, direction, length_mm: float, fail: str):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    vec = gp_Vec(
        direction[0] * length_mm,
        direction[1] * length_mm,
        direction[2] * length_mm,
    )
    try:
        maker = BRepPrimAPI_MakePrism(base, vec)
        if not maker.IsDone():
            raise RuntimeError('BRepPrimAPI_MakePrism was not done')
        shape = maker.Shape()
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise RibBuildError(
            f"{fail} ({type(exc).__name__}: {exc})"
        ) from exc
    if shape is None or shape.IsNull():
        raise RibBuildError(fail)
    return shape


def _added_along_fill(evaluator, strip, fill_dir, extent, body, name,
                      retry_opposite: bool = False, thick_dir=None,
                      keep_body_overlap: bool = False, pts=None):
    """Prism + clip along ``fill_dir``, and the opposite when asked.

    Both sides are kept when each reaches the body (a mid-span
    normal rib must hit both bounding faces). Clip-box and cut
    failures raise; they are not an empty fill. ``thick_dir`` and
    ``keep_body_overlap`` are accepted for callers and unused.
    ``pts`` is the normal-mode first-hit cap. Parallel omits it
    so an off-45° gusset is not chopped at the centroid ray.
    """
    other = (-fill_dir[0], -fill_dir[1], -fill_dir[2])
    try:
        first = _tool_from_fill(
            evaluator, strip, fill_dir, extent, body, name, pts=pts)
    except FeatureBuildError as exc:
        if not retry_opposite or not _is_empty_fill(exc):
            raise
        return _tool_from_fill(
            evaluator, strip, other, extent, body, name, pts=pts)
    if not retry_opposite:
        return first
    try:
        second = _tool_from_fill(
            evaluator, strip, other, extent, body, name, pts=pts)
    except FeatureBuildError as exc:
        if _is_empty_fill(exc):
            return first
        raise
    return _compact_solids(evaluator, evaluator._fuse(first, second))


def _tool_from_fill(evaluator, strip, fill_dir, extent, body, name,
                    thick_dir=None, keep_body_overlap: bool = False,
                    pts=None):
    length = extent
    if pts is not None:
        hit = _ray_hit_mm(_centroid(pts), fill_dir, body, name=name)
        if hit is not None:
            length = min(float(hit), extent)
    raw = _prism(strip, fill_dir, length, NO_TOOL.format(name=name))
    clipped = _clip_to_body_bbox(evaluator, raw, body, name)
    added = _added_material(evaluator, clipped, body, strip, name)
    if evaluator._solid_volume(added) <= _ADDED_VOLUME_EPS_MM3:
        raise RibBuildError(
            NO_REACH.format(name=name), feature=name, reason='no_reach')
    if not _reaches_body(clipped, body, name=name):
        raise RibBuildError(
            NO_REACH.format(name=name), feature=name, reason='no_reach')
    return added


#: Codes that mean "this side added nothing" — not a kernel fault.
_EMPTY_FILL_REASONS = frozenset({'no_reach', 'empty_clip'})


def _is_empty_fill(exc) -> bool:
    """True only for a real empty clip or NO_REACH — not a kernel fault.

    Matches ``RibBuildError.reason``, not the message text.
    """
    return getattr(exc, 'reason', None) in _EMPTY_FILL_REASONS


def _make_body_clip_box(corners):
    """OCC box for the body AABB. Isolated so tests can stub it."""
    xmin, ymin, zmin, xmax, ymax, zmax = corners
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(
        gp_Pnt(xmin, ymin, zmin),
        gp_Pnt(xmax, ymax, zmax),
    ).Shape()


def _clip_to_body_bbox(evaluator, tool, body, name):
    """Keep the tool inside the body box. Failures raise; no fallback."""
    corners = evaluator._bbox_corners_mm(body)
    if corners is None:
        raise RibBuildError(
            f"'{name}': rib could not read the body bounding box "
            f"to clip the tool.",
            feature=name,
        )
    try:
        box = _make_body_clip_box(corners)
    except Exception as exc:
        raise RibBuildError(
            f"'{name}': rib clip box failed "
            f"({type(exc).__name__}: {exc}).",
            feature=name,
        ) from exc
    if box is None or _is_null(box):
        raise RibBuildError(
            f"'{name}': rib clip box failed to build.",
            feature=name,
        )
    try:
        clipped = evaluator._common(tool, box)
    except FeatureBuildError as exc:
        raise RibBuildError(
            f"'{name}': rib clip against the body box failed ({exc}).",
            feature=name,
        ) from exc
    if clipped is None or _is_null(clipped):
        raise RibBuildError(
            f"'{name}': rib clip against the body box is empty.",
            feature=name, reason='empty_clip',
        )
    return clipped


def _added_material(evaluator, clipped, body, strip, name, thick_dir=None):
    """The part of ``clipped`` that is new material next to the profile."""
    if clipped is None or _is_null(clipped):
        raise RibBuildError(
            NO_REACH.format(name=name), feature=name, reason='no_reach')
    try:
        added = evaluator._cut(clipped, body)
    except FeatureBuildError as exc:
        raise RibBuildError(
            f"'{name}': rib cut from the existing body failed ({exc}).",
            feature=name,
        ) from exc
    if added is None or _is_null(added):
        raise RibBuildError(
            NO_REACH.format(name=name), feature=name, reason='no_reach')
    kept = [
        solid for solid in _solids_of(added)
        if _near_shape(solid, strip, _NEAR_STRIP_MM, name=name)
    ]
    if not kept:
        raise RibBuildError(
            NO_REACH.format(name=name), feature=name, reason='no_reach')
    result = kept[0]
    for extra in kept[1:]:
        result = evaluator._fuse(result, extra)
    return result


def _buried_root(evaluator, tool, body, thick_dir):
    """The ``common`` sliver of a 0.05 mm shift that entered the body."""
    if tool is None or body is None or thick_dir is None:
        return None
    ux, uy, uz = _unit(thick_dir)
    if (ux, uy, uz) == (0.0, 0.0, 0.0):
        return None
    best = None
    best_v = 0.0
    best_shifted = None
    for sign in (1.0, -1.0):
        try:
            shifted = _translate_shape(
                tool,
                ux * sign * _FUSE_TOUCH_FUZZY_MM,
                uy * sign * _FUSE_TOUCH_FUZZY_MM,
                uz * sign * _FUSE_TOUCH_FUZZY_MM,
            )
            root = evaluator._common(shifted, body)
        except FeatureBuildError:
            continue
        except Exception:
            continue
        if root is None or _is_null(root):
            continue
        try:
            vol = float(evaluator._solid_volume(root))
        except Exception:
            continue
        if vol > best_v:
            best, best_v, best_shifted = root, vol, shifted
    if best is None or best_v <= _ADDED_VOLUME_EPS_MM3:
        return None
    return best, best_shifted


def _overlap_into_walls(evaluator, tool, body, pts, name, thick_dir=None):
    """Bury a 0.05 mm root in the walls, with no thickness-axis component.

    Each inward axis is projected onto the plane perpendicular to
    ``thick_dir`` so open-space T stays exact. Only the
    ``common`` of the shift with the body is fused on — the free
    blade is not shifted. A far wall on the thickness axis is not
    reached.
    """
    result = _compact_solids(evaluator, tool)
    seen = []
    for direction in _inward_dirs_at_ends(body, pts, name=name):
        perp = _perp_to_thick(direction, thick_dir)
        if perp == (0.0, 0.0, 0.0):
            continue
        if any(_dot(perp, prev) > 0.9 for prev in seen):
            continue
        seen.append(perp)
        try:
            shifted = _translate_shape(
                result,
                perp[0] * _FUSE_TOUCH_FUZZY_MM,
                perp[1] * _FUSE_TOUCH_FUZZY_MM,
                perp[2] * _FUSE_TOUCH_FUZZY_MM,
            )
            root = evaluator._common(shifted, body)
        except FeatureBuildError:
            continue
        except Exception:
            continue
        if root is None or _is_null(root):
            continue
        try:
            if float(evaluator._solid_volume(root)) <= _ADDED_VOLUME_EPS_MM3:
                continue
            fused = evaluator._fuse(result, root)
        except FeatureBuildError:
            continue
        except Exception:
            continue
        if fused is None or _is_null(fused):
            continue
        result = _compact_solids(evaluator, fused)
    return result


def _perp_to_thick(direction, thick_dir):
    """``direction`` with the thickness-axis component removed."""
    if thick_dir is None:
        return _unit(direction)
    ux, uy, uz = _unit(thick_dir)
    if (ux, uy, uz) == (0.0, 0.0, 0.0):
        return _unit(direction)
    along = _dot(direction, (ux, uy, uz))
    return _unit((
        direction[0] - along * ux,
        direction[1] - along * uy,
        direction[2] - along * uz,
    ))


def _inward_dirs_at_ends(body, pts, *, name: str):
    """Unit directions from the profile ends that enter the body."""
    if len(pts) < 2:
        return ()
    axes = (
        (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0), (0.0, -1.0, 0.0),
        (0.0, 0.0, 1.0), (0.0, 0.0, -1.0),
    )
    probe = 0.5 * _FUSE_TOUCH_FUZZY_MM
    found = []
    for point in (pts[0], pts[-1]):
        for axis in axes:
            sample = (
                point[0] + axis[0] * probe,
                point[1] + axis[1] * probe,
                point[2] + axis[2] * probe,
            )
            if _point_is_in_solid(body, sample, name=name):
                found.append(axis)
                break
    return tuple(found)


def _point_is_in_solid(solid, point, *, name: str) -> bool:
    """True when ``point`` classifies ``IN`` the solid."""
    try:
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.TopAbs import TopAbs_IN
        from OCC.Core.gp import gp_Pnt
    except ImportError:
        return False
    try:
        clf = BRepClass3d_SolidClassifier(solid)
        clf.Perform(
            gp_Pnt(float(point[0]), float(point[1]), float(point[2])),
            1e-7,
        )
        return clf.State() == TopAbs_IN
    except Exception:
        return False


def _with_overlap_shift(evaluator, tool, body, thick_dir):
    """Fuse ``tool`` with the 0.05 mm shift that entered the body.

    The original and the shift overlap in the cavity, so that fuse
    is one solid. The extra 0.05 mm sits inside the body. Open-space
    T is unchanged. A far wall on the thickness axis is not reached.
    ``common`` of the shift alone only kisses the blade — do not
    fuse that sliver on its own.
    """
    found = _buried_root(evaluator, tool, body, thick_dir)
    if found is None:
        return tool
    _root, shifted = found
    try:
        fused = evaluator._fuse(tool, shifted)
    except FeatureBuildError:
        return tool
    if fused is None or _is_null(fused):
        return tool
    return fused


def _require_endpoints_on_body(name, pts, body) -> None:
    """Both profile ends must already sit on a face of the body."""
    if len(pts) < 2:
        raise RibBuildError(
            NO_REACH.format(name=name), feature=name, reason='no_reach')
    for point in (pts[0], pts[-1]):
        if _point_to_shape_mm(point, body, name=name) > _REACH_DIST_MM:
            raise RibBuildError(
            NO_REACH.format(name=name), feature=name, reason='no_reach')


def _reaches_body(added, body, *, name: str) -> bool:
    if added is None or body is None:
        return False
    if _distance_mm(added, body, name=name, step='tool-to-body') <= _REACH_DIST_MM:
        return True
    return False


def _fill_extent_mm(evaluator, body, name) -> float:
    corners = evaluator._bbox_corners_mm(body)
    if corners is None:
        raise RibBuildError(
            f"'{name}': rib could not read the body bounding box "
            f"to size the fill.",
            feature=name,
        )
    xmin, ymin, zmin, xmax, ymax, zmax = corners
    dx, dy, dz = xmax - xmin, ymax - ymin, zmax - zmin
    return (dx * dx + dy * dy + dz * dz) ** 0.5 * 2.0 + 10.0


def check_rib_fuse(evaluator, node, current_solid, new_solid):
    """Fuse the rib tool and refuse an invalid / empty / multi-solid result.

    Thickness stays the authored T. A one-side strip that only
    kisses the body is retried by extracting the solid, then
    GlueShift / GlueFull, then ``union`` at
    :data:`_FUSE_TOUCH_FUZZY_MM`. A face sew is kept only when it
    is one closed valid solid whose volume matches. A compound
    is never returned.
    """
    name = getattr(node, 'name', 'rib')
    join_fail = _join_failure_message(node, name)
    volume_before = evaluator._solid_volume(current_solid)
    body = _compact_solids(evaluator, current_solid)
    fused = evaluator._fuse(body, new_solid)
    if evaluator._imported_shape_solid_count(fused) != 1:
        fused = _fuse_touching_faces(
            evaluator, body, new_solid, name, fail=join_fail)
    if not evaluator._shape_is_valid(fused):
        raise RibBuildError(
            f"'{name}': rib fuse produced an invalid solid.",
            feature=name,
        )
    if evaluator._imported_shape_solid_count(fused) != 1:
        raise RibBuildError(join_fail, feature=name)
    volume_after = evaluator._solid_volume(fused)
    if volume_after - volume_before <= 1e-4:
        raise RibBuildError(
            f"'{name}': rib fuse added no volume "
            f"({volume_before:.6f} → {volume_after:.6f} mm3).",
            feature=name,
        )
    return fused


def _one_solid(evaluator, shape) -> bool:
    return (
        shape is not None
        and not _is_null(shape)
        and evaluator._imported_shape_solid_count(shape) == 1
    )


def _compact_solids(evaluator, shape):
    """The solid inside a Compound wrapper, or fused overlapping bodies."""
    solids = _solids_of(shape)
    if not solids:
        return shape
    if len(solids) == 1:
        return solids[0]
    result = solids[0]
    for extra in solids[1:]:
        result = evaluator._fuse(result, extra)
    return result


def _join_failure_message(node, name) -> str:
    """User-facing refuse when the fuse cannot make one solid."""
    params = getattr(node, 'params', None) or {}
    direction = str(params.get('direction') or 'parallel')
    if direction == 'normal':
        return ONE_SIDE_NORMAL_JOIN.format(name=name)
    return f"'{name}': rib fuse must produce a single solid."


def _fuse_touching_faces(evaluator, base, tool, name, fail=None):
    """Extract, glue, union at 0.05 mm. Never return a compound."""
    from kenforma.export._pattern_boolean import run_boolean_op

    fail = fail or f"'{name}': rib fuse must produce a single solid."
    body = _compact_solids(evaluator, base)
    blade = _compact_solids(evaluator, tool)
    expected = (
        evaluator._solid_volume(body) + evaluator._solid_volume(blade))
    for candidate in (
        _fuse_with_glue(body, blade, 'shift'),
        _fuse_with_glue(body, blade, 'full'),
    ):
        if _one_solid(evaluator, candidate):
            return candidate
    try:
        united = run_boolean_op(
            'union', body, blade, fuzzy=_FUSE_TOUCH_FUZZY_MM)
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise RibBuildError(fail, feature=name) from exc
    if _one_solid(evaluator, united):
        return united
    sewn = _verified_sew(evaluator, body, blade, expected)
    if sewn is not None:
        return sewn
    raise RibBuildError(fail, feature=name)


def _verified_sew(evaluator, body, blade, expected_volume):
    """Face sew only when it is one closed solid at the expected volume."""
    sewn = _sew_faces_to_solid((body, blade), _FUSE_TOUCH_FUZZY_MM)
    if not _one_solid(evaluator, sewn):
        return None
    if not evaluator._shape_is_valid(sewn):
        return None
    if not _shape_is_closed(sewn):
        return None
    volume = evaluator._solid_volume(sewn)
    if abs(float(volume) - float(expected_volume)) > _FUSE_VOLUME_TOL_MM3:
        return None
    return sewn


def _sew_faces_to_solid(shapes, tol_mm: float):
    """Sew every face (not the closed solids) and make one solid.

    Two closed solids that only kiss have no free edges, so adding
    the solids themselves does not merge them. Adding the faces
    lets coincident regions sew into one outer shell.
    """
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
        from OCC.Core.BRepLib import breplib
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
    except ImportError:
        return None
    live = [s for s in shapes if s is not None and not _is_null(s)]
    if not live:
        return None
    try:
        sew = BRepBuilderAPI_Sewing(float(tol_mm))
        manifold = getattr(sew, 'SetNonManifoldMode', None)
        if callable(manifold):
            manifold(False)
        for shape in live:
            walk = TopExp_Explorer(shape, TopAbs_FACE)
            while walk.More():
                sew.Add(walk.Current())
                walk.Next()
        sew.Perform()
        sewed = sew.SewedShape()
    except Exception:
        return None
    solid = _solid_from_sewn(sewed)
    if solid is None:
        return None
    try:
        breplib.OrientClosedSolid(solid)
    except Exception:
        pass
    return solid


def _solid_from_sewn(shape):
    """One solid from a sew result, or None."""
    if shape is None or _is_null(shape):
        return None
    solids = _solids_of(shape)
    if len(solids) == 1:
        return solids[0]
    if len(solids) > 1:
        return None
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return None
    shells = []
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    while walk.More():
        shell = topods.Shell(walk.Current())
        try:
            closed = BRep_Tool.IsClosed(shell)
        except Exception:
            closed = True
        if closed:
            shells.append(shell)
        walk.Next()
    if len(shells) != 1:
        return None
    try:
        maker = BRepBuilderAPI_MakeSolid(shells[0])
        if not maker.IsDone():
            return None
        return maker.Solid()
    except Exception:
        return None


def _shape_is_closed(shape) -> bool:
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
    except ImportError:
        return False
    if shape is None or _is_null(shape):
        return False
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    found = False
    while walk.More():
        found = True
        if not BRep_Tool.IsClosed(walk.Current()):
            return False
        walk.Next()
    return found


def _fuse_with_glue(base, tool, mode: str):
    """Glue union, or None when OCC refuses the wrap.

    ``mode`` is ``shift`` (``BOPAlgo_GlueShift``) or ``full``.
    Fuzzy stays on ``run_boolean_op`` (the one export site).
    The accumulator is passed as a solid, not a Compound wrapper.
    """
    try:
        from OCC.Core.BOPAlgo import BOPAlgo_GlueFull, BOPAlgo_GlueShift
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCC.Core.TopTools import TopTools_ListOfShape
    except ImportError:
        return None
    glue = BOPAlgo_GlueFull if mode == 'full' else BOPAlgo_GlueShift
    try:
        op = BRepAlgoAPI_Fuse()
        args = TopTools_ListOfShape()
        args.Append(base)
        tools = TopTools_ListOfShape()
        tools.Append(tool)
        op.SetArguments(args)
        op.SetTools(tools)
        setter = getattr(op, 'SetGlue', None)
        if not callable(setter):
            return None
        setter(glue)
        op.Build()
        if hasattr(op, 'HasErrors') and op.HasErrors():
            return None
        if not op.IsDone():
            return None
        shape = op.Shape()
    except Exception:
        return None
    if shape is None or _is_null(shape):
        return None
    return shape


def _toward_body(axis, pts, body, fill_flip: bool, *, name: str):
    """``(axis, ambiguous)`` pointing from the profile toward a hit face.

    Uses :func:`kenforma.part.rib.choose_fill_direction`. ``flip``
    (thickness side) is not an input.
    """
    origin = _centroid(pts)
    hit_pos = _ray_hit_mm(origin, axis, body, name=name)
    hit_neg = _ray_hit_mm(
        origin, (-axis[0], -axis[1], -axis[2]), body, name=name)
    return choose_fill_direction(
        axis, hit_pos, hit_neg,
        fill_flip=fill_flip, reach=_REACH_DIST_MM)


def _ray_hit_mm(origin, direction, body, *, name: str):
    """Distance along ``direction`` to the nearest intersection, or None."""
    from OCC.Core.BRepIntCurveSurface import BRepIntCurveSurface_Inter
    from OCC.Core.Precision import precision
    from OCC.Core.gp import gp_Dir, gp_Lin, gp_Pnt

    ux, uy, uz = _unit(direction)
    if (ux, uy, uz) == (0.0, 0.0, 0.0):
        raise RibBuildError(
            f"'{name}': rib extrema (ray hit) failed — fill "
            f"direction is degenerate.",
            feature=name,
        )
    try:
        line = gp_Lin(gp_Pnt(*origin), gp_Dir(ux, uy, uz))
        inter = BRepIntCurveSurface_Inter()
        inter.Init(body, line, precision.Confusion())
        best = None
        while inter.More():
            w = float(inter.W())
            if w >= _RAY_EPS_MM and (best is None or w < best):
                best = w
            inter.Next()
        return best
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise RibBuildError(
            f"'{name}': rib extrema (ray hit) failed "
            f"({type(exc).__name__}: {exc}).",
            feature=name,
        ) from exc


def _wire_points_and_tangent_mm(wire):
    """Sample the OCC wire (true arcs keep a midpoint) and its tangent."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepTools import BRepTools_WireExplorer
    from OCC.Core.GeomAbs import GeomAbs_Line

    pts = []
    tx = ty = tz = 0.0
    exp = BRepTools_WireExplorer(wire)
    first = True
    while exp.More():
        edge = exp.Current()
        curve = BRepAdaptor_Curve(edge)
        u0 = curve.FirstParameter()
        u1 = curve.LastParameter()
        p0 = curve.Value(u0)
        p1 = curve.Value(u1)
        if first:
            pts.append((p0.X(), p0.Y(), p0.Z()))
            d0 = curve.DN(u0, 1)
            tx, ty, tz = float(d0.X()), float(d0.Y()), float(d0.Z())
            first = False
        if curve.GetType() != GeomAbs_Line:
            mid = curve.Value(0.5 * (u0 + u1))
            pts.append((mid.X(), mid.Y(), mid.Z()))
        pts.append((p1.X(), p1.Y(), p1.Z()))
        exp.Next()
    if _length((tx, ty, tz)) <= 1e-15:
        return pts, _average_tangent(pts)
    return pts, _unit((tx, ty, tz))


def _solids_of(shape):
    if shape is None:
        return []
    try:
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return []
    try:
        if shape.IsNull():
            return []
    except Exception:
        return []
    try:
        if shape.ShapeType() == TopAbs_SOLID:
            return [shape]
    except Exception:
        return []
    found = []
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        found.append(topods.Solid(walk.Current()))
        walk.Next()
    return found


def _near_shape(a, b, tol_mm: float, *, name: str) -> bool:
    return _distance_mm(a, b, name=name, step='near-strip') <= tol_mm


def _point_to_shape_mm(point, shape, *, name: str) -> float:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.gp import gp_Pnt

    try:
        vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
    except Exception as exc:
        raise RibBuildError(
            f"'{name}': rib extrema (point-to-body) failed "
            f"({type(exc).__name__}: {exc}).",
            feature=name,
        ) from exc
    return _distance_mm(vertex, shape, name=name, step='point-to-body')


def _distance_mm(a, b, *, name: str, step: str) -> float:
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    try:
        dist = BRepExtrema_DistShapeShape(a, b)
        if not dist.IsDone():
            raise RibBuildError(
                f"'{name}': rib extrema ({step}) did not finish.",
                feature=name,
            )
        return float(dist.Value())
    except FeatureBuildError:
        raise
    except Exception as exc:
        raise RibBuildError(
            f"'{name}': rib extrema ({step}) failed "
            f"({type(exc).__name__}: {exc}).",
            feature=name,
        ) from exc


def _is_null(shape) -> bool:
    if shape is None:
        return True
    try:
        return bool(shape.IsNull())
    except Exception:
        return True


def _average_tangent(pts):
    tx = ty = tz = 0.0
    for a, b in zip(pts, pts[1:]):
        tx += b[0] - a[0]
        ty += b[1] - a[1]
        tz += b[2] - a[2]
    return _unit((tx, ty, tz))


def _centroid(pts):
    n = float(len(pts))
    return (
        sum(p[0] for p in pts) / n,
        sum(p[1] for p in pts) / n,
        sum(p[2] for p in pts) / n,
    )


def _dot(a, b):
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _length(v):
    x, y, z = (float(c) for c in v)
    return (x * x + y * y + z * z) ** 0.5


def _unit(v):
    x, y, z = (float(c) for c in v)
    mag = (x * x + y * y + z * z) ** 0.5
    if mag <= 1e-15:
        return (0.0, 0.0, 0.0)
    return (x / mag, y / mag, z / mag)


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def eval_rib(evaluator, node, params, current_solid):
    """FeatureSpec ``occ_eval`` entry point for ``kind='rib'``."""
    new_solid = build_rib_tool(evaluator, node, params, current_solid)
    evaluator._cache_seed_shape(node.name, new_solid, additive=True, node=node)
    return check_rib_fuse(evaluator, node, current_solid, new_solid)
