import random
import statistics

from agentlab.adapters.latency import FixedLatency, LognormalLatency


def test_lognormal_keeps_the_mean():
    latency = LognormalLatency(mean=2.0, sigma=0.8, rng=random.Random(1))
    samples = [latency.sample("x") for _ in range(20000)]
    assert abs(statistics.fmean(samples) - 2.0) < 0.1
    assert statistics.median(samples) < 2.0


def test_fixed():
    assert FixedLatency(0.5).sample("x") == 0.5
