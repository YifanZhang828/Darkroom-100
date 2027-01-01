# V3.22 白平衡矩阵的主机复核

在 `main` 目录执行 `python3 -B tests/check_wb322.py`。需要 Python 3 和本机的 C11 编译器，可用 `--cc clang` 显式指定，或用 `--sanitize` 追加地址及未定义行为检测。编译及运行只使用临时文件，默认约需 65 MB 可用临时空间。不联网、不加载机身固件、不读取照片。测试工具依 GPL-2.0-only 发布。

## 数值来源

`wb322_samples.csv` 的列顺序为 G/R/B，只有白平衡数值和公开来源索引，不含照片或个人标识。转成矩阵时的通道顺序为 R/G/B。

| 系列 | 数量 | 含义 |
|---|---:|---|
| F00E | 74 | 初代 GFX100S 公开照片的拍摄白平衡，label 为机身版本 |
| WBCT | 217 | 7 组不同标定表，各取 31 档，label 为 LibRaw 对应的色温 |
| PRESET | 7 | darktable 的 GFX100S 预设，归一到 G=302 |
| HOST | 5 | 脚本内的合成测试值，和原项目 scene31 的五种不同增益相同 |

- 公开照片来自 [raw.pixls.us](https://raw.pixls.us/) 的 4493 至 4497、4503，[Photography Blog](https://www.photographyblog.com/reviews/fujifilm_gfx_100s_review) 的 pb2 编号，[darktable 13272](https://github.com/darktable-org/darktable/issues/13272)、[Pixls 47164](https://discuss.pixls.us/t/47164/1)、[Greycard 843](https://github.com/jessolmstead/greycard/issues/843) 和 [LibRaw 463](https://github.com/LibRaw/LibRaw/issues/463)。前六份由样本库按 CC0 提供，其他照片权利归各自权利人。仅收录测量数值。
- 使用 [LibRaw 0.22.3](https://www.libraw.org/data/LibRaw-0.22.3.tar.gz) 的 `cam_mul`、`WB_Coeffs`、`WBCT_Coeffs` 与 [ExifTool 富士标签说明](https://exiftool.org/TagNames/FujiFilm.html) 复核。12 份完整公开样本的日光与 31 档共 384 个三元组和独立元数据读取一致。余下 62 份仅有对应的元数据区间。7 组是依数值去重的标定表，不能推断机身数量。74 份样本的 WB 偏移均为零。
- 预设来自 [darktable 5.0.1](https://github.com/darktable-org/darktable/blob/ad359578c75c83122bc0de24c31310859d390fa6/data/wb_presets.json#L32708) 的 GFX100S 项。其日光 302/511/565 与六份 1.00 的拍摄白平衡相符。三份 1.31 的 5000 K 与各自表项相符。
- gc843 为 2.13 自动白色优先实拍。钨丝灯目标取其 3200 K 表项 302/357/806。日光目标通过 5300 K 的 302/525/535 与 5600 K 的 302/545/513 按倒色温插值后取整，约为 302/539/520。机身可每 10 K 设置色温，但这张表没有 5500 K 的直接记录。两组目标均非设为相应 K 值的该机实拍验证。

## 检查范围

`wb322_host.c` 只负责调用原始 C 函数和检查内存边界。Python 以整除余数比较作独立舍入判定，逐字节核对所有结果。真实胶片由现有 EI 表筛选，33 组彩色及 19 款黑白各 6 种滤镜共 147 组。数字风格是否调用该函数由调用者负责，另测帮助函数本身接受的数值编号 1 至 61。

主机测试共 175117 次。覆盖上述 303 组增益在取景与照片两种排列的优先级、禁用状态、非零标记、空指针、有效 G 全区间与上下限、原矩阵越界、校正后最后一项越界、正负半整数、奇数字节对齐、重复调用及固定种子随机压力输入。拒绝时要求全部 20 字节不变。成功时要求绿列、启用标志、填充字节、配置与缓冲区守卫不变。

整数上界考虑奇数 G 的下界按整除计算，最坏 G=65、B=32，Q16 比例为 355281，乘以绝对系数 4096 再加 32768 为 1455263744，低于有符号 32 位上限。147 组对应的量化误差按理想精确实数矩阵评估。0.15% 的单位中性上界只适用于线性且无中间裁切的模型。不能证明机内增益已包含 R/B 偏移、实际预览与照片一致、高光无截断、所有机身色准或机身设置受到锁定。
