"""Pinned proxy rows for TJ-T7.

The turbine proxy is the identity benchmark. Its numbers are whatever
this file builds, not a prose paraphrase. NGV and compressor builders
are cost proxies for the other lofted rows. None of them is T1's
blade builder. The under-5 s gate is re-pinned on that builder when
T1 phase 2 lands.

Pinned choices Kernel could not recover from the phase-1 prose
-------------------------------------------------------------------
* Camber law: metal angle ``phi`` is linear in chord fraction ``xc``,
  not in arc length. ``xc = 0`` at the leading edge, ``xc = 1`` at
  the trailing edge.
* Before the centroid shift, the leading edge is at axial sketch
  coordinate 0 and the trailing edge is at ``+chord``.
* NACA 4-digit half-thickness uses trailing coefficient ``-0.1015``.
* Thickness is applied along the camber normal
  ``(-cos phi, sin phi)`` in ``(tangential, axial)``, positive on the
  ``theta <= pi`` side. It is not a chord-normal offset.
* A YZ ``offset_plane`` maps sketch ``(u, v)`` to world
  ``(radius, u, v)`` millimetres: sketch-u is tangential (world Y),
  sketch-v is axial (world Z). That is
  ``kenforma.export.step.FeatureEvaluator._project_to_3d``.
* Sections are then translated so the polygon centroid is the sketch
  origin (radial stacking). Compressor strips are not shifted.
"""

from __future__ import annotations

import math

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

# ── Turbine proxy ────────────────────────────────────────────────────────────

N_VERTS = 27
N_BLADES = 28
AXIAL_CHORD_MM = 6.802
DISK_AXIAL_MARGIN_MM = 0.5
DISK_Z0_MM = -0.5 * AXIAL_CHORD_MM - DISK_AXIAL_MARGIN_MM  # -3.901
DISK_Z1_MM = 0.5 * AXIAL_CHORD_MM + DISK_AXIAL_MARGIN_MM   # 3.901
R_HUB_MM = 22.80
R_TIP_MM = 33.00
BURY_MM = 1.00
OVERSHOOT_MM = 1.00
TC_HUB = 0.20
TC_TIP = 0.08
NACA_A0 = 0.2969
NACA_A1 = -0.1260
NACA_A2 = -0.3516
NACA_A3 = 0.2843
NACA_A4 = -0.1015
TIP_TRIM_RADIAL_MARGIN_MM = OVERSHOOT_MM + 6.0  # tool outer radius 40 mm
TIP_TRIM_AXIAL_MARGIN_MM = 4.0
# (radius mm, beta_in deg, beta_out deg). Extrapolated outside the ends.
TURBINE_ANGLE_STATIONS = (
    (22.80, 34.8, 54.4),
    (27.90, 0.0, 59.7),
    (33.00, -30.0, 63.7),
)

# ── NGV proxy: 37 vanes, three sections, two shrouds ─────────────────────────

N_NGV = 37
NGV_CHORD_MM = 5.222
NGV_TC = 0.15
NGV_HUB_MM = 23.982
NGV_TIP_MM = 31.816
NGV_MEAN_MM = 27.899
NGV_ANGLE_STATIONS = (
    (NGV_HUB_MM, 0.0, 63.3),
    (NGV_MEAN_MM, 0.0, 59.7),
    (NGV_TIP_MM, 0.0, 56.3),
)
NGV_SHROUD_HALF_AXIAL_MM = 0.5 * NGV_CHORD_MM + 0.5
NGV_INNER_BORE_MM = NGV_HUB_MM - 2.0
NGV_OUTER_RIM_MM = NGV_TIP_MM + 2.2

# ── Compressor proxy: 12 blades, six constant-z sections ─────────────────────

N_COMPRESSOR = 12
N_COMPRESSOR_SECTIONS = 6
COMPRESSOR_AXIAL_MM = 20.86
COMPRESSOR_HUB_EYE_MM = 7.30
COMPRESSOR_SHROUD_EYE_MM = 20.86
COMPRESSOR_TIP_MM = 33.00
COMPRESSOR_THICKNESS_MM = 0.748
COMPRESSOR_EXIT_THETA_DEG = 30.0


def _lerp_stations(r_mm, stations, column):
    """Piecewise-linear in radius, extrapolated past the ends."""
    if r_mm <= stations[0][0]:
        r0, a0 = stations[0][0], stations[0][column]
        r1, a1 = stations[1][0], stations[1][column]
    elif r_mm >= stations[-1][0]:
        r0, a0 = stations[-2][0], stations[-2][column]
        r1, a1 = stations[-1][0], stations[-1][column]
    else:
        r0 = a0 = r1 = a1 = None
        for i in range(len(stations) - 1):
            if stations[i][0] <= r_mm <= stations[i + 1][0]:
                r0, a0 = stations[i][0], stations[i][column]
                r1, a1 = stations[i + 1][0], stations[i + 1][column]
                break
    span = r1 - r0
    t = 0.0 if span == 0.0 else (r_mm - r0) / span
    return a0 + (a1 - a0) * t


def _naca_half_thickness(xc, tc, chord_mm):
    x = min(1.0, max(0.0, xc))
    return (5.0 * tc * chord_mm) * (
        NACA_A0 * math.sqrt(x)
        + NACA_A1 * x
        + NACA_A2 * x * x
        + NACA_A3 * x * x * x
        + NACA_A4 * x * x * x * x
    )


def _camber_point(phi, beta_in, beta_out, chord_mm):
    """Circular arc. ``phi`` is linear in chord fraction, radians.

    Returns ``(tangential, axial)`` millimetres relative to the
    leading edge. Axial is 0 at the leading edge and ``chord_mm`` at
    the trailing edge.
    """
    s_in = math.sin(beta_in)
    s_out = math.sin(beta_out)
    denom = s_out - s_in
    if abs(denom) < 1e-9:
        z = (phi - beta_in) / max(beta_out - beta_in, 1e-9) * chord_mm
        return z * math.tan(beta_in), z
    rho = chord_mm / denom
    tangential = rho * (math.cos(beta_in) - math.cos(phi))
    axial = rho * (math.sin(phi) - math.sin(beta_in))
    return tangential, axial


def airfoil_points(r_mm, stations, tc, chord_mm):
    """``N_VERTS`` points, trailing edge first, then centroid-shifted.

    Vertex ``k`` uses ``theta = 2 pi k / N_VERTS``. Chord fraction is
    ``xc = 0.5 * (1 + cos theta)``, so ``k = 0`` is the trailing edge
    and the leading edge is the vertex nearest ``theta = pi``.
    """
    beta_in = math.radians(_lerp_stations(r_mm, stations, 1))
    beta_out = math.radians(_lerp_stations(r_mm, stations, 2))
    raw = []
    for k in range(N_VERTS):
        theta = 2.0 * math.pi * k / N_VERTS
        xc = 0.5 * (1.0 + math.cos(theta))
        phi = beta_in + (beta_out - beta_in) * (1.0 - xc)
        tangential, axial = _camber_point(phi, beta_in, beta_out, chord_mm)
        yt = _naca_half_thickness(xc, tc, chord_mm)
        normal_u = -math.cos(phi)
        normal_v = math.sin(phi)
        sign = 1.0 if theta <= math.pi else -1.0
        raw.append((
            tangential + sign * yt * normal_u,
            axial + sign * yt * normal_v,
        ))
    area2 = 0.0
    cu = 0.0
    cv = 0.0
    for i, (u, v) in enumerate(raw):
        u2, v2 = raw[(i + 1) % N_VERTS]
        cross = u * v2 - u2 * v
        area2 += cross
        cu += (u + u2) * cross
        cv += (v + v2) * cross
    if abs(area2) < 1e-12:
        raise RuntimeError(f'section at r={r_mm} has no area')
    cu /= 3.0 * area2
    cv /= 3.0 * area2
    return [(u - cu, v - cv) for u, v in raw]


def turbine_section_radii():
    """Hub minus bury, mean, tip plus overshoot."""
    return (
        R_HUB_MM - BURY_MM,
        0.5 * (R_HUB_MM + R_TIP_MM),
        R_TIP_MM + OVERSHOOT_MM,
    )


def turbine_tc(r_mm):
    r0 = R_HUB_MM - BURY_MM
    r1 = R_TIP_MM + OVERSHOOT_MM
    t = (r_mm - r0) / (r1 - r0)
    return TC_HUB + (TC_TIP - TC_HUB) * t


def _part(name):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.steel(),
    )


def _polyline(sk, points_mm, entity_name):
    sk.polyline([(u * mm, v * mm) for u, v in points_mm], name=entity_name)
    return sk


def _closed_rect(sk, u0, v0, u1, v1, entity_name):
    return _polyline(sk, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], entity_name)


def turbine_proxy_part() -> Part:
    """28-blade, 3-section lofted turbine proxy. Not T1's turbine."""
    part = _part('lofted_turbine_proxy')

    @part.sketch(part.XZ_plane, name='disk_profile')
    def disk_profile(sk):
        return _closed_rect(
            sk, 0.0, DISK_Z0_MM, R_HUB_MM, DISK_Z1_MM, 'disk')

    part.revolve(disk_profile, name='Disk')

    sketches = []
    for index, radius in enumerate(turbine_section_radii()):
        plane = part.offset_plane(
            part.YZ_plane, offset=radius * mm, name=f'station_{index}')
        pts = airfoil_points(
            radius, TURBINE_ANGLE_STATIONS, turbine_tc(radius), AXIAL_CHORD_MM)

        def _draw(sk, pts=pts):
            return _polyline(sk, pts, 'section')

        sketches.append(part.sketch(plane, name=f'section_{index}')(_draw))

    blade = part.loft(*sketches, name='Blade')
    part.pattern_circular(
        blade, axis=part.axis.Z, count=N_BLADES, name='Blades')

    trim_r1 = R_TIP_MM + TIP_TRIM_RADIAL_MARGIN_MM
    trim_z0 = DISK_Z0_MM - TIP_TRIM_AXIAL_MARGIN_MM
    trim_z1 = DISK_Z1_MM + TIP_TRIM_AXIAL_MARGIN_MM

    @part.sketch(part.XZ_plane, name='tip_trim_profile')
    def tip_trim(sk):
        return _closed_rect(
            sk, R_TIP_MM, trim_z0, trim_r1, trim_z1, 'trim')

    part.cut_revolve(tip_trim, name='TipTrim')
    return part


def feature_rows(part):
    """``(name, kind, hollow or None)`` in feature-tree order."""
    rows = []
    for feature in part._features:
        params = feature.params or {}
        hollow = params.get('hollow') if feature.kind == 'revolve' else None
        rows.append((feature.name, feature.kind, hollow))
    return rows


def ngv_section_radii():
    return (
        NGV_HUB_MM - BURY_MM,
        NGV_MEAN_MM,
        NGV_TIP_MM + OVERSHOOT_MM,
    )


def ngv_proxy_part() -> Part:
    """37-vane proxy fused into an inner shroud and an outer shroud.

    Three 27-vertex sections, constant t/c 0.15. Not T1's NGV.
    """
    part = _part('lofted_ngv_proxy')
    z0 = -NGV_SHROUD_HALF_AXIAL_MM
    z1 = NGV_SHROUD_HALF_AXIAL_MM

    @part.sketch(part.XZ_plane, name='inner_shroud_profile')
    def inner_shroud(sk):
        return _closed_rect(
            sk, NGV_INNER_BORE_MM, z0, NGV_HUB_MM, z1, 'inner')

    @part.sketch(part.XZ_plane, name='outer_shroud_profile')
    def outer_shroud(sk):
        return _closed_rect(
            sk, NGV_TIP_MM, z0, NGV_OUTER_RIM_MM, z1, 'outer')

    part.revolve(inner_shroud, name='InnerShroud')
    part.revolve(outer_shroud, name='OuterShroud')

    sketches = []
    for index, radius in enumerate(ngv_section_radii()):
        plane = part.offset_plane(
            part.YZ_plane, offset=radius * mm, name=f'station_{index}')
        pts = airfoil_points(radius, NGV_ANGLE_STATIONS, NGV_TC, NGV_CHORD_MM)

        def _draw(sk, pts=pts):
            return _polyline(sk, pts, 'section')

        sketches.append(part.sketch(plane, name=f'section_{index}')(_draw))

    vane = part.loft(*sketches, name='Vane')
    part.pattern_circular(vane, axis=part.axis.Z, count=N_NGV, name='Vanes')
    return part


def _compressor_t(z_mm):
    z = min(COMPRESSOR_AXIAL_MM, max(0.0, z_mm))
    return math.acos(1.0 - z / COMPRESSOR_AXIAL_MM)


def compressor_hub_radius_mm(z_mm):
    """Quarter-ellipse hub, eye 7.30 mm at the nose, tip at the back."""
    t = _compressor_t(z_mm)
    rise = COMPRESSOR_TIP_MM - COMPRESSOR_HUB_EYE_MM
    return COMPRESSOR_HUB_EYE_MM + rise * math.sin(t)


def compressor_shroud_radius_mm(z_mm):
    """Quarter-ellipse shroud, eye 20.86 mm at the nose, tip at the back."""
    t = _compressor_t(z_mm)
    rise = COMPRESSOR_TIP_MM - COMPRESSOR_SHROUD_EYE_MM
    return COMPRESSOR_SHROUD_EYE_MM + rise * math.sin(t)


def compressor_z_stations():
    last = N_COMPRESSOR_SECTIONS - 1
    return tuple(
        COMPRESSOR_AXIAL_MM * i / last for i in range(N_COMPRESSOR_SECTIONS))


def compressor_strip_points(z_mm):
    """27-vertex radial strip. No centroid shift.

    ``theta`` is 0 at the nose and ``COMPRESSOR_EXIT_THETA_DEG`` at
    the back face, linear in ``z``. Thickness is circumferential.
    The inner radius is the hub minus bury; the outer is the shroud
    plus overshoot.
    """
    r_in = compressor_hub_radius_mm(z_mm) - BURY_MM
    r_out = compressor_shroud_radius_mm(z_mm) + OVERSHOOT_MM
    theta = math.radians(
        COMPRESSOR_EXIT_THETA_DEG * z_mm / COMPRESSOR_AXIAL_MM)
    half = 0.5 * COMPRESSOR_THICKNESS_MM
    pts = []
    for k in range(N_VERTS):
        turn = 2.0 * math.pi * k / N_VERTS
        span = 0.5 * (1.0 - math.cos(turn))
        side = 1.0 if turn <= math.pi else -1.0
        radius = r_in + (r_out - r_in) * span
        x = radius * math.cos(theta) - side * half * math.sin(theta)
        y = radius * math.sin(theta) + side * half * math.cos(theta)
        pts.append((x, y))
    return pts


def compressor_proxy_part() -> Part:
    """12-blade, 6-section lofted compressor proxy. No shroud trim.

    The hub meridian is the same quarter ellipse the strips bury
    into. Not T1's wrap law and not T1's shroud ``cut_revolve``.
    """
    part = _part('lofted_compressor_proxy')
    z_back = COMPRESSOR_AXIAL_MM
    meridian = [(0.0, 0.0), (COMPRESSOR_HUB_EYE_MM, 0.0)]
    for i in range(1, 17):
        z = z_back * i / 16.0
        meridian.append((compressor_hub_radius_mm(z), z))
    meridian.append((0.0, z_back))

    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        return _polyline(sk, meridian, 'hub')

    part.revolve(hub_profile, name='Hub')

    sketches = []
    for index, z in enumerate(compressor_z_stations()):
        plane = part.offset_plane(
            part.XY_plane, offset=z * mm, name=f'station_{index}')
        pts = compressor_strip_points(z)

        def _draw(sk, pts=pts):
            return _polyline(sk, pts, 'section')

        sketches.append(part.sketch(plane, name=f'section_{index}')(_draw))

    blade = part.loft(*sketches, name='Blade')
    part.pattern_circular(
        blade, axis=part.axis.Z, count=N_COMPRESSOR, name='Blades')
    return part


# ── Planned boolean, used by the determinism tests ───────────────────────────
#
# Primary tool order is ``placements[1:]`` from ``_flatten_pattern``,
# passed straight through. Each tool carries the instance index
# ``_own_placements`` used: 1, 2, ... with ``skip`` removed and not
# renumbered. The seed, index 0, is already the fuse argument.
# If that primary ordering raises ``ToolOrderError``, the fallback is
# a stable sort on the carried index.
# Face-order fallback, used only if a future OCC walk depends on
# ``SetRunParallel``: sort the explorer signature by
# ``(area, cx, cy, cz)`` rounded to 9 decimal places. The tests assert
# the unsorted explorer order, so this sort stays off. That order
# matches between planned runs. It does not match today's evaluate.

FACE_SORT_DECIMALS = 9


class ToolOrderError(Exception):
    """Primary tool order could not be used. The fallback sorts by index."""


def circular_placement_indices(params):
    """Instance indices ``_own_placements`` emits for a circular pattern.

    Index 0 is the seed. Then ``1 .. count - 1``, with
    ``circular_pattern_skips`` removed. A skipped index is omitted, not
    renumbered: ``skip=[1]`` on six instances is ``(0, 2, 3, 4, 5)``.
    """
    from kenforma.geometry._propagation import (
        circular_pattern_skips, circular_pattern_step,
    )

    count = int((params or {}).get('count') or 1)
    step = circular_pattern_step(params or {})
    if count <= 1 or abs(step) < 1e-12:
        return (0,)
    skip = circular_pattern_skips(params or {})
    return (0,) + tuple(i for i in range(1, count) if i not in skip)


def _primary_tool_order(indexed_clones):
    """Caller order. That is ``placements[1:]`` when the pairs are zipped that way."""
    return [shape for _index, shape in indexed_clones]


def tool_shapes_in_placement_order(indexed_clones):
    """Shapes for the multi-tool fuse, in placement order.

    ``indexed_clones`` is ``(instance_index, shape)`` pairs. The primary
    path returns them in the order given. When that path raises
    ``ToolOrderError``, the fallback is a stable sort on the real
    instance index.
    """
    try:
        return _primary_tool_order(indexed_clones)
    except ToolOrderError:
        ordered = sorted(indexed_clones, key=lambda item: item[0])
        return [shape for _index, shape in ordered]


def canonical_face_signature(signature):
    """Fallback sort. Not applied by the builder."""
    return tuple(sorted(signature))


def _index_sketches(evaluator, part):
    for feature in part._features:
        if feature.kind != 'sketch':
            continue
        sketch = feature.params.get('sketch')
        plane = feature.params.get('plane_obj')
        if sketch is not None:
            evaluator._sketches_by_name[sketch.name] = (sketch, plane)
        evaluator._sketches_by_name[feature.name] = (sketch, plane)


def _feature(part, name):
    for feature in part._features:
        if feature.name == name:
            return feature
    raise KeyError(name)


def _boolean(operation, argument, tools, *, parallel, obb):
    """One ``Build``. Parallel and OBB are the caller's choice."""
    from OCC.Core.TopTools import TopTools_ListOfShape

    op = operation()
    args = TopTools_ListOfShape()
    tool_list = TopTools_ListOfShape()
    args.Append(argument)
    for shape in tools:
        tool_list.Append(shape)
    op.SetArguments(args)
    op.SetTools(tool_list)
    op.SetRunParallel(bool(parallel))
    op.SetUseOBB(bool(obb))
    op.Build()
    if not op.IsDone():
        raise RuntimeError(
            f'{operation.__name__} not done '
            f'parallel={parallel} obb={obb}')
    return op.Shape()


def planned_turbine_solid(part, *, parallel, obb):
    """Product order, with parallel and OBB only on the pattern fuse and the tip cut.

    The seed loft is fused into the disk with one serial ``Build`` and
    OBB left off. That is the loft dispatch, not the pattern.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse

    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    _index_sketches(evaluator, part)
    disk = evaluator._revolve(
        _feature(part, 'Disk'), _feature(part, 'Disk').params)
    blade = evaluator._loft(
        _feature(part, 'Blade'), _feature(part, 'Blade').params)
    tip = evaluator._revolve(
        _feature(part, 'TipTrim'), _feature(part, 'TipTrim').params)
    pattern = _feature(part, 'Blades')
    params = pattern.params or {}
    placements = evaluator._own_placements(pattern, params)
    indices = circular_placement_indices(params)
    if len(indices) != len(placements):
        raise RuntimeError(
            f'{pattern.name}: {len(placements)} placements, '
            f'{len(indices)} instance indices')
    seed = _boolean(
        BRepAlgoAPI_Fuse, disk, [blade], parallel=False, obb=False)
    clones = tool_shapes_in_placement_order([
        (index, evaluator._apply_transform(blade, trsf))
        for index, trsf in zip(indices[1:], placements[1:])
    ])
    fused = _boolean(
        BRepAlgoAPI_Fuse, seed, clones, parallel=parallel, obb=obb)
    return _boolean(
        BRepAlgoAPI_Cut, fused, [tip], parallel=parallel, obb=obb)


def face_signature(shape):
    """Explorer-order ``(area, cx, cy, cz)``, rounded to 9 decimals."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    digits = FACE_SORT_DECIMALS
    found = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        centre = props.CentreOfMass()
        found.append((
            round(float(props.Mass()), digits),
            round(float(centre.X()), digits),
            round(float(centre.Y()), digits),
            round(float(centre.Z()), digits),
        ))
        walk.Next()
    return tuple(found)


def bound_face_ids(part, shape):
    """``(identifier, area, cx, cy, cz)`` for every bound name, sorted by identifier.

    Covers ``Disk.*``, ``Blade.*``, ``Blades.instance_*``, and
    ``TipTrim.*``. A name the binder leaves unmatched is recorded as
    ``unbound`` so two runs still have to drop the same names.
    """
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.binding.expected import expected_attrs
    from kenforma.drawing.binding.match import assign_matches
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )

    occ_faces = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        occ_faces.append(topods.Face(walk.Current()))
        walk.Next()
    occ_with_attrs = [(face, occ_face_attrs(face)) for face in occ_faces]
    named = [
        face for face in part._face_registry.active_faces()
        if face.identifier.startswith((
            'Disk.', 'Blade.', 'Blades.', 'TipTrim.',
        ))
    ]
    assignments = assign_matches(
        [(face, expected_attrs(face, part)) for face in named],
        occ_with_attrs,
        groups=seam_split_groups(occ_faces),
    )
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    digits = FACE_SORT_DECIMALS

    def _key(face):
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        centre = props.CentreOfMass()
        return (
            round(float(props.Mass()), digits),
            round(float(centre.X()), digits),
            round(float(centre.Y()), digits),
            round(float(centre.Z()), digits),
        )

    by_name = {face.identifier: _key(occ) for face, occ in assignments.items()}
    rows = []
    for face in named:
        ident = face.identifier
        if ident in by_name:
            rows.append((ident, *by_name[ident]))
        else:
            rows.append((ident, 'unbound'))
    rows.sort(key=lambda row: row[0])
    return tuple(rows)


def solid_report(shape):
    """Volume mm³, face count, solid count."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    faces = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        faces.Add(walk.Current())
        walk.Next()
    solids = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        solids.Add(walk.Current())
        walk.Next()
    return float(props.Mass()), int(faces.Size()), int(solids.Size())
