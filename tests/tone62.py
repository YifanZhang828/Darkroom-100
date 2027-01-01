# SPDX-License-Identifier: GPL-2.0-only
"""Exhaustive test of the exact C gain transfer, including its old DR100 result.
No camera files or images. Run with a recent Clang, NumPy and Python.
"""
from pathlib import Path
import numpy as np
import subprocess,tempfile,os,sys,ctypes as C,json
root=Path(__file__).resolve().parents[1]
def main():
 s=(root/'main/payload/src/pro_uhdr_live.inc').read_text()
 a=s[s.index('static u32 live_code('):s.index('/* Stock distortion factor')]
 before='''#include <stdint.h>
typedef uint32_t u32;
'''
 after='''
void codes(u32 *v, u32 white, u32 slope) {
  for(u32 n=0;n<=8*65535;n++) v[n]=live_code(n,white,slope);
}
int main(void) {
 static u32 x[8*65535+1];
 for(u32 d=0;d<2;d++) for(u32 s=0;s<4;s++) codes(x,98304u>>(d*2+s),s==1 ? 7605u : s==2 ? 5845u : s==3 ? 4747u : 10880u);
 return (int)(x[8*65535]==0);
}
'''
 with tempfile.TemporaryDirectory() as td:
  c=Path(td)/'gain.c';exe=Path(td)/'check';so=Path(td)/'gain.so'
  c.write_text(before+a+after)
  subprocess.run(['clang','-O1','-g','-std=c11','-fsanitize=undefined','-fno-sanitize-recover=all',c,'-o',exe],check=True)
  subprocess.run([exe],check=True)
  subprocess.run(['clang','-O2','-std=c11','-fPIC','-shared',c,'-o',so],check=True)
  fn=C.CDLL(str(so)).codes
  fn.argtypes=[C.c_void_p,C.c_uint,C.c_uint];fn.restype=None
  results=[]
  n=np.arange(8*65535+1,dtype=np.int64)
  for shift in (0,2):
   for stops in range(4):
    slope=round(85*128*np.log2(5)/(np.log2(5)+stops))
    assert slope in (10880,7605,5845,4747)
    white=98304>>(shift+stops)
    y=np.zeros(n.shape,dtype=np.uint32)
    fn(y.ctypes.data,white,slope)
    assert np.all(np.diff(y.astype(np.int64))>=0)
    assert not np.any(y[:white+1]) and y.max()<=255
    actual=(65535-4096)*8>>shift
    assert y[actual]==197
    truth=(np.log2(np.maximum(n,white)/white)*85*np.log2(5)/(np.log2(5)+stops)).clip(0,255)
    error=np.abs(y-truth)
    # Compare encodable 8-bit codes. The DR100 quadratic already in
    # R6.1 rounds up or down by as much as one code versus exact log2.
    quantized=np.max(np.abs(y-np.rint(truth)))
    assert quantized<=1 and error.max()<1.5,(quantized,error.max())
    if stops==0:
     q=n*4096//white
     e=np.floor(np.log2(np.maximum(q,1))).astype(int)
     f=((q<<np.maximum(15-e,0))-32768)
     base=((e-12)<<15)+f+(((f*(32768-f)>>15)*11240)>>15)
     old=np.where(q>4096,(base*85+16384)>>15,0).clip(0,255)
     assert np.all(y[n<=actual]==old[n<=actual])
    results.append(dict(scale=16-shift,dr=100<<stops,counts=len(n),monotonic=True,zeroThrough=white//8,peak=int(y[actual]),max_error=round(float(error.max()),5),max_integer_error=int(quantized),boundary230=int(y[(23000*8)>>shift])))
  print(json.dumps(results,indent=2))
  print('PASS',len(results)*len(n),'sums, unchanged DR100, monotone to and above the sensor peak.')
if __name__=='__main__':main()
