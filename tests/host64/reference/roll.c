/* SPDX-License-Identifier: GPL-2.0-only */
#include "gfx_roll.h"

#define ROLL_MAGIC 0x34364c52u /* RL64 */
#define ROLL_SCHEMA 4u
_Static_assert(sizeof(gfx_roll)==GFX_ROLL_BYTES, "roll record layout");
static const struct { uint32_t contrast,ev100; } hdr[]={
#include "contrast.inc"
};
_Static_assert(sizeof(hdr)/sizeof(*hdr)==62, "tone curve table");
uint32_t gfx_hdr_target(unsigned film) {return film<=61?hdr[film].ev100:0;}
uint32_t gfx_contrast(unsigned film) {return film<=61?hdr[film].contrast:0;}
uint32_t gfx_roll_bytes(void) {return GFX_ROLL_BYTES;}
static const uint8_t medium_counts[]={0,0,16,12,10,9,8};
static const uint8_t formats[][2]={{0,0},{3,2},{4,3},{1,1},{7,6},{4,3},{3,2}};
static const uint8_t stock[]={
#include "stock.inc"
};
_Static_assert(sizeof(stock)==62, "stock ID range includes the empty slot");
uint32_t gfx_stock_mask(unsigned film) {return film<=61?stock[film]:0;}
unsigned gfx_medium_count(unsigned f) {return f<=GFX_69?medium_counts[f]:0;}
const char *gfx_format_name(unsigned f) {
    static const char *const n[]={"未装卷","135 · 35 mm","120 · 6×4.5","120 · 6×6","120 · 6×7","120 · 6×8","120 · 6×9"};
    return f<=GFX_69?n[f]:"未知画幅";
}
const char *gfx_roll_reason(unsigned code) {
    static const char *const messages[]={
        "已保存","卷记录损坏，暂停拍摄","请先拍完整卷","此风格暂无已核实的原卷规格","这款胶片不支持该画幅",
        "请选择 24 或 36 张","卷长与胶片不匹配","请恢复装卷时的拍摄模式","正在保存，请稍候",
        "请先装卷","与当前曝光不符","写入结果待核对，暂不计数","记录序号已用完","整卷已拍完，可以回看","参数无效"};
    return code<=GFX_BAD_INPUT?messages[code]:"未知状态";
}

/* CRC-32/ISO-HDLC over a defined little-endian wire layout. Detect accidental
 * damage, never treat this as security or a substitute for transactional I/O. */
static void serialise(const gfx_roll *r,uint8_t *b) {
    const uint32_t w[]={r->magic,r->schema,r->revision,r->serial,r->film,r->format,r->capacity,
                        r->used,r->mode,r->token,r->pending,r->grain.model,r->grain.code_x100,
                        r->grain.radius_x100,r->grain.chroma_pct,r->hdr_ev100,r->contrast_ppm,r->date_mode,r->date_version,r->crc};
    for(unsigned j=0;j<GFX_ROLL_BYTES/4u;j++)
        for(unsigned i=0;i<4;i++) b[j*4+i]=(uint8_t)(w[j]>>(8*i));
}
static uint32_t checksum(const gfx_roll *r) {
    uint8_t b[GFX_ROLL_BYTES];
    serialise(r,b);
    uint32_t c=UINT32_MAX;
    for(unsigned i=0;i<GFX_ROLL_BYTES-4u;i++) {
        c^=b[i];
        for(unsigned j=0;j<8;j++) c=(c>>1)^((0u-(c&1u))&0xedb88320u);
    }
    return ~c;
}
static int seal(gfx_roll *r) {
    r->revision++;
    r->crc=checksum(r);
    return GFX_OK;
}
static int permitted(unsigned film,unsigned format,unsigned length) {
    unsigned mask=gfx_stock_mask(film);
    if(!mask) return GFX_BAD_FILM;
    if(format==GFX_135) {
        if(!(mask&3u)) return GFX_BAD_FORMAT;
        if(!length&&(mask&3u)==3u) return GFX_CHOOSE_LENGTH;
        return ((length==24&&(mask&GFX_24))||(length==36&&(mask&GFX_36)))?GFX_OK:GFX_BAD_LENGTH;
    }
    if(format<GFX_645||format>GFX_69||!(mask&GFX_120)) return GFX_BAD_FORMAT;
    return length==medium_counts[format]?GFX_OK:GFX_BAD_LENGTH;
}
unsigned gfx_roll_state(const gfx_roll *r) {
    if(!r||r->magic!=ROLL_MAGIC||r->schema!=ROLL_SCHEMA||!r->revision||
       r->crc!=checksum(r)) return GFX_DAMAGED;
    if(!r->serial) {
        return (r->revision==1&&!r->film&&!r->format&&!r->capacity&&!r->used&&
                !r->mode&&!r->token&&!r->pending&&!r->grain.model&&!r->grain.code_x100&&
                !r->grain.radius_x100&&!r->grain.chroma_pct&&!r->hdr_ev100&&!r->contrast_ppm&&
                !r->date_mode&&!r->date_version)?GFX_EMPTY:GFX_DAMAGED;
    }
    if(r->date_mode>GFX_DATE_GMT||r->date_version!=(r->date_mode?1u:0u)) return GFX_DAMAGED;
    gfx_grain expected;
    if(r->hdr_ev100<100||r->hdr_ev100>300||r->hdr_ev100!=gfx_hdr_target(r->film)||
       r->contrast_ppm!=gfx_contrast(r->film)) return GFX_DAMAGED;
    if(!gfx_grain_get(r->film,&expected)||r->grain.model!=expected.model||
       r->grain.code_x100!=expected.code_x100||r->grain.radius_x100!=expected.radius_x100||
       r->grain.chroma_pct!=expected.chroma_pct) return GFX_DAMAGED;
    if(permitted(r->film,r->format,r->capacity)!=GFX_OK||
       r->mode<GFX_P||r->mode>GFX_M||r->pending>1||r->used>r->capacity||
       (r->pending&&r->used==r->capacity)||r->token<r->used+r->pending||
       r->serial>=r->revision||r->token>=r->revision) return GFX_DAMAGED;
    if(r->pending) return GFX_WRITING;
    return r->used==r->capacity?GFX_COMPLETE:GFX_LOADED;
}
int gfx_roll_init(gfx_roll *r) {
    if(!r) return GFX_BAD_INPUT;
    *r=(gfx_roll){.magic=ROLL_MAGIC,.schema=ROLL_SCHEMA};
    return seal(r);
}
int gfx_roll_write(const gfx_roll *r,uint8_t *b,unsigned n) {
    if(!b||n!=GFX_ROLL_BYTES) return GFX_BAD_INPUT;
    if(!gfx_roll_state(r)) return GFX_BAD_ROLL;
    serialise(r,b);
    return GFX_OK;
}
int gfx_roll_read(gfx_roll *r,const uint8_t *b,unsigned n) {
    if(!r||!b||n!=GFX_ROLL_BYTES) return GFX_BAD_INPUT;
    uint32_t w[GFX_ROLL_BYTES/4u]={0};
    for(unsigned j=0;j<GFX_ROLL_BYTES/4u;j++)
        for(unsigned i=0;i<4;i++) w[j]|=(uint32_t)b[j*4+i]<<(8*i);
    gfx_roll t={w[0],w[1],w[2],w[3],w[4],w[5],w[6],w[7],w[8],w[9],w[10],
                {w[11],w[12],w[13],w[14]},w[15],w[16],w[17],w[18],w[19]};
    if(!gfx_roll_state(&t)) return GFX_BAD_ROLL;
    *r=t;
    return GFX_OK;
}

int gfx_roll_allowed(const gfx_roll *r,unsigned gate) {
    if(!gate||gate>GFX_GATE_LAST) return 0;
    if(gate==GFX_GATE_SLEEP) return 1;
    unsigned s=gfx_roll_state(r);
    if(s==GFX_DAMAGED) return 0;
    if(s==GFX_EMPTY||s==GFX_COMPLETE) return 1;
    if(gate==GFX_GATE_LIVE) return 1;
    return s==GFX_LOADED&&
           (gate==GFX_GATE_SHUTTER||gate==GFX_GATE_EV||gate==GFX_GATE_FOCUS);
}
int gfx_roll_load(gfx_roll *r,unsigned film,unsigned format,unsigned length,unsigned mode) {
    return gfx_roll_load_ex(r,film,format,length,mode,GFX_DATE_OFF);
}
int gfx_roll_load_ex(gfx_roll *r,unsigned film,unsigned format,unsigned length,unsigned mode,
                     unsigned date_mode) {
    unsigned s=gfx_roll_state(r);
    if(s==GFX_DAMAGED) return GFX_BAD_ROLL;
    if(s!=GFX_EMPTY&&s!=GFX_COMPLETE) return GFX_LOCKED;
    if(mode<GFX_P||mode>GFX_M) return GFX_WRONG_MODE;
    if(date_mode>GFX_DATE_GMT) return GFX_BAD_INPUT;
    unsigned mask=gfx_stock_mask(film);
    /* Automatic lengths only where no choice is possible. */
    if(!length) {
        if(format!=GFX_135) length=gfx_medium_count(format);
        else if((mask&3u)==GFX_36) length=36;
        else if((mask&3u)==GFX_24) length=24;
    }
    int error=permitted(film,format,length);
    if(error) return error;
    if(r->serial==UINT32_MAX||r->revision>=UINT32_MAX-2u*length) return GFX_LIMIT;
    if(!gfx_grain_get(film,&r->grain)) return GFX_BAD_FILM;
    r->date_mode=date_mode;
    r->date_version=date_mode?1u:0u;
    r->hdr_ev100=gfx_hdr_target(film);r->contrast_ppm=gfx_contrast(film);
    r->serial++;
    r->film=film;r->format=format;r->capacity=length;r->mode=mode;
    r->used=0;r->token=0;r->pending=0;
    return seal(r);
}
int gfx_roll_reserve(gfx_roll *r,unsigned serial,unsigned mode) {
    switch(gfx_roll_state(r)) {
    case GFX_LOADED: break;
    case GFX_WRITING: return GFX_BUSY_ROLL;
    case GFX_COMPLETE: return GFX_ROLL_FULL;
    case GFX_EMPTY: return GFX_NO_ROLL;
    default: return GFX_BAD_ROLL;
    }
    if(r->serial!=serial) return GFX_WRONG_FRAME;
    if(r->mode!=mode) return GFX_WRONG_MODE;
    if(r->token==UINT32_MAX||r->revision>=UINT32_MAX-1u) return GFX_LIMIT;
    r->pending=1;
    r->token++;
    return seal(r);
}
int gfx_roll_settle(gfx_roll *r,unsigned serial,unsigned token,unsigned status) {
    unsigned s=gfx_roll_state(r);
    if(s==GFX_DAMAGED) return GFX_BAD_ROLL;
    if(s!=GFX_WRITING||r->serial!=serial||r->token!=token) return GFX_WRONG_FRAME;
    if(status==GFX_AMBIGUOUS) return GFX_RECONCILE;
    if(status!=GFX_DURABLE&&status!=GFX_NOT_SAVED) return GFX_BAD_INPUT;
    if(r->revision==UINT32_MAX) return GFX_LIMIT;
    if(status==GFX_DURABLE) r->used++;
    r->pending=0;
    return seal(r);
}
int gfx_roll_record_film(const gfx_roll *r,unsigned serial,unsigned token) {
    return gfx_roll_state(r)==GFX_WRITING&&r->serial==serial&&r->token==token?(int)r->film:0;
}
int gfx_roll_neutral(const gfx_roll *r) {
    unsigned s=gfx_roll_state(r);
    return s!=GFX_EMPTY&&s!=GFX_COMPLETE;
}
unsigned gfx_roll_dial(const gfx_roll *r,gfx_dial *dial,unsigned context,unsigned event,int detents) {
    if(context==GFX_MOVIE) return GFX_PASS;
    unsigned s=gfx_roll_state(r);
    if(s==GFX_EMPTY||s==GFX_COMPLETE)
        return gfx_dial_event(dial,context,event,detents);
    if(!dial||s!=GFX_LOADED||context!=GFX_STILL_JPEG) return GFX_BLOCKED;
    /* Preserve the third press position. The user can see why it is locked.
       Never change the saved digital crop here. Roll capture ignores it. */
    if(event==GFX_TURN&&dial->role==GFX_ZOOM) return GFX_BLOCKED;
    return gfx_dial_event(dial,context,event,detents);
}

static int source_ok(uint32_t w,uint32_t h) {
    return w>=16&&w<=16384&&h>=16&&h<=16384&&w*h<=120000000u;
}
static int frame(unsigned f,uint32_t w,uint32_t h,int demo35,gm_crop *out) {
    if(!out||!f||f>GFX_69||!source_ok(w,h)) return GM_ARGUMENT;
    unsigned portrait=h>w;
    unsigned a=portrait?h:w,b=portrait?w:h;
    unsigned x=formats[f][0],y=formats[f][1];
    if(demo35) {
        /* 36x24 mm window in a 43.8x32.9 mm reference rectangle. */
        a=a*360u/438u;
        b=b*240u/329u;
    }
    unsigned k=(a/x<b/y?a/x:b/y)&(demo35?~3u:~1u);
    if(!k) return GM_GEOMETRY;
    unsigned width=k*(portrait?y:x),height=k*(portrait?x:y);
    *out=(gm_crop){(w-width)/2u,(h-height)/2u,width,height};
    return GM_OK;
}
int gfx_roll_demo(unsigned f,uint32_t w,uint32_t h,gm_crop *out) {
    return frame(f,w,h,f==GFX_135,out);
}
int gfx_roll_rect(const gfx_roll *r,unsigned native35,unsigned large,
                  uint32_t w,uint32_t h,gm_crop *out) {
    unsigned s=gfx_roll_state(r);
    if(s!=GFX_LOADED&&s!=GFX_WRITING) return GM_BAD_STATE;
    if(!out||!source_ok(w,h)||native35>1||large>1) return GM_ARGUMENT;
    unsigned a=h>w?h:w,b=h>w?w:h;
    if(r->format==GFX_135) {
        /* Do not take the regular full-width 3:2 frame for native 35mm.
           Native dimensions can be rounded to a JPEG MCU. */
        if(!native35||!large||a*2u>b*3u+32u||b*3u>a*2u+32u) return GM_MISMATCH;
        *out=(gm_crop){0,0,w,h};
        return GM_OK;
    }
    if(native35||a*3u!=b*4u) return GM_MISMATCH;
    return frame(r->format,w,h,0,out);
}
