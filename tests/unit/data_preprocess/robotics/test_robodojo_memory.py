"""The comparison cannot silently select other tasks/layouts or reset policy RNG."""

import copy
import errno
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from alphadiana.data_preprocess.robotics.protocols import robodojo_memory as memory_panel
from alphadiana.data_preprocess.robotics.protocols.robodojo_contracts import (
    ROBODOJO_REVISION,
    validate_robodojo_task,
)


def task_for(case):
    return SimpleNamespace(
        benchmark="robodojo",
        environment_version=ROBODOJO_REVISION,
        backend_metadata=dict(
            protocol=memory_panel.PROTOCOL,
            source_revision=ROBODOJO_REVISION,
            suite="robodojo",
            task_index=case["replica_id"],
            task_name=case["task"],
            native_task=case["task"],
            max_episode_steps=memory_panel.TASK_HORIZONS[case["task"]],
            case=case,
            panel_sha256="a" * 64,
        ),
    )


def test_memory_cases_are_distinct_and_validate():
    cases = list(memory_panel.case_specs())
    assert len({c["case_id"] for c in cases}) == 60
    assert {c["task"] for c in cases} == {
        "cover_blocks",
        "match_and_pick_from_conveyor",
        "swap_T",
        "imitate_sorting_sequence",
    }
    for case in cases:
        validate_robodojo_task(task_for(case))


@pytest.mark.parametrize(
    "field,value",
    [("layout_id", 99), ("policy_rng_seed", 1), ("variant", "random"), ("task", "build_tower")],
)
def test_changed_comparison_case_rejected(field, value):
    task = task_for(copy.deepcopy(next(memory_panel.case_specs())))
    task.backend_metadata["case"][field] = value
    with pytest.raises(ValueError):
        validate_robodojo_task(task)


