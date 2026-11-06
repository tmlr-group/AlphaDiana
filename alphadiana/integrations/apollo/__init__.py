"""Optional Apollo evaluation adapter, loaded without importing Apollo itself."""

__all__ = [
    "ApolloAgent", "ApolloExecutionError", "ApolloRoboticsAgent",
    "ApolloRoboticsScorer", "ApolloRoboticsExecutionError",
]


def __getattr__(name: str):
    if name in {"ApolloRoboticsAgent", "ApolloRoboticsScorer", "ApolloRoboticsExecutionError"}:
        from . import robotics

        return getattr(robotics, name)
    if name in __all__:
        from . import adapter

        return getattr(adapter, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
