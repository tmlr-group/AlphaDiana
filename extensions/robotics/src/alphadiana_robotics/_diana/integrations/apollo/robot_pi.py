"""Published compatibility entry point; implementation belongs to the Apollo harness."""

import sys

from alphadiana.harness.apollo.robotics import robot_pi as _implementation

if __name__ == "__main__":
    raise SystemExit(_implementation.main())
else:
    sys.modules[__name__] = _implementation
