"""Historical import for the saved Bio run reader."""

import sys

from alphadiana.results.bio import locked_run

sys.modules[__name__] = locked_run
