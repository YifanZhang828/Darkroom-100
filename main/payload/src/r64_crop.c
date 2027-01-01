/* SPDX-License-Identifier: GPL-2.0-only */
/* Digital crop on the front dial, 21:9 and what each photo keeps of them, for GFX100S 2.13.
 *
 * Crop: stock scales the JPEG from the full 4:3 area and cuts it to the chosen shape after that. The source window gets
 * smaller around its centre (r5_framing.c, geometry after xlxsui's GPL-2.0 digital_crop), so the crop works with every shape
 * and with L, M and S. The RAW stays whole.
 * 21:9: here is only the choice. r64_wide.c makes it. */
#include "r64.h"
#include "pro_message.h"
#include "pro_native_menus.h"
#include "r5_films.h"
#include "r5_framing.h"

#define R8(a)  (*(const volatile uint8_t *)(uintptr_t)(a))
#define R32(a) (*(const volatile uint32_t *)(uintptr_t)(a))
#define FN(a, ...) ((uint32_t (*)(__VA_ARGS__))(uintptr_t)(a))
#define INPUT ((const volatile uint8_t *)(uintptr_t)0x01C97EB8u)

/* Widths are multiples of 16, so 3/4 of them is even. 1.3, 1.6 and 2.06 are the windows R6.3 had. The scaler makes a picture of
 * full size from each of them. How far it can go on a camera is not known, and stock waits for it without an end (0x022B80D0), so
 * the two smallest windows are left to the smaller sizes: 2.5 is the most for L, 3 for M and 4 for S. */
static const struct { uint16_t zoom, width; } k_step[] = {
    { 100, 0 }, { 110, 10592 }, { 120, 9712 }, { 125, 9312 }, { 130, 8960 }, { 140, 8320 }, { 150, 7760 }, { 160, 7296 },
    { 180, 6464 }, { 200, 5824 }, { 206, 5664 }, { 225, 5184 }, { 250, 4656 }, { 300, 3888 }, { 400, 2912 } };
enum { STEPS = sizeof k_step / sizeof k_step[0], FULL = 11648, FILM_135 = 9552 };

static volatile uint32_t s_step;                            /* set with the dial. 0: the whole frame */
static volatile uint32_t s_gear;                            /* the front dial turns the crop now */
static volatile uint32_t s_output;
static volatile uint32_t s_wide;                            /* 21:9 is chosen */
static volatile uint32_t s_next;                            /* window of the next photo */

static uint32_t dial_on(void) {
    return r64_roll() || gfx_r31_applied() ? 0u : gfx_pro_native_menus_get_val(R64_ROW_DIAL);
}
static uint32_t still(void) { return INPUT[0] - 0x21u < 4u; }
static uint32_t in_35mm(void) { return INPUT[0x52C] == 1u || INPUT[0x58D]; }
static uint32_t most(uint32_t size) { return size - 1u < 2u ? STEPS - 3u + size : STEPS - 3u; }
/* The step in use. The dial keeps its own when the owner takes a larger size for a while. */
static uint32_t step_now(void) {
    const uint32_t step = s_step, end = most(INPUT[0x6B]);
    return step < end ? step : end;
}

uint32_t gfx_r64_wide(void) {
    uint32_t chosen = s_wide;
    return chosen && (chosen & r32_size_bit());
}
uint32_t gfx_r31_output(void) { return s_output; }
#include "r31_prime.inc"

uint32_t gfx_r64_gear(void) { return s_gear && dial_on(); }
uint32_t gfx_r64_zoom100(void) {
    /* The native end of the ordinary dial has a zero-width crop. This is
     * the idle redraw path. Virtual lenses still need a focal-length query. */
    if (!s_step && __atomic_load_n(&g_pro_menu_state.values[R64_ROW_DIAL], __ATOMIC_ACQUIRE) < 2u) return 0u;
    const uint32_t mode = dial_on(), w = user_width(mode);
    if (!w) return 0u;
    return mode == 1u ? k_step[step_now()].zoom : (FULL*100u+w/2u)/w;
}

/* The part of the sensor's width that the next photo uses, 0 for all of it. The view shows it as a frame. */
uint32_t gfx_r64_frame(void) {
    if (r64_roll()) return r64_roll_format() == R64_135 ? FILM_135 : 0u;
    return user_width(dial_on());
}

/* Decide on the source window, not the printed factor or remembered lens.
 * A virtual lens which falls below its MP floor suppresses the old crop
 * even at its zero step, as r31_framed() does when the JPEG is made.
 * A guide, a wide aspect ratio, 35 mm mode and RAW-only never count. */
static uint32_t tele_width(uint32_t w) { return w && w <= FULL / 2u; }
uint32_t gfx_r323_tele(void) {
    if (!still() || r64_roll() || gfx_r31_applied() || INPUT[0x71] == 1u ||
        INPUT[0x6B] > 2u || in_35mm()) return 0u;
    const uint32_t mode = __atomic_load_n(&g_pro_menu_state.values[R64_ROW_DIAL], __ATOMIC_ACQUIRE);
    if (s_step || mode >= 2u) {
        const uint32_t w = gfx_r64_frame();
        if (w || mode >= 2u) return tele_width(w);
    }
    /* SURROUND VIEW has three real crops and three guides of the same
     * widths. Only the last real crop qualifies, at L 4:3. */
    return !INPUT[0x6B] && !INPUT[0x70] &&
           __atomic_load_n(&g_pro_menu_state.values[PRO_MENU_SURROUND_VIEW], __ATOMIC_ACQUIRE) == R5_CROP + 2u;
}

/* ---- What a photo keeps ---- */
/* Stock fills the record of each photo once (0x02313D20). From then on the photo has its own window and film, whatever the
 * dial and the menu do while it is worked on. A record is used again for later photos, each time it is filled again. */
enum { SHOTS = 128, CINESTILL = 12 };                      /* as many as stock has records, so none is ever lost */
__attribute__((section(".pro_late_state"), aligned(8))) static R64Shot s_shot[SHOTS];
static volatile uint32_t s_at;

static uint32_t find(const uint8_t *job) {
    uint32_t i = 0u;
    while (i < SHOTS && s_shot[i].job != job) ++i;
    return i;
}
static uint32_t place(const uint8_t *job) {
    const uint32_t i = find(job);
    return i < SHOTS ? i : __atomic_fetch_add(&s_at, 1u, __ATOMIC_ACQ_REL) % SHOTS;
}
R64Shot *gfx_r64_shot(const uint8_t *job) {
    const uint32_t i = find(job);
    return i < SHOTS ? &s_shot[i] : 0;
}
/* 1: the picture is made on stock's standard film, because the film comes from us. */
static uint8_t treatments(uint32_t film, uint32_t jpg, uint32_t roll) {
    const uint32_t glow = film == CINESTILL || film == 46u || film == 47u;
    return (uint8_t)((roll & R64_DATE ? R64_MARK_DATE : 0u) |
        (jpg && glow ? R64_MARK_GLOW : 0u) |
        (jpg && gfx_r31_emulsion(film) ? R31_MARK_GRAIN : 0u) |
        gfx_r31_filter(film) << R31_FILTER_AT);
}
__attribute__((used)) uint32_t gfx_r64_photo(const uint8_t *job) {
    const uint32_t i = place(job);
    s_shot[i].job = 0;
    __asm__ volatile("dmb ish" ::: "memory");
    const uint32_t roll = r64_roll(), pinned = roll ? 0u : gfx_r322_pinned();
    const uint32_t film = pinned ? pinned : gfx_r64_film_now();
    const uint32_t output = roll ? 0u : gfx_r31_applied();
    /* A pending crop from the previous dial position must never enter
     * a full-field still during the settings transition. */
    s_shot[i].window = (uint16_t)(roll ? gfx_r64_frame() : output ? 0u : s_next);
    s_shot[i].film = (uint8_t)film;
    /* Light and emulsion texture belong only to JPEG-only exposures. */
    s_shot[i].fixed = (uint8_t)!!pinned;
    s_shot[i].marks = treatments(film, roll || pinned || (!INPUT[0x71] && !INPUT[4]), roll);
    s_shot[i].zone = (uint8_t)r64_roll_zone(roll); /* latch the chosen city at exposure */
    s_shot[i].style = roll & R64_DATE ? (uint16_t)gfx_r322_style() : 0u;
    const uint32_t wide = gfx_r64_wide_used(), process = gfx_r31_process(film);
    const uint32_t kind = wide ? wide-1u : output == R31_HALF ? 0u :
                          output || (!roll && g_pro_menu_state.values[R64_ROW_DIAL] >= 2u) ? 3u : 0u;
    s_shot[i].flags = (uint8_t)(((pinned || !INPUT[4]) ? R64_SHOT_SINGLE : 0u) | (roll ? R64_SHOT_ROLL : 0u) |
                                (kind << R31_PANO_AT) | (process << R31_LOOK_AT) |
                                (!INPUT[4] && output >= R31_HALF ? R31_ASK : 0u));
    s_shot[i].wide = (uint8_t)!!wide;
    s_shot[i].done = 0u;
    s_shot[i].lit = 0u;
    __asm__ volatile("dmb ish" ::: "memory");
    s_shot[i].job = job;
    /* Never let the two alternating native preview bases tint a
     * physical film's JPEG. Native and digital choices keep their base. */
    return roll || pinned || r322_print() || gfx_pro_natcolor_mode();
}
/* An ISO, white balance or film simulation bracket is one exposure, developed three times. Stock copies the first record for the other
 * two photos (0x022D9CE4), and these never come past 0x02313D20. They get the note of the first, before any of the three is developed. */
__attribute__((used)) void r64_copied(const uint8_t *job, const uint8_t *from) {
    const uint32_t at = find(from), i = place(job);
    if (at == SHOTS) { (void)gfx_r64_photo(job); return; }
    s_shot[i].job = 0;
    __asm__ volatile("dmb ish" ::: "memory");
    s_shot[i].window = s_shot[at].window;
    s_shot[i].film = s_shot[at].film;
    s_shot[i].marks = s_shot[at].marks;
    s_shot[i].zone = s_shot[at].zone;
    s_shot[i].style = s_shot[at].style;
    s_shot[i].fixed = s_shot[at].fixed;
    s_shot[i].flags = (uint8_t)(s_shot[at].flags & ~R31_STATUS); /* brackets never borrow a single photo’s block */
    s_shot[i].wide = s_shot[at].wide != 0u;                 /* 2 would mean that its JPEG is cut already */
    s_shot[i].done = 0u;
    s_shot[i].lit = 0u;
    __asm__ volatile("dmb ish" ::: "memory");
    s_shot[i].job = job;
}
/* 0x022D9D30 in 0x022D9CE4: r0 = the first record, r5 = the new one. Replaces "mov r4, r0". */
__attribute__((naked)) void gfx_r64_tramp_copied(void) {
    __asm__ volatile(
        "mov r4, r0\n"
        "mov r1, r0\n"
        "mov r0, r5\n"
        "b r64_copied\n");
}
/* The picture is about to be made. Its colours are the menu's of this moment, as in R6.3: there is room for the tables of two films,
 * and the view needs one. After a series, a film chosen while photos still wait is theirs too. So the film in the file, the range of
 * the HDR map and the glow follow it. Loaded rolls and accepted physical
 * single frames retain the film at exposure, including across C banks. */
void gfx_r64_refilm(const uint8_t *job) {
    const uint32_t i = find(job), film = gfx_r64_film_now();
    if (i == SHOTS || job[0x935] || s_shot[i].fixed || r64_roll() || (s_shot[i].flags & R64_SHOT_ROLL)) return;
    s_shot[i].flags = (uint8_t)((s_shot[i].flags & ~(3u << R31_LOOK_AT)) | gfx_r31_process(film) << R31_LOOK_AT);
    s_shot[i].film = (uint8_t)film;
    s_shot[i].marks = treatments(film, (s_shot[i].flags & R64_SHOT_SINGLE) && !job[0x906], 0u);
}
uint32_t gfx_r64_window(const uint8_t *job) {
    if (job[0x935]) return 0u;                              /* a RAW that Playback converts */
    const uint32_t i = find(job), window = i < SHOTS ? s_shot[i].window : r64_roll() ? gfx_r64_frame() : s_next,
                   least = k_step[most(job[0x8D8])].width;  /* of the size this photo has */
    return window && window < least ? least : window;
}
uint32_t gfx_r64_film(const uint8_t *job) {
    if (job[0x935]) return 0u;
    const uint32_t i = find(job);
    return i < SHOTS ? s_shot[i].film : gfx_r64_film_now();
}

/* 0x02313E90 in 0x02313D20, r4 = record. Replaces "ldr r0, [r11, #8]", which loads the film that goes to +0x8E0. */
__attribute__((naked)) void gfx_pro_tramp_natcolor_photo(void) {
    __asm__ volatile(
        "push {r0-r3, r12, lr}\n"
        "mov r0, r4\n"
        "bl gfx_r64_photo\n"
        "cmp r0, #0\n"
        "pop {r0-r3, r12, lr}\n"
        "movne r0, #0\n"
        "strbne r0, [r4, #0x8e0]\n"
        "ldr r0, [r11, #8]\n"
        "ldr pc, [pc, #-4]\n"
        ".word 0x02313E94\n");
}

/* ---- The UI task ---- */
/* press: a full press that stock is about to get. Between photos the next one follows the dial, after that the press counts. */
uint32_t gfx_r64_crop_event(uint32_t press) {
    const uint32_t quiet = gfx_r64_quiet();
    if (press || quiet) s_next = gfx_r64_frame();
    if (!quiet || R8(0x01B08A24u) || !still()) return 0u;   /* a list in the menu stores a choice before the owner takes it */
    const uint32_t output = r64_roll() ? 0u : gfx_pro_native_menus_get_val(R31_ROW_OUTPUT);
    /* Freeze the whole set on close. A later dial change selects its own
     * bank even when no menu event precedes the next settings refresh. */
    const uint32_t bits = __atomic_load_n(&g_pro_menu_state.values[R64_ROW_WIDE], __ATOMIC_ACQUIRE);
    const uint32_t want = !r64_roll() && !output && bits < 128u ? bits : 0u;
    if (want == s_wide && output == s_output) return 0u;
    s_output = output;
    s_wide = want;
    return 1u;
}

/* Is there a function of stock's in place 0, 1 or 2 of the front dial? The same two calls as in 0x020D8950. */
static uint32_t has(uint32_t at) { return FN(0x0102572Cu, uint32_t)(FN(0x01025668u, uint32_t)(0x322u + at)); }
static uint32_t setting(uint32_t id) { return FN(0x01021470u, uint32_t, uint32_t)(id, 0u); }
static uint32_t last(void) {
    const uint32_t all = (setting(0x322u) | setting(0x323u) | setting(0x324u)) & 0xFFFFu, at = setting(0x326u) & 255u;
    if (!(all & (all - 1u)) || at >= 2u) return 1u;         /* stock doesn't switch with one function */
    for (uint32_t i = at + 1u; i < 3u; ++i) if (has(i)) return 0u;
    return 1u;
}

/* 0x020D8950, the press of the front dial: stock goes through its functions, and the crop comes after the last of them.
 * 1: done here. */
__attribute__((used)) uint32_t r64_dial_press(uint32_t why) {
    if (why != 4u) return 0u;
    if (gfx_r64_gear()) {                                   /* on to stock's first function, the factor stays */
        s_gear = 0u;
        gfx_pro_msg_refresh();
        return 0u;
    }
    s_gear = 0u;
    if (!dial_on() || !still() || !last()) return 0u;
    if (in_35mm()) { (void)gfx_r64_say(R64_SAY_CROP_35); return 0u; }
    s_gear = 1u;
    return gfx_r64_say(R64_SAY_CROP);
}
__attribute__((naked)) void gfx_r64_tramp_dial_press(void) {
    __asm__ volatile(
        "push {r0, lr}\n"
        "bl r64_dial_press\n"
        "cmp r0, #0\n"
        "pop {r0, lr}\n"
        "bxne lr\n"
        "push {r4, r5, r11, lr}\n"
        "ldr pc, [pc, #-4]\n"
        ".word 0x020D8954\n");
}

/* 0x020D927C, a turn of a dial. act 0 asks whether the turn does something. Stock's answer for a turn that is done is 3. */
__attribute__((used)) uint32_t r64_dial_turn(uint32_t id, uint32_t act) {
    if (id - 0x43u > 1u || !gfx_r64_gear() || !still()) return 0u;
    if (FN(0x020ADE58u, uint32_t)(0x38u)) return 0u;        /* stock's own first question: the dial is locked */
    const uint32_t exposing = R8(0x01CC27BCu);
    if (!act || exposing == 1u || exposing == 2u) return 3u;
    if (in_35mm()) { (void)gfx_r64_say(R64_SAY_CROP_35); return 3u; }
    const uint32_t up = (id == 0x44u) != !!setting(0x32Au), step = step_now();  /* the owner's dial direction */
    const uint32_t mode = dial_on();
    if (mode > 1u) turn_prime(mode,up);
    else if (up ? step < most(INPUT[0x6B]) : step) s_step = up ? step + 1u : step - 1u;
    if (gfx_r64_quiet()) s_next = gfx_r64_frame();
    /* Nonzero steps used to need no settings message. Wake on entry and
     * exit at 2x too, even with CLARITY at zero. The UI coalesces turns. */
    if (mode > 1u || !step || !s_step ||
        tele_width(k_step[step].width) != tele_width(k_step[step_now()].width)) gfx_r64_wake();
    (void)gfx_r64_say(R64_SAY_CROP);
    return 3u;
}
__attribute__((naked)) void gfx_r64_tramp_dial_turn(void) {
    __asm__ volatile(
        "push {r0-r3, r12, lr}\n"
        "ldrb r1, [sp, #0x4c]\n"                            /* the flag at +0x34 of the caller's frame */
        "bl r64_dial_turn\n"
        "cmp r0, #0\n"
        "strne r0, [sp]\n"
        "pop {r0-r3, r12, lr}\n"
        "bxne lr\n"
        "sub sp, sp, #0x10\n"
        "ldr pc, [pc, #-4]\n"
        ".word 0x020D9280\n");
}
