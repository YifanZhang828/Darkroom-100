/* SPDX-License-Identifier: GPL-2.0-only */
/* Aperture and ISO are the owner's two simulated dial slots. */
static uint8_t desk_lens[16];
#define PRO_R31_MOCK_LENS desk_lens
#include "r5_framing.h"
static uint32_t dial_locked, mock_exposing, mock_eye, mock_eye_events;
static uint32_t dial_slot, dial_reversed, dial_slots[3];
static uint32_t has(uint32_t place) { return place<3u && dial_slots[place]; }
static uint32_t setting(uint32_t id) {
    if(id==0x326u) return dial_slot;
    if(id==0x32au) return dial_reversed;
    return id-0x322u<3u?dial_slots[id-0x322u]:0u;
}
