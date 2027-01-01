/* SPDX-License-Identifier: GPL-2.0-only
 * AArch32 RTABI unaligned word access for freestanding clang 23, little endian.
 * Byte-wide volatile I/O here prevents folding a sequence into another unaligned access. */
#include <stdint.h>
int __aeabi_uread4(const void *address) {
    const volatile unsigned char *s=address;
    return (int)((uint32_t)s[0]|(uint32_t)s[1]<<8|(uint32_t)s[2]<<16|(uint32_t)s[3]<<24);
}
int __aeabi_uwrite4(int value, void *address) {
    volatile unsigned char *s=address;
    uint32_t v=(uint32_t)value;
    s[0]=(unsigned char)v;s[1]=(unsigned char)(v>>8);s[2]=(unsigned char)(v>>16);s[3]=(unsigned char)(v>>24);
    return value;
}
