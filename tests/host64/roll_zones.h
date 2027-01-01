/* SPDX-License-Identifier: GPL-2.0-only */
#ifdef HOST_SHOTS
static void date_styles(void);
#endif
static void zone_matrix(void) {
    uint8_t job[0x940]={0};
    unsigned combinations=0, pictures=0;
#ifdef HOST_SHOTS
    uint8_t second[0x940]={0};
#endif
    for(unsigned z=0;z<R64_DATE_CHOICES;z++)
    for(unsigned film=0;film<R64_FILMS;film++) for(unsigned f=0;f<R64_FORMATS;f++) {
        if(!gfx_r64_format_ok(film,f)) continue;
        fresh(); mount_roll(film,f,z,1); ack(); flush_all();
        assert(valid(&S.r) && S.r.date==(z!=0) && S.r.date_zone==z);
        assert(S.r.schema==((f>=7||S.r.film>32)?DEVELOP:z>1?ZONED:SCHEMA));
        assert(r64_roll_zone(r64_roll())==z);
        g_pro_menu_state.values[R64_ROW_DATE]=(uint8_t)((z+1)%R64_DATE_CHOICES);
        uint32_t choice=0xffffffffu;
        assert(gfx_r64_menu_value(R64_ROW_DATE,&choice) && choice==z);
#ifdef HOST_SHOTS
        normal_film=1;
        assert(gfx_r64_photo(job));
        R64Shot *a=gfx_r64_shot(job);
        const unsigned tag=k_stock[film].film;
        const unsigned marks=(z ? R64_MARK_DATE:0) | (tag==CINESTILL || tag==46 || tag==47 ? R64_MARK_GLOW:0);
        assert(a && a->film==tag && a->zone==z && !a->style && a->marks==marks);
        const unsigned flags=R64_SHOT_SINGLE|R64_SHOT_ROLL|((f>=7?f-6:0)<<R31_PANO_AT);
        assert(a->window==(f<2?9552:0) && a->wide==(f>=7) && a->flags==flags);
#endif
        mock_current_shot++; gfx_r64_photo_saved(job,1,1); count(); flush_all();
        assert(r64_roll_zone(r64_roll())==z && S.r.used==1);
        fresh(); S.known=0; card(TICKS); io_complete(0);
        assert(S.back && !S.on && S.r.used==1 && S.r.date_zone==z);
        host_resume(); assert(S.on && !S.back); ack();
        assert(gfx_r64_menu_value(R64_ROW_DATE,&choice) && choice==z);
        assert(r64_roll_zone(r64_roll())==z && r64_roll_film()==k_stock[film].film);
        request_exit(); assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM));
        assert(!S.on && !r64_roll() && valid(&S.r) && S.r.date_zone==z);
        assert(S.r.used==1 && S.r.schema==((f>=7||S.r.film>32)?DEVELOP_END:ENDED)); flush_all();
#ifdef HOST_SHOTS
        /* Copy a previously captured record after selection and mode have changed. */
        ack(); normal_film=CINESTILL;
        assert(INPUT[0x71]);
        a->lit=1234; a->done=3;
        r64_copied(second,job);
        R64Shot *b=gfx_r64_shot(second);
        assert(b && b->zone==z && !b->style && b->marks==marks && b->film==tag && b->window==a->window);
        assert(!b->lit && !b->done && b->flags==flags && b->wide==(f>=7));
        /* The old roll's mark must survive an ordinary film change. */
        gfx_r64_refilm(second);
        assert(b->zone==z && !b->style && b->marks==marks && b->film==tag);
        /* Inject a conflicting RAW input at the metadata gate, bypassing
         * the ordinary-film guard. It must receive no date, glow or texture. */
        assert(gfx_r64_photo(second) && !b->zone && !b->marks && b->film==CINESTILL);
        INPUT[0x71]=0; assert(gfx_r64_photo(job) && !a->zone && a->marks==(R64_MARK_GLOW|R31_MARK_GRAIN));
        assert(!a->lit && !a->done && a->film==CINESTILL);
#endif
        fresh(); S.known=0; card(TICKS); io_complete(0);
        assert(S.known && !S.back && !S.on && S.r.date_zone==z && S.r.schema==((f>=7||S.r.film>32)?DEVELOP_END:ENDED));
        Roll wrong=S.r;
        wrong.date_zone=R64_DATE_CHOICES; seal(&wrong); assert(!valid(&wrong));
        wrong=S.r; wrong.date^=1u; seal(&wrong); assert(!valid(&wrong));
        /* Finish a new roll without the early exit path, in every date choice. */
        fresh(); mount_roll(film,f,z,1); ack(); flush_all();
        for(unsigned i=0;i<k_format[f].frames;i++) {
            assert(S.on && !blocked() && r64_roll_zone(r64_roll())==z);
            mock_current_shot++; gfx_r64_photo_saved(job,1,1); count(); ++pictures;
        }
        assert(!S.on && !r64_roll() && valid(&S.r) && S.r.used==k_format[f].frames);
        assert(S.r.schema==((f>=7||S.r.film>32)?DEVELOP:z>1?ZONED:SCHEMA) && S.r.date_zone==z);
        assert(S.say==R64_SAY_COMPLETE); flush_all();
        assert(mock_has[0] && mock_has[1] && !memcmp(mock_slot[0],mock_slot[1],R64_RECORD));
        fresh(); S.known=0; card(TICKS); io_complete(0);
        assert(S.known && !S.back && !S.on && S.r.date_zone==z && S.r.used==S.r.frames);
        ++combinations;
    }
    assert(combinations==28*308 && pictures==28*4303);
#ifdef HOST_SHOTS
    printf("PASS %u shot latches, metadata copies after exit, injected RAW conflict and JPEG-only reuse without stale marks.\n",combinations);
#endif
    printf("PASS %u saved frames across all dates, full rolls close, both records sealed, no restart.\n",pictures);
    fresh(); g_pro_menu_state.values[R64_ROW_DATE]=R64_DATE_CHOICES;
    g_pro_menu_state.values[R64_ROW_FORMAT]=1;
    command(R64_LOAD,R64_LOAD); assert(!r64_roll() && !S.on && S.r.serial==0);
    printf("PASS %u zone/film/format selections, locked through saving, resume, early exit and restart. Invalid zones refused.\n",combinations);
#ifdef HOST_SHOTS
    date_styles();
#endif
}

#ifdef HOST_SHOTS
static void host_date_settings(unsigned pattern, unsigned info, unsigned dst) {
    g_pro_menu_state.date[0]=(uint8_t)pattern;
    g_pro_menu_state.date[1]=(uint8_t)info;
    g_pro_menu_state.date[2]=(uint8_t)dst;
}
static void host_locked_date(unsigned city, unsigned style) {
    const unsigned row[]={R64_ROW_DATE,R322_ORDER,R322_INFO,R322_DST};
    const unsigned fields[]={city,style&31u,style>>5&15u,style>>9};
    for(unsigned j=0;j<4;j++) {
        unsigned v=~0u;
        assert(gfx_r64_menu_value(row[j],&v) && v==fields[j]);
        assert(gfx_pro_native_menus_get_val(row[j])==fields[j]);
    }
    assert(r64_roll_zone(r64_roll())==city && gfx_r322_style()==style);
}
/* Power cycle with the in-memory SD files intact. Deliberately change the
 * photographer's personal settings during recovery. The captured roll must
 * still use its own options until exit, then release all menu overrides. */
static void date_styles(void) {
    uint8_t job[0x940]={0},copy_job[0x940]={0};
    unsigned n=0, damaged=0, starts[11]={0}, stops[11]={0};
    unsigned mono=0;
    while(mono<R64_FILMS && !(r31_bw(k_stock[mono].film) && gfx_r64_format_ok(mono,8))) ++mono;
    assert(mono<R64_FILMS);
    for(unsigned city=0;city<28;city++)
    for(unsigned dst=0;dst<3;dst++)
    for(unsigned info=0;info<10;info++)
    for(unsigned pattern=0;pattern<30;pattern++,n++) {
        const unsigned style=city ? pattern|(info<<5)|(dst<<9) : 0;
        const unsigned bw=(pattern+info+dst)&1u, s=bw?mono:5, f=bw?8:6;
        const unsigned dev=(pattern+info)%4u, filter=bw?(pattern%6):0, fine=info%2;
        const unsigned packed=city|(dev<<6)|(filter<<8)|(fine<<11)|(style<<12);
        const unsigned v=style?9:(dev||bw||fine)?7:city>1?6:4;
        fresh();
        host_date_settings(pattern,info,dst);
        g_pro_menu_state.values[R31_ROW_GRAIN]=fine;
        g_pro_menu_state.values[R31_ROW_FILTER]=filter;
        g_pro_menu_state.values[R31_ROW_PROCESS]=dev;
        mount_roll(s,f,city,1); assert(blocked()); ack(); flush_all();
        assert(valid(&S.r) && S.r.schema==v && S.r.date_zone==packed);
        assert(!memcmp(mock_slot[0],mock_slot[1],R64_RECORD));
        starts[v]++;
        host_locked_date(city,style);
        assert(!blocked() && gfx_r64_photo(job));
        R64Shot *shot=gfx_r64_shot(job);
        assert(shot && shot->zone==city && shot->style==style && !!(shot->marks&R64_MARK_DATE)==!!city);
        assert(r31_look(shot)==dev && shot->marks>>R31_FILTER_AT==filter && !!(shot->marks&R31_MARK_GRAIN)==fine);
        /* A failed first JPEG does not spend a frame or change the lock. */
        gfx_r64_photo_saved(job,1,0); count(); assert(!S.r.used); host_locked_date(city,style);
        mock_current_shot++; gfx_r64_photo_saved(job,1,1); count(); flush_all();
        assert(S.on && S.r.used==1 && valid(&S.r));
        const unsigned newest=S.which^1u;
        /* Power loss before a later write can leave the other copy at 0.
         * Corrupt its style word now and require the good copy to win. */
        mock_slot[newest^1u][72+n%4]^=(uint8_t)(1u<<(n%8));
        fresh(); S.known=0; card(TICKS); io_complete(0);
        assert(S.back && !S.on && !r64_roll() && S.r.used==1 && S.r.date_zone==packed);
        mock_quiet=0; host_resume(); assert(S.back && !S.on && blocked()); no_playback(LAST);
        const unsigned other[]={ (city+1)%28,(pattern+1)%30,(info+1)%10,(dst+1)%3 };
        g_pro_menu_state.values[R64_ROW_DATE]=other[0];
        host_date_settings(other[1],other[2],other[3]);
        mock_quiet=1; host_resume(); assert(S.on && !S.back && blocked()); ack();
        assert(!blocked()); host_locked_date(city,style);
        assert(gfx_r64_photo(job) && shot==gfx_r64_shot(job));
        assert(shot->zone==city && shot->style==style && !!(shot->marks&R64_MARK_DATE)==!!city);
        const unsigned early=((city+pattern+info+dst)%3)!=0;
        if(early) {
            request_exit();
            assert(!command(R64_EXIT_CONFIRM,R64_KEEP) && S.on && !S.armed);
            host_locked_date(city,style);
            request_exit(); assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM));
        } else {
            do { mock_current_shot++; gfx_r64_photo_saved(job,1,1); count(); } while(S.on && S.r.used<S.r.frames);
        }
        const unsigned closed=early?(v==9?10:v==7?8:5):v;
        assert(!S.on && !r64_roll() && S.r.used==(early?1:S.r.frames));
        assert(valid(&S.r) && S.r.schema==closed && S.r.date_zone==packed);
        stops[closed]++; flush_all(); ack();
        assert(!memcmp(INPUT,owner,sizeof owner) && !memcmp(mock_slot[0],mock_slot[1],R64_RECORD));
        for(unsigned j=0;j<4;j++) {
            unsigned choice=~0u, row=j?R322_ORDER+j-1:R64_ROW_DATE;
            assert(!gfx_r64_menu_value(row,&choice) && gfx_pro_native_menus_get_val(row)==other[j]);
        }
        /* An in-flight bracket copy must keep the former picture's date,
         * but reusing either job outside a roll must erase it. */
        shot->done=7; shot->lit=1234; normal_film=12;
        r64_copied(copy_job,job);
        R64Shot *dup=gfx_r64_shot(copy_job);
        assert(dup && dup->zone==city && dup->style==style && !dup->lit && !dup->done);
        gfx_r64_refilm(copy_job);
        assert(dup->zone==city && dup->style==style && dup->marks==shot->marks);
        assert(gfx_r64_photo(copy_job) && !dup->zone && !dup->style && !(dup->marks&R64_MARK_DATE));
        assert(gfx_r64_photo(job) && !shot->zone && !shot->style && !(shot->marks&R64_MARK_DATE));
        fresh(); S.known=0; card(TICKS); io_complete(0); host_resume();
        assert(!S.back && !S.on && valid(&S.r) && S.r.schema==closed && S.r.date_zone==packed);
    }
    assert(n==25200 && starts[4] && starts[6] && starts[7] && starts[9]==27*899);
    for(unsigned v=4;v<=10;v++) assert(stops[v]);
    /* A valid checksum does not make out-of-range fields or a version
     * mismatch safe. Reject source bytes before any packing can alias. */
    fresh(); host_date_settings(29,9,2); mount_roll(5,6,12,1); ack();
    Roll bad=S.r;
    for(unsigned k=0;k<2048;k++) {
        bad=S.r; bad.date_zone=12u|(k<<12); seal(&bad);
        unsigned ok=k && (k&31)<30 && ((k>>5)&15)<10 && (k>>9)<3;
        assert(!!valid(&bad)==ok);
        damaged+=!ok;
    }
    bad=S.r; bad.date_zone|=0x80000000u; seal(&bad); assert(!valid(&bad));
    bad=S.r; bad.date_zone&=~63u; bad.date=0; seal(&bad); assert(!valid(&bad));
    for(unsigned v=0;v<=11;v++) {
        bad=S.r; bad.schema=v; seal(&bad);
        assert(!!valid(&bad)==(v==9 || v==10));
    }
    bad=S.r; bad.schema=10; bad.pending=1; bad.token++; seal(&bad); assert(!valid(&bad));
    bad=S.r; bad.schema=10; bad.used=bad.token=bad.frames; bad.revision=bad.frames; seal(&bad); assert(!valid(&bad));
    const unsigned limit[]={30,10,3};
    for(unsigned field=0;field<3;field++) for(unsigned value=limit[field];value<256;value++) {
        fresh(); g_pro_menu_state.date[field]=(uint8_t)value; g_pro_menu_state.values[R64_ROW_DATE]=1;
        g_pro_menu_state.values[R64_ROW_FORMAT]=1;
        assert(!command(R64_LOAD,R64_LOAD) && S.say==R64_SAY_NO_DATE);
        assert(!S.on && !S.dirty && !S.choice && !r64_roll() && !S.r.serial && valid(&S.r));
    }
    printf("PASS %u date menus, %u schema 9 rolls, schema 4..10 recovery, overrides, copied snapshots, cancelled exit, completion, %u invalid style words and 725 invalid menu bytes.\n",n,starts[9],damaged);
}
#endif
