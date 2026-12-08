"""الدفعة الثالثة من إطارات القص: عشرة إطارات جديدة بأدوات الدفعة الثانية (الأشرطة المتلامسة والحواف والأقواس).

يستورد make_frames_v2 (ومن خلفه make_frames) ولا يغيّر شيئًا من إطاراتهما؛ مخرجاته في v3/.
الوحدات مليمترات، والمحور y إلى الأسفل. التشغيل: python make_frames_v3.py [اسم ...]
"""
import math
import sys
from pathlib import Path

import numpy as np
from shapely.affinity import rotate, scale, translate
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_frames as mf  # noqa: E402
import make_frames_v2 as v2  # noqa: E402

OUT = Path(__file__).resolve().parent / "v3"
OUT.mkdir(exist_ok=True)
mf.OUT = OUT  # استيراد v2 وجّهه إلى v2/؛ نعيده إلى v3/

blank, paint, rim, latticed, strapwork = mf.blank, v2.paint, v2.rim, v2.latticed, v2.strapwork
ogee, star_poly, crescent, rot, conformal = v2.ogee, v2.star_poly, v2.crescent, v2.rot, v2.conformal
octagons, hexagons = v2.octagons, v2.hexagons
SQ3 = math.sqrt(3)


def circle(r, c=(0.0, 0.0)):
    return Point(*c).buffer(r, 256)


def regular(n, r, turn=-90.0, c=(0.0, 0.0)):
    return Polygon([(c[0] + r * math.cos(math.radians(turn + 360 * k / n)),
                     c[1] + r * math.sin(math.radians(turn + 360 * k / n))) for k in range(n)])


def hex_ring_lines(r_in, r_out, count):
    """نجوم سداسية ملفوفة لفًّا مطابقًا في حلقة: دورة التبليط السداسي على المحور الزاوي √3 لكل صفّين."""
    period = count * SQ3
    span = period * math.log(r_out / r_in) / (2 * math.pi)
    return strapwork((-1.2, -2, span + 1.2, period + 2), 1, theta=60, tiling=hexagons, warp=conformal(r_in, period))


def oct_ring_lines(r_in, r_out, count):
    span = count * math.log(r_out / r_in) / (2 * math.pi)
    return strapwork((-0.8, -1, span + 0.8, count + 1), 1, warp=conformal(r_in, count))


# ---------------------------------------------------------------- 1) المسدّس النجمي

def hex_star():
    """مسدّس بنجوم سداسية مستقيمة، فتحة مسدّسة مدارة 30°، ونجمة سداسية مفرغة على كل رأس."""
    outer = regular(6, 60, -90)
    tips = unary_union([star_poly(tuple(rot((1, 0), -90 + 60 * k) * 53), 6.2, 3.6, 6, -90 + 60 * k) for k in range(6)])
    hole = regular(6, 33, 0)
    lines = strapwork((-64, -64, 64, 64), 12.0, theta=60, tiling=hexagons)
    m = latticed(outer.difference(hole), lines, [rim(outer, 2.4), rim(hole, 2.6, inward=False), tips])
    for k in range(6):
        paint(m, star_poly(tuple(rot((1, 0), -90 + 60 * k) * 53), 3.4, 1.9, 6, -90 + 60 * k), 0)
    return m


# ---------------------------------------------------------------- 2) خاتم الحزب (نجمة ثمانية من مربعين)

def rub_hizb():
    a = 41.0
    sq = box(-a, -a, a, a)
    star = unary_union([sq, rotate(sq, 45, origin=(0, 0))])
    hole = circle(27.5)
    inner = scale(star, 0.86, 0.86, origin=(0, 0))
    lines = strapwork((-64, -64, 64, 64), 14.5)
    solid = [rim(star, 2.4), rim(hole, 2.6, inward=False), rim(inner, 1.6).difference(circle(30.5))]
    return latticed(star.difference(hole), lines, solid)


# ---------------------------------------------------------------- 3) الشمسة (شمس المخطوطات)

def shamsa():
    """حلقة وردة ثمانية ملفوفة يحيط بها أربعة وعشرون شعاعًا متناوبًا طويلًا وقصيرًا، في كل طويل نافذة مدبّبة."""
    r_ring, n = 40.0, 24
    rays, windows = [], []
    for k in range(n):
        ang = -90 + 360 * k / n
        tip = 59.0 if k % 2 == 0 else 50.5
        half = 360 / n / 2
        kite = Polygon([tuple(rot((1, 0), ang - half) * (r_ring - 1)), tuple(rot((1, 0), ang) * tip),
                        tuple(rot((1, 0), ang + half) * (r_ring - 1)), tuple(rot((1, 0), ang) * (r_ring - 4))])
        rays.append(kite)
        if k % 2 == 0:
            windows.append(kite.buffer(-2.2, join_style=2))
    hole = circle(26.0)
    field = circle(r_ring).difference(hole)
    lines = oct_ring_lines(26.0, r_ring, 12)
    m = latticed(field, lines, [rim(circle(r_ring), 2.2), rim(hole, 2.6, inward=False), unary_union(rays)])
    for w in windows:
        paint(m, w, 0)
    return m


# ---------------------------------------------------------------- 4) القلب المشبّك

def heart_shape(k, dy=0.0):
    t = np.linspace(0, 2 * math.pi, 400)
    x = 16 * np.sin(t) ** 3
    y = -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
    return Polygon(np.column_stack([x * k, y * k + dy])).buffer(0)


def heart_girih():
    outer = heart_shape(3.62, 3.0)
    hole = heart_shape(2.05, 0.5)
    lines = strapwork((-64, -64, 64, 64), 12.5)
    return latticed(outer.difference(hole), lines, [rim(outer, 2.5), rim(hole, 2.6, inward=False)])


# ---------------------------------------------------------------- 5) القوسان التوأم (صورتان)

def twin_arch():
    """إطار لصورتين تحت قوسين مدبّبين يجمعهما عمود وسطي وقاعدة واحدة."""
    arches = unary_union([translate(ogee(56, -14, 44), sx * 29, 0) for sx in (-1, 1)])
    base = box(-60, 44, 60, 56)
    outer = unary_union([arches, base, box(-57, -14, 57, 44)])
    holes = unary_union([translate(ogee(38, -8, 34), sx * 29, 0) for sx in (-1, 1)])
    lines = strapwork((-64, -70, 64, 60), 12.0, origin=(0, -8))
    top = v2.apex(56, -14)
    finials = unary_union([translate(unary_union([box(-1.1, top - 6, 1.1, top + 1), circle(2.3, (0, top - 3.5))]), sx * 29, 0)
                           for sx in (-1, 1)])
    slots = unary_union([star_poly((x, 50), 2.2, 1.1, 4, -90) for x in range(-50, 51, 10)])
    solid = [rim(outer, 2.4), rim(holes, 2.6, inward=False), base.difference(slots), finials]
    return latticed(outer.difference(holes), lines, solid)


# ---------------------------------------------------------------- 6) الدلّة القطرية

def tube(points, widths):
    """شريط متغيّر العرض على منحنى: اتحاد دوائر متقاربة."""
    pts = np.asarray(points, float)
    w = np.interp(np.linspace(0, 1, len(pts)), np.linspace(0, 1, len(widths)), widths)
    return unary_union([Point(*p).buffer(r / 2, 32) for p, r in zip(pts, w)]).buffer(0.3).buffer(-0.3)


def dallah():
    """دلّة قهوة: بطن منتفخ بفتحة الصورة، خصر، عنق متّسع بغطاء مدبّب وقُبّعة، منقار طويل يسارًا، ومقبض يمينًا."""
    prof = [(52, 15), (48, 22), (40, 27), (28, 28.5), (16, 26), (6, 19), (-2, 10.5), (-8, 9),
            (-14, 11), (-20, 14.5), (-23, 14.5)]
    left = [(-r, y) for y, r in prof]
    body = Polygon(left + [(r, y) for y, r in reversed(prof)]).buffer(0)
    lid = Polygon([(-14.5, -23), (14.5, -23), (11, -27), (4, -37), (0, -39.5), (-4, -37), (-11, -27)])
    knob = unary_union([box(-1.4, -45, 1.4, -38), circle(3.0, (0, -46.5))])
    rim_band = box(-16.5, -25, 16.5, -21.5)
    t = np.linspace(0, 1, 70)
    spout_pts = np.column_stack([-12 - 40 * t ** 1.15, -4 - 38 * t + 14 * t ** 3])
    spout = tube(spout_pts, [10, 7, 5, 4.2])
    beak = Polygon([(-50.5, -32), (-58, -36), (-50, -29)]).buffer(0)
    a = np.linspace(-80, 85, 90)
    handle_pts = np.column_stack([16 + 13 * np.cos(np.radians(a)), 3 + 22 * np.sin(np.radians(a))])
    handle = tube(handle_pts, [4.2, 4.2])
    hole = circle(17.5, (0, 30))
    lines = strapwork((-40, -50, 40, 60), 11.0, theta=60, tiling=hexagons, origin=(0, 30))
    neck = box(-16, -23, 16, 8)
    trims = [rim(body, 2.2), rim(lid, 1.8), knob, rim_band, spout, beak, handle, rim(hole, 2.6, inward=False),
             neck.intersection(body).difference(neck.intersection(body).buffer(-2.0)),
             box(-26, 50.5, 26, 52.5).intersection(body)]
    m = latticed(body.union(lid).difference(hole), lines, trims)
    for y in (-14, -6):
        paint(m, star_poly((0, y), 3.2, 1.6, 8, -90 + 22.5), 0)
    return m


# ---------------------------------------------------------------- 7) زينة رمضان المعلّقة

def ramadan_bauble():
    """كرة زينة: حلقة تعليق وقُبّعة بهلال، وجسم بنجوم سداسية ملفوفة حول الفتحة، وشرّابة مدبّبة تحته."""
    ball = circle(44, (0, 4))
    cap = Polygon([(-13, -38), (13, -38), (10, -45), (-10, -45)])
    loop = unary_union([circle(5.0, (0, -51)).difference(circle(2.8, (0, -51))), box(-1.6, -46.6, 1.6, -44.0)])
    tassel = Polygon([(-9, 46), (9, 46), (0, 64)]).union(circle(4.2, (0, 49)))
    hole = circle(25.0, (0, 4))
    lines = [translate(LineString(pts), 0, 4) for pts in hex_ring_lines(25.0, 44.0, 10)]
    lines = [np.asarray(ln.coords) for ln in lines]
    shape = unary_union([ball, cap, loop, tassel])
    trims = [rim(ball, 2.3), rim(hole, 2.6, inward=False), cap, loop, tassel]
    m = latticed(shape.difference(hole), lines, trims)
    paint(m, crescent((0, -41.3), 2.4, turn=-90), 0)
    paint(m, star_poly((0, 52.5), 2.6, 1.2, 4, -90), 0)
    return m


# ---------------------------------------------------------------- 8) مشربية عمودية

def rect_mashrabiya():
    """لوح مشربية عمودي بنجوم سداسية مائلة الزاوية، فتحة مستطيلة مستديرة الزوايا، وأربعة أقراص زوايا بنجوم ثمانية."""
    outer = box(-42, -60, 42, 60)
    hole = box(-21, -33, 21, 33).buffer(4, 64)
    lines = strapwork((-50, -66, 50, 66), 11.5, theta=70, tiling=hexagons)
    discs = unary_union([circle(8.5, (sx * 33.5, sy * 51.5)) for sx in (-1, 1) for sy in (-1, 1)])
    crest = Polygon([(-12, -60), (12, -60), (0, -66.5)])
    m = latticed(outer.difference(hole), lines, [rim(outer, 2.4), rim(hole, 2.6, inward=False), discs,
                                                 rim(box(-31, -49, 31, 49), 1.4).difference(discs.buffer(1)), crest])
    for sx in (-1, 1):
        for sy in (-1, 1):
            paint(m, star_poly((sx * 33.5, sy * 51.5), 5.6, 3.0, 8, -90 + 22.5), 0)
    paint(m, star_poly((0, -62.3), 1.8, 0.9, 4, -90), 0)
    return m


# ---------------------------------------------------------------- 9) الهلال المشبّك

def crescent_lattice():
    """هلال عريض مشبّك بالوردة الثمانية يحتضن حلقة صورة مصمتة بنجوم مفرغة، ونجمة ثمانية عند رأسه."""
    outer = circle(56, (-2, 0))
    bite = circle(44, (12, 0))
    moon = outer.difference(bite)
    ring_c = (10, 0)
    ring = circle(40, ring_c).difference(circle(31, ring_c))
    star = star_poly((38, -42), 9.0, 5.0, 8, -90 + 22.5)
    stem = LineString([(25, -30), (34, -38)]).buffer(1.6)
    lines = strapwork((-64, -64, 64, 64), 12.0)
    m = latticed(moon, lines, [rim(outer, 2.4), rim(bite, 2.2, inward=False).intersection(outer), ring, star, stem])
    for k in range(16):
        c = tuple(np.array(ring_c) + rot((1, 0), k * 22.5) * 35.5)
        paint(m, star_poly(c, 2.4, 1.2, 4, k * 22.5), 0)
    paint(m, star_poly((38, -42), 4.6, 2.4, 8, -90 + 22.5), 0)
    return m


# ---------------------------------------------------------------- 10) الثمانية المدرّجة (إطار بدرجات)

def stepped_octagon():
    """مثمّن بثلاث درجات متداخلة: حافة خارجية مشبّكة بالنجوم الثمانية، وحزام بأقواس مفصّصة، وحلقة داخلية."""
    outer = regular(8, 61, -90 + 22.5)
    mid = regular(8, 46, -90 + 22.5)
    hole = circle(28.5)
    lines = strapwork((-66, -66, 66, 66), 12.0)
    lobes = unary_union([circle(7.4, tuple(rot((1, 0), 45 * k - 90 + 22.5) * 40.5)) for k in range(8)]
                        + [circle(5.4, tuple(rot((1, 0), 45 * k - 90) * 37.5)) for k in range(8)])
    band = mid.difference(hole).difference(lobes)
    m = latticed(outer.difference(mid.buffer(-0.5)), lines, [rim(outer, 2.4), rim(mid, 2.2)])
    paint(m, band.buffer(0))
    paint(m, rim(hole, 2.6, inward=False))
    for k in range(8):
        paint(m, star_poly(tuple(rot((1, 0), 45 * k - 90 + 22.5) * 40.5), 4.4, 2.3, 8, 45 * k), 0)
        paint(m, circle(2.2, tuple(rot((1, 0), 45 * k - 90) * 37.5)), 0)
    return m


DESIGNS = {
    "hex-star": hex_star,
    "rub-hizb": rub_hizb,
    "shamsa": shamsa,
    "heart-girih": heart_girih,
    "twin-arch": twin_arch,
    "dallah": dallah,
    "ramadan-bauble": ramadan_bauble,
    "rect-mashrabiya": rect_mashrabiya,
    "crescent-lattice": crescent_lattice,
    "stepped-octagon": stepped_octagon,
}


def dropped(mask):
    """مساحة ما يُسقطه finish (كل ما ليس أكبر قطعة متصلة) بالمليمتر المربع، كي لا تختفي زخرفة دون أن نعلم."""
    import cv2
    raw = (mask > 127).astype(np.uint8)
    _, _, stats, _ = cv2.connectedComponentsWithStats(raw, 8)
    areas = sorted(stats[1:, cv2.CC_STAT_AREA].tolist(), reverse=True)
    return round(sum(areas[1:]) / mf.S ** 2, 1)


if __name__ == "__main__":
    names = sys.argv[1:] or list(DESIGNS)
    previews = {}
    for n in names:
        raw = DESIGNS[n]()
        print(f"     {n}: dropped_before_finish={dropped(raw)} mm2", flush=True)
        previews[n] = mf.export(n, v2.finish(raw))
    if names == list(DESIGNS):
        mf.sheet(list(previews.values()), "frames-v3-contact-sheet.png", cols=5)
