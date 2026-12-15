@echo off
setlocal
call tools\windows_buildenv.bat setup
if errorlevel 1 exit /b 1
if not defined MIXXX_VCPKG_ROOT exit /b 1
cmake -S . -B build\decks -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo -DOPTIMIZE=portable -DQT6=ON -DDEBUG_ASSERTIONS_FATAL=OFF -DSTATIC_DEPS=OFF -DCMAKE_INSTALL_PREFIX=install\decks
if errorlevel 1 exit /b 1
cmake --build build\decks --parallel 4
if errorlevel 1 exit /b 1
cmake --install build\decks
if errorlevel 1 exit /b 1
if not exist install\decks\mixxx.exe exit /b 1
exit /b 0
