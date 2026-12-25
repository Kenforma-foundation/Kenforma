"""
Regression tests for cut_extrude correctness under offset planes, direction,
and the symmetric flag. These pin down the geometric semantics so the
silent-no-op bug we hit on offset_plane sketches can't come back.
"""

import math
import pytest

from kenforma.units import UnitSystem, mm, inch, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry
from kenforma.runner import KenformaRunner
from kenforma.ui.gl_viewport import GlslSdfCompiler


def _make_part(units_str='inch'):
    units = UnitSystem(units_str, 'degree')
    return Part(name='t', units=units, material=Material.steel(),
                registry=ColorRegistry())


def _emit_sdf(part):
    """Return the body of the sdf_scene function as a single string."""
    g = GlslSdfCompiler().compile(part)
    body = []
    in_block = False
    for line in g.split('\n'):
        if line.startswith('float sdf_scene'):
            in_block = True
        if in_block:
            body.append(line)
            if line.strip() == '}':
                break
    return '\n'.join(body)


class TestCutExtrudeOffsetPlane:
    """The bug from main_shaft.kenforma — cuts on offset planes were no-ops."""

    def test_offset_plane_cut_emits_at_offset_z(self):
        # Sketch on offset plane at z=10mm (in inches: 0.3937"), depth=5mm,
        # default direction='-Z' should put cut center at offset - depth/2.
        p = _make_part('mm')
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm),
                         (40*mm, 40*mm), (0*mm, 40*mm)], name='outline')
            return sk
        p.extrude(base, depth=20.0*mm, name='Block')

        plane = p.offset_plane(p.XY_plane, offset=10.0*mm)
        @p.sketch(plane)
        def hole(sk):
            sk.circle(sk.point(20*mm, 20*mm), 3.0*mm, name='c')
            return sk
        p.cut_extrude(hole, depth=5.0*mm, name='HoleDown')   # default '-Z'

        # Walk SDF: cut center should be at z = 0.010 - 0.005/2 = 0.0075 m
        sdf = _emit_sdf(p)
        # Find the cylinder line for our hole
        assert 'sdf_cylinder_z' in sdf
        # The Z coord in the vec3() matches 0.0075 + 0.5*entry_eps = 0.007503 (#226)
        assert '0.007503' in sdf, f"Expected cut center at z=0.007503m, got SDF:\n{sdf}"

    def test_offset_plane_cut_with_plus_z_emits_above_offset(self):
        # Same setup but direction='+Z' — cut center at offset + depth/2
        p = _make_part('mm')
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(0*mm, 0*mm), (40*mm, 0*mm),
                         (40*mm, 40*mm), (0*mm, 40*mm)], name='outline')
            return sk
        p.extrude(base, depth=20.0*mm, name='Block')

        plane = p.offset_plane(p.XY_plane, offset=10.0*mm)
        @p.sketch(plane)
        def hole(sk):
            sk.circle(sk.point(20*mm, 20*mm), 3.0*mm, name='c')
            return sk
        p.cut_extrude(hole, depth=5.0*mm, direction='+Z', name='HoleUp')

        sdf = _emit_sdf(p)
        # Cut center at z = 0.010 + 0.005/2 - 0.5*entry_eps = 0.012497 m (#226)
        assert '0.012497' in sdf, f"Expected cut center at z=0.012497m, got SDF:\n{sdf}"

    def test_cut_on_revolve_body_is_not_silent_noop(self):
        # The original bug: cut on offset plane against a revolve body
        # produced no geometry change. Now it should produce a real cut.
        p = _make_part('mm')

        # Cylindrical body via revolve
        @p.sketch(p.XZ_plane)
        def prof(sk):
            sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm),
                         (10*mm, 30*mm), (0*mm, 30*mm)], name='outline')
            return sk
        p.revolve(prof, axis=p.axis.Z, angle=360*degree, name='Body')

        # Cut at top face, plenty of depth
        plane = p.offset_plane(p.XY_plane, offset=25.0*mm)
        @p.sketch(plane)
        def hole(sk):
            sk.circle(sk.point(0*mm, 0*mm), 2.0*mm, name='c')
            return sk
        p.cut_extrude(hole, depth=10.0*mm, name='AxialBore')   # default '-Z'

        sdf = _emit_sdf(p)
        # The cut must appear in the SDF as an sdf_cylinder_z subtract.
        # Center at z = 0.025 - 0.010/2 + 0.5*entry_eps = 0.020005 m (#226)
        assert 'sdf_cylinder_z' in sdf
        assert '0.020005' in sdf, f"Expected cut center at z=0.020005m, got SDF:\n{sdf}"
        assert 'sdf_subtract' in sdf

    def test_default_direction_minus_z(self):
        p = _make_part('mm')
        @p.sketch(p.XY_plane)
        def hole(sk):
            sk.circle(sk.point(0*mm, 0*mm), 1.0*mm, name='c')
            return sk
        cut = p.cut_extrude(hole, depth=2.0*mm, name='C')
        assert cut.params['direction'] == '-Z'


class TestSymmetricCut:
    """The symmetric=True flag for punch-through-slab idiom."""

    def test_symmetric_cut_centered_on_plane(self):
        p = _make_part('mm')
        # Need a body for the cut to subtract from
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(-20*mm, -20*mm), (20*mm, -20*mm),
                         (20*mm, 20*mm), (-20*mm, 20*mm)], name='b')
            return sk
        p.extrude(base, depth=20.0*mm, name='Block')

        plane = p.offset_plane(p.XY_plane, offset=10.0*mm)
        @p.sketch(plane)
        def hole(sk):
            sk.circle(sk.point(0*mm, 0*mm), 1.5*mm, name='c')
            return sk
        p.cut_extrude(hole, depth=4.0*mm, symmetric=True, name='SymCut')

        sdf = _emit_sdf(p)
        # Symmetric cut center should sit ON the plane offset (z = 0.010 m),
        # NOT at offset ± depth/2.
        assert 'sdf_cylinder_z' in sdf
        assert '0.010000' in sdf, f"Expected cut center at z=0.010m, got SDF:\n{sdf}"

    def test_symmetric_default_false(self):
        p = _make_part('mm')
        @p.sketch(p.XY_plane)
        def hole(sk):
            sk.circle(sk.point(0*mm, 0*mm), 1.0*mm, name='c')
            return sk
        cut = p.cut_extrude(hole, depth=2.0*mm, name='C')
        assert cut.params['symmetric'] is False

    def test_symmetric_xz_plane_cut(self):
        # XZ plane sketch with symmetric=True: cut along Y centered at y=0
        p = _make_part('mm')
        # Need a body for the cut to land in. Use a thick slab.
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(-20*mm, -20*mm), (20*mm, -20*mm),
                         (20*mm, 20*mm), (-20*mm, 20*mm)], name='b')
            return sk
        p.extrude(base, depth=20.0*mm, name='Block')

        @p.sketch(p.XZ_plane)
        def hole(sk):
            sk.circle(sk.point(0*mm, 10*mm), 1.5*mm, name='c')
            return sk
        p.cut_extrude(hole, depth=4.0*mm, symmetric=True, name='SymCutXZ')

        sdf = _emit_sdf(p)
        # XZ-plane cuts use sdf_cylinder (Y-axis); symmetric center is plane_offset=0
        assert 'sdf_cylinder' in sdf
        # Look for sdf_cylinder calls and check Y coord = 0 for the cut
        import re
        matches = re.findall(r'sdf_cylinder\(p - vec3\(([^,]+), ([^,]+), ([^)]+)\)', sdf)
        assert matches, f"Couldn't find sdf_cylinder call in:\n{sdf}"
        y_coord = float(matches[0][1])
        assert abs(y_coord) < 1e-6, f"Expected y=0 for symmetric XZ cut, got {y_coord}"


class TestBracketStillWorks:
    """The flagship cut_extrude regression: bracket holes through a flat plate."""

    def test_bracket_holes_pierce_body(self):
        # The bracket sketches its hole on offset_plane(XY, offset=THICK)
        # and uses default direction='-Z' to cut down through the body.
        # After our fix, the cut spans z=0 to z=THICK exactly.
        r = KenformaRunner(verbose=False).run('examples/bracket.kenforma')
        assert r.success, f"Bracket failed: {r.errors}"

        # Inspect the SDF: 4 cylinders should be at z = THICK/2 = 0.003175 m
        sdf = _emit_sdf(r.part)
        # Count cylinder_z subtracts at the correct Z (0.003175 + 0.5*entry_eps = 0.003178)
        assert sdf.count('0.003178') >= 4, (
            f"Expected 4 cylinders at z=0.003178 (bracket thickness midplane). "
            f"SDF:\n{sdf}"
        )


class TestMugStillWorks:
    """Ensure the canonical multi-feature reference still renders correctly."""

    def test_mug_finger_hole_clears_handle(self):
        r = KenformaRunner(verbose=False).run('examples/coffee_mug.kenforma')
        assert r.success, f"Mug failed: {r.errors}"
        sdf = _emit_sdf(r.part)
        # FingerHole is on XZ plane with symmetric=True, so the Y-axis
        # cylinder is centered at y=0.
        # Check that we have an sdf_cylinder (Y-axis) subtract
        assert 'sdf_cylinder(' in sdf
        assert 'sdf_subtract' in sdf


class TestExtrudeDirectionHonored:
    """
    Regression: Part.extrude() ignored the direction parameter for SDF
    emission. Sketch on offset_plane(XY, +N) with direction='-Z' should
    extrude back toward Z=0, but the compiler always extruded forward
    (using cz = z_offset + depth/2 unconditionally), so a "+Z end flange"
    sketched on the +Z face of a body and extruded in -Z to fuse with
    the body actually rendered ABOVE the body — outside it.

    Reproduced with Andrew Duggleby's outer_case.kenforma, where the
    +Z end flange sat at z ∈ [16.423, 16.923] instead of
    [15.923, 16.423], leaving the case's +Z end open. CaseBore and
    bolt cuts therefore could not pierce a flange that wasn't where
    expected.
    """

    def test_extrude_negative_z_from_offset_plane(self):
        p = _make_part('inch')
        BODY_TOP = 16.0 * inch
        FLANGE_T = 0.5 * inch

        # Body: revolved tube spanning Z = [0, BODY_TOP]
        @p.sketch(p.XZ_plane)
        def tube_profile(sk):
            sk.polyline([(4.0*inch, 0.0*inch), (5.0*inch, 0.0*inch),
                         (5.0*inch, BODY_TOP), (4.0*inch, BODY_TOP)])
            return sk
        p.revolve(tube_profile, axis=p.axis.Z, angle=360*degree, name='Tube')

        # Flange: extrude on +Z end face, direction='-Z' (into the body)
        top_plane = p.offset_plane(p.XY_plane, offset=BODY_TOP)
        @p.sketch(top_plane)
        def flange_profile(sk):
            sk.polyline([(0*inch, -8*inch), (8*inch, -8*inch),
                         (8*inch, 8*inch), (0*inch, 8*inch)])  # rectangle
            return sk
        p.extrude(flange_profile, depth=FLANGE_T, direction='-Z',
                  name='TopFlange')

        sdf = _emit_sdf(p)

        # The flange polyline-extrude emits an "abs(p.z - <cz>) - <halfh>"
        # term. cz should be BODY_TOP - FLANGE_T/2 = 15.75" = 0.40005 m
        # (NOT BODY_TOP + FLANGE_T/2 = 16.25" = 0.41275 m, which was the bug).
        # Half-height is FLANGE_T/2 = 6.35 mm = 0.006350 m.
        expected_cz_si = (16.0 - 0.5/2) * 0.0254  # 0.40005
        wrong_cz_si    = (16.0 + 0.5/2) * 0.0254  # 0.41275

        # Search for the abs(p.z - X) pattern in the polyline extrude
        import re
        matches = re.findall(r'abs\(p\.z - ([\d.]+)\) - 0\.006350', sdf)
        assert matches, f"No polyline extrude with half-height 0.5\"/2 found in SDF:\n{sdf}"
        cz_values = [float(m) for m in matches]
        assert any(abs(cz - expected_cz_si) < 1e-5 for cz in cz_values), (
            f"Expected an extrude centered at z={expected_cz_si:.5f} m "
            f"(direction='-Z' from offset {BODY_TOP.to(inch).magnitude}\"). Got cz values: {cz_values}.\n"
            f"This is the regression: '-Z' direction was being silently treated as '+Z'."
        )
        assert not any(abs(cz - wrong_cz_si) < 1e-5 for cz in cz_values), (
            f"Found extrude at z={wrong_cz_si:.5f} m — that's the BUGGY position "
            f"(direction='-Z' getting silently flipped to '+Z')."
        )

    def test_extrude_positive_z_still_works(self):
        # Sanity check: the default '+Z' direction should still produce
        # the same geometry it always has (extrude forward from the plane).
        p = _make_part('inch')
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(0*inch, -1*inch), (1*inch, -1*inch),
                         (1*inch, 1*inch), (0*inch, 1*inch)])
            return sk
        p.extrude(base, depth=0.5*inch, direction='+Z', name='Base')

        sdf = _emit_sdf(p)
        # +Z extrude from XY plane (offset=0), depth 0.5" → cz = 0.25" = 0.006350 m
        assert 'abs(p.z - 0.006350) - 0.006350' in sdf, (
            f"Default '+Z' extrude should be centered at 0.5\"/2 = 0.006350 m. "
            f"SDF:\n{sdf}"
        )

    def test_extrude_negative_z_from_origin(self):
        # Sketch on plain XY plane (z=0), direction='-Z' should extrude
        # into the negative Z region.
        p = _make_part('inch')
        @p.sketch(p.XY_plane)
        def base(sk):
            sk.polyline([(0*inch, -1*inch), (1*inch, -1*inch),
                         (1*inch, 1*inch), (0*inch, 1*inch)])
            return sk
        p.extrude(base, depth=0.5*inch, direction='-Z', name='Base')

        sdf = _emit_sdf(p)
        # -Z from z=0 with depth 0.5" → spans [-0.5, 0], center = -0.25" = -0.006350 m
        assert 'abs(p.z - -0.006350) - 0.006350' in sdf or \
               'abs(p.z + 0.006350) - 0.006350' in sdf, (
            f"-Z extrude from origin should be centered at -0.006350 m. "
            f"SDF:\n{sdf}"
        )
