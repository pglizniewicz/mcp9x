/*
 * Names that the Automation test servers and their client share: the
 * ProgIDs, the CLSIDs of the two server classes, the LIBID of the type
 * library and the DIID of the dispinterface of the test object.
 *
 *   MCP9X.ModalSrv   local server (MODALSRV.EXE, modalsrv.c)
 *   MCP9X.TestSrv    in-process server (TESTSRV.DLL, testsrv.c)
 *
 * A source file that includes <initguid.h> before this header defines the
 * storage of the GUIDs; without <initguid.h> the header only declares
 * them. Each of the programs MODALSRV.EXE, TESTSRV.DLL and MODALCLI.EXE
 * has exactly one source file that includes <initguid.h>: modalsrv.c,
 * testsrv.c and modalcli.c. testobj.c, which MODALSRV.EXE and TESTSRV.DLL
 * both contain, only declares the GUIDs.
 */
#ifndef MODALSRV_H
#define MODALSRV_H

#define MODALSRV_PROGID_A   "MCP9X.ModalSrv"
#define MODALSRV_PROGID_W   L"MCP9X.ModalSrv"
#define TESTSRV_PROGID_A    "MCP9X.TestSrv"
#define TESTSRV_PROGID_W    L"MCP9X.TestSrv"

/* {C4F75939-E9AC-4573-AA3B-95867943646D} */
DEFINE_GUID(CLSID_ModalSrv, 0xC4F75939, 0xE9AC, 0x4573,
            0xAA, 0x3B, 0x95, 0x86, 0x79, 0x43, 0x64, 0x6D);

/* {C62DC525-ECFC-4EBB-86B5-8D6F8E9D09FD} */
DEFINE_GUID(CLSID_TestSrv, 0xC62DC525, 0xECFC, 0x4EBB,
            0x86, 0xB5, 0x8D, 0x6F, 0x8E, 0x9D, 0x09, 0xFD);

/* {9ECA9FDA-676A-45AF-821E-E590E4F0B988} */
DEFINE_GUID(LIBID_Mcp9xTest, 0x9ECA9FDA, 0x676A, 0x45AF,
            0x82, 0x1E, 0xE5, 0x90, 0xE4, 0xF0, 0xB9, 0x88);

/* {38F50E41-98F0-499A-87C2-06985BC673BF} */
DEFINE_GUID(DIID_ITestObj, 0x38F50E41, 0x98F0, 0x499A,
            0x87, 0xC2, 0x06, 0x98, 0x5B, 0xC6, 0x73, 0xBF);

#endif
