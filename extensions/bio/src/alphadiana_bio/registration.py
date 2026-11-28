"""Register Bio providers in the existing Diana capability registries."""


def load_benchmarks() -> None:
    import alphadiana.benchmarks.gears_perturb.benchmark  # noqa: F401
    import alphadiana.benchmarks.perturbhd.benchmark  # noqa: F401
    import alphadiana.benchmarks.retrospective_perturbhd.benchmark  # noqa: F401


def load_agents() -> None:
    import alphadiana.harness.direct_bio.agent  # noqa: F401
    import alphadiana.harness.gears.agent  # noqa: F401
    import alphadiana.harness.apollo_bio_db_on.agent  # noqa: F401


def load_scorers() -> None:
    import alphadiana.benchmarks.gears_perturb.scorer  # noqa: F401
    import alphadiana.benchmarks.perturbhd.scorer  # noqa: F401
    import alphadiana.benchmarks.retrospective_perturbhd.scorer  # noqa: F401


def load_metrics() -> None:
    import alphadiana.scorer.bio.profile_registry  # noqa: F401
