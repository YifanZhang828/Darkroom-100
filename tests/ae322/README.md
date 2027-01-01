# 初代 GFX100S V3.22 照片裁切与测光对照

本套件基于 V3.21 的取景、照片裁切和测试常量，检查 V3.22 的几何表是否保持一致，并给出合成光照对照。**本次 2.13 构建输入与公开 LiveCrop 的四处测光相关签名均不相符。** 未启用移植。相机的实际曝光是否跟随裁切，仍需观察测光与曝光结果。

## 几何回归

解压源码包后，在包含 `main` 和 `tests` 的目录运行。仅依赖 Python 3 标准库，可在没有相机或厂商文件的情况下完成。

```sh
python3 -ISB tests/ae322/verify.py
```

脚本按自身位置寻找 `../../main`，也可传入 `--main MAIN` 指向其他已解压的扩展源码目录。该目录应包含 `payload/src`、`tests`、`docs` 和 `features.py`。脚本从文本抽表，不执行扩展或工程中的原回放。

- 输出 `geometry` 与随附 `summary.json` 逐项比对。`source.geometry` 核对当前扩展的几何常量，`changedSince321` 单列相对 V3.21 有变动的文本。表值相同不代表整个程序行为相同。
- 可选 `--baseline321 MAIN321` 独立核对原版 V3.21 的表和 21 个文本的完整 SHA-256。未指定时 `baseline321` 显示 `skipped`。
- 单独复制本目录时，可用 `--offline` 仅测试随附向量和校验逻辑。此时 `source` 显示 `skipped`。
- 如需导出 JSON Lines，可将以下参数分别传给生成器，每行是一条记录。

```sh
python3 -ISB tests/ae322/vectors.py static
python3 -ISB tests/ae322/vectors.py dynamic
python3 -ISB tests/ae322/vectors.py domain
python3 -ISB tests/ae322/vectors.py probes
```

## 可选的兼容性反例

此项只用于已经具备合法的对应构建输入的环境。未提供 `--stock-ram` 时，`stockCompatibility` 显示 `skipped`。以下命令假设环境变量指向项目原有的未改动 RAM 映像文件，不接受相机设备或写卡包。

```sh
python3 -ISB tests/ae322/verify.py --stock-ram "$GFX_STOCK_RAM" --expect-incompatible
```

`known_sites.py` 只读比对五个公开固定位置，每处四字节。依据来自扩展 `main/tests/test_jpeg_profiles.py` 第 15–21 行和 [LiveCrop 的 src/patch.py 第 20–22、38 行](https://github.com/Zane0227/GFX100S-LiveCrop/blob/0f626e8863fdf2b4565fcbb6fdba3de6b1ab265b/src/patch.py#L20-L38)，以及同文件的[公开旧值判据](https://github.com/Zane0227/GFX100S-LiveCrop/blob/0f626e8863fdf2b4565fcbb6fdba3de6b1ab265b/src/patch.py#L136-L139)。内置摘要取自公开参考值的四字节小端表示，未保存待测文件内容。

1. 先检查已有的 JPEG 正对照。失败即停止，不查候选。此项只能发现部分输入错误，不能鉴定整份文件。
2. 仅比对同一组四个候选的参考摘要，不搜索其他位置，不解码、不写入、不与机身通信。任一缺失或不符就不能沿用该组假设。即使全部相符也只报告 `UNVERIFIED`，没有激活路径。
3. `--expect-incompatible` 要求正对照通过、候选匹配数为 0/4、状态为 `INCOMPATIBLE`。退出码 0 表示已重现该不兼容结果。`safeToActivate` 恒为 `false`。指定输入但不加此开关时，测试输出判定后总以非零退出。该比对既不能排除其他实现，也不能证明取景测光已修复。

## 输入与预期

程序可直接导入 `case(**参数)`、`iter_static()`、`iter_sequences()`、`iter_lens_domain()` 和 `iter_probes()`。例如 `case(mode=1, step=4)["expected"]` 的 frame 和 window 都是 8960，source 与 view 都是 [1344, 1008, 10304, 7728]。

- size 为 L/M/S 的 0、1、2。shape 按 V3.21 的 4:3、3:2、16:9、1:1、65:24、5:4、7:6 依次取 0…6。21:9 用 shape=2 和 wide=True。wide 表示当前预设已选宽幅，可能被其他设置暂停。
- mode=0 关闭，1 为普通，2…5 对应 25/36/50/12 MP 虚拟定焦下限。step=0 为原生端，普通档依次到 14，虚拟定焦按原目标表的一起始索引取值。focal 为 GF 焦距整数，0 为未知或变焦，改用普通倍率序列。切换镜头时传入当前镜头匹配后的有效 step。
- surround 为 0…14。1…11 是参考线，12…14 只有实际满足旧裁切条件才产生 JPEG 实裁。roll=0 关闭，1…9 为格式菜单位置加一，依次为 135 的 24/36 张、645、6×6、6×7、6×8、6×9、6×12、6×17。假设已装入允许该规格的胶片。output=1…3 分别为原厂 M、25MP 和 50MP HQ。stock35=1 或 2 分别模拟两种原厂 35mm 排除条件。raw=True 表示仅 RAW。
- expected.frame 是当前 `gfx_r64_frame()` 的预期宽度。window 为稳定后正常 JPEG 主任务的有效裁切宽，0 表示没有此类裁切。它包含旧 SURROUND 的有效实裁。source 为缩放前的 4:3 源矩形，view 为按构图比例收窄后的理想范围。二者使用 11648×8736 有效画面左上角为原点的左闭右开 [左,上,右,下]，绝对坐标与相机内部字段无关。source 为空时没有给出 JPEG 主任务几何。原厂 35mm 和非照片上下文的几何留空。
- view 以 `r31_prime.inc` 的 L 画幅门限作为普通构图基准，带小数的边界保留连续值。M/S 输出的实际取整与像素边界没有在机身确认。cut=0…4 使用 `r64_wide.c` 的 L/M/S 和两种全景胶片行段另算，不强行居中。21:9 成片中心在输出尺度上分别偏 −12、+20、−12 行。135 的 9552 是 4:3 源宽，随后的 3:2 仍走本工程画幅表。
- policy=crop_candidate 表示适合作几何对照的实裁。只选宽幅、只存 RAW、整卷胶片和其他场景分别标成 wide_only、raw_review、roll_locked、stock。它们不授权改动测光。实际裁切只涉及 JPEG，不能据此推断 RAW 的物理读出范围。机内回放转 RAW、特殊处理分支及源尺寸错误仍应另按原工程回归。

## 覆盖与区分能力

- 静态 11,619 条。普通档和关闭档覆盖 L/M/S、八种构图及全部 SURROUND 组合。虚拟定焦覆盖原回放的 13 种焦距输入、34 个目标及四档门槛，列出合法步骤和全部原生端。另含九种卷规格和三种全场输出。等价的非几何设置未做笛卡尔积。9,645 条实裁候选共 78 种源宽，39 种不能用 32 像素格精确表示。
- 动态 11 组 73 个状态。每组的 steps 为事件后的独立状态。pending_job 保留任务 A 的旧宽和 B 的新宽，lock_policy 里的 guard 是建议的保护判据，不代表原机实测。菜单、休眠、锁定期间构图可以存在，不能因此擅自解锁或触发曝光。
- domain 覆盖解析器允许的 10…1000 整数焦距，取 S、4:3、12 MP 下限，以每种可能的虚拟定焦宽度保留一例。共 471 种，从 4000 至 11520 每 16 像素一个。此为解析器边界检查，其中包括不存在的合成镜头。
- probes 对 689 种不同 view 各生成一次光照对照。基准画面为一致的线性亮度，outer 指仅框外提高到四倍，inner 指仅框内提高到四倍。match、whole、widthOnly 分别在 view、全画面、source 做理想面积平均，结果为恢复同一目标亮度所需的曝光变化 EV。理想匹配应为 0 和 −2 EV。实际 MULTI、中央重点、点测、人脸测光均有独立策略，不能用这些数值直接判定实机合格。

源码、刷新行为和验证限制见[扩展记录](evidence.md)。四种测光、焦框联动、联机属性和全局补偿反例见[其他公开路径](AE-alternatives.md)。
