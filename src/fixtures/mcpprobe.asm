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
; number MSGS on, in probe_other. Outside a MCPPROBE_FLUSH call the device
; has nothing installed, so every message succeeds, the two that Windows
; sends when it loads the device (1Bh) and when it unloads it (1Ch) among
; them. Message 23h is a device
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
; The procedures from _probe_time on call services of the virtual machine
; manager (VMM, device 1) and of the file system manager (IFSMgr, device
; 40h). Such a call is the instruction INT 20h, followed by the number of
; the service and the number of the device. When the instruction is
; executed for the first time, Windows replaces it with a call of the
; service. The numbers are the ones of the Windows 95 DDK.
;
; probe_guard_fire is the callback of the time-out. For an asynchronous
; time-out Windows calls it while it handles a hardware interrupt, so it
; calls only Get_System_Time, which is allowed there, and _probe_pulse,
; which calls no service.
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
        public _probe_guard
        public _probe_fired
        public _probe_guard_pulse
        public _probe_sem
        public _probe_flushed
        public _probe_time
        public _probe_clock
        public _probe_vol_flush
        public _probe_guard_set
        public _probe_guard_cancel
        public _probe_sem_create
        public _probe_sem_wait
        public _probe_sem_signal
        public _probe_sem_destroy
        public _probe_page_info
        public _probe_reserve
        public _probe_page_free
        public _probe_get_ddb
        public _probe_check_range

MSGS            equ 64              ; MCPPROBE_MSGS of mcpprobe.h
UNITS           equ 26              ; MCPPROBE_UNITS of mcpprobe.h
MSG_DEVICE_CTL  equ 23h
KBC_PORT        equ 64h
KBC_IN_FULL     equ 02h
PULSE_WAIT      equ 00100000h       ; status reads before the command
PULSE_SPIN      equ 00100000h       ; status reads after the command

VMM                     equ 0001h
Create_Semaphore        equ 0025h
Destroy_Semaphore       equ 0026h
Wait_Semaphore          equ 0027h
Signal_Semaphore        equ 0028h
Set_Global_Time_Out     equ 003Ch
Cancel_Time_Out         equ 003Eh
Get_System_Time         equ 003Fh
PageFree                equ 0055h
PageCheckLinRange       equ 0067h
GetDemandPageInfo       equ 006Fh
Set_Async_Time_Out      equ 00FEh
PageReserve             equ 011Dh
Get_System_Time_Address equ 0144h
Get_DDB                 equ 0146h
IFSMGR                  equ 0040h
VolFlush                equ 004Ch
BLOCK_SVC_INTS          equ 1       ; events run while the thread waits
PR_SYSTEM               equ 80080000h   ; anywhere in the system arena
PR_FIXED                equ 00000008h

service macro device, number
        int 20h
        dw number
        dw device
        endm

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
_probe_guard    dd 0                    ; handle of the time-out, or 0
_probe_fired    dd 0                    ; when its callback ran, or 0
_probe_guard_pulse dd 0                 ; not 0: the callback pulses
_probe_sem      dd 0                    ; the semaphore of a running wait
_probe_flushed  dd 7 + 2 * UNITS dup (0)    ; McpProbeFlushed of mcpprobe.h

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

; unsigned long __cdecl probe_time(void);  milliseconds since the start
_probe_time proc near
        service VMM, Get_System_Time
        ret
_probe_time endp

; volatile unsigned long *__cdecl probe_clock(void);
; The address of the clock that Windows updates at timer interrupts.
_probe_clock proc near
        service VMM, Get_System_Time_Address
        ret
_probe_clock endp

; unsigned long __cdecl probe_vol_flush(unsigned long unit);
; _VolFlush with the flags 0: write the changed data, discard nothing.
_probe_vol_flush proc near
        push ebx
        push esi
        push edi
        push ebp
        mov eax, [esp + 20]
        push 0
        push eax
        service IFSMGR, VolFlush
        add esp, 8
        pop ebp
        pop edi
        pop esi
        pop ebx
        ret
_probe_vol_flush endp

; unsigned long __cdecl probe_guard_set(unsigned long ms, unsigned long async);
; Returns the handle of the time-out, or 0.
_probe_guard_set proc near
        push esi
        mov eax, [esp + 8]
        mov ecx, [esp + 12]
        xor edx, edx
        mov dword ptr [_probe_fired], edx
        mov esi, offset probe_guard_fire
        or ecx, ecx
        jnz short set_async
        service VMM, Set_Global_Time_Out
        jmp short set_done
set_async:
        service VMM, Set_Async_Time_Out
set_done:
        mov dword ptr [_probe_guard], esi
        mov eax, esi
        pop esi
        ret
_probe_guard_set endp

; void __cdecl probe_guard_cancel(void);
; The interrupts are off from the read of the handle to the end of the
; cancellation: the callback cannot run in between.
_probe_guard_cancel proc near
        push esi
        pushfd
        cli
        xor esi, esi
        xchg esi, dword ptr [_probe_guard]
        or esi, esi
        jz short cancel_none
        service VMM, Cancel_Time_Out
cancel_none:
        popfd
        pop esi
        ret
_probe_guard_cancel endp

probe_guard_fire proc near
        pushad
        mov dword ptr [_probe_guard], 0
        service VMM, Get_System_Time
        mov dword ptr [_probe_fired], eax
        cmp dword ptr [_probe_guard_pulse], 0
        je short fire_done
        push 0FEh
        call _probe_pulse
        add esp, 4
fire_done:
        popad
        ret
probe_guard_fire endp

; unsigned long __cdecl probe_sem_create(void);  the handle, or 0
_probe_sem_create proc near
        xor ecx, ecx
        service VMM, Create_Semaphore
        jnc short sem_made
        xor eax, eax
sem_made:
        ret
_probe_sem_create endp

; void __cdecl probe_sem_wait(unsigned long handle);
_probe_sem_wait proc near
        mov eax, [esp + 4]
        mov ecx, BLOCK_SVC_INTS
        service VMM, Wait_Semaphore
        ret
_probe_sem_wait endp

; void __cdecl probe_sem_signal(unsigned long handle);
_probe_sem_signal proc near
        mov eax, [esp + 4]
        service VMM, Signal_Semaphore
        ret
_probe_sem_signal endp

; void __cdecl probe_sem_destroy(unsigned long handle);
_probe_sem_destroy proc near
        mov eax, [esp + 4]
        service VMM, Destroy_Semaphore
        ret
_probe_sem_destroy endp

; void __cdecl probe_page_info(unsigned long info[16]);
_probe_page_info proc near
        mov eax, [esp + 4]
        push 0
        push eax
        service VMM, GetDemandPageInfo
        add esp, 8
        ret
_probe_page_info endp

; unsigned long __cdecl probe_reserve(unsigned long pages);
; Reserves pages of the system arena. Returns the address, or 0FFFFFFFFh.
_probe_reserve proc near
        mov eax, [esp + 4]
        push PR_FIXED
        push eax
        push PR_SYSTEM
        service VMM, PageReserve
        add esp, 12
        ret
_probe_reserve endp

; unsigned long __cdecl probe_page_free(unsigned long address);
; Returns 0 when that failed.
_probe_page_free proc near
        mov eax, [esp + 4]
        push 0
        push eax
        service VMM, PageFree
        add esp, 8
        ret
_probe_page_free endp

; unsigned long __cdecl probe_get_ddb(const char *name);
; Returns the device descriptor block of the device with that name of 8
; characters, or 0. The service takes the identifier of a device in EAX (0:
; find by name) and the name at EDI, and returns the block in ECX.
_probe_get_ddb proc near
        push edi
        mov edi, [esp + 8]
        xor eax, eax
        service VMM, Get_DDB
        mov eax, ecx
        pop edi
        ret
_probe_get_ddb endp

; unsigned long __cdecl probe_check_range(unsigned long page, unsigned long pages);
; Returns how many pages from that page number on are committed.
_probe_check_range proc near
        mov eax, [esp + 8]
        mov ecx, [esp + 4]
        push 0
        push eax
        push ecx
        service VMM, PageCheckLinRange
        add esp, 12
        ret
_probe_check_range endp

_LTEXT  ends

        end
