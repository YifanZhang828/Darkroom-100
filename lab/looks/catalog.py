# SPDX-License-Identifier: GPL-2.0-only
"""R6.1 look book. Unique ordered IDs, on-camera labels and original colour designs.
Each row: id | stock or inspiration | menu name | English name | notes ZH | note EN |
occasion ZH | occasion EN | paper, text and stripe colours in sRGB.
The three GR effects are separate from the two GR film looks.
"""
from pathlib import Path
import json
records="""HN|Hasselblad Natural Colour|Hasselblad Natural Colour|Hasselblad Natural Colour|窗边人像 肤色自然|Natural tones|适合白衬衫与柔光|Daylight faces|202E3D F0F1EB D2B373
P4|Kodak Portra 400|Kodak Portra 400|Kodak Portra 400|逆光人像 肤色暖润|Peach skin|适合婚礼与白纱|Backlit faces|F1CEA1 392237 B44946
4H|Fujifilm PRO 400H|Fujifilm PRO 400H|Fujifilm PRO 400H|树荫人像 浅绿清透|Airy greens|适合花园与白裙|Open shade|C8E4D5 183D36 439878
K6|Kodak Kodachrome 64|Kodak Kodachrome 64|Kodak Kodachrome 64|晴天街景 红蓝浓郁|Rich warm reds|侧光拍红色招牌|Red signs|F0BF44 461E19 C43A26
V3|Kodak VISION3 250D 5207 + 2383|Kodak VISION3 250D|Kodak VISION3 250D|日光街头 青影暖光|Daylight print|适合明暗交界处|Daylight streets|213B3D F5E7CB D7883F
E0|Kodak Ektachrome E100|Kodak Ektachrome E100|Kodak Ektachrome E100|晴空雪景 蓝白清透|Clean blues|拍云层时保留亮部|Sky and snow|14345B F8F5E7 6599CC
N6|Fujifilm NATURA 1600|Fujifilm NATURA 1600|Fujifilm NATURA 1600|黄昏人像 灯色通透|Ambient light|天黑前拍街灯|Dusk portraits|1F433C E4EDD2 95B98D
GN|Ricoh GR Negative Film|Ricoh GR Negative Film|Ricoh GR Negative Film|阴天街拍 暖色轻柔|Muted greens|适合旧墙与绿叶|Cloudy streets|DACDB0 343D2F B27852
GP|Ricoh GR Positive Film|Ricoh GR Positive Film|Ricoh GR Positive Film|晴日海边 蓝调浓郁|Bold color|适合彩色街景|Bright sun|162F44 F4E7CB D64C39
CG|Ricoh GR Cinema (Green)|Ricoh GR Cinema (Green)|Ricoh GR Cinema (Green)|傍晚街角 暗部偏绿|Green shadows|适合树影下的店面|Streets at dusk|214540 E0EBCA 7BAF76
CY|Ricoh GR Cinema (Yellow)|Ricoh GR Cinema (Yellow)|Ricoh GR Cinema (Yellow)|夕阳街景 亮部金黄|Amber daylight|适合斜阳下的老街|Late afternoon|F5CE77 432D13 C0782E
8T|CineStill 800T|CineStill 800T|CineStill 800T|雨夜霓虹 冷暖分明|Cool night reds|拍湿路上的灯影|Neon at night|14243F FBF2DD C64742
G2|Kodak Gold 200|Kodak Gold 200|Kodak Gold 200|午后街景 暖黄明快|Golden sunlight|适合旅行随拍|Afternoon light|F3C338 4A2A18 E36D29
E1|Kodak Ektar 100|Kodak Ektar 100|Kodak Ektar 100|花卉山水 色彩鲜明|Vivid primaries|适合红花与绿叶|Bold landscapes|9B2430 FFF0D9 EDA84A
M9|Leica M9 CCD|Leica M9 CCD|Leica M9 CCD|侧光街拍 红暖蓝深|Blue and crimson|适合蓝窗与砖墙|Urban color|231F26 F7EADD B72E37
IQ|Phase One IQ4|Phase One IQ4|Phase One IQ4|棚拍静物 亮部细腻|Studio whites|适合白瓷与织物|Studio objects|20304B F4F5F5 80AFC5
5D|Kodak VISION3 50D 5203|Kodak VISION3 50D|Kodak VISION3 50D|海岸建筑 蓝绿清亮|Crisp daylight|晴天拍浅色外墙|Sunlit coast|F9D480 292E35 438890
2T|Kodak VISION3 200T 5213|Kodak VISION3 200T|Kodak VISION3 200T|灯下人像 肤色柔暖|Warm interiors|适合餐桌与烛光|Indoor faces|57342D FCE9CA D88240
5T|Kodak VISION3 500T 5219|Kodak VISION3 500T|Kodak VISION3 500T|夜景人像 暗部微蓝|Cool shadows|借路灯拍侧脸|Night portraits|203344 E9ECE8 6C9EA9
47|Eastman Color Negative II 5247|Eastman Color Neg. II 5247|Eastman Color Neg. II 5247|旧街木屋 棕红温厚|Amber and olive|5247 拍旧木门|5247 woodwork|783E26 F8E2C1 D5A551
EX|Eastman EXR 100T 5248|Eastman EXR 100T|Eastman EXR 100T|棚拍人像 红色扎实|Clear warm reds|适合红衣与白布|Studio light|4B2534 F7E7D4 D38A60
LT|Kodak VISION 320T 5277|Kodak VISION 320T|Kodak VISION 320T|雾中人像 反差柔和|Low contrast|适合窗纱与晨雾|Soft window|DAC9B9 3C3330 98887A
F5|Fujifilm ETERNA 500 8573|Fujifilm ETERNA 500|Fujifilm ETERNA 500|阴天人像 青灰柔和|Soft cool tones|适合窗边的侧脸|Overcast faces|244C49 E4EEE5 8FB29F
FV|Fujifilm ETERNA Vivid 500 8547|Fujifilm ETERNA Vivid 500|Fujifilm ETERNA Vivid 500|雨后街景 蓝绿浓郁|Deep rich color|拍彩灯与地面倒影|Color at night|0D3731 FCF5DE CE5945
TX|Kodak Tri-X 400|Kodak Tri-X 400|Kodak Tri-X 400|街头人像 黑白硬朗|Dense midtones|用侧光勾出轮廓|Street portraits|222220 EEE6D4 DDB349
MH|Ricoh GR Hi-Contrast B&W|Ricoh GR Hi-Contrast B&W|Ricoh GR Hi-Contrast B&W|强光剪影 黑白分明|Hard contrast|适合逆光下的行人|Silhouettes|111111 FFFFFF 777777
H5|Ilford HP5 Plus|Ilford HP5 Plus|Ilford HP5 Plus|阴天纪实 暗部细腻|Open shadows|适合室内自然光|Soft overcast|303532 F0F1EB 8AA18C
D1|Ilford Delta 100 Professional|Ilford Delta 100|Ilford Delta 100|建筑静物 灰阶清晰|Brilliant grays|适合石材与金属|Architecture|E0E6E9 172734 5E8099
XS|Ilford XP2 Super · Soft|Ilford XP2 Super|Ilford XP2 Super|柔光人像 浅灰细腻|Soft highlights|适合白衣与薄雾|Mist and faces|DED8CD 2F3030 9F8776
MM|Leica M Monochrom|Leica M Monochrom|Leica M Monochrom|侧光人像 中灰扎实|Deep clean gray|以石墙衬托侧脸|Stone textures|222428 ECECEC 85888C
O8|Ilford Ortho Plus 80|Ilford Ortho Plus 80|Ilford Ortho Plus 80|砖墙街景 红暗蓝亮|Dark reds|适合红砖与蓝窗|Brick and blue|162A3B E1ECEE 6F9AB5
SF|Ilford SFX 200 + Red|Ilford SFX 200|Ilford SFX 200|蓝天白云 红亮蓝暗|Red filter|适合云层与红瓦|Deep skies|391D21 F6E9E1 B14A43"""
import emulsions31
LABELS=[row.split('|') for row in records.splitlines()]+emulsions31.LABELS
assert len(LABELS)==len({r[0] for r in LABELS})==61
assert all(len(r)==9 and len(r[0])==2 and r[3]==r[2] and r[2].isascii() and len(r[3])<=32 and len(r[4])==9 and len(r[6])<=9 and max(len(r[5]),len(r[7]))<=16 for r in LABELS)
cal=json.loads(Path(__file__).with_name('anchors.json').read_text())
TONE_X=tuple(cal['percent'])
HN_X=tuple(cal['hn']['x'])
HN_Y=tuple(cal['hn']['R6'])
# Local dye response for portrait-like colours: saturation in percent,
# hue in degrees at mid grey, exposure slope in degrees, strong-colour
# shoulder in percent. All weights approach zero on the grey axis.
PORTRAIT={
'HN':(), 'P4':(5,-2,-5,3), '4H':(9,-1,-3,1), 'K6':(-39,1,-11,13),
'V3':(-10,0,-8,5), 'E0':(-8,2,-3,9), 'N6':(10,-1,-5,2),
'GN':(8,1,-5,1), 'GP':(-12,3,-2,9), 'CG':(8,-4,11,2), 'CY':(-11,-6,-7,3),
'8T':(10,16,-21,7), 'G2':(-25,-4,-9,9), 'E1':(-19,6,-4,14),
'M9':(-13,6,-5,9), 'IQ':(5,0,1,2), '5D':(-5,-1,-5,6),
'2T':(-1,-1,-7,4), '5T':(13,3,-9,5), '47':(-14,-5,-4,6),
'EX':(-11,3,-4,7), 'LT':(13,-1,-5,0), 'F5':(11,-1,0,2), 'FV':(-12,2,-4,8)}

# Individual, optically conservative print adjustments for R6.1. Units 1/255.
# Applied only to the twelve existing neutral-axis print anchors. Keep the same
# independent per-channel crossover, colour tables, matrix and monochrome filters.
#              7    12   18   25   35 46.31  58   68   76   85   93  97 (%)
LIGHTER={
    'K6':( 6.0,10.1,12.0,12.4,10.7,7.3, 3.2, 0.0,-2.4,-4.1,-3.1,-2.0),
    'V3':( 3.6, 5.6, 7.5, 7.6, 6.5,4.3, 2.6, 1.1, 0.2,-1.0,-0.7,-0.3),
    'GP':( 5.2, 8.0,10.7,11.7,11.7,11., 8.6, 5.0, 0.6,-3.2,-2.6,-1.0),
    'CG':( 2.2, 3.8, 5.6, 6.0, 5.6,3.9, 2.1, 0.5,-0.3,-0.6,-0.4,-0.2),
    'CY':( 4.7, 8.9,13.4,16.1,16.0,14., 9.3, 4.5, 0.4,-3.0,-2.6,-1.3),
    'E1':( 3.8, 6.6, 8.5, 8.6, 7.0,4.9, 2.4,-0.5,-2.4,-3.3,-2.4,-1.0),
    'M9':( 4.9, 7.2, 8.9, 9.6, 9.9,9.1, 7.1, 4.6, 2.2,-0.4,-1.0,-0.6),
    '47':( 3.4, 5.2, 6.7, 7.5, 7.7,6.5, 4.5, 2.7, 1.3, 0.1,-0.4,-0.3),
    'FV':( 3.3, 5.7, 7.3, 7.2, 5.9,4.3, 2.4, 0.3,-1.6,-2.5,-1.8,-0.9),
    'TX':( 4.4, 7.5, 9.5, 9.8, 7.5,3.9, 0.2,-2.6,-4.3,-4.1,-3.1,-1.4),
    'MH':( 5.5,10.0,15.8,21.4,25.5,16.,-9.5,-17.,-13.,-9.8,-5.6,-2.6),
    'D1':( 2.3, 4.1, 6.1, 6.5, 6.7,6.0, 3.1, 0.1,-2.8,-4.5,-3.4,-1.8),
    'MM':( 4.6, 7.4, 9.4,10.3,11.1,11., 9.8, 7.2, 4.2, 1.5,-0.3,-0.4),
    'O8':( 3.1, 5.1, 6.9, 7.3, 6.4,5.4, 3.1, 1.2,-0.5,-1.7,-1.2,-0.6),
    'SF':( 5.7, 9.7,12.8,13.4,12.8,10., 6.3, 2.2,-0.8,-3.2,-2.5,-1.2),
}

PORTRAIT.update(emulsions31.PORTRAITS)

def build(Look):
    result=[]
    def add(code,y,tint=(),gain=(),turn=(),density=1.,mix=(),protect=0.,dye=(),light=(),bw=()):
        key,title,zh,short,zh2,desc,tip,en,colors=LABELS[len(result)]
        assert key==code
        # Combine measured family residuals and authored print aims offline.
        ref=cal['anchors'].get(code,{})
        def blend(base,prop):
            return tuple(round(a+b,5) for a,b in zip(base,ref.get(prop,[0]*len(base)),strict=True))
        y=blend(y,'tone')
        if code in LIGHTER:
            y=tuple(a+d/2.55 for a,d in zip(y,LIGHTER[code],strict=True))
            assert all(b>a for a,b in zip((0.,*y),(*y,100.)))
        gain=blend(gain,'gain')
        turn=blend(turn,'turn')
        if code!='HN':assert len(y)==12
        if bw:assert len(bw)==3 and abs(sum(bw)-1.)<1e-8
        elif code!='HN':assert len(tint)==3 and len(gain)==len(turn)==7 and len(dye)==4 and len(light)==7
        assert len(mix)==6
        result.append(Look(code,title,zh,(desc,en),tuple(zh2.split()),*colors.split(),
                      y,tint,gain,turn,density,mix,bw,protect,dye,light,PORTRAIT.get(code,())))
    # 01. Separate D50 transform, neutral fitting in actual knot coordinates.
    add('HN',(),mix=(13,-9,8,7,-8,11))
    # Tone at the twelve percentage anchors. Then low/mid/high channel offsets,
    # R,O,Y,G,C,B,M dye gains and rotations, chroma, CCM deltas, skin priority,
    # saturation by exposure and hue drift, and selective colour lightening.
    add('P4',(7.9,13.7,20.4,28.4,39.1,50.2,61.8,71.2,77.9,85.4,92.0,95.8),
        ((-1.7,1.3,3.8),(7.6,1.34,-5.35),(4.8,2.1,-3.1)),
        (1.042,1.043,.915,.825,.873,.904,.948),(3.2,1.2,-4.8,5.4,-3,-4,2.7),
        .952,(20,-6,9,9,-10,24),.76,(-8,3,-14,2),(-1,5,2,2,0,-3,-1))
    add('4H',(7.25,13.4,20.15,28.9,40.3,52.6,64.6,73.7,80.9,87.9,93.7,96.8),
        ((-4.3,1.3,4.1),(-2.7,3.1,.6),(2.3,2.1,.2)),
        (.979,.988,.853,1.017,1.025,.892,.987),(-3.4,-2.8,10.7,15,-3,-8,-4),
        .908,(24,-13,19,10,-19,26),.80,(-5,3,-11,-2),(1,4,5,7,4,-2,2))
    add('K6',(2.25,5.35,10.75,17.9,29.45,44.85,60.6,74.1,83.9,91.1,96.0,98.15),
        ((-.5,-.4,4.6),(6.5,1.1,-5.5),(4.1,2.6,-4.8)),
        (1.308,1.093,1.145,.863,.934,1.171,1.044),(2.3,1.6,-9.2,-11.5,8,4,7.5),
        1.018,(-20,5,-9,-6,10,-17),.32,(5,4,-9,3),(-4,1,2,-5,-3,-8,-4))
    add('V3',(3.06,6.44,11.61,18.64,30.27,45.18,59.07,70.24,78.6,86.29,92.31,95.93),
        ((-11.73,3.88,8.6),(3.69,2.4,-3.87),(7.85,3.49,-5.8)),
        (1.115,1.058,.911,.821,1.072,.954,.892),(4,2.4,-9.7,13.2,6.6,-9.1,4.8),
        .971,(-11,9,7,4,7,-5),.69,(-4,5,-11,4),(-2,4,1,-5,-2,-5,-3))
    add('E0',(4.45,8.98,15.77,23.64,34.8,48.65,62.56,74.5,82.91,90.56,95.72,98.02),
        ((-2.2,-.45,4.3),(-3.35,.3,3.),(.42,.16,.70)),
        (1.062,1.011,1.062,1.101,1.158,1.215,1.031),(.2,-1.4,4.2,-4.6,1.4,4.9,-3.9),
        1.042,(-10,4,-5,-2,8,-13),.43,(-2,3,-8,-1),(-2,1,3,-1,0,-4,-1))
    add('N6',(11.2,18.7,26.2,34.0,44.6,56.6,67.6,75.4,81.94,88.4,93.64,96.62),
        ((-6.45,3.7,7.85),(6.4,2.6,-.9),(6.8,2.3,-2.7)),
        (1.065,1.025,.892,.889,.999,.953,.998),(1.7,2.6,-6.9,11.4,-7.2,-6.4,-1.6),
        .949,(14,-10,13,8,-3,12),.61,(-12,5,-7,-4),(1,4,1,2,5,3,2))
    add('GN',(7.27, 12.93, 19.34, 26.46, 37.39, 49.45, 61.68, 70.88, 77.61, 85.21, 91.94, 95.85),
        ((-1.48, 0.56, 1.22), (2.3, 0.88, -1.18), (1.04, 0.44, 2.52)),
        (1.1275, 1.0039, 0.647, 0.892, 1.075, 0.7853, 0.9466),(9.5558, 1.175, -5.06, 17.32, -0.44, -4.5458, 10.2517),
        0.892,(24, -12, 18, 14, -14, 32),0.39,(-9, 2, -9, 2),(11, 4, 0, -7, 4, 6, 3))
    add('GP',(3.84, 7.14, 11.54, 17.68, 27.28, 40.82, 55.03, 67.33, 78.87, 88.55, 94.99, 97.65),
        ((-3.58, 0.92, 2.93), (0.56, 0.27, -0.43), (2.69, 0.25, -0.84)),
        (1.0508, 0.9929, 0.862, 0.918, 1.035, 0.946, 0.9995),(1.8676, 0.4457, -6.4968, 16.0148, 6.2198, -10.8385, 10.2932),
        1.038,(-18, 10, -9, -7, 11, -17),0.42,(1, 5, -6, -3),(-11, 2, 1, 0, -9, -10, -8))
    # The dark green crossover is deliberately absent from the highlight layer.
    add('CG',(5.73, 8.29, 12.79, 19.31, 31.34, 45.88, 59.93, 70.33, 77.91, 85.28, 92.3, 96.25),
        ((-6.17, 4.46, 1.25), (-1.74, 2.06, 0.83), (5.37, -0.54, 5.13)),
        (0.856, 0.942, 0.684, 0.833, 1.002, 0.718, 0.784),(0.3, 0.58, -3.07, 14.05, -4.04, -18.53, 2.1),
        0.915,(18, -8, 12, 5, -20, 18),0.62,(-4, 4, -11, 5),(-14, 3, -7, -3, 8, 1, -8))
    add('CY',(5.27, 6.99, 9.57, 13.96, 24.52, 39.62, 55.36, 68.47, 79.35, 87.72, 94.29, 97.41),
        ((-0.67, 0.03, -0.61), (2.12, 2.18, -0.83), (6.98, 6.23, -13.98)),
        (0.9284, 0.9904, 0.9661, 0.787, 0.943, 0.7523, 0.9174),(1.1822, 0.9206, -3.6222, -10.9806, -1.569, -3.4351, 8.3912),
        0.897,(20, -12, 11, 8, -12, 22),0.55,(-6, 4, -9, -4),(-5, 3, -2, -6, 0, -6, -5))
    add('8T',(7.7,13.3,19.5,26.1,35.7,47.9,59.8,70.14,78.11,85.65,91.9,95.86),
        ((-12.7,2.1,12.6),(-6.1,.1,7.5),(9.1,1.7,-7.4)),
        (1.208,1.076,.893,.823,1.16,1.116,1.067),(-4.1,-4.7,-10.3,13.5,3.6,-9.3,3.5),
        1.003,(-13,6,-7,8,10,-16),.46,(4,2,-12,6),(5,2,-2,-5,1,-3,3))
    add('G2',(5.67,10.23,16.31,23.61,34.97,48.89,62.31,73.14,81.92,89.06,95.04,97.89),
        ((2.4,-.4,-5.7),(11.0,3.9,-12.8),(5.7,2.3,-6.1)),
        (1.155,1.11,1.181,.951,.941,1.099,.964),(3.7,2.8,-7.6,-13.2,3.4,-4.6,4.5),
        1.018,(-8,4,-6,1,8,-8),.50,(-5,4,-10,2),(-1,3,6,-3,-2,-4,-1))
    add('E1',(3.52,7.48,13.36,20.88,31.88,45.99,60.71,73.12,82.58,90.48,95.96,98.15),
        ((-3.2,-.7,5.25),(2.6,-.7,-1.2),(1.25,.60,.62)),
        (1.293,1.079,1.154,1.175,1.163,1.285,1.167),(-4.7,.2,1.5,9.4,6.3,4.3,5.1),
        1.029,(-23,9,-12,-7,16,-25),.47,(2,4,-9,-2),(-4,0,4,-3,-2,-6,-1))
    add('M9',(3.32,7.69,13.9,21.03,30.99,43.48,55.52,66.8,76.56,86.74,94.53,97.41),
        ((1.25,-1.1,3.67),(4.18,-1.15,-1.03),(2.52,.61,-.42)),
        (1.192,1.016,.973,1.035,.980,1.146,1.038),(1.38,.23,.61,4.38,5.12,5.86,-1.98),
        1.031,(-15,10,-12,-4,12,-20),.52,(4,3,-5,3),(-5,1,3,-6,-5,-8,-3))
    add('IQ',(6.94,12.5,18.87,26.28,36.72,47.89,60.31,71.0,79.87,88.52,95.02,98.22),
        ((-2.73,.26,2.34),(-2.9,.21,3.2),(-.63,.28,.73)),
        (.989,.957,.977,.923,.987,.957,.987),(.7,-1.8,1.4,-3.2,5.7,5.3,-1.7),
        .971,(9,-9,9,5,-8,17),.71,(-5,1,-5,1),(1,3,2,1,3,1,2))
    # 17–24. Eight distinct cinema stocks. Neutral white balance first, printing
    # decisions after it. Compact day stock, two speeds under tungsten, two historical
    # emulsions, one low contrast negative and two different Fuji cinema designs.
    add('5D',(4.98,9.68,15.96,22.87,33.76,46.67,59.67,70.19,78.23,86.44,93.22,97.04),
        ((-3.34,1.47,3.23),(-.57,1.99,-1.21),(1.44,1.34,-1.22)),
        (1.037,1.008,1.026,1.064,1.105,1.032,.969),(2.4,1.23,-2.1,8.1,-.4,-5.9,1.5),
        1.012,(-7,8,2,3,-3,-4),.67,(-3,3,-4,1),(-1,3,3,1,2,-3,-2))
    add('2T',(6.62,11.8,18.42,25.34,35.02,46.89,59.18,69.19,77.31,84.71,91.16,95.58),
        ((-1.57,.44,3.02),(7.34,.97,-4.02),(7.21,3.41,-5.53)),
        (1.092,1.052,.973,.851,.921,.973,.929),(3.7,1.74,-5.6,6.2,5.9,-5.8,3.3),
        .979,(13,-8,8,7,-10,13),.73,(-6,3,-12,3),(-1,5,3,-4,0,-4,-1))
    add('5T',(7.87,13.08,18.99,25.53,34.79,45.87,57.62,67.21,75.1,83.28,90.96,95.72),
        ((-8.75,2.52,9.62),(-.88,-.11,2.47),(5.79,1.8,-4.3)),
        (1.076,1.016,.91,.879,1.022,1.061,.961),(.8,-1.31,-6.62,11.4,6.31,-4.1,2.9),
        .961,(11,-3,10,9,-3,11),.62,(-9,3,-16,5),(0,4,2,-3,-2,-1,-1))
    add('47',(5.27,9.15,14.54,20.61,30.42,43.81,56.74,67.52,76.27,84.24,91.39,95.8),
        ((4.3,1.62,-2.18),(8.44,2.26,-8.49),(5.69,2.05,-6.88)),
        (1.14,1.089,1.006,.891,.842,.882,.916),(5.2,3.3,-8.0,-13.6,-7.3,-10.1,7.8),
        .969,(-4,-5,7,8,-7,14),.53,(-6,5,-11,-3),(-5,2,4,-6,-2,-4,-3))
    add('EX',(4.22,8.73,15.02,22.98,33.39,45.77,58.7,69.83,78.21,86.32,93.61,97.16),
        ((.05,-.88,4.72),(3.36,-1.05,-1.66),(2.45,.92,-1.16)),
        (1.181,1.039,1.001,.921,.931,1.009,.973),(-1.6,-.9,-4.7,-4.3,9.1,3.96,3.1),
        1.007,(-9,1,-4,0,8,-13),.63,(-2,4,-8,-2),(-3,2,2,-3,-2,-5,-2))
    add('LT',(10.02,16.81,22.88,29.48,38.83,49.17,59.26,67.31,74.08,81.61,88.93,94.64),
        ((-1.77,.11,3.69),(3.33,1.03,-1.37),(3.85,1.87,-2.03)),
        (.995,.991,.912,.844,.861,.866,.886),(2.66,1.76,-5.8,4.8,-4.6,-3.9,.9),
        .893,(28,-17,21,15,-20,31),.78,(-12,0,-14,2),(2,6,4,2,3,1,1))
    add('F5',(8.16,13.34,19.4,26.66,36.92,48.11,59.48,68.97,76.95,85.06,92.11,96.31),
        ((-7.8,3.58,5.12),(-1.9,2.51,.27),(3.72,2.03,-1.42)),
        (1.059,1.039,.893,.921,.993,.915,.937),(-1.7,-1.4,3.4,12.4,-3.3,-9.2,-3.1),
        .936,(22,-14,13,12,-14,23),.76,(-7,2,-13,4),(0,5,2,-2,1,-2,1))
    add('FV',(4.74,8.24,14.04,21.36,31.91,45.27,59.52,71.32,80.63,88.82,94.96,97.58),
        ((-7.25,2.74,6.1),(.88,1.2,-.98),(3.84,2.44,-2.41)),
        (1.191,1.081,1.027,1.134,1.119,1.123,1.069),(-3.5,-1.4,4.33,12.1,-4.2,-6.4,-3.9),
        1.029,(-14,9,-7,-4,8,-11),.56,(3,5,-7,3),(-3,3,2,-6,-2,-5,-1))
    # Pan response, paper intent, RGB filter. Keep exact equality of output planes.
    add('TX',(1.89,4.71,9.98,17.74,30.75,47.63,64.53,76.87,84.43,91.39,95.67,98.02),
        density=0,mix=(-14,6,-7,-2,6,-13),bw=(.369,.528,.103))
    add('MH',(0.56, 1.58, 3.68, 6.67, 15.33, 37.69, 73.78, 89.48, 94.71, 97.69, 98.94, 99.56),
        density=0,mix=(-27, 12, -9, -8, 13, -28),bw=(0.321, 0.435, 0.244))
    add('H5',(7.22,13.12,19.72,27.44,38.58,50.12,62.56,71.86,78.86,86.11,92.04,96.31),
        density=0,mix=(12,-6,11,9,-8,11),bw=(.264,.571,.165))
    add('D1',(4.67,8.84,14.37,21.94,31.82,44.41,57.81,70.26,79.97,88.86,95.12,97.99),
        density=0,mix=(-4,7,-5,-5,8,-10),bw=(.205,.656,.139))
    add('XS',(13.77,21.53,28.57,36.24,45.86,55.22,63.69,69.88,74.63,80.91,88.38,94.26),
        density=0,mix=(19,-12,13,16,-12,21),bw=(.344,.501,.155))
    add('MM',(3.14,7.38,13.22,20.03,29.6,40.88,52.88,63.76,72.9,83.05,92.1,96.92),
        density=0,mix=(-5,1,-7,2,9,-8),bw=(.237,.512,.251))
    add('O8',(4.53,8.44,13.70,20.41,31.31,44.57,58.41,69.85,78.65,86.99,93.94,97.1),
        density=0,mix=(1,8,1,-4,6,-4),bw=(.029,.612,.359))
    add('SF',(2.79,5.13,9.01,15.46,27.06,41.89,57.82,70.47,80.08,88.89,94.91,97.91),
        density=0,mix=(-18,4,-11,-7,10,-16),bw=(.646,.341,.013))
    emulsions31.extend(add)
    return tuple(result)

