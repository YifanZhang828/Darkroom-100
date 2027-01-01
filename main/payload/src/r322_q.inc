/* SPDX-License-Identifier: GPL-2.0-only
 * Still-view Q. The UI task alone owns the gesture. Do not let a physical
 * hold reach the editor. Hand one short click to the regular key dispatcher,
 * including the native button lock and Fn assignment checks. The user's Q
 * assignment is never changed. On a tap the granted action blanks the
 * displays. On a hold the granted action is the owner's (normally QUICK MENU).
 * No worker thread calls UI or creates a key. */
enum { Q_HOLD_TICKS = 50u, Q_UP_MESSAGE = 0x5155u, Q_SLOT = 11u };
enum { Q_NONE, Q_TRACK, Q_IGNORE };
enum { Q_TAP = 1u, Q_MENU, Q_CANCEL };
static struct {
    uint32_t start, timer;
    uint8_t gesture, route, release;
} s_qbtn;

static void q_tick(uint32_t id) {
    (void)id;
    s_qbtn.timer = 0u;
    gfx_r64_wake();
}
static uint32_t q_view(void) {
    const uint32_t scr = R16(PRO_SS_FW_LAST_SCR_NO_ADDR);
    /* Includes the quick menu even when MENU_OPEN is zero. No press in
     * an editor, playback, movie, or while the shutter owns the camera. */
    return !g_pro_menu_state.values[R322_ROW_Q] && !s_dark && !MENU_OPEN &&
           shooting() && stills() && !movie() && awake() &&
           scr != 0x112u && scr - 0x400u >= 0x100u && INPUT[IN_ECO] != 1u &&
           !R8(0x01CC0AA6u) && !held(EV_S1) && !held(EV_S2);
}
static void q_abort(void) {
    if (s_qbtn.gesture == Q_TRACK) s_qbtn.gesture = Q_IGNORE;
    if (s_qbtn.route) s_qbtn.route = Q_CANCEL;
}
static void q_key(volatile uint32_t *ev, uint32_t original) {
    volatile uint16_t *mod = (volatile uint16_t *)(ev + 2);
    const uint32_t kind = *mod & KIND;
    if (original == EV_OURS && ev[1] == Q_UP_MESSAGE) {
        if (s_qbtn.release) {
            s_qbtn.release = 0u;
            if (s_qbtn.route && !q_view()) s_qbtn.route = Q_CANCEL;
            ev[0] = EV_Q; ev[1] = 0u; *mod = RELEASE;
        }
        return;
    }
    /* A real release after the timer belongs to the hold, including when
     * the first click already opened Q. With a lost release, a fresh down
     * always starts from the screen actually visible now. */
    if (ev[0] == EV_Q && !kind && !ev[1]) {
        if (s_qbtn.release) { ev[0] = 0u; return; }
        s_qbtn.gesture = s_qbtn.route = 0u;
        if (!q_view()) return;
        s_qbtn.start = TICKS;
        s_qbtn.gesture = Q_TRACK;
    }
    if (!s_qbtn.gesture) return;
    const uint32_t is_q = ev[0] == EV_Q;
    if (!is_q && original != EV_OURS) {
        if ((original && original < 0x4000u && original != EV_EYE && !kind) ||
            (original >= EV_TOUCH && original <= EV_TOUCH_LAST) || !q_view()) q_abort();
        return;
    }
    if (is_q) ev[0] = 0u;
    const uint32_t up = is_q && (kind & RELEASE);
    const uint32_t watch = s_qbtn.gesture == Q_TRACK;
    if (up) s_qbtn.gesture = Q_NONE;
    if (!watch) return;
    if (!q_view()) { q_abort(); return; }
    const uint32_t elapsed = TICKS - s_qbtn.start;
    if (!up && elapsed < Q_HOLD_TICKS) {
        /* May already be armed by a previous tap. Its wake verifies the
         * new deadline and rearms for the remainder. A timer failure
         * still leaves a real release to classify by elapsed time. */
        timer((Q_HOLD_TICKS - elapsed) * 10u, q_tick, &s_qbtn.timer);
        return;
    }
    if (!up) s_qbtn.gesture = Q_IGNORE;
    /* Reserve the matching release FIRST. No down can escape on a full
     * queue. This event becomes the single down only after success. */
    if (post(EV_OURS, Q_UP_MESSAGE)) return;
    s_qbtn.release = 1u;
    s_qbtn.route = elapsed < Q_HOLD_TICKS ? Q_TAP : Q_MENU;
    ev[0] = EV_Q; ev[1] = 0u; *mod = 0u;
}

uint32_t gfx_r322_q_fn(uint32_t slot) {
    /* The still UI can grant Q on the down itself. Some Fn paths grant
     * at release. Consume the one grant in either case. */
    if (slot != Q_SLOT || !s_qbtn.route) return 0u;
    const uint32_t route = s_qbtn.route;
    s_qbtn.route = 0u;
    if (route == Q_CANCEL || !q_view()) return 1u;
    return route == Q_TAP ? gfx_r64_screens_key(1u) : 0u;
}
