# Direct VLA through Apollo's native harness

Supplying `apollo_config` to the `direct_vla` agent runs Direct VLA episodes
through Apollo's native harness. The existing native Direct VLA path remains
available for its current configurations. For externally served policies, see
[resident Direct VLA evaluations](resident-direct-vla.md).

| Owner | Responsibility |
| --- | --- |
| Diana | Benchmark selection, evaluation admission, scoring and records |
| Apollo | Native harness execution and benchmark/model resources |
| Core | Shared mechanisms |

## Run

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

Before running:

- Prepare matching benchmark metadata.
- Configure the model/checkpoint and native endpoint in the Apollo recipe.
- Make sure the Diana benchmark selection and the recipe's Apollo coverage agree.

## How episodes are scheduled

1. Diana prepares the complete selection once.
2. Apollo schedules independent workers through the pinned harness and shared
   batch service.
3. Diana admits, scores and persists each returned episode, without another
   worker pool.

LIBERO and LIBERO-Pro use episode sharding where supported. RoboCasa and RoboDojo
keep whole-task reset streams.

## RoboDojo official panel

    ad.dataset("robodojo", panel="official", episodes=50, seed=0)

- Covers 42 tasks and 2,100 planned slots, including 25 standard and 25 random
  cases for each Generalization task.
- The benchmark `seed` selects the case/layout stream; the checkpoint training
  seed is a separate model choice.
- Panel60 and Memory60 remain explicit diagnostic selectors.

## Results

- Completed native episodes keep their benchmark-owned success and score.
- Verified official RoboDojo instability exclusions stay distinct from ordinary
  invalid or missing results.
- Report per-task valid denominators. Compute the official total by averaging
  within each of the five capability dimensions, then across dimensions. A generic
  overall record mean is not that public score.
