#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Create and check the V3.30 card archive. Never write to a card/device.

Run from the V3.30 source checkout with a fresh --keep-build directory and
the five pinned models. No official DAT, unmodified RAM image, build
metadata, private files or content from an older card is added to the ZIP.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'main'))
import verify  # noqa: E402
sys.path.insert(0, str(ROOT / 'lab'))
import lens5  # noqa: E402

BINS = ('ffinit.bin', 'ffboot.bin')
IMAGES = ('slot_a', 'slot_b', 'room_a', 'room_b')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def audit(card):
    errors, notes = verify.verify_card_dir(card)
    require(not errors, '\n'.join(errors))
    print(*notes, sep='\n')


def items(build, models):
    audit(build)
    m = json.loads((build / 'manifest.json').read_bytes())
    for key, val in [('target', 'gfx100s-213'), ('version', '3.30'), ('target_firmware', '2.13'),
                     ('profile', 'photos'), ('sd_cube', True), ('firmware_sha256', verify.EXPECTED_DAT_SHA256),
                     ('flash_writes', 0), ('bkup_writes', 0), ('identity_checks_preserved', True)]:
        require(m.get(key) == val, f'{key}: {m.get(key)}')
    require('r64' in m['features'] and not any(m.get(k) for k in
            ('debug_gate', 'boot_trace', 'test_twin', 'feature_tests', 'af_observe', 'mem_watch',
             'clarity_probe', 'user_cube', 'user_flog')), 'Unexpected profile flags')
    data = {name: (build / name).read_bytes() for name in BINS}
    known = json.loads((ROOT / 'CHECKSUMS.json').read_text('utf8'))['pair']
    require({k: sha(v) for k, v in data.items()} == known, 'Not the exact V3.30 release pair')
    for tag, image in zip(IMAGES, verify.hyb2_images(data['ffboot.bin'][verify.HYB2_OFFSET:]), strict=True):
        probe = build / '_build' / f'gfx100s_pro_{tag}.bin'
        require(image == probe.read_bytes(), f'Packaged {tag} differs from test input')
        print('MATCH', tag, len(image), sha(image))
    with tempfile.TemporaryDirectory() as tmp:
        lens5.build(Path(tmp))
        for i in range(1, 5):
            name = f'LENS{i}.TXT'
            data['LENSES/' + name] = (Path(tmp) / name).read_bytes()
    pinned = json.loads((ROOT / 'lab/models.json').read_text('utf8'))
    require({x['name'] for x in pinned} == {n + '.GSC' for n in
            ('ANIMAL', 'BIRD', 'EYE', 'PEOPLE', 'VEHICLE')}, 'Model list mismatch')
    for entry in sorted(pinned, key=lambda x: x['name']):
        name = entry['name']
        b = (models / name).read_bytes()
        require(len(b) == entry['size'] and sha(b) == entry['sha256'], f'Incorrect model {name}')
        data['MODELS/' + name] = b
    require(len(data) == 11, 'Need exactly 11 files')
    return data


def check(path, data):
    with ZipFile(path) as z, tempfile.TemporaryDirectory() as tmp:
        # Verify the allow list and exact sizes before uncompressing anything.
        require(z.namelist() == list(data), 'Duplicate, missing, misplaced or additional entries')
        require(all(i.file_size == len(data[i.filename]) for i in z.infolist()), 'Wrong ZIP entry size')
        require(z.testzip() is None, 'ZIP checksum failed')
        for name, b in data.items():
            require(z.read(name) == b, f'Content mismatch: {name}')
            p = Path(tmp) / name
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(b)
            print(sha(b), ' ', name, sep='')
        audit(Path(tmp))
    print('PASS 11 files', sum(map(len, data.values())), 'bytes uncompressed')
    print(sha(path.read_bytes()), ' ', path.name, sep='')


def pack(path, data):
    with ZipFile(path, 'x') as z:
        for name, b in data.items():
            info = ZipInfo(name, (2026, 12, 29, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, b, compress_type=ZIP_DEFLATED, compresslevel=9)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('build', type=Path)
    p.add_argument('zip', type=Path)
    p.add_argument('--models', type=Path, default=ROOT / 'build/MODELS')
    p.add_argument('--check', action='store_true', help='Only check an existing V3.30 ZIP')
    a = p.parse_args()
    data = items(a.build, a.models)
    if not a.check:
        pack(a.zip, data)
    check(a.zip, data)


if __name__ == '__main__':
    main()
