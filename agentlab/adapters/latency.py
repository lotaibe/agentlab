import math
import random


class FixedLatency:
    def __init__(self, seconds: float):
        self.seconds = seconds

    def sample(self, tool: str) -> float:
        return self.seconds


class LognormalLatency:
    """Right-skewed tool latency with the given mean, as real tool calls have."""

    def __init__(self, mean: float, sigma: float, rng: random.Random):
        self._mu = math.log(mean) - sigma**2 / 2
        self._sigma = sigma
        self._rng = rng

    def sample(self, tool: str) -> float:
        return self._rng.lognormvariate(self._mu, self._sigma)
