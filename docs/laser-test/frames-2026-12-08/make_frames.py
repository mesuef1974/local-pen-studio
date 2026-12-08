"""إطارات قص بالليزر بقطعة واحدة على ترتيب الإطار الزهري المعتمد: إطار بلا اسم، خط أحمر 0.1، أطول ضلع 120 مم.

ثلاثة دائرية (غار، هلال ونجمة، هندسي) وثلاثة مستطيلة يعلوها نصف دائرة (زهري، مشربية، غار).
يستورد أدوات cut_design.py للقراءة فقط (الورقة، والتصليب، وقياس العنق) ولا يعدّله. الوحدات مليمترات.
التشغيل: python make_frames.py [اسم ...]
"""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, r"D:\local-pen-studio\flux-studio")
import cut_design as cd  # noqa: E402

S = cd.S
cd.SIDE = int(160 * S)  # لوحة أكبر من 136 مم لتتسع للقوس وزخارفه
cd.C = cd.SIDE // 2
SIDE = cd.SIDE
px, line, fill, smooth, leaf, unit = cd.px, cd.line, cd.fill, cd.smooth, cd.leaf, cd.unit
OUT = Path(__file__).resolve().parent
SIZE_MM = 120.0
MIN_NECK = 1.6


def blank():
    return np.zeros((SIDE, SIDE), np.uint8)


def deg(v):
    return math.degrees(math.atan2(v[1], v[0]))


class Track:
    """خط وسط الشريط، مُقاسًا بطول القوس: at(s) يعيد النقطة والمماس."""

    def __init__(self, pts):
        self.pts = np.asarray(pts, float)
        seg = np.linalg.norm(np.diff(self.pts, axis=0), axis=1)
        self.cum = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = float(self.cum[-1])

    def at(self, s):
        s = float(np.clip(s, 0, self.length))
        i = min(int(np.searchsorted(self.cum, s, side="right") - 1), len(self.pts) - 2)
        d = self.pts[i + 1] - self.pts[i]
        n = np.linalg.norm(d)
        t = (s - self.cum[i]) / n if n else 0.0
        return self.pts[i] + t * d, d / n

    def span(self, s0, s1, n=80):
        return [self.at(s)[0] for s in np.linspace(s0, s1, n)]


def circle_half(r):
    """من أسفل الدائرة (90°) صعودًا على يسارها إلى أعلاها (270°)."""
    return Track([r * unit(a) for a in np.linspace(90, 270, 900)])


def arch_half(am, yc, ybm):
    """من منتصف القاعدة يسارًا إلى الزاوية، ثم صعودًا إلى مولد القوس، ثم على القوس إلى قمته."""
    bottom = [(x, ybm) for x in np.linspace(0, -am, 300)]
    side = [(-am, y) for y in np.linspace(ybm, yc, 300)][1:]
    arc = [(am * math.cos(math.radians(t)), yc + am * math.sin(math.radians(t))) for t in np.linspace(180, 270, 400)][1:]
    return Track(bottom + side + arc)


def arch_outline(a, yc, yb):
    arc = [(a * math.cos(math.radians(t)), yc + a * math.sin(math.radians(t))) for t in np.linspace(180, 360, 400)]
    return [(-a, yb)] + arc + [(a, yb)]


def arch_band(mask, a, yc, yb, w):
    """إزاحة الشكل إلى الداخل بعرض الشريط هي الشكل نفسه بنصف قطر a-w وقاعدة yb-w: عرض ثابت وزوايا نظيفة."""
    fill(mask, arch_outline(a, yc, yb))
    cv2.fillPoly(mask, [np.array([px(p) for p in arch_outline(a - w, yc, yb - w)])], 0, cv2.LINE_AA)


def ring(mask, rin, rout):
    cv2.circle(mask, px((0, 0)), int(rout * S), 255, -1, cv2.LINE_AA)
    cv2.circle(mask, px((0, 0)), int(rin * S), 0, -1, cv2.LINE_AA)


def outward(p, d, inside):
    n = np.array([-d[1], d[0]])
    return -n if inside(p + n * 0.5) else n


def spread(s0, s1, step):
    """مواضع متساوية بين s0 وs1 لا تقع على طرفيهما (فلا ثقب على زاوية ولا على حدّ زخرفة)."""
    n = max(1, round((s1 - s0) / step))
    return [s0 + (k + 0.5) * (s1 - s0) / n for k in range(n)]


def holes(mask, track, ranges, step, r):
    for s0, s1 in ranges:
        for s in spread(s0, s1, step):
            cv2.circle(mask, px(track.at(s)[0]), int(r * S), 0, -1, cv2.LINE_AA)


def leaf_at(mask, track, inside, s, lean, length, width, offset=0.0, forward=1):
    """ورقة عند s: lean صفر يعني على امتداد الشريط، و90 عموديًّا إلى الخارج."""
    p, d = track.at(s)
    n = outward(p, d, inside)
    v = math.cos(math.radians(lean)) * d * forward + math.sin(math.radians(lean)) * n
    leaf(mask, p + n * offset, deg(v), length, width)


def flower(mask, centre, radius, turn, tie=None):
    """زهرة cut_design نفسها، لكن رباطها يتبع الشريط الذي تقع عليه أيًّا كان شكله لا دائرة MID."""
    centre = np.asarray(centre, float)
    petals = []
    for k in range(5):
        u = unit(turn + 72 * k)
        v = np.array([-u[1], u[0]])
        petals.append(smooth(np.array([centre + u * r * radius + v * s * radius for r, s in (
            (0.15, 0.10), (0.45, 0.31), (0.72, 0.43), (0.93, 0.37), (1.02, 0.20), (0.92, 0.0),
            (1.02, -0.20), (0.93, -0.37), (0.72, -0.43), (0.45, -0.31), (0.15, -0.10))])))
    large = radius > 10
    for shape in petals:
        cv2.polylines(mask, [np.array([px(p) for p in shape])], True, 0, int((2.2 if large else 1.6) * S), cv2.LINE_AA)
    if tie is not None:
        line(mask, tie, 3.0)
    for shape in petals:
        fill(mask, shape)
    cv2.circle(mask, px(centre), int(radius * 0.40 * S), 255, -1, cv2.LINE_AA)
    cv2.circle(mask, px(centre), int(radius * 0.20 * S), 0, -1, cv2.LINE_AA)
    for k in range(5 if large else 0):
        u = unit(turn + 72 * k + 36)
        line(mask, [centre + u * radius * 0.34, centre + u * radius * 0.80], 1.0, 0)
        v = unit(turn + 72 * k)
        line(mask, [centre + v * radius * 0.34, centre + v * radius * 0.62], 0.9, 0)


def star(centre, outer, inner, points, turn):
    return [np.asarray(centre, float) + unit(turn + 180 * k / points) * (outer if k % 2 == 0 else inner)
            for k in range(2 * points)]


def medallion(mask, centre, radius, turn):
    """نجمة ثمانية (خاتم) بنافذة نجمية في قلبها."""
    fill(mask, star(centre, radius, radius * 0.7654, 8, turn))
    # نافذة نجمية لا حدّ مغلق: الحدّ المغلق يفصل قلب النجمة جزيرةً تسقط عند القص
    hole = star(centre, radius * 0.52, radius * 0.52 * 0.7654, 8, turn)
    cv2.fillPoly(mask, [np.array([px(p) for p in hole])], 0, cv2.LINE_AA)


def laurel(mask, track, inside, s0, s1, w, step=5.0, length=9.0, width=4.2, forward=1):
    """غصن غار: أوراق متناوبة على جانبي الشريط بميل ثابت نحو اتجاه السير، ثم يُعاد وصل الشريط تحتها."""
    for k, s in enumerate(np.arange(s0, s1, step)):
        side = 1 if k % 2 == 0 else -1
        leaf_at(mask, track, inside, s, side * 38, length, width, offset=side * (w / 2 - 0.6), forward=forward)
    leaf_at(mask, track, inside, s1 + 1.5, 0, length + 1.5, width - 0.4, forward=forward)
    lo, hi = sorted((s0 - 2, s1))
    line(mask, track.span(lo, hi), w - 1.4)


def bow(mask, knot):
    """فيونكة: عروة وذيل (اليمنى من المرآة) وعقدة."""
    knot = np.asarray(knot, float)
    centre = knot + np.array([-7.2, 1.6])  # تحت خط الشريط قليلًا كي لا يقترب ثقب العروة من فتحة الإطار
    cv2.ellipse(mask, px(centre), (int(7.6 * S), int(4.8 * S)), -12, 0, 360, 255, -1, cv2.LINE_AA)
    cv2.ellipse(mask, px(centre + np.array([-1.2, 0.4])), (int(3.6 * S), int(1.6 * S)), -12, 0, 360, 0, -1, cv2.LINE_AA)
    leaf(mask, knot + np.array([-1.5, 2.0]), 118, 12, 4.6)
    cv2.circle(mask, px(knot), int(3.2 * S), 255, -1, cv2.LINE_AA)
    cv2.circle(mask, px(knot + np.array([-5.0, 7.2])), int(2.8 * S), 255, -1, cv2.LINE_AA)  # يسدّ الجيب بين العروة والذيل


def mirror_left(mask):
    """النصف الأيسر يُنسخ على الأيمن (نسخ لا جمع، كي لا يملأ الشريطُ الأيمن قطوعَ الأيسر)."""
    half = SIDE // 2
    mask[:, half:] = np.fliplr(mask[:, :half])
    return mask


# ---------------------------------------------------------------- الدائرية

def circle_laurel():
    rin, rout = 45.0, 49.5
    rm = (rin + rout) / 2
    track = circle_half(rm)
    inside = lambda p: np.hypot(*p) < rm  # noqa: E731
    mask = blank()
    ring(mask, rin, rout)
    laurel(mask, track, inside, 11, 126, rout - rin)
    bow(mask, (0.0, rm))
    return mirror_left(mask)


def circle_crescent():
    rout, rin, shift = 51.0, 42.0, 7.0  # هلال مغلق: أرقّه 2 مم عند النجمة وأثخنه 16 مم مقابلها
    c_in = unit(-45) * shift
    mask = blank()
    cv2.circle(mask, px((0, 0)), int(rout * S), 255, -1, cv2.LINE_AA)
    cv2.circle(mask, px(c_in), int(rin * S), 0, -1, cv2.LINE_AA)
    # ثقوب متدرّجة على وسط الهلال: تكبر حيث يثخن وتختفي قرب الطرفين، متناظرة حول محوره
    def inner_edge(angle):
        u = unit(angle)
        uc = float(u @ c_in)
        return u, uc + math.sqrt(uc ** 2 - shift ** 2 + rin ** 2)

    offset = 0.0
    while offset < 170:
        u, t = inner_edge(135 + offset)
        thick = rout - t
        dia = min(0.40 * thick, 5.6)
        if thick >= 7.0 and dia >= 2.4:
            for sign in ((1,) if offset == 0 else (1, -1)):
                v, t2 = inner_edge(135 + sign * offset)
                cv2.circle(mask, px(v * (rout + t2) / 2), int(dia / 2 * S), 0, -1, cv2.LINE_AA)
        offset += math.degrees((max(dia, 2.4) + 3.2) / ((rout + t) / 2))
    centre = unit(-45) * 50.0
    fill(mask, star(centre, 12.5, 5.4, 5, -45))
    cv2.circle(mask, px(centre), int(2.4 * S), 0, -1, cv2.LINE_AA)
    return mask


def circle_geometric():
    rin, rout = 44.0, 51.0
    rm = (rin + rout) / 2
    mask = blank()
    ring(mask, rin, rout)
    keys = (0, 90, 180, 270)
    near = lambda a, gap: min(abs((a - k + 180) % 360 - 180) for k in keys) < gap  # noqa: E731
    for k in range(32):
        a = k * 11.25
        if near(a, 13):
            continue
        cv2.circle(mask, px(unit(a) * 51.0), int(3.3 * S), 255, -1, cv2.LINE_AA)
        cv2.circle(mask, px(unit(a) * 51.2), int(1.25 * S), 0, -1, cv2.LINE_AA)
    for k in range(32):  # على خطوة الأهداب نفسها وبنصفها، كي لا يقع ثقب الشريط تحت ثقب هدب فيرقّ ما بينهما
        a = k * 11.25 + 5.625
        if not near(a, 15):
            cv2.circle(mask, px(unit(a) * rm), int(1.3 * S), 0, -1, cv2.LINE_AA)
    for a in keys:
        medallion(mask, unit(a) * rm, 10.5, a)
    return mask


# ---------------------------------------------------------------- القوس

def arch_inside(am, yc, ybm):
    def inside(p):
        x, y = p
        if y >= yc:
            return abs(x) < am and y < ybm
        return math.hypot(x, y - yc) < am
    return inside


def arch_floral():
    a, w, yc, yb = 42.0, 8.0, -12.0, 46.0
    am, ybm = a - w / 2, yb - w / 2
    track = arch_half(am, yc, ybm)
    inside = arch_inside(am, yc, ybm)
    corner, L = am, track.length
    mask = blank()
    arch_band(mask, a, yc, yb, w)
    holes(mask, track, [(0, corner - 17), (corner + 20, L - 40)], 6.6, 1.7)
    # عنقود القمة ينحدر يسارًا (والمرآة تكمله)
    for s, lean, length, width in ((L - 13, 22, 13, 6.2), (L - 19, 58, 11, 5.4), (L - 25, 30, 14, 6.8),
                                   (L - 31, 64, 10, 5.0)):
        leaf_at(mask, track, inside, s, lean, length, width, offset=1.0, forward=-1)
    # عنقود الزاوية: أوراق تصعد الجانب وأخرى تمضي على القاعدة
    for s, lean, length, width, fwd in ((corner + 13, 30, 13, 6.2, 1), (corner + 19, 62, 10, 5.2, 1),
                                        (corner + 25, 26, 12, 5.8, 1), (corner - 12, 34, 12, 6.0, -1),
                                        (corner - 17, 66, 9, 4.8, -1)):
        leaf_at(mask, track, inside, s, lean, length, width, offset=1.0, forward=fwd)
    line(mask, track.span(L - 40, L), 3.2)
    line(mask, track.span(corner - 20, corner + 30), 3.2)
    p, _ = track.at(L - 37)
    flower(mask, p, 6.4, 40, tie=track.span(L - 47, L - 27))
    p, _ = track.at(corner + 30)
    flower(mask, p, 6.0, 10, tie=track.span(corner + 21, corner + 39))
    flower(mask, (-am - 1.4, ybm + 1.4), 10.8, 99, tie=track.span(corner - 15, corner + 15))
    flower(mask, track.at(L)[0] + np.array([0, -1.0]), 11.5, -90, tie=track.span(L - 15, L))
    return mirror_left(mask)


def arch_mashrabiya():
    a, w, yc, yb = 42.0, 10.0, -12.0, 46.0
    am, ybm = a - w / 2, yb - w / 2
    track = arch_half(am, yc, ybm)
    corner, L = am, track.length
    spring = corner + (ybm - yc)
    mask = blank()
    arch_band(mask, a, yc, yb, w)
    # شبكة المعينات (المشربية) في قناة الشريط، وحافتان مصمتتان 3 مم
    for s0, s1 in ((0, corner - 8), (corner + 15, spring - 6), (spring + 6, L - 12)):
        for s in spread(s0, s1, 7.4):
            p, d = track.at(s)
            n = np.array([-d[1], d[0]])
            fill_pts = [p + d * 2.5, p + n * 2.0, p - d * 2.5, p - n * 2.0]
            cv2.fillPoly(mask, [np.array([px(q) for q in fill_pts])], 0, cv2.LINE_AA)
    # قاعدة العمود: درجتان إلى الخارج
    fill(mask, [(-a - 4.5, yb), (-a - 4.5, yb - 7), (-a + w, yb - 7), (-a + w, yb)])
    fill(mask, [(-a - 2.5, yb - 7), (-a - 2.5, yb - 15), (-a + w, yb - 15), (-a + w, yb - 7)])
    cv2.circle(mask, px((-a + 1.2, yb - 11)), int(1.3 * S), 0, -1, cv2.LINE_AA)
    # تاج العمود عند مولد القوس
    fill(mask, [(-a - 3.2, yc + 4.5), (-a - 3.2, yc - 2), (-a, yc - 2), (-a, yc + 4.5)])
    fill(mask, [(-a - 4.8, yc - 2), (-a - 4.8, yc - 4.2), (-a, yc - 4.2), (-a, yc - 2)])
    # حجر القفل: خاتم ثماني تعلوه قبة صغيرة
    top = track.at(L)[0]
    medallion(mask, top, 10.0, -90)
    line(mask, [top + np.array([0, -9.0]), top + np.array([0, -12.6])], 2.4)
    cv2.circle(mask, px(top + np.array([0, -14.4])), int(2.9 * S), 255, -1, cv2.LINE_AA)
    return mirror_left(mask)


def arch_laurel():
    a, w, yc, yb = 42.0, 5.0, -12.0, 46.0
    am, ybm = a - w / 2, yb - w / 2
    track = arch_half(am, yc, ybm)
    inside = arch_inside(am, yc, ybm)
    corner, L = am, track.length
    mask = blank()
    arch_band(mask, a, yc, yb, w)
    laurel(mask, track, inside, corner + 6, L - 11, w)
    bow(mask, track.at(0)[0])
    flower(mask, track.at(L)[0] + np.array([0, -0.6]), 6.8, -90, tie=track.span(L - 10, L))
    return mirror_left(mask)


# ---------------------------------------------------------------- المقتبسة من مكتبة التصاميم المرخّصة
# تُقرأ ملفات PDF المرافقة لكل تصميم (قراءة فقط) وتُملأ مساراتها بقاعدة الفردي والزوجي على لوحة المولّد نفسها.

LIB = Path(r"D:\OneDrive_2_11-20-2026\Decor")
SOURCES = {
    "mirror": LIB / "Floral-Rectangle-Mirror-Frame-Laser-162024444" / "wall mirror (41).pdf",
    "luxury": LIB / "Luxury-Islamic-Design-Cricut-SVG-157468176" / "Islamic design path.pdf",
    "refined": LIB / "Refined-Islamic-Design-Glowforge-File-157468282" / "islamic design vector.pdf",
    "rococo": LIB / "Rococo-Black-Islamic-Desig-SVG-157466883" / "Black islamic design line.pdf",
}


def subpaths(pdf):
    """المسارات المغلقة في الصفحة الأولى نقاطًا بوحدات الصفحة (المنحنيات مقسومة 16 قطعة)."""
    import fitz  # PyMuPDF: لا يلزم إلا هنا

    out = []
    for drawing in fitz.open(pdf)[0].get_drawings():
        current = []
        for item in drawing["items"]:
            kind, pts = item[0], item[1:]
            start = np.array([pts[0].x, pts[0].y])
            if current and np.hypot(*(current[-1] - start)) > 1e-3:
                out.append(np.array(current))
                current = []
            if not current:
                current.append(start)
            if kind == "l":
                current.append(np.array([pts[1].x, pts[1].y]))
            elif kind == "c":
                p0, c1, c2, p3 = (np.array([q.x, q.y]) for q in pts)
                for t in np.linspace(0, 1, 17)[1:]:
                    current.append((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * c1 + 3 * (1 - t) * t ** 2 * c2 + t ** 3 * p3)
        if current:
            out.append(np.array(current))
    return [p for p in out if len(p) > 2]


def imported(key, long_mm, drop=0):
    """التصميم في وسط اللوحة وأطول ضلعيه long_mm؛ drop يُسقط المسارات من الثاني إلى drop+1 بالمساحة (حواف داخلية زائدة)."""
    paths = subpaths(SOURCES[key])
    every = np.vstack(paths)
    low, high = every.min(axis=0), every.max(axis=0)
    k = long_mm / (high - low).max()
    centre = (low + high) / 2
    paths = sorted(paths, key=lambda p: -np.ptp(p, axis=0).prod())
    paths = paths[:1] + paths[1 + drop:]
    mask = blank()
    for p in paths:  # الفردي والزوجي: كل مسار يقلب ما تحته
        one = blank()
        cv2.fillPoly(one, [np.array([px(q) for q in (p - centre) * k])], 255, cv2.LINE_AA)
        mask = cv2.bitwise_xor(mask, (one > 127).astype(np.uint8) * 255)
    return mask


def largest(mask):
    """الجزر العائمة (نقاط ولهب الملصقات) تسقط عند القص: يبقى أكبر جزء متصل."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats((mask > 127).astype(np.uint8), 8)
    keep = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return np.where(labels == keep, 255, 0).astype(np.uint8)


def thicken(mask, mm):
    """يُغلَّظ كل خط بمقدار mm على كل جانب حتى يبلغ عنقه الحد الأدنى."""
    r = max(1, int(round(mm * S)))
    return cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))


def brace(mask, rounds=4):
    """جدار أرقّ من MIN_NECK بين فراغين (أطراف الضفائر حيث يمرّ خيط تحت آخر) يُسدّ بقرص عند أرقّ نقطة فيه،
    فيتّسع الجدار هناك وحده ولا يتغيّر باقي الرسم. يتكرّر حتى لا يبقى جدار رقيق أو تنفد الجولات."""
    for _ in range(rounds):
        solid = (mask > 127).astype(np.uint8)
        holes = cv2.connectedComponents(1 - solid, connectivity=4)[1]
        count, merged, stats, _ = cv2.connectedComponentsWithStats(1 - cd.shrunk(solid, MIN_NECK), 4)
        fixed = 0
        for k in range(1, count):
            x, y, w, h = (int(v) for v in stats[k, :4])
            ys, xs = slice(max(y - 2, 0), y + h + 2), slice(max(x - 2, 0), x + w + 2)
            box, part = holes[ys, xs], merged[ys, xs] == k
            inside = [i for i in np.unique(box[part & (solid[ys, xs] == 0)]) if i > 0]
            if len(inside) < 2:
                continue
            # يكفي سدّ أقرب نقطة بين كل فراغ وأقرب جيرانه داخل هذا الجزء المندمج
            for i in inside:
                me = (box == i).astype(np.uint8)
                others = ((box > 0) & (box != i) & np.isin(box, inside)).astype(np.uint8)
                if not others.any():
                    continue
                gap = cv2.distanceTransform(1 - me, cv2.DIST_L2, 5)
                oy, ox = np.nonzero(others)
                j = int(np.argmin(gap[oy, ox]))
                if gap[oy[j], ox[j]] > 2 * cd.reach(MIN_NECK) + 2:  # الجدار يجتاز اختبار العنق نفسه
                    continue
                py, px_ = oy[j], ox[j]
                d2 = cv2.distanceTransform(1 - (box == box[py, px_]).astype(np.uint8), cv2.DIST_L2, 5)
                my, mx = np.nonzero(me)
                t = int(np.argmin(d2[my, mx]))
                cx, cy = (mx[t] + px_) / 2 + xs.start, (my[t] + py) / 2 + ys.start
                cv2.circle(mask, (int(cx), int(cy)), int(MIN_NECK * 0.65 * S), 255, -1, cv2.LINE_AA)
                fixed += 1
        if not fixed:
            break
    return mask


def window(mask, radius, rim):
    """فتحة دائرية في قلب الزخرفة يحيط بها إطار مصمت يمسك أطراف الشبكة المقطوعة."""
    ring(mask, radius, radius + rim)
    cv2.circle(mask, px((0, 0)), int(radius * S), 0, -1, cv2.LINE_AA)
    return mask


def adapted(key, thick, opening=0.0, drop=0):
    """التصميم المستورد قطعةً واحدة: أكبر جزء متصل، مغلَّظًا حتى عنقه، بفتحته إن طُلبت، ثم مصلَّبًا ومسدود الجدران الرقيقة."""
    mask = largest(imported(key, 120, drop))
    mask = thicken(mask, thick)
    if opening:
        mask = window(mask, opening, 3.0)
    solid = cd.solidify(largest(mask))[0]
    return brace((solid * 255).astype(np.uint8), 8)


def rect_mirror():
    """إطار المرآة الزهري (Floral Rectangle Mirror Frame) بفتحة واحدة: تُسقط الحافتان الداخليتان الأوليان لأن ما بين
    الثلاث حلقة رقيقة تنفصل، فتبقى الثالثة فتحةً. صُمّم لمرآة كبيرة، فيُغلَّظ 0.35 مم من كل جانب عند 120 مم."""
    return adapted("mirror", 0.35, drop=2)


def circle_rosette():
    """وردة «Refined Islamic Design»: نجمة اثنتا عشرية تحيطها أقواس وحلزونات، بفتحة 60 مم في قلبها."""
    return adapted("refined", 0.15, opening=30.0)


def circle_lattice():
    """شبكة «Luxury Islamic Design» المضفورة: خطوطها 1.45 مم فتُغلَّظ 0.3 مم من كل جانب، بفتحة 60 مم."""
    return adapted("luxury", 0.3, opening=30.0)


def square_rococo():
    """مربّع «Rococo Islamic Design» بأقواسه الأربعة المدبّبة وعُقده، بفتحة 48 مم في قلبه."""
    return adapted("rococo", 0.15, opening=24.0)


DESIGNS = {
    "circle-laurel": circle_laurel,
    "circle-crescent": circle_crescent,
    "circle-geometric": circle_geometric,
    "arch-floral": arch_floral,
    "arch-mashrabiya": arch_mashrabiya,
    "arch-laurel": arch_laurel,
    "rect-mirror": rect_mirror,
    "circle-rosette": circle_rosette,
    "circle-lattice": circle_lattice,
    "square-rococo": square_rococo,
}
ORIGINAL = list(DESIGNS)[:6]


# ---------------------------------------------------------------- التصدير والفحص

def render(shapes, width, height, size=900, margin=50):
    """المعاينة تُرسم من المضلعات نفسها التي تذهب إلى ملف القص."""
    k = (size - 2 * margin) / max(width, height)
    ox, oy = (size - width * k) / 2, (size - height * k) / 2
    polys = [np.round((sh * k + (ox, oy)) * 16).astype(np.int32) for sh in shapes]
    solid, shadow = np.zeros((size, size), np.uint8), np.zeros((size, size), np.uint8)
    cv2.fillPoly(solid, polys, 255, cv2.LINE_AA, shift=4)
    cv2.fillPoly(shadow, [p + 6 * 16 for p in polys], 255, cv2.LINE_AA, shift=4)
    img = np.full((size, size, 3), (240, 236, 232), np.float32)
    img = img * (1 - shadow[..., None] / 255) + np.array((200, 192, 185)) * (shadow[..., None] / 255)
    shade = np.linspace(0, 1, size)[:, None, None]
    rose = np.array((232, 190, 165)) * (1 - shade) + np.array((170, 115, 90)) * shade
    img = img * (1 - solid[..., None] / 255) + rose * (solid[..., None] / 255)
    return Image.fromarray(img.astype(np.uint8))


def export(name, mask):
    raw = (cv2.GaussianBlur(mask, (9, 9), 0) > 127).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(raw, 8)
    loose = sorted((stats[1:, cv2.CC_STAT_AREA] / S ** 2).round(1).tolist(), reverse=True)[1:]
    solid, struts, weak = cd.solidify(mask)
    edge = bool(solid[0].any() or solid[-1].any() or solid[:, 0].any() or solid[:, -1].any())
    pieces = cv2.connectedComponents(solid, connectivity=8)[0] - 1
    contours, _ = cv2.findContours(solid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    shapes = [cv2.approxPolyDP(c, 1.2, True)[:, 0, :] / S for c in contours]
    every = np.vstack(shapes)
    low, size = every.min(axis=0), every.max(axis=0) - every.min(axis=0)
    scale = SIZE_MM / size.max()
    shapes = [(sh - low) * scale for sh in shapes]
    width, height = size * scale
    neck = cd.thinnest(solid) * scale
    # جسور بين ثقبين أو حلقة رقيقة لا يراها thinnest: يُنحت الجسم بالحد الأدنى فإن اتصل فراغان نقص عددهما
    gaps = lambda m: cv2.connectedComponents(1 - m, connectivity=4)[0] - 1  # noqa: E731
    webs = gaps(solid) - gaps(cd.shrunk(solid, MIN_NECK / scale))

    def svg(mirror):
        parts = []
        for pts in shapes:
            if mirror:
                pts = np.column_stack([width - pts[:, 0], pts[:, 1]])
            parts.append("M" + " L".join(f"{x:.3f},{y:.3f}" for x, y in pts) + " Z")
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
                f'viewBox="0 0 {width:.3f} {height:.3f}"><path fill="none" stroke="#ff0000" stroke-width="0.1" '
                f'd="{" ".join(parts)}"/></svg>\n')

    tag = f"misk-frame-{name}-{int(SIZE_MM)}mm"
    (OUT / f"{tag}.svg").write_text(svg(False), encoding="utf-8")
    (OUT / f"{tag}-mirrored.svg").write_text(svg(True), encoding="utf-8")
    preview = render(shapes, width, height)
    preview.save(OUT / f"{tag}-preview.png")
    ok = pieces == 1 and not [a for a in loose if a >= 3.0] and struts == 0 and weak == 0 and not edge and neck >= MIN_NECK
    print(f"{'OK  ' if ok else 'FAIL'} {name}: {width:.1f}x{height:.1f} mm, pieces={pieces}, loose_before={loose}, "
          f"struts={struts}, weak={weak}, edge={edge}, neck={neck:.2f} mm, holes={len(shapes) - 1}, thin_webs={webs}", flush=True)
    return preview


def sheet(previews, name="frames-contact-sheet.png", cols=3):
    cell = 600
    rows = -(-len(previews) // cols)
    img = Image.new("RGB", (cell * cols, cell * rows), (240, 236, 232))
    for i, p in enumerate(previews):
        img.paste(p.resize((cell, cell), Image.LANCZOS), ((i % cols) * cell, (i // cols) * cell))
    img.save(OUT / name)


if __name__ == "__main__":
    names = sys.argv[1:] or list(DESIGNS)
    previews = dict(zip(names, (export(n, DESIGNS[n]()) for n in names)))
    if names == list(DESIGNS):
        sheet([previews[n] for n in ORIGINAL])
        sheet([previews[n] for n in names if n not in ORIGINAL], "frames-adapted-contact-sheet.png", cols=2)
