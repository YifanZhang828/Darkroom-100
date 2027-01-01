/* SPDX-License-Identifier: GPL-2.0-only */
/* A roll of film on GFX100S 2.13.
 *
 * The UI task owns the 80-byte record. Schema 4 retains the original OFF/GMT
 * layout. Schema 5 ends a partial roll. Schema 6 preserves a selected city.
 * Schemas 7/8 are V3.1 active/ended records. Word 18 stores the original
 * zone, development at bit 6, filter at bit 8 and fine texture at bit 11. Schemas 9/10 append the
 * non-default date style at bit 12. Default styles keep the original record format.
 * Two files on the card in slot 1 take turns, see r64_roll_card.inc.
 *
 * Stock works out its settings in use ($INPUT) from the owner's stored ones at one place, 0x01195BA0. For a roll, some of
 * them are covered right after that, in the working copy only. The stored settings never change, and without the cover
 * stock's own values are back. What stock can't mix with single frames (drive, multiple exposure, merges, 35 mm mode) is not
 * covered. There the full press takes no photo, and a line says why.
 *
 * A frame counts when stock reports its JPEG as written to the card. */
#include "r64.h"
#include "r5_films.h"
#include "pro_hdr_heif_neon.h"
#include "pro_lens.h"
#include "pro_message.h"
#include "pro_multiframe.h"
#include "pro_native_menus.h"
#include "pro_sd_ready.h"
#include "pro_soft_sleep.h"
#include "pro_stack_series.h"

#define R8(a)  (*(const volatile uint8_t *)(uintptr_t)(a))
#define R16(a) (*(const volatile uint16_t *)(uintptr_t)(a))
#define R32(a) (*(const volatile uint32_t *)(uintptr_t)(a))
#define FN(a, ...) ((uint32_t (*)(__VA_ARGS__))(uintptr_t)(a))
#define INPUT ((volatile uint8_t *)(uintptr_t)0x01C97EB8u)
#define TICKS  R32(0x0005C104u)                             /* 10 ms */
#define UI_MODE R8(0x01CBFC98u)                             /* 3 shooting, 4 Playback, 5 and 6 their menus */
#define UI_NEXT R8(0x01CBFC9Bu)
#define MENU_OPEN R8(0x01B08A24u)

/* The keys as stock's table at 0x01591E24 numbers them. */
enum {
    EV_OK = 1u, EV_S1 = 7u, EV_S2 = 8u, EV_BACK = 9u, EV_PLAY = 0x0Au, EV_DRIVE = 0x11u, EV_REAR_PUSH = 0x24u, EV_Q = 0x2Bu,
    EV_FN1 = 0x203Fu, EV_FN2 = 0x37u, EV_FN3 = 0x38u,
    EV_LEVER = 0x3Au, EV_LEVER_PUSH = 0x42u, EV_FRONT_PUSH = 0x2022u, EV_AE_LOCK = 0x2026u, EV_AF_ON = 0x2028u, EV_VIEW = 0x2039u,
    EV_DELETE = 0x2046u, EV_DIAL_FIRST = 0x300Au, EV_DIAL_LAST = 0x3018u, EV_EYE = 0x2Cu, EV_TOUCH = 0xB00Du,
    EV_TOUCH_LAST = 0xB016u, REPEAT = 0x400u, RELEASE = 0x800u, KIND = 0xC00u
};
/* Other events. TAKEN, REFUSED and DONE answer a message to the capture task. ECO: stock's STUDIO ECO is to switch the displays off.
 * CLARITY: stock found another CLARITY in use than the one the owner stored (0x02131E80), and is to work the settings out again. */
enum { EV_TAKEN = 0x8053u, EV_REFUSED = 0x8054u, EV_DONE = 0x8029u, EV_ECO = 0xA02Du, EV_CLARITY = 0xA0C2u, EV_OURS = 0xAFF2u };
enum { IO_NONE, IO_READ, IO_WRITE };

/* $INPUT. The names are stock's own, from the text its setters log. */
enum {
    IN_MODE = 0x00, IN_DRIVE = 0x04, IN_METER = 0x5C, IN_SIZE = 0x6B, IN_QUALITY = 0x6D, IN_ASPECT = 0x70, IN_RAW = 0x71, IN_COLOR = 0x7B,
    IN_FILM = 0x79, IN_MULTI = 0x80, IN_FILM_VIEW = 0xCE, IN_HIGHLIGHT = 0x51C, IN_SHADOW = 0x51D, IN_GRAIN = 0x522,
    IN_PANEL = 0xB2, IN_MONITOR = 0xB3, IN_NO_LIGHT = 0xC9, IN_NO_LENS = 0x53B, IN_ADAPTER = 0x548, IN_DISTORTION = 0x549,
    IN_GRAIN_SIZE = 0x523, IN_35MM = 0x52C, IN_CHROME = 0x578, IN_BLUE = 0x579, IN_REVIEW = 0x9E, IN_LAST = 0x57D, IN_35MM_CROP = 0x58D,
    IN_DEPTH = 0x5A0, IN_SKIN = 0x5A1, IN_ECO = 0x5A5, IN_CLARITY = 0x5AB
};

/* ---- The films and sizes ---- */
static const struct { uint8_t film, sold; uint32_t model; uint16_t code, radius; uint8_t chroma; uint16_t ev100; uint32_t contrast; } k_stock[R64_FILMS] = {
#include "r64_stock.inc"
};
static const uint16_t k_ev[R31_LOOKS+1] = {
#include "r64_ev.inc"
};
const char *const k_r64_film_name[R31_LOOKS+1] = {
#include "r64_film_names.inc"
};
static const char *const k_short[R64_FILMS] = {
    "PORTRA 400", "PRO 400H", "KODACHROME 64", "EKTACHROME E100", "NATURA 1600", "CINESTILL 800T", "GOLD 200", "EKTAR 100",
    "TRI-X 400", "HP5 PLUS", "DELTA 100", "XP2 SUPER", "ORTHO PLUS 80", "SFX 200",
#include "r31_extra_short.inc"
};
/* The choices of ROLL FORMAT: size, frames, the k_stock mark it needs, stock's number for the shape. */
static const struct { uint8_t size, frames, needs, shape; char name[5]; } k_format[R64_FORMATS] = {
    { R64_135, 24, 1, 1, "135" }, { R64_135, 36, 2, 1, "135" }, { R64_645, 16, 4, 0, "645" }, { R64_66, 12, 4, 3, "6X6" },
    { R64_67, 10, 4, 6, "6X7" }, { R64_68, 9, 4, 0, "6X8" }, { R64_69, 8, 4, 1, "6X9" },
    { R31_612, 6, 4, 2, "6X12" }, { R31_617, 4, 4, 2, "6X17" }
};

uint32_t gfx_r64_film_ev100(uint32_t film) { return film <= R31_LOOKS ? k_ev[film] : 0u; }

static uint32_t stock_of(uint32_t film) {
    uint32_t i = 0u;
    while (i < R64_FILMS && k_stock[i].film != film) ++i;
    return i;
}
uint32_t gfx_r31_grain_model(uint32_t film, R31Grain *g) {
    static const R31Grain cine[9] = {
#include "r31_cine_grain.inc"
    };
    if (!g) return 0u;
    const uint32_t i = stock_of(film);
    if (i < R64_FILMS) {
        g->code = k_stock[i].code;
        g->radius = k_stock[i].radius;
        g->chroma = k_stock[i].chroma;
        g->family = (uint8_t)(k_stock[i].model >> 8);
    } else if (film == 5u || film - 17u < 8u) {
        *g = cine[film == 5u ? 0u : film - 16u];
    } else return 0u;
    r31_texture(film,g);
    return 1u;
}
static uint32_t format_of(uint32_t size, uint32_t frames) {
    uint32_t i = 0u;
    while (i < R64_FORMATS && !(k_format[i].size == size && k_format[i].frames == frames)) ++i;
    return i;
}
uint32_t gfx_r64_format_ok(uint32_t film, uint32_t format) {
    return film < R64_FILMS && format < R64_FORMATS && (k_stock[film].sold & k_format[format].needs);
}
/* ROLL FORMAT keeps the owner's choice. A film that was never sold that way shows, and loads, its first format. */
uint32_t gfx_r64_format_shown(uint32_t film, uint32_t format) {
    for (uint32_t i = 0u; i < R64_FORMATS && !gfx_r64_format_ok(film, format); ++i) format = i;
    return format;
}

/* ---- The record ---- */
enum { MAGIC = 0x34364C52u, SCHEMA = 4u, ENDED = 5u, ZONED = 6u, DEVELOP = 7u, DEVELOP_END = 8u, STAMP = 9u, STAMP_END = 10u, WORDS = R64_RECORD / 4u };
typedef struct {
    uint32_t magic, schema, revision, serial, film, format, frames, used, mode, token, pending;
    uint32_t model, code, radius, chroma, ev100, contrast, date, date_zone, crc;
} Roll;
_Static_assert(sizeof(Roll) == R64_RECORD, "the record of the R6.4 library");

static uint32_t checksum(const Roll *r) {                   /* CRC-32/ISO-HDLC of all but the last word */
    const uint32_t *w = (const uint32_t *)(const void *)r;
    uint32_t c = 0xFFFFFFFFu;
    for (uint32_t i = 0u; i < WORDS - 1u; ++i) {
        c ^= w[i];
        for (uint32_t k = 0u; k < 32u; ++k) c = (c >> 1) ^ ((0u - (c & 1u)) & 0xEDB88320u);
    }
    return ~c;
}
static void seal(Roll *r) { r->revision++; r->crc = checksum(r); }
static void blank(Roll *r) {
    volatile uint32_t *w = (volatile uint32_t *)(void *)r;
    for (uint32_t i = 0u; i < WORDS; ++i) w[i] = 0u;
    r->magic = MAGIC; r->schema = SCHEMA;
    seal(r);
}

static void copy(Roll *to, const uint8_t *from) {           /* by byte: no call of memcpy */
    for (uint32_t i = 0u; i < R64_RECORD; ++i) ((volatile uint8_t *)to)[i] = from[i];
}

/* The date mask is an extension to word 18. A zero mask writes the
 * original record verbatim. An older reader cannot mistake a new roll
 * for one it understands. A valid mask always has a selected city. */
static uint32_t stamp_ok(uint32_t style) {
    return (style & 31u) < 30u && (style >> 5 & 15u) < 10u && (style >> 9) < 3u;
}
static uint32_t ended(uint32_t schema) {
    return schema == ENDED || schema == DEVELOP_END || schema == STAMP_END;
}
/* 0: damaged. An empty record has the serial 0. */
static uint32_t valid(const Roll *r) {
    if (r->magic != MAGIC || (r->schema < SCHEMA || r->schema > STAMP_END) || !r->revision || r->crc != checksum(r)) return 0u;
    if (!r->serial) return r->schema == SCHEMA && r->revision == 1u && !r->film && !r->used && !r->frames;
    /* Schema 5 is only an explicitly ended partial roll. Preserve the actual
     * number of successful saves. It must never resume or fabricate frames. */
    if (ended(r->schema) && (r->pending || r->used >= r->frames)) return 0u;
    const uint32_t s = stock_of(r->film), f = format_of(r->format, r->frames);
    /* The numbers of the film are not compared: a later version may have better ones, and the roll goes on with those. */
    const uint32_t zone = r->date_zone & 63u, process = r->date_zone >> 6 & 3u, filter = r->date_zone >> 8 & 7u;
    const uint32_t emulsion = r->date_zone >> 11 & 1u, style = r->date_zone >> 12;
    if ((r->schema >= STAMP) != !!style || (style && (!zone || !stamp_ok(style)))) return 0u;
    if ((r->schema >= DEVELOP) != (process || filter || emulsion || style || r->format >= R31_612 || r->film>32u) ||
        filter >= R31_FILTERS || (filter && !r31_bw(r->film))) return 0u;
    if (!gfx_r64_format_ok(s, f) || r->date != (zone != 0u) || zone >= R64_DATE_CHOICES) return 0u;
    if ((r->schema == SCHEMA && r->date_zone > 1u) || (r->schema == ZONED && r->date_zone < 2u)) return 0u;
    return r->mode - 1u < 4u && r->pending <= 1u && r->used <= r->frames &&
           r->pending <= r->frames - r->used && r->token >= r->used + r->pending &&
           r->serial < r->revision && r->token < r->revision;
}

/* ---- State, UI task only but for the two words ---- */
volatile uint32_t g_r64_roll;
/* Frames of rolls written so far. And of all photos: those without the date or the light around lamps they should have, and those
 * that stayed 16:9. The saving task only adds. */
static volatile uint32_t s_saved, s_lack[3];
static struct {
    Roll r;
    uint8_t known, on, back, which, io, damaged, tries;
    uint8_t choice, armed, ending;                          /* UI task only, never restored from menu values */
    uint8_t single, selected;                               /* ordinary stock in $INPUT and last observed by the UI */
    uint32_t asked;
    uint8_t dirty, gone;                                    /* writes of the record to do; the card was out */
    uint8_t want, open, taken, owe, polls;                  /* the settings, see renew() */
    uint8_t ate_s2, ate_play, kicked, unseen;               /* the first two: see keys() */
    uint16_t shot;                                          /* stock's number of the newest photo, see begun() */
    uint32_t handle, poll;
    uint32_t counted, lack[3], passed, again, timer, sent;
    uint32_t say, said;                                     /* what the box says, and since when */
    volatile uint32_t due;                                  /* what it still has to say, by the bits of R64_SAY_ */
} S;

static void publish(void) {
    const Roll *r = &S.r;
    uint32_t w = 0u;
    if (S.on) w = r->film | (r->format > 7u ? 7u : r->format) << R64_FORMAT_AT |
                  r->used << R64_USED_AT | (r->date_zone >> 6 & 3u) << R31_PROC_AT | r->frames << R64_FRAMES_AT;
    if (S.on && r->date) w |= R64_DATE | ((r->date_zone & 63u) - 1u) << R64_ZONE_AT;
    __atomic_store_n(&g_r64_roll, w, __ATOMIC_RELEASE);
}

/* The queue of the UI task: id, sub code, 48 bytes. Never waits. RELEASE is a bit of the id here: stock moves it into the event's third
 * word as it takes the message out (0x020ACB94). */
static uint32_t post(uint32_t id, uint32_t sub) {
    uint32_t m[14];
    for (uint32_t i = 0u; i < 14u; ++i) ((volatile uint32_t *)m)[i] = 0u;
    m[0] = id;
    m[1] = sub;
    __asm__ volatile("" ::: "memory");
    return FN(0x012CB064u, void *)(m);
}
void gfx_r64_wake(void) { post(EV_OURS, 0u); }

/* Both run in the timer tick. A one-shot slot is free again by then. */
static void tick(uint32_t id) { (void)id; S.timer = 0u; gfx_r64_wake(); }
static void tock(uint32_t id) { (void)id; S.poll = 0u; gfx_r64_wake(); }
static void timer(uint32_t ms, void (*fn)(uint32_t), uint32_t *slot) {
    if (!*slot && FN(0x01296C04u, uint32_t, uint32_t, void (*)(uint32_t), uint32_t *)(ms, 0u, fn, slot)) *slot = 0u;
}
static void later(uint32_t ms) { timer(ms, tick, &S.timer); }

/* Both screens off. Stock has this state itself: with VIEW MODE at EVF ONLY + EYE SENSOR and no eye at the finder, the picture is
 * on the LCD and the light of the LCD is off. Its two settings are covered, and all that hangs on them follows. The camera stays on. */
enum { LIT, DARK_NEXT, DARK };
static volatile uint32_t s_dark;                            /* written by the UI task */
static uint32_t s_lit_by;
uint32_t gfx_r64_dark(void) { return s_dark == DARK || (INPUT[IN_NO_LIGHT] == 1u && !INPUT[IN_PANEL]); }     /* also stock's own */

/* What became of a photo is told until its box had its whole time, one after the other. The answer to a key goes in front. */
enum {
    RESULTS = 1u << R64_SAY_COMPLETE | 1u << R64_SAY_NOT_SAVED | 1u << R64_SAY_NO_DATE | 1u << R64_SAY_NO_GLOW | 1u << R64_SAY_UNCUT
};
_Static_assert(R64_SAY_COUNT <= 32, "one bit each");
static uint32_t result_box(uint32_t id) {
    return id >= R31_SAY_L || (1u << id & RESULTS);
}
enum { SHOW = 300u };                                       /* ticks of a box */
uint32_t gfx_r64_say(uint32_t what) {
    if (result_box(what)) {
        (void)__atomic_or_fetch(&S.due, 1u << what, __ATOMIC_ACQ_REL);
        if (!(result_box(S.say))) S.say = 0u;
    } else {
        S.said = TICKS;
        S.unseen = (uint8_t)gfx_r64_dark();
        S.say = what;
    }
    gfx_pro_msg_refresh();
    return 1u;
}

uint32_t gfx_r64_quiet(void) {
    const uint32_t exposing = R8(0x01CC27BCu);
    return FN(0x0210098Cu, void)() && exposing != 1u && exposing != 2u && !(R32(0x01CBF4D8u) & 0x2008u);
}
static uint32_t movie(void) { return R16(0x01CC6424u) == 0x208u || (R32(0x01CBF518u) & 0x04000000u); }
static uint32_t shooting(void) { return UI_MODE == 3u && !UI_NEXT; }
static uint32_t awake(void) { return gfx_pro_soft_sleep_get_state() == PRO_SS_STATE_AWAKE; }
static uint32_t stills(void) { return INPUT[IN_MODE] - 0x21u < 4u; }
/* All 43 roll stocks and the nine cinema emulsions have a nominal EI.
 * Read the actual bank value: the normal getters themselves ask for the
 * film's fixed values. Never infer a film from a name, a roll counter or
 * the last picture. In particular, a digital preset and a factory
 * simulation stay fully adjustable. */
uint32_t gfx_r322_choice(uint32_t id) {
    const uint32_t film = id - R5_FIRST + 1u;
    return gfx_r31_ei(film, 0u) ? film : 0u;
}
uint32_t gfx_r322_single(void) {
    if (!stills() || (UI_MODE | 2u) == 6u || r64_roll() || movie()) return 0u;
    return gfx_r322_choice(__atomic_load_n(&g_pro_menu_state.pro_film_sim_mode, __ATOMIC_ACQUIRE));
}
/* A C bank can change or be copied between the shutter and the two
 * colour passes. Do not undo the new bank or write its preferences.
 * Publish only the ID used by the accepted exposure. Only the UI owns
 * transitions. Pixel and saving tasks read it without calling the UI. */
/* Low byte is an emulsion ID, or (with OWNER_LOOK) the unmodified
 * native/digital menu byte. Zero is a valid native choice. Keep the
 * previous non-physical behaviour between two unprotected settings.
 * Only crossing into an emulsion uses the saved byte. */
enum { OWNER_LOOK = 0x100u };
static uint32_t s_print;
static uint32_t print_word(void) { return __atomic_load_n(&s_print, __ATOMIC_ACQUIRE); }
uint32_t gfx_r322_pinned(void) {
    const uint32_t id = print_word();
    return id & OWNER_LOOK ? 0u : id;
}
uint32_t r322_print(void) {
    const uint32_t id = print_word();
    return id & OWNER_LOOK ? 0u : id ? id : gfx_r322_single();
}
uint32_t gfx_r322_render_mode(uint32_t current) {
    const uint32_t id = print_word();
    return (id & OWNER_LOOK) && gfx_r322_choice(current) ? id & 255u : current;
}
static void print_idle(void) {
    if (print_word() && gfx_r64_quiet()) __atomic_store_n(&s_print, 0u, __ATOMIC_RELEASE);
}
uint32_t gfx_r31_process(uint32_t film) {
    uint32_t w = r64_roll();
    if (w) return (w & R64_FILM) == film ? r31_process(w) : 0u;
    return 0u;                                             /* always box speed outside a roll */
}
static uint32_t chosen_filter(uint32_t film) {
    uint32_t v=__atomic_load_n(&g_pro_menu_state.values[R31_ROW_FILTER],__ATOMIC_ACQUIRE);
    return r31_bw(film) && v<R31_FILTERS ? v : 0u;
}
uint32_t gfx_r31_filter(uint32_t film) {
    uint32_t w=r64_roll();
    if (w) return (w&R64_FILM)==film ? S.r.date_zone >> 8 & 7u : 0u;
    return stills() && !gfx_r31_ei(film, 0u) ? chosen_filter(film) : 0u;
}
static uint32_t chosen_emulsion(void) {
    return __atomic_load_n(&g_pro_menu_state.values[R31_ROW_GRAIN],__ATOMIC_ACQUIRE) == 1u;
}
uint32_t gfx_r31_emulsion(uint32_t film) {
    uint32_t w = r64_roll();
    if (w) return (w & R64_FILM) == film ? S.r.date_zone >> 11 & 1u : 0u;
    return (film && film == gfx_r322_pinned()) ||
           (stills() && !INPUT[IN_MULTI] && !INPUT[IN_DRIVE] && gfx_r31_ei(film, 0u));
}
static volatile uint32_t s_applied;
uint32_t gfx_r31_applied(void) { return s_applied; }                    /* P, S, A and M: not for movies */
static uint32_t held(uint32_t key) { return FN(0x01158E40u, uint32_t)(key) == 1u; }

/* ---- Stock's settings in use ---- */
/* What S.want asks for, see renew(). */
enum { SCREENS = 1u, PHOTO = 2u, OWNER = 4u, METER = 8u };              /* the displays only; photos too; and after a roll */
/* PHOTOMETRY in the stills menu, SHOOTING SETTING page 2, first
 * row. The third choice (SPOT) is row 2, working selector 1. Use the
 * camera's conversion, not an EXIF or a tethering property number.
 * replay_v323_meter checks all four selections in both directions.
 *
 * Stock refreshes this selector from the active bank on each pass,
 * even with the menu closed. No cover stack, stored setter or cached
 * bank value here. A transition from C1/multi to C2/spot can have
 * exactly the same working value as the temporary overlay. */
enum { METER_GROUP = 0x400u, METER_ITEM = 0x21u, SPOT_ROW = 2u, SPOT_WORK = 1u };
enum { NORMAL_AE, CROP_SPOT, FACE_AE, STOCK_AE, CHECK_AE };
static volatile uint8_t s_meter;                     /* actual working override, never a saved menu value */
static uint8_t s_meter_seen;                          /* last demand on the shooting UI */
static uint32_t meter_target(void) {
    if ((UI_MODE | 2u) == 6u || !gfx_r323_tele() || movie()) return NORMAL_AE;
    /* FACE/EYE is stored ON=1/OFF=0, the reverse of its list order.
     * Leave the entire native detection/subject path in charge. */
    return FN(0x01021470u, uint32_t, uint32_t)(FUJI_DGRP_FACE_EYE, 0u) ? FACE_AE : CROP_SPOT;
}
static void meter_apply(void) {
    const uint32_t want = meter_target();
    s_meter = CHECK_AE;                              /* ask stock without the temporary row lock */
    if (want != CROP_SPOT) { s_meter = (uint8_t)want; return; }
    const uint32_t spot = FN(0x01023538u, uint32_t, uint32_t, uint32_t, uint32_t)(METER_GROUP, SPOT_ROW, 0u, 3u);
    if ((spot & 0xffffu) != SPOT_WORK || INPUT[IN_METER] > 3u ||
        FN(0x02170F44u, uint32_t, uint32_t)(9u, METER_ITEM)) {
        s_meter = STOCK_AE;                          /* native inhibition wins */
        return;
    }
    INPUT[IN_METER] = SPOT_WORK;
    s_meter = CROP_SPOT;
}
/* A cancelled menu or a refused transfer can put an earlier working
 * copy back. A fall below 2x needs just as much care as a rise. */
static uint32_t meter_changed(uint32_t want) {
    const uint32_t active = s_meter;
    return want != s_meter_seen || want != (active == STOCK_AE ? CROP_SPOT : active) ||
           (active == CROP_SPOT && INPUT[IN_METER] != SPOT_WORK);
}

enum { COVERS = 22 };
static struct { uint16_t at; uint8_t had, put; } s_cover[COVERS];
static uint32_t s_covers;

static void cover(uint32_t at, uint32_t value) {
    if (s_covers == COVERS) return;
    s_cover[s_covers].at = (uint16_t)at;
    s_cover[s_covers].had = INPUT[at];
    s_cover[s_covers++].put = (uint8_t)value;
    INPUT[at] = (uint8_t)value;
}
static uint32_t covered(uint32_t at) {
    for (uint32_t i = 0u; i < s_covers; ++i) if (s_cover[i].at == at) return 1u;
    return 0u;
}
/* Stock's own values go back in. A value that somebody else wrote in the meantime stays. */
static void uncover(void) {
    while (s_covers) {
        --s_covers;
        if (INPUT[s_cover[s_covers].at] == s_cover[s_covers].put) INPUT[s_cover[s_covers].at] = s_cover[s_covers].had;
    }
}

/* IMAGE QUALITY, RAW and IMAGE DISPLAY as stored for this place of the mode dial. Stock puts them in when the dial turns, and not when
 * it works its settings out. When a menu closes with BACK, stock takes all of $INPUT from a copy, so what a roll had there can come
 * back without us. Only for P, S, A and M: in a multiple exposure stock has an IMAGE DISPLAY of its own (0x011951FC). */
static void stored(void) {
    const uint32_t mode = INPUT[IN_MODE];
    (void)FN(0x011801A0u, uint32_t)(mode);
    (void)FN(0x01180130u, uint32_t)(mode);
    const uint32_t review = FN(0x01021470u, uint32_t, uint32_t)(0x0Au, 0u);
    (void)FN(0x0115E2C8u, uint32_t)(FN(0x01023538u, uint32_t, uint32_t, uint32_t, uint32_t)(0x0Au, review, 1u, 3u) & 0xFFFFu);
}

/* Stock's RAW button switches RAW for one photo. Whether it is switched, stock sees by the setting in use not being the stored one
 * (0x01191D3C), and as long as it is, a photo is followed by switching back, and no half press is taken. During a roll, that would
 * never end. So the load of the setting there gives what stock itself has in use, and that is the stored one: see gfx_r64_settings. */
uint32_t gfx_r64_raw_in_use(void) {
    for (uint32_t i = 0u; i < s_covers; ++i)
        if (s_cover[i].at == IN_RAW && INPUT[IN_RAW] == s_cover[i].put) return s_cover[i].had;
    return INPUT[IN_RAW];
}

/* CLARITY makes another picture between the RAW and the JPEG. An HDR JPEG and the crop of the front dial go without it: then it is
 * 0 for the next photo, and its row is greyed. The stored value stays the owner's, and is in use again when neither is on. */
static uint32_t plain(void) { return gfx_pro_native_menus_get_jpeg_hdr() == PRO_UHDR_MENU_VAL_ULTRA_HDR || gfx_r64_zoom100() || s_applied; }
static uint32_t s_plain;                                    /* the same when the settings in use were last worked out */

/* With the page of settings on the rear display, a photo is taken with the picture there, and stock looks afterwards whether it has to
 * go back to that page: 0x020B61CC loads the owner's choice for the rear display. While both displays are off, the page in use is
 * still the finder's. That would never be done, and no half press taken as long as it is not. */
uint32_t gfx_r64_rear_disp(uint32_t id, uint32_t area) {
    return covered(IN_PANEL) ? 0u : FN(0x01021470u, uint32_t, uint32_t)(id, area);
}

/* In place of the two calls of 0x011926C4 in 0x01195BA0. Stock writes a setting only when it finds a change, so first its own
 * values go back in. During a roll also the three it leaves alone: turned to a place with RAW off, it finds no change to what the
 * roll has there, and would go on with the RAW of the place before. Without RAW stock always sets the bit depth 1 (IN_DEPTH).
 * IN_REVIEW is IMAGE DISPLAY, with 0x87 for off, and goes out with every photo. IN_LAST shows the last photo on the rear display
 * when the eye leaves the finder. COLOR 0 is 4 here, and 0 for highlights and shadows is 8. */
void gfx_r64_settings(uint32_t why) {
    static const struct { uint16_t at; uint8_t value; } common[] = {
        { IN_QUALITY, 2 }, { IN_RAW, 0 }, { IN_DEPTH, 1 }, { IN_COLOR, 4 }, { IN_HIGHLIGHT, 8 },
        { IN_SHADOW, 8 }, { IN_CHROME, 0 }, { IN_BLUE, 0 }, { IN_SKIN, 0 }, { IN_CLARITY, 0 }
    }, roll_only[] = {
        { IN_SIZE, 0 }, { IN_FILM, 0 }, { IN_FILM_VIEW, 0 }, { IN_REVIEW, 0x87 }, { IN_REVIEW + 1u, 0 }, { IN_LAST, 0 }
    };
    enum { COMMON = sizeof common / sizeof common[0], EXTRA = sizeof roll_only / sizeof roll_only[0] };
    _Static_assert(COMMON + EXTRA + 5u <= COVERS, "roll with shape, two grain values and two display values");
    _Static_assert(COMMON + 6u <= COVERS, "single with size, shape, two grain values and two display values");
    uncover();
    if ((r64_roll() || S.single || gfx_r322_single() || (S.want & OWNER)) && stills()) stored();
    FN(0x011926C4u, uint32_t)(why);
    const uint32_t roll = r64_roll(), film_format = r31_format(roll);
    const uint32_t single = gfx_r322_single();
    S.single = (uint8_t)single;
    if (single) {
        /* Cover only the working copy. Do not switch native image size,
         * aspect, display, review, film selector, AF/AE, ISO or shutter.
         * A saved RAW-only choice must not suppress 21:9 or the M output. */
        for (uint32_t i = 0u; i < COMMON; ++i) cover(common[i].at, common[i].value);
        cover(IN_GRAIN, 0u);                               /* fine emulsion has its own texture */
        cover(IN_GRAIN_SIZE, 0u);
    }
    const uint32_t full = stills() && INPUT[IN_SIZE] < 3u && INPUT[IN_35MM] != 1u && !INPUT[IN_35MM_CROP];
    /* IMAGE SIZE now commits the real 16:9 row. A preset restored from a
     * different aspect ratio must never have its frame replaced silently. */
    const uint32_t wide = full && !roll && INPUT[IN_ASPECT] == 2u && INPUT[IN_RAW] != 1u && gfx_r64_wide();
    gfx_r64_wide_use(full && film_format >= R31_612 ? film_format - R31_612 + 2u : wide);
    s_applied = full && !roll && !wide && !INPUT[IN_DRIVE] && !INPUT[IN_MULTI] && INPUT[IN_RAW] != 1u ?
                gfx_r31_output() : 0u;
    if (!stills() || roll) s_meter = NORMAL_AE;
    if (!stills()) return;
    if (s_dark == DARK && UI_MODE == 3u) { cover(IN_PANEL, 0u); cover(IN_NO_LIGHT, 1u); }
    if (!roll) {
        if (s_applied) {
            cover(IN_SIZE, s_applied == R31_M ? 1u : 0u);
            cover(IN_ASPECT, 0u);                           /* full field, 4:3, native M or L */
        }
        s_plain = plain();
        if (!single && s_plain) cover(IN_CLARITY, 0u);
        meter_apply();
        return;
    }
    const uint32_t s = stock_of(roll & R64_FILM), f = format_of(r31_format(roll), roll >> R64_FRAMES_AT);
    if (s == R64_FILMS || f == R64_FORMATS) return;
    for (uint32_t i = 0u; i < COMMON; ++i) cover(common[i].at, common[i].value);
    for (uint32_t i = 0u; i < EXTRA; ++i) cover(roll_only[i].at, roll_only[i].value);
    cover(IN_ASPECT, k_format[f].shape);
    /* 1 weak small, 2 weak large, 3 strong small, 4 strong large. The same film has smaller grain on a larger frame. */
    uint32_t grain = (k_stock[s].model & 255u) - 1u;
    const uint32_t process = r31_process(roll);
    if (process == R31_PULL) grain = 0u;
    if (process == R31_PUSH) grain = grain < 3u ? grain + 1u : 3u;
    if (process == R31_PUSH2) grain = 3u;
    cover(IN_GRAIN, gfx_r31_emulsion(roll & R64_FILM) ? 0u : 1u + (grain >> 1));
    cover(IN_GRAIN_SIZE, k_format[f].size == R64_135 ? grain & 1u : process == R31_PUSH2);
}

/* ---- Sending them ---- */
/* 0x01195BA0 works the settings in use out, and 0x020BD550 sends them to the capture task, which takes photos and shows Live View
 * with the copy it was sent and never looks at $INPUT. Its answers come as events: EV_TAKEN and EV_DONE, or EV_REFUSED when a photo
 * or a half press is going on. What was refused is lost.
 * A half press that comes while it is busy with settings is lost too (0x020C3870). A full press after EV_TAKEN is kept by stock
 * until EV_DONE (0x02125F50), and the photo has the new settings. One that came before a refusal goes on with those of before.
 * And in Playback, or while the camera only gets ready, the message is lost without an answer. Stock's UI then waits for ever.
 * So what has to be sent waits here until the camera can take it, never goes out in front of an event of stock's, which would be
 * lost, and goes out again after a refusal.
 * As long as a half press lasts, stock keeps the display it began on (0x01194638), and the capture task refuses. Then it waits for
 * the finger to go. */
enum { POLL_MS = 100u, SOFT = 20u, GIVE_UP = 100u };

/* Stock's marks: 0x01CC004A ready for photos, from the answer to its start until it has stopped. 0x01CC1408 getting ready.
 * 0x01CBADB4 waits for a first answer. 0x01CC0AA6 is 1 from the answer to a half press to that of its end, 14 for the self-timer.
 * 0x01CBF4D8 has a bit for each message without its last answer: start, stop, half press, its end, settings. */
static uint32_t ready(void) {
    if (!shooting() || MENU_OPEN || !stills() || !gfx_r64_quiet() || held(EV_S2) || (held(EV_S1) && !S.owe)) return 0u;
    if (S.polls < 255u) S.polls++;
    if (!R8(0x01CC004Au) || R8(0x01CC1408u) || R8(0x01CBADB4u) || R8(0x01CC0AA6u) || (R32(0x01CBF4D8u) & 0x1C03u)) return 0u;
    /* A choice of the owner that is not final yet. A refusal of ours would take it back. */
    if (R16(0x02D6A844u) && S.polls < GIVE_UP) return 0u;
    /* What stock asks itself in other places before it sends. Two seconds are enough, should one of them ever stay. */
    return S.polls > SOFT || (!R8(0x01CC0072u) && !FN(0x0115966Cu, uint32_t)(0x01090000u) && FN(0x020C9E1Cu, void)() == 1u);
}

static void renew(void) {
    uncover();
    if (S.want & OWNER) stored();
    (void)FN(0x01195BA0u, uint32_t)(0u);
    (void)FN(0x020BD550u, void)();
    S.handle = R32(0x01CBF180u);
    S.open = S.want;
    S.want = S.taken = 0u;
    gfx_pro_msg_refresh();
}

/* An answer passes here before stock has it. After a refusal stock takes all of $INPUT back from the capture task (0x020BEB44), and that
 * has the new settings only when it is done with them. So while ours are in work, one of stock's own counts too: ours go out again. */
static void answered(const volatile uint32_t *ev) {
    const uint32_t id = ev[0], ours = S.open && ev[1] == S.handle;
    if (S.open && (id == EV_REFUSED || !(R32(0x01CBF4D8u) & 0x1000u))) {                /* or the answer never came */
        S.want |= S.open;
        S.open = 0u;
    } else if (ours && id == EV_TAKEN) S.taken = 1u;
    else if (ours && id == EV_DONE) {
        if (S.open & SCREENS) {                             /* the other display, maybe with another size: as stock at 0x0213DDCC */
            (void)FN(0x02123E70u, uint32_t)(0x121u);
            (void)FN(0x02123D1Cu, uint32_t, uint32_t)(0x50Au, 0u);
        }
        const uint32_t redrawn = S.open & METER;
        S.open = S.polls = 0u;
        if (redrawn) gfx_pro_msg_refresh();
    }
    /* A settings message started by the camera itself can also lose S1.
     * Only the matching settings completion may retry it, once and while
     * still held. Never synthesize a full press or replay a released key. */
    if (S.owe && !S.want && !S.open && id == EV_DONE &&
        (ours || ((ev[1] >> 16) == 0x20Cu && ev[1] == R32(0x01CBF180u)))) {
        S.owe = 0u;
        if (shooting() && !MENU_OPEN && stills() && held(EV_S1)) post(EV_S1, 0x110u);
    }
}

/* After everything else of ours. lit: this press of the shutter button ended the dark. Settings may go in front of that one. */
static void send(const volatile uint32_t *ev, uint32_t kind, uint32_t lit) {
    const uint32_t id = ev[0];
    if (shooting() && (S.want || s_dark == DARK_NEXT)) {
        if ((!id || lit) && ready()) {
            if (s_dark == DARK_NEXT) { s_dark = DARK; S.want |= SCREENS; }
            renew();
        } else if (id == EV_DONE) gfx_r64_wake();           /* right after stock had it */
        else timer(POLL_MS, tock, &S.poll);
    }
    /* An accepted settings copy can disappear before the completion.
     * Check once more on an idle UI; the one-shot is shared with ready(),
     * so even a slow completion cannot create a timer per event. */
    if ((S.open & PHOTO) && shooting()) timer(2u * POLL_MS, tock, &S.poll);
    if (id == EV_S1 && !ev[1]) {
        if (!kind) S.owe = (R32(0x01CBF4D8u) & 0x1000u) != 0u;
        else if (kind == RELEASE) S.owe = 0u;
    }
}

/* What keeps this camera setup from taking single frames of a roll. mode: 1 to 4 for P, S, A, M, or 0 for any of them. */
static uint32_t unfit(uint32_t mode) {
    const uint32_t now = INPUT[IN_MODE] - 0x20u;
    if (movie() && mode) return R64_SAY_FINISH;
    if (movie() || now - 1u > 3u) return R64_SAY_PSAM;
    if (mode && now != mode) return R64_SAY_P + mode - 1u;
    if (INPUT[IN_DRIVE]) return R64_SAY_SINGLE;
    if (pro_ser_mode() || pro_mf_mode()) return R64_SAY_MERGE;
    if (INPUT[IN_MULTI]) return R64_SAY_MULTI;
    if (INPUT[IN_35MM] == 1u || INPUT[IN_35MM_CROP]) return R64_SAY_35;
    if (FN(0x01021470u, uint32_t, uint32_t)(0x3F6u, 0u) == 1u) return R64_SAY_INTERVAL;
    return R64_SAY_NOTHING;
}

/* Distortion correction for a lens without contacts moves the picture and can't move the gain map with it. Such a photo gets
 * none (live_job in pro_uhdr_live.inc). This asks the same for the next photo, so that the owner knows before it is taken.
 * 1: stock's own correction, 2: the profile of ADAPTED LENSES. The two other values of a profile, light and colour, move nothing.
 * Stock asks for a lens with contacts first: 0x01C983F3 is 1 without one. */
uint32_t gfx_r64_adapter(void) {
    const uint32_t adapter = INPUT[IN_ADAPTER];
    /* A contact lens or an adapter without distortion cannot require the
     * warning. Do not query HDR on every refresh of an idle view. */
    if (INPUT[IN_RAW] == 1u || (adapter ? !INPUT[IN_DISTORTION] :
        INPUT[IN_NO_LENS] != 1u || !g_pro_menu_state.values[PRO_MENU_ADAPTED_LENSES])) return 0u;
    if (gfx_pro_native_menus_get_jpeg_hdr() != PRO_UHDR_MENU_VAL_ULTRA_HDR) return 0u;
    if (adapter) return 1u;
    int8_t v[10];
    pro_lens_values(v, 0u);
    return v[0] ? 2u : 0u;
}

/* ---- The card ---- */
static uint32_t slot(void) { return FN(0x012B2664u, uint32_t)('A'); }                   /* 3: stock looks at the card, 4: it is there */

static void card(uint32_t now) {
    int32_t rc = 0;
    const uint32_t in = slot() == 4u;
    if (!in) S.gone = 1u;
    const uint32_t state = gfx_r64_card_state(&rc);
    if (state == R64_CARD_BUSY) { later(1000u); return; }
    if (state == R64_CARD_DONE) {
        if (S.io == IO_READ) {
            if (rc) {                                       /* the card may not be there yet */
                if (S.tries < 150u) S.tries++;
                S.again = now + (S.tries < 150u ? 10u : 1000u);
            }
            else {
                uint32_t found = 0u, bad = 0u;
                for (uint32_t i = 0u; i < 2u; ++i) {
                    const uint8_t *b = gfx_r64_card_record(i);
                    if (!b) continue;
                    Roll t;
                    copy(&t, b);
                    if (!valid(&t)) { bad = 1u; continue; }
                    if (found && t.revision <= S.r.revision) continue;
                    copy(&S.r, b);
                    S.which = (uint8_t)(i ^ 1u);
                    found = 1u;
                }
                S.known = 1u;
                S.tries = 0u;
                if (!found) { blank(&S.r); S.damaged = (uint8_t)bad; }
                else if (!ended(S.r.schema) && S.r.serial && S.r.used < S.r.frames) {
                    S.r.pending = 0u;                       /* never written by the camera. It never saw that frame saved */
                    S.back = 1u;
                }
            }
        } else if (S.io == IO_WRITE) {
            if (rc) {                                       /* BUSY can also be a long exposure. That is no failure */
                if ((rc != R64_CARD_TAKEN || g_pro_card_stuck) && S.tries < 255u && ++S.tries == 3u)
                    (void)gfx_r64_say(R64_SAY_NOT_SAVED);
                S.again = now + 100u;
            } else {
                S.tries = 0u;
                S.which ^= 1u;
                if (S.sent == S.r.revision) S.dirty--;
            }
        }
        S.io = IO_NONE;
    }
    if (in && S.gone) {                                     /* it may be another card, with a roll of its own in both files */
        S.gone = 0u;
        if (S.on) S.dirty = 2u;
        else if (!S.dirty) { S.back = S.known = S.tries = 0u; S.again = now; }          /* that one is in the camera now */
    }
    if (S.known && !S.dirty) return;
    /* A JPEG-success event may precede release of the card by the
     * capture task. Wait for that release before submitting the two
     * closing records, instead of provoking a one-second BUSY retry. */
    if (S.dirty && !S.on && !gfx_r64_quiet()) { later(100u); return; }
    const int32_t wait = (int32_t)(S.again - now);
    if (wait > 0) { later((uint32_t)wait * 10u); return; }
    if (!S.known) { S.io = IO_READ; gfx_r64_card_read(); }
    else { S.io = IO_WRITE; S.sent = S.r.revision; gfx_r64_card_write(S.which, (const uint8_t *)&S.r); }
}

/* Saving task, after stock has written a JPEG. A photo that is written to both cards comes once. */
void gfx_r64_photo_saved(const uint8_t *job, uint32_t part, uint32_t ok) {
    if (part > 1u || job[0x935]) return;                    /* not for a RAW that Playback converts */
    if (print_word()) gfx_r64_wake();                  /* a failed JPEG also needs an idle check */
    if (!ok) return;
    const uint32_t light = gfx_r64_unmarked(job);
    const uint32_t uncut = gfx_r64_uncut(job);
    const uint32_t lack[3] = { light & R64_MARK_DATE, light & (R64_MARK_GLOW | R31_MARK_GRAIN), uncut && r64_roll_format() < R31_612 };
    if (uncut && r64_roll_format() >= R31_612)
        (void)__atomic_or_fetch(&S.due, 1u << R31_SAY_WIDE, __ATOMIC_ACQ_REL);
    const R64Shot *shot = gfx_r64_shot(job);
    uint32_t news = r64_roll();
    if (r31_status(shot) && r31_status(shot) != R31_REDUCED) {
        (void)__atomic_or_fetch(&S.due, 1u << R31_SAY_L, __ATOMIC_ACQ_REL);
        if (!news) gfx_r64_wake();
    }
    if (news) (void)__atomic_add_fetch(&s_saved, 1u, __ATOMIC_ACQ_REL);
    for (uint32_t i = 0u; i < 3u; ++i) {
        news |= lack[i];
        if (lack[i]) (void)__atomic_add_fetch(&s_lack[i], 1u, __ATOMIC_ACQ_REL);
    }
    if (news) gfx_r64_wake();
}

/* S.passed: photos on their way to the card. Stock has one place that asks for a single photo (0x020BAD8C) and numbers what it asks for.
 * The last number is in 0x01CBF184; that of a refused one is taken back. Presses are no measure: one can come up to three times, when
 * stock was busy or the finger is still there, and not each makes a photo. */
static void begun(void) {
    const uint16_t now = (uint16_t)R32(0x01CBF184u);
    const int32_t n = (int32_t)S.passed + (int16_t)(uint16_t)(now - S.shot);
    S.shot = now;
    S.passed = n > 0 ? (uint32_t)n : 0u;
}

/* Finish in the UI event that counted the last saved JPEG. Do not call
 * load() on a leftover row, even if a menu was open as that frame landed. */
static void finish_roll(uint32_t early) {
    if (early) { S.r.schema = S.r.schema == STAMP ? STAMP_END : S.r.schema == DEVELOP ? DEVELOP_END : ENDED; seal(&S.r); }
    S.on = S.back = S.choice = S.armed = S.ending = 0u;
    g_pro_menu_state.values[R64_ROW_ROLL] = R64_KEEP;
    S.passed = 0u;
    S.want |= PHOTO | OWNER;
    S.dirty = 2u;                                          /* neither fallback copy should re-open the roll */
    S.again = TICKS;
    publish();
    (void)gfx_r64_say(early ? R64_SAY_EXITED : R64_SAY_COMPLETE);
}

static void count(void) {
    static const uint8_t k_lack[3] = { R64_SAY_NO_DATE, R64_SAY_NO_GLOW, R64_SAY_UNCUT };
    const uint32_t saved = __atomic_load_n(&s_saved, __ATOMIC_ACQUIRE);
    uint32_t n = saved - S.counted;
    begun();
    S.counted = saved;
    for (uint32_t i = 0u; i < 3u; ++i) {
        const uint32_t lack = __atomic_load_n(&s_lack[i], __ATOMIC_ACQUIRE);
        if (lack != S.lack[i]) (void)gfx_r64_say(k_lack[i]);
        S.lack[i] = lack;
    }
    if (!n || !S.on) return;
    S.armed = 0u;                                          /* a new picture cancels an unconfirmed exit */
    S.passed = S.passed > n ? S.passed - n : 0u;
    for (; n && S.r.used < S.r.frames; --n) {               /* reserve and settle of the library, one after the other */
        S.r.token++;
        S.r.used++;
        S.r.revision++;
        seal(&S.r);
    }
    if (!S.dirty) S.dirty = 1u;
    if (S.tries > 2u) S.tries = 2u;                         /* a card that does not take it is told again with each frame */
    if (S.r.used == S.r.frames) finish_roll(0u);
    else publish();
    gfx_pro_msg_refresh();
}

/* ---- Loading ---- */
/* Row values can be copied back by ordinary menus. A fresh selection must
 * also have been made for this visit, and agree after any BACK restoration.
 * Two different menu visits are required to abandon a roll. Both commands
 * are consumed on closing, before considering a card or any other setting. */
enum { CONFIRM_TICKS = 3000u };                             /* 30 s */
static uint32_t confirming(void) {
    return S.armed && TICKS - S.asked < CONFIRM_TICKS;
}
uint32_t gfx_r64_action_available(uint32_t action) {
    if (action == R64_KEEP) return 1u;
    if (S.ending || S.back) return 0u;
    if (!S.on) return action == R64_LOAD;
    return action == (confirming() ? R64_EXIT_CONFIRM : R64_EXIT_REQUEST);
}
void gfx_r64_action_selected(uint32_t action) {
    /* A settings restore outside an open menu cannot authorize any command. */
    S.choice = (uint8_t)(MENU_OPEN && gfx_r64_action_available(action) ? action + 1u : 0u);
}
static uint32_t settle_exit(void) {
    if (!gfx_r64_quiet() || __atomic_load_n(&s_saved, __ATOMIC_ACQUIRE) != S.counted) {
        later(100u);
        return 1u;
    }
    finish_roll(1u);
    return 1u;
}
static uint32_t load(void) {                                /* 1: consume a full press that closed this menu */
    volatile uint8_t *row = &g_pro_menu_state.values[R64_ROW_ROLL];
    if (S.ending) return settle_exit();
    if (S.armed && !confirming()) S.armed = 0u;
    if (MENU_OPEN) return 0u;
    const uint32_t action = *row, chosen = S.choice;
    if (!action && !chosen) return 0u;
    S.choice = 0u;
    *row = R64_KEEP;
    /* The card may have finished reading a roll between OK and menu close.
     * Keep that roll and explain why the accepted load did not take effect. */
    if (action == R64_LOAD && chosen == action + 1u && S.back && shooting())
        return gfx_r64_say(R64_SAY_BUSY);
    if (!action || chosen != action + 1u || !shooting() || !gfx_r64_action_available(action)) {
        S.armed = 0u;
        return 0u;
    }
    if (action == R64_EXIT_REQUEST) {
        S.armed = 1u;
        S.asked = TICKS;
        return gfx_r64_say(R64_SAY_CONFIRM_EXIT);
    }
    S.armed = 0u;
    if (action == R64_EXIT_CONFIRM) {
        S.ending = 1u;
        (void)gfx_r64_say(R64_SAY_WAIT);
        return settle_exit();
    }
    if (action != R64_LOAD || S.on) return 0u;
    const uint32_t there = slot(), none = there - 3u > 1u;
    if (none || S.gone || !S.known || S.back) {             /* gone: what is known is from the card before */
        (void)gfx_r64_say(none ? R64_SAY_NO_CARD : S.known || there == 3u || S.tries < 150u ? R64_SAY_BUSY : R64_SAY_NO_READ);
        return 0u;
    }
    const uint32_t s = g_pro_menu_state.values[R64_ROW_FILM], f = gfx_r64_format_shown(s, g_pro_menu_state.values[R64_ROW_FORMAT]),
                   why = !gfx_r64_quiet() ? (uint32_t)R64_SAY_BUSY : unfit(0u);
    if (why || !gfx_r64_format_ok(s, f)) { (void)gfx_r64_say(why ? why : (uint32_t)R64_SAY_BUSY); return 0u; }
    Roll *r = &S.r;
    const uint32_t zone = g_pro_menu_state.values[R64_ROW_DATE];
    if (zone >= R64_DATE_CHOICES) { (void)gfx_r64_say(R64_SAY_NO_DATE); return 0u; }
    /* Load what the menu actually showed. A stored push or filter that
     * is hidden by a normal emulsion must not reappear after LOAD. */
    const uint32_t fixed = gfx_r322_single();
    const uint32_t process = fixed ? 0u : g_pro_menu_state.values[R31_ROW_PROCESS] & 3u;
    const uint32_t filter = fixed ? 0u : chosen_filter(k_stock[s].film);
    const uint32_t emulsion = fixed ? 1u : chosen_emulsion();
    const uint32_t style = zone ? g_pro_menu_state.date[0] | (uint32_t)g_pro_menu_state.date[1] << 5 |
                                (uint32_t)g_pro_menu_state.date[2] << 9 : 0u;
    if (!stamp_ok(style) || (zone && (g_pro_menu_state.date[0] >= 30u || g_pro_menu_state.date[1] >= 10u))) {
        (void)gfx_r64_say(R64_SAY_NO_DATE); return 0u;
    }
    r->schema = style ? STAMP : process || filter || emulsion || f >= R31_612 || k_stock[s].film>32u ? DEVELOP : zone > 1u ? ZONED : SCHEMA;
    r->serial++;
    r->film = k_stock[s].film; r->format = k_format[f].size; r->frames = k_format[f].frames;
    r->used = r->token = r->pending = 0u;
    r->mode = INPUT[IN_MODE] - 0x20u;
    r->model = k_stock[s].model; r->code = k_stock[s].code; r->radius = k_stock[s].radius; r->chroma = k_stock[s].chroma;
    r->ev100 = gfx_r31_ev(r->film, process); r->contrast = k_stock[s].contrast;
    r->date = zone != 0u;
    r->date_zone = zone | process << 6 | filter << 8 | emulsion << 11 | style << 12;
    seal(r);
    S.counted = __atomic_load_n(&s_saved, __ATOMIC_ACQUIRE);
    S.passed = S.tries = 0u;
    S.on = 1u;
    S.dirty = 2u;                                           /* both files: the card may have an old roll in them */
    S.want |= PHOTO;
    S.again = TICKS;
    publish();
    return gfx_r64_say(R64_SAY_LOADED);
}
void gfx_r64_menu_closing(void) { gfx_r64_wake(); }

/* ---- Both screens off ---- */
static void light(void) {                                   /* finder or LCD, as VIEW MODE and the eye sensor have it then */
    if (s_dark == DARK) S.want |= SCREENS;
    s_dark = LIT;
}

/* An Fn button. ours: the one with DISPLAYS OFF. While the screens are off, any of them only lights them. */
uint32_t gfx_r64_screens_key(uint32_t ours) {
    if (s_dark) light();
    else if (!ours || !shooting() || MENU_OPEN || movie() || !awake() || INPUT[IN_ECO] == 1u) return ours;
    else if (INPUT[IN_MONITOR]) return gfx_r64_say(R64_SAY_HDMI);                       /* stock would blank the monitor too */
    else s_dark = DARK_NEXT;
    gfx_r64_wake();
    return 1u;
}

static uint32_t screens(volatile uint32_t *ev, uint32_t kind) {                         /* 1: lit by the shutter button */
    const uint32_t id = ev[0];
    if (s_lit_by && id == s_lit_by) {                       /* until it is let go: a direction of the lever comes again and again */
        if (kind != REPEAT) s_lit_by = 0u;
        if (kind) { ev[0] = 0u; return 0u; }
    }
    if (!s_dark) return 0u;
    if (!shooting() || MENU_OPEN || movie() || !awake() || INPUT[IN_MONITOR]) { light(); return 0u; }
    if (id == EV_ECO || (id >= EV_TOUCH && id <= EV_TOUCH_LAST)) ev[0] = 0u;            /* nothing by a touch of the dark LCD */
    if (id == EV_EYE && s_dark == DARK) {
        /* Stock would send new settings for the other display, find it still dark, and do that again for ever. So it only gets to
         * know where the eye is: its mark of the key, and its parameter 0x679, 1 for away. */
        const uint32_t away = kind == RELEASE;
        (void)FN(away ? 0x01158ECCu : 0x01158E90u, uint32_t)(EV_EYE);
        (void)FN(0x01021450u, uint32_t, uint32_t, uint32_t)(0x679u, away, 0u);
        ev[0] = 0u;
    }
    if (ev[1] || kind) return 0u;
    /* The shutter button and the mode dial light them, and do what they always do. */
    if (id == EV_S1 || id == EV_S2 || (id >= EV_DIAL_FIRST && id <= EV_DIAL_LAST)) {
        light();
        return id < EV_BACK;
    }
    /* The other buttons only light them: what they do could not be seen. */
    if (id == EV_FN1 || id == EV_FN2 || id == EV_FN3 ||
        id == EV_OK || id == EV_BACK || id == EV_PLAY || id == EV_DRIVE || id == EV_REAR_PUSH || id == EV_Q || id == EV_FRONT_PUSH ||
        id == EV_AE_LOCK || id == EV_AF_ON || id == EV_VIEW || id == EV_DELETE || (id >= EV_LEVER && id <= EV_LEVER_PUSH)) {
        light();
        s_lit_by = id;
        ev[0] = 0u;
    }
    return 0u;
}

#include "r322_q.inc"

/* ---- Events ---- */
/* The ordinary photo timeout must never expose a roll with a previous RAW or
 * auto-review preference. Check again at the last dispatch, including a
 * full press that bypassed the first queue. The owner's preference itself
 * stays untouched. A known roll waiting to resume still owns playback. */
enum { FIRST, LOADED, LAST };
static uint32_t film_settings_current(uint32_t single) {
    if (S.single != single || !covered(IN_RAW) || !covered(IN_GRAIN) || (!single && !covered(IN_ASPECT))) return 0u;
    for (uint32_t i = 0u; i < s_covers; ++i) {
        const uint32_t at = s_cover[i].at;
        if (at != IN_PANEL && at != IN_NO_LIGHT && INPUT[at] != s_cover[i].put) return 0u;
    }
    return 1u;
}
static uint32_t check(volatile uint32_t *ev, uint32_t last) {                            /* 1: stock does not get it */
    const uint32_t pending = S.want | (S.taken ? 0u : S.open);
    /* Both the first and final dispatch see locally generated shutters.
     * The final one also sees touch, remote and the camera's retry. Never
     * fall through on the timeout with the previous RAW/colour settings. */
    if (!S.on && !S.back && stills() && awake() && !movie() && (UI_MODE | 2u) != 6u) {
        /* The dial and touch releases can both precede the queued wake.
         * A failed or slow switch must not silently take a frame with
         * the other metering choice. Never inject a release. */
        if (last && ((pending & METER) || meter_changed(meter_target()))) {
            if (!(pending & METER)) { S.want |= PHOTO | METER; gfx_r64_wake(); }
            ev[0] = 0u;
            return gfx_r64_say(R64_SAY_SETTINGS);
        }
        const uint32_t single = gfx_r322_single();
        if (last && print_word() && gfx_r322_pinned() != single) {
            ev[0] = 0u;
            return gfx_r64_say(R64_SAY_BUSY);
        }
        if (single || S.single || S.selected) {
            uint32_t why = !single ? 0u : INPUT[IN_DRIVE] ? R64_SAY_SINGLE :
                INPUT[IN_MULTI] ? R64_SAY_MULTI : pro_ser_mode() || pro_mf_mode() ? R64_SAY_MERGE : 0u;
            if (!why && last && (S.selected != single || !single || !film_settings_current(single) || (pending & PHOTO))) {
                if (!(pending & PHOTO)) { S.want |= PHOTO | (single ? 0u : OWNER); gfx_r64_wake(); }
                why = R64_SAY_SETTINGS;
            }
            if (!why) return 0u;
            ev[0] = 0u;
            return gfx_r64_say(why);
        }
    }
    /* The first ordinary shot also waits for the owner's settings. A slow
     * restore must not take a hidden extra frame with the roll's settings. */
    const uint32_t unsent = last && stills() && (S.on || (pending & OWNER) || S.polls < GIVE_UP) && (pending & PHOTO);
    if (!(S.on | S.back | unsent) || !awake()) return 0u;
    uint32_t why = (S.back || S.ending) ? (uint32_t)R64_SAY_WAIT : S.on ? unfit(S.r.mode) : 0u;
    if (!why && unsent) why = R64_SAY_SETTINGS;
    /* A declined update can put the previous working copy back. An accepted
     * request alone is insufficient if the copy has subsequently changed.
     * Ask again on the normal UI path. Never send while holding the key. */
    if (!why && last && S.on && !film_settings_current(0u)) {
        S.want |= PHOTO;
        gfx_r64_wake();
        why = R64_SAY_SETTINGS;
    }
    if (!why) {
        begun();
        if (gfx_r64_quiet() && S.counted == __atomic_load_n(&s_saved, __ATOMIC_ACQUIRE)) S.passed = 0u;     /* one may have failed */
        if (S.r.used + S.passed >= S.r.frames || S.passed >= R64_WAITING) why = R64_SAY_WAIT;
    }
    if (!why) return 0u;
    ev[0] = 0u;
    return gfx_r64_say(why);
}

/* The full press and PLAY. LOADED: this event also closed the menu on LOAD. The release of a key goes where its press went, and at the
 * same step: between the two, others may wait in a queue of stock's. */
static void keys(volatile uint32_t *ev, uint32_t kind, uint32_t step) {
    const uint8_t here = step == LAST ? 2u : 1u;
    if (ev[0] == EV_S2) {
        const uint32_t ate = S.ate_s2 & here;
        if (kind != REPEAT) S.ate_s2 &= (uint8_t)~here;
        if (kind == RELEASE) {
            if (ate) ev[0] = 0u;
        } else if (!kind) {
            /* A press that is as old as the roll is not its first frame. And one that comes again may have been stock's already: then
             * the key is marked, and stock has to see it let go. */
            if (step == LOADED) { S.ate_s2 |= here; ev[0] = 0u; }
            else if (check(ev, step == LAST) && !(step == LAST && held(EV_S2))) S.ate_s2 |= here;
        }
    } else if (ev[0] == EV_PLAY) {
        const uint32_t eat = kind == RELEASE ? S.ate_play & here : (S.on || S.back) && awake();
        S.ate_play &= (uint8_t)~here;
        if (eat && kind != RELEASE) S.ate_play |= here;
        if (eat) {
            ev[0] = 0u;
            if (!kind) (void)gfx_r64_say(R64_SAY_FINISH);
        }
    }
}

/* In place of the call of 0x02120334 at 0x01F75108: every event on its last step to stock's UI. Some never pass 0x020ACB0C: a touch
 * of the LCD that takes a photo, the app of a phone, an Fn button for Playback, a press that stock kept while it was busy, or gives
 * again because the finger is still there (0x020CB23C). The gate can hold a press back for focus or level and give it on later. */
void gfx_r64_dispatch(void) {
    volatile uint32_t *ev = (volatile uint32_t *)(uintptr_t)0x01CB6B70u;
    const uint32_t kind = *(volatile uint16_t *)(ev + 2) & KIND, press = ev[0] == EV_S2 && !kind;
    /* A touch or remote release can bypass the incoming event queue.
     * Do not interpret an abandoned transfer as a successful one before
     * the idle wake has had a chance to notice. */
    if (press) print_idle();
    if (press && (S.open & PHOTO) && !(R32(0x01CBF4D8u) & 0x1000u)) {
        S.want |= S.open;
        S.open = 0u;
        gfx_r64_wake();
    }
    keys(ev, kind, LAST);
    if (press && ev[0]) {
        (void)gfx_r64_crop_event(1u);
        if (!r64_roll() && stills() && (UI_MODE | 2u) != 6u && !movie() && awake() &&
            !INPUT[IN_DRIVE] && !INPUT[IN_MULTI]) {
            const uint32_t mode = __atomic_load_n(&g_pro_menu_state.pro_film_sim_mode, __ATOMIC_ACQUIRE);
            const uint32_t single = gfx_r322_choice(mode);
            __atomic_store_n(&s_print, single ? single : OWNER_LOOK | mode, __ATOMIC_RELEASE);
        }
    }
    else if (press) FN(0x020D9CF0u, void)();                /* a touch took none. Stock lets go of its half press when the photo is there */
    FN(0x02120334u, void)();
}

void gfx_r64_ui_event(volatile uint32_t *ev) {
    /* The power switch, the end of the battery, the heat limit, power off by itself (two) and Playback, and STUDIO ECO: stock has these
     * at once, with no call and no write of ours in front. What there is to do waits for the next event. */
    const uint32_t id = ev[0];
    if (id == 6u || id == 0x2004u || id == 0xA00Bu || id == 0xA05Du || id == 0xA002u || id == 0xA004u || id == 0x3000u || (id == EV_ECO && !s_dark)) {
        q_abort();
        return;
    }
    print_idle();
    /* CLARITY is covered. Stock would do its part again and again, and send settings each time. */
    if (id == EV_OURS || (id == EV_CLARITY && covered(IN_CLARITY))) ev[0] = 0u;
    /* A menu, Playback or the dark came over a result before its time was over: all of its time again. PRESS PLAY only once. */
    if ((result_box(S.say)) && TICKS - S.said < SHOW && (MENU_OPEN || gfx_r64_dark() || (!shooting() && S.say != R64_SAY_COMPLETE)))
        S.unseen = 1u;
    answered(ev);
    count();
    const uint32_t loaded = load();
    card(TICKS);
    if (S.damaged && shooting()) { S.damaged = 0u; (void)gfx_r64_say(R64_SAY_DAMAGED); }
    if (S.back && gfx_r64_quiet()) {                        /* the roll that was in the camera before it was switched off */
        S.back = 0u;
        S.counted = __atomic_load_n(&s_saved, __ATOMIC_ACQUIRE);
        S.passed = 0u;
        S.on = 1u;
        S.want |= PHOTO;
        publish();
        (void)gfx_r64_say(R64_SAY_BACK);
    }
    if (gfx_r64_crop_event(0u)) S.want |= PHOTO;
    if (r64_roll()) s_meter_seen = NORMAL_AE;
    else if (!MENU_OPEN && shooting() && stills() && !movie()) {
        const uint32_t want = meter_target();
        if (meter_changed(want)) {
            s_meter_seen = (uint8_t)want;
            S.want |= PHOTO | METER;
        }
    }
    /* A Q/Fn or bank change can bypass the normal settings pass. A
     * refusal can restore $INPUT from the camera's earlier working copy.
     * Observe the selected film even if that pass already ran locally. */
    if (!r64_roll() && !MENU_OPEN && shooting() && stills() && !movie()) {
        const uint32_t single = gfx_r322_single();
        if (single != S.selected || single != S.single) {
            S.selected = (uint8_t)single;
            S.want |= PHOTO | (single ? 0u : OWNER);
        } else if (!S.want && !S.open && (single ? !film_settings_current(single) :
                   covered(IN_GRAIN)) && gfx_r64_quiet()) S.want |= PHOTO;
    }
    /* HDR or the crop went on or off, and stock did not work its settings out since then. 6 is stock's number for CLARITY 0. */
    if (!r64_roll() && !MENU_OPEN && shooting() && stills() && plain() != s_plain) {
        if (FN(0x01021470u, uint32_t, uint32_t)(R64_CLARITY, 0u) != 6u) S.want |= PHOTO;
        s_plain = plain();
    }
    const uint32_t lit = screens(ev, *(volatile uint16_t *)(ev + 2) & KIND);
    q_key(ev, id);
    const uint32_t kind = *(volatile uint16_t *)(ev + 2) & KIND;
    if (!ev[1] || ev[0] != EV_S2) keys(ev, kind, loaded ? LOADED : FIRST);
    /* The camera can start in Playback. A half press leaves it, as the owner's own would. Once: it is never repeated. */
    if (UI_MODE != 4u) S.kicked = 0u;
    else if (S.on && !UI_NEXT && !S.kicked) {
        S.kicked = 1u;
        post(EV_S1, 0u);
        post(EV_S1 | RELEASE, 0u);
    }
    send(ev, kind, lit);
}

uint32_t gfx_r322_style(void) { return S.r.date_zone >> 12; }

/* ---- The menu ---- */
/* A bank change can select an emulsion while a native JPEG is still
 * running. Lock the new choice immediately in all menu routes. The
 * earlier photo must finish with its own picture and HDR settings. */
static uint32_t fixed_value(uint32_t row, uint32_t *value, uint32_t ui) {
    const uint32_t roll = r64_roll();
    if (!roll) {
        if (!(ui ? (gfx_r322_pinned() || gfx_r322_single()) : r322_print())) return 0u;
        switch (row) {
        case PRO_MENU_PRO_JPEG_HDR: *value = PRO_UHDR_MENU_VAL_ULTRA_HDR; return 1u;
        case R31_ROW_GRAIN: *value = 1u; return 1u;
        case R31_ROW_FILTER: case R31_ROW_PROCESS:
        case PRO_MENU_ASYNC_CLARITY: case PRO_MENU_FAST_COMPACT_RAW:
        case PRO_MENU_DR800_EXTENDED: case PRO_MENU_AREA_OPTIMAL_DR:
        case PRO_MENU_CUSTOM_3D_LUT: case PRO_MENU_CUSTOM_RECIPES:
        case PRO_MENU_SMOOTH_SKIN_PRO: case PRO_MENU_HDR_HEIF:
        case PRO_MENU_COLOUR_PIPELINE: *value = 0u; return 1u;
        default: return 0u;
        }
    }
    switch (row) {
    case R64_ROW_FILM:   *value = stock_of(roll & R64_FILM); return 1u;
    case R64_ROW_FORMAT: *value = format_of(r31_format(roll), roll >> R64_FRAMES_AT); return 1u;
    case R64_ROW_DATE:   *value = r64_roll_zone(roll); return 1u;
    case R322_ORDER: *value = gfx_r322_style() & 31u; return 1u;
    case R322_INFO:  *value = gfx_r322_style() >> 5 & 15u; return 1u;
    case R322_DST:   *value = gfx_r322_style() >> 9; return 1u;
    case R31_ROW_FILTER: *value = S.r.date_zone >> 8 & 7u; return 1u;
    case R31_ROW_GRAIN: *value = S.r.date_zone >> 11 & 1u; return 1u;
    case R31_ROW_PROCESS: *value = r31_process(roll); return 1u;
    case PRO_MENU_PRO_JPEG_HDR: *value = PRO_UHDR_MENU_VAL_ULTRA_HDR; return 1u;        /* a roll is taken in HDR JPEG only */
    case PRO_MENU_ASYNC_CLARITY: case PRO_MENU_FAST_COMPACT_RAW:
    case PRO_MENU_DR800_EXTENDED: case PRO_MENU_AREA_OPTIMAL_DR:
    case R31_ROW_OUTPUT:
    case R64_ROW_WIDE:
    case R64_ROW_DIAL:
    case PRO_MENU_CUSTOM_3D_LUT:
    case PRO_MENU_CUSTOM_RECIPES:
    case PRO_MENU_SMOOTH_SKIN_PRO:
    case PRO_MENU_HDR_HEIF:
    case PRO_MENU_COLOUR_PIPELINE:
    case PRO_MENU_SURROUND_VIEW: *value = 0u; return 1u;
    default: return 0u;
    }
}

uint32_t gfx_r64_menu_value(uint32_t row, uint32_t *value) {
    return fixed_value(row, value, 1u);
}
uint32_t gfx_r322_render_value(uint32_t row, uint32_t *value) {
    return fixed_value(row, value, 0u);
}

/* Stock's rows, and the lists behind them, for what gfx_r64_settings covers. Their own values come back after the roll.
 * The Q menu and the Fn buttons ask with the same numbers. Stock marks the row that is in use, and stores the marked row as soon as
 * a list opens. So no list of a covered setting may open, also not in the moment between the last frame and renew(). */
uint32_t gfx_r64_row_locked(uint32_t group, uint32_t item) {
    static const uint16_t rows[] = {
        0x064, 0x066, 0x119, 0x024, 0x11A,      /* IMAGE SIZE, IMAGE QUALITY, RAW RECORDING, FILM SIMULATION, GRAIN EFFECT */
        0x11B, 0x11C, 0x11D, 0x02F, 0x004,      /* COLOR CHROME EFFECT, COLOR CHROME FX BLUE, SMOOTH SKIN, TONE CURVE, COLOR */
        0x142, 0x031, 0x033, 0x07E };           /* NATURAL LIVE VIEW, in the Q menu highlights and shadows, and the RAW button */
    static const uint16_t lists[] = {
        0x435, 0x439, 0x43A, 0x5E4, 0x5E5, 0x5E6, 0x451, 0x452, 0x453, 0x0F9, 0x0FA, 0x0FB, 0x0FC, 0x0FD, 0x0FE, 0x0FF, 0x47A, 0x47C,
        0x47E, 0x476, 0x113 };
    const uint32_t roll = r64_roll();
    if (!roll && (!stills() || (UI_MODE | 2u) == 6u || movie())) return 0u;
    if ((group == METER_GROUP || (group == 9u && item == METER_ITEM)) &&
        s_meter != CHECK_AE && (s_meter == CROP_SPOT || ((S.open | S.want) & METER))) return 1u;
    if (((group == 9u && item == 0x11Au) || group - 0xF9u < 4u) && covered(IN_GRAIN)) return 1u;
    if (s_applied && stills() && ((group == 9u && item == 0x064u) || group == 0x435u || group == 0x439u)) return 1u;
    /* The film list can return to IQ or Q before the next UI event.
     * While the working copy is still JPEG-only, editing it would show
     * temporary values as if they belonged to the user. Keep the film
     * selector itself available when changing between single frames. */
    const uint32_t single = !roll && (S.single || gfx_r322_pinned() || gfx_r322_single());
    const uint32_t owner = (S.want | S.open) & OWNER;
    if (group == R64_CLARITY || (group == 9u && item == 0x39u)) return single || owner || (plain() && stills());
    if (!roll && !single && !owner) return 0u;
    /* DR, DR priority, WB, sharpness and high ISO NR, including each
     * native list. The film selector and natural preview belong to the
     * photographer outside a roll, as do the aspect and image size. */
    if (group == 9u) {
        if (item == 0x28u || item == 0x2Au || item == 0x35u || item == 0x2Du || item == 0x37u) return 1u;
        if (single && (item == 0x64u || item == 0x24u || item == 0x142u)) return 0u;
    } else {
        if (group == 0x469u || group == 0x473u || group == 0x3D7u || group == 0x478u || group == 0x3E5u) return 1u;
        if (single && (group == 0x435u || group == 0x439u || group - 0x451u < 3u || group == 0x113u)) return 0u;
    }
    if (group == 9u) {
        for (uint32_t i = 0u; i < sizeof rows / sizeof rows[0]; ++i) if (rows[i] == item) return 1u;
    } else for (uint32_t i = 0u; i < sizeof lists / sizeof lists[0]; ++i) if (lists[i] == group) return 1u;
    return 0u;
}

/* 21:9 needs a full-width JPEG and the ordinary Image Size control. */
uint32_t gfx_r32_size_available(void) {
    return stills() && INPUT[IN_RAW] != 1u && INPUT[IN_35MM] != 1u && !INPUT[IN_35MM_CROP] &&
           !gfx_r64_row_locked(R32_IMAGE_SIZE, 0u) && !gfx_pro_native_menus_get_val(R31_ROW_OUTPUT);
}

/* CLARITY can be opened just after HDR or a crop is turned off. Display
 * its saved row until settings refresh. IMAGE SIZE now uses a native row. */
uint32_t gfx_r64_own_row(uint32_t group, uint32_t *row) {
    if (group != R64_CLARITY || !covered(IN_CLARITY)) return 0u;
    uint32_t (*const stored)(uint32_t, uint32_t) = FN(0x01021470u, uint32_t, uint32_t);
    uint32_t (*const as)(uint32_t, uint32_t, uint32_t, uint32_t) = FN(0x01023538u, uint32_t, uint32_t, uint32_t, uint32_t);
    *row = as(R64_CLARITY, stored(R64_CLARITY, 0u), 1u, 0u) & 0xFFFFu;
    return 1u;
}

/* ---- On the screen ---- */
static const char *const k_say[R64_SAY_COUNT] = {
    [R64_SAY_LOADED] = "ROLL LOADED", [R64_SAY_BACK] = "ROLL IN CAMERA", [R64_SAY_FINISH] = "FINISH THE ROLL FIRST",
    [R64_SAY_SINGLE] = "ROLL: SET DRIVE TO SINGLE", [R64_SAY_MERGE] = "ROLL: TURN MERGE MODES OFF",
    [R64_SAY_MULTI] = "ROLL: MULTI EXPOSURE OFF", [R64_SAY_35] = "ROLL: 35MM FORMAT MODE OFF",
    [R64_SAY_INTERVAL] = "ROLL: INTERVAL TIMER OFF", [R64_SAY_P] = "ROLL: SET MODE TO P", [R64_SAY_S] = "ROLL: SET MODE TO S",
    [R64_SAY_A] = "ROLL: SET MODE TO A", [R64_SAY_M] = "ROLL: SET MODE TO M", [R64_SAY_PSAM] = "ROLL: SET MODE P S A M",
    [R64_SAY_WAIT] = "WAIT: SAVING PHOTO", [R64_SAY_COMPLETE] = "ROLL COMPLETE - PRESS PLAY",
    [R64_SAY_NO_CARD] = "ROLL: NO CARD IN SLOT 1", [R64_SAY_NOT_SAVED] = "ROLL NOT SAVED ON CARD",
    [R64_SAY_DAMAGED] = "ROLL RECORD DAMAGED", [R64_SAY_BUSY] = "CAMERA BUSY - LOAD AGAIN",
    [R64_SAY_CROP_35] = "CROP: 35MM FORMAT MODE OFF", [R64_SAY_NO_DATE] = "DATE NOT PRINTED",
    [R64_SAY_UNCUT] = "SAVED AS 16:9, NOT 21:9", [R64_SAY_NO_GLOW] = "GLOW / GRAIN INCOMPLETE",
    [R64_SAY_SETTINGS] = "LIFT FINGER, PRESS AGAIN", [R64_SAY_HDMI] = "DISPLAYS OFF: NOT WITH HDMI",
    [R64_SAY_NO_READ] = "ROLL: CANNOT READ CARD 1",
    [R64_SAY_CONFIRM_EXIT] = "ROLL MENU: CONFIRM EXIT IN 30S",
    [R64_SAY_EXITED] = "ROLL ENDED - PHOTOS KEPT",
    [R31_SAY_L] = "RESIZE SKIPPED - CHECK SIZE",
    [R31_SAY_WIDE] = "PANORAMA SAVED AS 16:9"
};
static uint32_t put(char *o, uint32_t n, const char *s) {
    while (*s && n < 31u) o[n++] = *s++;
    o[n] = 0;
    return n;
}
static uint32_t two(char *o, uint32_t n, uint32_t v) {
    const char d[3] = { (char)('0' + v / 10u % 10u), (char)('0' + v % 10u), 0 };
    return put(o, n, d + (v < 10u));
}

static uint32_t zoom(char *o, uint32_t n) {                 /* the factor of the dial, as 1.25 or 2.0 */
    const uint32_t z = gfx_r64_zoom100() ? gfx_r64_zoom100() : 100u;
    n = two(o, put(o, two(o, n, z / 100u), "."), z % 100u / 10u);
    return z % 10u ? two(o, n, z % 10u) : n;
}

static uint32_t box(void) { return S.say && (S.unseen || TICKS - S.said < SHOW) ? S.say : 0u; }

/* 32 bytes including the terminator, on both the LCD and EVF. */
static uint32_t decimal(char *o, uint32_t n, uint32_t v) {
    char d[11]; uint32_t at = 10u;
    d[at] = 0;
    do { d[--at] = (char)('0' + v % 10u); v /= 10u; } while (v);
    return put(o, n, d + at);
}
static uint32_t prime(char *o) {
    uint32_t mp, f = gfx_r31_primary(&mp);
    if (!mp) return 0u;
    uint32_t n = f ? put(o, decimal(o, put(o, 0u, "EQ "), f), "MM X") : put(o, 0u, "CROP X");
    return put(o, decimal(o, put(o, zoom(o, n), " "), mp), "MP");
}
static uint32_t development(char *o, uint32_t n, uint32_t film, uint32_t p) {
    if (!p) return n;
    if (!n) n = put(o, 0u, p == R31_PULL ? "PULL" : "PUSH");
    n = put(o, n, p == R31_PULL ? " -1" : p == R31_PUSH ? " +1" : " +2");
    const uint32_t ei = gfx_r31_ei(film, p);
    if (ei && n + 5u + (ei >= 100u) + (ei >= 1000u) <= 31u) n = decimal(o, put(o, n, " EI"), ei);
    return n;
}
static uint32_t selected(void) { return g_pro_menu_state.values[R31_ROW_PROCESS] & 3u; }
/* Display only the selector that has been applied. This is not an
 * AE-lock indication or a claim that the light meter took a new sample. */
static uint32_t meter_note(char *o, uint32_t n) {
    if (movie() || (UI_MODE | 2u) == 6u) return n;
    if (!gfx_r323_tele())
        return n && (s_meter == CROP_SPOT || ((S.open | S.want) & METER)) ? put(o, n, " AE WAIT") : n;
    if (!gfx_r64_zoom100()) n = put(o, 0u, "CROP X2.06"); /* actual legacy crop */
    const uint32_t mode = s_meter;
    const char *s = ((S.open | S.want) & METER) || !mode || mode == CHECK_AE ? " AE WAIT" :
                    mode == FACE_AE ? " FACE AE" : mode == STOCK_AE ? " STD AE" :
                    INPUT[IN_METER] == SPOT_WORK ? " SPOT" : " AE WAIT";
    return put(o, n, s);
}
uint32_t gfx_r64_message_due(void) {
    return box() | S.due | s_meter | r64_roll() | gfx_r64_zoom100() | gfx_r64_gear() | gfx_r64_adapter() | gfx_r31_output() | selected();
}

/* Asked only while a screen is lit. The time of what was said in the dark begins now. */
uint32_t gfx_r64_note(char line[32], uint32_t now) {
    if (S.unseen) { S.said = now; S.unseen = 0u; }
    if (S.say && now - S.said >= SHOW) {                    /* it had its time */
        (void)__atomic_and_fetch(&S.due, ~(1u << S.say), __ATOMIC_ACQ_REL);
        S.say = 0u;
    }
    if (!S.say && S.due) { S.said = now; S.say = (uint32_t)__builtin_ctz(S.due); }
    const uint32_t say = S.say, said = S.said;
    if (!say) return 0u;
    if (say == R64_SAY_CROP) {
        uint32_t n = prime(line);
        if (!n) n = zoom(line, put(line, 0u, "DIGITAL CROP X"));
        (void)meter_note(line, n);
    } else if (say >= R64_SAY_COUNT || !k_say[say]) return 0u;
    else (void)put(line, 0u, k_say[say]);
    return (said + SHOW) | 1u;
}

/* "PORTRA 400 135 12/36", or the factor of the front dial. */
uint32_t gfx_r64_state(char line[32]) {
    const uint32_t roll = r64_roll();
    uint32_t n;
    if (roll) {
        const uint32_t s = stock_of(roll & R64_FILM), f = format_of(r31_format(roll), roll >> R64_FRAMES_AT);
        if (s == R64_FILMS || f == R64_FORMATS) return 0u;
        n = put(line, put(line, put(line, 0u, k_short[s]), " "), k_format[f].name);
        n = two(line, put(line, n, " "), roll >> R64_USED_AT & 63u);
        n = two(line, put(line, n, "/"), roll >> R64_FRAMES_AT);
        return development(line, n, roll & R64_FILM, r31_process(roll));
    }
    const uint32_t gear = gfx_r64_gear(), size = gfx_r31_output();
    n = 0;
    if (gear || gfx_r64_zoom100()) {
        n = prime(line);
        if (!n) n = zoom(line, put(line, 0u, gear ? "DIAL: CROP X" : "CROP X"));
    } else if (size) n = put(line, 0u, !gfx_r31_applied() ? "OUTPUT PAUSED" : size == R31_HALF ? "25MP 4:3 SLOW" :
                              size == R31_FINE ? "50MP 4:3 HQ SLOW" : "50MP 4:3 M");
    if (n || s_meter) n = meter_note(line, n);
    if (!selected()) return n;
    const uint32_t film = gfx_r64_film_now();
    return development(line, n, film, gfx_r31_process(film));
}
