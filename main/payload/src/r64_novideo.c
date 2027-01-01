/* SPDX-License-Identifier: GPL-2.0-only
 * R6.4 is for photos only. The files for clips, sound, time code and log profiles are not part of it.
 * What the remaining code still asks them is answered here: there is no log profile of ours, and
 * the rates and sizes of clips are stock's own. */
#include <stdint.h>
#include "pro_cinema_log_luts.h"
#include "pro_real_log.h"
#include "pro_movie_limit.h"

uint32_t pro_log_get_vui(ProCinemaLogProfile profile, uint8_t *prim, uint8_t *xfer, uint8_t *mat) {
    (void)profile; (void)prim; (void)xfer; (void)mat;
    return 0u;
}
uint32_t pro_log_build_hw_3dlut_12b(ProCinemaLogProfile profile, uint16_t *lut, uint32_t clean) {
    (void)profile; (void)lut; (void)clean;
    return 0u;
}
uint32_t pro_log_parse_sd_profile(const uint8_t *buf, uint32_t len, ProSdLogProfile *out) {
    (void)buf; (void)len; (void)out;
    return 0u;
}
uint32_t pro_real_log_fits(const ProSdLogProfile *file) { (void)file; return 0u; }
uintptr_t pro_real_log_now(const uint8_t *cfg) { (void)cfg; return 0u; }
void pro_real_log_ccm(uintptr_t use, uint8_t *ccm, const uint8_t *tone) { (void)use; (void)ccm; (void)tone; }
void pro_real_log_tone(uintptr_t use, const uint8_t *ccm, uint8_t *tone) { (void)use; (void)ccm; (void)tone; }
uint32_t pro_movie_size_fits(uint32_t size, uint32_t bps) { (void)size; (void)bps; return 1u; }
uint32_t pro_movie_rate_fits(uint32_t bps) { (void)bps; return 1u; }
