"""Saved robotics summaries work without any subject or scoring runtime."""

import subprocess
import sys


def test_robotics_summary_is_offline_and_preserves_records():
    code = """
import copy
import importlib.abc
import sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(('alphadiana.harness', 'alphadiana.scorer',
                                'alphadiana.integrations', 'alphaapollo')):
            raise AssertionError('Offline summary loaded a runtime: ' + fullname)
sys.meta_path.insert(0, Guard())
from alphadiana.results.inspection.robotics import robotics_summary
records = []
before = copy.deepcopy(records)
summary = robotics_summary(records)
assert summary['primary']['valid'] == 0
assert records == before
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", code], check=True, timeout=30)
