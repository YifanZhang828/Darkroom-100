#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect only the corresponding source of the browser photo demo."""
import argparse
import json
from pathlib import Path
import shutil
from desk import assemble,HERE,SRC
from make_desk import tables

def export(out):
    out.mkdir(parents=True,exist_ok=False)
    def collect(base,names):
        for name in names.split():
            if (out/name).exists(): raise FileExistsError(name)
            shutil.copyfile(base/name,out/name)
    collect(HERE,'build_demo.py desk.html.in desk_api.h desk_controls.h desk_base.h desk_cases.h roll_mock.h finish.c check_desk.py')
    collect(SRC,'''r64.h r64_stock.inc r64_ev.inc r64_film_names.inc r64_zones.inc r64_clock.inc r64_letters.inc
                   r31_develop.c r31_prime.inc r5_films.c r5_films.h r5_tags.inc r5_angles.inc r5_round.inc r5_data.inc r5_hn.inc r5_portrait.inc r31_extra_develop.inc r31_extra_short.inc r31_cine_grain.inc r31_texture.inc r64_light.inc r31_grain.inc''')
    collect(HERE/'reference','''gfx_grain.h gfx_roll.h gfx_controls.h gfx_halation.h internal.h gm64.h
                                 grain.c halation.c controls.c roll.c contrast.inc grain.inc stock.inc''')
    collect(SRC.parents[1],'LICENSE NOTICE.md')
    (out/'desk.c').write_text('/* SPDX-License-Identifier: GPL-2.0-only */\n'+assemble()+'\n','utf-8')
    (out/'tables.json').write_text(json.dumps(tables(),ensure_ascii=False,indent=2)+'\n','utf-8')
    (out/'README.md').write_text("""# GFX100S V3.23 离线试用页源码

这个目录可以独立生成 HTML。无需机身、相机固件、预备包、模型文件或网络。已生成的 HTML 可直接离线打开。代码沿用 GPL-2.0-only。上游项目的完整署名保留在 NOTICE.md，其中一部分文件只属于原项目。

## 本地构建与测试

在 Linux 上使用 Python 3.11 或更新版本、系统 C 编译器、支持 wasm32 的 Clang 与 wasm-ld，已在 Clang 19.1.7 上复测。从本目录运行以下命令，输出文件名必须尚未被使用。

~~~sh
python3 -B build_demo.py --check V3.23.html
~~~

可选的浏览器测试需要 Playwright 和系统 Chromium，所有场景均断网运行。

~~~sh
python3 -B check_desk.py V3.23.html
~~~

## 内容

desk.c 来自项目中的可移植拍摄逻辑，菜单、时钟、设置、屏幕和写入由电脑端模拟。整卷表与时区表在 r64_*.inc，图像算法在 finish.c、r5_films.c、grain.c 和 halation.c。tables.json 保存实际使用的色调曲线、胶片说明和城市菜单。页面交互和合成场景见 desk.html.in。export_demo.py 可在合并后的 V3.23 源码重导出本目录。

此页只处理内置合成场景。显色、颗粒和光晕用于验证逻辑，不能据此判断真机颜色、亮度、耗电或速度。只在当前网页内保存模拟张数，刷新页面会复位。
""",'utf-8')
    print('Exported',sum(p.is_file() for p in out.iterdir()),'desktop sources.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    export(p.parse_args().out)
