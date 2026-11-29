"""FlashInfer-Bench integration; CUDA dependencies are loaded at preflight only."""

from .benchmark import FlashInferBenchmark
from .scorer import FlashInferScorer

__all__ = ["FlashInferBenchmark", "FlashInferScorer"]
