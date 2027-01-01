# SPDX-License-Identifier: GPL-2.0-only
"""Check the standalone V3.22 crop-meter worksheet and generated fixtures.

Run python3 -B tests/check_meter_page322.py from main. Full UI checks require
Python Playwright, Pillow and a local Chromium. No server or downloads. Pass
--static for a standard-library-only check of geometry, sources and structure.
No real photograph or firmware is opened. Browser input is the HTML string.
"""
import argparse
import csv
from functools import lru_cache
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import shutil
import struct

MAIN = Path(__file__).resolve().parents[1]
DEFAULT_PAGE = MAIN.parent / "release" / "GFX100S-V3.22-Meter.html"


def require(ok, what):
    if not ok:
        raise AssertionError(what)


class Inspector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.policy = ""
        self.resources = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if "id" in d:
            require(d["id"] not in self.ids, "duplicate ID " + d["id"])
            self.ids.add(d["id"])
        if tag == "meta" and d.get("http-equiv", "").lower() == "content-security-policy":
            self.policy = d["content"]
        for field in ("src", "srcset", "href", "action", "formaction", "poster"):
            if field in d and not d[field].startswith(("data:", "#")):
                self.resources.append((tag, field))
        require(tag not in ("iframe", "object", "embed", "base"), "external frame or object")


def static_checks(html):
    parser = Inspector()
    parser.feed(html)
    parser.close()
    require(not parser.resources and "default-src 'none'" in parser.policy and
            "connect-src 'none'" in parser.policy, "offline policy")
    require(not re.search(r"https?://|fetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|localStorage|"
                          r"indexedDB|sessionStorage|@import|\.innerHTML\b|eval\s*\(", html, re.I), "offline controls")
    require({"chart", "patch", "recordPanel", "projector", "timeA", "timeB", "confirm", "jpg", "save"} <=
            parser.ids, "worksheet IDs")
    require(all(word in html for word in ("AVERAGE", "MULTI", "CENTER WEIGHTED", "SPOT", "AE 锁",
                                          "人脸", "联动", "自动 ISO", "0.40 EV", "0.60 EV",
                                          "不能证明", "1.5%")), "missing protocol notes")
    table = json.loads(re.search(r"const STEPS=(\[[^;]+);", html)[1])
    src = (MAIN / "payload" / "src" / "r64_crop.c").read_text(encoding="utf-8")
    spec = src.split("k_step[] = {", 1)[1].split("};", 1)[0]
    full = int(re.search(r"\bFULL\s*=\s*(\d+)", src)[1])
    expected = [[int(k), int(v) or full] for k, v in re.findall(r"\{\s*(\d+),\s*(\d+)\s*\}", spec)]
    require(full == 11648 and len(table) == 15 and table == expected, "ordinary crop table mismatch")
    require([table[k][0] for k in (12, 13, 14)] == [250, 300, 400], "L/M/S limits")
    require(all(w % 16 == 0 and w*3//4 % 2 == 0 for _, w in table), "aspect quantization")
    print("PASS static: 15 ordinary crop windows match the source, local page and protocol notes.")
    return table


def segment(code, payload):
    return bytes((255, code)) + struct.pack(">H", len(payload)+2) + payload


@lru_cache(maxsize=4)
def constant_frame(w=4000, h=3000):
    """Valid one-component SOF0. Each neutral block contains DC=0 and an EOB."""
    dimensions = struct.pack(">BHHBBBB", 8, h, w, 1, 1, 0x11, 0)
    table = bytes([1] + [0]*16)
    count = ((w+7)//8) * ((h+7)//8)
    require(count % 4 == 0, "integral payload")
    return (segment(219, b"\0"+bytes([1])*64) + segment(192, dimensions) +
            segment(196, b"\0"+table+b"\x10"+table) +
            segment(218, bytes([1, 1, 0, 0, 63, 0])) + bytes(count//4) + b"\xff\xd9")


def fixture(den, *, order="<", iso=400, aperture=56, program=3, meter=1, bias=0, flash=0, focal=45,
            model="GFX100S", width=4000, height=3000, numerator=1, bad="", missing=()):
    """Generate II and MM EXIF offsets independently in Python. No photo inputs."""
    def pack(fmt, *values):
        return struct.pack(order+fmt, *values)

    def entry(tag, kind, count, value):
        return pack("HHI", tag, kind, count) + value

    def short(value):
        return pack("HH", value, 0)

    name = model.encode("ascii")+b"\0"
    fields = [
        (0x829A, 5, (numerator, den)), (0x829D, 5, (aperture, 10)), (0x8822, 3, program),
        (0x8827, 3, iso), (0x9204, 10, (bias, 3)), (0x9207, 3, meter), (0x9209, 3, flash),
        (0x920A, 5, (focal, 1)), (0xA402, 3, 0),
    ]
    fields = [f for f in fields if f[0] not in missing]
    if bad == "double": fields += [fields[0]]
    # TIFF root with Model, Orientation and ExifIFD in either endian order.
    base = 8+2+3*12+4
    off = (base+len(name)+1)//2*2
    root = (pack("H", 3) + entry(0x110, 2, len(name), pack("I", base)) +
            entry(0x112, 3, 1, short(1)) + entry(0x8769, 4, 1, pack("I", off if bad != "ptr" else 0xfffffff0)) +
            pack("I", 0) + name + bytes(off-base-len(name)))
    values = bytearray()
    entries = bytearray()
    for tag, kind, val in fields:
        if kind == 3:
            field = short(val)
        else:
            field = pack("I", off+2+12*len(fields)+4+len(values))
            values += pack("ii" if kind == 10 else "II", *val)
        entries += entry(tag, kind, 0xffffffff if tag == 0x829A and bad == "count" else 1, field)
    tiff = ((b"II" if order == "<" else b"MM")+pack("HI", 42, 8) + root +
            pack("H", len(fields)) + entries + pack("I", 0) + values)
    app = segment(225, b"Exif\0\0"+tiff)
    jpg = (b"\xff\xd8" + segment(225, b"XMP-test") + (app*2 if bad == "duplicate" else app) +
           constant_frame(width, height))
    if bad == "segment": return jpg[:16]
    if bad == "markup": return b"not a JPG"
    if bad == "nocontent": return jpg[:-len(constant_frame(width,height))]
    return jpg


def upload(values):
    return [{"name": f"sample_{i}.jpg", "mimeType": "image/jpeg", "buffer": buffer}
            for i, buffer in enumerate(values)]


def set_series(page, values):
    for n, pair in enumerate(values):
        page.locator("#rail button").nth(n).click()
        page.locator("#timeA").fill(pair[0])
        page.locator("#timeB").fill(pair[1])


def read(page, name):
    return page.locator("#"+name).inner_text()


NORMAL = [("1/60", "1/240"), ("1/125", "1/125"), ("1/125", "1/125"),
          ("1/60", "1/240"), ("1/240", "1/60")]


def check_decisions(p):
    # Pure JS stress here is additional to the interactive navigation tests.
    inputs = [
        (NORMAL, "影响较小", "observation"),
        ([NORMAL[0], NORMAL[0], NORMAL[4], *NORMAL[3:]], "快门缩短", "warning"),
        ([NORMAL[1], *NORMAL[1:4], NORMAL[1]], "缺乏区分力", "warning"),
        ([*NORMAL[:3], NORMAL[1], NORMAL[4]], "内圈响应不足", "warning"),
        ([*NORMAL[:2], ("1/40","1/40"), *NORMAL[3:]], "不稳定", "warning"),
        ([*NORMAL[:4], ("1/480", "1/120")], "不稳定", "warning"),
        ([NORMAL[0], ("1/125","1/175"), ("1/175","1/125"), *NORMAL[3:]], "尚不明确", "warning"),
    ]
    for vals, label, flag in inputs:
        state = p.evaluate("""vals => assess({pairs:vals.map(v=>({v,photo:[null,null]})),
                                               checked:true,index:9,meter:3})""", vals)
        require(label in state[0] and flag == state[2], (label, state))
    for invalid in ("", "1/0", "0/25", "−1", "Infinity", "3/4/5", "1e-2", "100", "1/999999", "1 2", "1x"):
        require(p.evaluate("s=>seconds(s)", invalid) is None, ("invalid shutter", invalid))
    for raw, expected in (("1/125", 1/125), (" 1 ／ 2.5 秒 ", .4), (".008s", .008), ("2.5", 2.5)):
        require(p.evaluate("s=>seconds(s)", raw) == expected, ("valid shutter", raw))
    print("PASS decision controls: repeat drift, reversed pairs, missing signal, insensitive spot and ambiguity.")


def check_layout(p, image, table):
    for width in (375, 900, 1280):
        p.set_viewport_size({"width": width, "height": 814})
        require(p.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), ("horizontal scroll", width))
        for el in ("#timeA", "#timeB", "#show", "#drop", "#zoom", "#meter"):
            box = p.locator(el).bounding_box()
            require(box and box["x"] >= 0 and box["x"]+box["width"] <= width+.1, ("control off-screen", el, box))
    p.set_viewport_size({"width": 1000, "height": 600})
    for i, (_, w) in enumerate(table):
        p.select_option("#zoom", str(i))
        require(str(w) in read(p, "geometry") and str(w*3//4) in read(p, "geometry"), "width label")
        if not i:
            require(p.locator("#measure").is_hidden() and p.locator("#views button").first.is_disabled(), "1x gate")
            continue
        for view, s in ((1, .03), (2, .03), (3, -.03), (4, -.03)):
            p.evaluate("v => selectScene(v)", view)
            outer, patch = p.evaluate("""()=>['chart','patch'].map(id=>{
              const r=document.getElementById(id).getBoundingClientRect();return [r.x,r.y,r.width,r.height]})""")
            require(abs(outer[2]/outer[3]-4/3) < .001, "outer aspect")
            for a in (0, 1):
                require(abs((patch[a]-outer[a])*2+patch[a+2]-outer[a+2]) < .1, ("centered", i, view))
                require(abs(patch[a+2]/outer[a+2]-(w/11648+s)) < .001, ("safe margin", i, view))
    p.select_option("#zoom", "9")
    p.locator("#calibrate").click()
    p.locator("body.projecting").wait_for(state="attached")
    require(p.locator("#chart").get_attribute("data-view")=="0", "alignment")
    p.keyboard.press("Escape")
    p.locator("body.projecting, #projector:fullscreen").wait_for(state="detached")
    p.locator("#show").click()
    p.locator("body.projecting").wait_for(state="attached")
    require(not p.locator("#projector").text_content().strip() and not p.locator("#projector button").count(),
            "text-free full-screen image")
    for view, center, edge in ((1,128,48), (2,128,208), (3,48,128), (4,208,128)):
        p.keyboard.press(str(view))
        screenshot = image.open(io.BytesIO(p.screenshot())).convert("RGB")
        require(screenshot.size == (1000,600), screenshot.size)
        require(screenshot.getpixel((500,300)) == (center,)*3, ("central value", view))
        require(screenshot.getpixel((125,300)) == (edge,)*3, ("ring value", view))
        require(screenshot.getpixel((15,100)) == (22,)*3, ("neutral side bars", view))
        palette = screenshot.getcolors(maxcolors=4)
        require(palette and {c for _,c in palette}=={(center,)*3,(edge,)*3,(22,)*3}, ("unwanted overlay", view))
    p.emulate_media(forced_colors="active", color_scheme="dark")
    try:
        colors = image.open(io.BytesIO(p.screenshot())).convert("RGB").getcolors(maxcolors=4)
        require(colors and {c for _,c in colors}=={(208,)*3,(128,)*3,(22,)*3}, "OS contrast override")
    finally:
        p.emulate_media(forced_colors="none", color_scheme="light")
    p.keyboard.press("Space")
    require(p.get_attribute("#chart", "data-view")=="3", "pair toggle")
    p.keyboard.press("ArrowLeft")
    require(p.get_attribute("#chart", "data-view")=="2", "back")
    p.keyboard.press("PageDown")
    require(p.get_attribute("#chart", "data-view")=="3", "advance")
    p.mouse.click(500,300)
    p.locator("body.projecting, #projector:fullscreen").wait_for(state="detached")
    # Where the Fullscreen API is absent, CSS still needs to fill the viewport.
    p.evaluate("document.getElementById('projector').requestFullscreen=undefined")
    p.set_viewport_size({"width":375,"height":812})
    p.locator("#show").click()
    rect = p.locator("#chart").bounding_box()
    require(abs(rect["width"]-375)<.1 and abs(rect["height"]-281.25)<.1 and abs(rect["y"]-265.375)<.1, rect)
    p.mouse.click(350,400)
    require(p.get_attribute("#chart","data-view")=="4", "touch paging")
    p.keyboard.press("Escape")
    p.locator("body.projecting").wait_for(state="detached")
    print("PASS 375 / 900 / 1280 layouts, 15 templates, 4 pure full-screen patterns, keyboard and CSS fallback.")


def check_measurement(p):
    p.select_option("#meter","1")
    p.select_option("#zoom","9")
    p.fill("#timeA","1/60");p.fill("#timeB","1/0")
    require(read(p,"delta")=="— EV" and p.get_attribute("#timeB","aria-invalid")=="true", "invalid input")
    p.fill("#timeB","1/240")
    require(read(p,"delta")=="−2.00 EV","outer difference")
    p.click("#next")
    require("机身 2.00×" in read(p,"runTitle"), "camera-only zoom")
    p.select_option("#meter","2")
    require(p.input_value("#timeA")=="" and "中央" in read(p,"modeHint"),"meter isolation")
    p.select_option("#meter","5")
    require("多重" in read(p,"modeHint"),"multi instructions")
    p.select_option("#meter","3")
    require("2%" in read(p,"modeHint"),"spot sensitivity")
    p.select_option("#meter","1")
    p.locator("#rail button").first.click()
    require(p.input_value("#timeA")=="1/60","meter restore")
    p.select_option("#zoom","10")
    require(p.input_value("#timeA")=="","zoom isolation")
    p.select_option("#zoom","9")
    set_series(p,NORMAL)
    require("机身 1×" in read(p,"runTitle") and "外亮" in read(p,"labA"),"reverse sequence")
    require(read(p,"delta")=="−2.00 EV" and "核对" in read(p,"verdict"),"manual confirmation")
    p.check("#confirm")
    require("影响较小" in read(p,"verdict"), "controlled series")
    with p.expect_download() as download:
        p.click("#save")
    path = download.value.path()
    entries = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    require(len(entries)==6 and len(entries[0])==13 and entries[-1][10]=="-2.0000", "export order")
    require(all(len(row)==13 for row in entries),"export width")
    p.click("#swap")
    require(read(p,"delta")=="+2.00 EV" and not p.is_checked("#confirm"),"swap and clear consent")
    p.click("#clearPair")
    require(p.is_hidden("#confirmRow") and read(p,"count")=="4 / 5 对","clear incomplete pair")
    print("PASS manual inputs, five-pair capture order, mode/zoom isolation, consent and CSV.")


def check_photos(p, image):
    p.select_option("#zoom","8")
    little, big = fixture(60), fixture(240,order=">")
    for data in (little,big):
        with image.open(io.BytesIO(data)) as im:
            require(im.format=="JPEG" and im.size==(4000,3000),"synthetic JPEG")
            require(im.getpixel((3,3))==128,"valid neutral JPEG payload")
    p.set_input_files("#jpg",upload([little,big]))
    p.locator("#alert").filter(has_text="填入").wait_for()
    require(read(p,"delta")=="−2.00 EV" and "ISO 400" in read(p,"nameA"),"II/MM exposure")
    require("sample_0.jpg" in read(p,"nameA"), "file order")
    p.click("#swap")
    require("sample_1.jpg" in read(p,"nameA") and read(p,"delta")=="+2.00 EV","swapped EXIF")
    # Use an in-memory file drop. The malicious-looking literal is only a local file name.
    from base64 import b64encode
    p.evaluate("""data=>{
      const files=new DataTransfer();
      data.forEach((s,i)=>files.items.add(new File([Uint8Array.from(atob(s),c=>c.charCodeAt(0))],
         i ? 'two.jpg':'<b>one</b>.jpg',{type:'image/jpeg'})));
      document.getElementById('drop').dispatchEvent(new DragEvent('drop',{dataTransfer:files,bubbles:true,cancelable:true}));
    }""",[b64encode(v).decode("ascii") for v in (little,big)])
    p.locator("#nameA").filter(has_text="one").wait_for()
    require(not p.locator("#nameA b").count() and read(p,"delta")=="−2.00 EV", "drag and literal names")
    cases=[
        ({"iso":800},"ISO"), ({"aperture":80},"光圈"), ({"program":1},"光圈优先"),
        ({"meter":5},"测光"), ({"bias":-1},"补偿"), ({"flash":1},"闪光"),
        ({"focal":80},"焦距"), ({"model":"GFX100S II"},"型号"), ({"width":4000,"height":2248},"4:3"),
        ({"missing":(0x829a,)},"曝光时间"), ({"numerator":0},"曝光时间"),
        ({"bad":"ptr"},"EXIF"), ({"bad":"count"},"EXIF"), ({"bad":"double"},"重复"),
        ({"bad":"duplicate"},"多个"), ({"bad":"segment"},"照片头"),
        ({"bad":"markup"},"JPG"), ({"bad":"nocontent"},"EXIF")
    ]
    for params,error in cases:
        p.evaluate("document.querySelector('#alert').textContent=''")
        p.set_input_files("#jpg",upload([little,fixture(240,**params)]))
        p.locator("#alert").filter(has_text="未替换").wait_for()
        require(error in read(p,"alert") and read(p,"delta")=="−2.00 EV",(params,read(p,"alert")))
    p.set_input_files("#jpg",upload([little]))
    p.locator("#alert").filter(has_text="同时选择").wait_for()
    p.set_input_files("#jpg",upload([little,fixture(0)]))
    p.locator("#alert").filter(has_text="分母").wait_for()
    p.click("#next")
    p.set_input_files("#jpg",upload([fixture(125,iso=800),fixture(125,iso=800)]))
    p.locator("#alert").filter(has_text="填入").wait_for()
    require("ISO" in read(p,"interpret") and p.is_hidden("#confirmRow"),"between-pair ISO check")
    # 4x requires S output. A correct M file must not be confused with a matching crop.
    p.select_option("#zoom","14")
    med=fixture(100,width=8256,height=6192)
    p.set_input_files("#jpg",upload([med,med]))
    p.locator("#alert").filter(has_text="不支持待测倍率").wait_for()
    require(read(p,"count")=="0 / 5 对","size guard")
    p.set_input_files("#jpg",upload([fixture(100,missing=(0x8822,0x9207)),fixture(50)]))
    p.locator("#alert").filter(has_text="手工核对").wait_for()
    require(read(p,"delta")=="+1.00 EV","partial metadata notice")
    print("PASS synthetic JPEG: both byte orders, drag/drop, unsafe label, control conflicts, missing and malformed fields.")


def browser_checks(html, table, browser):
    try:
        from PIL import Image
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SystemExit("Full UI checks need local Python Playwright and Pillow. For static only, pass --static.") from e
    executable = browser or shutil.which("chromium") or shutil.which("google-chrome")
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=executable,headless=True,
                               args=["--disable-background-networking"])
        try:
            context=b.new_context(offline=True,accept_downloads=True,device_scale_factor=1)
            attempted, errors = [], []
            context.route("**/*",lambda r:(attempted.append(r.request.url),r.abort()))
            p=context.new_page()
            p.set_default_timeout(5000)
            p.on("pageerror",lambda e:errors.append(str(e)))
            p.on("console",lambda e:errors.append(e.text) if e.type=="error" else None)
            p.set_content(html)
            check_decisions(p)
            check_layout(p,Image,table)
            check_measurement(p)
            check_photos(p,Image)
            require(p.evaluate("document.documentElement.scrollWidth<=375"),"small viewport overflow")
            require(not attempted and not errors,(attempted,errors))
            print("PASS browser offline; zero outgoing requests and no script errors. No camera or hardware tested.")
        finally:
            b.close()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--page",type=Path,default=DEFAULT_PAGE)
    ap.add_argument("--static",action="store_true")
    ap.add_argument("--browser",help="optional local Chromium executable")
    args=ap.parse_args()
    html=args.page.read_text(encoding="utf-8")
    table=static_checks(html)
    if not args.static:
        browser_checks(html,table,args.browser)


if __name__=="__main__":
    main()
