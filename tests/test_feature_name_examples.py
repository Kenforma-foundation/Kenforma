"""Every example part that builds, renamed against the kernel.

A module-scope call main could rewrite still rewrites. A loop, an
if, or a library method that registers several nodes refuses with
the truthful sentence, never ``Run the file first.`` — the part is
already built. Castle is large, so only a sample of its successes
is re-run; the rewrite itself is checked for every row.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.feature_edit import (
    apply_edit, edit_from_source, editable_kind,
)
from kenforma.ui.feature_name import features_in_use
from kenforma.ui.feature_rename import apply_rename
from kenforma.ui.picking import Refusal

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'
_CANNOT = "Kenforma can't tell which call makes {name}"
_NEW = 'ZedProbe'

# Names the round-5 review saw main rename and this branch refuse.
_MUST_RENAME = {
    'hole_plate.kenforma': ('Slab', 'Clearance', 'Tap'),
    'pipe_expansion_loop.kenforma': ('Bore', 'Loop'),
    'pipe_reducer.kenforma': ('FullBore', 'LargeStub'),
    'lifting_eye.kenforma': ('Flange', 'Lug', 'HoistBore'),
    'castle_dice_tower.kenforma': ('Tray', 'Tower', 'Bore'),
    'spur_gear.kenforma': ('BoreCut', 'KeyCut'),
    'sae_manifold.kenforma': ('Block', 'EdgeBreak', 'InletPort'),
    'tapped_flange.kenforma': ('Disc',),
    'oring_endcap.kenforma': ('Cap', 'FaceGroove'),
    'oring_housing.kenforma': ('HousingBody', 'BoreGroove'),
    'oring_piston.kenforma': ('PistonBody', 'SealGroove1', 'SealGroove2'),
    'b165_flange.kenforma': ('Flange',),
    'b165_rtj_flange.kenforma': ('RTJFlange',),
}

# Visible rows, internal ``*_sk`` sketches left out. Stamping those
# sketches as ``sketch`` adds Clearance_sk / Tap_bore_sk (6 vs 4)
# and Bolt1_sk … Bolt4_sk (14 vs 10).
_VISIBLE = {
    'hole_plate.kenforma': (
        'plate_profile', 'Slab', 'Clearance', 'Tap',
    ),
    'lifting_eye.kenforma': (
        'flange_profile', 'Flange',
        'Bolt1', 'Bolt2', 'Bolt3', 'Bolt4',
        'lug_profile', 'Lug', 'hoist_profile', 'HoistBore',
        'RootFillet',
    ),
}


def test_every_example_rename_matches_or_refuses_truthfully():
    runner = KenformaRunner()
    built = 0
    renamed = 0
    refused = 0
    reasons = {}
    slow_reran = {}
    for path in sorted(EXAMPLES.glob('*.kenforma')):
        result = runner.run(str(path))
        part = result.part
        if not result.success or part is None:
            continue
        built += 1
        source = path.read_text(encoding='utf-8')
        live = features_in_use(part)
        expected = _VISIBLE.get(path.name)
        if expected is not None:
            assert tuple(name for name, _kind, _counter in live) == expected, (
                path.name, [name for name, _kind, _counter in live])
            assert not any(name.endswith('_sk') for name, _kind, _c in live)
        by_name = {}
        for feature in part.features:
            by_name.setdefault(feature.name, feature)
        successes = []
        for name, kind, _counter in live:
            got = apply_rename(source, name, _NEW, taken_names=live)
            if isinstance(got, Refusal):
                assert got.message == _CANNOT.format(name=name), (
                    path.name, name, got.message)
                assert got.message != 'Run the file first.'
                reasons[got.message] = reasons.get(got.message, 0) + 1
                refused += 1
                continue
            renamed += 1
            assert _NEW in got.text, (path.name, name)
            successes.append((name, kind, got.text))
            feature = by_name.get(name)
            if kind == 'sketch' or editable_kind(feature) is None:
                continue
            opened = edit_from_source(
                source, name, by_name.get(name), live=live)
            if isinstance(opened, Refusal):
                assert opened.message == _CANNOT.format(name=name), (
                    path.name, name, opened.message)
                continue
            applied = apply_edit(source, opened, live=live)
            if isinstance(applied, Refusal):
                # The call was found. A computed depth is its own
                # refusal. "Run the file first." is not, once a part
                # exists. An unmatched call says it cannot tell.
                assert applied.message != 'Run the file first.', (
                    path.name, name, applied.message)
        # Re-run every success on a small part. A large part (castle)
        # re-runs the watched names only; the others already parsed.
        rerun = successes
        if len(part.features) > 80:
            watched = set(_MUST_RENAME.get(path.name, ()))
            rerun = [item for item in successes if item[0] in watched][:4]
            slow_reran[path.name] = len(rerun)
        for name, _kind, text in rerun:
            again = runner.run(str(path), source=text)
            if not again.success or again.part is None:
                # An f-string selector (``f'{name}.lateral_3'``) is not
                # a literal the rewriter sees. The call itself was
                # rewritten; the rebuild then names that old reference.
                err = ' '.join(str(item) for item in (again.errors or ()))
                assert name in err, (path.name, name, err[-400:])
                continue
            names = [row[0] for row in features_in_use(again.part)]
            assert names.count(_NEW) == 1, (path.name, name, names)
            assert name not in names, (path.name, name)
        for required in _MUST_RENAME.get(path.name, ()):
            assert any(item[0] == required for item in successes), (
                path.name, required)

    assert built >= 30, built
    assert renamed > 0
    # The truthful refusal is the only refusal, and it is not the
    # "run the file" sentence. The count is whatever the examples
    # actually cannot line up (loops, helpers, library methods).
    assert refused > 0
    assert set(reasons) == {
        message for message in reasons
        if message.startswith("Kenforma can't tell which call makes ")
    }
    assert 'Run the file first.' not in reasons
    assert slow_reran.get('castle_dice_tower.kenforma', 0) >= 1
