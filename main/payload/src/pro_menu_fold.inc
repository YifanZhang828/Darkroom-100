/* SPDX-License-Identifier: GPL-2.0-only
 * The menu questions for choices of ours in a stock list (pro_menu_fold.h). Included by pro_native_menus.c. */
#if defined(__arm__)
#define STOCK_PRED(g, v)  ((uint32_t (*)(uint32_t, uint32_t))0x02170F44u)(g, v)
#define STOCK_STORE(g, v) ((void (*)(uint32_t, uint32_t))0x0215DEBCu)(g, v)
#else
#define STOCK_PRED(g, v)  0u
#define STOCK_STORE(g, v) ((void)0)
#define stock_menu_get(g) 0xFFu
#endif

static const ProFold *fold_of_group(uint16_t group) {
    for (uint32_t i = 0; i < PRO_FOLDS; ++i) if (k_pro_fold[i].group == group) return &k_pro_fold[i];
    return 0;
}
/* The fold a choice belongs to. 0 for a stock choice. */
static const ProFold *fold_of(uint16_t group, uint32_t value) {
    return value > PRO_FOLD_VAL && value < PRO_FOLD_VAL + 0x20u ? fold_of_group(group) : 0;
}
static uint16_t fold_own(const ProFold *f) { return (uint16_t)(PRO_DGRP_BASE + f->menu); }

#ifdef PRO_R64
/* The virtual rows are never passed to a native settings writer. A stock row
 * is the size/shape pair. Only the JPEG crop flag lives in extension RAM. */
static uint32_t r32_base(uint32_t v) { return 2u + (v - 1u) * 7u; }
#endif

/* 0 = can be chosen, 1 = greyed, 3 = not listed. */
static uint32_t fold_pred(const ProFold *f, uint32_t v) {
#ifdef PRO_R64
    if (f->group == R32_IMAGE_SIZE) {
        if (v - 1u >= 3u || !gfx_r32_size_available()) return 3u;
        return STOCK_PRED(R32_IMAGE_SIZE, r32_base(v));
    }
#endif
    if (v < f->first || (f->drive && movie_active())) return 3u;
    if (unsupported_row(fold_own(f), v) || !menu_option_available(f->menu, v)) return 3u;
    if (movie_choice_blocked(fold_own(f), v, 0u) || (!f->drive && blocked_by(f->menu, v) != PRO_NO_MENU)) return 1u;
    return f->base == NO_BASE ? 0u : STOCK_PRED(f->group, f->base);
}

/* The choice of ours that is on, 0 = a stock one is. */
static uint32_t fold_now(const ProFold *f) {
    const uint32_t v = gfx_pro_native_menus_get_val(f->menu);
#ifdef PRO_R64
    if (f->group == R32_IMAGE_SIZE) {
        if (!v || !gfx_r32_size_available()) return 0u;
        const uint32_t row = stock_menu_get(R32_IMAGE_SIZE);
        for (uint32_t i = 1; i <= 3u; ++i)
            if (row == r32_base(i) && !fold_pred(f, i)) return PRO_FOLD_VAL + i;
        return 0u;
    }
#endif
    if (v < f->first || (f->drive && movie_active()) || unsupported_row(fold_own(f), v) || !menu_option_available(f->menu, v) ||
        movie_choice_blocked(fold_own(f), v, 0u)) return 0u;
    return f->base == NO_BASE || stock_menu_get(f->group) == f->base ? PRO_FOLD_VAL + v : 0u;
}

static uint32_t drive_store_menu(uint32_t menu, uint32_t v);
/* 1 = handled, 0 = stock choice, 2+n = ask stock to store its own row n. */
static uint32_t fold_store(uint16_t group, uint32_t value) {
    const ProFold *f = fold_of(group, value);
#ifdef PRO_R64
    if (group == R32_IMAGE_SIZE) {
        if (gfx_r64_row_locked(group, value)) return 1u;
        if (f) {
            const uint32_t v = value - PRO_FOLD_VAL;
            if (fold_pred(f, v)) return 1u;
            (void)menu_store(fold_own(f), 1u);
            return 2u + r32_base(v);
        }
        if (value >= PRO_FOLD_VAL) return 1u;
        if (value < 21u && gfx_pro_native_menus_get_val(R64_ROW_WIDE))
            (void)menu_store(PRO_DGRP_BASE + R64_ROW_WIDE, 0u);
        return 0u;
    }
#endif
    if (f) {
        const uint32_t v = value - PRO_FOLD_VAL;
        if (fold_pred(f, v)) return 1u;
        if (f->drive) return drive_store_menu(f->menu, v);
        if (f->base != NO_BASE) STOCK_STORE(group, f->base);        /* comes back here as a stock choice */
        (void)menu_store(fold_own(f), v);
        return 1u;
    }
    f = fold_of_group(group);
    if (f && !f->drive && gfx_pro_native_menus_get_val(f->menu)) (void)menu_store(fold_own(f), 0u);
    return 0u;
}
