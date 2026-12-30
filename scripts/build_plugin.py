# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

# Helper script for compiling the plugin binaries and Python code and optionally installing it to your Unreal Engine installation
# Currently only works for Windows
# Assumes your environment is capable of building the plugin, specifically that you have installed Unreal and the toolchain
# dependencies as described in https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-install-build-tools
# Assumes you're running from the root of your plugin source directory

import argparse
import csv
import glob
import logging
import shutil
import os
import subprocess
import sys
import tempfile
import traceback
from typing import List, Optional, Sequence, Tuple

# The Epic Games Launcher installs to Program Files; newer installers default to the user profile.
DEFAULT_UE_INSTALL_ROOTS = (
    "C:\\Program Files\\Epic Games",
    "~\\Epic Games",
)
DEFAULT_UE_INSTALL_ROOT = DEFAULT_UE_INSTALL_ROOTS[0]
PLUGIN_FOLDER_NAME = "UnrealDeadlineCloudService"
# requires-python in pyproject.toml.
MIN_PYTHON_VERSION = (3, 10)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
formatter = logging.Formatter("%(levelname)s - %(message)s")

stream_handler = logging.StreamHandler()
stream_handler.setLevel(logging.INFO)
stream_handler.setFormatter(formatter)

logger.addHandler(stream_handler)


def _version_key(version: str) -> Tuple[int, ...]:
    """Numeric sort key for a version such as "5.10", so 5.10 sorts after 5.9."""
    return tuple(int(part) for part in version.split("."))


def _is_numeric_version(version: str) -> bool:
    return all(part.isdigit() for part in version.split("."))


def find_unreal_engine(folder: str, version: Optional[str] = None) -> str:
    """
    Finds a version in the given folder by searching for all subfolders which begin with "UE_" and comparing the
    version strings which come after the underscore, or checking against a specified version

    :param folder: Root UE install folder to list for UE_<version> Unreal Engine version installations
    :param version: Specific version string to check for, e.g. 5.5

    :return: Path to root of latest Unreal Engine installation in folder
    """

    logger.info(f"Searching for UE with version {version}")
    if not os.path.exists(folder):
        raise Exception(f"Could not find Unreal Engine install folder at {folder}")

    if version:
        check_version = version
    else:
        # Default to 5.8 if no other versions are found
        check_version = "5.8"
        for subfolder in os.listdir(folder):
            if subfolder.startswith("UE_"):
                candidate = subfolder.split("_")[1]
                if _is_numeric_version(candidate):
                    check_version = max(check_version, candidate, key=_version_key)

    engine_root = os.path.join(folder, "UE_" + check_version)
    if not os.path.exists(os.path.join(engine_root, "Engine")):
        raise Exception(
            f"Could not find Unreal Engine folder at {engine_root}, please supply an --engine-root to a valid Unreal installation (Should contain an Engine subfolder) or set UE_INSTALL_ROOT to "
            + "the folder where Unreal is installed (Should contain UE_VERSION.NUM subfolders)"
        )
    return engine_root


def _find_installs(folders: Sequence[str]) -> List[Tuple[str, str]]:
    """
    :param folders: Existing install roots to list for UE_<version> folders
    :return: (version, engine_root) for each numeric UE_<version> install that has an Engine folder, in folder order
    """
    found = []
    for folder in folders:
        for subfolder in os.listdir(folder):
            candidate = subfolder.split("_", 1)[1] if subfolder.startswith("UE_") else ""
            if not candidate or not _is_numeric_version(candidate):
                continue
            engine_root = os.path.join(folder, subfolder)
            if os.path.isdir(os.path.join(engine_root, "Engine")):
                found.append((candidate, engine_root))
    return found


def _registry_installs() -> List[Tuple[str, str]]:
    """
    :return: (version, engine_root) for each install registered under HKLM, which can be in any folder

    The per-user Epic Games Launcher (installed under %LOCALAPPDATA%\\Epic Games\\Launcher) doesn't write this key.
    It keeps its install records in the user's profile, and its HKCU "Unreal Engine\\Builds" key can point at engine
    folders that no longer exist. Engines it installs outside the default folders need --engine-root.
    """
    if sys.platform != "win32":
        return []
    import winreg

    installs = []
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\EpicGames\Unreal Engine",
                0,
                winreg.KEY_READ | view,
            )
        except OSError:
            continue
        with key:
            for index in range(winreg.QueryInfoKey(key)[0]):
                version = winreg.EnumKey(key, index)
                try:
                    with winreg.OpenKey(key, version) as version_key:
                        engine_root, _ = winreg.QueryValueEx(version_key, "InstalledDirectory")
                except OSError:
                    continue
                if _is_numeric_version(version) and os.path.isdir(
                    os.path.join(engine_root, "Engine")
                ):
                    installs.append((version, engine_root))
    return installs


def list_unreal_engines(folders: Sequence[str]) -> List[str]:
    """
    Lists the Unreal Engine installs in the given roots and the ones the Epic Games Launcher registered.

    :return: Engine roots, newest version first
    """
    found = _find_installs([folder for folder in folders if os.path.exists(folder)])
    found += _registry_installs()
    engine_roots: List[str] = []
    seen = set()
    for _, engine_root in sorted(found, key=lambda install: _version_key(install[0]), reverse=True):
        normalized = os.path.normcase(os.path.normpath(engine_root))
        if normalized not in seen:
            seen.add(normalized)
            engine_roots.append(engine_root)
    return engine_roots


def ask_yes(question: str) -> bool:
    """Asks a yes/no question where pressing Enter means yes."""
    return input(f"{question} [Y/n] ").strip().lower()[:1] in ("", "y")


def choose_engine_root(engine_roots: Sequence[str]) -> str:
    """
    Lists the given engine roots as a numbered menu and asks for one, with the first as the default.
    """
    print("Unreal Engine installs found:")
    for number, engine_root in enumerate(engine_roots, 1):
        print(f"  {number}  {engine_root}")
    print()
    while True:
        answer = input("Choose an Unreal Engine [1]: ").strip() or "1"
        if answer.isdigit() and 1 <= int(answer) <= len(engine_roots):
            return engine_roots[int(answer) - 1]
        print("Enter a number from the list.")


def can_write_plugins(engine_root: str) -> bool:
    """Tests whether the plugin can be installed into the given engine without administrator rights."""
    # Not tempfile: on Windows it retries "permission denied" thousands of times before giving up.
    test_folder = os.path.join(
        engine_root, "Engine", "Plugins", f"deadline_write_test_{os.getpid()}"
    )
    try:
        os.mkdir(test_folder)
    except OSError:
        return False
    os.rmdir(test_folder)
    return True


def offer_long_paths():
    """If Windows long paths are off, offers to turn them on."""
    if sys.platform != "win32" or long_paths_enabled():
        return
    import winreg

    print()
    if not ask_yes("Windows long paths are off. Turn them on?"):
        return
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\FileSystem",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.SetValueEx(key, "LongPathsEnabled", 0, winreg.REG_DWORD, 1)
        print("Long paths are now on.")
    except PermissionError:
        print("That needs administrator rights. To turn them on manually, see:")
        print(
            "https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-windows-long-paths"
        )


def check_visual_studio() -> bool:
    """
    Checks that Visual Studio is installed, and offers to open the Visual Studio Installer if it's missing
    components the plugin build needs.

    :return: False if Visual Studio isn't installed, or the user chose not to add the missing components
    """
    installer_dir = os.path.join(
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        "Microsoft Visual Studio",
        "Installer",
    )
    vswhere = os.path.join(installer_dir, "vswhere.exe")

    def find_instances(*requires: str) -> List[str]:
        """:return: Install paths of the Visual Studio instances that have all the given components, newest first"""
        command = [vswhere, "-products", "*", "-sort", "-property", "installationPath"]
        if requires:
            command += ["-requires", *requires]
        output = subprocess.run(command, capture_output=True, text=True, check=True).stdout
        return [path.strip() for path in output.splitlines() if path.strip()]

    instances = find_instances() if os.path.exists(vswhere) else []
    if not instances:
        print()
        print("Visual Studio isn't installed. Install it as described in the user guide:")
        print(
            "https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-install-build-tools"
        )
        return False
    latest = instances[0]

    build_tools = (
        "Microsoft.VisualStudio.Workload.NativeDesktop",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
    )
    # The user guide lists both .NET Framework SDKs as verified, so either one is enough.
    net_sdks = ("Microsoft.Net.Component.4.6.1.SDK", "Microsoft.Net.Component.4.8.1.SDK")
    while True:
        with_sdk = {os.path.normcase(path) for sdk in net_sdks for path in find_instances(sdk)}
        ready = [
            path for path in find_instances(*build_tools) if os.path.normcase(path) in with_sdk
        ]
        if ready:
            print()
            print(f"Using Visual Studio at {ready[0]}")
            print("Check that it supports your Unreal Engine version:")
            print(
                "https://dev.epicgames.com/documentation/unreal-engine/setting-up-visual-studio-development-environment-for-cplusplus-projects-in-unreal-engine"
            )
            return True

        print()
        if not ask_yes("Required Visual Studio components not found. Install them now?"):
            print("The build can't run without them. Install them, then run this again.")
            return False
        command = [
            os.path.join(installer_dir, "setup.exe"),
            "modify",
            "--installPath",
            latest,
            "--add",
            "Microsoft.VisualStudio.Workload.NativeDesktop;includeRecommended",
        ]
        if os.path.normcase(latest) not in with_sdk:
            command += ["--add", "Microsoft.Net.Component.4.8.1.SDK"]
        subprocess.Popen(command)
        print("In the Visual Studio Installer, choose Modify, then close it when it finishes.")
        input("Press Enter to continue. ")


def choose_engine_interactively(
    engine_root: Optional[str] = None, version: Optional[str] = None
) -> str:
    """
    Asks which Unreal Engine to install into, unless --engine-root or --ueversion already chose it, and checks that
    it's ready for the plugin build. Exits with a message when it isn't.

    :param engine_root: Engine root given with --engine-root
    :param version: Engine version given with --ueversion
    :return: Path to root of the chosen Unreal Engine installation
    """
    print("This sets up the AWS Deadline Cloud submitter plugin in Unreal Engine.")
    print()
    print("Please close the Visual Studio Installer and Unreal Engine before proceeding.")
    input("Press Enter to continue. ")
    print()

    if not engine_root and version:
        engine_root = find_engine_root(version)
    if not engine_root:
        ue_install_root = os.environ.get("UE_INSTALL_ROOT")
        roots = [ue_install_root] if ue_install_root else list(DEFAULT_UE_INSTALL_ROOTS)
        engine_roots = list_unreal_engines([os.path.expanduser(root) for root in roots])
        if not engine_roots:
            sys.exit(
                "No Unreal Engine installs were found. Install Unreal Engine, then run this again. "
                "If it's installed in another folder, run this again with --engine-root <folder>."
            )
        engine_root = choose_engine_root(engine_roots)

    offer_long_paths()
    if not check_visual_studio():
        sys.exit(1)

    print()
    if not ask_yes(f"Prerequisites are ready. Build and install the plugin into {engine_root}?"):
        sys.exit("Setup cancelled.")
    print()
    return engine_root


def find_unreal_engine_in_roots(folders: Sequence[str], version: Optional[str] = None) -> str:
    """
    Like find_unreal_engine, but searches several install roots (the first existing root wins a tie).

    With no version, the latest numeric UE_<version> install that has an Engine folder in any root is used.
    """

    existing = [folder for folder in folders if os.path.exists(folder)]
    if not existing:
        raise Exception(
            "Could not find an Unreal Engine install folder at "
            + " or ".join(folders)
            + ", please supply an --engine-root to a valid Unreal installation or set UE_INSTALL_ROOT to "
            + "the folder where Unreal is installed (Should contain UE_VERSION.NUM subfolders)"
        )

    found = _find_installs(existing)

    if version:
        matches = [root for found_version, root in found if found_version == version]
    else:
        latest = max((v for v, _ in found), key=_version_key, default=None)
        matches = [root for found_version, root in found if found_version == latest]

    if not matches:
        # Nothing usable in any root: report the problem the way a single-root search does.
        return find_unreal_engine(existing[0], version)
    if len(matches) > 1:
        logger.warning(
            f"Found more than one install of the same version, using {matches[0]}: {matches}"
        )
    return matches[0]


def get_plugin_folder(engine_root: str) -> str:
    """
    :return: Path to the plugin folder for UnrealDeadlineCloudService in the given Unreal Engine installation
    """

    return os.path.join(engine_root, "Engine", "Plugins", PLUGIN_FOLDER_NAME)


def build_whl(engine_root: str) -> str:
    """
    Builds the python .whl file with "pip wheel" from the Python bundled with the given Unreal Engine
    installation, which the package's Requires-Python must accept. pip runs the hatchling build backend in a
    temporary environment, so hatch doesn't need to be installed.

    :param engine_root: Path to root of Unreal Engine installation
    :return: Path to .whl file
    :raises Exception: If the engine's Python is older than pyproject.toml's requires-python minimum
    """

    python_path = get_unreal_python_path(engine_root)
    version = subprocess.run(
        [python_path, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if _version_key(version) < MIN_PYTHON_VERSION:
        raise Exception(
            f"The Python in {engine_root} is {version}, but the plugin needs Python "
            f"{'.'.join(map(str, MIN_PYTHON_VERSION))} or later. "
            "The submitter supports only Unreal Engine 5.4 and later."
        )

    wheel_dir = os.path.join(get_source_root(), "dist")
    subprocess.run(
        [
            python_path,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "--wheel-dir",
            wheel_dir,
            get_source_root(),
        ],
        check=True,
    )
    # dist can still hold wheels from earlier builds.
    whl_path = max(glob.glob(os.path.join(wheel_dir, "*.whl")), key=os.path.getmtime)
    logger.info(f"whl_path is {whl_path}")
    return whl_path


def install_plugin_build_output(output_folder: str, plugin_folder: str):
    """
    Copies the compiled binaries and resources from the given output folder to the given plugin folder
    """

    logger.info(f"Copying binaries and resources to {plugin_folder}")
    # Copy the Binaries, Content and Resources subfolders to the plugin folder, ignoring .pdb files
    shutil.copytree(
        os.path.join(output_folder, "Binaries"),
        os.path.join(plugin_folder, "Binaries"),
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("*.pdb"),
    )
    shutil.copytree(
        os.path.join(output_folder, "Resources"),
        os.path.join(plugin_folder, "Resources"),
        dirs_exist_ok=True,
    )
    shutil.copytree(
        os.path.join(output_folder, "Content"),
        os.path.join(plugin_folder, "Content"),
        dirs_exist_ok=True,
    )
    shutil.copy2(os.path.join(output_folder, f"{PLUGIN_FOLDER_NAME}.uplugin"), plugin_folder)


def install_test_content(plugin_folder: str):
    """
    Copies test data to the destination plugin folder
    """

    logger.info(f"Copying test content to {plugin_folder}")

    source_root = get_source_root()

    template_extension = os.path.join(
        "Source", "UnrealDeadlineCloudService", "Private", "Tests", "openjd_templates"
    )
    template_dir = os.path.join(source_root, "src", "unreal_plugin", template_extension)
    if not os.path.exists(template_dir):
        raise Exception(f"Could not find openjd_templates directory at {template_dir}")

    template_dest_dir = os.path.join(plugin_folder, template_extension)
    shutil.copytree(
        template_dir,
        template_dest_dir,
        dirs_exist_ok=True,
    )


def find_unreal_python_dir(engine_root: str) -> Optional[str]:
    """
    Returns the directory holding the Win64 Python interpreter bundled with the
    Unreal Engine installation, or None if there is none.

    Unreal Engine 5.8 and earlier ship it at Engine/Binaries/ThirdParty/Python3/Win64.
    Unreal Engine 5.9 and later put it under a Python version directory, such as
    Engine/Binaries/ThirdParty/Python3/3.13/Win64. If several version directories
    exist, the highest version is used.

    :param engine_root: Path to root of Unreal Engine installation
    """
    python3_root = os.path.join(engine_root, "Engine", "Binaries", "ThirdParty", "Python3")

    unversioned_dir = os.path.join(python3_root, "Win64")
    if os.path.exists(os.path.join(unversioned_dir, "python.exe")):
        return unversioned_dir

    versioned_dirs = []
    for python_exe in glob.glob(
        os.path.join(glob.escape(python3_root), "*", "Win64", "python.exe")
    ):
        win64_dir = os.path.dirname(python_exe)
        version = os.path.basename(os.path.dirname(win64_dir))
        if _is_numeric_version(version):
            versioned_dirs.append((_version_key(version), win64_dir))

    if not versioned_dirs:
        return None
    return max(versioned_dirs)[1]


def get_unreal_python_path(engine_root: str) -> str:
    """
    Returns the path to the Win64 python.exe bundled with the Unreal Engine installation.

    :param engine_root: Path to root of Unreal Engine installation
    :raises Exception: If the installation has no bundled Python
    """
    python_dir = find_unreal_python_dir(engine_root)
    if python_dir is None:
        python3_root = os.path.join(engine_root, "Engine", "Binaries", "ThirdParty", "Python3")
        raise Exception(
            f"Could not find a Python executable at {os.path.join(python3_root, 'Win64', 'python.exe')} "
            + f"or {os.path.join(python3_root, '<version>', 'Win64', 'python.exe')}, please supply an --engine-root to a valid Unreal installation or set UE_INSTALL_ROOT to "
            + "the folder where Unreal is installed (Should contain UE_VERSION.NUM subfolders)"
        )
    return os.path.join(python_dir, "python.exe")


def install_whl_to_plugin(whl_path: str, engine_root: str, plugin_folder: str):
    """
    Installs the given .whl file to the given plugin folder with the Python of the given Unreal Engine installation

    :param whl_path: Path to .whl file
    :param engine_root: Path to root of Unreal Engine installation
    :param plugin_folder: Path to the plugin folder to install into
    """

    python_path = get_unreal_python_path(engine_root)

    plugin_libraries_path = os.path.join(plugin_folder, "Content", "Python", "libraries")

    # Pip install the .whl file to the plugin libraries path.
    # --force-reinstall is required because pip install -t still checks the
    # interpreter's own site-packages for already-satisfied dependencies.
    # Without it, an older 'deadline' in UE Python's Lib/site-packages causes
    # pip to skip installing the required version into the target directory.
    #
    # [console] because this installs the submitter, which needs AWS Console sign-in
    # (awscrt): the wheel's own Requires-Dist deliberately omits the extra so the adaptor
    # packaging never resolves awscrt (see pyproject.toml). install_whl_global below
    # installs the worker-side adaptor and must NOT request it.
    logger.info(f"Installing {whl_path} to {plugin_libraries_path}")
    result = subprocess.run(
        [
            python_path,
            "-m",
            "pip",
            "install",
            f"{whl_path}[console]",
            "-t",
            plugin_libraries_path,
            "--force-reinstall",
        ],
        check=True,
    )
    logger.info(f"Install result: {result.returncode}")


def install_plugin(
    engine_root: str,
    output_folder: str,
    whl_path: str,
    binaries: bool,
    interactive: bool = False,
) -> bool:
    """
    Stages the plugin in dist/UnrealDeadlineCloudService from the compiled binaries and resources in the given output
    folder and the installed whl file, then copies it into the given Unreal Engine installation.

    :param engine_root: Path to root of Unreal Engine installation
    :param output_folder: Path to folder where runuat has output the plugin binaries and resources to
    :param whl_path: Path to compiled .whl file to install
    :param binaries: Whether the output folder holds newly built binaries
    :param interactive: Ask before copying when that needs administrator rights or replaces an installed plugin
    :return: False if the user chose not to copy the plugin into the engine
    """

    staged_folder = os.path.join(get_source_root(), "dist", PLUGIN_FOLDER_NAME)
    if os.path.exists(staged_folder):
        shutil.rmtree(staged_folder)
    if binaries:
        install_plugin_build_output(output_folder, staged_folder)
    install_whl_to_plugin(whl_path, engine_root, staged_folder)

    if interactive:
        return copy_plugin_interactively(staged_folder, engine_root)
    copy_plugin(staged_folder, get_plugin_folder(engine_root))
    return True


def copy_plugin(staged_folder: str, plugin_folder: str, progress: bool = False):
    """
    Copies the staged plugin into the engine. A staged plugin with binaries replaces the installed one; one without
    binaries (--no-binaries) only updates its files.

    :param progress: Print a progress bar that updates as files are copied
    """

    if os.path.isdir(os.path.join(staged_folder, "Binaries")) and os.path.exists(plugin_folder):
        logger.info(f"Removing existing plugin folder at {plugin_folder}")
        shutil.rmtree(plugin_folder)
    logger.info(f"Copying {staged_folder} to {plugin_folder}")

    files_total = max(sum(len(files) for _, _, files in os.walk(staged_folder)), 1)
    files_copied = 0

    def copy_with_progress(source: str, destination: str) -> str:
        nonlocal files_copied
        shutil.copy2(source, destination)
        files_copied += 1
        filled = 20 * files_copied // files_total
        print(
            f"\r[{'#' * filled}{'-' * (20 - filled)}] {100 * files_copied // files_total}%  "
            f"{files_copied:,} / {files_total:,} files",
            end="",
            flush=True,
        )
        return destination

    shutil.copytree(
        staged_folder,
        plugin_folder,
        dirs_exist_ok=True,
        copy_function=copy_with_progress if progress else shutil.copy2,
    )
    if progress:
        print()
    logger.info(f"Plugin installed to {plugin_folder}")


def copy_plugin_in_window(staged_folder: str, plugin_folder: str):
    """
    Runs in the window that copy_plugin_elevated opens. Copies with a progress bar, and on failure keeps the window
    open until the user has read the error.
    """

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW("Deadline Cloud: copying plugin files")
    try:
        copy_plugin(staged_folder, plugin_folder, progress=True)
    except Exception:
        print()
        traceback.print_exc()
        input("Copying the plugin files failed. Press Enter to close this window. ")
        sys.exit(1)


def copy_plugin_elevated(staged_folder: str, plugin_folder: str) -> bool:
    """
    Runs copy_plugin_in_window in a new window with administrator rights, which Windows asks the user to approve.

    :return: False if the user declined or the copy failed
    """

    arguments = subprocess.list2cmdline(
        [os.path.abspath(__file__), "--copy-plugin", staged_folder, plugin_folder]
    )

    def quote(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    # Stop makes a declined approval fail the command, rather than exit with $null's code of 0.
    command = (
        "$ErrorActionPreference = 'Stop'; "
        f"exit (Start-Process -FilePath {quote(sys.executable)} -ArgumentList {quote(arguments)} "
        "-Verb RunAs -Wait -PassThru).ExitCode"
    )
    return subprocess.run(["powershell.exe", "-NoProfile", "-Command", command]).returncode == 0


def copy_plugin_interactively(staged_folder: str, engine_root: str) -> bool:
    """
    Copies the staged plugin into the engine after asking for administrator rights if they're needed, and for
    permission to replace an installed plugin.

    :return: False if the plugin wasn't copied
    """

    plugin_folder = get_plugin_folder(engine_root)
    needs_admin = not can_write_plugins(engine_root)
    installed = os.path.exists(plugin_folder)
    print()
    copy = not needs_admin or ask_yes(
        f"Administrator permissions required to copy plugin files to {plugin_folder}. Copy files now?"
    )
    if copy and installed:
        copy = ask_yes(f"{plugin_folder} already exists. Overwrite?")

    if copy:
        print(f"Copying files to {plugin_folder}. This may take a few minutes...")
    if copy and not needs_admin:
        copy_plugin(staged_folder, plugin_folder)
        return True
    if copy and copy_plugin_elevated(staged_folder, plugin_folder):
        logger.info(f"Plugin installed to {plugin_folder}")
        return True
    if copy:
        print("Copying the plugin files didn't finish.")
        # copy_plugin removes an installed plugin before copying one with binaries.
        if installed and os.path.isdir(os.path.join(staged_folder, "Binaries")):
            print("The old plugin may have been removed.")
    print(f"To finish installing, copy {staged_folder} to {plugin_folder}.")
    return False


def install_whl_global(whl_path: str):
    """
    Installs the given .whl file to the global python interpreter.

    Done in two passes so iterative dev builds reliably overwrite installed
    files without paying the dependency-resolve cost on every build:

    1. ``pip install <whl>`` — resolves and installs deps the first time;
       on subsequent builds where deps are already satisfied this is a fast
       metadata check.
    2. ``pip install <whl> --force-reinstall --no-deps`` — overwrites the
       package's own files even when the version string is unchanged, which
       the previous --upgrade strategy would silently skip.

    Unlike install_whl_to_plugin, this deliberately does not request the
    ``[console]`` extra: it installs the worker-side adaptor, which runs with
    host-provided credentials and never takes the console sign-in path.

    :param whl_path: Path to whl file
    """

    if not os.path.exists(whl_path):
        raise Exception(f"Could not find .whl file at {whl_path}")

    # Pass 1: ensure dependencies are present.
    logger.info(f"Installing {whl_path} dependencies to global interpreter")
    subprocess.run(
        ["python", "-m", "pip", "install", whl_path],
        check=True,
    )

    # Pass 2: force-overwrite the package itself so iterative builds with the
    # same version string actually replace files on disk.
    logger.info(f"Force-reinstalling {whl_path} to global interpreter")
    result = subprocess.run(
        ["python", "-m", "pip", "install", whl_path, "--force-reinstall", "--no-deps"],
        check=True,
    )
    logger.info(f"Install result: {result.returncode}")


def find_engine_root(version: Optional[str] = None) -> str:
    """
    Find the latest version of Unreal Engine

    Searches UE_INSTALL_ROOT if it is set, otherwise the default install locations.

    :return: Path to root of engine
    """

    ue_install_root = os.environ.get("UE_INSTALL_ROOT")
    if ue_install_root:
        return find_unreal_engine(os.path.expanduser(ue_install_root), version)
    return find_unreal_engine_in_roots(
        [os.path.expanduser(root) for root in DEFAULT_UE_INSTALL_ROOTS], version
    )


def find_runuat(engine_root: str) -> str:
    """
    Check if the "RunUAT.bat" file exists in the expected location for this Engine root, raise an exception if not

    :param engine_root: Path to root of Unreal Engine installation

    :return: Path to RunUAT in the given Unreal Engine installation
    """
    if not engine_root:
        engine_root = find_engine_root()
    runuat_path = os.path.join(engine_root, "Engine", "Build", "BatchFiles", "RunUAT.bat")
    if not os.path.exists(runuat_path):
        raise Exception(
            f"Could not find RunUAT.bat at {runuat_path}, please supply an --engine-root to a valid Unreal installation or set UE_INSTALL_ROOT to "
            + "the folder where Unreal is installed (Should contain UE_VERSION.NUM subfolders)"
        )
    logger.info(f"Found RunUAT.bat at {runuat_path}")
    return runuat_path


def get_source_root() -> str:
    """
    Return the path of the root of the deadline-cloud-for-unreal-engine source.  Assumes it's 1 folder up from the directory this
    file lives in, which is in a "/scripts/" subfolder off the root
    """

    current_dir = os.path.dirname(os.path.abspath(__file__))

    # Get the parent directory
    parent_dir = os.path.dirname(current_dir)
    return parent_dir


def get_input_uplugin_path() -> str:
    """
    Return the path of the .uplugin file to build.  Assumes cwd is the root of deadline-cloud-for-unreal-engine

    :return: Path to .uplugin file within repo
    """

    uplugin_path = os.path.join(
        get_source_root(), "src", "unreal_plugin", "UnrealDeadlineCloudService.uplugin"
    )
    if not os.path.exists(uplugin_path):
        raise Exception(
            f"Could not find UnrealDeadlineCloudService.uplugin at expected path {uplugin_path}, please run this script from the root of the repo"
        )
    return uplugin_path


def build_plugin(runuat_path: str, plugin_input_folder: str, output_folder: str):
    """
    Run the RunUAT.bat file to build the plugin

    :param runuat_path: Path to RunUAT.bat file
    :param plugin_input_folder: Path to .uplugin file to build
    :param output_folder: Path to folder to build the plugin in
    """

    logger.info("Building plugin...")
    # Build the plugin
    result = subprocess.run(
        [
            runuat_path,
            "BuildPlugin",
            f"-Plugin={plugin_input_folder}",
            f"-package={output_folder}",
        ],
        check=True,
    )
    if result.returncode != 0:
        raise Exception(f"Build failed {result.returncode}")


def _warn_if_deadline_worker_service_running():
    """Warn the user if the DeadlineWorker service is running and needs a restart."""
    if sys.platform != "win32":
        return
    try:
        result = subprocess.run(
            ["sc", "query", "DeadlineWorker"],
            capture_output=True,
            text=True,
        )
        if "RUNNING" in result.stdout:
            logger.warning(
                "The DeadlineWorker service is currently running. "
                "Restart it to pick up the new code: Restart-Service DeadlineWorker"
            )
    except Exception:
        pass


def install_worker_dependencies():
    """
    Installs the dependencies required for the worker plugin to function
    """

    logger.info("Installing worker dependencies...")
    subprocess.run(
        [
            "python",
            "-m",
            "pip",
            "install",
            "deadline-cloud-worker-agent",
            "--upgrade",
            "--upgrade-strategy",
            "eager",
        ],
        check=True,
        stderr=subprocess.PIPE,
    )


def unreal_python_has_deadline_installed(engine_root: str) -> Tuple[bool, Optional[str]]:
    """
    Test if deadline appears to already be installed to the "Unreal" version of Python's
    libraries folder where it could potentially take precedence over what we're installing
    """
    if sys.platform != "win32":
        return False, None
    python_dir = find_unreal_python_dir(engine_root)
    if python_dir is None:
        return False, None
    python_libs_folder = os.path.join(python_dir, "Lib")
    deadline_folder = os.path.join(python_libs_folder, "deadline")

    if os.path.exists(deadline_folder):
        return True, deadline_folder

    return False, deadline_folder


def long_paths_enabled() -> bool:
    """
    Test if Windows long paths are enabled by attempting to create a long path.
    We need to support both Admin and non Admin usage, so rather than attempt to check
    the registry we'll simply try to create a file in a folder which exceeds the path limit
    and catch possible exceptions.
    """

    # We're only interested in checking on Windows currently
    if sys.platform != "win32":
        return True

    # Create a temporary directory as our base
    with tempfile.TemporaryDirectory() as temp_base:
        try:
            # Create a path that exceeds the traditional 260 character limit
            long_name = "a" * 250  # Do not exceeed 255 character directory name/file name limit
            long_path = os.path.join(temp_base, long_name)

            # Validate that a folder can be created which exceeds 260 characters
            os.makedirs(long_path, exist_ok=True)

            # Validate that a file can be created in that folder
            test_file = os.path.join(long_path, "some_long_path_test.txt")
            with open(test_file, "w") as f:
                f.write("Test successful")

            # Long paths appear to be enabled
            return True

        except (OSError, FileNotFoundError, PermissionError) as e:
            # If we get an error about the path being too long, then long paths are not enabled
            if "path too long" in str(e).lower() or "cannot find the path" in str(e).lower():
                return False

            # For other errors, print but still return False as we couldn't create the long path
            print(f"Error during long path test: {e}")
            return False


def check_running_unreal_processes():
    """
    Check for running Unreal Engine processes that might interfere with the build.

    Returns:
        bool: True if any Unreal processes are running, False otherwise
    """
    if sys.platform != "win32":
        return False

    target_names = {"unrealeditor.exe", "unrealeditor-cmd.exe"}
    unreal_processes = []
    try:
        # tasklist /FO CSV /NH outputs: "Image Name","PID","Session Name","Session#","Mem Usage"
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError) as e:
        logger.warning(f"Could not check for running Unreal processes: {e}")
        return False

    for row in csv.reader(result.stdout.splitlines()):
        if len(row) < 2:
            continue
        name, pid = row[0], row[1]
        if name.lower() in target_names:
            unreal_processes.append({"name": name, "pid": pid})

    if unreal_processes:
        logger.warning(
            "WARNING: Found running Unreal Engine processes that may interfere with the build:"
        )
        for proc in unreal_processes:
            logger.warning(f"  - {proc['name']} (PID: {proc['pid']})")
        logger.warning(
            "Consider closing these processes before building to avoid file locking issues."
        )
        return True

    return False


def check_configuration_warnings(engine_root: str):
    """
    Check for common configuration issues which may prevent successful jobs
    """
    # Check for running Unreal processes
    check_running_unreal_processes()

    if long_paths_enabled():
        logger.info("Long paths are enabled")
    else:
        logger.warning(
            "Windows long paths are not enabled.  Please see "
            "https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-windows-long-paths"
            "for instructions on enabling."
        )

    deadline_installed, deadline_path = unreal_python_has_deadline_installed(engine_root)
    if deadline_installed:
        logger.warning(
            f"deadline appears to be installed at {deadline_path}.  Please uninstall the deadline tools from this location"
            "to prevent conflicts."
        )


def build_and_install(
    engine_root: str = "",
    uplugin_path: str = "",
    output_folder: str = "",
    install: bool = False,
    worker: bool = False,
    binaries: bool = True,
    test: bool = False,
    version: str = "",
    interactive: bool = False,
):
    """
    Build the plugin and optionally install it to the given Unreal Engine installation

    :param engine_root: Path to root of Unreal Engine installation
    :param uplugin_path: Path to .uplugin file to build
    :param output_folder: Path to folder to build the plugin in
    :param install: Whether to install the plugin to the Unreal Engine installation
    :param worker: Whether to install the plugin as a worker plugin to the global python interpreter
    :param binaries: Should binaries be included in the installation
    :param test: Should test content be included in the plugin installation
    :param version: Specific version to use if found
    :param interactive: Ask before copying the plugin into the engine when that needs administrator rights or
        replaces an installed plugin
    """

    logger.info("Beginning build...")

    # Find the latest version of Unreal Engine
    if not engine_root:
        engine_root = find_engine_root(version)

    check_configuration_warnings(engine_root)

    runuat_path = find_runuat(engine_root)

    # With no output_folder given, build into a temporary folder that is removed once the plugin
    # is installed. RunUAT gets a path that doesn't exist yet, like a caller-given new folder.
    # A build-only run keeps it, since the package is then its only output.
    temp_root = None if output_folder else tempfile.mkdtemp()
    if temp_root:
        output_folder = os.path.join(temp_root, "package")

    # Either input_folder path to .uplugin is given, or we assume you're in the root of the repo
    plugin_input_folder = uplugin_path or get_input_uplugin_path()

    try:
        # Before the RunUAT build, so an engine whose Python is too old fails in seconds.
        whl_path = build_whl(engine_root)

        if binaries:
            build_plugin(runuat_path, plugin_input_folder, output_folder)

        if install and not install_plugin(
            engine_root, output_folder, whl_path, binaries, interactive=interactive
        ):
            sys.exit(1)
    finally:
        if temp_root and install:
            shutil.rmtree(temp_root, ignore_errors=True)

    if worker:
        install_whl_global(whl_path)
        install_worker_dependencies()
        _warn_if_deadline_worker_service_running()

    if test:
        install_test_content(get_plugin_folder(engine_root))


def main():

    parser = argparse.ArgumentParser(
        description="Build the Deadline Cloud plugin for Unreal Engine"
    )
    parser.add_argument(
        "--engine-root",
        type=str,
        help="Path to the root of the Unreal Engine installation.  Attempts to find latest version if not provided.",
    )
    parser.add_argument(
        "--ueversion",
        type=str,
        help="Assuming default engine root, attempts to find the given version within",
    )
    parser.add_argument(
        "--uplugin-path",
        type=str,
        help="Path to the .uplugin file for the plugin to build.  Assumes the .uplugin at the default path within this repository if not provided.",
    )
    parser.add_argument(
        "--output-folder",
        type=str,
        help="Path to the output folder for the plugin build.  Creates and uses a temporary folder if not provided.",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="Install the plugin to the Unreal Engine installation",
    )
    parser.add_argument(
        "--worker",
        action="store_true",
        help="Install the plugin as a worker plugin to the global python interpreter, including the built .whl and worker dependencies.  Generally should be paired with --install.  Requires admin/elevated privileges on Windows; the submitter-only --install path does not.",
    )
    parser.add_argument(
        "--no-binaries",
        default=False,
        action="store_true",
        help="Skip building new binaries",
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Include test content in the destination plugin install",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="List the Unreal Engine installs found and ask which one to use, unless --engine-root or --ueversion chooses it, and check that it's ready for the build.  Asks before copying the plugin into the engine when that needs administrator rights or replaces an installed plugin.  Waits for input, so it's for interactive use.  Generally should be paired with --install.",
    )
    # Used by copy_plugin_elevated to run only the copy with administrator rights.
    parser.add_argument("--copy-plugin", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.copy_plugin:
        copy_plugin_in_window(*args.copy_plugin)
        return

    build_and_install(
        engine_root=(
            choose_engine_interactively(args.engine_root, args.ueversion)
            if args.interactive
            else args.engine_root
        ),
        uplugin_path=args.uplugin_path,
        output_folder=args.output_folder,
        install=args.install,
        worker=args.worker,
        binaries=not args.no_binaries,
        test=args.test,
        version=args.ueversion,
        interactive=args.interactive,
    )


if __name__ == "__main__":
    main()
