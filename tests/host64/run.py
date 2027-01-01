#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""V3.23 photo regression suite. Native test doubles, synthetic pixels, no camera.
Only --baseline accepts an archive, and only the pinned source release is read.
All results go in a new directory. Assertions are part of the test.
"""
from pathlib import Path
import argparse
import hashlib
import os
import platform
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MAIN = ROOT/'main'
P3 = '06500adcfa90c108c06905129991ac1937cd75645bc9193031612efb0b2e411a'
ORIGINAL = 'GFX100S-R6.4-Source/main/payload/src/'
CASES = [
    'tests.test_feature_coverage.FeatureCoverage.test_settings_and_parents',
    'tests.test_wiring.Wiring.test_profiles',
    'tests.test_wiring.Wiring.test_shipped_features_need_no_test_flag',
    'tests.test_feature_coverage.FeatureCoverage.test_photo_settings',
    'tests.test_hdr_jpeg',
]
MARKS = '''
from tests import replay_marks as m
from pathlib import Path
import ctypes,sys
path=Path(sys.argv[1])
lib=ctypes.CDLL(str(path))
lib.gfx_halation_bytes.restype=ctypes.c_size_t
h=m.host(path.parent)
m.dates(h,lib)
m.printed(None,h,None)
m.lenses(None,h)
m.glow(None,h,lib)
m.fields(None,h)
'''


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path,required=True,help='new results folder')
    ap.add_argument('--full',action='store_true',help='include large synthetic image, RAW and low-light tests')
    ap.add_argument('--web',action='store_true',help='also build and check the offline demo, film atlas, calibration proof and HDR inspector')
    ap.add_argument('--sanitize',action='store_true',help='ASan + UBSan for selected native C tests')
    ap.add_argument('--baseline',type=Path,help='optional, original GFX100S-R6.4-Source.zip from pre-release 3')
    ap.add_argument('--decoder',type=Path,help='optional, trusted local decode64 built with libultrahdr')
    a=ap.parse_args()
    if not __debug__ or sys.version_info<(3,11):
        ap.error('Use Python >= 3.11 with assertions enabled')
    if a.baseline and digest(a.baseline)!=P3:
        ap.error('Unexpected source archive, expected unmodified pre-release 3')
    if a.decoder and not a.decoder.is_file():
        ap.error('Missing decoder')
    dest=a.output.resolve()
    dest.mkdir(parents=True,exist_ok=False)
    env=dict(os.environ)
    env.pop('PYTHONOPTIMIZE',None)
    cc=env.get('HOST_CC','cc')
    env.update(HOST_CC=cc,CC=cc,OPENBLAS_NUM_THREADS='1',PYTHONDONTWRITEBYTECODE='1')
    opts=['--sanitize'] if a.sanitize else []
    base=[sys.executable,'-Bu']
    started=time.monotonic()
    count=0

    def run(title,args,cwd=ROOT):
        nonlocal count
        print('\n###',title,flush=True)
        t=time.monotonic()
        with (dest/(title+'.txt')).open('xb') as log:
            ret=subprocess.run(args,env=env,cwd=cwd,stdout=log,stderr=subprocess.STDOUT)
        message=(dest/(title+'.txt')).read_text('utf-8',errors='replace')
        if ret.returncode:
            print(message,file=sys.stderr)
            raise SystemExit(f'FAIL {title} ({ret.returncode})')
        print(message.strip().splitlines()[-1][:200] if message.strip() else 'OK',flush=True)
        count+=1
        summary.write(f'PASS  {title}  {time.monotonic()-t:.1f}s\n')
        summary.flush()

    def py(name,script,*args):
        run(name,[*base,HERE/(script+'.py'),*args])

    with (dest/'report.txt').open('x',encoding='utf-8') as summary, tempfile.TemporaryDirectory() as d:
        summary.write('GFX100S V3.23 · native photo tests · no camera or firmware execution\n')
        summary.write(f'Python {platform.python_version()} · {platform.machine()} · '
                      f'full={a.full} web={a.web} sanitize={a.sanitize} '
                      f'baseline={bool(a.baseline)} decoder={bool(a.decoder)}\n')
        summary.write(subprocess.check_output([cc,'--version'],env=env,text=True).splitlines()[0]+'\n')
        tmp=Path(d)
        ref=HERE/'reference'
        lib=tmp/'libroll.so'
        run('reference',[cc,'-O2','-std=c11','-fno-strict-aliasing','-ffp-contract=off','-fPIC','-shared',
                         '-I'+str(ref),*(ref/(n+'.c') for n in ('halation','caption','roll','controls','grain','dateback')),
                         '-lm','-o',lib])
        if a.baseline:
            with zipfile.ZipFile(a.baseline) as z:
                for name in ('r64_roll.c','r64_name.c','r64_film_names.inc','r64_ev.inc'):
                    (tmp/name).write_bytes(z.read(ORIGINAL+name))
            py('baseline-roll','roll_test',*opts,'--baseline',tmp/'r64_roll.c')
            py('baseline-comments','jpeg_test','--original-name',tmp/'r64_name.c')
        stream=tmp/'records.bin'
        py('roll','roll_test',*opts,'--records',stream)
        py('records','records',stream,'--library',lib,'--csv',dest/'simulated-rolls.csv')
        summary.write('SHA256 records.bin  '+digest(stream)+'\n')
        py('zones','zone_test')
        py('date-styles','date_styles',*opts)
        py('emulsion','grain31',*opts,'--csv',dest/'emulsion.csv')
        py('half','half_test',*opts,*(['--full'] if a.full else []))
        py('controls','desk',*opts)
        py('looks','look_proof')
        py('calibration','calibrate31','--csv',dest/'calibration.csv')
        py('print-chain','print_chain','--csv',dest/'print-chain.csv')
        py('grain-comparison','grain_pairs','--emulsion',dest/'emulsion.csv','--csv',dest/'grain-pairs.csv')
        py('shoulders','shoulder31','--csv',dest/'shoulders.csv')
        py('menus','menu_tables')
        py('badges','badges','--output',dest/'Q',*opts)
        py('card','card_cases',*opts)
        run('unit',[*base,'-m','unittest','-v',*CASES],cwd=MAIN)
        if a.full:
            py('sampling','sampling31',*opts,'--csv',dest/'sampling.csv')
            scenes=tmp/'images'
            py('jpeg-images','jpeg_fixtures',scenes)
            py('jpeg','jpeg_test','--fixtures',scenes)
            if a.sanitize:
                py('jpeg-asan','jpeg_test','--fixtures',scenes,*opts)
        else:
            py('jpeg','jpeg_test')
        py('hdr','hdr_cases','--output',dest/'HDR',*(['--web'] if a.web else []),
           *(['--decoder',a.decoder.resolve()] if a.decoder else []))
        if a.web:
            demo=dest/'GFX100S-V3.23-Demo.html'
            py('demo-build','make_desk',demo)
            py('demo','check_desk',demo)
            atlas=dest/'GFX100S-V3.23-Atlas.html'
            py('atlas-build','make_atlas',atlas)
            py('atlas','check_atlas',atlas)
            py('proof-build','proof31',dest,dest)
            py('proof','check_proof',dest)
        if a.full:
            run('lowlight',[*base,ROOT/'tests/lowlight63.py',*opts])
            run('scale',[*base,ROOT/'tests/scale62.py'])
            run('tone',[*base,ROOT/'tests/tone62.py'])
            run('marks',[*base,'-c',MARKS,lib],cwd=MAIN)
        line=f'DONE {count} steps, {time.monotonic()-started:.1f}s. Check unit.txt for unavailable real-image cases.'
        print(line,flush=True)
        summary.write(line+'\n')


if __name__=='__main__':
    main()
