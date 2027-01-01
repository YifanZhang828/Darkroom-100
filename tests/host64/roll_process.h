/* SPDX-License-Identifier: GPL-2.0-only */
/* Cross every format, zone and sold stock with development and restore.
 * Check volatile capture state and both 80-byte records independently. */
#ifdef HOST_SHOTS
static void process_matrix(void) {
    uint8_t job[0x940]={0},copy_job[0x940]={0};
    const uint32_t ei[43]={400,400,64,100,1600,800,200,100,400,400,100,400,80,200,160,800,400,200,100,400,200,160,50,100,100,400,100,50,400,800,100,400,3200,100,125,50,400,3200,100,400,100,400,25};
    const uint32_t delta[43]={21,18,10,12,24,20,16,13,18,25,15,17,14,16,18,24,20,17,16,18,16,17,9,10,12,14,14,16,20,23,13,16,27,15,17,12,17,28,19,22,16,19,11};
    uint32_t plans=0, pictures=0, corrupt=0;
    for(unsigned p=1;p<4;p++) for(unsigned z=0;z<R64_DATE_CHOICES;z++)
    for(unsigned s=0;s<R64_FILMS;s++) for(unsigned f=0;f<R64_FORMATS;f++) {
        if(!gfx_r64_format_ok(s,f)) continue;
        fresh();
        g_pro_menu_state.values[R31_ROW_PROCESS]=(uint8_t)p;
        mount_roll(s,f,z,1); ack(); flush_all();
        const unsigned film=k_stock[s].film;
        const unsigned tag=z+(p<<6);
        const int ev=k_stock[s].ev100, d=(int)delta[s];
        const int target=p==1?ev+d:p==2?ev-d:ev-d-d*3/4;
        const unsigned want=target<100?100u:target>300?300u:(unsigned)target;
        assert(gfx_r31_ei(film,p)==(p==1?ei[s]/2:p==2?ei[s]*2:ei[s]*4));
        assert(S.r.ev100==want && gfx_r31_ev(film,p)==want);
        assert(S.r.schema==DEVELOP && valid(&S.r) && S.r.date_zone==tag);
        assert(!memcmp(mock_slot[0],mock_slot[1],R64_RECORD));
        Roll bad=S.r;
        bad.schema=SCHEMA;seal(&bad);assert(!valid(&bad));
        bad=S.r;bad.date_zone=(p<<6)|63;seal(&bad);assert(!valid(&bad));
        if(!z){
            for(unsigned k=0;k<R64_RECORD*8;++k){
                bad=S.r;
                ((uint8_t *)&bad)[k/8]^=1u<<(k%8);
                assert(!valid(&bad));corrupt++;
            }
        }
        unsigned g=(k_stock[s].model&255)-1;
        g=p==1?0:p==2&&g<3?g+1:3;
        unsigned n=k_format[f].frames;
        /* A competing menu bank and changes to the normal film may not
         * change the applied look, date, framing, gain, or grain. */
        for(unsigned i=0;i<n;++i){
            if(i==1) {
                fresh();S.known=0;card(TICKS);io_complete(0);
                assert(S.back && !S.on && S.r.used==1 && S.r.date_zone==tag);
                S.back=0;S.on=1;publish();
            }
            normal_film=1;
            g_pro_menu_state.values[R31_ROW_PROCESS]=(uint8_t)((p+1)%4);
            g_pro_menu_state.values[R31_ROW_OUTPUT]=R31_HALF;
            g_pro_menu_state.values[R64_ROW_DATE]=(uint8_t)((z+1)%R64_DATE_CHOICES);
            g_pro_menu_state.values[R64_ROW_FILM]=(uint8_t)((s+1)%R64_FILMS);
            gfx_r64_settings(1);
            assert(S.on && S.r.used==i && r31_process(r64_roll())==p && r64_roll_zone(r64_roll())==z);
            assert(r64_roll_format()==k_format[f].size && (r64_roll()>>R64_FRAMES_AT)==n);
            assert((r64_roll()>>R64_USED_AT&63u)==i && r64_roll_film()==film);
            assert(gfx_r31_process(film)==p && !gfx_r31_process(1));
            assert(!gfx_r31_applied() && !INPUT[IN_RAW] && INPUT[IN_QUALITY]==2);
            assert(INPUT[IN_GRAIN]==1+(g>>1) && INPUT[IN_GRAIN_SIZE]==(f<2?(g&1):p==3));
            unsigned v=99;
            assert(gfx_r64_menu_value(R31_ROW_PROCESS,&v) && v==p);
            assert(gfx_r64_menu_value(R31_ROW_OUTPUT,&v) && v==0);
            assert(gfx_r64_menu_value(R64_ROW_DATE,&v) && v==z);
            assert(gfx_r64_photo(job));
            R64Shot *shot=gfx_r64_shot(job);
            assert(shot && shot->film==film && shot->zone==z && r31_look(shot)==p);
            assert(!r31_status(shot) && (shot->flags&R64_SHOT_ROLL) && r31_framed(shot));
            assert(shot->window==(f<2?9552:0) && shot->wide==(f>=7));
            if(i==0){ /* a failed save must not consume a numbered frame */
                gfx_r64_photo_saved(job,1,0);count();assert(S.on && !S.r.used);
            }
            mock_current_shot++;gfx_r64_photo_saved(job,1,1);count();flush_all();pictures++;
            assert(S.r.used==i+1 && S.r.date_zone==tag && S.r.ev100==want);
            assert(valid(&S.r));
            if(i==1 && (z&1)) {
                request_exit();assert(command(R64_EXIT_CONFIRM,R64_EXIT_CONFIRM));
                assert(S.r.used==2 && S.r.schema==DEVELOP_END && valid(&S.r));flush_all();
                break;
            }
        }
        assert(!S.on && !S.back && !r64_roll() && !S.choice && !S.ending);
        assert((z&1)?S.r.used==2:(S.r.used==n && S.r.schema==DEVELOP));
        assert(!memcmp(mock_slot[0],mock_slot[1],R64_RECORD));
        r64_copied(copy_job,job);gfx_r64_refilm(copy_job);
        R64Shot *b=gfx_r64_shot(copy_job);
        assert(b && r31_look(b)==p && b->film==film && b->zone==z);
        fresh();S.known=0;card(TICKS);io_complete(0);
        assert(S.known && !S.back && !S.on && S.r.date_zone==tag);
        plans++;
    }
    assert(plans==3*28*308 && pictures==3*14*(4303+616) && corrupt==3*308*640);
    printf("PASS %u development/stock/gate/zone plans, %u saves, %u bit errors, no stale look or auto-reload.\n",plans,pictures,corrupt);
}
#endif
