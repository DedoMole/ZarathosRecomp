@echo off
rem Assembly listing of ps2_vu1_core.cpp (with the generated blocks), same options as vu1replay.
setlocal
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if "%PS2RECOMP_DIR%"=="" set PS2RECOMP_DIR=%~dp0..\PS2Recomp
set RT=%PS2RECOMP_DIR%\ps2xRuntime
if "%OUT%"=="" set OUT=%~dp0..\..\build\vu1asm
if not exist "%OUT%" mkdir "%OUT%"
cl /nologo /c /O2 /Ob2 /EHsc /std:c++20 /MD /DNOMINMAX /D_CRT_SECURE_NO_WARNINGS /FAs /Fa"%OUT%\ps2_vu1_core.asm" ^
  /I"%RT%\include" /I"%RT%\src\lib\vu" "%RT%\src\lib\vu\ps2_vu1_core.cpp" /Fo"%OUT%\ps2_vu1_core.obj"
exit /b %ERRORLEVEL%
