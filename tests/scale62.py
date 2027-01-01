# SPDX-License-Identifier: GPL-2.0-only
"""Run the exact scale classifier against clipped, dark, ambiguous, shifted and interrupted inputs."""
from pathlib import Path
import ctypes as C,random,tempfile,subprocess,os,sys
root=Path(__file__).resolve().parents[1]
s=(root/'main/payload/src/pro_uhdr_live.inc').read_text()
core=s[s.index('static u32 live_scale14('):s.index('static u32 live_grid(')]
pre=r'''
#include <stdint.h>
#include <stdlib.h>
#include <assert.h>
typedef uint32_t u32; typedef uint16_t u16; typedef uint8_t u8;
enum { UHDR_BLACK=17, LIVE_PITCH=23616 };
typedef struct { u32 count,stop; } LiveHold;
typedef struct { u32 black,white8; } LiveLevel;
static u32 depth;
static u8 *array;
static u32 live_take(LiveHold *h) {
 assert(!depth);
 if(++h->count==h->stop) return 19;
 ++depth;return 0;
}
static void live_put(const u8* p,u32 n) {assert(!p&&!n&&depth==1);--depth;}
'''
post=r'''
int classify(const u16* input,u32 stop,u32 black,u32 white) {
 if (!array) array=(u8*)calloc(8749,LIVE_PITCH);
 assert(array);
 for (u32 y=0;y<24;++y) {
  u16 *l=(u16 *)(void*)(array+(y*364+182)*LIVE_PITCH);
  for(u32 x=0;x<32;x++)l[182+x*364]=input[y*32+x];
 }
 LiveHold hold={0,stop};LiveLevel v={black,white};
 int result=live_scale14(array,&hold,&v);
 assert(!depth && hold.count>0 && hold.count<=24);
 if(result){assert(v.black==black&&v.white8==white);return result;}
 if(v.white8==white){assert(v.black==black);return 16;}
 assert(v.white8==white/4&&v.black==(black+2u)/4);
 return 14;
}
'''
with tempfile.TemporaryDirectory()as tmp:
 p=Path(tmp)/'scale.c';p.write_text(pre+core+post)
 dest=p.with_suffix('.so')
 subprocess.run([os.environ.get('CC','clang'),'-Wall','-Werror','-fPIC','-O2','-shared',str(p),'-o',str(dest)],check=True)
 fn=C.CDLL(str(dest)).classify
 sampler=C.c_uint16*768
 fn.argtypes=[C.POINTER(C.c_uint16),C.c_uint32,C.c_uint32,C.c_uint32]
 fn.restype=C.c_int
 n=0
 def test(arr,want,stop=0):
  global n
  n+=1
  got=fn(sampler(*arr),stop,31200+(n*71)%4001,98304>>(n%4))
  assert got==want,(n,want,got)
 white=16383
 for v in [0,1,799,800,801,1024,1025,1408,1409,2559,2560,2561,3700,4096,4915,8192,12001,16382,16383,16384,63000,65535]:
  test([v]*768,17 if not v else (14 if (800<=v<=2560 or v==16383) and v%4 else 16))
 for i in range(1,25):test([white]*768,19,i)
 for j in range(768):
  z=[white]*768;z[j]=16384
  test(z,16)
  z=[5001]*768;z[j]=white
  test(z,16)
 for m in range(33):
  z=[5001]*768;z[:m]=[white]*m;test(z,16)
  z=[5001]*768
  for j in range(m):z[j//4*32+j%4]=white
  test(z,14 if m>=16 else 16)
  z=[5001]*768
  for j in range(m):z[j//4*32+j%4]=2101
  test(z,14 if m>=32 else 16)
  z=[5001]*768
  for j in range(m):z[j//4*32+j%4]=1077
  test(z,14 if m>=8 else 16)
 rnd=random.Random(6434)
 for _ in range(256):
  test([rnd.randrange(3900,16383)for i in range(768)],16)
  test([rnd.randrange(800,16384)for i in range(768)],14)
  test([rnd.randrange(0,4096)*4 for i in range(768)],16)
  test([rnd.randrange(4096,65536)for i in range(768)],16)
  test([rnd.randrange(4096,16382)if i%19 else 16383 for i in range(768)],14)
 print('PASS',n,'scale distributions, 24 interrupted rows, 768 outliers, 768 isolated hot sites, clipped and low clusters')
