; pulse.asm - the pulse that resets the machine, and the time-out that
; sends it when a call of reset.c takes too long.
;
; The three routines are those of the probe driver
; (src/fixtures/mcpprobe.asm), with which the pulse and the time-out were
; measured (docs/TESTING.md, "Phase 4, step 1" and "Phase 4, step 3"):
; the time-out is set with the interrupts enabled and cancelled with the
; interrupts off. What differs from the probe is named at each routine.
;
; u32 __cdecl reset_pulse(void)
;
; With the interrupts off, waits until the input buffer of the keyboard
; controller is empty (bit 1 of the status at port 64h), writes the command
; FEh to port 64h and reads the status PULSE_SPIN times more. The command
; makes the controller pulse the reset line of the processor, so the routine
; returns only when the processor was not reset: 1 when the buffer did not
; become empty and no command was written, 2 when the command was written
; and the processor still runs. The routine of the probe takes the command
; as its argument and stores the status that it read. A test build with
; NOPULSE writes the command FFh, which pulses no line, as the probe did in
; its control runs: the routine then returns 2.
;
; u32 __cdecl reset_guard_set(u32 ms)
;
; Sets a time-out of `ms` milliseconds. Returns its handle, or 0 when
; Windows set none. No time-out may be left when it is called
; (reset_guard_cancel). The routine of the probe stores the handle without a
; look at reset_fired.
;
; void __cdecl reset_guard_cancel(void)
;
; Cancels the time-out that is left. The interrupts are off from the read of
; the handle to the end of the cancellation: the callback cannot run in
; between.
;
; reset_guard_fire is the callback of the time-out. Windows calls the
; callback of an asynchronous time-out while it handles a hardware
; interrupt, also while Ring 0 code is in a loop. A page fault at that time
; stops the machine, so the callback calls no service and only reset_pulse,
; and its code and its two variables are in the segment _LTEXT of class
; LCODE, which stays in memory. The callback of the probe also calls
; Get_System_Time.
;
; reset_guard holds a handle only while its time-out has not ended. The
; callback clears it and sets reset_fired. reset_guard_set stores the
; handle only when the callback has not run since the service returned it;
; the interrupts are off for that comparison and the store, which call no
; service.
;
; A service of the virtual machine manager (VMM, device 1) is called with
; the instruction INT 20h, followed by the number of the service and the
; number of the device. The numbers are the ones of the Windows 95 DDK.

        .386p
        .model flat

        public _reset_pulse
        public _reset_guard_set
        public _reset_guard_cancel

KBC_PORT            equ 64h
KBC_IN_FULL         equ 02h
ifdef NOPULSE
KBC_PULSE_RESET     equ 0FFh
else
KBC_PULSE_RESET     equ 0FEh
endif
PULSE_WAIT          equ 00100000h       ; status reads before the command
PULSE_SPIN          equ 00100000h       ; status reads after the command

VMM                 equ 0001h
Cancel_Time_Out     equ 003Eh           ; ESI: the handle
Set_Async_Time_Out  equ 00FEh           ; EAX: milliseconds, EDX: a value for
                                        ; the callback, ESI: the callback;
                                        ; returns the handle in ESI, or 0

service macro device, number
        int 20h
        dw number
        dw device
        endm

_LTEXT  segment dword public use32 'LCODE'

reset_guard     dd 0                    ; the handle of the time-out, or 0
reset_fired     dd 0                    ; not 0: the callback has run since
                                        ; the last reset_guard_set

_reset_pulse proc near
        push ebx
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
        popfd
        mov eax, 1
        pop ebx
        ret
kbc_write:
        mov al, KBC_PULSE_RESET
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
_reset_pulse endp

_reset_guard_set proc near
        push esi
        mov eax, [esp + 8]
        xor edx, edx
        mov dword ptr [reset_fired], edx
        mov esi, offset reset_guard_fire
        service VMM, Set_Async_Time_Out
        pushfd
        cli
        cmp dword ptr [reset_fired], 0
        jne short set_ended
        mov dword ptr [reset_guard], esi
set_ended:
        popfd
        mov eax, esi
        pop esi
        ret
_reset_guard_set endp

_reset_guard_cancel proc near
        push esi
        pushfd
        cli
        xor esi, esi
        xchg esi, dword ptr [reset_guard]
        or esi, esi
        jz short cancel_none
        service VMM, Cancel_Time_Out
cancel_none:
        popfd
        pop esi
        ret
_reset_guard_cancel endp

reset_guard_fire proc near
        pushad
        mov dword ptr [reset_guard], 0
        mov dword ptr [reset_fired], 1
        call _reset_pulse
        popad
        ret
reset_guard_fire endp

_LTEXT  ends

        end
