@echo off
rem Convenience launcher for this Windows desktop. It forwards all arguments to click_demo.py.
setlocal EnableExtensions
cd /d "%~dp0"

if defined CLICK_DEMO_PYTHON goto use_env

where py >nul 2>nul
if not errorlevel 1 goto use_py

where python >nul 2>nul
if not errorlevel 1 goto test_python
goto use_bundled

:use_env
"%CLICK_DEMO_PYTHON%" click_demo.py %*
exit /b %ERRORLEVEL%

:use_py
py -3 click_demo.py %*
exit /b %ERRORLEVEL%

:test_python
python -c "import sys" >nul 2>nul
if errorlevel 1 goto use_bundled
python click_demo.py %*
exit /b %ERRORLEVEL%

:use_bundled
set "PY=D:\DSH\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if not exist "%PY%" goto no_python
"%PY%" click_demo.py %*
exit /b %ERRORLEVEL%

:no_python
echo Python 3.10+ was not found. Set CLICK_DEMO_PYTHON to python.exe, or run: python click_demo.py
exit /b 9009
