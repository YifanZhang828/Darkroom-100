/* SPDX-License-Identifier: GPL-2.0-only */
/* Live Ultra HDR JPEG for GFX100S 2.13. Included by pro_hdr_heif_neon.c.
 *
 * Step 1 runs where stock releases the RAW mapping after rendering a shot.
 * It reduces the green samples of that frame to 1/8 size gain and light pairs, placed
 * with the lens table stock put in the same job. The codes live in a block
 * taken from the stock still pool under the shot's own tag, so they follow
 * the job through a burst and stock frees them with the job.
 *
 * Step 2 runs where stock saves the JPEG of the same tag. It adds the gain
 * JPEG behind the image, inside the allocation stock made for it, and swaps
 * blank XMP padding for the metadata. Image data stays where it was.
 * Every check comes before the first changed byte. A failed check leaves the
 * ordinary JPEG, and the stock writer is called exactly once either way.
 * That call is the last thing step 2 does. The new header and the longer size
 * stay in the job: the camera can leave shooting during the card write, and a
 * later write could then land in Playback's memory. Stock frees this JPEG once
 * the save is reported. Until then it only looks for the end marker at the
 * job's size, which the longer file has too.
 *
 * R6.4 (PRO_R64, r64_gain.c). A single photo of size L or M gets a map of 1/4 size. Where the file has no room for it, step 2
 * makes it again with half the columns and rows, down to 1/64. Where there is no block, or not for long enough, step 1 makes
 * the finished map itself in memory of our own, 1/8 or smaller (gfx_r64_keep), and step 2 only adds it. An ordinary JPEG is
 * what is left when none of that worked, or when the picture is moved in a way that the map can't follow (UHDR_ADAPTER).
 * It is never silent: live_end counts it, also when step 1 never saw the photo, and pro_message.c says it on the screen. */

#ifndef UHDR_LIVE_HOST
#define UHDR_FN(ret, addr, ...) ((ret (*)(__VA_ARGS__))(uptr)(addr))
#include "pro_memory.h"
#include "pro_native_menus.h"
#include "r5_framing.h"
#define uhdr_map      UHDR_FN(u32, 0x02312F18u, u32, u64, u32, u32, u32 *, u32 *)
#define uhdr_unmap    UHDR_FN(u32, 0x02313520u, u32, u32 *)
#define uhdr_block    UHDR_FN(const u8 *, 0x02291B7Cu, const u8 *, u32, u32)
#define uhdr_width    UHDR_FN(u32, 0x012DAED4u, u32, u32)
#define uhdr_height   UHDR_FN(u32, 0x012DB044u, u32, u32)
#define uhdr_jpeg_cap UHDR_FN(u32, 0x012DCA44u, u32, u32, u32)
#define uhdr_stored   UHDR_FN(u32, 0x0129D578u, u32)
#define uhdr_clean    UHDR_FN(void, 0x00059224u, const void *, u32)
#define uhdr_lock     UHDR_FN(i32, 0x012B6834u, u32, i32)      /* 0: ours. The limit is in ms */
#define uhdr_unlock   UHDR_FN(i32, 0x012B6884u, u32)
#endif

enum {
    LIVE_MIB16=0x1000000, LIVE_KIND=0x2b, LIVE_SUB=0x5f, LIVE_JPEG_SUB=0x22, LIVE_PART=0x270, LIVE_OWNER=0x13,
    LIVE_MAGIC=0x32524448, LIVE_PITCH=23616, LIVE_ROWS=8749, LIVE_W=1456, LIVE_H=1092,
    LIVE_GRID=0x1000, LIVE_GRAY=0x320000, LIVE_GAIN=0x500000, LIVE_GAIN_CAP=0x200000,
    LIVE_SAVED=0x700000, LIVE_USED=LIVE_SAVED+0x20000, LIVE_WHITE=12288,
    LIVE_LOCK=0x79, LIVE_WAIT=20, LIVE_WAITS=100     /* in 10 ms: for one piece, and for all pieces of one step */
};

typedef struct {
    u32 magic, job, raw_pa, lit; u8 tag[4]; u32 peak, top, total;
#ifdef PRO_R64
    u32 cells, size, ev, bright;            /* R64Map from peak on */
    u32 kept;                               /* bytes of a finished map outside the pool, or 0 */
#endif
} LiveHead;
/* Two bytes per cell in the very same per-shot allocation. */
_Static_assert(LIVE_GRID+2*LIVE_W*LIVE_H<=LIVE_GRAY && LIVE_GRAY+LIVE_W*LIVE_H<=LIVE_GAIN &&
    LIVE_GAIN+LIVE_GAIN_CAP<=LIVE_SAVED && LIVE_USED<=LIVE_MIB16, "gain map buffers must not overlap");
#ifdef PRO_R64
_Static_assert(__builtin_offsetof(LiveHead,peak)+sizeof(R64Map)==__builtin_offsetof(LiveHead,kept) && sizeof(LiveHead)<=LIVE_GRID &&
    LIVE_GRID==R64_GRID && LIVE_GAIN_CAP<=R64_SAVED-R64_GAIN && LIVE_USED<=R64_WORK, "r64_gain.h has the same block");
#define LIVE_OPEN R64_WORK
#define live_map(h) ((R64Map *)(void *)&(h)->peak)
#else
#define LIVE_OPEN LIVE_USED
#endif

/* The last eight photos. The two steps of a photo run one after the other, in two tasks of stock's. */
volatile ProUhdrLog g_pro_uhdr_log={.magic=0x474f4c55};

static u32 live_now(void) { return *(volatile const u32 *)(uptr)0x0005C104u; }
static void live_time(volatile ProUhdrShot *s, u32 step) { g_pro_uhdr_log.time[s-g_pro_uhdr_log.shot][step]=live_now(); }

static volatile ProUhdrShot *live_shot(u32 tag) {
    u32 n=g_pro_uhdr_log.photos;
    for (u32 i=0;i<8 && i<n;++i) if (g_pro_uhdr_log.shot[(n-1u-i)&7u].tag==tag) return &g_pro_uhdr_log.shot[(n-1u-i)&7u];
    return 0;
}

static volatile ProUhdrShot *live_new(u32 tag) {
    const u32 n=__atomic_fetch_add(&g_pro_uhdr_log.photos,1u,__ATOMIC_ACQ_REL)&7u;
    volatile ProUhdrShot *s=&g_pro_uhdr_log.shot[n];
    for (u32 i=0;i<UHDR_TIMES;++i) g_pro_uhdr_log.time[n][i]=0;
    s->made=s->saved=s->value=s->lit=s->group=s->bytes=0;
    s->tag=tag;
    return s;
}

/* The end of one photo, with or without its map. The message on the screen follows the two counts. */
static void live_end(volatile ProUhdrShot *s, u32 why) {
    s->stop=live_now();
    __atomic_thread_fence(__ATOMIC_RELEASE);
    if (why==UHDR_DARK || why==UHDR_LATE_DARK) ++g_pro_uhdr_log.dark;
    else if (why!=UHDR_DONE) {
        /* One writer (JPEG save). Publish the reason before the notification.
         * Keep the counters and all eight legacy shot records at their offsets. */
        g_pro_uhdr_log.last_skip=why;
#ifdef PRO_R64
        /* Asked here: the last frame of a roll is saved before the roll is over, but its message is drawn after that. */
        if (r64_roll()) ++g_pro_uhdr_log.frames;
#endif
        __atomic_thread_fence(__ATOMIC_RELEASE);
        ++g_pro_uhdr_log.skipped;
    }
}

/* The memory of a photo is ours only while its rows stand in stock's table. Stock removes a row under lock 0x79, and before
 * anyone else can get the place. So every write of ours into a photo's memory is a piece of its own: take the lock, look,
 * write at most 32 KB or one line, write it out of the cache, give the lock back. Nothing waits in between. No stock function
 * that takes this lock waits for anything while it has it, so whatever else our task may hold cannot block it.
 * One change comes without the lock: a memory mode change empties the whole table (0x02293CF8). It writes 0x0399B348 first,
 * and pro_mem_row_there looks at that under the lock. Only a mode change in the middle of one piece is not seen.
 * Each of the two steps of a photo waits at most 1 s for the lock in all, or its many pieces could add up to minutes.
 * What lies below 0x86000000 also needs stock's mark of a photo in work, which keeps Playback's full layout away. */
#ifndef PRO_R64_HOLD_H                                      /* there it is the same */
struct LiveHold { u32 n, low, why, waited; ProMemRow r[2]; };
#endif
#ifndef LIVE_SHARED
#define LIVE_SHARED static
#endif
static u32 live_gone(LiveHold *l) {
    if (l->low && !(*(volatile const u32 *)(uptr)0x01CBF4D8u&0x2008u)) return UHDR_MARK;
    for (u32 i=0;i<l->n;++i) if (!pro_mem_row_there(&l->r[i])) return UHDR_GONE;
    return 0;
}
LIVE_SHARED u32 live_take(LiveHold *l) {
    const u32 from=live_now(), left=l->waited<LIVE_WAITS ? LIVE_WAITS-l->waited : 0;
    if (!left || uhdr_lock(LIVE_LOCK,(i32)(left<LIVE_WAIT ? left : LIVE_WAIT)*10)) return l->why=UHDR_LOCK;
    l->waited+=live_now()-from;
    l->why=live_gone(l);
    if (l->why) uhdr_unlock(LIVE_LOCK);
    return l->why;
}
#ifdef PRO_R64
void gfx_r31_hold_clean(const u8 *p, u32 n) { uhdr_clean(p,n); }
#endif
LIVE_SHARED void live_put(const u8 *p, u32 n) {
    if (n) uhdr_clean(p,n);
    uhdr_unlock(LIVE_LOCK);
}
/* Rows only move down, so a search from the top misses none. */
LIVE_SHARED void live_row(LiveHold *l, const u8 *tag, u32 cls, u32 sub, u64 pa) {
    ProMemRow r={511,(hdr_rd32(tag)&0xffffu)|cls<<16|sub<<24,0,(u32)pa,(u32)(pa>>32)};
    for (u32 n=512;n--;) {
        volatile const u32 *row=(volatile const u32 *)(uptr)(0x0399FBD0u+n*56u);
        if (row[0]==r.id && row[4]==r.pa && row[5]==r.pa_hi) { r.group=row[2]&255u; r.at=n; break; }
    }
    if (pa<0x86000000u) l->low=1;
    l->r[l->n++]=r;
}

/* Ordinary full-frame stills only. Return 0, or the reason to keep stock. */
static u32 live_plain(const u8 *job, u32 *value) {
    static const struct { u16 at; u8 why; } zero[]={{0x935,UHDR_FLAG_935},{0x4171,UHDR_FLAG_4171},
        {0x4197,UHDR_FLAG_4197},{0x4198,UHDR_FLAG_4198}};
    /* 1 for a photo that goes to a computer. Stock tells it the size before the card write (0x02325728). */
    *value=1;
    if (job[0x958]==1) return UHDR_COMPUTER;
    *value=hdr_rd32(job+0xe8c);
    if (*value!=1) return UHDR_SENSOR;
    /* L/M/S are full-angle sizes. In a reduced-size still both size
     * selectors must agree and the aspect must be one of the seven known
     * shapes. Reject other source rectangles, including the 35 mm format.
     * A live custom window can rescale the image inside a full-size file. */
    *value=job[0x8d8];
    if (*value>2u || job[0x8da]>6u || job[0xd46]!=*value || job[0x947]) return UHDR_GEOMETRY;
#ifdef PRO_R64
    /* The same order as in r5_window: a window of the photo's own, then a roll, which has no other crop. */
    if (!*value && !gfx_r64_window(job) && !r64_roll() && !r31_framed(gfx_r64_shot(job))) {
#else
    if (!*value) {
#endif
        u32 v=__atomic_load_n(&g_pro_menu_state.values[PRO_MENU_SURROUND_VIEW],__ATOMIC_ACQUIRE);
        if (v-R5_CROP<3u && r5_full_frame()) return UHDR_GEOMETRY;
    }
    for (u32 i=0;i<sizeof zero/sizeof *zero;++i) if ((*value=job[zero[i].at])!=0) return zero[i].why;
    *value=hdr_rd32(job+0xe64);
    if (*value&(1u<<10)) return UHDR_FLAG_E64;
    *value=job[0x8cc];
    return *value==0x19 || *value==0x1a || *value==0x1d || *value==0x1f || *value==0x20 ? UHDR_DRIVE : 0;
}

static u32 live_job(const u8 *job, u32 *value) {
    /* A mount adapter's distortion moves the picture, and its shape is not in the job's lens table. Stock asks for these two
     * bytes only (0x022AD9C0), so also for a lens with contacts on an H mount adapter. gfx_r64_adapter asks the same before
     * the photo. */
    *value=job[0x5d69];
    if (job[0x5d68] && job[0x5d69]) return UHDR_ADAPTER;
    return live_plain(job,value);
}

/* R6.2. 2.13 asks this same question before scheduling the independent
 * Bayer correction, running it and preparing a possible RAW. Only the
 * JPEG-only fall-through reaches this load. Use the normal correction path
 * before conversion. Never set a RAW file flag, change a descriptor or ask
 * a writer to skip/delete a file. Keep the stock processing-mode and scene
 * checks on either side of the load. RAW and RAW+JPEG branch over it. */
#if defined(__arm__) && !defined(UHDR_LIVE_HOST)
__attribute__((noinline,used))
static u32 live_render_request(const u8 *job) {
    u32 value;
#ifdef PRO_R64
    /* A date and the red glow of 800T go into the same picture (r64_marks.c), with HDR off and on any adapter too. */
    const u32 marks=gfx_r64_marks(job);
#else
    const u32 marks=0;
#endif
    if (job[0xee3]==1 || (!uhdr_menu_enabled() && !marks) || job[0x906] ||
        job[0x8c8] || job[0x8ca] || job[0x959]!=1 ||
        (job[0x8cc]<0x21 || job[0x8cc]>0x24) /* P, S, A, M */ ||
        (job[0xe90]!=1 && job[0xe90]!=0x15) || (marks ? live_plain(job,&value) : live_job(job,&value)))
        return job[0xee3];
    return 1;
}
/* 0x022A6EDC: ldrb r3,[r4,#0xEE3] followed by cmp r3,#1. The
 * original function has already saved LR. The dispatch table uses IP. */
__attribute__((naked)) void gfx_pro_tramp_uhdr_render(void) {
    __asm__ volatile(
        "push {r0,r1,r2,lr}\n"
        "mov r0,r4\n"
        "bl live_render_request\n"
        "mov r3,r0\n"
        "pop {r0,r1,r2,pc}\n");
}
#endif

/* 85 codes per stop in the gain JPEG. The slope here includes the
 * highlight compression for this DR setting. The largest possible ratio
 * is below 342, even for a corrupt right-aligned sample. q fits in 21 bits.
 * Normalising via bit 31 also covers ratios above 16 without a negative
 * shift. DR100 is exactly the former computation. */
static u32 live_code(u32 net, u32 white8, u32 slope128) {
    u32 q=net*4096u/white8;               /* net < 8*65536 */
    if (q<=4096u) return 0;
    u32 e=31u-(u32)__builtin_clz(q), f=((q<<(31u-e))>>16)-32768u;   /* Q15 fraction */
    u32 log=((e-12u)<<15)+f+((f*(32768u-f)>>15)*11240u>>15);
    u32 code=(log*slope128+(1u<<21))>>22;
    return code>255u ? 255u : code;
}

/* Stock distortion factor in 16.16. Knots are uniform in squared radius. */
#ifndef PRO_R64                                             /* r64_marks.c has the one that is true at this time */
static i32 live_lens(const u8 *job, u32 r2) {
    u32 t=(u32)((u64)(r2>>4)*31119u>>16), i=t>>16;
    if (i>29u) return (i32)hdr_rd32(job+0x3814+30*4);
    i32 a=(i32)hdr_rd32(job+0x3814+i*4), b=(i32)hdr_rd32(job+0x3818+i*4);
    return a+(((b-a)*(i32)((t&65535u)>>2))>>14);
}
#endif

typedef struct { u32 black, floor, white8, lit, slope128, shift, highest, total; } LiveLevel;

/* Eight neighbouring cells. Two of the eight rows, every green in them. */
__attribute__((noinline))
static void live_cells(const u8 *row, i32 sx, i32 dx, u16 *out, LiveLevel *v) {
    const u16 *line=(const u16 *)(const void *)(row+5828*2);
    /* The minimum legitimate black sum is 7800. The largest half
     * step is 256. Subtract once per group rather than adding it per
     * cell. Every value in [threshold,black] still rounds to zero. */
    u32 shift=v->shift, threshold=v->black-(1u<<(shift-1u));
    u32 highest=v->highest, total=v->total;
    for (u16 *end=out+8;out!=end;++out,sx+=dx) {
        const u16 *a=line+((sx>>16)&~1), *b=a+3*LIVE_PITCH/2;
#if defined(__arm__) && defined(__clang__)
        /* Keep row B as a base register. Otherwise -Os materialises
         * four separate offsets over 64 KiB for its halfword reads. */
        __asm__("" : "+r"(b));
#endif
        u32 sum=(u32)a[0]+a[2]+a[4]+a[6]+b[1]+b[3]+b[5]+b[7], code=0;
        /* Low byte reproduces the original highlight code. High byte
         * holds 1 plus relative light. Reserve zero for missing data. */
        u32 light=192u;
        if (sum>v->floor) {
            code=live_code(sum-v->black,v->white8,v->slope128);
            v->lit+=code!=0u;
        } else {
            light=(sum>threshold ? sum-threshold : 0u)>>shift;
        }
        if (sum>highest) highest=sum;
        total+=light;
        *out=(u16)(((light+1u)<<8)|code);
    }
    v->highest=highest;
    v->total=total;
}

static i32 live_edge(i32 v) {
    return v<-(5828<<16) ? -(5828<<16) : v>(5828<<16) ? 5828<<16 : v;
}

/* The black level stock took from this frame, chosen as at 0x02321EB0. Both the RAW and these
 * words are on the 16-bit scale at every depth. Stock moves them down by two bits only for a
 * 14-bit file (0x022983D0, 0x02321EFC). Returns the sum of the four, or 0 for an odd one. */
static u32 live_black(const u8 *job, u32 *value) {
    u32 sum=0;
    for (u32 i=0;i<4;++i) {
        i32 w=(i32)hdr_rd32(job+0xed0+i*4);
        u32 v=job[0xd45] ? ((u32)(w>0 ? w : 0)+256u)>>9 : uhdr_stored(0x1fc35u+i*2u);
        if (v<3900u || v>4400u) { *value=i<<16|v; return 0; }
        sum+=v;
    }
    return sum;
}

/* Most 14-bit paths still store a 16-bit plane. Never infer the
 * alignment from the depth flag alone. A right-aligned plane may have
 * shadow references below the full-scale pedestal, or (e.g. a bright
 * snow field) an exact 0x3fff ceiling on several different sampled rows.
 * Avoid labelling hot pixels or a single line as a right-aligned capture.
 * Any value above that ceiling rules it out, including on the last row.
 * A low-contrast frame in the ambiguous range keeps the stock scale. */
static u32 live_scale14(const u8 *raw, LiveHold *hold, LiveLevel *v) {
    u32 near=0, low=0, varied=0, highest=0, clipped=0, cliprows=0, lowrows=0;
    for (u32 y=0;y<24;++y) {
        u32 why=live_take(hold);
        if (why) return why;
        const u16 *line=(const u16 *)(const void *)(raw+(y*364u+182u)*LIVE_PITCH);
        u32 lo=low, hi=clipped;
        for (u32 x=0;x<32;++x) {
            u32 p=line[182u+x*364u];
            if (p>highest) highest=p;
            near+=p>=800u && p<=1408u;
            low+=p>=800u && p<=2560u;
            clipped+=p==16383u;
            varied+=(p&3u)!=0;
        }
        live_put(0,0);
        if (highest>16383u) return 0;
        cliprows+=clipped!=hi;
        lowrows+=low!=lo;
    }
    if (!highest) return UHDR_BLACK;
    if (varied>=16u && ((near>=8u && lowrows>=2u) ||
            (low>=32u && lowrows>=3u) || (clipped>=16u && cliprows>=3u))) {
        v->black=(v->black+2u)>>2;
        v->white8>>=2;
    }
    return 0;
}

static u32 live_grid(const u8 *job, const u8 *raw, u8 *grid, LiveHold *hold, u32 *why, u32 *value, LiveHead *ready) {
    u16 *out=(u16 *)(void *)grid;
    LiveLevel v;
    *why=UHDR_BLACK;
    v.black=live_black(job,value)*2u;     /* eight samples */
    if (!v.black) return 0;
    /* 2.13 puts the resolved DR here. At identical ISO, shutter and
     * aperture the sensor headroom in DR200/400 is one/two stops higher.
     * Move the onset, and compress the longer range to the same ~5x peak:
     * slope128 = round(85*128*log2(5)/(log2(5)+stops)). This avoids simply
     * adding gain to the brightest tones or lifting everything. Never alter
     * the exposure, SDR scan, AUTO setting, RAW file or black level.
     * The earlier DR800 extension marks both bytes of this frame only
     * after AE used 300. File metadata may still read DR400. A currently
     * selected menu value or a lone marker is insufficient evidence. */
    u32 dr=job[0xe1c], stops=dr==2 ? 1u : dr==3 ? 2u :
        (dr==4 && job[0x401d]==4) ? 3u : 0u;
#ifdef PRO_R64
    /* At the highest ISO stock multiplies the RAW after us, by this many percent. White comes sooner then. */
    for (u32 more=hdr_rd32(job+0x4150);stops<3u && more-200u<=12600u;more/=2u) ++stops;
#endif
    v.white8=(8u*LIVE_WHITE)>>stops;
    v.slope128=stops==1 ? 7605u : stops==2 ? 5845u : stops==3 ? 4747u : 10880u;
    if (job[0xe90]==0x15 && job[0x906]!=1 && (*why=live_scale14(raw,hold,&v))) return 0;
    v.floor=v.black+v.white8;
    v.lit=v.highest=v.total=0;
    v.shift=(u32)__builtin_ctz(v.white8)-6u; /* white8=192 * 2^shift (4..9) */
#ifdef PRO_R64
    const R64Lens lens=gfx_r64_lens(job);
    if (lens.step && !lens.scale) { *why=UHDR_LENS; *value=lens.step[0]; return 0; }
    /* A single photo gets a map at a quarter, and one with a crop a map of the crop. */
    _Static_assert(sizeof(LiveLevel)==sizeof(R64Level), "the same numbers");
    const u32 cols=gfx_r64_cells(job);
    if (cols || !grid) {
        R64Level *const at=(R64Level *)(void *)&v;
        const u32 no=grid ? gfx_r64_grid(job,raw,grid,cols,at,hold,live_map(ready)) : gfx_r64_keep(job,raw,at,hold,&ready->bright);
        *why=no ? no : UHDR_MADE;
        return ready->bright;
    }
#endif
#ifndef PRO_R64
    for (u32 i=0;i<31;++i) {
        i32 d=(i32)hdr_rd32(job+0x3814+i*4)-65536;
        if (d<-9830 || d>9830) { *why=UHDR_LENS; *value=(u32)d+65536u; return 0; }
    }
    /* Stock scales the corrected image so 0.6 of the half diagonal stays. */
    i32 mid=live_lens(job,19079424u);
#endif
    for (i32 gy=0;gy<LIVE_H;++gy) {
        if ((*why=live_take(hold))!=0) return 0;
        i32 y=8*gy+4-4368, x=4-5824, sx=0, sy=0;
        for (i32 node=0;node<=LIVE_W;node+=8,x+=64) {
#ifdef PRO_R64
            i32 m=gfx_r64_stretch(&lens,x,y);
#else
            i32 m=65536+(live_lens(job,(u32)(x*x+y*y))-mid)*65536/mid;
#endif
            i32 nx=live_edge(x*m), ny=y*m;
            if (node) {
                i32 cy=(((sy>>1)+(ny>>1))>>16)+4368+6-4;
                cy=cy<0 ? 0 : cy>8740 ? 8740 : cy&~1;
                live_cells(raw+(u32)(cy+2)*LIVE_PITCH,sx,(nx-sx)>>3,out,&v);
                out+=8;
            }
            sx=nx; sy=ny;
        }
        live_put((const u8 *)(out-LIVE_W),2u*LIVE_W);
    }
    *why=v.highest ? UHDR_MADE : UHDR_BLACK;
    u32 net=v.highest>v.black ? v.highest-v.black : 0u;
    ready->peak=net>v.white8 ? live_code(net,v.white8,v.slope128) : 0u;
    ready->top=net>v.white8 ? 192u : (net+(1u<<(v.shift-1u)))>>v.shift;
    ready->total=v.total;
    return v.lit;
}

/* Accept only the corrected plane. At 107 rows + 88 pixels an
 * uncorrected JPEG job can still contain another shot. */
static const u8 *live_first_row(const u8 *job, const u8 *raw, u32 *value) {
    u32 va=(u32)(uptr)raw, pa=hdr_rd32(job+0x40), base=hdr_rd32(job+0x48);
    *value=pa-base;
    if (!raw || pa<base || pa-base!=71u*LIVE_PITCH ||
        hdr_rd32(job+0x44)!=hdr_rd32(job+0x4c) ||
        (!job[0x906] && (hdr_rd32(job+0x50)!=LIVE_ROWS*LIVE_PITCH || hdr_rd32(job+0x64)))) return 0;
    const u32 off=va&0xffffffu, add=off==(base&0xffffffu) ? pa-base : 0;
    if ((!add && off!=(pa&0xffffffu)) || va>0xffffffffu-LIVE_ROWS*LIVE_PITCH-add) return 0;
    return raw+add;
}

/* Returns UHDR_MADE, or why there are no codes. */
static u32 live_produce(const u8 *job, const u8 *raw, u32 *value, u32 *lits) {
    const u8 *tag=job+0x2c;
    const u32 why_job=live_job(job,value);
    if (why_job) return why_job;
    raw=live_first_row(job,raw,value);
    u32 depth=job[0xe90], lit=0, why=UHDR_LOW;
    ProMemBlock b;
    ProMemWindow w;
    /* job+0x38: the RAW's memory group, 0 to 3. Stock takes the next one for each photo. */
    u32 group=hdr_rd32(job+0x38);
    if (!raw || ((uptr)raw&1u)) return UHDR_ROW;
    *value=group;
    if (group>3u) return UHDR_GROUP;
    if ((*value=hdr_rd32(job+0x54))!=LIVE_PITCH ||
        (*value=hdr_rd32(job+0x58))!=11664u*2u ||
        (*value=hdr_rd32(job+0x5c))!=LIVE_ROWS ||
        (*value=hdr_rd32(job+0x60))!=0x50000001u)
        return UHDR_SHAPE;
    *value=depth;
    if (depth!=1 && depth!=0x15) return UHDR_DEPTH;
#ifdef PRO_R64
    /* The 25 / 50 MP encoders will stage a complete scan in this photo's
     * one block. Its compact gain map fits the existing compact path.
     * Fields are the same even if this photo ends up staying L. */
    if (r31_status(gfx_r64_shot(job)) == R31_ASK) {
        LiveHold hold = {0};
        LiveHead h;
        if (!group) live_row(&hold,tag,0x1b,1,hdr_rd32(job+0x48));
        *lits = live_grid(job,raw,0,&hold,&why,value,&h);
        return why;
    }
#endif
    /* A second render of one shot replaces the first. */
    *value=*(volatile const u32 *)(uptr)0x039A6D3Cu;           /* rows in stock's table */
    if (!pro_mem_shot_take(PRO_MEM_UHDR,tag,LIVE_SUB,&b)) why=UHDR_NO_BLOCK;
    /* A low RAW has no window of stock's. pro_mem_shot_take then asks for a low block. Without one the photo stays ordinary. */
    else if (hdr_rd32(job+0x4c) || hdr_rd32(job+0x48)>=0x86000000u || (*value=(u32)b.pa)<0x86000000u) {
      why=UHDR_NO_WINDOW;
      if (pro_mem_open(PRO_MEM_UHDR,&b,LIVE_OPEN,LIVE_OWNER,&w)) {
        u8 *p=(u8 *)(uptr)w.va;
        /* A low RAW that stock took away in the meantime gives no highlights. */
        LiveHold hold={0};
        live_row(&hold,tag,LIVE_KIND,LIVE_SUB,b.pa);
        if (!group) live_row(&hold,tag,0x1b,1,hdr_rd32(job+0x48));
        LiveHead h;
#ifdef PRO_R64
        h.cells=h.size=h.bright=h.kept=0;
#endif
        lit=live_grid(job,raw,p+LIVE_GRID,&hold,&why,value,&h);
        if (why==UHDR_MADE) {
#ifdef PRO_R64
            h.ev=gfx_r64_ev(job);
#endif
            h.magic=LIVE_MAGIC; h.job=(u32)(uptr)job;
            h.raw_pa=hdr_rd32(job+0x40); h.lit=lit;
            hdr_copy(h.tag,tag,4);
            const u32 gone=live_take(&hold);
            if (gone) { lit=0; why=gone; }
            else {
                hdr_copy(p,(const u8 *)&h,sizeof(h));
                live_put(p,sizeof(h));
            }
        }
        pro_mem_close(PRO_MEM_UHDR,&b,LIVE_OPEN,&w);
      }
    }
    if (why!=UHDR_MADE) pro_mem_shot_give(PRO_MEM_UHDR,tag,LIVE_SUB);
#ifdef PRO_R64
    /* No memory in stock's pool, or it was taken away: a smaller map in memory of our own. */
    if (why>=UHDR_NO_BLOCK && why<=UHDR_LOCK) {
        LiveHold hold={0};
        LiveHead h;
        u32 no, more;
        if (!group) live_row(&hold,tag,0x1b,1,hdr_rd32(job+0x48));
        lit=live_grid(job,raw,0,&hold,&no,&more,&h);
        if (no==UHDR_MADE) why=no; else lit=0;
    }
#endif
    *lits=lit;
    return why;
}

/* 0x0230471C. r1 is &job->raw.va, or 4 when stock no longer owns the RAW. */
u32 gfx_pro_tramp_uhdr_raw_release(u32 handle, u32 *slot) {
    const u32 on=uhdr_menu_enabled();
    if ((uptr)slot>0x10000u && !((uptr)slot&3u)) {
      const u8 *job=(const u8 *)slot-0x3c;
#ifdef PRO_R64
      gfx_r64_forget(job);
      R64Shot *note = gfx_r64_shot(job);
      if (r31_status(note) == R31_STAGED) {
          pro_mem_shot_give(PRO_MEM_UHDR,job+0x2c,LIVE_SUB);
          r31_set_status(note,R31_ASK);
      }
#endif
      u32 tag=hdr_rd32(job+0x2c), value=0, lit=0, n;
      volatile ProUhdrShot *s=live_shot(tag);           /* a second render of one shot replaces the first */
      if (!on) {
        /* Single photos all have the same tag. One without a JPEG (RAW only) must not speak for this one. */
        if (s && !s->saved) s->tag=~0u;
      } else {
        if (!s || s->saved) s=live_new(tag);
        s->group=hdr_rd32(job+0x38);
        s->bytes=0;
        live_time(s,UHDR_T_RAW);
        n=live_produce(job,(const u8 *)(uptr)*slot,&value,&lit);
        live_time(s,UHDR_T_MADE);
        s->value=value; s->lit=lit; s->made=n;
      }
#ifdef PRO_R64
      if (r31_status(note) == R31_ASK && !job[0x8d8] && !job[0x8da] && !job[0x8ca] &&
          job[0x906] != 1u && !live_plain(job,&value) && !gfx_r64_window(job)) {
          ProMemBlock stage;
          if (pro_mem_shot_take(PRO_MEM_UHDR,job+0x2c,LIVE_SUB,&stage)) r31_set_status(note,R31_STAGED);
      }
#endif
    }
    return uhdr_unmap(handle,slot);
}

/* Full field of view only: L, M and S of the seven still aspect ratios.
 * The 35 mm crop (9552x6368) and unknown sizes stay ordinary. */
static int live_size(u32 w, u32 h) {
    return (w==11648 && h<=8736) || (w==8256 && h<=6192) || (w==4000 && h<=3000) ||
           (h==8736 && w<11648) || (h==6192 && w<8256) || (h==3000 && w<4000) ||
           (w==2992 && h==2992);
}

static u32 live_sof(const u8 *j) {        /* header already validated */
    for (u32 o=2;;) {
        if (j[o+1]==0xff) { ++o; continue; }
        if (j[o+1]>=0xc0 && j[o+1]<=0xc2)
            return ((u32)j[o+7]<<24)|((u32)j[o+8]<<16)|((u32)j[o+5]<<8)|j[o+6];
        o+=2u+(((u32)j[o+2]<<8)|j[o+3]);
    }
}

static u32 live_late(u32 gone) { return gone==UHDR_MARK ? UHDR_LATE_MARK : gone==UHDR_LOCK ? UHDR_LATE_LOCK : UHDR_LATE_GONE; }

/* The codes of the part of the grid that a JPEG of w x h shows. Returns columns << 16 | rows, or 0 and why. */
static u32 live_codes(u32 w, u32 h, u8 *work, LiveHold *hold, volatile ProUhdrShot *s, u32 *why, const LiveHead *head) {
    u32 gone;
    u32 gw=LIVE_W, gh=LIVE_H;
    if (w*3u>=h*4u) gh=(LIVE_W*h+w/2)/w; else gw=(LIVE_H*w+h/2)/h;
    /* The crop is centred, so an odd remainder falls between two cells. */
    u32 ox=LIVE_W-gw, oy=LIVE_H-gh;
    /* A crop changes only one dimension. The offset is horizontal,
     * vertical or zero. Half cells are averaged in each channel. */
    u32 offset=(ox&1u)+(oy&1u)*LIVE_W, uncropped=!(ox|oy);
    const u16 *crop=(const u16 *)(const void *)(work+LIVE_GRID)+(oy/2)*LIVE_W+ox/2;
    const u16 *src=crop;
    u8 *gray=work+LIVE_GRAY, *out=gray;
    u32 peak=head->peak, top=head->top, total=head->total;
    /* Full frames have the exact statistics from step 1. Recalculate
     * after a crop so a lamp outside it cannot suppress the darker tones. */
    if (!uncropped) {
        peak=top=total=0;
        for (u32 y=0;y<gh;++y,src+=LIVE_W) {
            if ((gone=live_take(hold))!=0) { *why=live_late(gone); return 0; }
            for (u32 k=0;k<gw;++k) {
                u32 a=src[k], b=src[k+offset];
                if ((a>>8)-1u>=193u || (b>>8)-1u>=193u) {
                    live_put(out,k);
                    *why=UHDR_LATE_HEAD;
                    return 0;
                }
                u32 l=((a>>8)+(b>>8)-1u)>>1;
                u32 v=((u8)a+(u8)b+1u)>>1;
                if (v>peak) peak=v;
                if (l>top) top=l;
                total+=l;
                out[k]=(u8)v;
            }
            live_put(out,gw);
            out+=gw;
        }
    }
    /* Keep exact codes at and above 0.40 EV. Below that, use only the
     * remaining range for light above the local frame mean. Protect near-
     * flat scenes and leave black unchanged. No extra gain for flat black. */
    u32 knee=192u, slope=0;
    if (peak<34u && top>2u) {
        knee=(total+gw*gh/2u)/(gw*gh);
        if (knee<top/3u) knee=top/3u;
        if (knee<2u) knee=2u;
        if (top>knee) {
            u32 width=top-knee;
            if (width<top/3u) width=top/3u;
            if (width<12u) width=12u;
            u32 extra=34u-peak;
            if (extra>top-2u) extra=top-2u;
            slope=(extra<<12)/width;
        }
    }
    if (__BYTE_ORDER__==__ORDER_LITTLE_ENDIAN__ && uncropped && !slope &&
            !(((__UINTPTR_TYPE__)src | (__UINTPTR_TYPE__)out)&3u)) {
        /* Two pairs per iteration, in little-endian order on this CPU.
         * The high bytes must each be 1..193. Put each into a separate
         * 16-bit lane. An underflow sets bit 15 or 31. A borrow into
         * the other lane can occur only if the first one already failed.
         * Keep any failure until the end of this row, before encoding.
         * The original JPEG is still untouched. */
        _Static_assert(LIVE_W%4==0, "whole four-cell groups");
        for (u32 y=0;y<gh;++y,src+=LIVE_W,out+=LIVE_W) {
            if ((gone=live_take(hold))!=0) { *why=live_late(gone); return 0; }
            u32 bad=0;
            for (u32 k=0;k<LIVE_W;k+=4) {
                u32 a,b;
                __builtin_memcpy(&a,__builtin_assume_aligned(src+k,4),4);
                __builtin_memcpy(&b,__builtin_assume_aligned(src+k+2,4),4);
                u32 lo=(a>>8)&0xff00ffu, hi=(b>>8)&0xff00ffu;
                bad|=(lo-0x10001u)|(hi-0x10001u)|(0xc100c1u-lo)|(0xc100c1u-hi);
                u32 packed=(u8)a|((a>>8)&0xff00u)|((u32)(u8)b<<16)|((b&0xff0000u)<<8);
                __builtin_memcpy(__builtin_assume_aligned(out+k,4),&packed,4);
            }
            live_put(out,LIVE_W);
            if (bad&0x80008000u) { *why=UHDR_LATE_HEAD; return 0; }
        }
    } else if (uncropped) {
        /* A single plane, no resampling. Keep the failure check even
         * when every gain in the frame is unity. */
        for (u32 y=0;y<gh;++y,src+=LIVE_W,out+=LIVE_W) {
            if ((gone=live_take(hold))!=0) { *why=live_late(gone); return 0; }
            u32 bad=0;
            for (u32 k=0;k<LIVE_W;++k) {
                u32 a=src[k], l=(a>>8)-1u;
                bad|=l|(192u-l);
                u32 d=l>knee ? l-knee : 0u;
                out[k]=(u8)(a+((d*slope+2048u)>>12));
            }
            live_put(out,LIVE_W);
            if (bad>>31) { *why=UHDR_LATE_HEAD; return 0; }
        }
    } else if (slope) {
        src=crop; out=gray;
        for (u32 y=0;y<gh;++y,src+=LIVE_W,out+=gw) {
            if ((gone=live_take(hold))!=0) { *why=live_late(gone); return 0; }
            for (u32 k=0;k<gw;++k) {
                u32 a=src[k]>>8, b=src[k+offset]>>8;
                if (a-1u>=193u || b-1u>=193u) {
                    live_put(out,k);
                    *why=UHDR_LATE_HEAD;
                    return 0;
                }
                u32 l=(a+b-1u)>>1, d=l>knee ? l-knee : 0u;
                out[k]=(u8)(out[k]+((d*slope+2048u)>>12));
            }
            live_put(out,gw);
        }
    }
    live_time(s,UHDR_T_GRAY);
    if ((gone=live_gone(hold))!=0) { *why=live_late(gone); return 0; }
    *why=UHDR_LATE_ENCODE;
    return gw<<16|gh;
}

/* Returns the new length, or 0 with the JPEG untouched and why. hold: the blocks of j and work. */
static u32 live_package(u8 *j, u32 len, u32 room, u32 expect, u8 *work, UhdrXmp *x, LiveHold *hold, volatile ProUhdrShot *s, u32 *why, LiveHead *head) {
    u32 gone;
    *why=UHDR_LATE_HEADER;
    if (len<65536u || j[0]!=255 || j[1]!=216 || j[len-2]!=255 || j[len-1]!=217 ||
        !uhdr_jpeg_header(j,len,0,0,0,x) || !x->end) return 0;
    u32 wh=live_sof(j), w=wh>>16, h=wh&65535u;
    *why=UHDR_LATE_FORMAT;
#ifdef PRO_R64
    if (expect == (5824u<<16 | 4368u)) {
        if (wh != expect || !head->kept || head->size != expect) return 0;
    } else
#endif
    if (!live_size(w,h) || (expect && wh!=expect)) return 0;
    u32 max=3u<<16, dry=0x7fffffffu, cells, glen;
    u8 *gain=work+LIVE_GAIN, *old=work+LIVE_SAVED;
#ifdef PRO_R64
    max=(head->ev*65536u+50u)/100u;                         /* each film has its own headroom */
    const u32 most=room>1024u ? room-1024u : 0u;            /* the rest is for its XMP */
    if (head->cells) {
        if (wh!=head->size) return 0;                       /* the cells are for another picture */
        live_time(s,UHDR_T_GRAY);
        *why=UHDR_LATE_ROOM;
        if (head->kept) {
            gain=work; old=gfx_r64_kept_head();
            glen=head->kept;
            if (glen>most) glen=gfx_r64_means(gain,glen,&head->cells,old,most,hold);
        } else {
            gain=work+R64_GAIN; old=work+R64_SAVED;
            glen=gfx_r64_gain(work,live_map(head),most,hold,why);
        }
        cells=head->cells;
    } else
#endif
    {
        cells=live_codes(w,h,work,hold,s,why,head);
        if (!cells) return 0;
#ifdef PRO_R64
        if (gfx_r64_tone(work+LIVE_GRAY,(cells>>16)*(cells&65535u),head->ev,hold)) { *why=live_late(hold->why); return 0; }
        *why=UHDR_LATE_ROOM;
        glen=gfx_r64_fit(work+LIVE_GRAY,&cells,gain,most<LIVE_GAIN_CAP ? most : LIVE_GAIN_CAP,hold);
#else
        glen=uhdr_encode_gray(work+LIVE_GRAY,(int)(cells>>16),(int)(cells&65535u),gain,LIVE_GAIN_CAP,1,hold,0,0);
#endif
    }
    if (!glen) { if (hold->why) *why=live_late(hold->why); return 0; }
    const UltraHdrGainMapMeta meta={.gain_max_q16=(i32)max,.gamma_q16=1<<16,
        .hdr_cap_max_q16=(i32)max,.gm_w=(u16)(cells>>16),.gm_h=(u16)cells,.hdr_pixel_count=1};
    live_time(s,UHDR_T_JPEG);
    u32 full=emit_iso21496_app2(0,emit_gm_xmp(0,glen,dry,&meta),dry,&meta,0);
    *why=UHDR_LATE_ROOM;
    if (full>room) return 0;
    *why=UHDR_LATE_XMP;
    /* Blank packet padding pays for the description and both APP2 segments. */
    u32 grow=emit_pri_description(0,0,dry,full), app2=36+90, marker=x->marker, end=x->end;
    const u8 *t=uhdr_find(j+x->close,end-x->close,"<?xpacket end=");
    if (!t) return 0;
    u32 trail=(u32)(t-j), pad=trail;
    while (pad>x->close && (j[pad-1]==' ' || j[pad-1]=='\n' || j[pad-1]=='\r' || j[pad-1]=='\t')) --pad;
    if (trail-pad<grow+app2) return 0;

    if ((gone=live_take(hold))!=0) { *why=live_late(gone); return 0; }
    hdr_copy(old,j+marker,end-marker);
    u32 p=append_bytes(j,len,len+room,gain,2);
    p=emit_gm_xmp(j,p,len+room,&meta);
    p=emit_iso21496_app2(j,p,len+room,&meta,0);
    uhdr_clean(old,end-marker);
    live_put(j+len,p-len);
    *why=UHDR_LATE_ROOM;
    for (u32 at=2,n,was;at<glen && p<=len+room;at+=n) {
        n=glen-at<0x8000u ? glen-at : 0x8000u;
        if ((gone=live_take(hold))!=0) { *why=live_late(gone); return 0; }
        was=p;
        p=append_bytes(j,p,len+room,gain+at,n);
        live_put(j+was,p-was);
    }
    live_time(s,UHDR_T_TAIL);
    if (p!=len+full) return 0;                            /* only bytes behind the image changed */

    if ((gone=live_take(hold))!=0) { *why=live_late(gone); return 0; }
    u32 cut=end-app2, tail=end-trail, body=pad-x->close, o=x->close;
    put_be16(j+marker+2,(u16)(cut-marker-2));
    o=emit_pri_description(j,o,cut,full);
    hdr_copy(j+o,old+(x->close-marker),body);
    for (o+=body;o<cut-tail;++o) { j[o]=' '; __asm__ volatile("" ::: "memory"); }
    hdr_copy(j+o,old+(trail-marker),tail);
    o=emit_iso21496_app2(j,cut,end,&meta,1);
    emit_mpf_app2(j,o,end,len,full,len-(o+8));
    live_put(j+marker,end-marker);
    live_time(s,UHDR_T_HEAD);
    *why=UHDR_DONE;
    return p;
}

/* Returns the new length, or 0 and why. Stock keeps the finished JPEG in one of two parts of the job: 0 after CLARITY,
 * whose block is 0x22, and 1 for a photo without it, straight from the first conversion, whose block is 0x21.
 * Camera, 22 December 2026: a photo with CLARITY +5 was part 0, one with CLARITY 0 part 1. */
#ifdef PRO_R64
static u32 live_add(u8 *job, u32 part, volatile ProUhdrShot *s, u32 *why, u32 *value, const R64Kept *kept) {
#else
enum { kept };
static u32 live_add(u8 *job, u32 part, volatile ProUhdrShot *s, u32 *why, u32 *value) {
#endif
    u8 *at=job+part*LIVE_PART;
    const u8 *tag=job+0x2c;
    ProMemBlock b, jb={0};
    ProMemWindow w={0,0}, jw={0,0};
    u32 added=0;
    /* 0x906, 0x959, 0x53F4 and 0x3FD4 are set on every real shot. They pick
     * the open mode, directory creation and a diagnostic, not JPEG bytes. */
    *why=UHDR_LATE_JOB;
    if (live_job(job,value) || (*value=job[0x8ca])!=0) return 0;
    *why=UHDR_LATE_PART;
    *value=hdr_rd32(at+UHDR_JOB_NEXT)|hdr_rd32(at+UHDR_JOB_NEXT+4)|hdr_rd32(at+UHDR_JOB_NEXT+8);
    if (*value) return 0;
    *why=UHDR_LATE_BLOCK;
    if (!kept && !pro_mem_shot_find(tag,LIVE_SUB,&b)) return 0;
    const u8 *stock=uhdr_block(tag,LIVE_KIND,LIVE_JPEG_SUB-part);
    u32 len=hdr_rd32(at+UHDR_JOB_SIZE), cap=uhdr_jpeg_cap(job[0xd46],job[0x8e1],job[0x8da]);
    /* Compare the actual JPEG SOF with the stock 2.13 size table for
     * the reduced modes before changing any JPEG bytes. The full-size
     * path retains its aspect check for the stock export variants. */
    u32 expect=0;
    if (job[0x8d8]) {
        u32 size=job[0x8d8], shape=job[0x8da];
        if (size>2 || shape>6) { *why=UHDR_LATE_FORMAT; return 0; }
        expect=(uhdr_width(size,shape)<<16)|uhdr_height(size,shape);
#ifdef PRO_R64
        const u32 cut=gfx_r64_wide_height(job,0);           /* gfx_r64_cut has been there */
        if (cut) expect=(expect&0xffff0000u)|cut;
#endif
        if (!expect) { *why=UHDR_LATE_FORMAT; return 0; }
    }
#ifdef PRO_R64
    const R64Shot *shot = gfx_r64_shot(job);
    if (r31_status(shot) == R31_REDUCED) expect = r31_fine(shot) ? 8256u<<16 | 6192u : 5824u<<16 | 4368u;
#endif
    UhdrXmp x={0};
    *why=UHDR_LATE_JPEG;
    *value=hdr_rd32(at+UHDR_JOB_SOURCE);
    if (!stock || hdr_rd32(stock+8)!=*value || hdr_rd32(stock+12)!=hdr_rd32(at+UHDR_JOB_SOURCE+4)) return 0;
    jb.pa=*(const u64 *)(const void *)(stock+8);
    /* A JPEG below 0x86000000 has no window of stock's. Ours must not need one either then, because stock skips its
     * mapper reset when a mode change meets an open window. Stock can also take that place away at any time. */
    const u32 low=jb.pa<0x86000000u;
    LiveHold hold={0};
    live_row(&hold,tag,LIVE_KIND,LIVE_JPEG_SUB-part,jb.pa);
    if (!kept) live_row(&hold,tag,LIVE_KIND,LIVE_SUB,b.pa);
    *why=UHDR_LATE_LOW;
    if (!kept && low && b.pa>=0x86000000u) return 0;
    const u32 gone=live_gone(&hold);
    if (gone) { *why=live_late(gone); return 0; }
    *why=UHDR_LATE_SIZE;
    *value=len;
    if (cap>0x5000000u || len>=cap) return 0;
    *why=UHDR_LATE_WINDOW;
    if (!kept && !pro_mem_open(PRO_MEM_UHDR,&b,LIVE_OPEN,LIVE_OWNER,&w)) return 0;
    u8 *work=(u8 *)(uptr)w.va;
    LiveHead h;
#ifdef PRO_R64
    if (kept) {
        work=(u8 *)(uptr)kept->at;
        hdr_copy((u8 *)&h.peak,(const u8 *)&kept->map,sizeof(kept->map));
        h.kept=kept->len;
        /* Only a committed full-field reduction may relabel the compact
         * map of the L source. Native M must still match its own map. */
        if (r31_status(shot)==R31_REDUCED && h.size==(11648u<<16|8736u)) h.size=expect;
    } else
#endif
    hdr_copy((u8 *)&h,work,sizeof(h));
    u32 room=cap-len, span;
    if (room>LIVE_GAIN_CAP) room=LIVE_GAIN_CAP;
    span=(len+room+LIVE_MIB16-1u)&~(LIVE_MIB16-1u);
    jb.size=span;
    *why=UHDR_LATE_HEAD;
    u32 most=LIVE_W*LIVE_H;
#ifdef PRO_R64
    if (h.cells) most=(h.cells>>16)*(h.cells&65535u);
    if (h.ev-100u>200u || h.cells>>16>R64_CELLS || (h.cells&65535u)>R64_CELL_ROWS) most=0;
#endif
    if (kept || (h.magic==LIVE_MAGIC && h.job==(u32)(uptr)job && h.lit<=most && most &&
        h.peak<=255u && h.top<=192u && h.total<=h.top*most && hdr_rd32(h.tag)==hdr_rd32(tag))) {
        *why=UHDR_LATE_JPEG_WINDOW;
        if (pro_mem_open(PRO_MEM_UHDR,&jb,span,LIVE_OWNER,&jw)) {
            live_time(s,UHDR_T_OPEN);
            /* The stock cache loop compares signed addresses. */
            *why=UHDR_LATE_SPAN;
            if (!((jw.va^(jw.va+span))>>31)) added=live_package((u8 *)(uptr)jw.va,len,room,expect,work,&x,&hold,s,why,&h);
        }
    }
    if (added) hdr_wr32(at+UHDR_JOB_SIZE,added);
    pro_mem_close(PRO_MEM_UHDR,&jb,span,&jw);
    pro_mem_close(PRO_MEM_UHDR,&b,LIVE_OPEN,&w);
    return added;
}

#ifdef PRO_R64
static u32 s_left[8];           /* how long each JPEG was when stock got it: the same photo again, or another one with its tag */
#endif
static u32 live_save(u8 *job, u32 part, u8 *media, u8 *status) {
    /* A RAW conversion in Playback (0x02304BEC). It has the tag of single photos, and so has the line of one saved as RAW only. */
    if (job[0x935]) return uhdr_stock_save(job,part,media,status);
    volatile ProUhdrShot *s=live_shot(hdr_rd32(job+0x2c));
    ProMemBlock b;
    /* In a long burst the record of a waiting photo can be gone. Its codes are not. After a card error stock
     * saves the same photo once more, and then nothing is left to do. */
#ifdef PRO_R64
    const R64Kept *const kept=gfx_r64_kept(job);
    if ((!s || s->saved) && (kept || pro_mem_shot_find(job+0x2c,LIVE_SUB,&b))) {
#else
    if ((!s || s->saved) && pro_mem_shot_find(job+0x2c,LIVE_SUB,&b)) {
#endif
        s=live_new(hdr_rd32(job+0x2c));
        s->made=UHDR_MADE;
    }
#ifdef PRO_R64
    /* A still that never came through step 1, or whose record is gone. Its RAW is gone too, so it stays ordinary. That is said. */
    else if ((!s || (s->saved && s_left[s-g_pro_uhdr_log.shot]!=hdr_rd32(job+part*LIVE_PART+UHDR_JOB_SIZE))) &&
             job[0x8cc]-0x21u<4u && uhdr_menu_enabled()) {
        s=live_new(hdr_rd32(job+0x2c));
        s->made=UHDR_LATE_JOB;
    }
#endif
    if (s && !s->saved) {
        u32 why=s->made, value=s->value;
        if (why==UHDR_MADE) {
            live_time(s,UHDR_T_SAVE);
#ifdef PRO_R64
            s->bytes=live_add(job,part,s,&why,&value,kept);
#else
            s->bytes=live_add(job,part,s,&why,&value);
#endif
            s->value=value;
            pro_mem_shot_give(PRO_MEM_UHDR,job+0x2c,LIVE_SUB);
        }
        s->saved=why;
        live_end(s,why);
    }
#ifdef PRO_R64
    if (s) s_left[s-g_pro_uhdr_log.shot]=hdr_rd32(job+part*LIVE_PART+UHDR_JOB_SIZE);
    gfx_r64_drop(kept);
#endif
    return uhdr_stock_save(job,part,media,status);   /* nothing of ours is open or left to do */
}
