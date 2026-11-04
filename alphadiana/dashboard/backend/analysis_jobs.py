"""Compatibility alias for the canonical evaluation application service."""

import sys
from alphadiana.evaluation_service import analysis_jobs as _implementation

if __name__ == "__main__":
    _implementation._watch_parent()
    raise SystemExit(
        _implementation._run(_implementation.Path(sys.argv[1]).resolve(), sys.argv[2])
    )

sys.modules[__name__] = _implementation
