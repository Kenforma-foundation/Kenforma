"""
tests/test_starfighter.py
=========================
The showcase assembly: examples/starfighter.kenforma and the four part
files it inserts.

What is worth testing about a demonstration file is that the thing it
demonstrates is true. The file's claim is that **one** parameter —
``S_FOIL_ANGLE`` — opens and closes all four wings, and that the mates
hold at every value of it. So the tests here run the whole model at two
angles and measure where the wings actually ended up, rather than
asserting that the file parses.

Two traps this file exists to stay clear of:

* **The warm-start cache is keyed on the assembly's name.** Running the
  same assembly twice with different parameters would warm-start the
  second solve from the first one's answer. Every variant built here
  gets its own name, which is why ``_build`` rewrites the name along
  with the angle.
* **The angles are read back from the transforms, not from the source.**
  Asserting that ``S_FOIL_ANGLE = 30`` appears in the file would pass
  whether or not anything moved.

Pure Python — no OpenCASCADE and no GPU — apart from the clash
pin, which is marked ``occ``. The solve is the sparse backend,
which is numpy and scipy.

Run with:
    pytest tests/test_starfighter.py -v
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from kenforma.runner import KenformaRunner
from tests.clash_pins import STARFIGHTER_CLASHES


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES  = REPO_ROOT / 'examples'

PARTS = ['starfighter_fuselage', 'starfighter_wing',
         'starfighter_engine', 'starfighter_cannon']

#: Closed and open, the two poses the file's header describes.
CLOSED_DEG = 0.0
OPEN_DEG   = 30.0


# ── Building the model at a chosen S-foil angle ──────────────────────────────

def _build(tmp_path: Path, angle_deg: float, tag: str):
    """Run the assembly with ``S_FOIL_ANGLE`` set to ``angle_deg``.

    The five files are copied into ``tmp_path`` because the assembly
    resolves its inserts relative to its own directory (``base_path``),
    so a rewritten copy has to sit beside rewritten parts — even though
    only the assembly changes.

    ``tag`` renames the assembly. The solver's warm-start cache is keyed
    on the name, so two variants sharing one would let the second solve
    start from the first's answer: the poses under test would then
    depend on the order the tests ran in.
    """
    for stem in PARTS:
        shutil.copy(EXAMPLES / f'{stem}.kenforma', tmp_path)

    source = (EXAMPLES / 'starfighter.kenforma').read_text(encoding='utf-8')
    assert 'S_FOIL_ANGLE = 30.0 * degree' in source, (
        'the parameter this test drives has been renamed or reformatted')
    assert "name='starfighter'" in source

    source = source.replace('S_FOIL_ANGLE = 30.0 * degree',
                            f'S_FOIL_ANGLE = {angle_deg} * degree')
    source = source.replace("name='starfighter'", f"name='starfighter_{tag}'")

    path = tmp_path / 'starfighter.kenforma'
    path.write_text(source, encoding='utf-8')

    result = KenformaRunner().run(str(path))
    assert result.errors == [], result.errors
    return result


def _span_azimuth_deg(instance) -> float:
    """Where a wing points, in degrees, read off its transform.

    The wing's local +X is its span (the part file's header fixes that),
    so the first column of the rotation is the span direction in world
    coordinates.
    """
    span = instance.transform[:3, 0]
    return math.degrees(math.atan2(span[1], span[0])) % 360.0


def _wings(result):
    return [i for i in result.assembly.instances if i.name.startswith('wing_')]


@pytest.fixture(scope='module')
def closed(tmp_path_factory):
    return _build(tmp_path_factory.mktemp('closed'), CLOSED_DEG, 'closed')


@pytest.fixture(scope='module')
def opened(tmp_path_factory):
    return _build(tmp_path_factory.mktemp('open'), OPEN_DEG, 'open')


# ── The parts ────────────────────────────────────────────────────────────────

class TestEachPartBuildsClean:

    @pytest.mark.parametrize('stem', PARTS)
    def test_it_runs(self, stem):
        result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
        assert result.errors == []
        assert result.part is not None

    @pytest.mark.parametrize('stem', PARTS)
    def test_it_warns_about_nothing(self, stem):
        """A showcase that ships warnings teaches the warnings.

        The build-order warning is the one this caught: the fuselage's
        cuts were declared before the wing pads, so the pads refilled
        them. The runner was right and the file was wrong.
        """
        result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
        assert result.warnings == []

    @pytest.mark.parametrize('stem', PARTS)
    def test_it_is_uncontrolled(self, stem):
        from kenforma.runner import Classification
        result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
        assert result.classification is Classification.UNCONTROLLED

    def test_the_fuselage_names_four_wing_roots(self):
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma')).part
        aliases = part.aliases()
        assert {f'WingRoot_{i}' for i in range(4)} <= set(aliases)

    def test_each_wing_root_alias_is_an_active_face(self):
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma')).part
        for i in range(4):
            face = part.named_face(f'WingRoot_{i}')
            assert face.status.name == 'ACTIVE'

    def test_the_wing_declares_its_datum_frame(self):
        """The drawings seat asked for these in #95: a position frame on
        the wing sheet has nothing to reference without them.

        Declared on the *part* rather than in a .kendraw, which is the
        D5.1 rule — two drawings of one wing must not be able to
        disagree about which face is datum A.
        """
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        assert set(part.datums) == {'A', 'B'}

    def test_datum_a_is_the_root_rib(self):
        """The face that lands on the fuselage pad. Primary because
        locating the wing against the hull is what everything else on
        the panel follows from — and it is the same face the assembly
        mates, so the drawing and the model agree about what holds the
        part."""
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        assert part.datums['A'].face_id == part.aliases()['WingRoot']
        assert part.datums['A'].kind == 'plane'

    def test_datum_b_is_the_lower_panel_face(self):
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        assert part.datums['B'].face_id == 'Panel.bottom'
        assert part.datums['B'].kind == 'plane'

    def test_both_datum_faces_are_active(self):
        """A datum on a face a later feature consumed is a drawing that
        references nothing; D5.1 raises for it, and this says the wing
        does not rely on that."""
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        for letter in ('A', 'B'):
            face = part.named_face(part.datums[letter].face_id)
            assert face.status.name == 'ACTIVE', letter

    def test_the_datums_do_not_move_the_geometry_hash(self):
        """A datum letter is an annotation, not geometry. The hash's
        contract is that it moves when and only when the evaluated
        geometry does, so declaring A and B must leave it alone.

        The literal below is not the one PR #114 pinned. The fidelity
        pass changed the planform and added the strake, so the wing's
        geometry genuinely moved and the pin moved with it — which is
        the pin working, not the pin being in the way. It moved again
        for a naming-only INTERIOR mark (``Strake.bottom``); the
        solid is unchanged. What this asserts is unchanged: that the
        datums are declared and the hash is exactly what the evaluated
        tree produces, so a later change that folded the datum table
        into the hash would still have to be deliberate.
        """
        from kenforma.geometry import part_geometry_hash

        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        assert part.datums                      # they are declared
        assert part_geometry_hash(part) == (
            'sha256:855aa032715cda4b72e09a7cc1a868502'
            '92833621899de53c074a0d9f03330a6')

    def test_the_wing_names_its_root_and_hinge(self):
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        assert {'WingRoot', 'WingTip', 'HingeBoss', 'HingeBore'} <= set(
            part.aliases())


# ── The assembly, at both poses ──────────────────────────────────────────────

class TestItSolvesAtBothPoses:

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_the_solve_converges(self, tag, closed, opened):
        result = {'closed': closed, 'opened': opened}[tag]
        solve = result.assembly_solve_result
        assert solve is not None
        assert solve.converged, solve.message

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_every_mate_is_satisfied(self, tag, closed, opened):
        """Not the RMS — each mate on its own.

        An RMS under tolerance can hide one mate an order of magnitude
        out while twenty-seven others sit at zero, and the one that is
        out would be the wing hanging off the ship.
        """
        result = {'closed': closed, 'opened': opened}[tag]
        residuals = result.assembly_solve_result.residuals
        assert residuals, 'the solver reported no per-mate residuals'
        worst = max(residuals.items(), key=lambda kv: abs(kv[1]))
        assert abs(worst[1]) < 1e-6, worst

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_it_is_the_whole_ship(self, tag, closed, opened):
        result = {'closed': closed, 'opened': opened}[tag]
        assembly = result.assembly
        assert assembly.n_instances == 13      # hull + 4 + 4 + 4
        assert assembly.n_mates == 28          # 3 per wing, 2 each per pod

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_the_file_gets_the_backend_it_asked_for(self, tag, closed, opened):
        """The file says ``backend='sparse'`` and the runner re-solves
        after executing it. If that re-solve fell back to the default,
        this model would take about eleven seconds instead of ten
        milliseconds and nothing else in the suite would notice."""
        result = {'closed': closed, 'opened': opened}[tag]
        assert result.assembly_solve_result.gradient_backend == 'sparse-lm'


# ── The one parameter actually drives the wings ──────────────────────────────

class TestTheSFoilAngleOpensTheWings:
    """The claim in the file's header, measured off the transforms.

    Wing i sits at ``pad_i + sign_i * (45 - S)`` degrees, pads at
    0/90/180/270 and signs alternating. So:

        S = 0    ->  45, 45, 225, 225   two pairs, each folded together
        S = 30   ->  15, 75, 195, 255   opened by 30 degrees a side
    """

    def test_closed_puts_the_wings_in_two_pairs(self, closed):
        azimuths = sorted(round(_span_azimuth_deg(w), 6)
                          for w in _wings(closed))
        assert azimuths == pytest.approx([45.0, 45.0, 225.0, 225.0], abs=1e-6)

    def test_open_spreads_them(self, opened):
        azimuths = sorted(round(_span_azimuth_deg(w), 6)
                          for w in _wings(opened))
        assert azimuths == pytest.approx([15.0, 75.0, 195.0, 255.0], abs=1e-6)

    def test_a_pair_is_flat_when_closed(self, closed):
        """The two wings of a pair point the same way — that is what
        'closed' means, and it is the state a plain angle mate cannot
        tell apart from 'open' if the sign convention is wrong."""
        by_name = {w.name: w for w in _wings(closed)}
        assert (_span_azimuth_deg(by_name['wing_0'])
                == pytest.approx(_span_azimuth_deg(by_name['wing_1']),
                                 abs=1e-6))

    def test_each_wing_moved_by_the_s_foil_angle(self, closed, opened):
        """Every wing swings exactly S_FOIL_ANGLE, and the pairs swing
        opposite ways — one parameter, four wings, two directions."""
        a = {w.name: _span_azimuth_deg(w) for w in _wings(closed)}
        b = {w.name: _span_azimuth_deg(w) for w in _wings(opened)}
        for name in a:
            delta = (b[name] - a[name] + 180.0) % 360.0 - 180.0
            assert abs(delta) == pytest.approx(OPEN_DEG, abs=1e-6), name
        assert (b['wing_0'] - a['wing_0']) * (b['wing_1'] - a['wing_1']) < 0

    def test_the_hull_does_not_move(self, closed, opened):
        for result in (closed, opened):
            hull = [i for i in result.assembly.instances
                    if i.name == 'hull'][0]
            assert np.allclose(hull.transform, np.eye(4), atol=1e-12)


# ── What rides on the wings rides with them ──────────────────────────────────

class TestThePodsFollowTheirWing:

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_each_pod_keeps_its_wings_heading(self, tag, closed, opened):
        """An engine or cannon that stayed behind when the wing swung
        would still satisfy its own two mates in isolation. This is the
        assertion that says the chain held."""
        result = {'closed': closed, 'opened': opened}[tag]
        by_name = {i.name: i for i in result.assembly.instances}
        for i in range(4):
            wing = _span_azimuth_deg(by_name[f'wing_{i}'])
            for kind in ('engine', 'cannon'):
                pod = _span_azimuth_deg(by_name[f'{kind}_{i}'])
                assert pod == pytest.approx(wing, abs=1e-6), f'{kind}_{i}'

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_every_pod_axis_stays_fore_and_aft(self, tag, closed, opened):
        """The engines and cannons point along the ship however the
        wings are folded — they are mounted on the hinge's own axis."""
        result = {'closed': closed, 'opened': opened}[tag]
        for inst in result.assembly.instances:
            if not inst.name.startswith(('engine_', 'cannon_')):
                continue
            axis = inst.transform[:3, 2]
            assert axis == pytest.approx([0.0, 0.0, 1.0], abs=1e-9), inst.name

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_the_cannons_are_further_out_than_the_engines(self, tag,
                                                          closed, opened):
        result = {'closed': closed, 'opened': opened}[tag]
        by_name = {i.name: i for i in result.assembly.instances}
        for i in range(4):
            def radius(n):
                t = by_name[n].transform[:3, 3]
                return math.hypot(t[0], t[1])
            assert radius(f'cannon_{i}') > radius(f'engine_{i}')


# ── The root never leaves the pad ────────────────────────────────────────────

class TestTheHingeHolds:
    """The point of hinging about a line that lies *on* the pad: the
    wing root sits on its mounting face at every S-foil angle. If the
    hinge had been put on the ship's centreline instead, the roots would
    swing off the hull as the wings opened and the assembly would still
    solve — the mates would just be describing a different machine."""

    @staticmethod
    def _pad(result):
        """The pad's own box, read off the hull the assembly inserted.

        Read rather than written down: the assembly derives the hinge
        from this, so a test carrying its own copy of 3.05 inches would
        pass for the wrong reason the moment the hull changed.
        """
        hull = [i for i in result.assembly.instances if i.name == 'hull'][0]
        return hull.part.feature_bbox_si(hull.part.get_feature('RootPad'))

    @staticmethod
    def _boss_centre(result):
        wing = _wings(result)[0].part
        lo, hi = wing.feature_bbox_si(wing.get_feature('Boss'))
        panel_lo, panel_hi = wing.feature_bbox_si(wing.get_feature('Panel'))
        return np.array([(lo[0] + hi[0]) / 2,
                         (panel_hi[1] - panel_lo[1]) / 2, 0.0, 1.0])

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_each_wing_root_sits_on_the_hull(self, tag, closed, opened):
        result = {'closed': closed, 'opened': opened}[tag]
        by_name = {i.name: i for i in result.assembly.instances}
        r_hinge = self._pad(result)[1][1]        # pad face radius
        boss_local = self._boss_centre(result)
        for i in range(4):
            hinge = (by_name[f'wing_{i}'].transform @ boss_local)[:3]
            assert math.hypot(hinge[0], hinge[1]) == pytest.approx(
                r_hinge, abs=1e-9), f'wing_{i} left its pad'

    @pytest.mark.parametrize('tag', ['closed', 'opened'])
    def test_the_hinges_are_at_one_station(self, tag, closed, opened):
        result = {'closed': closed, 'opened': opened}[tag]
        lo, hi = self._pad(result)
        pad_z = (lo[2] + hi[2]) / 2
        for wing in _wings(result):
            assert wing.transform[2, 3] == pytest.approx(pad_z, abs=1e-9)


# ── What the clash check is supposed to report ───────────────────────────────

#: Both poses. The wing root sits inside its pad; that overlap is the
#: example's known interference. An engine or a cannon here is a
#: modelling error — the lip used to cut the panel, and a nacelle
#: inboard of the strake cuts the neighbour when the wings close.
#: The pairs are ``tests.clash_pins.STARFIGHTER_CLASHES``.
_ROOT_INTERFERENCE = {tuple(sorted(pair)) for pair in STARFIGHTER_CLASHES}


@pytest.mark.occ
class TestTheClashPairs:
    """``Assembly.clashes()`` at the two poses the header describes.

    The pairs themselves, not the count. Every one is a root inside
    its pad (``distance_si`` 0). No engine×wing pair, and no cannon.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    @staticmethod
    def _pairs(result):
        hits = result.assembly.clashes()
        assert {c.distance_si for c in hits} == {0.0}
        return {(c.a, c.b) for c in hits}

    def test_open_is_the_four_roots(self, opened):
        assert self._pairs(opened) == _ROOT_INTERFERENCE

    def test_closed_is_the_four_roots(self, closed):
        """Closed, engine_1 used to cut wing_0's strake. The nacelle
        now sits outboard of that strake, so the pair is gone."""
        assert self._pairs(closed) == _ROOT_INTERFERENCE


#: 1e-9 m³ is 1 mm³. The lip overlap was about 452 mm³ and the closed
#: strake cut about 738 mm³. A boolean of two clear solids is 0.
_VOLUME_TOL_M3 = 1e-9
_MIN_ENGINE_GAP_MM = 2.0
_PLACED_SOLIDS = {}


def _placed_pods_and_wings(result):
    """Each engine, cannon and wing solid, placed once per assembly.

    ``_placed_solid`` is the clash check's own placement (millimetres).
    There is no public placed-solid helper. The cache is keyed on the
    result so both poses reuse the solid across the pairs.
    """
    key = id(result)
    solids = _PLACED_SOLIDS.get(key)
    if solids is not None:
        return solids
    from kenforma.assembly.clash import _placed_solid

    local = {}
    solids = {}
    for inst in result.assembly.instances:
        if inst.part is None:
            continue
        if inst.name.startswith(('engine_', 'cannon_', 'wing_')):
            solids[inst.name] = _placed_solid(inst, local)
    _PLACED_SOLIDS[key] = solids
    return solids


def _common_volume_mm3(solid_a, solid_b):
    """Exact common volume, mm³. Disjoint boxes are 0 with no boolean.

    That shortcut is the bounding-box theorem, not the clash grid: if
    the boxes miss, the solids share no point.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.assembly.clash import _bnd, _overlap

    if _overlap(_bnd(solid_a), _bnd(solid_b)) is None:
        return 0.0
    op = BRepAlgoAPI_Common(solid_a, solid_b)
    op.Build()
    props = GProp_GProps()
    brepgprop.VolumeProperties(op.Shape(), props)
    return float(props.Mass())


@pytest.mark.occ
class TestPodsDoNotCutTheWings:
    """Common volume of every pod against every wing, at both poses.

    ``Assembly.clashes()`` samples a grid and can miss a real overlap.
    This boolean does not. Each engine must also stand at least 2 mm
    off every wing, including the neighbour it faces when the wings
    close.
    """

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for clash')

    def test_open_pods_are_clear_of_every_wing(self, opened):
        self._assert_clear(opened)

    def test_closed_pods_are_clear_of_every_wing(self, closed):
        self._assert_clear(closed)

    @staticmethod
    def _assert_clear(result):
        import time

        from kenforma.assembly.clash import _boundary_distance_mm

        started = time.perf_counter()
        solids = _placed_pods_and_wings(result)
        overlaps = []
        for kind in ('engine', 'cannon'):
            for i in range(4):
                for j in range(4):
                    a, b = f'{kind}_{i}', f'wing_{j}'
                    mm3 = _common_volume_mm3(solids[a], solids[b])
                    if abs(mm3) / 1e9 > _VOLUME_TOL_M3:
                        overlaps.append(
                            f'{a} x {b}: common volume {mm3:.6g} mm^3')
        assert overlaps == [], '\n'.join(overlaps)

        closest = None
        for i in range(4):
            for j in range(4):
                a, b = f'engine_{i}', f'wing_{j}'
                gap = _boundary_distance_mm(solids[a], solids[b])
                if closest is None or gap < closest[0]:
                    closest = (gap, a, b)
        gap, a, b = closest
        assert gap >= _MIN_ENGINE_GAP_MM, (
            f'closest engine x wing is {a} x {b} at {gap:.6g} mm')
        elapsed = time.perf_counter() - started
        print(f'pod clearance {elapsed:.2f}s')


# ── Nothing about the parts is written down twice ────────────────────────────

class TestTheAssemblyReadsThePartsRatherThanRepeatingThem:
    """The file's other claim: every dimension the placement needs is
    read back off the inserted parts, so editing a part file moves the
    assembly with it.

    The way an assembly usually gets this wrong is by carrying its own
    copy of a part's numbers — a .kenforma file is executed, not
    imported, so there is nothing to import them from and copying is
    the obvious thing to do. These tests change a part and check the
    ship followed.
    """

    def _rebuilt(self, tmp_path, part_file, old, new, tag):
        for stem in PARTS:
            shutil.copy(EXAMPLES / f'{stem}.kenforma', tmp_path)
        target = tmp_path / part_file
        source = target.read_text(encoding='utf-8')
        assert old in source, (part_file, old)
        target.write_text(source.replace(old, new), encoding='utf-8')

        assembly = (EXAMPLES / 'starfighter.kenforma').read_text(encoding='utf-8').replace(
            "name='starfighter'", f"name='starfighter_{tag}'")
        path = tmp_path / 'starfighter.kenforma'
        path.write_text(assembly, encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors
        return result

    def test_a_wider_hull_moves_the_wings_out(self, tmp_path, opened):
        """R_BODY lives in the fuselage file and nowhere else. Widen the
        hull and the hinge radius, and therefore every wing, moves."""
        wide = self._rebuilt(tmp_path, 'starfighter_fuselage.kenforma',
                             'R_BODY      =  2.60 * inch',
                             'R_BODY      =  3.40 * inch', 'wide')
        assert wide.assembly_solve_result.converged

        def hinge_radius(result):
            hull = [i for i in result.assembly.instances
                    if i.name == 'hull'][0]
            lo, hi = hull.part.feature_bbox_si(hull.part.get_feature('RootPad'))
            return hi[1]

        from kenforma.units import inch, meter

        grew = hinge_radius(wide) - hinge_radius(opened)
        assert grew == pytest.approx(
            float((0.80 * inch).to(meter).magnitude), abs=1e-9)

        def root_radius(result, i):
            by_name = {x.name: x for x in result.assembly.instances}
            wing = by_name[f'wing_{i}'].part
            lo, hi = wing.feature_bbox_si(wing.get_feature('Boss'))
            panel_lo, panel_hi = wing.feature_bbox_si(wing.get_feature('Panel'))
            boss = np.array([(lo[0] + hi[0]) / 2,
                             (panel_hi[1] - panel_lo[1]) / 2, 0.0, 1.0])
            p = (by_name[f'wing_{i}'].transform @ boss)[:3]
            return math.hypot(p[0], p[1])

        for i in range(4):
            assert root_radius(wide, i) == pytest.approx(
                hinge_radius(wide), abs=1e-9), i

    def test_a_longer_wing_carries_its_cannon_further_out(self, tmp_path,
                                                          opened):
        """The pods ride at a fraction of the span, so lengthening the
        wing takes them with it rather than leaving them mid-panel."""
        long_wing = self._rebuilt(tmp_path, 'starfighter_wing.kenforma',
                                  'SPAN        = 16.00 * inch',
                                  'SPAN        = 24.00 * inch', 'longspan')
        assert long_wing.assembly_solve_result.converged

        def cannon_radius(result):
            inst = [i for i in result.assembly.instances
                    if i.name == 'cannon_0'][0]
            t = inst.transform[:3, 3]
            return math.hypot(t[0], t[1])

        assert cannon_radius(long_wing) > cannon_radius(opened) + 0.15

    def test_a_sixth_pad_grows_a_sixth_wing(self, tmp_path):
        """The claim in the file's header, and the sharpest test of it.

        The wing count is the number of ``WingRoot_`` aliases the hull
        declares. Pattern six pads instead of four and the assembly
        inserts six wings, six engines and six cannons and mates them
        all — with no edit to starfighter.kenforma. Asserting that the
        source contains the right expression would not have caught the
        version of this file that read the count from the hull and then
        built ``range(4)`` wings anyway.
        """
        six = self._rebuilt(tmp_path, 'starfighter_fuselage.kenforma',
                            'N_WINGS      = 4', 'N_WINGS      = 6', 'six')
        assert six.assembly.n_instances == 19      # hull + 6 + 6 + 6
        assert six.assembly.n_mates == 42          # 3 per wing, 2 per pod
        assert six.assembly_solve_result.converged
        assert max(abs(v) for v
                   in six.assembly_solve_result.residuals.values()) < 1e-6

    def test_the_four_wing_ship_is_still_four(self):
        """The other direction: the shipped file has not silently become
        a different ship."""
        hull = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma')).part
        assert sum(1 for a in hull.aliases()
                   if a.startswith('WingRoot_')) == 4


# ── It stays a demonstration ─────────────────────────────────────────────────

class TestItStaysCheapEnoughToDemo:

    @pytest.mark.timing
    def test_the_assembly_builds_quickly(self, tmp_path):
        """The brief's own requirement: a few seconds, not a coffee.

        A coarse budget, generous against a loaded shared runner: this
        builds in well under a second here. It is deliberately *not*
        the guard for the backend regression, because the cost of that
        regression depends on whether JAX is installed — about eleven
        seconds with it, under two without — so no single threshold
        catches it everywhere. ``test_the_file_gets_the_backend_it_
        asked_for`` is the precise guard; this one only says the
        showcase has not quietly become something nobody will sit
        through.
        """
        import time

        start = time.perf_counter()
        _build(tmp_path, OPEN_DEG, 'timing')
        assert time.perf_counter() - start < 10.0

    def test_the_feature_count_stays_modest(self):
        """A showcase is read, not just rendered."""
        for stem in PARTS:
            part = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma')).part
            assert len(part._features) <= 14, stem


# ── The runner reads the file for what it is ─────────────────────────────────

class TestAnAssemblyFileIsNotAPartFile:
    """``RunResult.part`` must be None for the assembly.

    The runner falls back to "any Part in the namespace" when a part
    file names its variable something other than ``part``. This file
    reads geometry off the parts it inserts, so before that fallback
    learned to stand down for assembly files, the starfighter was
    reported as producing whichever Part it had bound — an assembly and
    a part at once, which the examples sweep and the geometry-hash
    table both then believed.
    """

    def test_the_assembly_reports_no_part(self):
        result = KenformaRunner().run(str(EXAMPLES / 'starfighter.kenforma'))
        assert result.assembly is not None
        assert result.part is None

    def test_a_part_file_still_reports_its_part(self):
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma'))
        assert result.part is not None
        assert result.assembly is None

    def test_a_part_under_another_name_is_still_found(self, tmp_path):
        """The fallback the exception above is carved out of, still
        working for the case it exists for."""
        path = tmp_path / 'oddly_named.kenforma'
        path.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.units import UnitSystem, inch\n'
            'from kenforma.part import Part, Material\n'
            "units = UnitSystem('inch', 'degree')\n"
            "widget = Part(name='widget', units=units, "
            'material=Material.steel())\n'
            "@widget.sketch(widget.XY_plane, name='sk')\n"
            'def sk(s):\n'
            '    s.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),\n'
            "                (1 * inch, 1 * inch)], name='o')\n"
            '    return s\n'
            "widget.extrude(sk, depth=0.2 * inch, name='Body')\n"
        , encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors
        assert result.part is not None
        assert result.part.name == 'widget'
