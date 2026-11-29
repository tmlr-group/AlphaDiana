# Harbor single-file task adapter

Diana's `sky_harbor` adapter implements SkyDiscover's single-file integration
for externally supplied Harbor-format tasks. Its registry key selects a task
loader and scorer; it defines no standalone benchmark suite or fixed task collection.

Report the selected task collection, task-tree digests, image IDs and scoring
protocol when comparing results. The scorer injects one complete source file,
invokes the original `tests/test.sh`, and reads the verifier's finite reward.
A fresh Podman container owns each attempt.

Use a trusted original task directory with `instruction.md`,
`environment/Dockerfile`, and `tests/test.sh`. Prepare the original environment
image separately using that Dockerfile and bind its full local image ID. The
runner starts that image with networking and host mounts disabled. Choose
tasks whose built image already contains everything their tests need.

The file destination comes from the task's solution contract. Set it explicitly
with its source language. To obtain the task tree digest, run:

```sh
python -m alphadiana.benchmarks.harbor_single_file /absolute/path/to/task
```

Configure the task with the resulting digest and full `sha256:` image ID:

```yaml
benchmark:
  name: sky_harbor
  config:
    tasks:
      - id: example
        task_dir: /absolute/path/to/task
        task_tree_sha256: "<64 lowercase hexadecimal characters>"
        image_id: "sha256:<64 lowercase hexadecimal characters>"
        solution_path: /app/solution.py
        language: python
scorer:
  name: sky_harbor
```

Add these sections to an experiment YAML with an `agent` section.
Use `scorer.config.timeout_seconds` for an explicit test deadline. Otherwise
`task.toml` supplies `[verifier].timeout_sec`, with a 300-second default. JSON
`reward` or `score` takes precedence over a valid text reward. A nonzero test
exit with a finite reward retains the measured value. Timeout, missing reward
and container or upload failures produce a verifier error.

As in the upstream Harbor adapter, the candidate and test run in the same
container. Container isolation limits host access and per-attempt state carryover.
Tests and reward files do not have an independent in-container trust boundary
against adversarial submissions. This route covers compatible single-file tasks
with the included original tests. Registry-wide compatibility, multi-file edits
and complete Harbor agent trials require separate integration.
