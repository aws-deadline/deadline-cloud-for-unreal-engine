# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Report an exception raised inside the Unreal process to the adaptor.

The UnrealClient runs inside Unreal's embedded Python, so the adaptor only sees what Unreal
prints. When an exception escapes UnrealClient code, this module prints a single marker line
with the exception type and its raw frames, which the adaptor parses, sanitizes and attaches
to its error telemetry. The exception message and source lines are never included.

This module only uses the standard library so it can be imported before anything else in
unreal_client.py, including when importing the rest of the client fails.
"""

from __future__ import annotations

import json
import sys
import traceback

FAILURE_MARKER = "DEADLINE_UNREAL_CLIENT_FAILURE"

# Bound the size of the marker line. The innermost frames are the ones that identify where the
# exception came from, so the outermost frames are dropped first.
MAX_FRAMES = 30
MAX_FIELD_LENGTH = 300


def _truncate(value: str) -> str:
    return value[-MAX_FIELD_LENGTH:]


def format_failure_marker(exc: BaseException) -> str:
    """Format the marker line for an exception that was raised and caught."""
    frames = traceback.extract_tb(exc.__traceback__)[-MAX_FRAMES:]
    payload = {
        "version": 1,
        "exception_type": _truncate(type(exc).__qualname__),
        "frames": [
            [_truncate(frame.filename), frame.lineno or 0, _truncate(frame.name)]
            for frame in frames
        ],
    }
    return f"{FAILURE_MARKER} {json.dumps(payload, separators=(',', ':'))}"


def report_failure(exc: BaseException) -> None:
    """
    Print the marker line for an exception. Never raises, so callers can re-raise the original
    exception unchanged.
    """
    try:
        # print() to stdout, not the unreal_logger: an error-level log line would match the step
        # handlers' error patterns, and this must work even when the logger can't be imported.
        print(format_failure_marker(exc), file=sys.stdout, flush=True)
    except Exception:
        # Reporting is best effort. The caller re-raises the original exception, which must not
        # be replaced by a failure to report it.
        pass
