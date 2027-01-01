# SPDX-License-Identifier: GPL-2.0-only
"""Compare actual packed photo and movie picker rows to a v3.23 reference."""
import json, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.check_movie_films import FILMS, rows, menus
from tests.replay_menu_cancel import shipped_tables

def extract(card, ram):
    image = dict(shipped_tables(card))[menus.MENU_ARENA_BASE]
    patches = json.loads((card/'manifest.json').read_text())['words']
    result = {}
    for name, address in FILMS.items():
        header = bytearray(ram[address:address+32])
        for patch in patches:
            delta = int(patch['address'],16) - address
            if 0 <= delta <= 28:
                struct.pack_into('<I',header,delta,int(patch['new'],16))
        if header == ram[address:address+32]:
            assert name.startswith('mov_')
            continue
        data = rows(image,header,menus.MENU_ARENA_BASE)
        options = []
        for v,child,words in data:
            props=list(words)
            for i in (2,3,7,10,11):
                pos=props[i]-menus.MENU_ARENA_BASE
                if 0<=pos<len(image):
                    props[i]=image[pos:image.index(0,pos)]
            options.append((v,child,props))
        result[name]=options
    return result

if __name__=='__main__':
    assert __debug__
    new,old,stock=map(Path,sys.argv[1:])
    ram=stock.read_bytes()
    before,now=extract(old,ram),extract(new,ram)
    assert before.keys()==now.keys()
    order=list(map(int,(Path(__file__).resolve().parents[1]/'payload/src/r33_order.inc').read_text().split(',')))
    assert sorted(order)==list(range(1,62))
    for k,options in now.items():
        if k.startswith('mov_'):
            assert before[k]==options
            continue
        prefix=before[k][:-61]
        original=before[k][-61:]
        assert [v for v,_,_ in original]==list(range(38,99))
        expected=prefix+[original[i-1] for i in order]
        assert len(expected)==len(options)
        for j,(a,b) in enumerate(zip(expected,options)):
            assert a==b,(k,j,a,b)
        print('PASS', k,len(prefix),'unchanged rows, all 61 IDs with original icons, names and tips')
    print('PASS first four',order[:4])
