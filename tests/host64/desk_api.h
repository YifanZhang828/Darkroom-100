/* SPDX-License-Identifier: GPL-2.0-only */
/* Browser and native tests share this fake camera. All state lives in RAM.
 * Commands operate on the isolated photo logic in desk.py. */
static uint8_t mock_file[0x940];
static char stamp[DATE_CHARS+1];
static uint8_t date_input[32];
enum { STAMP_MAX = 1280u };
static uint8_t mask_pixels[STAMP_MAX*96u];
static uint16_t k_start[DATE_CHARS];
static uint32_t stamp_width;
static uint32_t transfers, ordinary, redraws, rejected;
static void desk_accept(void) {
    const uint32_t yes[2]={EV_TAKEN,42},done[2]={EV_DONE,42};
    host_select();
    accept_displays();
    gfx_r64_settings(1u);
    s_meter_seen=(uint8_t)meter_target();
    S.open=S.want; S.handle=42; S.want=S.taken=0u;
    mock_busy=0x1000u;
    answered(yes); answered(done); mock_busy=0;
    redraws++;
}
static void desk_flush(void) {
    card(TICKS);
    for(int i=0;i<4 && mock_state==R64_CARD_BUSY;i++) {
        assert(mock_kind==IO_WRITE);
        memcpy(mock_slot[mock_side],mock_out,R64_RECORD); mock_has[mock_side]=1;
        mock_result=0; mock_state=R64_CARD_DONE; card(TICKS);
    }
    assert(!S.dirty && S.io==IO_NONE);
}
API(reset) void desk_reset(void) {
    memset(&S,0,sizeof S); memset(&g_pro_menu_state,0,sizeof g_pro_menu_state);
    memset(INPUT,0,sizeof INPUT); memset(owner,0,sizeof owner); memset(mock_has,0,sizeof mock_has);
    memset(mock_slot,0,sizeof mock_slot); memset((void *)s_lack,0,sizeof s_lack);
    TICKS=0; UI_MODE=3; MENU_OPEN=0; mock_busy=mock_series=mock_movie=mock_interval=mock_multi=0;
    mock_eye=mock_eye_events=mock_exposing=dial_locked=dial_slot=dial_reversed=0;
    mock_hdr=mock_result=mock_state=mock_kind=mock_lack=mock_uncut=mock_current_shot=0;
    transfers=ordinary=redraws=rejected=s_step=s_gear=s_wide=s_next=0;
    s_output=s_applied=s_prime=0;
    s_meter=s_meter_seen=mock_face=mock_meter_pred=0; mock_spot=1;
    memset(desk_lens,0,sizeof desk_lens);
    dial_slots[0]=1; dial_slots[1]=2; dial_slots[2]=0;
    owner[IN_MODE]=0x21; owner[IN_RAW]=3; owner[IN_QUALITY]=1; owner[IN_CLARITY]=3;
    owner[IN_REVIEW]=0x82; owner[IN_PANEL]=1;
    memcpy(INPUT,owner,sizeof INPUT);
    S.known=1; blank(&S.r); s_saved=s_covers=0;
    mock_card=4; mock_quiet=mock_awake=1; s_dark=LIT; s_lit_by=0;
    g_pro_menu_state.values[R64_ROW_DIAL]=1;
    publish(); desk_accept();
}
API(tick) void desk_tick(uint32_t when) {
    TICKS=when;
    if(S.armed && !confirming()) S.armed=0;
}
static uint32_t desk_command(uint32_t a) {
    if(!gfx_r64_action_available(a) || s_dark) return 0;
    MENU_OPEN=1; gfx_r64_action_selected(a); g_pro_menu_state.values[R64_ROW_ROLL]=(uint8_t)a;
    assert(!load());
    MENU_OPEN=0;
    uint32_t done=load(); gfx_r64_crop_event(0); desk_accept(); desk_flush();
    return done;
}
/* A single physical-film selection constrains its ordinary treatment only.
 * Retain the owner's pending roll settings behind the menu overrides. */
static uint32_t desk_fixed(void) {
    uint32_t v=0;
    return !S.on && gfx_r64_menu_value(R31_ROW_PROCESS,&v);
}
API(normal) uint32_t desk_normal(uint32_t film) {
    if(S.on || s_dark || film>R5_COUNT) return 0;
    g_pro_menu_state.pro_film_sim_mode=(uint8_t)(film ? R5_FIRST+film-1u : 0u);
    desk_accept();
    return 1u;
}
API(detail) uint32_t desk_detail(uint32_t filter,uint32_t model) {
    if(S.on || s_dark || desk_fixed() || filter>=R31_FILTERS || model>1u)return 0;
    g_pro_menu_state.values[R31_ROW_FILTER]=(uint8_t)filter;
    g_pro_menu_state.values[R31_ROW_GRAIN]=(uint8_t)model;
    return 1;
}
API(style) uint32_t desk_style(uint32_t pattern, uint32_t info, uint32_t dst) {
    if(S.on || s_dark || pattern>=30u || info>=10u || dst>=3u) return 0;
    g_pro_menu_state.date[0]=(uint8_t)pattern;
    g_pro_menu_state.date[1]=(uint8_t)info;
    g_pro_menu_state.date[2]=(uint8_t)dst;
    return 1;
}
API(begin) uint32_t desk_begin(uint32_t film,uint32_t format,uint32_t zone,uint32_t mode) {
    if(S.on || s_dark || !gfx_r64_format_ok(film,format) || zone>=R64_DATE_CHOICES || mode-1u>3u) return 0;
    owner[IN_MODE]=INPUT[IN_MODE]=(uint8_t)(0x20+mode);
    g_pro_menu_state.values[R64_ROW_FILM]=(uint8_t)film;
    g_pro_menu_state.values[R64_ROW_FORMAT]=(uint8_t)format;
    g_pro_menu_state.values[R64_ROW_DATE]=(uint8_t)zone;
    return desk_command(R64_LOAD) && S.on;
}
API(leave) uint32_t desk_leave(uint32_t action) {
    if(!S.on || action==R64_LOAD) return 0;
    return desk_command(action);
}
API(play) uint32_t desk_play(void) {
    if(s_dark) return 0;
    uint32_t ev[3]={EV_PLAY,0,0}; keys(ev,0,LAST);
    uint32_t ok=(ev[0]==EV_PLAY);
    ev[0]=EV_PLAY; keys(ev,RELEASE,LAST);
    return ok;
}
API(half) uint32_t desk_half(void) {
    uint32_t ev[3]={EV_S1,0,0};
    uint32_t lit=screens(ev,0); if(lit) desk_accept();
    return lit;
}
API(sleep) uint32_t desk_sleep(void) {
    uint32_t accepted=gfx_r64_screens_key(1u); desk_accept();
    return accepted && gfx_r64_dark();
}
API(shutter) uint32_t desk_shutter(uint32_t ok) {
    if(s_dark) { (void)desk_half(); return 0; }
    uint32_t ev[3]={EV_S2,0,0}; keys(ev,0,LAST);
    if(!ev[0]) { ++rejected; return 0; }
    uint32_t was=S.on;
    mock_quiet=0; mock_current_shot++;
    gfx_r64_photo_saved(mock_file,1,ok);
    count(); mock_quiet=1;
    if(was && !S.on) { gfx_r64_crop_event(0); desk_accept(); }
    if(ok) { if(was) ++transfers; else ++ordinary; }
    desk_flush();
    return ok ? (was?2u:1u):0u;
}
API(dial) uint32_t desk_dial(int32_t dir) {
    /* Lock the crop, not the owner's ordinary aperture and ISO slots. */
    if(s_dark) return 0;
    if(dir==0) {
        if(!r64_dial_press(4)) dial_slot=(dial_slot+1u)%2u;
    } else if(!r64_dial_turn(dir>0?0x44u:0x43u,1u)) return 0;
    gfx_r64_crop_event(0); desk_accept();
    return gfx_r64_gear()?3u:dial_slot+1u;
}
API(config) uint32_t desk_config(uint32_t size,uint32_t wide) {
    if(S.on || s_dark || size>2 || wide>1 || gfx_r31_applied()) return 0;
    owner[IN_SIZE]=INPUT[IN_SIZE]=(uint8_t)size;
    owner[IN_ASPECT]=INPUT[IN_ASPECT]=(uint8_t)(wide?2u:0u);
    g_pro_menu_state.values[R64_ROW_WIDE]=(uint8_t)wide;
    gfx_r64_crop_event(0); desk_accept(); return 1;
}
API(plan) uint32_t desk_plan(uint32_t dial, uint32_t output, uint32_t focal, uint32_t process) {
    if(S.on || s_dark || output>=R31_OUTPUTS || process>=R31_PROCESSES ||
       dial>=6 || (focal && (focal<10 || focal>1000))) return 0;
    memset(desk_lens,0,sizeof desk_lens);
    if(focal) {
        desk_lens[0]='G';desk_lens[1]='F';
        uint32_t n=2;
        for(unsigned place=1000;place;place/=10)
            if(focal>=place) desk_lens[n++]=(uint8_t)('0'+focal/place%10);
        desk_lens[n++]='m';desk_lens[n]='m';
    }
    g_pro_menu_state.values[R64_ROW_DIAL]=(uint8_t)dial;
    g_pro_menu_state.values[R31_ROW_OUTPUT]=(uint8_t)output;
    if(!desk_fixed()) g_pro_menu_state.values[R31_ROW_PROCESS]=(uint8_t)process;
    gfx_r64_crop_event(0);desk_accept();return 1u;
}
/* Same working override as the photo code. The controls below model
 * the owner's choice and native face detection, not brightness. */
API(meter) uint32_t desk_meter(uint32_t row) {
    static const uint8_t work[4]={0,3,1,2};
    if(row>=4u || s_dark || mock_face || gfx_r64_row_locked(METER_GROUP,row)) return 0;
    owner[IN_METER]=work[row];
    desk_accept();
    return 1;
}
API(face) uint32_t desk_face(uint32_t on) {
    if(s_dark || on>1u) return 0;
    mock_face=on;
    desk_accept();
    return 1;
}
API(ei) uint32_t desk_ei(uint32_t id,uint32_t p){return gfx_r31_ei(id,p);}
API(ev) uint32_t desk_ev(uint32_t id,uint32_t p){return gfx_r31_ev(id,p);}
API(value) uint32_t desk_value(uint32_t id) {
    uint32_t mp=0;
    switch(id) {
    case 0:return S.on;
    case 1:return S.r.used;
    case 2:return S.r.frames;
    case 3:return S.r.film;
    case 4:return S.r.format;
    case 5:return S.r.ev100;
    case 6:return S.r.date_zone&63u;
    case 7:return confirming();
    case 8:return gfx_r64_dark();
    case 9:return INPUT[IN_RAW];
    case 10:return S.r.serial;
    case 11:return gfx_r64_zoom100()?gfx_r64_zoom100():100;
    case 12:return gfx_r64_gear()?3u:dial_slot+1u;
    case 13:return gfx_r64_frame();
    case 14:return gfx_r64_wide();
    case 15:return INPUT[IN_SIZE];
    case 16:return INPUT[IN_GRAIN];
    case 17:return INPUT[IN_GRAIN_SIZE];
    case 18:return transfers;
    case 19:return ordinary;
    case 20:return INPUT[IN_REVIEW];
    case 21:return S.r.schema;
    case 22:return S.armed?CONFIRM_TICKS-(TICKS-S.asked):0;
    case 23:return INPUT[IN_CLARITY];
    case 24:return gfx_r31_applied();
    case 25:return gfx_r31_primary(&mp);
    case 26:(void)gfx_r31_primary(&mp);return mp;
    case 30:return gfx_pro_native_menus_get_val(R31_ROW_FILTER);
    case 31:return gfx_pro_native_menus_get_val(R31_ROW_GRAIN);
    case 27:return gfx_pro_native_menus_get_val(R31_ROW_PROCESS);
    case 28:return gfx_r64_wide_used();
    case 29:return gfx_r31_focal();
    case 32:return S.on?gfx_r322_style():0u;
    case 33:return desk_fixed();
    case 34:return gfx_pro_native_menus_get_val(PRO_MENU_PRO_JPEG_HDR);
    case 35:return s_meter;
    case 36:return INPUT[IN_METER];
    case 37:return owner[IN_METER];
    case 38:return mock_face;
    case 39:return gfx_r64_row_locked(METER_GROUP,0u);
    default:return 0;
    }
}
API(date_in) uint8_t *desk_input(void) { return date_input; }
API(label) const char *desk_stamp(uint32_t selection) {
    const Photo p={.w=3072,.h=3072};  /* 64-pixel preview at the same 1/48 height */
    int32_t left, top, extent;
    memset(stamp,0,sizeof stamp);
    stamp_width=0;
    if(!clock_text(date_input,date_input+20,selection,stamp)) return stamp;
    if(date_place(&p,stamp,&left,&top,&extent,k_start)==64u) stamp_width=(uint32_t)extent+32u;
    return stamp;
}
API(mask_w) uint32_t mask_width(void) { return stamp_width; }
API(mask) const uint8_t *desk_mask(uint32_t mono) {
    const unsigned w=mask_width();
    assert(w<=STAMP_MAX);
    for(unsigned y=0;y<96u;y++) {
        const int gy=((int)y-16)*5/2;
        unsigned k=0;
        for(unsigned x=0;x<w;x++) {
            const int gx=((int)x-16)*5/2;
            while(k+1u<DATE_CHARS && gx>k_start[k]+132) ++k;
            int d=distance(stamp[k],gx-k_start[k],gy);
            if (k+1u<DATE_CHARS && gx>=k_start[k+1u]-36) d=closer(d,distance(stamp[k+1u],gx-k_start[k+1u],gy));
            mask_pixels[y*w+x]=(uint8_t)(d>=1600 ? 0 : shine(d,4,mono));
        }
    }
    return mask_pixels;
}
#ifdef DESK_CHECK
#include "desk_cases.h"
#endif
