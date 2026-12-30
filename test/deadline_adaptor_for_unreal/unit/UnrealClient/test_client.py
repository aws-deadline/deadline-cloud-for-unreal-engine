# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import os
import sys
import threading
import pytest
from unittest.mock import Mock, patch

from openjd.adaptor_runtime.application_ipc import ActionsQueue, AdaptorServer
from openjd.adaptor_runtime_client import Action

from deadline.unreal_adaptor.UnrealClient import unreal_client as unreal_client_module
from deadline.unreal_adaptor.UnrealClient.unreal_client import UnrealClient, main


class UnrealPackageMock(Mock):

    def log(self, message: str) -> None:
        print(message)


sys.modules["unreal"] = UnrealPackageMock()


class TestUnrealClient:
    @patch("deadline.unreal_adaptor.UnrealClient.unreal_client.ClientInterface")
    def test_unreal_client(self, mock_client_interface: Mock) -> None:
        """Tests that the unreal client can initialize, set a renderer and close"""

        client = UnrealClient(socket_path=str(999))
        client.set_handler(handler_dict=dict(handler="render"))
        client.close()

    def test_main_performs_actions_from_the_adaptor_server(self) -> None:
        """Tests that main connects to a running AdaptorServer and performs its actions"""
        # GIVEN
        actions_queue = ActionsQueue()
        actions_queue.enqueue_action(Action("client_loaded"))
        server = AdaptorServer(actions_queue, Mock())
        server_thread = threading.Thread(target=server.serve_forever)
        server_thread.start()

        try:
            with (
                patch.dict(os.environ, {"UNREAL_ADAPTOR_SOCKET_PATH": server.server_path}),
                patch.object(unreal_client_module, "unreal_client", None),
                patch.object(unreal_client_module, "client_handler", None),
                patch.object(UnrealClient, "client_loaded") as mock_client_loaded,
            ):
                # WHEN
                main()
                client = unreal_client_module.unreal_client
                assert client is not None
                client.poll()

                # THEN
                mock_client_loaded.assert_called_once()
                assert len(actions_queue) == 0
        finally:
            server.shutdown()
            server_thread.join()

    @patch.dict(os.environ, {}, clear=True)
    @patch("deadline.unreal_adaptor.UnrealClient.unreal_client.UnrealClient.poll")
    def test_main_no_server_socket(self, mock_poll: Mock) -> None:
        """Tests that the main method raises an OSError if no server socket is found"""
        # WHEN
        with pytest.raises(OSError) as exc_info:
            main()

        # THEN
        assert str(exc_info.value) == (
            "UnrealClient cannot connect to the Adaptor because the environment variable "
            "UNREAL_ADAPTOR_SOCKET_PATH does not exist"
        )
        mock_poll.assert_not_called()


class TestUnrealClientFailureReporting:
    @patch("deadline.unreal_adaptor.UnrealClient.unreal_client.ClientInterface._perform_action")
    def test_perform_action_reports_and_reraises(
        self, mock_perform_action: Mock, capsys: pytest.CaptureFixture
    ) -> None:
        """An exception escaping an action is reported to the adaptor, then re-raised as is."""
        from deadline.unreal_adaptor.UnrealClient.failure_marker import FAILURE_MARKER

        # GIVEN
        error = ValueError("customer secret")
        mock_perform_action.side_effect = error
        client = UnrealClient(socket_path=str(999))

        # WHEN
        with pytest.raises(ValueError) as exc_info:
            client._perform_action(Mock())

        # THEN
        assert exc_info.value is error
        out = capsys.readouterr().out
        assert f"{FAILURE_MARKER} " in out
        assert '"exception_type":"ValueError"' in out
        assert "customer secret" not in out

    @patch("deadline.unreal_adaptor.UnrealClient.unreal_client.ClientInterface._perform_action")
    def test_perform_action_success_reports_nothing(
        self, mock_perform_action: Mock, capsys: pytest.CaptureFixture
    ) -> None:
        from deadline.unreal_adaptor.UnrealClient.failure_marker import FAILURE_MARKER

        client = UnrealClient(socket_path=str(999))

        client._perform_action(Mock())

        mock_perform_action.assert_called_once()
        assert FAILURE_MARKER not in capsys.readouterr().out
