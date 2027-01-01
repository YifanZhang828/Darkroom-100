#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Round-trip the unmodified V3.21 source's card records in the new simulator.
Pass --legacy-work with a separate trusted V3.21 project source tree. Builds
in a temporary directory. No access to a camera, card or firmware image.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile

import roll_test


def compile_fixture(project, folder, legacy, sanitize):
    """Use each project's own host extraction and its own C tables."""
    anchor = '#include "roll_cases.h"'
    src = project.extract((project.SRC / 'r64_roll.c').read_text(encoding='utf-8'))
    assert src.count(anchor) == 1
    src = '#define HOST_SHOTS 1\n' + src.replace(
        anchor, project.shots() + '\n#define main original_roll_test\n' + anchor + '\n#undef main\n')
    src += '\n#include "legacy_rolls.h"\n'
    name = 'writer' if legacy else 'reader'
    path = folder / (name + '.c')
    out = folder / name
    path.write_text(src, encoding='utf-8')
    flags = ['-std=c11', '-O2', '-fno-strict-aliasing', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-variable', '-Wno-unused-function', '-I' + str(project.SRC),
             '-I' + str(project.HERE), '-I' + str(roll_test.HERE)]
    if legacy:
        flags += ['-DWRITE_321=1']
    if sanitize:
        flags += ['-g', '-O1', '-fno-omit-frame-pointer', '-fsanitize=address,undefined',
                  '-fno-sanitize-recover=all', '-no-pie']
    subprocess.run([os.environ.get('HOST_CC', 'cc'), *flags, path, project.SRC / 'r31_develop.c',
                    '-o', out], check=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--legacy-work', type=Path, required=True)
    ap.add_argument('--sanitize', action='store_true')
    args = ap.parse_args()
    if not __debug__:
        ap.error('Python assertions must be enabled')
    old = args.legacy_work.resolve() / 'tests/host64/roll_test.py'
    assert old.resolve() != Path(roll_test.__file__).resolve()
    spec = importlib.util.spec_from_file_location('prior_roll_test', old)
    prior = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prior)
    assert 'gfx_r322_style' not in (prior.SRC/'r64_roll.c').read_text()
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        for project, legacy in ((prior, True), (roll_test, False)):
            exe = compile_fixture(project, folder, legacy, args.sanitize)
            subprocess.run([exe], cwd=folder, check=True)


if __name__ == '__main__':
    main()
