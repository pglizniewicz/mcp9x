/*
 * ini.c - reader for MCP9X.INI. Plain C89, no library calls.
 */
#include "ini.h"

static int lower(int ch)
{
    return (ch >= 'A' && ch <= 'Z') ? ch - 'A' + 'a' : ch;
}

static int blank(int ch)
{
    return ch == ' ' || ch == '\t';
}

/* Compares the text [p, end) with the terminated name, without case. */
static int same_name(const char *p, const char *end, const char *name)
{
    while (p < end && *name) {
        if (lower((unsigned char)*p) != lower((unsigned char)*name)) {
            return 0;
        }
        p++;
        name++;
    }
    return p == end && *name == '\0';
}

int ini_get(const char *text, u32 len, const char *section, const char *key,
            char *out, u32 out_size)
{
    const char *p = text;
    const char *end = text + len;
    int in_section = 0;

    if (out_size == 0) {
        return -1;
    }
    out[0] = '\0';
    while (p < end) {
        const char *line = p;
        const char *eol;
        const char *q;

        while (p < end && *p != '\n' && *p != '\r') {
            p++;
        }
        eol = p;
        while (p < end && (*p == '\n' || *p == '\r')) {
            p++;
        }
        while (line < eol && blank((unsigned char)*line)) {
            line++;
        }
        while (eol > line && blank((unsigned char)eol[-1])) {
            eol--;
        }
        if (line == eol || *line == ';' || *line == '#') {
            continue;
        }
        if (*line == '[') {
            q = line + 1;
            while (q < eol && *q != ']') {
                q++;
            }
            in_section = (q < eol) && same_name(line + 1, q, section);
            continue;
        }
        if (!in_section) {
            continue;
        }
        q = line;
        while (q < eol && *q != '=') {
            q++;
        }
        if (q == eol) {
            continue;
        }
        {
            const char *key_end = q;
            const char *value = q + 1;
            u32 n;

            while (key_end > line && blank((unsigned char)key_end[-1])) {
                key_end--;
            }
            if (!same_name(line, key_end, key)) {
                continue;
            }
            while (value < eol && blank((unsigned char)*value)) {
                value++;
            }
            n = (u32)(eol - value);
            if (n >= out_size) {
                return -1;
            }
            {
                u32 i;

                for (i = 0; i < n; i++) {
                    out[i] = value[i];
                }
            }
            out[n] = '\0';
            return (int)n;
        }
    }
    return -1;
}

u32 ini_get_u32(const char *text, u32 len, const char *section, const char *key,
                u32 def)
{
    char buf[24];
    const char *p = buf;
    u32 v = 0;
    int digits = 0;

    if (ini_get(text, len, section, key, buf, sizeof(buf)) <= 0) {
        return def;
    }
    if (p[0] == '0' && (p[1] == 'x' || p[1] == 'X')) {
        p += 2;
        for (; *p; p++) {
            int ch = lower((unsigned char)*p);
            u32 d;

            if (ch >= '0' && ch <= '9') {
                d = (u32)(ch - '0');
            } else if (ch >= 'a' && ch <= 'f') {
                d = (u32)(ch - 'a' + 10);
            } else {
                return def;
            }
            if (v > 0x0FFFFFFFUL) {
                return def;
            }
            v = (v << 4) | d;
            digits++;
        }
    } else {
        for (; *p; p++) {
            u32 d;

            if (*p < '0' || *p > '9') {
                return def;
            }
            d = (u32)(*p - '0');
            if (v > (0xFFFFFFFFUL - d) / 10) {
                return def;
            }
            v = v * 10 + d;
            digits++;
        }
    }
    return digits ? v : def;
}

int parse_ipv4(const char *s, u8 out[4])
{
    int part;

    for (part = 0; part < 4; part++) {
        u32 v = 0;
        int digits = 0;

        while (*s >= '0' && *s <= '9') {
            v = v * 10 + (u32)(*s - '0');
            if (v > 255) {
                return 0;
            }
            digits++;
            s++;
        }
        if (!digits) {
            return 0;
        }
        out[part] = (u8)v;
        if (part < 3) {
            if (*s != '.') {
                return 0;
            }
            s++;
        }
    }
    return *s == '\0';
}
