/* SPDX-License-Identifier: GPL-2.0-only */
/* R6.4 for stills on GFX100S 2.13: a roll of film, digital crop on the front dial, 21:9, date back,
 * film names in the photo and the displays-off key. Shared declarations. */
#ifndef PRO_R64_H
#define PRO_R64_H
#include <stdint.h>

/* Menu rows that R6.3 used for movies. The ids stay, so every table keeps its shape. */
enum {
    R31_ROW_GRAIN = 24, R64_ROW_FILM = 25, R64_ROW_FORMAT = 26, R64_ROW_DATE = 28, R64_ROW_ROLL = 29,
    R64_ROW_WIDE = 30, R31_ROW_OUTPUT = 31, R64_ROW_DIAL = 33, R31_ROW_PROCESS = 50, R31_ROW_FILTER = 48, R31_CATEGORY = 0x360, R31_CATEGORIES = 5,
    R322_ROW_Q = 53, R322_ORDER = 56, R322_INFO = 57, R322_DST = 58,
    R32_SECTION = 0x830, R32_ABOUT = R32_SECTION + R31_CATEGORIES, R32_IMAGE_SIZE = 0x435
};
/* One volatile 21:9 bit per size bank. The ordinary PSAM bank is bit 0.
 * Use the same bank lookup as the film menu. The raw mask is never a
 * native setting or a menu ID. It is part of the existing BACK snapshot. */
static inline uint32_t r32_size_bit(void) {
#ifdef __arm__
    const uint32_t bank = ((uint32_t (*)(void))0x01196DACu)();
    if (bank < 6u) return 2u << bank;
#endif
    return 1u;
}
/* Commands have no lasting menu value. The default for any visit is KEEP. */
enum { R64_KEEP, R64_LOAD, R64_EXIT_REQUEST, R64_EXIT_CONFIRM, R64_ACTIONS };
enum { R64_DATE_CHOICES = 1
#define ZONE(shortname, caption, std, dst, east, rule) + 1
#include "r64_zones.inc"
#undef ZONE
};
_Static_assert(R64_DATE_CHOICES <= 64, "time zone fits the packed roll state");
enum { R31_LOOKS = 61, R31_FILTERS = 6, R64_FILMS = 43, R64_FORMATS = 9 };               /* choices of the first two rows */
enum { R64_135 = 1, R64_645, R64_66, R64_67, R64_68, R64_69, R31_612, R31_617 };
enum { R31_NATIVE, R31_M, R31_HALF, R31_FINE, R31_OUTPUTS };
enum { R31_NORMAL, R31_PULL, R31_PUSH, R31_PUSH2, R31_PROCESSES };

/* One word for all tasks. 0: no roll in use. Film, format and date change only while no photo is taken or saved, so a photo
 * finds the same ones from its exposure to its file. */
enum {
    R64_FILM = 63, R64_FORMAT_AT = 6, R64_DATE = 1 << 9, R64_ZONE_AT = 10, R64_USED_AT = 16, R31_PROC_AT = 22, R64_FRAMES_AT = 24
};
/* Photos of a roll that may be on their way to the card at once. Each then has a place for its gain map outside stock's memory
 * (r64_gain.c), and stock keeps enough windows free: every JPEG that waits holds up to 5 of 85, a RAW 13. */
enum { R64_WAITING = 4 };
extern volatile uint32_t g_r64_roll;
static inline uint32_t r64_roll(void) { return __atomic_load_n(&g_r64_roll, __ATOMIC_ACQUIRE); }
static inline uint32_t r64_roll_film(void) { return r64_roll() & R64_FILM; }                     /* 1 to 61 */
/* The two panoramas share format code 7, distinguished by the frame
 * count. A standard legacy roll keeps its exact word. 36 fits in six bits. */
static inline uint32_t r31_format(uint32_t w) {
    uint32_t f = w >> R64_FORMAT_AT & 7u;
    return f == R31_612 && (w >> R64_FRAMES_AT) == 4u ? R31_617 : f;
}
static inline uint32_t r64_roll_format(void) { return r31_format(r64_roll()); }
static inline uint32_t r31_process(uint32_t w) { return w >> R31_PROC_AT & 3u; }
static inline uint32_t r31_bw(uint32_t film) { return film-25u<8u || film-49u<13u; }
static inline uint32_t r31_halation(uint32_t film) {
    return film==46u ? 129u : film==47u ? 181u : film==12u ? 218u : 0u;
}
uint32_t gfx_r31_process(uint32_t film);
uint32_t gfx_r31_filter(uint32_t film);
uint32_t gfx_r31_emulsion(uint32_t film);
uint32_t gfx_r322_style(void);                         /* date-back settings of the loaded roll */
typedef struct { uint16_t code, radius; uint8_t chroma, family, rise, activity; } R31Grain;
static inline void r31_texture(uint32_t id,R31Grain *g) {
    static const uint8_t trim[R31_LOOKS+1][2] = {
#include "r31_texture.inc"
    };
    id=id<=R31_LOOKS?id:0u;
    g->rise=trim[id][0];
    g->activity=trim[id][1];
}
uint32_t gfx_r31_grain_model(uint32_t film, R31Grain *g);
uint32_t gfx_r31_ev(uint32_t film, uint32_t process);
uint32_t gfx_r31_ei(uint32_t film, uint32_t process);
void gfx_r31_tone(uint32_t film, uint32_t process, uint8_t *out);
uint32_t gfx_r31_output(void);                     /* desired, outside a roll */
uint32_t gfx_r31_applied(void);                    /* refreshed still settings */
uint32_t gfx_r31_focal(void);
uint32_t gfx_r31_primary(uint32_t *mp);            /* equivalent focal length in mm, or 0 */

/* With the date present, bits 10..15 contain the zone index minus one.
 * Existing date-on (GMT) and date-off words do not change. */
static inline uint32_t r64_roll_zone(uint32_t word) {
    return word & R64_DATE ? ((word >> R64_ZONE_AT) & 63u) + 1u : 0u;
}

/* ---- r64_roll.c ---- */
void gfx_r64_ui_event(volatile uint32_t *ev);           /* UI task, before everything else of ours */
void gfx_r64_dispatch(void);                            /* UI task, each event on its last step to stock */
void gfx_r64_settings(uint32_t why);                    /* instead of stock's 0x011926C4 */
uint32_t gfx_r322_single(void);                    /* actual emulsion ID in ordinary stills, or 0 */
uint32_t gfx_r322_choice(uint32_t id);             /* physical stock vs native/digital looks */
uint32_t gfx_r322_pinned(void);                    /* accepted single frame, until the UI observes idle */
uint32_t r322_print(void);                         /* emulsion used by the JPEG currently being made */
uint32_t gfx_r322_render_mode(uint32_t current);  /* an older native/digital shot may still be busy */
static inline uint32_t r322_fixed(void) { return r64_roll() || r322_print(); }
uint32_t gfx_r64_raw_in_use(void);                      /* RAW as stock has it, without what a roll puts there */
uint32_t gfx_r64_rear_disp(uint32_t id, uint32_t area); /* a stored setting of stock's, 0 while both displays are off */
void gfx_r64_photo_saved(const uint8_t *job, uint32_t part, uint32_t ok);       /* saving task */
void gfx_r64_menu_closing(void);                        /* UI task */
uint32_t gfx_r64_screens_key(uint32_t ours);            /* an Fn button, ours: with DISPLAYS OFF. 1: stock must not have it */
void gfx_r64_wake(void);                                /* any task: the UI task looks here again */
uint32_t gfx_r64_quiet(void);                           /* no photo is being taken or saved */
uint32_t gfx_r64_action_available(uint32_t action);
void gfx_r64_action_selected(uint32_t action);
uint32_t gfx_r64_menu_value(uint32_t row, uint32_t *value);     /* lock the outgoing and incoming film in the UI */
uint32_t gfx_r322_render_value(uint32_t row, uint32_t *value);  /* the current exposure only */
uint32_t gfx_r64_format_ok(uint32_t film_choice, uint32_t format_choice);
uint32_t gfx_r64_format_shown(uint32_t film_choice, uint32_t format_choice);    /* the same, or the first this film was sold in */
enum { R64_CLARITY = 0x3E7, R64_CLARITY_0 = 5 };        /* stock's list of CLARITY, and the choice 0 in it */
uint32_t gfx_r64_row_locked(uint32_t group, uint32_t item);     /* a stock row that a roll fixes, or CLARITY with HDR or a crop */
uint32_t gfx_r32_size_available(void);
uint32_t gfx_r64_own_row(uint32_t group, uint32_t *row);        /* 1: the owner's own row, while something of ours is in use */
uint32_t gfx_r64_say(uint32_t what);                    /* UI task. Always 1 */
uint32_t gfx_r64_message_due(void);                     /* drawing side */
uint32_t gfx_r64_dark(void);                            /* the same: both screens are off */
uint32_t gfx_r64_adapter(void);                         /* the same: a mount adapter's distortion keeps the next JPEG from being HDR */
uint32_t gfx_r64_note(char line[32], uint32_t now);     /* a box: when it has to go, or 0 */
uint32_t gfx_r64_state(char line[32]);                  /* a line that stays */
extern const char *const k_r64_film_name[R31_LOOKS+1];           /* English names, as in the film menu */
uint32_t gfx_r64_film_ev100(uint32_t film);             /* HDR headroom of this film in 1/100 EV, 0 for no film */

/* ---- r64_crop.c ---- */
uint32_t gfx_r64_wide(void);                            /* 21:9 is chosen, and no roll is in use */
uint32_t gfx_r64_gear(void);                            /* the front dial turns the crop now */
uint32_t gfx_r64_zoom100(void);                         /* digital crop of the front dial, 100 times the factor. 0: none */
uint32_t gfx_r64_frame(void);                           /* sensor pixels across the next photo, of 11648. 0: all */
uint32_t gfx_r64_window(const uint8_t *job);            /* the same for a photo that is being worked on */
uint32_t gfx_r64_film(const uint8_t *job);              /* its film of ours, 1 to 61, or 0 */
void gfx_r64_refilm(const uint8_t *job);                /* before stock makes the picture */
/* What a photo keeps from its exposure to its file. lit: address of the RAW picture that has the marks, done: which ones,
 * wide: 1 it is to be 21:9, 2 its JPEG is. The two exposure flags share
 * one byte. A roll frame keeps its film even if the UI has since moved on. */
enum { R64_SHOT_SINGLE = 1u, R64_SHOT_ROLL = 2u, R31_PANO_AT = 2u, R31_LOOK_AT = 4u,
       R31_ASK = 64u, R31_STAGED = 128u, R31_REDUCED = 192u, R31_STATUS = 192u };
typedef struct {
    const uint8_t *volatile job;
    volatile uint32_t lit;
    volatile uint16_t window;
    volatile uint8_t film, marks, done, flags, wide, zone; /* zone uses the previous padding byte */
    volatile uint16_t style;                            /* 5 pattern bits, 4 field bits and 2 DST bits */
    volatile uint8_t fixed;                             /* preserve the accepted film across C1..C6 */
} R64Shot;
#if UINTPTR_MAX == UINT32_MAX
_Static_assert(sizeof(R64Shot) == 20u, "date snapshot appended, previous field offsets unchanged");
#endif
R64Shot *gfx_r64_shot(const uint8_t *job);              /* 0: none noted for this record */
static inline uint32_t r31_status(const R64Shot *s) { return s ? s->flags & R31_STATUS : 0u; }
/* A job that requests a reduction never requests a panorama. Its two
 * otherwise unused gate bits distinguish 2:1 (0) from 182:129 (3). */
static inline uint32_t r31_fine(const R64Shot *s) {
    return r31_status(s) && ((s->flags >> R31_PANO_AT) & 3u) == 3u;
}
static inline uint32_t r31_look(const R64Shot *s) { return s ? s->flags >> R31_LOOK_AT & 3u : 0u; }
/* An unused panorama index on a non-panoramic still records the full
 * field at the zero step of a virtual lens or a full-field output. The older SURROUND crop
 * must not silently reappear at that step, even if settings change. */
static inline uint32_t r31_framed(const R64Shot *s) {
    return s && ((s->flags & (R31_STATUS|R64_SHOT_ROLL)) || ((s->flags >> R31_PANO_AT) & 3u) == 3u);
}
static inline void r31_set_status(R64Shot *s, uint32_t status) {
    s->flags = (uint8_t)((s->flags & ~R31_STATUS) | status);
}
uint32_t gfx_r323_tele(void);                         /* active digital JPEG source width <= 1/2 of full */
uint32_t gfx_r64_crop_event(uint32_t press);            /* UI task. 1: 21:9 went on or off, the settings in use must be renewed */

/* ---- r64_wide.c ---- */
void gfx_r64_wide_use(uint32_t on);                     /* UI task: the settings in use are for 21:9 */
uint32_t gfx_r64_wide_used(void);
void gfx_r64_wide_view(int32_t w, int32_t *up, int32_t *down);      /* of the photo in a 16:9 view that is w wide */
void gfx_r64_wide_window(uint32_t layer, uint32_t display, uint32_t mode, const uint16_t *shape, uint32_t kind, uint32_t movie, int32_t *out);
void gfx_r64_wide_shot(uint32_t layer, int16_t *win);
void gfx_r64_tramp_review_bars(void);
void gfx_r64_tramp_review_last(void);
void gfx_r64_tramp_play_turn(void);
void gfx_r64_tramp_play_raw(void);
uint32_t gfx_r64_wide_height(const uint8_t *job, int32_t *down);        /* lines of a 21:9 JPEG, or 0 */
uint32_t gfx_r64_uncut(const uint8_t *job);             /* it is to be 21:9 and still 16:9 */
void gfx_r64_cut(uint8_t *job, uint32_t part);          /* saving task, before the JPEG goes to the card */

/* ---- r64_marks.c ---- */
enum { R64_MARK_DATE = 1, R64_MARK_GLOW = 2, R31_MARK_GRAIN = 4, R31_MARKS = 7, R31_FILTER_AT = 3 };
typedef struct { uint32_t want, done, why, start, glow, stop, photos; } R64Marks;
extern volatile R64Marks g_r64_marks;
uint32_t gfx_r64_marks(const uint8_t *job);             /* the light this photo gets */
uint32_t gfx_r64_unmarked(const uint8_t *job);          /* and what of it is missing */
void gfx_r64_expose(const uint8_t *job, const uint32_t *d, const uint32_t *stack, uint32_t lr);
uint32_t gfx_r64_date_box(const uint8_t *job, int32_t box[4]);  /* 1: a date is in there, in sensor samples from the centre */
/* Stock corrects distortion after us: a place in the JPEG, from its centre, is `stretch` times that far out in the picture here.
 * For the task that develops photos. step 0: no correction. scale 0: a correction that can't be true. */
typedef struct { const uint32_t *step; uint32_t scale; } R64Lens;
R64Lens gfx_r64_lens(const uint8_t *job);
int32_t gfx_r64_stretch(const R64Lens *l, int32_t x, int32_t y);

/* ---- r64_name.c ---- */
void gfx_r64_caption(uint8_t *job, uint32_t part);      /* saving task, before the JPEG goes to the card */
void gfx_r64_seen(const uint8_t *tiff, uint32_t size);  /* Playback reads the EXIF part of a file */
uint32_t gfx_r64_shown(void);                           /* film 1 to 61 | development << 6, or 0 */
uint8_t *gfx_r64_tiff(uint8_t *jpeg, uint32_t *size);   /* the EXIF part of a JPEG of stock's, or 0. Then places in it, or 0: */
uint32_t gfx_r64_exif(const uint8_t *tiff, uint32_t size, uint32_t ifd, uint32_t tag);          /* an entry of a directory */
uint32_t gfx_r64_exif_bytes(const uint8_t *tiff, uint32_t size, uint32_t tag, uint32_t type, uint32_t *n);      /* a long one */

/* ---- pro_hw_lut_rawconv.c ---- */
uint32_t gfx_r64_film_now(void);                        /* the film of a photo taken now, 1 to 61, or 0 */
uint32_t gfx_pro_natcolor_mode(void);

/* The card side in pro_card_load.c: one request at a time, asked by the UI task. */
enum { R64_CARD_IDLE, R64_CARD_BUSY, R64_CARD_DONE };
enum { R64_RECORD = 80, R64_CARD_TAKEN = -10 };         /* the second: an error that says "not now", PRO_HWLUT_SD_ERR_BUSY */
uint32_t gfx_r64_card_state(int32_t *rc);               /* DONE is told once */
void gfx_r64_card_read(void);
void gfx_r64_card_write(uint32_t which, const uint8_t *record);
const uint8_t *gfx_r64_card_record(uint32_t which);     /* after a read: 0 without such a file */

/* What gfx_r64_say can say. */
enum {
    R64_SAY_NOTHING, R64_SAY_LOADED, R64_SAY_BACK, R64_SAY_FINISH, R64_SAY_SINGLE, R64_SAY_MERGE, R64_SAY_MULTI, R64_SAY_35,
    R64_SAY_INTERVAL, R64_SAY_P, R64_SAY_S, R64_SAY_A, R64_SAY_M, R64_SAY_PSAM, R64_SAY_WAIT, R64_SAY_COMPLETE, R64_SAY_NO_CARD,
    R64_SAY_NOT_SAVED, R64_SAY_DAMAGED, R64_SAY_BUSY, R64_SAY_CROP, R64_SAY_CROP_35, R64_SAY_NO_DATE, R64_SAY_UNCUT,
    R64_SAY_NO_GLOW, R64_SAY_SETTINGS, R64_SAY_HDMI, R64_SAY_NO_READ, R64_SAY_CONFIRM_EXIT, R64_SAY_EXITED,
    R31_SAY_L, R31_SAY_WIDE, R64_SAY_COUNT
};
#endif
