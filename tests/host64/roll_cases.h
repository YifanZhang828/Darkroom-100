/* SPDX-License-Identifier: GPL-2.0-only */
static void fresh(void) {
    memset(&S,0,sizeof S); memset(&g_pro_menu_state,0,sizeof g_pro_menu_state);
    memset(owner,0,sizeof owner); memset(INPUT,0,sizeof INPUT);
    owner[IN_MODE]=0x21; owner[IN_RAW]=3; owner[IN_QUALITY]=1; owner[IN_CLARITY]=3;
    owner[IN_REVIEW]=0x82; memcpy(INPUT,owner,sizeof INPUT);
    S.known=1; blank(&S.r); s_saved=0; s_covers=0;
    mock_current_shot=0; mock_card=4; mock_quiet=mock_awake=1;
    mock_busy=mock_interval=mock_movie=mock_series=mock_multi=mock_held=0;
    mock_hdr=mock_zoom=mock_wide=mock_wide_used=mock_wakes=0;
#ifdef HOST_TELE
    mock_face=mock_meter_pred=mock_tele=s_meter=s_meter_seen=0;
    mock_spot=1;
#endif
    mock_state=mock_kind=mock_result=0;
    UI_MODE=3; MENU_OPEN=0; s_dark=LIT; publish();
}
static void mount_roll(unsigned s,unsigned f,unsigned date,unsigned mode) {
    owner[IN_MODE]=INPUT[IN_MODE]=(uint8_t)(0x20+mode);
    g_pro_menu_state.values[R64_ROW_FILM]=(uint8_t)s;
    g_pro_menu_state.values[R64_ROW_FORMAT]=(uint8_t)f;
#ifndef ORIGINAL_GATE
    MENU_OPEN=1; gfx_r64_action_selected(R64_LOAD); MENU_OPEN=0;
#endif
    g_pro_menu_state.values[R64_ROW_ROLL]=1;
    g_pro_menu_state.values[R64_ROW_DATE]=(uint8_t)date;
    assert(load() && S.on && S.r.frames==k_format[f].frames);
}
static unsigned blocked(void) {
    uint32_t ev[3]={EV_S2,0,0};
    uint32_t ret=check(ev,1u);
    assert((ev[0]==0)==!!ret);
    return ret;
}
static void reproduce(void) {
    fresh(); mount_roll(5,6,0,1);
    assert(S.want & PHOTO);
    unsigned accepted=0;
    for(unsigned p=0;p<=255;++p) {
        S.polls=(uint8_t)p;
        if(!blocked()) {
            assert(INPUT[IN_RAW]==3 && S.on && (S.want & PHOTO));
            ++accepted;
        }
    }
    printf("Unconfirmed roll, owner RAW enabled, poll counts 0..255: %u allowed, %u blocked, no exposure simulated.\n",
           accepted,256-accepted); fflush(stdout);
#ifdef ORIGINAL_GATE
    assert(accepted==256-GIVE_UP);
#else
    assert(!accepted);
#endif
}

#ifndef ORIGINAL_GATE
static uint32_t tests, settled, records, exposures, restrictions, fault_checks;
static FILE *stream;
static void remember(void) {
    assert(valid(&S.r));
    if(stream) assert(fwrite(&S.r,sizeof S.r,1,stream)==1);
    records++;
}
static void copy_to_capture(void) {
    gfx_r64_settings(1);
    S.open=S.want; S.handle=42; S.want=S.taken=0;
    mock_busy=0x1000u;
}
static void answer(uint32_t kind) {
    const uint32_t ev[3]={kind,42,0};
    answered(ev);
    if(kind==EV_DONE || kind==EV_REFUSED) mock_busy=0;
}
static void ack(void) {
    copy_to_capture();
    answer(EV_TAKEN); assert(S.taken);
    answer(EV_DONE); assert(!S.open && !S.want && !S.polls);
}
static void no_playback(unsigned step) {
    uint32_t e[3]={EV_PLAY,0,0};
    keys(e,0,step); assert(e[0]==0);
    e[0]=EV_PLAY; keys(e,REPEAT,step); assert(e[0]==0);
    e[0]=EV_PLAY; keys(e,RELEASE,step); assert(e[0]==0);
    restrictions+=3;
}
static void pending_test(void) {
    for(unsigned raw=0;raw<4;++raw)
    for(unsigned age=0;age<256;++age) {
        fresh(); owner[IN_RAW]=INPUT[IN_RAW]=(uint8_t)raw;
        S.want=PHOTO; S.polls=(uint8_t)age;
        assert(blocked()==(age<GIVE_UP)); /* ordinary timeout retained */
        S.want=0; assert(!blocked()); mount_roll(5,6,0,1);
        assert(S.polls==age && blocked());
        no_playback(LAST);
        copy_to_capture(); assert(blocked());
        /* A notice for an unrelated request cannot authorize capture. */
        const uint32_t wrong[3]={EV_TAKEN,77,0}; answered(wrong); assert(blocked());
        answer(EV_REFUSED); memcpy(INPUT,owner,sizeof owner);
        assert(blocked() && S.want==PHOTO && S.r.used==0);
        copy_to_capture();
        mock_busy=0; answer(EV_TAKEN);
        assert(S.want==PHOTO && !S.open && blocked());
        copy_to_capture(); answer(EV_TAKEN);
        /* Stock holds presses after acceptance until the settings are complete. */
        assert(!blocked() && !INPUT[IN_RAW] && INPUT[IN_QUALITY]==2);
        answer(EV_DONE); assert(!blocked());
        S.polls=(uint8_t)age; S.want=SCREENS;
        assert(!blocked()); S.want=0;
        S.back=1; S.on=0; publish();
        assert(blocked()); no_playback(FIRST); no_playback(LAST);
        S.back=0; S.on=1; publish();
        const uint32_t fields[]={IN_RAW,IN_QUALITY,IN_REVIEW,IN_REVIEW+1u,IN_LAST,
                                 IN_FILM,IN_FILM_VIEW,IN_GRAIN,IN_GRAIN_SIZE,IN_ASPECT,IN_SIZE,IN_COLOR,
                                 IN_HIGHLIGHT,IN_SHADOW,IN_CHROME,IN_BLUE,IN_DEPTH,IN_SKIN,IN_CLARITY};
        for(unsigned k=0;k<sizeof fields/sizeof *fields;++k) {
            INPUT[fields[k]]^=1u; S.polls=(uint8_t)age;
            uint32_t wakes=mock_wakes;
            assert(blocked() && (S.want&PHOTO) && mock_wakes==wakes+1);
            assert(blocked() && mock_wakes==wakes+1 && !S.r.used);
            ack(); assert(!blocked() && owner[IN_RAW]==raw && !INPUT[IN_RAW]);
            fault_checks++;
        }
        settled++;
    }
    printf("PASS ordinary timeout and roll recovery: %u combinations of poll age and owner RAW, %u working-copy changes.\n",
           settled,fault_checks);
}
static void io_complete(int32_t result) {
    assert(mock_state==R64_CARD_BUSY);
    if(!result && mock_kind==IO_WRITE) {
        memcpy(mock_slot[mock_side],mock_out,R64_RECORD);
        mock_has[mock_side]=1;
    }
    mock_result=result; mock_state=R64_CARD_DONE;
    card(TICKS);
}
static void flush_all(void) {
    card(TICKS);
    for(unsigned k=0;k<3 && mock_state==R64_CARD_BUSY;k++) io_complete(0);
    assert(!S.dirty && S.io==IO_NONE && mock_state==R64_CARD_IDLE);
}
static void matrix(void) {
    uint32_t choices=0;
    const uint8_t stock[]={6,6,3,6,3,6,7,6,7,7,7,7,6,6,6,6,3,3,2,3,3,6,6,6,6,6,6,6,6,6,7,7,2,6,7,7,7,6,7,7,7,7,6};
    _Static_assert(sizeof stock==R64_FILMS, "roll masks");
    const uint8_t capacity[]={24,36,16,12,10,9,8,6,4};
    const uint8_t shape[]={1,1,0,3,6,0,1,2,2};
    for(unsigned s=0;s<R64_FILMS;++s) for(unsigned f=0;f<R64_FORMATS;++f) {
        const unsigned sold=stock[s] & (f==0?1u:f==1?2u:4u);
        assert(!!gfx_r64_format_ok(s,f)==!!sold);
        assert(gfx_r64_format_ok(s,gfx_r64_format_shown(s,f)));
        assert(k_format[f].frames==capacity[f]);
        if(!sold) continue;
        choices++;
        for(unsigned mode=1;mode<=4;++mode) for(unsigned dt=0;dt<2;++dt) {
            fresh(); memset(mock_has,0,sizeof mock_has); ++tests;
            owner[IN_RAW]=INPUT[IN_RAW]=(uint8_t)(mode-1);
            owner[IN_QUALITY]=INPUT[IN_QUALITY]=(uint8_t)((s+f)%4);
            owner[IN_LAST]=INPUT[IN_LAST]=1;
            mount_roll(s,f,dt,mode); remember();
            assert(S.r.ev100>=100 && S.r.ev100<=300 && S.r.ev100==gfx_r64_film_ev100(S.r.film));
            assert(S.r.film==k_stock[s].film && S.r.frames==capacity[f] && S.r.date==dt);
            assert(blocked()); ack(); assert(!blocked());
            flush_all(); assert(mock_has[0]&&mock_has[1]);
            assert(!memcmp(mock_slot[0],mock_slot[1],R64_RECORD));
            uint8_t file[0x940]={0};
            for(uint32_t n=0;n<capacity[f];++n) {
                assert(S.r.used==n && S.on && !S.back && r64_roll_film()==k_stock[s].film);
                assert(r64_roll_format()==k_format[f].size && (r64_roll()&R64_DATE)==dt*R64_DATE);
                assert(gfx_r64_row_locked(9,0x066) && gfx_r64_row_locked(9,0x119));
                assert(gfx_r64_row_locked(9,0x024) && gfx_r64_row_locked(9,0x11a));
                assert(gfx_r64_row_locked(9,0x07e) && gfx_r64_row_locked(9,0x039));
                assert(INPUT[IN_RAW]==0 && INPUT[IN_QUALITY]==2 && INPUT[IN_SIZE]==0);
                assert(INPUT[IN_FILM]==0 && INPUT[IN_FILM_VIEW]==0 && INPUT[IN_REVIEW]==0x87);
                assert(!INPUT[IN_REVIEW+1] && !INPUT[IN_LAST] && !INPUT[IN_CLARITY]);
                assert(INPUT[IN_ASPECT]==shape[f] && gfx_r64_raw_in_use()==mode-1);
                const uint32_t g=(k_stock[s].model & 255u)-1;
                assert(INPUT[IN_GRAIN]==1+(g>>1) && INPUT[IN_GRAIN_SIZE]==(f<2?g&1u:0));
                uint32_t v=0;
                assert(gfx_r64_menu_value(R64_ROW_FILM,&v) && v==s);
                assert(gfx_r64_menu_value(R64_ROW_FORMAT,&v) && v==f);
                assert(gfx_r64_menu_value(R64_ROW_DATE,&v) && v==dt);
                assert(gfx_r64_menu_value(R64_ROW_DIAL,&v) && !v);
                assert(gfx_r64_menu_value(R64_ROW_WIDE,&v) && !v);
                assert(gfx_r64_menu_value(PRO_MENU_PRO_JPEG_HDR,&v) && v==PRO_UHDR_MENU_VAL_ULTRA_HDR);
                no_playback(FIRST); no_playback(LAST);
                INPUT[IN_MODE]=(uint8_t)(0x21+(mode%4)); assert(blocked()); INPUT[IN_MODE]=owner[IN_MODE];
                mock_movie=1; assert(blocked()); mock_movie=0;
                INPUT[IN_DRIVE]=1; assert(blocked()); INPUT[IN_DRIVE]=0;
                mock_multi=1; assert(blocked()); mock_multi=0;
                mock_interval=1; assert(blocked()); mock_interval=0;
                INPUT[IN_35MM_CROP]=1; assert(blocked()); INPUT[IN_35MM_CROP]=0;
                /* Failed writes, non-JPG parts and in-camera conversions do not count. */
                assert(!blocked());
                gfx_r64_photo_saved(file,1,0); gfx_r64_photo_saved(file,2,1);
                file[0x935]=1; gfx_r64_photo_saved(file,1,1); file[0x935]=0;
                count(); assert(S.r.used==n && S.on); no_playback(LAST);
                mock_quiet=0; mock_current_shot++;
                if(n+1==capacity[f]) assert(blocked());
                gfx_r64_photo_saved(file,1,1); count(); ++exposures;
                mock_quiet=1; assert(S.r.used==n+1 && S.r.token==n+1);
                assert(S.on==(n+1<capacity[f]));
                assert(S.r.film==k_stock[s].film && S.r.ev100==k_stock[s].ev100 && S.r.date==dt);
                remember(); flush_all();
            }
            assert(!r64_roll() && (S.want & OWNER));
            uint32_t play[3]={EV_PLAY,0,0}; keys(play,0,LAST); assert(play[0]==EV_PLAY);
            ack(); assert(!memcmp(INPUT,owner,sizeof owner));
        }
    }
    assert(choices==308 && tests==2464 && exposures==34424 && records==36888);
    printf("PASS %u film/length combinations x 4 modes x both date settings, %u rolls, %u simulated JPG saves, %u records, %u playback gates.\n",
           choices,tests,exposures,records,restrictions);
}
static void recovery(void) {
    fresh(); mount_roll(5,6,1,4); ack();
    card(0); io_complete(R64_CARD_TAKEN); assert(S.dirty==2);
    TICKS=100; flush_all(); assert(S.known && S.on && !S.dirty);
    uint8_t file[0x940]={0};
    gfx_r64_photo_saved(file,1,1); count(); card(TICKS);
    /* A second count before the previous write acknowledges must be retained. */
    gfx_r64_photo_saved(file,1,1); count(); io_complete(0); flush_all();
    assert(S.r.used==2);
    const uint32_t newest=S.which^1u;
    for(unsigned k=0;k<R64_RECORD*8;++k) {
        Roll bad; copy(&bad,mock_slot[newest]);
        ((uint8_t *)&bad)[k/8]^=(uint8_t)(1u<<(k%8)); assert(!valid(&bad));
    }
    Roll bad; copy(&bad,mock_slot[newest]); bad.used=0xffffffffu; bad.pending=1; seal(&bad);
    assert(!valid(&bad));
    for(unsigned damaged=0;damaged<2;damaged++) {
        fresh(); S.known=0;
        if(damaged) mock_slot[newest][55]^=1u;
        card(TICKS); io_complete(0);
        assert(S.known && S.back && S.r.used==2-damaged);
        no_playback(LAST); assert(blocked());
    }
    fresh(); mount_roll(5,6,0,1); ack(); mock_quiet=0;
    for(unsigned i=0;i<4;i++) {assert(!blocked()); mock_current_shot++;}
    assert(blocked() && S.say==R64_SAY_WAIT);
    gfx_r64_photo_saved(file,1,1); count(); assert(!blocked() && S.r.used==1);
    puts("PASS busy write, revision racing a write, 640 bit flips, out-of-range record, resume, backup and 4-pending limit.");
}
#include "roll_exit.h"
#include "roll_zones.h"
#include "roll_process.h"
#include "roll_detail.h"
static void clarity(void) {
    for(unsigned initial=0;initial<=10;++initial)
    for(unsigned i=0;i<16;++i) {
        fresh(); INPUT[IN_CLARITY]=owner[IN_CLARITY]=(uint8_t)initial;
        for(unsigned j=0;j<4;++j) {
            unsigned mask=(i>>((j&1)*2))&3u;
            if(j==3) mask=0;
            mock_zoom=(mask&1)?150:0; mock_hdr=(mask&2)?3:0;
            gfx_r64_settings(1);
            assert(INPUT[IN_CLARITY]==(mask?0:initial));
            assert(!!gfx_r64_row_locked(9,0x39)==!!mask);
            assert(!!gfx_r64_row_locked(R64_CLARITY,4)==!!mask);
            assert(owner[IN_CLARITY]==initial);
        }
    }
    puts("PASS CLARITY: 11 saved values, 176 ordinary transitions, gray menu and original value restored.");
}
#endif

#ifdef HOST_TELE
static void spot_transitions(void) {
    unsigned n=0;
    for(unsigned before=0;before<4;before++)
    for(unsigned after=0;after<4;after++)
    for(unsigned how=0;how<8;how++) {
        fresh();
        owner[IN_METER]=before;
        gfx_r64_settings(0);
        assert(INPUT[IN_METER]==before);
        mock_tele=1;
        if(how==1) mock_face=1;
        if(how==2) mock_meter_pred=2;
        if(how==3) mock_spot=2;
        if(how==4) mock_movie=1;
        if(how==5) UI_MODE=4;
        if(how==6) UI_MODE=6;
        if(how==7) owner[IN_METER]=0xff;
        s_meter_seen=(uint8_t)meter_target();
        S.want=PHOTO|METER; ack();
        assert(INPUT[IN_METER]==(!how ? 1 : how==1 ? 0 : how==7 ? 255 : before));
        assert(gfx_r64_row_locked(9,0x21)==!how);
        assert(gfx_r64_row_locked(0x400,2)==!how);
        assert(!meter_changed(meter_target()));
        if(!how) {
            INPUT[IN_METER]=0;
            assert(meter_changed(meter_target()));
            assert(blocked() && (S.want&METER));
            ack();
        }
        mock_face=mock_tele=mock_movie=mock_meter_pred=0;
        owner[IN_METER]=after; UI_MODE=3;
        s_meter_seen=(uint8_t)meter_target();
        S.want=PHOTO|METER; ack();
        assert(INPUT[IN_METER]==after && !gfx_r64_row_locked(9,0x21));
        ++n;
    }
    printf("PASS %u spot transitions, per-bank restore and native inhibitions.\n",n);
}
#endif
int main(int argc,char **argv) {
    (void)argc; (void)argv; reproduce();
#ifndef ORIGINAL_GATE
    if(argc>1) {stream=fopen(argv[1],"wbx");assert(stream);}
#ifdef HOST_TELE
    spot_transitions();
#endif
    pending_test(); matrix(); recovery(); clarity(); exercise_exits(); zone_matrix();
#ifdef HOST_SHOTS
    process_matrix();
    detail_matrix();
#endif
    if(stream) assert(!fclose(stream));
#endif
    return 0;
}
