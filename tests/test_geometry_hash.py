"""
tests/test_geometry_hash.py
===========================
The full-part geometry hash, and the components it is composed from.

``docs/phase-d1-named-faces-design.md`` §C4 specified this and claimed
D1 produced it. Nothing did — ``geometry_hash`` was carried in three
modules and computed by none. ``kenforma/geometry/hashing.py`` is it.

The first class here is the reason the spec could not be followed
literally: §C4's canonical form is names, statuses and provenance, and
**a 10 mm extrude and a 25 mm extrude hash identically under it**. That
is measured rather than argued, because it is the load-bearing claim in
both the module docstring and the doc correction.

The rest is the four properties the hash has to have — determinism,
formatting-independence, sensitivity to a real dimension change, and
per-face components sharp enough for drawing relevance — plus the
shipped examples pinned, so a kernel change that moves geometry is
visible in a diff rather than only in a rendering.

Pure Python. Hashing must work on CI's tier with no OpenCASCADE, which
is exactly why it reads the feature tree rather than the B-rep.

Run with:
    pytest tests/test_geometry_hash.py -v
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import (
    GEOMETRY_HASH_VERSION,
    GeometryHashError,
    face_geometry_hash,
    feature_geometry_hash,
    geometry_hash_components,
    part_geometry_hash,
)
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES = REPO_ROOT / 'examples'


def _part(name: str = 'h') -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _slab(depth: float = 10.0, *, side: float = 20.0, name: str = 'Body'):
    part = _part()

    @part.sketch(part.XY_plane, name='o')
    def o(sk):
        sk.polyline([(0 * mm, 0 * mm), (side * mm, 0 * mm),
                     (side * mm, side * mm), (0 * mm, side * mm)], name='p')
        return sk

    part.extrude(o, depth=depth * mm, name=name)
    return part


#: A slab with a hole, as source, so the same model can be re-run from a
#: file with formatting changed.
SLAB_WITH_HOLE = textwrap.dedent('''
    from kenforma.units import UnitSystem, mm, degree
    from kenforma.part import Part, Material
    units = UnitSystem('mm', 'degree')
    part = Part(name='h', units=units, material=Material.aluminum())
    @part.sketch(part.XY_plane, name='o')
    def o(sk):
        sk.polyline([(0*mm,0*mm),(20*mm,0*mm),(20*mm,20*mm),(0*mm,20*mm)],
                    name='p')
        return sk
    part.extrude(o, depth=10*mm, name='Body')
    top = part.offset_plane(part.XY_plane, offset=10*mm)
    @part.sketch(top, name='h1')
    def h1(sk):
        sk.circle(sk.point(10*mm,10*mm,name='c'), RADIUS*mm, name='hc')
        return sk
    part.cut_extrude(h1, depth=10*mm, name='Hole')
''')


def _from_source(tmp_path, source: str, stem: str = 'p'):
    path = tmp_path / f'{stem}.kenforma'
    path.write_text(source, encoding='utf-8')
    result = KenformaRunner().run(str(path))
    assert result.errors == [], result.errors
    return result.part


# ── Why §C4 could not be followed literally ──────────────────────────────────

class TestTheSpecifiedFormCannotDetectAChange:
    """§C4's canonical form, implemented exactly as written.

    If this ever starts failing — that is, if the §C4 line starts
    distinguishing two different dimensions — then the extra geometry
    this module folds in is redundant and should be reconsidered. Until
    then it is the justification for departing from the spec, and the
    doc correction cites it.
    """

    @staticmethod
    def _c4_hash(part) -> str:
        lines = []
        for face in sorted(part._face_registry.all_faces(),
                           key=lambda f: f.identifier):
            provenance = ','.join(face.provenance or ())
            lines.append(f'{face.identifier}|{face.alias or ""}|'
                         f'{face.status.name}|{face.created_by}|'
                         f'provenance:[{provenance}]')
        return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()

    def test_two_different_depths_hash_the_same_under_it(self):
        assert self._c4_hash(_slab(10.0)) == self._c4_hash(_slab(25.0))

    def test_the_parts_really_are_different(self):
        """The control: they differ in the one way that matters."""
        a = _slab(10.0)._feature_index['Body'].params['depth_si']
        b = _slab(25.0)._feature_index['Body'].params['depth_si']
        assert a != b

    def test_and_the_hash_built_here_does_tell_them_apart(self):
        assert part_geometry_hash(_slab(10.0)) != part_geometry_hash(
            _slab(25.0))


# ── Determinism ──────────────────────────────────────────────────────────────

class TestItIsDeterministic:

    def test_the_same_part_twice_in_one_process(self):
        assert part_geometry_hash(_slab()) == part_geometry_hash(_slab())

    def test_across_two_interpreters(self):
        """The property that makes a pin worth storing.

        Runs this interpreter and, when a second one is available, a
        different one — the conda OCC environment on this machine, a
        different minor version if one happens to be installed there.
        A hash that depended on hash randomisation, dict order or float
        repr would diverge.

        The second interpreter is not present on CI, where the loop
        runs empty; there the same property is carried by the pinned
        table below (EXAMPLE_HASHES), checked against the same literals
        by every job that runs this file. Before 2026-09-07 that meant
        two interpreters, 3.11 and 3.12; Andrew's decision that day
        dropped hosted 3.11 and moved every gate but gitleaks onto the
        laptop's single 3.12 conda env, so this test now only ever
        proves cross-interpreter stability when a second env exists on
        whichever machine runs it. The conda run is the stronger check
        anyway, because it has OpenCASCADE: the hash comes out identical
        whether or not a B-rep was ever built.
        """
        script = textwrap.dedent(f'''
            import sys
            sys.path.insert(0, {str(REPO_ROOT)!r})
            from kenforma.runner import KenformaRunner
            from kenforma.geometry import part_geometry_hash
            r = KenformaRunner().run({str(EXAMPLES / "bracket.kenforma")!r})
            print(part_geometry_hash(r.part))
        ''')

        def run(executable):
            out = subprocess.run([executable, '-c', script],
                                 capture_output=True, text=True, timeout=300)
            assert out.returncode == 0, out.stderr[-2000:]
            return out.stdout.strip()

        mine = run(sys.executable)
        assert mine.startswith('sha256:')

        others = [p for p in (Path.home() / 'mf' / 'envs' / 'occ' / 'bin'
                              / 'python',)
                  if p.exists() and str(p) != sys.executable]
        for other in others:
            assert run(str(other)) == mine, other

    def test_python_hash_randomisation_does_not_reach_it(self):
        """Belt and braces on the test above: two runs of *this*
        interpreter with different PYTHONHASHSEED values."""
        script = textwrap.dedent(f'''
            import sys
            sys.path.insert(0, {str(REPO_ROOT)!r})
            from kenforma.runner import KenformaRunner
            from kenforma.geometry import part_geometry_hash
            r = KenformaRunner().run({str(EXAMPLES / "bracket.kenforma")!r})
            print(part_geometry_hash(r.part))
        ''')
        import os

        def run(seed):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            out = subprocess.run([sys.executable, '-c', script], env=env,
                                 capture_output=True, text=True, timeout=300)
            assert out.returncode == 0, out.stderr[-2000:]
            return out.stdout.strip()

        assert run('0') == run('12345')


# ── Insensitive to source formatting ─────────────────────────────────────────

class TestSourceFormattingDoesNotMoveIt:

    def test_whitespace_and_comments(self, tmp_path):
        plain = SLAB_WITH_HOLE.replace('RADIUS', '3')
        noisy = ('\n\n# a header comment\n'
                 + plain.replace('def o(sk):', 'def o( sk ):')
                        .replace("name='p')", "name='p')  # the outline")
                        .replace('part.extrude(', '\npart.extrude(')
                 + '\n\n# trailing\n')
        assert (part_geometry_hash(_from_source(tmp_path, plain, 'a'))
                == part_geometry_hash(_from_source(tmp_path, noisy, 'b')))

    def test_a_renamed_local_variable(self, tmp_path):
        plain = SLAB_WITH_HOLE.replace('RADIUS', '3')
        renamed = plain.replace('top = ', 'entry_face = ').replace(
            '@part.sketch(top,', '@part.sketch(entry_face,')
        assert (part_geometry_hash(_from_source(tmp_path, plain, 'a'))
                == part_geometry_hash(_from_source(tmp_path, renamed, 'b')))

    def test_the_file_hash_does_move_for_those(self, tmp_path):
        """The control, and the reason both hashes exist: a reformat is
        a file_hash change and not a geometry change."""
        plain = SLAB_WITH_HOLE.replace('RADIUS', '3')
        noisy = plain + '\n# trailing\n'
        assert (hashlib.sha256(plain.encode()).hexdigest()
                != hashlib.sha256(noisy.encode()).hexdigest())

    def test_the_same_part_in_two_files_hashes_the_same(self):
        """Shipped proof: bracket.kenforma and the bracket that
        engine_mount.kenforma inserts are one part, so one hash."""
        alone = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part
        assembly = KenformaRunner().run(
            str(EXAMPLES / 'engine_mount.kenforma')).assembly
        inserted = [i.part for i in assembly._instances
                    if i.part is not None and i.part.name == alone.name]
        assert inserted, 'engine_mount no longer inserts a bracket'
        assert part_geometry_hash(inserted[0]) == part_geometry_hash(alone)


# ── Sensitive to a real change ───────────────────────────────────────────────

class TestGeometryChangesMoveIt:

    def test_a_changed_depth(self):
        assert part_geometry_hash(_slab(10.0)) != part_geometry_hash(
            _slab(10.001))

    def test_a_changed_profile(self):
        assert part_geometry_hash(_slab(side=20.0)) != part_geometry_hash(
            _slab(side=20.5))

    def test_a_changed_hole_radius(self, tmp_path):
        a = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '3'), 'a')
        b = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '4'), 'b')
        assert part_geometry_hash(a) != part_geometry_hash(b)

    def test_a_renamed_feature(self):
        """Face identifiers derive from feature names, so a rename
        changes what a drawing has to reference. That is a change."""
        assert part_geometry_hash(_slab(name='Body')) != part_geometry_hash(
            _slab(name='Plate'))

    def test_a_sub_micron_change_is_still_seen(self):
        """A micron on a 20 mm part is six significant digits; the
        canonical form keeps twelve."""
        assert part_geometry_hash(_slab(10.0)) != part_geometry_hash(
            _slab(10.000001))

    def test_a_face_colour_does_not_move_the_hash(self):
        """Presentation. The solid did not move."""
        plain = _slab()
        painted = _slab()
        painted.named_face('Body.top').set_color((1.0, 0.0, 0.0))
        assert part_geometry_hash(plain) == part_geometry_hash(painted)
        assert (geometry_hash_components(plain)['faces']
                == geometry_hash_components(painted)['faces'])


# ── The components, and drawing relevance ────────────────────────────────────

class TestTheComponentsAnswerDrawingRelevance:
    """Andrew's decision: one hash for both uses. That works only if the
    per-face components are sharp enough to say *which* faces moved."""

    def test_a_hole_change_moves_only_the_holes_faces(self, tmp_path):
        a = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '3'), 'a')
        b = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '4'), 'b')
        fa = geometry_hash_components(a)['faces']
        fb = geometry_hash_components(b)['faces']
        moved = sorted(k for k in fa if fa[k] != fb.get(k))
        # One face, not two: the fixture's hole is cut 10 mm down from
        # the top of a 10 mm slab, so it goes clean through and has no
        # floor to name. It listed `Hole.bottom` until the propagator
        # stopped minting a `.bottom` for a through cut.
        assert moved == ['Hole.wall']

    def test_and_the_slabs_faces_are_untouched(self, tmp_path):
        a = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '3'), 'a')
        b = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '4'), 'b')
        fa = geometry_hash_components(a)['faces']
        fb = geometry_hash_components(b)['faces']
        kept = sorted(k for k in fa if fa[k] == fb.get(k))
        assert kept == ['Body.bottom', 'Body.side_0', 'Body.side_1',
                        'Body.side_2', 'Body.side_3', 'Body.top']

    def test_a_change_through_a_referenced_sketch_propagates(self, tmp_path):
        """The trap this nearly fell into: the hole's radius lives in
        the *sketch*, and the cut references it only by name. Without
        folding the referenced feature's hash in, the cut's own hash —
        and therefore its faces — would not move, and a drawing
        dimensioning ``Hole.wall`` would not be flagged."""
        a = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '3'), 'a')
        b = _from_source(tmp_path, SLAB_WITH_HOLE.replace('RADIUS', '4'), 'b')
        fa = geometry_hash_components(a)['features']
        fb = geometry_hash_components(b)['features']
        assert fa['h1'] != fb['h1']          # the sketch itself
        assert fa['Hole'] != fb['Hole']      # and the cut that uses it
        assert fa['Body'] == fb['Body']      # but not the unrelated slab

    def test_every_face_in_the_registry_has_a_component(self):
        part = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part
        faces = geometry_hash_components(part)['faces']
        assert set(faces) == {f.identifier
                              for f in part._face_registry.all_faces()}

    def test_a_retired_face_still_has_one(self):
        """A face that became REMOVED is a change a drawing referencing
        it needs to see, so it stays in the map."""
        part = KenformaRunner().run(str(EXAMPLES / 'volute_casing.kenforma')).part
        faces = geometry_hash_components(part)['faces']
        assert 'ScrollBody.side_142' in faces

    def test_the_total_is_a_function_of_the_components(self):
        """Not asserting the composition byte for byte — that is the
        implementation — but that two parts agreeing on every component
        agree on the total."""
        a, b = _slab(), _slab()
        assert geometry_hash_components(a) == geometry_hash_components(b)
        assert part_geometry_hash(a) == part_geometry_hash(b)


# ── The shipped examples, pinned ─────────────────────────────────────────────

#: Every Part the shipped examples build, with its geometry hash. An
#: example that builds a Part contributes one row under its stem; an
#: assembly example contributes one per instance, ``stem:instance``.
#:
#: Pinned so a kernel change that moves geometry shows up here as a diff
#: rather than only in a rendering nobody re-reads. Regenerate
#: deliberately when the move is intended, and say so in the PR body.
#:
#: **``sae_manifold`` moved on 2026-09-09**, deliberately: it gained an
#: R1/8 edge break on ``Block.bottom``, the first rounding on a shipped
#: part, so a drawing can hang a radius callout on something real. It
#: moved alone, which is worth noticing next to the note below — that
#: file is instanced nowhere else, while ``bracket`` would take four
#: other rows with it.
#:
#: **`mount_plate` moved on 2026-09-09, and the solid really changed.**
#: It patterns `Cut1` as `RowPattern`, then patterns `RowPattern` as
#: `BoltPattern`, and the evaluator used to warn *"seed feature has no
#: cached shape — pattern skipped"* and build nothing for the outer one.
#: The file asks for a 2 x 2 bolt pattern; the solid had **two** holes
#: and the registry named **three**. It now builds and names four, so
#: this row moves for the honest reason: two bolt holes that were never
#: there are there now. Five rows, because this is one plate placed five
#: ways — `mount_plate` itself, both `bolt_stack` plates,
#: `engine_mount:plate_1` and `rocker_arm:base_plate`. Measured in
#: `docs/pattern-mirror-audit-2026-09-09.md`.
#:
#: The repeated values are the point rather than an accident:
#: ``bracket``, ``angle_bracket:bracket_horiz`` and
#: ``angle_bracket:bracket_vert`` are one file placed three ways, and
#: they hash identically because a pose is not geometry. The
#: starfighter's four wings say the same thing four times over: they
#: sit at four different S-foil angles and share one hash with
#: ``starfighter_wing`` itself.
#:
#: The three ``oring_*`` rows moved once, for the o-ring gland role
#: names (`tests/test_oring_groove_role_names.py`). The hash composes
#: face **identifiers** as well as feature hashes, so a part that gains
#: a name is a part whose hash moves even though not one surface of it
#: changed — which is the property this table exists to have, and the
#: reason a naming-only change still has to be declared.
#:
#: Thirteen rows moved again for the through-cut floor: a cut that goes
#: clean through no longer names a `.bottom`, and every part with a
#: through hole therefore carries fewer face identifiers. Same mechanism
#: as the o-ring rows above — the hash composes identifiers — but in the
#: other direction, and the repeated values stayed repeated, which is
#: the pose-is-not-geometry property still holding across the change.
#:
#: Four more rows moved for the next standards-helper role names
#: (`tests/test_standards_helper_role_names.py`): `tapped_flange`,
#: `sae_manifold`, `b165_flange`, `b165_rtj_flange`. Same mechanism as
#: the o-ring rows — naming-only, the solids unchanged.
#: `m8_hex_bolt` moves in the `thread_bolt` pass that follows; naming-
#: only, the solid unchanged. No other shipped example calls
#: `thread_bolt`.
#:
#: Three rows move for the default ``thread_hand='right'`` stamp
#: (Wave 192): `tapped_flange`, `m8_hex_bolt`, `hole_plate`. Params-
#: only — the tap-drill bore / bolt shaft is unchanged. LH is
#: authoring / export / callout truth, not a second solid.
#:
#: Seven rows move for INTERIOR-at-fusion (`docs/fusion-interior-2026-09-13.md`):
#: `turbine_vane` (eighteen vane bottoms retire) and the six copies of
#: the same bolt (`bolt`, four `bolt_stack` bolts, `rocker_arm:push_rod`)
#: whose `ShankBody.top` retires under the hex head. Naming-only — the
#: solids are byte-for-byte the same. The six bolt rows still share one
#: hash, which is the pose-is-not-geometry property holding.
#:
#: Three rows move for the revolve-host sibling (Handle / RootPad
#: bottoms retire INTERIOR): `coffee_mug`, `starfighter_fuselage`,
#: and `starfighter:hull`. Naming-only. The hull and the standalone
#: fuselage still share one hash.
#:
#: Five wing rows move for the non-convex-host sibling (Strake.bottom
#: retires INTERIOR on the kinked planform): `starfighter_wing` and
#: the four assembly copies. Naming-only. They still share one hash.
#:
#: ``volute_casing`` moves once more: ``InletEye.bottom`` retires
#: REMOVED (circular cap inside ImpellerBore). Naming-only.
#:
#: Three new rows for the seat-E one-feature tutorials: ``cut_plate``,
#: ``filleted_block``, ``chamfered_block``. New parts, not a hash move.
#:
#: ``lifting_eye`` is a new row (Examples-seat tutorial part #1):
#: flange + lug host for the first linear-static FEM demo. New
#: part, not a hash move. The bolted pad-eye rebuild moves this
#: row on purpose. It moves again so the lug perimeter is one
#: band. It moves again so the lug is one extrude of the full
#: thickness, with the cheek break removed. It moves again so
#: the hoist bore is concentric with the crown and the four
#: bolts are plain M8 clearance holes. Names and the feature
#: tree are in the hash. It moves again on #3316: Bolt1–4 and
#: HoistBore drop phantom ``.bottom`` names once the Lug
#: ``sk.arc`` outline has a true-extent box. Volume unchanged.
#:
#: ``pipe_expansion_loop`` is a new row (Examples-seat tutorial):
#: NPS 2 Sch 40 in-plane rectangular expansion loop (4 × 90°
#: LR elbows), host for Path A (2D shell mid-surface) and
#: Path B (3D wall). Hash moves when the centerline is rebuilt.
#:
#: Two rows move for the through-clearance fix (#1496):
#: ``hole_plate`` and ``tapped_flange``. Params-only — the tap-drill
#: / clearance bore still clears the slab; the modelled cut is the
#: named depth plus 1 mm, not a half inch. No other shipped example
#: calls ``thread_hole(through=True)`` or ``hole(through=True)``.
#:
#: Those two rows move again for ISO metric tap drills (D - P shop
#: sizes): ``hole_plate`` M8 Ø7.0625 → Ø6.8, ``tapped_flange`` 4 × M6
#: Ø5.25 → Ø5.0. Smaller bores, larger solids. Re-pinned from a real
#: run; comment on each row.
#:
#: ``oring_endcap`` moves once more for the Wave 227 entry-plane
#: stamp (#1495): ``FaceGroove`` now records ``entry_direction``
#: on the axial face-seal cut. Params-only — housing / piston
#: radial glands do not take that key and stay put.
#:
#: ``oring_endcap``, ``oring_housing`` and ``oring_piston`` move on
#: #3911: stored ``groove_squeeze_pct`` follows ``100*(CS−L)/CS``
#: to one decimal (214 face 25.2, 214 radial 19.4). Params-only —
#: gland depth, width and edge radius are unchanged. Hashes from a
#: real KenformaRunner run, not hand-edited. ``groove_squeeze_pct``
#: stays in the hash; there is no exclusion.
#:
#: ``castle_dice_tower`` is the Examples-seat dense rebuild
#: host. Shelves, a 52 mm run, and a 24 mm gap move this row
#: on purpose. 177 geometry-changing features, joints as
#: independent cuts. Aluminum is a stand-in.
#:
#: ``castle_dice_tower`` moves again for ``InletChamfer``'s
#: ``later_features_ok`` flag. Params-only — crenel geometry
#: is unchanged. The flag is the opt-in because those cuts
#: reach the inlet seam.
#:
#: ``drilled_block`` is a new row (Examples backlog E1): a
#: 40 × 40 × 24 mm block with a Ø8 mm through-hole cut by
#: ``part.difference``. New part, not a hash move.
#:
#: ``first_hour`` moves because ``Boss.bottom`` is now INTERIOR
#: (union weld of the ``plane_from_face`` cap). Status only; the
#: solid is unchanged. Was
#: ``sha256:37790e53c1861e7eac6502523eadaec756eda54b3dfa48ded5399c644f823b01``.
EXAMPLE_HASHES = {
    'angle_bracket:bracket_horiz': 'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739',
    'angle_bracket:bracket_vert':  'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739',
    'b165_flange':                 'sha256:1cd0728e3c2c84b000dba7869bded7e96e90d51928d568e66749cc063cafcd79',  # re-pinned for l39_565: Class 150/300 RF overall length = B16.5-2020 Y + RF
    'b165_rtj_flange':             'sha256:188b3ba9a1cbac3f4ce9853aeba6f01dff5ca37928ca7b098215f1229a49e6d5',  # re-pinned for #3908: slip-on bore B per B16.5
    'bolt':                        'sha256:60fe7c35fed2a2fcdb6917360b999fc13ad5f505104f5ba2e77709fafe934ecf',
    'bolt_stack:plate_bottom':     'sha256:387f5fb56d483d4bf93983a1da335c2db9b8b37282d4c94305f525c17836ab8a',
    'bolt_stack:plate_top':        'sha256:387f5fb56d483d4bf93983a1da335c2db9b8b37282d4c94305f525c17836ab8a',
    'bolt_stack:bolt_1':           'sha256:60fe7c35fed2a2fcdb6917360b999fc13ad5f505104f5ba2e77709fafe934ecf',
    'bolt_stack:bolt_2':           'sha256:60fe7c35fed2a2fcdb6917360b999fc13ad5f505104f5ba2e77709fafe934ecf',
    'bolt_stack:bolt_3':           'sha256:60fe7c35fed2a2fcdb6917360b999fc13ad5f505104f5ba2e77709fafe934ecf',
    'bolt_stack:bolt_4':           'sha256:60fe7c35fed2a2fcdb6917360b999fc13ad5f505104f5ba2e77709fafe934ecf',
    'bracket':                     'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739',
    'castle_dice_tower':           'sha256:8ed55c3431685b743d839b453c4109b9c7b4cd9c31e4b02ed8713df52fa832f8',
    'chamfered_block':             'sha256:58a15461f2d6b18e6c4d326de0205d5377218072aeb80ead715ced783d84b86c',
    'coffee_mug':                  'sha256:b1099713fb7d9ff1c40f3897349f7f99a832e6ae440bbee80920b8077e79c0ac',
    'cut_plate':                   'sha256:b5d9b3935483e0c51cd62ed2ab9dbb7e1b292f25b36eeef28d55a4f2d8af2c45',
    'drilled_block':               'sha256:56410b5c4401ecb814d2c977d9b19faea014ef6d0c8cbc1808f364aebd98fc8e',
    'eccentric_reducer':           'sha256:a5b41f9ee80bea8313a68fa22fa842f2bf4259cb1375de82275f8b9fc1728047',
    'engine_mount:bracket_1':      'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739',
    'engine_mount:plate_1':        'sha256:387f5fb56d483d4bf93983a1da335c2db9b8b37282d4c94305f525c17836ab8a',
    'filleted_block':              'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1',
    'first_hour':                  'sha256:d6fbb661f0a677241576fd0de0f81ebca9fecd072df37f8d806fb1ea3d038f9a',
    'gearbox_flange':              'sha256:9dc5b783b2f66c0f0464bcf38ed87f42800f241169331ce325e93b9279fdf8af',
    'gdt_pad':                     'sha256:eb25d2f995a32b6b9ce241f5d454625338c641c9265da3d045ac642d49545045',
    'gusset_weldment':             'sha256:4a243e1b4566a0f3c6bdab7d12419407627688781dd2f15cbfc33107612edebe',
    'hole_plate':                  'sha256:1b9aa0a0593edd2263c5c74f20eb1b1fadcba97d691b8a7239694c04b3037900',  # re-pinned for ISO tap drill D-P
    'lifting_eye':                 'sha256:f06c7c5d34c875a3cb02ab9bf679ed3efd82b8ae58064ea981d49e0a1b274331',
    'm8_hex_bolt':                 'sha256:5e2066d75e9fab7c0324d2daf9fd4f48f121acb62b027f1395e6649533aab4ad',
    'mount_plate':                 'sha256:387f5fb56d483d4bf93983a1da335c2db9b8b37282d4c94305f525c17836ab8a',
    'nozzle':                      'sha256:8065f4d318740dc3e151f3755c736db971eda1c72d810162dfc075a634d8d50e',
    'open_box':                    'sha256:6267b925c503cf8d5ee88b60cf867b8ad4a7e6224016549e643310bb0edb89fd',
    'oring_endcap':                'sha256:5bc84467bdfeb0d335282caa761294e4f3adf02e1ecb7cdf952121f5ab7be428',  # #3911 squeeze_pct
    'oring_housing':               'sha256:82d8ff2a18794316a5ef725e20e207e2b5951d35a01c5fe57d207267bc2661dd',  # #3911 squeeze_pct
    'oring_piston':                'sha256:57be3dda8e26f53a6c2673b2423b593f1962128c74ef096c1ab077292a9ebf2b',  # #3911 squeeze_pct
    'patterned_plate':             'sha256:b97d82c525327aa4956d403465864df6a057e30383cfbf83a69c4f32ac7b40da',
    'pipe_expansion_loop':         'sha256:d01dc26aa2a04d38309595ebb50ccb798965e767a8d0c836b5949d7634a2f55c',
    'pipe_reducer':                'sha256:9abc8321178665574a069885ec1a919bf786ab0ce6509de686df3b2af1f6dcfd',
    'rocker_arm:base_plate':       'sha256:387f5fb56d483d4bf93983a1da335c2db9b8b37282d4c94305f525c17836ab8a',
    'rocker_arm:rocker':           'sha256:977fd2741f884512b4f488d0e049ae4093455fdc5692aa6b4bff3a44b0d7f739',
    'rocker_arm:push_rod':         'sha256:60fe7c35fed2a2fcdb6917360b999fc13ad5f505104f5ba2e77709fafe934ecf',
    'sae_manifold':                'sha256:018025f674701cbde9943bcd32048dd157a46121c5313cef1262113b1fd86919',
    'shelled_block':               'sha256:34de907c983b04935a48209e41492c3819184af412aee429f6a857b37003af18',
    'spur_gear':                   'sha256:ea032a7b018414c8baeaddb1bf3072c4d814632a502921f2789738caa167efc8',
    'starfighter:hull':            'sha256:974cac1d9f4a3f54607baf44d1b400aeaeb452be5ae57b8e988a47a297fca89b',
    'starfighter:wing_0':          'sha256:855aa032715cda4b72e09a7cc1a86850292833621899de53c074a0d9f03330a6',
    'starfighter:wing_1':          'sha256:855aa032715cda4b72e09a7cc1a86850292833621899de53c074a0d9f03330a6',
    'starfighter:wing_2':          'sha256:855aa032715cda4b72e09a7cc1a86850292833621899de53c074a0d9f03330a6',
    'starfighter:wing_3':          'sha256:855aa032715cda4b72e09a7cc1a86850292833621899de53c074a0d9f03330a6',
    'starfighter:engine_0':        'sha256:a3b388bea693a43a50edbad521e5ade9fb72d99f4d376806088d02b71c0a2c82',
    'starfighter:engine_1':        'sha256:a3b388bea693a43a50edbad521e5ade9fb72d99f4d376806088d02b71c0a2c82',
    'starfighter:engine_2':        'sha256:a3b388bea693a43a50edbad521e5ade9fb72d99f4d376806088d02b71c0a2c82',
    'starfighter:engine_3':        'sha256:a3b388bea693a43a50edbad521e5ade9fb72d99f4d376806088d02b71c0a2c82',
    'starfighter:cannon_0':        'sha256:7659169c2db0503869728ffed4917dad08fec456ad75afe2eb32428ddd222b64',
    'starfighter:cannon_1':        'sha256:7659169c2db0503869728ffed4917dad08fec456ad75afe2eb32428ddd222b64',
    'starfighter:cannon_2':        'sha256:7659169c2db0503869728ffed4917dad08fec456ad75afe2eb32428ddd222b64',
    'starfighter:cannon_3':        'sha256:7659169c2db0503869728ffed4917dad08fec456ad75afe2eb32428ddd222b64',
    'starfighter_cannon':          'sha256:7659169c2db0503869728ffed4917dad08fec456ad75afe2eb32428ddd222b64',
    'starfighter_engine':          'sha256:a3b388bea693a43a50edbad521e5ade9fb72d99f4d376806088d02b71c0a2c82',
    'starfighter_fuselage':        'sha256:974cac1d9f4a3f54607baf44d1b400aeaeb452be5ae57b8e988a47a297fca89b',
    'starfighter_wing':            'sha256:855aa032715cda4b72e09a7cc1a86850292833621899de53c074a0d9f03330a6',
    'tapped_flange':               'sha256:bfad25205671534391ddd3c9744308d94bcc6e2efd365448544d059cf897cb24',  # re-pinned for ISO tap drill D-P
    'transparency_demo:inner':     'sha256:52f43903fa1da55d0f937e34834c4578eb7a8db8d9a5304173b7531914134d04',
    'transparency_demo:shell':     'sha256:318c65bf286b112ed011c8b7d6f49763d30998ccfbb201d62d8bcc38bdbb5337',
    'transparency_inner':          'sha256:52f43903fa1da55d0f937e34834c4578eb7a8db8d9a5304173b7531914134d04',
    'transparency_shell':          'sha256:318c65bf286b112ed011c8b7d6f49763d30998ccfbb201d62d8bcc38bdbb5337',
    'turbine_vane':                'sha256:93a73eda30314bbd266af9c33c91b0a7833751d2decaafa368a1965f3ad37f97',
    'turbopump_impeller':          'sha256:9c00ef382f0adf8aa97bf358c913296f216b4dbdd9ff435c1d506c9a4d724e55',
    'variable_radius_fillet':      'sha256:2a196e88247d8d9ae6359e797ec1e8e2ae8c7ae20847eb58ca1dd65da2e3961a',
    'volute_casing':               'sha256:25ed381d643a11197ce429567b332f221f75d1d4cd9ff2a5802fe4ee8f856546',
}


def _sweep() -> dict:
    """Every Part the examples build, keyed as ``EXAMPLE_HASHES`` is."""
    out = {}
    for path in sorted(EXAMPLES.glob('*.kenforma')):
        result = KenformaRunner().run(str(path))
        assert result.errors == [], (path.stem, result.errors)
        if result.part is not None:
            out[path.stem] = part_geometry_hash(result.part)
            continue
        assert result.assembly is not None, path.stem
        for inst in result.assembly.instances:
            assert inst.part is not None, (path.stem, inst.name)
            out[f'{path.stem}:{inst.name}'] = part_geometry_hash(inst.part)
    return out


@pytest.fixture(scope='module')
def example_hashes() -> dict:
    """One sweep, shared. Every assertion below wants the same dict, and
    building 36 parts four times over is the slowest thing in the file
    for no extra coverage."""
    return _sweep()


class TestTheShippedExamplesArePinned:

    def test_every_example_hashes_without_raising(self, example_hashes):
        """A GeometryHashError here means a parameter or entity this
        module has not been taught. That is the failure it is designed
        to have: refusing beats hashing around it."""
        assert len(example_hashes) >= 30

    def test_the_hashes_are_stable_run_to_run(self, example_hashes):
        assert _sweep() == example_hashes

    def test_they_match_the_pinned_table(self, example_hashes):
        drifted = {k: (v, example_hashes.get(k))
                   for k, v in EXAMPLE_HASHES.items()
                   if example_hashes.get(k) != v}
        assert drifted == {}, (
            'A shipped example\'s geometry hash moved. If that was '
            'intended, regenerate EXAMPLE_HASHES and say so in the PR '
            'body; if not, a kernel change has moved geometry.')

    def test_the_table_covers_every_part_the_examples_build(self,
                                                            example_hashes):
        assert set(EXAMPLE_HASHES) == set(example_hashes)

    def test_a_placement_is_not_geometry(self, example_hashes):
        """The same file, inserted at three different poses, hashes the
        same three times. This is what makes the hash usable as a
        cross-repo pin: it answers 'is this the same part', not 'is this
        the same assembly'."""
        assert (example_hashes['bracket']
                == example_hashes['angle_bracket:bracket_horiz']
                == example_hashes['angle_bracket:bracket_vert'])

    def test_part_pose_is_not_geometry(self):
        posed = _slab()
        posed.set_pose(12 * mm, 0 * mm, 0 * mm)
        unposed = _slab()
        assert posed.geometry_hash == unposed.geometry_hash
        assert part_geometry_hash(posed) == part_geometry_hash(unposed)


# ── Refusing rather than guessing ────────────────────────────────────────────

class TestItRefusesWhatItCannotSerialize:

    def test_an_unknown_parameter_type_raises(self):
        part = _slab()
        node = part._feature_index['Body']
        node.params['mystery'] = object()
        with pytest.raises(GeometryHashError) as excinfo:
            part_geometry_hash(part)
        message = str(excinfo.value)
        assert 'mystery' in message
        assert 'Body' in message

    def test_nan_raises(self):
        part = _slab()
        part._feature_index['Body'].params['depth_si'] = float('nan')
        with pytest.raises(GeometryHashError):
            part_geometry_hash(part)

    def test_infinity_raises(self):
        part = _slab()
        part._feature_index['Body'].params['depth_si'] = float('inf')
        with pytest.raises(GeometryHashError):
            part_geometry_hash(part)

    def test_negative_zero_is_the_same_point(self):
        a, b = _slab(), _slab()
        a._feature_index['Body'].params['plane_offset'] = 0.0
        b._feature_index['Body'].params['plane_offset'] = -0.0
        assert part_geometry_hash(a) == part_geometry_hash(b)


# ── The version marker ───────────────────────────────────────────────────────

class TestTheVersionMarker:

    def test_it_is_in_the_digest(self, monkeypatch):
        """Changing the canonical form must change every hash, so a
        stored hash from an older form compares unequal rather than
        appearing to match."""
        import kenforma.geometry.hashing as hashing

        before = part_geometry_hash(_slab())
        monkeypatch.setattr(hashing, 'GEOMETRY_HASH_VERSION',
                            GEOMETRY_HASH_VERSION + 1)
        assert part_geometry_hash(_slab()) != before

    def test_the_prefix_names_the_algorithm(self):
        assert part_geometry_hash(_slab()).startswith('sha256:')


# ── The single-item helpers ──────────────────────────────────────────────────

class TestTheSingleItemHelpers:

    def test_feature_hash_matches_the_component_map(self):
        part = _slab()
        node = part._feature_index['Body']
        expected = geometry_hash_components(part)['features']['Body']
        assert feature_geometry_hash(node, part) == expected

    def test_face_hash_matches_the_component_map(self):
        part = _slab()
        face = part._face_registry.get('Body.top')
        expected = geometry_hash_components(part)['faces']['Body.top']
        assert face_geometry_hash(face, part) == expected
