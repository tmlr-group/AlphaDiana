# Direct VLA through Apollo's native harness

Diana owns benchmark selection, evaluation admission, scoring and records. Apollo
owns native harness execution and benchmark/model resources; Core owns shared
mechanisms. The existing native Direct VLA path remains available for its current
configurations. Supplying apollo_config selects the Apollo integration.

    import sys
    from pathlib import Path

    import alphaapollo
    import alphadiana as ad

    # Resolve an existing Apollo recipe from its source checkout: the shipped
    # example episode-parallel LIBERO Direct VLA recipe.
    apollo_recipe = (
        Path(alphaapollo.__file__).resolve().parents[1]
        / "examples/robotics/configs/runs/libero_openpi_pi05_episode_parallel.yaml"
    )

    artifacts = ad.runner(
        run_id="libero-native",
        output_dir="./runs",
        max_concurrent=8,
        num_samples=1,
        task_retries=0,
        redo_all=True,
    ).compute(
        agent=ad.agent(
            "direct_vla",
            version="0.1",
            apollo_config=str(apollo_recipe),
            python_executable=sys.executable,
            timeout=172800,
        ),
        data=ad.dataset("libero", suites=["libero_spatial"], episodes=50, seed=7),
        scorer=ad.scorer.create("native_episode"),
    )

Prepare matching metadata and configure the model/checkpoint and native endpoint
in the Apollo recipe. The benchmark selection and Apollo coverage must agree.
Diana prepares the complete selection once; Apollo schedules independent workers
through the pinned harness and shared batch service. Diana then admits, scores
and persists each returned episode without introducing another worker pool.

LIBERO and LIBERO-Pro use episode sharding where supported. RoboCasa and RoboDojo
keep whole-task reset streams. The official RoboDojo selector is:

    ad.dataset("robodojo", panel="official", episodes=50, seed=0)

It covers 42 tasks and 2,100 planned slots, including 25 standard and 25 random
cases for each Generalization task. This benchmark seed selects the case/layout
stream; the checkpoint training seed is a separate model choice.
Panel60 and Memory60 remain explicit diagnostic selectors.

Completed native episodes retain their benchmark-owned success and score.
Verified official RoboDojo instability exclusions remain distinct from ordinary
invalid or missing results. Report per-task valid denominators, and compute the
official total by averaging within each of the five capability dimensions and
then across dimensions. A generic overall record mean is not that public score.

The coordinated migration's Linux CPU evidence is reported in its PRs. Published
benchmark accuracy and end-to-end GPU performance remain separate acceptance
work; this change does not certify those results.
