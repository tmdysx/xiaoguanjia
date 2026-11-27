"""画管家图标：冠冕双翼（天使风格）。
运行：.venv\\Scripts\\python.exe make_icon.py
生成：界面/icon.png（1024 原图）、界面/icon-256.png（界面头像用）、界面/icon.ico（多尺寸）
"""
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

S = 1024  # 画布边长，最后再缩小，边缘更顺滑
输出目录 = Path(__file__).resolve().parent / "界面"

# 配色：取自壁纸（草地绿、阳光金、银白羽翼、银色冠冕）
底色上, 底色下 = (52, 104, 80), (30, 66, 50)
阳光 = (255, 226, 140)
羽_长, 羽_中, 羽_短 = (214, 223, 232), (234, 239, 244), (252, 253, 255)
羽_描边 = (150, 166, 182)
冠_银, 冠_暗, 冠_描边 = (226, 232, 238), (178, 190, 202), (120, 136, 152)
宝石 = (150, 214, 255)


def 圆角遮罩(边长, 半径):
    m = Image.new("L", (边长, 边长), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, 边长 - 1, 边长 - 1), 半径, fill=255)
    return m


def 底板():
    底 = Image.new("RGBA", (S, S))
    像素 = 底.load()
    for y in range(S):
        t = y / (S - 1)
        c = tuple(round(底色上[i] + (底色下[i] - 底色上[i]) * t) for i in range(3))
        for x in range(S):
            像素[x, y] = (*c, 255)
    # 上方洒下的阳光：柔和的金色光晕
    光 = Image.new("L", (S, S), 0)
    ImageDraw.Draw(光).ellipse((S * 0.25, S * 0.05, S * 0.75, S * 0.55), fill=120)
    光 = 光.filter(ImageFilter.GaussianBlur(S * 0.08))
    底 = Image.composite(Image.new("RGBA", (S, S), (*阳光, 255)), 底, 光)
    底.putalpha(圆角遮罩(S, int(S * 0.22)))
    return 底


def 羽毛(画, 根, 角度, 长, 宽, 填充, 描边宽=6):
    """以"根"为起点，沿"角度"方向画一根羽毛（尖头椭圆）。"""
    点 = []
    for i in range(41):
        t = i / 40  # 0 → 1 沿羽毛长度
        半宽 = 宽 / 2 * math.sin(math.pi * t) ** 0.8 * (1 - 0.35 * t)
        点.append((t, 半宽))
    左 = [(t * 长, h) for t, h in 点]
    右 = [(t * 长, -h) for t, h in reversed(点)]
    cos, sin = math.cos(角度), math.sin(角度)
    多边形 = [(根[0] + x * cos - y * sin, 根[1] + x * sin + y * cos) for x, y in 左 + 右]
    画.polygon(多边形, fill=填充, outline=羽_描边, width=描边宽)


def 翅骨(t):
    """左翅的"翅骨"：从肩膀向左上方扬起的一条曲线（二次贝塞尔），t=0 在肩膀，t=1 在翅尖。"""
    P0, P1, P2 = (S * 0.47, S * 0.72), (S * 0.27, S * 0.62), (S * 0.15, S * 0.38)
    a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t ** 2
    return (a * P0[0] + b * P1[0] + c * P2[0], a * P0[1] + b * P1[1] + c * P2[1])


def 左翅():
    层 = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    画 = ImageDraw.Draw(层)
    # 羽毛挂在翅骨上往下垂：靠翅尖的羽毛更长、更往外斜（角度 90°=竖直向下，180°=水平向左）
    for 数量, 长度比, 色 in ((8, 1.0, 羽_长), (7, 0.62, 羽_中), (6, 0.34, 羽_短)):
        for i in range(数量):
            t = i / (数量 - 1)
            根 = 翅骨(t)
            角 = math.radians(94 + 30 * t)
            长 = S * (0.15 + 0.09 * t) * 长度比
            羽毛(画, 根, 角, 长, S * 0.10, 色, 描边宽=9)
    # 翅骨本身：一条圆润的白边，盖住羽毛根部
    点 = [翅骨(i / 30) for i in range(31)]
    画.line(点, fill=羽_描边, width=int(S * 0.062), joint="curve")
    画.line(点, fill=羽_短, width=int(S * 0.045), joint="curve")
    for 端 in (点[0], 点[-1]):
        r = S * 0.0225
        画.ellipse((端[0] - r, 端[1] - r, 端[0] + r, 端[1] + r), fill=羽_短)
    return 层


def 冠冕():
    层 = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    画 = ImageDraw.Draw(层)
    cx, 底y, 宽 = S / 2, S * 0.45, S * 0.38
    左, 右 = cx - 宽 / 2, cx + 宽 / 2
    尖 = [  # 五个尖：中间最高
        (左, 底y), (左, 底y - S * 0.10), (左 + 宽 * 0.17, 底y - S * 0.05), (左 + 宽 * 0.30, 底y - S * 0.17),
        (左 + 宽 * 0.42, 底y - S * 0.07), (cx, 底y - S * 0.25), (右 - 宽 * 0.42, 底y - S * 0.07),
        (右 - 宽 * 0.30, 底y - S * 0.17), (右 - 宽 * 0.17, 底y - S * 0.05), (右, 底y - S * 0.10), (右, 底y),
    ]
    画.polygon(尖, fill=冠_银, outline=冠_描边, width=10)
    # 冠冕底边
    画.rounded_rectangle((左 - S * 0.01, 底y - S * 0.015, 右 + S * 0.01, 底y + S * 0.045), S * 0.02,
                         fill=冠_暗, outline=冠_描边, width=8)
    # 宝石：中间一颗大的，两边小的
    for x, y, r, c in [(cx, 底y - S * 0.25, S * 0.032, 宝石), (左 + 宽 * 0.30, 底y - S * 0.17, S * 0.02, 冠_银),
                       (右 - 宽 * 0.30, 底y - S * 0.17, S * 0.02, 冠_银), (cx, 底y + S * 0.015, S * 0.024, 宝石)]:
        画.ellipse((x - r, y - r, x + r, y + r), fill=c, outline=冠_描边, width=6)
    return 层


def 画():
    图 = 底板()
    翅 = 左翅()
    双翅 = Image.alpha_composite(翅, 翅.transpose(Image.FLIP_LEFT_RIGHT))
    # 翅膀下方加一点阴影，增加立体感
    影 = 双翅.split()[3].point(lambda a: a * 0.35).filter(ImageFilter.GaussianBlur(S * 0.012))
    影图 = Image.new("RGBA", (S, S), (10, 30, 20, 0))
    影图.putalpha(ImageChops.offset(影, 0, int(S * 0.012)))
    图 = Image.alpha_composite(图, 影图)
    图 = Image.alpha_composite(图, 双翅)
    图 = Image.alpha_composite(图, 冠冕())
    # 圆角外的部分透明
    图.putalpha(ImageChops.multiply(图.split()[3], 圆角遮罩(S, int(S * 0.22))))
    return 图


if __name__ == "__main__":
    原图 = 画()
    原图.save(输出目录 / "icon.png")
    原图.resize((256, 256), Image.LANCZOS).save(输出目录 / "icon-256.png")
    原图.save(输出目录 / "icon.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64),
                                          (128, 128), (256, 256)])
    print("图标已生成：界面/icon.png、icon-256.png、icon.ico")
