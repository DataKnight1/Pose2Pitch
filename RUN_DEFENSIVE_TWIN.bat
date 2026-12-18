@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Defensive Twin - Setup and Run

echo ===============================================================
echo  DEFENSIVE TWIN - FULL DATA SETUP + PROCESSING + WEB APP
echo ===============================================================
echo.
echo First run downloads the two official SkillCorner pose-enabled games.
echo Tracking/event/match data comes from SkillCorner GitHub; full body-pose
echo archives come from SkillCorner's official Hugging Face dataset because
echo GitHub does not host the full pose archives.
echo This can download more than 1 GB and processing may take several minutes.
echo Later launches skip these steps while nothing has changed.
echo.

rem A repeat launch with nothing changed starts the app at once. "RUN_DEFENSIVE_TWIN.bat setup" forces the setup.
if exist ".venv\Scripts\python.exe" if /i not "%~1"=="setup" (
    ".venv\Scripts\python.exe" scripts\pipeline\launch_ready.py --check >nul 2>nul
    if not errorlevel 1 (
        echo Nothing changed since the last setup: starting the app now.
        echo To repeat the setup, run RUN_DEFENSIVE_TWIN.bat setup
        goto :start
    )
)

where py >nul 2>nul
if %errorlevel%==0 (
    set "PYLAUNCH=py -3"
) else (
    where python >nul 2>nul
    if %errorlevel% neq 0 (
        echo ERROR: Python 3.11+ was not found.
        echo Install Python from https://www.python.org/downloads/ and rerun.
        pause
        exit /b 1
    )
    set "PYLAUNCH=python"
)

rem The pinned dependencies (NumPy 2.3) need Python 3.11 or newer.
%PYLAUNCH% -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>nul
if errorlevel 1 goto :old_python

if not exist ".venv\Scripts\python.exe" (
    echo [1/6] Creating Python virtual environment...
    %PYLAUNCH% -m venv .venv
    if errorlevel 1 goto :fail
) else (
    echo [1/6] Virtual environment already exists.
)

call ".venv\Scripts\activate.bat"
python -c "import sys; raise SystemExit(sys.version_info < (3, 11))" >nul 2>nul
if errorlevel 1 (
    echo ERROR: the existing .venv uses Python older than 3.11.
    echo Delete the .venv folder and rerun with Python 3.11 or newer.
    pause
    exit /b 1
)

echo [2/6] Installing/updating Python dependencies...
python -m pip install --disable-pip-version-check --upgrade pip
if errorlevel 1 goto :fail
python -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail

echo [3/6] Downloading official SkillCorner source data (skips valid existing files)...
python scripts\pipeline\bootstrap.py --download
if errorlevel 1 goto :fail

echo [4/6] Processing match, tracking, events, phases and 3D pose...
python scripts\pipeline\bootstrap.py --process
if errorlevel 1 goto :fail

echo [5/6] Building the derived tables used by Insights and Match Studio...
python scripts\pipeline\bootstrap.py --materialize
if errorlevel 1 goto :fail

rem Remember this setup, so the next launch can skip it while nothing changes.
python scripts\pipeline\launch_ready.py --stamp >nul 2>nul

echo [6/6] Starting the app
:start
echo Pose2Pitch runs at http://127.0.0.1:8000
echo Close this terminal or press CTRL+C to stop the application.
".venv\Scripts\python.exe" -m pose2pitch --open
exit /b %errorlevel%

:old_python
echo ERROR: Python 3.11 or newer is required ^(the pinned NumPy 2.3 needs it^).
echo Install it from https://www.python.org/downloads/ and rerun.
pause
exit /b 1

:fail
echo.
echo ===============================================================
echo SETUP FAILED. Review the error above and logs\bootstrap.log.
echo Existing downloads are retained and the next run will resume/skip them.
echo ===============================================================
pause
exit /b 1
