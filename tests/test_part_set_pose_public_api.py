"""Public API import check for Part.set_pose."""

from __future__ import annotations

import inspect


def test_part_set_pose_is_importable_with_documented_signature():
    from kenforma.part import Part

    assert hasattr(Part, "set_pose")
    signature = inspect.signature(Part.set_pose)
    names = list(signature.parameters)
    assert names[:4] == ["self", "tx", "ty", "tz"]
    assert names[4:7] == ["rx", "ry", "rz"]
    assert signature.parameters["rx"].default is None
    assert signature.parameters["ry"].default is None
    assert signature.parameters["rz"].default is None
    returned = str(signature.return_annotation).strip("'\"")
    assert returned == "Part"
