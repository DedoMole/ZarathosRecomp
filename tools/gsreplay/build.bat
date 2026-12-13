@echo off
rem Builds gsreplay.exe from the runtime's own GS sources (no game code involved).
setlocal
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if "%PS2RECOMP_DIR%"=="" set PS2RECOMP_DIR=%~dp0..\PS2Recomp
set RT=%PS2RECOMP_DIR%\ps2xRuntime
if "%OUT%"=="" set OUT=%~dp0..\..\build\gsreplay
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /O2 /Zi /EHsc /std:c++20 /MD /DNOMINMAX /D_CRT_SECURE_NO_WARNINGS ^
  /I"%RT%\include" ^
  "%~dp0gsreplay.cpp" ^
  "%RT%\src\lib\gs\gs_frontend.cpp" ^
  "%RT%\src\lib\gs\gs_cpu_backend.cpp" ^
  "%RT%\src\lib\gs\ps2_gs_memory.cpp" ^
  "%RT%\src\lib\gs\gs_threaded_backend.cpp" ^
  "%RT%\src\lib\Kernel\HostProfiler.cpp" ^
  /Fo"%OUT%\\" /Fd"%OUT%\gsreplay.pdb" /Fe"%OUT%\gsreplay.exe" /link /DEBUG
exit /b %ERRORLEVEL%
