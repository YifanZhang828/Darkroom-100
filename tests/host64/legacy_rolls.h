/* SPDX-License-Identifier: GPL-2.0-only */
/* Included once for the old writer and once for the new reader. Each uses
 * its own unmodified roll source, card mock and real 80-byte journal data. */
static void finish_legacy(unsigned early, uint8_t *job) {
    if (early) {
        request_exit();
        assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM));
    } else {
        unsigned left = S.r.frames-S.r.used;
        while (left--) {
            assert(S.on && gfx_r64_photo(job));
            mock_current_shot++;
            gfx_r64_photo_saved(job,1,1);
            count();
            flush_all();
        }
    }
    assert(!S.on && !r64_roll() && valid(&S.r));
    flush_all();
    ack();
}
#ifndef WRITE_321
static void restore_legacy(const uint8_t records[2][80], unsigned resume) {
    fresh();
    mock_has[0]=mock_has[1]=1;
    memcpy(mock_slot,records,sizeof mock_slot);
    S.known=0;
    card(TICKS);
    io_complete(0);
    assert(S.known && !S.on && !!S.back==resume && !r64_roll());
}
#endif

int main(void) {
    _Static_assert(sizeof mock_slot == 160,"two journal records");
    unsigned n=0, coverage[9]={0}, cases[3]={0};
    uint8_t job[0x940]={0};
#ifdef WRITE_321
    FILE *io=fopen("rolls.raw","wbx");
#else
    FILE *io=fopen("rolls.raw","rb");
#endif
    assert(io);
    for(unsigned i=0; i<R64_FILMS; i++) for(unsigned f=0; f<R64_FORMATS; f++) {
        if(!gfx_r64_format_ok(i,f)) continue;
        const unsigned id=k_stock[i].film, mono=(id>=25 && id<=32) || id>=49;
        for(unsigned city=0; city<28; city++) for(unsigned stage=0; stage<3; stage++) {
            const unsigned dev=stage ? (id+f+city+stage)%4 : 0;
            const unsigned filter=stage && mono ? (city+stage)%6 : 0;
            const unsigned fine=stage ? (i+city+stage)%2 : 0;
            const unsigned used=stage==2 ? k_format[f].frames-1u : stage;
            const unsigned early=stage==0 || (stage==1 && (i+city)%2);
            const unsigned bits=city | dev<<6 | filter<<8 | fine<<11;
            const unsigned schema=dev||filter||fine||f>=7||id>32 ? 7 : city>1 ? 6 : 4;
            const unsigned closed=early ? (schema==7 ? 8 : 5) : schema;
#ifdef WRITE_321
            fresh();
            g_pro_menu_state.values[R31_ROW_PROCESS]=(uint8_t)dev;
            g_pro_menu_state.values[R31_ROW_GRAIN]=(uint8_t)fine;
            g_pro_menu_state.values[R31_ROW_FILTER]=(uint8_t)filter;
            mount_roll(i,f,city,1);
            ack(); flush_all();
            for(unsigned j=0; j<used; j++) {
                assert(gfx_r64_photo(job));
                mock_current_shot++;
                gfx_r64_photo_saved(job,1,1);
                count(); flush_all();
            }
            assert(mock_has[0] && mock_has[1]);
            assert(fwrite(mock_slot,sizeof mock_slot,1,io)==1);
#else
            uint8_t active[2][80], expected[2][80];
            assert(fread(active,sizeof active,1,io)==1);
            assert(fread(expected,sizeof expected,1,io)==1);
            restore_legacy(active,1);
            g_pro_menu_state.values[R64_ROW_DATE]=(uint8_t)((city+1u)%28);
            g_pro_menu_state.values[R31_ROW_PROCESS]=(uint8_t)((dev+1u)%4);
            g_pro_menu_state.values[R31_ROW_GRAIN]=(uint8_t)(1u-fine);
            g_pro_menu_state.values[R31_ROW_FILTER]=(uint8_t)((filter+1u)%6);
            host_date_settings(29,9,2);
            host_resume(); ack();
            host_locked_date(city,0);
            assert(gfx_r31_process(id)==dev && gfx_r31_filter(id)==filter && gfx_r31_emulsion(id)==fine);
            assert(!blocked() && !INPUT[IN_RAW] && INPUT[IN_QUALITY]==2);
            no_playback(LAST);
            assert(gfx_r64_photo(job));
            R64Shot *shot=gfx_r64_shot(job);
            assert(shot && shot->film==id && shot->zone==city && !shot->style);
            assert(!!(shot->marks&R64_MARK_DATE)==!!city && shot->marks>>R31_FILTER_AT==filter);
            assert(!!(shot->marks&R31_MARK_GRAIN)==fine && r31_look(shot)==dev);
#endif
            assert(S.on && S.r.film==id && S.r.schema==schema && S.r.used==used);
            assert(S.r.date_zone==bits && S.r.frames==k_format[f].frames);
            finish_legacy(early,job);
            assert(S.r.used==(early?used:k_format[f].frames) && S.r.schema==closed);
#ifdef WRITE_321
            assert(fwrite(mock_slot,sizeof mock_slot,1,io)==1);
#else
            assert(!memcmp(mock_slot,expected,sizeof expected));
            assert(gfx_pro_native_menus_get_val(R322_ORDER)==29);
            assert(gfx_pro_native_menus_get_val(R322_INFO)==9);
            assert(gfx_pro_native_menus_get_val(R322_DST)==2);
            restore_legacy(expected,0);
            assert(!S.on && !S.back && !r64_roll() && !S.dirty);
#endif
            ++cases[stage]; ++coverage[schema]; ++coverage[closed]; ++n;
        }
    }
#ifndef WRITE_321
    assert(fgetc(io)==EOF && feof(io));
#endif
    assert(!fclose(io) && n==28*308*3);
    for(unsigned k=4; k<=8; k++) assert(coverage[k]);
#ifdef WRITE_321
    puts("PASS V3.21 writer produced independent active and closed journal pairs.");
#else
    printf("PASS V3.30 resumed %u old rolls (%u empty, %u after one JPG, %u at last frame), 28 date settings and 308 film/gate combinations.\n",n,cases[0],cases[1],cases[2]);
    printf("PASS both final records byte-identical to V3.21. No closed roll resumed. Schema 4..8 pair counts %u %u %u %u %u.\n",coverage[4],coverage[5],coverage[6],coverage[7],coverage[8]);
#endif
    return 0;
}
