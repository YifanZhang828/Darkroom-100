# Darkroom-100
Photo extension for the original Fujifilm GFX100S • Film simulations, virtual rolls and HDR JPEG


# GFX100S V3.23 照片扩展源码

**免费开源固件扩展　·　作者 Y.Zhang　·　GPL-2.0-only**

Free and open-source photo extension for the original GFX100S on body firmware 2.13. Y.Zhang is the author of the V3.23 extension. Keep the upstream credits in [main/NOTICE.md](main/NOTICE.md). Fujifilm firmware and third-party model data retain their own terms. For the English operating guide open [Menu field guide](release/GFX100S-V3.23-Guide.html) and select English. The card build has only been tested on computers. Back up your data and keep it off critical shoots.

适配初代 GFX100S，官方机身固件 2.13。V3.23 是本 SD 卡扩展的版本。请在电脑上解压源码，用独立的写卡包准备测试。仅构建 photos 配置，未向视频加入功能。

本版基于 V3.22 的照片配置。版本号 V3.23 只标识 SD 卡扩展。沿用原有的 r5、r64、PRO_R64 和 .R64 接口。Linux 上完成构建与软件回归，尚无本版真机结果。请先备份并用独立空卡，勿用于重要拍摄。使用第三方扩展有设备损坏、数据丢失和保修受影响的风险。

## V3.23 的变化

- 在普通照片取景中，数码实裁达到 **2.0×** 时临时锁定原厂点测光。退回 1.8× 或关闭裁切即恢复当前档的原设定。无需加菜单，也无需配置按键。锁的是测光方式，AE 仍随亮度变化。
- 理想的首次测试是原厂胶片模拟、A 档、单张 4:3 JPG、固定 ISO，关闭脸部与眼睛识别、重点 AE 和聚焦区域互锁、曝光锁和 35 mm 模式。把输出切回「跟随图像尺寸」。用[五张对照页](release/GFX100S-V3.23-Spot.html)比较自动和手动点测。
- 点测范围由机身控制。低于 2.0× 保留原厂测光，四种测光的区域和权重没有重新计算。RAW + JPG 共用曝光。单独 RAW、整卷、全幅输出和单独显示辅助框不触发。
- [本版实现和测试](main/docs/V323.md)说明哪些路径经过模拟，哪些需实机检查。[机身验收单](main/docs/Check-V323.md)提供具体步骤。

## 保留的 V3.22 功能

- 在 P/S/A/M 照片取景中，默认短按 Q 关闭 LCD 和 EVF，半按快门唤醒。长按约 0.5 秒调用原厂 Q 的短按功能。原厂 Q 需保持分配给快捷菜单。前往「设置 → 按钮/拨盘设置 → Q 键短按」可恢复原厂操作。F2 快捷功能也在此页。
- 装卷前通过「图像质量设置 → 日期后背与时区」选择固定 GMT 或城市，再设日期后背格式、内容和夏令时。印字用 24 小时制。四个选项随卷锁定。旧卷可在新版继续，使用新日期设置的卷请在新版完成或确认退卷。
- 普通拍摄选择 52 款实物片中的任意一款，进入单张 JPG 的固定成像设置。无须装卷，可以回放和换片。曝光、ISO、对焦与构图仍可调整。原厂胶片模拟和 9 款数字参照保留原来的调节方法。
- 装扩展前可用[拍摄时间预检](release/GFX100S-V3.23-Exif-Time.html)选择相机原片或单卷 ZIP。只读取文件头。RAF 只核对内嵌预览。此项无法证明机内印字时能取得相同的时差。
- [实现细节与验证范围](main/docs/V322.md)列出按键、胶片、日期后背和白平衡补偿的适用条件。机主也可使用[旧版实拍验收单](main/docs/Check-V322.md)中的按键与胶片部分和[日期后背原片对照](release/GFX100S-V3.23-Date-Check.html)核对实际表现。本版没有改动传感器读出或新增视频功能。

## V3.23 菜单操作

V3.21 移除了旧的五个中间窗口。V3.23 的图像质量设置有 17 行扩展设置，屏幕设置有 10 行。按钮/拨盘设置增加 Q 与 F2 两个直接入口，并提供前拨轮的第二个入口。每一行均从原厂页面打开单个选项列表。保留原厂条目的相对顺序。

1. 普通单张 JPEG、35 mm 格式模式关闭、没有活动整卷时，在「图像质量设置」找到「图像尺寸」。下面依次为「输出尺寸与超采样」和「前拨轮与虚拟定焦」，分别有 4 档及 6 档。英文名称是 FULL FRAME OUTPUT 和 CROP / VIRTUAL LENS。
2. 用 MENU/OK 或右键打开。选择后按 MENU/OK 保存，按 DISP/BACK 取消。右键打开、左键接受的路径单独测试。返回时停在原设置行。要调节拨轮，请先将输出设为「跟随图像尺寸」。另一处入口位于「设置 → 按钮/拨盘设置」的指令拨盘设置下方，两处共用数值，各自返回。
3. 在原厂「图像质量」之后可找到 JPEG 画质、色彩处理、自定义 3D LUT、自定义配方和清晰度处理速度。在「胶片模拟」后可依次找到整卷胶片、画幅、冲洗、黑白滤镜、颗粒、日期后背与时区、日期后背格式、日期后背内容、日期后背夏令时和整卷操作。
4. 「设置 → 屏幕设置」提供 6 项取景辅助和 4 项显示设置。「设置 → 用户设置」末行为只读版本信息。

- 图像质量设置 → 自定义配方。在原厂胶片模拟、未装卷的状态下试用。四项为「关」「柔和暖调」「清透冷调」「从存储卡载入」。读取用户配方时需提供有效的 `RECIPES/RECIPE.TXT`。机内显示的是操作名称。文件缺失或无效时保留上一次选择。
- 图像质量设置 → 图像尺寸。L、M、S 各在本档 16:9 之后提供 21:9。I.Q.、我的菜单、Fn、Q 共用选择逻辑。选回任一普通尺寸可关闭宽幅。纯 RAW、35 mm 格式模式、整卷拍摄和专用输出模式会隐藏或限制该选项。请先将「图像质量设置 → 输出尺寸与超采样」设为「跟随图像尺寸」。
- 21:9 的全宽 JPEG 由机身原生 16:9 加居中裁切生成。原生参数只写入对应档位的 16:9。PSAM 和 C1–C6 分别保留一个内存标记，断电后须重选，机身可能仍停在 16:9。原厂模拟的 RAW + JPEG 保留 RAF。普通实物片和整卷只存 JPG。此分支不包含传感器读出或高速连拍改动。
- 设置 → 用户设置 → 关于固件 V3.23。信息行只读，依次显示「免费开源固件」「作者 Y.Zhang」「GPL-2.0-only」。机身切到 English 时，对应 SET UP → USER SETTING → ABOUT FIRMWARE V3.23。上游项目和数据文件保留原署名及许可。
- [双语菜单指南](release/GFX100S-V3.23-Guide.html)提供可交互的路径示例和真机检查清单。[写卡检查](release/GFX100S-V3.23-Card-Check.html)可离线核对写卡包与卡根目录。检查页只能核对发布文件及进度记录。

## 功能与边界

| 入口 | 范围 | 主要源码 |
| --- | --- | --- |
| 胶片模拟 | 52 款胶片和 9 个旧数字参照，原 01–32 位置保留。Q 页显示 V3.23 和两位编号 | lab/looks、r5_films.c |
| 整卷胶片、胶片冲洗方式 | 普通单张、整卷、增减感、滤镜、颗粒、日期后背及退出 | r64_roll.c、r31_develop.c、r64_marks.c |
| 图像尺寸 | 原有 21 项和 3 个 21:9 JPEG 尺寸 | pro_menu_fold.inc、r64_crop.c、r64_wide.c |
| 数码实裁点测 | 2.0× 起临时锁原厂点测光，退回时使用当前档设定 | r64_crop.c、r64_roll.c |
| 输出尺寸、前拨轮 | 前拨轮倍率和虚拟定焦，全画面超采样 | r31_prime.inc、r31_half.c |
| 菜单与关于页 | 原厂页面直达、可选项和返回页校验、旧事件隔离、只读说明 | r32_section.inc、pro_native_menus.c、main/packer/menu_builder.py |
| 色彩处理、JPEG 画质 | JPG 输出、逐片 HDR 余量和增益图 | r64_gain.c、pro_uhdr_live.inc、r64_ev.inc |
| 屏幕设置、按键 | 取景辅助、显示与配色、Q 短按和长按、F2 熄屏、半按唤醒 | pro_native_menus.c、main/packer/zh_menu.py |
| 回放与检查 | 读取拍摄时的片名，兼容符合格式的 V3.22、V3.21、V3.2、V3.1、V3.0 和 R6.4 注释 | r64_name.c、r64_film_note.inc、release/check.html |

源码中的相机端文件名相对 main/payload/src。只在原厂页面中增加相邻的设置行。构建时核对选项标签、入口、父页面、末尾标记和原厂行顺序。中英文文本、入口和设置表按同一编号取值。切换拍照功能时需留意旧选项冲突，包括原厂 35 mm、连拍、合成、回放转换和已经占用图像处理路径的其他模式。菜单指南列出尺寸选择、装卷与恢复步骤。

### 选片与校准

- 本版沿用前版的 52 个实物胶片模型和彩色、黑白特性，其中彩色 33 款、黑白 19 款。9 款电影负片只用于普通拍摄，另有 9 个数字参照。单张实物胶片固定为标准冲洗、按片种指定的 HDR、精细乳剂、无附加黑白滤镜。原厂模拟下可先设整卷冲洗和颗粒，再明确装卷。在单张实物片下直接装卷，使用屏幕上实际显示的固定值。
- lab/looks/catalog.py 与 emulsions31.py 给出基础曲线和颜色设计。legacy31.json 保存旧编号和初始参数。tune31.py 为每种胶片分别定义阶调、肩部、色相分区、灰轴偏色、颗粒尺度、强度与弱纹理变化。黑白使用感色权重。颜色特性通过输出模型调节，无自动改写相机白平衡、ISO 和测光的操作。 新增的 r322_balance.h 在照片与取景的色彩矩阵中按 3200 K 或约 5500 K 参考光源补偿。未直接改写机身白平衡。已存的原厂偏移、动态范围、锐度和降噪仍可能影响画面。
- 颜色与阶调的参照为正式 V3.0 的 23 款旧片及首版 V3.1 微调前的 29 款新片。精细颗粒、三款红晕按各自微调前的 V3.1 模型配对，保留同一算法和随机场。以原曲线和三维表的 SHA-256、颗粒采样签名检查可复现性。综合指数为阶调、色彩及灰轴偏色变化比值的均方根。黑白片以阶调和感色两轴计算。标准冲洗下增加约 1.58% 至 4.22%。10% 上限是此前风格微调的模型指标，不包含本次白平衡基准转换。没有真实样片的光谱标定，无法以此估计真实胶片误差，也不保证每个像素都在 10% 以内。
- tests/host64/calibrate31.py 核对基础模型。print_chain.py 使用 C 代码生成的 16³ 色表、矩阵、31 点 RGB 曲线和色度系数，以插值进行独立投影。共 588 种胶片组合和 19 种数字参照组合。chroma31.py 另按 720 个色相、5 档饱和度和 16 档亮度复核实际量化输出。grain_pairs.py 用同一随机场比较 2,088 对纹理，每组 98,304 个位置。可见点数按相同绝对阈值计数。该数值只代表图像中的纹理密度。scene31.py 另测 5,824 组模拟曝光与白平衡输入。previous31.py 可直接与此前发放的 V3.0 源码包核对 32 项历史参照。proof31.py 生成逐片离线对照。 这些组合包含为比较模型而单独测试的冲洗和滤镜分支，菜单实际权限见上文。
- main/payload/src/r5_films.c 紧凑存放原生曲线。中性黑白曲线只存一份，0 和 16383 端点由读取时补足。保存每个颜色通道剩余的 29 个内部节点。两套执行区各节省 3,136 字节，3 × 31 输出不变。lab/round.py 校正 12 位色表计算恰好处于舍入边界的点。
- 整卷的标准、减 1、增 1、增 2 档各自联动曲线、颗粒和 HDR 上限。参考 EI 只作测光提示。每款片的标准 HDR 上限和调整量分别保存在 r64_ev.inc 与 r31_develop.c，范围 +1.00 至 +3.00 EV。微调相对原模型的中段斜率变化很小，沿用独立分配的基准 EV。黑白滤镜提供无、黄、橙、红、绿、蓝，按胶片自身感色特性归一化。
- 精细颗粒按 2×2 采样单元生成，混合相邻相关的亮度扰动和独立的色粒。按曝光、画幅与冲洗缩放，抑制极暗和接近饱和的点。50D、400D 和 800T 的红色光晕分别定量。效果应用于单张、只存 JPG 的工作平面。RAF 配对、连拍或回放转换等条件不满足时跳过对应处理。工作内存被撤回时可能仅处理了一部分。

### 胶卷与日期

43 款可装卷的胶片按本版采用的零售规格开放选项。135 的 24 和 36 张只在相应规格可用时提供。35 款支持 120，依次为 645、6×6、6×7、6×8、6×9、6×12、6×17，对应 16、12、10、9、8、6、4 张。比例与视角是数字模拟，645 和 6×8 同为 4:3。135 模拟使用 3:2 中央窗口。

选择片名不会自动装卷。明确装卷后保持自然取景，锁住胶片、画幅、机身曝光模式、冲洗、黑白滤镜、颗粒、日期设置与 HDR 上限。只保存 JPG。模式拨盘离开装卷时的位置将阻止下一次曝光。等设置确认才放行，JPG 成功写入后计数。拍满自动结束。保留两步退卷，申请后 30 秒内再次进入操作确认，放弃未拍余量，保留已存文件，尽力恢复原画质。

- 相机卡槽 1 的 ROLLA.R64 和 ROLLB.R64 轮换写入，记录为 80 字节并带校验。第 4 版表示关日期或 GMT 的兼容记录，第 5 版表示旧式提前结束，第 6 版表示城市，第 7 和 8 版表示扩展记录及提前结束。字段 date_zone 的低六位为日期选项，第 6 至 7 位为冲洗，第 8 至 10 位为滤镜，第 11 位表示精细颗粒。非默认印字使用第 9 或 10 版，位 12–16 是格式，17–20 是内容，21–22 是夏令时。每个记录保留两份轮写，文件各 512 字节。不能用旧版本接着拍带新版字段的卷。拍摄中途不要换卡或降级。
- 拍摄提交与进度持久化是两次写入。意外断电可能产生已拍文件未计入进度，或者下次启动又显示上一卷。结束进度须等机身释放卡后才写入。请先备份整卡核对实际照片，切勿以拔卡、拔电池触发故障。
- 日期后背默认关闭。27 个目标时区包含固定 GMT 和 26 个城市，配合 30 种数字格式、10 种内容组合以及自动、关闭、开启三种夏令时选项。固定 GMT 全年保持 GMT。英国当地时间选伦敦，自动随季节使用 GMT 或 BST。关闭使用标准时，开启使用当地夏令时。无夏令时的固定地区保持原时差。时分一律 24 小时制，时区印缩写。根据照片时间和时差换算，缺失或无效时跳过。r64_clock.inc 按现代常用规则换季，不涵盖历史时区政策和将来可能的调整。r64_zones.inc 的编号已写入记录，只能向末尾追加。
- 单张照片捕获的片名和冲洗等信息保存在任务中。EXIF UserComment 有足够可用空白时记录。保留原有注释，匹配不确定的照片不显示片名。

### 前拨轮、输出与显示

虚拟定焦以 GF 定焦镜头上报的标称值 × 0.79 计算近似 35 mm 等效焦距。按 16 个传感器像素量化窗口，并按所选画幅检查 12、25、36 或 50 MP 下限。变焦或未识别镜头使用倍率。普通倍率模式含 1× 最多 15 档，L、M、S 分别最高为 2.5×、3×、4×。原厂光圈和 ISO 启用后，按前拨轮进入第三个功能并旋转选择。裁切不能更改真实光学焦距。21:9 从 16:9 JPG 取中央编码行，L、M、S 输出分别为 11648×4992、8256×3528、4000×1712，后两档经过编码对齐。

超采样用于未裁切的 4:3 单张 JPEG。50MP 原生 M 和 50MP 超采样是两个不同选项。r31_half.c 与 r31_fine.inc 在机身生成的全尺寸 JPEG 分量域做一次缩图，25MP 取 2×2 均值输出 5824×4368，50MP 用 182:129 双向 Lanczos2 输出 8256×6192。RAF 的采样不变。不能据此声称原始动态范围扩大。r31_save.inc 在原扫描提交前验证结束标记，使用至多 16 MiB 暂存。准备阶段的超时约 24 秒，实际写卡可能更久。处理失败可能保留原尺寸，提交过程的意外中断仍可能损坏照片。HDR 余量、增益图是否生效、显示器实际峰值是三个独立问题。

在「设置 → 按钮/拨盘设置」选择「Q 键短按」或「F2 快捷功能」。Q 短按默认熄灭双屏，约 0.5 秒长按回到原短按动作。F2 另有 6 个选项。熄屏期间机身保持开机。HDMI、按键锁、外接设备及原厂节能状态可能使动作不可用。面板切换、实际功耗和长按时序需真机核对。

## 版本与许可

- 本地修改基于 [YutingXu/GFX100SFirmwarePatch v0.2](https://github.com/YutingXu/GFX100SFirmwarePatch/tree/eb4f15e216a5b273f7ce2d41145ba94cdf9c2a9c)。main/ 保留原项目的署名、文件、许可证和免责声明。自编及改动的程序代码按 GPL-2.0-only 提供，见 main/LICENSE 和 main/NOTICE.md。原始相机固件和第三方数据另有其适用条款。
- 取景窗口沿用本地 R5 的实现，参考 [xlxsui/gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware/tree/a9fa3772e30668c536f64504c5a808e003097703)。来自上游发布附件的五个识别模型按 lab/models.json 核验。六个引导依赖由原项目 main/packer/loader_files.py 按固定版本获取并验证。
- 本次只交付 photos 照片配置。上游文档里的实机结果只对应各自测试版本。未获相机或胶片厂商认证。请先阅读[富士的相关提示](https://www.fujifilm.com.cn/cn/zh-hans/consumer/support/digitalcameras/important_considerations)。
- 本包不含 DAT、相机内存、相机厂商的色彩配置、虚拟闪存、外部测评图、模型或相机照片。名称仅用于说明风格和兼容性。

## 在本地复建

下列命令在源码目录用 Bash 运行。使用有权在本地处理的官方 2.13 输入与依赖。保留固件、测试镜像及其他私有数据在本地。构建器只接受固定机型版本。源码中的上游文档还包括历史项目说明，照片版应使用这里的 photos 流程。

建议 Linux x86_64、Python 3.12、NumPy、SciPy、Pillow、Clang、LLD、LLVM 工具及支持 wasm32 的链接器。校验版本使用 LLVM 19.1.7。预先准备好 main/packer/loader_files.py 规定的 6 个固定引导文件，以及 lab/models.json 中校验通过的 5 个模型。用自己的路径替换下面两个示例路径。模型放到 build/MODELS。检查 DAT 时也需指定 --offline 及引导文件目录，否则上游检查程序可能下载引导依赖。离线构建时，先检查模型文件齐全再运行 lab/models.py，该脚本缺文件时会按清单请求上游。

~~~sh
set -eu
export GFX_DAT="/path/to/GXUP0004.DAT"
export GFX_LOADER="/path/to/pinned-loader-files"
export CC=clang HOST_CC=clang
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1
unset GFX_OBJ_CACHE
mkdir -p build experiments
python3 -B main/patch.py --offline --loader-dir "$GFX_LOADER" --check "$GFX_DAT"
python3 -B lab/lens5.py build/LENSES
python3 -B lab/models.py
~~~

普通构建可以使用源码内的生成文件。核对全部色表时在构建前运行下列命令，lab/round.py 的 --update 会在工作副本内更新生成的舍入修正表。

~~~sh
python3 -B lab/generate.py
python3 -B lab/library31.py --check
clang -O2 -ffp-contract=off -Wall -Werror -fPIC -shared main/payload/src/r5_films.c -DR5_CALIBRATE -o build/check.so
python3 -B lab/round.py check.so --update
clang -O2 -ffp-contract=off -Wall -Werror -fPIC -shared main/payload/src/r5_films.c -o build/verify.so
python3 -B lab/round.py verify.so
python3 -B tests6/consistency.py
~~~

使用新的输出目录。为方便打包校验，应保留本地构建目录。写卡包工具使用 CHECKSUMS.json 固定本次两个 BIN，另行比对 A、B 程序和两块资源区、4 个中性镜头模板及 5 个模型。不同编译工具生成的输出可能无法通过本次发布校验。

~~~sh
python3 -B main/patch.py --offline --loader-dir "$GFX_LOADER" --input "$GFX_DAT" --profile photos --output "$PWD/build/local" --keep-build
python3 -B main/verify.py build/local
python3 -B tests/host64/release_card.py build/local build/GFX100S-2.13-V3.23-Card.zip
python3 -B tests/host64/release_card.py build/local build/GFX100S-2.13-V3.23-Card.zip --check
python3 -B tests/host64/card_failures.py build/local build/GFX100S-2.13-V3.23-Card.zip
# Playwright + Chromium
python3 -B tests/host64/check_handbook32.py build/GFX100S-2.13-V3.23-Card.zip
# Node.js 18+ and a local copy of IANA zoneinfo
python3 -B tests/host64/check_dst322.py
python3 -B tests/host64/check_date_card322.py
python3 -B tests/host64/check_exif_time322.py
python3 -B tests/host64/date_back_engine.py --guide release/GFX100S-V3.23-Date-Check.html
~~~

本版每个执行区使用 520,372 / 524,288 字节，剩余 3,916 字节。独立资源区使用 259,200 / 262,144 字节，剩余 2,944 字节。共享资源区使用 129,280 / 131,072 字节，剩余 1,792 字节。菜单区使用 106,704 / 131,072 字节。HYB2 元数据使用 125,924 / 126,976 字节，剩余 1,052 字节。固定代码和调用表分别剩 132 与 8 字节。部分区域会提示 LOW。静态空间校验无法衡量运行时内存、队列拥塞或真实可靠性。

## 复测入口

完整电脑测试、合成样例、环境变量与可选依赖见 [tests/host64/README.md](tests/host64/README.md)。不需要 DAT 的首轮检查可以直接从源码运行。

~~~sh
HOST_CC=clang python3 -B tests/host64/run.py --full --web --sanitize --output ../test-clang
python3 -B tests/host64/date_back_engine.py
python3 -B main/tests/check_wb322.py --cc clang --sanitize
python3 -B main/tests/check_spot323.py
python3 -B main/tests/check_field323.py
python3 -B main/tests/check_meter_page322.py   # 历史版对照，仅在源码中保留
python3 -ISB tests/ae322/verify.py
~~~

以下回放使用上一步在本机保留的构建及已备妥的合法测试镜像。GFX_STOCK_RAM、GFX_UNICORN_LIB 和 GFX_CFGDATA 分别指向 2.13 模拟输入、Unicorn 2 动态库和本地配置样本。脚本在本机运行。两个执行区是同一扩展的两套内存布局，与两张 SD 卡无关。

~~~sh
python3 -ISB main/tests/check_tele323.py --source . build/local --lib "$GFX_UNICORN_LIB"
for t in tests/frames5 tests/meter5 tests/default_boot62 tests/dynamic62 tests/render62 tests6/menu61 tests6/locale61 tests/films5 tests6/transitions6 tests6/develop31 tests6/filters31 tests/monitor63
do
    python3 -B "$t.py" local
done
python3 -B tests/scroll63.py local a
python3 -B tests/scroll63.py local b
ref="$PWD/tests/host64/reference"
export ROLL="$PWD/build/libroll.so"
clang -std=c11 -O2 -fno-strict-aliasing -ffp-contract=off -shared -fPIC -I"$ref" "$ref"/{halation,caption,roll,controls,grain,dateback}.c -lm -o "$ROLL"
cd main
C=("$PWD/../build/local" --stock-ram "$GFX_STOCK_RAM" --lib "$GFX_UNICORN_LIB")
python3 -B tests/check_menu321.py "${C[0]}" --stock-ram "$GFX_STOCK_RAM"
python3 -B tests/replay_v32_navigation.py "${C[@]}" --slot ab
python3 -B tests/replay_v321_values.py "${C[@]}" --slot ab
python3 -B tests/replay_v321_roll_menu.py "${C[@]}" --slot ab
for t in v323_meter v322_q v322_film v322_bank
do
    python3 -B "tests/replay_$t.py" "${C[@]}" --slot ab
done
python3 -B tests/replay_v322_dates.py "${C[@]}" --slot ab --part clicked,recovery,finish,power,pixels
# --part edit_each checks simulated controller input, the stored and effective values and a second visit in both directions.
# --part interleaved checks mixed-language sessions with multiple direct settings.
# replay_menu_cancel.py supports --slot a or --slot b. Its default is to verify both.
# Use --baseline /path/to/v32 on check_menu321.py and replay_v32_navigation.py for the V3.2 comparison.
python3 -B tests/replay_v32_recipes.py "${C[@]}"
for t in v32_touch touch_menus message_draw
do
    python3 -B "tests/replay_$t.py" "${C[0]}"
done
for t in v31_menu menu_cancel my_menu colour_pipeline card_missing card_load bank_look
do
    python3 -B "tests/replay_$t.py" "${C[@]}" --cfgdata "$GFX_CFGDATA"
done
for t in v31_select v31 v31_series controls own_rows
do
    python3 -B "tests/replay_$t.py" "${C[@]}" --slot ab
done
python3 -B tests/replay_v30.py "${C[@]}" --slot ab --library "$ROLL"
for slot in a b
do
    for t in encode wide wide_view
    do
        python3 -B "tests/replay_$t.py" "${C[@]}" --slot "$slot"
    done
    for t in marks name
    do
        python3 -B "tests/replay_$t.py" "${C[@]}" --slot "$slot" --library "$ROLL"
    done
    python3 -B tests/replay_loop.py "${C[@]}" --slot "$slot" --part rows,stuck,clarity,dark,touch,raw,color,crop
    python3 -B tests/replay_roll.py "${C[@]}" --slot "$slot" --library "$ROLL" --part menu,adapter,touch,notices,random,settings,refusals,results,power,damaged,card
    python3 -B tests/replay_gain.py "${C[@]}" --slot "$slot" --part shapes,scenes,crops,series,full,pool,behind,own,waiting,dates,gone,plain,effort
    python3 -B tests/replay_files.py "${C[@]}" --slot "$slot" --out "../build/original-$slot"
    python3 -B tests/replay_v31_files.py "${C[@]}" --slot "$slot" --out "../build/current-$slot"
    python3 -B tests/replay_v322_datestills.py "${C[@]}" --slot "$slot" --out "../build/stamps-$slot"
done
python3 -B ../tests/host64/check_date_card322.py --samples ../build/stamps-a --pair ../build/stamps-b
~~~

主菜单测试从构建目录里的 ffboot.bin 读取实际发布表，并校对源码重建的菜单数据。导航回放从原厂页面的选中行检查实际子表、返回地址与可见窗口，再向菜单控制器发送相应命令。测试框架模拟按键消息、取景和存储服务，设置页从对应表开始。物理按键到系统事件的映射、LCD 和 EVF 的最终画面仍待实机核验。触控与键盘回放能检查状态变化，实机触控校准、硬件时序、画面、按键抖动和写卡表现仍需在机身确认。

另外可用 main/tests/page_walk.py、main/tests/touch_windows.py 和 main/tests/output_dial.py 核对页面滚动、触摸、返回和拨轮的两个入口。跨版本 ARM 续拍需另备原版 V3.21 或 V3.22 源码与构建目录。相关命令见 [V3.23 说明](main/docs/V323.md)。

各回放文件开头列明模拟的相机服务。探测用合成 JPEG 不代表机身实际画质。约束、测试记录和用户实拍清单随电脑工具包提供。
