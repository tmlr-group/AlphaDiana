"""Trusted native profile worker; official scoring stays outside candidate processes."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from alphadiana.harness.native_program import NativeProgramConfig, NativePythonRunner

from .profile import NativeALEProfile
from .process import run_owned


def submission_wrapper(source):
    """Run an unmodified Python submission with byte-capable contest stdio."""
    return f"""
import contextlib, io, sys
def solve(input_text):
    old_input = sys.stdin
    raw_output = io.BytesIO()
    output = io.TextIOWrapper(raw_output, encoding="utf-8", write_through=True)
    sys.stdin = io.TextIOWrapper(io.BytesIO(input_text.encode()), encoding="utf-8")
    try:
        with contextlib.redirect_stdout(output):
            try:
                exec(compile({source!r}, "submission.py", "exec"), {{"__name__": "__main__"}})
            except SystemExit as error:
                if error.code not in (None, 0):
                    raise RuntimeError("Submission exited with nonzero status") from error
        output.flush()
        return raw_output.getvalue().decode("utf-8")
    finally:
        sys.stdin = old_input
"""


def candidate_verdict(error):
    from ale_bench.result import JudgeResult

    if "wall-time limit" in error:
        return JudgeResult.TIME_LIMIT_EXCEEDED
    if "RSS" in error or "memory" in error:
        return JudgeResult.MEMORY_LIMIT_EXCEEDED
    if "output limit" in error:
        return JudgeResult.OUTPUT_LIMIT_EXCEEDED
    return JudgeResult.RUNTIME_ERROR


def judge_output(tester, input_text, output_text, *, trusted_root):
    """The unchanged official tester alone decides validity and raw score."""
    from ale_bench.result import JudgeResult

    with tempfile.TemporaryDirectory(prefix="ale-judge-") as directory:
        root = Path(directory)
        (root / "input.txt").write_text(input_text)
        (root / "output.txt").write_text(output_text)
        result = run_owned(
            [str(tester), str(root / "input.txt"), str(root / "output.txt")],
            control_root=trusted_root,
            timeout=10,
            check=False,
        )
    if result.returncode == 1 and result.stderr.startswith("wrong answer:"):
        return JudgeResult.WRONG_ANSWER, 0
    match = re.fullmatch(r"Score = (\d+)\s*", result.stderr)
    if result.returncode != 0 or match is None:
        raise RuntimeError(
            "Official native ALE tester failed or returned an invalid receipt"
        )
    return JudgeResult.ACCEPTED, int(match.group(1))


def generate_inputs(generator, seeds, *, trusted_root):
    with tempfile.TemporaryDirectory(prefix="ale-inputs-") as directory:
        root = Path(directory)
        (root / "seeds.txt").write_text("\n".join(map(str, seeds)) + "\n")
        run_owned(
            [str(generator), str(root / "seeds.txt"), "--dir", str(root / "inputs")],
            control_root=trusted_root,
            timeout=300,
            check=True,
        )
        paths = sorted((root / "inputs").glob("*.txt"))
        if len(paths) != len(seeds):
            raise RuntimeError(
                "Official native ALE generator returned incomplete coverage"
            )
        return [path.read_text() for path in paths]


def evaluate(source, inputs, *, profile, problem, control_root, trusted_root):
    from ale_bench.result import CaseResult, JudgeResult

    config = NativeProgramConfig(
        python=str(profile.python),
        timeout_seconds=problem.constraints.time_limit + 10,
        memory_mb=problem.constraints.memory_limit // 1024**2,
        source_bytes=2 * 1024**2,
        output_bytes=1024**2,
    )
    runner = NativePythonRunner(config, control_root=control_root)
    cases = []
    try:
        runner.preflight()
        try:
            compile(source, "submission.py", "exec")
        except SyntaxError:
            return [
                CaseResult(
                    judge_result=JudgeResult.COMPILATION_ERROR,
                    message="Invalid Python syntax",
                    absolute_score=0,
                    execution_time=0,
                    memory_usage=0,
                )
                for _ in inputs
            ]
        wrapped = submission_wrapper(source)
        for input_text in inputs:
            with runner.start(wrapped) as session:
                result = session.call(
                    {"function": "solve", "args": [input_text], "kwargs": {}},
                    timeout_seconds=problem.constraints.time_limit,
                )
            if result.candidate_error:
                verdict, score = candidate_verdict(result.candidate_error), 0
            else:
                if not isinstance(result.value, str):
                    raise RuntimeError("Native ALE submission returned invalid output")
                verdict, score = judge_output(
                    profile.tools["tester"],
                    input_text,
                    result.value,
                    trusted_root=trusted_root,
                )
            cases.append(
                CaseResult(
                    judge_result=verdict,
                    message="",
                    absolute_score=score,
                    execution_time=result.wall_seconds,
                    memory_usage=result.peak_rss_bytes,
                )
            )
    finally:
        runner.close()
    return cases


def execute(request):
    profile = NativeALEProfile(request["native"])
    import ale_bench.constants
    from ale_bench import data
    from ale_bench.result import Result, ResourceUsage

    problem = seeds = standings = ranks = root = None
    try:
        problem, seeds, standings, ranks, root = data.load_problem(
            "ahc027", lite_version=request["lite_version"]
        )
        from alphadiana.benchmarks.ale.ale_bench import _digest_values

        metadata = {
            "public_seed_count": len(seeds.public),
            "private_seed_count": len(seeds.private),
            "public_seeds_digest": _digest_values(seeds.public),
            "private_seeds_digest": _digest_values(seeds.private),
            "time_limit": problem.constraints.time_limit,
            "memory_limit": problem.constraints.memory_limit,
            "profile_digest": profile.digest,
        }
        if request["action"] == "metadata":
            return {**metadata, "statement": problem.statement}
        if request["action"] != "score" or request["evaluation_mode"] not in {
            "public",
            "private",
        }:
            raise ValueError("Unknown native ALE worker operation")
        source = request["code"]
        if not isinstance(source, str) or len(source.encode()) > 512 * 1024:
            raise ValueError(
                "ALE source must be text within the official 512 KiB limit"
            )
        private = request["evaluation_mode"] == "private"
        selected = seeds.private if private else seeds.public
        inputs = generate_inputs(
            profile.tools["gen"], selected, trusted_root=Path(request["trusted_root"])
        )
        cases = evaluate(
            source,
            inputs,
            profile=profile,
            problem=problem,
            control_root=Path(request["control_root"]),
            trusted_root=Path(request["trusted_root"]),
        )
        allowlist = (
            ale_bench.constants.ALLOW_SCORE_NON_AC_PRIVATE
            if private
            else ale_bench.constants.ALLOW_SCORE_NON_AC_PUBLIC
        )
        result = Result(
            allow_score_non_ac="ahc027" in allowlist,
            case_results=cases,
            resource_usage=ResourceUsage(
                **{"num_call_private_eval" if private else "num_call_public_eval": 1}
            ),
        )
        response = {
            **metadata,
            "result": result.model_dump(mode="json"),
            "source_sha256": __import__("hashlib").sha256(source.encode()).hexdigest(),
        }
        if private:
            rank, performance_rank, relative = standings.get_new_rank(result)
            response.update(
                rank=rank, performance=ranks.get_performance(performance_rank)
            )
            # Same official relative-score mapping as Session.private_eval.
            result = Result(
                allow_score_non_ac=result.allow_score_non_ac,
                resource_usage=result.resource_usage,
                case_results=[
                    case.model_copy(update={"relative_score": score})
                    for case, score in zip(cases, relative, strict=True)
                ],
            )
            response["result"] = result.model_dump(mode="json")
        from alphadiana.benchmarks.ale.ale_bench import _public_search_reward

        metadata.update(
            absolute_score=result.overall_absolute_score,
            relative_score=result.overall_relative_score,
            judge_result=result.overall_judge_result.value,
            case_count=len(result.case_results),
        )
        if private:
            score = float(response["performance"])
            metadata.update(rank=response["rank"], performance=response["performance"])
        else:
            score, absolute = _public_search_reward(
                result,
                score_type="minimize",
                public_seed_count=len(seeds.public),
                failure_score=request["failure_score"],
            )
            metadata.update(
                absolute_score_per_seed=absolute / len(seeds.public),
                allow_score_non_ac=result.allow_score_non_ac,
                score_type="minimize",
            )
        response.update(score=score, metadata=metadata)
        return response
    finally:
        if root is not None:
            shutil.rmtree(root)


if __name__ == "__main__":
    print(json.dumps(execute(json.loads(sys.stdin.read())), allow_nan=False))
