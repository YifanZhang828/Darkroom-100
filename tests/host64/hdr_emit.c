/* SPDX-License-Identifier: GPL-2.0-only */
/* Unit test for the project's portable JPEG emitters. The pixels are
 * synthetic, and no live source, device memory or card task is linked. */
#include <stdint.h>
#include "pro_hdr_heif_neon.c"
unsigned gfx_pro_native_menus_get_jpeg_hdr(void) { return 0; }
uint32_t test_segments(uint8_t *p, uint32_t cap, uint32_t primary, uint32_t gain, uint32_t insert, uint32_t ev, uint32_t *lens) {
    const uint32_t max=(ev*65536u+50u)/100u;
    const UltraHdrGainMapMeta m={.gain_max_q16=(i32)max,.gamma_q16=1<<16,.hdr_cap_max_q16=(i32)max,
                                .gm_w=1456,.gm_h=1092,.hdr_pixel_count=1};
    uint32_t n=emit_gm_xmp(p,0,cap,&m);
    n=emit_iso21496_app2(p,n,cap,&m,0);
    const uint32_t extra=gain+n;
    uint32_t o=emit_pri_xmp(p,n,cap,extra);
    o=emit_iso21496_app2(p,o,cap,&m,1);
    const uint32_t base=primary+(o-n)+90u;
    const uint32_t end=emit_mpf_app2(p,o,cap,base,extra,base-(insert+o-n+8));
    if(end>cap) return 0;
    lens[0]=n; lens[1]=end; return 1;
}
