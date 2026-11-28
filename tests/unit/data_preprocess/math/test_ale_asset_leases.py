"""ALE asset leases remain atomic when cyclic GC runs inside a critical section."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

CHILD = r"""
import faulthandler
import gc
import sys
import tempfile
import threading
import weakref
from pathlib import Path

from alphadiana.data_preprocess.math import ale_bench as assets

assert Path(assets.__file__).resolve().is_relative_to(Path(sys.argv[2]).resolve())
faulthandler.dump_traceback_later(3)
gc.disable()
unraisable = []
sys.unraisablehook = unraisable.append
scenario = sys.argv[1]
content = ((('image.png',), b'public-only-image'),)
path = Path(assets._public_asset_path('lease', 'a' * 64))
assets._materialize_public_files(str(path), content)

class Owner:
    pass

def doomed(directory):
    owner = Owner()
    owner.cycle = owner
    finalize = weakref.finalize(owner, assets._acquire_public_asset_lease([str(directory)]))
    return finalize

old = doomed(path)
assert old.alive
triggered = False

def collect():
    global triggered
    if not triggered:
        triggered = True
        gc.collect()
        assert not old.alive

real_is_dir = Path.is_dir
real_get = dict.get

if scenario in {'is_dir', 'refcount', 'thread'}:
    thread = None
    entered = threading.Event()
    acquired = threading.Event()
    thread_releases = []
    def other_acquire():
        entered.set()
        thread_releases.append(assets._acquire_public_asset_lease([str(path)]))
        acquired.set()
    def checking(self):
        global thread
        result = real_is_dir(self)
        if self == path and not triggered:
            collect()
            if scenario == 'thread':
                thread = threading.Thread(target=other_acquire)
                thread.start()
                assert entered.wait(1)
                assert not acquired.wait(.05)
        return result
    class References(dict):
        def get(self, key, default=None):
            result = real_get(self, key, default)
            if key == path:
                collect()
            return result
    if scenario == 'refcount':
        assets._PUBLIC_ASSET_REFERENCES = References(assets._PUBLIC_ASSET_REFERENCES)
    else:
        Path.is_dir = checking
    release = assets._acquire_public_asset_lease([str(path)])
    assert triggered and not old.alive
    assert path.is_dir() and (path / 'image.png').read_bytes() == b'public-only-image'
    assert path in assets._PUBLIC_ASSET_DIRECTORIES
    if thread is not None:
        thread.join(2)
        assert not thread.is_alive() and acquired.is_set()
        assert assets._PUBLIC_ASSET_REFERENCES[path] == 2
        thread_releases[0]()
    assert assets._PUBLIC_ASSET_REFERENCES[path] == 1
    release()
    release()
    assert not path.exists()
    assert path not in assets._PUBLIC_ASSET_REFERENCES
    assert path not in assets._PUBLIC_ASSET_DIRECTORIES
elif scenario == 'materialize':
    survivor = assets._acquire_public_asset_lease([str(path)])
    validate = assets._validate_materialized_files
    def validating(directory, expected):
        collect()
        # A finalizer cannot mutate the transaction being validated.
        assert assets._PUBLIC_ASSET_REFERENCES[path] == 2
        validate(directory, expected)
    assets._validate_materialized_files = validating
    assets._materialize_public_files(str(path), content)
    assert assets._PUBLIC_ASSET_REFERENCES[path] == 1
    assert (path / 'image.png').read_bytes() == b'public-only-image'
    survivor()
    assert not path.exists()
elif scenario == 'exception':
    def failing(self):
        if self == path:
            collect()
            raise OSError('controlled path failure')
        return real_is_dir(self)
    Path.is_dir = failing
    try:
        assets._acquire_public_asset_lease([str(path)])
    except OSError as exc:
        assert str(exc) == 'controlled path failure'
    else:
        raise AssertionError('missing controlled error')
    Path.is_dir = real_is_dir
    assert not path.exists()
    assets._materialize_public_files(str(path), content)
    release = assets._acquire_public_asset_lease([str(path)])
    assert path.is_dir() and assets._PUBLIC_ASSET_REFERENCES[path] == 1
    release()
    assert not path.exists()
elif scenario == 'cleanup':
    class Directories(set):
        def __iter__(self):
            collect()
            return super().__iter__()
    assets._PUBLIC_ASSET_DIRECTORIES = Directories(assets._PUBLIC_ASSET_DIRECTORIES)
    assets.cleanup_public_asset_directories()
    assert triggered and not old.alive
    assert not path.exists()
    assert not assets._PUBLIC_ASSET_REFERENCES
    assert not assets._PUBLIC_ASSET_DIRECTORIES
elif scenario == 'drain':
    second_path = Path(assets._public_asset_path('second', 'b' * 64))
    assets._materialize_public_files(str(second_path), content)
    second_owner = Owner()
    second_owner.cycle = second_owner
    second = weakref.finalize(second_owner, assets._acquire_public_asset_lease([str(second_path)]))
    def checking(self):
        result = real_is_dir(self)
        if self == path:
            collect()
        return result
    class References(dict):
        def get(self, key, default=None):
            global second_owner
            result = real_get(self, key, default)
            # During drain, the completed acquire has raised this count to two.
            if key == path and result == 2 and second_owner is not None:
                second_owner = None
                gc.collect()
                assert not second.alive
            return result
    Path.is_dir = checking
    assets._PUBLIC_ASSET_REFERENCES = References(assets._PUBLIC_ASSET_REFERENCES)
    release = assets._acquire_public_asset_lease([str(path)])
    assert not second.alive and not second_path.exists()
    assert path.is_dir() and assets._PUBLIC_ASSET_REFERENCES[path] == 1
    release()
    assert not path.exists()
else:
    raise AssertionError(scenario)

assert not unraisable, unraisable
assets.cleanup_public_asset_directories()
faulthandler.cancel_dump_traceback_later()
print('passed', scenario)
"""


@pytest.mark.parametrize(
    "scenario",
    ["is_dir", "refcount", "thread", "materialize", "exception", "cleanup", "drain"],
)
def test_public_asset_lease_survives_reentrant_gc(scenario):
    root = Path(__file__).resolve().parents[4]
    completed = subprocess.run(
        [sys.executable, "-B", "-c", CHILD, scenario, str(root)],
        cwd=root,
        text=True,
        capture_output=True,
        timeout=8,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout.strip() == f"passed {scenario}"
    assert completed.stderr == ""
