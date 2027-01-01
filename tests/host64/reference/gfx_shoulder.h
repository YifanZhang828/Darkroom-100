/* SPDX-License-Identifier: GPL-2.0-only
 * Compress a 3 EV reference gain, preserving neutral and peak codes.
 * For input t in [0,1], output target e in [1,3] stops,
 * G(t) = 3*e*t/(e+(3-e)*t) stops, slope at black = 3, G(1) = e.
 * The stored 8-bit code represents G/e. In particular a weak fill can't
 * rise above 0.40 EV. Quantization here excludes JPEG reconstruction error.
 * Preconditions: valid 256-byte writable buffer, 100 <= ev100 <= 300.
 */
#ifndef GFX_SHOULDER_H
#define GFX_SHOULDER_H
#include <stdint.h>
static inline void gfx_shoulder(uint8_t *lut,unsigned ev100) {
    for(unsigned i=0;i<=255;i++) {
        unsigned den=255u*ev100+(300u-ev100)*i;
        unsigned q=(300u*i*255u+den/2u)/den;
        if(i<=34u&&q*ev100>34u*300u) q=34u*300u/ev100;
        lut[i]=(uint8_t)q;
    }
}
static inline void gfx_remap(uint8_t *dst,unsigned n,const uint8_t *lut) {
    for(unsigned k=0;k<n;k++) dst[k]=lut[dst[k]];
}
#endif
