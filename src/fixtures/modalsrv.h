/*
 * Names that MODALSRV (modalsrv.c) and its client MODALCLI (modalcli.c)
 * share: the ProgID and the CLSID of the server's class.
 *
 * A source file that includes <initguid.h> before this header defines
 * the storage of CLSID_ModalSrv; without <initguid.h> the header only
 * declares it. Each of the two programs has one source file, and that
 * file includes <initguid.h>.
 */
#ifndef MODALSRV_H
#define MODALSRV_H

#define MODALSRV_PROGID_A   "MCP9X.ModalSrv"
#define MODALSRV_PROGID_W   L"MCP9X.ModalSrv"

/* {C4F75939-E9AC-4573-AA3B-95867943646D} */
DEFINE_GUID(CLSID_ModalSrv, 0xC4F75939, 0xE9AC, 0x4573,
            0xAA, 0x3B, 0x95, 0x86, 0x79, 0x43, 0x64, 0x6D);

#endif
