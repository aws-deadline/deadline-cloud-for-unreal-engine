# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import json
import logging
import os
from unittest.mock import Mock, PropertyMock, patch

import jsonschema  # type: ignore
import pytest
from openjd.adaptor_runtime.app_handlers import RegexHandler

import deadline.unreal_adaptor.UnrealAdaptor.failures as failures_module
from deadline.unreal_adaptor.UnrealAdaptor import UnrealAdaptor
from deadline.unreal_adaptor.UnrealAdaptor.failures import (
    ClientFailure,
    FailureOrigin,
    FailureReason,
    InnermostFrame,
    UnrealExitedError,
    UnrealNotRunningError,
    UnrealReportedError,
    UnrealStartTimeoutError,
    classify_error_line,
    failure_details,
    parse_client_failure,
    update_classification,
)
from deadline.unreal_adaptor.UnrealClient.failure_marker import (
    FAILURE_MARKER,
    MAX_FRAMES,
    format_failure_marker,
)

# A frame in this package's real install location, which the sanitizer keeps.
OUR_FILE = os.path.abspath(failures_module.__file__)
CUSTOMER_FILE = "C:/Projects/SecretStudio/Content/Python/studio_pipeline.py"
UE_STDLIB_FILE = (
    "C:/Program Files/Epic Games/UE_5.4/Engine/Binaries/ThirdParty/Python3/Win64/Lib/ntpath.py"
)
POSIX_STDLIB_FILE = (
    "/opt/UE/Engine/Binaries/ThirdParty/Python3/Linux/lib/python3.11/json/decoder.py"
)
THIRD_PARTY_FILE = (
    "C:/Projects/SecretStudio/Intermediate/PipInstall/Lib/site-packages/pydantic/main.py"
)

OURS = ClientFailure(stack_trace="", innermost_frame=InnermostFrame.OURS)
OTHER = ClientFailure(stack_trace="", innermost_frame=InnermostFrame.OTHER)


def _payload(frames: list, exception_type: str = "ValueError") -> str:
    return json.dumps({"version": 1, "exception_type": exception_type, "frames": frames})


def _ue_line(text: str) -> str:
    return f"[2026.11.30-13.20.42:262][256]LogPython: {text}"


@pytest.fixture()
def init_data() -> dict:
    return {"project_path": "C:/LocalProjects/AWS_RND/AWS_RND.uproject"}


class TestClassifyErrorLine:
    @pytest.mark.parametrize(
        "line, client_failure, expected",
        [
            (
                _ue_line("Render Executor: Error: queue has 0 jobs"),
                OURS,
                (FailureOrigin.DCC, FailureReason.RENDER_EXECUTOR_ERROR),
            ),
            (
                _ue_line("Custom Step Executor: Error: script failed"),
                None,
                (FailureOrigin.DCC, FailureReason.CUSTOM_STEP_ERROR),
            ),
            (
                _ue_line("Error: Traceback (most recent call last):"),
                None,
                (FailureOrigin.UNKNOWN, FailureReason.PYTHON_ERROR),
            ),
            (
                _ue_line("Error: ValueError: bad value"),
                OURS,
                (FailureOrigin.ADAPTOR, FailureReason.PYTHON_ERROR),
            ),
            (
                _ue_line("Error: ValueError: bad value"),
                OTHER,
                (FailureOrigin.DCC, FailureReason.PYTHON_ERROR),
            ),
            (
                _ue_line("Error: FileNotFoundError: manifest"),
                ClientFailure("", InnermostFrame.OURS, "FileNotFoundError"),
                (FailureOrigin.ENVIRONMENT, FailureReason.PYTHON_ERROR),
            ),
            (
                "LogSomething: Exception: something broke",
                None,
                (FailureOrigin.UNKNOWN, FailureReason.EXCEPTION_LINE),
            ),
        ],
    )
    def test_classify_error_line(
        self, line: str, client_failure: ClientFailure | None, expected: tuple
    ) -> None:
        assert classify_error_line(line, client_failure) == expected


class TestUpdateClassification:
    def test_first_line_decides(self) -> None:
        current = update_classification(None, _ue_line("Error: Traceback"), OURS)
        assert current == (FailureOrigin.ADAPTOR, FailureReason.PYTHON_ERROR)

        # A later deliberate step handler error doesn't hide our bug.
        assert update_classification(
            current, _ue_line("Render Executor: Error: render failed"), OURS
        ) == (FailureOrigin.ADAPTOR, FailureReason.PYTHON_ERROR)

    def test_step_handler_error_replaces_unknown(self) -> None:
        # The custom step handler logs the caught traceback before its own error line.
        current = update_classification(None, _ue_line("Error: Traceback"), None)
        assert current == (FailureOrigin.UNKNOWN, FailureReason.PYTHON_ERROR)

        assert update_classification(
            current, _ue_line("Custom Step Executor: Error: script failed"), None
        ) == (FailureOrigin.DCC, FailureReason.CUSTOM_STEP_ERROR)

    def test_unknown_is_not_replaced_by_another_generic_line(self) -> None:
        current = (FailureOrigin.UNKNOWN, FailureReason.PYTHON_ERROR)

        assert update_classification(current, _ue_line("Error: ValueError: x"), OURS) == current


class TestParseClientFailure:
    def test_keeps_our_frames(self) -> None:
        result = parse_client_failure(_payload([[OUR_FILE, 42, "parse_client_failure"]]))

        assert result is not None
        assert result.innermost_frame == InnermostFrame.OURS
        assert result.stack_trace == (
            "Traceback (most recent call last):\n"
            '  File "deadline/unreal_adaptor/UnrealAdaptor/failures.py", line 42, in parse_client_failure\n'
            "ValueError"
        )

    def test_hides_other_frames(self) -> None:
        result = parse_client_failure(
            _payload([[OUR_FILE, 42, "parse_client_failure"], [CUSTOMER_FILE, 7, "studio_hook"]])
        )

        assert result is not None
        assert result.innermost_frame == InnermostFrame.OTHER
        assert '  File "<other>"' in result.stack_trace
        for leaked in ("SecretStudio", "studio_pipeline", "studio_hook", "Projects"):
            assert leaked not in result.stack_trace

    @pytest.mark.parametrize("library_file", [UE_STDLIB_FILE, POSIX_STDLIB_FILE, THIRD_PARTY_FILE])
    def test_library_frames_do_not_decide(self, library_file: str) -> None:
        # Our code passing bad input into the standard library or a dependency is our bug.
        result = parse_client_failure(
            _payload(
                [
                    [CUSTOMER_FILE, 3, "hook"],
                    [OUR_FILE, 42, "parse_client_failure"],
                    [library_file, 9, "f"],
                ]
            )
        )

        assert result is not None
        assert result.innermost_frame == InnermostFrame.OURS
        assert result.stack_trace.splitlines()[-2] == '  File "<library>"'
        for leaked in ("SecretStudio", "pydantic", "ntpath", "decoder"):
            assert leaked not in result.stack_trace

    def test_library_frames_called_from_customer_code(self) -> None:
        result = parse_client_failure(
            _payload(
                [
                    [OUR_FILE, 42, "parse_client_failure"],
                    [CUSTOMER_FILE, 3, "hook"],
                    [UE_STDLIB_FILE, 9, "f"],
                ]
            )
        )

        assert result is not None
        assert result.innermost_frame == InnermostFrame.OTHER

    def test_only_library_frames(self) -> None:
        result = parse_client_failure(_payload([["<frozen importlib._bootstrap>", 1, "f"]]))

        assert result is not None
        assert result.innermost_frame == InnermostFrame.NONE

    @pytest.mark.parametrize("exception_type", ["Has space", "x" * 101, "Error: injected", ""])
    def test_unexpected_exception_type_is_dropped(self, exception_type: str) -> None:
        result = parse_client_failure(
            _payload([[OUR_FILE, 1, "classify_error_line"]], exception_type)
        )

        assert result is not None
        assert result.stack_trace.endswith("\n<invalid>")

    def test_installed_worker_path_is_ours(self) -> None:
        worker_file = (
            "C:/ProgramData/Amazon/OpenJD/session-1/env/Lib/site-packages/"
            "deadline/unreal_adaptor/UnrealClient/unreal_client.py"
        )

        result = parse_client_failure(_payload([[worker_file, 12, "poll"]]))

        assert result is not None
        assert result.innermost_frame == InnermostFrame.OURS
        assert 'File "deadline/unreal_adaptor/UnrealClient/unreal_client.py", line 12, in poll' in (
            result.stack_trace
        )

    @pytest.mark.parametrize(
        "frame",
        [
            [OUR_FILE, 1, "C:/Users/bob/SecretStudio/shot_010"],
            [OUR_FILE, 1, "name with spaces"],
            [
                "C:/x/Lib/site-packages/deadline/Secret Studio/shot 010.py",
                1,
                "f",
            ],
        ],
    )
    def test_forged_frames_are_not_kept(self, frame: list) -> None:
        result = parse_client_failure(_payload([frame]))

        assert result is not None
        assert result.innermost_frame != InnermostFrame.OURS
        assert "Secret" not in result.stack_trace
        assert "bob" not in result.stack_trace
        assert "spaces" not in result.stack_trace

    @pytest.mark.parametrize(
        "frame",
        [
            # Path traversal out of our package
            ["C:/x/Lib/site-packages/deadline/../../../Users/bob/x.py", 1, "f"],
            # A customer package in the deadline namespace
            ["C:/x/Lib/site-packages/deadline/studio_tools/BobsShot.py", 1, "BobsShot"],
            # Our real file, with a function it doesn't define
            [OUR_FILE, 1, "BobsSecretFn"],
            # Trailing newline
            [OUR_FILE, 1, "parse_client_failure\n"],
            # Windows device name inside our package
            ["C:/x/Lib/site-packages/deadline/unreal_adaptor/NUL.py", 1, "<module>"],
            # A doubled separator in a path to a real file
            [
                "C:/x/Lib/site-packages/deadline/unreal_adaptor//UnrealAdaptor/failures.py",
                1,
                "parse_client_failure",
            ],
        ],
    )
    def test_frames_not_in_our_files_are_not_kept(self, frame: list) -> None:
        result = parse_client_failure(_payload([frame]))

        assert result is not None
        assert result.innermost_frame != InnermostFrame.OURS
        assert "Bob" not in result.stack_trace
        assert "bob" not in result.stack_trace
        assert "studio" not in result.stack_trace

    @pytest.mark.parametrize("lineno", [-1, True, 1.5, "12", 10**7])
    def test_invalid_line_number(self, lineno: object) -> None:
        assert parse_client_failure(_payload([[OUR_FILE, lineno, "classify_error_line"]])) is None

    @pytest.mark.parametrize(
        "payload",
        [
            '{"exception_type":"X","frames":[["a",Infinity,"f"]]}',
            '{"exception_type":"X","frames":[["a",NaN,"f"]]}',
            '{"a":' + "[" * 100000 + "]" * 100000 + "}",
            '{"exception_type":"X","frames":[' + '["a",1,"f"],' * 10000 + '["a",1,"f"]]}',
        ],
        # Short ids: pytest puts the test id in an environment variable, which Windows limits to
        # 32,767 characters.
        ids=["infinity", "nan", "deep_nesting", "oversized"],
    )
    def test_hostile_payload_never_raises(self, payload: str) -> None:
        assert parse_client_failure(payload) is None

    def test_trailing_newline_in_exception_type(self) -> None:
        result = parse_client_failure(
            _payload([[OUR_FILE, 1, "classify_error_line"]], "FileNotFoundError\n")
        )

        assert result is not None
        assert result.exception_type == "<invalid>"

    def test_keeps_synthetic_function_names(self) -> None:
        result = parse_client_failure(_payload([[OUR_FILE, 1, "<module>"]]))

        assert result is not None
        assert result.innermost_frame == InnermostFrame.OURS
        assert result.stack_trace.splitlines()[1].endswith("in <module>")

    def test_customer_folder_named_deadline_is_not_ours(self) -> None:
        result = parse_client_failure(
            _payload([["C:/Users/artist/deadline/unreal_adaptor/hack.py", 1, "f"]])
        )

        assert result is not None
        assert result.innermost_frame == InnermostFrame.OTHER

    def test_no_frames(self) -> None:
        result = parse_client_failure(_payload([]))

        assert result is not None
        assert result.innermost_frame == InnermostFrame.NONE

    def test_keeps_only_the_innermost_frames(self) -> None:
        frames = [[CUSTOMER_FILE, 1, "outer"]] + [
            [OUR_FILE, i, "classify_error_line"] for i in range(MAX_FRAMES)
        ]

        result = parse_client_failure(_payload(frames))

        assert result is not None
        assert result.stack_trace.count("  File ") == MAX_FRAMES
        assert "<other>" not in result.stack_trace

    @pytest.mark.parametrize(
        "payload",
        [
            "not json",
            "[]",
            json.dumps({"exception_type": "ValueError"}),
            json.dumps({"exception_type": 3, "frames": []}),
            json.dumps({"exception_type": "ValueError", "frames": "nope"}),
            _payload([["only", "two"]]),
            _payload([[OUR_FILE, "not a number", "f"]]),
            _payload([[3, 1, "f"]]),
        ],
    )
    def test_malformed_payload(self, payload: str) -> None:
        assert parse_client_failure(payload) is None

    def test_round_trip_with_marker(self) -> None:
        try:
            raise KeyError("customer secret")
        except KeyError as e:
            line = format_failure_marker(e)

        assert line.startswith(f"{FAILURE_MARKER} ")
        assert "customer secret" not in line
        result = parse_client_failure(line[len(FAILURE_MARKER) + 1 :])
        assert result is not None
        assert result.stack_trace.endswith("\nKeyError")


class TestFailureDetails:
    @pytest.mark.parametrize(
        "exc, origin, reason",
        [
            (UnrealExitedError("exited"), FailureOrigin.DCC, FailureReason.EXIT_NONZERO),
            (
                UnrealExitedError("exited", reason=FailureReason.EXITED_DURING_START),
                FailureOrigin.DCC,
                FailureReason.EXITED_DURING_START,
            ),
            (
                UnrealStartTimeoutError("timed out"),
                FailureOrigin.ENVIRONMENT,
                FailureReason.START_TIMEOUT,
            ),
            (
                UnrealNotRunningError("not running"),
                FailureOrigin.DCC,
                FailureReason.UNREAL_NOT_RUNNING,
            ),
            (
                jsonschema.exceptions.ValidationError("bad"),
                FailureOrigin.UNKNOWN,
                FailureReason.INVALID_JOB_DATA,
            ),
            (
                FileNotFoundError("UnrealEditor-Cmd"),
                FailureOrigin.ENVIRONMENT,
                FailureReason.OS_ERROR,
            ),
            (ValueError("bug"), FailureOrigin.ADAPTOR, FailureReason.ADAPTOR_EXCEPTION),
        ],
    )
    def test_failure_details(
        self, exc: Exception, origin: FailureOrigin, reason: FailureReason
    ) -> None:
        assert failure_details(exc) == {
            "failure_origin": origin.value,
            "failure_reason": reason.value,
        }

    def test_reported_error_with_client_failure(self) -> None:
        client_failure = ClientFailure(stack_trace="trace", innermost_frame=InnermostFrame.OURS)
        exc = UnrealReportedError(
            "Unreal Encountered an Error: x",
            origin=FailureOrigin.ADAPTOR,
            reason=FailureReason.PYTHON_ERROR,
            client_failure=client_failure,
        )

        assert failure_details(exc) == {
            "failure_origin": "adaptor",
            "failure_reason": "python_error",
            "dcc_stack_trace": "trace",
            "dcc_innermost_frame": "ours",
        }

    def test_typed_errors_keep_their_base_types(self) -> None:
        # Callers that catch RuntimeError or TimeoutError must keep working.
        assert isinstance(UnrealExitedError("x"), RuntimeError)
        assert isinstance(
            UnrealReportedError("x", FailureOrigin.DCC, FailureReason.PYTHON_ERROR), RuntimeError
        )
        assert isinstance(UnrealStartTimeoutError("x"), TimeoutError)


class TestAdaptorClassifiesUnrealOutput:
    @staticmethod
    def _emit(handler: RegexHandler, line: str) -> None:
        handler.emit(logging.LogRecord("unreal", logging.INFO, "", 0, line, None, None))

    def test_exception_in_our_client_code(self, init_data: dict) -> None:
        adaptor = UnrealAdaptor(init_data)
        handler = RegexHandler(adaptor._get_regex_callbacks())

        marker = f"{FAILURE_MARKER} {_payload([[OUR_FILE, 42, 'parse_client_failure']])}"
        self._emit(handler, _ue_line(marker))
        assert adaptor._exc_info is None

        self._emit(handler, _ue_line("Error: Traceback (most recent call last):"))
        self._emit(handler, _ue_line("Error: ValueError: bad value"))

        exc = adaptor._exc_info
        assert isinstance(exc, UnrealReportedError)
        assert (
            str(exc) == f"Unreal Encountered an Error: {_ue_line('Error: ValueError: bad value')}"
        )
        assert exc.failure_origin == FailureOrigin.ADAPTOR
        assert exc.failure_reason == FailureReason.PYTHON_ERROR
        assert exc.client_failure is not None
        assert "failures.py" in exc.client_failure.stack_trace

    def test_marker_with_exception_type_is_not_an_error_line(self, init_data: dict) -> None:
        adaptor = UnrealAdaptor(init_data)
        handler = RegexHandler(adaptor._get_regex_callbacks())

        marker = f"{FAILURE_MARKER} {_payload([[CUSTOMER_FILE, 1, 'f']], 'Exception')}"
        self._emit(handler, _ue_line(marker))

        assert adaptor._exc_info is None
        assert adaptor._client_failure is not None

    def test_first_error_line_decides_the_classification(self, init_data: dict) -> None:
        # A step handler reports a content problem, then raises, so Unreal prints a traceback
        # from our code. The failure is still the job's content.
        adaptor = UnrealAdaptor(init_data)
        handler = RegexHandler(adaptor._get_regex_callbacks())

        self._emit(handler, _ue_line("Render Executor: Error: Legacy partitioning keys found"))
        self._emit(
            handler,
            _ue_line(f"{FAILURE_MARKER} {_payload([[OUR_FILE, 1, 'classify_error_line']])}"),
        )
        self._emit(handler, _ue_line("Error: ValueError: Legacy partitioning keys found"))

        exc = adaptor._exc_info
        assert isinstance(exc, UnrealReportedError)
        assert exc.failure_origin == FailureOrigin.DCC
        assert exc.failure_reason == FailureReason.RENDER_EXECUTOR_ERROR

    def test_hostile_marker_does_not_raise_on_the_output_thread(self, init_data: dict) -> None:
        adaptor = UnrealAdaptor(init_data)
        handler = RegexHandler(adaptor._get_regex_callbacks())

        self._emit(
            handler,
            _ue_line(f'{FAILURE_MARKER} {{"exception_type":"X","frames":[["a",Infinity,"f"]]}}'),
        )

        assert adaptor._client_failure is None
        assert adaptor._exc_info is None

    def test_many_markers_on_one_line_is_fast(self) -> None:
        import time

        from deadline.unreal_adaptor.UnrealAdaptor.failures import CLIENT_FAILURE_RE

        line = f"{FAILURE_MARKER} {{" * 20000
        start = time.monotonic()
        CLIENT_FAILURE_RE.search(line)
        assert time.monotonic() - start < 0.5

    def test_unparseable_marker_is_ignored(self, init_data: dict) -> None:
        adaptor = UnrealAdaptor(init_data)
        handler = RegexHandler(adaptor._get_regex_callbacks())

        self._emit(handler, _ue_line(f"{FAILURE_MARKER} {{not json}}"))

        assert adaptor._client_failure is None
        assert adaptor._exc_info is None


class TestOnRunRecordsReportedErrors:
    @patch.object(UnrealAdaptor, "telemetry_client", new_callable=PropertyMock)
    @patch.object(UnrealAdaptor, "_unreal_is_running", new_callable=PropertyMock, return_value=True)
    # Other tests replace UnrealAdaptor._is_rendering on the class, so patch it here too.
    @patch.object(UnrealAdaptor, "_is_rendering", new_callable=PropertyMock, return_value=True)
    # The action queue is shared by all adaptors, so don't leave actions in it.
    @patch("deadline.unreal_adaptor.UnrealAdaptor.adaptor.ActionsQueue.enqueue_action")
    def test_error_line_during_render_is_recorded(
        self,
        _mock_enqueue: Mock,
        _mock_is_rendering: Mock,
        _mock_running: Mock,
        mock_telemetry_client: Mock,
        init_data: dict,
    ) -> None:
        # GIVEN Unreal printed an error line during the render
        adaptor = UnrealAdaptor(init_data)
        adaptor.data_validation = Mock()
        error = UnrealReportedError(
            "Unreal Encountered an Error: x",
            origin=FailureOrigin.DCC,
            reason=FailureReason.RENDER_EXECUTOR_ERROR,
        )
        adaptor._exc_info = error

        # WHEN
        with pytest.raises(UnrealReportedError) as exc_info:
            adaptor.on_run({"handler": "render"})

        # THEN the same exception fails the task, and is recorded first
        assert exc_info.value is error
        record = mock_telemetry_client.return_value.record_error_with_trace
        record.assert_called_once()
        assert record.call_args.kwargs["exception_scope"] == "on_run"
        assert record.call_args.kwargs["extra_details"]["failure_origin"] == "dcc"
        assert record.call_args.kwargs["extra_details"]["failure_reason"] == "render_executor_error"
