/* SPDX-License-Identifier: GPL-2.0-only */
/* Civil time for a date back. The input is the photo's local EXIF timestamp
 * and UTC offset, not the time at which the card writer happens to run.
 * Calendar rules are the modern recurring ones, not historical tzdata. */
enum { DATE_CHARS = 21 };
enum { Z_FIXED, Z_EUROPE, Z_AMERICA, Z_AUS, Z_NZ };
typedef struct { int16_t east; uint8_t rule; char code[2][5]; } DateZone;
static const DateZone k_date_zone[] = {
#define ZONE(shortname, caption, std, dst, east, rule) { east, Z_##rule, { std, dst } },
#include "r64_zones.inc"
#undef ZONE
};
_Static_assert(1u + sizeof k_date_zone / sizeof k_date_zone[0] == R64_DATE_CHOICES, "one entry per city");
typedef struct { uint32_t y, m, d, minute; } Civil;

static uint32_t month_length(uint32_t y, uint32_t m) {
    static const uint8_t days[12] = {31,28,31,30,31,30,31,31,30,31,30,31};
    return days[m-1u] + (m == 2u && !(y % 4u) && (y % 100u || !(y % 400u)));
}
/* Each conversion is less than 24 hours. Applying source and destination
 * separately also handles a trip across two dates near the date line. */
static void shift_clock(Civil *t, int32_t delta) {
    int32_t at = (int32_t)t->minute + delta;
    if (at < 0) {
        at += 1440;
        if (!--t->d) {
            if (!--t->m) { t->m = 12u; --t->y; }
            t->d = month_length(t->y, t->m);
        }
    } else if (at >= 1440) {
        at -= 1440;
        if (++t->d > month_length(t->y, t->m)) {
            t->d = 1u;
            if (++t->m == 13u) { t->m = 1u; ++t->y; }
        }
    }
    t->minute = (uint32_t)at;
}
/* Sunday = 0. The date in 't' is UTC for Europe and local STANDARD time
 * elsewhere, so the repeated hour in autumn is never ambiguous. */
static uint32_t after_sunday(const Civil *t, uint32_t m, uint32_t nth, uint32_t minute) {
    if (t->m != m) return t->m > m;
    static const uint8_t bias[] = { 0,3,2,5,0,3,5,1,4,6,2,4 };
    const uint32_t y = t->y - (m < 3u);
    const uint32_t weekday = (y + y/4u - y/100u + y/400u + bias[m-1u] + 1u) % 7u;
    const uint32_t first = 1u + (7u - weekday) % 7u;
    const uint32_t day = first + 7u * (nth ? nth - 1u : (month_length(t->y,m) - first) / 7u);
    return t->d != day ? t->d > day : t->minute >= minute;
}
static uint32_t summer_time(const Civil *t, uint32_t rule) {
    if (rule == Z_EUROPE) return after_sunday(t,3,0,60) && !after_sunday(t,10,0,60);
    if (rule == Z_AMERICA) return after_sunday(t,3,2,120) && !after_sunday(t,11,1,60);
    if (rule == Z_AUS || rule == Z_NZ)
        return (rule == Z_AUS ? after_sunday(t,10,1,120) : after_sunday(t,9,0,120)) || !after_sunday(t,4,1,120);
    return 0u;
}

static char *date_pair(char *p, uint32_t v) {
    *p++ = (char)('0' + v / 10u);
    *p++ = (char)('0' + v % 10u);
    return p;
}

/* The low byte is the original city. Remaining bits are the style latched
 * for this photo. Fill unused cells with zeros. A full 21-cell imprint
 * does not have room for a terminator. Reject bad inputs before writing. */
static uint32_t clock_text(const uint8_t *t, const uint8_t *z, uint32_t id, char out[DATE_CHARS]) {
    const uint32_t pattern = id >> 8 & 31u, info = id >> 13 & 15u, dst = id >> 17;
    id &= 255u;
    if (!t || !z || !out || !id || id >= R64_DATE_CHOICES || pattern >= 30u || info >= 10u || dst >= 3u) return 0u;
    const uint32_t century = two(t), year = two(t+2), zh = two(z+1), zm = two(z+4),
                   hour = two(t+11), minute = two(t+14);
    Civil a = { century * 100u + year, two(t+5), two(t+8), hour * 60u + minute };
    if (century > 99u || year > 99u || a.y < 1970u || t[4] != ':' || t[7] != ':' || t[10] != ' ' ||
        t[13] != ':' || t[16] != ':' || a.m - 1u >= 12u || hour > 23u || minute > 59u || two(t+17) > 59u ||
        (z[0] != '+' && z[0] != '-') || z[3] != ':' || zh > 14u || (zh == 14u && zm) || zm > 59u ||
        a.d - 1u >= month_length(a.y,a.m)) return 0u;
    const int32_t east = (int32_t)(zh * 60u + zm);
    shift_clock(&a, z[0] == '-' ? east : -east);
    const DateZone *zone = &k_date_zone[id-1u];
    if (zone->rule != Z_EUROPE) shift_clock(&a, zone->east);
    const uint32_t summer = dst ? (dst == 2u && zone->rule != Z_FIXED) : summer_time(&a, zone->rule);
    if (zone->rule == Z_EUROPE) shift_clock(&a, zone->east);
    if (summer) shift_clock(&a, 60);
    if (a.y > 9999u) return 0u;
    /* Bits select month/day, year, time and zone. A missing year leaves
     * the other two fields in their chosen order. */
    static const uint8_t fields[] = {15, 3, 7, 5, 1, 4, 13, 12, 11, 9};
    static const uint8_t order[3][3] = { {0,1,2}, {2,1,0}, {1,2,0} };
    const uint32_t mask = fields[info];
    char *p = out;
    if (mask & 1u) {
        const uint32_t part[3] = { a.y % 100u, a.m, a.d };
        const uint8_t *seq = order[pattern % 15u / 5u];
        const char sep = "./- "[pattern % 5u];
        for (uint32_t i = 0u; i < 3u; ++i) {
            const uint32_t k = seq[i];
            if (!k && !(mask & 2u)) continue;
            if (p != out && sep) *p++ = sep;
            if (!k && pattern < 15u) p = date_pair(p, a.y / 100u);
            p = date_pair(p, part[k]);
        }
    }
    if (mask & 4u) {
        if (p != out) *p++ = ' ';
        p = date_pair(p, a.minute / 60u);
        *p++ = ':';
        p = date_pair(p, a.minute % 60u);
    }
    if (mask & 8u) {
        *p++ = ' ';
        for (uint32_t i = 0u; i < 4u; ++i) *p++ = zone->code[summer][i];
    }
    while (p < out + DATE_CHARS) *p++ = 0;
    return 1u;
}
