"""Per-example sweep helpers for ``test_geometry_split_face_edges`` (#3262).

The old ``whole_example_sweep`` module fixture rebuilt every shipped
example once per worker that collected ``TestNoExampleLosesEdges``.
``--dist loadgroup`` does not keep an unmarked class together, so the
two checks could each pay the full 135 s setup inside the 300 s
pr-tier cap. These helpers build each stem at most once in a process
and return the same ``(moved, empty)`` pair both checks read.
"""

from __future__ import annotations

from pathlib import Path

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'


def example_paths() -> tuple[Path, ...]:
    """Every ``examples/*.kenforma``, sorted. The shipped set is 47."""
    return tuple(sorted(EXAMPLES.glob('*.kenforma')))


#: Stems marked ``slow`` so pr-tier does not carry them inside the
#: 300 s cap. checkpoint/release pass ``--run-slow``.
#: ``castle_dice_tower`` was here at 122 s build+split (#3262).
#: #3264 cut the split walk (expected_attrs cache + kind/bbox
#: prune) and took it off this set.
SLOW_SWEEP_STEMS = frozenset()


def example_params():
    """One pytest id per shipped example; ``xdist_group`` per stem.

    ``--dist loadgroup`` does not keep an unmarked class on one
    worker (#3262). Each stem is its own group so the two checks
    share a process cache and the example is built once. Stems in
    ``SLOW_SWEEP_STEMS`` also get ``slow`` (#3262); they are not
    dropped.
    """
    import pytest

    params = []
    for path in example_paths():
        marks = [pytest.mark.xdist_group(f'split_face_{path.stem}')]
        if path.stem in SLOW_SWEEP_STEMS:
            marks.append(pytest.mark.slow)
        params.append(
            pytest.param(path, id=path.stem, marks=marks),
        )
    return params


def moved_for(moved: dict, stem: str) -> dict:
    """The ``MOVED`` rows that belong to ``stem``."""
    prefix = f'{stem}:'
    return {key: value for key, value in moved.items() if key.startswith(prefix)}


def enumerate_split_faces(part, stem: str) -> tuple[dict, list]:
    """Match and enumerate the way the old module fixture did.

    Returns ``(moved, empty)``: faces bound to more than one OCC face
    with their edge counts, and any face that matched but enumerated
    no edges. A missing part (build error) is an empty pair — the
    original sweep ``continue``'d those examples.
    """
    moved, empty = {}, []
    if part is None:
        return moved, empty
    for face in part._face_registry.active_faces():
        group = face._matched_occ_faces()
        if not group:
            continue
        edges = face.edges
        key = f'{stem}:{face.identifier}'
        if len(group) > 1:
            moved[key] = len(edges)
        if not edges:
            empty.append(key)
    return moved, empty


class ExampleBuildCache:
    """One ``KenformaRunner().run`` per stem in this process.

    Under xdist each worker has its own cache. Pair the two checks
    with ``xdist_group`` so ``--dist loadgroup`` keeps them on one
    worker and the second check is a cache hit, not a second build.
    """

    def __init__(self, run):
        self._run = run
        self._results = {}
        self.n_builds = 0

    def result(self, path):
        path = Path(path)
        stem = path.stem
        held = self._results.get(stem)
        if held is not None or stem in self._results:
            return held
        held = self._run(str(path))
        self.n_builds += 1
        self._results[stem] = held
        return held

    def part(self, path):
        result = self.result(path)
        if getattr(result, 'errors', None) or getattr(result, 'part', None) is None:
            return None
        return result.part

    def sweep(self, path) -> tuple[dict, list]:
        path = Path(path)
        return enumerate_split_faces(self.part(path), path.stem)
