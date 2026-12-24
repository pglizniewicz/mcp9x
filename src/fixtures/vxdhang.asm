; vxdhang.asm - a driver with the name of MCP9X.VXD that stops Windows,
; for tools/loadguard_run.py. It is not part of the product.
;
; The build has three forms of the file. The first two stop Windows at the
; message SYS_DYNAMIC_DEVICE_INIT (1Bh), which Windows sends inside the
; CreateFileA call of the program that loads the driver:
;
;   build/fixtures/hang/MCP9X.VXD   loops with the interrupts disabled
;   build/fixtures/fault/MCP9X.VXD  (FAULT defined) reads an address that
;                                   is not valid
;   build/fixtures/exit/MCP9X.VXD   (EXITHANG defined) can be opened and closed,
;                                   returns error 50 for every other control
;                                   code, and loops with the interrupts disabled at
;                                   SYS_DYNAMIC_DEVICE_EXIT (1Ch), which
;                                   Windows sends at the unload
;
; src/vxd/control.asm describes the fields of the descriptor block.

        .386p
        .model flat

        public MCP9X_DDB

_LTEXT  segment dword public use32 'LCODE'

MCP9X_DDB label dword
        dd 0
        dw 0400h, 0
        db 1, 0
        dw 0
        db 'MCP9X   '
        dd 80000000h
        dd offset hang_control
        dd 0, 0, 0, 0, 0, 0, 0, 0
        dd 50726576h, 50h, 52737631h, 52737632h, 52737633h

hang_control proc near
ifdef EXITHANG
        cmp eax, 23h                ; W32_DEVICEIOCONTROL
        jne short not_call
        mov eax, [esi + 0Ch]        ; the control code is 0 at the open
        inc eax                     ; and FFFFFFFFh at the close
        cmp eax, 2
        mov eax, 50
        jae short done
        xor eax, eax
        jmp short done
not_call:
        cmp eax, 1Ch
else
        cmp eax, 1Bh
endif
        jne short done
ifdef FAULT
        mov eax, 0FFFFFFF0h         ; never valid (Windows 95 DDK, "Arenas")
        mov eax, [eax]
else
        cli
stop:   jmp short stop
endif
done:   clc
        ret
hang_control endp

_LTEXT  ends

        end
