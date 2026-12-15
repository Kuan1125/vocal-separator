@echo off
chcp 65001 >nul
title Vocal / Instrumental Separator - install
cd /d "%~dp0"
echo ============================================================
echo  Vocal / Instrumental Separator - install
echo  This takes a while the first time (about 3-4 GB download).
echo ============================================================
echo.

rem ---- 1. Python 3.12 (3.10-3.12 also work)
set "PY="
for %%V in (3.12 3.11 3.10) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python 3.10 - 3.12 was not found.
  echo Install Python 3.12 from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run install.bat again.
  pause
  exit /b 1
)
echo [1/5] Python: %PY%

rem ---- 2. venv
if not exist "venv\Scripts\python.exe" (
  echo [2/5] Creating venv ...
  %PY% -m venv venv || goto :fail
) else (
  echo [2/5] venv already exists
)
set "VPY=%~dp0venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip --disable-pip-version-check -q || goto :fail

rem ---- 3. PyTorch: CUDA build when an NVIDIA GPU is present, otherwise CPU
where nvidia-smi >nul 2>&1
if %errorlevel%==0 (
  echo [3/5] NVIDIA GPU found: installing PyTorch with CUDA 12.4 ...
  "%VPY%" -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cu124 --disable-pip-version-check || goto :fail
) else (
  echo [3/5] No NVIDIA GPU found: installing the CPU version of PyTorch ^(separation will be slow^) ...
  "%VPY%" -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu --disable-pip-version-check || goto :fail
)

rem ---- 4. other packages
echo [4/5] Installing packages ...
"%VPY%" -m pip install -r requirements.txt --disable-pip-version-check || goto :fail

rem ---- 5. models + ffmpeg, shortcuts
echo [5/5] Downloading models and ffmpeg ...
"%VPY%" tools\download_models.py || goto :fail
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\make_shortcuts.ps1"

echo.
echo Done! Open the app with the desktop shortcut or start.bat.
pause
exit /b 0

:fail
echo.
echo Install stopped with an error. Check your internet connection and run install.bat again
echo ^(finished steps are skipped^).
pause
exit /b 1
