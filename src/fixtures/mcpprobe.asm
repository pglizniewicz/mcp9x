; MCPPROBE.VXD - the device descriptor block, the control procedure, the
; counters and the pulse of the keyboard controller (see mcpprobe.c).
;
; MCPPROBE_DDB: the descriptor block of a Windows 95 virtual device, in
; the field order that the Windows 95 DDK declares for it. The device
; has no identifier of its own (0), offers no services and no API for
; 16-bit code, and has no fixed initialization order (80000000h). The last
; five fields hold the values that the VxDs of Windows have there.
;
; probe_control: Windows calls the control procedure with the number of
; a system control message in EAX and takes a clear carry flag for
; success. The procedure counts every message, in probe_msgs or, from
; number MSGS on, in probe_other. The device installs nothing, so every
; message succeeds, the two that Windows sends when it loads the device
; (1Bh) and when it unloads it (1Ch) among them. Message 23h is a device
; control call of a Win32 program: ESI holds the address of its
; parameters, and the value returned in EAX is 0 or a Win32 error code.
;
; _probe_pulse: with the interrupts disabled, waits until the input
; buffer of the keyboard controller is empty (bit 1 of the status at
; port 64h), writes the command to port 64h and reads the status
; PULSE_SPIN times more. Command FEh makes the controller pulse the
; reset line of the processor, so the routine returns only when the
; processor was not reset. It stores the last status byte and the
; number of the reads of the first wait in probe_kbc; it does not touch
; memory of the caller, which may be paged out.
;
; _probe_fault: reads four bytes at the given linear address. The read is
; the instruction at _probe_fault_at.
;
; Everything is in the segment _LTEXT of class LCODE, the data too: the
; linker then makes one object, which has the preload flag.

        .386p
        .model flat

        extrn _probe_dioc:near

        public MCPPROBE_DDB
        public _probe_ddb
        public _probe_opens
        public _probe_closes
        public _probe_calls
        public _probe_other
        public _probe_msgs
        public _probe_kbc
        public _probe_pulse
        public _probe_fault
        public _probe_fault_at

MSGS            equ 64              ; MCPPROBE_MSGS of mcpprobe.h
MSG_DEVICE_CTL  equ 23h
KBC_PORT        equ 64h
KBC_IN_FULL     equ 02h
PULSE_WAIT      equ 00100000h       ; status reads before the command
PULSE_SPIN      equ 00100000h       ; status reads after the command

_LTEXT  segment dword public use32 'LCODE'

_probe_ddb label dword
MCPPROBE_DDB label dword
        dd 0                            ; next block, set by Windows
        dw 0400h                        ; version of the device kit: 4.0
        dw 0                            ; no device identifier
        db 1, 0                         ; version of the device: 1.0
        dw 0                            ; flags, set by Windows
        db 'MCPPROBE'                   ; name, 8 characters
        dd 80000000h                    ; no fixed initialization order
        dd offset probe_control         ; control procedure
        dd 0                            ; no API for virtual-8086 mode
        dd 0                            ; no API for protected mode
        dd 0, 0                         ; entry points of those APIs
        dd 0                            ; reference data
        dd 0, 0                         ; no service table
        dd 0                            ; no Win32 service table
        dd 50726576h                    ; 'Prev'
        dd 50h                          ; size of the block
        dd 52737631h, 52737632h, 52737633h  ; 'Rsv1', 'Rsv2', 'Rsv3'

_probe_opens    dd 0
_probe_closes   dd 0
_probe_calls    dd 0
_probe_other    dd 0
_probe_msgs     dd MSGS dup (0)
_probe_kbc      dd 0, 0                 ; status, status reads

probe_control proc near
        cmp eax, MSGS
        jae short ctl_other
        inc dword ptr [_probe_msgs + eax*4]
        jmp short ctl_counted
ctl_other:
        inc dword ptr [_probe_other]
ctl_counted:
        cmp eax, MSG_DEVICE_CTL
        jne short ctl_done
        push esi
        call _probe_dioc
        add esp, 4
ctl_done:
        clc
        ret
probe_control endp

; unsigned long __cdecl probe_pulse(unsigned long command);
; Returns 1 when no command was written and 2 when the command was
; written and the processor still runs.
_probe_pulse proc near
        push ebx
        mov ecx, [esp + 8]              ; the command
        pushfd
        cli
        xor ebx, ebx
kbc_wait:
        in al, KBC_PORT
        inc ebx
        test al, KBC_IN_FULL
        jz short kbc_write
        cmp ebx, PULSE_WAIT
        jb short kbc_wait
        movzx eax, al
        mov dword ptr [_probe_kbc], eax
        mov dword ptr [_probe_kbc + 4], ebx
        popfd
        mov eax, 1
        pop ebx
        ret
kbc_write:
        movzx eax, al
        mov dword ptr [_probe_kbc], eax
        mov dword ptr [_probe_kbc + 4], ebx
        mov al, cl
        out KBC_PORT, al
        mov ecx, PULSE_SPIN
kbc_spin:
        in al, KBC_PORT
        dec ecx
        jnz short kbc_spin
        popfd
        mov eax, 2
        pop ebx
        ret
_probe_pulse endp

; void __cdecl probe_fault(unsigned long address);
_probe_fault proc near
        mov eax, [esp + 4]
_probe_fault_at label near
        mov eax, [eax]
        ret
_probe_fault endp

_LTEXT  ends

        end
