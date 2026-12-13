@echo off
rem gsreplay built into another folder, optionally with extra cl options (A/B of GS changes,
rem statistics builds such as /DGS_LANE_STATS).
rem usage: build_variant.bat <outdir> ["extra cl options"]
setlocal
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if "%PS2RECOMP_DIR%"=="" set PS2RECOMP_DIR=%~dp0..\PS2Recomp
set RT=%PS2RECOMP_DIR%\ps2xRuntime
set OUT=%~1
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /O2 /Zi /EHsc /std:c++20 /MD /DNOMINMAX /D_CRT_SECURE_NO_WARNINGS %~2 ^
  /I"%RT%\include" ^
  "%~dp0gsreplay.cpp" ^
  "%RT%\src\lib\gs\gs_frontend.cpp" ^
  "%RT%\src\lib\gs\gs_cpu_backend.cpp" ^
  "%RT%\src\lib\gs\ps2_gs_memory.cpp" ^
  "%RT%\src\lib\gs\gs_threaded_backend.cpp" ^
  "%RT%\src\lib\Kernel\HostProfiler.cpp" ^
  /Fo"%OUT%\\" /Fd"%OUT%\gsreplay.pdb" /Fe"%OUT%\gsreplay.exe" /link /DEBUG > "%OUT%\build.log" 2>&1
exit /b %ERRORLEVEL%
