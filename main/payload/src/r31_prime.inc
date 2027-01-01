/* SPDX-License-Identifier: GPL-2.0-only */
/* Included in r64_crop.c. The dial only changes a centred source window,
 * never optical focal length, focus distance or EXIF lens data.
 *
 * GF nominal prime focal lengths, 0.79 diagonal equivalent at full 4:3.
 * Quantise a window to 16 sensor pixels and check the actual covered area
 * AFTER aspect trim. No digital step below the selected pixel floor. For
 * zoom/unknown lenses retain the same floor but step in ratios instead. */
static const uint16_t k_mm[] = {
    16, 18, 21, 24, 28, 35, 40, 50, 58, 65, 75, 85, 100, 105, 120, 135, 150, 180, 200, 240, 280,
    300, 350, 400, 450, 500, 600, 700, 800, 900, 1000, 1200, 1400, 1600
};
enum { PRIMES = sizeof k_mm / sizeof k_mm[0] };
static volatile uint32_t s_prime; /* nominal lens in high half, 1-based step in low half */
uint32_t gfx_r31_focal(void) {
#if defined(PRO_R31_MOCK_LENS)
    const volatile uint8_t *p = PRO_R31_MOCK_LENS;
#elif defined(__arm__)
    const volatile uint8_t *p = (const volatile uint8_t *)0x0552803au;
#else
    return 0u;
#endif
#if defined(PRO_R31_MOCK_LENS) || defined(__arm__)
    if (p[0] != 'G' || p[1] != 'F') return 0;
    uint32_t f = 0;
    for (uint32_t i = 2; i < 7u; ++i) {
        uint32_t v = p[i];
        if (v == 'm') return f >= 10u && f <= 1000u && p[i+1] == 'm' ? f : 0u;
        if (v - '0' >= 10u) return 0;
        f = f * 10u + v - '0';
    }
    return 0u;
#endif
}
static uint32_t area(uint32_t width) {
    static const uint16_t gate[8][2] = {
        {11648,8736}, {11648,7768}, {11648,6552}, {8736,8736},
        {11648,4304}, {10928,8736}, {10192,8736}, {11648,4992}
    };
    const uint32_t shape = INPUT[0x70], i = gfx_r64_wide_used() ? 7u : shape < 7u ? shape : 0u;
    return (gate[i][0]*width/FULL) * (gate[i][1]*width/FULL);
}
static uint32_t prime_width(uint32_t mode, uint32_t f, uint32_t i) {
    static const uint8_t floor[] = {25,36,50,12};
    if (mode-2u >= sizeof floor || !i) return 0u;
    uint32_t w;
    if (f) {
        if (i > PRIMES) return 0u;
        const uint32_t eq = k_mm[i-1u] * 100u;
        w = 16u * ((f * 79u * (FULL / 16u) + eq/2u) / eq);
    } else {
        if (i >= STEPS) return 0u;
        w = k_step[i].width;
    }
    if (w < k_step[most(INPUT[0x6B])].width || w > FULL - FULL/100u) return 0u;
    return area(w) >= 1000000u * floor[mode-2u] ? w : 0u;
}
static uint32_t prime_step(uint32_t f) {
    const uint32_t saved = s_prime;
    return saved >> 16 == f ? saved & 65535u : 0u;
}
static void turn_prime(uint32_t mode, uint32_t up) {
    const uint32_t f = gfx_r31_focal(), last = f ? PRIMES : STEPS-1u;
    uint32_t i = prime_step(f);
    if (!prime_width(mode,f,i)) i = 0u;    /* a lens or shape change could have reset the view */
    for (;;) {
        if (up ? i >= last : !i) break;
        i = up ? i+1u : i-1u;
        if (!i || prime_width(mode,f,i)) {
            s_prime = f << 16 | i;
            break;
        }
    }
}
static uint32_t user_width(uint32_t mode) {
    if (!mode || !still() || in_35mm()) return 0u;
    if (mode == 1u) return k_step[step_now()].width;
    const uint32_t f = gfx_r31_focal();
    return prime_width(mode,f,prime_step(f));
}
uint32_t gfx_r31_primary(uint32_t *mp) {
    const uint32_t mode = dial_on();
    *mp = 0u;
    if (mode < 2u || !still() || in_35mm()) return 0u;
    const uint32_t f = gfx_r31_focal(), w = prime_width(mode,f,prime_step(f));
    *mp = (area(w ? w : FULL) + 500000u) / 1000000u;
    return (f * 79u * (FULL/16u) + (w ? w : FULL)*50u/16u) / ((w ? w : FULL)*100u/16u);
}
