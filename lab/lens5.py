# SPDX-License-Identifier: GPL-2.0-only
"""Create neutral custom records, no guessed optical corrections."""
from pathlib import Path
import sys
names=("Leica Summilux-M 35mm f/1.4 ASPH.","Leica Summilux-M 50mm f/1.4 ASPH.","Zeiss Otus 85mm f/1.4 ZF.2","Leica APO-Summicron-M 90mm f/2 ASPH.")
def build(p):
    p.mkdir(exist_ok=True,parents=True)
    for i,name in enumerate(names,1):
        fields=['# '+name,'# R5 neutral, manual selection only.','DISTORTION=0','LIGHT=0']
        for corner in range(1,5):fields.extend([f'RED{corner}=0',f'BLUE{corner}=0'])
        (p/f'LENS{i}.TXT').write_bytes(('\r\n'.join(fields)+'\r\n').encode('ascii'))
if __name__=='__main__':build(Path(sys.argv[1]))
