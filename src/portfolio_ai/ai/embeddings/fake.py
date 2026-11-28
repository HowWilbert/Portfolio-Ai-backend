"""A deterministic, offline embedding provider for tests and development.

Uses "feature hashing": each lower-cased word is hashed to one of the vector's
positions, word counts are added up, and the vector is scaled to length 1.
Texts sharing words therefore get similar vectors, so retrieval tests
(Milestone 7) behave sensibly without calling any external API.

It captures word overlap, not meaning ("car" and "automobile" are unrelated
to it), so it must never be used in production.
"""

import hashlib
import math
import re
from collections.abc import Sequence

_WORD = re.compile(r"\w+")


class FakeEmbeddingProvider:
    name = "fake"

    def __init__(self, dimensions: int, model: str = "fake-hashing") -> None:
        self.dimensions = dimensions
        self.model = model

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def embed_queries(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in _WORD.findall(text.lower()):
            digest = hashlib.sha256(word.encode()).digest()
            position = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[position] += sign

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:  # no words at all: return a fixed unit vector
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]
