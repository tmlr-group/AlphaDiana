"""Discovering the optional subject never imports its solver dependency."""

import subprocess
import sys


def test_adapter_import_has_no_apollo_or_hebe_dependency():
    code = '''
import importlib.abc
import sys
class Forbid(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in {"alphaapollo", "alphahebe"}:
            raise AssertionError("optional dependency imported: " + fullname)
sys.meta_path.insert(0, Forbid())
from alphadiana.integrations.apollo.adapter import ApolloAgent
from alphadiana.workflows.setup.components import AgentRegistry
assert AgentRegistry.get("apollo") is ApolloAgent
'''
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
