@echo off
rem No EnableDelayedExpansion: it would strip "!" from paths.
setlocal EnableExtensions
title Deadline Cloud submitter setup for Unreal Engine

rem build_plugin.py runs from the repo root, and "Run as administrator" starts batch files in System32.
cd /d "%~dp0.."

echo This sets up the AWS Deadline Cloud submitter plugin in Unreal Engine.
echo.
echo Please close the Visual Studio Installer and Unreal Engine before proceeding.
set /p "CONTINUE=Press Enter to continue. "
echo.

call :find_engines
if "%ENGINE_COUNT%"=="0" goto no_engines
call :choose_engine

call :check_write_access || goto needs_admin
call :check_long_paths
call :check_visual_studio || goto fail
call :find_python || goto fail

echo.
set /p "CONTINUE=Press Enter to install the plugin into %ENGINE_ROOT%. "
echo.
"%UE_PYTHON%" scripts\build_plugin.py --install --engine-root "%ENGINE_ROOT%"
if errorlevel 1 goto fail

echo.
echo Setup finished. To submit a test render, see:
echo https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-test-render
echo.
pause
exit /b 0

:no_engines
echo No Unreal Engine installs were found. Install Unreal Engine, then run this again.
goto fail

:needs_admin
echo.
echo Installing into %ENGINE_ROOT% needs administrator rights.
echo Right-click install_submitter.bat and choose "Run as administrator".
goto fail

:fail
echo.
echo Setup didn't finish. See the messages above.
echo.
pause
exit /b 1

:find_engines
set ENGINE_COUNT=0
set "FOUND=%TEMP%\deadline_unreal_found.txt"
set "SORTED=%TEMP%\deadline_unreal_sorted.txt"
type nul > "%FOUND%"
for %%v in (64 32) do (
    for /f "tokens=2,*" %%a in ('reg query "HKLM\SOFTWARE\EpicGames\Unreal Engine" /s /v InstalledDirectory /reg:%%v 2^>nul ^| findstr /i /c:"InstalledDirectory"') do >>"%FOUND%" echo %%b
)
for /d %%d in ("%ProgramFiles%\Epic Games\UE_*" "%USERPROFILE%\Epic Games\UE_*") do >>"%FOUND%" echo %%~d
rem Full path, so a GNU sort earlier on PATH isn't used instead.
"%SystemRoot%\System32\sort.exe" /r "%FOUND%" /o "%SORTED%"
for /f "usebackq delims=" %%p in ("%SORTED%") do call :add_engine "%%p"
del "%FOUND%" "%SORTED%"
exit /b 0

:add_engine
set "CANDIDATE=%~f1"
if "%CANDIDATE:~-1%"=="\" set "CANDIDATE=%CANDIDATE:~0,-1%"
if not exist "%CANDIDATE%\Engine\Build\BatchFiles\RunUAT.bat" exit /b 0
set "LISTED="
for /l %%i in (1,1,%ENGINE_COUNT%) do call :is_listed %%i
if defined LISTED exit /b 0
set /a ENGINE_COUNT+=1
set "ENGINE_%ENGINE_COUNT%=%CANDIDATE%"
exit /b 0

:is_listed
call set "LISTED_ENGINE=%%ENGINE_%1%%"
if /i "%LISTED_ENGINE%"=="%CANDIDATE%" set "LISTED=1"
exit /b 0

:choose_engine
echo Unreal Engine installs found:
for /l %%i in (1,1,%ENGINE_COUNT%) do call :print_engine %%i
echo.
:ask_engine
set "PICK=1"
set /p "PICK=Choose an Unreal Engine [1]: "
set "PICK=%PICK:"=%"
set "VALID="
for /l %%i in (1,1,%ENGINE_COUNT%) do if "%PICK%"=="%%i" set "VALID=1"
if not defined VALID (
    echo Enter a number from the list.
    goto ask_engine
)
call set "ENGINE_ROOT=%%ENGINE_%PICK%%%"
exit /b 0

:print_engine
call set "LISTED_ENGINE=%%ENGINE_%1%%"
echo   %1  %LISTED_ENGINE%
exit /b 0

:ask_yes
set "ANSWER=Y"
set /p "ANSWER=%~1 [Y/n] "
set "ANSWER=%ANSWER:"=%"
if not defined ANSWER exit /b 1
if /i "%ANSWER:~0,1%"=="Y" exit /b 0
exit /b 1

:check_write_access
set "WRITE_TEST=%ENGINE_ROOT%\Engine\Plugins\deadline_write_test.tmp"
(type nul > "%WRITE_TEST%") 2>nul
if not exist "%WRITE_TEST%" exit /b 1
del "%WRITE_TEST%"
exit /b 0

:check_long_paths
reg query "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled 2>nul | find "0x1" >nul && exit /b 0
echo.
call :ask_yes "Windows long paths are off. Turn them on?" || exit /b 0
reg add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" /v LongPathsEnabled /t REG_DWORD /d 1 /f >nul 2>&1 && (echo Long paths are now on.& exit /b 0)
echo That needs administrator rights. To turn them on manually, see:
echo https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-windows-long-paths
exit /b 0

:check_visual_studio
set "VS_INSTALLER=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer"
if not exist "%VS_INSTALLER%\vswhere.exe" goto no_visual_studio
rem The installer folder's name has parentheses, which break "for /f", so vswhere's output goes through files.
"%VS_INSTALLER%\vswhere.exe" -latest -products * -property installationPath > "%TEMP%\deadline_vs_latest.txt"
"%VS_INSTALLER%\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Workload.NativeDesktop Microsoft.VisualStudio.Component.VC.Tools.x86.x64 Microsoft.Net.Component.4.8.1.SDK -property installationPath > "%TEMP%\deadline_vs_ready.txt"
set "VS_LATEST="
set "VS_READY="
set /p VS_LATEST=<"%TEMP%\deadline_vs_latest.txt"
set /p VS_READY=<"%TEMP%\deadline_vs_ready.txt"
del "%TEMP%\deadline_vs_latest.txt" "%TEMP%\deadline_vs_ready.txt"
if not defined VS_LATEST goto no_visual_studio
echo.
echo Using Visual Studio at %VS_LATEST%
echo Check that it supports your Unreal Engine version:
echo https://dev.epicgames.com/documentation/unreal-engine/setting-up-visual-studio-development-environment-for-cplusplus-projects-in-unreal-engine
if /i "%VS_READY%"=="%VS_LATEST%" exit /b 0
echo.
call :ask_yes "Visual Studio is missing components the build needs. Add them now?" || exit /b 0
start "" "%VS_INSTALLER%\setup.exe" modify --installPath "%VS_LATEST%" --add "Microsoft.VisualStudio.Workload.NativeDesktop;includeRecommended" --add Microsoft.Net.Component.4.8.1.SDK
echo In the Visual Studio Installer, choose Modify, then close it when it finishes.
set /p "CONTINUE=Press Enter to continue. "
exit /b 0

:no_visual_studio
echo.
echo Visual Studio isn't installed. Install it as described in the user guide:
echo https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-install-build-tools
exit /b 1

:find_python
set "UE_PYTHON=%ENGINE_ROOT%\Engine\Binaries\ThirdParty\Python3\Win64\python.exe"
if exist "%UE_PYTHON%" exit /b 0
set "UE_PYTHON="
for /d %%d in ("%ENGINE_ROOT%\Engine\Binaries\ThirdParty\Python3\*") do if exist "%%~d\Win64\python.exe" set "UE_PYTHON=%%~d\Win64\python.exe"
if defined UE_PYTHON exit /b 0
echo.
echo Couldn't find the Python that comes with Unreal Engine in %ENGINE_ROOT%.
exit /b 1
