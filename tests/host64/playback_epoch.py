# SPDX-License-Identifier: GPL-2.0-only
"""Inject a deterministic writer overlap just before the final cache read."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import tempfile
import jpeg_test as jt

def main():
    assert __debug__
    source = jt.units()
    hook = '__atomic_thread_fence(__ATOMIC_ACQUIRE);'
    assert source.count(hook) == 1
    source = 'unsigned test_epoch_delta;\n'+source.replace(hook, 's_busy += test_epoch_delta; '+hook)
    with tempfile.TemporaryDirectory() as d:
        unit = Path(d)/'unit.c'
        so = unit.with_suffix('.so')
        unit.write_text(source)
        subprocess.run([os.environ.get('HOST_CC','cc'), '-std=gnu11','-O2','-shared','-fPIC',
                        '-I'+str(jt.SRC),str(unit),'-o',str(so)],check=True)
        lib = ctypes.CDLL(str(so))
        test_epoch_delta = ctypes.c_uint.in_dll(lib,'test_epoch_delta')
        when = b'2026:12:26 15:04:05'
        tests=0
        for f in json.loads((jt.HERE/'profiles.json').read_text())['profiles']:
            for version in ('3.23','3.30'):
                title = f"GFX100S V{version} / Film {f['id']:02} / {f['name']}"
                data = jt.name.tiff(comment=b'ASCII\0\0\0'+title.encode('ascii')+b'\0')
                lib.clear_history()
                lib.gfx_r64_seen(data,len(data))
                for start in (0,0xfffffffe):
                    for step in (1,2,4):
                        lib.force_epoch(ctypes.c_uint(start))
                        test_epoch_delta.value=step
                        assert lib.shown(when)==0
                        test_epoch_delta.value=0
                        if step==1:
                            assert lib.shown(when)==0
                            lib.force_epoch(ctypes.c_uint(start+2))
                        assert lib.shown(when)==f['id'],(start,step,version,f['id'],lib.shown(when),test_epoch_delta.value)
                        tests+=1
        assert tests==732
        print('PASS 732 injected writer overlaps and subsequent stable reads, 61 IDs, V3.23/V3.30, rollover')
if __name__=='__main__':main()
