; int13.asm - interrupt 13h from the driver, in nested execution in the
; virtual-8086 mode of the current virtual machine (disk.c).
;
; u32 __cdecl int13_call(Int13 *r)
;
; Issues the interrupt with the registers of *r and stores the registers and
; the flags after it there. Copies r->bytes bytes of r->data to the
; translation buffer of Windows, which is memory below 1 MB, and back after
; the interrupt. DS:SI is the address of that buffer. Returns 1, or 0 when
; the buffer had no room; the interrupt was not issued then.
;
; With HOW_DOS the interrupt is 21h and DS:DX is the address of the buffer.
;
; The caller has entered a must-complete section, so the interrupt is issued
; with the service that the Windows 95 DDK has for such a section. *r and
; its data are locked memory.
;
; The carry flag is set before the interrupt, and the BIOS functions clear
; it when they succeed. So an interrupt that no handler has served is an
; error.
;
; The threads of the system virtual machine share the translation buffer,
; which works like a stack: the last part that was allocated must be freed
; first. The V86 mutex is therefore taken before the allocation and released
; after the free. Begin_Nest_V86_Exec takes the same mutex once more.

        .386p
        .model flat

        public _int13_call

VMM                     equ 0001h
Get_Cur_VM_Handle       equ 0001h       ; returns it in EBX
Begin_Nest_V86_Exec     equ 0082h
End_Nest_Exec           equ 0086h
Save_Client_State       equ 008Dh       ; to the block at EDI
Restore_Client_State    equ 008Eh       ; from the block at ESI
Get_Cur_Thread_Handle   equ 0108h       ; returns it in EDI
ExecIntMustComplete     equ 013Ah       ; EAX: the number of the interrupt
Begin_V86_Serialization equ 013Ch       ; ECX: BLOCK_SVC_INTS
End_V86_Serialization   equ 0172h

V86MMGR                 equ 0006h
Allocate_Buffer         equ 0008h       ; EBP, EBX, ECX, carry clear; returns
                                        ; ECX and in EDI segment:offset
Free_Buffer             equ 0009h       ; EBP, EBX, ECX, carry clear

BLOCK_SVC_INTS          equ 1           ; events run while the thread waits
CB_HIGH_LINEAR          equ 4           ; in the control block of a virtual
                                        ; machine: the linear address of its
                                        ; first megabyte
TCB_CLIENT              equ 10h         ; in the control block of a thread:
                                        ; the address of its client registers

; The client registers.
CLIENT_SIZE             equ 6Ch
CLIENT_ESI              equ 04h
CLIENT_EBX              equ 10h
CLIENT_EDX              equ 14h
CLIENT_ECX              equ 18h
CLIENT_EAX              equ 1Ch
CLIENT_EFLAGS           equ 2Ch
CARRY                   equ 1
CLIENT_ES               equ 38h
CLIENT_DS               equ 3Ch

; Int13 of disk.c.
I_EAX                   equ 0
I_EBX                   equ 4
I_ECX                   equ 8
I_EDX                   equ 12
I_FLAGS                 equ 16
I_HOW                   equ 20
I_BYTES                 equ 24
I_DATA                  equ 28
HOW_PACKET              equ 1
HOW_BX                  equ 2
HOW_DOS                 equ 4
PACKET                  equ 16

service macro device, number
        int 20h
        dw number
        dw device
        endm

_LTEXT  segment dword public use32 'LCODE'

_int13_call proc near
        push ebp
        push ebx
        push esi
        push edi
        mov esi, [esp + 20]
        service VMM, Get_Cur_VM_Handle
        service VMM, Get_Cur_Thread_Handle
        mov ebp, [edi + TCB_CLIENT]
        mov ecx, BLOCK_SVC_INTS
        service VMM, Begin_V86_Serialization
        push 0                                  ; the result
        sub esp, CLIENT_SIZE
        mov edi, esp
        service VMM, Save_Client_State

        mov ecx, [esi + I_BYTES]
        push esi
        clc
        service V86MMGR, Allocate_Buffer
        pop esi
        jc restore
        push ecx                                ; the size of the allocation
        push edi                                ; segment:offset
        cmp ecx, [esi + I_BYTES]
        jb free

        call linear                             ; EAX: the buffer
        push esi
        mov ecx, [esi + I_BYTES]
        mov esi, [esi + I_DATA]
        mov edi, eax
        cld
        rep movsb
        pop esi
        test dword ptr [esi + I_HOW], HOW_PACKET
        jz short no_packet
        mov edx, [esp]
        add edx, PACKET
        mov [eax + 4], edx
no_packet:
        service VMM, Begin_Nest_V86_Exec
        movzx eax, word ptr [esp]
        mov [ebp + CLIENT_ESI], eax
        lea edx, [eax + PACKET]
        test dword ptr [esi + I_HOW], HOW_BX
        jnz short set_bx
        mov edx, [esi + I_EBX]
set_bx:
        mov [ebp + CLIENT_EBX], edx
        mov ax, [esp + 2]
        mov [ebp + CLIENT_DS], ax
        mov [ebp + CLIENT_ES], ax
        mov eax, [esi + I_EAX]
        mov [ebp + CLIENT_EAX], eax
        mov eax, [esi + I_ECX]
        mov [ebp + CLIENT_ECX], eax
        mov eax, [esi + I_EDX]
        test dword ptr [esi + I_HOW], HOW_DOS
        jz short set_dx
        movzx eax, word ptr [esp]
set_dx:
        mov [ebp + CLIENT_EDX], eax
        or dword ptr [ebp + CLIENT_EFLAGS], CARRY
        mov eax, 13h
        test dword ptr [esi + I_HOW], HOW_DOS
        jz short issue
        mov eax, 21h
issue:
        service VMM, ExecIntMustComplete
        mov eax, [ebp + CLIENT_EAX]
        mov [esi + I_EAX], eax
        mov eax, [ebp + CLIENT_EBX]
        mov [esi + I_EBX], eax
        mov eax, [ebp + CLIENT_ECX]
        mov [esi + I_ECX], eax
        mov eax, [ebp + CLIENT_EDX]
        mov [esi + I_EDX], eax
        mov eax, [ebp + CLIENT_EFLAGS]
        mov [esi + I_FLAGS], eax
        service VMM, End_Nest_Exec

        call linear
        push esi
        mov ecx, [esi + I_BYTES]
        mov edi, [esi + I_DATA]
        mov esi, eax
        cld
        rep movsb
        pop esi
        mov dword ptr [esp + 8 + CLIENT_SIZE], 1
free:
        pop edi
        pop ecx
        push esi
        clc
        service V86MMGR, Free_Buffer
        pop esi
restore:
        mov esi, esp
        service VMM, Restore_Client_State
        add esp, CLIENT_SIZE
        service VMM, End_V86_Serialization
        pop eax
        pop edi
        pop esi
        pop ebx
        pop ebp
        ret

; EAX: the linear address of the translation buffer, whose segment:offset
; is on the stack above the return address. Changes EDX.
linear:
        movzx edx, word ptr [esp + 6]
        shl edx, 4
        movzx eax, word ptr [esp + 4]
        add eax, edx
        add eax, [ebx + CB_HIGH_LINEAR]
        ret
_int13_call endp

_LTEXT  ends

        end
