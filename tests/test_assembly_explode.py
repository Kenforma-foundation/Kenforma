"""
tests/test_assembly_explode.py
==============================
Named explode views: ordered steps, apply/clear overlay, save/load,
hashes, and the render/export transform hook.

Issue #3452. These fail on main: there is no explode API.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    Assembly,
    ExplodeError,
    ExplodeStep,
    PartInstance,
    explode_state_hash,
    instance_display_bbox,
    instance_display_transform,
    instance_export_transform,
    instance_solved_transform,
)
from kenforma.assembly.explode import (
    _apply_explode_fraction,
    _clear_explode_tween,
    explode_offset_si,
    explode_state,
)
from kenforma.geometry.assembly_hashing import assembly_geometry_hash
from kenforma.units import UnitSystem, mm


class _Cube:
    """10 mm cube whose AABB is feature-tree cheap (no OCC)."""

    def __init__(self, name='cube', side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)

    def named_face(self, name):
        return type('Face', (), {'identifier': name, 'edges': ()})()


class _Aabb:
    """Axis-aligned box with an explicit local bbox (SI metres)."""

    def __init__(self, name, lo, hi):
        self.name = name
        self._lo = tuple(float(v) for v in lo)
        self._hi = tuple(float(v) for v in hi)

    def bbox_si(self):
        return self._lo, self._hi

    def named_face(self, name):
        return type('Face', (), {'identifier': name, 'edges': ()})()


def _units():
    return UnitSystem('mm', 'degree')


def _assembly():
    return Assembly(name='explode_case', units=_units())


def _attach(assembly, name, tx=0.0, ty=0.0, tz=0.0, part=None):
    inst = PartInstance(name, Path(f'{name}.kenforma'), part, assembly._units)
    inst.transform[0, 3] = float(tx)
    inst.transform[1, 3] = float(ty)
    inst.transform[2, 3] = float(tz)
    inst._initial_transform = inst.transform.copy()
    inst._assembly = assembly
    assembly._bind_visibility_clock(inst)
    inst._slot_index = len(assembly._instances)
    assembly._instances.append(inst)
    return inst


def _rot_z(radians: float) -> np.ndarray:
    c, s = np.cos(radians), np.sin(radians)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=float)


def _boxes_svg(collapsed, exploded, path: Path) -> str:
    """Top-view (XY) of instance AABBs, collapsed vs exploded."""
    def _extent(frames):
        xs, ys = [], []
        for _name, lo, hi in frames:
            xs.extend((lo[0], hi[0]))
            ys.extend((lo[1], hi[1]))
        return min(xs), min(ys), max(xs), max(ys)

    all_frames = collapsed + exploded
    min_x, min_y, max_x, max_y = _extent(all_frames)
    pad = 0.004
    min_x -= pad
    min_y -= pad
    max_x += pad
    max_y += pad
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    panel_w, panel_h = 280.0, 240.0

    def _map(x, y, ox):
        u = (x - min_x) / span_x
        v = (y - min_y) / span_y
        return ox + 20 + u * (panel_w - 40), 40 + (1.0 - v) * (panel_h - 50)

    def _panel(frames, ox, title, stroke):
        parts = [
            f'<text x="{ox + 20}" y="24" font-size="14" '
            f'font-family="sans-serif">{title}</text>'
        ]
        for name, lo, hi in frames:
            x0, y0 = _map(lo[0], lo[1], ox)
            x1, y1 = _map(hi[0], hi[1], ox)
            left, top = min(x0, x1), min(y0, y1)
            width, height = abs(x1 - x0), abs(y1 - y0)
            parts.append(
                f'<rect x="{left:.2f}" y="{top:.2f}" width="{width:.2f}" '
                f'height="{height:.2f}" fill="none" stroke="{stroke}" '
                f'stroke-width="2"/>'
            )
            parts.append(
                f'<text x="{left + 4:.2f}" y="{top - 4:.2f}" font-size="11" '
                f'font-family="sans-serif" fill="{stroke}">{name}</text>'
            )
        return '\n'.join(parts)

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="300" '
        'viewBox="0 0 600 300">\n'
        '<rect width="600" height="300" fill="white"/>\n'
        f'{_panel(collapsed, 0, "Collapsed (mate-solved)", "#333")}\n'
        f'{_panel(exploded, 300, "Exploded (+X 20 mm on cover)", "#0a6")}\n'
        '</svg>\n'
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(svg, encoding='utf-8')
    return svg


def _service_cover(distance=20.0 * mm, direction='+Z'):
    asm = _assembly()
    base = _attach(asm, 'base', part=_Cube('base'))
    cover = _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
    asm.explode_view('service').step(
        instances=['cover'], direction=direction, distance=distance,
    )
    return asm, base, cover


def _stub_placement_viewport(asm, cover):
    from kenforma.ui.gl.viewport import KenformaGLViewport

    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._assembly = asm
    view._assembly_instances = list(asm.instances)
    view._assembly_bounds = [None, None]
    view._tlas_generation = 0
    view._transforms_uploaded = object()
    view._bvh_uploaded = object()
    view._placement_reload_pending = False
    view._placement_reload_queued = False

    class _Stats:
        update = 'refit'

    class _Compiler:
        def __init__(self):
            self.calls = 0
            self.last_instance_transforms = [('collapsed', cover.name)]
            self.last_bvh_nodes = ['nodes']
            self.last_compile_stats = _Stats()

        def update_assembly(self, assembly):
            self.calls += 1
            assert assembly is asm
            offset = instance_display_transform(cover)[:3, 3]
            self.last_instance_transforms = [('live', tuple(offset))]
            return 'glsl'

    compiler = _Compiler()
    view._compiler = compiler
    view._transforms_pending = compiler.last_instance_transforms
    view.load_assembly = lambda *a, **k: None
    return view, compiler


# ── Apply / collapse ──────────────────────────────────────────────────────────

class TestApplyMovesNamedInstances:

    def test_named_instances_move_by_the_stated_vector(self):
        asm, base, cover = _service_cover()
        before_base = base.transform.copy()
        before_cover = cover.transform.copy()
        asm.apply_explode('service')

        np.testing.assert_array_equal(base.transform, before_base)
        np.testing.assert_array_equal(cover.transform, before_cover)
        np.testing.assert_allclose(
            instance_display_transform(cover)[:3, 3],
            before_cover[:3, 3] + np.array([0.0, 0.0, 0.020]),
            atol=1e-15,
        )
        np.testing.assert_array_equal(
            instance_display_transform(base), before_base,
        )
        assert asm.active_explode == 'service'

    def test_minus_x_moves_the_cover_to_the_negative_side(self):
        asm, _base, cover = _service_cover(distance=8.0 * mm, direction='-X')
        before = cover.transform.copy()
        asm.apply_explode('service')
        np.testing.assert_allclose(
            cover.display_transform[:3, 3],
            before[:3, 3] + np.array([-0.008, 0.0, 0.0]),
            atol=1e-15,
        )

    def test_collapse_restores_transforms_bit_for_bit(self):
        asm = _assembly()
        cover = _attach(asm, 'cover', tz=0.012)
        snap = cover.transform.copy()
        asm.explode_view('service').step(
            instances=[cover], direction=(0.0, 1.0, 0.0), distance=15.0 * mm,
        )
        asm.apply_explode('service')
        assert not np.array_equal(cover.display_transform, snap)
        asm.clear_explode()
        np.testing.assert_array_equal(cover.transform, snap)
        np.testing.assert_array_equal(cover.display_transform, snap)
        assert asm.active_explode is None


class TestStepsAreOrderedAndReversible:

    def test_later_step_adds_to_the_earlier_vector(self):
        asm = _assembly()
        bolt = _attach(asm, 'bolt')
        view = asm.explode_view('service')
        view.step(instances=['bolt'], direction='+X', distance=10.0 * mm)
        view.step(instances=['bolt'], direction='+Y', distance=5.0 * mm)
        asm.apply_explode('service')
        np.testing.assert_allclose(
            bolt.display_transform[:3, 3],
            np.array([0.010, 0.005, 0.0]),
            atol=1e-15,
        )

    def test_clear_is_the_reverse_of_every_step(self):
        asm = _assembly()
        a = _attach(asm, 'a', tx=0.01)
        b = _attach(asm, 'b', tx=0.03)
        snaps = {inst.name: inst.transform.copy() for inst in (a, b)}
        view = asm.explode_view('service')
        view.step(instances=['a', 'b'], direction='+Z', distance=8.0 * mm)
        view.step(instances=['b'], direction='-X', distance=4.0 * mm)
        asm.apply_explode('service')
        asm.collapse_explode()
        for inst in (a, b):
            np.testing.assert_array_equal(inst.transform, snaps[inst.name])
            np.testing.assert_array_equal(
                inst.display_transform, snaps[inst.name],
            )


class TestRefusals:

    def test_unknown_instance_is_a_named_sentence(self):
        asm = _assembly()
        _attach(asm, 'base')
        with pytest.raises(ExplodeError) as caught:
            asm.explode_view('service').step(
                instances=['missing'], direction='+X', distance=10.0 * mm,
            )
        assert caught.value.code == ExplodeError.UNKNOWN_INSTANCE

    def test_zero_direction_is_a_named_sentence(self):
        asm = _assembly()
        _attach(asm, 'base')
        with pytest.raises(ExplodeError) as caught:
            asm.explode_view('service').step(
                instances=['base'], direction=(0.0, 0.0, 0.0),
                distance=10.0 * mm,
            )
        assert caught.value.code == ExplodeError.ZERO_DIRECTION

    def test_unknown_view_refuses_apply(self):
        asm = _assembly()
        with pytest.raises(ExplodeError) as caught:
            asm.apply_explode('nope')
        assert caught.value.code == ExplodeError.UNKNOWN_VIEW

    def test_radial_from_the_instance_origin_is_zero_direction(self):
        asm = _assembly()
        _attach(asm, 'only')
        asm.explode_view('service').step(
            instances=['only'], radial=True, distance=10.0 * mm,
            center=(0.0, 0.0, 0.0) * mm,
        )
        with pytest.raises(ExplodeError) as caught:
            asm.apply_explode('service')
        assert caught.value.code == ExplodeError.ZERO_DIRECTION

    @pytest.mark.parametrize('distance', [
        0.0 * mm,
        -5.0 * mm,
        float('nan') * mm,
        float('inf') * mm,
        float('-inf') * mm,
    ])
    def test_non_positive_or_non_finite_distance_is_refused(self, distance):
        asm = _assembly()
        _attach(asm, 'base')
        with pytest.raises(ExplodeError) as caught:
            asm.explode_view('service').step(
                instances=['base'], direction='+X', distance=distance,
            )
        assert caught.value.code == ExplodeError.INVALID_DISTANCE
        assert 'positive finite' in str(caught.value)

    @pytest.mark.parametrize('distance_si', [0.0, -0.01, float('nan'), float('inf')])
    def test_from_dict_refuses_a_bad_stored_distance(self, distance_si):
        with pytest.raises(ExplodeError) as caught:
            ExplodeStep.from_dict({
                'instances': ['base'],
                'distance_si': distance_si,
                'direction': [1.0, 0.0, 0.0],
            })
        assert caught.value.code == ExplodeError.INVALID_DISTANCE

    def test_bare_center_tuple_is_not_metres(self):
        asm = _assembly()
        _attach(asm, 'left', tx=0.0)
        _attach(asm, 'right', tx=0.020)
        with pytest.raises(ExplodeError) as caught:
            asm.explode_view('spread').step(
                instances=['left', 'right'],
                radial=True,
                distance=10.0 * mm,
                center=(0.0, 0.0, 0.0),
            )
        assert caught.value.code == ExplodeError.BARE_CENTER
        assert 'Quantity' in str(caught.value)
        assert 'bare tuple is not metres' in str(caught.value)


class TestRadialAndAuto:

    def test_radial_moves_each_instance_away_from_the_centroid(self):
        asm = _assembly()
        left = _attach(asm, 'left', tx=0.0)
        right = _attach(asm, 'right', tx=0.020)
        asm.explode_view('spread').step(
            instances=['left', 'right'], radial=True, distance=10.0 * mm,
        )
        asm.apply_explode('spread')
        np.testing.assert_allclose(
            left.display_transform[:3, 3],
            np.array([-0.010, 0.0, 0.0]),
            atol=1e-12,
        )
        np.testing.assert_allclose(
            right.display_transform[:3, 3],
            np.array([0.030, 0.0, 0.0]),
            atol=1e-12,
        )

    def test_radial_two_plate_bolts_leave_both_plates(self):
        from kenforma.units import inch

        inch_si = float((1.0 * inch).to('m').magnitude)
        plate = _Aabb(
            'plate',
            (0.0, 0.0, 0.0),
            (6.0 * inch_si, 4.0 * inch_si, 0.375 * inch_si),
        )
        bolt = _Aabb(
            'bolt',
            (-0.1875 * inch_si, -0.1875 * inch_si, 0.0),
            (0.1875 * inch_si, 0.1875 * inch_si, 1.0 * inch_si),
        )
        asm = _assembly()
        bottom = _attach(asm, 'plate_bottom', part=plate)
        top = _attach(asm, 'plate_top', tz=0.375 * inch_si, part=plate)
        holes = (
            (0.75, 0.75), (5.25, 0.75), (0.75, 3.25), (5.25, 3.25),
        )
        bolts = [
            _attach(
                asm, f'bolt_{i + 1}',
                tx=x * inch_si, ty=y * inch_si, part=bolt,
            )
            for i, (x, y) in enumerate(holes)
        ]
        distance = 1.5 * inch
        asm.auto_explode('radial', mode='radial', distance=distance)
        asm.apply_explode('radial')
        distance_si = float(distance.to('m').magnitude)
        for bolt_inst in bolts:
            bolt_delta = (
                bolt_inst.display_transform[:3, 3] - bolt_inst.transform[:3, 3]
            )
            for plate_inst in (bottom, top):
                plate_delta = (
                    plate_inst.display_transform[:3, 3]
                    - plate_inst.transform[:3, 3]
                )
                rel = np.linalg.norm(bolt_delta - plate_delta)
                assert rel >= distance_si - 1e-6, (
                    f'{bolt_inst.name} vs {plate_inst.name}: '
                    f'{rel:.6f} m < {distance_si:.6f} m'
                )

    def test_auto_explode_radial_authors_one_step(self):
        asm = _assembly()
        _attach(asm, 'a', tx=0.0)
        _attach(asm, 'b', tx=0.020)
        view = asm.auto_explode(distance=12.0 * mm, mode='radial')
        assert view.name == 'auto'
        assert len(view.steps) == 1
        assert view.steps[0].radial is True

    def test_mate_axis_rotates_direction_local_on_a_rotated_instance(self):
        asm = _assembly()
        a = _attach(asm, 'a', tx=0.010)
        b = _attach(asm, 'b', tx=-0.010)
        rotation = _rot_z(np.pi / 2.0)
        a.transform[:3, :3] = rotation
        b.transform[:3, :3] = rotation
        a._initial_transform = a.transform.copy()
        b._initial_transform = b.transform.copy()
        # Local +X is world +Y after the 90° Z rotation.
        asm.mate_aligned(a.axis('X'), b.axis('X'), name='along_local_x')
        view = asm.auto_explode(
            name='about_world_y', mode='mate_axis', distance=10.0 * mm,
        )
        np.testing.assert_allclose(
            view.steps[0].axis, [0.0, 1.0, 0.0], atol=1e-12,
        )
        asm.apply_explode('about_world_y')
        # Radial about world +Y: motion stays in the XZ plane.
        np.testing.assert_allclose(
            a.display_transform[:3, 3], [0.020, 0.0, 0.0], atol=1e-12,
        )
        np.testing.assert_allclose(
            b.display_transform[:3, 3], [-0.020, 0.0, 0.0], atol=1e-12,
        )


# ── Hash, mates, save/load ────────────────────────────────────────────────────

class TestHashesAndMatesStaySolved:

    def test_apply_does_not_change_the_assembly_geometry_hash(
            self, monkeypatch):
        monkeypatch.setattr(
            'kenforma.geometry.assembly_hashing.part_geometry_hash',
            lambda part: f'sha256:{part.name}',
        )
        asm = _assembly()
        _attach(asm, 'base', part=_Cube('base'))
        _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
        before = assembly_geometry_hash(asm)
        authored = explode_state_hash(asm)
        asm.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        defined = explode_state_hash(asm)
        assert defined != authored
        asm.apply_explode('service')
        assert assembly_geometry_hash(asm) == before
        applied = explode_state_hash(asm)
        assert applied != defined
        asm.clear_explode()
        assert assembly_geometry_hash(asm) == before
        assert explode_state_hash(asm) == defined

    def test_apply_does_not_change_mate_residuals(self):
        asm = _assembly()
        a = _attach(asm, 'a')
        b = _attach(asm, 'b', tz=0.010)
        asm.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
        before = asm.mate_residuals()
        asm.explode_view('service').step(
            instances=['b'], direction='+Z', distance=25.0 * mm,
        )
        asm.apply_explode('service')
        after = asm.mate_residuals()
        assert after.keys() == before.keys()
        for key in before:
            assert after[key] == before[key]


class TestSaveLoadRoundTrip:

    def test_to_dict_and_load_explode_state_restore_the_overlay(self):
        src = _assembly()
        _attach(src, 'base')
        cover = _attach(src, 'cover', tz=0.012)
        src.explode_view('service').step(
            instances=['cover'], direction='+X', distance=18.0 * mm,
        )
        src.apply_explode('service')
        payload = src.to_dict()
        assert payload['active_explode'] == 'service'
        assert payload['explode_views'][0]['name'] == 'service'

        dst = _assembly()
        _attach(dst, 'base')
        other = _attach(dst, 'cover', tz=0.012)
        dst.load_explode_state(payload)
        assert dst.active_explode == 'service'
        np.testing.assert_allclose(
            other.display_transform, cover.display_transform, atol=1e-15,
        )
        np.testing.assert_array_equal(other.transform, cover.transform)
        assert explode_state_hash(dst) == explode_state_hash(src)

    def test_kenforma_source_round_trip_keeps_display_pose(self, tmp_path):
        from kenforma.units import execute_kenforma_source

        source = (
            'from kenforma.assembly import Assembly, PartInstance\n'
            'from kenforma.units import UnitSystem, mm\n'
            'from pathlib import Path\n'
            'asm = Assembly(name="loop", units=UnitSystem("mm", "degree"))\n'
            'cover = PartInstance("cover", Path("cover.kenforma"), None, '
            'asm._units)\n'
            'cover.transform[2, 3] = 0.012\n'
            'asm._instances.append(cover)\n'
            'asm.explode_view("service").step('
            'instances=["cover"], direction="+Z", distance=20*mm)\n'
            'asm.apply_explode("service")\n'
        )
        first = execute_kenforma_source(source)
        second = execute_kenforma_source(source)
        a = first['asm'].instances[0].display_transform
        b = second['asm'].instances[0].display_transform
        np.testing.assert_array_equal(a, b)
        assert first['asm'].active_explode == 'service'
        assert explode_state_hash(first['asm']) == explode_state_hash(
            second['asm'])


class TestTweenNotCommitted:
    """A fraction t<1 is display-only. Save/load never writes a tween."""

    def test_fraction_half_leaves_explode_state_and_reloads_unexploded(self):
        src = _assembly()
        _attach(src, 'base', part=_Cube('base'))
        cover = _attach(src, 'cover', tz=0.012, part=_Cube('cover'))
        src.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        before = explode_state(src)
        assert before['active_explode'] is None
        vis_before = int(src._visibility_clock.generation)
        gen_before = int(src._explode_generation)
        cache_before = src._explode_offset_cache
        _apply_explode_fraction(src, 'service', 0.5)
        assert explode_state(src) == before
        assert src._active_explode is None
        assert src._explode_tween == ('service', 0.5)
        assert src._explode_offset_cache is cache_before
        assert int(src._visibility_clock.generation) == vis_before
        assert int(src._explode_generation) == gen_before + 1
        expected = instance_solved_transform(cover)[:3, 3] + np.array(
            [0.0, 0.0, 0.010])
        np.testing.assert_allclose(
            instance_display_transform(cover)[:3, 3], expected, atol=1e-12)

        payload = src.to_dict()
        assert payload['active_explode'] is None
        dst = _assembly()
        _attach(dst, 'base', part=_Cube('base'))
        other = _attach(dst, 'cover', tz=0.012, part=_Cube('cover'))
        dst.load_explode_state(payload)
        assert dst.active_explode is None
        assert getattr(dst, '_explode_tween', None) is None
        np.testing.assert_allclose(
            instance_display_transform(other),
            instance_solved_transform(other),
            atol=1e-15,
        )

    def test_fraction_half_then_clear_restores_display_and_cache(self):
        asm = _assembly()
        _attach(asm, 'base', part=_Cube('base'))
        cover = _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
        asm.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        _apply_explode_fraction(asm, 'service', 0.5)
        assert asm._explode_tween == ('service', 0.5)
        asm.clear_explode()
        assert asm._explode_tween is None
        assert asm._explode_offset_cache is None
        assert asm._active_explode is None
        for inst in asm.instances:
            np.testing.assert_allclose(
                instance_display_transform(inst),
                instance_solved_transform(inst),
                atol=1e-15,
            )
        np.testing.assert_allclose(
            instance_display_transform(cover),
            instance_solved_transform(cover),
            atol=1e-15,
        )

    def test_export_ignores_the_tween(self):
        asm = _assembly()
        _attach(asm, 'base', part=_Cube('base'))
        cover = _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
        asm.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        committed = instance_export_transform(cover, exploded=True)
        np.testing.assert_allclose(
            committed, instance_solved_transform(cover), atol=1e-15)
        _apply_explode_fraction(asm, 'service', 0.5)
        exported = instance_export_transform(cover, exploded=True)
        displayed = instance_display_transform(cover)
        np.testing.assert_allclose(exported, committed, atol=1e-15)
        assert not np.allclose(exported, displayed, atol=1e-9)
        asm.apply_explode('service')
        applied = instance_export_transform(cover, exploded=True)
        _apply_explode_fraction(asm, 'service', 0.5)
        still = instance_export_transform(cover, exploded=True)
        np.testing.assert_allclose(still, applied, atol=1e-15)
        assert not np.allclose(
            still, instance_display_transform(cover), atol=1e-9)

    def test_bounds_and_interference_abort_match_committed(self):
        asm = _assembly()
        _attach(asm, 'base', part=_Cube('base'))
        cover = _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
        asm.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        committed_bbox = instance_display_bbox(cover)
        committed_clash = np.array(cover.transform, copy=True)
        _apply_explode_fraction(asm, 'service', 0.5)
        vis_mid = int(asm._visibility_clock.generation)
        mid_bbox = instance_display_bbox(cover)
        mid_clash = np.array(cover.transform, copy=True)
        assert mid_bbox == committed_bbox
        np.testing.assert_array_equal(mid_clash, committed_clash)
        assert not np.allclose(
            instance_display_transform(cover),
            instance_solved_transform(cover),
            atol=1e-9,
        )
        _clear_explode_tween(asm)
        assert int(asm._visibility_clock.generation) == vis_mid + 1
        assert instance_display_bbox(cover) == committed_bbox
        np.testing.assert_array_equal(cover.transform, committed_clash)

        asm.apply_explode('service')
        applied_bbox = instance_display_bbox(cover)
        applied_clash = np.array(cover.transform, copy=True)
        _apply_explode_fraction(asm, 'service', 0.5)
        vis_applied = int(asm._visibility_clock.generation)
        assert instance_display_bbox(cover) == applied_bbox
        np.testing.assert_array_equal(cover.transform, applied_clash)
        _clear_explode_tween(asm)
        assert int(asm._visibility_clock.generation) == vis_applied + 1
        assert instance_display_bbox(cover) == applied_bbox
        np.testing.assert_array_equal(cover.transform, applied_clash)

    def test_corrupt_tween_t_does_not_raise_in_paint(self, caplog):
        import logging

        asm = _assembly()
        _attach(asm, 'base', part=_Cube('base'))
        cover = _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
        asm.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        asm._explode_tween = ('service', float('nan'))
        with caplog.at_level(
                logging.WARNING, logger='kenforma.assembly.explode'):
            offset = explode_offset_si(cover)
            shown = instance_display_transform(cover)
        assert offset is None
        assert asm._explode_tween is None
        np.testing.assert_allclose(
            shown, instance_solved_transform(cover), atol=1e-15)
        assert any('tween dropped' in rec.message for rec in caplog.records)
        caplog.clear()
        asm._explode_tween = ('service', 1.5)
        explode_offset_si(cover)
        assert asm._explode_tween is None
        assert not any(
            'tween dropped' in rec.message for rec in caplog.records)


# ── Render / export hooks ─────────────────────────────────────────────────────

class TestDisplayBBoxAndViewport:

    def test_display_bbox_translates_with_the_overlay(self):
        asm = _assembly()
        cover = _attach(asm, 'cover', tz=0.0, part=_Cube('cover', side=0.010))
        lo0, hi0 = instance_display_bbox(cover)
        asm.explode_view('service').step(
            instances=['cover'], direction='+X', distance=20.0 * mm,
        )
        asm.apply_explode('service')
        lo1, hi1 = instance_display_bbox(cover)
        np.testing.assert_allclose(lo1, np.add(lo0, (0.020, 0.0, 0.0)))
        np.testing.assert_allclose(hi1, np.add(hi0, (0.020, 0.0, 0.0)))

    def test_viewport_world_transform_includes_the_overlay(self):
        from kenforma.ui.gl.compiler import (
            GlslSdfCompiler,
            instance_world_transform,
        )

        asm = _assembly()
        cover = _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
        solved = instance_world_transform(cover).copy()
        asm.explode_view('service').step(
            instances=['cover'], direction='+Y', distance=12.0 * mm,
        )
        asm.apply_explode('service')
        shown = instance_world_transform(cover)
        np.testing.assert_allclose(
            shown[:3, 3], solved[:3, 3] + np.array([0.0, 0.012, 0.0]),
        )
        effective = GlslSdfCompiler._effective_world_transform(cover)
        np.testing.assert_allclose(effective[:3, 3], shown[:3, 3])

    def test_apply_and_clear_advance_the_visibility_clock(self):
        asm, _base, _cover = _service_cover()
        clock = asm._visibility_clock
        before = int(clock.generation)
        before_explode = int(asm._explode_generation)
        asm.apply_explode('service')
        after_apply = int(clock.generation)
        assert after_apply == before + 1
        assert int(asm._explode_generation) == before_explode + 1
        asm.clear_explode()
        assert int(clock.generation) == after_apply + 1
        assert int(asm._explode_generation) == before_explode + 2

    def test_apply_syncs_viewport_placements_without_load_assembly(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport

        asm, _base, cover = _service_cover()
        loads = []
        view, compiler = _stub_placement_viewport(asm, cover)
        view.load_assembly = lambda *a, **k: loads.append(1)
        view._placement_xform_stamp = (
            KenformaGLViewport._placement_clock_stamp(view))

        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 0

        asm.apply_explode('service')
        assert KenformaGLViewport._sync_instance_placements(view) is True
        assert loads == []
        assert compiler.calls == 1
        assert view._transforms_uploaded is None
        assert view._transforms_pending[0][0] == 'live'
        np.testing.assert_allclose(
            view._transforms_pending[0][1],
            cover.transform[:3, 3] + np.array([0.0, 0.0, 0.020]),
        )
        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 1

        asm.clear_explode()
        assert KenformaGLViewport._sync_instance_placements(view) is True
        assert loads == []
        assert compiler.calls == 2
        np.testing.assert_allclose(
            view._transforms_pending[0][1], cover.transform[:3, 3],
        )

    def test_hide_toggle_does_not_call_update_assembly(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport

        asm, _base, cover = _service_cover()
        view, compiler = _stub_placement_viewport(asm, cover)
        seeded = KenformaGLViewport._placement_clock_stamp(view)
        view._placement_xform_stamp = seeded
        vis_before = int(asm._visibility_clock.generation)
        explode_before = int(asm._explode_generation)

        cover.visible = False
        assert int(asm._visibility_clock.generation) == vis_before + 1
        assert int(asm._explode_generation) == explode_before
        assert KenformaGLViewport._placement_clock_stamp(view) == seeded
        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 0

    def test_rebuild_plan_leaves_stamp_unset_and_defers_reload(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport
        from kenforma.gpu.shape_match import REBUILD

        asm, _base, cover = _service_cover()
        loads = []
        view, compiler = _stub_placement_viewport(asm, cover)
        compiler.last_compile_stats.update = REBUILD
        uploaded = object()
        view._transforms_uploaded = uploaded
        view._transforms_pending = [('collapsed', cover.name)]
        view.load_assembly = lambda *a, **k: loads.append((a, k))
        seeded = KenformaGLViewport._placement_clock_stamp(view)
        view._placement_xform_stamp = seeded

        asm.apply_explode('service')
        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 1
        assert view._placement_xform_stamp == seeded
        assert view._transforms_uploaded is uploaded
        assert view._transforms_pending == [('collapsed', cover.name)]
        assert loads == []
        assert view._placement_reload_pending is True

        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 1

        KenformaGLViewport._run_placement_reload(view)
        assert loads == [((asm,), {'keep_camera': True})]
        assert view._placement_reload_pending is False

    def test_missing_compile_stats_is_a_rebuild_plan(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport

        asm, _base, cover = _service_cover()
        view, compiler = _stub_placement_viewport(asm, cover)
        compiler.last_compile_stats = None
        seeded = KenformaGLViewport._placement_clock_stamp(view)
        view._placement_xform_stamp = seeded
        asm.apply_explode('service')
        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 1
        assert view._placement_xform_stamp == seeded
        assert view._placement_reload_pending is True

    def test_explode_sync_runs_before_lod_cut(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport

        asm, _base, cover = _service_cover()
        view, _compiler = _stub_placement_viewport(asm, cover)
        order = []
        view._sync_instance_placements = lambda: order.append('sync')
        view._upload_lod_cut = lambda: order.append('lod')
        view._upload_transform_texture = lambda: order.append('xform')
        KenformaGLViewport._upload_instance_gpu_state(view)
        assert order == ['sync', 'lod', 'xform']

    def test_active_step_and_solve_sync_viewport_placements(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport

        asm, _base, cover = _service_cover()
        view, compiler = _stub_placement_viewport(asm, cover)
        view._placement_xform_stamp = (
            KenformaGLViewport._placement_clock_stamp(view))

        asm.apply_explode('service')
        assert KenformaGLViewport._sync_instance_placements(view) is True
        assert compiler.calls == 1
        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 1

        before = int(asm._explode_generation)
        asm.explode_view('service').step(
            instances=['cover'], direction='+X', distance=5.0 * mm,
        )
        assert int(asm._explode_generation) == before + 1
        assert KenformaGLViewport._sync_instance_placements(view) is True
        assert compiler.calls == 2
        np.testing.assert_allclose(
            view._transforms_pending[0][1],
            cover.transform[:3, 3] + np.array([0.005, 0.0, 0.020]),
        )
        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 2

        asm.solve()
        assert int(asm._explode_generation) == before + 2
        assert KenformaGLViewport._sync_instance_placements(view) is True
        assert compiler.calls == 3
        assert KenformaGLViewport._sync_instance_placements(view) is False
        assert compiler.calls == 3

    def test_none_bounds_entry_does_not_break_fit_or_box_select(self):
        from kenforma.gpu.culling import TIER_TRACE
        from kenforma.ui.gl.viewport import KenformaGLViewport

        asm, base, cover = _service_cover()
        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._assembly = asm
        view._assembly_instances = list(asm.instances)
        view._assembly_materials = [base.part, cover.part]
        view._assembly_bounds = [
            ((0.0, 0.0, 0.0), (0.01, 0.01, 0.01)),
            None,
        ]
        view._lod_skip_instances = None
        view._lod_live_ids = None
        view._orbit_fill_cache = None
        view._brick_cache = None
        view._placement_reload_pending = False
        view._selected_instance = -1
        view._selected_instance_count = 0
        view._box_filter = None
        view.width = lambda: 200
        view.height = lambda: 200

        class _Cam:
            target = (0.0, 0.0, 0.0)
            fov = 45.0

            def position(self):
                return (0.0, -0.2, 0.05)

            def fit(self, *a, **k):
                self.fitted = True

        view._camera = _Cam()
        tiers = KenformaGLViewport.instance_tiers(view, 200, 200)
        assert len(tiers) == 2
        assert tiers[1] == TIER_TRACE
        targets = KenformaGLViewport._box_targets(view)
        assert all(t is not None for t in targets)
        KenformaGLViewport.scene_bounds(view)
        KenformaGLViewport.fit_scene(view)


class TestUniqueNamesAndLiveRecompute:

    def test_duplicate_instance_name_offsets_once(self):
        asm = _assembly()
        cover = _attach(asm, 'cover', tz=0.012)
        asm.explode_view('service').step(
            instances=['cover', 'cover'], direction='+X', distance=10.0 * mm,
        )
        asm.apply_explode('service')
        np.testing.assert_allclose(
            cover.display_transform[:3, 3],
            cover.transform[:3, 3] + np.array([0.010, 0.0, 0.0]),
            atol=1e-15,
        )

    def test_radial_offset_recomputation_follows_a_new_solved_pose(self):
        asm = _assembly()
        left = _attach(asm, 'left', tx=0.0)
        right = _attach(asm, 'right', tx=0.020)
        asm.explode_view('spread').step(
            instances=['left', 'right'], radial=True, distance=10.0 * mm,
        )
        asm.apply_explode('spread')
        np.testing.assert_allclose(
            left.display_transform[:3, 3], [-0.010, 0.0, 0.0], atol=1e-12,
        )
        right.transform[0, 3] = 0.020
        right.transform[1, 3] = 0.020
        # Stale offsets would keep left on −X. Live radial uses the new
        # centroid at (0.010, 0.010, 0) so left moves southwest.
        expected = np.array([-0.010, -0.010, 0.0], dtype=float) / np.sqrt(2.0)
        np.testing.assert_allclose(
            left.display_transform[:3, 3], expected, atol=1e-12,
        )


class TestA1PlacementCases:
    """QA2 A1: STEP and drawing 4×4s in applied / collapse / no-view."""

    def _step(self, inst, **kwargs):
        from kenforma.export.step import StepExportConfig
        from kenforma.export.step_assembly import step_export_matrix
        return step_export_matrix(inst, StepExportConfig(**kwargs))

    def _draw(self, inst, **kwargs):
        from kenforma.drawing.view.assembly import drawing_instance_pose_mm
        from kenforma.drawing.view.assembly import transform_in_mm
        return np.asarray(drawing_instance_pose_mm(inst, **kwargs), dtype=float), (
            np.asarray(transform_in_mm(inst.transform), dtype=float)
        )

    def test_a_applied_offset_is_exactly_once_when_opted_in(self):
        asm, base, cover = _service_cover()
        asm.apply_explode('service')
        once = cover.transform.copy()
        once[:3, 3] = once[:3, 3] + np.array([0.0, 0.0, 0.020])
        doubled = once.copy()
        doubled[:3, 3] = doubled[:3, 3] + np.array([0.0, 0.0, 0.020])

        for inst, expected in ((base, base.transform), (cover, once)):
            placed = self._step(inst, exploded=True)
            np.testing.assert_allclose(placed, expected, atol=1e-15)
            assert not np.allclose(placed, doubled)
            # revert-to-transform would drop the cover offset.
            if inst is cover:
                assert not np.array_equal(placed, inst.transform)

        draw, solved_mm = self._draw(cover, exploded=True)
        np.testing.assert_allclose(draw[2][3], 32.0, atol=1e-12)
        assert draw[2][3] != pytest.approx(52.0)
        assert draw[2][3] != pytest.approx(solved_mm[2][3])

        # Default STEP/drawing stay solved while the view is active (N1 / B2).
        np.testing.assert_array_equal(self._step(cover), cover.transform)
        draw_default, _ = self._draw(cover)
        np.testing.assert_allclose(draw_default[2][3], 12.0, atol=1e-12)

    def test_b_collapse_matches_the_unexploded_placement(self):
        asm, base, cover = _service_cover()
        before = {inst.name: inst.transform.copy() for inst in (base, cover)}
        asm.apply_explode('service')
        asm.clear_explode()
        for inst in (base, cover):
            snap = before[inst.name]
            np.testing.assert_array_equal(self._step(inst), snap)
            np.testing.assert_array_equal(
                self._step(inst, exploded=True), snap,
            )
            draw, solved_mm = self._draw(inst, exploded=True)
            np.testing.assert_array_equal(draw, solved_mm)
            np.testing.assert_array_equal(inst.transform, snap)

    def test_c_no_view_matches_main_solved_poses(self):
        asm, base, cover = _service_cover()
        # Authored, never applied — same as main: placement is transform.
        for inst in (base, cover):
            np.testing.assert_array_equal(self._step(inst), inst.transform)
            np.testing.assert_array_equal(
                instance_export_transform(inst), inst.transform,
            )
            draw, solved_mm = self._draw(inst)
            np.testing.assert_array_equal(draw, solved_mm)

    def test_step_and_drawing_helpers_are_the_recorded_paths(self, monkeypatch):
        from kenforma.export.step import StepExportConfig
        from kenforma.export import step_assembly
        from kenforma.drawing.view import assembly as drawing_asm

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        step_seen = []
        draw_seen = []

        def fake_export(inst, *, exploded=False, explode_view=None):
            step_seen.append((inst.name, exploded, explode_view))
            T = np.eye(4)
            T[0, 0] = 3.0
            return T

        def fake_draw(inst, *, exploded=False, explode_view=None):
            draw_seen.append((inst.name, exploded, explode_view))
            return [[3.0, 0.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0, 0.0],
                    [0.0, 0.0, 1.0, 0.0],
                    [0.0, 0.0, 0.0, 1.0]]

        monkeypatch.setattr(step_assembly, 'instance_export_transform', fake_export)
        monkeypatch.setattr(drawing_asm, 'drawing_instance_pose_mm', fake_draw)
        placed = step_assembly.step_export_matrix(
            cover, StepExportConfig(exploded=True),
        )
        assert step_seen == [('cover', True, None)]
        np.testing.assert_array_equal(placed, fake_export(cover, exploded=True))
        assert not np.array_equal(placed, cover.transform)

        from kenforma.drawing.view.assembly import AssemblyView
        face = AssemblyView(
            assembly=asm, projection='front', pos=(0.0, 0.0), exploded=True,
        ).named_face(cover, 'Top')
        assert draw_seen == [('cover', True, None)]
        assert face.transform_mm[0][0] == pytest.approx(3.0)


class TestStepPlacementOptIn:
    """A1 / B1: default STEP is solved; exploded is one offset, not two."""

    def test_default_export_stays_solved_while_a_view_is_active(self):
        from kenforma.export.step import StepExportConfig
        from kenforma.export.step_assembly import step_export_matrix

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        placed = step_export_matrix(cover, StepExportConfig())
        np.testing.assert_array_equal(placed, cover.transform)
        np.testing.assert_array_equal(placed, instance_solved_transform(cover))
        assert not np.array_equal(placed[:3, 3], cover.display_transform[:3, 3])

    def test_exploded_true_applies_the_overlay_once(self):
        from kenforma.export.step import StepExportConfig
        from kenforma.export.step_assembly import step_export_matrix

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        placed = step_export_matrix(cover, StepExportConfig(exploded=True))
        once = cover.transform.copy()
        once[:3, 3] = once[:3, 3] + np.array([0.0, 0.0, 0.020])
        np.testing.assert_allclose(placed, once, atol=1e-15)
        doubled = once.copy()
        doubled[:3, 3] = doubled[:3, 3] + np.array([0.0, 0.0, 0.020])
        assert not np.allclose(placed, doubled)

    def test_explode_view_opt_in_does_not_need_apply(self):
        from kenforma.export.step import StepExportConfig
        from kenforma.export.step_assembly import step_export_matrix

        asm, _base, cover = _service_cover()
        placed = step_export_matrix(
            cover, StepExportConfig(explode_view='service'),
        )
        np.testing.assert_allclose(
            placed[:3, 3],
            cover.transform[:3, 3] + np.array([0.0, 0.0, 0.020]),
            atol=1e-15,
        )

    def test_unknown_explode_view_refuses(self):
        from kenforma.export.step import StepExportConfig
        from kenforma.export.step_assembly import step_export_matrix

        asm, _base, cover = _service_cover()
        with pytest.raises(ExplodeError) as caught:
            step_export_matrix(cover, StepExportConfig(explode_view='missing'))
        assert caught.value.code == ExplodeError.UNKNOWN_VIEW

    def test_step_export_matrix_calls_instance_export_transform(
            self, monkeypatch):
        from kenforma.export.step import StepExportConfig
        from kenforma.export.step_assembly import step_export_matrix

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        seen = []

        def fake(inst, *, exploded=False, explode_view=None):
            seen.append((inst.name, exploded, explode_view))
            return np.diag([2.0, 2.0, 2.0, 1.0])

        monkeypatch.setattr(
            'kenforma.export.step_assembly.instance_export_transform', fake,
        )
        placed = step_export_matrix(cover, StepExportConfig(exploded=True))
        assert seen == [('cover', True, None)]
        np.testing.assert_array_equal(placed, np.diag([2.0, 2.0, 2.0, 1.0]))
        # revert-to-transform would return the solved pose, not the fake.
        assert not np.array_equal(placed, cover.transform)


class TestDrawingPlacementOptIn:
    """A1 / B2: named_face and drawing poses stay solved unless opted in."""

    def test_named_face_uses_the_solved_pose_when_a_view_is_active(self):
        from kenforma.drawing.view.assembly import AssemblyView

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        view = AssemblyView(assembly=asm, projection='front', pos=(0.0, 0.0))
        face = view.named_face('cover', 'Top')
        # transform_mm translation is millimetres of the solved pose.
        assert face.transform_mm[2][3] == pytest.approx(12.0)
        display_mm = cover.display_transform[2, 3] * 1000.0
        assert face.transform_mm[2][3] != pytest.approx(display_mm)

    def test_exploded_view_named_face_is_one_offset(self):
        from kenforma.drawing.view.assembly import AssemblyView

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        view = AssemblyView(
            assembly=asm, projection='front', pos=(0.0, 0.0), exploded=True,
        )
        face = view.named_face('cover', 'Top')
        assert face.transform_mm[2][3] == pytest.approx(32.0)
        assert face.transform_mm[2][3] != pytest.approx(52.0)

    def test_drawing_pose_default_is_solved(self):
        from kenforma.drawing.view.assembly import drawing_instance_pose_mm

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        pose = drawing_instance_pose_mm(cover)
        assert pose[2][3] == pytest.approx(12.0)
        exploded = drawing_instance_pose_mm(cover, exploded=True)
        assert exploded[2][3] == pytest.approx(32.0)
        assert exploded[2][3] != pytest.approx(52.0)

    def test_named_face_calls_drawing_instance_pose_mm(self, monkeypatch):
        from kenforma.drawing.view import assembly as drawing_asm
        from kenforma.drawing.view.assembly import AssemblyView

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        seen = []

        def fake(inst, *, exploded=False, explode_view=None):
            seen.append((inst.name, exploded, explode_view))
            return [
                [1.0, 0.0, 0.0, 7.0],
                [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ]

        monkeypatch.setattr(drawing_asm, 'drawing_instance_pose_mm', fake)
        view = AssemblyView(assembly=asm, projection='front', pos=(0.0, 0.0))
        face = view.named_face(cover, 'Top')
        assert seen == [('cover', False, None)]
        assert face.transform_mm[0][3] == pytest.approx(7.0)
        exploded = AssemblyView(
            assembly=asm, projection='front', pos=(0.0, 0.0), exploded=True,
        )
        exploded.named_face(cover, 'Top')
        assert seen[-1] == ('cover', True, None)

    def test_export_transform_is_solved_unless_asked(self):
        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        np.testing.assert_array_equal(
            instance_export_transform(cover), cover.transform,
        )
        exploded = instance_export_transform(cover, exploded=True)
        np.testing.assert_allclose(
            exploded[:3, 3],
            cover.transform[:3, 3] + np.array([0.0, 0.0, 0.020]),
            atol=1e-15,
        )


class TestRenderProof:

    def test_render_proof_svg_shows_the_cover_shift(self, tmp_path):
        asm = _assembly()
        _attach(asm, 'base', part=_Cube('base'))
        cover = _attach(asm, 'cover', tx=0.0, ty=0.012, part=_Cube('cover'))
        collapsed = [
            ('base', *instance_display_bbox(asm.instances[0])),
            ('cover', *instance_display_bbox(cover)),
        ]
        asm.explode_view('service').step(
            instances=['cover'], direction='+X', distance=20.0 * mm,
        )
        asm.apply_explode('service')
        exploded = [
            ('base', *instance_display_bbox(asm.instances[0])),
            ('cover', *instance_display_bbox(cover)),
        ]
        written = tmp_path / 'explode_view_proof.svg'
        svg = _boxes_svg(collapsed, exploded, written)
        assert 'Collapsed' in svg
        assert 'Exploded' in svg
        cover_lo = exploded[1][1]
        assert cover_lo[0] == pytest.approx(0.020)
        assert written.is_file()
        assert written.parent == tmp_path


class TestOffsetCacheAndPaintFallback:
    """B6: cache per (view, solve generation); paint never raises."""

    def test_viewport_reads_do_not_recompute_per_frame(self, monkeypatch):
        from kenforma.assembly import explode as explode_mod
        from kenforma.ui.gl.compiler import instance_world_transform

        calls = {'n': 0}
        real = explode_mod.compute_explode_offsets

        def counted(assembly, view):
            calls['n'] += 1
            return real(assembly, view)

        monkeypatch.setattr(explode_mod, 'compute_explode_offsets', counted)
        asm, base, cover = _service_cover()
        asm.apply_explode('service')
        assert calls['n'] == 1
        for _ in range(4):
            instance_world_transform(cover)
            instance_world_transform(base)
            instance_display_transform(cover)
        assert calls['n'] == 1

    def test_cache_invalidates_on_apply_collapse_edit_and_resolve(
            self, monkeypatch):
        from kenforma.assembly import explode as explode_mod

        calls = {'n': 0}
        real = explode_mod.compute_explode_offsets

        def counted(assembly, view):
            calls['n'] += 1
            return real(assembly, view)

        monkeypatch.setattr(explode_mod, 'compute_explode_offsets', counted)
        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        assert calls['n'] == 1
        assert asm._explode_offset_cache is not None
        instance_display_transform(cover)
        instance_display_transform(cover)
        assert calls['n'] == 1

        asm.explode_view('service').step(
            instances=['cover'], direction='+X', distance=5.0 * mm,
        )
        assert asm._explode_offset_cache is None
        shown = instance_display_transform(cover)
        assert calls['n'] == 2
        np.testing.assert_allclose(
            shown[:3, 3],
            cover.transform[:3, 3] + np.array([0.005, 0.0, 0.020]),
            atol=1e-15,
        )

        asm.clear_explode()
        assert asm._explode_offset_cache is None
        instance_display_transform(cover)
        assert calls['n'] == 2

        asm.apply_explode('service')
        after_apply = calls['n']
        assert asm._explode_offset_cache is not None
        instance_display_transform(cover)
        assert calls['n'] == after_apply

        asm.solve()
        assert asm._explode_offset_cache is None
        instance_display_transform(cover)
        assert calls['n'] == after_apply + 1

    def test_view_fingerprint_includes_axis_center_and_name(self):
        from kenforma.assembly.explode import ExplodeStep, _view_fingerprint

        def _fp(**kwargs):
            fields = dict(
                instances=('cover',),
                distance_si=0.020,
                direction=(0.0, 0.0, 1.0),
                radial=True,
                axis=(0.0, 0.0, 1.0),
                center=(0.0, 0.0, 0.0),
                name='spread',
            )
            fields.update(kwargs)
            view = type('V', (), {'steps': [ExplodeStep(**fields)]})()
            return _view_fingerprint(view)

        base = _fp()
        assert _fp(axis=(1.0, 0.0, 0.0)) != base
        assert _fp(center=(0.010, 0.0, 0.0)) != base
        assert _fp(name='other') != base
        assert _fp() == base

    def test_paint_falls_back_when_an_instance_is_removed(self):
        asm, base, cover = _service_cover()
        asm.apply_explode('service')
        asm._instances = [base]
        with pytest.warns(UserWarning, match='Explode overlay skipped'):
            shown = instance_display_transform(base)
        np.testing.assert_array_equal(shown, base.transform)
        from kenforma.ui.gl.compiler import instance_world_transform
        instance_world_transform(base)

    def test_paint_falls_back_when_a_radial_instance_hits_the_centroid(self):
        asm = _assembly()
        left = _attach(asm, 'left', tx=0.0)
        _attach(asm, 'right', tx=0.020)
        asm.explode_view('spread').step(
            instances=['left', 'right'], radial=True, distance=10.0 * mm,
        )
        asm.apply_explode('spread')
        # Same origin as the other named instance: the radial vector is zero.
        left.transform[0, 3] = 0.020
        with pytest.warns(UserWarning, match='Explode overlay skipped'):
            shown = instance_display_transform(left)
        np.testing.assert_array_equal(shown, left.transform)


class TestApplyTimeDistanceAndLoad:
    def test_apply_refuses_nan_inf_and_negative_on_a_raw_step(self):
        asm = _assembly()
        _attach(asm, 'base')
        for value in (float('nan'), float('inf'), -0.004):
            view = asm.explode_view(f'raw_{value}')
            view.steps.append(ExplodeStep(
                instances=('base',),
                distance_si=value,
                direction=(1.0, 0.0, 0.0),
            ))
            with pytest.raises(ExplodeError) as caught:
                asm.apply_explode(view.name)
            assert caught.value.code == ExplodeError.INVALID_DISTANCE
            assert asm.active_explode is None

    def test_bad_load_payload_leaves_existing_views(self):
        asm = _assembly()
        _attach(asm, 'base')
        asm.explode_view('keep').step(
            instances=['base'], direction='+X', distance=10.0 * mm,
        )
        with pytest.raises(ExplodeError) as caught:
            asm.load_explode_state({
                'explode_views': [{
                    'name': 'bad',
                    'steps': [{
                        'instances': ['base'],
                        'distance_si': -0.01,
                        'direction': [1.0, 0.0, 0.0],
                    }],
                }],
                'active_explode': 'bad',
            })
        assert caught.value.code == ExplodeError.INVALID_DISTANCE
        assert [view.name for view in asm.explode_views] == ['keep']

    def test_missing_entity_instance_raises_no_mate_axis(self):
        from kenforma.assembly.explode import _axis_direction_world

        entity = type('Axis', (), {
            'instance': None,
            'direction_local': np.array([1.0, 0.0, 0.0]),
        })()
        assert _axis_direction_world(entity) is None
        asm = _assembly()
        a = _attach(asm, 'a')
        b = _attach(asm, 'b', tx=0.020)
        asm.mate_aligned(a.axis('X'), b.axis('X'), name='along_x')
        asm.mates[0].entity_a.instance = None
        asm.mates[0].entity_b.instance = None
        with pytest.raises(ExplodeError) as caught:
            asm.auto_explode(mode='mate_axis', distance=10.0 * mm)
        assert caught.value.code == ExplodeError.NO_MATE_AXIS


def _stub_xcaf_writer(monkeypatch, sa, placed):
    class _Loc:
        def __init__(self, trsf):
            placed.append(np.array(trsf, dtype=float, copy=True))

    class _Tool:
        def NewShape(self):
            return 'root'

        def AddShape(self, *args):
            return 'proto'

        def AddComponent(self, *args):
            return 'comp'

        def UpdateAssemblies(self):
            return None

        def GetShape(self, *args):
            return None

        @staticmethod
        def ShapeTool(_main):
            return _Tool()

    class _App:
        @staticmethod
        def GetApplication():
            return _App()

        def NewDocument(self, *args):
            return None

    class _Doc:
        def __init__(self, *_args):
            pass

        def Main(self):
            return 'main'

    class _FE:
        warnings = []

        def __init__(self, part):
            pass

        def evaluate(self):
            return 'compound', ['solid']

    monkeypatch.setattr(
        sa, '_xcaf_backend',
        lambda: (_Doc, _Loc, _App, _Tool, lambda matrix: matrix),
    )
    monkeypatch.setattr(sa, 'FeatureEvaluator', _FE)
    monkeypatch.setattr(sa, '_set_tdf_name', lambda *a, **k: None)
    monkeypatch.setattr(sa, '_bind_active_faces', lambda *a, **k: {})
    monkeypatch.setattr(sa, '_attach_named_face_labels', lambda *a, **k: {})
    monkeypatch.setattr(sa, '_attach_named_face_colors', lambda *a, **k: None)
    monkeypatch.setattr(sa, '_count_faces', lambda *_: 0)


def _stub_caf_write(monkeypatch, sa):
    class _Writer:
        def Transfer(self, _doc):
            return True

        def SetNameMode(self, _on):
            return None

        def SetColorMode(self, _on):
            return None

        def Write(self, path):
            Path(path).write_text('ISO-10303-21;', encoding='utf-8')
            return 1

    class _Static:
        @staticmethod
        def SetCVal(*_args):
            return None

    monkeypatch.setattr(sa, '_caf_write_backend', lambda: (1, _Static, _Writer))
    monkeypatch.setattr(sa, '_occ_available', lambda: True)
    monkeypatch.setattr(sa, '_enable_subshape_names', lambda: None)
    monkeypatch.setattr(sa, '_write_header', lambda *a, **k: None)
    monkeypatch.setattr(sa, '_step_writer_for_header', lambda writer: writer)


def _stub_hlr_writer(monkeypatch, drawing_asm, poses):
    class _Builder:
        def MakeCompound(self, _whole):
            return None

        def Add(self, _whole, _shape):
            return None

    class _Xform:
        shape = 'moved'

    class _FE:
        def __init__(self, part):
            pass

        def evaluate(self):
            return 'compound', []

    monkeypatch.setattr(drawing_asm, '_occ_available', lambda: True)
    monkeypatch.setattr(
        drawing_asm, '_project_assembly_backend',
        lambda: (_Builder, object, lambda *a, **k: _Xform(), _FE),
    )
    monkeypatch.setattr(
        drawing_asm, '_gp_trsf', lambda pose: poses.append(pose) or pose,
    )
    monkeypatch.setattr(drawing_asm, '_index_faces', lambda *a, **k: ([], {}))
    monkeypatch.setattr(drawing_asm, '_run_hlr', lambda *a, **k: ({}, None))
    monkeypatch.setattr(drawing_asm, '_extract_and_bind', lambda *a, **k: 'hlr')
    monkeypatch.setattr(drawing_asm, '_faces_only_compound', lambda whole: whole)


def _assert_cover_default_and_exploded(cover, default_mat, exploded_mat, *, mm=False):
    scale = 1000.0 if mm else 1.0
    solved_z = float(cover.transform[2, 3]) * scale
    once_z = solved_z + 0.020 * scale
    assert default_mat[2][3] == pytest.approx(solved_z)
    assert exploded_mat[2][3] == pytest.approx(once_z)
    assert exploded_mat[2][3] != pytest.approx(once_z + 0.020 * scale)
    assert not np.array_equal(np.asarray(exploded_mat), cover.transform)


class TestWriterCallSites:
    """Each writer records the matrix it places; revert/drop-flag go red."""

    def test_xcaf_document_with_assembly_places_matrix(self, monkeypatch):
        from kenforma.export import step_assembly as sa
        from kenforma.export.step import StepExportConfig

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        placed = []
        _stub_xcaf_writer(monkeypatch, sa, placed)

        sa._xcaf_document_with_assembly(asm, StepExportConfig())
        default = placed[1].copy()
        placed.clear()
        sa._xcaf_document_with_assembly(asm, StepExportConfig(exploded=True))
        _assert_cover_default_and_exploded(cover, default, placed[1])

    def test_export_assembly_step_places_matrix(self, monkeypatch, tmp_path):
        from kenforma.export import step_assembly as sa
        from kenforma.export.step import StepExportConfig

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        placed = []
        _stub_xcaf_writer(monkeypatch, sa, placed)
        _stub_caf_write(monkeypatch, sa)

        default_out = tmp_path / 'default.step'
        result = sa._export_assembly_step(asm, default_out, StepExportConfig())
        assert result.success, result.errors
        default = placed[1].copy()
        placed.clear()
        exploded_out = tmp_path / 'exploded.step'
        result = sa._export_assembly_step(
            asm, exploded_out, StepExportConfig(exploded=True),
        )
        assert result.success, result.errors
        _assert_cover_default_and_exploded(cover, default, placed[1])

    def test_project_assembly_places_matrix(self, monkeypatch):
        from kenforma.drawing.view import assembly as drawing_asm

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        poses = []
        _stub_hlr_writer(monkeypatch, drawing_asm, poses)

        drawing_asm.project_assembly(asm, (0.0, 1.0, 0.0))
        default = poses[-1]
        poses.clear()
        drawing_asm.project_assembly(asm, (0.0, 1.0, 0.0), exploded=True)
        _assert_cover_default_and_exploded(cover, default, poses[-1], mm=True)

    def test_hidden_line_data_places_matrix(self, monkeypatch):
        from kenforma.drawing.view.assembly import AssemblyView
        from kenforma.drawing.view import assembly as drawing_asm

        asm, _base, cover = _service_cover()
        asm.apply_explode('service')
        poses = []
        _stub_hlr_writer(monkeypatch, drawing_asm, poses)

        default_view = AssemblyView(
            assembly=asm, projection='front', pos=(0.0, 0.0),
        )
        default_view.hidden_line_data()
        default = poses[-1]
        exploded_view = AssemblyView(
            assembly=asm, projection='front', pos=(0.0, 0.0), exploded=True,
        )
        exploded_view.hidden_line_data()
        _assert_cover_default_and_exploded(cover, default, poses[-1], mm=True)

    def test_hidden_line_data_invalidates_after_apply_and_clear(
            self, monkeypatch):
        from kenforma.drawing.view.assembly import AssemblyView
        from kenforma.drawing.view import assembly as drawing_asm

        asm, _base, _cover = _service_cover()
        calls = []

        def fake_project(assembly, look_dir, *, exploded=False,
                         explode_view=None, edge_samples=None):
            token = object()
            calls.append((exploded, explode_view, token))
            return token

        monkeypatch.setattr(drawing_asm, 'project_assembly', fake_project)
        view = AssemblyView(
            assembly=asm, projection='front', pos=(0.0, 0.0), exploded=True,
        )
        first = view.hidden_line_data()
        assert calls[-1][0] is True
        assert view.hidden_line_data() is first
        assert len(calls) == 1
        asm.apply_explode('service')
        second = view.hidden_line_data()
        assert second is not first
        assert len(calls) == 2
        asm.clear_explode()
        third = view.hidden_line_data()
        assert third is not second
        assert len(calls) == 3

    def test_hidden_line_data_invalidates_after_active_step_and_solve(
            self, monkeypatch):
        from kenforma.drawing.view.assembly import AssemblyView
        from kenforma.drawing.view import assembly as drawing_asm

        asm, _base, _cover = _service_cover()
        asm.apply_explode('service')
        calls = []

        def fake_project(assembly, look_dir, *, exploded=False,
                         explode_view=None, edge_samples=None):
            token = object()
            calls.append((exploded, explode_view, token))
            return token

        monkeypatch.setattr(drawing_asm, 'project_assembly', fake_project)
        view = AssemblyView(
            assembly=asm, projection='front', pos=(0.0, 0.0), exploded=True,
        )
        first = view.hidden_line_data()
        assert calls[-1][0] is True
        assert view.hidden_line_data() is first
        assert len(calls) == 1

        asm.explode_view('service').step(
            instances=['cover'], direction='+X', distance=5.0 * mm,
        )
        second = view.hidden_line_data()
        assert second is not first
        assert len(calls) == 2
        assert view.hidden_line_data() is second

        asm.solve()
        third = view.hidden_line_data()
        assert third is not second
        assert len(calls) == 3

    def test_export_step_does_not_mutate_caller_config(
            self, monkeypatch, tmp_path):
        from kenforma.export.step import (
            StepExportConfig, StepExportResult, export_step,
        )

        asm, _base, _cover = _service_cover()
        seen = []

        def fake_export(assembly, path, config):
            seen.append((
                bool(getattr(config, 'exploded', False)),
                getattr(config, 'explode_view', None),
                config,
            ))
            return StepExportResult(success=True, path=path)

        monkeypatch.setattr(
            'kenforma.export.step_assembly._export_assembly_step', fake_export,
        )
        cfg = StepExportConfig()
        out = tmp_path / 'cover.step'
        result = export_step(
            asm, out, config=cfg, exploded=True, explode_view='service',
        )
        assert result.success
        assert cfg.exploded is False
        assert cfg.explode_view is None
        assert seen == [(True, 'service', seen[0][2])]
        assert seen[0][2] is not cfg

    def test_export_step_exploded_kwarg_reaches_writer(
            self, monkeypatch, tmp_path):
        from kenforma.export.step import StepExportResult, export_step

        asm, _base, _cover = _service_cover()
        seen = []

        def fake_export(assembly, path, config):
            seen.append((
                bool(getattr(config, 'exploded', False)),
                getattr(config, 'explode_view', None),
            ))
            return StepExportResult(success=True, path=path)

        monkeypatch.setattr(
            'kenforma.export.step_assembly._export_assembly_step', fake_export,
        )
        out = tmp_path / 'cover.step'
        default = export_step(asm, out)
        opted = export_step(asm, out, exploded=True)
        named = export_step(asm, out, explode_view='service')
        assert default.success and opted.success and named.success
        assert seen == [(False, None), (True, None), (False, 'service')]


@pytest.mark.occ
def test_export_step_exploded_readback_from_written_file(tmp_path):
    """Public opt-in: default STEP is collapsed; exploded=True is exploded."""
    import OCC.Core  # noqa: F401 — occ job must run this, not skip
    import kenforma.geometry.step_color_consume as consume
    from kenforma.export.step import export_step
    from kenforma.part import Material, Part

    def _box(name):
        part = Part(
            units=_units(),
            name=name,
            material=Material.aluminum(),
        )
        zero = 0.0 * mm
        side = 10.0 * mm

        @part.sketch(part.XY_plane, name='sk')
        def sk(sk):
            sk.polyline(
                [(zero, zero), (side, zero), (side, side), (zero, side)],
                name='outline',
            )
            return sk

        part.extrude(sk, depth=side, name='Box')
        return part

    def _translations_mm(path):
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFApp import XCAFApp_Application
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

        app = XCAFApp_Application.GetApplication()
        doc = TDocStd_Document('MDTV-XCAF')
        app.NewDocument('MDTV-XCAF', doc)
        reader = STEPCAFControl_Reader()
        status = reader.ReadFile(str(path))
        if status is False or int(status) != int(IFSelect_RetDone):
            raise AssertionError(f'STEP read refused {path}: {status}')
        if reader.Transfer(doc) is False:
            raise AssertionError(f'STEP transfer refused {path}')
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
        zs = []
        for root in consume._root_shape_labels(shape_tool):
            labels = consume._component_labels(shape_tool, root) or [root]
            for label in labels:
                loc = consume._label_location(shape_tool, label)
                if loc is None:
                    continue
                part = loc.Transformation().TranslationPart()
                zs.append((float(part.X()), float(part.Y()), float(part.Z())))
        return zs

    asm = _assembly()
    _attach(asm, 'base', part=_box('base'))
    cover = _attach(asm, 'cover', tz=0.012, part=_box('cover'))
    asm.explode_view('service').step(
        instances=['cover'], direction='+Z', distance=20.0 * mm,
    )
    asm.apply_explode('service')

    collapsed_path = tmp_path / 'collapsed.step'
    exploded_path = tmp_path / 'exploded.step'
    collapsed = export_step(asm, collapsed_path)
    exploded = export_step(asm, exploded_path, exploded=True)
    assert collapsed.success, collapsed.errors
    assert exploded.success, exploded.errors

    collapsed_z = {round(z, 6) for _x, _y, z in _translations_mm(collapsed_path)}
    exploded_z = {round(z, 6) for _x, _y, z in _translations_mm(exploded_path)}
    assert 12.0 in collapsed_z
    assert 32.0 not in collapsed_z
    assert 32.0 in exploded_z
    assert cover.transform[2, 3] == pytest.approx(0.012)
