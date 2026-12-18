# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import os
import sys
from http import HTTPStatus

from typing import Optional

if "PYTHONPATH" in os.environ:
    for p in os.environ["PYTHONPATH"].split(os.pathsep):
        print(f"Adding PYTHONPATH {p} to sys.path")
        if p not in sys.path:
            sys.path.insert(0, p.replace("\\", "/"))


def add_deadline_parent_to_path():
    # When running e2e tests in development mode we can use the source version of unreal_client.py
    # Ensure that we can load the relative modules

    # Get the directory of the current module
    current_dir = os.path.dirname(os.path.abspath(__file__))

    # Go up 3 folders
    parent_dir = current_dir
    for _ in range(3):
        parent_dir = os.path.dirname(parent_dir)

    # Check if the parent directory contains a 'deadline' subfolder
    if os.path.isdir(os.path.join(parent_dir, "deadline")):
        # Add the parent directory to sys.path if not already there
        if parent_dir not in sys.path:
            sys.path.append(parent_dir)
            return True

    return False


added = add_deadline_parent_to_path()
if added:
    print("Added deadline parent directory to sys.path")

from deadline.unreal_adaptor.UnrealClient.plugin_pywin32 import (  # noqa: E402
    find_matching_pywin32,
    prefer_plugin_pywin32,
)

# Must run before anything imports pywin32 (openjd.adaptor_runtime_client below does),
# because a pywin32 module that is already loaded can't be swapped.
prefer_plugin_pywin32(sys.path)
pywin32_folder = find_matching_pywin32(sys.path)
if pywin32_folder:
    print(f"Using pywin32 from {pywin32_folder}")
else:
    print(
        "WARNING: The pywin32 on sys.path is missing or not built for Python "
        f"{sys.version_info[0]}.{sys.version_info[1]}, so importing win32file will fail. "
        "Reinstall the Deadline Cloud plugin for this engine: scripts/build_plugin.py "
        "installs its libraries with the engine's Python."
    )

for p in sys.path:
    print(f"sys.path has element {p}")

from deadline.unreal_adaptor.UnrealClient.failure_marker import report_failure  # noqa: E402

try:
    from deadline.unreal_logger import get_logger

    from openjd.adaptor_runtime_client.action import Action
    from openjd.adaptor_runtime_client.win_client_interface import WinClientInterface
    from deadline.unreal_adaptor.UnrealClient.step_handlers.base_step_handler import (
        BaseStepHandler,
    )
    from deadline.unreal_adaptor.UnrealClient.step_handlers import get_step_handler_class
except Exception as e:
    report_failure(e)
    raise

logger = get_logger()

# Global variables for keeping UnrealClient running and preventing deletion by the Unreal garbage collector
MESSAGE_POLL_INTERVAL = float(os.getenv("MESSAGE_POLL_INTERVAL", 1.0))
unreal_client = None
client_handler = None


class UnrealClient(WinClientInterface):
    """
    Socket DCC client implementation for UnrealEngine that send requests for actions and execute them.
    """

    def __init__(
        self, socket_path: str, message_poll_interval: float = MESSAGE_POLL_INTERVAL
    ) -> None:
        super().__init__(socket_path)
        self.handler: BaseStepHandler
        self.actions.update({"set_handler": self.set_handler, "client_loaded": self.client_loaded})
        self.message_poll_interval = message_poll_interval
        self.time_elapsed = 0.0

    def client_loaded(self, *args, **kwargs) -> None:
        """Log the message that UnrealClient loaded"""

        logger.info(f"{self.__class__.__name__} loaded")

    def set_handler(self, handler_dict: dict) -> None:
        """Set the current Step Handler"""

        handler_class = get_step_handler_class(handler_dict.get("handler", "base"))
        self.handler = handler_class()
        # This is an abstract method in a base class and isn't callable but the actual handler will implement this as callable.
        # TODO: Properly type hint self.handler
        self.actions.update(self.handler.action_dict)  # type: ignore

    def close(self, args: Optional[dict] = None) -> None:
        """Close the Unreal Engine"""
        import unreal

        logger.info("Quit the Editor: normal shutdown")

        global client_handler

        if client_handler:
            unreal.unregister_slate_post_tick_callback(client_handler)

        unreal.SystemLibrary.quit_editor()

    def graceful_shutdown(self, *args, **kwargs) -> None:
        """Close the Unreal Engine if the UnrealAdaptor terminate the client with 0s grace time"""
        import unreal

        logger.info("Quit the Editor: graceful shutdown")

        global client_handler

        if client_handler:
            unreal.unregister_slate_post_tick_callback(client_handler)

        unreal.SystemLibrary.quit_editor()

    def _perform_action(self, a: Action) -> None:
        """
        Perform an action, reporting any exception that escapes it to the adaptor before
        re-raising it unchanged.
        """
        try:
            super()._perform_action(a)
        except Exception as e:
            report_failure(e)
            raise

    def poll(self) -> None:
        """
        This function will poll the server for the next task. If the server is in between Subtasks
        (no actions in the queue), a backoff function will be called to add a delay between the
        requests.
        """

        status, reason, action = self._request_next_action()
        if status == HTTPStatus.OK:
            if action is not None:
                print(
                    f"Performing action: {action}",
                    flush=True,
                )
                self._perform_action(action)
        else:  # Any other status or reason
            print(
                f"ERROR: An error was raised when trying to connect to the server: {status} "
                f"{reason}",
                file=sys.stderr,
                flush=True,
            )

    def poll_by_slate_tick(self, delta_time: float) -> None:
        """
        Helper function for polling the server for the next task. Called on each Slate tick.

        :param delta_time: Time increment after previous tick in Unreal Slate
        :type delta_time: float
        """

        self.time_elapsed += delta_time
        if self.time_elapsed >= self.message_poll_interval:
            self.time_elapsed = 0
            self.poll()


def main():
    import unreal

    socket_path = os.environ.get("UNREAL_ADAPTOR_SOCKET_PATH", "")
    print(f"SOCKET_PATH: {socket_path}")
    if not socket_path:
        raise OSError(
            "UnrealClient cannot connect to the Adaptor because the environment variable "
            "UNREAL_ADAPTOR_SOCKET_PATH does not exist"
        )

    if not os.path.exists(socket_path):
        raise OSError(
            "UnrealClient cannot connect to the Adaptor because the socket at the path defined by "
            "the environment variable UNREAL_ADAPTOR_SOCKET_PATH does not exist. Got: "
            f"{os.environ['UNREAL_ADAPTOR_SOCKET_PATH']}"
        )

    global unreal_client
    global client_handler

    unreal_client = UnrealClient(socket_path)
    client_handler = unreal.register_slate_post_tick_callback(unreal_client.poll_by_slate_tick)


if __name__ == "__main__":  # pragma: no cover
    try:
        main()
    except Exception as e:
        report_failure(e)
        raise
