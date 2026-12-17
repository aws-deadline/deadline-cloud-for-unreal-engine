# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import json
from unittest.mock import patch

from deadline.unreal_adaptor.UnrealClient.failure_marker import (
    FAILURE_MARKER,
    MAX_FIELD_LENGTH,
    MAX_FRAMES,
    format_failure_marker,
    report_failure,
)


def _raise_nested(depth: int) -> None:
    if depth == 0:
        raise RuntimeError("secret message")
    _raise_nested(depth - 1)


def _payload(line: str) -> dict:
    assert line.startswith(f"{FAILURE_MARKER} ")
    return json.loads(line[len(FAILURE_MARKER) + 1 :])


def test_format_failure_marker_has_type_and_frames_only() -> None:
    try:
        _raise_nested(0)
    except RuntimeError as e:
        line = format_failure_marker(e)

    payload = _payload(line)
    assert "\n" not in line
    assert "secret message" not in line
    assert payload["version"] == 1
    assert payload["exception_type"] == "RuntimeError"
    assert payload["frames"][-1][2] == "_raise_nested"


def test_format_failure_marker_keeps_innermost_frames() -> None:
    try:
        _raise_nested(MAX_FRAMES + 5)
    except RuntimeError as e:
        payload = _payload(format_failure_marker(e))

    assert len(payload["frames"]) == MAX_FRAMES
    assert all(frame[2] == "_raise_nested" for frame in payload["frames"])


def test_format_failure_marker_truncates_long_fields() -> None:
    error_type = type("E" * (MAX_FIELD_LENGTH + 10), (Exception,), {})
    try:
        raise error_type()
    except Exception as e:
        payload = _payload(format_failure_marker(e))

    assert len(payload["exception_type"]) == MAX_FIELD_LENGTH


def test_report_failure_never_raises() -> None:
    with patch(
        "deadline.unreal_adaptor.UnrealClient.failure_marker.format_failure_marker",
        side_effect=Exception("boom"),
    ):
        report_failure(ValueError("x"))
