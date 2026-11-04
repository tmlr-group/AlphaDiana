# Run ownership repair before workflow relocation

This is a behavioral repair in the S1/S2 baseline of issue 139. It does not move workflow or service owners, change scorer validity, or complete S6 recovery.

Two actual Python processes on the original execution path entered the same run and each persisted a valid result for task `one`, sample `0`. The retained baseline receipt contains two subject side effects and two JSONL rows. An in-memory job check cannot prevent this across service instances or an independent Python caller.

`Runner.acquire_run()` now uses Core's `FileLease` before component setup, result initialization, or dispatch. The persistent lock is under the canonical output directory at `.run-leases/<run_id>.lock`. The actual filename is used so filesystem case and Unicode aliases follow the same collision rules as result filenames. Repeated acquisition by the same runner is harmless; a changed configuration identity or inherited closed lease refuses execution. Teardown releases the lease and is idempotent after component cleanup. Locks are never removed as a cleanup shortcut.

The service acquires the same runner lease before reading baseline progress, saving configuration, or clearing results for `redo_all`. These paths use `ExperimentConfig.run_id`, including its existing slash normalization. The wider cleanup boundary also covers cancellation before dispatch and a failed gateway probe. Legacy `cancelled` remains a request to stop further dispatch and drain existing work: a cancelled job retains its run lease while a subject call is still active.

The required provider is the exact Core FileLease implementation from source `8a6ce33eec07aa9a9f8ae3419cefe824446bb51f`, integrated at main `4b20af8` with the same tree. Its tested wheel SHA-256 is `b66bc22be3ac7e0e19b61393b62b1adc1a6942b1415a15977aae419783ac1f5b`. There is no silent fallback to an in-memory lock when the public provider is missing or unsupported. The existing approved offline combination is unchanged; a new combination must bind this provider and the changed Diana artifact before installed acceptance.

## Measured checks

- The new real-process regression passes: another interpreter cannot enter the owned run, a symlink alias contends on the same lease, and resume after release retains the completed sample without another solve.
- The focused base profile passed 60 cases with five explicitly deselected CLI/GUI cases. The final ten ownership cases additionally passed after adding the normalized accepted-redo witness. The source runtime bytes were unchanged between these two passing runs.
- The same process-backed regression applied to the retained pre-repair source fails with `DID NOT RAISE LeaseBusyError`. This is a negative oracle, not a passing baseline behavior claim.
- The first seven-case run had one new test assertion mismatch against Core's actual error text (six passed). A broader attempt had 59 passed and five missing CLI/GUI dependency failures in the intentionally minimal environment. Both attempts are retained; the five app-profile cases remain required in the fresh installed combination.

These are Python 3.13 source tests using a fresh environment with the exact Core wheel and no installed Apollo, Hebe, or Diana. They are not a full matrix, installed Diana acceptance, real model run, or a native container acceptance. The independent review read the lease scope, cleanup paths, normalized filenames and causal tests; no independent test execution is claimed. Exact local receipt hashes are indexed in [the validation record](issue-139-run-ownership-validation.json).

## Review correction before artifact publication

Review of intermediate commit `7717bfb6` found that clearing its lease allowed the same closed runner to reacquire and use torn-down components. Teardown is now terminal: `run`, `setup`, and `acquire_run` refuse further use. A caller starts a new runner for supported resume. Core's inherited-descriptor refusal remains separate.

The result store already expanded and resolved its output path, but service redo used a raw `Path(config.output_dir)`. Successful acquisition now freezes that same canonical directory in the configuration, including an idempotent re-acquisition check. This prevents a literal `~` service path from leaving an old canonical result row in place during redo.

The final selected source profile passed **65 tests, 0 failures/skips**, with the same five app-profile cases explicitly deselected; it includes **14 ownership cases**. Applying the four new follow-up cases to `7717bfb6` produced three closed-owner refusal failures and one duplicate-row failure, as expected. The first corrected-runtime attempt had 13 passing cases and one new test assertion that incorrectly expected an `output_dir` field in the existing saved YAML; that assertion was removed while retaining actual result-file, lease and config-file checks. The failed attempt is retained. No artifact was published from the intermediate commit.

## Remaining authority and recovery work

A free file lease after process death does not prove that descendants, remote calls or native resources have stopped. Unknown attempts still require explicit owned recovery evidence before safe replay. This slice does not add that durable attempt ledger, make `.jobs.json` safe for multiple service owners, make swallowed request-persistence failures authoritative, or guard arbitrary direct `ResultStore` mutation. In-process Python code is trusted to use the runner boundary. Existing stateful-memory retry and partial-resume refusals remain unchanged.

Keep these remaining S2/S6 decisions visible before relocating implementations. A runtime module move must not be used to hide a new cancellation, cleanup, resume or durability policy.
