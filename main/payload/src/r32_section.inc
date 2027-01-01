/* SPDX-License-Identifier: GPL-2.0-only
 * V3.21 reserves V3.2's five former selector ids as inert. No current
 * menu may point to them. Delayed events cannot reach a setting. */
static uint32_t r32_section(uint32_t group) {
    return group - R32_SECTION < R31_CATEGORIES;
}
