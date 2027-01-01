/* SPDX-License-Identifier: GPL-2.0-only
 * R6.3 exact grayscale writer with one live eight-row slab. No I/O.
 * The caller owns the job exclusively and is responsible for cancellation
 * and publication. Each lease check covers at most 32 coded blocks.
 */
#include "gray63.h"
#include "internal.h"
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef int16_t i16;
typedef int32_t i32;
#include "gray63.inc"

int gfx_gray63(uint8_t *stage,size_t capacity,uint8_t *stripe,size_t stripe_bytes,
               unsigned width,unsigned height,unsigned gain_map,
               gfx_stripe_reader reader,void *ctx,uint64_t frame,
               const gm_hooks *hooks,uint32_t *written) {
    if(!written||gm_overlap(stage,capacity,written,sizeof(*written))||
       gm_overlap(stripe,stripe_bytes,written,sizeof(*written))||
       (hooks&&gm_overlap(hooks,sizeof(*hooks),written,sizeof(*written))))return GM_ARGUMENT;
    *written=0;
    if(!reader||width<1||width>4096||height<1||height>4096||
       gain_map>1||capacity>UINT32_MAX||!frame||
       gm_overlap(stage,capacity,stripe,stripe_bytes)||
       (hooks&&(gm_overlap(hooks,sizeof(*hooks),stage,capacity)||
                gm_overlap(hooks,sizeof(*hooks),stripe,stripe_bytes))))return GM_ARGUMENT;
    if(capacity<256)return GM_CAPACITY;
    if(stripe_bytes<8u*width)return GM_STORAGE;
    if(hooks&&hooks->current&&!hooks->current(hooks->opaque,frame))return GM_CANCELLED;
    JpgBitWriter bw=gray_start(stage,(u32)capacity,(int)width,(int)height,(int)gain_map);
    if(bw.overflow)return GM_CAPACITY;
    i32 dc=0;
    for(unsigned y=0;y<height;y+=8) {
        unsigned n=gm_min(height-y,8u);
        if(y&&hooks&&hooks->current&&!hooks->current(hooks->opaque,frame))return GM_CANCELLED;
        unsigned status=reader(ctx,y,n,width,stripe);
        if(status!=GM_OK)return status<=GM_LOST_SIGNAL?(int)status:GM_ENCODER;
        for(unsigned x=0;x<width;x+=256u) {
            if(x&&hooks&&hooks->current&&!hooks->current(hooks->opaque,frame))return GM_CANCELLED;
            int end=(int)gm_min(width,x+256u);
            /* A local slab has its own last-row clamp. DC prediction and
             * pending entropy bits, in contrast, cross every slab boundary. */
            if(!jpg_gray_row(&bw,stripe,(int)width,(int)n,0,(int)x,end,(int)gain_map,&dc))
                return bw.overflow?GM_CAPACITY:GM_ENCODER;
        }
    }
    if(bw.bitcnt) {
        u32 pad=8u-bw.bitcnt;
        jpg_put_bits(&bw,(1u<<pad)-1u,pad);
    }
    jpg_put_byte_raw(&bw,255);jpg_put_byte_raw(&bw,217);
    if(bw.overflow)return GM_CAPACITY;
    *written=bw.pos;
    return GM_OK;
}

/* Q13 inverse basis (same rounding as host64/tools/tables.py). This
 * examines only the first plausible nonzero block(s). Reuse the pinned
 * forward transform, leave its producer and bitstream byte-identical.
 * The compatibility gain quantizers are DC=8, AC=1. A nonzero input or
 * coefficient alone does not guarantee even one surviving output pixel. */
static int basis63(unsigned k,unsigned pos) {
    static const int16_t dct[32]={
        2896,2896,2896,2896,4017,3406,2276,799,
        3784,1567,-1567,-3784,3406,-799,-4017,-2276,
        2896,-2896,-2896,2896,2276,-4017,799,3406,
        1567,-3784,3784,-1567,799,-2276,3406,-4017
    };
    int v=dct[k*4+(pos>=4?7u-pos:pos)];
    return pos>=4&&(k&1u)?-v:v;
}
int gfx_gray63_signal(const uint8_t *p,unsigned w,unsigned h) {
    if(!w||w>4096||!h||h>8||gm_wraps(p,w*h))return 0;
    for(unsigned x=0;x<w;x+=8){
        unsigned cols=gm_min(8,w-x),peak=0,bx=0,by=0;
        const uint8_t *a=p+x;
        for(unsigned y=0;y<h;y++)for(unsigned u=0;u<cols;u++){
            unsigned value=a[y*w+u];
            if(value>peak){peak=value;bx=u;by=y;}
        }
        if(!peak)continue;
        int16_t tmp[64];
        for(unsigned y=0;y<8;y++){
            int16_t in[8];
            for(unsigned u=0;u<8;u++)
                in[u]=(int16_t)(((int)a[gm_min(y,h-1u)*w+gm_min(u,cols-1u)]-128)*4);
            jpg_fdct_1d_q12(in,tmp+y*8u);
        }
        int64_t reconstructed=0,mean=0;
        int16_t quantized[64];
        unsigned nz=0;
        for(unsigned u=0;u<8;u++){
            int16_t col[8],out[8];
            for(unsigned y=0;y<8;y++)col[y]=tmp[y*8+u];
            jpg_fdct_1d_q12(col,out);
            for(unsigned v=0;v<8;v++){
                int den=(u||v)?16:128;
                int code=out[v]>=0?(out[v]+den/2)/den:-((-out[v]+den/2)/den);
                if(!(u||v)){
                    if(cols==8&&h==8&&code>=-127)return 1;
                    reconstructed=mean=(int64_t)(128+code)*67108864;
                }else{
                    quantized[v*8u+u]=(int16_t)code;
                    if(code){
                        nz++;
                        reconstructed+=(int64_t)code*basis63(u,bx)*basis63(v,by);
                    }
                }
            }
        }
        /* Require 0.875 codes to leave margin for IDCT rounding. Padding
         * is never counted as a surviving sample. */
        if(reconstructed>=7*8388608)return 1;
        if(!nz)continue;
        /* Multiple similarly faint sources can round differently. Test
         * up to three other lit locations, never a ringing-only pixel. */
        unsigned other=0;
        for(unsigned y=0;y<h&&other<3;y++)for(unsigned u=0;u<cols&&other<3;u++){
            if(!a[y*w+u]||(u==bx&&y==by))continue;
            other++;
            reconstructed=mean;
            for(unsigned j=1;j<64;j++)if(quantized[j])
                reconstructed+=(int64_t)quantized[j]*basis63(j&7u,u)*basis63(j>>3,y);
            if(reconstructed>=7*8388608)return 1;
        }
    }
    return 0;
}
