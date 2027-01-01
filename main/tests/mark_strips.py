# SPDX-License-Identifier: GPL-2.0-only
"""Stress the direct RAW buffer. Count even a store that leaves the sample unchanged."""
import ctypes as C
import hashlib
import struct

import numpy as np

from tests.isp_guest import MEM_HOOK
from tests.photo_guest import HEIGHT, LINE, PITCH, SAVING, TOP, roll_word

# SHA-256 of the uninterrupted, native C reference, independently regenerated
# with Clang and GCC, including all padding, margins and split boundaries.
# Only 800T changes from V3.0 (120 glow amount 133 -> 135). Substituting the
# original strength into the uninterrupted host path restores the V3.0 digest:
# 73c2c8537799a856c1117a8eff3ea61f2931ae795ff72680f2fa0166f26c556e.
REFERENCE = {
    12: "55036ae5771927188126050acd686270eaca5f782d077ab725290a4bf7c3f5a1",
    2: "9142665b256b6e51a24bfa70fbd8e6d9d779576230ebac8b5cce7b24da4562f4",
    25: "260f680e6a986261ef2620b77f6dc2e222a8bff6b6835a63cf57402709b5f41b",
}


def reference_plane(host, job, plane, film, roll):
    """Recompute outside the guest, independent of its prior interrupted state."""
    photo = plane.copy()
    ptr = photo.ctypes.data_as(C.c_void_p)
    host.host_lens(0, (C.c_uint32 * 31)())
    if film == 12:
        work = np.zeros(host.host_work(), np.uint8)
        assert host.host_glow(ptr, job, roll, 0, 4096, work.ctypes.data_as(C.c_void_p), film) == 1
    else:
        assert host.host_date(ptr, job, roll, 0, 4096, int(film == 25)) == 1
    return photo


def strips(g, host, job):
    for film, digest in REFERENCE.items():
        y0 = 4080 if film == 12 else 7920
        plane = np.full((HEIGHT, LINE), 4096, np.uint16)
        if film == 12:
            plane[4094:4158, 8:11656] = 56000  # one light from edge to edge
        marks = 2 if film == 12 else 1
        bound = {12: 32, 2: 6, 25: 8}[film]
        roll = roll_word(film, 2, date=int(film != 12))

        def start():
            raw = g.expose(plane, group=0)
            g.note(roll=roll)
            va = struct.unpack_from("<I", g.d, 4)[0]
            assert va < 0x80000000
            return raw, va + TOP * PITCH

        def shoot(cut, change):
            raw, base = start()
            count, batch, pieces, tail, errors = 0, 0, [], [], []

            def release():
                nonlocal batch
                if batch:
                    pieces.append(batch)
                    batch = 0

            def on_store(_u, _k, address, n, _v, _p):
                nonlocal count, batch
                try:
                    assert g.locks == 1, "an unguarded store into the direct RAW"
                    batch += n
                    if count == cut:
                        if change == "saving":
                            g.u32(SAVING, 0)
                        elif change == "mode":
                            g.u8(0x0399B348, 1)
                        else:
                            g.u32(0x01878010, 7)
                            g.u8(0x03B9FDE7, 1)
                    if cut is not None and count >= cut:
                        y, x = divmod(address - base, PITCH)
                        tail.append((y, x, n))
                    count += 1
                except Exception as exc:
                    if not errors:
                        errors.append(exc)

            key, callback = C.c_size_t(), MEM_HOOK(on_store)
            end = y0 + 2 if cut is None else HEIGHT
            g.ok(g.lib.uc_hook_add(g.uc, C.byref(key), 2048, callback, None, base + y0 * PITCH, base + end * PITCH - 1))
            g.stolen = release
            try:
                g.develop()
            finally:
                g.stolen = None
                g.lib.uc_hook_del.argtypes = [C.c_void_p, C.c_size_t]
                g.ok(g.lib.uc_hook_del(g.uc, key))
                g.u32(SAVING, 0x2000)
                g.u8(0x0399B348, 0)
                g.u32(0x01878010, 1)
                g.u8(0x03B9FDE7, 0)
            if errors:
                raise errors[0]
            assert pieces and not batch and max(pieces) <= 16384 and not g.locks, pieces
            if cut is None:
                assert g.kept() == (film, marks, marks)
                expected = reference_plane(host, job, plane, film, roll)
                assert hashlib.sha256(expected).hexdigest() == digest, "host reference changed"
                assert np.array_equal(raw, expected), "recovered ARM plane disagrees with uninterrupted host"
                assert hashlib.sha256(raw).hexdigest() == digest
                del expected
                if film == 12:
                    assert pieces == [16384, 16384, 13824], pieces
                print(f"  film {film}: reference plane exact, guarded bytes {pieces}")
            else:
                assert tail and g.kept() == (film, marks, 0), (film, count, cut, g.kept())
                writes = sum(n for y, x, n in tail)
                assert writes <= bound and all(y0 <= y <= y0 + 1 for y, x, n in tail), (writes, tail[:10])
                assert max(x + n for y, x, n in tail) - min(x for y, x, n in tail) <= (16 if film == 12 else 4)
                assert np.array_equal(raw[y0 + 2:], plane[y0 + 2:])
                print(f"  film {film}: {change} at store {cut}, {writes} bytes including triggering store, no next group")
            g.finish()

        for cut, change in [(0, "saving"), (43, "mode"), (1025, "layout"), (1950, "saving")]:
            shoot(cut, change)
        if film == 12:
            for cut in (4095, 4096, 8191, 8192):
                shoot(cut, "saving")
        else:
            raw, _ = start()
            g.busy, g.waits = 1000, 0
            g.develop()
            g.busy = 0
            assert 0 < g.waits <= 1000 and not g.locks and g.kept() == (film, marks, 0)
            assert np.array_equal(raw, plane)
            g.finish()
            print(f"  film {film}: busy lock, RAW untouched")
        shoot(None, "recovered")
    print("Guarded strips: 16 interruptions, two lock refusals, three recovered planes exact")
