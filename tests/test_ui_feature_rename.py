"""Rename rewrites wizard-hole companion names.

``Part.hole`` registers ``{name}_counterbore`` / ``{name}_countersink``
siblings. ``apply_rename`` must rewrite those literals — including
``get_feature('BoltHole_counterbore')`` — or a re-run fails with
``'NoneType' object has no attribute 'name'``. The suffix list is
the kernel's; this file does not invent a second copy.
"""

from __future__ import annotations

from kenforma.part._hole import (
    COUNTERBORE_SUFFIX,
    COUNTERSINK_SUFFIX,
    derived_feature_name,
)
from kenforma.part.feature_names import (
    DERIVED_FEATURE_SUFFIXES,
    derived_companion_names,
)
from kenforma.runner import KenformaRunner
from kenforma.ui.feature_name import rename_taken_names
from kenforma.ui.feature_rename import (
    DERIVED_FEATURE_SUFFIXES as RENAME_SUFFIXES,
    apply_rename,
)
from kenforma.ui.picking import Refusal

_NEW = 'ZedProbe'
_DYNAMIC_MESSAGE = (
    "Kenforma found the call that makes BoltHole but can't rewrite "
    "a sibling name built by an f-string or + (_counterbore)."
)
_DYNAMIC_FIX = (
    "Write the sibling name as a plain string "
    "('BoltHole_counterbore'), then rename again."
)


_PLATE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm
thick = 8.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=thick, name='Pad')
top = part.offset_plane(part.XY_plane, offset=thick)
"""


def _hole_block(kind: str, *, fetch: str, extra: str = '') -> str:
    return _PLATE + f"""\
part.hole(
    plane=top,
    center=(20.0 * mm, 20.0 * mm),
    kind={kind!r},
    size='M8',
    through=True,
    name='BoltHole',
)
part.pattern_circular(
    part.get_feature({fetch}),
    axis=part.axis.Z,
    count=4,
    name='BoltRing',
)
{extra}
"""


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, result.errors
    return result.part


def _bbox_volume(part) -> float:
    lo, hi = part.bbox_si()
    return (
        (hi[0] - lo[0])
        * (hi[1] - lo[1])
        * (hi[2] - lo[2])
    )


def _rename(source: str, old: str = 'BoltHole', new: str = _NEW):
    part = _run(source)
    live = rename_taken_names(part)
    return apply_rename(source, old, new, taken_names=live), part


def test_rename_reads_the_kernel_suffix_list():
    assert RENAME_SUFFIXES is DERIVED_FEATURE_SUFFIXES
    assert COUNTERBORE_SUFFIX in DERIVED_FEATURE_SUFFIXES
    assert COUNTERSINK_SUFFIX in DERIVED_FEATURE_SUFFIXES


def test_counterbore_companion_follows_the_renamed_hole():
    companion = derived_feature_name('BoltHole', COUNTERBORE_SUFFIX)
    renamed_companion = derived_feature_name(_NEW, COUNTERBORE_SUFFIX)
    extra = (
        f"part.named_face('{companion}.wall')\n"
        "kept = 'BoltHole_counterbore_extra'\n"
        "also = 'MyBoltHole_counterbore'\n"
    )
    source = _hole_block('counterbore', fetch=repr(companion), extra=extra)
    before = _run(source)
    assert before.get_feature(companion) is not None
    before_bbox = before.bbox_si()
    before_volume = _bbox_volume(before)

    got, _built = _rename(source)
    assert not isinstance(got, Refusal), got
    assert f"name='{_NEW}'" in got.text
    assert f"get_feature('{renamed_companion}')" in got.text
    assert f"named_face('{renamed_companion}.wall')" in got.text
    assert f"get_feature('{companion}')" not in got.text
    assert "kept = 'BoltHole_counterbore_extra'" in got.text
    assert "also = 'MyBoltHole_counterbore'" in got.text

    after = _run(got.text)
    assert after.get_feature(_NEW) is not None
    assert after.get_feature(renamed_companion) is not None
    assert after.get_feature(companion) is None
    assert after.bbox_si() == before_bbox
    assert _bbox_volume(after) == before_volume
    ring = after.get_feature('BoltRing')
    assert ring is not None
    assert ring.params['feature'] == renamed_companion


def test_countersink_companion_follows_the_renamed_hole():
    companion = derived_feature_name('BoltHole', COUNTERSINK_SUFFIX)
    renamed_companion = derived_feature_name(_NEW, COUNTERSINK_SUFFIX)
    source = _hole_block('countersink', fetch=repr(companion))
    before = _run(source)
    assert before.get_feature(companion) is not None
    before_bbox = before.bbox_si()
    before_volume = _bbox_volume(before)

    got, _built = _rename(source)
    assert not isinstance(got, Refusal), got
    assert f"get_feature('{renamed_companion}')" in got.text
    after = _run(got.text)
    assert after.get_feature(renamed_companion) is not None
    assert after.get_feature(companion) is None
    assert after.bbox_si() == before_bbox
    assert _bbox_volume(after) == before_volume


def test_a_tapped_hole_registers_no_derived_companion():
    source = _hole_block('tapped', fetch="'BoltHole'")
    part = _run(source)
    assert part.get_feature('BoltHole') is not None
    for name in derived_companion_names('BoltHole'):
        assert part.get_feature(name) is None
    got, _built = _rename(source)
    assert not isinstance(got, Refusal), got
    assert "get_feature('ZedProbe')" in got.text
    after = _run(got.text)
    assert after.get_feature(_NEW) is not None
    assert after.get_feature('BoltHole') is None


def test_a_dynamic_companion_string_is_refused():
    companion = derived_feature_name('BoltHole', COUNTERBORE_SUFFIX)
    live = rename_taken_names(_run(_hole_block(
        'counterbore', fetch=repr(companion))))
    cases = (
        f"f'{companion}'",
        f"'BoltHole' + {COUNTERBORE_SUFFIX!r}",
        f"f'{{hole}}{COUNTERBORE_SUFFIX}'",
    )
    for fetch in cases:
        source = _hole_block('counterbore', fetch=fetch)
        got = apply_rename(source, 'BoltHole', _NEW, taken_names=live)
        assert isinstance(got, Refusal), fetch
        assert got.message == _DYNAMIC_MESSAGE
        assert got.fix == _DYNAMIC_FIX


def test_renaming_an_unrelated_feature_ignores_a_dynamic_sibling_elsewhere():
    companion = derived_feature_name('BoltHole', COUNTERBORE_SUFFIX)
    source = _hole_block('counterbore', fetch=f"f'{{h}}{COUNTERBORE_SUFFIX}'")
    working = _hole_block('counterbore', fetch=repr(companion))
    live = rename_taken_names(_run(working))
    assert companion in {row[0] if isinstance(row, tuple) else row
                         for row in live}
    got = apply_rename(source, 'Pad', 'BasePad', taken_names=live)
    assert not isinstance(got, Refusal), got
    assert "name='BasePad'" in got.text
    assert f"f'{{h}}{COUNTERBORE_SUFFIX}'" in got.text


def test_a_dynamic_string_with_a_suffix_that_cannot_be_old_sibling():
    companion = derived_feature_name('BoltHole', COUNTERBORE_SUFFIX)
    extra = (
        f"part.get_feature(f'Other{{h}}{COUNTERBORE_SUFFIX}')\n"
        f"part.get_feature('Other' + {COUNTERBORE_SUFFIX!r})\n"
    )
    working = _hole_block('counterbore', fetch=repr(companion))
    source = _hole_block(
        'counterbore', fetch=repr(companion), extra=extra)
    live = rename_taken_names(_run(working))
    got = apply_rename(source, 'BoltHole', _NEW, taken_names=live)
    assert not isinstance(got, Refusal), got
    assert f"get_feature('{derived_feature_name(_NEW, COUNTERBORE_SUFFIX)}')" in got.text
    assert f"f'Other{{h}}{COUNTERBORE_SUFFIX}'" in got.text
    assert f"'Other' + {COUNTERBORE_SUFFIX!r}" in got.text


def test_an_unrelated_companion_shaped_literal_is_not_rewritten():
    companion = derived_feature_name('BoltHole', COUNTERBORE_SUFFIX)
    extra = (
        f"part.named_face('{companion}.wall')\n"
        "kept = 'BoltHole_counterbore_extra'\n"
        "also = 'MyBoltHole_counterbore'\n"
        "export_path = 'BoltHole_counterbore.step'\n"
    )
    source = _hole_block('counterbore', fetch=repr(companion), extra=extra)
    got, _built = _rename(source)
    assert not isinstance(got, Refusal), got
    assert "kept = 'BoltHole_counterbore_extra'" in got.text
    assert "also = 'MyBoltHole_counterbore'" in got.text
    assert "export_path = 'BoltHole_counterbore.step'" in got.text
    renamed = derived_feature_name(_NEW, COUNTERBORE_SUFFIX)
    assert f"named_face('{renamed}.wall')" in got.text
    assert f"named_face('{companion}.wall')" not in got.text


_USER_BOSS = """\
@part.sketch(part.XY_plane)
def boss_profile(sk):
    inset = 8.0 * mm
    inner = 16.0 * mm
    sk.polyline(
        [(inset, inset), (inner, inset), (inner, inner), (inset, inner)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_profile, depth=4.0 * mm, name='Pad_counterbore')
"""


def test_a_user_named_companion_shaped_feature_is_not_rewritten():
    """A user ``Pad_counterbore`` is not Pad's wizard sibling.

    QA 5348833662: head 0b844ad0 rewrote ``get_feature('Pad_counterbore')``
    to ``BasePad_counterbore`` and left ``name='Pad_counterbore'``. The
    re-run then raised the stale-handle error.
    """
    source = _PLATE + _USER_BOSS + """\
part.pattern_linear(
    part.get_feature('Pad_counterbore'),
    direction='+X',
    spacing=10.0 * mm,
    count=2,
    name='BossRow',
)
"""
    before = _run(source)
    assert before.get_feature('Pad') is not None
    assert before.get_feature('Pad_counterbore') is not None
    live = rename_taken_names(before)
    extras = [row for row in live if isinstance(row, tuple) and len(row) > 3]
    assert extras == []
    assert not any(
        (row[0] if isinstance(row, tuple) else row) == 'Pad_counterbore'
        and isinstance(row, tuple) and len(row) > 3
        for row in live
    )

    got = apply_rename(source, 'Pad', 'BasePad', taken_names=live)
    assert not isinstance(got, Refusal), got
    assert "name='BasePad'" in got.text
    assert "name='Pad_counterbore'" in got.text
    assert "get_feature('Pad_counterbore')" in got.text
    assert "get_feature('BasePad_counterbore')" not in got.text

    after = _run(got.text)
    assert after.get_feature('BasePad') is not None
    assert after.get_feature('Pad_counterbore') is not None
    assert after.get_feature('BasePad_counterbore') is None
    assert after.get_feature('Pad') is None
    row = after.get_feature('BossRow')
    assert row is not None
    assert row.params['feature'] == 'Pad_counterbore'


def test_a_wizard_companion_still_follows_beside_a_user_named_sibling():
    """A real wizard sibling still rewrites when a lookalike sits nearby."""
    companion = derived_feature_name('BoltHole', COUNTERBORE_SUFFIX)
    renamed = derived_feature_name(_NEW, COUNTERBORE_SUFFIX)
    source = _hole_block(
        'counterbore', fetch=repr(companion), extra=_USER_BOSS)
    before = _run(source)
    assert before.get_feature(companion) is not None
    assert before.get_feature('Pad_counterbore') is not None
    live = rename_taken_names(before)
    marked = [
        row for row in live
        if isinstance(row, tuple) and len(row) > 3
    ]
    assert marked == [(companion, None, None, 'BoltHole')]

    got = apply_rename(source, 'BoltHole', _NEW, taken_names=live)
    assert not isinstance(got, Refusal), got
    assert f"get_feature('{renamed}')" in got.text
    assert "get_feature('Pad_counterbore')" not in got.text
    assert "name='Pad_counterbore'" in got.text

    after = _run(got.text)
    assert after.get_feature(_NEW) is not None
    assert after.get_feature(renamed) is not None
    assert after.get_feature(companion) is None
    assert after.get_feature('Pad_counterbore') is not None
    assert after.get_feature('Pad') is not None
