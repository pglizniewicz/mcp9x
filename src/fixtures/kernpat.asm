; KERNPAT.VXD - the device descriptor block, the control procedure, the
; data and the service calls of the device (see kernpat.h and kernpat.c).
;
; KERNPAT_DDB: the descriptor block of a Windows 95 virtual device, as in
; mcpprobe.asm and freehook.asm.
;
; pat_control: Windows calls the control procedure with the number of a
; system control message in EAX and takes a clear carry flag for success.
; Message 1Bh (Windows loads the device) reserves the addresses, puts the
; memory there and fills it; message 1Ch (Windows unloads the device) frees
; them. Both return with a clear carry flag whatever the services
; returned: KERNPAT_GET reports what the load reached. The procedure keeps
; all registers over these two messages, as the control procedure of the
; driver of the product does (src/vxd/control.asm). Message 23h is a
; device control call of a Win32 program: ESI holds the address of its
; parameters, and the value returned in EAX is 0 or a Win32 error code.
;
; The procedures from _pat_reserve on call services of the virtual machine
; manager (VMM, device 1). Such a call is the instruction INT 20h, followed
; by the number of the service and the number of the device. The services
; have the C calling convention: the caller removes the parameters, and
; EAX, ECX, EDX and the flags can change. The numbers of the services and
; the values of the flags are those of src/vxd/vmm.h, which has them from
; the Windows 95 DDK; src/vxd/pages.c allocates the memory of the driver of
; the product with the same two calls and the same flags.
;
; The code and the data are in the segment _LTEXT of class LCODE, so the
; linker makes one object, which Windows keeps in memory.

        .386p
        .model flat

        extrn _pat_dioc:near
        extrn _pat_load:near
        extrn _pat_unload:near

        public KERNPAT_DDB
        public _pat_step
        public _pat_at
        public _pat_reserved
        public _pat_committed
        public _pat_reserve
        public _pat_commit
        public _pat_free

MSG_DYNAMIC_INIT        equ 1Bh
MSG_DYNAMIC_EXIT        equ 1Ch
MSG_DEVICE_CTL          equ 23h

VMM                     equ 0001h
PageFree                equ 0055h
PageReserve             equ 011Dh
PageCommit              equ 011Eh
PR_SYSTEM               equ 80080000h   ; anywhere in the system arena
PR_FIXED                equ 00000008h
PD_FIXEDZERO            equ 00000003h   ; cleared memory that is never paged out
PC_FIXED                equ 00000008h
PC_WRITEABLE            equ 00020000h

service macro device, number
        int 20h
        dw number
        dw device
        endm

_LTEXT  segment dword public use32 'LCODE'

KERNPAT_DDB label dword
        dd 0                            ; next block, set by Windows
        dw 0400h                        ; version of the device kit: 4.0
        dw 0                            ; no device identifier
        db 1, 0                         ; version of the device: 1.0
        dw 0                            ; flags, set by Windows
        db 'KERNPAT '                   ; name, 8 characters
        dd 80000000h                    ; no fixed initialization order
        dd offset pat_control           ; control procedure
        dd 0                            ; no API for virtual-8086 mode
        dd 0                            ; no API for protected mode
        dd 0, 0                         ; entry points of those APIs
        dd 0                            ; reference data
        dd 0, 0                         ; no service table
        dd 0                            ; no Win32 service table
        dd 50726576h                    ; 'Prev'
        dd 50h                          ; size of the block
        dd 52737631h, 52737632h, 52737633h  ; 'Rsv1', 'Rsv2', 'Rsv3'

_pat_step       dd 0                    ; KERNPAT_NOTHING, ..._ADDRESSES or ..._FILLED
_pat_at         dd 0FFFFFFFFh           ; the reservation, or 0FFFFFFFFh
_pat_reserved   dd 0                    ; what _PageReserve returned
_pat_committed  dd 0                    ; what _PageCommit returned

pat_control proc near
        cmp eax, MSG_DEVICE_CTL
        je short ctl_call
        cmp eax, MSG_DYNAMIC_INIT
        je short ctl_init
        cmp eax, MSG_DYNAMIC_EXIT
        je short ctl_exit
        clc
        ret
ctl_call:
        cld
        push esi
        call _pat_dioc
        add esp, 4
        clc
        ret
ctl_init:
        cld
        pushad
        call _pat_load
        popad
        clc
        ret
ctl_exit:
        cld
        pushad
        call _pat_unload
        popad
        clc
        ret
pat_control endp

; unsigned long __cdecl pat_reserve(unsigned long pages);
; Reserves pages of the system arena. Returns the address, or 0FFFFFFFFh.
_pat_reserve proc near
        mov eax, [esp + 4]
        push PR_FIXED
        push eax
        push PR_SYSTEM
        service VMM, PageReserve
        add esp, 12
        ret
_pat_reserve endp

; unsigned long __cdecl pat_commit(unsigned long page, unsigned long pages);
; Puts cleared memory that can be written and is never paged out at
; reserved pages; page is the number of the first one. Returns 0 when that
; failed. The parameters of the service are the page, the number of pages,
; the pager, the data of the pager and the flags.
_pat_commit proc near
        mov eax, [esp + 8]
        mov ecx, [esp + 4]
        push PC_FIXED + PC_WRITEABLE
        push 0
        push PD_FIXEDZERO
        push eax
        push ecx
        service VMM, PageCommit
        add esp, 20
        ret
_pat_commit endp

; unsigned long __cdecl pat_free(unsigned long address);
; Frees a reservation and its memory. Returns 0 when that failed.
_pat_free proc near
        mov eax, [esp + 4]
        push 0
        push eax
        service VMM, PageFree
        add esp, 8
        ret
_pat_free endp

_LTEXT  ends

        end
