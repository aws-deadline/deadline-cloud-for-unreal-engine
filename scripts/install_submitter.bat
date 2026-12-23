@echo off
rem No EnableDelayedExpansion: it would strip "!" from paths.
setlocal EnableExtensions
title Deadline Cloud submitter setup for Unreal Engine

rem build_plugin.py runs from the repo root, and "Run as administrator" starts batch files in System32.
cd /d "%~dp0.."

rem Opening the .bat from inside a ZIP in Explorer extracts only this file.
if not exist "scripts\build_plugin.py" (
    echo The rest of the submitter files are missing.
    echo If you downloaded a ZIP, extract the whole ZIP first, then run install_submitter.bat from the extracted folder.
    goto fail
)

rem Any engine's Python can run build_plugin.py: it installs with the chosen engine's own Python.
call :find_python
if not defined UE_PYTHON (
    echo No Unreal Engine installs were found. Install Unreal Engine, then run this again.
    goto fail
)
"%UE_PYTHON%" scripts\build_plugin.py --install --interactive
rem Not "if errorlevel 1": a Python stopped with Ctrl+C exits with a negative code.
if %ERRORLEVEL% neq 0 goto fail

echo.
echo Setup finished. To submit a test render, see:
echo https://docs.aws.amazon.com/deadline-cloud/latest/userguide/epic-unreal-engine.html#unreal-engine-test-render
echo.
pause
exit /b 0

:fail
echo.
echo Setup didn't finish. See the messages above.
echo.
pause
exit /b 1

:find_python
set "UE_PYTHON="
for %%v in (64 32) do (
    for /f "tokens=2,*" %%a in ('reg query "HKLM\SOFTWARE\EpicGames\Unreal Engine" /s /v InstalledDirectory /reg:%%v 2^>nul ^| findstr /i /c:"InstalledDirectory"') do call :check_engine "%%b"
)
for /d %%d in ("%ProgramFiles%\Epic Games\UE_*" "%USERPROFILE%\Epic Games\UE_*") do call :check_engine "%%~d"
exit /b 0

:check_engine
if defined UE_PYTHON exit /b 0
set "PYTHON3=%~1\Engine\Binaries\ThirdParty\Python3"
if exist "%PYTHON3%\Win64\python.exe" set "UE_PYTHON=%PYTHON3%\Win64\python.exe"
if defined UE_PYTHON exit /b 0
for /d %%d in ("%PYTHON3%\*") do if exist "%%~d\Win64\python.exe" set "UE_PYTHON=%%~d\Win64\python.exe"
exit /b 0
