"""Named, independent random streams.

Each part of the model draws from its own stream, derived from one master seed and
the stream's name. Adding draws in one module therefore never shifts the random
numbers of another module, which keeps results stable while the model evolves.
"""

from __future__ import annotations

import hashlib

import numpy as np


class Streams:
    def __init__(self, seed: int) -> None:
        self.seed = int(seed)

    def get(self, name: str) -> np.random.Generator:
        digest = hashlib.sha256(name.encode("utf-8")).digest()
        key = tuple(int.from_bytes(digest[i : i + 4], "little") for i in range(0, 16, 4))
        return np.random.default_rng(np.random.SeedSequence(entropy=self.seed, spawn_key=key))


def lognormal_from_median(rng: np.random.Generator, median: float, sigma: float, size=None):
    """Draw from a log-normal distribution parameterised by its median and log-sd."""
    return rng.lognormal(mean=np.log(median), sigma=sigma, size=size)
