/* SPDX-License-Identifier: GPL-2.0-only
 * The name of the film on a picture in Playback. Part of pro_osd_abgr_hook.c, in its display interrupt: it reads, draws and
 * never waits. Like pro_series_note.inc it takes only a place where stock has drawn nothing, carries its own marks, so it is
 * found again in any picture memory, and clears only pixels that still have its own colors. With no free place there is no name. */
enum { NAME_PLACES = 4, NAME_AGAIN = 50 };                              /* 10 ms steps */
static struct { u32 tried; u8 film, place, fails, used; } s_name;       /* used: drawn since the camera started */

static int name_y(int H, int h, u32 place) {
    return place == 0u ? H - H / 6 : place == 1u ? H / 6 - h : place == 2u ? H - H / 4 : H / 4 - h;
}
static const char *suffix(u32 tag) {
    return tag < 64u ? "" : tag < 128u ? " -1" : tag < 192u ? " +1" : " +2";
}
static int name_w(u32 film, int d) {
    return pro_text_width(k_r64_film_name[film & 63u], d) + (film >= 64u ? pro_text_width(suffix(film), d) : 0) + 12 * d;
}

__attribute__((noinline))
static void film_note(u32 *fb, int stride, int W, int H, u32 film) {
    if (film > 255u || (film & 63u) - 1u >= R31_LOOKS) film = 0u;
    if (film != s_name.film) { s_name.film = (u8)film; s_name.fails = 0u; }
    if (!film && !s_name.used) return;
    const int d = pro_text_dot(W), h = 13 * d, left = W / 32;
    if (H < 12 * h || (film && left + name_w(film, d) > W)) return;
    /* The last row begins with three marks: the color of the text, a fixed one, and the film's number in blue. */
    const u32 back = abgr(12, 12, 12, 200), mark = abgr(13, 12, 12, 200), ink = pro_live_tint(UI_C_TEXT | 255u);
    for (u32 k = 0u; k < NAME_PLACES; ++k) {
        u32 *box = fb + name_y(H, h, k) * stride + left, *last = box + (h - 1) * stride;
        note_fresh(last, 3u);
        const u32 color = last[0], tag = last[2], old = (tag - back) >> 8;
        if (last[1] != mark || (tag - back) & 255u || old > 255u || (old & 63u) - 1u >= R31_LOOKS) continue;
        if (old == film && k == s_name.place && color == ink) return;
        const int w = name_w(old, d);
        if (left + w > W) continue;
        for (int i = 0; i < h; ++i) {
            u32 *p = box + i * stride;
            note_fresh(p, (u32)w);
            for (int j = 0; j < w; ++j) if (p[j] == back || p[j] == color || p[j] == mark || p[j] == tag) p[j] = 0u;
        }
        clean_rect_dcache((u32)(uintptr_t)fb, stride, W, H, left, name_y(H, h, k), w, h);
    }
    const u32 now = NOTE_TICKS();
    if (!film || (s_name.fails >= NAME_PLACES && now - s_name.tried < NAME_AGAIN)) return;

    const int y = name_y(H, h, s_name.place), w = name_w(film, d);
    for (int i = 0; i < h; ++i) {
        const u32 *p = fb + (y + i) * stride + left;
        note_fresh(p, (u32)w);
        for (int j = 0; j < w; ++j) if (p[j]) {
            s_name.tried = now;
            s_name.fails = s_name.fails < 252u ? (u8)(s_name.fails + 1u) : (u8)NAME_PLACES;
            s_name.place = (u8)((s_name.place + 1u) % NAME_PLACES);
            return;
        }
    }
    osd_fill_rect(fb, stride, W, H, left, y, w, h, back);
    const char *name = k_r64_film_name[film & 63u];
    osd_draw_str(fb, stride, W, H, left + 6 * d, y + 3 * d, name, d, ink);
    if (film >= 64u) osd_draw_str(fb, stride, W, H, left + 6 * d + pro_text_width(name, d), y + 3 * d, suffix(film), d, ink);
    u32 *last = fb + (y + h - 1) * stride + left;
    last[0] = ink; last[1] = mark; last[2] = back + (film << 8);
    clean_rect_dcache((u32)(uintptr_t)fb, stride, W, H, left, y, w, h);
    s_name.used = 1u;
    s_name.fails = 0u;
}
