"""Hub / mid / tip airfoil tables for the micro-turbojet fixture rows.

Each row is a two-guide loft: closed NACA tables at hub and
tip, then a hub-to-tip ``part.loft(..., guides=['le', 'te'])``.
The mid-span table is plot-only. Sections are closed
polylines. Rails are straight lines through the LE and TE
vertices. Ruled and C0; do not pass ``continuity=``. The same
sequence is written out in
``micro_turbojet_compressor.kenforma``.

Compressor, NGV and turbine hub and tip sections live in the
θ–z (YZ) plane and span radially. The chord is the LE→TE
vector in that plane: mostly along Z, staggered 30–60° from
the axis toward +θ, more at the tip. From the front those
blades are thin slivers. The diffuser is a radial r–θ row:
hub and tip sit on ``offset_plane(XY, z)`` and the chord
lies in the disk. The compressor is an axial-flow row.
Rotors (compressor, turbine) and the NGV stator have
opposite camber. The turbine turns the flow.

Stations are millimetres. Angles are degrees. ``tc`` multiplies
the true chord (LE–TE distance in θ–z).
"""

from __future__ import annotations

import hashlib
import math
import struct
import zlib
from pathlib import Path

N_VERTS = 17
# Loft polyline uses the full 17-vertex NACA table (stride 1).
# A coarser stride was measured for speed; it still missed the
# +15% evaluate bar and lost the airfoil. Keep the table.
N_LOFT_STRIDE = 1
NACA_A0 = 0.2969
NACA_A1 = -0.1260
NACA_A2 = -0.3516
NACA_A3 = 0.2843
NACA_A4 = -0.1015

# Stagger is the LE→TE angle from +Z toward +θ. 0° is a chord
# along the axis; 90° is a chord in the disk (r–θ) plane.
STAGGER_MIN_DEG = 30.0
STAGGER_MAX_DEG = 60.0
DISK_STAGGER_DEG = 75.0

# Compressor rotor: axial-flow θ–z airfoils, radial loft.
# Root sits in the revolved hub; tip is WHEEL_DIA / 2.
# Stagger grows toward the tip. Camber is the rotor sign.
COMPRESSOR = {
    'name': 'compressor',
    'plane': 'YZ',
    'role': 'rotor',
    'stations_mm': (14.8, 24.0, 33.0),
    'station_names': ('hub', 'mid', 'tip'),
    'chord_mm': (8.0, 7.5, 7.0),
    'z_le_mm': (3.2, 3.2, 3.2),
    'stagger_deg': (38.0, 45.0, 52.0),
    'camber_deg': (16.0, 14.0, 12.0),
    'tc': (0.22, 0.16, 0.10),
    'guides': ('le', 'te'),
    'section': 'polyline',
    'solid': 'Blade',
    'pattern': 'Blades',
}

# Diffuser stator: radial r–θ vanes. Sections sit on
# offset_plane(XY, z). LE at the compressor exit, TE at the
# flange bore. t/c is (0.08, 0.06, 0.079) so the r = 40
# flange-bore bridge is ≥ 0.4 mm at hub and tip; TE stays
# at r ≈ 42, clear of the Ø4.5 hole on the 92 mm circle.
DIFFUSER = {
    'name': 'diffuser',
    'plane': 'XY',
    'role': 'stator',
    'stations_mm': (1.0, 4.0, 7.0),
    'station_names': ('hub', 'mid', 'tip'),
    'le_mm': (14.55, -0.11),
    'te_mm': (40.50, 12.00),
    'tc': (0.08, 0.06, 0.079),
    'camber_deg': (6.0, 8.0, 10.0),
    'twist_deg': (0.0, 2.0, 4.0),
    'guides': ('le', 'te'),
    'section': 'polyline',
    'solid': 'Vane',
    'pattern': 'Vanes',
}

# NGV stator: root 0.4 mm inside r = 18, tip 0.4 mm inside the
# flange bore (r = 32 → 32.4), the same bury the old +X extrude
# used so the vane still bridges.
NGV = {
    'name': 'ngv',
    'plane': 'YZ',
    'role': 'stator',
    'stations_mm': (17.6, 25.0, 32.4),
    'station_names': ('hub', 'mid', 'tip'),
    'chord_mm': (6.5, 6.2, 6.0),
    'z_le_mm': (1.2, 1.2, 1.2),
    'stagger_deg': (35.0, 42.0, 50.0),
    'camber_deg': (-18.0, -16.0, -14.0),
    'tc': (0.22, 0.16, 0.12),
    'guides': ('le', 'te'),
    'section': 'polyline',
    'solid': 'Vane',
    'pattern': 'Vanes',
}

# Turbine rotor: opposite camber to the NGV, more turning.
# Root 0.4 mm inside r = 16, tip on WHEEL_DIA / 2.
TURBINE = {
    'name': 'turbine',
    'plane': 'YZ',
    'role': 'rotor',
    'stations_mm': (15.6, 24.3, 33.0),
    'station_names': ('hub', 'mid', 'tip'),
    'chord_mm': (7.0, 6.6, 6.2),
    'z_le_mm': (1.6, 1.6, 1.6),
    'stagger_deg': (40.0, 48.0, 55.0),
    'camber_deg': (22.0, 20.0, 18.0),
    'tc': (0.22, 0.16, 0.10),
    'guides': ('le', 'te'),
    'section': 'polyline',
    'solid': 'Blade',
    'pattern': 'Blades',
}

ROWS = {
    'compressor': COMPRESSOR,
    'diffuser': DIFFUSER,
    'ngv': NGV,
    'turbine': TURBINE,
}

BLADE_ROW_FILES = (
    'micro_turbojet_compressor.kenforma',
    'micro_turbojet_diffuser.kenforma',
    'micro_turbojet_ngv.kenforma',
    'micro_turbojet_turbine.kenforma',
)

SECTION_PNG = Path(__file__).with_name('airfoil_sections.png')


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
    s_in = math.sin(beta_in)
    s_out = math.sin(beta_out)
    denom = s_out - s_in
    if abs(denom) < 1e-9:
        span = beta_out - beta_in
        z = 0.0 if abs(span) < 1e-12 else (phi - beta_in) / span * chord_mm
        return z * math.tan(beta_in), z
    rho = chord_mm / denom
    tangential = rho * (math.cos(beta_in) - math.cos(phi))
    axial = rho * (math.sin(phi) - math.sin(beta_in))
    return tangential, axial


def _centroid(points):
    n = len(points)
    area2 = 0.0
    cu = 0.0
    cv = 0.0
    for i, (u, v) in enumerate(points):
        u2, v2 = points[(i + 1) % n]
        cross = u * v2 - u2 * v
        area2 += cross
        cu += (u + u2) * cross
        cv += (v + v2) * cross
    if abs(area2) < 1e-12:
        raise RuntimeError('section has no area')
    return cu / (3.0 * area2), cv / (3.0 * area2)


def _shift(points, du, dv):
    return [(u + du, v + dv) for u, v in points]


def _rotate(points, origin, angle_rad):
    ca, sa = math.cos(angle_rad), math.sin(angle_rad)
    ox, oy = origin
    out = []
    for x, y in points:
        dx, dy = x - ox, y - oy
        out.append((ox + dx * ca - dy * sa, oy + dx * sa + dy * ca))
    return out


def airfoil_points(beta_in_deg, beta_out_deg, tc, chord_mm, *, stack=True):
    """Closed NACA section. Vertex 0 is the trailing edge.

    ``phi`` is linear in chord fraction. The blunt nose sits at
    ``beta_in`` (upstream). Coordinates are ``(tangential, axial)``.
    """
    beta_in = math.radians(beta_in_deg)
    beta_out = math.radians(beta_out_deg)
    raw = []
    for k in range(N_VERTS):
        theta = 2.0 * math.pi * k / N_VERTS
        xc = 0.5 * (1.0 + math.cos(theta))
        phi = beta_in + (beta_out - beta_in) * xc
        tangential, axial = _camber_point(phi, beta_in, beta_out, chord_mm)
        yt = _naca_half_thickness(xc, tc, chord_mm)
        normal_u = -math.cos(phi)
        normal_v = math.sin(phi)
        sign = 1.0 if theta <= math.pi else -1.0
        raw.append((
            tangential + sign * yt * normal_u,
            axial + sign * yt * normal_v,
        ))
    if not stack:
        return raw
    cu, cv = _centroid(raw)
    return _shift(raw, -cu, -cv)


def _loft_le_index(full_pts):
    """Index of the near-LE vertex on the strided loft polyline."""
    n = len(full_pts)
    le = 0
    best = 1.0
    for k in range(n):
        xc = 0.5 * (1.0 + math.cos(2.0 * math.pi * k / n))
        if xc < best:
            best = xc
            le = k
    n_kept = (n + N_LOFT_STRIDE - 1) // N_LOFT_STRIDE
    return min(range(n_kept), key=lambda i: abs(i * N_LOFT_STRIDE - le))


def _ends(points):
    """Trailing-edge (k=0) and leading-edge (nearest xc=0) vertices."""
    te = points[0]
    le = points[0]
    best = 1.0
    for k, pt in enumerate(points):
        theta = 2.0 * math.pi * k / N_VERTS
        xc = 0.5 * (1.0 + math.cos(theta))
        if xc < best:
            best = xc
            le = pt
    return le, te


def rtheta_airfoil(le_mm, te_mm, tc, camber_deg, twist_deg):
    """Closed airfoil in a 2-D plane from ``le`` to ``te``.

    On XY this is the r–θ disk section (diffuser). On YZ the
    first coordinate is tangential and the second is axial.
    """
    dx = te_mm[0] - le_mm[0]
    dy = te_mm[1] - le_mm[1]
    chord = math.hypot(dx, dy)
    heading = math.atan2(dy, dx)
    half = 0.5 * camber_deg
    raw = airfoil_points(-half, half, tc, chord, stack=False)
    le, te = _ends(raw)
    current = math.atan2(te[1] - le[1], te[0] - le[0])
    placed = _rotate(raw, le, heading + math.radians(twist_deg) - current)
    return _shift(placed, le_mm[0] - le[0], le_mm[1] - le[1])


def flowpath_airfoil(stagger_deg, camber_deg, tc, chord_mm, z_le_mm):
    """θ–z airfoil. ``stagger_deg`` is the LE→TE angle from +Z toward +θ."""
    stagger = math.radians(stagger_deg)
    le = (0.0, z_le_mm)
    te = (
        chord_mm * math.sin(stagger),
        z_le_mm + chord_mm * math.cos(stagger),
    )
    return rtheta_airfoil(le, te, tc, camber_deg, 0.0)


def _flowpath_stations(row):
    rows = []
    for name, radius, chord, z_le, stagger, camber, tc in zip(
            row['station_names'],
            row['stations_mm'],
            row['chord_mm'],
            row['z_le_mm'],
            row['stagger_deg'],
            row['camber_deg'],
            row['tc']):
        pts = flowpath_airfoil(stagger, camber, tc, chord, z_le)
        rows.append((f'section_{name}', radius, pts))
    return rows


def compressor_stations():
    return _flowpath_stations(COMPRESSOR)


def diffuser_stations():
    le = DIFFUSER['le_mm']
    te = DIFFUSER['te_mm']
    rows = []
    for name, z, tc, camber, twist in zip(
            DIFFUSER['station_names'],
            DIFFUSER['stations_mm'],
            DIFFUSER['tc'],
            DIFFUSER['camber_deg'],
            DIFFUSER['twist_deg']):
        pts = rtheta_airfoil(le, te, tc, camber, twist)
        rows.append((f'section_{name}', z, pts))
    return rows


def ngv_stations():
    return _flowpath_stations(NGV)


def turbine_stations():
    return _flowpath_stations(TURBINE)


# Axial inflow: compressor inlet toward the turbine (+Z).
INFLOW_XYZ = (0.0, 0.0, 1.0)


def stagger_from_axis_deg(le_xyz, te_xyz):
    """Angle in degrees between LE→TE and the +Z axis.

    0° is a chord along the axis. 90° is a chord in the disk.
    A reversed chord (TE upstream of LE) is greater than 90° —
    ``abs(dz)`` is not used, so swapping the ends fails the
    30–60° pin.
    """
    dx = te_xyz[0] - le_xyz[0]
    dy = te_xyz[1] - le_xyz[1]
    dz = te_xyz[2] - le_xyz[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    if length < 1e-12:
        raise RuntimeError('zero-length chord')
    cos_a = max(-1.0, min(1.0, dz / length))
    return math.degrees(math.acos(cos_a))


def leading_edge_faces_inflow(le_xyz, te_xyz, inflow=INFLOW_XYZ):
    """True when LE→TE has a positive component along ``inflow``."""
    return (
        (te_xyz[0] - le_xyz[0]) * inflow[0]
        + (te_xyz[1] - le_xyz[1]) * inflow[1]
        + (te_xyz[2] - le_xyz[2]) * inflow[2]
    ) > 0.0


def geometric_camber_sign(points):
    """+1 / −1 from the section's mean-line bow, not the table or abs(dz)."""
    le, te = _ends(points)
    cu, cv = _centroid(points)
    signed = (
        (te[0] - le[0]) * (cv - le[1])
        - (te[1] - le[1]) * (cu - le[0])
    )
    if abs(signed) < 1e-12:
        raise RuntimeError('section has no camber')
    return 1 if signed > 0.0 else -1


def section_chords(row_name):
    """World LE/TE and stagger-from-axis for each station of ``row_name``."""
    row = ROWS[row_name]
    out = []
    for label, offset, pts in stations_for(row_name):
        le, te = _ends(pts)
        le_w = _section_world_mm(row, offset, le)
        te_w = _section_world_mm(row, offset, te)
        out.append({
            'name': label,
            'le_mm': le_w,
            'te_mm': te_w,
            'stagger_deg': stagger_from_axis_deg(le_w, te_w),
            'camber_deg': row['camber_deg'][
                row['station_names'].index(label.split('_', 1)[1])],
        })
    return out


def stations_for(row_name):
    return {
        'compressor': compressor_stations,
        'diffuser': diffuser_stations,
        'ngv': ngv_stations,
        'turbine': turbine_stations,
    }[row_name]()


def row_table(row_name):
    return dict(ROWS[row_name])


def airfoils_module_key(path):
    """Stable ``sys.modules`` key for the ``airfoils.py`` next to ``path``."""
    return 'mtj_airfoils:' + str(
        (Path(path).resolve().parent / 'airfoils.py').resolve())


def load_airfoils(path):
    """Import this module from a ``.kenforma`` that only has ``__file__``.

    The four blade-row files share one ``airfoils.py``. Reuse the
    already-exec'd module so a four-row load does not re-run it.
    """
    import importlib.util
    import sys

    key = airfoils_module_key(path)
    cached = sys.modules.get(key)
    if cached is not None:
        return cached
    source = Path(key.split(':', 1)[1])
    spec = importlib.util.spec_from_file_location(key, source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    return module


def split_airfoil_sides(points):
    """LE→TE suction and pressure polylines. Vertex 0 of ``points`` is TE."""
    n = len(points)
    le_idx = 0
    best = 1.0
    for k in range(n):
        xc = 0.5 * (1.0 + math.cos(2.0 * math.pi * k / n))
        if xc < best:
            best = xc
            le_idx = k
    suction = [points[i] for i in range(le_idx, -1, -1)]
    pressure = [points[i] for i in range(le_idx, n)] + [points[0]]
    return suction, pressure


def _uv_on_plane(plane, world_m):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    frame = sketch_plane_frame(plane)
    dx = world_m[0] - frame.origin[0]
    dy = world_m[1] - frame.origin[1]
    dz = world_m[2] - frame.origin[2]
    u = dx * frame.ax_x[0] + dy * frame.ax_x[1] + dz * frame.ax_x[2]
    v = dx * frame.ax_y[0] + dy * frame.ax_y[1] + dz * frame.ax_y[2]
    return u * 1000.0, v * 1000.0


def add_line_rail(part, name, a_mm, b_mm):
    """Straight LE or TE rail from hub ``a_mm`` to tip ``b_mm`` (world mm)."""
    from kenforma.units import mm

    mid = (
        0.5 * (a_mm[0] + b_mm[0]),
        0.5 * (a_mm[1] + b_mm[1]) + 1.0,
        0.5 * (a_mm[2] + b_mm[2]),
    )
    plane = part.plane_through_points(
        (a_mm[0] * mm, a_mm[1] * mm, a_mm[2] * mm),
        (b_mm[0] * mm, b_mm[1] * mm, b_mm[2] * mm),
        (mid[0] * mm, mid[1] * mm, mid[2] * mm),
        name=name + '_pl',
    )
    u0, v0 = _uv_on_plane(
        plane, (a_mm[0] / 1000.0, a_mm[1] / 1000.0, a_mm[2] / 1000.0))
    u1, v1 = _uv_on_plane(
        plane, (b_mm[0] / 1000.0, b_mm[1] / 1000.0, b_mm[2] / 1000.0))

    @part.sketch(plane, name=name)
    def rail(sk):
        a = sk.point(u0 * mm, v0 * mm, name='p0')
        b = sk.point(u1 * mm, v1 * mm, name='p1')
        sk.line(a, b, name='g')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
        return sk

    rail()
    return name


def _section_world_mm(row, offset_mm, uv):
    if row['plane'] == 'XY':
        return (uv[0], uv[1], offset_mm)
    return (offset_mm, uv[0], uv[1])


def add_two_guide_row(part, row_name, solid_name):
    """Hub and tip closed sections, LE/TE rails, then the two-guide loft.

    The same sequence is written out in
    ``micro_turbojet_compressor.kenforma``.
    """
    from kenforma.units import mm

    row = ROWS[row_name]
    stations = stations_for(row_name)
    hub_name, hub_off, hub_pts = stations[0]
    tip_name, tip_off, tip_pts = stations[-1]
    hub_suction, hub_pressure = split_airfoil_sides(hub_pts)
    tip_suction, tip_pressure = split_airfoil_sides(tip_pts)
    if row['plane'] == 'XY':
        host = part.XY_plane
    else:
        host = part.YZ_plane
    hub_plane = part.offset_plane(host, offset=hub_off * mm, name=hub_name)
    tip_plane = part.offset_plane(host, offset=tip_off * mm, name=tip_name)
    style = row.get('section', 'spline')

    if style == 'polyline':
        hub_poly = hub_pts[::N_LOFT_STRIDE]
        tip_poly = tip_pts[::N_LOFT_STRIDE]

        def _draw(sk, pts):
            sk.polyline(
                [(u * mm, v * mm) for u, v in pts], name='outline')
            return sk

        hub_sk = part.sketch(hub_plane, name=hub_name)(
            lambda sk, pts=hub_poly: _draw(sk, pts))
        tip_sk = part.sketch(tip_plane, name=tip_name)(
            lambda sk, pts=tip_poly: _draw(sk, pts))
        hub_le, hub_te = hub_poly[_loft_le_index(hub_pts)], hub_poly[0]
        tip_le, tip_te = tip_poly[_loft_le_index(tip_pts)], tip_poly[0]
        add_line_rail(
            part, 'le',
            _section_world_mm(row, hub_off, hub_le),
            _section_world_mm(row, tip_off, tip_le),
        )
        add_line_rail(
            part, 'te',
            _section_world_mm(row, hub_off, hub_te),
            _section_world_mm(row, tip_off, tip_te),
        )
    else:
        def _draw(sk, suction, pressure):
            sk.curve_points(
                [(u * mm, v * mm) for u, v in suction],
                closed=False, name='suction')
            sk.curve_points(
                [(u * mm, v * mm) for u, v in pressure],
                closed=False, name='pressure')
            return sk

        hub_sk = part.sketch(hub_plane, name=hub_name)(
            lambda sk, s=hub_suction, p=hub_pressure: _draw(sk, s, p))
        tip_sk = part.sketch(tip_plane, name=tip_name)(
            lambda sk, s=tip_suction, p=tip_pressure: _draw(sk, s, p))
        add_line_rail(
            part, 'le',
            _section_world_mm(row, hub_off, hub_suction[0]),
            _section_world_mm(row, tip_off, tip_suction[0]),
        )
        add_line_rail(
            part, 'te',
            _section_world_mm(row, hub_off, hub_suction[-1]),
            _section_world_mm(row, tip_off, tip_suction[-1]),
        )
    return part.loft(hub_sk, tip_sk, guides=['le', 'te'], name=solid_name)


def _png_chunk(tag, data):
    chunk = tag + data
    return (
        struct.pack('>I', len(data))
        + chunk
        + struct.pack('>I', zlib.crc32(chunk) & 0xFFFFFFFF)
    )


def png_pixel_buffer(data):
    """Decompressed IDAT scanlines (filter byte + RGB per row).

    Independent of ``zlib.compress`` output. A zlib-ng writer still
    decompresses to this buffer.
    """
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('not a PNG')
    pos = 8
    collected = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack('>I', data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b'IDAT':
            collected.extend(chunk)
        elif tag == b'IEND':
            break
    return zlib.decompress(bytes(collected))


def png_pixel_digest(data):
    """sha256 of the raw pixel buffer, not the compressed PNG bytes."""
    return hashlib.sha256(png_pixel_buffer(data)).hexdigest()


def write_png(path, pixels, width, height):
    """Write an RGB PNG. ``pixels`` is a ``width * height * 3`` bytearray."""
    raw = bytearray()
    row = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(pixels[y * row:(y + 1) * row])
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('wb') as handle:
        handle.write(b'\x89PNG\r\n\x1a\n')
        handle.write(_png_chunk(b'IHDR', struct.pack(
            '>IIBBBBB', width, height, 8, 2, 0, 0, 0)))
        handle.write(_png_chunk(b'IDAT', zlib.compress(bytes(raw), 9)))
        handle.write(_png_chunk(b'IEND', b''))


def _blend(dst, x, y, width, height, color, alpha=1.0):
    if not (0 <= x < width and 0 <= y < height):
        return
    i = (y * width + x) * 3
    for c in range(3):
        dst[i + c] = int(dst[i + c] * (1.0 - alpha) + color[c] * alpha)


def _draw_line(dst, x0, y0, x1, y1, width, height, color):
    steps = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(steps + 1):
        t = i / steps
        x = int(round(x0 + (x1 - x0) * t))
        y = int(round(y0 + (y1 - y0) * t))
        _blend(dst, x, y, width, height, color)
        _blend(dst, x + 1, y, width, height, color, 0.4)
        _blend(dst, x, y + 1, width, height, color, 0.4)


def _fit(points, box, pad=18):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    x0, y0, x1, y1 = box
    span_x = max(maxx - minx, 1e-6)
    span_y = max(maxy - miny, 1e-6)
    sx = (x1 - x0 - 2 * pad) / span_x
    sy = (y1 - y0 - 2 * pad) / span_y
    scale = min(sx, sy)
    cx = 0.5 * (minx + maxx)
    cy = 0.5 * (miny + maxy)
    mx = 0.5 * (x0 + x1)
    my = 0.5 * (y0 + y1)

    def project(pt):
        return (
            int(round(mx + (pt[0] - cx) * scale)),
            int(round(my - (pt[1] - cy) * scale)),
        )

    return project


def _polyline(dst, points, project, width, height, color):
    closed = list(points) + [points[0]]
    for a, b in zip(closed, closed[1:]):
        x0, y0 = project(a)
        x1, y1 = project(b)
        _draw_line(dst, x0, y0, x1, y1, width, height, color)


def render_section_png(path=None):
    """Blade-to-blade hub/mid/tip overlays for the four rows."""
    width, height = 1100, 680
    pixels = bytearray((18, 20, 24) * width * height)
    panels = (
        ('compressor', compressor_stations(), (0, 0, 550, 340)),
        ('diffuser', diffuser_stations(), (550, 0, 1100, 340)),
        ('ngv', ngv_stations(), (0, 340, 550, 680)),
        ('turbine', turbine_stations(), (550, 340, 1100, 680)),
    )
    colors = (
        (220, 160, 70),
        (120, 190, 220),
        (230, 120, 90),
    )
    for title, stations, box in panels:
        all_pts = [pt for _n, _z, pts in stations for pt in pts]
        project = _fit(all_pts, box)
        x0, y0, x1, y1 = box
        _draw_line(pixels, x0, y0, x1, y0, width, height, (40, 44, 50))
        _draw_line(pixels, x0, y0, x0, y1, width, height, (40, 44, 50))
        for color, (_name, _z, pts) in zip(colors, stations):
            _polyline(pixels, pts, project, width, height, color)
        label = title.encode('ascii')
        # Title bar: a short hatch so the panel is named without a font.
        for i, _ch in enumerate(label):
            px = x0 + 12 + i * 6
            py = y0 + 12
            _draw_line(pixels, px, py, px + 4, py, width, height, (200, 200, 200))
    dest = Path(path) if path is not None else SECTION_PNG
    write_png(dest, pixels, width, height)
    return dest
