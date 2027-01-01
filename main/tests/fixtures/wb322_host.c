/* SPDX-License-Identifier: GPL-2.0-only
 * Offline byte-buffer driver. No firmware, camera transport or image processing.
 * The production header must be independently includable.
 */
#include <stdint.h>
#include "r322_balance.h"
#include "r5_films.h"
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

enum { CFG_BYTES = 0x144, MATRIX_BYTES = 20, GUARD = 16 };
enum { NULL_OUTPUT = 1, NULL_CONFIG = 2, SKEW = 4, EXACT = 8 };

static int profiles(void) {
    for (uint32_t id = 0; id < R5_COUNT; ++id) {
        for (unsigned filter = 0; filter <= 5; ++filter) {
            uint8_t out[MATRIX_BYTES] = {0};
            r5_ccm_filter(id, filter, out);
            if (fwrite(out, 1, sizeof out, stdout) != sizeof out) return 2;
        }
    }
    return 0;
}

static int check(const uint8_t *request) {
    const unsigned flags = request[4], begin = GUARD + !!(flags & SKEW);
    const uint32_t film = request[0] | (uint32_t)request[1] << 8 |
                          (uint32_t)request[2] << 16 | (uint32_t)request[3] << 24;
    const uint8_t *given = request + 5;
    const uint8_t *settings = given + MATRIX_BYTES;
    _Alignas(8) uint8_t a[2*GUARD+MATRIX_BYTES+1], b[2*GUARD+CFG_BYTES+1];
    _Alignas(8) uint8_t short_a[MATRIX_BYTES], short_b[CFG_BYTES];
    uint8_t *out = flags & EXACT ? short_a : a+begin;
    uint8_t *cfg = flags & EXACT ? short_b : b+begin;
    memset(a, 0xA3, sizeof a);
    memset(b, 0xD6, sizeof b);
    memcpy(out, given, MATRIX_BYTES);
    memcpy(cfg, settings, CFG_BYTES);
    const uint32_t rc = r322_compensate(film, flags & NULL_OUTPUT ? NULL : out,
                                        flags & NULL_CONFIG ? NULL : cfg);
    if (rc > 1) return 3;
    if (memcmp(cfg, settings, CFG_BYTES)) return 4;
    if (!(flags & EXACT)) {
        for (size_t i = 0; i < sizeof a; ++i)
            if ((i < begin || i >= begin+MATRIX_BYTES) && a[i] != 0xA3) return 5;
        for (size_t i = 0; i < sizeof b; ++i)
            if ((i < begin || i >= begin+CFG_BYTES) && b[i] != 0xD6) return 6;
    }
    if (out[0] != given[0] || out[1] != given[1]) return 7;
    if (!rc && memcmp(out, given, MATRIX_BYTES)) return 8;
    for (size_t i = 4; i < MATRIX_BYTES; i += 6)
        if (memcmp(out+i, given+i, 2)) return 9;
    if (putchar((int)rc) == EOF || fwrite(out, 1, MATRIX_BYTES, stdout) != MATRIX_BYTES) return 10;
    return 0;
}

int main(int argc, char **argv) {
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    if (argc == 2 && !strcmp(argv[1], "--profiles")) return profiles();
    if (argc != 1) return 64;
    uint8_t request[5+MATRIX_BYTES+CFG_BYTES];
    size_t bytes;
    unsigned long row = 0;
    while ((bytes = fread(request, 1, sizeof request, stdin))) {
        if (bytes != sizeof request) return 11;
        ++row;
        int failure = check(request);
        if (failure) {
            fprintf(stderr, "WB guard failed at row %lu, check %d\n", row, failure);
            return failure;
        }
    }
    return ferror(stdin) || fflush(stdout) ? 12 : 0;
}
