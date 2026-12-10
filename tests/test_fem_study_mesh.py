"""
StudyMesh gates: aliases → sidesets, mesh quality, gmsh missing.

Plain tests do not need OpenCASCADE. ``-m occ`` meshes the lifting-eye
CAD aliases and checks min SICN / scaled Jacobian.

Format: Gmsh 2.2 ``.msh`` consumed by MOOSE ``FileMeshGenerator``.
This supersedes the mesh path of PR #2664 (no BRepMesh + Delaunay
fallback).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.fem import StudyMesh
from kenforma.fem.contract import (
    GMSH_MISSING,
    GMSH_QUALITY_MISSING,
    INVALID_BREP,
    MIN_SICN,
    empty_sideset,
    face_match_failed,
    not_one_solid,
    quality_below_floor,
    sideset_area_mismatch,
)
from kenforma.fem.mesh import gmsh_importable, read_msh, sideset_area_m2
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, mm
from tests._fem_hw import require_occ_and_gmsh


REPO = Path(__file__).resolve().parent.parent
LIFTING_EYE = REPO / 'examples' / 'lifting_eye.kenforma'
LIFTING_DECK = REPO / 'fem' / 'lifting_eye' / 'lifting_eye_linear_static.i'

LIFTING_SIDESETS = (
    'mount_face', 'bolt_1', 'bolt_2', 'bolt_3', 'bolt_4', 'hoist_bore',
)


def _box(size_mm=20.0, name='Block'):
    part = Part(
        name='box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    size = size_mm * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (size, 0.0 * mm),
            (size, size),
            (0.0 * mm, size),
        ])
        return sk

    part.extrude(profile, depth=size, name=name)
    return part


def test_gmsh_missing_is_a_hard_fail(tmp_path, monkeypatch):
    monkeypatch.setattr('kenforma.fem.mesh.require_occ8', lambda: '8.0.1.2')
    monkeypatch.setattr('kenforma.fem.mesh.gmsh_importable', lambda: False)
    part = _box()
    mesh = StudyMesh(
        part, size=5.0 * mm, order=2, boundaries=['Block.bottom'],
    )
    with pytest.raises(RuntimeError) as exc:
        mesh.write(tmp_path / 'study.msh')
    assert str(exc.value) == GMSH_MISSING
    assert not (tmp_path / 'study.msh').exists()


def test_occ7_is_refused(monkeypatch):
    monkeypatch.setattr(
        'kenforma.fem.mesh.occ_version_refused',
        lambda version: (
            f'StudyMesh requires pythonocc-core 8.x (OCC 8); '
            f'got OCC.VERSION={version!r}.'
        ),
    )

    def fake_require():
        raise RuntimeError(
            "StudyMesh requires pythonocc-core 8.x (OCC 8); "
            "got OCC.VERSION='7.9.0'."
        )

    monkeypatch.setattr('kenforma.fem.mesh.require_occ8', fake_require)
    part = _box()
    with pytest.raises(RuntimeError) as exc:
        StudyMesh(part, size=5.0 * mm, boundaries=['Block.bottom'])
    assert 'OCC 8' in str(exc.value)
    assert '7.9.0' in str(exc.value)


def test_msh_sideset_count_keeps_a_dotted_name(tmp_path):
    path = tmp_path / 'sample.msh'
    path.write_text(
        '\n'.join([
            '$MeshFormat',
            '2.2 0 8',
            '$EndMeshFormat',
            '$PhysicalNames',
            '2',
            '3 1 "solid"',
            '2 2 "Block.bottom"',
            '$EndPhysicalNames',
            '$Nodes',
            '1',
            '1 40 0 0',
            '$EndNodes',
            '$Elements',
            '2',
            '1 4 2 1 1 1 1 1 1',
            '2 2 2 2 1 1 1 1',
            '$EndElements',
            '',
        ]),
        encoding='utf-8',
    )
    parsed = read_msh(path)
    assert parsed['sidesets'] == {'Block.bottom': 1}
    assert parsed['n_volume'] == 1


def test_empty_sideset_sentence_is_pinned():
    assert empty_sideset('hoist_bore') == "Sideset 'hoist_bore' has no elements."


def test_mesh_module_has_no_brepmesh_or_delaunay_fallback():
    source = (REPO / 'kenforma' / 'fem' / 'mesh.py').read_text(encoding='utf-8')
    assert 'BRepMesh' not in source
    assert 'Delaunay' not in source
    assert 'does not keep a second tet-fill path' in source
    assert 'FileMeshGenerator' in source
    assert 'Gmsh 2.2' in source
    assert 'STEPControl' not in source
    assert '_write_step' not in source
    assert 'readConfigFiles=False' in source
    assert "Geometry.OCCTargetUnit" in source
    assert 'TopTools_FormatVersion_VERSION_1' in source
    assert 'BRepCheck_Analyzer' in source
    assert 'except ImportError:' in source
    assert '_GMSH_LOCK' in source
    assert 'Mesh.HighOrderOptimize' in source
    assert "gmsh.option.setNumber('Mesh.MeshSizeFromCurvature', 6)" in source


def test_study_mesh_sets_mesh_size_from_curvature_6():
    """Lead #3293 ruling 6050433713: MeshSizeFromCurvature stays 6."""
    source = (REPO / 'kenforma' / 'fem' / 'mesh.py').read_text(encoding='utf-8')
    assert "gmsh.option.setNumber('Mesh.MeshSizeFromCurvature', 6)" in source


def test_gmsh_importable_is_import_error_only(monkeypatch):
    import builtins
    import sys

    monkeypatch.delitem(sys.modules, 'gmsh', raising=False)
    real_import = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == 'gmsh':
            raise ImportError('no gmsh')
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, '__import__', missing)
    assert gmsh_importable() is False

    def broken(name, *args, **kwargs):
        if name == 'gmsh':
            raise RuntimeError('libGLU missing')
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, '__import__', broken)
    with pytest.raises(RuntimeError, match='libGLU'):
        gmsh_importable()


def test_gmsh_is_declared_as_the_fem_extra():
    source = (REPO / 'setup.py').read_text(encoding='utf-8')
    assert "'fem'" in source
    assert "'gmsh'" in source


def test_one_solid_and_area_sentences_are_pinned():
    assert not_one_solid(2) == 'StudyMesh needs exactly one solid; the part has 2.'
    assert INVALID_BREP == (
        'StudyMesh refuses an invalid B-rep (BRepCheck_Analyzer).'
    )
    assert face_match_failed('surface 3 matched 0 OCC face(s)') == (
        'StudyMesh could not match gmsh surfaces to OCC faces '
        'one-to-one: surface 3 matched 0 OCC face(s).'
    )
    assert sideset_area_mismatch('mount', 1.0e-4, 2.0e-4) == (
        "Sideset 'mount' gmsh area 1.000000e-04 m2 does not match "
        'OCC area 2.000000e-04 m2.'
    )


def test_min_sicn_floor_is_enforced():
    from kenforma.fem.mesh import _require_min_sicn

    _require_min_sicn(MIN_SICN)
    _require_min_sicn(1.0)
    with pytest.raises(RuntimeError) as exc:
        _require_min_sicn(MIN_SICN - 1.0e-6)
    assert str(exc.value) == quality_below_floor(MIN_SICN - 1.0e-6)
    with pytest.raises(RuntimeError):
        _require_min_sicn(0.001)


@pytest.mark.occ
def test_squashed_linear_tet_is_refused_despite_good_sj():
    """Fails on 747ee92d: the SJ OR / corner proxy lets SJ=1.0 through."""
    from kenforma.fem.mesh import (
        _accept_mesh_quality,
        _tet_scaled_jacobian,
        _tet_sicn,
    )

    corners = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 0.001))
    sj = _tet_scaled_jacobian(*corners)
    sicn = _tet_sicn(*corners)
    assert sj == pytest.approx(1.0)
    assert sj >= MIN_SICN
    assert sicn < MIN_SICN
    with pytest.raises(RuntimeError) as exc:
        _accept_mesh_quality({'min_sicn': sicn, 'min_scaled_jacobian': sj})
    assert str(exc.value) == quality_below_floor(sicn)


@pytest.mark.occ
def test_folded_tet10_midedge_is_refused_despite_good_corners(tmp_path):
    """Fails on 747ee92d: the diagnostic-only quality_from_msh
    proxy reads only the first 4 nodes and misses a folded mid-edge.
    The live gate is gmsh minSICN, not this helper.
    """
    from kenforma.fem.mesh import (
        _accept_mesh_quality,
        _tet_scaled_jacobian,
        quality_from_msh,
    )

    corners = (
        (0.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    )
    mids = [
        ((corners[0][k] + corners[1][k]) / 2.0 for k in range(3)),
        ((corners[1][k] + corners[2][k]) / 2.0 for k in range(3)),
        ((corners[2][k] + corners[0][k]) / 2.0 for k in range(3)),
        ((corners[0][k] + corners[3][k]) / 2.0 for k in range(3)),
        ((corners[1][k] + corners[3][k]) / 2.0 for k in range(3)),
        ((corners[2][k] + corners[3][k]) / 2.0 for k in range(3)),
    ]
    mids = [tuple(pt) for pt in mids]
    mids[0] = (2.0, 2.0, -1.0)
    folded = _tet_scaled_jacobian(mids[0], corners[2], corners[3], corners[0])
    assert folded < 0.0
    nodes = list(corners) + mids
    path = tmp_path / 'folded.msh'
    _write_tet10_msh(path, nodes)
    proxy = quality_from_msh(path)
    assert proxy['min_scaled_jacobian'] >= MIN_SICN
    live_sicn = -0.566
    with pytest.raises(RuntimeError) as exc:
        _accept_mesh_quality({
            'min_sicn': live_sicn,
            'min_scaled_jacobian': proxy['min_scaled_jacobian'],
        })
    assert str(exc.value) == quality_below_floor(live_sicn)


@pytest.mark.occ
def test_missing_live_gmsh_quality_is_refused(monkeypatch):
    """Fails on 747ee92d: a missing API became minSICN 0.0 and used the proxy."""
    gmsh = pytest.importorskip('gmsh')
    from kenforma.fem.mesh import _accept_mesh_quality, _gmsh_quality

    monkeypatch.setattr(gmsh.model.mesh, 'getElementQualities', None)
    assert _gmsh_quality() is None
    with pytest.raises(RuntimeError) as exc:
        _accept_mesh_quality(_gmsh_quality())
    assert str(exc.value) == GMSH_QUALITY_MISSING


def _write_tet10_msh(path, nodes):
    lines = [
        '$MeshFormat',
        '2.2 0 8',
        '$EndMeshFormat',
        '$Nodes',
        '10',
    ]
    for index, (x, y, z) in enumerate(nodes, 1):
        lines.append(f'{index} {x} {y} {z}')
    lines.extend([
        '$EndNodes',
        '$Elements',
        '1',
        '1 11 2 1 1 1 2 3 4 5 6 7 8 9 10',
        '$EndElements',
    ])
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def test_studymesh_refuses_a_bare_float_size(monkeypatch):
    monkeypatch.setattr('kenforma.fem.mesh.require_occ8', lambda: '8.0.1.2')
    part = _box()
    with pytest.raises(TypeError) as exc:
        StudyMesh(part, size=6.0, boundaries=['Block.bottom'])
    assert 'length Quantity' in str(exc.value)
    assert 'mm' in str(exc.value)


def test_committed_lifting_eye_deck_quotes_the_aliases():
    deck = LIFTING_DECK.read_text(encoding='utf-8')
    assert 'type = FileMeshGenerator' in deck
    assert 'boundary = \'mount_face bolt_1 bolt_2 bolt_3 bolt_4\'' in deck
    assert 'boundary = hoist_bore' in deck
    assert '7.234315595086e6' in deck
    for name in LIFTING_SIDESETS:
        assert name in deck


def _pythonocc_version() -> str:
    import OCC
    version = getattr(OCC, 'VERSION', None) or getattr(OCC, '__version__', None)
    if version:
        return str(version)
    return OCC.__file__


def _assert_tet10_file_is_gmsh_order(parsed) -> None:
    nodes = parsed['nodes']
    pairs = ((4, 0, 1), (5, 1, 2), (6, 0, 2), (7, 0, 3), (8, 2, 3), (9, 1, 3))
    checked = 0
    for element in parsed['elements']:
        if element['type'] != 11:
            continue
        ids = element['nodes']
        assert len(ids) == 10
        for slot, i, j in pairs:
            mid = nodes[ids[slot]]
            a = nodes[ids[i]]
            b = nodes[ids[j]]
            expected = tuple(0.5 * (a[k] + b[k]) for k in range(3))
            for k in range(3):
                assert mid[k] == pytest.approx(expected[k], abs=1.0e-9)
        checked += 1
        if checked == 8:
            break
    assert checked > 0


def _sideset_node_coords(parsed, name):
    phys = None
    for tag, (dim, pname) in parsed['physical'].items():
        if dim == 2 and pname == name:
            phys = tag
            break
    assert phys is not None, name
    coords = []
    for element in parsed['elements']:
        if not element['tags'] or element['tags'][0] != phys:
            continue
        for nid in element['nodes']:
            coords.append(parsed['nodes'][nid])
    assert coords, name
    return coords


def _sideset_area_m2(parsed, name) -> float:
    area = sideset_area_m2(parsed, name)
    assert area > 0.0, name
    return area


def _tube(inner_mm=5.0, outer_mm=10.0, height_mm=20.0, name='Tube'):
    part = Part(
        name='tube',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    inner = inner_mm * mm
    outer = outer_mm * mm
    height = height_mm * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        centre = sk.point(0.0 * mm, 0.0 * mm)
        sk.circle(centre, outer, name='outer')
        sk.circle(centre, inner, name='inner')
        return sk

    part.extrude(profile, depth=height, name=name)
    return part


def _occ_faces_match(got, want) -> bool:
    if len(got) != len(want):
        return False
    return all(any(left.IsSame(right) for right in want) for left in got) and all(
        any(right.IsSame(left) for left in got) for right in want
    )


def _occ_faces_overlap(left, right) -> bool:
    return any(a.IsSame(b) for a in left for b in right)


def _rename_wall_by_area(part, alias, expected_m2):
    from kenforma.fem.mesh import _area_m2

    for face in part.named_faces():
        occs = tuple(face.occ_faces() or ())
        if not occs:
            continue
        if abs(_area_m2(occs) - expected_m2) / expected_m2 < 0.05:
            part.rename_face(face.identifier, alias)
            return face.identifier
    raise AssertionError(f'tube wall {alias!r} was not found among named faces')


def _rename_inner_wall(part, alias='bore', inner_mm=5.0, height_mm=20.0):
    expected = 2.0 * 3.141592653589793 * inner_mm * height_mm * 1.0e-6
    return _rename_wall_by_area(part, alias, expected)


def _rename_outer_wall(part, alias='shell', outer_mm=10.0, height_mm=20.0):
    expected = 2.0 * 3.141592653589793 * outer_mm * height_mm * 1.0e-6
    return _rename_wall_by_area(part, alias, expected)


@pytest.mark.occ
def test_study_mesh_sidesets_and_quality_on_a_box(tmp_path):
    require_occ_and_gmsh()
    print(f'pythonocc version: {_pythonocc_version()}')
    part = _box(size_mm=20.0)
    part.rename_face('Block.bottom', 'mount')
    mesh = StudyMesh(
        part,
        size=5.0 * mm,
        order=2,
        boundaries=['mount'],
    )
    report = mesh.write(tmp_path / 'box.msh')
    assert report.format == 'gmsh22'
    assert report.sidesets['mount'] > 0
    assert 'Block.bottom' not in report.sidesets
    assert report.n_volume > 0
    assert report.min_sicn >= MIN_SICN, (
        f'min SICN={report.min_sicn} (floor {MIN_SICN})'
    )
    parsed = read_msh(report.path)
    _assert_tet10_file_is_gmsh_order(parsed)
    for x, y, z in _sideset_node_coords(parsed, 'mount'):
        assert z == pytest.approx(0.0, abs=1.0e-9), (x, y, z)
        assert 0.0 <= x <= 0.020 + 1.0e-9
        assert 0.0 <= y <= 0.020 + 1.0e-9
    assert _sideset_area_m2(parsed, 'mount') == pytest.approx(0.020 * 0.020, rel=1e-3)
    xs, ys, zs = zip(*parsed['nodes'].values())
    assert max(xs) == pytest.approx(0.020, rel=0.05)
    assert max(max(xs), max(ys), max(zs)) < 1.0


@pytest.mark.occ
def test_plate_at_6mm_does_not_alias_side_walls_to_mount(tmp_path):
    """A 10 mm plate at 6 mm mesh size: side-wall COMs are 5 mm from mount."""
    require_occ_and_gmsh()
    part = Part(
        name='plate',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    width = 40.0 * mm
    thick = 10.0 * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (width, 0.0 * mm),
            (width, width),
            (0.0 * mm, width),
        ])
        return sk

    part.extrude(profile, depth=thick, name='Plate')
    part.rename_face('Plate.bottom', 'mount')
    report = StudyMesh(
        part, size=6.0 * mm, order=2, boundaries=['mount'],
    ).write(tmp_path / 'plate.msh')
    parsed = read_msh(report.path)
    zs = [z for _x, _y, z in _sideset_node_coords(parsed, 'mount')]
    assert max(zs) < 0.001
    assert _sideset_area_m2(parsed, 'mount') == pytest.approx(
        0.040 * 0.040, rel=0.08,
    )


@pytest.mark.occ
def test_tube_bore_sideset_excludes_the_outer_wall(tmp_path):
    require_occ_and_gmsh()
    inner_mm, outer_mm, height_mm = 5.0, 10.0, 20.0
    part = _tube(inner_mm, outer_mm, height_mm)
    _rename_inner_wall(part, 'bore', inner_mm, height_mm)
    report = StudyMesh(
        part, size=4.0 * mm, order=2, boundaries=['bore'],
    ).write(tmp_path / 'tube.msh')
    parsed = read_msh(report.path)
    inner_m = inner_mm * 0.001
    outer_m = outer_mm * 0.001
    for x, y, z in _sideset_node_coords(parsed, 'bore'):
        radius = (x * x + y * y) ** 0.5
        assert radius == pytest.approx(inner_m, rel=0.05, abs=2.0e-4), (x, y, z)
        assert abs(radius - outer_m) > 0.002
    expected_area = 2.0 * 3.141592653589793 * inner_m * (height_mm * 0.001)
    assert _sideset_area_m2(parsed, 'bore') == pytest.approx(expected_area, rel=0.08)


@pytest.mark.occ
def test_coaxial_aliases_keep_their_own_faces_and_area(tmp_path):
    """Inner and outer coaxial walls stay on their own faces and area."""
    require_occ_and_gmsh()
    from kenforma.fem.mesh import _area_m2, _prefer_required_names, prepare

    inner_mm, outer_mm, height_mm = 5.0, 10.0, 20.0
    part = _tube(inner_mm, outer_mm, height_mm)
    _rename_inner_wall(part, 'bore', inner_mm, height_mm)
    _rename_outer_wall(part, 'shell', outer_mm, height_mm)
    bore_area = 2.0 * 3.141592653589793 * inner_mm * height_mm * 1.0e-6
    shell_area = 2.0 * 3.141592653589793 * outer_mm * height_mm * 1.0e-6
    bore_occs = tuple(part.named_face('bore').occ_faces() or ())
    shell_occs = tuple(part.named_face('shell').occ_faces() or ())
    assert bore_occs and shell_occs
    assert _area_m2(bore_occs) == pytest.approx(bore_area, rel=1e-3)
    assert _area_m2(shell_occs) == pytest.approx(shell_area, rel=1e-3)
    sideset_names = {
        face.identifier: face.display_name for face in part.named_faces()
    }
    preferred = _prefer_required_names(
        prepare(part, sideset_names), ['bore', 'shell'],
    )
    by = {group.name: group for group in preferred.groups}
    assert _occ_faces_match(by['bore'].occ_faces, bore_occs)
    assert _occ_faces_match(by['shell'].occ_faces, shell_occs)
    assert not _occ_faces_overlap(by['bore'].occ_faces, by['shell'].occ_faces)
    assert by['bore'].identifier != by['shell'].identifier
    assert by['bore'].area_m2 == pytest.approx(bore_area, rel=1e-3)
    assert by['shell'].area_m2 == pytest.approx(shell_area, rel=1e-3)
    assert by['bore'].area_m2 != pytest.approx(by['shell'].area_m2, rel=0.05)
    report = StudyMesh(
        part, size=4.0 * mm, order=2, boundaries=['bore', 'shell'],
    ).write(tmp_path / 'coaxial.msh')
    parsed = read_msh(report.path)
    inner_m = inner_mm * 0.001
    outer_m = outer_mm * 0.001
    for x, y, z in _sideset_node_coords(parsed, 'bore'):
        radius = (x * x + y * y) ** 0.5
        assert radius == pytest.approx(inner_m, rel=0.05, abs=2.0e-4), (x, y, z)
    for x, y, z in _sideset_node_coords(parsed, 'shell'):
        radius = (x * x + y * y) ** 0.5
        assert radius == pytest.approx(outer_m, rel=0.05, abs=2.0e-4), (x, y, z)
    assert _sideset_area_m2(parsed, 'bore') == pytest.approx(bore_area, rel=0.08)
    assert _sideset_area_m2(parsed, 'shell') == pytest.approx(shell_area, rel=0.08)


@pytest.mark.occ
def test_lifting_eye_live_minsicn_clears_the_floor(tmp_path):
    """Fails on cf5d6e32: live minSICN was 0.008970 under the honest gate."""
    require_occ_and_gmsh()
    result = KenformaRunner().run(str(LIFTING_EYE))
    assert result.errors == [], result.errors
    report = StudyMesh(
        result.part,
        size=6.0 * mm,
        order=2,
        boundaries=list(LIFTING_SIDESETS),
    ).write(tmp_path / 'lifting_eye.msh')
    print(
        f'lifting_eye live minSICN={report.min_sicn} '
        f'n_volume={report.n_volume}'
    )
    assert report.min_sicn >= MIN_SICN, (
        f'min SICN={report.min_sicn} (floor {MIN_SICN})'
    )
    assert report.n_volume > 0


@pytest.mark.occ
def test_root_fillet_selects_the_flange_top_footprint():
    """Fails on cf5d6e32: no RootFillet; roots were planar chords."""
    require_occ_and_gmsh()
    from kenforma.export.step import FeatureEvaluator
    from tests.test_example_tutorials_lifting_eye import (
        _classify_root_fillet_cylinders,
    )

    result = KenformaRunner().run(str(LIFTING_EYE))
    assert result.errors == [], result.errors
    fillet = result.part.get_feature('RootFillet')
    assert fillet is not None and fillet.kind == 'fillet'
    assert fillet.params['selector_kind'] == 'edges'
    assert len(fillet.params['selectors']) == 4
    assert all(s.startswith('Flange.top.edge_') for s in fillet.params['selectors'])
    _compound, shapes = FeatureEvaluator(result.part).evaluate()
    assert _classify_root_fillet_cylinders(shapes[0]) == [
        'cheek', 'cheek', 'root', 'root',
    ]


def _example_fallback_selectors():
    """The index names the example itself returns when OCC is missing."""
    text = LIFTING_EYE.read_text(encoding='utf-8')
    start = text.index('OpenCASCADE is not available')
    end = text.index('edges = top.edges')
    names = [
        token.strip("'")
        for token in re.findall(r"'Flange\.top\.edge_\d+'", text[start:end])
    ]
    assert len(names) == 4, names
    return names


def _geometric_flange_top_footprint(part):
    """The 4 Flange.top lug-footprint edges, same criteria as the example."""
    top = part.named_face('Flange.top')
    edges = top.edges
    assert edges, 'Flange.top.edges is empty; OCC did not enumerate them'
    half_w = 40.0   # LUG_W / 2, mm
    half_t = 11.0   # LUG_T / 2, mm
    z_top = 6.0     # FLANGE_T, mm
    picked = []
    for edge in edges:
        mx, my, mz = edge.midpoint
        if abs(mz - z_top) > 0.25:
            continue
        length = edge.length
        is_root = (
            abs(abs(mx) - half_w) <= 0.25
            and abs(my) <= half_t + 0.25
            and abs(length - 2.0 * half_t) <= 1.0
        )
        is_cheek = (
            abs(abs(my) - half_t) <= 0.25
            and abs(mx) <= half_w + 0.25
            and abs(length - 2.0 * half_w) <= 1.0
        )
        if is_root or is_cheek:
            picked.append(edge)
    return picked


def _lifting_eye_volume_mm3(part) -> float:
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    assert shapes
    return FeatureEvaluator._solid_volume(shapes[0])


def test_lifting_eye_source_gates_fallback_on_occ_unavailable():
    """Fallback list is behind the OCC-unavailable gate, not ``if not edges``."""
    text = LIFTING_EYE.read_text(encoding='utf-8')
    assert "OpenCASCADE is not available" in text
    assert 'The index fallback is only for a missing' in text
    assert 'OpenCASCADE is present but Flange.top has' in text
    assert _example_fallback_selectors() == [
        'Flange.top.edge_15',
        'Flange.top.edge_16',
        'Flange.top.edge_17',
        'Flange.top.edge_20',
    ]


@pytest.mark.occ
def test_lifting_eye_fallback_index_names_equal_geometric_pick(monkeypatch):
    """#3293 follow-up (a): example fallback selectors equal the geometric pick.

    Fails on 0fdac16c: compared the pick to a copied 4-name tuple, so
    changing ``edge_20`` to ``edge_18`` in the example still passed.

    RootFillet consumes those four edges, so the pick is on the
    pre-fillet solid (rollback to HoistBore). The fallback branch is
    forced via the OCC-unavailable reason so this stays valid after
    the empty-pick-with-OCC gate.
    """
    require_occ_and_gmsh()
    from kenforma.geometry.face import NamedFace
    from kenforma.geometry.hashing import part_geometry_hash

    fallback_names = _example_fallback_selectors()
    result = KenformaRunner().run(str(LIFTING_EYE))
    assert result.errors == [], result.errors
    part = result.part
    finished_hash = part_geometry_hash(part)
    finished_vol = _lifting_eye_volume_mm3(part)
    fillet = part.get_feature('RootFillet')
    assert sorted(fillet.params['selectors']) == sorted(fallback_names)
    part.rollback_to('HoistBore', record=False)
    picked = _geometric_flange_top_footprint(part)
    picked_ids = [edge.identifier for edge in picked]
    assert len(picked_ids) == 4, picked_ids
    assert sorted(picked_ids) == sorted(fallback_names)
    for name in fallback_names:
        edge = part.named_edge(name)
        assert edge.identifier == name
        assert edge.identifier in picked_ids
    part.clear_rollback(record=False)
    assert part_geometry_hash(part) == finished_hash
    assert _lifting_eye_volume_mm3(part) == pytest.approx(finished_vol)

    monkeypatch.setattr(
        NamedFace,
        'edges_unavailable_reason',
        lambda self: (
            'OpenCASCADE is not available in this environment, so '
            'edges cannot be enumerated — the same part will '
            'report edges on a tier that has it'
        ),
    )
    forced = KenformaRunner().run(str(LIFTING_EYE))
    assert forced.errors == [], forced.errors
    forced_names = forced.part.get_feature('RootFillet').params['selectors']
    assert sorted(forced_names) == sorted(picked_ids)
    assert part_geometry_hash(forced.part) == finished_hash
    assert _lifting_eye_volume_mm3(forced.part) == pytest.approx(finished_vol)


@pytest.mark.occ
def test_lifting_eye_empty_pick_with_occ_fails_loudly(monkeypatch):
    """OCC present + empty Flange.top.edges must not use the index fallback."""
    require_occ_and_gmsh()
    from kenforma.geometry.face import NamedFace

    real = NamedFace._resolve_edges

    def empty_on_flange_top(self):
        if self.identifier == 'Flange.top':
            return []
        return real(self)

    monkeypatch.setattr(NamedFace, '_resolve_edges', empty_on_flange_top)
    result = KenformaRunner().run(str(LIFTING_EYE))
    blob = '\n'.join([result.exception or '', *(result.errors or [])])
    assert 'OpenCASCADE is present but Flange.top has no edges' in blob
    assert result.success is False


@pytest.mark.occ
def test_lifting_eye_aliases_map_to_nonempty_sidesets(tmp_path):
    require_occ_and_gmsh()
    deck = LIFTING_DECK.read_text(encoding='utf-8')
    for name in LIFTING_SIDESETS:
        assert name in deck
    result = KenformaRunner().run(str(LIFTING_EYE))
    assert result.errors == [], result.errors
    part = result.part
    from kenforma.fem.mesh import _area_m2
    import math
    bolt_r = 0.0045
    bore_r = 0.010
    bolt_area = 2.0 * math.pi * bolt_r * 0.006
    bore_area = 2.0 * math.pi * bore_r * 0.022
    for name in ('bolt_1', 'bolt_2', 'bolt_3', 'bolt_4'):
        occs = tuple(part.named_face(name).occ_faces() or ())
        assert occs, name
        assert _area_m2(occs) == pytest.approx(bolt_area, rel=1e-3), name
    hoist_occs = tuple(part.named_face('hoist_bore').occ_faces() or ())
    assert hoist_occs
    assert _area_m2(hoist_occs) == pytest.approx(bore_area, rel=1e-3)
    from kenforma.fem.mesh import _prefer_required_names, prepare
    sideset_names = {
        face.identifier: face.display_name for face in part.named_faces()
    }
    preferred = _prefer_required_names(
        prepare(part, sideset_names), list(LIFTING_SIDESETS),
    )
    by_alias = {group.name: group for group in preferred.groups}
    assert by_alias['hoist_bore'].area_m2 == pytest.approx(bore_area, rel=1e-3)
    assert _occ_faces_match(by_alias['hoist_bore'].occ_faces, hoist_occs)
    for name in ('bolt_1', 'bolt_2', 'bolt_3', 'bolt_4'):
        assert by_alias[name].area_m2 == pytest.approx(bolt_area, rel=1e-3)
        assert _occ_faces_match(
            by_alias[name].occ_faces,
            tuple(part.named_face(name).occ_faces() or ()),
        )
    mesh = StudyMesh(
        part,
        size=6.0 * mm,
        order=2,
        boundaries=list(LIFTING_SIDESETS),
    )
    report = mesh.write(tmp_path / 'lifting_eye.msh')
    for name in LIFTING_SIDESETS:
        assert report.sidesets.get(name, 0) > 0, name
    assert report.min_sicn >= MIN_SICN, (
        f'min SICN={report.min_sicn} (floor {MIN_SICN})'
    )
    parsed = read_msh(report.path)
    for x, y, z in _sideset_node_coords(parsed, 'mount_face'):
        assert z == pytest.approx(0.0, abs=2.0e-4), (x, y, z)
    # Four Ø9 mm plate holes along Z, vs the Ø20 mm hoist bore along Y.
    # A centroid-nearest tie would stamp both coaxial families onto
    # one alias; each sideset must stay on its own cylinder.
    bolt_r = 0.0045
    bore_r = 0.010
    bore_z = 0.022
    bolt_xy = {
        'bolt_1': (-0.042, -0.026),
        'bolt_2': (0.042, -0.026),
        'bolt_3': (-0.042, 0.026),
        'bolt_4': (0.042, 0.026),
    }
    for name, (cx, cy) in bolt_xy.items():
        for x, y, z in _sideset_node_coords(parsed, name):
            radius = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            assert radius == pytest.approx(bolt_r, rel=0.08, abs=4.0e-4), (
                name, x, y, z
            )
            hoist = (x * x + (z - bore_z) ** 2) ** 0.5
            assert abs(hoist - bore_r) > 0.003, (name, x, y, z)
        expected = 2.0 * 3.141592653589793 * bolt_r * 0.006
        assert _sideset_area_m2(parsed, name) == pytest.approx(
            expected, rel=0.35,
        ), name
    for x, y, z in _sideset_node_coords(parsed, 'hoist_bore'):
        hoist = (x * x + (z - bore_z) ** 2) ** 0.5
        assert hoist == pytest.approx(bore_r, rel=0.08, abs=6.0e-4), (x, y, z)
        for cx, cy in bolt_xy.values():
            radius = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            assert abs(radius - bolt_r) > 0.002, (x, y, z)
    expected_bore = 2.0 * 3.141592653589793 * bore_r * 0.022
    assert _sideset_area_m2(parsed, 'hoist_bore') == pytest.approx(
        expected_bore, rel=0.35,
    )
    # Mid-edge nodes on the bore and bolt walls sit on the B-rep, not
    # the chord. Gmsh type-11 order is checked on the planar box.


@pytest.mark.occ
def test_fillet_is_not_named_with_the_adjacent_face(tmp_path):
    """A fillet next to a named face must stay off that sideset.

    The old nearest-centroid pass stamped the fillet onto the face
    whose centre it sat near. The area gate compares the alias OCC
    area to the mapped sideset; a fillet would blow that ratio.
    """
    require_occ_and_gmsh()
    from kenforma.fem.mesh import _area_m2

    size_mm, radius_mm = 20.0, 3.0
    part = _box(size_mm=size_mm)
    part.fillet(part.named_face('Block.top'), radius=radius_mm * mm, name='TopRound')
    top = part.named_face('Block.top')
    occs = tuple(top.occ_faces() or ())
    assert occs, 'filleted Block.top must stay an active face'
    expected = _area_m2(occs)
    unfilleted = (size_mm * 0.001) ** 2
    assert expected < unfilleted * 0.85, (
        'Block.top area should shrink after the edge fillet'
    )
    report = StudyMesh(
        part, size=4.0 * mm, order=2, boundaries=['Block.top'],
    ).write(tmp_path / 'fillet.msh')
    parsed = read_msh(report.path)
    got = _sideset_area_m2(parsed, 'Block.top')
    assert got == pytest.approx(expected, rel=0.12)
    assert got < unfilleted * 0.85


@pytest.mark.occ
def test_prepare_refuses_two_solids_and_an_invalid_brep(monkeypatch):
    pytest.importorskip(
        'OCC.Core.BRep', reason='pythonocc-core required to mesh a part',
    )
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt
    from kenforma.fem.mesh import _require_one_valid_solid

    a = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Solid()
    b = BRepPrimAPI_MakeBox(gp_Pnt(20.0, 0.0, 0.0), 10.0, 10.0, 10.0).Solid()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, a)
    builder.Add(compound, b)
    with pytest.raises(ValueError) as exc:
        _require_one_valid_solid(compound)
    assert str(exc.value) == not_one_solid(2)
    assert _require_one_valid_solid(a).IsSame(a)

    import OCC.Core.BRepCheck as brepcheck

    class _Invalid:
        def __init__(self, shape):
            pass

        def IsValid(self):
            return False

    monkeypatch.setattr(brepcheck, 'BRepCheck_Analyzer', _Invalid)
    with pytest.raises(ValueError) as invalid:
        _require_one_valid_solid(a)
    assert str(invalid.value) == INVALID_BREP


class _FakeFace:
    def __init__(self, key):
        self.key = key

    def IsSame(self, other):
        return self.key == other.key


def test_prefer_required_names_keeps_each_alias_on_its_own_faces():
    from kenforma.fem.mesh import BoundFace, Prepared, _prefer_required_names

    a = _FakeFace('bolt')
    b = _FakeFace('bore')
    prepared = Prepared(
        shape=None,
        solids=(),
        groups=(
            BoundFace('bolt_1', 'Bolt1.wall', (a,), 1.0e-4),
            BoundFace('hoist_bore', 'HoistBore.wall', (b,), 2.0e-4),
            BoundFace('other', 'Other.side', (_FakeFace('x'),), 3.0e-4),
        ),
        areas={'Bolt1.wall': 1.0e-4, 'HoistBore.wall': 2.0e-4},
        default_mesh_size=0.001,
    )
    out = _prefer_required_names(prepared, ['bolt_1', 'hoist_bore'])
    by = {group.name: group for group in out.groups}
    assert set(by) == {'bolt_1', 'hoist_bore'}
    assert by['bolt_1'].occ_faces[0] is a
    assert by['hoist_bore'].occ_faces[0] is b
    assert by['bolt_1'].area_m2 == 1.0e-4
    assert by['hoist_bore'].area_m2 == 2.0e-4


def test_prefer_required_names_overlapping_aliases_keep_own_area():
    """Coaxial named groups keep their own faces and area.

    Distinct OCC faces (inner vs outer wall) must not borrow a
    neighbour's area. Sharing one OCC face is a refusal (S8).
    """
    from kenforma.fem.mesh import BoundFace, Prepared, _prefer_required_names

    inner = _FakeFace('inner')
    outer = _FakeFace('outer')
    prepared = Prepared(
        shape=None,
        solids=(),
        groups=(
            BoundFace('outer', 'Tube.outer', (outer,), 4.0e-4),
            BoundFace('bore', 'Tube.inner', (inner,), 2.0e-4),
        ),
        areas={'Tube.outer': 4.0e-4, 'Tube.inner': 2.0e-4},
        default_mesh_size=0.001,
    )
    out = _prefer_required_names(prepared, ['bore', 'outer'])
    by = {group.name: group for group in out.groups}
    assert by['bore'].identifier == 'Tube.inner'
    assert by['outer'].identifier == 'Tube.outer'
    assert by['bore'].occ_faces[0] is inner
    assert by['outer'].occ_faces[0] is outer
    assert by['bore'].area_m2 == 2.0e-4
    assert by['outer'].area_m2 == 4.0e-4


def test_prefer_required_names_breaks_ties_by_identifier_not_insert_order():
    from kenforma.fem.mesh import BoundFace, Prepared, _prefer_required_names

    face = _FakeFace('wall')
    first = BoundFace('bore', 'zzz.wall', (face,), 1.0e-4)
    second = BoundFace('bore', 'aaa.wall', (face,), 2.0e-4)
    prepared = Prepared(
        shape=None,
        solids=(),
        groups=(first, second),
        areas={'zzz.wall': 1.0e-4, 'aaa.wall': 2.0e-4},
        default_mesh_size=0.001,
    )
    out = _prefer_required_names(prepared, ['bore'])
    assert len(out.groups) == 1
    assert out.groups[0].identifier == 'aaa.wall'
    assert out.groups[0].area_m2 == 2.0e-4
    reversed_prep = Prepared(
        shape=None,
        solids=(),
        groups=(second, first),
        areas={'zzz.wall': 1.0e-4, 'aaa.wall': 2.0e-4},
        default_mesh_size=0.001,
    )
    again = _prefer_required_names(reversed_prep, ['bore'])
    assert again.groups[0].identifier == 'aaa.wall'
    assert again.groups[0].area_m2 == 2.0e-4


@pytest.mark.occ
def test_prefer_required_names_refuses_distinct_face_sets():
    """Fails on 747ee92d: same alias, two face sets, picked by identifier."""
    from kenforma.fem.mesh import BoundFace, Prepared, _prefer_required_names

    prepared = Prepared(
        shape=None,
        solids=(),
        groups=(
            BoundFace('bore', 'zzz.wall', (_FakeFace('a'),), 1.0e-4),
            BoundFace('bore', 'aaa.wall', (_FakeFace('b'),), 2.0e-4),
        ),
        areas={'zzz.wall': 1.0e-4, 'aaa.wall': 2.0e-4},
        default_mesh_size=0.001,
    )
    with pytest.raises(RuntimeError) as exc:
        _prefer_required_names(prepared, ['bore'])
    assert 'distinct face sets' in str(exc.value)


@pytest.mark.occ
def test_prefer_required_names_refuses_shared_face():
    """Fails on 747ee92d: two aliases on one OCC face were kept."""
    from kenforma.fem.mesh import BoundFace, Prepared, _prefer_required_names

    shared = _FakeFace('axis')
    prepared = Prepared(
        shape=None,
        solids=(),
        groups=(
            BoundFace('outer', 'Tube.outer', (shared,), 4.0e-4),
            BoundFace('bore', 'Tube.inner', (shared,), 2.0e-4),
        ),
        areas={'Tube.outer': 4.0e-4, 'Tube.inner': 2.0e-4},
        default_mesh_size=0.001,
    )
    with pytest.raises(RuntimeError) as exc:
        _prefer_required_names(prepared, ['bore', 'outer'])
    assert 'share an OCC face' in str(exc.value)


@pytest.mark.occ
def test_occ_area_tol_accepts_5e_5_and_refuses_2e_4():
    """Fails on 747ee92d: the group-area gate was 1e-6, the matcher 1e-4."""
    from kenforma.fem.mesh import _OCC_AREA_REL_TOL, _areas_match

    assert _OCC_AREA_REL_TOL == 1.0e-4
    assert _areas_match(1.0 + 5.0e-5, 1.0)
    assert not _areas_match(1.0 + 2.0e-4, 1.0)


def test_sideset_area_mismatch_raises():
    from kenforma.fem.mesh import StudyMeshReport, _require_sidesets

    report = StudyMeshReport(
        path=Path('unused.msh'),
        format='gmsh22',
        order=2,
        size_m=0.005,
        n_nodes=3,
        n_volume=1,
        sidesets={'mount': 1},
    )
    parsed = {
        'nodes': {1: (0.0, 0.0, 0.0), 2: (1.0, 0.0, 0.0), 3: (0.0, 1.0, 0.0)},
        'physical': {2: (2, 'mount')},
        'elements': [{'type': 2, 'tags': [2], 'nodes': [1, 2, 3]}],
        'sidesets': {'mount': 1},
        'n_volume': 1,
    }
    with pytest.raises(RuntimeError) as exc:
        _require_sidesets(report, ['mount'], {'mount': 2.0}, parsed)
    assert str(exc.value) == sideset_area_mismatch('mount', 0.5, 2.0)
