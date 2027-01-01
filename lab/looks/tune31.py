# SPDX-License-Identifier: GPL-2.0-only
"""Model-relative print trims for V3.1 still photos.

The reference print is the untrimmed project simulation. No calibrated
optical-negative measurements or vendor profiles are claimed. The table
does not write white balance, sensor gains, exposure or raw samples.
The first control shifts the paper response away from identity. Local
dye controls use seven hue sectors. The three colour crossovers apply once,
at tone construction. B&W controls affect spectral weights only.
"""
from dataclasses import dataclass,replace


@dataclass(frozen=True)
class Trim:
    illuminant: int          # design light in K, zero on monochrome
    sectors: str             # accents: red, orange, yellow, green, cyan, blue, magenta
    paper: int               # departure from the print diagonal, per thousand
    shoulder: int            # shoulder change, per thousand
    dye: int                 # hue, chroma or spectral separation, per thousand
    balance: int             # chromatic neutral-axis deviation, per thousand
    size: int                # emulsion clump scale, per thousand
    rms: int                 # linear grain gain target, per thousand
    activity: int            # visibility lift for low-amplitude grains, Q10
    description: str


# The first three columns set the reference response. Every trim is small
# and relative to its own stock. A blank light and no dye tint for B&W.
# Film              print sh dye wb size rms activity
AIMS = """P4 5500 OY   40 16 35 38 19 23 27 柔和暖肤与青冷暗部，白纱保留分层
4H 5500 GC   39 18 48 44 17 21 24 浅青绿阴影和淡粉肤色，压住白衣偏绿
K6 5500 RYB  32 13 38 28 21 23 25 砖红和深蓝分离，保持反转片的暗部密度
V3 5500 OC   34 15 35 38 21 22 24 日光下肤色与树荫分开，平缓过渡到白
E0 5500 BC   27 13 32 24 12 15 21 清透的蓝天与中性高光，克制暖色
N6 5500 BO   37 20 41 37 23 28 35 室内暖光对照蓝影，控制亮部粗颗粒
8T 3200 BC   42 16 48 42 24 28 37 钨丝灯留暖，青蓝暗部配合红色光晕
G2 5500 YO   43 19 49 44 24 29 32 日照金黄和暖红，保留发丝暗部
E1 5500 RBG  35 14 41 29 11 15 20 红色和蓝绿更分明，保留细颗粒
5D 5500 GB   25 13 30 25 10 14 19 低感日光下的淡绿与清透高光
2T 3200 CB   34 17 41 39 17 21 25 混合灯光的青蓝层次与柔和肤色
5T 3200 BO   38 20 45 41 21 26 32 琥珀灯光与夜景蓝影分离
47 3200 RO   44 18 48 46 22 26 33 暖棕和旧式红色，避免肤色过橙
EX 3200 OY   32 14 38 31 16 21 24 低感钨光的暖肤与清晰浅灰
LT 3200 MC   35 17 40 39 23 27 33 低反差中的冷暖分色，暗部保持通透
F5 3200 GC   37 17 43 37 19 24 29 柔和青绿与中间调，控制亮部偏色
FV 3200 RB   35 14 46 35 22 25 30 彩灯红蓝分离，强化夜色层次
TX 0 -       39 17 48 0 26 31 38 让红色主体从深灰背景中分离，保留粗银粒
H5 0 -       43 19 41 0 24 28 35 中间灰偏柔，暗部颗粒更有层次
D1 0 -       31 15 36 0 13 17 21 微细颗粒与清楚的浅灰纹理
XS 0 -       30 13 38 0 17 21 25 保留染料型宽容度和高光渐变
O8 0 -       35 14 26 0 12 17 20 保持低红敏感度，强调蓝绿亮度差
SF 0 -       39 14 29 0 22 26 31 加强红敏感的景物亮暗分离
P1 5500 OY   31 14 32 33 12 16 20 奶油色肤调和细颗粒，浅色织物平稳
P8 5500 RO   38 19 42 41 23 27 32 暖调室内人像，减轻暗部脏色
U4 5500 BY   41 17 47 41 21 27 33 蓝天和暖黄对比，压住红色溢出
CP 5500 YO   44 19 51 47 22 27 32 强化琥珀和黄褐，避免灰阶一片黄
PI 5500 OR   32 15 32 30 15 20 24 户外肤色偏暖，高光更平整
S4 5500 GC   41 18 48 46 21 25 31 绿荫和荧光灯层次，留住肤色
C2 5500 GY   36 15 44 39 19 24 27 叶片黄绿色分开，日光保持轻快
PS 5500 GO   35 17 33 32 12 16 20 浅粉和薄荷色，保护微弱的面部反差
V5 5500 RGM  29 12 34 26 13 15 21 浓重红绿和紫调，高饱和处柔和收束
V1 5500 GR   32 12 37 27 14 17 21 深绿与枫红，高光尊重中性白
R1 5500 CB   27 12 29 19 12 16 20 清晰蓝天和接近中性的浅灰
R4 5500 BC   32 15 35 30 19 23 28 冷影与蓝调暮色，细化天空颗粒
A1 5500 OM   31 15 30 25 13 16 21 淡粉肤色与柔和的反转片亮部
C5 5500 YO   31 16 33 31 12 16 21 日光高亮边缘的微红光晕与细颗粒
C4 5500 RO   38 18 40 39 21 25 31 铜红灯晕，平衡暖肤和冷影
L8 5500 OB   42 18 48 47 24 28 36 夜景橙蓝和颗粒质感，保留霓虹层次
T1 0 -       27 14 33 0 10 14 19 低感细颗粒与清楚的中灰结构
T4 0 -       35 16 37 0 18 22 26 平滑灰阶与细致边缘，保持中感质地
TP 0 -       39 20 46 0 25 30 37 深黑和高感银粒，减弱极亮处纹理
AC 0 -       28 14 31 0 11 15 19 掠射光下的精细纹理与层叠浅灰
FP 0 -       33 16 36 0 17 20 26 中间灰与浅灰过渡，传统小颗粒
PF 0 -       29 13 34 0 11 15 19 深黑与轮廓对比，压住颗粒起伏
D4 0 -       33 16 36 0 18 22 28 平滑暗部、紧密中间调与细小银粒
D3 0 -       37 18 43 0 24 29 36 宽容的阴影与较粗颗粒，亮部柔和
K1 0 -       34 17 36 0 18 22 28 柔和人像灰阶，保留中等颗粒感
K4 0 -       38 18 42 0 23 27 32 暗部层次与街景颗粒，适合阴天
F1 0 -       34 16 39 0 20 23 29 传统灰阶和可见银粒，保留浅灰差异
F4 0 -       40 17 46 0 24 30 36 戏剧性暗部和明显颗粒，控制高光
RX 0 -       27 13 32 0 10 14 18 高反差细线与极细颗粒，保持干净白点"""


def read():
    for row in AIMS.splitlines():
        tag,k,sectors,*values,note=row.split()
        q=Trim(int(k),sectors,*map(int,values),note)
        assert all(0<=v<=60 for v in map(int,values))
        assert set(sectors)<=set('ROY GCBM'.replace(' ','')) if q.illuminant else sectors=='-' and not q.balance
        yield tag,q


TRIM=dict(read())
assert len(TRIM)==len(AIMS.splitlines())==52
# Lift halation only in the three remjet-free interpretations. Existing
# scene threshold, area protection, colour ratios and spread are unchanged.
HALATION={'C5':(127,129),'C4':(178,181),'8T':(214,218)}


# Independent highlight-chroma knee, expressed in eighths of a percent,
# with a final 1/1109 trim at the output on the most saturated stocks.
# The local gains and primary hue direction stay active. The additional
# compression varies as chroma squared and vanishes on neutral shades.
# (output attenuation, eighths of a percent of strong-colour roll-off)
KNEE={'K6':(1,5),'E0':(1,5),'G2':(2,0),'E1':(3,0),'FV':(2,0),
      'U4':(1,5),'S4':(1,5),'V5':(3,2),'V1':(3,1),'R1':(1,0),
      'R4':(1,1),'L8':(1,3)}


def trim_look(f,x):
    t=TRIM.get(f.code)
    if not t:
        return f
    # Cap the edit, not the output. Keep toe and shoulder slopes stable
    # by tapering at 7/12/85/93/97%, including the very high contrast films.
    taper=(.44,.71,.88,1.,1.,1.,1.,1.,.92,.78,.53,.31)
    y=tuple(a+max(-.39,min(.39,(a-b)*strength*t.paper*.001))
            for a,b,strength in zip(f.y,x,taper,strict=True))
    assert all(a<b for a,b in zip((0.,*y),(*y,100.)))
    if f.is_bw:
        assert not t.illuminant and not t.balance
        # A small increase in separation from the reference luminance.
        # Limit the effect on the intentionally weak red or blue layer
        # (e.g. ortho) as well as the sum of the three coefficients.
        delta=[(a-b)*t.dye*.001 for a,b in zip(f.bw,(.26,.64,.10),strict=True)]
        factor=min([1.]+[.058*a/abs(d) for a,d in zip(f.bw,delta,strict=True) if d])
        bw=[a+d*factor for a,d in zip(f.bw,delta,strict=True)]
        bw[1]=1.-bw[0]-bw[2]
        assert min(bw)>0 and abs(sum(bw)-1.)<1.e-12
        return replace(f,y=y,bw=tuple(bw))
    assert t.illuminant
    amount=[.001*t.dye*(1. if hue in t.sectors else .60) for hue in 'ROYGCBM']
    # Keep the portrait masks in force at their original strength.
    gain=tuple(v+(v-1.)*d for v,d in zip(f.gain,amount,strict=True))
    turn=tuple(v*(1.+d*.92) for v,d in zip(f.turn,amount,strict=True))
    graded=(.93 if t.illuminant==5500 else 1.,1.,.66)
    tint=tuple(tuple(v*(1.+t.balance*s*.001) for v in row)
               for s,row in zip(graded,f.tint,strict=True))
    step,fold=KNEE.get(f.code,(0,0))
    density=f.density+min(0.,f.density-1.)*t.dye*.00072-step/1109.
    portrait=(*f.portrait[:3],f.portrait[-1]+fold*.125)
    assert not fold or 0<fold*.125<=f.portrait[-1]*.09
    return replace(f,y=y,gain=gain,turn=turn,tint=tint,portrait=portrait,
                   density=density)


def shoulder(code,level):
    return level*(1.+TRIM[code].shoulder*.001)


def grain(p):
    """All changes relative to the frozen basis. Never feed a trimmed
    profile back into this function when rebuilding the output files."""
    t=TRIM[p['tag']]
    a=p['code_x100']
    r=p['radius_um_x100']
    new_a=(a*(1000+t.rms)+500)//1000
    new_r=(r*(1000+t.size)+500)//1000
    assert 0<new_r-r<32 and r<new_r<=r*1.045 and a<new_a<=a*1.045
    return dict(code_x100=new_a,radius_um_x100=new_r,
                radius_delta=new_r-r,level_delta=new_a-a,activity_q10=t.activity,
                light_k=t.illuminant)
