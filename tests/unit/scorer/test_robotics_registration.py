"""Robotics scorer discovery must not register or initialize subject agents."""

import subprocess
import sys


def test_robotics_scorers_load_without_subject_agents():
    code = """
import importlib.abc
import sys
class Guard(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in {
            'alphadiana.harness.apollo.agent',
            'alphadiana.harness.apollo.robotics.agent',
            'alphadiana.harness.apollo.robotics.robot_pi',
            'alphadiana.integrations.apollo.robotics',
        } or fullname.startswith('alphaapollo'):
            raise AssertionError('Scorer discovery loaded a subject: ' + fullname)
sys.meta_path.insert(0, Guard())
from alphadiana.harness.registry import AgentRegistry
from alphadiana.scorer.registry import ScorerRegistry
from alphadiana_robotics.registration import load_scorers
load_scorers()
assert not AgentRegistry._registry
for name in ('apollo_robotics_episode', 'apollo_direct_vla_episode',
             'apollo_robotics_replay_episode'):
    assert ScorerRegistry.get(name).__module__ == 'alphadiana.scorer.robotics'
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", code], check=True, timeout=30)
