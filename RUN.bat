@echo off
setlocal
if /i "%~1"=="ESP32" goto :launch

if "%~1"=="" (
    if /i not "%CD%"=="x:\DOOR" if /i not "%CD%"=="X:\DOOR" (
        if exist "X:\Stegano-master\RUN.bat" (
            call "X:\Stegano-master\RUN.bat"
            exit /b %ERRORLEVEL%
        )
    )
)

echo.
echo ==================================================================
echo  SENTINEL - ESP32 MULTIMODAL DOOR ACCESS SYSTEM
echo  Single Launch Command: RUN ESP32
echo ==================================================================
echo.
exit /b 1

:launch
cd /d "%~dp0"
title SENTINEL - ESP32 Multimodal Door System
set PY_PYTHON=3.12
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
set EXIT_CODE=%ERRORLEVEL%
if %EXIT_CODE% NEQ 0 (
    echo.
    echo [ERROR] Failed to launch SENTINEL ESP32 ^(exit code %EXIT_CODE%^).
    pause
    exit /b %EXIT_CODE%
)
exit /b 0
