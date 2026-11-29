"""Legacy Harbor digest command and imports; implementation is harbor_single_file."""

import sys

from . import harbor_single_file

if __name__ == "__main__":
    harbor_single_file.main()
else:
    sys.modules[__name__ + ".podman"] = harbor_single_file.podman
    sys.modules[__name__] = harbor_single_file
