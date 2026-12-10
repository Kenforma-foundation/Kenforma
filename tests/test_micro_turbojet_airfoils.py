"""Pins that the fixture blade rows are lofted airfoils.

Plain tier. The feature tree and the parameter table do not need
OpenCASCADE. Volume, mass and BRepCheck live in
``tests/test_micro_turbojet_airfoils_occ.py``.
"""

import math
from pathlib import Path

from kenforma.runner import KenformaRunner

from tests.fixtures.micro_turbojet.airfoils import (
    BLADE_ROW_FILES,
    DISK_STAGGER_DEG,
    INFLOW_XYZ,
    N_VERTS,
    ROWS,
    SECTION_PNG,
    STAGGER_MAX_DEG,
    STAGGER_MIN_DEG,
    geometric_camber_sign,
    leading_edge_faces_inflow,
    png_pixel_digest,
    render_section_png,
    section_chords,
    stagger_from_axis_deg,
    stations_for,
)
from tests.turbojet_fixture import TURBOJET_DIR

REPO = Path(__file__).resolve().parents[1]


def _part(name: str):
    result = KenformaRunner(verbose=False).run(str(TURBOJET_DIR / name))
    assert result.success, getattr(result, 'errors', None)
    assert result.part is not None
    return result.part


def _features(part):
    return [(feature.name, feature.kind) for feature in part.features]


ROW_COUNTS = {
    'micro_turbojet_compressor.kenforma': ('Blade', 'Blades', 12),
    'micro_turbojet_diffuser.kenforma': ('Vane', 'Vanes', 12),
    'micro_turbojet_ngv.kenforma': ('Vane', 'Vanes', 8),
    'micro_turbojet_turbine.kenforma': ('Blade', 'Blades', 8),
}


def test_each_blade_row_is_a_loft_not_an_extrusion():
    """The seed solid for every row is ``kind='loft'``."""
    for filename, (solid, pattern, count) in ROW_COUNTS.items():
        part = _part(filename)
        kinds = dict(_features(part))
        assert kinds[solid] == 'loft', (filename, kinds[solid])
        assert kinds[pattern] == 'pattern_circular', filename
        node = part.get_feature(solid)
        assert 'continuity' not in node.params
        assert node.params.get('guides') == ['le', 'te']
        sketches = node.params.get('sketches') or []
        assert sketches == ['section_hub', 'section_tip'], (filename, sketches)
        patterned = part.get_feature(pattern)
        assert patterned.params.get('count') == count, (
            f'{filename}: expected {count} copies, '
            f"got {patterned.params.get('count')}"
        )
        laterals = [
            face.identifier for face in part.named_faces()
            if face.identifier == f'{solid}.lateral'
        ]
        assert laterals == [f'{solid}.lateral'], (filename, laterals)


def test_each_row_has_hub_mid_tip_airfoil_sections():
    """Closed sections, 17 vertices, camber and t/c change along span."""
    for name, row in ROWS.items():
        stations = stations_for(name)
        assert [label for label, _z, _pts in stations] == [
            'section_hub', 'section_mid', 'section_tip']
        assert row['guides'] == ('le', 'te')
        assert row['section'] in ('spline', 'polyline')
        assert 'continuity' not in row
        tcs = row['tc']
        if name != 'diffuser':
            assert tcs[0] > tcs[-1]
        areas = []
        for _label, _z, pts in stations:
            assert len(pts) == N_VERTS
            area = 0.0
            for i, (u, v) in enumerate(pts):
                u2, v2 = pts[(i + 1) % N_VERTS]
                area += u * v2 - u2 * v
            assert abs(area) > 1.0, name
            areas.append(abs(area))
        assert areas[0] > areas[-1]


def test_assembly_header_no_longer_says_extruded_sections():
    text = (TURBOJET_DIR / 'micro_turbojet.kenforma').read_text(encoding='utf-8')
    assert 'extruded sections,\n                 not airfoils' not in text
    assert 'two-guide lofted' in text
    assert 'flowpath' in text
    assert 'axial-flow' in text
    compressor = 'micro_turbojet_compressor.kenforma'
    for filename in BLADE_ROW_FILES:
        body = (TURBOJET_DIR / filename).read_text(encoding='utf-8')
        assert 'continuity=' not in body
        assert 'two-guide' in body
        assert 'polyline' in body
        assert 'flowpath' in body
        if filename == compressor:
            assert 'add_two_guide_row' not in body
            assert 'part.loft(' in body
            assert "guides=['le', 'te']" in body
            assert 'add_line_rail' in body
            assert 'part.extrude' not in body
        else:
            assert 'add_two_guide_row' in body
            assert 'micro_turbojet_compressor.kenforma' in body
            assert 'part.extrude' not in body.split('add_two_guide_row')[-1]
        if 'turbine' in filename or 'ngv' in filename:
            assert 'spoke' in body
        if 'diffuser' in filename:
            assert 'disk' in body or 'r–θ' in body or 'r-θ' in body


def test_each_row_chord_is_along_the_flowpath():
    """Axial rows: LE→TE is 30–60° from the axis, not in the disk.

    Andrew 12 Oct: a front view must be a thin sliver; the cambered
    airfoil is the side view. Tip stagger is larger than hub.
    Rotors and the NGV have opposite camber. The diffuser is the
    r–θ pin, not this one.
    """
    assert STAGGER_MIN_DEG == 30.0
    assert STAGGER_MAX_DEG == 60.0
    assert DISK_STAGGER_DEG == 75.0
    rotor_signs = []
    stator_signs = []
    for name, row in ROWS.items():
        if name == 'diffuser':
            continue
        assert row['plane'] == 'YZ', name
        chords = section_chords(name)
        assert [c['name'] for c in chords] == [
            'section_hub', 'section_mid', 'section_tip']
        staggers = [c['stagger_deg'] for c in chords]
        for chord in chords:
            assert STAGGER_MIN_DEG <= chord['stagger_deg'] <= STAGGER_MAX_DEG, (
                name, chord['name'], chord['stagger_deg'])
            assert chord['stagger_deg'] < DISK_STAGGER_DEG, (
                f'{name} {chord["name"]}: chord is in the disk plane')
            le, te = chord['le_mm'], chord['te_mm']
            axial = te[2] - le[2]
            disk = math.hypot(te[0] - le[0], te[1] - le[1])
            assert axial > 1e-6, (name, chord['name'], 'chord has no axial run')
            assert disk > 1e-6, (name, chord['name'], 'chord has no stagger')
        assert staggers[-1] > staggers[0], (name, staggers)
        cambers = row['camber_deg']
        if row['role'] == 'rotor':
            assert all(c > 0.0 for c in cambers), name
            rotor_signs.append(1)
        else:
            assert row['role'] == 'stator', name
            assert all(c < 0.0 for c in cambers), name
            stator_signs.append(-1)
        if name == 'turbine':
            assert max(abs(c) for c in cambers) >= 18.0, cambers
    assert rotor_signs and stator_signs
    assert set(rotor_signs) == {1}
    assert set(stator_signs) == {-1}


def test_diffuser_chord_is_in_the_disk():
    """Radial vaned diffuser: LE→TE lies in the r–θ plane.

    Examples Critique B3. Stagger from +Z is at least
    ``DISK_STAGGER_DEG``. The chord is not in the 30–60°
    axial-row pin. TE stays inside the 92 mm bolt circle
    minus the Ø4.5 hole, and the section crosses r = 40
    (flange-bore bridge).
    """
    row = ROWS['diffuser']
    assert row['plane'] == 'XY'
    assert row['role'] == 'stator'
    hole_inner = 92.0 / 2.0 - 4.5 / 2.0
    chords = section_chords('diffuser')
    assert [c['name'] for c in chords] == [
        'section_hub', 'section_mid', 'section_tip']
    for chord in chords:
        assert chord['stagger_deg'] >= DISK_STAGGER_DEG, (
            chord['name'], chord['stagger_deg'])
        le, te = chord['le_mm'], chord['te_mm']
        axial = abs(te[2] - le[2])
        disk = math.hypot(te[0] - le[0], te[1] - le[1])
        assert axial < 1e-6, (chord['name'], 'chord has an axial run')
        assert disk > 1e-6, (chord['name'], 'chord has no disk run')
        assert math.hypot(te[0], te[1]) < hole_inner - 0.4, (
            chord['name'], math.hypot(te[0], te[1]), hole_inner)
    for label, _z, pts in stations_for('diffuser'):
        radii = [math.hypot(x, y) for x, y in pts]
        assert min(radii) < 16.0, (label, min(radii))
        assert max(radii) > 40.0, (label, max(radii))
        assert max(radii) < hole_inner - 0.4, (label, max(radii))


def test_each_row_leading_edge_faces_the_inflow():
    """Per-row: LE is upstream; camber sign is from the section.

    Kernel B2: ``abs(dz)`` hid a reversed chord. The sign comes from
    the polygon's mean-line bow, and swapping LE/TE fails inflow.
    """
    for name, row in ROWS.items():
        if name == 'diffuser':
            for chord in section_chords(name):
                le, te = chord['le_mm'], chord['te_mm']
                radial = (te[0] - le[0], te[1] - le[1], 0.0)
                assert leading_edge_faces_inflow(le, te, radial), (
                    name, chord['name'], le, te)
                assert not leading_edge_faces_inflow(te, le, radial), (
                    name, chord['name'], 'reversed radial chord')
            continue
        want = 1 if row['role'] == 'rotor' else -1
        for chord in section_chords(name):
            le, te = chord['le_mm'], chord['te_mm']
            assert leading_edge_faces_inflow(le, te, INFLOW_XYZ), (
                name, chord['name'], le, te)
            assert not leading_edge_faces_inflow(te, le, INFLOW_XYZ), (
                name, chord['name'], 'reversed chord still faces inflow')
            assert stagger_from_axis_deg(te, le) > 90.0, (
                name, chord['name'], 'reversed chord hidden by abs(dz)')
        for label, _off, pts in stations_for(name):
            got = geometric_camber_sign(pts)
            assert got == want, (name, label, got, want)


def test_split_airfoil_sides_meet_at_le_and_te():
    from tests.fixtures.micro_turbojet.airfoils import split_airfoil_sides

    for name in ROWS:
        for _label, _z, pts in stations_for(name):
            suction, pressure = split_airfoil_sides(pts)
            assert suction[0] == pressure[0]
            assert suction[-1] == pressure[-1] == pts[0]
            assert suction[0] != suction[-1]
            assert len(suction) >= 2
            assert len(pressure) >= 2


def test_section_png_is_committed_and_matches_the_table(tmp_path):
    """Reviewers see hub/mid/tip overlays without a display job.

    Render into ``tmp_path`` so a ``-n 8`` run cannot rewrite the
    tracked file. The committed bytes are the pin.
    """
    rendered = render_section_png(tmp_path / 'airfoil_sections.png')
    assert rendered.is_file()
    data = rendered.read_bytes()
    assert data.startswith(b'\x89PNG\r\n\x1a\n')
    assert data[16:24] == (1100).to_bytes(4, 'big') + (680).to_bytes(4, 'big')
    assert png_pixel_digest(data) == png_pixel_digest(SECTION_PNG.read_bytes())
    for name in ('airfoil_meridional.png', 'airfoil_cascade.png'):
        path = TURBOJET_DIR / name
        assert path.is_file(), name
        assert path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
