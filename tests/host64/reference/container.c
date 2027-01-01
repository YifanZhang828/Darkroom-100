/* Minimal additive container for our single-scan host fixtures.
 * The original image is split immediately before SOS. Do not rewrite
 * EXIF, ICC, MakerNote, thumbnails, the SOS header or the entropy stream.
 * Existing XMP/MPF and ambiguous inputs are never merged.
 */
#include "internal.h"

#define XMP "http://ns.adobe.com/xap/1.0/"
#define ISO "urn:iso:std:iso:ts:21496:-1"
#define GM_NS "http://ns.adobe.com/hdr-gain-map/1.0/"
#define RDF "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
#define CON "http://ns.google.com/photos/1.0/container/"
#define OPEN "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\"><rdf:RDF xmlns:rdf=\"" RDF "\">" \
             "<rdf:Description rdf:about=\"\" xmlns:hdrgm=\"" GM_NS "\" hdrgm:Version=\"1.0\""
#define CLOSE "</rdf:RDF></x:xmpmeta>"
#define ITEM "<rdf:li rdf:parseType=\"Resource\"><Container:Item Item:Mime=\"image/jpeg\" Item:Semantic=\""
static const char dir_a[]=XMP "\0" OPEN " xmlns:Container=\"" CON "\" xmlns:Item=\"" CON "item/\">"
    "<Container:Directory><rdf:Seq>" ITEM "Primary\"/></rdf:li>"
    ITEM "GainMap\" Item:Length=\"";
static const char dir_b[]="\"/></rdf:li></rdf:Seq></Container:Directory></rdf:Description>" CLOSE;
static const char gm_start[]=XMP "\0" OPEN
    " hdrgm:GainMapMin=\"0\" hdrgm:GainMapMax=\"";
static const char gm_middle[]="\" hdrgm:Gamma=\"1\""
    " hdrgm:OffsetSDR=\"0\" hdrgm:OffsetHDR=\"0\" hdrgm:HDRCapacityMin=\"0\""
    " hdrgm:HDRCapacityMax=\"";
static const char gm_end[]="\" hdrgm:BaseRenditionIsHDR=\"False\"/>" CLOSE;

static int starts(const uint8_t *p,size_t n,const char *str,size_t m) {
    if(n<m) return 0;
    for(size_t i=0;i<m;++i) if(p[i]!=(uint8_t)str[i]) return 0;
    return 1;
}
#define PREFIX(p,n,s) starts((p),(n),(s),sizeof(s)-1)

/* The caller supplies a complete, already trusted single-scan base.
   These bounds and table checks reject accidental corruption before
   publication. They do not replace full entropy decoding. */
static int quantizers(const uint8_t *p,size_t len,unsigned *ids) {
    if(!len||len%65) return 0;
    while(len) {
        unsigned table=*p++;
        if(table>3) return 0;
        for(unsigned k=0;k<64;k++) if(!p[k]) return 0;
        *ids|=1u<<table;p+=64;len-=65;
    }
    return 1;
}
static int code_tables(const uint8_t *p,size_t len,unsigned *dc,unsigned *ac) {
    if(!len) return 0;
    while(len) {
        if(len<17) return 0;
        unsigned table=*p++,n=0,space=1;
        if(table&0xec) return 0;
        for(unsigned k=0;k<16;k++) {
            space*=2;
            if(p[k]>=space) return 0; /* overflow or all-ones code */
            space-=p[k];n+=p[k];
        }
        p+=16;len-=17;
        if(!n||n>256||n>len) return 0;
        if(table&16) {
            for(unsigned k=0;k<n;k++) {
                unsigned bits=p[k]&15u;
                if(bits>10||(!bits&&p[k]!=0&&p[k]!=240)) return 0;
            }
            *ac|=1u<<(table&3u);
        }else{
            for(unsigned k=0;k<n;k++) if(p[k]>11) return 0;
            *dc|=1u<<table;
        }
        p+=n;len-=n;
    }
    return 1;
}
int gm_read_base(const uint8_t *d,size_t n,gm_base *out) {
    if(!out||n<4||gm_wraps(d,n)||n>UINT32_MAX-GM_TAIL||
       gm_u16(d)!=0xffd8||gm_u16(d+n-2)!=0xffd9) return GM_JPEG;
    size_t p=2;
    unsigned sof=0,qt=0,dc=0,ac=0,required=0,restart=0,segments=0;
    unsigned names[3]={0,0,0},conflict=0;
    out->w=out->h=0;out->insert=0;
    while(n-p>=4) {
        const size_t start=p;
        if(d[p++]!=0xff||++segments>512) return GM_JPEG;
        while(p<n&&d[p]==0xff) ++p;
        if(n-p<3) return GM_JPEG;
        uint8_t tag=d[p++];
        if(tag==0||tag==1||(tag>=0xd0&&tag<=0xd9)) return GM_JPEG;
        const size_t len=gm_u16(d+p);
        if(len<2||len>n-p) return GM_JPEG;
        const uint8_t *data=d+p+2;
        size_t z=len-2;p+=len;
        if(tag==0xe1&&(PREFIX(data,z,XMP)||PREFIX(data,z,"http://ns.adobe.com/xmp/extension/")))
            conflict=1;
        if(tag==0xe2&&(PREFIX(data,z,"MPF\0")||PREFIX(data,z,ISO))) conflict=1;
        if(tag==0xc0) {
            if(sof||z!=15||data[0]!=8||data[5]!=3) return GM_JPEG;
            out->h=gm_u16(data+1);out->w=gm_u16(data+3);
            if(!out->w||!out->h) return GM_JPEG;
            unsigned blocks=0;
            for(unsigned k=0;k<3;k++) {
                unsigned hv=data[7+3*k],u=hv>>4,v=hv&15u,table=data[8+3*k];
                if(!u||!v||u>4||v>4||table>3) return GM_JPEG;
                blocks+=u*v;names[k]=data[6+3*k];required|=1u<<table;
            }
            if(blocks>10||names[0]==names[1]||names[1]==names[2]||names[2]==names[0])
                return GM_JPEG;
            sof=1;
        }else if(tag==0xdb) {
            if(!quantizers(data,z,&qt)) return GM_JPEG;
        }else if(tag==0xc4) {
            if(!code_tables(data,z,&dc,&ac)) return GM_JPEG;
        }else if(tag==0xdd) {
            if(z!=2) return GM_JPEG;
            restart=gm_u16(data);
        }else if(tag==0xda) {
            if(!sof||(qt&required)!=required||z!=10||data[0]!=3||data[7]||data[8]!=63||data[9]||
               n-p<3) return GM_JPEG;
            unsigned used=0;
            for(unsigned k=0;k<3;k++) {
                unsigned name=data[1+2*k],sel=data[2+2*k];
                if(!(dc&(1u<<(sel>>4)))||!(ac&(1u<<(sel&15u)))) return GM_JPEG;
                for(unsigned i=0;i<3;i++) if(names[i]==name) used|=1u<<i;
            }
            if(used!=7) return GM_JPEG;
            out->insert=start;
            unsigned next_restart=0;
            int entropy=0;
            while(p<n) {
                if(d[p++]!=0xff) {entropy=1;continue;}
                while(p<n&&d[p]==0xff) ++p;
                if(p==n) return GM_JPEG;
                unsigned v=d[p++];
                if(v==0) {entropy=1;continue;}
                if(v>=0xd0&&v<=0xd7) {
                    if(!entropy||!restart||v!=0xd0+next_restart) return GM_JPEG;
                    next_restart=(next_restart+1u)&7u;entropy=0;continue;
                }
                if(v!=0xd9||p!=n||!entropy) return GM_JPEG;
                return conflict?GM_CONFLICT:GM_OK;
            }
            return GM_JPEG;
        }else if(tag!=0xfe&&(tag<0xe0||tag>0xef)) {
            return GM_JPEG; /* unsupported, defer to caller, do not publish */
        }
    }
    return GM_JPEG;
}

typedef struct {uint8_t *p;size_t used,cap;int bad;} writer;
static void b8(writer *s,unsigned v) {
    if(s->used>=s->cap){s->bad=1;return;}
    s->p[s->used++]=(uint8_t)v;
}
static void b16(writer *s,unsigned v) {b8(s,v>>8);b8(s,v);}
static void b32(writer *s,uint32_t v) {b16(s,v>>16);b16(s,v);}
static void literal(writer *s,const char *v,size_t n) {
    for(size_t i=0;i<n;i++) b8(s,(uint8_t)v[i]);
}
#define LIT(s,a) literal((s),(a),sizeof(a)-1)
static size_t begin_app(writer *s,uint8_t id) {
    b8(s,255);b8(s,id);size_t p=s->used;b16(s,0);return p;
}
static void end_app(writer *s,size_t p) {
    size_t len=s->used-p;
    if(s->bad||len<2||len>65535){s->bad=1;return;}
    s->p[p]=(uint8_t)(len>>8);s->p[p+1]=(uint8_t)len;
}
static void number(writer *s,unsigned n) {
    char buf[10];
    unsigned i=0;
    do{buf[i++]=(char)('0'+n%10u);n/=10;}while(n);
    while(i) b8(s,(unsigned)buf[--i]);
}
static void tag(writer *s,unsigned t,unsigned type,unsigned n,unsigned v) {
    b16(s,t);b16(s,type);b32(s,n);b32(s,v);
}
static void mpf(writer *s,uint32_t primary,uint32_t secondary,uint32_t tiff) {
    size_t mark=begin_app(s,0xe2);
    LIT(s,"MPF\0");b16(s,0x4d4d);b16(s,42);b32(s,8);
    b16(s,3);
    tag(s,0xb000,7,4,0x30313030); /* 0100 */
    tag(s,0xb001,4,1,2);
    tag(s,0xb002,7,32,50);
    b32(s,0);
    b32(s,0x030000);b32(s,primary);b32(s,0);b32(s,0);
    b32(s,0);b32(s,secondary);b32(s,primary-tiff);b32(s,0);
    end_app(s,mark);
}

/* Integer formatting, independent of locale. Whole values retain the
 * original canonical bytes. No accidental change to base EXIF exposure. */
static void stops(writer *s,unsigned ev100) {
    number(s,ev100/100u);
    if(ev100%100u) {
        b8(s,'.');b8(s,'0'+(ev100/10u)%10u);b8(s,'0'+ev100%10u);
    }
}
/* Secondary replaces only the two SOI bytes. Both XMP and ISO 21496-1
 * describe one SDR-base curve, universal denominator 1 or 100. */
int gm_headers_ev(uint8_t *space,size_t len,size_t base_len,size_t insert,
                  size_t gray_len,gm_part *primary,gm_part *secondary,unsigned ev100) {
    if(ev100<100||ev100>300||!space||!primary||!secondary||gray_len<4||gray_len>GM_TAIL||
       base_len>UINT32_MAX-GM_TAIL||insert>base_len) return GM_ARGUMENT;
    writer s={space,0,len,0};
    b16(&s,0xffd8);
    size_t pos=begin_app(&s,0xe1);
    LIT(&s,gm_start);stops(&s,ev100);LIT(&s,gm_middle);stops(&s,ev100);LIT(&s,gm_end);end_app(&s,pos);
    pos=begin_app(&s,0xe2);LIT(&s,ISO "\0");
    const unsigned den=(ev100%100u)?100u:1u,top=ev100*den/100u;
    b32(&s,0);b8(&s,0x48);b32(&s,den);
    b32(&s,0);b32(&s,top);b32(&s,0);b32(&s,top);b32(&s,den);b32(&s,0);b32(&s,0);
    end_app(&s,pos);
    if(s.bad) return GM_ENCODER;
    secondary->data=space;secondary->size=s.used;
    uint32_t second=(uint32_t)(s.used+gray_len-2);
    const size_t pivot=s.used;
    pos=begin_app(&s,0xe1);LIT(&s,dir_a);number(&s,second);LIT(&s,dir_b);end_app(&s,pos);
    pos=begin_app(&s,0xe2);LIT(&s,ISO "\0");b32(&s,0);end_app(&s,pos);
    if(s.bad) return GM_ENCODER;
    const size_t prefix=s.used-pivot;
    const uint32_t first=(uint32_t)(base_len+prefix+90u);
    const uint32_t tiff=(uint32_t)(insert+prefix+8u);
    mpf(&s,first,second,tiff);
    if(s.bad||s.used-pivot!=prefix+90u) return GM_ENCODER;
    primary->data=space+pivot;primary->size=s.used-pivot;
    return GM_OK;
}

int gm_headers(uint8_t *space,size_t len,size_t base_len,size_t insert,
               size_t gray_len,gm_part *primary,gm_part *secondary) {
    return gm_headers_ev(space,len,base_len,insert,gray_len,primary,secondary,300);
}
