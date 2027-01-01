/* SPDX-License-Identifier: GPL-2.0-only */
#ifdef HOST_SHOTS
static void single_matrix(void);
/* Change every owner-side value across a simulated restart. Assert both
 * menu locks and the exposure's independent metadata, using a non-default
 * time zone that must not be confused with any treatment bits. */
static void detail_matrix(void) {
    uint8_t job[0x940]={0}, copied[0x940]={0};
    unsigned n=0, mono=0, enhanced=0, quiet=0;
    for (unsigned i=0;i<R64_FILMS;++i) for(unsigned f=0;f<R64_FORMATS;++f) {
        if (!gfx_r64_format_ok(i,f)) continue;
        const unsigned id=k_stock[i].film, bw=(id>=25 && id<=32) || id>=49;
        for(unsigned ip=0;ip<4;ip++) for(unsigned color=0;color<6;color++) for(unsigned fine=0;fine<2;fine++) {
            const unsigned expected=bw ? color:0, glow=id==12 || id==46 || id==47;
            const unsigned zone=(n*11+19)%28;
            const unsigned bits=zone | ip<<6 | expected<<8 | fine<<11;
            const unsigned marks=(!!zone) | (glow<<1) | (fine<<2) | (expected<<3);
            const unsigned version=ip||expected||fine||f>=7||id>32?7:zone>1?6:4;
            fresh();
            g_pro_menu_state.values[R31_ROW_FILTER]=color;
            g_pro_menu_state.values[R31_ROW_GRAIN]=fine;
            g_pro_menu_state.values[R31_ROW_PROCESS]=ip;
            mount_roll(i,f,zone,1); ack(); flush_all();
            assert(valid(&S.r) && S.r.date_zone==bits && S.r.schema==version);
            Roll bad=S.r;
            bad.date_zone|=4096u;seal(&bad);assert(!valid(&bad));
            bad=S.r;bad.date_zone|=7u<<8;seal(&bad);assert(!valid(&bad));
            if (!bw) {
                bad=S.r;bad.date_zone|=1u<<8;seal(&bad);assert(!valid(&bad));
            }
            for (unsigned restart=0;restart<2;++restart) {
                if (restart) {
                    fresh(); S.known=0; card(TICKS); io_complete(0);
                    assert(S.back && !S.on && S.r.date_zone==bits && S.r.used==1);
                    S.back=0;S.on=1;publish();
                }
                normal_film=2;
                g_pro_menu_state.values[R31_ROW_FILTER]=(color+1)%6;
                g_pro_menu_state.values[R31_ROW_GRAIN]=1-fine;
                g_pro_menu_state.values[R31_ROW_PROCESS]=(ip+1)%4;
                assert(gfx_r31_emulsion(id)==fine && gfx_r31_filter(id)==expected && gfx_r31_process(id)==ip);
                assert(!gfx_r31_emulsion(1) && !gfx_r31_filter(1));
                unsigned active=8;
                assert(gfx_r64_menu_value(R31_ROW_FILTER,&active) && active==expected);
                assert(gfx_r64_menu_value(R31_ROW_GRAIN,&active) && active==fine);
                gfx_r64_settings(1);
                assert((INPUT[IN_GRAIN]==0)==!!fine && !INPUT[IN_RAW] && INPUT[IN_QUALITY]==2);
                assert(gfx_r64_photo(job));
                R64Shot *a=gfx_r64_shot(job);
                assert(a->film==id && a->marks==marks && a->zone==zone && !a->done && !a->lit);
                r64_copied(copied,job);
                R64Shot *b=gfx_r64_shot(copied);
                assert(a!=b && b->film==id && b->marks==marks && b->zone==zone && !b->done && !b->lit);
                mock_current_shot++;gfx_r64_photo_saved(job,1,1); count();flush_all();
                assert(S.r.used==1+restart && S.on && !S.r.pending);
            }
            request_exit();
            assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM));
            assert(!S.on && S.r.used==2 && valid(&S.r) && S.r.schema==(version==7?8u:5u));
            flush_all(); ack();
            assert(!r64_roll() && !memcmp(INPUT,owner,sizeof owner));
            n++; mono+=bw; enhanced+=fine; quiet+=!bw && color!=0;
        }
    }
    single_matrix();
    assert(n==14784 && enhanced==7392 && mono>0 && quiet>0);
    printf("PASS %u roll setups with filter, texture, development, cold resume after first shot, alternate menus and confirmed exit. %u mono, %u colour ignoring B&W filter, %u emulsion.\n",n,mono,quiet,enhanced);
}
#endif

#ifdef HOST_SHOTS
/* Every physical emulsion is selectable without loading a roll. Simulate
 * a personal RAW setting and a conflicting developing preset, then check
 * both the ordinary film and the first frame after changing it. */
static void single_matrix(void) {
    uint8_t job[0x940]={0};
    const unsigned grey[]={0x066,0x119,0x11a,0x11b,0x11c,0x11d,0x02f,0x004,0x031,0x033,0x07e,
                           0x028,0x02a,0x035,0x02d,0x037,0x039};
    const unsigned lists[]={0x469,0x473,0x3d7,0x478,0x3e5,0x43a,0x5e4,0x5e5,0x5e6};
    const unsigned zero[]={R31_ROW_PROCESS,R31_ROW_FILTER,PRO_MENU_ASYNC_CLARITY,
                           PRO_MENU_FAST_COMPACT_RAW,PRO_MENU_DR800_EXTENDED,PRO_MENU_AREA_OPTIMAL_DR,
                           PRO_MENU_CUSTOM_3D_LUT,PRO_MENU_CUSTOM_RECIPES,PRO_MENU_SMOOTH_SKIN_PRO,
                           PRO_MENU_HDR_HEIF,PRO_MENU_COLOUR_PIPELINE};
    const unsigned free_ids[]={R64_ROW_FILM,R64_ROW_FORMAT,R64_ROW_DATE,R64_ROW_ROLL,
                               R322_ORDER,R322_INFO,R322_DST,R31_ROW_OUTPUT,R64_ROW_DIAL,R64_ROW_WIDE};
    const unsigned working[]={IN_QUALITY,IN_RAW,IN_GRAIN,IN_GRAIN_SIZE,IN_COLOR,IN_HIGHLIGHT,IN_SHADOW,
                              IN_CHROME,IN_BLUE,IN_DEPTH,IN_SKIN,IN_CLARITY};
    unsigned cases=0, checked=0, mutable=0;
    for(unsigned bank=0;bank<256;bank++) {
        const unsigned i=bank-R5_FIRST+1u;
        unsigned real=i>=1 && i<=61 && i!=1 && (i<8||i>11) && i!=15 && i!=16 && i!=26 && i!=30;
        assert(gfx_r322_choice(bank)==(real?i:0u));
    }
    for(unsigned mode=1;mode<=4;mode++) for(unsigned raw=0;raw<=3;raw++)
    for(unsigned i=1;i<=61;i++) for(unsigned fault=0;fault<2;fault++) {
        fresh();
        owner[IN_MODE]=INPUT[IN_MODE]=(uint8_t)(0x20+mode);
        owner[IN_RAW]=INPUT[IN_RAW]=(uint8_t)raw;
        owner[IN_SIZE]=INPUT[IN_SIZE]=2;
        owner[IN_ASPECT]=INPUT[IN_ASPECT]=3;
        owner[IN_FILM_VIEW]=INPUT[IN_FILM_VIEW]=1;
        owner[IN_LAST]=INPUT[IN_LAST]=1;
        g_pro_menu_state.values[R31_ROW_PROCESS]=3;
        g_pro_menu_state.values[R31_ROW_FILTER]=4;
        g_pro_menu_state.values[R31_ROW_GRAIN]=0;
        g_pro_menu_state.pro_film_sim_mode=(uint8_t)(R5_FIRST+i-1);
        normal_film=i;
        /* A physical preset must force the standard source even when the
         * custom colour hook itself currently requests no change. */
        no_custom_base=1;
        unsigned v=~0u;
        if(!gfx_r31_ei(i,0u)) {
            assert(!gfx_r322_single() && !gfx_r64_menu_value(R31_ROW_PROCESS,&v));
            host_select(); gfx_r64_settings(1u);
            assert(!S.single && !S.selected && !blocked() && !r64_roll() && !memcmp(INPUT,owner,sizeof owner));
            assert(!gfx_r64_photo(job));
            no_custom_base=0; assert(gfx_r64_photo(job));
            mutable++; continue;
        }
        assert(gfx_r322_single()==i && !S.on && !r64_roll() && !S.r.serial);
        assert(blocked() && S.say==R64_SAY_SETTINGS);
        host_select(); assert(S.selected==i && blocked()); ack();
        assert(S.single==i && !blocked() && !r64_roll() && gfx_r64_action_available(R64_LOAD));
        assert(INPUT[IN_RAW]==0 && INPUT[IN_QUALITY]==2 && !INPUT[IN_GRAIN] && !INPUT[IN_GRAIN_SIZE]);
        assert(INPUT[IN_COLOR]==4 && INPUT[IN_HIGHLIGHT]==8 && INPUT[IN_SHADOW]==8);
        assert(!INPUT[IN_CHROME] && !INPUT[IN_BLUE] && INPUT[IN_DEPTH]==1 && !INPUT[IN_SKIN] && !INPUT[IN_CLARITY]);
        assert(INPUT[IN_SIZE]==2 && INPUT[IN_ASPECT]==3 && INPUT[IN_FILM_VIEW]==1);
        assert(INPUT[IN_REVIEW]==owner[IN_REVIEW] && INPUT[IN_LAST]==owner[IN_LAST] && owner[IN_RAW]==raw);
        assert(gfx_r64_menu_value(PRO_MENU_PRO_JPEG_HDR,&v) && v==PRO_UHDR_MENU_VAL_ULTRA_HDR);
        assert(gfx_r64_menu_value(R31_ROW_GRAIN,&v) && v==1);
        for(unsigned j=0;j<sizeof zero/sizeof *zero;j++) assert(gfx_r64_menu_value(zero[j],&v) && !v);
        for(unsigned j=0;j<sizeof free_ids/sizeof *free_ids;j++) assert(!gfx_r64_menu_value(free_ids[j],&v));
        for(unsigned j=0;j<sizeof grey/sizeof *grey;j++) assert(gfx_r64_row_locked(9,grey[j]));
        for(unsigned j=0;j<sizeof lists/sizeof *lists;j++) assert(gfx_r64_row_locked(lists[j],0));
        assert(!gfx_r64_row_locked(9,0x064) && !gfx_r64_row_locked(9,0x024) && !gfx_r64_row_locked(9,0x142));
        assert(!gfx_r64_row_locked(0x435,0) && !gfx_r64_row_locked(0x439,0) && !gfx_r64_row_locked(0x113,0));
        for(unsigned group=0x451;group<=0x453;group++) assert(!gfx_r64_row_locked(group,0));
        /* Without interference all original values must come back. In
         * the fault run, stock_settings is a no-op. uncover() intentionally
         * preserves a changed external value except RAW and quality which
         * stored() reloads from the personal settings. */
        uint8_t previous[sizeof owner];
        memcpy(previous,owner,sizeof previous);
        if(fault) for(unsigned j=0;j<sizeof working/sizeof *working;j++) {
            const unsigned at=working[j], before=INPUT[at];
            INPUT[at]^=1; S.polls=255;
            if(at!=IN_RAW && at!=IN_QUALITY) previous[at]=INPUT[at];
            assert(blocked() && (S.want&PHOTO)); ack(); assert(!blocked() && INPUT[at]==before);
            checked++;
        }
        INPUT[IN_DRIVE]=1; assert(blocked() && S.say==R64_SAY_SINGLE); INPUT[IN_DRIVE]=0;
        INPUT[IN_MULTI]=1; assert(blocked() && S.say==R64_SAY_MULTI); INPUT[IN_MULTI]=0;
        mock_series=1; assert(blocked() && S.say==R64_SAY_MERGE); mock_series=0;
        mock_multi=1; assert(blocked() && S.say==R64_SAY_MERGE); mock_multi=0;
        assert(!blocked() && gfx_r64_photo(job));
        R64Shot *shot=gfx_r64_shot(job);
        const unsigned glow=i==12 || i==46 || i==47;
        assert(shot && shot->film==i && !shot->zone && !shot->style && !(shot->flags&R64_SHOT_ROLL));
        assert(shot->marks==(R31_MARK_GRAIN|(glow?R64_MARK_GLOW:0)) && !r31_look(shot));
        gfx_r64_photo_saved(job,1,1); count();
        assert(!S.r.used && !S.r.serial && !S.dirty && !S.on && !r64_roll());
        uint32_t event[3]={EV_PLAY,0,0}; keys(event,0,LAST); assert(event[0]==EV_PLAY);
        UI_MODE=4; assert(!gfx_r322_single()); UI_MODE=3;
        mock_movie=1; assert(!gfx_r322_single()); mock_movie=0;
        /* Direct ordinary-to-ordinary switching requires one refresh,
         * never a new roll or an extra exposure with the old film. */
        normal_film=i==2?25:2;
        g_pro_menu_state.pro_film_sim_mode=(uint8_t)(R5_FIRST+normal_film-1);
        assert(blocked()); host_select(); ack();
        assert(!blocked() && !r64_roll() && gfx_r64_photo(job));
        assert(shot->film==normal_film && shot->marks==R31_MARK_GRAIN);
        /* A deliberate load while a physical film is selected uses the
         * menu values the user actually saw, not the hidden preset. */
        mount_roll(8,8,13,mode); ack(); flush_all();
        assert(S.on && !gfx_r322_single() && !blocked() && valid(&S.r));
        assert(S.r.date_zone==(13u|(1u<<11)) && S.r.film==25 && S.r.schema==7);
        assert(gfx_r64_row_locked(9,0x024) && gfx_r64_row_locked(9,0x142));
        request_exit(); assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM)); flush_all();
        host_select(); ack();
        assert(!r64_roll() && gfx_r322_single()==normal_film && !blocked());
        g_pro_menu_state.pro_film_sim_mode=0; normal_film=0;
        assert(blocked()); host_select(); ack(); assert(!blocked());
        assert(!S.on && !r64_roll() && !memcmp(INPUT,previous,sizeof previous));
        assert(gfx_pro_native_menus_get_val(R31_ROW_PROCESS)==3 && gfx_pro_native_menus_get_val(R31_ROW_FILTER)==4);
        assert(!gfx_pro_native_menus_get_val(R31_ROW_GRAIN));
        mount_roll(8,8,13,mode); ack(); assert(valid(&S.r));
        assert(S.r.date_zone==(13u|(3u<<6)|(4u<<8)) && !gfx_r322_single());
        cases++;
    }
    no_custom_base=0;
    assert(cases==52*16*2 && mutable==9*16*2 && checked==cases*6);
    printf("PASS %u physical-film single selections, %u recovery checks, %u digital presets. Standard source, switch, playback, explicit roll, independent saved choices and restoration.\n",cases,checked,mutable);
}
#endif
