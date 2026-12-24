; control.asm - the device descriptor block and the control procedure of
; MCP9X.VXD.
;
; MCP9X_DDB is the descriptor block of a Windows 95 virtual device, in the
; field order that the Windows 95 DDK declares for it. The device has no
; identifier of its own (0), offers no services and no API for 16-bit
; code, and has no fixed initialization order. The last five fields hold
; the values that the VxDs of Windows have there.
;
; Windows calls the control procedure with the number of a system control
; message in EAX and treats a clear carry flag as success.
;
;   1Bh  SYS_DYNAMIC_DEVICE_INIT: the driver was loaded for a program
;   01h  DEVICE_INIT: the driver was loaded at the start of Windows
;   23h  W32_DEVICEIOCONTROL: a call of a Win32 program. ESI has the
;        address of its parameters (Dioc of ioctl.h); the value returned in
;        EAX is 0 or a Win32 error code
;
; The driver has nothing to do for any other message, 1Ch among them
; (SYS_DYNAMIC_DEVICE_EXIT, before the driver is unloaded): it installs
; nothing.

        .386p
        .model flat

        extrn _vxd_ioctl:near
        extrn _vxd_load:dword

        public MCP9X_DDB

MSG_DEVICE_INIT     equ 01h
MSG_DYNAMIC_INIT    equ 1Bh
MSG_DEVICE_CONTROL  equ 23h
LOAD_DYNAMIC        equ 1           ; MCP9X_VXD_DYNAMIC of mcp9x_vxd.h
LOAD_STATIC         equ 2           ; MCP9X_VXD_STATIC

_LTEXT  segment dword public use32 'LCODE'

MCP9X_DDB label dword
        dd 0                            ; next block, set by Windows
        dw 0400h                        ; version of the device kit: 4.0
        dw 0                            ; no device identifier
        db 1, 0                         ; version of the device; the daemon
                                        ; uses MCP9X_IOCTL_GET_VERSION
        dw 0                            ; flags, set by Windows
        db 'MCP9X   '                   ; name, padded to 8 characters
        dd 80000000h                    ; no fixed initialization order
        dd offset vxd_control           ; control procedure
        dd 0                            ; no API for virtual-8086 mode
        dd 0                            ; no API for protected mode
        dd 0, 0                         ; entry points of those APIs
        dd 0                            ; reference data
        dd 0, 0                         ; no service table
        dd 0                            ; no Win32 service table
        dd 50726576h                    ; 'Prev'
        dd 50h                          ; size of the block
        dd 52737631h, 52737632h, 52737633h  ; 'Rsv1', 'Rsv2', 'Rsv3'

vxd_control proc near
        cmp eax, MSG_DEVICE_CONTROL
        je short device_control
        cmp eax, MSG_DYNAMIC_INIT
        jne short not_dynamic
        mov dword ptr [_vxd_load], LOAD_DYNAMIC
not_dynamic:
        cmp eax, MSG_DEVICE_INIT
        jne short not_static
        mov dword ptr [_vxd_load], LOAD_STATIC
not_static:
        clc
        ret
device_control:
        cld
        push esi
        call _vxd_ioctl
        add esp, 4
        clc
        ret
vxd_control endp

_LTEXT  ends

        end
