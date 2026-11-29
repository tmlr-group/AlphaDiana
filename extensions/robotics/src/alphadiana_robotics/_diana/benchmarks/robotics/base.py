"""Shared harness and scorer pairing for robotics benchmark entries."""

from alphadiana.benchmarks.base import Benchmark


class RoboticsBenchmark(Benchmark):
    @classmethod
    def validate_component_selection(cls, config) -> list[str]:
        errors = []
        paired = {"direct_vla": "native_episode"}
        if config.benchmark_name in {"liberopro", "robocasa", "robodojo"}:
            paired["apollo_robotics"] = "apollo_robotics_episode"
        if config.benchmark_name == "robodojo":
            paired["apollo_direct_vla"] = "apollo_direct_vla_episode"
            paired["apollo_robot_pi"] = "apollo_robotics_episode"
            paired["apollo_robotics_replay"] = "apollo_robotics_replay_episode"
        expected_scorer = (
            paired.get(config.agent_name)
            if isinstance(config.agent_name, str)
            else None
        )
        if expected_scorer is None:
            errors.append(
                f"benchmark '{config.benchmark_name}' must use agent 'direct_vla' "
                f"or a supported paired Apollo adapter {sorted(set(paired) - {'direct_vla'})}; "
                f"got '{config.agent_name}'"
            )
            expected_scorer = "native_episode"
        if config.scorer_name != expected_scorer:
            errors.append(
                f"benchmark '{config.benchmark_name}' must use scorer '{expected_scorer}'; "
                f"got '{config.scorer_name}'"
            )
        return errors
