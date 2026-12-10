"""Tests for Sprint 11 Track 2: Live-Linked Convert Entities & Nested Sketch Blocks.

Covers:
- Associative Convert Entities 3D -> target plane projection & upstream refresh
- Nested 3-level sketch block transform composition (translate + rotate + scale)
- Circular reference refusal (self, 2-node, 3-node cycles)
- In-place ``edit_definition()`` propagating to all placed instances
- Recursive ``explode_recursive()`` flattening into world-space primitives & Sketch
- Strict Pint ``TypeError`` refusals
- Fresh-subprocess zero-OCC import probe
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.sketch import Sketch, SketchPlane
from kenforma.sketch.convert_and_nested_blocks import (
    BlockCircle2D,
    BlockLibrary,
    BlockSegment2D,
    ChildBlockPlacement,
    ConvertEntitiesManager,
    project_point_to_plane,
    project_segment_to_plane,
)
from kenforma.units import UnitSystem, mm


def _make_part() -> Part:
    return Part(
        name='sketch_host',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


class TestConvertEntitiesLiveLinked:
    """Associative Convert Entities tests."""

    def test_project_and_live_refresh_on_upstream_change(self):
        part = _make_part()
        target_plane = part.offset_plane(part.XY_plane, 5.0 * mm)
        mgr = ConvertEntitiesManager(target_plane)

        state = {'width': 40.0}

        def upstream_edge():
            return (
                (0.0 * mm, 10.0 * mm, 25.0 * mm),
                (state['width'] * mm, 10.0 * mm, 25.0 * mm),
            )

        target_sk = Sketch(name='target_sk', plane=SketchPlane.XY)

        ref = mgr.convert_face_edge(
            'Plate.top.edge_0',
            upstream_edge,
            target_sketch=target_sk,
            ref_id='top_edge',
        )
        assert ref.version == 1
        assert math.isclose(ref.projected_start[0].to('mm').magnitude, 0.0, abs_tol=1e-6)
        assert math.isclose(ref.projected_start[1].to('mm').magnitude, 10.0, abs_tol=1e-6)
        assert math.isclose(ref.projected_end[0].to('mm').magnitude, 40.0, abs_tol=1e-6)
        assert math.isclose(ref.projected_end[1].to('mm').magnitude, 10.0, abs_tol=1e-6)

        # Mutate upstream dimension and refresh associatively
        state['width'] = 65.0
        updated = mgr.refresh()
        assert len(updated) == 1
        assert ref.version == 2
        assert math.isclose(ref.projected_end[0].to('mm').magnitude, 65.0, abs_tol=1e-6)
        # Bound SketchPoint also updated in SI metres
        assert math.isclose(ref.sketch_points[1].x, 0.065, abs_tol=1e-9)

    def test_convert_entities_pint_and_degenerate_refusals(self):
        part = _make_part()
        with pytest.raises(TypeError):
            project_point_to_plane((10.0, 0.0 * mm, 0.0 * mm), part.XY_plane)
        # Vertical segment perpendicular to XY plane projects to a single point -> ValueError
        with pytest.raises(ValueError, match='degenerate'):
            project_segment_to_plane(
                (5.0 * mm, 5.0 * mm, 0.0 * mm),
                (5.0 * mm, 5.0 * mm, 20.0 * mm),
                part.XY_plane,
            )


class TestNestedEditableSketchBlocks:
    """Nested, editable, and recursively explodable sketch block tests."""

    def test_three_level_nested_transform_composition(self):
        lib = BlockLibrary()

        # Level 3 (leaf): horizontal 10 mm segment from (0,0) to (10,0) + circle r=2 mm at (5,0)
        lib.define_block(
            'pin',
            segments=[BlockSegment2D((0 * mm, 0 * mm), (10 * mm, 0 * mm))],
            circles=[BlockCircle2D((5 * mm, 0 * mm), 2 * mm)],
        )
        # Level 2 (mid): places 'pin' rotated +90 deg at (10, 0)
        lib.define_block(
            'sub_asm',
            children=[
                ChildBlockPlacement('pin', tx=10 * mm, ty=0 * mm, rotation_deg=90.0, scale=1.0)
            ],
        )
        # Level 1 (root): places 'sub_asm' translated (5, 5) with scale=2.0
        lib.define_block(
            'root_asm',
            children=[
                ChildBlockPlacement('sub_asm', tx=5 * mm, ty=5 * mm, rotation_deg=0.0, scale=2.0)
            ],
        )

        inst = lib.place_instance('root_asm', tx=1 * mm, ty=2 * mm)
        # Expected pin endpoints:
        # pin local (0,0) -> sub_asm (10,0) -> root_asm (5+20, 5+0)=(25,5) -> world (26,7)
        # pin local (10,0) -> sub_asm (10,10) -> root_asm (25,25) -> world (26,27)
        assert len(inst.world_segments) == 1
        seg = inst.world_segments[0]
        assert math.isclose(seg.start[0].to('mm').magnitude, 26.0, abs_tol=1e-6)
        assert math.isclose(seg.start[1].to('mm').magnitude, 7.0, abs_tol=1e-6)
        assert math.isclose(seg.end[0].to('mm').magnitude, 26.0, abs_tol=1e-6)
        assert math.isclose(seg.end[1].to('mm').magnitude, 27.0, abs_tol=1e-6)

        # Circle center (5,0) -> sub_asm (10,5) -> root (25,15) -> world (26,17), radius 2*2=4 mm
        assert len(inst.world_circles) == 1
        circ = inst.world_circles[0]
        assert math.isclose(circ.center[0].to('mm').magnitude, 26.0, abs_tol=1e-6)
        assert math.isclose(circ.center[1].to('mm').magnitude, 17.0, abs_tol=1e-6)
        assert math.isclose(circ.radius.to('mm').magnitude, 4.0, abs_tol=1e-6)

    def test_in_place_edit_propagates_and_recursive_explode_flattens(self):
        lib = BlockLibrary()
        lib.define_block(
            'bolt',
            circles=[BlockCircle2D((0 * mm, 0 * mm), 3 * mm)],
        )
        lib.define_block(
            'flange_pattern',
            children=[
                ChildBlockPlacement('bolt', tx=10 * mm, ty=0 * mm),
                ChildBlockPlacement('bolt', tx=-10 * mm, ty=0 * mm),
            ],
        )
        inst = lib.place_instance('flange_pattern', tx=0 * mm, ty=0 * mm, instance_id='fp_1')
        assert all(
            math.isclose(c.radius.to('mm').magnitude, 3.0, abs_tol=1e-6)
            for c in inst.world_circles
        )

        # In-place edit of leaf 'bolt' radius 3 -> 5 mm propagates to placed 'flange_pattern'
        lib.edit_definition('bolt', circles=[BlockCircle2D((0 * mm, 0 * mm), 5 * mm)])
        assert all(
            math.isclose(c.radius.to('mm').magnitude, 5.0, abs_tol=1e-6)
            for c in inst.world_circles
        )

        # Recursive explode into a live Sketch
        sk_exploded = Sketch(name='sk_exploded', plane=SketchPlane.XY)

        exploded = lib.explode_recursive('fp_1', target_sketch=sk_exploded)
        assert 'fp_1' not in lib.instances
        assert len(exploded['circles']) == 2
        assert len(sk_exploded.entities) >= 2

    def test_cycle_refusals_and_pint_validation(self):
        lib = BlockLibrary()
        # Self-cycle refused
        with pytest.raises(ValueError, match='circular'):
            lib.define_block(
                'self_ref',
                children=[ChildBlockPlacement('self_ref', tx=0 * mm, ty=0 * mm)],
            )

        # 2-node and 3-node cycles refused on edit_definition
        lib.define_block('A', circles=[BlockCircle2D((0 * mm, 0 * mm), 1 * mm)])
        lib.define_block('B', children=[ChildBlockPlacement('A', tx=0 * mm, ty=0 * mm)])
        lib.define_block('C', children=[ChildBlockPlacement('B', tx=0 * mm, ty=0 * mm)])
        with pytest.raises(ValueError, match='circular'):
            lib.edit_definition(
                'A', children=[ChildBlockPlacement('B', tx=0 * mm, ty=0 * mm)]
            )
        with pytest.raises(ValueError, match='circular'):
            lib.edit_definition(
                'A', children=[ChildBlockPlacement('C', tx=0 * mm, ty=0 * mm)]
            )

        # Pint TypeError refusals on bare floats
        with pytest.raises(TypeError):
            BlockSegment2D((0.0, 0 * mm), (10 * mm, 0 * mm))
        with pytest.raises(TypeError):
            BlockCircle2D((0 * mm, 0 * mm), 5.0)
        with pytest.raises(TypeError):
            ChildBlockPlacement('A', tx=10.0, ty=0 * mm)


def test_fresh_subprocess_zero_occ_import_probe():
    code = (
        'import sys\n'
        'import kenforma.sketch.convert_and_nested_blocks\n'
        'occ_loaded = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.")]\n'
        'assert not occ_loaded, f"Unexpected OCC imports: {occ_loaded}"\n'
        'print("ZERO_OCC_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_OK' in proc.stdout
