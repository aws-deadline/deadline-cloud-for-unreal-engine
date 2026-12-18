# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""Choose which pywin32 the client loads inside Unreal Engine.

The adaptor puts its own packages on PYTHONPATH so the client matches the adaptor's
version. Those include pywin32, which is compiled for one Python version: the one the
adaptor was built for. The client runs on the engine's Python instead, which can differ
(3.13 in Unreal Engine 5.9). build_plugin.py installs the plugin's libraries with the
engine's Python, so when the adaptor's pywin32 doesn't match, the plugin's does.
"""

import importlib.machinery
import os
import sys
from typing import List, Optional

PLUGIN_PYTHON_DIR = "UnrealDeadlineCloudService/Content/Python"


def _pywintypes_dll() -> str:
    # pywin32 names its DLLs for the Python version it was built for.
    return "pywintypes%d%d.dll" % sys.version_info[:2]


def find_matching_pywin32(path: List[str]) -> Optional[str]:
    """
    :param path: The module search path, normally sys.path.
    :return: The folder of the win32file module that importing it from the path would load,
        if that pywin32 copy is built for the running Python, otherwise None.
    """
    spec = importlib.machinery.PathFinder.find_spec("win32file", path)
    if spec is None or not spec.origin:
        return None
    folder = os.path.dirname(spec.origin)
    dll = _pywintypes_dll()
    # pip keeps the DLL in a pywin32_system32 folder next to win32; the adaptor's conda
    # package also copies it next to win32file.
    for candidate in (
        os.path.join(os.path.dirname(folder), "pywin32_system32", dll),
        os.path.join(folder, dll),
    ):
        if os.path.isfile(candidate):
            return folder
    return None


def find_plugin_pywin32(path: List[str]) -> Optional[str]:
    """
    :param path: The module search path, normally sys.path.
    :return: The plugin's libraries folder if its pywin32 is built for the running Python,
        otherwise None.
    """
    dll = _pywintypes_dll()
    for entry in path:
        if not entry.replace("\\", "/").rstrip("/").endswith(PLUGIN_PYTHON_DIR):
            continue
        libraries = os.path.join(entry, "libraries")
        if os.path.isdir(os.path.join(libraries, "win32")) and os.path.isfile(
            os.path.join(libraries, "pywin32_system32", dll)
        ):
            return libraries
    return None


def prefer_plugin_pywin32(path: List[str]) -> Optional[str]:
    """
    Puts the plugin's pywin32 ahead of any other pywin32 on the given path, in place, when the
    win32file an import would load is not built for the running Python. Mixing two pywin32
    builds for the same Python could pair one build's modules with the other's DLL, so a
    matching pywin32 is left alone.

    :param path: The module search path, normally sys.path.
    :return: The plugin's libraries folder that was used, or None if the path was left unchanged.
    """
    if find_matching_pywin32(path) is not None:
        return None
    libraries = find_plugin_pywin32(path)
    if libraries is None:
        return None
    for folder in (os.path.join(libraries, "win32", "lib"), os.path.join(libraries, "win32")):
        if folder in path:
            path.remove(folder)
        path.insert(0, folder)
    # pywintypes finds its DLL through the pywin32_system32 namespace package, so its parent
    # must be on the path. Last, so the adaptor's own packages still take precedence.
    if libraries not in path:
        path.append(libraries)
    # Extension modules such as win32file link to that DLL, and Windows only looks for it in
    # registered DLL folders. pywin32's own .pth hook does this, but it doesn't run for a folder
    # added to sys.path, and it registers only the first pywin32_system32 it finds.
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(os.path.join(libraries, "pywin32_system32"))
    return libraries
