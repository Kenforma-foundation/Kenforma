"""
tests/test_stl_export_occ.py
============================
STL mesh export on pythonocc-core.

17a: ``BRepMesh_IncrementalMesh`` at a stated linear / angular
deflection, ``StlAPI_Writer`` writes the file, and the mesh is
watertight. A 10 mm cube, ``cut_plate`` (through hole), and
``filleted_block`` (whole-face fillet) each have every edge
shared by exactly two triangles, consistent orientation, and a
positive signed volume that agrees with the B-rep volume. The
stated tolerances are 1e-9 mm³ on the planar box and 1% relative
on the hole and the fillet, at 0.5 mm linear deflection and
0.5 rad angular deflection.

A 10 mm cube is 12 triangles and a mesh volume of 1000 mm³ within
1e-9. A cylinder meshed at two linear deflections has more triangles
at the finer one, and each mesh volume lies within the shell
``π (r ± deflection)² h``. Five shipped parts are closed meshes. Four of them are 2-manifolds:
every edge parsed back out of the STL is used by exactly two
triangles. ``spur_gear`` has one edge the B-rep already shares
among four faces — the keyway is tangent to the bore at the
cylinder seam — and the file reports that edge as four triangles
and every other edge as two. Watertightness is per body.
``m8_hex_bolt`` and ``starfighter_fuselage`` have sphere poles;
those collapsed triangles are dropped. A revolved cone and OCC
spheres at three radii are the same check. A two-instance
assembly writes both cubes, and the translated one lands 40 mm
away. An inside-out solid, a face whose mesh was cleared, and
an open five-face shell are refused. ``transparency_inner`` must
not be written inside-out.

Coordinates in the file are millimetres. The header says
``units=mm``.
"""

from __future__ import annotations

import math
import struct
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core.BRepMesh',
    reason='pythonocc-core is required for STL export.',
)

from kenforma.assembly import Assembly, PartInstance
from kenforma.export import ExportError
from kenforma.export.stl import (
    COUNT_MISMATCH_SENTENCE,
    INVALID_SOLID_SENTENCE,
    NULL_TRIANGULATION_SENTENCE,
    STL_DEFLECTION_OF_DIAGONAL,
    STL_HEADER,
    STL_UNITS,
    export_stl,
)
from kenforma.part import Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, mm


EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'
WATERTIGHT_EXAMPLES = (
    'filleted_block',
    'patterned_plate',
    'coffee_mug',
    'spur_gear',
    'sae_manifold',
    'm8_hex_bolt',
    'starfighter_fuselage',
)

# 17a stated deflection and volume tolerances.
SEVENTEEN_A_DEFLECTION_MM = 0.5
SEVENTEEN_A_ANGULAR_RAD = 0.5
SEVENTEEN_A_PLANAR_ABS_MM3 = 1e-9
SEVENTEEN_A_CURVED_REL = 0.01
# RWStl ASCII is `% 12e`: 7 significant digits (~1e-6 relative).
RWSTL_ASCII_REL = 1e-6


def _box():
    """A 10 mm cube."""
    part = Part(name='box', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(profile, depth=10 * mm, name='Box')
    return part


def _off_grid_box():
    """A fillet-free box whose vertices are not on integer millimetres."""
    part = Part(name='off_grid', units=UnitSystem('mm', 'degree'))
    x0 = 1.3 * mm
    y0 = 2.7 * mm
    side = 10.1 * mm
    depth = 3.1 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (x0, y0), (x0 + side, y0),
            (x0 + side, y0 + side), (x0, y0 + side),
        ])
        return sk

    part.extrude(profile, depth=depth, name='Box')
    return part


def _cylinder():
    """Radius 10 mm, height 20 mm, along +Z from the XY plane."""
    part = Part(name='cylinder', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XY_plane)
    def disc(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='rim')
        return sk

    part.extrude(disc, depth=20 * mm, name='Body')
    return part


def _cone():
    """Revolve the triangle (0,0), (5,0), (0,10) on XZ."""
    part = Part(name='cone', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (5 * mm, 0 * mm),
            (0 * mm, 10 * mm),
        ], name='cone')
        return sk

    part.revolve(profile, name='Cone')
    return part


def _two_cubes():
    """Two 10 mm cubes. The second is translated +40 mm on X."""
    assembly = Assembly(name='two_cubes', units=UnitSystem('mm', 'degree'))
    left = PartInstance('left', Path('left.kenforma'), _box(), assembly._units)
    right = PartInstance(
        'right', Path('right.kenforma'), _box(), assembly._units)
    right.translate(40 * mm, 0 * mm, 0 * mm)
    assembly._instances.append(left)
    assembly._instances.append(right)
    return assembly


def _vertex_key(point):
    """Identity after a float32 round trip, which is what binary STL stores."""
    packed = struct.pack(
        '<3f', float(point[0]), float(point[1]), float(point[2]))
    return struct.unpack('<3f', packed)


def edge_use_counts(triangles):
    counts = {}
    for tri in triangles:
        keys = [_vertex_key(point) for point in tri]
        for i, j in ((0, 1), (1, 2), (2, 0)):
            a, b = keys[i], keys[j]
            if a == b:
                continue
            edge = (a, b) if a <= b else (b, a)
            counts[edge] = counts.get(edge, 0) + 1
    return counts


def directed_edge_counts(triangles):
    counts = {}
    for tri in triangles:
        keys = [_vertex_key(point) for point in tri]
        for i, j in ((0, 1), (1, 2), (2, 0)):
            a, b = keys[i], keys[j]
            if a == b:
                continue
            counts[(a, b)] = counts.get((a, b), 0) + 1
    return counts


def assert_watertight(triangles):
    counts = edge_use_counts(triangles)
    assert counts, 'the mesh has no edges'
    bad = [n for n in counts.values() if n != 2]
    assert not bad, (
        f'{len(bad)} edges are not shared by exactly two triangles '
        f'(uses {sorted(set(bad))})'
    )
    directed = directed_edge_counts(triangles)
    for (a, b), n in directed.items():
        assert n == 1, f'directed edge used {n} times'
        reverse = directed.get((b, a), 0)
        assert reverse == 1, (
            f'directed edge {(a, b)} has reverse uses {reverse}'
        )


def _assert_spur_gear_tangent_seam(triangles):
    """The keyway's inner side is the line tangent to the bore.

    ``examples/spur_gear.kenforma`` places that side at ``y = BORE/2``
    and says the cut splits the bore at the cylinder seam. The B-rep
    edge there is one generator, radius 7 mm, shared by four faces
    (two cylinder halves and the two halves of the tangent wall).
    The STL follows that solid: the edge is used by four triangles,
    and every other edge by two. No edge is used once, so the mesh
    has no boundary.
    """
    counts = edge_use_counts(triangles)
    assert counts
    uses = set(counts.values())
    assert uses == {2, 4}, uses
    seams = [edge for edge, n in counts.items() if n == 4]
    assert len(seams) == 1
    zs = sorted(point[2] for point in seams[0])
    for point in seams[0]:
        assert point[0] == pytest.approx(0.0, abs=1e-3)
        assert point[1] == pytest.approx(7.0, abs=1e-3)
    assert zs[0] == pytest.approx(0.0, abs=1e-2)
    assert zs[1] == pytest.approx(20.0, abs=1e-2)


def brep_volume_mm3(part) -> float:
    """B-rep volume in mm³, the same solids ``export_stl`` meshes."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export.stl import _solids_from_model

    total = 0.0
    for solid in _solids_from_model(part):
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        total += float(props.Mass())
    return total


def assert_volume_agrees(triangles, brep_mm3, *, planar: bool) -> float:
    volume = mesh_volume(triangles)
    if planar:
        assert volume == pytest.approx(brep_mm3, abs=SEVENTEEN_A_PLANAR_ABS_MM3)
    else:
        assert volume == pytest.approx(brep_mm3, rel=SEVENTEEN_A_CURVED_REL)
    return volume


def mesh_volume(triangles) -> float:
    """Signed enclosed volume, mm³. Positive is outward."""
    total = 0.0
    for a, b, c in triangles:
        total += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            + a[1] * (b[2] * c[0] - b[0] * c[2])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        )
    volume = total / 6.0
    assert volume > 0.0, f'signed mesh volume must be positive, got {volume}'
    return volume


def _f32_triangles(triangles):
    """Same float32 vertices binary STL stores."""
    out = []
    for tri in triangles:
        out.append(tuple(
            tuple(struct.unpack('<f', struct.pack('<f', float(c)))[0]
                  for c in point)
            for point in tri
        ))
    return out


def parse_stl(path) -> list:
    """Triangles as ``((x, y, z), (x, y, z), (x, y, z))`` in file units."""
    data = Path(path).read_bytes()
    if _is_binary(data):
        return _parse_binary(data)
    return _parse_ascii(data)


def _is_binary(data: bytes) -> bool:
    if len(data) < 84:
        return False
    count = struct.unpack_from('<I', data, 80)[0]
    return count > 0 and len(data) == 84 + 50 * count


def _parse_binary(data: bytes) -> list:
    count = struct.unpack_from('<I', data, 80)[0]
    triangles = []
    offset = 84
    for _ in range(count):
        nums = struct.unpack_from('<12fH', data, offset)
        triangles.append((nums[3:6], nums[6:9], nums[9:12]))
        offset += 50
    return triangles


def _parse_ascii(data: bytes) -> list:
    triangles = []
    verts = []
    for line in data.decode('utf-8', errors='replace').splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0] == 'vertex':
            verts.append(
                (float(parts[1]), float(parts[2]), float(parts[3])))
            if len(verts) == 3:
                triangles.append(tuple(verts))
                verts = []
    return triangles


class TestACube:
    def test_binary_is_12_triangles_and_volume_1000(self, tmp_path):
        path = tmp_path / 'cube.stl'
        result = export_stl(_box(), path)
        triangles = parse_stl(path)
        assert result.binary is True
        assert result.units == STL_UNITS
        assert result.n_triangles == 12
        assert len(triangles) == 12
        assert path.stat().st_size == 84 + 50 * 12
        assert_watertight(triangles)
        assert mesh_volume(triangles) == pytest.approx(1000.0, abs=1e-9)
        coords = [c for tri in triangles for point in tri for c in point]
        assert max(coords) == pytest.approx(10.0, abs=1e-6)
        assert min(coords) == pytest.approx(0.0, abs=1e-6)
        header = path.read_bytes()[:80]
        assert STL_HEADER.encode('ascii') in header

    def test_ascii_is_also_12_triangles(self, tmp_path):
        path = tmp_path / 'cube.stl'
        result = export_stl(_box(), path, binary=False)
        triangles = parse_stl(path)
        text = path.read_bytes()
        assert result.binary is False
        assert text.lstrip().lower().startswith(b'solid')
        assert len(triangles) == 12
        assert_watertight(triangles)
        assert mesh_volume(triangles) == pytest.approx(1000.0, abs=1e-9)
        text = path.read_text(encoding='ascii')
        assert text.startswith(f'solid {STL_HEADER}')
        assert f'endsolid {STL_HEADER}' in text

    def test_ascii_triangles_match_binary(self, tmp_path):
        """Integer-coordinate box: ASCII and binary store the same vertices."""
        first = tmp_path / 'bin.stl'
        second = tmp_path / 'bin2.stl'
        ascii_path = tmp_path / 'asc.stl'
        export_stl(_box(), first, binary=True)
        export_stl(_box(), second, binary=True)
        export_stl(_box(), ascii_path, binary=False)
        assert first.read_bytes() == second.read_bytes()
        assert _f32_triangles(parse_stl(first)) == _f32_triangles(
            parse_stl(ascii_path))

    def test_ascii_on_an_off_grid_box_is_within_seven_digits(self, tmp_path):
        """RWStl ASCII is % 12e (7 significant digits, ~1e-6 relative)."""
        binary_path = tmp_path / 'bin.stl'
        ascii_path = tmp_path / 'asc.stl'
        part = _off_grid_box()
        export_stl(part, binary_path, binary=True)
        export_stl(part, ascii_path, binary=False)
        binary_tris = parse_stl(binary_path)
        ascii_tris = parse_stl(ascii_path)
        coords = [c for tri in binary_tris for point in tri for c in point]
        assert any(abs(c - round(c)) > 1e-3 for c in coords)
        assert len(binary_tris) == len(ascii_tris)
        for btri, atri in zip(binary_tris, ascii_tris, strict=True):
            for bpt, apt in zip(btri, atri, strict=True):
                assert apt == pytest.approx(bpt, rel=RWSTL_ASCII_REL)

    def test_the_default_deflection_is_a_thousandth_of_the_diagonal(
            self, tmp_path):
        result = export_stl(_box(), tmp_path / 'cube.stl')
        diagonal = 10.0 * math.sqrt(3.0)
        assert result.deflection_mm == pytest.approx(
            STL_DEFLECTION_OF_DIAGONAL * diagonal, rel=1e-6, abs=1e-9)
        assert result.angular_deflection_rad == pytest.approx(0.5)
        assert result.n_solids == 1
        assert result.units == 'millimetres'


class TestSeventeenAShippedExamples:
    """17a: a box, a part with holes, a fillet. Manifold + B-rep volume."""

    def test_a_box_is_manifold_and_matches_brep_volume(self, tmp_path):
        part = _box()
        path = tmp_path / 'box.stl'
        result = export_stl(
            part,
            path,
            deflection=SEVENTEEN_A_DEFLECTION_MM,
            angular_deflection=SEVENTEEN_A_ANGULAR_RAD,
        )
        triangles = parse_stl(path)
        assert result.n_triangles == len(triangles)
        assert result.deflection_mm == pytest.approx(SEVENTEEN_A_DEFLECTION_MM)
        assert result.angular_deflection_rad == pytest.approx(
            SEVENTEEN_A_ANGULAR_RAD)
        assert_watertight(triangles)
        assert_volume_agrees(
            triangles, brep_volume_mm3(part), planar=True)

    def test_a_plate_with_holes_is_manifold_and_matches_brep_volume(
            self, tmp_path):
        loaded = KenformaRunner().run(str(EXAMPLES / 'cut_plate.kenforma'))
        assert loaded.success, loaded.errors
        assert loaded.part is not None
        path = tmp_path / 'cut_plate.stl'
        result = export_stl(
            loaded.part,
            path,
            deflection=SEVENTEEN_A_DEFLECTION_MM,
            angular_deflection=SEVENTEEN_A_ANGULAR_RAD,
        )
        triangles = parse_stl(path)
        assert result.n_triangles == len(triangles)
        assert len(triangles) >= 12
        assert_watertight(triangles)
        assert_volume_agrees(
            triangles, brep_volume_mm3(loaded.part), planar=False)

    def test_a_fillet_is_manifold_and_matches_brep_volume(self, tmp_path):
        loaded = KenformaRunner().run(
            str(EXAMPLES / 'filleted_block.kenforma'))
        assert loaded.success, loaded.errors
        assert loaded.part is not None
        path = tmp_path / 'filleted_block.stl'
        result = export_stl(
            loaded.part,
            path,
            deflection=SEVENTEEN_A_DEFLECTION_MM,
            angular_deflection=SEVENTEEN_A_ANGULAR_RAD,
        )
        triangles = parse_stl(path)
        assert result.n_triangles == len(triangles)
        assert len(triangles) >= 12
        assert_watertight(triangles)
        assert_volume_agrees(
            triangles, brep_volume_mm3(loaded.part), planar=False)


class TestACylinderConverges:
    def test_a_finer_deflection_has_more_triangles_and_a_closer_volume(
            self, tmp_path):
        """Linear deflection is the constraint.

        Angular deflection is 1.2 rad, looser than the angle a 1 mm
        or 0.2 mm sagitta needs on a 10 mm radius, so the triangle
        count follows the linear deflection. The mesh stays inside
        the shell of thickness equal to that deflection:
        ``π (r ± d)² h``.
        """
        radius = 10.0
        height = 20.0
        true = math.pi * radius * radius * height
        angular = 1.2
        coarse_d = 1.0
        fine_d = 0.2
        coarse = export_stl(
            _cylinder(), tmp_path / 'coarse.stl',
            deflection=coarse_d, angular_deflection=angular,
        )
        fine = export_stl(
            _cylinder(), tmp_path / 'fine.stl',
            deflection=fine_d, angular_deflection=angular,
        )
        coarse_tris = parse_stl(tmp_path / 'coarse.stl')
        fine_tris = parse_stl(tmp_path / 'fine.stl')
        assert fine.n_triangles > coarse.n_triangles
        assert len(fine_tris) > len(coarse_tris)
        assert_watertight(coarse_tris)
        assert_watertight(fine_tris)
        coarse_vol = mesh_volume(coarse_tris)
        fine_vol = mesh_volume(fine_tris)
        for volume, deflection in (
                (coarse_vol, coarse_d), (fine_vol, fine_d)):
            low = math.pi * (radius - deflection) ** 2 * height
            high = math.pi * (radius + deflection) ** 2 * height
            assert low <= volume <= high
        assert abs(fine_vol - true) < abs(coarse_vol - true)


class TestShippedPartsAreWatertight:
    @pytest.mark.parametrize('name', WATERTIGHT_EXAMPLES)
    def test_every_edge_is_shared_by_two_triangles(self, tmp_path, name):
        loaded = KenformaRunner().run(str(EXAMPLES / f'{name}.kenforma'))
        assert loaded.success, loaded.errors
        assert loaded.part is not None
        path = tmp_path / f'{name}.stl'
        # 0.5 mm is a stated absolute deflection. The default is a
        # fraction of the diagonal; watertightness is the property
        # under test, at a deflection coarse enough for these parts.
        result = export_stl(loaded.part, path, deflection=0.5)
        triangles = parse_stl(path)
        assert result.units == 'millimetres'
        assert result.n_triangles == len(triangles)
        assert len(triangles) >= 12
        if name == 'spur_gear':
            _assert_spur_gear_tangent_seam(triangles)
        else:
            assert_watertight(triangles)
        extent = max(
            abs(coord)
            for tri in triangles
            for point in tri
            for coord in point
        )
        # Millimetres, not metres: every one of these parts is
        # larger than 1 mm and smaller than 10 m.
        assert 1.0 < extent < 10_000.0


class TestAnAssemblyLandsItsTransforms:
    def test_the_translated_cube_is_40_mm_away_and_both_are_watertight(
            self, tmp_path):
        path = tmp_path / 'two.stl'
        result = export_stl(_two_cubes(), path)
        triangles = parse_stl(path)
        assert result.n_solids == 2
        assert result.units == 'millimetres'
        left = [
            tri for tri in triangles
            if all(point[0] <= 15.0 for point in tri)
        ]
        right = [
            tri for tri in triangles
            if all(point[0] >= 35.0 for point in tri)
        ]
        assert len(left) == 12
        assert len(right) == 12
        assert len(left) + len(right) == len(triangles)
        assert_watertight(left)
        assert_watertight(right)
        assert_watertight(triangles)
        assert mesh_volume(left) == pytest.approx(1000.0, abs=1e-6)
        assert mesh_volume(right) == pytest.approx(1000.0, abs=1e-6)
        right_x = [point[0] for tri in right for point in tri]
        assert min(right_x) == pytest.approx(40.0, abs=1e-4)
        assert max(right_x) == pytest.approx(50.0, abs=1e-4)


class TestPolesAndApicesAreManifold:
    def test_a_revolved_cone_is_watertight(self, tmp_path):
        path = tmp_path / 'cone.stl'
        result = export_stl(_cone(), path, deflection=0.5)
        triangles = parse_stl(path)
        assert result.n_triangles == len(triangles)
        assert_watertight(triangles)
        assert mesh_volume(triangles) > 0.0
        uses = set(edge_use_counts(triangles).values())
        assert uses == {2}

    @pytest.mark.parametrize('radius', [0.05, 5.0, 5000.0])
    def test_an_occ_sphere_is_watertight(
            self, tmp_path, monkeypatch, radius):
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere

        solid = BRepPrimAPI_MakeSphere(float(radius)).Solid()
        monkeypatch.setattr(
            'kenforma.export.stl._solids_from_model',
            lambda _model: [solid],
        )
        path = tmp_path / f'sphere_{radius}.stl'
        result = export_stl(_box(), path)
        triangles = parse_stl(path)
        assert result.n_triangles == len(triangles)
        assert_watertight(triangles)
        assert mesh_volume(triangles) > 0.0
        uses = set(edge_use_counts(triangles).values())
        assert uses == {2}


class TestBrokenSolidsAreRefused:
    def test_an_inside_out_solid_is_the_invalid_solid_sentence(
            self, tmp_path, monkeypatch):
        """A reversed cube is B-rep-valid and negative-volume.

        Pre-merge ``transparency_inner`` solid 0 was this case
        (BRepCheck-invalid, about −11366 mm³). After the main merge
        that part is a valid positive solid; the refusal is pinned
        on an OCC solid with the same signed-volume sign.
        """
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

        solid = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid().Reversed()
        monkeypatch.setattr(
            'kenforma.export.stl._solids_from_model',
            lambda _model: [solid],
        )
        path = tmp_path / 'inside_out.stl'
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), path)
        assert str(caught.value) == INVALID_SOLID_SENTENCE
        assert not path.exists()

    def test_transparency_inner_is_not_written_inside_out(self, tmp_path):
        loaded = KenformaRunner().run(
            str(EXAMPLES / 'transparency_inner.kenforma'))
        assert loaded.success, loaded.errors
        assert loaded.part is not None
        path = tmp_path / 'inner.stl'
        try:
            export_stl(loaded.part, path)
        except ExportError as exc:
            assert str(exc) == INVALID_SOLID_SENTENCE
            assert not path.exists()
            return
        triangles = parse_stl(path)
        assert mesh_volume(triangles) > 0.0

    def test_a_face_with_cleared_mesh_is_refused(
            self, tmp_path, monkeypatch):
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        import kenforma.export.stl as stl

        original = stl._mesh

        def mesh_then_clear(shape, deflection_mm, angular_rad):
            meshed = original(shape, deflection_mm, angular_rad)
            explorer = TopExp_Explorer(meshed, TopAbs_FACE)
            assert explorer.More()
            breptools.Clean(explorer.Current())
            return meshed

        monkeypatch.setattr(stl, '_mesh', mesh_then_clear)
        path = tmp_path / 'cleared.stl'
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), path)
        assert str(caught.value) == NULL_TRIANGULATION_SENTENCE
        assert not path.exists()

    def test_a_writer_that_drops_a_triangle_is_refused(
            self, tmp_path, monkeypatch):
        import kenforma.export.stl as stl

        original = stl._count_written_triangles

        def short(path, *, binary):
            return original(path, binary=binary) - 1

        monkeypatch.setattr(stl, '_count_written_triangles', short)
        path = tmp_path / 'short.stl'
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), path)
        assert str(caught.value) == COUNT_MISMATCH_SENTENCE

    def test_an_open_five_face_shell_is_refused(
            self, tmp_path, monkeypatch):
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import TopoDS_Shell

        box = BRepPrimAPI_MakeBox(10.0, 10.0, 5.0).Shape()
        builder = BRep_Builder()
        shell = TopoDS_Shell()
        builder.MakeShell(shell)
        explorer = TopExp_Explorer(box, TopAbs_FACE)
        added = 0
        while explorer.More() and added < 5:
            builder.Add(shell, explorer.Current())
            added += 1
            explorer.Next()
        assert added == 5
        solid = BRepBuilderAPI_MakeSolid(shell).Solid()
        monkeypatch.setattr(
            'kenforma.export.stl._solids_from_model',
            lambda _model: [solid],
        )
        path = tmp_path / 'open.stl'
        with pytest.raises(ExportError) as caught:
            export_stl(_box(), path)
        assert str(caught.value) == INVALID_SOLID_SENTENCE
        assert not path.exists()

