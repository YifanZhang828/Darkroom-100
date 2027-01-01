/* SPDX-License-Identifier: GPL-2.0-only */
/* Second reduction, 11648 x 8736 -> 8256 x 6192. No sensor changes.
 *
 * The ratio is exactly 129/182 on each axis. Let D be the orthonormal
 * 8-point DCT and L the centred, scale-adjusted Lanczos2 footprint of
 * eight destination samples on 24 source samples. Precompute D L D^-1
 * (the inverse is block diagonal). Each output spans at most 16 samples,
 * hence three adjacent JPEG blocks. Clamped edges get their own weights.
 * The same 129 phases and two edges apply to both axes and all planes.
 * The working data are the decoded quantised coefficients, never RGB.
 *
 * Three restart-aligned MCU rows can be read in lockstep. Project columns
 * through the vertical filter, then take horizontal rows of that result.
 * Keep only three transformed MCUs, a 4 KiB sink and the weight table in
 * the existing saver scratch. First pass Q2, second Q6 as for 25MP.
 */
static U begin_block(U i) { return (i*2912u-418u)/2064u; } /* interior only */
static U first_block(U i,U n) {
    return !i ? 0u : i+1u == n ? n/129u*182u-3u : begin_block(i);
}
static const Weight *weights(const Fine *f,U i,U n) {
    return f->matrix+(!i?129u:i+1u == n?130u:i%129u);
}

/* Q13 normalised DCT and Q12 sinc(x) sinc(x/2) sampled at x=2i/91. */
static const int16_t dct[8][8] = {
    {2896,2896,2896,2896,2896,2896,2896,2896},
    {4017,3406,2276,799,-799,-2276,-3406,-4017},
    {3784,1567,-1567,-3784,-3784,-1567,1567,3784},
    {3406,-799,-4017,-2276,2276,4017,799,-3406},
    {2896,-2896,-2896,2896,2896,-2896,-2896,2896},
    {2276,-4017,799,3406,-3406,-799,4017,-2276},
    {1567,-3784,3784,-1567,-1567,3784,-3784,1567},
    {799,-2276,3406,-4017,4017,-3406,2276,-799},
};
static const int16_t sinc2[92] = {
    4096,4092,4080,4060,4031,3995,3951,3900,3842,3776,3704,3625,3540,3449,3353,3252,
    3146,3037,2923,2806,2687,2565,2441,2316,2190,2064,1938,1812,1687,1563,1441,1321,
    1204,1089,978,870,766,665,569,478,391,309,231,159,92,29,-28,-80,
    -128,-170,-208,-240,-269,-293,-312,-328,-340,-348,-353,-354,-353,-349,-342,-333,
    -322,-310,-296,-281,-265,-248,-231,-213,-195,-178,-160,-143,-127,-111,-96,-82,
    -69,-56,-45,-36,-27,-20,-14,-9,-5,-2,-1,0,
};

static U filters(Fine *f) {
    for (U p=0;p<131u;++p) {
        const U i = p==129u ? 0u : p==130u ? 128u : p ? p : 129u;
        const U first = p==129u ? 0u : p==130u ? 179u : begin_block(i);
        Weight *w = f->matrix+p;
        for (U x=0;x<8u;++x) {
            I *v=f->tmp[x];
            clear(v,24u);
            I norm=0;
            const I at=(I)((i*16u+2u*x+1u)*182u)-(I)((first*16u+1u)*129u);
            for (I j=-3;j<27;++j) {
                I dx=at-j*258;
                U z=(U)(dx<0?-dx:dx);
                if (z>=728u) continue;
                U q=z>>3;
                I a=sinc2[q],k=(8*a+(sinc2[q+1]-a)*(I)(z&7u)+4)>>3;
                U t=(U)(j<0?0:j>23?23:j);
                norm+=k;
                for (U m=0;m<8u;++m) v[(t&24u)+m]+=k*dct[m][t&7u];
            }
            if (norm<5500 || norm>6200) return 0;
            for (U j=0;j<24u;++j) v[j]=(v[j]+(v[j]<0?-norm:norm)/2)/norm;
        }
        for (U y=0;y<8u;++y) {
            I dc=y?0:4096;
            for (U j=0;j<24u;++j) {
                I acc=0;
                for (U x=0;x<8u;++x) acc+=dct[y][x]*f->tmp[x][j];
                I k=(acc+8192)>>14;
                w->m[y][j>>3].h[j&7u]=(int16_t)k;
                if (!(j&7u)) dc-=k;
            }
            w->m[y][1].h[0]+=dc;  /* preserve flat fields exactly */
            U bound=0;
            for (U j=0;j<24u;++j) {
                I k=w->m[y][j>>3].h[j&7u];
                bound+=(U)(k<0?-k:k);
            }
            /* Q2 after pass one fits int16, pass two dot fits int32. */
            if (bound>5u*4096u) return 0;
        }
    }
    return 1;
}

static inline __attribute__((always_inline)) I multiply8(const Lane *a,const Lane *b,I sum,U words) {
#ifdef __arm__
#ifdef __clang__
#pragma clang loop unroll(full)
#endif
    for (U i=0;i<words;++i) {
        __asm__("smlad %0,%1,%2,%3" : "=r"(sum) : "r"(a->w[i]), "r"(b->w[i]), "r"(sum));
    }
#else
    for (U i=0;i<2u*words;++i) sum+=a->h[i]*b->h[i];
#endif
    return sum;
}
/* Input columns are transposed so eight consecutive values make one dot product. */
static __attribute__((noinline)) void project(const Weight *w, const Block *a, const Block *b,
                                              const Block *c, Block *out, I *freq) {
    for (U x=0;x<8u;++x) {
        const Lane *i=&a->v[x], *j=&b->v[x], *k=&c->v[x];
        /* A JPEG of a smooth surface often has only DC or one AC term
         * in a column. Avoid the remaining 9 dual MACs for all eight
         * rows. Do not prune even a single non-zero coefficient. */
        const U hi=(i->w[1]|j->w[1]|k->w[1]) | (i->w[2]|j->w[2]|k->w[2]) | (i->w[3]|j->w[3]|k->w[3]);
#define ROWS(words) do { \
    for (U y=0;y<8u;++y) { \
        I sum=multiply8(i,&w->m[y][0],0,words); \
        sum=multiply8(j,&w->m[y][1],sum,words); \
        sum=multiply8(k,&w->m[y][2],sum,words); \
        if (out) out->v[y].h[x]=(int16_t)((sum+512)>>10); \
        else freq[x*8u+y]=(sum+128)>>8; \
    } \
} while(0)
        if (hi) ROWS(4u);
        else if (i->w[0]|j->w[0]|k->w[0]) ROWS(1u);
        else if (out) {
#ifdef __clang__
#pragma clang loop unroll(full)
#endif
            for (U y=0;y<8u;++y) out->v[y].h[x]=0;
        } else clear(freq+x*8u,8u);
#undef ROWS
    }
}
static U exact(Work *s,const B *src,U len,U width,U height,R31Write sink,void *to,const R31Header *got) {
    Fine *f=&s->fine;
    U colour=s->channels==3u, span=colour?16u:8u;
    if (width%(span*4u*182u) || height%(8u*182u) || !filters(f)) return 0u;
    U cols=width/span, nx=cols/182u*129u, ny=height/(8u*182u)*129u;
    U total=(height/8u)*(cols/4u);
    Writer *w=&s->w;
    w->line=f->small;
    const B *end=src+len,*line[4]={src+got->scan,0,0,0};
    U row=0,seen=0;
    for (U y=0;y<ny;++y) {
        U base=first_block(y,ny);
        const Weight *v=weights(f,y,ny);
        while (row<base) {
            line[0]=line[1]; line[1]=line[2]; line[2]=line[3]; ++row;
        }
        while (seen<base+3u) {
            U k=seen-row;
            line[k+1]=next_row(line[k],end,cols/4u);
            if (!line[k+1]) return 0;
            ++seen;
        }
        for (U k=0;k<3u;++k) {
            s->r[k].p=line[k];s->r[k].end=line[k+1];
        }
        U read=0;
        for (U x=0;x<nx;++x) {
            U first=first_block(x,nx);
            /* The two luma footprints start 0..3 luma blocks after the
             * first chroma MCU. Thus all of them fit these three MCUs. */
            while (read<first+3u) {
                for (U k=0;k<3u;++k) {
                    Reader *r=s->r+k;
                    for (U c=0;c<(colour?4u:1u);++c)
                        if (!block(s,r,c?c-1u:0u,0,&f->raw[c][k])) return 0;
                    if ((read&3u)==3u && !restart(r,(base+k)*(cols/4u)+read/4u,total)) return 0;
                }
                for (U c=0;c<(colour?4u:1u);++c) {
                    const Block *b=f->raw[c];
                    project(v,b,b+1,b+2,&f->ring[read%3u][c],0);
                }
                ++read;
            }
            if (w->used>sizeof(f->small)-1800u) {
                if (!sink(to,w->line,w->used)) return 0;
                w->used=0;
            }
            for (U c=0;c<(colour?4u:1u);++c) {
                U yplane=colour && c<2u;
                U n=yplane?nx*2u:nx, i=yplane?x*2u+c:x;
                U a=yplane?first_block(i,n):first;
                const Block *patch[3];
                for (U j=0;j<3u;++j) {
                    U m=yplane?(a+j)/2u:a+j;
                    if (m<first || m>=first+3u) return 0;
                    patch[j]=&f->ring[m%3u][yplane?((a+j)&1u):c];
                }
                project(weights(f,i,n),patch[0],patch[1],patch[2],0,s->freq);
                if (!encode(s,c?c-1u:0u)) return 0;
            }
            if ((x&3u)==3u) {
                U at=y*nx+x;
                end_piece(w,at+1u==nx*ny?0xD9u:0xD0u+((at/4u)&7u));
            }
        }
        for (U k=0;k<3u;++k) if (s->r[k].p!=line[k+1]) return 0u;
        if (!sink(to,w->line,w->used)) return 0;
        w->used=0;
    }
    return line[3]==end;
}
