"""#3695: a refused unnamed Part.flex does not spend the Flex auto-name,
and a bend on a body this part does not hold refuses with NO_BODY.
"""
from __future__ import annotations

import pytest

from kenforma.export.step import FeatureBuildError
from kenforma.part import Material, Part
from kenforma.part.flex import (
    ANGLE_WRAP, NO_BODY, SELF_FOLD, TRIM_COUNT, ZERO_ANGLE,
)
from kenforma.units import UnitSystem, degree, mm


def _box(body='Boss'):
    part = Part(name='block', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=40 * mm, name=body)
    return part


def _trim(part):
    return (part.offset_plane(part.XY_plane, 10 * mm),
            part.offset_plane(part.XY_plane, 30 * mm))


def _refusals(part):
    """(kwargs, exception type, message template) for unnamed refusals."""
    return [
        (dict(trim_planes=_trim(part), angle=180 * degree),
         FeatureBuildError, SELF_FOLD),
        (dict(trim_planes=_trim(part), angle=0 * degree), ValueError, ZERO_ANGLE),
        (dict(trim_planes=_trim(part), angle=400 * degree), ValueError, ANGLE_WRAP),
    ]


@pytest.mark.parametrize('which', [0, 1, 2])
def test_a_refused_unnamed_bend_leaves_flex1_free(which):
    part = _box()
    kwargs, exc_type, template = _refusals(part)[which]
    before = list(part.features)
    with pytest.raises(exc_type) as exc:
        part.flex('Boss', 'bend', **kwargs)
    assert str(exc.value) == template.format(name='Flex1')
    assert list(part.features) == before
    node = part.flex('Boss', 'bend', trim_planes=_trim(part), angle=30 * degree)
    assert node.name == 'Flex1'


def test_repeated_refusals_name_the_same_flex1():
    part = _box()
    seen = []
    for kwargs, exc_type, _template in _refusals(part) * 2:
        with pytest.raises(exc_type) as exc:
            part.flex('Boss', 'bend', **kwargs)
        seen.append(str(exc.value).split("'")[1])
    assert seen == ['Flex1'] * 6


def test_a_bad_trim_count_does_not_spend_the_name():
    part = _box()
    with pytest.raises(TypeError) as exc:
        part.flex('Boss', 'bend', trim_planes=_trim(part)[:1],
                  angle=30 * degree)
    assert str(exc.value).startswith(TRIM_COUNT.split('{')[0])
    node = part.flex('Boss', 'bend', trim_planes=_trim(part), angle=30 * degree)
    assert node.name == 'Flex1'


def test_after_flex1_a_refusal_names_flex2_and_the_next_bend_is_flex2():
    part = _box()
    assert part.flex('Boss', 'bend', trim_planes=_trim(part),
                     angle=30 * degree).name == 'Flex1'
    with pytest.raises(FeatureBuildError) as exc:
        part.flex('Boss', 'bend', trim_planes=_trim(part), angle=180 * degree)
    assert str(exc.value) == SELF_FOLD.format(name='Flex2')
    assert part.flex('Boss', 'bend', trim_planes=_trim(part),
                     angle=20 * degree).name == 'Flex2'


def test_a_named_refusal_does_not_move_the_counter():
    part = _box()
    with pytest.raises(FeatureBuildError):
        part.flex('Boss', 'bend', trim_planes=_trim(part),
                  angle=180 * degree, name='Fold')
    assert part.flex('Boss', 'bend', trim_planes=_trim(part),
                     angle=30 * degree).name == 'Flex1'


def test_a_body_from_another_part_refuses_with_no_body():
    part = _box()
    foreign = _box(body='Other').get_feature('Other')
    before = list(part.features)
    with pytest.raises(FeatureBuildError) as exc:
        part.flex(foreign, 'bend', trim_planes=_trim(part),
                  angle=30 * degree, name='Bend')
    assert str(exc.value) == NO_BODY.format(name='Bend')
    assert list(part.features) == before
    assert part.flex('Boss', 'bend', trim_planes=_trim(part),
                     angle=30 * degree).name == 'Flex1'


def test_a_registered_unnamed_bend_moves_the_counter():
    # The counter moves when the node registers: delete Flex1 and the
    # next unnamed bend is Flex2, as for every other auto-named kind.
    part = _box()
    first = part.flex('Boss', 'bend', trim_planes=_trim(part), angle=30 * degree)
    assert first.name == 'Flex1'
    assert part._counters.get('Flex') == 1
    part.delete_feature('Flex1')
    assert part.flex('Boss', 'bend', trim_planes=_trim(part),
                     angle=30 * degree).name == 'Flex2'
