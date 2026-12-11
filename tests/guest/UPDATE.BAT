@echo off
rem Copies the kit from the CD to C:\MCP9X and starts the test daemon.
rem Run in the guest:
rem   Start > Run > command /c E:\UPDATE.BAT     (the CD drive letter)
rem
rem The test daemon is the debug build, MCP9XD.EXE: the live tests need
rem its DBG commands. It reads C:\MCP9X\MCP9X.INI like the release build.
set KIT=
for %%d in (D E F G) do if exist %%d:\MCP9XKIT.ID set KIT=%%d:
if "%KIT%"=="" goto nokit
if not exist C:\MCP9X\NUL md C:\MCP9X
if exist C:\MCP9X\UPDATE.OK del C:\MCP9X\UPDATE.OK
rem A running daemon keeps its file open: stop it before the copy.
if exist C:\MCP9X\MCP9XD.EXE start /w C:\MCP9X\MCP9XD.EXE /stop
if exist C:\MCP9X\MCP9X.EXE start /w C:\MCP9X\MCP9X.EXE /stop
copy /y %KIT%\*.EXE C:\MCP9X > NUL
copy /y %KIT%\*.REG C:\MCP9X > NUL
copy /y %KIT%\*.BAT C:\MCP9X > NUL
copy /y %KIT%\*.INI C:\MCP9X > NUL
copy /y %KIT%\*.TXT C:\MCP9X > NUL
rem NETPROBE was the RunServices program of phase 0.
start /w regedit /s C:\MCP9X\PROBEOFF.REG
start /w C:\MCP9X\MCP9XD.EXE /install /quiet
echo done > C:\MCP9X\UPDATE.OK
goto end
:nokit
echo The kit CD is not in drive D: to G:
pause
:end
set KIT=
