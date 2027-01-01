/* SPDX-License-Identifier: GPL-2.0-only */
static void display_tests(void) {
    for(unsigned on=0;on<2;on++) for(unsigned panel=0;panel<3;panel++) {
        desk_reset(); owner[IN_PANEL]=INPUT[IN_PANEL]=(uint8_t)panel;
        if(on) assert(desk_begin(5,6,12,1));
        uint32_t original=r64_roll();
        for(unsigned n=0;n<20;n++) {
            assert(desk_sleep() && s_dark==DARK && !INPUT[IN_PANEL] && INPUT[IN_NO_LIGHT]);
            uint32_t e[3]={EV_TOUCH,0,0};
            assert(!screens(e,0) && !e[0] && gfx_r64_dark());
            e[0]=EV_EYE; assert(!screens(e,0) && !e[0] && mock_eye && gfx_r64_dark());
            e[0]=EV_EYE; assert(!screens(e,RELEASE) && !e[0] && !mock_eye && gfx_r64_dark());
            if(n%2) {
                assert(desk_half() && !desk_half());
            } else {
                e[0]=EV_PLAY; assert(!screens(e,0) && !e[0] && s_dark==LIT);
                e[0]=EV_PLAY; assert(!screens(e,RELEASE) && !e[0]);
                desk_accept();
            }
            assert(INPUT[IN_PANEL]==panel && !INPUT[IN_NO_LIGHT] && !gfx_r64_dark());
            assert(!ordinary && !transfers && !mock_current_shot && r64_roll()==original);
            assert(desk_play()==!on);
        }
        assert(mock_eye_events==40);
    }
    desk_reset();
    INPUT[IN_MONITOR]=1; assert(!desk_sleep() && S.say==R64_SAY_HDMI);
    INPUT[IN_MONITOR]=0; mock_movie=1; assert(!desk_sleep());
    mock_movie=0; MENU_OPEN=1; assert(!desk_sleep());
    MENU_OPEN=0; mock_awake=0; assert(!desk_sleep());
    mock_awake=1; INPUT[IN_ECO]=1; assert(!desk_sleep());
    puts("PASS 120 LCD/EVF dark-wake cycles, eye, touch, half and PLAY, no exposure. HDMI, ECO, menu, sleep and movie exclusions.");
}
static void meter_tests(void) {
    const unsigned expected[4]={0,3,1,2};
    for(unsigned row=0;row<4;row++) {
        desk_reset();
        assert(desk_meter(row) && desk_dial(0)==2 && desk_dial(0)==3);
        for(unsigned i=1;i<=9;i++) {
            assert(desk_dial(1)==3 && desk_value(35)==(i>=9));
            assert(desk_value(36)==(i==9?1:expected[row]));
            assert(desk_value(37)==expected[row] && desk_value(39)==(i>=9));
            assert(desk_shutter(1)==1);
        }
        assert(!desk_meter(0) && desk_face(1) && desk_value(35)==2 && !desk_meter(3));
        assert(desk_face(0) && desk_value(35)==1 && desk_value(39));
        assert(desk_begin(5,1,2,4) && !desk_value(35) && desk_value(36)==expected[row]);
        assert(desk_leave(R64_EXIT_REQUEST) && desk_leave(R64_EXIT_CONFIRM) && desk_value(35));
        assert(desk_dial(-1)==3 && desk_value(36)==expected[row] && desk_meter(1));
    }
    puts("PASS desk metering, four originals, face priority, 36 releases and roll entry/exit.");
}
static void dial_tests(void) {
    static const unsigned zooms[]={100,110,120,125,130,140,150,160,180,200,206,225,250,300,400};
    for(unsigned size=0;size<3;size++) for(unsigned direction=0;direction<2;direction++) {
        int up=direction?-1:1; desk_reset(); dial_reversed=direction;
        assert(desk_config(size,1) && gfx_r64_wide());
        assert(desk_value(12)==1 && desk_dial(0)==2 && desk_dial(0)==3);
        for(unsigned n=0;n<=12+size;n++) {
            assert(desk_value(11)==zooms[n] && !(gfx_r64_frame()%16u));
            assert(INPUT[IN_CLARITY]==(n?0:3));
            if(n) assert(gfx_r64_frame()<=FULL && gfx_r64_frame()>=2912);
            assert(desk_dial(up)==3);
        }
        assert(desk_value(11)==zooms[12+size] && desk_dial(0)==1 && desk_dial(0)==2 && desk_dial(0)==3);
        assert(desk_value(11)==zooms[12+size]);
        for(unsigned n=12+size;n;n--) { assert(desk_dial(-up)==3); assert(desk_value(11)==zooms[n-1]); }
        assert(desk_dial(-up)==3 && desk_value(11)==100);
        dial_locked=1; assert(!desk_dial(up) && !s_step);
        dial_locked=0; mock_exposing=1; assert(desk_dial(up)==3 && !s_step);
        mock_exposing=0; INPUT[IN_35MM]=1; assert(desk_dial(up)==3 && !s_step && S.say==R64_SAY_CROP_35);
        INPUT[IN_35MM]=0; assert(desk_dial(up)==3 && s_step==1);
        assert(desk_begin(5,1,2,4) && !gfx_r64_wide() && !gfx_r64_zoom100() && gfx_r64_frame()==9552);
        const unsigned before=desk_value(12);
        assert(before<3 && !desk_config(0,0) && !desk_play());
        for(unsigned j=0;j<8;j++) {
            assert(desk_dial(0)==(j%2 ? before : 3-before));
            assert(!desk_dial(up) && !desk_dial(-up) && !gfx_r64_gear());
            assert(gfx_r64_frame()==9552 && s_step==1 && !gfx_r64_zoom100());
        }
        assert(desk_leave(R64_EXIT_REQUEST) && desk_leave(R64_EXIT_CONFIRM) && desk_play());
        assert(gfx_r64_wide() && desk_value(11)==110 && desk_value(15)==size);
        for(int32_t w=120;w<=4096;w++) {
            int32_t up0,down,y=0,h=(w*9+8)/16;
            reach(size,w,&up0,&down);
            int h0=h; narrow(w,&y,&h);
            assert(y>=0 && y+h<=h0 && !(h%2) && up0+down-h>=0 && up0+down-h<=1);
            int32_t error=h*k_cut[size].width-w*8*k_cut[size].rows;
            assert(error>=-2*k_cut[size].width && error<=k_cut[size].width);
        }
    }
    puts("PASS dial F/ISO/crop/return, 13/14/15 stops both directions, 135 width, lock and restore, 11931 mask widths.");
}
static void render_tests(void) {
    unsigned total=0;
    for(unsigned z=1;z<R64_DATE_CHOICES;z++) for(unsigned season=0;season<2;season++) {
        memcpy(date_input,season?"2026:07:31 21:58:00":"2026:01:31 21:58:00",20);
        memcpy(date_input+20,"+08:00",7);
        const char *txt=desk_stamp(z);
        unsigned w=mask_width(); assert(w<1232 && w>1100);
        for(unsigned mono=0;mono<2;mono++) {
            const uint8_t *m=desk_mask(mono);
            for(unsigned i=0;i<DATE_CHARS;i++) {
                unsigned max=0;
                const unsigned a=k_start[i]*64/160 + 16;
                for(unsigned y=0;y<96;y++) for(unsigned x=a;x<a+36 && x<w;x++) {
                    if(m[y*w+x]>max) max=m[y*w+x];
                }
                if(txt[i] && txt[i]!=' ') assert(max>210);
            }
            for(unsigned x=0;x<w;x++) assert(!m[x] && !m[95*w+x]);
            ++total;
        }
    }
    printf("PASS %u actual emitted masks, 3 and 4 letters in color/monochrome, bright strokes within bounds.\n",total);
}
static void custom_date_tests(void) {
    desk_reset();
    memcpy(date_input,"2026:01:31 21:58:00",20);
    memcpy(date_input+20,"+08:00",7);
    assert(!desk_style(30,0,0) && !desk_style(0,10,0) && !desk_style(0,0,3));
    assert(desk_sleep() && !desk_style(0,3,1) && desk_half());
    assert(!strcmp(desk_stamp(13u | 1u<<8 | 2u<<17),"2026/01/31 15:58 CEST"));
    assert(mask_width()==1266 && desk_mask(0));
    assert(!strcmp(desk_stamp(12u | 6u<<8 | 3u<<13 | 1u<<17),"31/01 13:58"));
    assert(!strcmp(desk_stamp(2u | 27u<<8 | 5u<<13 | 2u<<17),"21:58"));
    assert(!desk_stamp(0)[0] && !mask_width() && !desk_stamp(13u | 31u<<8)[0]);
    unsigned count=0;
    for(unsigned dst=0;dst<3;dst++) for(unsigned info=0;info<10;info++)
    for(unsigned pattern=0;pattern<30;pattern++,count++) {
        unsigned style=pattern|info<<5|dst<<9;
        assert(desk_style(pattern,info,dst) && desk_begin(5,6,13,1));
        assert(desk_value(32)==style && desk_value(21)==(style?9u:6u));
        assert(!desk_style(0,0,0) && desk_value(32)==style && !desk_play());
        assert(desk_stamp(desk_value(6) | desk_value(32)<<8)[0]);
        unsigned w=mask_width();
        assert(w>210 && w<=1266);
        const uint8_t *m=desk_mask(count&1u);
        unsigned ink=0;
        for(unsigned y=0;y<96;y++) {
            assert(!m[y*w] && !m[(y+1)*w-1u]);
            for(unsigned x=0;x<w;x++) ink+=m[y*w+x]>180;
        }
        assert(ink>100);
        assert(desk_shutter(1)==2 && desk_value(1)==1 && desk_value(32)==style);
        assert(desk_leave(R64_EXIT_REQUEST) && desk_leave(R64_EXIT_CONFIRM));
        assert(desk_play() && !desk_value(32) && desk_value(21)==(style?10u:5u));
    }
    assert(count==900);
    assert(desk_begin(5,6,0,1) && !desk_value(32) && desk_value(21)==4);
    puts("PASS 900 desktop date settings, variable mask width, locked menus and confirmed exit. Date OFF has no style.");
}
static void single_tests(void) {
    desk_reset();
    assert(desk_detail(4,0) && desk_plan(1,0,0,3));
    assert(desk_normal(2) && desk_value(33) && desk_value(34)==3 && !desk_value(9));
    assert(!desk_value(27) && !desk_value(30) && desk_value(31)==1);
    assert(!desk_detail(3,0) && desk_plan(1,0,0,0));
    /* Load while using Portra. The visible treatment takes precedence. */
    assert(desk_begin(8,8,13,1) && !desk_value(33) && !desk_normal(1));
    assert(!desk_value(27) && !desk_value(30) && desk_value(31)==1);
    assert(desk_leave(R64_EXIT_REQUEST) && desk_leave(R64_EXIT_CONFIRM));
    assert(!desk_value(0) && desk_value(33) && !desk_value(9) && desk_play());
    /* Switch to digital. Restored owner values can now enter a roll. */
    assert(desk_normal(1) && !desk_value(33) && desk_value(9)==3);
    assert(desk_value(27)==3 && desk_value(30)==4 && !desk_value(31));
    assert(desk_begin(8,8,13,1) && desk_value(27)==3 && desk_value(30)==4 && !desk_value(31));
    assert(desk_leave(R64_EXIT_REQUEST) && desk_leave(R64_EXIT_CONFIRM));
    puts("PASS single-film treatment and personal roll settings survive explicit load, exit and switching.");
}
static void new31(void) {
    desk_reset();
    assert(desk_plan(2,0,45,2) && desk_value(25)==36 && desk_value(26)==102);
    assert(desk_dial(0)==2 && desk_dial(0)==3);
    assert(desk_dial(1)==3 && desk_value(25)==40);
    assert(desk_dial(1)==3 && desk_value(25)==50 && desk_value(13)==8288 && desk_value(26)==52);
    assert(desk_plan(4,0,45,3) && desk_dial(1)==3 && desk_value(25)==50);
    assert(desk_plan(2,3,45,1) && !desk_value(25) && desk_value(24)==3);
    assert(!desk_config(0,1));
    assert(desk_begin(5,8,12,1) && desk_value(24)==0 && desk_value(27)==1 && desk_value(28)==3);
    assert(desk_value(6)==12 && desk_value(2)==4 && desk_value(5)==205);
    assert(!desk_plan(0,1,0,0) && !desk_play());
    assert(desk_ei(12,1)==400 && desk_ei(12,3)==3200 && !desk_ei(1,2));
    for(unsigned i=0;i<4;i++) assert(!desk_play() && desk_shutter(1)==2);
    assert(desk_play() && desk_value(24)==3 && !desk_value(28));
    assert(desk_plan(2,0,0,2) && desk_value(26)==102 && !desk_value(25));
    assert(desk_begin(8,7,1,2) && desk_value(2)==6 && desk_value(28)==2);
    assert(desk_leave(R64_EXIT_REQUEST) && desk_leave(R64_EXIT_CONFIRM));
    assert(!desk_value(0) && !desk_value(28));
    puts("PASS V3.1 desk prime, source MP floor, EI, wide gates, treatment and size priority.");
}
int main(void) {
    new31(); single_tests();
    display_tests(); meter_tests(); dial_tests(); render_tests(); custom_date_tests();
    desk_reset();
    for(unsigned i=0;i<3;i++) {
        assert(desk_begin(5,6,2,1) && !desk_play() && !desk_begin(3,1,0,1));
        assert(!desk_shutter(0) && !desk_value(1) && !desk_play());
        for(unsigned n=0;n<8;n++) assert(!desk_play() && desk_shutter(1)==2 && desk_value(1)==n+1);
        assert(desk_play() && !desk_value(0) && desk_value(9)==3 && desk_value(10)==i+1);
    }
    puts("PASS desk engine, three consecutive rolls with a failed save on each.");
    return 0;
}
