/* SPDX-License-Identifier: GPL-2.0-only */
/* Narrow illuminated strokes for the abbreviations on the date back.
 * Same 96 x 160 grid and light falloff as the existing GMT glyphs. */
static int32_t sloping(int32_t x, int32_t y, int32_t x1, int32_t y1, int32_t x2, int32_t y2) {
    const int32_t dx=x2-x1, dy=y2-y1, den=dx*dx+dy*dy, dot=(x-x1)*dx+(y-y1)*dy;
    if (dot <= 0) return squared(x-x1)+squared(y-y1);
    if (dot >= den) return squared(x-x2)+squared(y-y2);
    /* No squared large cross-product. Keep the nearest point in Q4. */
    const int32_t px=((x-x1)*16)-(dx*16*dot)/den, py=((y-y1)*16)-(dy*16*dot)/den;
    return (px*px+py*py)/256;
}
static int32_t city_stroke(char ch, int32_t x, int32_t y) {
    const int32_t l=vert(x,y,13,14,146), r=vert(x,y,83,14,146);
    const int32_t top=hor(x,y,13,83,13), mid=hor(x,y,13,83,80), bottom=hor(x,y,13,83,147);
    switch(ch) {
    case 'A': return closer(closer(l,r),closer(top,mid));
    case 'B': return closer(closer(l,hor(x,y,12,72,80)),closer(closer(hor(x,y,12,73,13),hor(x,y,12,73,147)),
                      closer(vert(x,y,82,22,70),vert(x,y,82,90,138))));
    case 'C': return closer(l,closer(top,bottom));
    case 'D': return closer(closer(l,vert(x,y,83,24,136)),closer(hor(x,y,10,72,13),hor(x,y,10,72,147)));
    case 'E': return closer(closer(l,hor(x,y,13,71,80)),closer(top,bottom));
    case 'H': return closer(closer(l,r),mid);
    case 'I': return closer(vert(x,y,48,14,146),closer(hor(x,y,25,71,13),hor(x,y,25,71,147)));
    case 'J': return closer(closer(r,bottom),vert(x,y,13,107,146));
    case 'K': return closer(l,closer(sloping(x,y,19,80,83,13),sloping(x,y,19,80,83,147)));
    case 'N': return closer(closer(l,r),sloping(x,y,13,13,83,147));
    case 'P': return closer(closer(top,mid),closer(l,vert(x,y,83,14,79)));
    case 'S': return closer(closer(top,bottom),closer(mid,closer(vert(x,y,13,14,79),vert(x,y,83,81,146))));
    case 'Z': return closer(closer(top,bottom),sloping(x,y,83,13,13,147));
    default: return 3000;
    }
}
