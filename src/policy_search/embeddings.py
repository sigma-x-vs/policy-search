"""Optional ranking by meaning, through any OpenAI-compatible embeddings endpoint."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import numpy as np

BATCH = 64


class Embeddings:
    def __init__(self, client, model: str, cache: Path | None = None):
        self.client, self.model, self.cache = client, model, cache
        self.vectors = np.empty((0, 0))
        self.tokens = 0

    def _embed(self, texts: list[str]) -> np.ndarray:
        rows = []
        for i in range(0, len(texts), BATCH):
            response = self.client.embeddings.create(model=self.model, input=texts[i : i + BATCH])
            self.tokens += getattr(response.usage, "prompt_tokens", 0) if response.usage else 0
            rows += [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
        matrix = np.asarray(rows, dtype=np.float32)
        return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)

    def index(self, texts: list[str]) -> None:
        """Passages are embedded once and kept in a file named after their content and the model."""
        name = hashlib.sha256("\0".join([self.model, *texts]).encode()).hexdigest()[:20]
        file = self.cache / f"{name}.npy" if self.cache else None
        if file and file.exists():
            self.vectors = np.load(file, allow_pickle=False)
            return
        self.vectors = self._embed(texts)
        if file:
            file.parent.mkdir(parents=True, exist_ok=True)
            np.save(file, self.vectors, allow_pickle=False)

    def rank(self, question: str, allowed: list[int]) -> list[tuple[int, float]]:
        if not allowed:
            return []
        scores = self.vectors[allowed] @ self._embed([question])[0]
        return sorted(zip(allowed, scores.tolist(), strict=True), key=lambda pair: (-pair[1], pair[0]))


def from_env() -> Embeddings | None:
    """Vectors are cached outside the policy folder, which may be read-only."""
    model = os.environ.get("EMBED_MODEL")
    key = os.environ.get("EMBED_API_KEY") or os.environ.get("LLM_API_KEY")
    base = os.environ.get("EMBED_BASE_URL") or os.environ.get("LLM_BASE_URL")
    if not model or not (key or base):
        return None
    from openai import OpenAI

    cache = Path(os.environ.get("CACHE_DIR") or Path.home() / ".cache" / "policy-search")
    return Embeddings(OpenAI(api_key=key or "not-needed", base_url=base or None, timeout=60), model, cache)
