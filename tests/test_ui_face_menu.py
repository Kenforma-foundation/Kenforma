"""
Part-face nest and history-list order — cloud tier, no Qt.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.ui.context_menu import (
    FACE_IN_PART, MenuState, Target, entries_for,
)
from kenforma.ui.face_menu import PART_FACE_TOP_LEVEL, top_level_labels
from kenforma.ui.feature_tree_menu import (
    MOVE_DEPENDENCY, MOVE_FIRST, MOVE_LAST, move_disabled_reason,
    order_tree_actions,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_on_plane import SketchOnPlane
from kenforma.ui.sketch_reenter import placed_for_sketch_feature


def test_part_face_top_level_is_six_named_rows():
    entries = entries_for(
        Target(FACE_IN_PART, None, 'Plate.top'),
        MenuState(has_part=True))
    assert top_level_labels(entries) == list(PART_FACE_TOP_LEVEL)
    assert len(entries) == 6


def test_unsketchable_face_keeps_the_same_six_rows():
    entries = entries_for(
        Target(FACE_IN_PART, None, 'Shaft.side'),
        MenuState(has_part=True, face_is_sketchable=False,
                  face_is_sectionable=False))
    assert top_level_labels(entries) == list(PART_FACE_TOP_LEVEL)


def test_tree_actions_put_edit_hide_suppress_before_rename():
    rows = order_tree_actions([
        ('rename', 'Rename "Boss1"…'),
        ('suppress', 'Suppress "Boss1"'),
        ('edit', 'Edit extrude "Boss1"…'),
        ('hide', 'Hide'),
        ('move_up', 'Move up'),
    ])
    assert [row[0] for row in rows] == [
        'edit', 'hide', 'suppress', 'rename', 'move_up',
    ]


def test_move_disabled_reasons_name_first_last_and_dependency():
    assert move_disabled_reason(index=0, count=3, delta=-1) == MOVE_FIRST
    assert move_disabled_reason(index=2, count=3, delta=1) == MOVE_LAST
    assert move_disabled_reason(index=1, count=3, delta=-1) == MOVE_DEPENDENCY


def test_edit_sketch_sits_on_the_existing_xy_plane():
    feature = SimpleNamespace(
        kind='sketch',
        name='profile',
        params={
            'plane': 'XY_plane',
            'plane_obj': SimpleNamespace(
                source_face=None, name='XY_plane', offset=0.0,
                plane=SimpleNamespace(value='XY')),
        },
    )
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, SketchOnPlane)
    assert placed.identifier == 'XY'


def test_edit_sketch_refuses_when_there_is_no_feature():
    placed = placed_for_sketch_feature(None, None)
    assert isinstance(placed, Refusal)
    assert str(placed) == (
        'No sketch to edit. Select a sketch in the feature tree first.')


def test_edit_sketch_refuses_a_solid_row():
    feature = SimpleNamespace(kind='extrude', name='Boss1', params={})
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, Refusal)
    assert str(placed) == (
        'Boss1 is not a sketch. Edit Sketch sits on a sketch row.')


def test_edit_sketch_asks_place_on_identifier_for_a_named_face():
    feature = SimpleNamespace(
        kind='sketch',
        name='on_face',
        params={
            'plane': 'Pad.top',
            'plane_obj': SimpleNamespace(source_face='Pad.top'),
        },
    )
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, Refusal)
    assert 'Pad.top' in str(placed)


def test_edit_sketch_refuses_a_sketch_with_no_plane():
    feature = SimpleNamespace(
        kind='sketch',
        name='orphan',
        params={'plane': '', 'plane_obj': None},
    )
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, Refusal)
    assert str(placed) == (
        'orphan has no plane this can sit on. '
        'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
        'named planar face.')


def test_edit_sketch_sits_on_an_offset_standard_plane():
    feature = SimpleNamespace(
        kind='wrapped_section',
        name='raised',
        params={
            'plane': 'XZ_plane',
            'plane_offset': 0.00635,
            'plane_obj': SimpleNamespace(
                source_face=None, name='XZ_plane', offset=0.00635,
                plane=SimpleNamespace(value='XZ')),
        },
    )
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, SketchOnPlane)
    assert placed.identifier == 'XZ'
    assert placed.kind == 'plane'
    assert placed.frame.origin[1] == pytest.approx(0.00635)


def test_edit_sketch_sits_on_a_datum_plane_frame():
    from kenforma.geometry.sketch_frame import SketchPlaneFrame

    frame = SketchPlaneFrame(
        (0.0, 0.0, 0.0),
        (0.8660254037844387, 0.5, 0.0),
        (0.0, 0.0, 1.0),
        (0.5, -0.8660254037844387, 0.0),
    )
    feature = SimpleNamespace(
        kind='sketch',
        name='on_datum',
        params={
            'plane': 'Tilt',
            'plane_obj': SimpleNamespace(
                source_face=None, name='Tilt', offset=0.0,
                plane=SimpleNamespace(value='XY'),
                frame=frame),
        },
    )
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, SketchOnPlane)
    assert placed.identifier == 'Tilt'
    assert placed.frame.origin == frame.origin
    assert placed.frame.normal == pytest.approx(frame.normal, abs=1e-6)


def test_edit_sketch_refuses_a_malformed_frame():
    from kenforma.ui.sketch_reenter import HOST_HANDLE, HOST_HANDLE_FIX

    feature = SimpleNamespace(
        kind='sketch',
        name='on_datum',
        params={
            'plane': 'Tilt',
            'plane_obj': SimpleNamespace(
                source_face=None, name='Tilt', offset=0.0,
                plane=SimpleNamespace(value='XY'),
                frame=object()),
        },
    )
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, Refusal)
    assert placed.message == HOST_HANDLE.format(name='on_datum')
    assert placed.fix == HOST_HANDLE_FIX
    assert str(placed) == (
        'on_datum sits on a datum or host handle this cannot re-enter. '
        'Sit a new sketch on XY, XZ, YZ, an offset of those, or a '
        'named planar face.')


def test_edit_sketch_refuses_a_host_handle_plane():
    from kenforma.geometry.sketch_frame import SketchPlaneFrame
    from kenforma.ui.sketch_reenter import HOST_HANDLE, HOST_HANDLE_FIX

    frame = SketchPlaneFrame(
        (0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    feature = SimpleNamespace(
        kind='sketch',
        name='child_sk',
        params={
            'plane': 'XY_plane',
            'plane_obj': SimpleNamespace(
                source_face=None, name='XY_plane', offset=0.0,
                plane=SimpleNamespace(value='XY'),
                frame=frame, source_kind='host'),
        },
    )
    placed = placed_for_sketch_feature(object(), feature)
    assert isinstance(placed, Refusal)
    assert placed.message == HOST_HANDLE.format(name='child_sk')
    assert placed.fix == HOST_HANDLE_FIX
    assert str(placed) == (
        'child_sk sits on a datum or host handle this cannot re-enter. '
        'Sit a new sketch on XY, XZ, YZ, an offset of those, or a '
        'named planar face.')
