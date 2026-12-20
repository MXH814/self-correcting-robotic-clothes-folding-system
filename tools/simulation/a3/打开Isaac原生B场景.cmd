@echo off
setlocal
set "PYTHONUTF8=1"
pushd "%~dp0..\..\.." || exit /b 1
python -B -m tools.simulation.a3.studio_open --present
set "RESULT=%ERRORLEVEL%"
popd
if not "%RESULT%"=="0" pause
exit /b %RESULT%
