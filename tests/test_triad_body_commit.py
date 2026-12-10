"""commit_body_move — source writes for part-body Move. Plain tier."""

from __future__ import annotations

import ast
import textwrap

import numpy as np
import pytest

from kenforma.ui.triad_commit import (
    BODY_MOVED,
    NO_PART_ASSIGN,
    ROLLBACK_REFUSAL,
    SKETCH_SITTING_REFUSAL,
    _apply_pending,
    _euler_deg,
    commit_body_move,
)
from kenforma.units import UnitSystem, degree, mm


def _apply(source: str, edits) -> str:
    text = source
    for start, end, expected, replacement in sorted(edits, key=lambda item: item[0], reverse=True):
        assert text[start:end] == expected
        text = text[:start] + replacement + text[end:]
    return text


_BLOCK = textwrap.dedent("""\
    from kenforma.units import UnitSystem, mm, degree
    from kenforma.part import Part

    units = UnitSystem('mm', 'degree')
    part = Part(name='block', units=units)

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name='outline')
        return sk

    Boss = part.extrude(profile, depth=5 * mm)
""")


def _exec_pose(source: str):
    namespace = {}
    exec(compile(source, "part.kenforma", "exec"), namespace)
    return namespace["part"]


def test_insert_above_trailing_export():
    source = _BLOCK + 'part.export_step("out.step")\n'
    result = commit_body_move(source, "part", translate_mm=(12.0, 0.0, 0.0))
    assert result.refusal is None
    written = _apply(source, result.edits)
    assert (
        "part.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)"
        in written
    )
    assert written.index("part.set_pose") < written.index("part.export_step")
    runnable = "\n".join(line for line in written.splitlines() if "export_step" not in line) + "\n"
    _close(result.preview, _exec_pose(runnable)._pose)


def test_insert_above_show_and_print():
    source = _BLOCK + "show(part)\nprint(part.volume)\n"
    result = commit_body_move(source, "part", translate_mm=(12.0, 0.0, 0.0))
    written = _apply(source, result.edits)
    assert written.index("part.set_pose") < written.index("show(part)")
    assert written.index("part.set_pose") < written.index("print(part.volume)")


def test_edit_existing_set_pose():
    source = _BLOCK + (
        "part.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)\n"
    )
    result = commit_body_move(source, "part", rotate_deg=15.0, rotate_axis="z")
    written = _apply(source, result.edits)
    assert written.count("part.set_pose") == 1
    assert "15.0 * degree" in written
    _close(result.preview, _exec_pose(written)._pose)


def test_several_set_pose_calls_collapse_to_one():
    source = _BLOCK + (
        "part.set_pose(1.0 * mm, 0.0 * mm, 0.0 * mm, "
        "0.0 * degree, 0.0 * degree, 0.0 * degree)\n"
        "# keep me\n"
        "part.set_pose(2.0 * mm, 0.0 * mm, 0.0 * mm, "
        "0.0 * degree, 0.0 * degree, 0.0 * degree)\n"
    )
    result = commit_body_move(source, "part", translate_mm=(10.0, 0.0, 0.0))
    written = _apply(source, result.edits)
    assert written.count("part.set_pose") == 1
    assert "# keep me" in written
    assert len(result.edits) >= 2


def test_mixed_session_is_one_call():
    source = _BLOCK
    result = commit_body_move(
        source, "part", translate_mm=(12.0, 0.0, 0.0), rotate_deg=15.0, rotate_axis="z"
    )
    written = _apply(source, result.edits)
    assert written.count("part.set_pose") == 1
    _close(result.preview, _exec_pose(written)._pose)


def test_expression_refusal():
    source = _BLOCK + (
        "GAP = 10 * mm\n"
        "part.set_pose(GAP, 0.0 * mm, 0.0 * mm, "
        "0.0 * degree, 0.0 * degree, 0.0 * degree)\n"
    )
    result = commit_body_move(source, "part", translate_mm=(1.0, 0.0, 0.0))
    assert result.edits == ()
    assert result.refusal == ("GAP on line 15 is an expression. Nothing was moved.")


def test_two_assign_refusal():
    source = (
        "from kenforma.units import UnitSystem, mm, degree\n"
        "from kenforma.part import Part\n"
        "units = UnitSystem('mm', 'degree')\n"
        "part = Part(name='a', units=units)\n"
        "part = Part(name='b', units=units)\n"
    )
    result = commit_body_move(source, "part", translate_mm=(1.0, 0.0, 0.0))
    assert result.edits == ()
    assert "line 4" in result.refusal and "line 5" in result.refusal


def test_nested_function_refusal():
    source = _BLOCK + (
        "def place():\n"
        "    part.set_pose(1.0 * mm, 0.0 * mm, 0.0 * mm, "
        "0.0 * degree, 0.0 * degree, 0.0 * degree)\n"
    )
    result = commit_body_move(source, "part", translate_mm=(1.0, 0.0, 0.0))
    assert result.edits == ()
    assert result.refusal == (
        "Placement of part is inside a function on line 15. Nothing was moved."
    )


def test_if_flip_set_pose_is_refused():
    source = _BLOCK + (
        "FLIP = True\n"
        "if FLIP:\n"
        "    part.set_pose(1.0 * mm, 0.0 * mm, 0.0 * mm, "
        "0.0 * degree, 0.0 * degree, 0.0 * degree)\n"
    )
    result = commit_body_move(source, "part", translate_mm=(1.0, 0.0, 0.0))
    assert result.edits == ()
    assert result.refusal == (
        "Placement of part is inside an if block on line 16. Nothing was moved."
    )


def test_units_already_in_the_file_stay():
    result = commit_body_move(_BLOCK, "part", translate_mm=(12.0, 0.0, 0.0))
    written = _apply(_BLOCK, result.edits)
    assert written.count("from kenforma.units import") == 1
    assert "mm" in written and "degree" in written


def test_file_that_imports_only_mm_gains_degree():
    source = textwrap.dedent("""\
        from kenforma.units import UnitSystem, mm
        from kenforma.part import Part

        units = UnitSystem('mm', 'degree')
        part = Part(name='block', units=units)

        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name='outline')
            return sk

        Boss = part.extrude(profile, depth=5 * mm)
    """)
    result = commit_body_move(source, "part", translate_mm=(12.0, 0.0, 0.0))
    written = _apply(source, result.edits)
    assert "degree" in written
    ast.parse(written)
    part = _exec_pose(written)
    _close(result.preview, part._pose)


def test_new_call_is_mm_and_degree():
    result = commit_body_move(_BLOCK, "part", translate_mm=(12.0, 0.0, 0.0))
    written = _apply(_BLOCK, result.edits)
    line = [ln for ln in written.splitlines() if "set_pose" in ln][0]
    assert "* mm" in line and "* degree" in line
    assert line.count("* mm") == 3
    assert line.count("* degree") == 3


def test_preview_matches_reexec_within_1e9():
    result = commit_body_move(_BLOCK, "part", translate_mm=(12.0, 0.0, 0.0))
    written = _apply(_BLOCK, result.edits)
    _close(result.preview, _exec_pose(written)._pose)


def test_composed_rotation_prior_rx_then_z():
    source = _BLOCK + (
        "part.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, 30.0 * degree, 0.0 * degree, 0.0 * degree)\n"
    )
    part = _exec_pose(source)
    result = commit_body_move(source, "part", rotate_deg=15.0, rotate_axis="z")
    written = _apply(source, result.edits)
    preview = result.preview
    composed = _apply_pending(part._pose, (0.0, 0.0, 0.0), 15.0, "z")
    _close(preview, _exec_pose(written)._pose)
    rx, ry, rz = _euler_deg(preview[:3, :3])
    crx, cry, crz = _euler_deg(composed[:3, :3])
    np.testing.assert_allclose((rx, ry, rz), (crx, cry, crz), atol=1e-3)
    assert abs(rz - 15.0) > 1e-6 or abs(rx - 30.0) > 1e-6


def test_euler_gimbal_ry_near_90():
    rotation = np.array(
        [
            [0.0, 0.0, 1.0],
            [0.0, 1.0, 0.0],
            [-1.0, 0.0, 0.0],
        ],
        dtype=float,
    )
    rx, ry, rz = _euler_deg(rotation)
    assert abs(abs(ry) - 90.0) < 1e-6
    assert rx == 0.0


def test_neg_zero_normalised():
    matrix = np.eye(4)
    matrix[0, 3] = -5.42e-20
    from kenforma.ui.triad_commit import _pose_arguments

    tx, ty, tz, rx, ry, rz = _pose_arguments(matrix)
    assert tx == "0.0"
    assert "-0.0" not in (tx, ty, tz, rx, ry, rz)


def test_identity_keeps_the_zero_call():
    source = _BLOCK + (
        "part.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)\n"
    )
    result = commit_body_move(source, "part", translate_mm=(-12.0, 0.0, 0.0))
    written = _apply(source, result.edits)
    assert (
        "part.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)"
        in written
    )
    assert written.count("part.set_pose") == 1


def test_keyword_or_three_arg_rewritten_to_six():
    source = _BLOCK + "part.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm)\n"
    result = commit_body_move(source, "part", translate_mm=(1.0, 0.0, 0.0))
    written = _apply(source, result.edits)
    line = [ln for ln in written.splitlines() if "set_pose" in ln][0]
    assert line.count(",") == 5

    keyed = _BLOCK + ("part.set_pose(tx=12.0 * mm, ty=0.0 * mm, tz=0.0 * mm)\n")
    result = commit_body_move(keyed, "part", translate_mm=(1.0, 0.0, 0.0))
    written = _apply(keyed, result.edits)
    line = [ln for ln in written.splitlines() if "set_pose" in ln][0]
    assert line.count(",") == 5
    assert "13.0 * mm" in line


def test_no_part_assign():
    source = "from kenforma.part import Part\n"
    result = commit_body_move(source, "part", translate_mm=(1.0, 0.0, 0.0))
    assert result.edits == ()
    assert result.refusal == NO_PART_ASSIGN
    assert result.refusal == ("No Part() assignment to place set_pose after. Nothing was moved.")


def test_decision_5_status_sentences():
    assert BODY_MOVED == "Moved."
    assert SKETCH_SITTING_REFUSAL == ("Exit Sketch first, then choose Move. Nothing was moved.")
    assert ROLLBACK_REFUSAL == (
        "Clear the rollback bar first, then choose Move. Nothing was moved."
    )


def test_mates_are_not_edited():
    source = _BLOCK + "asm.mate_distance(a, b, 1 * mm)\n"
    result = commit_body_move(source, "part", translate_mm=(12.0, 0.0, 0.0))
    written = _apply(source, result.edits)
    assert "asm.mate_distance(a, b, 1 * mm)" in written


def test_empty_session_name_writes_the_variable_not_part_name():
    source = textwrap.dedent("""\
        from kenforma.units import UnitSystem, mm, degree
        from kenforma.part import Part

        units = UnitSystem('mm', 'degree')
        block = Part(name='housing', units=units)

        @block.sketch(block.XY_plane)
        def profile(sk):
            sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                         (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name='outline')
            return sk

        Boss = block.extrude(profile, depth=5 * mm)
    """)
    result = commit_body_move(source, "", translate_mm=(12.0, 0.0, 0.0))
    assert result.refusal is None
    written = _apply(source, result.edits)
    assert (
        "block.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, "
        "0.0 * degree, 0.0 * degree, 0.0 * degree)"
    ) in written
    assert "housing.set_pose" not in written
    runnable = written
    namespace = {}
    exec(compile(runnable, "part.kenforma", "exec"), namespace)
    _close(result.preview, namespace["block"]._pose)


def _close(got, expected) -> None:
    assert np.allclose(got, expected, atol=1e-9, rtol=0.0)
