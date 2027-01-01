/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Single-exposure 2:1 or 182:129 reduction for a full, finished 4:3 JPEG. This operates
 * in each component's native (gamma encoded) sample space, before clipping,
 * on all four samples of every 2x2 box for 25MP or with a two-lobe
 * windowed sinc in both directions for 50MP. See r31_fine.inc. No made-up size goes to the ISP.
 *
 * GFX100S 2.13 makes sequential 8-bit, DRI=4, grey or YCbCr 4:2:2 files.
 * Two MCU rows can therefore be read independently. Four source blocks
 * become one output block. The header, quantisers, Huffman tables and DRI
 * stay intact. Only after the last marker is checked may the caller commit.
 * No frame buffers, allocation, FP, C library, static mutable state or I/O.
 */
#include "r31_half.h"

typedef uint8_t B;
typedef uint16_t H;
typedef int32_t I;
typedef uint32_t U;

typedef struct {
    H fast[512];                         /* symbol << 8 | code length */
    H end[17];                           /* first unused canonical code */
    I bias[17];                          /* symbol index minus code */
    B value[256];
    U out[256];                          /* code << 8 | length */
    U valid;
} Huff;

typedef struct {
    U present;
    B index[64];                         /* 8x8 zigzag -> 4x4 folded */
    I scale[64];                         /* signed dequantisation x box response, Q8 */
    U reciprocal[64];                    /* Q15 */
    B q[64];
    H zero[64];                         /* largest magnitude which requantises to zero */
} Quant;
typedef struct {
    const B *p, *end;
    U bits, n;
    I dc[3];
} Reader;
typedef struct {
    U bits, n, used;
    I dc[3];
    B *line;
} Writer;

typedef union { int16_t h[8]; U w[4]; } Lane;
typedef struct { Lane v[8]; } Block;
typedef struct { Lane m[8][3]; } Weight;
typedef struct {
    Weight matrix[131];
    union { Block raw[4][3]; I tmp[8][24]; };
    Block ring[3][4];
    B small[4096];
} Fine;
typedef struct {
    Quant quant[2];
    Huff table[4];                       /* DC0, DC1, AC0, AC1 */
    U channels;
    B q[3], dc[3], ac[3];
    Reader r[3];
    Writer w;
    I freq[64];
    union {
        struct { I b[4][4][16], tmp[8][8]; B line[R31_BATCH]; };
        Fine fine;
    };
} Work;
_Static_assert(sizeof(Work) <= R31_SCRATCH, "save-task scratch only");

static U be(const B *p) { return ((U)p[0] << 8) | p[1]; }
static void clear(void *p, U words) {
    typedef uint32_t __attribute__((may_alias)) Word;
    volatile Word *d = (volatile Word *)p;
    while (words >= 8u) {
        d[0]=0; d[1]=0; d[2]=0; d[3]=0;
        d[4]=0; d[5]=0; d[6]=0; d[7]=0;
        d+=8; words-=8;
    }
    while (words--) *d++ = 0;
}
static const B zig[64] = {
    0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,12,19,26,33,40,48,41,34,27,20,13,6,
    7,14,21,28,35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,58,59,52,45,38,31,
    39,46,53,60,61,54,47,55,62,63
};
/* The average of samples 2j and 2j+1 multiplies frequency k by
 * cos(k*pi/16). At the new sample positions k=4 vanishes, 5,6,7 fold
 * into minus 3,2,1. This is separable in x and y. */
static U quant(Quant *q, const B *p) {
    static const H response[8] = {16384,16069,15137,13623,0,9102,6270,3196};
    if (q->present) return 0;
    for (U i = 0; i < 64; ++i) {
        U x = zig[i] & 7u, y = zig[i] >> 3, v = p[i];
        if (!v) return 0;
        I weight = (I)((response[x] * (U)response[y] + 8192u) >> 14);
        weight = (I)(((U)weight * v + 32u) >> 6);
        q->scale[i] = (x > 4u) != (y > 4u) ? -weight : weight;
        q->index[i] = (B)(((y & 4u ? 8u-y : y) * 4u + (x & 4u ? 8u-x : x)) & 15u);
        q->q[i] = (B)v;
        q->reciprocal[i] = (32768u + v/2u) / v;
        q->zero[i] = (H)(((1u<<20)-1u) / q->reciprocal[i]);
    }
    q->present = 1;
    return 1;
}

/* Canonical baseline tables only. Reject even unused invalid assignments. */
static U huffman(Huff *t, const B *p, U n, U ac) {
    if (n < 16 || t->valid) return 0;
    U code = 0, at = 0;
    for (U i = 1; i <= 16; ++i) {
        U count = p[i - 1];
        code *= 2;
        if (code + count >= (1u << i) || at + count > 256u || 16u + at + count > n) return 0;
        t->bias[i] = (I)at - (I)code;
        for (U j = 0; j < count; ++j, ++code) {
            U v = p[16u + at];
            if (t->out[v] || (ac ? ((v & 15u) > 10u || (!(v & 15u) && v && v != 240u)) : v > 11u)) return 0;
            if (i <= 9u) {
                U a = code << (9u-i);
                for (U k = 0; k < (1u << (9u-i)); ++k) t->fast[a + k] = (H)((v << 8) | i);
            }
            t->value[at++] = (B)v;
            t->out[v] = (code << 8) | i;
        }
        t->end[i] = (H)code;
    }
    t->valid = at;
    return at ? 16u + at : 0;
}
static U parse(Work *s, const B *src, U len, U width, U height, R31Header *got) {
    if (len < 32 || be(src) != 0xFFD8u || be(src + len - 2) != 0xFFD9u) return 0;
    U dri = 0, pos = 2;
    while (pos < 0x80000u && pos + 6u < len) {
        U id = be(src + pos), z = be(src + pos + 2);
        const B *p = src + pos + 4;
        if (z < 2u || z > len - pos - 4u) return 0;
        pos += z + 2u;
        z -= 2u;
        if (id == 0xFFC0u) {
            if (s->channels || z < 9u || p[0] != 8u || be(p + 1) != height || be(p + 3) != width) return 0;
            U c = p[5];
            if ((c != 1u && c != 3u) || z != 6u + 3u*c) return 0;
            s->channels = c;
            got->sof = (U)(p + 1 - src);
            for (U i = 0; i < c; ++i) {
                const B *q = p + 6u + i * 3u;
                if (q[0] != i+1u || (q[1] != (i ? 0x11u : 0x21u) && !(c == 1u && q[1] == 0x11u)) || q[2] > 1u) return 0;
                s->q[i] = q[2];
            }
        } else if (id == 0xFFDBu) {
            if (!z || z % 65u) return 0;
            for (; z; z -= 65u, p += 65u) if (*p > 1u || !quant(&s->quant[*p], p+1)) return 0;
        } else if (id == 0xFFC4u) {
            while (z) {
                U k = *p++;
                if (k & ~17u) return 0;
                U used = huffman(&s->table[(k&1u)+(k>>4)*2u], p, z-1u, k>>4);
                if (!used) return 0;
                p += used;
                z -= used + 1u;
            }
        } else if (id == 0xFFDDu) {
            if (dri || z != 2u || be(p) != 4u) return 0;
            dri = 1;
        } else if (id == 0xFFDAu) {
            U c = s->channels;
            if (!c || !dri || z != 4u + 2u*c || p[0] != c || p[z-3] || p[z-2] != 63u || p[z-1]) return 0;
            for (U i = 0; i < c; ++i) {
                U k = p[2u+2u*i], d = k>>4, a = (k&15u)+2u;
                if (p[1u+2u*i] != i+1u || d > 1 || a > 3 || !s->quant[s->q[i]].present ||
                    !s->table[d].valid || !s->table[a].valid) return 0;
                s->dc[i] = (B)d;
                s->ac[i] = (B)a;
            }
            got->scan = pos;
            return 1;
        } else if ((id & ~15u) != 0xFFE0u && id != 0xFFFEu) return 0;
    }
    return 0;
}

/* Read up to the next marker, leaving it for restart(). Unused bits are 0. */
static inline void fill(Reader *r) {
    while (r->n < 16u && r->end - r->p >= 2) {
        U v = r->p[0];
        if (v == 255u) {
            if (r->p[1]) break;
            ++r->p;
        }
        ++r->p;
        r->bits |= v << (24u - r->n);
        r->n += 8u;
    }
}
static inline U symbol(Reader *r, const Huff *t) {
    if (r->n < 16u) fill(r);
    U v = t->fast[r->bits >> 23], k = v & 255u;
    if (k) v >>= 8;
    else {
        for (k = 10u; k <= 16u && r->bits >> (32u-k) >= t->end[k]; ++k) {}
        if (k > 16u) return 256u;
        v = t->value[(I)(r->bits >> (32u-k)) + t->bias[k]];
    }
    if (k > r->n) return 256u;
    r->bits <<= k;
    r->n -= k;
    return v;
}
static inline I amplitude(Reader *r, U k) {
    if (!k) return 0;
    if (r->n < k) {
        fill(r);
        if (r->n < k) return 4096;
    }
    U bits = r->bits >> (32u-k);
    r->bits <<= k;
    r->n -= k;
    return bits < (1u << (k-1u)) ? (I)bits + 1 - (I)(1u<<k) : (I)bits;
}
static __attribute__((noinline)) U block(Work *s, Reader *r, U c, I *b, Block *full) {
    const Quant *q = &s->quant[s->q[c]];
    U k = symbol(r, &s->table[s->dc[c]]);
    if (k > 11u) return 0;
    I v = amplitude(r, k);
    if (v > 2047) return 0;
    v += r->dc[c];
    if ((U)(v * q->q[0] + 1536) > 3072u) return 0;
    r->dc[c] = v;
    if (b) {
        clear(b, 16u);
        b[0] = v * q->scale[0];
    } else {
        clear(full, 32u);
        full->v[0].h[0] = (int16_t)(v * q->q[0]);
    }
    const Huff *ac = &s->table[s->ac[c]];
    for (U at = 1; at < 64; ++at) {
        U rs = symbol(r, ac);
        if (!rs) break;
        at += rs >> 4;
        if (rs > 255u || at >= 64u) return 0;
        if (rs == 240u) continue;
        v = amplitude(r, rs & 15u);
        if ((U)(v * q->q[at] + 1536) > 3072u) return 0;
        if (b) b[q->index[at]] += v * q->scale[at];
        else full->v[zig[at] & 7u].h[zig[at] >> 3] = (int16_t)(v * q->q[at]);
    }
    return 1;
}
static U restart(Reader *r, U nri, U count) {
    if (r->n > 7u || (r->n && r->bits != (~0u << (32u - r->n))) || r->end - r->p < 2 ||
        be(r->p) != (nri + 1u == count ? 0xFFD9u : 0xFFD0u + (nri & 7u))) return 0;
    r->p += 2;
    r->dc[0] = r->dc[1] = r->dc[2] = 0;
    r->bits = r->n = 0;
    return 1;
}
/* DRI divides each row exactly. Find the first MCU of the following row;
 * the actual decoder checks where each marker falls and all its pad bits. */
static const B *next_row(const B *p, const B *end, U marks) {
    while (end-p >= 2) {
        if (*p++ != 255u) continue;
        if (*p++ && !--marks) return p;
    }
    return 0;
}

/* Join two four-coefficient halves, into the rows or columns of one
 * 8x8 block. Even output frequencies are sums with alternating signs.
 * Odd rows are 2 * DCT8 * [I4; 0] * IDCT4 / sqrt(2), Q11. The factor
 * 1/2 deferred in each pass is absorbed by the final quantisation.
 * Accumulators fit signed 32 bits even at the decoder's +/-1536 limit:
 * folded Q4 <= 48000, l1 norm per pass < 3.65, Q11 dot < 1.32e9. */
static inline void join(I *o, I a, I b, I c, I d, I e, I f, I g, I h) {
    o[0] = a + e;
    o[2] = b - f;
    o[4] = c + g;
    o[6] = d - h;
    a -= e; b += f; c -= g; d += h;
    o[1] = (1856*a + 851*b - 153*c + 47*d + 1024) >> 11;
    o[3] = (-652*a + 1620*b + 1051*c - 200*d + 1024) >> 11;
    o[5] = (435*a - 722*b + 1573*c + 1004*d + 1024) >> 11;
    o[7] = (-369*a + 569*b - 769*c + 1773*d + 1024) >> 11;
}
static void reduce(Work *s, U i) {
    for (U x = 0; x < 8u; ++x) {
        const I *lo = s->b[i][x >> 2] + (x & 3u), *hi = s->b[i][2u + (x >> 2)] + (x & 3u);
        join(s->tmp[x], (lo[0]+8)>>4, (lo[4]+8)>>4, (lo[8]+8)>>4, (lo[12]+8)>>4,
                        (hi[0]+8)>>4, (hi[4]+8)>>4, (hi[8]+8)>>4, (hi[12]+8)>>4);
    }
    for (U y = 0; y < 8u; ++y)
        join(s->freq + y*8u, s->tmp[0][y], s->tmp[1][y], s->tmp[2][y], s->tmp[3][y],
             s->tmp[4][y], s->tmp[5][y], s->tmp[6][y], s->tmp[7][y]);
}
static inline void emit(Writer *w, U code, U len) {
    w->bits = (w->bits << len) | code;
    w->n += len;
    while (w->n >= 8u) {
        w->n -= 8u;
        B byte = (B)(w->bits >> w->n);
        w->line[w->used++] = byte;
        if (byte == 255u) w->line[w->used++] = 0;
    }
}
static inline U send(Writer *w, const Huff *t, U run, I v) {
    U bits = (U)(v < 0 ? -v : v), len = bits ? 32u - (U)__builtin_clz(bits) : 0u;
    U code = t->out[run + len];
    if (!code) return 0;
    emit(w, code>>8, code & 255u);
    if (len) emit(w, v < 0 ? ((1u<<len) - 1u - bits) : bits, len);
    return 1;
}
static U encode(Work *s, U c) {
    Writer *w = &s->w;
    const Huff *dc = &s->table[s->dc[c]], *ac = &s->table[s->ac[c]];
    const Quant *q = &s->quant[s->q[c]];
    U run = 0;
    for (U i = 0; i < 64; ++i) {
        I f = s->freq[zig[i]];
        const U z = q->zero[i];
        if (i && (U)f+z <= z*2u) { ++run; continue; }
        U x = (U)(f < 0 ? -f : f);
        if (x > 65535u) x = 65535u;
        I v = (I)((x * q->reciprocal[i] + (1u<<20)) >> 21);
        if (v > 1023 && (i || f >= 0)) v = 1023;
        if (f < 0) v = -v;
        if (!i) {
            if (!send(w, dc, 0, v - w->dc[c])) return 0;
            w->dc[c] = v;
        } else {
            while (run >= 16u) {
                if (!send(w, ac, 240u, 0)) return 0;
                run -= 16u;
            }
            if (!send(w, ac, run << 4, v)) return 0;
            run = 0;
        }
    }
    return !run || send(w, ac, 0, 0);
}
static void end_piece(Writer *w, U id) {
    U n = (8u - w->n) & 7u;
    emit(w, (1u << n) - 1u, n);
    w->line[w->used++] = 255u;
    w->line[w->used++] = (B)id;
    w->dc[0] = w->dc[1] = w->dc[2] = 0;
    w->bits = 0;
}

#include "r31_fine.inc"

U gfx_r31_resize(const B *src, U len, U width, U height, void *scratch, R31Write sink, void *to, R31Header *got, U fine) {
    if (!scratch || (uintptr_t)scratch % 4u || !src || !sink || !got || !width || !height ||
        width > 11648u || height > 8736u || len > 0x5000000u || (height & 15u)) return 0;
    Work *s = (Work *)scratch;
    clear(s, __builtin_offsetof(Work,w.line)/4u);
    if (!parse(s, src, len, width, height, got)) return 0;
    U colour = s->channels == 3u, stride = colour ? 32u : 16u;
    if (fine) return fine == 1u && exact(s,src,len,width,height,sink,to,got);
    s->w.line = s->line;
    if (width % (4u * stride)) return 0;
    U across = width / stride, pairs = height/16u, count = pairs*across;
    Writer *w = &s->w;
    Reader *r = s->r;
    const B *end = src + len;
    r[0].p = src + got->scan;
    r[0].end = r[1].end = end;
    for (U y = 0; y < pairs; ++y) {
        const B *middle = next_row(r[0].p, end, across/2u);
        if (!middle) return 0;
        r[1].p = middle;
        for (U x = 0; x < across; ++x) {
            for (U v = 0; v < 2u; ++v) {
                for (U u = 0; u < 2u; ++u) {
                    if (colour) {
                        if (!block(s, r+v, 0u, s->b[u][v*2u],0) || !block(s, r+v, 0u, s->b[u][v*2u+1u],0) ||
                            !block(s, r+v, 1u, s->b[2][v*2u+u],0) || !block(s, r+v, 2u, s->b[3][v*2u+u],0)) return 0;
                    } else if (!block(s, r+v, 0u, s->b[0][v*2u+u],0)) return 0;
                }
                if ((x & 1u) && !restart(r+v, ((y*2u+v)*across + x)/2u, count)) return 0;
            }
            /* 4 blocks * 64 symbols * (16+11) bits, byte stuffing at
             * worst doubles this. Plus padding and a two-byte marker. */
            if (w->used > R31_BATCH - 1800u) {
                if (!sink(to, w->line, w->used)) return 0;
                w->used = 0;
            }
            for (U i = 0; i < (colour ? 4u : 1u); ++i) {
                reduce(s, i);
                if (!encode(s, i ? i-1u : 0u)) return 0;
            }
            if ((x & 3u) == 3u) {
                U at = y*across + x;
                end_piece(w, at+1u == count ? 0xD9u : 0xD0u + ((at/4u)&7u));
            }
        }
        if (r[0].p != middle || !sink(to, w->line, w->used)) return 0;
        w->used = 0;
        r[0].p = r[1].p;
    }
    return r[0].p == end;
}
U gfx_r31_half(const B *src, U len, U width, U height, void *scratch, R31Write sink, void *to, R31Header *got) {
    return gfx_r31_resize(src,len,width,height,scratch,sink,to,got,0u);
}
