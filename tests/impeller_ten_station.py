"""10-station slope-capped impeller from #3274 commit cc6009fe.

The showcase tree on that commit (ten C1 wrap-sampled strips, last
station inside the back disk, 6+6 pattern, index-hole cut) fails
BRepCheck / volume-consistency on main. Product loft heal and the
native boolean fuzzy retry are what make this tree a valid solid.
Do not import the #3274 example; this is the #3275 pin geometry.
"""

from __future__ import annotations

import math

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

N_VERTS = 17

# cc6009fe COMPRESSOR table. Last station 10.3 mm sits inside the
# back disk (hub exit_z = 10, disk_z = 12).
COMPRESSOR = {
    'name': 'compressor',
    'hub_mm': {'inlet_r': 11.0, 'exit_r': 33.0, 'exit_z': 10.0,
               'disk_z': 12.0},
    'shroud_mm': {'inlet_r': 19.0, 'exit_r': 33.0, 'exit_z': 4.5},
    'tip_radius_mm': 33.0,
    'stations_mm': (0.5, 1.25, 2.0, 3.0, 4.5, 5.5, 6.5, 8.0, 9.3, 10.3),
    'max_edge_slope': 3.0,
    'le_mm': {'tip_z': 0.5, 'tip_root_r': 15.0, 'hub_z': 2.0},
    'inlet_tip_beta_deg': 55.0,
    'wrap_tau_mm': 4.0,
    'backsweep_deg': 32.0,
    'backsweep_start_r_mm': 17.0,
    'lean_deg': 4.0,
    'thickness_mm': (1.4, 0.6),
    'le_thin': 0.55,
    'bury_mm': 0.4,
    'continuity': 'C1',
    'solid': 'Blade',
    'pattern': 'Blades',
    'count': 6,
    'splitter': {
        'stations_mm': (5.5, 6.5, 8.0, 9.3, 10.3),
        'solid': 'Splitter',
        'pattern': 'Splitters',
        'count': 6,
    },
}

SHAFT_DIA_MM = 8.0
BORE_R_MM = (SHAFT_DIA_MM + 0.4) / 2.0
INDEX_R_MM = 6.2
INDEX_HOLE_R_MM = 0.7
INDEX_DEPTH_MM = 3.0

# Hole through the aft face: π r² h if the 3 mm prism stays in metal.
INDEX_HOLE_MM3 = math.pi * INDEX_HOLE_R_MM ** 2 * INDEX_DEPTH_MM


def _quarter_ellipse_r(z, inlet_r, exit_r, exit_z):
    if z >= exit_z:
        return exit_r
    frac = max(0.0, z) / exit_z
    return exit_r - (exit_r - inlet_r) * math.sqrt(max(0.0, 1.0 - frac * frac))


def compressor_hub_r(z):
    hub = COMPRESSOR['hub_mm']
    return _quarter_ellipse_r(z, hub['inlet_r'], hub['exit_r'], hub['exit_z'])


def compressor_shroud_r(z):
    shroud = COMPRESSOR['shroud_mm']
    return _quarter_ellipse_r(
        z, shroud['inlet_r'], shroud['exit_r'], shroud['exit_z'])


def _slope_capped(contour_r, z, max_slope, exit_z, exit_r):
    h = 1e-4
    n = 400
    for i in range(1, n + 1):
        zi = exit_z * i / n
        if zi > z:
            break
        slope = (contour_r(zi + h) - contour_r(zi - h)) / (2.0 * h)
        if slope > max_slope:
            z0 = zi - exit_z / n
            return min(exit_r, contour_r(z0) + max_slope * (z - z0))
    return contour_r(z)


def compressor_edge_r(which, z):
    row = COMPRESSOR
    cap = row['max_edge_slope']
    if which == 'tip':
        return _slope_capped(
            compressor_shroud_r, z, cap, row['shroud_mm']['exit_z'],
            row['shroud_mm']['exit_r'])
    return _slope_capped(
        compressor_hub_r, z, cap, row['hub_mm']['exit_z'],
        row['hub_mm']['exit_r'])


def compressor_hub_profile(bore_r_mm):
    hub = COMPRESSOR['hub_mm']
    exit_z = hub['exit_z']
    points = [(bore_r_mm, 0.0)]
    for frac in (0.0, 0.1, 0.2, 0.35, 0.5, 0.65, 0.8, 0.9, 0.96, 0.99):
        z = frac * exit_z
        points.append((round(compressor_hub_r(z), 4), round(z, 4)))
    points.append((hub['exit_r'], exit_z))
    points.append((hub['exit_r'], hub['disk_z']))
    points.append((bore_r_mm, hub['disk_z']))
    return points


def compressor_wrap_rad(r, z):
    row = COMPRESSOR
    tip_r = row['shroud_mm']['inlet_r']
    slope0 = math.tan(math.radians(row['inlet_tip_beta_deg'])) / tip_r
    tau = row['wrap_tau_mm']
    theta = slope0 * tau * (1.0 - math.exp(-max(0.0, z) / tau))
    r0 = row['backsweep_start_r_mm']
    r1 = row['tip_radius_mm']
    beta2 = math.radians(row['backsweep_deg'])
    if r > r0:
        steps = 32
        acc = 0.0
        h = (r - r0) / steps
        for i in range(steps):
            ra = r0 + (i + 0.5) * h
            beta = beta2 * (ra - r0) / (r1 - r0)
            acc += math.tan(beta) / ra * h
        theta += acc
    return theta


def _compressor_inducer_slope(z):
    row = COMPRESSOR
    tip_r = row['shroud_mm']['inlet_r']
    slope0 = math.tan(math.radians(row['inlet_tip_beta_deg'])) / tip_r
    return slope0 * math.exp(-max(0.0, z) / row['wrap_tau_mm'])


def _contour_points(contour_r, exit_z, n=80):
    return [(contour_r(exit_z * i / n), exit_z * i / n) for i in range(n + 1)]


_HUB_CONTOUR = _contour_points(
    compressor_hub_r, COMPRESSOR['hub_mm']['exit_z'])
_SHROUD_CONTOUR = _contour_points(
    compressor_shroud_r, COMPRESSOR['shroud_mm']['exit_z'])


def compressor_span(r, z):
    d_hub = min(math.hypot(r - cr, z - cz) for cr, cz in _HUB_CONTOUR)
    d_shroud = min(math.hypot(r - cr, z - cz) for cr, cz in _SHROUD_CONTOUR)
    return d_hub / max(d_hub + d_shroud, 1e-9)


def compressor_strip(z, *, theta_offset_rad=0.0, le_station=True):
    """Closed 17-vertex wrap-sampled strip on the plane z, in mm."""
    row = COMPRESSOR
    bury = row['bury_mm']
    exit_z = row['hub_mm']['exit_z']
    r_root = compressor_edge_r('root', min(z, exit_z)) - bury
    if z > exit_z:
        r_root += COMPRESSOR['max_edge_slope'] * (z - exit_z)
        r_root = min(r_root, row['tip_radius_mm'] - 2.0)
    le = row['le_mm']
    if le_station and z < le['hub_z']:
        frac = (le['hub_z'] - z) / (le['hub_z'] - le['tip_z'])
        r_le = (compressor_hub_r(le['hub_z']) - bury) * (1.0 - frac) + (
            le['tip_root_r'] * frac)
        r_root = max(r_root, r_le)
    r_tip = min(compressor_edge_r('tip', z), row['tip_radius_mm'])
    if z > exit_z:
        r_tip = row['tip_radius_mm'] - 0.1
    t_hub, t_shroud = row['thickness_mm']
    thin = 1.0
    if le_station and z < le['hub_z']:
        thin = row['le_thin'] + (1.0 - row['le_thin']) * (
            (z - le['tip_z']) / (le['hub_z'] - le['tip_z']))
    slope = _compressor_inducer_slope(z)
    lean = math.radians(row['lean_deg'])
    n_side = (N_VERTS - 1) // 2
    pressure = []
    suction = []
    span = r_tip - r_root
    for i in range(n_side):
        frac = i / (n_side - 1)
        r = r_root + span * frac
        theta = compressor_wrap_rad(r, z) + theta_offset_rad + lean * frac
        dr = 1e-3
        dtheta = compressor_wrap_rad(r + dr, z) - compressor_wrap_rad(r - dr, z)
        tx = math.cos(theta) - r * math.sin(theta) * dtheta / (2.0 * dr)
        ty = math.sin(theta) + r * math.cos(theta) * dtheta / (2.0 * dr)
        norm = math.hypot(tx, ty)
        nx, ny = -ty / norm, tx / norm
        t_true = (t_hub + (t_shroud - t_hub) * compressor_span(r, z)) * thin
        beta_axial = math.atan(r * slope)
        half = 0.5 * t_true / math.cos(beta_axial)
        if i == n_side - 1:
            r_end = r_tip - half * 0.6
            theta = compressor_wrap_rad(r_end, z) + theta_offset_rad + lean
            cx, cy = r_end * math.cos(theta), r_end * math.sin(theta)
        else:
            cx, cy = r * math.cos(theta), r * math.sin(theta)
        pressure.append((cx + half * nx, cy + half * ny))
        suction.append((cx - half * nx, cy - half * ny))
    theta_tip = compressor_wrap_rad(r_tip, z) + theta_offset_rad + lean
    nose = (r_tip * math.cos(theta_tip), r_tip * math.sin(theta_tip))
    return pressure + [nose] + list(reversed(suction))


def _station_label(z):
    return 'section_z' + f'{z:g}'.replace('.', 'p')


def compressor_stations():
    return [
        (_station_label(z), z, compressor_strip(z))
        for z in COMPRESSOR['stations_mm']
    ]


def compressor_splitter_stations():
    half_pitch = math.pi / COMPRESSOR['count']
    return [
        (_station_label(z), z,
         compressor_strip(z, theta_offset_rad=half_pitch, le_station=False))
        for z in COMPRESSOR['splitter']['stations_mm']
    ]


def ten_station_impeller_part():
    """Hub + 10-station C1 blades + splitters + index-hole cut."""
    part = Part(
        name='ten_station_impeller',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    meridian = compressor_hub_profile(BORE_R_MM)

    @part.sketch(part.XZ_plane, name='sk_hub')
    def hub(sk):
        sk.polyline(
            [(r * mm, z * mm) for r, z in meridian], name='meridian')
        return sk

    part.revolve(hub, name='Hub', axis=part.axis.Z)

    def _loft_strips(stations, prefix, name, pattern, count):
        sketches = []
        for label, z, pts in stations:
            plane_name = f'{prefix}{label}'
            plane = part.offset_plane(
                part.XY_plane, offset=z * mm, name=plane_name)

            def _draw(sk, pts=pts, name=plane_name):
                sk.polyline(
                    [(x * mm, y * mm) for x, y in pts], name=name)
                return sk

            sketches.append(part.sketch(plane, name=plane_name)(_draw))
        body = part.loft(
            *sketches, continuity=COMPRESSOR['continuity'], name=name)
        part.pattern_circular(
            body, axis=part.axis.Z, count=count, name=pattern)
        return body

    _loft_strips(
        compressor_stations(), '',
        COMPRESSOR['solid'], COMPRESSOR['pattern'], COMPRESSOR['count'])
    _loft_strips(
        compressor_splitter_stations(), 'splitter_',
        COMPRESSOR['splitter']['solid'],
        COMPRESSOR['splitter']['pattern'],
        COMPRESSOR['splitter']['count'])

    aft = part.offset_plane(
        part.XY_plane, offset=COMPRESSOR['hub_mm']['disk_z'] * mm)

    @part.sketch(aft, name='sk_index')
    def index(sk):
        centre = sk.point(INDEX_R_MM * mm, 0.0 * mm, name='c')
        sk.circle(centre, radius=INDEX_HOLE_R_MM * mm, name='h')
        sk.constrain(sk.fixed_point(centre))
        return sk

    part.cut_extrude(index, depth=INDEX_DEPTH_MM * mm, name='Index')
    return part
