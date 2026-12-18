# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import importlib.machinery
import os
import sys
from unittest.mock import patch

from deadline.unreal_adaptor.UnrealClient.plugin_pywin32 import (
    find_plugin_pywin32,
    find_matching_pywin32,
    prefer_plugin_pywin32,
)

DLL = "pywintypes%d%d.dll" % sys.version_info[:2]
# An extension-module file name the running Python's import system recognizes.
WIN32FILE = "win32file" + importlib.machinery.EXTENSION_SUFFIXES[-1]


def _plugin_python(root, dll=DLL):
    """Create a plugin Content/Python folder whose libraries hold pywin32 with the given DLL."""
    content_python = root / "Plugins" / "UnrealDeadlineCloudService" / "Content" / "Python"
    libraries = content_python / "libraries"
    (libraries / "win32" / "lib").mkdir(parents=True)
    (libraries / "win32" / WIN32FILE).write_text("")
    (libraries / "pywin32_system32").mkdir()
    if dll:
        (libraries / "pywin32_system32" / dll).write_text("")
    return str(content_python), str(libraries)


def _adaptor_lib(root, dll=DLL):
    """Create an adaptor Lib folder laid out like the conda package: pywin32 in win32 and
    pywin32_system32, with the modules and DLLs also copied flat into Lib."""
    lib = root / "adaptor" / "Lib"
    (lib / "win32").mkdir(parents=True)
    (lib / "pywin32_system32").mkdir()
    for folder in (lib, lib / "win32"):
        (folder / WIN32FILE).write_text("")
    for folder in (lib, lib / "pywin32_system32"):
        (folder / dll).write_text("")
    return str(lib)


def _pip_site_packages(root, dll=DLL):
    """Create a site-packages folder with pywin32 as pip installs it."""
    site = root / "pip" / "site-packages"
    (site / "win32").mkdir(parents=True)
    (site / "win32" / WIN32FILE).write_text("")
    (site / "pywin32_system32").mkdir()
    (site / "pywin32_system32" / dll).write_text("")
    return str(site)


class TestFindMatchingPywin32:
    def test_matches_the_flat_conda_copy(self, tmp_path):
        lib = _adaptor_lib(tmp_path)

        assert find_matching_pywin32([lib]) == lib

    def test_matches_a_pip_install(self, tmp_path):
        site = _pip_site_packages(tmp_path)
        win32 = os.path.join(site, "win32")

        assert find_matching_pywin32([win32, site]) == win32

    def test_judges_only_the_win32file_that_would_load(self, tmp_path):
        lib = _adaptor_lib(tmp_path, dll="pywintypes27.dll")
        site = _pip_site_packages(tmp_path)

        assert find_matching_pywin32([lib, os.path.join(site, "win32"), site]) is None

    def test_none_without_win32file(self, tmp_path):
        assert find_matching_pywin32([str(tmp_path)]) is None


class TestFindPluginPywin32:
    def test_finds_pywin32_for_the_running_python(self, tmp_path):
        content_python, libraries = _plugin_python(tmp_path)

        assert find_plugin_pywin32(["/adaptor/Lib", content_python]) == libraries

    def test_accepts_a_trailing_separator(self, tmp_path):
        content_python, libraries = _plugin_python(tmp_path)

        found = find_plugin_pywin32([content_python + os.sep])

        assert found is not None
        assert os.path.normpath(found) == os.path.normpath(libraries)

    def test_ignores_pywin32_built_for_another_python(self, tmp_path):
        content_python, _ = _plugin_python(tmp_path, dll="pywintypes27.dll")

        assert find_plugin_pywin32([content_python]) is None

    def test_ignores_plugin_without_pywin32(self, tmp_path):
        content_python, _ = _plugin_python(tmp_path, dll=None)

        assert find_plugin_pywin32([content_python]) is None

    def test_no_plugin_on_path(self):
        assert find_plugin_pywin32(["/adaptor/Lib", "/engine/Python3/Lib"]) is None


class TestPreferPluginPywin32:
    def test_plugin_pywin32_goes_first(self, tmp_path):
        content_python, libraries = _plugin_python(tmp_path)
        path = ["/adaptor/Lib/deadline", "/adaptor/Lib", content_python]

        assert prefer_plugin_pywin32(path) == libraries

        assert path[:2] == [
            os.path.join(libraries, "win32"),
            os.path.join(libraries, "win32", "lib"),
        ]
        # The adaptor's own packages still come before the plugin's libraries.
        assert path[2:5] == ["/adaptor/Lib/deadline", "/adaptor/Lib", content_python]
        assert path[-1] == libraries

    def test_replaces_adaptor_pywin32_built_for_another_python(self, tmp_path):
        adaptor_lib = _adaptor_lib(tmp_path, dll="pywintypes27.dll")
        content_python, libraries = _plugin_python(tmp_path)
        path = [adaptor_lib, content_python]

        assert prefer_plugin_pywin32(path) == libraries

        assert find_matching_pywin32(path) == os.path.join(libraries, "win32")

    def test_replaces_a_mismatched_win32file_ahead_of_a_matching_dll(self, tmp_path):
        adaptor_lib = _adaptor_lib(tmp_path, dll="pywintypes27.dll")
        content_python, libraries = _plugin_python(tmp_path)
        # A matching pywin32_system32 later on the path doesn't help: win32file loads first
        # from the adaptor's Lib.
        site = _pip_site_packages(tmp_path)
        path = [adaptor_lib, content_python, site]

        assert prefer_plugin_pywin32(path) == libraries

    def test_keeps_adaptor_pywin32_built_for_the_running_python(self, tmp_path):
        adaptor_lib = _adaptor_lib(tmp_path)
        content_python, _ = _plugin_python(tmp_path)
        path = [adaptor_lib, content_python]

        with patch.object(os, "add_dll_directory", create=True) as add_dll_directory:
            assert prefer_plugin_pywin32(path) is None

        assert path == [adaptor_lib, content_python]
        add_dll_directory.assert_not_called()

    def test_running_twice_does_not_duplicate(self, tmp_path):
        content_python, libraries = _plugin_python(tmp_path)
        path = ["/adaptor/Lib", content_python]

        prefer_plugin_pywin32(path)
        once = list(path)
        prefer_plugin_pywin32(path)

        assert path == once

    def test_leaves_path_unchanged_without_plugin_pywin32(self, tmp_path):
        content_python, _ = _plugin_python(tmp_path, dll=None)
        path = ["/adaptor/Lib", content_python]

        assert prefer_plugin_pywin32(path) is None

        assert path == ["/adaptor/Lib", content_python]

    def test_registers_the_plugin_dll_folder(self, tmp_path):
        content_python, libraries = _plugin_python(tmp_path)

        with patch.object(os, "add_dll_directory", create=True) as add_dll_directory:
            prefer_plugin_pywin32([content_python])

        add_dll_directory.assert_called_once_with(os.path.join(libraries, "pywin32_system32"))

    def test_registers_nothing_without_plugin_pywin32(self, tmp_path):
        content_python, _ = _plugin_python(tmp_path, dll=None)

        with patch.object(os, "add_dll_directory", create=True) as add_dll_directory:
            prefer_plugin_pywin32([content_python])

        add_dll_directory.assert_not_called()
