"""
tests/test_gpu_face_pick.py
===========================
Face-level picking: turning a picked pixel into (instance, named face).

Everything here runs offscreen. That is the point of the design — the
GPU's whole contribution is two bytes of ray depth, and every decision
that can be wrong (reconstructing the hit point, transforming it into the
instance frame, matching it against the named faces, refusing when it
cannot tell) is Python, tested against real parts.

The GL side is one line of shader arithmetic; its round trip is pinned
here through encode_depth, which is that arithmetic in Python.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu.face_pick import (
    DEFAULT_TOLERANCE_M, DEPTH_FULL_SCALE, MISS_BYTE, MISS_ID, MM_PER_M,
    decode_instance_id, encode_instance_id,
    FacePick, FaceResolver, PickResult, camera_ray, decode_pick_pixel,
    encode_depth, instance_ids_from_rgba, unique_pick_hits, world_to_local,
    _distance_to_face,
)
from kenforma.runner import KenformaRunner

from ._qt import require_qt


@pytest.fixture(scope='module')
def bracket():
    return KenformaRunner().run('examples/bracket.kenforma').part


@pytest.fixture(scope='module')
def fuselage():
    return KenformaRunner().run('examples/starfighter_fuselage.kenforma').part


def _attrs(part, identifier):
    from kenforma.drawing.binding.expected import expected_attrs
    for f in part.named_faces():
        if f.identifier == identifier:
            return expected_attrs(f, part)
    raise AssertionError(f'no ACTIVE face {identifier!r}')


# ── R1 stage 1b: the transform's precision, and where a face boundary sits ──

class TestTheShapeDispatchDoesNotMoveAFaceBoundary:
    """The precision case ``docs/phase-r1-stage1b-dispatch-design.md``
    named, measured rather than argued.

    The pick resolves a face in Python at float64 from the instance's own
    ``transform``; the only thing the GPU contributes is the ray depth,
    and that depth is where the *shader's* surface is. So the question
    stage 1b raises is not about this module's arithmetic — it is whether
    moving each instance's transform out of folded GLSL literals and into
    a float32 texture moves the surface far enough to change which face a
    click lands on.

    It moves it the other way. The literals are formatted ``%.6f``:
    1e-6 m of quantisation on an offset in metres, worst case 5e-7. A
    float32 texel holds about seven significant digits, so on this
    project's coordinates it is the *finer* of the two representations.
    Both are compared here against the exact float64 placement — the
    part's own field with the transform applied in numpy — and the
    displacement is reported against ``DEFAULT_TOLERANCE_M``, which is
    what a face boundary is actually measured with.

    Near a surface an SDF is 1-Lipschitz and ``|grad d| = 1``, so a field
    error of e displaces the zero isosurface by about e. That is why a
    field comparison answers a question about a boundary.
    """

    #: A placement with nothing convenient in it: a rotation about a
    #: tilted axis by an angle with no short decimal, and offsets that are
    #: real bracket dimensions. `%.6f` has something to lose here, which
    #: an axis-aligned transform of round numbers would hide.
    ANGLE = 0.6180339887498949
    AXIS = (0.4, -0.7, 0.5899152)
    OFFSET = (0.0762, -0.0508, 0.0031750)

    @staticmethod
    def _rotation(axis, angle):
        k = np.asarray(axis, dtype=float)
        k = k / np.linalg.norm(k)
        kx = np.array([[0.0, -k[2], k[1]],
                       [k[2], 0.0, -k[0]],
                       [-k[1], k[0], 0.0]])
        return (np.eye(3) + np.sin(angle) * kx
                + (1.0 - np.cos(angle)) * (kx @ kx))

    @pytest.fixture(scope='class')
    @classmethod
    def fields(cls, bracket):
        """``(exact, by_instance, by_shape)`` for one placed instance."""
        import types

        from kenforma.gpu.glsl_eval import compile_field, compile_part_field
        from kenforma.gpu.transform_texture import pack_transforms
        from kenforma.ui.gl import compiler as gl_compiler
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        T = np.eye(4)
        T[:3, :3] = cls._rotation(cls.AXIS, cls.ANGLE)
        T[:3, 3] = cls.OFFSET
        assembly = types.SimpleNamespace(
            instances=[types.SimpleNamespace(part=bracket, transform=T)],
            name='one-placed-bracket')

        def compiled(mode):
            previous = gl_compiler.set_dispatch(mode)
            try:
                compiler = GlslSdfCompiler()
                return compiler.compile_assembly(assembly), compiler
            finally:
                gl_compiler.set_dispatch(previous)

        src_i, _ = compiled('instance')
        src_s, comp_s = compiled('shape')
        rows = pack_transforms(comp_s.last_instance_transforms)

        # The reference: the part's own field, placed by the same inverse
        # rigid transform in float64. Nothing about either emitted shader
        # is reused, so it cannot agree with them by construction.
        local = compile_part_field(bracket)
        rot_inv = T[:3, :3].T
        off_inv = -rot_inv @ T[:3, 3]

        def exact(points):
            return local(np.asarray(points) @ rot_inv.T + off_inv)

        return (exact, compile_field(src_i),
                compile_field(src_s, samplers={'uInstanceXf': rows}))

    @pytest.fixture(scope='class')
    @classmethod
    def near_surface(cls, fields):
        """Points within a millimetre of the placed part's surface.

        Where the question lives: far from the surface a field error is
        nobody's problem, and a pick only ever asks about a hit.
        """
        exact, _, _ = fields
        rng = np.random.default_rng(20260908)
        pts = rng.uniform(-0.06, 0.22, (200_000, 3))
        near = pts[np.abs(exact(pts)) < 1.0e-3]
        assert len(near) > 200, len(near)
        return near[:2000]

    def test_the_float32_transform_is_the_more_accurate_of_the_two(
            self, fields, near_surface):
        exact, by_instance, by_shape = fields
        truth = exact(near_surface)
        err_i = float(np.abs(by_instance(near_surface) - truth).max())
        err_s = float(np.abs(by_shape(near_surface) - truth).max())
        assert err_s < err_i, (err_s, err_i)

    def test_both_sit_far_inside_the_pick_tolerance(self, fields,
                                                    near_surface):
        """The number that decides whether a face boundary moves.

        A hundredth of the tolerance, not a half: the margin is what
        makes this a settled question rather than one to re-open every
        time a coordinate grows a digit.
        """
        exact, by_instance, by_shape = fields
        truth = exact(near_surface)
        for name, field in (('instance', by_instance), ('shape', by_shape)):
            worst = float(np.abs(field(near_surface) - truth).max())
            assert worst < DEFAULT_TOLERANCE_M / 100.0, (name, worst)

    def test_the_two_modes_agree_with_each_other_too(self, fields,
                                                     near_surface):
        """Stated separately from the comparison against truth, because
        this is the one a click would notice: two renderers of the same
        scene putting the surface in two places."""
        _exact, by_instance, by_shape = fields
        gap = float(np.abs(by_instance(near_surface)
                           - by_shape(near_surface)).max())
        assert gap < DEFAULT_TOLERANCE_M / 100.0, gap

    def test_the_reference_is_not_trivially_equal_to_either(self, fields,
                                                            near_surface):
        """A test whose reference agreed by construction would pass
        whatever the transform did. Both emitted fields differ from the
        float64 placement by *something*, and this pins that they do."""
        exact, by_instance, by_shape = fields
        truth = exact(near_surface)
        assert float(np.abs(by_instance(near_surface) - truth).max()) > 0.0
        assert float(np.abs(by_shape(near_surface) - truth).max()) > 0.0
        # And the placement is a real one, not an identity in disguise.
        assert not np.allclose(self._rotation(self.AXIS, self.ANGLE),
                               np.eye(3), atol=1e-3)


# ── the two bytes ────────────────────────────────────────────────────────────

class TestDecodePickPixel:

    def test_the_miss_sentinel_is_still_a_miss(self):
        """Red 255 meant 'hit nothing' before this change and must keep
        meaning it: instance picking is shipping behaviour."""
        idx, dist, why = decode_pick_pixel((MISS_BYTE, 0, 0, 255), 1.0)
        assert idx == -1 and dist is None and why

    def test_an_instance_id_survives_unchanged(self):
        r, a = encode_instance_id(7)
        idx, _, _ = decode_pick_pixel((r, 0x12, 0x34, a), 1.0)
        assert idx == 7

    def test_an_id_past_the_old_byte_survives_too(self):
        """The reason the encoding changed: red alone stopped at 255."""
        for want in (255, 256, 999, 1000, 65534):
            r, a = encode_instance_id(want)
            idx, _, _ = decode_pick_pixel((r, 0x12, 0x34, a), 1.0)
            assert idx == want

    def test_depth_is_the_green_blue_pair(self):
        _, dist, why = decode_pick_pixel((3, 0x80, 0x00, 255), 2.0)
        assert why is None
        assert dist == pytest.approx(2.0 * 0x8000 / DEPTH_FULL_SCALE)

    def test_a_saturated_code_refuses_rather_than_lying(self):
        """0xFFFF means the hit was past the encoded range, so the
        reconstructed point would be wrong. A wrong face is worse than no
        face — it ends up in the user's source as a mate."""
        _, dist, why = decode_pick_pixel((3, 0xFF, 0xFF, 255), 2.0)
        assert dist is None
        assert 'beyond' in why

    def test_a_zero_code_is_not_treated_as_a_hit_at_the_eye(self):
        """Green/blue were written as zero before this change. An old
        shader against new Python must not resolve every click to a point
        at the camera."""
        r, a = encode_instance_id(3)
        idx, dist, why = decode_pick_pixel((r, 0, 0, a), 2.0)
        assert idx == 3 and dist is None and why

    @pytest.mark.parametrize('t_scale', [0.05, 1.0, 7.5])
    @pytest.mark.parametrize('frac', [0.001, 0.25, 0.5, 0.75, 0.999])
    def test_round_trip_through_the_shader_arithmetic(self, t_scale, frac):
        d = frac * t_scale
        g, b = encode_depth(d, t_scale)
        _, back, why = decode_pick_pixel((1, g, b, 255), t_scale)
        assert why is None
        assert back == pytest.approx(d, abs=t_scale / DEPTH_FULL_SCALE)

    def test_the_bytes_are_bytes(self):
        for frac in (0.0, 0.3, 1.0):
            g, b = encode_depth(frac * 4.0, 4.0)
            assert 0 <= g <= 255 and 0 <= b <= 255

    def test_resolution_at_a_realistic_framing(self):
        """The reason the scale is the camera distance and not MAX_DIST:
        20 m over 16 bits is 0.3 mm, coarse beside a 6.35 mm plate seen
        edge-on. At a 0.6 m framing it is tens of microns."""
        t_scale = 0.6 * 3.0
        assert t_scale / DEPTH_FULL_SCALE < 3e-5
        assert 20.0 / DEPTH_FULL_SCALE > 3e-4          # what it replaced


# ── the ray ──────────────────────────────────────────────────────────────────

class TestCameraRay:

    CAM = (0.0, 0.0, 1.0)
    TGT = (0.0, 0.0, 0.0)

    def test_the_centre_pixel_looks_at_the_target(self):
        ro, rd = camera_ray(400.0, 300.0, 800, 600, self.CAM, self.TGT, 45.0)
        np.testing.assert_allclose(rd, [0.0, 0.0, -1.0], atol=1e-12)
        np.testing.assert_allclose(ro, self.CAM, atol=1e-12)

    def test_directions_are_unit_length(self):
        for px, py in ((0.5, 0.5), (799.5, 599.5), (123.5, 456.5)):
            _, rd = camera_ray(px, py, 800, 600, self.CAM, self.TGT, 45.0)
            assert np.linalg.norm(rd) == pytest.approx(1.0)

    def test_the_edge_half_angle_matches_the_shader_convention(self):
        """uFov is *not* the vertical field of view, and the
        reconstruction has to reproduce that or every point lands off.

        uv = (fragCoord - resolution * 0.5) / resolution.y, so at the top
        edge uv.y is 0.5, not 1.0, and the visible vertical half-angle is
        atan(0.5 * tan(uFov / 2)) — 11.7 degrees at uFov 45, not 22.5.
        Noted rather than corrected: uFov is the shader's convention and
        the framing margins in OrbitCamera.fit were tuned against it, so
        changing the meaning here would silently rescale every view."""
        _, rd = camera_ray(400.0, 600.0, 800, 600, self.CAM, self.TGT, 45.0)
        fwd = np.array([0.0, 0.0, -1.0])
        expected = math.degrees(math.atan(0.5 * math.tan(math.radians(22.5))))
        assert math.degrees(math.acos(np.dot(rd, fwd))) == \
            pytest.approx(expected)
        assert expected < 22.5      # the point of the note

    def test_a_wider_fov_spreads_the_rays(self):
        _, narrow = camera_ray(0.5, 300.0, 800, 600, self.CAM, self.TGT, 30.0)
        _, wide = camera_ray(0.5, 300.0, 800, 600, self.CAM, self.TGT, 90.0)
        fwd = np.array([0.0, 0.0, -1.0])
        assert np.dot(wide, fwd) < np.dot(narrow, fwd)

    def test_aspect_ratio_is_carried_by_the_x_term_only(self):
        _, sq = camera_ray(600.0, 300.0, 600, 600, self.CAM, self.TGT, 45.0)
        _, wide = camera_ray(700.0, 300.0, 800, 600, self.CAM, self.TGT, 45.0)
        np.testing.assert_allclose(sq, wide, atol=1e-12)

    def test_looking_straight_down_does_not_produce_nan(self):
        """cross(fwd, +Z) degenerates when the camera looks straight
        down — the elevation clamp makes it unlikely, not impossible."""
        _, rd = camera_ray(10.0, 10.0, 800, 600, (0.0, 0.0, 1.0),
                           (0.0, 0.0, 0.0), 45.0)
        assert np.all(np.isfinite(rd))

    def test_a_degenerate_camera_raises_rather_than_returning_nan(self):
        with pytest.raises(ValueError):
            camera_ray(1.0, 1.0, 8, 6, (1.0, 1.0, 1.0), (1.0, 1.0, 1.0), 45.0)


class TestWorldToLocal:

    def test_identity_is_a_no_op(self):
        np.testing.assert_allclose(
            world_to_local((1.0, 2.0, 3.0), np.eye(4)), [1.0, 2.0, 3.0])

    def test_a_translation_is_undone(self):
        T = np.eye(4); T[:3, 3] = [0.1, 0.2, 0.3]
        np.testing.assert_allclose(
            world_to_local((1.1, 2.2, 3.3), T), [1.0, 2.0, 3.0], atol=1e-12)

    def test_a_rotation_is_undone(self):
        T = np.eye(4)
        T[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]      # +90° about Z
        np.testing.assert_allclose(
            world_to_local((0.0, 1.0, 0.0), T), [1.0, 0.0, 0.0], atol=1e-12)

    def test_a_real_instance_transform_round_trips(self):
        asm = KenformaRunner().run('examples/starfighter.kenforma').assembly
        inst = [i for i in asm.instances if np.any(i.transform[:3, 3])][0]
        local = np.array([0.01, 0.02, 0.03])
        world = (inst.transform @ np.append(local, 1.0))[:3]
        np.testing.assert_allclose(world_to_local(world, inst.transform),
                                   local, atol=1e-12)


# ── matching a point to a face ───────────────────────────────────────────────

class TestDistanceToFace:

    def test_a_plane(self):
        a = {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 5)}
        assert _distance_to_face(a, np.array([9.0, 9.0, 5.0])) == pytest.approx(0)
        assert _distance_to_face(a, np.array([0.0, 0.0, 7.0])) == pytest.approx(2)

    def test_a_cylinder(self):
        a = {'kind': 'cylinder', 'axis': (0, 0, 1), 'point': (0, 0, 0),
             'radius': 10.0}
        assert _distance_to_face(a, np.array([10.0, 0.0, 3.0])) == pytest.approx(0)
        assert _distance_to_face(a, np.array([12.0, 0.0, 3.0])) == pytest.approx(2)

    def test_a_cone(self):
        """A cone arrives as apex + axis + half_angle, with no radius and
        no point. Reading it like a cylinder matches nothing at all, and
        silently — on the starfighter that is 15 of 177 faces."""
        t = 0.3
        a = {'kind': 'cone', 'apex': (0, 0, 0), 'axis': (0, 0, 1),
             'half_angle': t}
        on = np.array([50.0 * math.tan(t), 0.0, 50.0])
        assert _distance_to_face(a, on) == pytest.approx(0, abs=1e-9)

    def test_a_cone_with_a_negative_half_angle(self):
        """Real geometry: starfighter_fuselage's Hull.lateral_3 has
        half_angle -0.2355, opening back towards the apex."""
        t = -0.25
        a = {'kind': 'cone', 'apex': (0, 0, 0), 'axis': (0, 0, 1),
             'half_angle': t}
        on = np.array([abs(-50.0 * math.tan(t)), 0.0, -50.0])
        assert _distance_to_face(a, on) == pytest.approx(0, abs=1e-9)

    @pytest.mark.parametrize('kind', ['nonexistent', 'unknown'])
    def test_unplaceable_kinds_match_nothing(self, kind):
        """A through-cut bottom does not exist as geometry. Matching it
        would name a face that is not there."""
        assert _distance_to_face({'kind': kind}, np.zeros(3)) is None

    def test_a_malformed_entry_declines_rather_than_raising(self):
        for a in ({'kind': 'plane'},
                  {'kind': 'plane', 'normal': (0, 0, 0), 'point': (0, 0, 0)},
                  {'kind': 'cylinder', 'axis': (0, 0, 1)},
                  {'kind': 'cone', 'apex': (0, 0, 0)}):
            assert _distance_to_face(a, np.zeros(3)) is None


# ── the resolver, against real parts ─────────────────────────────────────────

class TestFaceResolverOnRealParts:

    def test_every_planar_bracket_face_resolves_to_itself(self, bracket):
        """The end-to-end claim, on the reference part: a point on a face
        names that face."""
        res = FaceResolver(bracket)
        planes = [f.identifier for f in bracket.named_faces()
                  if _attrs(bracket, f.identifier).get('kind') == 'plane']
        assert len(planes) >= 6
        for ident in planes:
            pt_m = np.asarray(_attrs(bracket, ident)['point']) / MM_PER_M
            got, why = res.resolve(pt_m)
            assert got == ident, f'{ident} -> {got} ({why})'

    def test_a_cylindrical_face_resolves(self, bracket):
        a = _attrs(bracket, 'Cut1.wall')
        axis = np.asarray(a['axis'], dtype=float)
        axis = axis / np.linalg.norm(axis)
        perp = np.cross(axis, [1.0, 0.0, 0.0])
        if np.linalg.norm(perp) < 1e-9:
            perp = np.cross(axis, [0.0, 1.0, 0.0])
        perp = perp / np.linalg.norm(perp)
        pt = np.asarray(a['point'], float) + axis * 1.0 + perp * a['radius']
        got, why = FaceResolver(bracket).resolve(pt / MM_PER_M)
        assert got == 'Cut1.wall', why

    def test_a_point_in_empty_space_resolves_to_no_face(self, bracket):
        got, why = FaceResolver(bracket).resolve((5.0, 5.0, 5.0))
        assert got is None
        assert 'tolerance' in why

    def test_the_reason_is_fit_to_show_a_user(self, bracket):
        _, why = FaceResolver(bracket).resolve((5.0, 5.0, 5.0))
        assert 'mm' in why and 'nearest' in why

    def test_indistinguishable_faces_are_refused_not_guessed(self, fuselage):
        """starfighter_fuselage predicts identical point, axis, radius and
        extent for Hull.lateral and the barrel segment. Returning either
        would be a coin toss written into the user's source as a mate. The
        U1 outline lists 'two faces on the same instance' among the
        refusals; this is that case arriving from below.

        The barrel is found through the part's own alias rather than by
        its segment index. It was written as ``Hull.lateral_2``, which was
        the barrel until the hull profile gained a boat-tail and an ogive
        and segment 2 became a cone. ``HullBarrel`` is the name the
        fuselage file publishes for this face precisely so a consumer
        need not count segments.
        """
        barrel = fuselage.aliases()['HullBarrel']
        a = _attrs(fuselage, 'Hull.lateral')
        assert a == _attrs(fuselage, barrel)                 # the premise
        pt = np.asarray(a['point'], float) + np.array([a['radius'], 0.0, 0.0])
        got, why = FaceResolver(fuselage).resolve(pt / MM_PER_M)
        assert got is None
        assert why.startswith('ambiguous')
        assert 'Hull.lateral' in why and barrel in why

    def test_no_real_face_ever_resolves_to_a_different_face(self, bracket):
        """The property that matters most: silence is acceptable, a wrong
        answer is not. A wrong face becomes a mate in the user's file."""
        res = FaceResolver(bracket)
        for f in bracket.named_faces():
            a = _attrs(bracket, f.identifier)
            if a.get('kind') != 'plane':
                continue
            got, _ = res.resolve(np.asarray(a['point']) / MM_PER_M)
            assert got in (f.identifier, None)

    def test_only_placeable_faces_are_candidates(self, bracket):
        """Cut1.bottom is 'nonexistent' — a through-cut has no bottom
        face. It must never be offered."""
        res = FaceResolver(bracket)
        res._ensure()
        assert 'Cut1.bottom' not in [i for i, _ in res._faces]

    def test_derivation_is_cached(self, bracket):
        res = FaceResolver(bracket)
        assert res.placeable_face_count == res.placeable_face_count
        first = res._faces
        res.resolve((0.0, 0.0, 0.0))
        assert res._faces is first

    def test_the_tolerance_is_honoured(self, bracket):
        a = _attrs(bracket, 'Boss1.top')
        n = np.asarray(a['normal'], float)
        base = np.asarray(a['point'], float) / MM_PER_M
        tight = FaceResolver(bracket, tolerance_m=1e-5)
        just_off = base + n * 5e-5
        assert tight.resolve(just_off)[0] is None
        assert FaceResolver(bracket, tolerance_m=1e-3).resolve(just_off)[0] \
            == 'Boss1.top'

    def test_default_tolerance_beats_the_depth_quantisation(self):
        """The tolerance has to be looser than the error the depth
        channel can introduce, or a correct pick fails on rounding."""
        assert DEFAULT_TOLERANCE_M > (0.6 * 3.0) / DEPTH_FULL_SCALE


# ── the payload ──────────────────────────────────────────────────────────────

class TestTheSignalPayload:
    """Interface A of docs/phase-u1-direct-manipulation-outline.md:

        faceSelected = pyqtSignal(object)   # FacePick | SurfacePick | None

        @dataclass(frozen=True)
        class FacePick:
            instance_name: str
            face_identifier: str

    The UI seat published that after work here had started. Conforming to
    it beats making them adapt, so the payload, the signal name and the
    0.1 mm tolerance are all theirs.
    """

    def test_a_resolved_face_emits_their_payload(self):
        r = PickResult(instance_index=2, instance_name='wing_0',
                       face='Boss1.top', point=(1.0, 2.0, 3.0))
        assert r.as_signal_payload() == FacePick(
            instance_name='wing_0', face_identifier='Boss1.top',
            point=(1.0, 2.0, 3.0))

    def test_the_payload_field_names_are_the_outlines(self):
        """Named exactly as published, so ui/picking.py landing later is a
        mechanical swap rather than a translation layer."""
        fp = FacePick(instance_name='hull', face_identifier='Boss1.bottom')
        assert fp.instance_name == 'hull'
        assert fp.face_identifier == 'Boss1.bottom'

    def test_an_instance_without_a_face_emits_none(self):
        """The outline defines the signal as FacePick | SurfacePick | None
        and keeps partSelected unchanged. So an instance whose face could
        not be named is still reported — by the signal that already
        reports instances. This one stays quiet rather than emitting a
        half-answer, and nothing pick_at did regresses."""
        r = PickResult(instance_index=1, instance_name='hull',
                       reason='no named face could be placed')
        assert r.hit                       # the instance did resolve
        assert r.as_signal_payload() is None
        assert r.reason                    # and the refusal is explained

    def test_a_miss_emits_none(self):
        r = PickResult(instance_index=-1)
        assert not r.hit
        assert r.as_signal_payload() is None

    def test_the_richer_result_is_kept_off_the_wire(self):
        """PickResult carries what diagnostics and tests need; FacePick
        carries the two fields the UI asked for. Sending the former would
        be inventing a shape they did not ask for."""
        r = PickResult(instance_index=0, instance_name='a', face='F',
                       distance_m=0.5, reason=None)
        assert not isinstance(r.as_signal_payload(), PickResult)
        assert r.distance_m == 0.5

    def test_an_edge_stays_off_the_face_signal(self):
        """Mates are faces. The edge lives on PickResult for the
        context menu; faceSelected still emits FacePick."""
        r = PickResult(instance_index=0, instance_name='a', face='F',
                       edge='F.edge_0')
        assert r.as_signal_payload() == FacePick(instance_name='a',
                                                face_identifier='F')
        assert r.edge == 'F.edge_0'

    def test_the_tolerance_is_the_outlines_number(self):
        """"nearest face whose plane contains the point within 0.1 mm" —
        stated there so it is not invented twice, so it is taken rather
        than re-derived."""
        assert DEFAULT_TOLERANCE_M == pytest.approx(1.0e-4)


# ── the viewport and shader wiring ───────────────────────────────────────────
#
# Asserted against the class and the shader source, not a live widget:
# QOpenGLWidget's constructor calls abort() under QT_QPA_PLATFORM=offscreen,
# which is how the hardware job runs, so nothing in this suite constructs
# one. What a GPU would add is the two bytes, and their arithmetic is
# pinned above through encode_depth.

from kenforma.ui.gl.viewport import KenformaGLViewport      # noqa: E402
from kenforma.ui.gl.shaders import _FRAG_TEMPLATE           # noqa: E402


class TestShaderWritesTheDepth:

    def test_the_scale_uniform_is_declared(self):
        assert 'uniform float uPickTScale;' in _FRAG_TEMPLATE

    def test_the_pick_write_uses_all_four_channels(self):
        """It used to be vec4(id/255, 0, 0, 1) — green and blue written
        and thrown away, alpha written and read by nothing. The face
        channel took green and blue; the id's high byte took alpha. All
        32 bits carry something now, and it still costs no second target
        and no second pass."""
        assert 'vec4(id_lo / 255.0, hi / 255.0, lo / 255.0,' in _FRAG_TEMPLATE
        assert 'id_hi / 255.0);' in _FRAG_TEMPLATE
        assert 'vec4(float(id_pick) / 255.0, 0.0, 0.0, 1.0)' \
            not in _FRAG_TEMPLATE
        assert 'vec4(float(id_pick) / 255.0, hi / 255.0, lo / 255.0, 1.0)' \
            not in _FRAG_TEMPLATE

    def test_the_miss_sentinel_did_not_have_to_change(self):
        """Red 255 with alpha 255 is 65 535 under the new encoding, which
        is the reserved miss id — so no pixel the old shader wrote means
        something different now."""
        assert 'vec4(1.0, 0.0, 0.0, 1.0);  // miss sentinel' in _FRAG_TEMPLATE
        assert decode_instance_id((255, 0, 0, 255)) == MISS_ID

    def test_the_miss_sentinel_is_untouched(self):
        assert 'vec4(1.0, 0.0, 0.0, 1.0);  // miss sentinel' in _FRAG_TEMPLATE

    def test_the_depth_is_taken_after_the_transparency_hops(self):
        """A click through a transparent shell means the face behind it,
        so the encoded distance has to be the final hit, not the first."""
        assert 't_hit = t_cur;' in _FRAG_TEMPLATE

    def test_the_scale_is_guarded_against_zero(self):
        assert 'max(uPickTScale, 1e-6)' in _FRAG_TEMPLATE


class TestViewportWiring:

    def test_pick_at_and_pick_face_at_share_one_readback(self):
        """The dpr bug this file's sibling just fixed was two call sites
        computing the same thing differently. One GL path, deliberately."""
        for fn in (KenformaGLViewport.pick_at,
                   KenformaGLViewport.pick_face_at):
            assert '_read_pick_pixel' in fn.__code__.co_names

    def test_click_and_box_share_the_region_readback(self):
        """A third glReadPixels would be the dpr bug again. Click is
        1×1; box-select is the rubber-band; both size themselves
        through _read_pick_region."""
        assert '_read_pick_region' in \
            KenformaGLViewport._read_pick_pixel.__code__.co_names
        assert '_read_pick_region' in \
            KenformaGLViewport._read_pick_rect.__code__.co_names

    def test_box_select_prefers_the_pick_buffer(self):
        names = KenformaGLViewport.emit_box_pick.__code__.co_names
        consts = KenformaGLViewport.emit_box_pick.__code__.co_consts
        assert '_pick_visible_for_box' in consts
        assert '_box_targets' in names

    def test_pick_at_still_returns_the_instance_byte(self):
        assert callable(KenformaGLViewport.pick_at)
        assert 'rgba' in KenformaGLViewport.pick_at.__code__.co_varnames

    def test_the_uniform_is_set_every_frame(self):
        assert 'uPickTScale' in KenformaGLViewport._paint_frame_body.__code__.co_consts

    def test_the_scale_comes_from_the_camera(self):
        assert 'pick_depth_scale' in \
            KenformaGLViewport._paint_frame_body.__code__.co_names

    def test_the_signal_is_named_as_the_outline_specifies(self):
        """faceSelected, not a name of my own choosing."""
        from kenforma.ui.gl import _GL_AVAILABLE
        if _GL_AVAILABLE:
            assert hasattr(KenformaGLViewport, 'faceSelected')
            assert not hasattr(KenformaGLViewport, 'facePicked')

    def test_partselected_is_untouched(self):
        """The outline says "partSelected stays as it is. Nothing existing
        changes shape." It is also what still reports an instance whose
        face could not be named."""
        from kenforma.ui.gl import _GL_AVAILABLE
        if _GL_AVAILABLE:
            assert hasattr(KenformaGLViewport, 'partSelected')

    def test_emit_face_pick_goes_through_pick_edge_at(self):
        """The click path names an edge when the solid can. The signal
        stays a FacePick — mates are faces."""
        assert 'pick_edge_at' in \
            KenformaGLViewport.emit_face_pick.__code__.co_names

    def test_pick_edge_at_goes_through_pick_face_at(self):
        """One GL readback. A second ``_read_pick_pixel`` would be the
        dpr bug again."""
        names = KenformaGLViewport.pick_edge_at.__code__.co_names
        assert 'pick_face_at' in names
        assert '_read_pick_pixel' not in names

    def test_the_resolver_cache_is_keyed_by_part_identity(self, bracket):
        """Two instances of the same part share one resolver; deriving 45
        faces per click would be paid once per instance otherwise."""
        assert '_pick_resolver_key' in (
            KenformaGLViewport._face_resolver.__code__.co_names)
        assert 'id' in KenformaGLViewport._pick_resolver_key.__code__.co_names

        class _V:
            _face_resolver = KenformaGLViewport._face_resolver
            _pick_resolver_key = KenformaGLViewport._pick_resolver_key
            _evict_stale_resolvers = KenformaGLViewport._evict_stale_resolvers

            def __init__(self):
                self._face_resolvers = {}

        view = _V()
        first = view._face_resolver(bracket)
        second = view._face_resolver(bracket)
        assert first is second
        assert view._pick_resolver_key(bracket)[0] == id(bracket)

    def test_the_edge_resolver_cache_is_keyed_the_same_way(self, bracket):
        assert '_pick_resolver_key' in (
            KenformaGLViewport._edge_resolver.__code__.co_names)
        assert 'EdgeResolver' in \
            KenformaGLViewport._edge_resolver.__code__.co_names
        assert 'id' in KenformaGLViewport._pick_resolver_key.__code__.co_names

        class _V:
            _edge_resolver = KenformaGLViewport._edge_resolver
            _pick_resolver_key = KenformaGLViewport._pick_resolver_key
            _evict_stale_resolvers = KenformaGLViewport._evict_stale_resolvers

            def __init__(self):
                self._edge_resolvers = {}

        view = _V()
        first = view._edge_resolver(bracket)
        second = view._edge_resolver(bracket)
        assert first is second
        assert view._pick_resolver_key(bracket)[0] == id(bracket)


class TestPickDepthScale:
    """pick_depth_scale is arithmetic on the camera, so it runs here
    bound to a stand-in rather than a widget."""

    class _Cam:
        def __init__(self, d):
            self.distance = d

    class _V:
        PICK_DEPTH_SCALE_FACTOR = KenformaGLViewport.PICK_DEPTH_SCALE_FACTOR
        pick_depth_scale = KenformaGLViewport.pick_depth_scale

        def __init__(self, d):
            self._camera = TestPickDepthScale._Cam(d)

    def test_it_scales_with_the_camera_distance(self):
        assert self._V(0.6).pick_depth_scale() == pytest.approx(1.8)

    def test_it_covers_a_part_framed_by_fit(self):
        """fit() sets distance = span * 2.2, so the far side of the part
        sits at about distance + span/2. 3x distance clears that with
        room, and a hit past the range is refused rather than mis-placed."""
        span = 0.25
        distance = span * 2.2
        assert self._V(distance).pick_depth_scale() > distance + span

    def test_a_collapsed_camera_does_not_give_a_zero_scale(self):
        assert self._V(0.0).pick_depth_scale() > 0.0


# ── the 8-instance ceiling ───────────────────────────────────────────────────
#
# The per-instance material arrays were a fixed `[8]` while the viewport
# uploaded `uNumInstances = min(n, 8)` and the shader clamped the instance
# id to `uNumInstances - 1`. On starfighter.kenforma — 13 instances — that
# mapped ids 8..12 onto instance 7. Wrong colour in the 3D viewport, and
# wrong identity everywhere picking is consumed: partSelected's name, and
# the face picking built on top of it.
#
# Nothing warned. It is the same shape as the dpr mismatch: a limit that
# one side enforced and the other did not know about.

class TestTheMaterialsAreATextureNow:
    """The uniform arrays are gone. They were sized to the scene by a
    placeholder, which fixed the 8-instance ceiling and then hit the next
    one: vec3[N] plus three float[N] costs about 4N fragment uniform
    vectors and GL 3.3 guarantees 1 024, so 255 was the wall. R1 stage 2
    needs a thousand instances.

    One texture row per instance, indexed by the same 16-bit id the pick
    pixel carries, and there is no budget left to run out of."""

    def test_the_starfighter_needs_more_than_eight(self):
        """The premise that started this, from the shipped example."""
        asm = KenformaRunner().run('examples/starfighter.kenforma').assembly
        with_parts = [i for i in asm.instances if i.part is not None]
        assert len(with_parts) == 13

    def test_the_uniform_arrays_are_gone_from_the_shader(self):
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        for name in ('uAlbedoArr', 'uRoughnessArr', 'uMetalnessArr',
                     'uTransparencyArr'):
            assert name not in _FRAG_TEMPLATE

    def test_the_placeholder_is_gone_with_them(self):
        """apply_frag_template is strict both ways, so a caller still
        passing INSTANCE_ARRAY_SIZE would raise rather than quietly
        substitute nothing."""
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        assert 'INSTANCE_ARRAY_SIZE' not in _FRAG_TEMPLATE

    def test_the_shader_samples_the_texture(self):
        from kenforma.gpu.material_texture import material_fetch_glsl
        src = material_fetch_glsl()
        assert 'uniform sampler2D uMaterialTex;' in src
        assert 'texelFetch(uMaterialTex, ivec2(0, i), 0)' in src
        assert 'texelFetch(uMaterialTex, ivec2(1, i), 0)' in src

    def test_the_shader_reads_the_channels_the_packer_writes(self):
        """Both halves of one layout. If they drift, every material is
        plausible and wrong."""
        from kenforma.gpu.material_texture import material_fetch_glsl
        from kenforma.gpu import material_texture as mt
        src = material_fetch_glsl()
        assert mt.ALBEDO_TEXEL == 0 and mt.DETAIL_TEXEL == 1
        assert mt.ROUGHNESS_CHANNEL == 3        # .a of texel 0
        assert mt.METALNESS_CHANNEL == 0        # .r of texel 1
        assert mt.TRANSPARENCY_CHANNEL == 1     # .g of texel 1
        assert 'matAlbedo(int i)       { return _mat0(i).rgb; }' in src
        assert 'matRoughness(int i)    { return _mat0(i).a; }' in src
        assert 'matMetalness(int i)    { return _mat1(i).r; }' in src
        assert 'matTransparency(int i) { return _mat1(i).g; }' in src

    def test_every_material_read_goes_through_the_accessors(self):
        """Nine call sites read these values. One indexing convention."""
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        for old in ('uAlbedoArr[', 'uRoughnessArr[', 'uMetalnessArr[',
                    'uTransparencyArr['):
            assert old not in _FRAG_TEMPLATE

    def test_the_upload_sends_every_instance(self):
        """It used to send a capped prefix. There is no cap to apply."""
        import inspect
        src = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert '[:8]' not in src
        assert 'instance_array_size' not in src
        assert 'len(assembly_parts)' in src
        assert '_upload_material_texture' in src

    def test_the_material_cap_no_longer_exists(self):
        assert not hasattr(KenformaGLViewport, 'MAX_MATERIAL_INSTANCES')
        assert not hasattr(KenformaGLViewport, 'instance_array_size')
        assert KenformaGLViewport.PICK_ID_SMALL_MAX == 65534
        assert KenformaGLViewport.MAX_PICKABLE_INSTANCES == 16777214

    def test_the_shader_build_passes_no_size(self):
        import inspect
        src = inspect.getsource(KenformaGLViewport._rebuild_shader)
        assert 'INSTANCE_ARRAY_SIZE' not in src

    def test_a_thousand_instances_pack(self):
        """The number stage 2's exit criterion turns on."""
        from kenforma.gpu.material_texture import (
            TEXELS_PER_INSTANCE, pack_materials)
        rows = pack_materials([((0.1, 0.2, 0.3), 0.4, 0.5)] * 1000,
                              [1.0] * 1000)
        assert rows.shape == (1000, TEXELS_PER_INSTANCE, 4)


@pytest.fixture(scope='module')
def instances():
    """The starfighter's instances that carry a part. Module-scoped: a
    class-scoped fixture defined as an instance method is deprecated, and
    the suite's warning policy is `default`, so a warning added here is
    noise in every run."""
    asm = KenformaRunner().run('examples/starfighter.kenforma').assembly
    return [i for i in asm.instances if i.part is not None]


class TestThirteenInstancesGiveThirteenDistinctIds:
    """The regression test the fix exists for, run offscreen.

    A GL context is what turns a click into a byte, and there is none
    here. What is testable — and what was actually broken — is everything
    either side of that byte: the shader is told the scene's size, the
    clamp bound is the true instance count, and each id resolves to its
    own instance. Feeding the 13 bytes a correct pick pass would produce
    exercises exactly the path that misattributed five of them.
    """

    def test_every_id_resolves_to_its_own_instance(self, instances):
        # The clamp bound is the true instance count now: the materials
        # are a texture row per instance, so there is no array length to
        # fold an id into.
        n = len(instances)
        seen = {}
        for idx in range(len(instances)):
            r, a = encode_instance_id(idx)
            rgba = (r, 0x40, 0x00, a)              # a plausible pick pixel
            got, _, _ = decode_pick_pixel(rgba, 1.0)
            assert got == idx                       # the id survives
            assert got < n, 'the clamp bound would fold this id onto another'
            seen[got] = instances[got].name
        assert len(seen) == 13

    def test_ids_eight_through_twelve_are_no_longer_folded_onto_seven(
            self, instances):
        """The specific symptom: with the arrays at [8] and uNumInstances
        clamped to 8, `clamp(id, 0, 7)` made every one of these report as
        instance 7 — so five of the starfighter's parts were unpickable
        and wore the wrong colour."""
        n = len(instances)
        folded = [i for i in range(8, 13) if i >= n]
        assert folded == [], f'ids {folded} still exceed the clamp bound {n}'
        names = {instances[i].name for i in range(8, 13)}
        assert instances[7].name not in names or len(names) == 5

    def test_the_names_behind_those_ids_are_distinct_from_sevens(
            self, instances):
        seventh = instances[7].name
        wrongly_reported = [instances[i].name for i in range(8, 13)]
        assert all(isinstance(x, str) for x in wrongly_reported)
        # They are real, separate instances — which is why reporting them
        # all as `seventh` was wrong rather than merely imprecise.
        assert len({seventh, *wrongly_reported}) >= 2


class TestTheSixteenBitInstanceId:
    """R1 stage 2's exit criterion is a 1 000-instance assembly. The id
    travelled in one byte, so 745 of them would have folded onto index
    254 — the 8-instance ceiling one level up, and just as silent.

    Alpha was the byte to take: written as 1.0, read by nothing. The
    depth in green/blue is untouched, so face picking keeps its 16 bits
    and the pick pixel now uses all 32.
    """

    @pytest.mark.parametrize('want', [0, 1, 7, 254, 255, 256, 999, 1000,
                                      4095, 65533, 65534])
    def test_the_round_trip(self, want):
        r, a = encode_instance_id(want)
        assert decode_instance_id((r, 0x11, 0x22, a)) == want

    def test_red_is_the_low_byte_and_alpha_the_high(self):
        assert encode_instance_id(0x1234) == (0x34, 0x12)

    def test_the_miss_id_is_reserved(self):
        assert MISS_ID == 65535
        assert decode_instance_id((255, 0, 0, 255)) == MISS_ID
        idx, dist, why = decode_pick_pixel((255, 0x40, 0, 255), 1.0)
        assert idx == -1 and dist is None and why

    def test_instance_255_is_no_longer_a_miss(self):
        """The bug the old encoding could not avoid: one real instance
        wore the miss sentinel's byte."""
        r, a = encode_instance_id(255)
        assert (r, a) == (255, 0)
        idx, _, _ = decode_pick_pixel((r, 0x40, 0x00, a), 1.0)
        assert idx == 255

    def test_the_depth_channels_are_untouched(self):
        """Face picking's 16 bits of depth must not have paid for this."""
        for frac in (0.001, 0.5, 0.999):
            g, b = encode_depth(frac * 3.0, 3.0)
            r, a = encode_instance_id(1000)
            idx, dist, why = decode_pick_pixel((r, g, b, a), 3.0)
            assert idx == 1000
            assert why is None
            assert dist == pytest.approx(frac * 3.0, abs=1e-4)

    def test_an_id_out_of_range_refuses_rather_than_wrapping(self):
        """The 16-bit pack used to mask. Wrapping 70 000 onto 4 464 is
        the silent fold this ceiling existed to stop."""
        with pytest.raises(ValueError, match='exceeds'):
            encode_instance_id(70000)
        with pytest.raises(ValueError, match='exceeds'):
            encode_instance_id(65535)

    def test_the_viewport_decodes_through_the_same_function(self):
        """Two readers of one encoding is how the dpr bug and the
        8-instance ceiling both happened."""
        import inspect
        src = inspect.getsource(KenformaGLViewport.pick_at)
        assert 'decode_instance_id' in src
        assert 'miss_id_for_bits' in src
        assert 'pick_id_bits_for_count' in src
        assert 'rgba[0]' not in src, 'reading red alone is no longer enough'


class TestPickBufferRectangle:
    """Box-select reads the same encoding over a rectangle, not 1×1."""

    def test_instance_ids_skip_the_miss(self):
        r0, a0 = encode_instance_id(0)
        r3, a3 = encode_instance_id(3)
        miss = (255, 0, 0, 255)
        pixels = [
            (r0, 0x10, 0x00, a0),
            miss,
            (r3, 0x20, 0x00, a3),
            (r0, 0x11, 0x00, a0),
        ]
        assert instance_ids_from_rgba(pixels) == frozenset({0, 3})

    def test_an_empty_buffer_is_empty_not_a_miss_id(self):
        assert instance_ids_from_rgba([(255, 0, 0, 255)]) == frozenset()

    def test_unique_hits_dedupe_the_same_depth_code(self):
        r, a = encode_instance_id(2)
        g, b = encode_depth(0.5, 1.0)
        other_g, other_b = encode_depth(0.8, 1.0)
        rgba = np.array([
            [[r, g, b, a], [r, g, b, a]],
            [[255, 0, 0, 255], [r, other_g, other_b, a]],
        ], dtype=np.uint8)
        hits = unique_pick_hits(rgba, 1.0)
        assert [(idx, x, y) for idx, _d, x, y in hits] == [
            (2, 0, 0), (2, 1, 1),
        ]
        assert hits[0][1] == pytest.approx(0.5, abs=1e-4)
        assert hits[1][1] == pytest.approx(0.8, abs=1e-4)

    def test_saturated_depth_counts_as_an_instance_only(self):
        r, a = encode_instance_id(4)
        pixels = [(r, 255, 255, a)]
        assert instance_ids_from_rgba(pixels) == frozenset({4})
        assert unique_pick_hits(pixels, 1.0) == []


class TestFacesFromThePickRect:
    """The box names the face a click would name, from the same bytes."""

    def test_a_plate_pixel_is_the_top_not_the_bottom(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='wide', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (-500 * mm, -200 * mm), (500 * mm, -200 * mm),
                (500 * mm, 200 * mm), (-500 * mm, 200 * mm),
            ], name='p')
            return sk

        part.extrude(outline, depth=10 * mm, name='Plate')

        class _Cam:
            distance = 1.0
            target = (0.0, 0.0, 0.0)
            fov = 90.0

            def position(self):
                return (0.0, 0.0, 1.0)

        class _V:
            _faces_from_pick_rect = KenformaGLViewport._faces_from_pick_rect
            _face_resolver = KenformaGLViewport._face_resolver
            _has_pick_scene = KenformaGLViewport._has_pick_scene
            _body_at_pick_index = KenformaGLViewport._body_at_pick_index
            _along_ray_is_cap = KenformaGLViewport._along_ray_is_cap
            _depth_bits = KenformaGLViewport._depth_bits
            PICK_DEPTH_SCALE_FACTOR = (
                KenformaGLViewport.PICK_DEPTH_SCALE_FACTOR)
            pick_depth_scale = KenformaGLViewport.pick_depth_scale

            def __init__(self):
                self._camera = _Cam()
                self._clip_plane = None
                self._assembly_instances = [
                    type('I', (), {
                        'name': 'plate',
                        'part': part,
                        'transform': np.eye(4),
                    })(),
                ]
                self._face_resolvers = {}

            def framebuffer_size(self):
                return 200, 100

        # Widget centre projects the look target. Plate.top is 0.99 m
        # along that ray (eye at z=1, top at z=0.01).
        t_scale = _V().pick_depth_scale()
        r, a = encode_instance_id(0)
        g, b = encode_depth(0.99, t_scale)
        rgba = np.array([[[r, g, b, a]]], dtype=np.uint8)
        keys = _V()._faces_from_pick_rect(100, 50, 1, 1, rgba)
        assert keys == frozenset({('plate', 'Plate.top')})
        assert ('plate', 'Plate.bottom') not in keys

    def test_pick_visible_decodes_instance_ids_from_the_rect(self):
        from kenforma.ui.box_select import InstanceTarget, PickVisible

        r, a = encode_instance_id(2)
        rgba = np.array([[[r, 0x10, 0x00, a], [255, 0, 0, 255]]],
                        dtype=np.uint8)

        class _V:
            _pick_visible_for_box = KenformaGLViewport._pick_visible_for_box
            _visible_sets = KenformaGLViewport._visible_sets
            _assembly_instances = [None, None, None]
            _select_through = False

            def _box_filter_mode(self):
                return 'auto'

            def _scene_has_transparent(self):
                return False

            def _read_pick_rect(self, x0, y0, x1, y1):
                return 0, 0, 2, 1, rgba

        targets = [InstanceTarget(2, 'bolt', 0, 0, 10, 10)]
        got = _V()._pick_visible_for_box(0, 0, 10, 10, targets)
        assert got == PickVisible(instances=frozenset({2}))

    def test_a_failed_readback_is_none_not_an_empty_set(self):
        class _V:
            _pick_visible_for_box = KenformaGLViewport._pick_visible_for_box

            def _read_pick_rect(self, x0, y0, x1, y1):
                return None

        assert _V()._pick_visible_for_box(0, 0, 10, 10, []) is None


# ── the click that was never wired to the signal ─────────────────────────────
#
# The widget could resolve a click to a named face and emit faceSelected,
# and nothing called it. mouseReleaseEvent ran pick_at and
# set_selected_instance, so the signal the UI seat's mate gesture listens
# on never fired from a real click — the two halves were built to the same
# interface and never joined.
#
# The join is one pick pass, not two: emit_face_pick already renders the
# pick pass and reads the pixel back, and its result carries the instance
# index pick_at would have returned.


class _FakePos:
    def __init__(self, x, y):
        self._x, self._y = x, y

    def x(self):
        return self._x

    def y(self):
        return self._y


class _FakeEvent:
    def __init__(self, x, y):
        self._pos = _FakePos(x, y)

    def pos(self):
        return self._pos


class _ClickWidget:
    """mouseReleaseEvent's own code, on a stand-in.

    The widget cannot be constructed here — QOpenGLWidget's constructor
    calls abort() under the offscreen platform plugin, which would take
    the whole run with it — so the real bound method runs against fakes.
    """

    _CLICK_VS_DRAG_TOLERANCE_PX_SQ = \
        KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ
    mouseReleaseEvent = KenformaGLViewport.mouseReleaseEvent
    _drag_exceeds_click = KenformaGLViewport._drag_exceeds_click
    _hide_box_band = KenformaGLViewport._hide_box_band

    def __init__(self, result, button, press_at=(10, 10)):
        from kenforma.gpu.face_pick import PickResult
        self._result = result if result is not None else PickResult(-1)
        self._mouse_btn = button
        self._press_pos = _FakePos(*press_at)
        self._box_current = None
        self._box_band = None
        self.face_picks = []
        self.box_picks = []
        self.pick_at_calls = []
        self.selected = []

    def emit_face_pick(self, mx, my):
        self.face_picks.append((mx, my))
        return self._result

    def emit_box_pick(self, x0, y0, x1, y1):
        self.box_picks.append((x0, y0, x1, y1))
        return None

    def pick_at(self, mx, my):            # must not be reached
        self.pick_at_calls.append((mx, my))
        return 0

    def set_selected_instance(self, idx):
        self.selected.append(idx)


class TestTheClickReachesTheSignal:

    def _left(self):
        from PyQt6.QtCore import Qt
        return Qt.MouseButton.LeftButton

    def _right(self):
        from PyQt6.QtCore import Qt
        return Qt.MouseButton.RightButton

    def setup_method(self):
        require_qt('PyQt6.QtCore', allow_module_level=False)

    def test_a_click_emits_the_face_pick(self):
        from kenforma.gpu.face_pick import PickResult
        w = _ClickWidget(PickResult(3, 'Wing', 'Wing.top'), self._left())
        w.mouseReleaseEvent(_FakeEvent(11, 12))
        assert w.face_picks == [(11, 12)]
        assert w.box_picks == []

    def test_the_selection_comes_from_that_same_result(self):
        from kenforma.gpu.face_pick import PickResult
        w = _ClickWidget(PickResult(3, 'Wing', 'Wing.top'), self._left())
        w.mouseReleaseEvent(_FakeEvent(11, 12))
        assert w.selected == [3]

    def test_only_one_pick_pass_runs(self):
        """Calling pick_at as well would render the same frame a second
        time to learn the same number."""
        from kenforma.gpu.face_pick import PickResult
        w = _ClickWidget(PickResult(3), self._left())
        w.mouseReleaseEvent(_FakeEvent(11, 12))
        assert w.pick_at_calls == []

    def test_a_miss_still_clears_the_selection(self):
        """PickResult(-1) is pick_at's -1: the contract did not change."""
        from kenforma.gpu.face_pick import PickResult
        w = _ClickWidget(PickResult(-1, reason='ray hit nothing'),
                         self._left())
        w.mouseReleaseEvent(_FakeEvent(11, 12))
        assert w.selected == [-1]

    def test_a_drag_picks_nothing(self):
        from kenforma.gpu.face_pick import PickResult
        w = _ClickWidget(PickResult(3), self._left(), press_at=(10, 10))
        w.mouseReleaseEvent(_FakeEvent(200, 200))
        assert w.face_picks == [] and w.selected == []
        assert w.box_picks == [(10, 10, 200, 200)]

    def test_a_right_click_picks_nothing(self):
        from kenforma.gpu.face_pick import PickResult
        w = _ClickWidget(PickResult(3), self._right())
        w.mouseReleaseEvent(_FakeEvent(11, 12))
        assert w.face_picks == [] and w.selected == []

    def test_a_click_at_the_drag_tolerance_still_picks(self):
        """7 px in each axis is 98, which is over 49 — so the boundary
        this checks is the one the constant actually draws."""
        from kenforma.gpu.face_pick import PickResult
        assert KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ == 49
        w = _ClickWidget(PickResult(3), self._left(), press_at=(10, 10))
        w.mouseReleaseEvent(_FakeEvent(15, 12))     # 25 + 4 = 29 <= 49
        assert w.face_picks == [(15, 12)]

    def test_the_press_position_is_cleared(self):
        from kenforma.gpu.face_pick import PickResult
        w = _ClickWidget(PickResult(3), self._left())
        w.mouseReleaseEvent(_FakeEvent(11, 12))
        assert w._press_pos is None


class TestQtIsImportedWithoutOpenGL:
    """The mouse handlers need Qt's enums and nothing else. They used to
    get them from an import guarded on `_GL_AVAILABLE`, which is stricter
    than PyQt6: it needs PyOpenGL too. On a machine with PyQt6 and no
    PyOpenGL, `Qt` was never bound and mouseReleaseEvent raised
    `NameError: name 'Qt' is not defined` at its first line.

    A test that merely asserts `viewport.Qt is not None` would pass in
    *this* tier without the fix, because the sandbox has both packages —
    it would only fail where the bug already showed. So the environment
    is reproduced instead: a subprocess that makes PyOpenGL unimportable
    and then does what a click does. That fails without the fix wherever
    it runs.
    """

    SCRIPT = """
import builtins, sys
_real = builtins.__import__
def _fake(name, *a, **k):
    if name == 'OpenGL' or name.startswith('OpenGL.'):
        raise ImportError('simulated: no PyOpenGL')
    return _real(name, *a, **k)
builtins.__import__ = _fake
for m in [m for m in sys.modules if m.startswith(('kenforma', 'OpenGL'))]:
    del sys.modules[m]

from kenforma.ui.gl import _GL_AVAILABLE
assert _GL_AVAILABLE is False, 'the probe did not see the missing PyOpenGL'

import kenforma.ui.gl.viewport as vp
from kenforma.gpu.face_pick import PickResult
from PyQt6.QtCore import Qt

class _P:
    def __init__(s, x, y): s._x, s._y = x, y
    def x(s): return s._x
    def y(s): return s._y

class _E:
    def __init__(s, x, y): s._p = _P(x, y)
    def pos(s): return s._p

class W:
    _CLICK_VS_DRAG_TOLERANCE_PX_SQ = 49
    mouseReleaseEvent = vp.KenformaGLViewport.mouseReleaseEvent
    _drag_exceeds_click = vp.KenformaGLViewport._drag_exceeds_click
    _hide_box_band = vp.KenformaGLViewport._hide_box_band
    _mouse_btn = Qt.MouseButton.LeftButton
    _press_pos = _P(10, 10)
    _box_band = None
    _box_current = None
    def emit_face_pick(s, x, y):
        s.got = (x, y)
        return PickResult(3)
    def set_selected_instance(s, i):
        s.sel = i

w = W()
w.mouseReleaseEvent(_E(11, 12))
assert w.got == (11, 12) and w.sel == 3
print('OK')
"""

    def setup_method(self):
        require_qt('PyQt6.QtCore', allow_module_level=False)

    def test_a_click_works_with_pyqt6_and_no_pyopengl(self):
        import subprocess
        import sys
        out = subprocess.run([sys.executable, '-c', self.SCRIPT],
                             capture_output=True, text=True)
        assert out.returncode == 0, out.stderr[-2000:]
        assert out.stdout.strip().endswith('OK')

    def test_the_import_sits_outside_the_gl_guard(self):
        """Stated as well as exercised: the handlers do not touch GL, so
        they must not depend on GL being importable."""
        import pathlib
        src = (pathlib.Path(__file__).parent.parent
               / 'kenforma' / 'ui' / 'gl' / 'viewport.py').read_text(encoding='utf-8')
        qt_import = src.index('from PyQt6.QtCore import Qt')
        gl_guard = src.index('if _GL_AVAILABLE:')
        assert qt_import < gl_guard, 'Qt is imported under the GL guard again'

    def test_it_is_bound_here_too(self):
        import kenforma.ui.gl.viewport as vp
        assert vp.Qt is not None


class TestFacePickIsTheUiSeatsClass:
    """It was declared here with a note saying it should become an import
    the moment kenforma/ui/picking.py existed. Two declarations of one
    wire format is how they drift."""

    def test_it_is_the_same_class(self):
        from kenforma.gpu.face_pick import FacePick as GpuFacePick
        from kenforma.ui.picking import FacePick as UiFacePick
        assert GpuFacePick is UiFacePick

    def test_importing_it_drags_in_neither_qt_nor_opengl(self):
        """kenforma.ui.picking is deliberately free of both — its own
        docstring says so — which is what makes a gpu-to-ui import here
        cost nothing."""
        import subprocess
        import sys
        out = subprocess.run(
            [sys.executable, '-c',
             'import sys; import kenforma.gpu.face_pick; '
             'print("PyQt6" in sys.modules, "OpenGL" in sys.modules)'],
            capture_output=True, text=True, check=True)
        assert out.stdout.strip() == 'False False'


class TestVisiblePickRules:
    """The release path, the shared depth window, and a failed read."""

    def test_a_box_unions_two_passes_and_uses_each_depth(self):
        """Opaque pass, then the housing pass. Faces use that pass's depth."""
        import numpy as np
        from kenforma.gpu.face_pick import encode_pick_pixel
        from kenforma.ui.box_select import FaceTarget
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = KenformaGLViewport.__new__(KenformaGLViewport)
        opaque = object()
        housing = object()

        class _Inst:
            def __init__(self, name, part, alpha):
                self.name = name
                self.part = part
                self.transparency = alpha
                self.transform = np.eye(4)

        view._assembly_instances = [
            _Inst('part', opaque, 1.0),
            _Inst('shell', housing, 0.5),
        ]
        view._part_ref = None
        view._clip_plane = None
        view._select_through = False
        view._box_filter = 'auto'
        view._pick_keep_transparent = False

        class _Cam:
            def position(self):
                return (0.0, -2.0, 0.0)

            target = (0.0, 0.0, 0.0)
            fov = 45.0

        view._camera = _Cam()
        view.framebuffer_size = lambda: (8, 8)
        view.pick_depth_scale = lambda: 10.0
        seen = []

        def face_resolver(part):
            class _R:
                def resolve(self, local):
                    dist = float(np.linalg.norm(
                        np.asarray(local, dtype=float) - np.array([0.0, -2.0, 0.0])))
                    seen.append((part, dist))
                    if part is housing:
                        return 'Shell.front', None
                    return 'Part.front', None
            return _R()

        view._face_resolver = face_resolver
        rgba1 = np.zeros((2, 2, 4), dtype=np.uint8)
        rgba1[:] = encode_pick_pixel(0, 4.0, 10.0)
        rgba2 = np.zeros((2, 2, 4), dtype=np.uint8)
        rgba2[:] = encode_pick_pixel(1, 1.2, 10.0)
        buffers = [rgba1, rgba2]

        def reader(_x0, _y0, _x1, _y1):
            return (0, 0, 2, 2, buffers.pop(0))

        view._read_pick_rect = reader
        hit = KenformaGLViewport._pick_visible_for_box(
            view, 0, 0, 4, 4, [FaceTarget('shell', 'Shell.front', 1, 1)])
        assert hit.instances == frozenset({0, 1})
        assert ('part', 'Part.front') in hit.faces
        assert ('shell', 'Shell.front') in hit.faces
        housing_depths = [dist for part, dist in seen if part is housing]
        assert housing_depths
        assert housing_depths[0] == pytest.approx(1.2, abs=0.05)
        assert all(dist < 2.0 for dist in housing_depths)
        assert view._pick_keep_transparent is False

    def test_the_shader_threshold_matches_the_python_constant(self):
        from kenforma.gpu.face_pick import TRANSPARENT_ALPHA
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        assert f'const float   kTransparentAlpha = {TRANSPARENT_ALPHA};' \
            in _FRAG_TEMPLATE
        assert 'alpha >= kTransparentAlpha' in _FRAG_TEMPLATE
        assert 'alpha >= 0.5' not in _FRAG_TEMPLATE
        # The hop, and only the hop, reads the second-pass uniform.
        pick = _FRAG_TEMPLATE.split('if (uPickMode > 0)', 1)[1]
        pick = pick.split('if (t < 0.0)', 1)[0] + pick.split(
            'if (uPickMode > 0)', 1)[0]
        # Re-slice the pick block up to the shade path.
        block = _FRAG_TEMPLATE.split('if (uPickMode > 0)', 1)[1]
        block = block.split('if (t < 0.0) {', 1)[0]
        # The keep-transparent break sits in the hop, which is after the miss.
        hop = _FRAG_TEMPLATE.split('if (uPickMode > 0)', 1)[1]
        hop = hop.split('Single-layer transparency', 1)[0]
        assert 'uPickKeepTransparent' in hop
        shade = _FRAG_TEMPLATE.split('Single-layer transparency', 1)[1]
        assert 'uPickKeepTransparent' not in shade

    @pytest.mark.parametrize('depth_bits', [16, 8])
    def test_cap_and_edge_share_the_along_ray_window(self, depth_bits):
        from kenforma.gpu.face_pick import (
            DEFAULT_TOLERANCE_M, along_ray_matches, along_ray_tolerance_m,
            packed_depth_step_m)
        scale = 2.55
        step = packed_depth_step_m(scale, depth_bits)
        window = along_ray_tolerance_m(scale, depth_bits)
        assert window == pytest.approx(max(DEFAULT_TOLERANCE_M, step))
        plane = 1.0
        assert along_ray_matches(plane, plane + 0.5 * step, scale, depth_bits)
        assert not along_ray_matches(plane, plane + 2.0 * window, scale, depth_bits)

    def test_an_8_bit_step_reads_as_a_cap_and_a_16_bit_step_does_not(self):
        """N3: on the 8-bit pack a face within one step of the plane is a cap."""
        from kenforma.gpu.face_pick import along_ray_matches, packed_depth_step_m
        scale = 2.55
        step8 = packed_depth_step_m(scale, 8)
        plane = 1.0
        offset = 0.5 * step8
        assert along_ray_matches(plane, plane + offset, scale, 8)
        assert not along_ray_matches(plane, plane + offset, scale, 16)

    def test_a_failed_read_is_a_miss_logged_once(self, caplog):
        import logging
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._error = 'dead context'
        view._pick_read_fail_logged = False
        with caplog.at_level(logging.DEBUG, logger='kenforma.viewport'):
            first = KenformaGLViewport.pick_face_at(view, 3, 4)
            second = KenformaGLViewport.pick_face_at(view, 3, 4)
        assert first.instance_index == -1
        assert first.reason == 'pick read failed'
        assert first.face is None
        assert second.instance_index == -1
        assert len(caplog.records) == 1
        assert KenformaGLViewport.pick_at(view, 3, 4) == -1

    def test_part_run_faces_come_from_the_buffer(self):
        """A lone part has no instance table. Index 0 is still a face."""
        import numpy as np
        from kenforma.gpu.face_pick import encode_depth
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._assembly_instances = []
        view._part_ref = object()
        view._clip_plane = None

        class _Cam:
            def position(self):
                return (0.0, -2.0, 0.0)

            target = (0.0, 0.0, 0.0)
            fov = 45.0

        class _Resolver:
            def resolve(self, _local):
                return 'Plate.top', None

        view._camera = _Cam()
        view.framebuffer_size = lambda: (20, 20)
        view.pick_depth_scale = lambda: 3.0
        view._face_resolver = lambda _part: _Resolver()
        g, b = encode_depth(1.5, 3.0)
        rgba = np.zeros((2, 2, 4), dtype=np.uint8)
        rgba[:] = (0, g, b, 0)
        keys = KenformaGLViewport._faces_from_pick_rect(view, 0, 0, 2, 2, rgba)
        assert (None, 'Plate.top') in keys

def _edge_camera():
    class _Cam:
        def position(self):
            return (0.0, -4.0, 0.0)

        target = (0.0, 0.0, 0.0)
        fov = 45.0

    return _Cam()


def _paint_edge_samples(rgba, p0, p1, instance, scale, fb, instance_override=None):
    """Write the full buffer along the projected segment. Return sample pixels."""
    import numpy as np
    from kenforma.gpu.face_pick import camera_ray, encode_pick_pixel
    from kenforma.ui.box_select import project_gl, samples_along_segment

    cam = _edge_camera()
    a = project_gl(p0, cam.position(), cam.target, cam.fov, fb, fb)
    b = project_gl(p1, cam.position(), cam.target, cam.fov, fb, fb)
    chain = samples_along_segment(a[0], a[1], 0.0, b[0], b[1], 1.0)
    pixels = []
    for sx, sy, u in chain:
        point = (
            p0[0] + (p1[0] - p0[0]) * u,
            p0[1] + (p1[1] - p0[1]) * u,
            p0[2] + (p1[2] - p0[2]) * u,
        )
        ro, rd = camera_ray(sx, sy, fb, fb, cam.position(), cam.target, cam.fov)
        sample_t = float(np.dot(np.asarray(point) - ro, rd))
        pix = encode_pick_pixel(
            instance if instance_override is None else instance_override,
            sample_t, scale)
        lx = int(round(sx))
        ly = int(round(sy))
        rgba[ly, lx] = pix
        pixels.append((lx, ly))
    return pixels


def _edge_buffer_view(rgba, segments, clip=None, scale=10.0, fb=80):
    import numpy as np
    from kenforma.ui.gl.viewport import KenformaGLViewport

    view = KenformaGLViewport.__new__(KenformaGLViewport)

    class _Inst:
        def __init__(self):
            self.name = 'Plate'
            self.part = object()
            self.transparency = 1.0
            self.transform = np.eye(4)

    view._assembly_instances = [_Inst(), _Inst()]
    view._part_ref = None
    view._clip_plane = clip
    view._camera = _edge_camera()
    view.framebuffer_size = lambda: (fb, fb)
    view.pick_depth_scale = lambda: scale
    view._candidate_edge_segments = (
        lambda idx: list(segments) if int(idx) == 0 else [])
    return view


class TestEdgeSamplesAgainstTheFullBuffer:
    """E1 reads the buffer at the sample, not the deduped hit list."""

    def test_a_hidden_edge_is_dropped(self):
        import numpy as np
        from kenforma.gpu.face_pick import encode_pick_pixel
        from kenforma.ui.gl.viewport import KenformaGLViewport

        fb = 80
        scale = 10.0
        p0 = (-0.15, 0.0, 0.0)
        p1 = (0.15, 0.0, 0.0)
        rgba = np.zeros((fb, fb, 4), dtype=np.uint8)
        rgba[:] = (255, 0, 0, 255)
        # The owner appears, so the edge is a candidate, but every
        # sample pixel belongs to the body in front.
        rgba[0, 0] = encode_pick_pixel(0, 4.0, scale)
        _paint_edge_samples(rgba, p0, p1, 0, scale, fb, instance_override=1)
        view = _edge_buffer_view(
            rgba, [(0, 'Plate', 'Plate.top.edge_0', p0, p1)], scale=scale, fb=fb)
        keys = KenformaGLViewport._edges_from_pick_rect(view, 0, 0, fb, fb, rgba)
        assert keys == frozenset()

    def test_a_visible_edge_is_kept_when_unique_hits_miss_it(self):
        import numpy as np
        from kenforma.gpu.face_pick import encode_pick_pixel, unique_pick_hits
        from kenforma.ui.gl.viewport import KenformaGLViewport

        fb = 80
        scale = 10.0
        p0 = (-0.15, 0.0, 0.0)
        p1 = (0.15, 0.0, 0.0)
        rgba = np.zeros((fb, fb, 4), dtype=np.uint8)
        rgba[:] = (255, 0, 0, 255)
        samples = _paint_edge_samples(rgba, p0, p1, 0, scale, fb)
        # The first pixel of this depth code is not on the segment.
        # unique_pick_hits keeps that one and drops the rest.
        rgba[0, 0] = tuple(int(v) for v in rgba[samples[0][1], samples[0][0]])
        assert (0, 0) not in samples
        hits = {(x, y) for _i, _d, x, y in unique_pick_hits(rgba, scale)}
        assert (0, 0) in hits
        assert set(samples) - hits
        view = _edge_buffer_view(
            rgba, [(0, 'Plate', 'Plate.top.edge_0', p0, p1)], scale=scale, fb=fb)
        keys = KenformaGLViewport._edges_from_pick_rect(view, 0, 0, fb, fb, rgba)
        assert keys == frozenset({('Plate', 'Plate.top.edge_0')})

    def test_a_cap_pixel_adds_no_edge(self):
        import math
        import numpy as np
        from kenforma.gpu.face_pick import (
            camera_ray, encode_pick_pixel, plane_along_ray)
        from kenforma.ui.box_select import project_gl, samples_along_segment
        from kenforma.ui.gl.viewport import KenformaGLViewport

        fb = 80
        scale = 10.0
        # The edge lies on y = 0. The clip plane is that same plane.
        # Each neighbourhood pixel stores the plane distance along its
        # own centre ray, which is what a cap pixel in the pick buffer
        # actually holds.
        p0 = (-0.15, 0.0, 0.0)
        p1 = (0.15, 0.0, 0.0)
        plane = (0.0, 1.0, 0.0, 0.0)
        rgba = np.zeros((fb, fb, 4), dtype=np.uint8)
        rgba[:] = (255, 0, 0, 255)
        cam = _edge_camera()
        a = project_gl(p0, cam.position(), cam.target, cam.fov, fb, fb)
        b = project_gl(p1, cam.position(), cam.target, cam.fov, fb, fb)
        chain = samples_along_segment(a[0], a[1], 0.0, b[0], b[1], 1.0)
        for sx, sy, _u in chain:
            ix0 = math.floor(sx)
            iy0 = math.floor(sy)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    ix, iy = ix0 + dx, iy0 + dy
                    if not (0 <= ix < fb and 0 <= iy < fb):
                        continue
                    ro, rd = camera_ray(ix + 0.5, iy + 0.5, fb, fb,
                                        cam.position(), cam.target, cam.fov)
                    plane_t = plane_along_ray(ro, rd, plane)
                    if plane_t is None or plane_t <= 0.0:
                        continue
                    rgba[iy, ix] = encode_pick_pixel(0, plane_t, scale)
        view = _edge_buffer_view(
            rgba, [(0, 'Plate', 'Plate.top.edge_0', p0, p1)],
            clip=plane, scale=scale, fb=fb)
        keys = KenformaGLViewport._edges_from_pick_rect(view, 0, 0, fb, fb, rgba)
        assert keys == frozenset()

    def test_a_discarded_side_sample_adds_nothing(self):
        import numpy as np
        from kenforma.ui.gl.viewport import KenformaGLViewport

        fb = 80
        scale = 10.0
        # Kept half-space is y <= 0. The edge sits at y = 0.05, on the
        # clipped-away side, so the one-sided depth test must not
        # accept the owner pixels behind it.
        p0 = (-0.15, 0.05, 0.0)
        p1 = (0.15, 0.05, 0.0)
        rgba = np.zeros((fb, fb, 4), dtype=np.uint8)
        rgba[:] = (255, 0, 0, 255)
        _paint_edge_samples(rgba, p0, p1, 0, scale, fb)
        view = _edge_buffer_view(
            rgba, [(0, 'Plate', 'Plate.top.edge_0', p0, p1)],
            clip=(0.0, 1.0, 0.0, 0.0), scale=scale, fb=fb)
        keys = KenformaGLViewport._edges_from_pick_rect(view, 0, 0, fb, fb, rgba)
        assert keys == frozenset()


def _raster_camera():
    class _Cam:
        def position(self):
            return (0.0, -1.6, 0.15)

        target = (0.0, 0.0, 0.0)
        fov = 45.0

    return _Cam()


def _unit(v):
    import numpy as np
    a = np.asarray(v, dtype=np.float64)
    return a / np.linalg.norm(a)


def _raster_plane(rgba, corners, instance, scale, cam, fb, *, disk=None):
    """Paint each pixel centre with the plane depth where the ray hits.

    ``corners`` is a convex polygon on one plane. ``disk`` is
    ``(centre, radius, normal)`` instead of the polygon test.
    """
    import numpy as np
    from kenforma.gpu.face_pick import camera_ray, encode_pick_pixel

    corners = [np.asarray(c, dtype=np.float64) for c in corners]
    if disk is None:
        normal = _unit(np.cross(corners[1] - corners[0], corners[2] - corners[1]))
        origin = corners[0]
    else:
        origin = np.asarray(disk[0], dtype=np.float64)
        normal = _unit(disk[2])
    eye = cam.position()
    for iy in range(fb):
        for ix in range(fb):
            ro, rd = camera_ray(ix + 0.5, iy + 0.5, fb, fb,
                                eye, cam.target, cam.fov)
            denom = float(np.dot(rd, normal))
            if abs(denom) < 1e-12:
                continue
            t = float(np.dot(origin - ro, normal) / denom)
            if t <= 1e-6:
                continue
            hit = ro + rd * t
            if disk is None:
                inside = True
                sign = None
                for i, a in enumerate(corners):
                    b = corners[(i + 1) % len(corners)]
                    side = float(np.dot(np.cross(b - a, hit - a), normal))
                    if abs(side) <= 1e-9:
                        continue
                    if sign is None:
                        sign = side > 0.0
                    elif (side > 0.0) != sign:
                        inside = False
                        break
                if not inside:
                    continue
            else:
                centre = origin
                radius = float(disk[1])
                delta = hit - centre
                delta = delta - normal * float(np.dot(delta, normal))
                if float(np.dot(delta, delta)) > radius * radius + 1e-12:
                    continue
            rgba[iy, ix] = encode_pick_pixel(instance, t, scale)


def _circle_points(centre, radius, normal, n):
    import numpy as np
    centre = np.asarray(centre, dtype=np.float64)
    normal = _unit(normal)
    helper = np.array([1.0, 0.0, 0.0])
    if abs(float(np.dot(helper, normal))) > 0.9:
        helper = np.array([0.0, 0.0, 1.0])
    tangent = _unit(np.cross(normal, helper))
    bitangent = _unit(np.cross(normal, tangent))
    pts = []
    for i in range(n):
        ang = 2.0 * math.pi * i / n
        pts.append(tuple(centre + radius * (
            math.cos(ang) * tangent + math.sin(ang) * bitangent)))
    return pts


class TestRasterisedEdgeDepth:
    """E1 against a buffer painted from the face plane, not the sample."""

    def test_tilted_plate_occluder_and_circle(self):
        import math as _math
        import numpy as np
        from kenforma.ui.box_select import project_gl
        from kenforma.ui.gl.viewport import KenformaGLViewport

        fb = 120
        scale = 8.0
        cam = _raster_camera()
        rgba = np.zeros((fb, fb, 4), dtype=np.uint8)
        rgba[:] = (255, 0, 0, 255)
        plate = [
            (-0.18, -0.10, -0.10),
            (0.18, -0.10, -0.10),
            (0.18, 0.10, 0.10),
            (-0.18, 0.10, 0.10),
        ]
        _raster_plane(rgba, plate, 0, scale, cam, fb)
        occluder = [
            (-0.24, -0.28, -0.18),
            (0.24, -0.28, -0.18),
            (0.24, -0.28, -0.02),
            (-0.24, -0.28, -0.02),
        ]
        _raster_plane(rgba, occluder, 1, scale, cam, fb)
        centre = (0.0, 0.0, 0.22)
        radius = 0.04
        normal = (0.0, -1.0, 0.0)
        rim = _circle_points(centre, radius, normal, 36)
        projected = []
        for point in rim:
            xy = project_gl(point, cam.position(), cam.target, cam.fov, fb, fb)
            assert xy is not None
            projected.append(xy)
        gaps = [
            _math.hypot(projected[i][0] - projected[i - 1][0],
                        projected[i][1] - projected[i - 1][1])
            for i in range(len(projected))
        ]
        assert max(gaps) <= 2.5
        _raster_plane(rgba, [centre], 2, scale, cam, fb,
                      disk=(centre, radius, normal))
        edges = [
            (0, 'Plate', 'near', plate[0], plate[1]),
            (0, 'Plate', 'right', plate[1], plate[2]),
            (0, 'Plate', 'far', plate[2], plate[3]),
            (0, 'Plate', 'left', plate[3], plate[0]),
            (2, 'Disk', 'rim', tuple(rim)),
        ]

        def segments(idx, _rect=None):
            return [row for row in edges if int(row[0]) == int(idx)]

        view = KenformaGLViewport.__new__(KenformaGLViewport)

        class _Inst:
            def __init__(self):
                self.name = 'Body'
                self.part = object()
                self.transparency = 1.0
                self.transform = np.eye(4)

        view._assembly_instances = [_Inst(), _Inst(), _Inst()]
        view._part_ref = None
        view._clip_plane = None
        view._camera = cam
        view.framebuffer_size = lambda: (fb, fb)
        view.pick_depth_scale = lambda: scale
        view._candidate_edge_segments = segments
        keys = KenformaGLViewport._edges_from_pick_rect(
            view, 0, 0, fb, fb, rgba)
        assert ('Plate', 'near') not in keys
        assert ('Plate', 'far') in keys
        assert ('Plate', 'left') in keys
        assert ('Plate', 'right') in keys
        assert ('Disk', 'rim') in keys


class TestEdgeScreenBoxOnTheEmitPath:
    """The live edge box is the projected world AABB, not the gesture."""

    def _view(self, world_box):
        from kenforma.ui.box_select import PickVisible
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._select_through = False
        view._clip_plane = None
        view._box_filter = 'edges'
        view._box_targets = lambda: []
        view._camera = _edge_camera()
        view.width = lambda: 200
        view.height = lambda: 200
        view._edge_world_box = lambda _name, _ident: world_box

        def visible(*_args, **_kwargs):
            return PickVisible(edges=frozenset({('Plate', 'Plate.top.edge_0')}))

        view._pick_visible_for_box = visible
        view._pick_visible_for_lasso = lambda _points, _targets: visible()

        class _Sig:
            def emit(self, *_args, **_kwargs):
                return None

        view.boxSelected = _Sig()
        return view

    def _screen(self, view):
        return view._edge_screen_box('Plate', 'Plate.top.edge_0')

    def test_a_corner_behind_the_eye_is_unproven(self):
        # Camera sits at y = -4 looking toward the origin. The edge
        # box reaches y = -6, so a corner is behind the eye.
        world = ((-0.1, -6.0, -0.1), (0.1, 0.0, 0.1))
        view = self._view(world)
        assert self._screen(view) is None
        from kenforma.ui.box_select import EdgeTarget
        targets = view._edge_targets_from_visible(
            view._pick_visible_for_box(0, 0, 1, 1, []))
        assert len(targets) == 1
        assert targets[0].screen_box_known is False
        assert isinstance(targets[0], EdgeTarget)
        window = view.emit_box_pick(0, 0, 200, 200)
        assert window.edges == ()
        crossing = view.emit_box_pick(200, 0, 0, 200)
        assert crossing.edges == (('Plate', 'Plate.top.edge_0'),)

    def test_window_over_half_keeps_nothing_and_the_whole_keeps_it(self):
        world = ((-0.2, -0.01, -0.01), (0.2, 0.01, 0.01))
        view = self._view(world)
        screen = self._screen(view)
        assert screen is not None
        x0, y0, x1, y1 = screen
        mid = (x0 + x1) * 0.5
        half = view.emit_box_pick(mid, y0 - 5, x1 + 5, y1 + 5)
        assert half.edges == ()
        whole = view.emit_box_pick(x0 - 2, y0 - 2, x1 + 2, y1 + 2)
        assert whole.edges == (('Plate', 'Plate.top.edge_0'),)
        crossing = view.emit_box_pick(x1 + 5, y0 - 5, mid, y1 + 5)
        assert crossing.crossing is True
        assert crossing.edges == (('Plate', 'Plate.top.edge_0'),)

    def test_a_c_lasso_keeps_the_edge_inside_the_stroke(self):
        from kenforma.ui.box_select import point_in_polygon

        world = ((-0.2, -0.01, -0.01), (0.2, 0.01, 0.01))
        view = self._view(world)
        screen = self._screen(view)
        x0, y0, x1, y1 = screen
        left = x0 - 8
        inner = x1 + 6
        arm = x1 + 40
        top = y0 - 24
        bot = y1 + 24
        poly = [
            (left, top),
            (arm, top),
            (arm, y0 - 4),
            (inner, y0 - 4),
            (inner, y1 + 4),
            (arm, y1 + 4),
            (arm, bot),
            (left, bot),
        ]
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        assert not point_in_polygon(cx, cy, poly)
        assert point_in_polygon(x0, y0, poly)
        assert point_in_polygon(x1, y1, poly)
        hit = view.emit_lasso_pick(poly)
        assert hit.crossing is False
        assert hit.edges == (('Plate', 'Plate.top.edge_0'),)

    def test_no_box_drops_a_window_and_keeps_a_crossing(self):
        view = self._view(None)
        assert view._edge_screen_box('Plate', 'Plate.top.edge_0') is None
        window = view.emit_box_pick(0, 0, 180, 180)
        assert window.edges == ()
        crossing = view.emit_box_pick(180, 0, 0, 180)
        assert crossing.crossing is True
        assert crossing.edges == (('Plate', 'Plate.top.edge_0'),)


@pytest.mark.gpu
def test_alpha_boundary_walks_through_0_998_only():
    """0.998 is see-through. 0.999 and 1.0 stay opaque.

    Runs on a laptop with a GL widget. The plain tier and Actions
    skip it: the marker is ``gpu``. hardware.yml hosts it on the
    xcb session display (real GPU), not under offscreen skip.
    """
    from pathlib import Path

    pytest.importorskip('OpenGL')
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    from kenforma.assembly import Assembly, PartInstance
    from kenforma.part import Material, Part
    from kenforma.ui.gl import (
        configure_opengl_for_application, platform_supports_opengl_widget,
    )
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.viewcube import NAMED_POLE_ELEVATION_DEG
    from kenforma.units import UnitSystem, degree, inch

    app = QApplication.instance()
    if app is None:
        configure_opengl_for_application()
        app = QApplication([])
    if not platform_supports_opengl_widget():
        pytest.skip('no OpenGL widget on this platform')

    units = UnitSystem(length=inch, angle=degree)

    def _box(name, size):
        part = Part(units=units, name=name, material=Material.aluminum())
        side = size * inch

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            sk.polyline([
                (0 * inch, 0 * inch), (side, 0 * inch),
                (side, side), (0 * inch, side),
            ])
            return sk

        part.extrude(sk_, depth=0.4 * inch, name='Box')
        return part

    back = _box('back', 2)
    front = _box('front', 1)
    assembly = Assembly('alpha_pick', units)
    back_i = PartInstance('back', Path('back.kenforma'), back, units)
    front_i = PartInstance('front', Path('front.kenforma'), front, units)
    front_i.translate(0.5 * inch, 0.5 * inch, 1.2 * inch)
    assembly._instances.append(back_i)
    assembly._instances.append(front_i)

    view = KenformaGLViewport()
    view.resize(320, 240)
    view.show()
    assert QTest.qWaitForWindowExposed(view, 3000)
    app.processEvents()
    view.load_assembly(assembly)
    ctx = view.context()
    if (getattr(view, '_error', None) or not view.isValid()
            or ctx is None or not ctx.isValid()):
        pytest.skip(getattr(view, '_error', None) or 'no GL context')

    # Top, not Front. Azimuth 0 / elevation 0 is −Y (Front). From
    # that eye the centre ray sits at Z = 0.02 m, between the back
    # box (Z ≤ 0.01016) and the front box (Z ≥ 0.03048), so pick_at
    # returns −1 — empty space, which is the product. The comment
    # always wanted +Z through both footprints; Top is that look.
    # 89.9° keeps the basis off the ±Z pole (viewcube snap).
    import numpy as np
    view._camera.azimuth = 0.0
    view._camera.elevation = float(NAMED_POLE_ELEVATION_DEG)
    view._camera.target = np.array([0.0254, 0.0254, 0.02])
    view._camera.distance = 0.2
    view.makeCurrent()
    view.repaint()
    frame = view.grabFramebuffer()
    assert not frame.isNull()
    assert view._program is not None
    mx, my = view.width() // 2, view.height() // 2

    def _pick(alpha):
        front_i.transparency = alpha
        view._assembly_transparencies[1] = float(alpha)
        app.processEvents()
        return view.pick_at(mx, my)

    # Opaque first: a miss here is the camera, not the 0.998 hop.
    assert _pick(1.0) == 1
    assert _pick(0.999) == 1
    assert _pick(0.998) == 0


def _part_pick_view(pixel, *, resolver=None):
    """A part-document viewport that answers ``_read_pick_region`` with ``pixel``.

    ``KenformaGLViewport.__new__`` skips ``QOpenGLWidget``. The pick
    method only needs the attributes set here.
    """
    from kenforma.ui.gl.camera import OrbitCamera
    from kenforma.ui.gl.viewport import KenformaGLViewport

    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._camera = OrbitCamera()
    view._part_ref = type('Part', (), {'name': 'box'})()
    view._assembly_instances = None
    view._program = object()
    view._error = None
    view.isValid = lambda: True
    view.devicePixelRatioF = lambda: 1.0
    view.framebuffer_size = lambda: (64, 64)
    view.height = lambda: 64

    def _region(*_args, **_kwargs):
        return np.asarray(pixel, dtype=np.uint8)

    view._read_pick_region = _region
    if resolver is not None:
        view._face_resolver = resolver
    return view


class TestPartPickAcceptsOnlyTheSolid:
    """An imported mesh is drawn shaded, depth off, during the pick pass.

    Its pixel is not instance 0. Treating the green and blue bytes as
    a depth would report a hit that the shader never wrote.
    """

    def test_an_imported_mesh_pixel_is_a_miss(self):
        def _resolver(_part):
            raise AssertionError('an imported mesh must not resolve a face')

        view = _part_pick_view((200, 180, 160, 255), resolver=_resolver)
        result = view.pick_part_face_at(8, 8)
        assert result.instance_index == -1
        assert result.hit is False
        assert result.distance_m is None
        assert result.face is None
        assert result.reason == 'pixel is not the part solid'

    def test_a_real_solid_hit_reports_instance_zero(self):
        from kenforma.gpu.face_pick import encode_pick_pixel

        class _Resolver:
            def resolve(self, _point):
                return 'Box.top', None

        view = _part_pick_view((0, 0, 0, 0))
        pixel = encode_pick_pixel(0, 0.4, view.pick_depth_scale())
        view._read_pick_region = lambda *_a, **_k: np.asarray(pixel, dtype=np.uint8)
        view._face_resolver = lambda _part: _Resolver()
        result = view.pick_part_face_at(8, 8)
        assert result.instance_index == 0
        assert result.hit is True
        assert result.face == 'Box.top'
        assert result.distance_m is not None
        assert result.instance_name == 'box'


class TestRolledScreenUpMatchesTheShader:
    """A sketch roll is ``view_up``. The shader uploads that as
    ``uCamUp``. The host face-pick ray and the select_tiers cull
    have to use the same vector, or a rolled view picks and drops
    instances the picture still shows.
    """

    def test_face_pick_ray_and_select_tiers_follow_screen_up(self, monkeypatch):
        import math

        from kenforma.gpu import face_pick
        from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE, select_tiers
        from kenforma.ui.gl.camera import OrbitCamera, screen_up

        cam = OrbitCamera()
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 4.0
        cam.target = np.zeros(3)
        cam.fov = 20.0
        roll = math.radians(35.0)
        cam.view_up = (math.sin(roll), 0.0, math.cos(roll))
        up = screen_up(cam) or (0.0, 0.0, 1.0)
        world_up = (0.0, 0.0, 1.0)
        assert abs(up[0]) > 0.2

        width, height = 800, 600
        box = ((-2.55, -0.05, -0.55), (-2.45, 0.05, -0.45))
        pos = cam.position()
        shader_tiers = select_tiers(
            [box], pos, cam.target, float(cam.fov), width, height, up=up)
        z_tiers = select_tiers(
            [box], pos, cam.target, float(cam.fov), width, height,
            up=world_up)
        assert shader_tiers == [TIER_TRACE]
        assert z_tiers == [TIER_SKIP]
        tier_stub = type('S', (), {
            '_assembly_bounds': [box],
            '_lod_skip_instances': None,
            '_lod_live_ids': None,
            '_brick_cache': None,
            '_camera': cam,
        })()
        assert KenformaGLViewport.instance_tiers(
            tier_stub, width, height) == shader_tiers

        seen = {}
        real_ray = face_pick.camera_ray

        def wrapped(*args, **kwargs):
            ray = real_ray(*args, **kwargs)
            seen['ray'] = ray
            return ray

        monkeypatch.setattr(face_pick, 'camera_ray', wrapped)
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_along_ray',
            lambda *args, **kwargs: -1)
        host = type('H', (), {
            '_hidden_tlas_nodes': [object()],
            '_camera': cam,
            '_orbit_fill_cache': None,
            '_lod_skip_instances': None,
            '_hide_cache': (None, None, None),
        })()
        host.devicePixelRatioF = lambda: 1.0
        host.framebuffer_size = lambda: (width, height)
        host.height = lambda: height
        KenformaGLViewport.pick_instance_host(host, 0, 0)

        px = 0.5
        py = (height - 1) + 0.5
        _, shader_rd = real_ray(
            px, py, width, height, pos, cam.target, float(cam.fov), up=up)
        _, z_rd = real_ray(
            px, py, width, height, pos, cam.target, float(cam.fov),
            up=world_up)
        np.testing.assert_allclose(seen['ray'][1], shader_rd, atol=1e-9)
        assert not np.allclose(seen['ray'][1], z_rd, atol=1e-6)
