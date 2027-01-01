# SPDX-License-Identifier: GPL-2.0-only
"""R6.1 text card tables for the Simplified Chinese firmware bank. English fallback."""
from pathlib import Path
import sys,json
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'lab'/'looks'))
from styles import LOOKS
from catalog import LABELS
zh=[r[2] for r in LABELS]
tip=[r[6] for r in LABELS]
en=[r[7] for r in LABELS]
# A detail that fits the regular list, plus a separate tip for the Q page.
assert len(zh)==len(en)==len(tip)==len(LOOKS)==61
out=[]
for i,q in enumerate(LOOKS):
    a,b=q.chinese
    # Keep the English name in its ordinary ASCII pool for all languages.
    assert zh[i].isascii() and zh[i]==LABELS[i][3]
    # English names stay in the ordinary pool. Only the help lines need space.
    for text in [a+'，'+b,tip[i]]:
        assert len(text)<12 and all(ord(c)<65536 for c in text)
        out.append('{'+','.join(map(str,map(ord,text)))+'},')
(root/'main/payload/src/r5_zh.inc').write_text('/* SPDX-License-Identifier: GPL-2.0-only */\n'+'\n'.join(out)+'\n')
(root/'main/payload/src/r5_card_colors.inc').write_text('/* SPDX-License-Identifier: GPL-2.0-only */\n'+'\n'.join('    {0x%sFF,0x%sFF,0x%sFF},'%(s.accent,s.paper,s.ink) for s in LOOKS)+'\n')
# Keep selector names in the generated r5_rows.inc only. The help module
# reads them directly and only this list depends on the localized tips.
tips_file = root/'main/packer/r5_tips.py'
lines = tips_file.read_text(encoding='utf-8').splitlines(keepends=True)
cuts = [i for i,line in enumerate(lines) if line.startswith('TIPS = ')]
assert len(cuts)==1
lines[cuts[0]]='TIPS = '+repr(en)+'\n'
tips_file.write_text(''.join(lines),encoding='utf-8')
# Compact read-only translation text, shared by the measurement and draw paths.
sys.path.insert(0,str(root/'main'))
from packer.zh_menu import strings
words=strings()[1]
(root/'main/payload/src/r61_text.inc').write_text(
    '/* SPDX-License-Identifier: GPL-2.0-only */\n'+
    ''.join(','.join(map(str,words[i:i+16]))+',\n' for i in range(0,len(words),16)))
