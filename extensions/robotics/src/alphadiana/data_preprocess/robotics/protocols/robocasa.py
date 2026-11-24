"""Published RoboCasa campaign source identities."""
from alphacore.environments.robotics.sources import VERSIONS

ROBOCASA_REVISION = VERSIONS["robocasa"]


ROBOSUITE_REVISION = VERSIONS["robosuite"]


ISSUE613_ROBOCASA_REVISION = "921c9a5736a8d0ea5589657898aadcfa55a6a195"


SUPPORTED_ROBOCASA_REVISIONS = frozenset({ROBOCASA_REVISION, ISSUE613_ROBOCASA_REVISION})

