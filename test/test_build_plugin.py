# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from unittest.mock import patch, MagicMock

import pytest

from scripts.build_plugin import (
    build_and_install,
    build_whl,
    choose_engine_interactively,
    choose_engine_root,
    copy_plugin,
    copy_plugin_interactively,
    find_engine_root,
    find_unreal_engine,
    find_unreal_engine_in_roots,
    find_unreal_python_dir,
    get_unreal_python_path,
    get_source_root,
    install_whl_to_plugin,
    install_whl_global,
    install_worker_dependencies,
    list_unreal_engines,
    unreal_python_has_deadline_installed,
)

import os

FAKE_ENGINE_ROOT = "/fake/engine"
FAKE_PYTHON_PATH = os.path.join(
    FAKE_ENGINE_ROOT, "Engine", "Binaries", "ThirdParty", "Python3", "Win64", "python.exe"
)
FAKE_WHL_PATH = "/fake/path/package.whl"
FAKE_PLUGIN_LIBRARIES = os.path.join(
    FAKE_ENGINE_ROOT,
    "Engine",
    "Plugins",
    "UnrealDeadlineCloudService",
    "Content",
    "Python",
    "libraries",
)


class TestInstallWhlToPlugin:
    @patch("scripts.build_plugin.subprocess.run")
    @patch("scripts.build_plugin.os.path.exists", return_value=True)
    def test_pip_install_uses_force_reinstall(self, mock_exists, mock_run):
        mock_run.return_value = MagicMock(returncode=0)

        install_whl_to_plugin(
            FAKE_WHL_PATH,
            FAKE_ENGINE_ROOT,
            os.path.dirname(os.path.dirname(os.path.dirname(FAKE_PLUGIN_LIBRARIES))),
        )

        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert cmd[0] == FAKE_PYTHON_PATH
        assert "--force-reinstall" in cmd
        assert "-t" in cmd
        assert cmd[cmd.index("-t") + 1] == FAKE_PLUGIN_LIBRARIES


class TestInstallWhlGlobal:
    @patch("scripts.build_plugin.subprocess.run")
    @patch("scripts.build_plugin.os.path.exists", return_value=True)
    def test_pip_install_two_pass_deps_then_force_reinstall(self, mock_exists, mock_run):
        """
        install_whl_global runs two `pip install` passes: (1) plain install so
        dependencies get resolved, (2) --force-reinstall --no-deps so
        iterative dev builds overwrite files even when the version string is
        unchanged.
        """
        mock_run.return_value = MagicMock(returncode=0)

        install_whl_global(FAKE_WHL_PATH)

        assert mock_run.call_count == 2
        first_cmd = mock_run.call_args_list[0][0][0]
        second_cmd = mock_run.call_args_list[1][0][0]

        # Pass 1: plain install — resolves deps.
        assert FAKE_WHL_PATH in first_cmd
        assert "install" in first_cmd
        assert "--force-reinstall" not in first_cmd
        assert "--no-deps" not in first_cmd

        # Pass 2: --force-reinstall --no-deps overwrites the package itself.
        assert FAKE_WHL_PATH in second_cmd
        assert "--force-reinstall" in second_cmd
        assert "--no-deps" in second_cmd


class TestInstallWorkerDependencies:
    @patch("scripts.build_plugin.subprocess.run")
    def test_worker_agent_install_uses_eager_upgrade_strategy(self, mock_run):
        mock_run.return_value = MagicMock(returncode=0)

        install_worker_dependencies()

        # Last call should be the deadline-cloud-worker-agent install
        worker_agent_call = mock_run.call_args_list[-1]
        cmd = worker_agent_call[0][0]
        assert "deadline-cloud-worker-agent" in cmd
        assert "--upgrade" in cmd
        assert "--upgrade-strategy" in cmd
        assert cmd[cmd.index("--upgrade-strategy") + 1] == "eager"


class TestBuildWhl:
    @patch("scripts.build_plugin.get_unreal_python_path", return_value=FAKE_PYTHON_PATH)
    @patch("scripts.build_plugin.subprocess.run", return_value=MagicMock(stdout="3.9\n"))
    def test_engine_python_older_than_requires_python_fails_before_building(
        self, mock_run, mock_python_path
    ):
        with pytest.raises(Exception, match="is 3.9, but the plugin needs Python 3.10 or later"):
            build_whl(FAKE_ENGINE_ROOT)

        mock_run.assert_called_once()

    @patch("scripts.build_plugin.get_unreal_python_path", return_value=FAKE_PYTHON_PATH)
    @patch("scripts.build_plugin.subprocess.run", return_value=MagicMock(stdout="3.11\n"))
    def test_builds_into_dist_with_the_engines_python(self, mock_run, mock_python_path):
        dist = os.path.join(get_source_root(), "dist")
        old_whl = os.path.join(dist, "old.whl")
        new_whl = os.path.join(dist, "new.whl")
        modified = {old_whl: 1.0, new_whl: 2.0}

        with (
            patch("scripts.build_plugin.glob.glob", return_value=[old_whl, new_whl]),
            patch("scripts.build_plugin.os.path.getmtime", side_effect=modified.get),
        ):
            assert build_whl(FAKE_ENGINE_ROOT) == new_whl

        mock_python_path.assert_called_once_with(FAKE_ENGINE_ROOT)
        assert mock_run.call_count == 2
        assert mock_run.call_args[0][0] == [
            FAKE_PYTHON_PATH,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--wheel-dir",
            dist,
            get_source_root(),
        ]


class TestCopyPlugin:
    @pytest.mark.parametrize(
        "staged_binaries, old_file_kept, progress", [(True, False, True), (False, True, False)]
    )
    def test_staged_binaries_replace_the_installed_plugin(
        self, tmp_path, capsys, staged_binaries, old_file_kept, progress
    ):
        staged = tmp_path / "dist" / "UnrealDeadlineCloudService"
        (staged / "Content").mkdir(parents=True)
        (staged / "Content" / "new.py").write_text("")
        if staged_binaries:
            (staged / "Binaries").mkdir()
        installed = tmp_path / "Plugins" / "UnrealDeadlineCloudService"
        installed.mkdir(parents=True)
        (installed / "old.txt").write_text("")

        copy_plugin(str(staged), str(installed), progress=progress)

        assert (installed / "Content" / "new.py").exists()
        assert (installed / "old.txt").exists() == old_file_kept
        assert ("100%  1 / 1 files" in capsys.readouterr().out) == progress

    @pytest.mark.parametrize(
        "writable, installed, answers, expected, copied_by",
        [
            (True, False, [], True, "copy_plugin"),
            (True, True, ["n"], False, None),
            (False, True, ["", "y"], True, "copy_plugin_elevated"),
            (False, True, ["n"], False, None),
        ],
    )
    def test_asks_only_when_admin_rights_or_an_overwrite_are_needed(
        self, writable, installed, answers, expected, copied_by
    ):
        with (
            patch("scripts.build_plugin.can_write_plugins", return_value=writable),
            patch("scripts.build_plugin.os.path.exists", return_value=installed),
            patch("builtins.input", side_effect=answers) as mock_input,
            patch("scripts.build_plugin.copy_plugin") as mock_copy,
            patch("scripts.build_plugin.copy_plugin_elevated", return_value=True) as mock_elevated,
        ):
            assert copy_plugin_interactively("/staged", FAKE_ENGINE_ROOT) == expected

        assert mock_input.call_count == len(answers)
        assert mock_copy.called == (copied_by == "copy_plugin")
        assert mock_elevated.called == (copied_by == "copy_plugin_elevated")


class TestChooseEngine:
    def test_lists_newest_first_without_duplicates(self, tmp_path):
        roots = [tmp_path / "a", tmp_path / "b"]
        for engine in (roots[0] / "UE_5.9", roots[1] / "UE_5.10"):
            (engine / "Engine").mkdir(parents=True)
        registered = [("5.9", str(roots[0] / "UE_5.9"))]

        with patch("scripts.build_plugin._registry_installs", return_value=registered):
            engine_roots = list_unreal_engines([str(root) for root in roots])

        assert engine_roots == [str(roots[1] / "UE_5.10"), str(roots[0] / "UE_5.9")]

    @pytest.mark.parametrize(
        "engine_root, version, expected",
        [("/given/UE_5.6", None, "/given/UE_5.6"), (None, "5.5", "/found/UE_5.5")],
    )
    def test_engine_root_or_version_skips_the_menu(self, engine_root, version, expected):
        with (
            patch("builtins.input"),
            patch("scripts.build_plugin.offer_long_paths"),
            patch("scripts.build_plugin.check_visual_studio", return_value=True),
            patch("scripts.build_plugin.ask_yes", return_value=True),
            patch("scripts.build_plugin.find_engine_root", return_value="/found/UE_5.5"),
            patch("scripts.build_plugin.choose_engine_root") as mock_menu,
        ):
            assert choose_engine_interactively(engine_root, version) == expected

        mock_menu.assert_not_called()

    @pytest.mark.parametrize("answers, expected", [([""], "first"), (["3", "x", "2"], "second")])
    def test_menu_defaults_to_the_first_and_asks_again_for_a_bad_answer(self, answers, expected):
        with patch("builtins.input", side_effect=answers):
            assert choose_engine_root(["first", "second"]) == expected


class TestBuildAndInstall:
    @patch("scripts.build_plugin.install_worker_dependencies")
    @patch("scripts.build_plugin.install_whl_global")
    @patch("scripts.build_plugin.install_plugin")
    @patch("scripts.build_plugin.build_whl", return_value=FAKE_WHL_PATH)
    @patch("scripts.build_plugin.build_plugin")
    @patch("scripts.build_plugin.find_runuat", return_value="/fake/runuat")
    @patch("scripts.build_plugin.check_configuration_warnings")
    @patch("scripts.build_plugin.find_engine_root", return_value=FAKE_ENGINE_ROOT)
    def test_install_flag_does_not_touch_global_python(
        self,
        mock_find_engine,
        mock_check_warnings,
        mock_find_runuat,
        mock_build_plugin,
        mock_build_whl,
        mock_install_plugin,
        mock_install_whl_global,
        mock_install_worker_dependencies,
    ):
        build_and_install(install=True)

        mock_install_plugin.assert_called_once()
        mock_install_whl_global.assert_not_called()
        mock_install_worker_dependencies.assert_not_called()

    @patch("scripts.build_plugin.install_worker_dependencies")
    @patch("scripts.build_plugin.install_whl_global")
    @patch("scripts.build_plugin.install_plugin")
    @patch("scripts.build_plugin.build_whl", return_value=FAKE_WHL_PATH)
    @patch("scripts.build_plugin.build_plugin")
    @patch("scripts.build_plugin.find_runuat", return_value="/fake/runuat")
    @patch("scripts.build_plugin.check_configuration_warnings")
    @patch("scripts.build_plugin.find_engine_root", return_value=FAKE_ENGINE_ROOT)
    def test_worker_flag_updates_global_python(
        self,
        mock_find_engine,
        mock_check_warnings,
        mock_find_runuat,
        mock_build_plugin,
        mock_build_whl,
        mock_install_plugin,
        mock_install_whl_global,
        mock_install_worker_dependencies,
    ):
        build_and_install(install=True, worker=True)

        mock_install_plugin.assert_called_once()
        mock_install_whl_global.assert_called_once_with(FAKE_WHL_PATH)
        mock_install_worker_dependencies.assert_called_once_with()

    @patch("scripts.build_plugin.install_plugin")
    @patch("scripts.build_plugin.build_whl", return_value=FAKE_WHL_PATH)
    @patch("scripts.build_plugin.build_plugin")
    @patch("scripts.build_plugin.find_runuat", return_value="/fake/runuat")
    @patch("scripts.build_plugin.check_configuration_warnings")
    @patch("scripts.build_plugin.find_engine_root", return_value=FAKE_ENGINE_ROOT)
    def test_default_output_folder_is_removed_after_install(
        self,
        mock_find_engine,
        mock_check_warnings,
        mock_find_runuat,
        mock_build_plugin,
        mock_build_whl,
        mock_install_plugin,
    ):
        def fake_build(runuat_path, plugin_input_folder, output_folder):
            assert not os.path.exists(output_folder)
            os.makedirs(os.path.join(output_folder, "Binaries"))

        install_saw_build_output = []

        def fake_install(engine_root, output_folder, whl_path, binaries, interactive):
            install_saw_build_output.append(os.path.isdir(os.path.join(output_folder, "Binaries")))
            return True

        mock_build_plugin.side_effect = fake_build
        mock_install_plugin.side_effect = fake_install

        build_and_install(install=True)

        output_folder = mock_build_plugin.call_args.args[2]
        assert mock_install_plugin.call_args.args[1] == output_folder
        assert install_saw_build_output == [True]
        assert not os.path.exists(os.path.dirname(output_folder))

    @patch("scripts.build_plugin.install_plugin")
    @patch("scripts.build_plugin.build_whl", return_value=FAKE_WHL_PATH)
    @patch("scripts.build_plugin.build_plugin", side_effect=RuntimeError("build failed"))
    @patch("scripts.build_plugin.find_runuat", return_value="/fake/runuat")
    @patch("scripts.build_plugin.check_configuration_warnings")
    @patch("scripts.build_plugin.find_engine_root", return_value=FAKE_ENGINE_ROOT)
    def test_default_output_folder_is_removed_when_build_fails(
        self,
        mock_find_engine,
        mock_check_warnings,
        mock_find_runuat,
        mock_build_plugin,
        mock_build_whl,
        mock_install_plugin,
    ):
        with pytest.raises(RuntimeError):
            build_and_install(install=True)

        output_folder = mock_build_plugin.call_args.args[2]
        assert not os.path.exists(os.path.dirname(output_folder))

    @patch("scripts.build_plugin.install_plugin")
    @patch("scripts.build_plugin.build_whl", return_value=FAKE_WHL_PATH)
    @patch("scripts.build_plugin.build_plugin")
    @patch("scripts.build_plugin.find_runuat", return_value="/fake/runuat")
    @patch("scripts.build_plugin.check_configuration_warnings")
    @patch("scripts.build_plugin.find_engine_root", return_value=FAKE_ENGINE_ROOT)
    def test_given_output_folder_is_kept(
        self,
        mock_find_engine,
        mock_check_warnings,
        mock_find_runuat,
        mock_build_plugin,
        mock_build_whl,
        mock_install_plugin,
        tmp_path,
    ):
        given = tmp_path / "out"
        mock_build_plugin.side_effect = lambda runuat, plugin, output_folder: os.makedirs(
            output_folder
        )

        build_and_install(output_folder=str(given), install=True)

        assert mock_build_plugin.call_args.args[2] == str(given)
        assert mock_install_plugin.call_args.args[1] == str(given)
        assert given.is_dir()

    @patch("scripts.build_plugin.build_whl", return_value=FAKE_WHL_PATH)
    @patch("scripts.build_plugin.build_plugin")
    @patch("scripts.build_plugin.find_runuat", return_value="/fake/runuat")
    @patch("scripts.build_plugin.check_configuration_warnings")
    @patch("scripts.build_plugin.find_engine_root", return_value=FAKE_ENGINE_ROOT)
    def test_build_only_run_keeps_default_output_folder(
        self,
        mock_find_engine,
        mock_check_warnings,
        mock_find_runuat,
        mock_build_plugin,
        mock_build_whl,
        tmp_path,
    ):
        temp_root = tmp_path / "root"
        temp_root.mkdir()
        mock_build_plugin.side_effect = lambda runuat, plugin, output_folder: os.makedirs(
            output_folder
        )

        with patch("scripts.build_plugin.tempfile.mkdtemp", return_value=str(temp_root)):
            build_and_install()

        assert mock_build_plugin.call_args.args[2] == str(temp_root / "package")
        assert (temp_root / "package").is_dir()


class TestFindUnrealEngine:
    @staticmethod
    def _install(tmp_path, *versions):
        for version in versions:
            (tmp_path / f"UE_{version}" / "Engine").mkdir(parents=True)

    @pytest.mark.parametrize(
        "installed, expected",
        [
            (["5.8", "5.10"], "5.10"),
            (["5.9", "5.10"], "5.10"),
            (["5.10"], "5.10"),
            (["5.8", "5.9"], "5.9"),
        ],
    )
    def test_picks_latest_version_numerically(self, tmp_path, installed, expected):
        self._install(tmp_path, *installed)

        assert find_unreal_engine(str(tmp_path)) == str(tmp_path / f"UE_{expected}")

    def test_ignores_non_numeric_folders(self, tmp_path):
        self._install(tmp_path, "5.9", "Custom")

        assert find_unreal_engine(str(tmp_path)) == str(tmp_path / "UE_5.9")

    def test_requested_version_is_used(self, tmp_path):
        self._install(tmp_path, "5.8", "5.10")

        assert find_unreal_engine(str(tmp_path), "5.8") == str(tmp_path / "UE_5.8")


def _make_unreal_python(engine_root, *version_dirs):
    """Create Engine/Binaries/ThirdParty/Python3/<version_dir>/python.exe for each version_dir."""
    python3_root = engine_root / "Engine" / "Binaries" / "ThirdParty" / "Python3"
    for version_dir in version_dirs:
        win64 = python3_root / version_dir
        win64.mkdir(parents=True)
        (win64 / "python.exe").write_text("")
    return python3_root


class TestFindUnrealPython:
    def test_unversioned_layout(self, tmp_path):
        # Unreal Engine 5.8 and earlier
        python3_root = _make_unreal_python(tmp_path, "Win64")

        assert find_unreal_python_dir(str(tmp_path)) == str(python3_root / "Win64")
        assert get_unreal_python_path(str(tmp_path)) == str(python3_root / "Win64" / "python.exe")

    def test_versioned_layout(self, tmp_path):
        # Unreal Engine 5.9 and later
        python3_root = _make_unreal_python(tmp_path, os.path.join("3.13", "Win64"))

        assert find_unreal_python_dir(str(tmp_path)) == str(python3_root / "3.13" / "Win64")
        assert get_unreal_python_path(str(tmp_path)) == str(
            python3_root / "3.13" / "Win64" / "python.exe"
        )

    def test_highest_numeric_version_wins(self, tmp_path):
        python3_root = _make_unreal_python(
            tmp_path,
            os.path.join("3.9", "Win64"),
            os.path.join("3.13", "Win64"),
            os.path.join("not-a-version", "Win64"),
        )

        assert find_unreal_python_dir(str(tmp_path)) == str(python3_root / "3.13" / "Win64")

    def test_unversioned_layout_preferred(self, tmp_path):
        python3_root = _make_unreal_python(tmp_path, "Win64", os.path.join("3.13", "Win64"))

        assert find_unreal_python_dir(str(tmp_path)) == str(python3_root / "Win64")

    def test_version_dir_without_win64_python_is_ignored(self, tmp_path):
        python3_root = tmp_path / "Engine" / "Binaries" / "ThirdParty" / "Python3"
        (python3_root / "3.13" / "Mac" / "bin").mkdir(parents=True)

        assert find_unreal_python_dir(str(tmp_path)) is None

    def test_missing_python_raises(self, tmp_path):
        assert find_unreal_python_dir(str(tmp_path)) is None
        with pytest.raises(Exception, match="Could not find a Python executable"):
            get_unreal_python_path(str(tmp_path))

    @patch("scripts.build_plugin.sys.platform", "win32")
    def test_deadline_installed_check_uses_versioned_lib(self, tmp_path):
        python3_root = _make_unreal_python(tmp_path, os.path.join("3.13", "Win64"))
        deadline_folder = python3_root / "3.13" / "Win64" / "Lib" / "deadline"
        deadline_folder.mkdir(parents=True)

        assert unreal_python_has_deadline_installed(str(tmp_path)) == (True, str(deadline_folder))

    @patch("scripts.build_plugin.sys.platform", "win32")
    def test_deadline_installed_check_without_python(self, tmp_path):
        assert unreal_python_has_deadline_installed(str(tmp_path)) == (False, None)


class TestFindUnrealEngineInRoots:
    @staticmethod
    def _install(root, *versions):
        for version in versions:
            (root / f"UE_{version}" / "Engine").mkdir(parents=True)

    def test_finds_an_install_in_the_second_root(self, tmp_path):
        program_files, profile = tmp_path / "pf", tmp_path / "profile"
        program_files.mkdir()
        self._install(profile, "5.9")

        result = find_unreal_engine_in_roots([str(program_files), str(profile)])

        assert result == str(profile / "UE_5.9")

    def test_latest_version_wins_across_roots(self, tmp_path):
        program_files, profile = tmp_path / "pf", tmp_path / "profile"
        self._install(program_files, "5.8")
        self._install(profile, "5.9")

        assert find_unreal_engine_in_roots([str(program_files), str(profile)]) == str(
            profile / "UE_5.9"
        )

    def test_requested_version_is_found_in_whichever_root_has_it(self, tmp_path):
        program_files, profile = tmp_path / "pf", tmp_path / "profile"
        self._install(program_files, "5.8")
        self._install(profile, "5.9")

        assert find_unreal_engine_in_roots([str(program_files), str(profile)], "5.8") == str(
            program_files / "UE_5.8"
        )

    def test_same_version_in_both_roots_uses_the_first(self, tmp_path):
        program_files, profile = tmp_path / "pf", tmp_path / "profile"
        self._install(program_files, "5.9")
        self._install(profile, "5.9")

        assert find_unreal_engine_in_roots([str(program_files), str(profile)]) == str(
            program_files / "UE_5.9"
        )

    def test_folder_without_engine_is_not_an_install(self, tmp_path):
        program_files, profile = tmp_path / "pf", tmp_path / "profile"
        (program_files / "UE_5.9").mkdir(parents=True)
        self._install(profile, "5.8")

        assert find_unreal_engine_in_roots([str(program_files), str(profile)]) == str(
            profile / "UE_5.8"
        )

    def test_no_existing_root_raises(self, tmp_path):
        with pytest.raises(Exception, match="Could not find an Unreal Engine install folder"):
            find_unreal_engine_in_roots([str(tmp_path / "a"), str(tmp_path / "b")])

    def test_missing_requested_version_raises(self, tmp_path):
        self._install(tmp_path, "5.8")

        with pytest.raises(Exception, match="Could not find Unreal Engine folder"):
            find_unreal_engine_in_roots([str(tmp_path)], "5.9")


class TestFindEngineRoot:
    def test_unreal_install_root_overrides_the_default_roots(self, tmp_path, monkeypatch):
        (tmp_path / "custom" / "UE_5.9" / "Engine").mkdir(parents=True)
        monkeypatch.setenv("UE_INSTALL_ROOT", str(tmp_path / "custom"))

        assert find_engine_root() == str(tmp_path / "custom" / "UE_5.9")

    def test_default_roots_include_the_user_profile(self, tmp_path, monkeypatch):
        monkeypatch.delenv("UE_INSTALL_ROOT", raising=False)
        monkeypatch.setenv("USERPROFILE", str(tmp_path))
        monkeypatch.setenv("HOME", str(tmp_path))
        (tmp_path / "Epic Games" / "UE_5.9" / "Engine").mkdir(parents=True)

        with patch("scripts.build_plugin.DEFAULT_UE_INSTALL_ROOTS", ("~/Epic Games",)):
            assert os.path.normpath(find_engine_root("5.9")) == str(
                tmp_path / "Epic Games" / "UE_5.9"
            )
