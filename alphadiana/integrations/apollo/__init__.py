"""Keep historical Apollo imports available with their matching providers."""

from pkgutil import extend_path

from alphadiana._extensions import extension_available

__path__ = extend_path(__path__, __name__)

_TEXT_EXPORTS = ("ApolloAgent", "ApolloExecutionError")
_ROBOTICS_EXPORTS = (
    "ApolloRoboticsAgent", "ApolloRoboticsScorer", "ApolloRoboticsExecutionError",
)
__all__ = [*_TEXT_EXPORTS]
if extension_available("robotics"):
    __all__.extend(_ROBOTICS_EXPORTS)


def __getattr__(name: str):
    if name in _ROBOTICS_EXPORTS:
        if not extension_available("robotics"):
            raise ImportError(f"{name} requires the alphadiana[robotics] extension")
        from . import robotics

        return getattr(robotics, name)
    if name in _TEXT_EXPORTS:
        from . import adapter

        return getattr(adapter, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
