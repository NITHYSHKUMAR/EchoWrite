@echo off
rem EchoWrite installer for Windows: double-click this file (or run it from a terminal).
rem It runs install.ps1 with the options you pass, e.g.  install.cmd -Model small
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
if errorlevel 1 (
  echo.
  echo Install failed - see the messages above.
)
if "%~1"=="" pause
