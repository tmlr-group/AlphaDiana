"""Own trusted, non-detaching evaluator tools without nesting macOS Seatbelt."""

from __future__ import annotations

import subprocess

import psutil
from alphacore import process as owned

SCHEMA = "alphadiana.ale-native-trusted.v1"


def run_owned(argv, *, control_root, input_text=None, timeout, check=True, **kwargs):
    """Register before releasing stdin; candidate isolation is owned separately.

    Only the immutable evaluator worker and official Rust gen/tester may use this
    helper. They never detach. Candidate programs must use NativePythonRunner.
    """
    root = owned.control_directory(control_root, create=True)
    process = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        **kwargs,
    )
    identity = None
    record = None
    try:
        identity = psutil.Process(process.pid)
        record = owned.register_process(root, identity, schema=SCHEMA)
        stdout, stderr = process.communicate(input_text, timeout=timeout)
        result = subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
        if check:
            result.check_returncode()
        return result
    finally:
        if identity is None:
            process.kill()
        else:
            owned.stop_process(identity)
        process.wait(timeout=5)
        if record is not None:
            record.unlink(missing_ok=True)
            owned.sync_directory(root)


def cleanup(control_root):
    return owned.cleanup_processes(control_root, schema=SCHEMA)
