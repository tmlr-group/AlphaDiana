"""Optional manifest-bound Apollo robot execution and native evidence scoring.

This module is the supported public import surface; implementations live in
the sibling ``_robotics/`` package. The existing text adapter remains
separate. Apollo owns robot execution and evidence validation; Diana owns
task selection and the final score. Neither a planner's answer nor a cached
scalar score can establish simulator success.
"""

from __future__ import annotations

from alphadiana.harness._native.process import run_native as run_native

from ._robotics.agent import (
    ApolloDirectVLAAgent as ApolloDirectVLAAgent,
    ApolloRoboticsAgent as ApolloRoboticsAgent,
    ApolloRoboticsReplayAgent as ApolloRoboticsReplayAgent,
)
from ._robotics.config import (
    DEFAULT_PLANNER_FREE_TIMEOUT_S as DEFAULT_PLANNER_FREE_TIMEOUT_S,
    DEFAULT_TIMEOUT_S as DEFAULT_TIMEOUT_S,
    TERMINATE_GRACE_S as TERMINATE_GRACE_S,
    validate_config as validate_config,
)
from ._robotics.evidence import (
    EpisodeIdentityError as EpisodeIdentityError,
    OfficialExclusionEvidence as OfficialExclusionEvidence,
    _official_exclusion as _official_exclusion,
    expected_episode as expected_episode,
    verified_episode as verified_episode,
)
from ._robotics.scoring import (
    ApolloDirectVLAScorer as ApolloDirectVLAScorer,
    ApolloRoboticsReplayScorer as ApolloRoboticsReplayScorer,
    ApolloRoboticsScorer as ApolloRoboticsScorer,
    unscored_score as unscored_score,
)
from ._robotics.summary import (
    ROBOTICS_OUTCOMES as ROBOTICS_OUTCOMES,
    robotics_attempts as robotics_attempts,
    robotics_summary as robotics_summary,
)
from ._robotics.worker import (
    ApolloRoboticsExecutionError as ApolloRoboticsExecutionError,
    ApolloRoboticsProtocolError as ApolloRoboticsProtocolError,
    _Worker as _Worker,
)
from .robotics_slots import SlotPool as SlotPool
from .robotics_worker import (
    check_episode as check_episode,
    check_robodojo_reset as check_robodojo_reset,
)

__all__ = [
    "ApolloDirectVLAAgent",
    "ApolloDirectVLAScorer",
    "ApolloRoboticsAgent",
    "ApolloRoboticsExecutionError",
    "ApolloRoboticsProtocolError",
    "ApolloRoboticsReplayAgent",
    "ApolloRoboticsReplayScorer",
    "ApolloRoboticsScorer",
    "DEFAULT_PLANNER_FREE_TIMEOUT_S",
    "DEFAULT_TIMEOUT_S",
    "EpisodeIdentityError",
    "OfficialExclusionEvidence",
    "ROBOTICS_OUTCOMES",
    "TERMINATE_GRACE_S",
    "expected_episode",
    "robotics_attempts",
    "robotics_summary",
    "unscored_score",
    "validate_config",
    "verified_episode",
]
