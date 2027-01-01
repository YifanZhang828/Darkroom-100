# SPDX-License-Identifier: GPL-2.0-only
"""Run the author's optional simulation tests with a known 2.13 fixture.
Some of the test clients predate the open DAT importer and require a private
memory dump. We use only the exact, separately pinned output of that importer
and keep the test bodies/addresses, assertions, and build process intact.
"""
import hashlib,sys,os
from pathlib import Path
root=Path(__file__).resolve().parents[1];main=root/'main';ts=main/'tests'
sys.path[:0]=[str(ts),str(main)]
from packer.dat_unpack import verify_identity_checks,read_and_verify_dat
old='b685e74c7771103ca8365206935a4975b501ef1a506de01e575ecdcc82872d48'
new='126cddb9e752e3c59fe5cf28435f3b89c4b0913d3006f90e4ba9b778f119fd5b'
if __name__=='__main__':
    st=Path(os.environ['GFX_STOCK_RAM'])
    image=st.read_bytes()
    if hashlib.sha256(image).hexdigest()!=new or len(image)!=0x466c000:
        raise ValueError('Unexpected DAT unpack')
    read_and_verify_dat(Path(os.environ['GFX_DAT']))
    verify_identity_checks(image)
    filename=sys.argv[1]
    if not filename.replace('_','').isalnum():raise ValueError(filename)
    p=ts/(filename+'.py')
    if str(st) not in sys.argv[2:]:raise ValueError('Explicit RAM fixture required')
    source=p.read_text()
    print('R5 local 2.13 DAT fixture',new,'upstream simulation client',p.name,'private dump references',source.count(old),flush=True)
    sys.argv=[str(p),*sys.argv[2:]]
    os.chdir(main)
    # Select the exact hash of the other fixture in this test-only client.
    # No change to any production code, expected data or emulator outcome.
    exec(compile(source.replace(old,new),str(p),'exec'),{'__name__':'__main__','__file__':str(p)})
