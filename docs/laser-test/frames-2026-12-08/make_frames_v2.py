"""الدفعة الثانية من إطارات القص: هندسة إسلامية مولَّدة رياضيًّا، وإطارات بطبقات، واقتباس أوسع، وأشكال مبتكرة.

يستورد make_frames.py (اللوحة والفحص والتصدير والسدّ) ولا يغيّر شيئًا من إطاراته العشرة؛ مخرجاته في v2/.
الوحدات مليمترات، والمحور y إلى الأسفل كما في اللوحة. التشغيل: python make_frames_v2.py [اسم ...]

النقوش الهندسية مولَّدة بطريقة المضلعات المتلامسة (Hankin): على تبليط منتظم، من منتصف كل ضلع شعاعان يميلان
عن الضلع بزاوية التلامس θ ويلتقيان بشعاعي الضلع المجاور، فتنشأ الأشرطة المتشابكة. التبليط 4.8.8 بزاوية 67.5°
يعطي الوردة الثمانية الكلاسيكية، والتبليط السداسي بزاوية 60° يعطي النجمة السداسية.
"""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from shapely.affinity import translate
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_frames as mf  # noqa: E402

S, cd, px, blank = mf.S, mf.cd, mf.px, mf.blank
OUT = Path(__file__).resolve().parent / "v2"
OUT.mkdir(exist_ok=True)
mf.OUT = OUT
LINE = 1.8  # عرض الشريط بالمليمتر


# ---------------------------------------------------------------- النقش: مضلعات متلامسة

def rot(v, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1]])


def hankin(poly, theta):
    """أشرطة مضلع واحد: لكل رأس، شعاع من منتصف الضلع قبله وشعاع من منتصف الضلع بعده يلتقيان على منصِّفه."""
    v = np.asarray(poly, float)
    n = len(v)
    out = []
    for k in range(n):
        a, b, c = v[k], v[(k + 1) % n], v[(k + 2) % n]
        m0, m1 = (a + b) / 2, (b + c) / 2
        d0 = rot((b - a) / np.linalg.norm(b - a), theta)
        d1 = rot((b - c) / np.linalg.norm(b - c), -theta)
        t = np.linalg.solve(np.array([d0, -d1]).T, m1 - m0)
        x = m0 + t[0] * d0
        out += [(m0, x), (x, m1)]
    return out


def octagons(x0, y0, x1, y1):
    """التبليط 4.8.8 بوحدة 1 بين مراكز المثمّنات (مثمّن عند كل نقطة صحيحة ومربّع مائل بين كل أربعة)."""
    rad = 0.5 / math.cos(math.radians(22.5))
    h = math.tan(math.radians(22.5)) / math.sqrt(2)
    for i in range(math.floor(x0) - 1, math.ceil(x1) + 2):
        for j in range(math.floor(y0) - 1, math.ceil(y1) + 2):
            yield [(i + rad * math.cos(math.radians(22.5 + 45 * k)), j + rad * math.sin(math.radians(22.5 + 45 * k)))
                   for k in range(8)]
            yield [(i + .5 + h, j + .5), (i + .5, j + .5 + h), (i + .5 - h, j + .5), (i + .5, j + .5 - h)]


def hexagons(x0, y0, x1, y1):
    """التبليط السداسي بوحدة 1 بين مراكز المسدّسات المتجاورة."""
    rad = 1 / math.sqrt(3)
    for i in range(math.floor(x0) - 2, math.ceil(x1) + 3):
        for j in range(math.floor(y0 / 0.866) - 2, math.ceil(y1 / 0.866) + 3):
            cx, cy = i + (0.5 if j % 2 else 0.0), j * math.sqrt(3) / 2
            yield [(cx + rad * math.cos(math.radians(30 + 60 * k)), cy + rad * math.sin(math.radians(30 + 60 * k)))
                   for k in range(6)]


def strapwork(bounds, cell, theta=67.5, tiling=octagons, origin=(0.0, 0.0), warp=None, n=10):
    """مقاطع الأشرطة بالمليمتر داخل bounds؛ warp إن وُجد يأخذ إحداثيات النقش (بالخلايا) إلى المليمتر."""
    x0, y0, x1, y1 = bounds
    if warp is None:
        x0, x1, y0, y1 = (x0 - origin[0]) / cell, (x1 - origin[0]) / cell, (y0 - origin[1]) / cell, (y1 - origin[1]) / cell
    lines = []
    for poly in tiling(x0, y0, x1, y1):
        for p, q in hankin(poly, theta):
            pts = np.linspace(p, q, n) if warp is not None else np.array([p, q])
            lines.append(warp(pts) if warp is not None else pts * cell + origin)
    return lines


def conformal(r0, period, turn=-90.0):
    """مستوى النقش (u قطري، v زاوي) إلى حلقة: الزاوية 2πv/P ونصف القطر r0·e^(2πu/P). تحويل مطابق يحفظ زوايا
    النجوم، فتكبر الخلايا كلما ابتعدت عن المركز كما في نوافذ الورد."""
    def warp(q):
        rho = r0 * np.exp(2 * math.pi * q[:, 0] / period)
        th = 2 * math.pi * q[:, 1] / period + math.radians(turn)
        return np.column_stack([rho * np.cos(th), rho * np.sin(th)])
    return warp


# ---------------------------------------------------------------- الرسم

def parts(geom):
    if geom is None or geom.is_empty:
        return []
    return [g for g in getattr(geom, "geoms", [geom]) if g.geom_type == "Polygon"]


def paint(mask, geom, value=255):
    for g in parts(geom):
        one = blank()
        cv2.fillPoly(one, [np.array([px(p) for p in g.exterior.coords])], 255, cv2.LINE_AA)
        for hole in g.interiors:
            cv2.fillPoly(one, [np.array([px(p) for p in hole.coords])], 0, cv2.LINE_AA)
        mask[one > 127] = value
    return mask


def draw_lines(mask, lines, width=LINE):
    for pts in lines:
        cv2.polylines(mask, [np.array([px(p) for p in pts])], False, 255, max(1, int(round(width * S))), cv2.LINE_AA)
    return mask


def rim(shape, width, inward=True):
    """حافة مصمتة على محيط الشكل: إلى داخله (للإطار الخارجي) أو إلى خارجه (حول الفتحة)."""
    return shape.difference(shape.buffer(-width)) if inward else shape.buffer(width).difference(shape)


def latticed(field, lines, solid=()):
    """field يُملأ بالأشرطة لا بالمعدن؛ solid أشكال مصمتة فوقه (حواف وأعمدة وزخارف)."""
    m = paint(blank(), field)
    m = np.where(draw_lines(blank(), lines) > 127, m, 0).astype(np.uint8)
    for s in solid:
        paint(m, s)
    return m


def ogee(width, spring, base, point=0.25):
    """قوس مدبّب بمركزين: جانبان قائمان من القاعدة base حتى المولد spring، ثم قوسان مركزاهما على خط المولد
    داخل الفتحة بمقدار point من نصف العرض، فيلتقيان في رأس مدبّب فوق المولد (y إلى الأسفل)."""
    a = width / 2
    c = point * a
    rad = a + c
    end = math.atan2(-math.sqrt(rad * rad - c * c), -c)
    left = [(-a, base), (-a, spring)] + [(c + rad * math.cos(t), spring + rad * math.sin(t))
                                       for t in np.linspace(-math.pi, end, 80)[1:]]
    left[-1] = (0.0, left[-1][1])
    return Polygon(left + [(-x, y) for x, y in reversed(left[:-1])])


def apex(width, spring, point=0.25):
    a = width / 2
    return spring - math.sqrt((a + point * a) ** 2 - (point * a) ** 2)


def onion(width, base, apex, bulge=1.12, waist=0.35):
    """قبة بصلية: تنتفخ فوق قاعدتها ثم تنحني إلى رأس مدبّب."""
    h = base - apex
    t = np.linspace(0, 1, 120)
    r = width / 2 * (bulge * np.sin(np.pi * np.clip(t * 1.05, 0, 1)) ** 0.8 * (1 - t) ** waist + (1 - t) ** 6 * 0.0)
    r[0] = width / 2
    left = [(-ri, base - ti * h) for ri, ti in zip(r, t)]
    left[-1] = (0.0, apex)
    return Polygon(left + [(-x, y) for x, y in reversed(left[:-1])])


def crescent(centre, radius, thick=0.42, turn=0.0):
    """هلال بفتحته إلى جهة turn: قرص يُطرح منه قرص مزاح."""
    c = np.asarray(centre, float)
    off = c + rot((1.0, 0.0), turn) * radius * thick
    return Point(*c).buffer(radius).difference(Point(*off).buffer(radius * 0.86))


def star_poly(centre, outer, inner, points, turn=-90.0):
    c = np.asarray(centre, float)
    return Polygon([c + rot((1.0, 0.0), turn + 180 * k / points) * (outer if k % 2 == 0 else inner)
                    for k in range(2 * points)])


def finish(mask):
    """قطعة واحدة مصلَّبة مسدودة الجدران الرقيقة."""
    solid = cd.solidify(mf.largest(mask))[0]
    return mf.brace((solid * 255).astype(np.uint8), 8)


# ---------------------------------------------------------------- 1) وردة الحلقة

def rosette_ring(r_in, r_out, count, open_r, rim_in=2.6, rim_out=2.2, beads=True):
    """حلقة من الوردة الثمانية ملفوفةً لفًّا مطابقًا، بحافتين مصمتتين وخرز حول المحيط."""
    span = count * math.log(r_out / r_in) / (2 * math.pi)
    warp = conformal(r_in, count)
    lines = strapwork((-0.6, -1, span + 0.6, count + 1), 1, warp=warp)
    outer = Point(0, 0).buffer(r_out, 256)
    if beads:
        outer = unary_union([outer] + [Point(*(rot((1, 0), k * 360 / count - 90) * (r_out + 0.4))).buffer(2.5, 48)
                                       for k in range(count)])
    hole = Point(0, 0).buffer(open_r, 256)
    field = outer.difference(hole)
    m = latticed(field, lines, [rim(Point(0, 0).buffer(r_out, 256), rim_out), rim(hole, rim_in, inward=False)])
    if beads:
        for k in range(count):
            cv2.circle(m, px(rot((1, 0), k * 360 / count - 90) * (r_out + 0.6)), int(0.9 * S), 0, -1, cv2.LINE_AA)
    return m


def ring_rosette():
    return rosette_ring(34.0, 57.0, 16, 31.4)


# ---------------------------------------------------------------- 2) المربّع الهندسي

def square_girih():
    """إطار مربّع بنقش الوردة الثمانية مستقيمًا: مراكز المثمّنات على خطّ وسط الإطار وفي زواياه الأربع."""
    cell = 47.5 / 3
    outer = box(-58, -58, 58, 58)
    corners = unary_union([star_poly((sx * 52.5, sy * 52.5), 9.5, 7.2, 8, -90 + 22.5) for sx in (-1, 1) for sy in (-1, 1)])
    outer = unary_union([outer, corners])
    hole = box(-35, -35, 35, 35)
    lines = strapwork((-62, -62, 62, 62), cell)
    return latticed(outer.difference(hole), lines, [rim(box(-58, -58, 58, 58), 2.4), rim(hole, 2.6, inward=False),
                                                    corners.difference(corners.buffer(-2.0))])


# ---------------------------------------------------------------- 3) المحراب

def arch_mihrab():
    """محراب بقوس مدبّب: شبكة الوردة الثمانية في كوشتيه وعموديه، وقاعدة بدرجتين، وهلال على رأسه."""
    outer = ogee(84, 0, 50)
    top = apex(84, 0)
    plinth = unary_union([box(-50, 52, 50, 60), box(-46, 47, 46, 52)])
    hole = ogee(54, 4, 40)
    lines = strapwork((-60, -70, 60, 62), 15.0, origin=(0, 4))
    finial = unary_union([box(-1.3, top - 7.5, 1.3, top + 1.5), Point(0, top - 4).buffer(2.8, 64),
                          crescent((0, top - 11), 4.4, turn=-90)])
    slots = unary_union([box(x - 2.4, 55.0, x + 2.4, 56.8) for x in range(-36, 37, 8)])
    solid = [rim(outer, 2.4), rim(hole, 2.6, inward=False), plinth.difference(slots), finial,
             rim(ogee(54 + 10, 4, 40), 1.2).difference(box(-60, 40.5, 60, 60))]
    return latticed(outer.difference(hole), lines, solid)


# ---------------------------------------------------------------- 4) الفانوس

def lantern():
    """فانوس رمضاني: حلقة تعليق، قبة مدبّبة مشبّكة بنجوم سداسية، جسم بنافذة مدبّبة للصورة، وقاعدة مخروطية."""
    hanger = Point(0, -56).buffer(5.6, 64).difference(Point(0, -56).buffer(3.2, 64))
    stem = box(-1.4, -52, 1.4, -48)
    dome = ogee(46, -24, -24, point=0.15).union(box(-23, -26, 23, -23))
    cap = box(-31, -23.5, 31, -18)
    body = box(-26, -18, 26, 36)
    belt = box(-31, 36, 31, 41)
    base = Polygon([(-25, 41), (25, 41), (15, 52), (-15, 52)])
    foot = box(-18, 52, 18, 57)
    shape = unary_union([hanger, stem, dome, cap, body, belt, base, foot])
    hole = ogee(32, 2, 30)
    lines = strapwork((-40, -50, 40, 60), 11.0, theta=60, tiling=hexagons, origin=(0, -10))
    trims = [rim(dome, 2.0), rim(body, 2.2), rim(base, 2.0), cap.difference(box(-28, -22, 28, -19.5)), belt,
             foot.difference(unary_union([Point(x, 54.5).buffer(1.0, 24) for x in (-12, -6, 0, 6, 12)])),
             hanger, stem, rim(hole, 2.6, inward=False)]
    # نجوم صغيرة مفرغة في الحزامين
    m = latticed(shape.difference(hole), lines, trims)
    for x in np.linspace(-24, 24, 7):
        paint(m, star_poly((x, 38.5), 1.6, 0.8, 4, -90), 0)
    return m


# ---------------------------------------------------------------- 5) المسجد

def mosque():
    """مسجد: قبة بصلية على رقبة، ومئذنتان بشرفتين، وقاعة بنافذة مدبّبة للصورة، ومنصّة؛ القبة والقاعة مشبّكتان."""
    platform = box(-58, 50, 58, 60)
    hall = box(-34, 2, 34, 50)
    drum = box(-24, -6, 24, 2)
    dome = onion(50, -5, -44)
    finial = unary_union([box(-1.2, -50, 1.2, -43), Point(0, -46.5).buffer(2.4, 48), crescent((0, -53.5), 4.0, turn=-90)])
    minarets = []
    for sx in (-1, 1):
        x = sx * 46
        shaft = box(x - 4.5, -30, x + 4.5, 50)
        balconies = unary_union([box(x - 7, -6, x + 7, -2.5), box(x - 6.5, -30, x + 6.5, -27)])
        top = Polygon([(x - 4.5, -30), (x + 4.5, -30), (x, -44)])
        link = box(min(x, sx * 34), 20, max(x, sx * 34), 50)
        minarets += [shaft, balconies, top, link, Point(x, -45.5).buffer(1.8, 32)]
    hole = ogee(40, 18, 44)
    lines = strapwork((-40, -50, 40, 52), 13.0, origin=(0, 2))
    field = unary_union([dome, hall]).difference(hole)
    trims = [rim(dome, 2.0), rim(hall, 2.2), drum.difference(unary_union([box(x - 1.6, -4, x + 1.6, 0.2)
                                                                       for x in range(-18, 19, 6)])),
             platform.difference(unary_union([star_poly((x, 55), 2.0, 1.0, 4, -90) for x in range(-50, 51, 10)])),
             finial, rim(hole, 2.6, inward=False)]
    for sx in (-1, 1):
        x = sx * 46
        windows = unary_union([translate(ogee(3.4, y, y + 6), x, 0) for y in (-20, 8, 26)])
        trims += [unary_union(minarets[(0 if sx < 0 else 5):(5 if sx < 0 else 10)]).difference(windows),
                  Point(x, -45.5).buffer(1.8, 32)]
    return latticed(field, lines, trims)


# ---------------------------------------------------------------- 6) طبقتان: وردة فوق صحن مزهّر

def layered_back():
    """الطبقة الخلفية: صحن بحافة من ست عشرة بتلة ونجوم ثمانية مفرغة بين البتلات، وفتحة أضيق من الأمامية."""
    petals = unary_union([Point(*(rot((1, 0), k * 22.5 - 90) * 52)).buffer(8.4, 64) for k in range(16)])
    disc = unary_union([Point(0, 0).buffer(54, 256), petals])
    m = paint(blank(), disc.difference(Point(0, 0).buffer(31.5, 256)))
    for k in range(16):
        paint(m, star_poly(rot((1, 0), k * 22.5 - 90) * 55.5, 3.0, 2.3, 8, k * 22.5 - 90 + 11.25), 0)
        cv2.circle(m, px(rot((1, 0), k * 22.5 - 90 + 11.25) * 52.2), int(1.0 * S), 0, -1, cv2.LINE_AA)
    return m


def layered_front():
    """الطبقة الأمامية: حلقة الوردة نفسها أصغر، تظهر من تحتها بتلات الخلفية وحافتها الداخلية."""
    return rosette_ring(36.0, 50.5, 20, 33.0, beads=False)


# ---------------------------------------------------------------- 7) ماندالا بطبقات (من المكتبة)

MANDALA = mf.LIB / "Multilayer-Mandala-Wall-Art-10-160781363" / "SVG"


def mandala_layer(n, open_r=26.0):
    """طبقة n من «Multilayer Mandala Wall Art 10» بالمقياس المشترك بين الطبقات، بفتحة في وسطها."""
    import fitz

    full = fitz.open(str(MANDALA / "Layer 1.svg"))[0].get_drawings()[0]["rect"]  # حدود الطبقة الكبرى لا الصفحة
    src = fitz.open(str(MANDALA / f"Layer {n}.svg"))[0]
    k = 120.0 / max(full.width, full.height)
    mask = blank()
    for drawing in src.get_drawings():
        path = []
        for item in drawing["items"]:
            kind, pts = item[0], item[1:]
            start = np.array([pts[0].x, pts[0].y])
            if path and np.hypot(*(path[-1] - start)) > 1e-3:
                mf_fill(mask, path, full, k)
                path = []
            if not path:
                path.append(start)
            if kind == "l":
                path.append(np.array([pts[1].x, pts[1].y]))
            elif kind == "c":
                p0, c1, c2, p3 = (np.array([q.x, q.y]) for q in pts)
                for t in np.linspace(0, 1, 17)[1:]:
                    path.append((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * c1 + 3 * (1 - t) * t ** 2 * c2 + t ** 3 * p3)
            elif kind == "re":
                r = pts[0]
                path += [np.array(p) for p in ((r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1))]
        if path:
            mf_fill(mask, path, full, k)
    return mask


def mf_fill(mask, path, full, k):
    """يقلب ما تحت المسار (فردي وزوجي) بإحداثيات الطبقة الأولى المشتركة."""
    if len(path) < 3:
        return
    centre = np.array([full.x0 + full.width / 2, full.y0 + full.height / 2])
    one = blank()
    cv2.fillPoly(one, [np.array([px(q) for q in (np.array(path) - centre) * k])], 255, cv2.LINE_AA)
    mask[:] = np.where(one > 127, 255 - mask, mask)


def mandala_frame(n, thick=0.15, open_r=19.0):
    """طبقة الماندالا إطارًا: أكبر جزء متصل، مغلَّظة، بفتحة 38 مم تخترق الطبقات كلها (للعليا فتحتها الأوسع)."""
    mask = mf.thicken(mf.largest(mandala_layer(n)), thick)
    cv2.circle(mask, px((0, 0)), int(open_r * S), 0, -1, cv2.LINE_AA)
    return mask


# ---------------------------------------------------------------- القائمة والتصدير

DESIGNS = {
    "ring-rosette": ring_rosette,
    "square-girih": square_girih,
    "arch-mihrab": arch_mihrab,
    "lantern": lantern,
    "mosque": mosque,
}
LAYERED = {
    "layered-rosette": (layered_back, layered_front),
    # الخلفية 6 مصمتة، والوسطى 3، والعليا 1 (ترتيب الملف: 1 أعلى الطبقات و6 أسفلها)
    "layered-mandala": (lambda: mandala_frame(6), lambda: mandala_frame(3), lambda: mandala_frame(1)),
}


def export_true(name, mask, size_mm):
    """تصدير بالمقاس الحقيقي على اللوحة (لا يُمدّ إلى 120)، كي تتطابق الطبقات فوق بعضها."""
    keep = mf.SIZE_MM
    mf.SIZE_MM = size_mm
    try:
        return mf.export(name, mask)
    finally:
        mf.SIZE_MM = keep


def extent(mask):
    ys, xs = np.nonzero(mask > 127)
    return max(xs.max() - xs.min(), ys.max() - ys.min()) / S


def stack_preview(layers, size=900, margin=50):
    """معاينة الطبقات متراكبة: كل طبقة أفتح من التي تحتها، وظل كل طبقة على ما تحتها."""
    span = max(extent(m) for m in layers)
    k = (size - 2 * margin) / (span * S)
    img = np.full((size, size, 3), (240, 236, 232), np.float32)
    tones = [((150, 98, 72), (96, 58, 40)), ((214, 166, 136), (160, 108, 80)), ((248, 222, 202), (214, 166, 136))]
    for i, m in enumerate(layers):
        small = cv2.resize(m, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        h, w = small.shape
        canvas = np.zeros((size, size), np.float32)
        y0, x0 = (size - h) // 2, (size - w) // 2
        canvas[max(y0, 0):y0 + h, max(x0, 0):x0 + w] = small[max(-y0, 0):, max(-x0, 0):][:size, :size] / 255
        shadow = np.roll(canvas, (5, 5), axis=(0, 1))
        img = img * (1 - 0.35 * shadow[..., None])
        shade = np.linspace(0, 1, size)[:, None, None]
        top, bottom = tones[min(i, 2)]
        tone = np.array(top) * (1 - shade) + np.array(bottom) * shade
        img = img * (1 - canvas[..., None]) + tone * canvas[..., None]
    return Image.fromarray(img.astype(np.uint8))


if __name__ == "__main__":
    names = sys.argv[1:] or list(DESIGNS) + list(LAYERED)
    previews = {}
    for n in names:
        if n in DESIGNS:
            previews[n] = mf.export(n, finish(DESIGNS[n]()))
        else:
            layers = [finish(f()) for f in LAYERED[n]]
            for i, m in enumerate(layers, 1):
                export_true(f"{n}-layer{i}", m, extent(m))
            previews[n] = stack_preview(layers)
            previews[n].save(OUT / f"misk-frame-{n}-stack-preview.png")
    if names == list(DESIGNS) + list(LAYERED):
        mf.sheet(list(previews.values()), "frames-v2-contact-sheet.png", cols=4)
