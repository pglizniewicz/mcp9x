# mcp9x build (GNU make on Linux, Open Watcom v2 cross-compiler).
#
#   make toolchain   download the pinned Open Watcom snapshot to .cache/watcom
#                    (a symlink to a shared copy works as well)
#   make             build MCP9X.EXE (release and debug) and MCP9X.VXD,
#                    run the gates, build the test fixtures
#   make daemon      build/MCP9X.EXE and build/debug/MCP9X.EXE
#   make vxd         build/MCP9X.VXD, the driver of the Full profile
#   make check       import gate and net-thread gate on both builds, a
#                    check that both builds hold no time stamp, a stale
#                    check of the generated protocol files
#   make proto       write include/mcp9x_proto.h and the bridge's proto.py
#                    from proto/mcp9x.def
#   make check-proto compile the protocol header with three compilers
#   make gate-selftest  check that the gates reject what they must reject
#   make hosttest    host tests of the plain C modules of the daemon and
#                    the driver (gcc, ASan, UBSan)
#   make apichk      build/apichk.exe and build/ALLOWED.TXT: run on Windows
#                    95 RTM to verify the import allow-list
#   make fixtures    HANG16.EXE, HANG32.EXE, NETPROBE.EXE, MODALSRV.EXE,
#                    TESTSRV.DLL, MODALCLI.EXE, COMPROBE.EXE,
#                    PORTHOLD.EXE, VXDCALL.EXE, VXDLOAD.EXE, MEMHOLD.EXE,
#                    WRPROBE.EXE, DOS16.EXE, PROCMEM.EXE, TCPPEER.EXE,
#                    FREERUN.EXE, FREEHOOK.VXD, KERNHOLD.EXE, KERNPAT.VXD
#                    and MCPPROBE.VXD in build/fixtures, and three drivers
#                    that stop Windows in build/fixtures/hang, /fault and
#                    /exit
#   make guestkit    build/mcp9x-kit.iso: the daemon, the driver, the
#                    fixtures and the files of tests/guest, to mount as a
#                    CD in a Windows 9x guest
#   make dist        build/dist: the release build, the driver, the sample
#                    MCP9X.INI and README.TXT of pkg/, and LICENSE.TXT, as
#                    they go onto a Windows 9x machine
#   make smoke       run the debug daemon under Wine and the live tests
#                    against it
#   make fixsmoke    register the COM fixtures under Wine and run MODALCLI
#                    against them
#   make instsmoke   run /install, /stop and /uninstall of the release
#                    build under Wine, with the fixture PORTHOLD.EXE;
#                    needs a display (tools/headless.sh)
#   make lint        ruff on the Python tools and tests, a check that
#                    tests/live has no print() and a check that
#                    ruff format would not change the generated
#                    proto.py; shellcheck on the shell tools
#   make cppcheck    cppcheck on the C sources of the daemon, the driver
#                    and the Win32 fixtures
#   make analyze     gcc -fanalyzer on the plain C modules (the ones that
#                    the host tests build)
#   make clean

WATCOM  ?= $(CURDIR)/.cache/watcom
export WATCOM
export PATH := $(WATCOM)/binl64:$(PATH)

PYTHON  ?= python3
OBJDUMP ?= objdump

CC      = wcc386
CC16    = wcc
AS      = wasm
LD      = wlink
RC      = wrc

# -bt=nt   Win32 target            -4r   i486 code, register convention
# -s       no stack probes         -os   optimize for size
# -fpi87   no FP emulator (the code uses no floating point)
# -wx -we  all warnings, warnings are errors
# -zp8     MSVC default structure alignment (Win32 headers)
# -bm      multi-threaded C runtime
# -ei      an enumeration is an int, as the Win32 headers assume (without
#          it the type-description structures of OLE have another layout)
CFLAGS  = -q -bt=nt -4r -s -os -fpi87 -wx -we -d0 -zp8 -bm -ei
DEFS    = -DWIN32_LEAN_AND_MEAN -DSTRICT -DWINVER=0x0400 -D_WIN32_WINNT=0x0400
INCS    = -i=include -i=src/daemon -i=obj -i=$(WATCOM)/h -i=$(WATCOM)/h/nt

# 16-bit Windows: small model, -zW gives every far function the prolog
# of a Windows callback.
CFLAGS16 = -q -bt=windows -ms -zW -s -os -wx -we -d0
INCS16   = -i=$(WATCOM)/h -i=$(WATCOM)/h/win

FIX      = build/fixtures
FIXTURES = $(FIX)/HANG16.EXE $(FIX)/HANG32.EXE $(FIX)/NETPROBE.EXE \
           $(FIX)/MODALSRV.EXE $(FIX)/TESTSRV.DLL $(FIX)/MODALCLI.EXE \
           $(FIX)/COMPROBE.EXE $(FIX)/PORTHOLD.EXE $(FIX)/MCPPROBE.VXD \
           $(FIX)/VXDCALL.EXE $(FIX)/VXDLOAD.EXE $(FIX)/MEMHOLD.EXE $(FIX)/WRPROBE.EXE \
           $(FIX)/DOS16.EXE $(FIX)/PROCMEM.EXE $(FIX)/TCPPEER.EXE \
           $(FIX)/FREERUN.EXE $(FIX)/FREEHOOK.VXD \
           $(FIX)/KERNHOLD.EXE $(FIX)/KERNPAT.VXD
# Drivers that stop Windows while they are loaded or unloaded. They have the
# file name of the driver itself, so they are not in the guest kit.
BADVXDS  = $(FIX)/hang/MCP9X.VXD $(FIX)/fault/MCP9X.VXD $(FIX)/exit/MCP9X.VXD

# The flags for a VxD build 32-bit code for Ring 0 without the C runtime
# (-zl) and without stack probes (-s).
VXDCFLAGS = -q -bt=windows -zl -4r -s -os -wx -we -d0
GUESTBAT = $(wildcard tests/guest/*.BAT tests/guest/*.REG tests/guest/*.ID tests/guest/*.INI)
KIT      = build/mcp9x-kit.iso

# ---- MCP9X.EXE ------------------------------------------------------
#
# NET_MODS are the modules that the net thread runs (PLAN.md 4.1.1). They
# may refer only to each other, to the KERNEL32 and WSOCK32 functions of
# tools/net-allowed.txt and to the data named there; tools/check_netthread.py
# checks their object files. A module that calls USER32, creates a thread
# or a process, or calls a function that waits for Win16Mutex belongs to
# OTHER_MODS.
NET_MODS   = net transport_tcp frame auth sha256 nonce buf mem jobs log sys \
             dbg_net globals hw_port hw_mem hw_ioseq drvcall hardreset
OTHER_MODS = main super worker config ini sysinfo driver vxdsum threads routes dbg \
             fs reg proc ui uiinput hw_vol hw_disk com comvar comwire instwait
MODS       = $(NET_MODS) $(OTHER_MODS)

EXE      = build/MCP9X.EXE
EXE_DBG  = build/debug/MCP9X.EXE
OBJS     = $(MODS:%=obj/rel/%.obj)
OBJS_DBG = $(MODS:%=obj/dbg/%.obj)
LIBS     = wsock32 ole32 oleaut32

GENERATED = include/mcp9x_proto.h bridge/src/mcp9x_bridge/proto.py

.PHONY: all analyze apichk check check-imports check-netthread check-proto check-stamps clean \
        cppcheck \
        daemon dist fixsmoke fixtures gate-selftest guestkit hosttest instsmoke lint \
        proto smoke toolchain vxd FORCE

all: daemon vxd check fixtures

toolchain:
	tools/get-watcom.sh

obj obj/rel obj/dbg build build/debug build/host:
	mkdir -p $@

proto $(GENERATED): proto/mcp9x.def tools/genproto.py
	$(PYTHON) -I tools/genproto.py

daemon: $(EXE) $(EXE_DBG)

obj/rel/%.obj: src/daemon/%.c include/mcp9x_proto.h | obj/rel
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(CFLAGS) $(DEFS) -DNDEBUG $(INCS) -ad=obj/rel/$*.d -adt=$@ -add=$< -fo=$@ $<

obj/dbg/%.obj: src/daemon/%.c include/mcp9x_proto.h | obj/dbg
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(CFLAGS) $(DEFS) -DMCP9X_DEBUG $(INCS) -ad=obj/dbg/$*.d -adt=$@ -add=$< -fo=$@ $<

# The resources (src/daemon/mcp9x.rc). The numbers of the version
# resource come from DAEMON_VERSION of proto/mcp9x.def: the high byte is
# the major version and the low byte is the minor version.
obj/version.h: proto/mcp9x.def | obj
	v=$$(awk '$$1 == "const" && $$2 == "DAEMON_VERSION" { print $$3 }' proto/mcp9x.def); \
	test -n "$$v" || { echo "proto/mcp9x.def has no DAEMON_VERSION"; exit 1; }; \
	major=$$(( v >> 8 )); minor=$$(( v & 255 )); \
	{ echo "/* GENERATED by the Makefile from proto/mcp9x.def. Do not edit. */"; \
	  echo "#define VER_MAJOR $$major"; \
	  echo "#define VER_MINOR $$minor"; \
	  echo "#define VER_TEXT \"$$major.$$minor\\0\""; \
	} > $@

obj/rel/mcp9x.res: src/daemon/mcp9x.rc src/daemon/resid.h obj/version.h | obj/rel
	$(RC) -q -r -bt=nt -i=obj -i=$(WATCOM)/h/nt -fo=$@ src/daemon/mcp9x.rc

obj/dbg/mcp9x.res: src/daemon/mcp9x.rc src/daemon/resid.h obj/version.h | obj/dbg
	$(RC) -q -r -bt=nt -DMCP9X_DEBUG -i=obj -i=$(WATCOM)/h/nt -fo=$@ src/daemon/mcp9x.rc

# ---- MCP9X.VXD ------------------------------------------------------
#
# VXD_PURE are the modules without a service of Windows; make hosttest
# tests them on the host.
VXD      = build/MCP9X.VXD
VXD_PURE = ioctl ioseq geom
VXD_MODS = main mem io disk pages user reset $(VXD_PURE)
VXD_ASMS = control int13 pulse
VXD_OBJS = $(VXD_MODS:%=obj/vxd/%.obj) $(VXD_ASMS:%=obj/vxd/%.obj)
VXDINCS  = -i=include -i=src/daemon -i=src/vxd -i=obj
# The code of the C modules goes to the segment of control.asm.
VXDSEG   = -nt=_LTEXT -nc=LCODE
# Flags of the assembler for a test build of the driver (src/vxd/pulse.asm).
VXDAFLAGS =

vxd: $(VXD)

obj/vxd:
	mkdir -p $@

# MCP9X_VXD_INTERFACE: the first 32 bits of the SHA-256 of the interface
# header, so that a daemon and a driver built from different versions of
# it do not work together.
obj/vxdid.h: include/mcp9x_vxd.h | obj
	{ echo "/* GENERATED by the Makefile from include/mcp9x_vxd.h. Do not edit. */"; \
	  echo "#define MCP9X_VXD_INTERFACE 0x$$(sha256sum $< | cut -c1-8)UL"; \
	} > $@

# These objects need obj/vxdid.h before their first compilation. Later the
# dependency files name it.
obj/rel/driver.obj obj/dbg/driver.obj obj/rel/drvcall.obj obj/dbg/drvcall.obj obj/fix/vxdcall.obj obj/fix/wrprobe.obj: obj/vxdid.h

obj/vxd/%.obj: src/vxd/%.c obj/vxdid.h include/mcp9x_proto.h | obj/vxd
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(VXDCFLAGS) $(VXDSEG) $(VXDINCS) -ad=obj/vxd/$*.d -adt=$@ -add=$< -fo=$@ $<

$(VXD_ASMS:%=obj/vxd/%.obj): obj/vxd/%.obj: src/vxd/%.asm | obj/vxd
	$(AS) -q $(VXDAFLAGS) -fo=$@ $<

# The rules for the link are the ones of MCPPROBE.VXD below. The driver
# also has an object for its data, which wlink by default makes neither
# executable nor shared. Windows does not load a driver with such an object
# (docs/TESTING.md, "Phase 4, step 3: the file of the driver"). The
# directive "segment" makes it shared. Data without an initial value would
# get a third object, to which the directive does not apply; vxdfix.py
# refuses such a file. Every variable of src/vxd therefore has a value.
$(VXD): $(VXD_OBJS) tools/vxdfix.py Makefile | build
	$(LD) option quiet format windows vxd dynamic name $@ option nodefaultlibs \
	    option map=build/MCP9XVXD.map export MCP9X_DDB.1 \
	    segment class "'DATA'" shared \
	    file { $(VXD_OBJS) }
	$(PYTHON) -I tools/vxdfix.py $@

# tools/loadguard_run.py: does a driver that stops Windows during its load
# or its unload stop the next start of Windows too?
$(FIX)/hang/MCP9X.VXD: AFLAGS_BAD =
$(FIX)/fault/MCP9X.VXD: AFLAGS_BAD = -dFAULT
$(FIX)/exit/MCP9X.VXD: AFLAGS_BAD = -dEXITHANG
$(BADVXDS): src/fixtures/vxdhang.asm tools/vxdfix.py | obj/fix $(FIX)
	@test -x $(WATCOM)/binl64/wasm || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	mkdir -p $(@D)
	$(AS) -q $(AFLAGS_BAD) -fo=obj/fix/vxd$(notdir $(@D)).obj $<
	$(LD) option quiet format windows vxd dynamic name $@ option nodefaultlibs \
	    export MCP9X_DDB.1 file obj/fix/vxd$(notdir $(@D)).obj
	$(PYTHON) -I tools/vxdfix.py $@

# $(call linkfile,EXE,MAP,OBJECTS,RES)
define linkfile
{ echo "system nt_win"; \
  echo "name $(1)"; \
  echo "option quiet"; \
  echo "option map=$(2)"; \
  echo "option eliminate"; \
  echo "option stack=64k"; \
  echo "runtime windows=4.0"; \
  echo "option resource=$(4)"; \
  for o in $(3); do echo "file $$o"; done; \
  for l in $(LIBS); do echo "library $$l"; done; \
}
endef

# wlink writes the time of the link into the program, and the resource
# compiler writes the time of its run into the version resource.
# tools/pestamp.py sets these fields to zero, so that two builds of the
# same sources are the same file (docs/TESTING.md, "After Phase 4: the time
# stamps of MCP9X.EXE"). The program is deleted when the tool fails: without
# that, make would take the linked file for the finished one.
$(EXE): $(OBJS) obj/rel/mcp9x.res tools/pestamp.py Makefile | build
	$(call linkfile,$@,build/MCP9X.map,$(OBJS),obj/rel/mcp9x.res) > obj/rel/mcp9x.lnk
	$(LD) @obj/rel/mcp9x.lnk
	$(PYTHON) -I tools/pestamp.py $@ || { rm -f $@; exit 1; }

$(EXE_DBG): $(OBJS_DBG) obj/dbg/mcp9x.res tools/pestamp.py Makefile | build/debug
	$(call linkfile,$@,build/debug/MCP9X.map,$(OBJS_DBG),obj/dbg/mcp9x.res) > obj/dbg/mcp9x.lnk
	$(LD) @obj/dbg/mcp9x.lnk
	$(PYTHON) -I tools/pestamp.py $@ || { rm -f $@; exit 1; }

# ---- gates -----------------------------------------------------------

check: check-imports check-netthread check-stamps
	$(PYTHON) -I tools/genproto.py --check

# Both builds must have zeros in the time stamp fields that
# tools/pestamp.py sets after the link. "make dist" runs this gate too,
# so a program with a time stamp does not get into build/dist.
check-stamps: $(EXE) $(EXE_DBG)
	$(PYTHON) -I tools/pestamp.py --check $(EXE)
	$(PYTHON) -I tools/pestamp.py --check $(EXE_DBG)

# Every import must be on the allow-list of functions that Windows 95 RTM
# has; a build that fails the gate is deleted. tools/apichk-win95rtm.txt is
# what build/apichk.exe wrote on Windows 95 retail (4.00.950) for the
# entries of the allow-list; an import that it does not confirm is
# reported as a warning.
check-imports: $(EXE) $(EXE_DBG)
	for exe in $(EXE) $(EXE_DBG); do \
	    $(PYTHON) -I tools/check_imports.py --objdump $(OBJDUMP) \
	        --allow tools/allowed-imports.txt --verified tools/apichk-win95rtm.txt \
	        --list $$exe.imports $$exe \
	        || { rm -f $$exe; exit 1; }; \
	done

check-netthread: $(OBJS) $(OBJS_DBG)
	$(PYTHON) -I tools/check_netthread.py --allow tools/net-allowed.txt $(NET_MODS:%=obj/rel/%.obj)
	$(PYTHON) -I tools/check_netthread.py --allow tools/net-allowed.txt $(NET_MODS:%=obj/dbg/%.obj)

# Both gates must reject a program that calls a function they forbid, and
# tools/pestamp.py --check must report the time stamp of a program as wlink
# writes it: status 1 and the name of the field. (Python also ends with
# status 1 for an error in the tool itself, so the status is not enough.)
gate-selftest: | obj build
	$(CC) $(CFLAGS) $(DEFS) $(INCS) -fo=obj/forbidden.obj tests/gate/forbidden.c
	$(LD) option quiet system nt_win name build/forbidden.exe file obj/forbidden.obj
	@if $(PYTHON) -I tools/check_imports.py --objdump $(OBJDUMP) \
	        --allow tools/allowed-imports.txt build/forbidden.exe; then \
	    echo "gate-selftest: FAILED, the forbidden import was accepted"; exit 1; \
	else \
	    echo "gate-selftest: OK, the forbidden import was rejected"; \
	fi
	@if $(PYTHON) -I tools/check_netthread.py --allow tools/net-allowed.txt \
	        obj/forbidden.obj; then \
	    echo "gate-selftest: FAILED, the USER32 call was accepted on the net thread"; exit 1; \
	else \
	    echo "gate-selftest: OK, the USER32 call was rejected on the net thread"; \
	fi
	@out=$$($(PYTHON) -I tools/pestamp.py --check build/forbidden.exe); code=$$?; echo "$$out"; \
	if [ $$code = 1 ] && echo "$$out" | grep -q 'IMAGE_FILE_HEADER.TimeDateStamp at .* not zero'; then \
	    echo "gate-selftest: OK, the time stamp of the link was rejected"; \
	else \
	    echo "gate-selftest: FAILED, the time stamp of the link was not rejected (status $$code)"; exit 1; \
	fi

# The header must compile, with a 24-byte Mcp9xHeader, for the daemon
# (Win32), for a VxD (no C runtime) and for the host tests.
check-proto: include/mcp9x_proto.h | obj
	$(PYTHON) -I tools/genproto.py --check
	$(CC) $(CFLAGS) -i=include -i=$(WATCOM)/h -fo=obj/proto_nt.obj tests/gate/proto_size.c
	$(CC) -q -bt=windows -zl -4r -s -os -wx -we -d0 -zp8 -i=include -fo=obj/proto_vxd.obj tests/gate/proto_size.c
	gcc -std=c89 -pedantic -Wall -Wextra -Werror -Iinclude -fsyntax-only tests/gate/proto_size.c
	@echo "check-proto: OK"

# Runs on the target Windows 95 machine to verify the allow-list; built
# without the C runtime (own entry point, kernel32 only).
apichk: build/apichk.exe build/ALLOWED.TXT
build/ALLOWED.TXT: tools/allowed-imports.txt | build
	cp tools/allowed-imports.txt $@
build/apichk.exe: tools/apichk.c | obj build
	$(CC) $(CFLAGS) $(DEFS) $(INCS) -zl -fo=obj/apichk.obj tools/apichk.c
	$(LD) option quiet format windows nt runtime console=4.0 name $@ \
	    option start=_apichk_start option nodefaultlibs \
	    libpath $(WATCOM)/lib386/nt library kernel32 file obj/apichk.obj

# ---- host tests ------------------------------------------------------
#
# The modules without a Win32 call are tested with the host compiler,
# AddressSanitizer and UndefinedBehaviorSanitizer (packages libasan and
# libubsan); the first error ends the test with exit 1.
# "make hosttest HOSTSAN=" builds without the sanitizers.
HOSTCC     ?= gcc
HOSTSAN    ?= -fsanitize=address,undefined -fno-sanitize-recover=all \
              -fno-omit-frame-pointer
HOSTINCS    = -Iinclude -Isrc/daemon -Isrc/vxd
HOSTCFLAGS  = -std=c99 -Wall -Wextra -Werror -g $(HOSTSAN) $(HOSTINCS)
HOSTMODS    = sha256 auth frame ini buf comwire instwait vxdsum
HOSTSRCS    = $(HOSTMODS:%=src/daemon/%.c) $(VXD_PURE:%=src/vxd/%.c)
export ASAN_OPTIONS ?= fast_unwind_on_malloc=0

build/host/cflags: FORCE | build/host
	echo '$(HOSTCC) $(HOSTCFLAGS)' | cmp -s - $@ || echo '$(HOSTCC) $(HOSTCFLAGS)' > $@

build/host/test_core: tests/host/test_core.c $(HOSTSRCS) $(wildcard src/daemon/*.h) \
                      $(wildcard src/vxd/*.h) $(wildcard include/*.h) build/host/cflags
	$(HOSTCC) $(HOSTCFLAGS) -o $@ tests/host/test_core.c $(HOSTSRCS)

# The same modules must also be strict C89: the daemon is built by a C89
# compiler.
hosttest: build/host/test_core
	$(HOSTCC) -std=c89 -pedantic -Wall -Wextra -Werror $(HOSTINCS) -fsyntax-only $(HOSTSRCS)
	build/host/test_core tests/vectors

# ---- Wine ------------------------------------------------------------

smoke: $(EXE_DBG)
	tools/wine-smoke.sh $(EXE_DBG)

fixsmoke: fixtures
	tools/wine-fixtures.sh

instsmoke: $(EXE) $(FIX)/PORTHOLD.EXE
	tools/wine-install.sh $(EXE) $(FIX)/PORTHOLD.EXE

obj/fix $(FIX):
	mkdir -p $@

obj/fix/%.obj: src/fixtures/%.c | obj/fix
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(CFLAGS) $(DEFS) $(INCS) -ad=obj/fix/$*.d -adt=$@ -add=$< -fo=$@ $<

fixtures: $(FIXTURES) $(BADVXDS)

# The fixtures are test programs: not shipped and not import-gated.
$(FIX)/HANG16.EXE: src/fixtures/hang16.c | obj/fix $(FIX)
	$(CC16) $(CFLAGS16) $(INCS16) -fo=obj/fix/hang16.obj $<
	$(LD) option quiet system windows name $@ file obj/fix/hang16.obj

$(FIX)/DOS16.EXE: src/fixtures/dos16.c | obj/fix $(FIX)
	$(CC16) $(CFLAGS16) $(INCS16) -fo=obj/fix/dos16.obj $<
	$(LD) option quiet system windows name $@ file obj/fix/dos16.obj

$(FIX)/HANG32.EXE: obj/fix/hang32.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

$(FIX)/NETPROBE.EXE: obj/fix/netprobe.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ library wsock32 file $<

$(FIX)/VXDLOAD.EXE: obj/fix/vxdload.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

$(FIX)/VXDCALL.EXE: obj/fix/vxdcall.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

$(FIX)/MEMHOLD.EXE: obj/fix/memhold.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

$(FIX)/PROCMEM.EXE: obj/fix/procmem.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

$(FIX)/FREERUN.EXE: obj/fix/freerun.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

# The device that records the calls of the service _PageFree, built like
# MCPPROBE.VXD below.
$(FIX)/FREEHOOK.VXD: src/fixtures/freehook.c src/fixtures/freehook.asm src/fixtures/freehook.h \
                     tools/vxdfix.py | obj/fix $(FIX)
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(VXDCFLAGS) -fo=obj/fix/freehook.obj src/fixtures/freehook.c
	$(AS) -q -fo=obj/fix/freehook_a.obj src/fixtures/freehook.asm
	$(LD) option quiet format windows vxd dynamic name $@ option nodefaultlibs \
	    option map=obj/fix/freehook.map export FREEHOOK_DDB.1 \
	    file obj/fix/freehook.obj file obj/fix/freehook_a.obj
	$(PYTHON) -I tools/vxdfix.py $@

$(FIX)/KERNHOLD.EXE: obj/fix/kernhold.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

# The device with the pattern pages in the arena of the system, built like
# MCPPROBE.VXD below.
$(FIX)/KERNPAT.VXD: src/fixtures/kernpat.c src/fixtures/kernpat.asm src/fixtures/kernpat.h \
                    tools/vxdfix.py | obj/fix $(FIX)
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(VXDCFLAGS) -fo=obj/fix/kernpat.obj src/fixtures/kernpat.c
	$(AS) -q -fo=obj/fix/kernpat_a.obj src/fixtures/kernpat.asm
	$(LD) option quiet format windows vxd dynamic name $@ option nodefaultlibs \
	    option map=obj/fix/kernpat.map export KERNPAT_DDB.1 \
	    file obj/fix/kernpat.obj file obj/fix/kernpat_a.obj
	$(PYTHON) -I tools/vxdfix.py $@

$(FIX)/TCPPEER.EXE: obj/fix/tcppeer.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ library wsock32 file $<

$(FIX)/WRPROBE.EXE: obj/fix/wrprobe.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ file $<

$(FIX)/PORTHOLD.EXE: obj/fix/porthold.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ library wsock32 file $<

# The probe driver of Phase 4, step 1. The descriptor block is the export
# with ordinal 1, as in the VxDs of Windows. wlink takes the module name
# from the name of the output file, so the file is linked under its final
# name: a probe driver with the module name OTHER stayed loaded after the
# close of its last handle (docs/TESTING.md, "The probe driver").
# tools/vxdfix.py then sets the page count, the entry flags and the length
# of the module name in which the output of wlink differs from the VxDs of
# Windows, checks the flags of the objects, and appends the checksum of
# src/daemon/vxdsum.h.
$(FIX)/MCPPROBE.VXD: src/fixtures/mcpprobe.c src/fixtures/mcpprobe.asm src/fixtures/mcpprobe.h \
                     tools/vxdfix.py | obj/fix $(FIX)
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(VXDCFLAGS) -fo=obj/fix/mcpprobe.obj src/fixtures/mcpprobe.c
	$(AS) -q -fo=obj/fix/mcpprobe_a.obj src/fixtures/mcpprobe.asm
	$(LD) option quiet format windows vxd dynamic name $@ option nodefaultlibs \
	    option map=obj/fix/mcpprobe.map export MCPPROBE_DDB.1 \
	    file obj/fix/mcpprobe.obj file obj/fix/mcpprobe_a.obj
	$(PYTHON) -I tools/vxdfix.py $@

# testobj.c goes into both servers; the copy of the DLL is compiled with
# -bd and TESTOBJ_DLL.
obj/fix/testobj_dll.obj: src/fixtures/testobj.c | obj/fix
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(CFLAGS) -bd -DTESTOBJ_DLL $(DEFS) $(INCS) -ad=obj/fix/testobj_dll.d -adt=$@ -add=$< -fo=$@ $<

obj/fix/testsrv.obj: src/fixtures/testsrv.c | obj/fix
	@test -x $(WATCOM)/binl64/wcc386 || { echo "Open Watcom missing: run 'make toolchain'"; exit 1; }
	$(CC) $(CFLAGS) -bd $(DEFS) $(INCS) -ad=obj/fix/testsrv.d -adt=$@ -add=$< -fo=$@ $<

$(FIX)/MODALSRV.EXE: obj/fix/modalsrv.obj obj/fix/testobj.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ library ole32, oleaut32, uuid file obj/fix/modalsrv.obj, obj/fix/testobj.obj

# The names of the two exports are the undecorated names of the __stdcall
# functions.
$(FIX)/TESTSRV.DLL: obj/fix/testsrv.obj obj/fix/testobj_dll.obj | $(FIX)
	$(LD) option quiet system nt_dll name $@ library ole32, oleaut32, uuid file obj/fix/testsrv.obj, obj/fix/testobj_dll.obj export "DllGetClassObject='_DllGetClassObject@12'", "DllCanUnloadNow='_DllCanUnloadNow@0'"

$(FIX)/MODALCLI.EXE: obj/fix/modalcli.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ library ole32, oleaut32, uuid file $<

$(FIX)/COMPROBE.EXE: obj/fix/comprobe.obj | $(FIX)
	$(LD) option quiet system nt_win name $@ library ole32, oleaut32, uuid file $<

# ISO 9660 level 1: 8.3 upper-case names, readable by Windows 95.
guestkit: $(KIT)

$(KIT): $(FIXTURES) $(GUESTBAT) $(EXE) $(EXE_DBG) $(VXD) build/apichk.exe build/ALLOWED.TXT
	rm -rf obj/guestkit
	mkdir -p obj/guestkit
	cp $(FIXTURES) $(EXE) $(VXD) build/apichk.exe build/ALLOWED.TXT obj/guestkit/
	cp $(EXE_DBG) obj/guestkit/MCP9XD.EXE
	for f in $(GUESTBAT); do sed 's/$$/\r/' "$$f" > "obj/guestkit/$${f##*/}"; done
	xorriso -as mkisofs -quiet -V MCP9XKIT -iso-level 1 -o $@ obj/guestkit

# The second ruff line reports a print() in a live test (T201): pytest -q
# does not show what a passed test printed. A test passes what it saw to
# seen_in_this_run() of tests/live/conftest.py, which adds a line to the
# summary of the run. The third ruff line fails when ruff format would
# rewrite the generated proto.py. genproto.py --check reports a rewritten
# file as stale, and therefore tools/genproto.py writes "# fmt: off" into
# the file.
lint:
	ruff check --no-cache tools/ tests/
	ruff check --no-cache --select T201 tests/live/
	ruff format --no-cache --check bridge/src/mcp9x_bridge/proto.py
	shellcheck tools/*.sh tools/audit/*.sh

# Static analysis with the Win32 library description of cppcheck. A
# finding that is intended has a cppcheck-suppress comment with the reason
# at its place in the source. HANG32 makes its three child controls with
# the control id cast to HMENU and does not keep their handles.
CPPCHECK      ?= cppcheck
CPPCHECKFLAGS  = -q --std=c89 --inline-suppr --error-exitcode=1 --template=gcc \
                 --enable=warning,performance,portability \
                 --platform=win32A --funsigned-char --library=windows \
                 --suppress=intToPointerCast:src/fixtures/hang32.c \
                 --suppress=ignoredReturnValue:src/fixtures/hang32.c
CPPCHECK_SRCS  = $(MODS:%=src/daemon/%.c) src/fixtures/hang32.c \
                 src/fixtures/netprobe.c src/fixtures/modalsrv.c \
                 src/fixtures/testobj.c src/fixtures/testsrv.c \
                 src/fixtures/modalcli.c src/fixtures/comprobe.c \
                 src/fixtures/porthold.c src/fixtures/mcpprobe.c \
                 src/fixtures/vxdcall.c src/fixtures/vxdload.c src/fixtures/memhold.c src/fixtures/wrprobe.c \
                 src/fixtures/procmem.c src/fixtures/tcppeer.c \
                 src/fixtures/freerun.c src/fixtures/freehook.c \
                 src/fixtures/kernhold.c src/fixtures/kernpat.c \
                 src/vxd/main.c src/vxd/mem.c src/vxd/io.c src/vxd/ioctl.c \
                 src/vxd/ioseq.c src/vxd/user.c src/vxd/disk.c src/vxd/pages.c src/vxd/geom.c \
                 src/vxd/reset.c

cppcheck: obj/vxdid.h
	$(CPPCHECK) $(CPPCHECKFLAGS) $(DEFS) -D_WIN32 -DMCP9X_DEBUG \
	    -Iinclude -Isrc/daemon -Isrc/fixtures -Isrc/vxd -Iobj $(CPPCHECK_SRCS)

analyze:
	for f in $(HOSTSRCS); do \
	    $(HOSTCC) -std=c99 -Wall -Wextra -Werror -fanalyzer $(HOSTINCS) \
	        -c -o /dev/null $$f || exit 1; \
	done

# ---- release files -----------------------------------------------------
#
# The files for a Windows 9x machine: the release build, the driver of the
# Full profile (PLAN.md 3.1), the sample settings, README.TXT and
# LICENSE.TXT. The driver is copied as it is. The three text files get
# CR LF line ends and are ASCII: the name in LICENSE loses its diacritic,
# as in the version resource. check-imports and check-stamps run first, so
# the recipe does not run for a build that fails the import gate or holds
# a time stamp.
DIST = build/dist
dist: check-imports check-stamps $(VXD) pkg/MCP9X.INI pkg/README.TXT LICENSE
	@if LC_ALL=C grep -n '[^ -~]' pkg/MCP9X.INI pkg/README.TXT; then \
	    echo "dist: a text file of pkg/ has a character outside ASCII"; exit 1; \
	fi
	@if awk 'length($$0) > 72 { print FILENAME ": line " FNR " has " length($$0) " characters"; bad = 1 } END { exit bad }' \
	        pkg/MCP9X.INI pkg/README.TXT; then :; else \
	    echo "dist: a line of pkg/ is longer than 72 characters"; exit 1; \
	fi
	rm -rf $(DIST)
	mkdir -p $(DIST)
	cp $(EXE) $(DIST)/MCP9X.EXE
	cp $(VXD) $(DIST)/MCP9X.VXD
	sed 's/$$/\r/' pkg/MCP9X.INI > $(DIST)/MCP9X.INI
	sed 's/$$/\r/' pkg/README.TXT > $(DIST)/README.TXT
	iconv -f UTF-8 -t ASCII//TRANSLIT LICENSE | sed 's/$$/\r/' > $(DIST)/LICENSE.TXT

clean:
	rm -rf obj build

FORCE:

-include $(wildcard obj/fix/*.d obj/rel/*.d obj/dbg/*.d obj/vxd/*.d)
