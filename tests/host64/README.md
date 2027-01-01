# GFX100S V3.30 电脑复测

所有命令从本源码包根目录执行。run.py 使用可移植 C 和合成图片，不需要机身固件。下文单独列出的 ARM 回放还需要构建目录、许可范围内的本地测试输入和 Unicorn。两组测试均在电脑上离线运行。请保留 Python 断言，避免使用 -O 或 -OO。

## V3.30 菜单回归

- [本版实现与验证](../../main/docs/V323.md)列出了确切的适用范围、交叉版本命令和实拍限制。
- `replay_v323_meter.py` 对比全套手动与自动点测的工作设置，检查拨轮、原厂菜单、Q、切换自定义档、锁定和拒绝更新。实机曝光仍须另外确认。
- `check_tele323.py` 独立验证裁切窗口和点测条件，`check_spot323.py` 用生成的合成 JPG 检查五张离线对照页。
- `replay_v322_q.py` 检查 Q 手势的按下、松开、超时、切页、遮挡及 F2 两条关闭显示路径。
- `film_defaults322.py` 支持分别导出普通实物胶片与整卷组合的两个 CSV。整卷表列出四种冲洗设定的参考 EI 和 Ultra HDR 增益上限。EI 不会修改相机 ISO，HDR 上限也不是曝光补偿。
- `replay_v322_film.py`、`replay_v322_bank.py` 检查普通实物胶片、曝光与 ISO 保留、在途照片归属、过期确认和 C1–C6 切换。
- `replay_card_missing.py` 在打开胶片列表前载入拨盘保存的画质、RAW 和拍后显示。可用 `--part files` 单测文件缺失及恢复，或用 `--part owner` 交叉检查七个画质档、四种拍后显示和两种返回时序。对照整份保存区与取景输入，不忽略画质或拍后显示的差异。
- `replay_v322_dates.py`、`date_styles.py`、`legacy_rolls.py`、`replay_v322_migration.py` 区分当前版本、旧卷续拍、异常记录、夏令时边界及实际印字像素。
- `check_dst322.py` 用本地 IANA 时区库、Node.js 和指南的 WebAssembly 程序对照换钟规则。时区法规或数据版本变更时要重新比对。
- `check_date_card322.py` 使用 Playwright 和本机 Chromium 核对 EXIF 字节顺序、八种方向、换钟时间和异常文件。测试使用合成图片。
- `check_exif_time322.py` 离线复测 RAF 预览、JPG 与 ZIP 的拍摄时间预检，包括存储、Deflate、ZIP64、文件名隐藏、导出和错误恢复。只使用合成头部，不检查实际相机内部时钟。
- `check_wb322.py` 在受控线性模型中核对日光和灯光补偿。误差上界不覆盖取景器、真实镜头、传感器、白平衡偏移或 JPEG 编码后的色差。

先阅读根目录 [SOURCE.md](../../SOURCE.md) 的构建和回放说明。以下用例直接检查打包后的菜单，输入为保存了中间产物的 photos 构建目录。

- `main/tests/check_menu321.py` 校验四个原厂页面与选项列表。用 320 份单独修改的内存副本检查错误返回页、空列表、无效文本、重复行、递归弹窗和版本信息等。传入 `--baseline /path/to/v32` 还会核对 V3.2 的值编号、短名和长名。
- `replay_v32_navigation.py` 延用旧脚本名。先验证父页面、焦点、子表和可见窗口，再模拟控制器处理方向、确认和取消。覆盖 29 个设置、第二个拨轮入口、整卷期间的灰色行、21:9 四个入口、七个设置组及双语关于页。V3.2 对照仅验证菜单结构，未模拟机身完整的按键分发链。
- `replay_v321_values.py` 使用未装卷时的可用档位，双向滚动直至回到原值，最后撤销一次选项预览并重进。
- `replay_v321_roll_menu.py` 将菜单控制器与模拟存储卡连接，验证取消装卷、确认装卷、申请退出与确认、主动退卷及最终保存后的回放权限。
- `replay_v32_recipes.py` 模拟配方读取早到、迟到、缺失及无效文件。`replay_v32_touch.py` 用坐标事件核对父行和具体选项，包含禁用、拖动、点按窗口外与手势切页。

若只核对本版离线指南和写卡文件，无需机身输入。指定下载的 ZIP，测试在临时目录内构造缺件、损坏、套层和进度冲突，保留原始 ZIP。需要 Chromium 与 Python Playwright。

~~~sh
python3 -B tests/host64/check_handbook32.py /path/to/GFX100S-2.13-V3.30-Card.zip
~~~

## 环境与命令

建议使用 64 位 Linux，Python 3.11 或更新版本，NumPy、SciPy、Pillow 11 或更新版本、IANA 时区数据库、GCC 或 Clang、带 ARM 语法检查能力的 Clang。网页测试还需 Playwright、Chromium、支持 wasm32 的 Clang 和 wasm-ld。完整图像测试应预留数 GB 内存及临时空间。输出目录必须是新目录。

```sh
python3 -B tests/host64/run.py --output ../test-basic
HOST_CC=clang python3 -B tests/host64/run.py --full --sanitize --web --output ../test-clang
HOST_CC=gcc python3 -B tests/host64/run.py --full --sanitize --web --output ../test-gcc
```

- 基本测试包含整卷、切换、退出、日期、时区、菜单、版本字样、回放、HDR 结构和照片样例。report.txt 汇总各组运行情况。unit.txt 会列出缺少真实原片而跳过的项目。simulated-rolls.csv 由已核对的 2,464 卷记录生成。
- --full 增加大尺寸裁切、暗场和合成 RAW、镜头变形及灯光试验。--sanitize 对适合直接运行的本机 C 测试加地址和未定义行为检查。Python 调用的动态库和浏览器模块不在其内。
- --web 生成离线试用页、选片图册和逐款校准页，并在离线浏览器中检查这三页及 HDR 原片检查页。使用系统命令 chromium。CLANG、WASM_CC、HOST_CC 可分别指定语法检查、网页引擎和本机编译器。色调测试始终使用系统 clang。
- 可加 --baseline 指向第 3 版原始 GFX100S-R6.4-Source.zip，复现卷设置超时后误放行和短 EXIF 注释漏读。程序核对原始压缩包的固定摘要，只读取整卷和注释测试需要的四个源文件。
- 可加 --decoder 指向可信的本机 decode64 程序，独立解码 6 张合成图。reference/decode64.cpp 是本项目的命令行适配器，本次使用 libultrahdr 1.5.1，构建该库时允许的边长为 16384。未附第三方程序。没有这个参数时，结构、双图解码和自洽性检查仍会执行。
- 只看已生成的样例时，可用下列命令。HDR 指向含 expected.json 及 6 张 JPG 的目录。

```sh
python3 -B tests/host64/hdr_cases.py --verify ../HDR --web
python3 -B tests/verifyhdr64.py ../HDR/01-800T-21x9-L.jpg
python3 -B tests/host64/make_desk.py ../V3.30.html
python3 -B tests/host64/check_desk.py ../V3.30.html
python3 -B tests/host64/export_demo.py ../demo-src
python3 -B ../demo-src/build_demo.py --check ../recreated.html
```

## 测试边界

| 入口 | 验证内容 | 仍需确认 |
| --- | --- | --- |
| roll_test.py / records.py | 43 款、308 个组合、4 个曝光模式、进度、拒绝、超时、恢复、明确装卷与退卷、拍摄记录副本 | 真实事件顺序、电源中断和不同存储卡 |
| zone_test.py / replay_marks.py | 时区、夏令时边界、24 小时制、无效时间、字形、模拟 RAW 暖色或灰度发光、800T | 机身 EXIF 时差来源、显影和镜头实拍 |
| desk.py / check_desk.py | 取景状态、原始控制逻辑、前拨轮、关屏、半按、卷内回放和结束后切换 | 实体按键与显示器、耗电、对焦 |
| menu_tables.py / badges.py | 10 个编译单元的语法、菜单容量、简体中文词表与 Q 图标像素 | 真实显示效果、长列表及菜单确认行为 |
| jpeg_test.py / hdr_cases.py | 片名、裁切、对焦点、元数据、增益图和坏样本 | 原厂相机实际 JPG 结构和不同播放器的观感 |
| print_chain.py / calibrate31.py | 61 个模型与部署表，颜色、对比度、灰轴及高光，标准冲洗与可选滤镜组合 | 相机内实际显影顺序、白平衡和胶片实测 |
| grain31.py / grain_pairs.py | 精细颗粒在不同亮度、冲洗及画幅下的密度、尺度、噪声和中断 | 机身降噪与 JPEG 压缩后的实际效果 |
| sampling31.py / half_test.py | 25MP 与 50MP 的缩图、条纹、噪声和保存失败 | 真实拍摄与处理用时 |
| look_proof.py | 沿用的色表和曲线摘要、灰阶、风格差异、颗粒重复性 | 化学胶片和实拍扫描标定 |

reference 中的 C 源码及相关头文件来自本项目此前的 R6.4 Lab。原版第 4 代进度记录和 GMT 的日历日期用独立参考库逐项比对。时分与城市时间另以 Python zoneinfo 核对。stamp_ref.c 是从旧版日期参考算法改写的 24 小时测试基准。halation.c、grain.c、finish.c 在试用页模拟成片，不代表机身使用同一显影管线。profiles.json 保存参考配置。新代码与改动继承 GPL-2.0-only，详见 main/LICENSE 和 main/NOTICE.md。

## 调校与工具输出

标准运行会生成 calibration.csv、print-chain.csv、grain-pairs.csv、emulsion.csv、shoulders.csv、sampling.csv 等文件。--web 额外生成 Demo、Atlas、Proof 三个独立 HTML 和两份校准对照 CSV。主程序的参考资源由原始模型生成，无需相机厂商的照片或色表。

~~~sh
python3 -B tests/host64/make_atlas.py ../atlas.html
python3 -B tests/host64/check_atlas.py ../atlas.html
python3 -B tests/host64/proof31.py ../test-basic ../proof
python3 -B tests/host64/check_proof.py ../proof
~~~

- 选片图册提供 52 款胶片及 9 个数字参照的双栏比较。逐片对照使用标准冲洗、无滤镜、固定采样位置。默认档可见点变化与颗粒尺度分开统计。激活冲洗或滤镜后，颜色和反差也会依照模拟处理变化。
- 校准使用自定义曲线和色彩目标。参考 SHA-256 固定在 calibrate31.py、grain_pairs.py 和根目录 CHECKSUMS.json 中。旧片颜色与阶调按已发放的 V3.0 核对，新增款用首版 V3.1 各自的初始模型。精细颗粒与红晕按微调前的 V3.30 版本配对。程序检查每项预设幅度，也比较生成数据。报告只解释相对变化。可用 print_chain.py --csv 输出独立的滤镜和冲洗投影数据。
- 附加复核可分别运行下面四项。chroma31.py 使用实际量化表检查每款的 57,600 个色样和 65,536 级中性灰。色相只比较新旧两组 CIELAB 色度 C* 均达到 10 的样本。scene31.py 采用七组人工光照输入、四种处理和四个种子，在 32,768 个位置分别计算调整前后的可见点及亮度、色度波动。previous31.py 需要此前发放且校验值相同的 V3.0 源码 ZIP，在独立临时目录运行其中的参考色彩计算。它逐项验证 32 个历史基准的三维表、曲线节点与 4,097 级灰阶，并比较当前输出。归档文件由调用人提供。这四项都不使用相机固件。
- gray31.py 对比线性 RGB 的残余偏色。每种拍法检查中性、冷、暖、绿、品红，四色各有两档。先将输入线性亮度归一，再做通道限幅和 sRGB 编码，使用量化矩阵、16³ 色表和 31 级曲线合成。在每个样本点用八角插值和 SciPy 交叉核对。标准冲洗无滤镜单列 18% 灰，其余统计合并全部冲洗与可用黑白滤镜。没有测量传感器和自动白平衡。
- halation31.py 比较 50D、400D、800T 的灯光红晕。普通全幅、135 与七种 120 画幅分别测试八类合成光源、四种增益和三种白平衡。每个条件比较模拟红色总量、光源外红色总量、绿色总量、红色覆盖点与峰值。每个点采用 2×2 像素单元。量化会使峰值相同，积分则要求有光晕时比原来更强。纯蓝、暗灰和均匀亮面应无变化。输出表每行合并 12 组条件。可加 --raw 参数保存另一个文件，逐组保留原始数值。

~~~sh
python3 -B tests/host64/chroma31.py --csv ../hue.csv
python3 -B tests/host64/scene31.py --sanitize --csv ../fields.csv
python3 -B tests/host64/gray31.py --csv ../gray.csv
python3 -B tests/host64/halation31.py --sanitize --csv ../halation.csv
python3 -B tests/host64/previous31.py ../GFX100S-V3.0-Source.zip --csv ../previous.csv
~~~

- 核对同一组 29 张 V3.30 合成片及原来 6 张回归片时，采用源码根目录指令分开存放。下例要求已生成每个版本对应的两个目录，并设置 DECODE64 指向由 reference/decode64.cpp 构建的解码器。

~~~sh
python3 -B tests/host64/check_arm_files.py build/current-a --pair build/current-b --series v31 --decoder "$DECODE64"
python3 -B tests/host64/check_arm_files.py build/original-a --pair build/original-b --series original --decoder "$DECODE64"
~~~

- 两套布局须以相同顺序执行同一批用例。精细乳剂的颗粒种子包括已处理的照片计数。大图用例生成高纹理 JPEG，按两种原厂任务容量交给相同的保存流程。空间足够时检查缩小后的画幅、元数据和增益图。超过任务容量时确认保留全尺寸、扫描数据和原始对焦点，拒绝附加增益图且仍可解码。此处测试的是编解码与内存保护，不能推断机身可用缓存、读出速度或正常拍摄中的回退概率。
- `replay_v322_datestills.py` 分别生成 6 张整卷印字测试 JPG，包含伦敦自动和强制标准时的跨日对照、冬季强制夏令时、纽约回拨的两个 01:30 和固定北京时间。试验桥接模拟菜单与模拟拍照任务的卷样式。明暗测试图、原厂基础 JPEG 和 EXIF 都由电脑生成。印字及增益图使用当前构建的照片代码。核对 Bayer 样本、JPG 亮度、标记和 EXIF 后，可运行下面的离线检查。页面比较时间、文件逐字节一致性和右下角印记的边界，未作光学文字识别。

~~~sh
python3 -B tests/host64/check_date_card322.py --samples build/stamps-a --pair build/stamps-b
~~~

## V3.30 机身程序的离线回放

以下先按根目录 SOURCE.md 准备合法的输入和 photos 构建，目录用 build/local，构建时保留 --keep-build。此处所列命令均不操作实体相机或 SD 卡。回放会用到本地的 GFX_STOCK_RAM 以及对应版本的 GFX_DAT。项目的 tests/from_dat5.py 校验输入版本。请勿打包或分发测试镜像。

本次使用 Linux x86_64、Python 3.12、Clang / LLD / LLVM 19.1.7、Unicorn 2.1.4、pyelftools、NumPy、Pillow、SciPy、时区库。UNICORN_LIB 是本机 libunicorn 的实际路径，UNICORN_INCLUDE 指向含 unicorn 子目录的头文件路径。设备配置区只用等长零占位，不能代替真实机身参数。检查 glyph 时使用本地 2.13 输入。

```sh
export GFX_UNICORN_LIB="$UNICORN_LIB"
export GFX_CFGDATA="$PWD/build/synthetic-cfg.bin"
test ! -e "$GFX_CFGDATA" && truncate -s 8192000 "$GFX_CFGDATA"
python3 main/verify.py build/local --dat "$GFX_DAT"
for slot in a b
do
  python3 main/verify.py --elf "build/local/_build/gfx100s_pro_slot_$slot.elf"
done
python3 tests/host64/arm_math.py build/local
python3 tests/host64/arm_clock.py build/local
python3 tests/host64/synthetic_plane.py build/synthetic.u16
python3 tests/from_dat5.py replay_multiframe "$PWD/build/local" --stock-ram "$GFX_STOCK_RAM" --plane "$PWD/build/synthetic.u16" --include "$UNICORN_INCLUDE" --lib "$UNICORN_LIB"
```

arm_math.py 同时核对 ARM 映像与 ELF 的应用段，穷举 16 位滤镜输入，检查各识别模型和栈保护值。指定 --reference 还可与本次修改前的 pro_subject_nn.c 比较。arm_clock.py 按曝光时间核对 IANA 时区，另以完整 Bayer 平面逐个采样点对照印字，即使界面已经退卷也应保持原选择。

### 合成测试序列

photos 包含 series_nd、series_trails、series_hdr 和 capture_merge。旧的 held_frames 与它们互斥。replay_multiframe 默认按构建清单选择断言。借用缓存的未发行路径与已存照片合成的预期首帧状态不同，不要混用。下列命令覆盖实际启用的存盘合成。series_samples.py 在新的临时目录生成约 5.6 GB 明确标记为模拟输入的数据，只用于该测试，不适合用作相机文件或真实样张。请预留足够的磁盘和内存。

```sh
python3 tests/host64/series_samples.py build/synthetic-series
python3 tests/from_dat5.py replay_stack_series "$PWD/build/local" --stock-ram "$GFX_STOCK_RAM" --cfgdata "$GFX_CFGDATA" --lib "$UNICORN_LIB"
python3 tests/from_dat5.py replay_capture_merge "$PWD/build/local" --stock-ram "$GFX_STOCK_RAM" --include "$UNICORN_INCLUDE" --lib "$UNICORN_LIB" --photos "$PWD/build/synthetic-series/bracket" "$PWD/build/synthetic-series/series"
for test in capture_gate capture_message shoot_gate
do
  python3 "main/tests/replay_$test.py" build/local
done
```

replay_multiframe 的 low 用例结束后恢复原来的缓冲区组。photos 默认还会运行 hdr_low，在正常窗口和直接寻址两种布局下比较 5 档 LIVE GND 后的 HDR 增益图，逐格相同并释放内存才通过。可用 --tests low20,es,hdr,hdr_low,hidden 快速复测衔接，也可单独运行 --tests hdr_low。

replay_capture_merge 在 photos 下模拟文件加载任务的唤醒请求和忙碌后的一次性定时器。检查任务编号、消息、延时和当前执行区的回调，退出合成步骤后再调度回调。只模拟可见的服务边界，真实卡速和并发调度仍需用机身验证。单独指定 --tests stop 可复测中断时的资源回收。输入文件可由上面的程序合成，这些文件未经过真实相机拍摄。

整卷、菜单、取景、按键、回放、增益图和 JPG 回放另见 SOURCE.md。replay_v30.py 使用完成确认的菜单命令，覆盖保留、取消、超时、保存中退卷、失败重试、末张优先、跨版本读写和结束后正常换片。replay_files.py 对 A、B 两区各运行一次，并把 --out 指向不同目录。check_arm_files.py 接受第一组图片目录、--pair 第二组目录和 --decoder 指向 decode64。独立解码需 libultrahdr 支持 11648 像素长边，验证使用 1.5.1 和 16384 限制。

### 拍摄缓冲区的中断检查

replay_marks.py 的 strips 用例在低地址照片上模拟拍摄标记消失、内存模式变化和回放切到完整布局。把一条亮带从画面左边铺到右边，分别在两处分段边界前后打断写入。同时检查彩色和黑白日期。观察程序发出的实际存储指令，统计包括触发中断的那一次在内的字节数，即使写入值正好与原值相同也会计数。16 个中断点、两次占用拒绝之后，在同一环境正常拍照。以未中断的本机 C 渲染为参照。三个平面均逐点比较，并检查独立计算的整幅 SHA-256。800T 的 120 红晕强度从 133 调至 135，原参数可重现 V3.0 的参考摘要。彩色和黑白日期沿用原摘要。该用例包含在默认 marks 检查中。先按 SOURCE.md 中的示例设置 ROLL 并编译参考库。回到源码包根目录，以下命令可以单独复测。

```sh
for slot in a b
do
  python3 main/tests/replay_marks.py build/local --stock-ram "$GFX_STOCK_RAM" --lib "$UNICORN_LIB" --library "$ROLL" --slot "$slot" --part strips
done
```

照片回放测试在结束每组 gain 或 marks 场景时即关闭模拟器。在 POSIX 上，两套全分辨率回放默认在同一源码目录排队执行，防止多份大图同时占用过多内存。资源充足时可设 GFX_PARALLEL_FULL_FRAMES=1 允许并发。测试环境无法证明物理缓存同步或真实回放切换的时间。若机身在一组写入的中途切换，当前组可能写完，先前已写的一部分不会撤回。请勿通过拔卡或断电模拟这些情况。

replay_stack_series.py 首次成功合成时记录图像实际开始变化后遇到的第一次数据读取，再在相同请求处模拟按键、读卡错误与无响应。检查每个已合成的采样值、其余未处理区域和右侧留边。文件仍为原始内容时核对普通转换仍可用，已有部分合成时则拒绝继续转换，直至模拟器重新载入原片。旧版本固定的第 3,000 次请求在 8 KiB 的读取下还没完成第一段，这个位置仍单独检查。

replay_capture_merge.py 的 refuse 仍测试第 3,400 次请求，并记录实际读取的文件。late_io 先按合成 RAF 的图像数据位置找到第二个文件中越过首段的读取，再注入错误。原图不能改变，随后必须能正常完成下一次合成。仅使用 tests/host64/series_samples.py 在电脑生成的样本进行这一组发布核对。

### 发布文件核对

将五个固定识别模型放在 build/MODELS，名称、大小与散列见 lab/models.json。四份镜头模板由 lab/lens5.py 生成。release_card.py 只认本版 CHECKSUMS.json 的精确配对。不同编译器产生的构建可能并非同一发布版本。命令只使用本地文件和临时目录。

```sh
python3 tests/host64/release_card.py build/local build/GFX100S-2.13-V3.30-Card.zip
python3 tests/host64/release_card.py build/local build/GFX100S-2.13-V3.30-Card.zip --check
python3 tests/host64/card_failures.py build/local build/GFX100S-2.13-V3.30-Card.zip
```

先核对版本、配置、完整性与两个执行区，再逐一比较写卡包内的 11 个文件。card_failures.py 用临时副本模拟损坏和放错位置。正式 ZIP 在检查前后都须通过。通过这些检查不意味着能在真机上安全启动。
