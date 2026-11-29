"""Compatibility import for the SkyDiscover prepared-catalog API."""

import sys

from ..skydiscover import catalog

sys.modules[__name__] = catalog
