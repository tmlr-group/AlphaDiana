"""Evaluate AlphaApollo through its optional public execution interface."""

from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)
__all__ = ["ApolloAgent", "ApolloExecutionError"]


def __getattr__(name: str):
    if name in __all__:
        from . import agent

        return getattr(agent, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
