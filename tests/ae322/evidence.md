# 测光与刷新证据

## 已确认的 V3.21 扩展行为

以下行号对应 V3.21 原始扩展文本和测试预期，不含实机抓取。C 源码相对 main/payload/src，其他路径相对 main。V3.22 部分文件行号有变化，详见 verify.py 输出的 changedSince321。

|环节|证据位置|能确认的范围|
|---|---|---|
|取景、参考线|pro_live_assist.c 第 428–487、708–731、784–788 行|当前裁切优先，旧 SURROUND 在无新裁切时才绘制。双画面放大区跳过绘制。老式测试裁切框的绘制条件比 JPEG 条件宽，M/S 看到框不能据此断定实际裁切。|
|实际 JPEG|r5_framing.c 第 12–31 行，r5_framing.h 第 6–16 行，r64_crop.c 第 95–115、157–161 行，r64.h 第 146–151 行|正常主照片使用自己的窗口。没有新窗口时，老裁切还要求 L、4:3 等条件。虚拟定焦原生端、全场输出、胶卷和回放转换有专门排除。r64_crop.c 第 185–199 行的下一张窗口和已按快门任务须分开。|
|选档与全景|r64_crop.c 第 18–64 行，r31_prime.inc 第 35–79 行，r64_wide.c 第 25–55 行，r64_roll.c 第 73–78、350–381 行|普通倍率保留记忆值，分辨率变化可暂时限幅。虚拟定焦按裁后面积判门槛。宽幅用实际保留的 JPEG 行段算上下界，单一中心缩放不能覆盖全部画幅。|
|取景亮度|pro_live_assist.c 第 236–280、745–775 行，docs/LIVE_ASSIST.md 第 49–62 行|取景稀疏采样和分区显示读取已处理亮度，受显示、预览和更新节拍限制。8 位影像与曝光预览关闭等状态不足以证明实际 AE 测光。|
|确能影响曝光的全局量|pro_picture.c 第 52–70 行，features.py 第 1512–1515 行，docs/ISP.md 第 49 行，tests/replay_picture.py 第 141–171 行|DR800 的曝光偏移与全局增益补偿已有同光回放，项目文档另记实拍。没有空间位置输入，文档还保留了一个未追踪的下游用途。统一乘系数无法隔离框外强光。|
|统计|pro_stock_3a_pdaf_neon.h 第 58–84 行，同名 .c 第 183–219 行，features.py 第 1530 行|统一增益处理多块数据。时间滤波示例为四通道、256 区、最多 64 帧历史。64 是历史深度，未提供区域排列、有效视场、裁切后重映射或各下游独立归属。不能凭数组长度推定空间权重。|

## 刷新与保护

- pro_message.c 第 184–190 行的 gfx_pro_msg_refresh 请求最近画面重绘。pro_live_assist.c 第 870–875 行的 gfx_pro_assist_refresh 唤起图形线程。二者没有已证实的测光窗口更新契约。
- r64_crop.c 第 239–252 行的普通非零到非零会更新下一张窗口和提示，但不显式调用 gfx_r64_wake。虚拟定焦和普通原生端切换会调用它。r64_roll.c 第 207 行显示它只投递扩展事件。第 883–890 行可见照片设置请求还取决于宽幅、输出、颗粒和 CLARITY 等状态。
- r64_roll.c 第 405–468、794–817、846–854 行包含设置请求、等待工作空闲、按键、拒绝和答复的处理。tests/replay_controls.py 第 808–857 行特意检查半按、全按、拒绝和丢答复。第 937–959 行的首档测试只要求当前设置中 CLARITY 变化。不要把重绘、已请求、已接收和 AE 已取新样本视为同一件事。
- tests/replay_controls.py 第 292–323、337–397 行分别检查档位、切尺寸、拍摄中转动、35mm、胶卷及旧裁切。tests/replay_v31.py 第 202–231、235–298 行检验全场输出和虚拟定焦。tests/replay_wide_view.py 第 771–795 行给出宽幅投影预期。

## 公开对照及仍待证实之处

[GFX100S-LiveCrop 的公开快照](https://github.com/Zane0227/GFX100S-LiveCrop/tree/0f626e8863fdf2b4565fcbb6fdba3de6b1ab265b) 的 [src/patch.py 第 20–22 行和第 38 行](https://github.com/Zane0227/GFX100S-LiveCrop/blob/0f626e8863fdf2b4565fcbb6fdba3de6b1ab265b/src/patch.py#L20-L38) 分开标注网格、共享人脸裁边和测光视场。[src/check_live.py 第 823–860 行](https://github.com/Zane0227/GFX100S-LiveCrop/blob/0f626e8863fdf2b4565fcbb6fdba3de6b1ab265b/src/check_live.py#L823-L860) 对开关刷新和四种视场的窗口字段做软件对照。[本次固定签名比对](README.md#可选的兼容性反例)中四个候选均未匹配，不能直接移用。该对照没有给出只更新测光、保留全幅取景且不改变人脸和白平衡的独立保证，也没有外圈明暗变化下快门或 ISO 的观测。V3.21 的扩展文本未给出覆盖所有档位的已验证自动测光接口。

初代机身手册列出[测光方式](https://fujifilm-dsc.com/en/manual/gfx100s/taking_photo/photometry/)、[AE 与 AF 锁定](https://fujifilm-dsc.com/en/manual/gfx100s/taking_photo/ae-af_lock/)及[按键设置](https://fujifilm-dsc.com/en/manual/gfx100s/menu_setup/button-dial_setting/)。验证时可固定机位、ISO、光圈、曝光补偿和动态范围，在 A 档记录实际快门。固定框内灯光仅改变框外，再交换内外，分别比较原生端、两个相邻非零档和恢复原生端。先排除人脸、点测联动、AE 锁及曝光极限，再单独回归这些路径。比较成片 EXIF 与实际曝光，另查白平衡、对焦点、取景和 JPEG 边界。仅观察叠框、显示亮度和窗口字段都无法独立证明裁内测光。
