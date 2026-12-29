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
the installed one. If you use the driver, copy the MCP9X.VXD of that
version over the installed one too. Then start the daemon again:

       C:\MCP9X\MCP9X.EXE

After /stop the daemon still starts with Windows.

The driver MCP9X.VXD
--------------------

The daemon works without a driver. The driver, MCP9X.VXD, is in this
package. It must be of the same build as MCP9X.EXE, so use the two
files of one package together. To use the driver, stop the daemon,
copy MCP9X.VXD into the directory of MCP9X.EXE, change the line
;Driver=0 of MCP9X.INI to Driver=1, and start the daemon again.

A driver with an error can stop Windows while it is loaded, and the
daemon starts with Windows. To keep Windows from stopping at every
start, the daemon writes the file MCP9XVXD.TRY into its directory
before it loads the driver, and deletes the file when Windows still
runs after the load. If Windows stops, reset the machine. The daemon
then finds the file, does not load the driver and works without it.
After you have replaced the driver, delete MCP9XVXD.TRY and start the
daemon again, or run /install again, which deletes the file.

MCP9X.VXD has a checksum at its end. The daemon does not load a driver
that is damaged, cut off or without a checksum. It then works without a
driver. In that case copy the driver again. When this happens after a
reset without a shutdown, run ScanDisk first.

When Driver=1 is set and the daemon works without the driver, the
bridge reports it and says what to do (sys_health). To learn the exact
reason, set Log=1 and start the daemon again: it writes the reason to
MCP9X.LOG, with the error code when Windows reported an error.

With the driver and the write class for disk sectors, the bridge can
write the sectors of a whole hard disk (hw_disk_write). It must lock
the disk first, and Windows gives that lock only while no file is open
on any drive of the disk. The disk that Windows runs from can
therefore not be written in this way, and another disk can be written
only after the programs that use it are closed. Only the first eight
hard disks can be locked.

After a reset without a shutdown
--------------------------------

When you press the reset button, when the power fails, or when the
bridge resets the machine (sys_reset with the mode "hard", which needs
the driver MCP9X.VXD), Windows is not shut down. Two settings in the
section [Options] of C:\MSDOS.SYS decide what the next start does:

 * Set BootWarn=0 when nobody is at this machine to press a key.
   Windows then does not stop at the start menu with "Safe mode".
 * Leave AutoScan at 1, which is also its value when the line is
   missing. ScanDisk then checks, before Windows starts, each drive
   that Windows had not marked as closed. After a reset by the driver
   ScanDisk may not run at all: the driver first makes Windows write
   its data to the drives. In tests on Windows 98 and Windows 98 SE
   this left a drive marked as closed unless a program had a file on
   it open for writing at the reset. In some of the tests a drive
   with such a file was not marked, and ScanDisk then checked it at
   the next start.
   A file that was open during the reset can have a wrong size in its
   folder, and Windows 98 then refuses to add data to it. When ScanDisk
   checks the drive, it corrects the size. After the correction the file
   can have old data of the disk at its end, and the data of a new file
   that was not closed is lost.

The start takes longer with ScanDisk, probably much longer on a large
drive. If ScanDisk finds damage that it does not repair by itself, it
waits for an answer at this machine.

Windows Me checks the drives after its desktop has started, whatever
the value of AutoScan is.

Windows 95 OSR2 (version 4.00.950 B or C) first waits about a minute
for a key and then runs ScanDisk by itself. After a reset during
writes ScanDisk can stop and ask what to do with a file that has a
wrong size, or with lost clusters: data on the disk that is in no
file, for example that of a new file that was not closed. It waits
until somebody at this machine answers.

If nobody is ever at such a machine, you can change three lines in the
section [CUSTOM] of C:\WINDOWS\COMMAND\SCANDISK.INI. Do not change
them otherwise:

       Undo          = Never
       Okay_Entries  = Fix
       LostClust     = Save

ScanDisk then corrects a wrong size without a question and saves lost
clusters in the root folder of the drive, as files with names such as
FILE0001.CHK. Look at these files from time to time and delete those
that you do not need: the root folder of a FAT16 drive can hold only a
limited number of files. For other kinds of damage ScanDisk still
waits for an answer.

The first Windows 95 (version 4.00.950) has no AutoScan. After such a
reset, run ScanDisk there yourself: click Start, click Run, type
SCANDSKW and press Enter.

If a machine may be reset while nobody is at it, give it a fixed IP
address: in the Control Panel open Network, select TCP/IP for the
network card, click Properties and choose "Specify an IP address". A
machine that gets its address from a DHCP server depends on that
server at every start:

 * Windows waits for the server before it starts the daemon. In a test
   with Windows 98 SE the daemon started about 23 seconds later when
   the server did not answer.
 * When the server did not answer and Windows 98 SE had no address
   from an earlier start, it gave itself an address that begins with
   169.254. The daemon ran, and the bridge could not reach it. Windows
   98 and Windows Me were not tested for this.
 * The first Windows 95 can show the question "Do you want to see
   future DHCP messages?" and wait for an answer. In a test the daemon
   did not start before a key was pressed.
  * If MCP9X.INI has a Bind line, the daemon waits until the machine
   has the address of that line, and only then listens. /install does
   not wait: when the machine does not have that address, it stops
   the daemon that it started and reports the Winsock error 10049.
   With Log=1, MCP9X.LOG has the line "net: cannot listen yet,
   Winsock error 10049" while the daemon waits.

A fixed address does not help when the network card or its driver does
not work after the reset. The machine then cannot be reached, whatever
its address is.

C:\MSDOS.SYS is a hidden, read-only system file. To change it, open
an MS-DOS window and type these two lines:

       ATTRIB -R -S -H C:\MSDOS.SYS
       EDIT C:\MSDOS.SYS

Change the file in the editor, save it and close the editor. Then type
this line:

       ATTRIB +R +S +H C:\MSDOS.SYS

Removal
-------

To remove MCP9X, click Start, click Run, type this line and press
Enter:

       C:\MCP9X\MCP9X.EXE /uninstall

A box says "MCP9X is stopped and will not start with Windows." Then
delete MCP9X.EXE and MCP9X.INI, MCP9X.VXD if you copied it, and
MCP9X.LOG if the log was on.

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

MCP9X.EXE and MCP9X.VXD are under the MIT license; LICENSE.TXT has
the text of the license.

MCP9X.EXE contains the C runtime library of Open Watcom, linked
statically. That library is under the Sybase Open Watcom Public
License 1.0, not under MIT; its source code is available under that
license from https://github.com/open-watcom/open-watcom-v2

MCP9X.VXD does not contain the C runtime library of Open Watcom.
