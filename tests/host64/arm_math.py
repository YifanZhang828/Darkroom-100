#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the two linked photo kernels against integer arithmetic and portable C.

Run from the source root. Uses only the add-on sections of the two ELF files.
The optional --reference source can be a previous copy of pro_subject_nn.c.
"""
import argparse
import ctypes as C
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import numpy as np
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_SP,
                               UC_ARM_REG_LR, UC_ARM_REG_PC)

SRC = Path(__file__).resolve().parents[2] / 'main/payload/src'
STOP, SP, MODEL, WORK, OUT = 0x3010000, 0x3100000, 0x3200000, 0x3240000, 0x3280000
MASK = 0xffffffff


class Arm:
    def __init__(self, build, slot):
        self.cpu = u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.mem_map(0x3000000, 0x300000)
        with (build / f'gfx100s_pro_slot_{slot}.elf').open('rb') as f:
            elf = ELFFile(f)
            for name, prefix in (('.app', 'slot'), ('.room', 'room')):
                section = elf.get_section_by_name(name)
                addr = section['sh_addr']
                data = section.data()
                emitted = (build / f'gfx100s_pro_{prefix}_{slot}.bin').read_bytes()
                assert data == emitted, (slot, name, len(data), len(emitted))
                u.mem_map(addr, (len(data) + 4095) & ~4095)
                u.mem_write(addr, data)
            self.sym = {s.name: s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()}

    def call(self, name, *args):
        u = self.cpu
        u.reg_write(UC_ARM_REG_SP, SP)
        u.reg_write(UC_ARM_REG_LR, STOP)
        sentinels = [(UC_ARM_REG_R4 + i, 0x1f2e3d40 + i) for i in range(8)]
        for reg, v in sentinels:
            u.reg_write(reg, v)
        for i, v in enumerate(args[:4]):
            u.reg_write(UC_ARM_REG_R0 + i, v & MASK)
        if len(args) > 4:
            u.mem_write(SP, struct.pack('<%dI' % (len(args) - 4), *(v & MASK for v in args[4:])))
        u.emu_start(self.sym[name], STOP, count=20_000_000)
        assert u.reg_read(UC_ARM_REG_PC) == STOP and u.reg_read(UC_ARM_REG_SP) == SP, name
        assert all(u.reg_read(r) == v for r, v in sentinels), name
        return C.c_int32(u.reg_read(UC_ARM_REG_R0)).value


def test_gain(arm):
    u = arm.cpu
    data = np.arange(65536, dtype=np.int64)
    np.random.default_rng(6463).shuffle(data)
    raw = data.astype('<u2').tobytes()
    guard = b'\x5A\xAA' * 32
    n = 0
    for black in (0, 1, 256, 1024, 4096, 8192, 16383):
        for gain in (1, 2048, 4095, 4096, 4097, 8191, 8192, 8193, 11111, 16383,
                     16384, 16385, 24576, 30720, 32767, 32768):
            u.mem_write(MODEL - len(guard), guard + raw + guard)
            arm.call("pro_mf_gnd_row", MODEL, len(data), black, gain)
            got = np.frombuffer(u.mem_read(MODEL, len(raw)), '<u2')
            want = np.where(data <= black, data, black + (((data - black) * gain + 16384) >> 15))
            bad = np.flatnonzero(got != want)
            if len(bad):
                i = bad[0]
                raise AssertionError((black, gain, i, data[i], want[i], got[i]))
            assert u.mem_read(MODEL - len(guard), len(guard)) == guard
            assert u.mem_read(MODEL + len(raw), len(guard)) == guard
            n += len(data)
    print(f"  GND: {n} samples / all 16-bit codes, guards and registers OK", flush=True)


def portable(tmp, reference):
    fn = Path(tmp) / 'layout.c'
    fn.write_text('#include "pro_subject_nn.h"\n#include <stddef.h>\n'
                  'int offset_raw(void) { return offsetof(SnnWork,raw); }\n'
                  'int work_size(void) { return sizeof(SnnWork); }\n')
    out = Path(tmp) / 'portable.so'
    subprocess.run([os.environ.get("HOST_CC", "cc"), "-std=c11", "-O2", "-DPRO_SECOND_LOOK=1",
                    "-shared", "-fPIC", "-I", str(SRC), str(reference), str(fn), "-o", str(out)], check=True)
    return C.CDLL(str(out))


def test_model(arm, host, path):
    data = path.read_bytes()
    w, h, _, _, _, classes = struct.unpack_from('<HH4B', data, 16)
    eye = w == 64
    cmd = 'gfx_snn_check_eye' if eye else 'gfx_snn_check'
    u = arm.cpu
    u.mem_write(MODEL, data)
    model = C.create_string_buffer(data)
    assert getattr(host, cmd)(model, len(data)) == arm.call(cmd, MODEL, len(data)) == 1
    assert arm.call(cmd, MODEL, len(data) - 1) == 0
    size = host.work_size()
    offset = host.offset_raw()
    buf = C.create_string_buffer(size + 64)
    ref = C.c_void_p((C.addressof(buf) + 63) & -64)
    result = C.create_string_buffer(512)
    rng = np.random.default_rng(7061)
    y, x = np.indices((h, w))
    images = [np.full((h, w), 128, np.uint8),
              ((7 * x + y * 13) ^ (x * y)).astype(np.uint8),
              rng.integers(0, 256, (h, w), dtype=np.uint8)]
    count, cells = 0, 0
    for idx, source in enumerate(images):
        pixel = source.tobytes()
        C.memset(ref, 0, size)
        C.memmove(ref, pixel, len(pixel))
        u.mem_write(WORK, pixel.ljust(size, b'\0') + b'\xaa' * 64)
        host.gfx_snn_begin(model, ref)
        arm.call("gfx_snn_begin", MODEL, WORK)
        for step in range(500):
            status = host.gfx_snn_step(model, ref)
            assert arm.call("gfx_snn_step", MODEL, WORK) == status, (path.name, idx, step)
            count += 1
            if status: break
        else:
            raise AssertionError('classifier did not complete')
        raw = C.string_at(ref.value + offset, 144 * 4 * 4)
        assert raw == u.mem_read(WORK + offset, len(raw)), (path.name, idx, "raw scores")
        if eye:
            for slack in (0, 4096):
                n = host.gfx_snn_eyes(model, ref, slack, result)
                assert n == arm.call('gfx_snn_eyes', MODEL, WORK, slack, OUT) and n <= 2
                assert result.raw[:n*6] == u.mem_read(OUT, n*6)
        else:
            for cls in range(classes):
                host.gfx_snn_point(model, ref, cls, result)
                arm.call('gfx_snn_point', MODEL, WORK, cls, OUT)
                assert result.raw[:16] == u.mem_read(OUT, 16), (path.name, idx, cls)
                for window in ((0, 0, 1536, 1536), (420, 800, 1012, 1101)):
                    score = host.gfx_snn_inside(model, ref, cls, *window)
                    assert arm.call('gfx_snn_inside', MODEL, WORK, cls, *window) == score
            for kind in range(2, 6):
                assert arm.call('gfx_snn_top', MODEL, WORK, kind) == host.gfx_snn_top(model, ref, kind)
            for slack in (0, 4096):
                n = host.gfx_snn_boxes(model, ref, 0xfc, slack, result, 8)
                assert arm.call('gfx_snn_boxes', MODEL, WORK, 0xfc, slack, OUT, 8) == n and n <= 8
                assert result.raw[:12*n] == u.mem_read(OUT, 12*n)
            if idx == 2:
                # Force each position to win once. This exercises the row and
                # column computation even if a real test image has a tied score.
                for cell in range(144):
                    values = bytearray(144 * 4)
                    struct.pack_into('<I', values, cell * 4, 0x10000)
                    C.memmove(ref.value + offset, bytes(values), len(values))
                    u.mem_write(WORK + offset, bytes(values))
                    host.gfx_snn_point(model, ref, 0, result)
                    arm.call('gfx_snn_point', MODEL, WORK, 0, OUT)
                    assert result.raw[:16] == u.mem_read(OUT, 16)
                    assert struct.unpack_from('<i', result.raw, 12)[0] == cell
                    cells += 1
        assert u.mem_read(MODEL, len(data)) == data
        assert u.mem_read(WORK + size, 64) == b'\xaa' * 64
    print(f"  {path.name}: {count} steps, {cells} forced points, scores and coordinates OK", flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("build", type=Path)
    p.add_argument("--models", type=Path, default=Path("build/MODELS"))
    p.add_argument("--reference", type=Path, default=SRC / "pro_subject_nn.c")
    args = p.parse_args()
    paths = sorted(args.models.glob("*.GSC"))
    assert len(paths) == 5
    with tempfile.TemporaryDirectory() as tmp:
        host = portable(tmp, args.reference)
        for slot in "ab":
            print("slot", slot, flush=True)
            arm = Arm(args.build / "_build", slot)
            test_gain(arm)
            for path in paths:
                test_model(arm, host, path)
    print("PASS")


if __name__ == '__main__':
    main()
