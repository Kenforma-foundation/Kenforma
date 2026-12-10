"""Generator checks for the synthetic scale assembly.

Two pins run through ``KenformaRunner``. The 500-pin file is written
and counted, and is not solved here. Distinct shapes are separate files.
The solver unit may reuse the generator. This branch does not profile
the load.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_GENERATOR = (
    Path(__file__).parent / 'fixtures' / 'gen_scale_assembly.py'
)


def _generate():
    spec = importlib.util.spec_from_file_location(
        'gen_scale_assembly', _GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_two_pins_rebuild_per_instance_and_load(tmp_path):
    info = _generate().generate(tmp_path, n_pins=2)
    assert info['n_instances'] == 3
    assert info['n_mates'] == 5
    text = info['assembly'].read_text(encoding='utf-8')
    assert 'assembly.insert' in text
    assert 'pattern_linear' not in text

    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run(str(info['assembly']))
    assert result.success, result.errors
    assembly = result.assembly
    assert assembly.n_instances == 3
    assert assembly.n_mates == 5
    # Each insert ran the file. Three instances, three Part objects.
    assert len({id(inst.part) for inst in assembly.instances}) == 3


def test_five_hundred_pins_are_written_not_solved(tmp_path):
    info = _generate().generate(tmp_path, n_pins=500)
    assert info['n_instances'] >= 500
    assert info['n_mates'] >= 1000
    text = info['assembly'].read_text(encoding='utf-8')
    assert 'range(500)' in text
    assert 'pattern_linear' not in text
    assert 'mate_concentric' in text


def test_distinct_shapes_are_separate_files(tmp_path):
    info = _generate().generate_distinct(tmp_path, n_shapes=3)
    assert info['n_shapes'] == 3
    assert info['n_instances'] == 3
    assert info['n_mates'] == 3
    text = info['assembly'].read_text(encoding='utf-8')
    assert 'mate_fixed' in text
    assert 'pattern_linear' not in text
    radii = [
        path.read_text(encoding='utf-8') for path in info['parts']
    ]
    assert len(set(radii)) == 3
