/* SPDX-License-Identifier: GPL-2.0-only */
#include "gfx_caption.h"
static const char *const titles[62]={
#include "film_names.inc"
};
const char *gfx_film_name(unsigned id){return id<=61?titles[id]:NULL;}
unsigned gfx_film_caption(unsigned id,char *dst,size_t cap){
    static const char prefix[]="GFX100S R6.4 / Film ";
    const char *name=gfx_film_name(id);
    if(!name||!dst)return 0;
    unsigned n=0,p=0;
    while(name[n])n++;
    if(cap<sizeof(prefix)+5u+n)return 0;
    while(prefix[p]){dst[p]=prefix[p];p++;}
    dst[p++]=(char)('0'+id/10u);
    dst[p++]=(char)('0'+id%10u);
    dst[p++]=' ';dst[p++]='/';dst[p++]=' ';
    for(unsigned i=0;i<=n;i++)dst[p++]=name[i];
    return p;
}
unsigned gfx_film_exif(unsigned id,uint8_t *dst,size_t cap) {
    static const uint8_t head[]={
        255,225,0,0,'E','x','i','f',0,0,'I','I',42,0,8,0,0,0,
        1,0,14,1,2,0,0,0,0,0,26,0,0,0,0,0,0,0
    };
    char text[GFX_CAPTION_SIZE];
    unsigned n=gfx_film_caption(id,text,sizeof(text));
    if(!n||!dst)return 0;
    unsigned length=(unsigned)sizeof(head)+n+(n&1u);
    if(cap<length)return 0;
    for(unsigned k=0;k<sizeof(head);k++)dst[k]=head[k];
    dst[3]=(uint8_t)(length-2u);dst[24]=(uint8_t)n;
    for(unsigned k=0;k<n;k++)dst[sizeof(head)+k]=(uint8_t)text[k];
    if(n&1u)dst[length-1u]=0;
    return length;
}

unsigned gfx_film_comment(unsigned id,uint8_t *dst,size_t cap) {
    char text[GFX_CAPTION_SIZE];
    unsigned n=gfx_film_caption(id,text,sizeof(text));
    if(!n||!dst||cap<3u+n)return 0;
    dst[0]=255;dst[1]=254;dst[2]=0;dst[3]=(uint8_t)(n+1u);
    for(unsigned i=0;i<n-1u;i++)dst[i+4u]=(uint8_t)text[i];
    return n+3u;
}

static unsigned word16(const uint8_t *p,int little) {
    return little?(unsigned)p[0]+256u*p[1]:(unsigned)p[1]+256u*p[0];
}
static uint32_t word32(const uint8_t *p,int little) {
    uint32_t a=word16(p,little),b=word16(p+2,little);
    return little?a+(b<<16):b+(a<<16);
}
static int prefix_equal(const uint8_t *p,const char *s,size_t n) {
    for(size_t i=0;i<n;i++)if(p[i]!=(uint8_t)s[i])return 0;
    return 1;
}
/* Unrelated comments and EXIF descriptions are ignored. Once a label
 * identifies our namespace, every byte must be a unique valid match. */
static int read_text(const uint8_t *p,size_t n,int exif,unsigned *slot) {
    static const char prefix[]="GFX100S R6.4 / Film ";
    const size_t k=sizeof(prefix)-1u;
    if(n<k||!prefix_equal(p,prefix,k))return 1;
    if(*slot||n<k+6u||n>GFX_CAPTION_SIZE)return 0;
    if(p[k]<'0'||p[k]>'9'||p[k+1]<'0'||p[k+1]>'9')return 0;
    unsigned id=((unsigned)p[k]-'0')*10u+(unsigned)p[k+1]-'0';
    char text[GFX_CAPTION_SIZE];
    unsigned m=gfx_film_caption(id,text,sizeof(text));
    if(!m||n!=m-(exif?0u:1u)||!prefix_equal(p,text,n))return 0;
    *slot=id;
    return 1;
}
static int read_exif(const uint8_t *b,size_t n,unsigned *slot) {
    if(n<8||b[0]!=b[1]||(b[0]!='I'&&b[0]!='M'))return 0;
    int le=b[0]=='I';
    size_t at=word32(b+4,le);
    if(word16(b+2,le)!=42||at<8||at>n||n-at<6)return 0;
    unsigned count=word16(b+at,le);
    if(count>256||12u*count>n-at-6u)return 0;
    unsigned descriptions=0;
    for(unsigned i=0;i<count;i++){
        const uint8_t *entry=b+at+2u+12u*i;
        if(word16(entry,le)!=270)continue;
        if(++descriptions>1)return 0;
        if(word16(entry+2,le)!=2)continue;
        size_t len=word32(entry+4,le);
        if(len<=4)continue;
        size_t start=word32(entry+8,le);
        if(start<8||start>n||len>n-start||!read_text(b+start,len,1,slot))return 0;
    }
    return 1;
}
unsigned gfx_film_read(const uint8_t *b,size_t n) {
    if(!b||n<4||n>UINT32_MAX||n>UINTPTR_MAX-(uintptr_t)b||b[0]!=255||b[1]!=216)return 0;
    size_t p=2;
    unsigned slot=0,exif=0,sof=0;
    for(unsigned headers=0;headers<512&&n-p>=4;headers++) {
        if(b[p]!=255)return 0;
        while(p<n&&b[p]==255)p++;
        if(n-p<3)return 0;
        unsigned tag=b[p++];
        size_t size=word16(b+p,0);
        if(size<2||size>n-p||!tag||tag==1||(tag>=208&&tag<=217))return 0;
        const uint8_t *data=b+p+2;
        size_t len=size-2;
        if(tag==218)return sof&&len>=6&&data[0]&&len==4u+2u*data[0]?slot:0;
        if(tag==192||tag==193||tag==194){
            if(sof||len<9||!data[5]||len!=6u+3u*data[5]||!word16(data+1,0)||!word16(data+3,0))return 0;
            sof=1;
        }else if(tag==254){
            if(!read_text(data,len,0,&slot))return 0;
        }else if(tag==225&&len>=6&&prefix_equal(data,"Exif\0\0",6)){
            if(++exif>1||!read_exif(data+6,len-6,&slot))return 0;
        }
        p+=size;
    }
    return 0;
}
