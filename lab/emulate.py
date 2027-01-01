# SPDX-License-Identifier: GPL-2.0-only
"""Expand the patches of a *verified* HYB2 pair for a local simulator.
Mirrors YutingXu, tests/trace_room_boot.py. No writes to any camera or SD card."""
from pathlib import Path
import sys,struct,hashlib,json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'main'))
import verify
def image(stock, card):
    errors,notes=verify.verify_card_dir(card)
    if errors:raise ValueError(errors)
    payload=(card/'ffboot.bin').read_bytes()[verify.HYB2_OFFSET:]
    h=struct.unpack_from("<24I",payload)
    images=verify.hyb2_images(payload)
    raw=bytearray(stock)
    for i in range(h[18]):
        a,n=struct.unpack_from("<2I",payload,h[19]+8*i)
        assert a+n <= len(raw)
        raw[a:a+n]=bytes(n)
    for i in range(h[4]):
        a,old,new=struct.unpack_from("<3I",payload,h[16]+12*i)
        assert struct.unpack_from("<I",stock,a)[0]==old,(hex(a),hex(old))
        struct.pack_into("<I",raw,a,new)
    for i in range(h[5]):
        a,n,o=struct.unpack_from("<3I",payload,h[17]+12*i)
        if a<verify.SLOT_B_BASE:
            assert a+n <=len(raw) and o+n <=len(payload)
            raw[a:a+n]=payload[o:o+n]
    for base,data in zip((verify.SLOT_A_BASE,verify.SLOT_B_BASE,*verify.ROOM_BASES),images):
        raw[base:base+len(data)]=data
    assert len(raw)==len(stock)
    return raw
if __name__=='__main__':
    p=Path(sys.argv[3]);ram=image(Path(sys.argv[1]).read_bytes(),Path(sys.argv[2]))
    print(len(ram),hashlib.sha256(ram).hexdigest())
    p.write_bytes(ram)
