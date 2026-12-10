"""Plain-tier pins for #3367 (guided-loft fuse drop-check + per-copy cut)."""

from __future__ import annotations

import inspect
import statistics

import pytest

from kenforma.export.step import FeatureEvaluator
from kenforma.ui.gl import loft_fallback


def test_fuse_drop_check_confirms_mesh_out_with_common():
    """Cheap inclusion False must still ask Common.

    A guided loft mesh node can classify OUT of a valid fuse whose
    Common retains the full operand. Refusing on False before Common
    drops Copies / Bore. Fails on cb2e1a6c (``if included is False:``
    refuses). The x=6 bulge still refuses: Common retains ~6 of 8 mm³.
    #3381 clips the result to the operand AABB first; the 5 % floor
    is still ``max(tol, 0.05 * vol)``.
    """
    source = inspect.getsource(FeatureEvaluator._validate_boolean_volumes)
    helper = inspect.getsource(FeatureEvaluator._inclusion_retained_volume)
    cheap = inspect.getsource(FeatureEvaluator._operand_inside_result)
    raw = inspect.getsource(FeatureEvaluator._raw_common)
    assert 'if included is False:' not in source
    assert '_inclusion_retained_volume' in source
    assert '_fuse_growth_covers' in source
    assert '_raw_common' in helper
    assert '0.05 * vol' in source
    assert '_refuse_dropped_operand' in source
    assert '_bbox_box_solid' in helper
    assert 'clip_vol + drop_tol < vol' in helper
    assert 'self._copy_brep_solid(result)' in helper
    assert 'self._copy_brep_solid(operand)' in helper
    assert 'if clipped is None:\n                work = result' in helper
    assert 'SetNonDestructive' in raw
    assert (
        'if self._inclusion_common_heavy(result, operand):\n'
        '            return 0.0'
    ) not in helper
    # Heavy cheap-True needs COM IN result, COM OUT of
    # the pre-fuse base, vertices IN/ON, interior and
    # face-inset samples IN, and the AABB. COM-in alone
    # is not enough. The x=6 bulge is not heavy.
    assert '_inclusion_common_heavy' in cheap
    assert '_heavy_cheap_accept' in cheap
    assert 'base=base' in cheap
    assert "if state == 'in':\n                return True" not in cheap
    assert (
        'if accepted is not None:\n'
        '                return accepted\n'
        '            if base is not None:\n'
        '                return None'
    ) in cheap
    helper = inspect.getsource(FeatureEvaluator._heavy_cheap_accept)
    assert '_cached_com' in helper
    assert "base_state != 'out'" in helper
    assert '_bbox_inside' in helper
    assert '_result_vertex_keys' in helper
    assert 'unmatched' in helper
    assert 'if unmatched:' in helper
    assert 'base_clf' in helper
    assert '_cached_solid_classifier' in helper
    # COM-in plus a result-vertex hit is not enough; unmatched
    # vertices still classify (hub first, then the result).
    assert 'if still:' in helper
    assert '_interior_sample_points' in helper
    assert '_face_inset_sample_points' in helper
    volumes = inspect.getsource(FeatureEvaluator._validate_boolean_volumes)
    assert 'hub=live[largest_i]' in volumes
    evaluate_fn = getattr(
        FeatureEvaluator.evaluate, '_kenforma_brep_original', None
    ) or FeatureEvaluator.evaluate
    evaluate = inspect.getsource(evaluate_fn)
    assert 'self._fuse_tool_overlap = None' in evaluate
    covers = inspect.getsource(FeatureEvaluator._fuse_growth_covers)
    assert '_recorded_hub_copies_share_overlap' in covers
    assert '_hub_copies_share_seed_overlap' in covers


def test_fuse_growth_covers_unique_after_seed_overlap():
    """Pattern skip is hub-keyed; unkeyed arithmetic is not a proof.

    A one-tool rooted fuse records V − growth keyed to the hub.
    Copies skip inclusion only when that key matches, the hub is
    rotationally symmetric, and growth pays every unique
    (V − overlap). A stale or different hub, or no hub, does not
    skip. One dropped or 40 %-short copy still does not.
    """
    from kenforma.export._boolean_confirm import BooleanConfirm

    class _Ev(BooleanConfirm):
        def _hub_overlap_key(self, hub):
            return None if hub is None else hub

        def _hub_copies_share_seed_overlap(self, hub):
            return hub == 'hub-a'

    ev = _Ev()
    # Seed: V=100, growth=96 → overlap=4. Gross skip fails.
    # No hub: record is unkeyed and must not skip later.
    assert ev._fuse_growth_covers(96.0, [100.0], 1e-6) is False
    overlap, rec_vol, rec_key = ev._fuse_tool_overlap
    assert rec_vol == pytest.approx(100.0)
    assert overlap == pytest.approx(4.0)
    assert rec_key is None
    assert ev._fuse_growth_covers(1056.0, [100.0] * 11, 1e-6) is False
    # Re-record keyed to this hub.
    hub = 'hub-a'
    assert ev._fuse_growth_covers(96.0, [100.0], 1e-6, hub=hub) is False
    overlap, rec_vol, rec_key = ev._fuse_tool_overlap
    assert rec_key == hub
    # 11 kept copies, matching hub, rotationally symmetric.
    assert ev._fuse_growth_covers(1056.0, [100.0] * 11, 1e-6, hub=hub) is True
    # One dropped copy.
    assert ev._fuse_growth_covers(960.0, [100.0] * 11, 1e-6, hub=hub) is False
    # One copy lost 40 % of its unique volume.
    assert ev._fuse_growth_covers(1017.6, [100.0] * 11, 1e-6, hub=hub) is False
    # Different hub: recorded overlap is stale (QA2 A1 / KR-A B5).
    assert ev._fuse_growth_covers(1056.0, [100.0] * 11, 1e-6, hub='hub-b') is False
    # Matching hub that is not rotationally symmetric.
    assert ev._fuse_growth_covers(
        1056.0, [100.0] * 11, 1e-6, hub='hub-offset') is False


def test_fallback_cuts_each_placed_copy_not_the_seed_stamp():
    """#3367 GPU C1: world-space cut per placement, not seed-then-stamp."""
    assert hasattr(loft_fallback, '_cut_placed_copies')
    edited = inspect.getsource(loft_fallback._mesh_edited_loft)
    assert '_mesh_cut_copies' in edited or '_cut_placed_copies' in edited
    cut_src = inspect.getsource(loft_fallback._cut_placed_copies)
    assert '_cut_seed' not in cut_src
    assert '_cut(' in cut_src
    assert 'failures.append' in cut_src
    assert '_later_cut_tool_failures' in cut_src
    assert 'if missing:' in cut_src
    assert 'per-copy cut failed at placement' in inspect.getsource(
        loft_fallback._cut_failure_row)
    assert loft_fallback._cut_failure_row('Blade', 0) == (
        'Blade.instance_0', 'loft', 'per-copy cut failed at placement 0')
    assert loft_fallback._cut_tool_failure_reason(['Sink']) == (
        'later cut Sink failed')
    notice_src = inspect.getsource(loft_fallback.notice_after_fallback)
    assert 'cut_tool_failures' in notice_src
    assert 'later cut' in notice_src
    assert 'node=node' in inspect.getsource(loft_fallback._later_cut_tools)
    assert 'node=node' in inspect.getsource(
        loft_fallback._later_cut_tool_failures)
    assert 'params.get(\'hollow\')' in inspect.getsource(
        loft_fallback._is_cut_tool_node)
    class _HollowRevolve:
        kind = 'revolve'
        params = {'hollow': True}
    class _SolidRevolve:
        kind = 'revolve'
        params = {'hollow': False}
    assert loft_fallback._is_cut_tool_node(_HollowRevolve())
    assert not loft_fallback._is_cut_tool_node(_SolidRevolve())


def _load_loft_fallback_source(source: str, name: str):
    import importlib.util

    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(compile(source, name, 'exec'), module.__dict__)  # noqa: S102
    return module


def test_each_s5_s6_mutant_turns_a_pin_red():
    """Each revert below turns an S5/S6 == pin red.

    M1: placement 0 listed as the bare loft name (drawn and Not drawn).
    M2: notice ignores ``cut_tool_failures`` (silent uncut / unnamed cut).
    M3: reason drops the failed cut's name.
    """
    from pathlib import Path

    from kenforma.geometry.step_tessellate import ImportedMeshSet

    def s6_row(mod):
        assert mod._cut_failure_row('Blade', 0) == (
            'Blade.instance_0', 'loft', 'per-copy cut failed at placement 0')

    def s5_notice(mod):
        meshes = ImportedMeshSet()
        meshes.cut_tool_failures = [('Blade', 'Sink')]
        rewritten = mod.notice_after_fallback([
            ('Blade', 'loft', 'guides are present'),
            ('Copies', 'pattern_circular', 'seed Blade is not drawn'),
        ], meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Blade'] == 'later cut Sink failed'

    def s5_reason(mod):
        assert mod._cut_tool_failure_reason(['Sink']) == (
            'later cut Sink failed')

    def s5_no_undrawn_row(mod):
        meshes = ImportedMeshSet()
        meshes.cut_tool_failures = [('Blade', 'Sink')]
        rewritten = mod.notice_after_fallback([
            ('Copies', 'pattern_circular', 'seed Blade is not drawn'),
        ], meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Blade'] == 'later cut Sink failed'

    def active_filter(mod):
        from tests.test_gl_loft_fallback import (
            patterned_guided_blades_with_refused_sink,
        )
        part = patterned_guided_blades_with_refused_sink()
        part.suppress('Sink')
        assert [node.name for node in mod._iter_later_cut_nodes(
            part, 'Blade')] == []

    def hollow_cut(mod):
        class _HollowRevolve:
            kind = 'revolve'
            params = {'hollow': True}
        assert mod._is_cut_tool_node(_HollowRevolve())

    pins = {
        's6_row': s6_row,
        's5_notice': s5_notice,
        's5_reason': s5_reason,
        's5_no_undrawn_row': s5_no_undrawn_row,
        'active_filter': active_filter,
        'hollow_cut': hollow_cut,
    }
    mutants = (
        (
            'bare_name_for_placement_0',
            "inst = f'{loft_name}.instance_{index}'",
            'inst = loft_name if not index else '
            "f'{loft_name}.instance_{index}'",
            's6_row',
        ),
        (
            'ignore_cut_tool_failures',
            "tool_failures = list(getattr(meshes, 'cut_tool_failures', ()) or ())",
            'tool_failures = []',
            's5_notice',
        ),
        (
            'reason_omits_cut_name',
            'return f\'later cut {", ".join(cut_names)} failed\'',
            "return 'later cut failed'",
            's5_reason',
        ),
        (
            'drop_active_filter',
            'if id(node) not in active:\n            continue',
            'if False:\n            continue',
            'active_filter',
        ),
        (
            'drop_missing_undrawn_append',
            "out.append((loft_name, 'loft', _cut_tool_failure_reason(cut_names)))",
            'pass',
            's5_no_undrawn_row',
        ),
        (
            'kind_list_misses_hollow',
            "return kind in ('revolve', 'sweep', 'loft') and bool(params.get('hollow'))",
            "return kind in ('cut_extrude', 'cut_revolve', 'cut_sweep')",
            'hollow_cut',
        ),
    )
    live = Path(loft_fallback.__file__).read_text(encoding='utf-8')
    for name, old, new, pin in mutants:
        assert live.count(old) == 1, name
        mutant = _load_loft_fallback_source(
            live.replace(old, new, 1), f'loft_fallback_mutant_{name}')
        try:
            pins[pin](mutant)
        except Exception:
            continue
        raise AssertionError(f'mutant survived: {name}')
    for pin in pins.values():
        pin(loft_fallback)


def test_each_inclusion_clip_mutant_turns_a_pin_red():
    """#3381: each revert below turns an inclusion-clip pin red."""
    from pathlib import Path

    from kenforma.export import _boolean_confirm as confirm_mod

    live = inspect.getsource(FeatureEvaluator._inclusion_retained_volume)
    volumes = inspect.getsource(FeatureEvaluator._validate_boolean_volumes)
    cheap = inspect.getsource(FeatureEvaluator._operand_inside_result)
    module_src = Path(confirm_mod.__file__).read_text(encoding='utf-8')

    def clip_helper(src):
        assert 'self._raw_common(result, box)' in src
        assert 'self._raw_common(work, operand)' in src
        assert '_bbox_box_solid' in src
        assert 'clip_vol + drop_tol < vol' in src
        assert 'not self._bbox_inside(result_box, operand_box)' in src
        assert 'if clipped is None:\n                work = result' in src
        assert 'if clipped is None:\n                return None' not in src
        assert (
            'if self._inclusion_common_heavy(result, operand):\n'
            '            return 0.0'
        ) not in src

    def volumes_pin(src):
        assert 'if included is False:' not in src
        assert '_inclusion_retained_volume' in src
        assert '_fuse_growth_covers' in src
        assert 'hub=live[largest_i]' in src
        assert '0.05 * vol' in src

    def pad_pin(src):
        assert '_FUSE_CLIP_PAD_MM = 0.05' in src

    def no_drop_cap(src):
        assert (
            'if self._inclusion_common_heavy(result, operand):\n'
            '            return 0.0'
        ) not in src

    def copy_pin(src):
        assert src.count('self._copy_brep_solid(result)') == 1
        assert src.count('self._copy_brep_solid(operand)') == 1

    def heavy_mesh_out_pin(src):
        assert '_inclusion_common_heavy' in src
        assert '_heavy_cheap_accept' in src
        assert 'base=base' in src
        assert "if state == 'in':\n                return True" not in src

    mutants = (
        (
            'unclipped_common',
            live,
            'clipped = self._raw_common(result, box)',
            'common = self._raw_common(result, operand)',
            clip_helper,
        ),
        (
            'no_clip_early_out',
            live,
            'if clip_vol + drop_tol < vol:\n                    return clip_vol',
            'if False:\n                    return clip_vol',
            clip_helper,
        ),
        (
            'always_clip_even_when_box_contains_result',
            live,
            'and not self._bbox_inside(result_box, operand_box)',
            'and True',
            clip_helper,
        ),
        (
            'restore_false_refuse',
            volumes,
            'if included is True:\n                    continue',
            'if included is False:\n                    self._refuse_dropped_operand(vol, v_result)\n'
            '                if included is True:\n                    continue',
            volumes_pin,
        ),
        (
            'loosen_five_percent',
            volumes,
            'drop_tol = max(tol, 0.05 * vol)',
            'drop_tol = max(tol, 0.50 * vol)',
            volumes_pin,
        ),
        (
            'widen_clip_pad',
            module_src,
            '_FUSE_CLIP_PAD_MM = 0.05',
            '_FUSE_CLIP_PAD_MM = 1.0',
            pad_pin,
        ),
        (
            'restore_drop_cap',
            live,
            '        box = self._bbox_box_solid(operand)',
            '        if self._inclusion_common_heavy(result, operand):\n'
            '            return 0.0\n'
            '        box = self._bbox_box_solid(operand)',
            no_drop_cap,
        ),
        (
            'refuse_failed_clip',
            live,
            'if clipped is None:\n                work = result',
            'if clipped is None:\n                return None',
            clip_helper,
        ),
        (
            'skip_copy_before_common',
            live,
            '        result = self._copy_brep_solid(result)\n'
            '        operand = self._copy_brep_solid(operand)\n',
            '        result = result\n'
            '        operand = operand\n',
            copy_pin,
        ),
        (
            'heavy_mesh_out_still_false',
            cheap,
            '        if self._inclusion_common_heavy(result, operand):\n'
            '            accepted = self._heavy_cheap_accept(\n',
            '        if False:\n'
            '            accepted = self._heavy_cheap_accept(\n',
            heavy_mesh_out_pin,
        ),
    )
    for name, src, old, new, pin in mutants:
        assert src.count(old) == 1, name
        try:
            pin(src.replace(old, new, 1))
        except Exception:
            continue
        raise AssertionError(f'mutant survived: {name}')


def test_inclusion_clip_ratio_is_median_of_per_run_ratios(monkeypatch):
    """The gate is median(head_i/base_i), not min/min or mean."""
    from tests.inclusion_clip_timing import time_inclusion_clip

    ticks = iter((
        10.0, 11.0,
        20.0, 24.0,
        30.0, 34.0,
        40.0, 42.0,
        50.0, 52.0,
        60.0, 65.0,
        70.0, 74.0,
        80.0, 83.0,
        90.0, 93.0,
        100.0, 103.75,
    ))
    monkeypatch.setattr('tests.inclusion_clip_timing._now', lambda: next(ticks))
    n = {'h': 0, 'b': 0}

    def head():
        n['h'] += 1

    def base():
        n['b'] += 1

    timing = time_inclusion_clip(head, base)
    assert n == {'h': 6, 'b': 6}
    assert timing.ratios == pytest.approx((0.25, 0.50, 0.40, 0.75, 0.80))
    assert timing.ratio == pytest.approx(0.50)
    assert timing.head_times == pytest.approx((1.0, 2.0, 2.0, 3.0, 3.0))
    assert timing.base_times == pytest.approx((4.0, 4.0, 5.0, 4.0, 3.75))
    min_over_min = timing.head_min / timing.base_min
    mean_ratio = statistics.mean(timing.ratios)
    assert timing.ratio != pytest.approx(min_over_min)
    assert timing.ratio != pytest.approx(mean_ratio)
    assert timing.ratio != pytest.approx(timing.ratios[0])
    assert timing.ratio != pytest.approx(timing.ratios[-1])


def test_inclusion_face_product_marks_rows_over_hub():
    """Hub+4 is 19×3; the 12-copy Rows fuse is 144×3 (> 200).

    200 is a mark, not a refuse. Restoring ``return 0.0`` on
    heavy is the drop-cap mutant.
    """
    from kenforma.export._boolean_confirm import (
        _FUSE_INCLUSION_COMMON_FACE_CAP,
    )

    assert _FUSE_INCLUSION_COMMON_FACE_CAP == 200
    assert 19 * 3 <= _FUSE_INCLUSION_COMMON_FACE_CAP
    assert 12 * 3 <= _FUSE_INCLUSION_COMMON_FACE_CAP
    assert 144 * 3 > _FUSE_INCLUSION_COMMON_FACE_CAP


def test_time_inclusion_clip_refuses_fewer_than_five_repeats():
    from tests.inclusion_clip_timing import time_inclusion_clip

    with pytest.raises(ValueError, match='repeats must be >= 5'):
        time_inclusion_clip(lambda: None, lambda: None, repeats=3)


def test_bbox_corners_mm_uses_addoptimal_without_triangulation():
    """Clip box is BRepBndLib AddOptimal on the geometry, not a mesh."""
    source = inspect.getsource(FeatureEvaluator._bbox_corners_mm)
    assert 'AddOptimal(shape, box, False, False)' in source
    assert 'optimal=False' in source
