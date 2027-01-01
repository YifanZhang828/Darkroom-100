/* SPDX-License-Identifier: GPL-2.0-only */
/* The card side of the roll of film, included by pro_card_load.c: A:\ROLLA.R64 and A:\ROLLB.R64, 80 bytes and zeros up to
 * one sector. Opening a file for writing empties it first, so the two are written in turns: whenever the power goes, one of
 * them is whole, and the newer whole one counts.
 * Same rules as for reading: one file of ours at a time, never while stock takes or saves a photo, and each answer starts
 * the next step in the card task. */
enum { ROLL_JOB = PRO_CARD_KINDS, ROLL_BYTES = 512, WRITE = FIND + 1, ROLL_READ = 1, ROLL_WRITE = 2 };
_Static_assert((int32_t)R64_CARD_TAKEN == (int32_t)PRO_HWLUT_SD_ERR_BUSY, "one number, two names");
static struct {
    volatile uint32_t ask, done;                            /* the UI task sets ask, the loader takes it back */
    volatile int32_t rc;
    uint32_t woken;
    volatile uint8_t got[2], record[2][R64_RECORD], out[R64_RECORD];
} s_roll;

/* Playback too: the count may still be on its way there. When the camera switches off or sleeps nothing is read any more. But the
 * last frame is counted: stock asks for the end at once, saves the photo first, and takes the card away after that. */
static int32_t roll_stop(void) {
    if ((RD8(0x01CBFC98u) >= 13u || RD8(0x01CBFC9Bu) >= 13u) && (s_roll.ask < ROLL_WRITE || !ready('A'))) return PRO_HWLUT_SD_ERR_BUSY;
    return ms() - s_job.since > JOB_MS ? PRO_HWLUT_SD_ERR_IO : 0;
}

static void roll_path(uint32_t which) {
    static const char name[] = "A:\\ROLLA.R64";
    for (uint32_t i = 0u; i < sizeof name; ++i) s_path[i] = name[i];
    s_path[7] = (char)('A' + which);
}

static void roll_next(int32_t status, uint32_t value) {     /* card task */
    const uint32_t step = s_io.step;
    if (step == OPEN) {
        s_io.file = status ? 0u : value;
        s_io.opened = status ? status : value ? 0 : -1;
        if (!s_io.file) { finish(status != 0); return; }
    } else if (step == WRITE) s_io.status = status;
    else {
        if (status) s_io.status = status;
        finish(!status || !ready(s_io.drive) || !pro_sd_still_open(s_io.file));
        return;
    }
    if (!ready(s_io.drive)) { s_io.status = -1; finish(1u); return; }
    if (step == OPEN) {                                     /* the file is empty now, so it is filled in any case */
        s_io.step = WRITE;
        ((void (*)(void (*)(int32_t, uint32_t), uint32_t, uint32_t, const void *))0x012B3258u)(roll_next, s_io.file, ROLL_BYTES, s_piece);
        return;
    }
    s_io.step = CLOSE;
    FS_CLOSE(roll_next, s_io.file, 0u, 0u);
}

static int32_t roll_write(uint32_t which) {
    const int32_t rc = claim('A');
    if (rc) return rc;
    roll_path(which);
    for (uint32_t i = 0u; i < ROLL_BYTES; ++i) ((volatile uint8_t *)s_piece)[i] = i < R64_RECORD ? s_roll.out[i] : 0u;
    pro_hwlut_dcache_clean_inv_range(s_piece, PIECE, 0);
    s_io.drive = 'A'; s_io.offset = 0u; s_io.len = ROLL_BYTES;
    begin(OPEN);
    /* The driver itself. Stock's wrapper takes every file opened for writing for a photo, and sets the last file number to 0
     * for one outside DCIM. claim() has just seen that slot and driver are there. */
    const uint32_t driver = RD32(0x019D7270u + RD32(0x019D6F9Cu) * 4u);
    const uint32_t file = ((uint32_t (*)(void (*)(int32_t, uint32_t), const char *, uint32_t))RD32(driver + 0x64u))(roll_next, s_path, 3u);
    if (!answered() || !file || s_io.opened) return PRO_HWLUT_SD_ERR_IO;
    return s_io.status ? PRO_HWLUT_SD_ERR_IO : 0;
}

static int32_t roll_read(void) {
    for (uint32_t which = 0u; which < 2u; ++which) {
        s_roll.got[which] = 0u;
        roll_path(which);
        const int32_t n = read_piece('A', 0u, ROLL_BYTES);
        if (n == PRO_HWLUT_SD_ERR_NOT_FOUND) continue;
        if (n < 0) return n;
        if (n < R64_RECORD) continue;                       /* emptied, and then the power went */
        for (uint32_t i = 0u; i < R64_RECORD; ++i) s_roll.record[which][i] = s_piece[i];
        s_roll.got[which] = 1u;
    }
    return 0;
}

static void roll_work(void) {
    const uint32_t ask = s_roll.ask;
    if (!ask) return;
    FENCE();
    s_job.kind = ROLL_JOB; s_job.since = ms();
    int32_t rc = s_io.busy ? PRO_HWLUT_SD_ERR_BUSY : stop();
    if (!rc) rc = ask == ROLL_READ ? roll_read() : roll_write(ask - ROLL_WRITE);
    s_roll.rc = rc;
    s_roll.done = 1u;
    FENCE();
    s_roll.ask = 0u;
    gfx_r64_wake();
}

/* ---- The UI task ---- */
static void roll_ask(uint32_t what) {
    s_roll.done = 0u;
    FENCE();
    s_roll.ask = what;
    FENCE();
    s_roll.woken = ms();
    wake();
}
uint32_t gfx_r64_card_state(int32_t *rc) {
    if (s_roll.ask) {
        if (ms() - s_roll.woken > 2000u) { s_roll.woken = ms(); wake(); }       /* the message can be lost in a full queue */
        return R64_CARD_BUSY;
    }
    FENCE();
    if (!s_roll.done) return R64_CARD_IDLE;
    s_roll.done = 0u;
    *rc = s_roll.rc;
    return R64_CARD_DONE;
}
void gfx_r64_card_read(void) { roll_ask(ROLL_READ); }
void gfx_r64_card_write(uint32_t which, const uint8_t *record) {
    for (uint32_t i = 0u; i < R64_RECORD; ++i) s_roll.out[i] = record[i];
    roll_ask(ROLL_WRITE + (which & 1u));
}
const uint8_t *gfx_r64_card_record(uint32_t which) { return s_roll.got[which] ? (const uint8_t *)s_roll.record[which] : 0; }
