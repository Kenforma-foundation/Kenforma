"""
Whether a feature reaches the seam a fillet or chamfer rounds.

The viewport applies a rounding to the host's own primitive and unions
everything else on afterwards, so it rounds first and cuts second where
the kernel cuts first and rounds second. Those two disagree exactly
where the other feature meets the seam, and nowhere else.
``kenforma.ui.gl.compiler`` refuses a rounding when something standing
between the host and the rounding meets that seam.
``kenforma.build_order`` warns when something written after the rounding
meets it — Andrew's "fillets are last", narrowed to the same seam.

One extent and one clearance test, so the two cannot drift. A feature
whose extent cannot be established counts as reaching: being wrong in
that direction costs a refusal or a warning, and being wrong the other
way ships a viewport that disagrees with the solid.

The clearance test reads the cap as world z and the footprint as
world x/y. It is applied only to an XY-plane sketch extruded along
+Z or -Z. On any other host a later feature counts as reaching,
except an extrude or cut whose sketch is parallel to the host's and
whose profile lies strictly inside the host profile by more than
the rounding radius: a through-hole in the middle of the plate
cannot meet either cap rim. The cap in the host's own frame is a
follow-up.
"""

from __future__ import annotations

import math
from typing import Optional


def resolve_sketch(ref, sketch_map):
    """A sketch object from a feature-name ref or the object itself."""
    if ref is None:
        return None
    if isinstance(ref, str):
        if not sketch_map:
            return None
        return sketch_map.get(ref)
    return ref


def sketch_map_of(part) -> dict:
    """Sketch-feature name → sketch object, the compiler's own map."""
    found = {}
    for feature in part.features:
        params = feature.params or {}
        if feature.kind == 'sketch' and 'sketch' in params:
            found[feature.name] = params['sketch']
    return found


def _profile_bounds(sketch):
    """Axis-aligned bounds of a sketch's profile, in sketch coordinates."""
    xs, ys = [], []
    for circ in getattr(sketch, '_circles', {}).values():
        xs += [circ.center.x - circ.radius, circ.center.x + circ.radius]
        ys += [circ.center.y - circ.radius, circ.center.y + circ.radius]
    for pl in getattr(sketch, '_polylines', {}).values():
        a, b, c, d = pl.bounding_box_si()
        xs += [a, c]
        ys += [b, d]
    for pt in getattr(sketch, '_points', {}).values():
        if pt.name != 'origin':
            xs.append(float(pt.x))
            ys.append(float(pt.y))
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _sketch_placement(part, sketch):
    """``(plane_obj, plane_offset)`` of the feature that owns ``sketch``."""
    for feature in part.features:
        if feature.kind != 'sketch':
            continue
        params = feature.params or {}
        if params.get('sketch') is sketch:
            return params.get('plane_obj'), float(params.get('plane_offset', 0.0))
    return None, 0.0


def _world_box(frame, bounds, depth, direction, symmetric, params=None):
    """World AABB of a sketch-aligned rectangle extruded along its normal."""
    from kenforma.geometry._propagation import (
        _extrude_signed_ends_si, two_sided_depths_si,
    )

    xmin, ymin, xmax, ymax = bounds
    axis = frame.normal
    if two_sided_depths_si(params) is not None:
        t0, t1 = _extrude_signed_ends_si(params, depth)
    elif symmetric:
        t0, t1 = -depth / 2.0, depth / 2.0
    else:
        if str(direction).startswith('-'):
            axis = tuple(-component for component in axis)
        t0, t1 = 0.0, depth
    xs, ys, zs = [], [], []
    for x in (xmin, xmax):
        for y in (ymin, ymax):
            for t in (t0, t1):
                xs.append(frame.origin[0] + x * frame.ax_x[0]
                          + y * frame.ax_y[0] + t * axis[0])
                ys.append(frame.origin[1] + x * frame.ax_x[1]
                          + y * frame.ax_y[1] + t * axis[1])
                zs.append(frame.origin[2] + x * frame.ax_x[2]
                          + y * frame.ax_y[2] + t * axis[2])
    return (min(xs), min(ys), max(xs), max(ys), min(zs), max(zs))


def _direction_vector(direction) -> tuple[float, float, float]:
    """World unit vector of a ``'+Y'`` / ``'-Z'`` direction string."""
    text = str(direction or '+Z')
    sign = -1.0 if text.startswith('-') else 1.0
    letter = text[-1:].upper()
    base = {'X': (1.0, 0.0, 0.0), 'Y': (0.0, 1.0, 0.0),
            'Z': (0.0, 0.0, 1.0)}.get(letter, (0.0, 0.0, 1.0))
    return (sign * base[0], sign * base[1], sign * base[2])


def _tagged_prism_direction(normal, direction) -> str:
    """``'+Z'`` or ``'-Z'`` for :func:`_world_box` from the dot rule.

    ``_prism_sign`` takes ``+normal`` when the direction's dot with
    the normal is ``> 0.5``, ``−normal`` when it is ``< −0.5``, and
    ``+normal`` otherwise. A leading ``-`` is not that sign.
    ``_world_box`` flips when the string starts with ``-``, so
    ``'+Z'`` keeps ``+normal`` and ``'-Z'`` selects ``−normal``.
    """
    axis = _direction_vector(direction)
    dot = sum(a * b for a, b in zip(axis, normal))
    if dot < -0.5:
        return '-Z'
    return '+Z'


def _revolve_extent(part, feature, sketch_map):
    """World AABB of a full revolution, or None when it cannot be bounded.

    A partial turn is left unbounded: the sweep of an arc is easy to
    under-estimate, and an under-estimate is the failure this helper
    refuses to risk. A full turn's bound is the union of the orbits of
    the profile's bounding-box corners, which contains the solid.
    """
    params = feature.params or {}
    angle = params.get('angle_deg')
    if angle is None or abs(float(angle)) < 359.0:
        return None
    sketch = resolve_sketch(params.get('sketch'), sketch_map)
    if sketch is None:
        return None
    bounds = _profile_bounds(sketch)
    if bounds is None:
        return None
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    plane_obj, _ = _sketch_placement(part, sketch)
    frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
    if frame is None:
        return None
    axis_dir = params.get('axis_dir') or (0.0, 0.0, 1.0)
    axis_point = params.get('axis_point') or (0.0, 0.0, 0.0)
    ax, ay, az = (float(axis_dir[0]), float(axis_dir[1]), float(axis_dir[2]))
    norm = math.sqrt(ax * ax + ay * ay + az * az)
    if norm < 1e-12:
        return None
    ax, ay, az = ax / norm, ay / norm, az / norm
    px, py, pz = (float(axis_point[0]), float(axis_point[1]),
                  float(axis_point[2]))
    xmin, ymin, xmax, ymax = bounds
    xs, ys, zs = [], [], []
    for sx in (xmin, xmax):
        for sy in (ymin, ymax):
            wx = (frame.origin[0] + sx * frame.ax_x[0] + sy * frame.ax_y[0])
            wy = (frame.origin[1] + sx * frame.ax_x[1] + sy * frame.ax_y[1])
            wz = (frame.origin[2] + sx * frame.ax_x[2] + sy * frame.ax_y[2])
            vx, vy, vz = wx - px, wy - py, wz - pz
            axial = vx * ax + vy * ay + vz * az
            rx, ry, rz = vx - axial * ax, vy - axial * ay, vz - axial * az
            radius = math.sqrt(rx * rx + ry * ry + rz * rz)
            cx = px + axial * ax
            cy = py + axial * ay
            cz = pz + axial * az
            ex = radius * math.sqrt(max(0.0, 1.0 - ax * ax))
            ey = radius * math.sqrt(max(0.0, 1.0 - ay * ay))
            ez = radius * math.sqrt(max(0.0, 1.0 - az * az))
            xs += [cx - ex, cx + ex]
            ys += [cy - ey, cy + ey]
            zs += [cz - ez, cz + ez]
    return (min(xs), min(ys), max(xs), max(ys), min(zs), max(zs))


def feature_extent(part, feature, sketch_map):
    """``(xmin, ymin, xmax, ymax, zmin, zmax)`` in the part frame, or None.

    Extrudes and cut-extrudes on XY keep the historical reading: sketch
    x and y are world x and y, and the plane offset is z. Every other
    placed plane is lifted through its sketch frame, so an XZ or YZ
    wedge is measured where it actually sits. A full revolution is the
    orbit of its profile. Anything else — a sweep, a partial revolve,
    a mirror — answers None, and the caller treats that as reaching.
    """
    if feature.kind == 'pattern_linear':
        params = feature.params or {}
        from kenforma.part.feature_names import resolve_feature
        base = resolve_feature(part, params.get('feature'), owner=feature)
        if base is None:
            return None
        box = feature_extent(part, base, sketch_map)
        if box is None:
            return None
        x0, y0, x1, y1, z0, z1 = box
        for axis_key, spacing_key, count_key in (
                ('direction', 'spacing_si', 'count'),
                ('direction_2', 'spacing_2_si', 'count_2')):
            axis = params.get(axis_key)
            count = params.get(count_key)
            spacing = params.get(spacing_key)
            if not axis or not count or spacing is None:
                continue
            reach = float(spacing) * (int(count) - 1)
            sign = -1.0 if str(axis).startswith('-') else 1.0
            along = str(axis)[-1].upper()
            lo, hi = min(0.0, sign * reach), max(0.0, sign * reach)
            if along == 'X':
                x0, x1 = x0 + lo, x1 + hi
            elif along == 'Y':
                y0, y1 = y0 + lo, y1 + hi
            elif along == 'Z':
                z0, z1 = z0 + lo, z1 + hi
            else:
                return None
        return (x0, y0, x1, y1, z0, z1)

    if feature.kind == 'revolve':
        return _revolve_extent(part, feature, sketch_map)

    if feature.kind not in ('extrude', 'cut_extrude'):
        return None

    sketch = resolve_sketch((feature.params or {}).get('sketch'), sketch_map)
    if sketch is None:
        return None
    bounds = _profile_bounds(sketch)
    if bounds is None:
        return None

    from kenforma.geometry.sketch_frame import (
        sketch_plane_frame, sketch_plane_name,
    )

    plane_obj, plane_z = _sketch_placement(part, sketch)
    params = feature.params or {}
    depth = float(params.get('depth_si') or 0.0)
    direction = params.get('direction', '+Z')
    symmetric = bool(params.get('symmetric'))
    # Tagged planes carry a dummy XY enum. The frame box is the
    # extent; the axis sign follows the dot rule inside _world_box.
    if getattr(plane_obj, 'placement', None):
        frame = sketch_plane_frame(plane_obj)
        if frame is None:
            return None
        return _world_box(
            frame, bounds, depth,
            _tagged_prism_direction(frame.normal, direction),
            symmetric, params)
    plane_name = sketch_plane_name(plane_obj) if plane_obj is not None else 'XY'
    if plane_name not in (None, 'XY'):
        frame = sketch_plane_frame(plane_obj)
        if frame is None:
            return None
        return _world_box(frame, bounds, depth, direction, symmetric, params)

    # XY, and a sketch whose plane this cannot name: the historical box.
    # Keeping it bit-for-bit is what the viewport's existing seam tests
    # are pinned against. Two-sided is [−d2, +d1] along the signed
    # sketch normal, not [0, d1+d2].
    from kenforma.geometry._propagation import (
        _extrude_signed_ends_si, two_sided_depths_si,
    )
    if two_sided_depths_si(params) is not None:
        w0, w1 = _extrude_signed_ends_si(params, depth)
        plane_z, far = plane_z + w0, plane_z + w1
    else:
        sign = -1.0 if str(direction).startswith('-') else 1.0
        far = plane_z + sign * depth
        if symmetric:
            plane_z, far = plane_z - depth / 2.0, plane_z + depth / 2.0
    xmin, ymin, xmax, ymax = bounds
    return (float(xmin), float(ymin), float(xmax), float(ymax),
            float(min(plane_z, far)), float(max(plane_z, far)))


def _xy_cap_host(part, host, sketch_map) -> bool:
    """Whether the world-z cap test may clear features on ``host``.

    That test takes the cap as world zmax/zmin and the footprint as
    world x/y. An XY-plane sketch extruded along +Z or -Z is that
    host. An XZ or YZ sketch is not, even when its direction string
    still says ``+Z``: the plate runs along the plane normal, and
    world z is a lateral face. Any other axis is not, either. Those
    hosts are not cleared.
    """
    direction = str((host.params or {}).get('direction') or '+Z')
    if direction[-1:].upper() != 'Z':
        return False
    sketch = resolve_sketch((host.params or {}).get('sketch'), sketch_map)
    if sketch is None:
        return False
    plane_obj, _offset = _sketch_placement(part, sketch)
    if plane_obj is None:
        return True
    if getattr(plane_obj, 'placement', None):
        return False
    from kenforma.geometry.sketch_frame import sketch_plane_name
    return sketch_plane_name(plane_obj) in (None, 'XY')


_NON_XY_WHY = ('is not shown clear of the seam; the cap test only '
               'covers an XY extrude along +Z or -Z')

_FRAME_TOL = 1e-9


def _sketch_of(part, feature, sketch_map):
    """``(frame, sketch)`` for an extrude or cut, or ``(None, None)``."""
    sketch = resolve_sketch((feature.params or {}).get('sketch'), sketch_map)
    if sketch is None:
        return None, None
    plane_obj, _offset = _sketch_placement(part, sketch)
    if plane_obj is None:
        return None, sketch
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    return sketch_plane_frame(plane_obj), sketch


def _frames_parallel(host_frame, other_frame, tol=_FRAME_TOL) -> bool:
    """Same sketch axes, origins apart only along the normal.

    Offset copies of one plane pass. A tilted plane, or one spun in
    its own plane, does not.
    """
    if host_frame is None or other_frame is None:
        return False

    def near(a, b):
        return all(abs(x - y) <= tol for x, y in zip(a, b))

    if not (near(host_frame.ax_x, other_frame.ax_x)
            and near(host_frame.ax_y, other_frame.ax_y)):
        return False
    delta = tuple(other_frame.origin[i] - host_frame.origin[i]
                  for i in range(3))
    along_x = sum(d * a for d, a in zip(delta, host_frame.ax_x))
    along_y = sum(d * a for d, a in zip(delta, host_frame.ax_y))
    return abs(along_x) <= tol and abs(along_y) <= tol


def _profile_strictly_inside(host_bounds, other_bounds, radius) -> bool:
    """``other_bounds`` inset from ``host_bounds`` by more than ``radius``."""
    if host_bounds is None or other_bounds is None:
        return False
    hx0, hy0, hx1, hy1 = host_bounds
    ox0, oy0, ox1, oy1 = other_bounds
    gap = abs(float(radius))
    return (ox0 > hx0 + gap and oy0 > hy0 + gap
            and ox1 < hx1 - gap and oy1 < hy1 - gap)


def _same_plane_inset_clears(part, host, other, radius, sketch_map) -> bool:
    """Main's footprint clause, without its world-z clause.

    An extrude or cut on a plane parallel to the host, whose profile
    lies strictly inside the host profile by more than the rounding
    radius, cannot meet either cap rim. A pattern is not this case.
    """
    if other.kind not in ('extrude', 'cut_extrude'):
        return False
    host_frame, host_sketch = _sketch_of(part, host, sketch_map)
    other_frame, other_sketch = _sketch_of(part, other, sketch_map)
    if host_sketch is None or other_sketch is None:
        return False
    if not _frames_parallel(host_frame, other_frame):
        return False
    return _profile_strictly_inside(
        _profile_bounds(host_sketch), _profile_bounds(other_sketch), radius,
    )


def cap_z(host_box, suffix) -> float:
    """World z of the cap face named ``top`` or ``bottom``."""
    return host_box[5] if suffix == 'top' else host_box[4]


def clears_cap_seam(host_box, other_box, cap_z_value, radius) -> bool:
    """True when ``other_box`` is shown not to meet the cap's seam.

    Clear in z: it never touches the plane the seam is on. Clear in xy:
    entirely inside the host footprint by more than the rounding's own
    radius (a hole through the middle of a plate), or entirely outside
    that footprint by more than the radius (a boss that does not touch
    the part). Anything else meets the seam, including a box this could
    not build — the caller passes None and gets False here only when a
    box was actually supplied.
    """
    if other_box is None:
        return False
    radius = abs(float(radius))
    ox0, oy0, ox1, oy1, oz0, oz1 = other_box
    hx0, hy0, hx1, hy1 = host_box[0], host_box[1], host_box[2], host_box[3]
    if oz1 < cap_z_value - radius or oz0 > cap_z_value + radius:
        return True
    if (ox0 > hx0 + radius and oy0 > hy0 + radius
            and ox1 < hx1 - radius and oy1 < hy1 - radius):
        return True
    if (ox1 < hx0 - radius or ox0 > hx1 + radius
            or oy1 < hy0 - radius or oy0 > hy1 + radius):
        return True
    return False


def _reach_why(radius) -> str:
    return (f'reaches within {abs(float(radius)) * 1e3:.3g} mm of the '
            f'seam it rounds')


def seam_offenders(part, node, host, features, suffix, size_si, sketch_map):
    """Each feature in ``features`` that reaches ``host``'s cap seam.

    Returns ``[(feature, why), ...]`` in list order. An empty list means
    nothing here meets the seam. The host itself being unbounded is
    reported as one offender — the host — because nothing can then be
    shown to clear a seam that has no box.

    Shells are not a box question. A closed shell hollows before the
    round; a shell that opens the rounded face removes it; a shell that
    opens some other face does not meet this seam.

    The box test clears an XY extrude along ±Z. Any other host
    counts a later feature as reaching, unless that feature is an
    extrude or cut on a parallel sketch whose profile sits strictly
    inside the host profile by more than the rounding radius.
    """
    from kenforma.geometry.rounding_select import (
        rounding_face_id, shell_opening_ids,
    )

    host_box = feature_extent(part, host, sketch_map)
    if host_box is None:
        return [(host, 'cannot be bounded, so nothing can be '
                       'shown to clear its seam')]
    # World z is the cap only for an XY ±Z extrude. Anywhere else
    # those numbers land on a lateral face. A same-plane profile that
    # sits inside the host by more than the radius still cannot meet
    # either rim; everything else counts as reaching. The cap in the
    # host frame is a follow-up, not this pass.
    xy_cap = _xy_cap_host(part, host, sketch_map)
    z = cap_z(host_box, suffix)
    radius = abs(float(size_si or 0.0))
    end = (node.params or {}).get('radius_end_si')
    if end is not None:
        radius = max(radius, abs(float(end)))
    for station in (node.params or {}).get('radii') or ():
        if isinstance(station, (list, tuple)) and len(station) >= 2:
            radius = max(radius, abs(float(station[1])))
    found = []
    for other in features:
        if other.kind in ('fillet', 'fillet_variable', 'chamfer'):
            # A rounding of some other extrude. It modifies that
            # extrude's own primitive, not this host's face.
            continue
        if other.kind == 'shell':
            opened = shell_opening_ids(other.params or {})
            if not opened:
                found.append((other, 'is a closed shell that hollows '
                              'the host before the rounding, so the '
                              'viewport would round first and hollow '
                              'second'))
                continue
            rounded = rounding_face_id(node.params or {}) or ''
            if rounded in opened:
                found.append((other, 'opens the face this rounding '
                              'is supposed to round'))
            continue
        if not xy_cap:
            if _same_plane_inset_clears(
                    part, host, other, radius, sketch_map):
                continue
            box = feature_extent(part, other, sketch_map)
            if box is None:
                found.append((other, f'is a {other.kind} the viewport '
                              f'cannot bound, so it cannot be shown '
                              f'to clear the seam'))
            else:
                found.append((other, _NON_XY_WHY))
            continue
        box = feature_extent(part, other, sketch_map)
        if box is None:
            found.append((other, f'is a {other.kind} the viewport '
                          f'cannot bound, so it cannot be shown '
                          f'to clear the seam'))
            continue
        if clears_cap_seam(host_box, box, z, radius):
            continue
        found.append((other, _reach_why(radius)))
    return found


def first_seam_blocker(part, node, host, features, suffix, size_si,
                       sketch_map) -> Optional[tuple]:
    """``(name, why)`` of the first feature that reaches the seam, or None.

    The viewport raises on the first one. The build-order checker names
    the same feature.
    """
    found = seam_offenders(
        part, node, host, features, suffix, size_si, sketch_map)
    if not found:
        return None
    feature, why = found[0]
    return (feature.name, why)
