# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
Failure classification for adaptor error telemetry.

Most adaptor errors are raised by adaptor code, but many of them only report that Unreal failed:
the Unreal process exited with a non-zero code, or printed an error line while loading the
customer's project. Each error event carries a ``failure_origin`` and a ``failure_reason`` so
those can be told apart from bugs in the adaptor. All values are fixed enums. No exception
message or Unreal output text is added to telemetry.
"""

from __future__ import annotations

import builtins
import functools
import json
import logging
import os
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

import jsonschema

from ..UnrealClient.failure_marker import FAILURE_MARKER, MAX_FIELD_LENGTH, MAX_FRAMES

logger = logging.getLogger(__name__)


class FailureOrigin(str, Enum):
    """Where a failure most likely comes from."""

    ADAPTOR = "adaptor"
    """Adaptor or UnrealClient code failed."""

    DCC = "dcc"
    """Unreal failed, typically on the job's content or project."""

    ENVIRONMENT = "environment"
    """The worker host or its setup failed, such as a missing executable or a start timeout."""

    UNKNOWN = "unknown"
    """Not enough information to tell."""


class FailureReason(str, Enum):
    """What kind of failure occurred."""

    EXIT_NONZERO = "exit_nonzero"
    EXITED_DURING_START = "exited_during_start"
    START_TIMEOUT = "start_timeout"
    UNREAL_NOT_RUNNING = "unreal_not_running"
    RENDER_EXECUTOR_ERROR = "render_executor_error"
    CUSTOM_STEP_ERROR = "custom_step_error"
    PYTHON_ERROR = "python_error"
    EXCEPTION_LINE = "exception_line"
    INVALID_JOB_DATA = "invalid_job_data"
    OS_ERROR = "os_error"
    ADAPTOR_EXCEPTION = "adaptor_exception"


class InnermostFrame(str, Enum):
    """Whose code the innermost frame of an exception raised inside Unreal belongs to."""

    OURS = "ours"
    OTHER = "other"
    NONE = "none"


@dataclass(frozen=True)
class ClientFailure:
    """A sanitized exception reported by the UnrealClient from inside the Unreal process."""

    stack_trace: str
    innermost_frame: InnermostFrame
    exception_type: str = ""


class UnrealFailure:
    """
    Mixin for adaptor exceptions that carry a failure classification.

    The classification is stored on the instance so one exception type can describe several
    reasons, and so it survives the exception being stored and raised later.
    """

    failure_origin: FailureOrigin = FailureOrigin.UNKNOWN
    failure_reason: FailureReason = FailureReason.ADAPTOR_EXCEPTION
    client_failure: Optional[ClientFailure] = None

    def _set_failure(
        self,
        origin: Optional[FailureOrigin] = None,
        reason: Optional[FailureReason] = None,
        client_failure: Optional[ClientFailure] = None,
    ) -> None:
        if origin is not None:
            self.failure_origin = origin
        if reason is not None:
            self.failure_reason = reason
        self.client_failure = client_failure


class UnrealExitedError(UnrealFailure, RuntimeError):
    """Unreal exited before the adaptor finished with it."""

    failure_origin = FailureOrigin.DCC
    failure_reason = FailureReason.EXIT_NONZERO

    def __init__(self, message: str, reason: FailureReason = FailureReason.EXIT_NONZERO) -> None:
        super().__init__(message)
        self._set_failure(reason=reason)


class UnrealReportedError(UnrealFailure, RuntimeError):
    """Unreal printed an error line that the step handler's error pattern matched."""

    def __init__(
        self,
        message: str,
        origin: FailureOrigin,
        reason: FailureReason,
        client_failure: Optional[ClientFailure] = None,
    ) -> None:
        super().__init__(message)
        self._set_failure(origin=origin, reason=reason, client_failure=client_failure)


class UnrealStartTimeoutError(UnrealFailure, TimeoutError):
    """Unreal did not finish starting before the start timeout."""

    failure_origin = FailureOrigin.ENVIRONMENT
    failure_reason = FailureReason.START_TIMEOUT


class UnrealNotRunningError(UnrealFailure, Exception):
    """Error that is raised when attempting to use Unreal while it is not running"""

    failure_origin = FailureOrigin.DCC
    failure_reason = FailureReason.UNREAL_NOT_RUNNING


# Error lines our own step handlers print deliberately when the job's content can't be rendered,
# such as a queue with no jobs or a level sequence that failed to load. Checked before the
# generic patterns because these lines can also contain "Exception:".
_DCC_ERROR_MARKERS = (
    ("Render Executor: Error:", FailureReason.RENDER_EXECUTOR_ERROR),
    ("Custom Step Executor: Error:", FailureReason.CUSTOM_STEP_ERROR),
)


_DCC_ERROR_REASONS = frozenset(reason for _, reason in _DCC_ERROR_MARKERS)


def classify_error_line(
    line: str, client_failure: Optional[ClientFailure]
) -> tuple[FailureOrigin, FailureReason]:
    """
    Classify an Unreal output line that matched a step handler's error pattern.

    :param line: The matched line.
    :param client_failure: The exception the UnrealClient last reported, if any.
    """
    for marker, reason in _DCC_ERROR_MARKERS:
        if marker in line:
            return FailureOrigin.DCC, reason

    reason = (
        FailureReason.PYTHON_ERROR if "LogPython: Error:" in line else FailureReason.EXCEPTION_LINE
    )

    if client_failure is None or client_failure.innermost_frame == InnermostFrame.NONE:
        return FailureOrigin.UNKNOWN, reason
    if client_failure.innermost_frame == InnermostFrame.OURS:
        if _is_os_error_type(client_failure.exception_type):
            # Same as an OSError raised in the adaptor process, e.g. a missing input file.
            return FailureOrigin.ENVIRONMENT, reason
        return FailureOrigin.ADAPTOR, reason
    return FailureOrigin.DCC, reason


def update_classification(
    current: Optional[tuple[FailureOrigin, FailureReason]],
    line: str,
    client_failure: Optional[ClientFailure],
) -> tuple[FailureOrigin, FailureReason]:
    """
    Classify a matched Unreal error line, given the classification of earlier lines.

    The first line normally decides, so the traceback Unreal prints after a deliberate step
    handler error doesn't reclassify it. The one exception: a deliberate step handler error that
    follows lines we couldn't attribute, such as the traceback a step handler logs just before
    its own error line, replaces an ``unknown`` classification.
    """
    new = classify_error_line(line, client_failure)
    if current is None:
        return new
    if current[0] == FailureOrigin.UNKNOWN and new[1] in _DCC_ERROR_REASONS:
        return new
    return current


def _sanitize_path(filepath: str) -> str:
    """Sanitize a frame's file path with the deadline-cloud telemetry sanitizer."""
    try:
        from deadline.client.api._stack_trace_sanitizer import _sanitize_path as sanitize
    except ImportError:  # pragma: no cover - deadline-cloud without the sanitizer
        # Without it no frame can be recognized as ours, so every client exception would be
        # classified as "dcc". Warn so that shows up in the task log.
        logger.warning("deadline-cloud stack trace sanitizer unavailable; frames not classified")
        return os.path.basename(filepath.replace("\\", "/"))
    return sanitize(filepath)


# Frames in Python's standard library or an installed package, inside Unreal's embedded Python.
# They don't say whose code failed, so classification uses the next frame out. Matched on the raw
# path because these files are installed for Unreal's Python, not the adaptor's.
_LIBRARY_PATH_RE = re.compile(
    r"/(?:site-packages|dist-packages)/"  # installed packages
    r"|/[Ll]ib(?:64)?/[Pp]ython\d+(?:\.\d+)?/"  # POSIX standard library
    r"|/Python3/[^/]+/Lib/"  # Unreal's bundled Python, e.g. Engine/Binaries/ThirdParty/Python3/Win64/Lib
)


def _is_library_path(filepath: str) -> bool:
    return filepath.startswith("<") or bool(_LIBRARY_PATH_RE.search(filepath.replace("\\", "/")))


def _is_os_error_type(exception_type: str) -> bool:
    # Same rule as an OSError raised in the adaptor process. Only built-in types can be checked by
    # name; other OSError subclasses raised inside Unreal are classified by their frames.
    cls = getattr(builtins, exception_type, None)
    return isinstance(cls, type) and issubclass(cls, OSError)


# The marker line is read from Unreal's output, so any script running in Unreal could print one.
# A frame only counts as ours when it names a file that is really part of this installed package,
# and a function defined in it. Everything else is someone else's frame and its text is dropped.
_OUR_PACKAGE_PREFIXES = tuple(
    f"deadline/{name}/"
    for name in ("unreal_adaptor", "unreal_logger", "unreal_cmd_utils", "unreal_perforce_utils")
)
# The directory that contains this installation's "deadline" package directory.
_OUR_PACKAGE_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
_OUR_PATH_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_/-]{0,199}\.py")
_SYNTHETIC_FUNCTION_NAMES = frozenset(
    ("<module>", "<lambda>", "<listcomp>", "<dictcomp>", "<setcomp>", "<genexpr>")
)
_DEF_RE = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
MAX_LINE_NUMBER = 1_000_000
# Larger than any marker the UnrealClient prints (MAX_FRAMES frames of MAX_FIELD_LENGTH fields).
MAX_PAYLOAD_LENGTH = 64 * 1024

# Matches a marker line in Unreal's output; group 1 is the JSON payload.
# Unreal's log prefix has no "{", so "[^{]*" keeps matching linear on lines with many markers.
CLIENT_FAILURE_RE = re.compile(f"^[^{{]*{FAILURE_MARKER} (\\{{.*\\}})\\s*$")

# Exception type names are emitted like deadline-cloud's sanitizer does, but the marker line is
# read from Unreal's output, so anything that isn't a plain qualified name is dropped.
_QUALNAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,99}")


@functools.lru_cache(maxsize=1)
def _our_files() -> frozenset[str]:
    """The package-relative paths of every Python file in our installed packages."""
    files: set[str] = set()
    for prefix in _OUR_PACKAGE_PREFIXES:
        top = os.path.join(_OUR_PACKAGE_ROOT, prefix)
        for dirpath, _, filenames in os.walk(top):
            rel_dir = os.path.relpath(dirpath, _OUR_PACKAGE_ROOT).replace(os.sep, "/")
            files.update(f"{rel_dir}/{name}" for name in filenames if name.endswith(".py"))
    return frozenset(files)


@functools.lru_cache(maxsize=256)
def _our_function_names(sanitized_path: str) -> Optional[frozenset[str]]:
    """
    Return the functions defined in one of our files, or None if the path isn't one of our files.
    """
    if not _OUR_PATH_RE.fullmatch(sanitized_path):  # no "..", spaces or other characters
        return None
    # Only ever open files found by listing our own package directories.
    if sanitized_path not in _our_files():
        return None
    try:
        with open(os.path.join(_OUR_PACKAGE_ROOT, sanitized_path), encoding="utf-8") as f:
            source = f.read()
    except (OSError, ValueError):
        return None
    return frozenset(_DEF_RE.findall(source)) | _SYNTHETIC_FUNCTION_NAMES


def _is_our_frame(sanitized_path: str, name: str) -> bool:
    names = _our_function_names(sanitized_path)
    return names is not None and name in names


def _valid_line_number(lineno: Any) -> bool:
    return type(lineno) is int and 0 <= lineno <= MAX_LINE_NUMBER


def parse_client_failure(payload: str) -> Optional[ClientFailure]:
    """
    Parse and sanitize the JSON payload of a failure marker line printed by the UnrealClient.

    Frames in this package's own files keep their package-relative path, line number and function
    name. Standard library and installed package frames are reduced to ``<library>`` and every
    other frame to ``<other>``, since it may come from the customer's project or pipeline scripts.
    The innermost frame that isn't a library frame decides ``innermost_frame``.
    Returns None if the payload is malformed. Never raises, since it runs on the thread that reads
    Unreal's output.
    """
    try:
        return _parse_client_failure(payload)
    except Exception:
        return None


def _parse_client_failure(payload: str) -> Optional[ClientFailure]:
    if len(payload) > MAX_PAYLOAD_LENGTH:
        return None
    data: Any = json.loads(payload)
    if not isinstance(data, dict):
        return None
    exception_type = data.get("exception_type")
    frames = data.get("frames")
    if not isinstance(exception_type, str) or not isinstance(frames, list):
        return None

    lines = ["Traceback (most recent call last):"]
    innermost = InnermostFrame.NONE
    for frame in frames[-MAX_FRAMES:]:
        if not isinstance(frame, list) or len(frame) != 3:
            return None
        filename, lineno, name = frame
        if not isinstance(filename, str) or not isinstance(name, str):
            return None
        if not _valid_line_number(lineno):
            return None
        filename = filename[-MAX_FIELD_LENGTH:]
        safe_path = _sanitize_path(filename)
        if _is_our_frame(safe_path, name):
            lines.append(f'  File "{safe_path}", line {lineno}, in {name}')
            innermost = InnermostFrame.OURS
        elif safe_path.startswith("openjd/") or _is_library_path(filename):
            lines.append('  File "<library>"')
        else:
            lines.append('  File "<other>"')
            innermost = InnermostFrame.OTHER

    if not _QUALNAME_RE.fullmatch(exception_type):
        exception_type = "<invalid>"
    lines.append(exception_type)
    return ClientFailure(
        stack_trace="\n".join(lines), innermost_frame=innermost, exception_type=exception_type
    )


def failure_details(exc: BaseException) -> dict[str, str]:
    """Return the failure classification telemetry fields for an exception."""
    if isinstance(exc, UnrealFailure):
        details = {
            "failure_origin": exc.failure_origin.value,
            "failure_reason": exc.failure_reason.value,
        }
        if exc.client_failure is not None:
            details["dcc_stack_trace"] = exc.client_failure.stack_trace
            details["dcc_innermost_frame"] = exc.client_failure.innermost_frame.value
        return details

    if isinstance(exc, jsonschema.exceptions.ValidationError):
        origin, reason = FailureOrigin.UNKNOWN, FailureReason.INVALID_JOB_DATA
    elif isinstance(exc, OSError):
        origin, reason = FailureOrigin.ENVIRONMENT, FailureReason.OS_ERROR
    else:
        origin, reason = FailureOrigin.ADAPTOR, FailureReason.ADAPTOR_EXCEPTION
    return {"failure_origin": origin.value, "failure_reason": reason.value}
