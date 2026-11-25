"""Register robotics providers in the existing Diana capability registries."""


def load_benchmarks() -> None:
    import alphadiana.benchmarks.robotics.benchmark  # noqa: F401
    import alphadiana.benchmarks.robotics.robodojo  # noqa: F401


def load_agents() -> None:
    import alphadiana.harness.direct_vla.agent  # noqa: F401
    import alphadiana.integrations.apollo.robot_pi  # noqa: F401
    import alphadiana.integrations.apollo.robotics  # noqa: F401


def load_scorers() -> None:
    import alphadiana.integrations.apollo.robotics  # noqa: F401
    import alphadiana.scorer.native_episode  # noqa: F401
