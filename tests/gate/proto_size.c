/*
 * proto_size.c - compiled by "make check-proto" with each compiler that
 * builds a part of mcp9x. The generated header fails the compilation when
 * Mcp9xHeader is not 24 bytes.
 */
#include "mcp9x_proto.h"

unsigned proto_header_size(void)
{
    return (unsigned)sizeof(Mcp9xHeader);
}
