# 初代 GFX100S 裁内测光的公开接口交叉核查

**尚未发现一种已有公开接口，能让 2.13 的四种测光都接受新的裁切边界，并确认实际曝光随之改变。** 本页只核对公开文档、开源代码和已经发表的设备属性记录。固定参考签名的独立比对见[兼容性反例](README.md#可选的兼容性反例)。

## 原机确认的联动

富士[英文 AF/MF 菜单](https://fujifilm-dsc.com/en/manual/gfx100s/menu_shooting/af_mf_setting/)的 INTERLOCK SPOT AE & FOCUS AREA 与[日文对应项](https://fujifilm-dsc.com/ja/manual/gfx100s/menu_shooting/af_mf_setting/)「測光&フォーカスエリア連動」都明确说明，选 MULTI **或** SPOT 且开启联动时，测光跟随当前对焦框位置。只看菜单名容易漏掉 MULTI。联动改变的是对焦框位置的作用，未给出重设整张照片测光范围的功能。

[测光说明](https://fujifilm-dsc.com/en/manual/gfx100s/taking_photo/photometry/)还指出，所选测光模式在人脸和眼部检测关闭时才生效。四种模式不能共用一个未经标定的均值替代。

|方式|按裁切构图工作时仍须验证的行为|
|---|---|
|MULTI|颜色、亮度分布、构图和可选对焦框联动是否都以裁内为准。|
|CENTER WEIGHTED|中心位置、周边权重和总权重归一化是否按新画面重算。|
|AVERAGE|平均值覆盖整个有效构图，框外不应计入分母。|
|SPOT|说明书约定的 2% 面积基准和焦框位置需一起确认。对焦点落在裁外时的处理没有公开契约。|

[35mm FORMAT MODE](https://fujifilm-dsc.com/en/manual/gfx100s/menu_shooting/shooting_setting/)有固定画角，直接影响取景和照片。它没有说明如何为任意倍率或非居中的宽幅设置独立测光边界。

## 看似可用的属性

- [libgphoto2 初代机身记录](https://github.com/gphoto/libgphoto2/blob/303aa8e991d3e99e89b329206d9247918ebcdf0d/camlibs/ptp2/cameras/fuji-gfx-100s.txt#L1-L3)第 2–3、66、130–133、250、252 行。**此处固件是 1.10**。记录列出四种测光模式、两态焦框联动和离散裁切模式。名字最接近的 CenterPhotometryRange 和 PhotometryLevel1/2/3 全部查询失败。[同版库的返回状态定义](https://github.com/gphoto/libgphoto2/blob/303aa8e991d3e99e89b329206d9247918ebcdf0d/camlibs/ptp2/ptp.h#L1172)说明该次设备报告不支持这些属性。[X-T4 2.01 记录](https://github.com/gphoto/libgphoto2/blob/303aa8e991d3e99e89b329206d9247918ebcdf0d/camlibs/ptp2/cameras/fuji-xt4.txt#L118-L121)相同。上述记录不能证明 2.13 一定不支持。
- [OpenFugaku 的跨机型属性表](https://github.com/openfugaku/openfugaku-tools/blob/2bcc656749ed4bc221f04d910dc2da6b3876d8d6/crates/fuji-ptp/src/controls.rs#L1-L55)列出 CenterMeteringRange。该表明确是跨机型目录，不能证明当前机身支持。其[初代 2.13 记录](https://github.com/openfugaku/openfugaku-tools/blob/2bcc656749ed4bc221f04d910dc2da6b3876d8d6/crates/fuji-ptp/BANK_REPORTS.md#L1-L21)针对自定义设置库，未提供实时测光边界及曝光反应。
- [FujiKit 的联机属性](https://github.com/maam00/fujikit/blob/106c8233746a91e3d9be3f7bd3c3777ecacd5269/Sources/FujiKit/LiveProps.swift#L142)与[同文件的四种模式](https://github.com/maam00/fujikit/blob/106c8233746a91e3d9be3f7bd3c3777ecacd5269/Sources/FujiKit/LiveProps.swift#L719-L728)提供模式枚举。联机更改模式、补偿或曝光锁，不能证明可以重映射原厂四种空间测光。
- [GFX100S-LiveCrop 的公开回放](https://github.com/Zane0227/GFX100S-LiveCrop/blob/0f626e8863fdf2b4565fcbb6fdba3de6b1ab265b/src/check_live.py#L823-L860)将实时缩放、刷新和窗口字段合并测试。未见逐模式的光照对照，不能从字段变化推定四类测光已采用裁内统计。其适配性须独立核对。
- [上游照片扩展的 DR800](https://github.com/YutingXu/GFX100SFirmwarePatch/blob/eb4f15e216a5b273f7ce2d41145ba94cdf9c2a9c/docs/ISP.md#L49)有全局曝光增益的记录。这条路径不携带裁切空间信息。已经处理的预览亮度也无法还原矩阵测光采用的颜色和空间特征。

## 全局补偿缺少的信息

取 2×、4:3 的中心裁切，保留面积恰好四分之一。设线性亮度单位任意，场景甲的框内和框外分别为 1、2，场景乙分别为 4、1。两者全场平均都等于 1.75，框内平均却相差 2 EV。只根据全场平均和裁切倍率给统一补偿，会给这两张照片同一结果。这个反例仅说明全局测光量的信息不足，未假定机身 MULTI 算法的细节。

## 还差什么

需要能在这版机身独立更新测光范围的已验证调用，或能够确认区域坐标、取样时间、权重与消费者的逐区统计接口。随后要对比原生端、连续两个非零档和恢复原生端，在四种测光中分别仅改变框内或仅改变框外照明。保留锁定、眼部优先和对焦联动的单独对照。只校验叠框或像素坐标不足以证明自动曝光有效。
