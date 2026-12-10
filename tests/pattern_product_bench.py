"""Product-path pattern timing: pairwise vs multi-tool FeatureEvaluator.

Times ``FeatureEvaluator.evaluate`` on the turbine/NGV proxies and
the four turbojet rows. Pairwise is ``try_multitool_boolean`` forced
to ``None`` (the fallback fold). Multi-tool is the product path.
Median of ``--repeats`` (default 3). Not an acceptance gate.

    python tests/pattern_product_bench.py
"""

from __future__ import annotations

import argparse
import statistics
import time

from kenforma.export.step import FeatureEvaluator
from kenforma.runner import KenformaRunner
from tests.bladerow_benchmark import ngv_proxy_part, turbine_proxy_part
from tests.turbojet_fixture import TURBOJET_DIR


def _force_pairwise():
    import kenforma.export._pattern_boolean as pb

    pb.try_multitool_boolean = lambda *args, **kwargs: None


def _time(builder, repeats: int) -> list[float]:
    samples = []
    for _ in range(repeats):
        part = builder()
        started = time.perf_counter()
        FeatureEvaluator(part).evaluate()
        samples.append(time.perf_counter() - started)
    return samples


def _turbojet(name: str):
    def builder():
        result = KenformaRunner(verbose=False).run(str(TURBOJET_DIR / name))
        if not result.success or result.part is None:
            raise SystemExit(f'{name} did not build: {result.errors}')
        return result.part
    return builder


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--pairwise-only', action='store_true')
    parser.add_argument('--product-only', action='store_true')
    args = parser.parse_args(argv)

    cases = [
        ('turbine_proxy', turbine_proxy_part),
        ('ngv_proxy', ngv_proxy_part),
        ('tj_compressor', _turbojet('micro_turbojet_compressor.kenforma')),
        ('tj_diffuser', _turbojet('micro_turbojet_diffuser.kenforma')),
        ('tj_ngv', _turbojet('micro_turbojet_ngv.kenforma')),
        ('tj_turbine', _turbojet('micro_turbojet_turbine.kenforma')),
    ]
    print(f'repeats={args.repeats}')
    if not args.product_only:
        _force_pairwise()
        print('--- pairwise fallback ---')
        for label, builder in cases:
            samples = _time(builder, args.repeats)
            print(
                f'{label:16s}  median {statistics.median(samples):8.3f} s'
                f'  {samples}')
    if not args.pairwise_only:
        # Re-import so a pairwise-only force does not stick when both run
        # in one process: restore by reloading the module function.
        import importlib
        import kenforma.export._pattern_boolean as pb
        importlib.reload(pb)
        print('--- product multi-tool ---')
        for label, builder in cases:
            samples = _time(builder, args.repeats)
            print(
                f'{label:16s}  median {statistics.median(samples):8.3f} s'
                f'  {samples}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
