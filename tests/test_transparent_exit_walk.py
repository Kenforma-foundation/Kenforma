"""
The transparent exit walk, run on the CPU mirror of the shader.

``marchThroughTransparent`` is what the viewport compiles. The mirror
in ``kenforma.gpu.transparent_march`` executes that text. Inside the
glass the step is ``max(-0.75 * d, TOL(t))``. After two consecutive
rising samples a secant jumps toward the exit, capped at 2 mm. The
first rising sample on a slab straddles the mid-depth kink, and a
secant from that sample overshoots. That cap is not a floor: while
the field is flat, a 3 mm square still steps at most 1.125 mm, and
256 steps cover at most 288 mm. A 200 mm rod leaves the glass in
about 180 steps and hits the cube behind it. 320 mm is past that
budget, so the walk is still inside and returns no back hit. After
the exit the air march is over-relaxed by 2 while the distance is
rising, and a sphere-overlap check turns that relaxation off.

A 0.6 mm pane is the other end. Started just inside the front face,
a 2 mm step jumps the pane and the plate behind it. The tolerance
step does not.

A 20 mm glass ball over a plate is the grazing case. Rays straight
down at b/R 0.95 and 0.99 leave the ball at a shallow angle, and the
back hit is the plate. A head-on ray through a 4 mm wall agrees with
the opaque box's own march within 1e-4.

No GPU. The field is the shader's own ``sdf_box`` and ``sdf_sphere``.
"""

from __future__ import annotations

import numpy as np

from kenforma.gpu.transparent_march import march_through_transparent


def _box(point, half, centre):
    """``sdf_box`` from the fragment shader, one point."""
    q = np.abs(np.asarray(point, dtype=np.float64) - centre) - half
    outside = float(np.linalg.norm(np.maximum(q, 0.0)))
    inside = min(float(max(q[0], max(q[1], q[2]))), 0.0)
    return outside + inside


def _sphere(point, radius, centre):
    """``sdf_sphere`` from the fragment shader, one point."""
    return float(
        np.linalg.norm(np.asarray(point, dtype=np.float64) - centre)
        - radius)


def _march(scene, ro, rd):
    """The primary march: ``march_counted``, without the step counter."""
    t = 0.0
    ro = np.asarray(ro, dtype=np.float64)
    rd = np.asarray(rd, dtype=np.float64)
    for _ in range(256):
        d = float(scene(ro + rd * t))
        if d < 0.00005 * (1.0 + t * 0.05):
            return t
        t = t + d * 0.75
        if t > 20.0:
            return -1.0
    return -1.0


def _glass_and_solid(glass_half, glass_centre, solid_half, solid_centre):
    """Union of a transparent box and an opaque box behind it.

    The march does not know which body is transparent. The test does:
    the ray meets the glass first, and the solid is the thing a correct
    back hit would land on.
    """
    glass_half = np.asarray(glass_half, dtype=np.float64)
    glass_centre = np.asarray(glass_centre, dtype=np.float64)
    solid_half = np.asarray(solid_half, dtype=np.float64)
    solid_centre = np.asarray(solid_centre, dtype=np.float64)

    def scene(point):
        return min(
            _box(point, glass_half, glass_centre),
            _box(point, solid_half, solid_centre))

    return scene


def _back_hit(scene, origin_z=-0.5):
    ro = np.array([0.0, 0.0, origin_z])
    rd = np.array([0.0, 0.0, 1.0])
    t_front = _march(scene, ro, rd)
    assert t_front > 0.0
    t_back = march_through_transparent(scene, ro, rd, t_front + 0.001)
    return ro, rd, t_front, t_back


class TestAThickTransparentBodyStillSeesWhatIsBehindIt:
    """One walk of MAX_STEPS, then the air march if it got out.

    The cross-section is 3 mm, so on the axis |d| is 1.5 mm and the
    step ``max(-0.75*d, TOL)`` is at most 1.125 mm. 256 such steps
    cover 288 mm. 200 mm of glass is inside that budget (about 180
    steps), so the walk leaves the glass and the back hit is the
    opaque cube. 320 mm is not, so the walk is still inside and the
    back hit is a miss. A 2 mm floor would still leave 320 mm (its
    budget is 512 mm) and hit the cube.
    """

    def test_two_hundred_millimetres_of_glass_hits_the_cube(self):
        # Glass: 200 mm along Z, 3 mm square. Solid: 40 mm cube, its
        # front face 130 mm past the glass, at z = 0.23.
        thickness = 0.200
        assert thickness < 0.288
        scene = _glass_and_solid(
            (0.0015, 0.0015, thickness / 2.0), (0.0, 0.0, 0.0),
            (0.02, 0.02, 0.02), (0.0, 0.0, 0.25))
        assert scene(np.zeros(3)) < 0.0
        assert -scene(np.zeros(3)) < 0.002

        ro = np.array([0.0, 0.0, -0.5])
        rd = np.array([0.0, 0.0, 1.0])
        t_front = _march(scene, ro, rd)
        samples = []

        def counting(point, base=scene, samples=samples):
            distance = base(point)
            samples.append(distance)
            return distance

        t_back = march_through_transparent(counting, ro, rd, t_front + 0.001)
        front = ro + rd * t_front
        assert abs(float(front[2]) - (-thickness / 2.0)) < 1e-3
        assert t_back > t_front, (
            '200 mm of glass is inside the 288 mm exit budget; the '
            f'cube behind it must be the back hit, got t={t_back}')
        hit = ro + rd * t_back
        assert abs(float(hit[2]) - 0.23) < 5e-4, (
            f'back hit z={float(hit[2]):.6f}, want the cube front at 0.23')
        assert abs(float(scene(hit))) < 1e-3
        exit_at = next(
            (index for index, distance in enumerate(samples)
             if distance > 0.0),
            None)
        assert exit_at is not None
        # |d| saturates at 1.5 mm, so the step is 1.125 mm and the
        # rod takes about 180 samples. A 2 mm floor leaves in about 100.
        assert 150 < exit_at < 210, (
            f'200 mm rod left the glass at sample {exit_at}, '
            'want about 180')

    def test_past_the_axis_step_budget_returns_no_back_hit(self):
        # 320 mm along Z, same 3 mm square. The largest safe step on
        # the axis is 0.75 * 1.5 mm = 1.125 mm, and 256 of those are
        # 288 mm, so the ray is still in the glass. The cube is behind
        # the glass; a walk that got out would hit it.
        thickness = 0.320
        assert thickness > 0.288
        scene = _glass_and_solid(
            (0.0015, 0.0015, thickness / 2.0), (0.0, 0.0, 0.0),
            (0.02, 0.02, 0.02), (0.0, 0.0, 0.20))
        assert scene(np.zeros(3)) < 0.0
        assert -scene(np.zeros(3)) < 0.002

        ro, rd, t_front, t_back = _back_hit(scene)
        front = ro + rd * t_front
        assert abs(float(front[2]) - (-thickness / 2.0)) < 1e-3
        detail = ''
        if t_back >= 0.0:
            hit = ro + rd * t_back
            detail = (
                f' back hit t={t_back:.6f} at z={float(hit[2]):.6f} '
                f'with sdf {float(scene(hit)):.6f}')
        assert t_back < 0.0, (
            '320 mm of this 3 mm square is past the 288 mm the '
            'tolerance step can cover in MAX_STEPS, so there is '
            'no back hit.' + detail)


class TestAWallTheExitWalkCanLeaveStillSeesBehindIt:
    """The thick-body miss is only for a walk that never gets out.

    A wall the walk does leave, with an opaque box behind it, still
    has to report that box. Otherwise the fix would blank every
    transparent part.
    """

    def test_a_four_millimetre_wall_reaches_the_opaque_box(self):
        # 4 mm wall, 100 mm across. The opaque box is what the back hit is.
        scene = _glass_and_solid(
            (0.05, 0.05, 0.002), (0.0, 0.0, 0.0),
            (0.02, 0.02, 0.01), (0.0, 0.0, 0.05))
        ro, rd, t_front, t_back = _back_hit(scene)
        assert t_back > t_front
        hit = ro + rd * t_back
        # Opaque front face is at z = 0.04.
        assert abs(float(hit[2]) - 0.04) < 5e-4
        assert abs(float(scene(hit))) < 1e-3

    def test_a_three_centimetre_wall_reaches_the_opaque_box(self):
        # 30 mm is well inside MAX_STEPS at the tolerance step.
        # The opaque box is what the back hit is for.
        scene = _glass_and_solid(
            (0.05, 0.05, 0.015), (0.0, 0.0, 0.0),
            (0.02, 0.02, 0.01), (0.0, 0.0, 0.08))
        ro, rd, t_front, t_back = _back_hit(scene)
        assert t_back > t_front
        hit = ro + rd * t_back
        # Opaque front face is at z = 0.07.
        assert abs(float(hit[2]) - 0.07) < 5e-4
        assert abs(float(scene(hit))) < 1e-3

    def test_a_three_centimetre_wall_exits_in_a_handful_of_samples(self):
        """A 30 mm wall is left in under 15 samples.

        Once the field rises, the secant jumps to the exit. The air
        march's later samples are not part of that exit.
        """
        base = _glass_and_solid(
            (0.05, 0.05, 0.015), (0.0, 0.0, 0.0),
            (0.02, 0.02, 0.01), (0.0, 0.0, 0.08))
        ro = np.array([0.0, 0.0, -0.5])
        rd = np.array([0.0, 0.0, 1.0])
        t_front = _march(base, ro, rd)
        samples = []

        def scene(point):
            distance = base(point)
            samples.append(distance)
            return distance

        march_through_transparent(scene, ro, rd, t_front + 0.001)
        exit_at = next(
            (index for index, distance in enumerate(samples)
             if distance > 0.0),
            None)
        assert exit_at is not None
        assert exit_at < 15


class TestAThinPaneDoesNotSkipThePlateBehindIt:
    """A 0.6 mm pane with a plate 0.6 mm past its back face.

    The same solids as #2599's slab: the pane occupies z in
    [0.003, 0.0036], the plate z in [0.002, 0.0024]. The walk starts
    0.1 mm inside the front face, where the field is still negative.
    A 2 mm minimum step leaves both solids in one jump. The tolerance
    step exits the pane and the air march hits the plate's near face,
    at z = 0.0024.
    """

    def test_the_plate_a_millimetre_behind_the_pane_is_the_back_hit(self):
        pane_half = np.array([0.018, 0.013, 0.0003])
        pane_centre = np.array([0.020, 0.015, 0.0033])
        plate_half = np.array([0.020, 0.015, 0.0002])
        plate_centre = np.array([0.020, 0.015, 0.0022])

        def scene(point):
            return min(
                _box(point, pane_half, pane_centre),
                _box(point, plate_half, plate_centre))

        ro = np.array([0.020, 0.015, 0.05])
        rd = np.array([0.0, 0.0, -1.0])
        t_front = _march(scene, ro, rd)
        front = ro + rd * t_front
        assert abs(float(front[2]) - 0.0036) < 1e-3
        # 0.1 mm inside, still in the pane. The production call adds
        # 1 mm, which is already past a 0.6 mm pane; this is the step
        # the walk itself takes from the front face.
        t_back = march_through_transparent(scene, ro, rd, t_front + 0.0001)
        assert t_back > t_front, (
            'the plate 0.6 mm behind the pane must be the back hit, '
            f'got t={t_back}')
        hit = ro + rd * t_back
        assert abs(float(hit[2]) - 0.0024) < 5e-4, (
            f'back hit z={float(hit[2]):.6f}, want the plate front at 0.0024')
        assert abs(float(scene(hit))) < 1e-3


class TestAGrazingExitHitsThePlateNotTheGlass:
    """A ray that leaves a sphere at a grazing angle must not re-hit it.

    The walk leaves the body with ``d`` at most ``TOL * cos(theta)``,
    where theta is the angle between the ray and the back-face normal.
    The ``2 * TOL`` push adds about ``2 * TOL * cos(theta)``. When that
    cosine is small, the first air sample is already inside the hit
    band, and an air march that counts every sample under the band
    returns the back face of the ball. A 20 mm ball (radius 10 mm)
    with a plate 50 mm below its centre, rays straight down at
    b/R 0.95 and 0.99, must report the plate at y = -0.050.

    A head-on ray through a 4 mm wall is the regression. Its back hit
    matches the opaque box's own primary march within 1e-4. Square
    faces never took the grazing path, which is why the other tests
    stayed green.
    """

    def test_grazing_rays_hit_the_plate(self):
        radius = 0.010
        plate_y = -0.050
        plate_half = np.array([0.05, 0.001, 0.05])
        plate_centre = np.array([0.0, plate_y - 0.001, 0.0])
        centre = np.zeros(3)

        def scene(point):
            return min(
                _sphere(point, radius, centre),
                _box(point, plate_half, plate_centre))

        failures = []
        for ratio in (0.95, 0.99):
            offset = ratio * radius
            ro = np.array([offset, 0.5, 0.0])
            rd = np.array([0.0, -1.0, 0.0])
            t_front = _march(scene, ro, rd)
            assert t_front > 0.0
            t_back = march_through_transparent(
                scene, ro, rd, t_front + 0.001)
            if t_back < 0.0:
                failures.append(
                    f'b/R {ratio:.2f}: miss '
                    f'(want the plate at y={plate_y:.3f}, not the ball)')
                continue
            hit = ro + rd * t_back
            ball = _sphere(hit, radius, centre)
            if abs(float(hit[1]) - plate_y) >= 5e-4:
                failures.append(
                    f'b/R {ratio:.2f}: hit y={float(hit[1]):.6f} '
                    f'sphere sdf {ball:.6f} '
                    f'(want the plate at y={plate_y:.3f}, not the ball)')
        assert not failures, failures

    def test_a_head_on_ray_matches_the_opaque_box(self):
        # The same 4 mm wall as the axis-aligned exit test. The opaque
        # box's own march is the primary march of that box alone.
        glass_half = np.array([0.05, 0.05, 0.002])
        glass_centre = np.zeros(3)
        solid_half = np.array([0.02, 0.02, 0.01])
        solid_centre = np.array([0.0, 0.0, 0.05])

        def scene(point):
            return min(
                _box(point, glass_half, glass_centre),
                _box(point, solid_half, solid_centre))

        def solid(point):
            return _box(point, solid_half, solid_centre)

        ro = np.array([0.0, 0.0, -0.5])
        rd = np.array([0.0, 0.0, 1.0])
        t_front = _march(scene, ro, rd)
        t_back = march_through_transparent(scene, ro, rd, t_front + 0.001)
        t_solid = _march(solid, ro, rd)
        assert t_back > 0.0 and t_solid > 0.0
        assert abs(t_back - t_solid) < 1e-4, (
            f'back hit t={t_back:.6f}, opaque march t={t_solid:.6f}')


def test_transparent_exit_does_not_use_a_fixed_two_millimetre_step():
    """The 2 mm figure is a cap on the secant, not a step floor.

    Brought over from #2599
    (``tests/test_gl_section_display.py`` at ``c13ea356``). That copy
    asserted ``clamp(-d * 0.5, hitTolerance(t), 0.002)``, which never
    steps less than the hit band and never more than 2 mm. This walk
    steps ``max(-0.75 * d, TOL)`` and, after two consecutive rising
    samples, takes ``min(toExit + tol, 0.002)``. A ``t += 0.002`` floor, or
    ``max(-0.75 * d, 0.002)``, must not come back. The exit push is
    twice the hit band. The first air sample is that push, and the
    loop starts at the next point. ``hitTolerance(t)`` replaces the
    band once #2599 lands.
    """
    from kenforma.ui.gl.shaders import _FRAG_TEMPLATE

    fn = _FRAG_TEMPLATE.split('float marchThroughTransparent', 1)[1]
    fn = fn.split('vec3 calcNormal', 1)[0]
    assert 'float stepIn = max(-0.75 * d, tol);' in fn
    assert 'if (rising && prevRising)' in fn
    assert 'stepIn = max(stepIn, min(toExit + tol, 0.002));' in fn
    assert 'float omega = 2.0;' in fn
    assert '0.75 * (dPrev + d) < stepLen' in fn
    assert '(d > dPrev ? omega : 1.0)' in fn
    assert 't += 2.0 * EPS * (1.0 + t * 0.05)' in fn
    assert '0.0004' not in fn
    assert '0.0015' not in fn
    assert 't += 0.002' not in fn
    assert 'max(-0.75 * d, 0.002)' not in fn
    assert 'hitTolerance' not in fn


def _walk_at_5e3ea3b3(scene, ro, rd, t_start):
    """The exit walk at ``5e3ea3b3``, frozen here on purpose.

    That head takes the secant on the first rising sample and marches
    air at omega 1.6. The first rising sample on a slab straddles the
    mid-depth kink, so this copy overshoots a 0.3 mm gap.
    """
    t = float(t_start)
    inside = True
    t_in = -1.0
    d_in = 0.0
    for _ in range(256):
        distance = float(scene(ro + rd * t))
        if distance > 0.0:
            inside = False
            break
        tolerance = 0.00005 * (1.0 + t * 0.05)
        step = max(-0.75 * distance, tolerance)
        if t_in >= 0.0 and distance > d_in:
            to_exit = (t - t_in) * (-distance) / (distance - d_in)
            step = max(step, min(to_exit + tolerance, 0.002))
        t_in = t
        d_in = distance
        t += step
        if t > 20.0:
            return -1.0
    if inside:
        return -1.0
    t += 2.0 * 0.00005 * (1.0 + t * 0.05)
    previous = float(scene(ro + rd * t))
    t_acc = t
    step = max(0.75 * previous, 0.00005 * (1.0 + t * 0.05))
    t = t_acc + step
    omega = 1.6
    for _ in range(256):
        distance = float(scene(ro + rd * t))
        tolerance = 0.00005 * (1.0 + t * 0.05)
        if omega > 1.0 and 0.75 * (previous + distance) < step:
            omega = 1.0
            step = max(0.75 * previous, tolerance)
            t = t_acc + step
            continue
        if distance < tolerance and distance < previous:
            return t
        factor = omega if distance > previous else 1.0
        step = max(factor * 0.75 * distance, tolerance)
        previous = distance
        t_acc = t
        t += step
        if t > 20.0:
            return -1.0
    return -1.0


def test_a_plate_three_tenths_behind_the_kink_is_the_back_hit():
    """A 4 mm pane with a plate 0.3 mm behind its back face.

    The ray starts 1 mm inside the front, so the first rising sample
    straddles the mid-depth kink. ``5e3ea3b3`` secants from that sample,
    overshoots the exit, and misses the plate. This walk waits for a
    second rising sample. The plate front is z = 0.0023, within 0.05 mm.
    """
    glass_half = np.array([0.05, 0.05, 0.002])
    plate_half = np.array([0.05, 0.05, 0.001])
    plate_front = 0.0023
    plate_centre = np.array([0.0, 0.0, plate_front + plate_half[2]])

    def scene(point):
        return min(
            _box(point, glass_half, np.zeros(3)),
            _box(point, plate_half, plate_centre))

    ro = np.array([0.0, 0.0, -0.5])
    rd = np.array([0.0, 0.0, 1.0])
    t_front = _march(scene, ro, rd)
    assert t_front > 0.0
    front_z = float((ro + rd * t_front)[2])
    assert abs(front_z - (-0.002)) < 1e-4
    t_start = t_front + 0.001
    start_z = float((ro + rd * t_start)[2])
    assert abs(start_z - (-0.001)) < 1e-4

    t_back = march_through_transparent(scene, ro, rd, t_start)
    assert t_back > 0.0, 'the plate 0.3 mm behind the pane must be the back hit'
    hit_z = float((ro + rd * t_back)[2])
    assert abs(hit_z - plate_front) < 5e-5, (
        f'back hit z={hit_z:.6f}, want the plate front at {plate_front:.4f} '
        'within 0.05 mm')

    t_old = _walk_at_5e3ea3b3(scene, ro, rd, t_start)
    old_z = None if t_old < 0.0 else float((ro + rd * t_old)[2])
    old_hit = old_z is not None and abs(old_z - plate_front) < 5e-5
    assert not old_hit, (
        '5e3ea3b3 takes the secant on the first rising sample and '
        f'should miss this plate, got z={old_z}')


def _walk_at_a2221dbc(scene, ro, rd, t_start):
    """The exit walk at ``a2221dbc``, frozen here on purpose.

    That head is the floor step this round replaces: 0.4 mm inside,
    1.5 mm when the air march is not approaching. Hit identity is
    against that walk, not against a later edit of the shader.
    """
    t = float(t_start)
    inside = True
    for _ in range(256):
        distance = float(scene(ro + rd * t))
        if distance > 0.0:
            inside = False
            break
        t += max(-0.75 * distance, max(0.00005 * (1.0 + t * 0.05), 0.0004))
        if t > 20.0:
            return -1.0
    if inside:
        return -1.0
    t += 2.0 * 0.00005 * (1.0 + t * 0.05)
    previous = float(scene(ro + rd * t))
    tolerance = 0.00005 * (1.0 + t * 0.05)
    step = max(0.75 * previous, tolerance)
    if previous < tolerance:
        step = max(step, 0.0015)
    t += step
    for _ in range(255):
        distance = float(scene(ro + rd * t))
        tolerance = 0.00005 * (1.0 + t * 0.05)
        if distance < tolerance and distance < previous:
            return t
        step = max(0.75 * distance, tolerance)
        if distance >= previous:
            step = max(0.75 * distance, 0.0015)
        previous = distance
        t += step
        if t > 20.0:
            return -1.0
    return -1.0


def _counted(scene, ro, rd, t_start):
    """``(t, samples)``. One sample is one ``scene_clipped`` call."""
    samples = [0]

    def wrapped(point, base=scene):
        samples[0] += 1
        return base(point)

    t_back = march_through_transparent(wrapped, ro, rd, t_start)
    return t_back, samples[0]


def _existing_rays():
    """The rays the exit-walk tests already march, one each."""
    rod = _glass_and_solid(
        (0.0015, 0.0015, 0.100), (0.0, 0.0, 0.0),
        (0.02, 0.02, 0.02), (0.0, 0.0, 0.25))
    thick = _glass_and_solid(
        (0.0015, 0.0015, 0.160), (0.0, 0.0, 0.0),
        (0.02, 0.02, 0.02), (0.0, 0.0, 0.20))
    wall = _glass_and_solid(
        (0.05, 0.05, 0.002), (0.0, 0.0, 0.0),
        (0.02, 0.02, 0.01), (0.0, 0.0, 0.05))
    deep = _glass_and_solid(
        (0.05, 0.05, 0.015), (0.0, 0.0, 0.0),
        (0.02, 0.02, 0.01), (0.0, 0.0, 0.08))
    pane_half = np.array([0.018, 0.013, 0.0003])
    pane_centre = np.array([0.020, 0.015, 0.0033])
    plate_half = np.array([0.020, 0.015, 0.0002])
    plate_centre = np.array([0.020, 0.015, 0.0022])

    def pane(point):
        return min(
            _box(point, pane_half, pane_centre),
            _box(point, plate_half, plate_centre))

    radius = 0.010
    ball_plate_half = np.array([0.05, 0.001, 0.05])
    ball_plate_centre = np.array([0.0, -0.051, 0.0])

    def ball(point):
        return min(
            _sphere(point, radius, np.zeros(3)),
            _box(point, ball_plate_half, ball_plate_centre))

    rays = []
    for name, scene, start_pad in (
            ('200 mm rod', rod, 0.001),
            ('320 mm rod', thick, 0.001),
            ('4 mm wall', wall, 0.001),
            ('30 mm wall', deep, 0.001),
            ('head-on wall', wall, 0.001)):
        ro = np.array([0.0, 0.0, -0.5])
        rd = np.array([0.0, 0.0, 1.0])
        t_front = _march(scene, ro, rd)
        rays.append((name, scene, ro, rd, t_front + start_pad))
    ro = np.array([0.020, 0.015, 0.05])
    rd = np.array([0.0, 0.0, -1.0])
    t_front = _march(pane, ro, rd)
    rays.append(('thin pane', pane, ro, rd, t_front + 0.0001))
    for ratio in (0.95, 0.99):
        ro = np.array([ratio * radius, 0.5, 0.0])
        rd = np.array([0.0, -1.0, 0.0])
        t_front = _march(ball, ro, rd)
        rays.append((f'grazing b/R {ratio:.2f}', ball, ro, rd, t_front + 0.001))
    return rays


#: Measured on this walk. A later edit that samples more on the same
#: ray fails. The 320 mm rod is the miss: it stays inside for MAX_STEPS.
_SAMPLE_CEILING = {
    '200 mm rod': 194,
    '320 mm rod': 256,
    '4 mm wall': 17,
    '30 mm wall': 22,
    'head-on wall': 17,
    'thin pane': 12,
    'grazing b/R 0.95': 29,
    'grazing b/R 0.99': 32,
}


def test_transparent_rays_stay_under_the_sample_ceiling():
    """Max SDF samples on the rays the other tests already march."""
    for name, scene, ro, rd, t_start in _existing_rays():
        _t_back, samples = _counted(scene, ro, rd, t_start)
        ceiling = _SAMPLE_CEILING[name]
        assert samples <= ceiling, (
            f'{name} took {samples} samples, ceiling {ceiling}')


def test_back_hits_match_the_floor_walk():
    """Same hit as ``a2221dbc`` on the rod, the pane, and the grazing rays.

    A miss stays a miss. A hit stays within 5e-4 along the ray, the
    same band as the plate and cube face checks.
    """
    wanted = {
        '200 mm rod', '320 mm rod', 'thin pane',
        'grazing b/R 0.95', 'grazing b/R 0.99', 'head-on wall',
    }
    for name, scene, ro, rd, t_start in _existing_rays():
        if name not in wanted:
            continue
        t_new, _samples = _counted(scene, ro, rd, t_start)
        t_old = _walk_at_a2221dbc(scene, ro, rd, t_start)
        if t_old < 0.0:
            assert t_new < 0.0, f'{name}: floor walk missed, this walk hit {t_new}'
            continue
        assert t_new > 0.0, f'{name}: floor walk hit {t_old}, this walk missed'
        assert abs(t_new - t_old) < 5e-4, (
            f'{name}: t={t_new:.6f}, floor walk t={t_old:.6f}')
