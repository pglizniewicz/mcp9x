/*
 * ini.h - reader for MCP9X.INI. The profile API of Windows 9x thunks to
 * 16-bit code and waits for Win16Mutex, so the daemon reads the file
 * itself, once, and looks values up in the text it has in memory.
 *
 * Syntax: "[section]" lines, "key=value" lines, lines that start with
 * ';' or '#' are comments. Section and key names compare without case.
 * Spaces and tabs around the key and around the value are dropped; the
 * rest of the value is taken as it is (no quotes, no escapes).
 */
#ifndef MCP9X_INI_H
#define MCP9X_INI_H

#include "types.h"

/* Copies the value into out (always terminated) and returns its length;
   returns -1 when the key is absent or the value does not fit. */
int ini_get(const char *text, u32 len, const char *section, const char *key,
            char *out, u32 out_size);

/* Returns the value as an unsigned number (decimal, or 0x hexadecimal),
   or def when the key is absent or not a number. */
u32 ini_get_u32(const char *text, u32 len, const char *section, const char *key,
                u32 def);

/* Parses "a.b.c.d" into the four bytes of out, in that order. Returns 1
   on success. */
int parse_ipv4(const char *s, u8 out[4]);

#endif
