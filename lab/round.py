# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import ctypes,numpy as np,json,sys
root=Path(__file__).resolve().parents[1];build=root/'build'
expect=np.frombuffer((build/'expected_luts.bin').read_bytes(),dtype='<u2').reshape(61,-1)
a=ctypes.CDLL(str(build/sys.argv[1]))
m=np.full((61,16384+16),0xcafe,dtype=np.uint16)
for i in range(61):assert a.r5_build(i,ctypes.c_void_p(m[i].ctypes.data+16))==1
assert not a.r5_build(61,ctypes.c_void_p(m[0].ctypes.data))
assert not a.r5_build(0,None)
assert (m[:,:8]==0xcafe).all() and (m[:,-8:]==0xcafe).all()
actual=m[:,8:-8]
diff=expect.astype(int)-actual
print('host checks ok. delta range',diff.min(),diff.max(),'nonzero',np.count_nonzero(diff), 'of',diff.size)
assert (np.abs(diff)<=1).all()
assert not np.any(diff[:,3::4])
if '--update' in sys.argv:
    start=[0];codes=[]
    for row in diff:
        codes.extend(int(idx)|(16384 if row[idx]>0 else 0)for idx in np.flatnonzero(row));start.append(len(codes))
    assert len(codes)<1200
    (root/'main/payload/src/r5_round.inc').write_text('/* SPDX-License-Identifier: GPL-2.0-only\n * Generated with lab/round.py, differences of 1 in 4095 at rounding ties only. */\nstatic const uint16_t r5_start[62]={'+','.join(map(str,start))+'};\nstatic const uint16_t r5_delta[]={'+','.join(map(str,codes))+'};\n')
else:assert not diff.any()
