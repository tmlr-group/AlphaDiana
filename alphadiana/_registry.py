"""Existing typed registration mechanics; no built-ins or orchestration imports."""

from __future__ import annotations
from typing import Generic, TypeVar

T = TypeVar("T")


class _Registry(Generic[T]):
    _registry: dict[str, type[T]]
    _label: str

    @classmethod
    def register(cls, name: str, implementation: type[T]) -> None:
        cls._registry[name] = implementation

    @classmethod
    def _missing_message(cls, name: str) -> str:
        return f"{cls._label} '{name}' not found. Available: {cls.list()}"

    @classmethod
    def get(cls, name: str) -> type[T]:
        if name not in cls._registry:
            raise KeyError(cls._missing_message(name))
        return cls._registry[name]

    @classmethod
    def list(cls) -> list[str]:
        return sorted(cls._registry)

    @classmethod
    def decorator(cls, name: str):
        def decorate(implementation: type[T]) -> type[T]:
            cls.register(name, implementation)
            return implementation

        return decorate



# Historical workflow/engine pickle globals still resolve through setup re-exports.
# Canonical reflection uses this existing capability module without importing workflows.
