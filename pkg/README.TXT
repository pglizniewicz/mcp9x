MCP9X - the daemon of the mcp9x bridge for Windows 95, 98 and Me
================================================================

MCP9X.EXE lets a program on another computer control this machine
over TCP. That program is mcp9x-bridge, an MCP server. Through
MCP9X.EXE it reads and changes windows and controls, the registry,
files, processes and COM objects, and it reads I/O ports and disk
sectors. This file calls MCP9X.EXE the daemon, and the computer that
runs mcp9x-bridge the bridge host. The source code, the bridge and
the documentation are at https://github.com/pglizniewicz/mcp9x

Security
--------

A program on the network can control this machine if it can connect
to the daemon and has the secret, a text that you set in MCP9X.INI.
It can change the registry and files and start programs. The traffic
is not encrypted. Run the daemon only on an isolated network segment
or on a direct cable to the bridge host.

Requirements
------------

Windows 95, Windows 98 or Windows Me with a network card and the
TCP/IP protocol installed.

Installation
------------

1. Copy MCP9X.EXE and MCP9X.INI into a directory of their own, for
   example C:\MCP9X.
2. Open MCP9X.INI in Notepad. Set Secret to a text of your own and
   Bridge to the IP address of the bridge host.
3. Click Start, click Run, type this line and press Enter:

       C:\MCP9X\MCP9X.EXE /install

   A small window says what /install is doing. Then a box says
   "MCP9X is installed and running." The daemon listens on TCP
   port 9800 and starts every time Windows starts. Windows does not
   have to be restarted.
4. On the bridge host, put the address of this machine and the same
   secret into the configuration of mcp9x-bridge. To see the address
   of this machine, click Start, click Run, type WINIPCFG and press
   Enter.

/install stops a daemon that is running, also one that was started
from another directory, and starts the MCP9X.EXE that you ran with
/install. The box appears when the daemon that /install started is
ready for connections. If that daemon cannot listen on its port,
/install stops that daemon, and the box names the cause:

 * The Bind address of MCP9X.INI is not an address of this machine
   (Winsock error 10049). Set Bind to an address of this machine, or
   put a ";" in front of the Bind line, and run /install again.
 * Another program uses the port (Winsock error 10048). The daemon
   tries the port for 30 seconds first; after the first 3 seconds
   the window shows how many seconds are left.
   Close that program, or use another port: under [mcp9x] in
   MCP9X.INI, remove the ";" in front of the Port line and change
   the number, put the same number into the configuration of the
   bridge, and run /install again.
 * In every other case the box shows the number of the Winsock
   error, or it says that the daemon did not report that it was
   ready. In MCP9X.INI, change the line ;Log=0 to Log=1, run
   /install again and read the file MCP9X.LOG in the directory of
   MCP9X.EXE.

In each of these cases /install has set the daemon to start with
Windows, and the box says so: the next time Windows starts, it
starts the daemon, and the daemon tries its port again. Remove the
cause and run /install again, or run /uninstall to undo the
installation.

The installation writes one value, MCP9X, into the registry key
HKEY_LOCAL_MACHINE\Software\Microsoft\Windows\CurrentVersion\RunServices
and changes nothing else on the machine. With the MCP9X.INI of this
package the bridge can change windows, the registry, files, processes
and COM objects and can restart Windows. It cannot write to I/O
ports, to disk sectors or to the memory of other programs.

Changing the settings, replacing the program
--------------------------------------------

The daemon reads MCP9X.INI when it starts, and Windows does not let a
running program be overwritten. To change the settings or to replace
the program, stop the daemon first:

       C:\MCP9X\MCP9X.EXE /stop

Then change MCP9X.INI, or copy the other version of MCP9X.EXE over
the installed one, and start the daemon again:

       C:\MCP9X\MCP9X.EXE

After /stop the daemon still starts with Windows.

Removal
-------

To remove MCP9X, click Start, click Run, type this line and press
Enter:

       C:\MCP9X\MCP9X.EXE /uninstall

A box says "MCP9X is stopped and will not start with Windows." Then
delete MCP9X.EXE and MCP9X.INI, and MCP9X.LOG if the log was on.

Switches of MCP9X.EXE
---------------------

   /install     start every time Windows starts; stop a daemon that
                is running and start this MCP9X.EXE
   /uninstall   stop the daemon; do not start with Windows
   /stop        stop the running daemon
   /quiet       with /install or /uninstall: show no window
   (none)       start the daemon

A program that starts MCP9X.EXE /install gets one of these exit
statuses:

   0   the daemon listens
   1   nothing was installed: MCP9X.INI is missing or has an error,
       or the registry value could not be written
   2   a daemon that was running did not stop
   3   the daemon could not be started, or it did not report
       whether it listens
   4   the Bind address is not an address of this machine
   5   another program uses the port
   6   the daemon cannot listen, with another Winsock error

With 2 to 6 the registry value is written, so this MCP9X.EXE starts
with Windows. With 3 to 6 /install asks the daemon that it started
to stop. If that daemon has not ended after 15 seconds, it ends as
soon as it can, and the box says that it has not stopped yet.
/uninstall and /stop end with 0 when the daemon has stopped and with
1 when it is still running.

A batch file gets the exit status when it starts the program with
START /W. If a line starts the program without START /W, the batch
file continues before the program has ended, and ERRORLEVEL is 0.
IF ERRORLEVEL n is true for every status from n up, so the batch
file tests the higher numbers first:

       START /W C:\MCP9X\MCP9X.EXE /install /quiet
       IF ERRORLEVEL 6 GOTO FAILED
       IF ERRORLEVEL 5 GOTO PORTUSED
       IF ERRORLEVEL 4 GOTO BADBIND
       IF ERRORLEVEL 1 GOTO FAILED

License
-------

MCP9X.EXE is under the MIT license; LICENSE.TXT has its text.

MCP9X.EXE contains the C runtime library of Open Watcom, linked
statically. That library is under the Sybase Open Watcom Public
License 1.0, not under MIT; its source code is available under that
license from https://github.com/open-watcom/open-watcom-v2
