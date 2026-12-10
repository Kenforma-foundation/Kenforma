"""
tests/test_step_foreign_roundtrip.py
===================================
Backlog 12c — foreign STEP import, Kenforma export, reimport.

12a (#2510) is the licence-clean NIST corpus and manifest.
12b (#2527) is the named-error import path. This file takes each
readable corpus entry through ``Part.import_step``, Kenforma's
existing ``export_step`` (default ``pmi=False``), and a second
``import_step``, then checks that the second hop keeps:

- volume and surface area (relative 1e-6), including first-hop
  volume and area against the 12a manifest
- face count
- a topology digest from ``kenforma.geometry.hashing`` that
  folds D1 name/status/provenance **and** ``_import_name_keys``
  ``key[:4]`` (area, x, y, z ranks — the four primary ranks,
  not the seven tie-break ranks and not the exact-float
  suffix). ``part_geometry_hash`` still folds the STEP file
  digest and therefore moves on any re-export. Imported-part
  hashes include face identifiers; ``s1_naming`` is not in the
  feature digest.
- S1 face names (kind + versioned geometric sort, never native
  roles). New-import writers emit ``s1_naming=2``.
- hop-1 / hop-2 faces paired by S1 name: same surface kind,
  area within rel 1e-6, centroid within 1e-3 mm. That pairing
  is the name-swap guard. Naming clusters area (rel 1e-6) and
  each centroid axis (1e-6 × bbox diagonal) so a re-export
  cannot swap near-equal faces.
- XCAF per-face colours: no corpus file carries them; the
  colour tests only check that none are invented
- PMI, when the corpus file carries dimensional / tolerance /
  datum entities

A property that the default writer does not emit, or that consume
does not reconstruct from NIST style/PMI entities, is a strict
xfail, not a writer or API change. Unreadable manifest entries
are not round-tripped. No new public API.

Each hop runs in a fresh spawn process, one corpus file at a
time. The 300 s occ timeout is that one hop, not the whole
corpus: a module fixture that ``pool.map``s every file in a
reused four-worker pool charges all of them to the first test
and, when xdist splits the group, to every worker that received
a case. CAF documents live on
``XCAFApp_Application.GetApplication()``; a reused hop worker
keeps them, so a later ``caf_color_table_has_entries`` can walk
leftover labels or hang. The file is still pinned to one
xdist worker via ``xdist_group('step_12c')``. OCC classes are
marked ``occ``; the manifest class is not.
"""

from __future__ import annotations

import hashlib
import json
import re
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import pytest

from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION, _d1_face_line
from kenforma.geometry.step_import import (
    S1_NAMING_CURRENT,
    _ImportFaceRecord,
    _bbox_diagonal_mm,
    _import_name_keys,
    hash_step_bytes,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


pytestmark = pytest.mark.xdist_group('step_12c')

CORPUS = Path(__file__).parent / 'data' / 'step_corpus'
MANIFEST_PATH = CORPUS / 'manifest.json'
FEATURE_NAME = 'Imported'

VOLUME_AREA_REL = 1e-6
FACE_CENTROID_ABS_MM = 1e-3

IMPORT_NAME = re.compile(
    r'^[A-Za-z_][A-Za-z0-9_]*\.'
    r'(plane|cylinder|cone|sphere|torus|bezier|bspline|'
    r'revolution|extrusion|offset|other)_\d+$'
)

_PMI_MARKERS = (
    b'GEOMETRIC_TOLERANCE',
    b'DIMENSIONAL_LOCATION',
    b'DIMENSIONAL_SIZE',
    b'FLATNESS_TOLERANCE',
    b'POSITION_TOLERANCE',
)
_COLOUR_MARKER = b'COLOUR_RGB'

def _pairing_param(entry):
    """Parametrize one corpus file by its STEP name."""
    return pytest.param(entry, id=entry['file'])


def _manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding='utf-8'))


def _entries() -> list[dict]:
    return _manifest()['files']


def _ok_entries() -> list[dict]:
    return [entry for entry in _entries() if entry['status'] == 'ok']


def _ids(entry: dict) -> str:
    return entry['file']


def _close_rel(actual: float, expected: float, tol: float) -> bool:
    scale = max(abs(actual), abs(expected))
    if scale == 0.0:
        return actual == expected
    return abs(actual - expected) <= tol * scale


def _s1_names(part):
    return [face.identifier for face in part.named_faces()]


def _align_face_records(face_records: dict, bbox_diag: float) -> dict:
    """Per-name kind plus the four primary ranks of ``_import_name_keys``.

    The hop digest folds ``key[:4]`` (area, x, y, z ranks) — not the
    seven tie-break ranks and not the exact-float suffix. That is
    exactly what the namer's docstring says the digest folds.
    """
    by_kind: dict[str, list[str]] = {}
    for name, record in face_records.items():
        by_kind.setdefault(record['kind'], []).append(name)
    out = {}
    for kind, names in by_kind.items():
        records = [
            _ImportFaceRecord(
                kind=kind,
                area=float(face_records[name]['area']),
                centroid=tuple(face_records[name]['centroid']),
                normal=tuple(face_records[name]['normal']),
                bbox_min=tuple(face_records[name]['bbox_min']),
                convex=float(face_records[name]['convex']),
                tag=name,
            )
            for name in names
        ]
        keys = _import_name_keys(records, bbox_diag)
        for name, key in zip(names, keys):
            out[name] = {
                'kind': kind,
                'key': tuple(int(key[i]) for i in range(4)),
            }
    return out


def _geom_line(name: str, record: dict) -> str:
    """One digest line: S1 name plus the full v2 primary geometry key."""
    key = ','.join(str(part) for part in record['key'])
    return f"{name}|{record['kind']}|key={key}"


def _topology_hash(part, face_records: dict, bbox_diag: float) -> str:
    """D1 face lines plus the full v2 primary naming key per face.

    ``part_geometry_hash`` folds the import node's ``content_hash``,
    so a re-export is a new part hash even when the B-rep and the
    S1 names match. The digest folds ``_import_name_keys``
    ``key[:4]`` (area, x, y, z ranks) — the four primary ranks,
    not the seven tie-break ranks and not the exact-float
    suffix. Hop residual moves those last bits without
    renaming. Per-name pairing is the swap guard (kind, area
    rel 1e-6, centroid 1e-3 mm).
    """
    aligned = _align_face_records(face_records, bbox_diag)
    lines = [f'v{GEOMETRY_HASH_VERSION}']
    lines.extend(sorted(_d1_face_line(face) for face in part.named_faces()))
    lines.extend(sorted(
        _geom_line(name, record) for name, record in aligned.items()
    ))
    digest = hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()
    return f'sha256:{digest}'


def _centroid_dist(left, right) -> float:
    return (
        (left[0] - right[0]) ** 2
        + (left[1] - right[1]) ** 2
        + (left[2] - right[2]) ** 2
    ) ** 0.5


def _pairing_mismatches(first_faces: dict, second_faces: dict) -> list[str]:
    """S1 names whose hop-2 kind / area / centroid do not match hop-1."""
    mismatches = []
    names = set(first_faces) | set(second_faces)
    for name in sorted(names):
        if name not in first_faces or name not in second_faces:
            mismatches.append(name)
            continue
        want, got = first_faces[name], second_faces[name]
        if got['kind'] != want['kind']:
            mismatches.append(name)
            continue
        if not _close_rel(got['area'], want['area'], VOLUME_AREA_REL):
            mismatches.append(name)
            continue
        if _centroid_dist(want['centroid'], got['centroid']) > FACE_CENTROID_ABS_MM:
            mismatches.append(name)
    return mismatches


def _colour_map(part) -> dict:
    return {
        face.identifier: face.color
        for face in part.named_faces()
        if face.color is not None
    }


def _plus_minus_tuple(band):
    if band is None:
        return None
    return (float(band.plus), float(band.minus))


def _pmi_snapshot(part) -> tuple:
    dimensions = tuple(sorted(
        (
            dim.kind.name,
            tuple(dim.face_ids),
            None if dim.nominal is None else float(dim.nominal),
            _plus_minus_tuple(dim.plus_minus),
        )
        for dim in part.dimensions
    ))
    tolerances = tuple(sorted(
        (
            getattr(tol.characteristic, 'name', str(tol.characteristic)),
            tol.face_id,
            None if getattr(tol, 'zone', None) is None
            else float(getattr(tol.zone, 'value', 0.0)),
        )
        for tol in part.tolerances
    ))
    datums = tuple(sorted(
        (letter, getattr(datum, 'face_id', None) or str(datum))
        for letter, datum in part.datums.items()
    ))
    return dimensions, tolerances, datums


def _file_carries_colour(path: Path) -> bool:
    return _COLOUR_MARKER in path.read_bytes()


def _file_carries_pmi(path: Path) -> bool:
    data = path.read_bytes()
    return any(marker in data for marker in _PMI_MARKERS)


def _make_part(name='roundtrip'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _import_only(path, name=FEATURE_NAME):
    part = _make_part(name.lower())
    node = part.import_step(path, name=name, s1_naming=S1_NAMING_CURRENT)
    return part, node


def _measure(part, node):
    """Volume, area, face count, and per-S1-name surface records."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.geometry.step_import import (
        _cylinder_convex_sign,
        _face_tie_break_key,
        face_sort_key,
        iter_faces,
        named_import_face_pairs,
        read_step_for_node,
        surface_kind_name,
    )

    shape, _n_roots, _path, _digest = read_step_for_node(part, node)
    volume = GProp_GProps()
    area = GProp_GProps()
    brepgprop.VolumeProperties(shape, volume)
    brepgprop.SurfaceProperties(shape, area)
    faces = {}
    for name, occ_face in named_import_face_pairs(
            shape, node.name, node=node):
        kind = surface_kind_name(occ_face)
        face_area, cx, cy, cz = face_sort_key(occ_face)
        nx, ny, nz, xmin, ymin, zmin = _face_tie_break_key(occ_face)
        convex = (
            _cylinder_convex_sign(occ_face) if kind == 'cylinder' else 0.0
        )
        faces[name] = {
            'kind': kind,
            'area': float(face_area),
            'centroid': (float(cx), float(cy), float(cz)),
            'normal': (float(nx), float(ny), float(nz)),
            'bbox_min': (float(xmin), float(ymin), float(zmin)),
            'convex': float(convex),
        }
    return (
        float(volume.Mass()),
        float(area.Mass()),
        len(iter_faces(shape)),
        faces,
        _bbox_diagonal_mm(shape),
    )


def _snapshot_part(part, node, path):
    from kenforma.geometry import part_geometry_hash

    volume, area, n_faces, faces, bbox_diag = _measure(part, node)
    return {
        'volume': volume,
        'area': area,
        'n_faces': n_faces,
        'names': _s1_names(part),
        'faces': faces,
        'topology': _topology_hash(part, faces, bbox_diag),
        'part_hash': part_geometry_hash(part),
        'content_hash': node.params['content_hash'],
        'file_hash': hash_step_bytes(Path(path).read_bytes()),
        'colours': _colour_map(part),
        'pmi': _pmi_snapshot(part),
    }


def _hop_one(job: dict) -> dict:
    """One import → export_step → reimport. Runs in a worker process."""
    from kenforma.export.step import export_step
    from kenforma.geometry.step_color_consume import caf_color_table_has_entries

    source = Path(job['source'])
    exported = Path(job['exported'])
    # Probe the source before import/export write CAF onto the
    # process-global XCAF application. A probe after export_step
    # can walk leftover labels from the writer.
    has_colour_rgb = _file_carries_colour(source)
    has_xcaf_face_colour = caf_color_table_has_entries(source)
    has_pmi_entities = _file_carries_pmi(source)
    first, first_node = _import_only(source)
    result = export_step(first, exported)
    if not result.success:
        return {
            'file': job['file'],
            'export_ok': False,
            'export_errors': list(result.errors),
        }
    second, second_node = _import_only(exported)
    return {
        'file': job['file'],
        'export_ok': True,
        'export_errors': [],
        'face_count': job['face_count'],
        'has_colour_rgb': has_colour_rgb,
        'has_xcaf_face_colour': has_xcaf_face_colour,
        'has_pmi_entities': has_pmi_entities,
        'first': _snapshot_part(first, first_node, source),
        'second': _snapshot_part(second, second_node, exported),
    }


def _hop_job(entry: dict, out: Path) -> dict:
    source = CORPUS / entry['file']
    return {
        'file': entry['file'],
        'source': str(source),
        'exported': str(out / f'{source.stem}.roundtrip.step'),
        'face_count': entry['face_count'],
    }


def _hop_isolated(job: dict) -> dict:
    """One hop in a fresh spawn process.

    CAF documents live on ``XCAFApp_Application.GetApplication()``.
    A reused pool worker keeps those documents, so a later hop's
    colour probe can walk leftover labels or hang past the 300 s
    occ timeout. A new executor per hop drops that singleton.
    """
    with ProcessPoolExecutor(
        max_workers=1,
        mp_context=get_context('spawn'),
    ) as pool:
        return pool.submit(_hop_one, job).result()


class _CorpusHops:
    """Lazy per-file hops. One file per test's 300 s budget."""

    def __init__(self, out: Path):
        self._out = out
        self._rows: dict[str, dict] = {}
        self._entries = {entry['file']: entry for entry in _ok_entries()}

    def __getitem__(self, filename: str) -> dict:
        row = self._rows.get(filename)
        if row is not None:
            return row
        row = _hop_isolated(_hop_job(self._entries[filename], self._out))
        assert row.get('export_ok'), (
            f"{row.get('file')}: export_step failed: "
            f"{row.get('export_errors')}"
        )
        self._rows[filename] = row
        return row

    def values(self):
        for name in self._entries:
            self[name]
        return tuple(self._rows[name] for name in self._entries)


# ── Manifest (no OpenCASCADE; not marked occ) ────────────────────────────────


class TestForeignRoundTripManifest:
    """The 12c hop list is the 12a/12b readable corpus, nothing else."""

    def test_ok_entries_are_the_readable_corpus(self):
        listed = [_ids(entry) for entry in _ok_entries()]
        assert listed
        assert len(listed) == len(set(listed))
        for name in listed:
            path = CORPUS / name
            assert path.is_file()
            assert hash_step_bytes(path.read_bytes()).startswith('sha256:')
        unread = [
            entry['file'] for entry in _entries()
            if entry['status'] != 'ok'
        ]
        assert unread
        assert set(listed).isdisjoint(unread)

    def test_hops_are_one_file_in_a_fresh_process(self):
        """The 300 s occ timeout is one hop, not a four-wide corpus map."""
        hop = Path(__file__).read_text(encoding='utf-8').split(
            '# ── Manifest')[0]
        assert 'def _hop_isolated(' in hop
        assert 'class _CorpusHops:' in hop
        assert 'max_workers=1' in hop
        assert 'pool.map(_hop_one' not in hop
        assert '_HOP_POOL_WORKERS' not in hop

    def test_colour_probe_runs_before_export(self):
        hop = Path(__file__).read_text(encoding='utf-8').split(
            'def _hop_one(')[1].split('def _hop_job(')[0]
        assert hop.find('caf_color_table_has_entries(source)') < hop.find(
            'export_step(')

    def test_ap242_file_is_the_pmi_carrier(self):
        ap242 = CORPUS / 'nist_ctc_01_asme1_ap242-e1.stp'
        assert _file_carries_pmi(ap242)
        geometry_only = [
            entry['file'] for entry in _ok_entries()
            if entry['file'] != ap242.name
        ]
        for name in geometry_only:
            assert not _file_carries_pmi(CORPUS / name), name


# ── OCC: one import → export → reimport per readable file ────────────────────


@pytest.fixture(scope='module')
def corpus_hops(tmp_path_factory):
    """First import, Kenforma re-export, second import, per requested file.

    Hops are lazy: a parametrized test pays for one corpus file inside
    its own 300 s occ timeout. Each hop is a fresh spawn process so
    the CAF application singleton cannot leak labels across files.
    Snapshots are plain dicts so the parent does not re-evaluate.
    """
    pytest.importorskip(
        'OCC.Core',
        reason='pythonocc-core required for foreign STEP round-trip',
    )
    return _CorpusHops(tmp_path_factory.mktemp('step_12c'))


@pytest.mark.occ
class TestForeignRoundTripGeometry:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for foreign STEP round-trip',
        )

    @pytest.mark.parametrize('entry', _ok_entries(), ids=_ids)
    def test_volume_area_faces_hash_and_s1_names(self, corpus_hops, entry):
        hop = corpus_hops[entry['file']]
        first, second = hop['first'], hop['second']

        assert first['n_faces'] == entry['face_count'], entry['file']
        assert second['n_faces'] == first['n_faces'], (
            f"{entry['file']}: face count {first['n_faces']} → "
            f"{second['n_faces']}"
        )
        assert _close_rel(first['volume'], entry['volume'], VOLUME_AREA_REL), (
            f"{entry['file']}: first-hop volume {first['volume']} != "
            f"manifest {entry['volume']}"
        )
        assert _close_rel(first['area'], entry['area'], VOLUME_AREA_REL), (
            f"{entry['file']}: first-hop area {first['area']} != "
            f"manifest {entry['area']}"
        )
        assert _close_rel(second['volume'], first['volume'], VOLUME_AREA_REL), (
            f"{entry['file']}: volume {first['volume']} → {second['volume']}"
        )
        assert _close_rel(second['area'], first['area'], VOLUME_AREA_REL), (
            f"{entry['file']}: area {first['area']} → {second['area']}"
        )

        assert first['names'], entry['file']
        assert all(IMPORT_NAME.match(name) for name in first['names']), (
            first['names']
        )
        assert all(name.startswith(f'{FEATURE_NAME}.') for name in first['names'])
        assert first['names'] == second['names'], entry['file']
        assert len(first['names']) == first['n_faces'], entry['file']
        assert set(first['faces']) == set(first['names']), entry['file']
        assert first['topology'].startswith('sha256:')
        assert first['part_hash'] != second['part_hash']
        assert first['content_hash'] == first['file_hash']
        assert second['content_hash'] == second['file_hash']

    @pytest.mark.parametrize('entry', [_pairing_param(e) for e in _ok_entries()])
    def test_faces_pair_by_s1_name(self, corpus_hops, entry):
        """Hop-1 and hop-2 faces of one S1 name keep kind, area, centroid.

        The topology digest folds those measured surfaces, so it
        matches only when this pairing does.
        """
        hop = corpus_hops[entry['file']]
        mismatches = _pairing_mismatches(
            hop['first']['faces'], hop['second']['faces'],
        )
        assert mismatches == [], (
            f"{entry['file']}: S1 name pairing drifted on {mismatches}"
        )
        assert hop['first']['topology'] == hop['second']['topology'], (
            entry['file']
        )


@pytest.mark.occ
class TestForeignRoundTripColours:
    """No corpus file carries XCAF face-level colours.

    These tests only check that the hop invents none. NIST
    ``COLOUR_RGB`` is product/style: ``GetColor`` on the SOLID
    label matches every face, so consume skips it.
    """

    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for foreign STEP round-trip',
        )

    @pytest.mark.parametrize('entry', _ok_entries(), ids=_ids)
    def test_xcaf_colours(self, corpus_hops, entry):
        """No face colours are invented; the corpus has none to keep."""
        hop = corpus_hops[entry['file']]
        first, second = hop['first']['colours'], hop['second']['colours']
        assert hop['has_xcaf_face_colour'] is False, entry['file']
        assert first == {}
        assert second == {}

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "NIST COLOUR_RGB is product/style: GetColor on the SOLID "
            "label matches every face, so consume skips it and paints "
            "no S1 name. Keeping those styles would need a writer/"
            "consume change."
        ),
    )
    def test_nist_colour_rgb_is_xcaf_face_colour(self):
        """Source probe only — a full corpus hop would spend the 300 s budget."""
        from kenforma.geometry.step_color_consume import caf_color_table_has_entries

        carriers = [
            CORPUS / entry['file']
            for entry in _ok_entries()
            if _file_carries_colour(CORPUS / entry['file'])
        ]
        assert carriers
        assert any(caf_color_table_has_entries(path) for path in carriers)


@pytest.mark.occ
class TestForeignRoundTripPmi:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core',
            reason='pythonocc-core required for foreign STEP round-trip',
        )

    @pytest.mark.parametrize(
        'entry',
        [entry for entry in _ok_entries() if not _file_carries_pmi(
            CORPUS / entry['file']
        )],
        ids=_ids,
    )
    def test_geometry_only_file_invents_no_pmi(self, corpus_hops, entry):
        hop = corpus_hops[entry['file']]
        assert hop['first']['pmi'] == ((), (), ())
        assert hop['second']['pmi'] == ((), (), ())

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "NIST AP242 PMI is raw STEP tolerance/datum entities; "
            "Kenforma consume reads XCAF DimTol from pmi=True exports, "
            "and default export_step is pmi=False so a consumed table "
            "would not be rewritten."
        ),
    )
    @pytest.mark.parametrize(
        'entry',
        [entry for entry in _ok_entries() if _file_carries_pmi(
            CORPUS / entry['file']
        )],
        ids=_ids,
    )
    def test_file_pmi_survives_export_and_reimport(self, corpus_hops, entry):
        hop = corpus_hops[entry['file']]
        first, second = hop['first']['pmi'], hop['second']['pmi']
        assert first != ((), (), ()), (
            f"{entry['file']} carries PMI but import reconstructed none"
        )
        assert first == second, entry['file']
