/* SPDX-License-Identifier: GPL-2.0-only */
/* The photo tests simulate opening, selecting and closing a menu. They do
 * not model the button hardware or the manufacturer's cancel implementation. */
static unsigned command(unsigned choice, unsigned close_on) {
    assert(!MENU_OPEN && gfx_r64_action_available(choice));
    MENU_OPEN=1;
    gfx_r64_action_selected(choice);
    g_pro_menu_state.values[R64_ROW_ROLL]=(uint8_t)choice;
    assert(!load());                           /* highlight alone cannot act */
    g_pro_menu_state.values[R64_ROW_ROLL]=(uint8_t)close_on;
    MENU_OPEN=0;
    unsigned result=load();
    assert(!S.choice && !g_pro_menu_state.values[R64_ROW_ROLL]);
    return result;
}
static void request_exit(void) {
    assert(S.on && !S.ending && !gfx_r64_action_available(R64_LOAD));
    assert(!gfx_r64_action_available(R64_EXIT_CONFIRM));
    assert(command(R64_EXIT_REQUEST,R64_EXIT_REQUEST));
    assert(S.on && S.armed && S.say==R64_SAY_CONFIRM_EXIT);
    assert(gfx_r64_action_available(R64_EXIT_CONFIRM));
    assert(!gfx_r64_action_available(R64_EXIT_REQUEST));
}
static void verify_stopped(unsigned used, unsigned full) {
    assert(!S.on && !S.back && !S.ending && !S.armed && !r64_roll() && valid(&S.r));
    assert(S.r.used==used && S.r.token==used && !S.r.pending);
    assert(S.r.schema==((S.r.format>=R31_612||S.r.film>32)?(full?DEVELOP:DEVELOP_END):(full?SCHEMA:ENDED)));
    assert(S.say==(full?R64_SAY_COMPLETE:R64_SAY_EXITED));
    assert((S.want & (PHOTO|OWNER))==(PHOTO|OWNER));
    assert(!S.choice && !g_pro_menu_state.values[R64_ROW_ROLL]);
    assert(!gfx_r64_action_available(R64_EXIT_REQUEST) && !gfx_r64_action_available(R64_EXIT_CONFIRM));
    uint32_t ev[3]={EV_PLAY,0,0}; keys(ev,0,LAST); assert(ev[0]==EV_PLAY);
    S.polls=255; assert(blocked()); /* even a late restore cannot use roll settings */
    ack(); assert(!blocked() && !memcmp(INPUT,owner,sizeof owner));
    /* Even a previous LOAD spuriously restored by a bank, plus a film
     * change or the 61 display entries, cannot create a new roll. */
    const uint32_t serial=S.r.serial, rev=S.r.revision;
    for(unsigned i=0;i<61;i++) {
        g_pro_menu_state.values[R64_ROW_FILM]=i%R64_FILMS;
        INPUT[IN_FILM]=i;
        g_pro_menu_state.values[R64_ROW_ROLL]=R64_LOAD;
        assert(!load() && !S.on && !r64_roll() && !S.choice && !g_pro_menu_state.values[R64_ROW_ROLL]);
        assert(S.r.serial==serial && S.r.revision==rev && S.r.used==used);
    }
    flush_all();
    assert(mock_has[0] && mock_has[1] && !memcmp(mock_slot[0],mock_slot[1],R64_RECORD));
    /* Restart on either fallback copy. Never re-open a completed or stopped roll. */
    for(unsigned side=0;side<2;side++) {
        mock_slot[side][32]^=0x40;
        fresh(); S.known=0; card(TICKS); io_complete(0);
        assert(S.known && !S.on && !S.back && valid(&S.r) && S.r.used==used);
        assert(S.r.schema==((S.r.format>=R31_612||S.r.film>32)?(full?DEVELOP:DEVELOP_END):(full?SCHEMA:ENDED)) && S.r.revision==rev);
        mock_slot[side][32]^=0x40;
    }
    g_pro_menu_state.values[R64_ROW_FILM]=5;
    g_pro_menu_state.values[R64_ROW_FORMAT]=6;
    assert(command(R64_LOAD,R64_LOAD) && S.on && S.r.used==0 && valid(&S.r));
    assert(S.r.serial==serial+1 && S.r.revision==rev+1 && S.r.schema==SCHEMA);
}
static void exercise_exits(void) {
    uint8_t file[0x940]={0};
    unsigned total=0, full=0;
    for(unsigned s=0;s<R64_FILMS;s++) for(unsigned f=0;f<R64_FORMATS;f++) {
        if(!gfx_r64_format_ok(s,f)) continue;
        unsigned cap=k_format[f].frames;
        for(unsigned used=0;used<=cap;used++) {
            TICKS=0; fresh(); mount_roll(s,f,used%2,1+used%4); ack(); flush_all();
            for(unsigned i=0;i<used;i++) {
                if(used==cap && i+1==cap) {
                    /* A stale row or a delayed EXIT must not cross the final save. */
                    request_exit();
                    S.choice=R64_LOAD+1;
                    g_pro_menu_state.values[R64_ROW_ROLL]=R64_LOAD;
                }
                mock_current_shot++; gfx_r64_photo_saved(file,1,1); count();
            }
            if(used<cap) {
                request_exit();
                assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM));
                ++total;
            } else ++full;
            verify_stopped(used,used==cap);
        }
    }
    assert(full==308 && total==4303);
    printf("PASS %u partial-roll exits from 0 through next-to-last frame and %u auto finishes, %u stale loads blocked, %u restarts using a single good copy, explicit next roll only.\n",
           total,full,(total+full)*61,(total+full)*2);
    fresh();
    gfx_r64_action_selected(R64_LOAD); assert(!S.choice);
    g_pro_menu_state.values[R64_ROW_ROLL]=R64_LOAD; assert(!load() && !S.on);
    assert(!command(R64_LOAD,R64_KEEP) && !S.on);
    gfx_r64_action_selected(R64_EXIT_CONFIRM); assert(!S.choice);
    mount_roll(5,6,1,1); ack(); flush_all();
    assert(!command(R64_EXIT_REQUEST,R64_KEEP) && !S.armed);
    request_exit(); assert(!command(R64_EXIT_CONFIRM,R64_KEEP) && !S.armed);
    request_exit(); assert(!command(R64_KEEP,R64_KEEP) && !S.armed);
    TICKS=0xfffffff0u; request_exit();
    TICKS+=CONFIRM_TICKS-1; assert(confirming());
    MENU_OPEN=1; gfx_r64_action_selected(R64_EXIT_CONFIRM); assert(S.choice==R64_EXIT_CONFIRM+1);
    MENU_OPEN=0; g_pro_menu_state.values[R64_ROW_ROLL]=R64_EXIT_CONFIRM;
    TICKS++; assert(!confirming()); assert(!load() && S.on && !S.armed);
    request_exit();
    mock_current_shot++; gfx_r64_photo_saved(file,1,1); count();
    assert(!S.armed && !gfx_r64_action_available(R64_EXIT_CONFIRM));
    request_exit(); mock_quiet=0; mock_current_shot++;
    assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM) && S.ending && blocked());
    for(unsigned i=0;i<256;i++) { TICKS++; assert(load() && S.on && blocked()); }
    no_playback(FIRST); no_playback(LAST);
    gfx_r64_photo_saved(file,1,1);
    mock_quiet=1; assert(load() && S.on && S.ending);    /* uncounted save still in transit */
    count(); assert(S.on && S.r.used==2 && load());
    verify_stopped(2,0);
    fresh(); mount_roll(5,6,1,1); ack(); flush_all();
    for(unsigned i=0;i<7;i++) { mock_current_shot++; gfx_r64_photo_saved(file,1,1); count(); }
    request_exit(); mock_quiet=0; mock_current_shot++;
    assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM) && S.ending);
    gfx_r64_photo_saved(file,1,1); mock_quiet=1; count();
    assert(!load()); verify_stopped(8,1);
    /* A late answer to an older write, then a failed metadata write. */
    fresh(); mount_roll(5,6,1,1); ack(); card(TICKS);
    request_exit(); assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM));
    io_complete(0); assert(S.dirty==2);
    io_complete(-1); assert(S.dirty==2); TICKS+=100; verify_stopped(0,0);
    puts("PASS BACK, KEEP, timeout across wrap, exit while saving, uncounted save, final save wins, retry after stale and failed writes.");
}
