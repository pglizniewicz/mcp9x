; FREEHOOK.VXD - the device descriptor block, the control procedure and
; the hook procedure of the service _PageFree (see freehook.h and
; freehook.c).
;
; FREEHOOK_DDB: the descriptor block of a Windows 95 virtual device, as in
; mcpprobe.asm.
;
; hook_control: Windows calls the control procedure with the number of a
; system control message in EAX and takes a clear carry flag for success.
; Message 1Bh (Windows loads the device) installs the hook, message 1Ch
; (Windows unloads it) removes it; both return with the carry flag set
; when Hook_Device_Service or Unhook_Device_Service failed, so the device
; is not unloaded while the hook is installed. The unload does not wait
; for a call that is inside the handler of before the hook at that time.
; Message 23h is a device control call of a Win32 program: ESI holds the
; address of its parameters, and the value returned in EAX is 0 or a Win32
; error code.
;
; free_hook: Windows calls it in place of the service _PageFree, with the
; stack of the caller: the return address, the handle of the pages and the
; flags. The 8 bytes before it are the header that the macro BeginProc of
; the Windows 95 DDK makes for a hook procedure (HOOK_PROC): a short jump
; to the procedure and an indirect jump through the variable free_prev.
; Hook_Device_Service finds the variable through that header and stores the
; handler that was there before in it, and only a hook with that header can
; be removed with Unhook_Device_Service (by the Windows 95 DDK the removal
; also fails when a hook that was installed later has none). The code of
; the device does not write to free_prev, with one exception: when the
; variable is still 0 after Hook_Device_Service, the control procedure
; stores the address that the service returned and sets the state
; FREEHOOK_BY_DEVICE.
;
; _PageFree has the C calling convention (src/vxd/vmm.h declares it so):
; the caller removes the parameters and expects that EAX, ECX, EDX and the
; flags can change. So the hook copies the two parameters before it calls
; the handler, and it uses ECX and EDX while it stores a call. It keeps
; the data of one call on the stack and in registers, because the service
; can be called again before a call returns. The index of a stored call
; comes from one XADD instruction.
;
; A service call is the instruction INT 20h, followed by the number of the
; service and the number of the device (the virtual machine manager is
; device 1). The numbers come from the Windows 95 DDK.
;
; The code and the data are in the segment _LTEXT of class LCODE, so the
; linker makes one object, which Windows keeps in memory.

        .486p
        .model flat

        extrn _hook_dioc:near

        public FREEHOOK_DDB
        public _hook_state
        public _hook_armed
        public _hook_count
        public _hook_zero
        public _hook_total
        public _hook_log
        public _hook_get_ddb

MSG_DYNAMIC_INIT        equ 1Bh
MSG_DYNAMIC_EXIT        equ 1Ch
MSG_DEVICE_CTL          equ 23h
ENTRIES                 equ 32          ; FREEHOOK_ENTRIES of freehook.h

VMM                     equ 0001h
Hook_Device_Service     equ 0090h
Unhook_Device_Service   equ 011Ch
Get_DDB                 equ 0146h
PAGE_FREE               equ 00010055h   ; service 55h of device 1: _PageFree

service macro device, number
        int 20h
        dw number
        dw device
        endm

_LTEXT  segment dword public use32 'LCODE'

FREEHOOK_DDB label dword
        dd 0                            ; next block, set by Windows
        dw 0400h                        ; version of the device kit: 4.0
        dw 0                            ; no device identifier
        db 1, 0                         ; version of the device: 1.0
        dw 0                            ; flags, set by Windows
        db 'FREEHOOK'                   ; name, 8 characters
        dd 80000000h                    ; no fixed initialization order
        dd offset hook_control          ; control procedure
        dd 0                            ; no API for virtual-8086 mode
        dd 0                            ; no API for protected mode
        dd 0, 0                         ; entry points of those APIs
        dd 0                            ; reference data
        dd 0, 0                         ; no service table
        dd 0                            ; no Win32 service table
        dd 50726576h                    ; 'Prev'
        dd 50h                          ; size of the block
        dd 52737631h, 52737632h, 52737633h  ; 'Rsv1', 'Rsv2', 'Rsv3'

free_prev       dd 0                    ; the handler before the hook
_hook_state     dd 0                    ; 0: no hook; else FREEHOOK_BY_...
_hook_armed     dd 0                    ; not 0: the calls are recorded
_hook_count     dd 0
_hook_zero      dd 0
_hook_total     dd 0
_hook_log       dd 3 * ENTRIES dup (0)  ; FreeHookCall of freehook.h

hook_control proc near
        cmp eax, MSG_DEVICE_CTL
        je short ctl_call
        cmp eax, MSG_DYNAMIC_INIT
        je short ctl_init
        cmp eax, MSG_DYNAMIC_EXIT
        je short ctl_exit
        clc
        ret
ctl_call:
        push esi
        call _hook_dioc
        add esp, 4
        clc
        ret
ctl_init:
        push esi
        mov eax, PAGE_FREE
        mov esi, offset free_hook
        service VMM, Hook_Device_Service
        mov eax, esi                    ; the handler before the hook
        pop esi
        jc short ctl_failed
        mov dword ptr [_hook_state], 1
        cmp dword ptr [free_prev], 0
        jne short ctl_ok
        mov [free_prev], eax
        mov dword ptr [_hook_state], 2
ctl_ok:
        clc
        ret
ctl_exit:
        cmp dword ptr [_hook_state], 0
        je short ctl_ok
        mov dword ptr [_hook_armed], 0
        push esi
        mov eax, PAGE_FREE
        mov esi, offset free_hook
        service VMM, Unhook_Device_Service
        pop esi
        jc short ctl_failed
        mov dword ptr [_hook_state], 0
        clc
        ret
ctl_failed:
        stc
        ret
hook_control endp

        db 0EBh, 06h                    ; jmp short free_hook
        db 0FFh, 25h                    ; jmp dword ptr [free_prev]
        dd offset free_prev
free_hook proc near
        inc dword ptr [_hook_total]
        push dword ptr [esp + 8]        ; the flags
        push dword ptr [esp + 8]        ; the handle
        call dword ptr [free_prev]
        add esp, 8
        cmp dword ptr [_hook_armed], 0
        je short fh_done
        test eax, eax
        jnz short fh_store
        inc dword ptr [_hook_zero]
fh_store:
        mov ecx, 1
        xadd dword ptr [_hook_count], ecx   ; ECX: the calls before this one
        cmp ecx, ENTRIES
        jae short fh_done
        lea ecx, [ecx + ecx*2]
        mov edx, [esp]                  ; the return address of the caller
        mov [_hook_log + ecx*4], edx
        mov edx, [esp + 4]              ; the handle
        mov [_hook_log + ecx*4 + 4], edx
        mov [_hook_log + ecx*4 + 8], eax
fh_done:
        ret
free_hook endp

; unsigned long __cdecl hook_get_ddb(const char *name);
; Returns the device descriptor block of the device with that name of 8
; characters, or 0. The service takes the identifier of a device in EAX (0:
; find by name) and the name at EDI, and returns the block in ECX.
_hook_get_ddb proc near
        push edi
        mov edi, [esp + 8]
        xor eax, eax
        service VMM, Get_DDB
        mov eax, ecx
        pop edi
        ret
_hook_get_ddb endp

_LTEXT  ends

        end
