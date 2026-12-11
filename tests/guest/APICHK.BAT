@echo off
rem Checks the import allow-list against the DLLs of this Windows
rem (tools/apichk.c) and copies the result to the scratch disk D:, where
rem the host reads it from scratch.img after the guest has shut down.
rem Run in the guest:  Start > Run > command /c C:\MCP9X\APICHK.BAT
if exist C:\MCP9X\APICHK.OUT del C:\MCP9X\APICHK.OUT
start /w C:\MCP9X\APICHK.EXE
copy /y C:\MCP9X\APICHK.OUT D:\APICHK.OUT > NUL
echo done > D:\APICHK.OK
