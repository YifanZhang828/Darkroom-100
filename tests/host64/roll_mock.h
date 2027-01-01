/* SPDX-License-Identifier: GPL-2.0-only */
/* No actual I/O. The buffers here model only the documented settings and two
 * 80-byte records. Unused menu ids are intentionally symbolic. */
#include "r5_films.h"
static uint8_t INPUT[2048], owner[2048];
static struct { uint8_t values[128], date[3], pro_film_sim_mode; } g_pro_menu_state;
#ifndef HOST_SHOTS
uint32_t gfx_r64_film_now(void) {
    const unsigned fs=g_pro_menu_state.pro_film_sim_mode;
    return r64_roll_film() ? r64_roll_film() : r5_is_film(fs) ? fs-R5_FIRST+1u : 0u;
}
#endif
enum { PRO_MENU_PRO_JPEG_HDR=64, PRO_MENU_CUSTOM_3D_LUT, PRO_MENU_CUSTOM_RECIPES,
       PRO_MENU_SMOOTH_SKIN_PRO, PRO_MENU_HDR_HEIF, PRO_MENU_COLOUR_PIPELINE,
       PRO_MENU_SURROUND_VIEW, PRO_MENU_ASYNC_CLARITY, PRO_MENU_FAST_COMPACT_RAW,
       PRO_MENU_DR800_EXTENDED, PRO_MENU_AREA_OPTIMAL_DR, PRO_UHDR_MENU_VAL_ULTRA_HDR=3 };
static uint32_t TICKS, UI_MODE=3, MENU_OPEN, mock_busy, mock_handle, mock_panel_refresh, mock_interval,
                mock_movie, mock_series, mock_multi, mock_quiet=1, mock_current_shot,
                mock_awake=1, mock_wide, mock_wide_used, mock_zoom, mock_hdr,
                mock_held, mock_card=4, mock_lack, mock_uncut, mock_post, mock_wakes;
static uint32_t mock_state, mock_kind, mock_side;
static int32_t mock_result;
static uint8_t mock_has[2], mock_slot[2][R64_RECORD], mock_out[R64_RECORD];
static int32_t g_pro_card_stuck;
static uint32_t awake(void) { return mock_awake; }
static uint32_t held(uint32_t key) { (void)key; return mock_held; }
static uint32_t shooting(void) { return UI_MODE==3; }
static uint32_t movie(void) { return mock_movie; }
static uint32_t pro_ser_mode(void) { return mock_series; }
static uint32_t pro_mf_mode(void) { return mock_multi; }
static uint32_t slot(void) { return mock_card; }
static uint32_t gfx_pro_native_menus_get_jpeg_hdr(void) {
    uint32_t live=0;
    return gfx_r64_menu_value(PRO_MENU_PRO_JPEG_HDR,&live) ? live : mock_hdr;
}
static void gfx_pro_msg_refresh(void) {}
#ifndef HOST_SHOTS
R64Shot *gfx_r64_shot(const uint8_t *job) { (void)job; return NULL; }
#endif
uint32_t gfx_r64_quiet(void) { return mock_quiet; }
uint32_t gfx_r64_unmarked(const uint8_t *p) { (void)p; return mock_lack; }
uint32_t gfx_r64_uncut(const uint8_t *p) { (void)p; return mock_uncut; }
uint32_t gfx_r64_say(uint32_t why) { S.say=why; return 1u; }
#ifndef ACTIVE_DIAL
uint32_t gfx_r31_output(void) { return g_pro_menu_state.values[R31_ROW_OUTPUT]; }
uint32_t gfx_r64_zoom100(void) { return S.on?0:mock_zoom; }
uint32_t gfx_r64_wide(void) { return !S.on && mock_wide; }
#endif
#ifdef ACTIVE_DIAL
#define s_use mock_wide_used
uint32_t gfx_r64_wide_used(void) { return mock_wide_used; }
#endif
void gfx_r64_wide_use(uint32_t v) { mock_wide_used=v; }
void gfx_r64_wake(void) { mock_wakes++; }
static void post(uint32_t key, uint32_t info) { (void)key; (void)info; mock_post++; }
static void later(uint32_t ms) { (void)ms; }
static void stored(void) {
    INPUT[IN_RAW]=owner[IN_RAW];
    INPUT[IN_QUALITY]=owner[IN_QUALITY];
    INPUT[IN_REVIEW]=owner[IN_REVIEW];
    INPUT[IN_REVIEW+1]=owner[IN_REVIEW+1];
}
#ifdef HOST_TELE
static uint32_t mock_face, mock_spot, mock_meter_pred, mock_tele;
#ifndef ACTIVE_DIAL
uint32_t gfx_r323_tele(void) { return mock_tele && !r64_roll(); }
#endif
#endif
static void stock_settings(uint32_t why) {
    (void)why;
#ifdef HOST_TELE
    INPUT[IN_METER]=mock_face ? 0 : owner[IN_METER];
#endif
}
uint32_t gfx_r64_card_state(int32_t *rc) {
    uint32_t state=mock_state;
    *rc=mock_result;
    if(state==R64_CARD_DONE) mock_state=R64_CARD_IDLE;
    return state;
}
void gfx_r64_card_read(void) { mock_kind=IO_READ; mock_state=R64_CARD_BUSY; }
void gfx_r64_card_write(uint32_t which, const uint8_t *record) {
    assert(which<2);
    mock_side=which; mock_kind=IO_WRITE;
    memcpy(mock_out,record,R64_RECORD); mock_state=R64_CARD_BUSY;
}
const uint8_t *gfx_r64_card_record(uint32_t which) {
    assert(which<2); return mock_has[which]?mock_slot[which]:NULL;
}

static uint32_t gfx_pro_native_menus_get_val(uint32_t id) {
    uint32_t v=0;
    assert(id<128);
    if(gfx_r64_menu_value(id,&v)) return v;
    if(id>=R322_ORDER && id<=R322_DST) return g_pro_menu_state.date[id-R322_ORDER];
    return g_pro_menu_state.values[id];
}
