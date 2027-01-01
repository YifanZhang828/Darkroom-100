# SPDX-License-Identifier: GPL-2.0-only
from pathlib import Path
import json,subprocess,hashlib
root=Path(__file__).resolve().parents[1];models=root/'build'/'MODELS'
models.mkdir(exist_ok=True)
for item in json.loads(Path(__file__).with_suffix('.json').read_text()):
    dest=models/item['name']
    if not dest.exists():
        subprocess.run(['curl','--fail','--silent','--show-error','--location','--retry','3','--max-time','60',item['url'],'-o',str(dest)+'.tmp'],check=True)
        data=Path(str(dest)+'.tmp').read_bytes()
        assert len(data)==item['size'] and hashlib.sha256(data).hexdigest()==item['sha256']
        Path(str(dest)+'.tmp').rename(dest)
    data=dest.read_bytes()
    assert len(data)==item['size'] and hashlib.sha256(data).hexdigest()==item['sha256']
    print(dest.name,len(data),hashlib.sha256(data).hexdigest(),flush=True)
