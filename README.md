# Darkroom-100

Photo extension for the original Fujifilm GFX100S • Film simulations, virtual rolls and HDR JPEG

**V3.30 · Photo test build · Body firmware 2.13 only**

[上一版 V3.23](https://github.com/YifanZhang828/Darkroom-100/tree/v3.23)　·　[构建与功能](SOURCE.md)　·　[版本测试](main/docs/V330.md)　·　[许可](LICENSE)　·　[来源与致谢](main/NOTICE.md)

Darkroom-100 是为初代 GFX100S 设计的非官方 SD 卡扩展。52 款实物胶片模拟，另有 9 个数字参照。普通拍摄可逐张选片，整卷模式支持 135 和 120，从 645 到 6×17，并可选日期后背。另有 Ultra HDR JPEG、21:9、虚拟定焦和 2× 联动点测光。

**仅通过电脑测试，尚未在相机上验证。** 只适用于初代 GFX100S 官方 2.13。请备份相片及设置并使用单独空卡。扩展存在无法启动、丢失数据、损坏设备及影响保修的风险。不要用于重要拍摄。相机和第三方资源遵循原许可，源码不包含厂商固件或可直接写卡的完整二进制。

## 3.30 · 四款常用片

置顶顺序应用于普通照片的 61 款扩展片种。富士原厂行和原有功能选项仍在它们前面。

| 顺序 | 固定片号 | 胶片 | 建议场景 |
|---|---|---|---|
| 1 | 02 | Kodak Portra 400 | 自然光人像 |
| 2 | 12 | CineStill 800T | 夜间灯光 |
| 3 | 25 | Kodak Tri-X 400 | 黑白街拍 |
| 4 | 06 | Kodak Ektachrome E100 | 日光风景 |

照片菜单、我的菜单、Fn 与 Q 使用同一顺序。原有片号、配方和整卷列表不动。回放增加片名读取保护。读写相撞时会暂时略过标签，后续刷新再读取。V3.23 旧片标签仍可识别。

下载源码或克隆后，用浏览器打开 [常用胶片选择器](release/GFX100S-V3.30-Favourites.html)。可试排、互换位置、打印随身卡。网页选择不修改现有卡包。要改变机内顺序，需在构建前更新本地源码并重新验证。目前没有机内编辑功能。

~~~sh
python3 main/tools/film_order.py
python3 main/tools/film_order.py 2 12 25 6 --apply
~~~

## Testing and compatibility

The four priority films are selected at build time. Film IDs, recipes, the roll picker and movie settings are unchanged. The playback label cache now checks for concurrent updates. Actual playback behaviour while writing to the SD card still needs a camera test.

This is experimental software for the original GFX100S running official firmware 2.13. No physical camera validation has been performed. Back up your data and settings. Do not use it for important work or install it as a firmware update. Hardware damage, data loss and warranty issues are possible. No native 25 MP sensor mode or new video features are included.

For the bilingual menu guide, open [Guide](release/GFX100S-V3.30-Guide.html) locally and select English. Read [build instructions](SOURCE.md) and [upstream notices](main/NOTICE.md). The code is provided under GPL-2.0-only. Vendor firmware and third-party assets remain subject to their own terms.

Photo extension by Y.Zhang. Menu ideas inspired by [Darkroom 9](https://github.com/YifanZhang828/Darkroom-9). No Leica firmware or Darkroom 9 code is bundled.
