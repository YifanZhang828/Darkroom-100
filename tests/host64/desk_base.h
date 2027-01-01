/* SPDX-License-Identifier: GPL-2.0-only */
#include <stddef.h>
#ifdef __wasm__
#define API(name) __attribute__((export_name(#name)))
#define assert(e) ((e) ? (void)0 : __builtin_trap())
void *memcpy(void *d, const void *s, size_t n) {
    uint8_t *out=d; const uint8_t *in=s; while(n--) *out++=*in++; return d;
}
void *memset(void *d, int v, size_t n) {
    uint8_t *out=d; while(n--) *out++=(uint8_t)v; return d;
}
#else
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define API(name)
#endif
