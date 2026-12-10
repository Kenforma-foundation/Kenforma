"""
tests/test_l39_211_binding_pins.py
=================================
#4217 / l39_211 pins: binding predictions only.

(i) A polyline revolve's ``.lateral_N`` / ``.lateral`` names and
    predicted attrs stay byte-identical to main ``a0b6048f``.
(ii) A line+arc revolve keeps the ``.lateral`` name that existed on
    main and only *gains* a binding; new names are the indexed
    ``.lateral_N`` set. Nothing that bound on main rebinds differently
    (covered with (iii) on the shipped / fixture parts).
(iii) Existing saved part fixtures and shipped examples load with
    identical names and predicted attrs.

The gold file is ``tests/data/l39_211_main_binding_pins.json``.
None of those parts is a line+arc revolve — they are the profiles
that already bound on main, so a change to their names or predicted
kinds is a propagator / predictor regression, not this round's gain.

Pure Python; no OCC.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kenforma.drawing.binding.expected import expected_attrs
from kenforma.geometry import revolve_segments
from kenforma.geometry._propagation import _revolve_chain
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


ROOT = Path(__file__).resolve().parents[1]
GOLD_PATH = ROOT / 'tests' / 'data' / 'l39_211_main_binding_pins.json'
GOLD = json.loads(GOLD_PATH.read_text(encoding='utf-8'))

# On main a0b6048f a closed line+arc revolve was unreadable as a
# polyline, so the propagator emitted the single unindexed name.
MAIN_LINE_ARC_REVOLVE_NAMES = ('Hub.lateral',)


def _picture(part):
    rows = []
    for face in sorted(part.named_faces(), key=lambda f: f.identifier):
        attrs = expected_attrs(face, part)
        row = {'id': face.identifier, 'kind': attrs.get('kind')}
        for key in ('radius', 'half_angle', 'major_radius', 'minor_radius',
                    'outer_radius', 'axial_center'):
            if key in attrs and isinstance(attrs[key], (int, float)):
                row[key] = round(float(attrs[key]), 6)
        if 'apex' in attrs:
            row['apex'] = [round(float(c), 6) for c in attrs['apex']]
        if 'center' in attrs and isinstance(attrs['center'], tuple):
            row['center'] = [round(float(c), 6) for c in attrs['center']]
        rows.append(row)
    return rows


def _polyline_hub():
    part = Part(name='p', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())

    @part.sketch(part.XZ_plane, name='m')
    def m(sk):
        sk.polyline([(10 * mm, 0 * mm), (18 * mm, 0 * mm),
                     (18 * mm, -20 * mm), (70 * mm, -32 * mm),
                     (70 * mm, -40 * mm), (10 * mm, -40 * mm)], name='m')
        return sk
    part.revolve(m, axis=part.axis.Z, angle=360 * degree, name='Hub')
    return part


def _line_arc_hub():
    part = Part(name='h', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())
    rc = 58.25
    cz = -32.0 + rc

    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        import math
        cx = 70.0
        a0 = math.degrees(math.atan2(0.0 - cz, 18.0 - cx)) % 360.0
        p0 = sk.point(10 * mm, 0 * mm, name='P0')
        p1 = sk.point(18 * mm, 0 * mm, name='P1')
        p2 = sk.point(70 * mm, -32 * mm, name='P2')
        p3 = sk.point(70 * mm, -40 * mm, name='P3')
        p4 = sk.point(10 * mm, -40 * mm, name='P4')
        c = sk.point(cx * mm, cz * mm, name='C')
        sk.line(p0, p1, name='L0')
        sk.arc(c, rc * mm, a0 * degree, (270.0 - a0) * degree, name='A')
        sk.line(p2, p3, name='L2')
        sk.line(p3, p4, name='L3')
        sk.line(p4, p0, name='L4')
        return sk
    part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree,
                 name='Hub')
    return part


def _load_example(stem: str):
    result = KenformaRunner().run(str(ROOT / 'examples' / f'{stem}.kenforma'))
    assert result.part is not None, result.errors
    return result.part


# ── (i) polyline revolve, byte-identical to main ─────────────────────────────

class TestPinIPolylineRevolveUnchanged:
    def test_constructed_polyline_hub_names(self):
        names = [n.identifier for n in sorted(_polyline_hub().named_faces(),
                                              key=lambda f: f.identifier)
                 if n.identifier.startswith('Hub.lateral')]
        assert names == GOLD['polyline_hub_laterals']

    def test_constructed_polyline_hub_attrs(self):
        assert _picture(_polyline_hub()) == GOLD['polyline_hub']

    def test_polyline_segment_loop_is_still_the_main_walk(self):
        # Behavioural pin (#4224 Drawings FU3): a polyline revolve keeps
        # main's point walk, each segment ranked by its larger |x| in SI
        # metres, and never takes the line+arc chain walk.
        part = _polyline_hub()
        node = next(n for n in part._features if n.name == 'Hub')
        assert _revolve_chain(node, part) is None
        segs = revolve_segments(node, part)
        assert [i for i, _ in segs] == [0, 1, 2, 3, 4, 5]
        assert [r for _, r in segs] == pytest.approx(
            [0.018, 0.018, 0.070, 0.070, 0.070, 0.010], abs=1e-12)

    def test_line_arc_profile_takes_the_chain_walk(self):
        part = _line_arc_hub()
        node = next(n for n in part._features if n.name == 'Hub')
        chain = _revolve_chain(node, part)
        assert chain is not None
        assert [seg['kind'] for seg in chain].count('arc') == 1

    @pytest.mark.parametrize('stem', ['coffee_mug', 'nozzle',
                                      'turbopump_impeller'])
    def test_shipped_polyline_revolves(self, stem):
        part = _load_example(stem)
        names = [n.identifier for n in sorted(part.named_faces(),
                                              key=lambda f: f.identifier)]
        assert names == GOLD[stem]['names']
        assert _picture(part) == GOLD[stem]['rows']


# ── (ii) line+arc revolve: old name kept, only gains a binding ───────────────

class TestPinIILineArcRevolveGainsBinding:
    def test_main_name_survives_and_new_names_are_indexed_laterals(self):
        part = _line_arc_hub()
        hub = {n.identifier for n in part.named_faces()
               if n.identifier.startswith('Hub.')}
        assert set(MAIN_LINE_ARC_REVOLVE_NAMES) <= hub
        added = hub - set(MAIN_LINE_ARC_REVOLVE_NAMES)
        assert added == {f'Hub.lateral_{i}' for i in range(5)}

    def test_the_legacy_lateral_only_gains_a_binding(self):
        part = _line_arc_hub()
        attrs = expected_attrs(part.named_face('Hub.lateral'), part)
        assert attrs['kind'] not in ('unknown', 'nonexistent')
        assert 'reason' not in attrs

    def test_revolve_segments_returns_the_five_faces(self):
        part = _line_arc_hub()
        node = next(n for n in part._features if n.name == 'Hub')
        segs = revolve_segments(node, part)
        assert segs is not None
        assert [i for i, _r in segs] == [0, 1, 2, 3, 4]


# ── (iii) saved fixtures / examples load with identical bindings ──────────────

class TestPinIIISavedPartsUnchanged:
    @pytest.mark.parametrize('stem', [
        'bracket', 'coffee_mug', 'filleted_block', 'first_hour',
        'nozzle', 'open_box', 'turbopump_impeller',
    ])
    def test_example(self, stem):
        part = _load_example(stem)
        names = [n.identifier for n in sorted(part.named_faces(),
                                              key=lambda f: f.identifier)]
        assert names == GOLD[stem]['names']
        assert _picture(part) == GOLD[stem]['rows']

    def test_micro_turbojet_compressor_fixture(self):
        path = (ROOT / 'tests' / 'fixtures' / 'micro_turbojet'
                / 'micro_turbojet_compressor.kenforma')
        result = KenformaRunner().run(str(path))
        assert result.part is not None, result.errors
        names = [n.identifier for n in sorted(result.part.named_faces(),
                                              key=lambda f: f.identifier)]
        gold = GOLD['micro_turbojet_compressor']
        assert names == gold['names']
        assert _picture(result.part) == gold['rows']
