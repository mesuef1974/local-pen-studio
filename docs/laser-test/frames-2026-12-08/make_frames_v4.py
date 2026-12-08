"""الدفعة الرابعة: عشرون إطارًا بالورود وأوراق الورد، بأشكال مختلفة (بيضوي رأسي وأفقي، قلب، قوس، مسدّس...).

الزخرفة تُركَّب بالمتجهات (shapely) طبقةً فوق طبقة: كل وردة أو ورقة تُفصل عمّا تحتها بقطع رفيع (هالة)
لا يمسّ الشريط الحامل ولا موضع اتصالها، فتبقى القطعة واحدة وتُقرأ الطبقات. القطوع الداخلية (بتلات الوردة
وعروق الورقة) أقواس مفتوحة لا تفصل جزيرة، عرضها SLIT وبين كل قطعين MIN_NECK على الأقل.
يستورد make_frames وmake_frames_v2 للتصدير والفحص ولا يغيّرهما؛ مخرجاته في v4/.
الوحدات مليمترات، والمحور y إلى الأسفل. التشغيل: python make_frames_v4.py [اسم ...]
"""
import math
import sys
from pathlib import Path

import numpy as np
from shapely.affinity import scale
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_frames as mf  # noqa: E402
import make_frames_v2 as v2  # noqa: E402

OUT = Path(__file__).resolve().parent / "v4"
OUT.mkdir(exist_ok=True)
mf.OUT = OUT  # استيراد v2 وجّهه إلى v2/؛ نعيده إلى v4/

SLIT = 0.85   # عرض القطع الداخلي
HALO = 0.95   # عرض القطع الفاصل بين طبقتين
STEM = 2.4    # عرض الساق والمعلاق
STALK = 2.3   # عنق الوريقة والغصين: أعرض من MIN_NECK بهامش، ولا تقطعه هالة


def u(deg):
    a = math.radians(deg)
    return np.array([math.cos(a), math.sin(a)])


def perp(v):
    return np.array([-v[1], v[0]])


def circle(r, c=(0.0, 0.0), res=128):
    return Point(float(c[0]), float(c[1])).buffer(r, res)


def slit(points, width=SLIT):
    return LineString([tuple(p) for p in points]).buffer(width / 2, 16)


def stroke(points, width):
    return LineString([tuple(p) for p in points]).buffer(width / 2, 16)


def smooth_closed(points, n=12):
    return mf.smooth(np.asarray(points, float), n)


# ---------------------------------------------------------------- اللوحة بطبقاتها

class Board:
    """solid يتراكم؛ keep منطقة لا تقطعها الهالات (الشريط الحامل)."""

    def __init__(self, keep=None):
        self.solid = Polygon()
        self.keep = keep if keep is not None else Polygon()

    def base(self, geom):
        self.solid = self.solid.union(geom)

    def add(self, shape, cuts=None, attach=(), attach_r=2.2, halo=HALO, stalk=None, cover=False):
        """شكل فوق ما سبقه: هالة حوله إلا عند الهيكل المحمي ومواضع الاتصال، ثم الشكل بقطوعه الداخلية،
        ثم عنقه (stalk) يُضاف إلى الهيكل المحمي فلا تقطعه هالة لاحقة."""
        if halo > 0:
            ring = shape.buffer(halo, 32).difference(shape)
            spare = [self.keep] + [circle(attach_r, p, 32) for p in attach] + ([stalk] if stalk is not None else [])
            ring = ring.difference(unary_union(spare))
            self.solid = self.solid.difference(ring)
        body = shape if cuts is None else shape.difference(cuts)
        # الشكل يغطي ما تحته فتخترقه قطوعه، إلا الهيكل المحمي فلا تخترقه إلا الوردة (cover) التي تحلّ محلّه
        under = self.solid.difference(shape) if cover else self.solid.difference(shape.difference(self.keep))
        self.solid = under.union(body)
        if stalk is not None:
            self.protect(stalk)

    def protect(self, geom):
        """هيكل (ساق، عنق): يُضاف ولا تقطعه هالة بعده."""
        self.solid = self.solid.union(geom)
        self.keep = self.keep.union(geom)

    def cut(self, geom):
        self.solid = self.solid.difference(geom)


# ---------------------------------------------------------------- الوردة من فوق

def lune(outer, thick, taper=0.7):
    """هلال مفتوح الطرفين على المنحنى outer: سمكه thick في وسطه يتناقص إلى الصفر عند الطرفين (إلى يسار السير)."""
    P = np.asarray(outer, float)
    tg = np.gradient(P, axis=0)
    tg /= np.linalg.norm(tg, axis=1)[:, None]
    nn = np.column_stack([-tg[:, 1], tg[:, 0]])
    t = np.linspace(-1, 1, len(P))
    th = thick * (1 - t * t) ** taper
    return Polygon(np.vstack([P, (P + nn * th[:, None])[::-1]])).buffer(0)


def rose(c, R, turn=0.0, petals=5):
    """وردة من فوق: حافة بتلات مستديرة بينها شقوق، وحلقات بتلات ظلالها أهلّة تلتفّ أطرافها إلى الداخل
    فتدور كالحلزون، ودوّامة في القلب. تُعيد (الشكل، القطوع)."""
    c = np.asarray(c, float)
    pts = []
    for a in np.linspace(0, 360, 721)[:-1]:
        ph = math.radians(a - turn) * petals / 2
        pts.append(c + u(a) * R * (0.86 + 0.14 * abs(math.cos(ph)) ** 0.7))
    shape = Polygon(pts).buffer(0)
    neck = mf.MIN_NECK + 0.15
    cuts = []
    for k in range(petals):  # شقّ عند كل التقاء بتلتين
        a = turn + 360 * (k + 0.5) / petals
        cuts.append(slit([c + u(a) * (R + 1), c + u(a + 3) * (0.86 * R - 0.8)], 0.8))
    thick, hook = 1.3, 1.5
    r, layer = 0.86 * R - 2.7, 0
    while r > 3.7:
        pitch = 360 / petals
        off = turn + (pitch / 2) * (layer % 2) + 11 * layer
        gap = math.degrees((neck + 1.0) / r)
        half = pitch / 2 - gap / 2
        for j in range(petals):
            mid = off + j * pitch
            arc = [c + u(mid + t * half) * (r - hook * max(0.0, t) ** 2) for t in np.linspace(-1, 1, 40)]
            cuts.append(lune(arc[::-1], thick))  # الهلال إلى داخل القوس
        r -= thick + neck + 0.45
        layer += 1
    rmax = r + 0.3
    if rmax > 1.6:
        ts = np.linspace(0, 1, 60)
        arc = [c + u(turn + 30 + 320 * t) * (0.5 + (rmax - 0.5) * t) for t in ts]
        cuts.append(lune(arc[::-1], 1.0))
    return shape, unary_union(cuts)


# ---------------------------------------------------------------- أوراق الورد

def leaf(base, direction, length, width, bend=0.04, teeth=False):
    """وريقة ورد بيضية: قاعدة مستديرة ورأس مدبّب وحافة مسنّنة؛ عرق أوسط مستدقّ وعروق جانبية متصلة به حين تتسع."""
    base = np.asarray(base, float)
    a, n = u(direction), perp(u(direction))
    N = 160
    t = np.linspace(0, 1, N)
    half = t ** 0.45 * (1 - t) ** 0.85
    half = half / half.max() * width / 2
    if teeth and length > 9:
        k = max(5, int(length / 2.6))
        saw = (t * k) % 1.0
        half = half + 0.32 * saw ** 3 * ((t > 0.2) & (t < 0.88)) * np.minimum(1, half / 1.5)
    spine = base + np.outer(t * length, a) + np.outer(np.sin(np.pi * t) * length * bend, n)
    shape = Polygon(np.vstack([spine + np.outer(half, n), (spine - np.outer(half, n))[::-1]])).buffer(0)
    neck = mf.MIN_NECK + 0.15
    cuts = []
    if length >= 8:
        i0, i1 = int(0.15 * (N - 1)), int(0.82 * (N - 1))
        mid = spine[i0:i1 + 1]
        w = np.linspace(1.15, 0.75, len(mid))
        tg = np.gradient(mid, axis=0)
        tg /= np.linalg.norm(tg, axis=1)[:, None]
        nn = np.column_stack([-tg[:, 1], tg[:, 0]])
        cuts.append(Polygon(np.vstack([mid + nn * w[:, None] / 2, (mid - nn * w[:, None] / 2)[::-1]])).buffer(0))
        if width >= 8.0:
            ang = math.radians(48)
            s = 0.22 * length
            while s < 0.72 * length:
                i = int(s / length * (N - 1))
                room = half[i] - neck - 0.5
                if room > 1.0:
                    tg1 = spine[min(i + 1, N - 1)] - spine[max(i - 1, 0)]
                    tg1 /= np.linalg.norm(tg1)
                    for side in (-1, 1):
                        v = math.cos(ang) * tg1 + math.sin(ang) * perp(tg1) * side
                        p0, p1 = spine[i], spine[i] + v * room / math.sin(ang)
                        cuts.append(Polygon([p0 + perp(v) * 0.43, p1 + perp(v) * 0.15, p1 - perp(v) * 0.15,
                                             p0 - perp(v) * 0.43]).buffer(0))
                s += (SLIT + neck + 0.15) / math.sin(ang)
    k12 = int(0.13 * (N - 1))
    stalk = stroke([base - a * 1.2, spine[k12]], STALK)
    return shape, (unary_union(cuts) if cuts else None), stalk


# ---------------------------------------------------------------- مسار الإكليل

class Track:
    """خط وسط الشريط، بالطول: at(s) نقطة ومماس ووحدة نحو الخارج."""

    def __init__(self, opening, w):
        self.outer_ref = opening.buffer(w / 2, 128)
        ring = self.outer_ref.exterior
        if not Polygon(ring.coords).exterior.is_ccw:  # نوحّد الاتجاه: عكس عقارب الساعة على الشاشة (y للأسفل)
            ring = LineString(list(ring.coords)[::-1])
        self.ring = LineString(ring.coords)
        self.L = self.ring.length

    def at(self, s):
        s = s % self.L
        p = np.array(self.ring.interpolate(s).coords[0])
        q = np.array(self.ring.interpolate((s + 0.6) % self.L).coords[0])
        r = np.array(self.ring.interpolate((s - 0.6) % self.L).coords[0])
        t = q - r
        t = t / (np.linalg.norm(t) or 1)
        nrm = perp(t)
        if self.outer_ref.contains(Point(*(p + nrm * 0.8))):
            nrm = -nrm
        return p, t, nrm

    def near(self, point):
        return self.ring.project(Point(*point))

    def angle(self, v):
        return math.degrees(math.atan2(v[1], v[0]))


# ---------------------------------------------------------------- الإكليل

def tendril(board, base, direction, size=6.0, turn=1):
    """محلاق ملتفّ: يخرج من الساق ثم يلتفّ لفّة وربعًا بنصف قطر يتناقص."""
    base = np.asarray(base, float)
    d = u(direction)
    n = perp(d) * turn
    centre = base + d * size * 0.9 + n * size * 0.55
    start = math.degrees(math.atan2(*(base - centre)[::-1]))
    pts = [centre + u(start + turn * 330 * t) * size * 0.62 * (1 - 0.45 * t) for t in np.linspace(0, 1, 70)]
    board.protect(stroke([base] + pts, 2.5))


def garland(board, tr, s0, s1, every=6.8, L=14.0, W=7.4, first=0.0, taper=0.3, curls=5, lean_a=24, lean_b=46,
            avoid=()):
    """غصن ورد على المسار من s0 إلى s1 (يسير عكسًا إن قلّ s1): وريقات إلى الخارج مائلة نحو جهة السير، تتناوب
    بين قريبة من الشريط وأبعد عنه وتصغر نحو آخر الغصن، ومحلاق بعد كل curls وريقات (0 بلا محاليق).
    avoid: ورود [(s، نصف القطر، إزاحة)] لا تنبت تحتها وريقة."""
    sign = 1 if s1 >= s0 else -1
    span = abs(s1 - s0)
    busy = [(tr.at(s)[0] + tr.at(s)[2] * off * R, R) for s, R, off in avoid]
    k = 0
    while first + k * every <= span:
        s = s0 + sign * (first + k * every)
        p, t, nrm = tr.at(s)
        f = 1 - taper * (k * every / max(span, 1)) ** 1.5
        base = p + nrm * 1.0
        if all(np.linalg.norm(base - q) > R + 2.0 for q, R in busy):
            if curls and k % curls == curls - 1:
                tendril(board, base, tr.angle(math.cos(1.0) * t * sign + math.sin(1.0) * nrm), 8.0 * f, -sign)
            else:
                lean = lean_a if k % 2 == 0 else lean_b
                v = math.cos(math.radians(lean)) * t * sign + math.sin(math.radians(lean)) * nrm
                shape, cuts, st = leaf(base, tr.angle(v), L * f * (1.0 if k % 2 == 0 else 0.86), W * f,
                                       bend=-0.06 * sign)
                board.add(shape, cuts, attach=[base], attach_r=1.8, stalk=st)
        k += 1


def roses_on(board, tr, roses, petals=5):
    """ورود تجلس على الشريط فوق ما سبقها: [(s، نصف القطر، إزاحة المركز إلى الخارج بنسبة منه)]."""
    for s, R, off in roses:
        p, t, nrm = tr.at(s)
        c = p + nrm * off * R
        shape, cuts = rose(c, R, turn=tr.angle(nrm) + 23 * R, petals=petals)
        board.add(shape, cuts, attach=[p - t * R * 0.7, p + t * R * 0.7, p], attach_r=2.6)


def bouquet(board, tr, s, R=11.0, side=8.5, sides_off=0.5, arms=48.0, L=14.0, W=7.4, every=6.8, curls=5, side_r=None):
    """باقة: وردة كبرى عند s ووردتان أصغر على جانبيها، وغصنان يمتدّان منها arms مم في الاتجاهين."""
    side_r = side_r or side
    roses = [(s - side * 2.1, side_r, sides_off), (s + side * 2.1, side_r, sides_off), (s, R, 0.6)]
    for sg in (1, -1):
        garland(board, tr, s + sg * (side * 2.1 + side_r * 0.4), s + sg * (side * 2.1 + arms), every=every, L=L, W=W,
                curls=curls, avoid=roses)
    roses_on(board, tr, roses)
    return roses


# ---------------------------------------------------------------- الإطار

def frame(opening, w=3.4, beads=0.0):
    """الشريط الحامل حول الفتحة، وثقوب خرز اختيارية على وسطه."""
    band = opening.buffer(w, 128).difference(opening)
    tr = Track(opening, w)
    board = Board(keep=band.buffer(-0.01))
    board.base(band)
    return board, tr, band


def beads_on(board, tr, ranges, step=5.6, r=1.0):
    holes = []
    for s0, s1 in ranges:
        n = max(1, int(abs(s1 - s0) / step))
        for k in range(n):
            s = s0 + (k + 0.5) * (s1 - s0) / n
            holes.append(circle(r, tr.at(s)[0], 24))
    if holes:
        board.cut(unary_union(holes))


def ellipse(a, b, c=(0.0, 0.0)):
    return scale(circle(1.0, c, 256), a, b, origin=tuple(c))


def sound(geom, neck=mf.MIN_NECK + 0.1):
    """يُبقي ما يمسكه الجسم الرئيس بعنق لا يقل عن neck: كل جزء لبّه (بعد النحت بنصف العنق) منفصل عن لبّ
    الجسم يُحذف، فلا يبقى طرف ورقة قطعته هالة وبقي معلّقًا بخيط. يُعيد (الشكل، المساحة المحذوفة)."""
    # قطعان متقاربان (عرق ورقة وهالة ورقة فوقها): يُسدّ من الأصغر ما يقع على أقل من العنق من غيره
    holes = geom.envelope.buffer(5).difference(geom)
    holes = sorted(getattr(holes, "geoms", [holes]), key=lambda g: g.area)
    for i, h in enumerate(holes):
        if h.area > 60:
            break
        others = unary_union(holes[:i] + holes[i + 1:])
        near = h.intersection(others.buffer(neck + 0.1, 16))
        if not near.is_empty:
            geom = geom.union(near.buffer(0.02))
    core = geom.buffer(-neck / 2, 16)
    pieces = sorted(getattr(core, "geoms", [core]), key=lambda g: -g.area)
    main = pieces[0]
    body = main.buffer(neck / 2, 16)  # ما يعيده النحت ثم التوسيع من الجسم: لا يُمسّ
    drop = [p.buffer(neck / 2 + 0.05, 16) for p in pieces[1:] if p.area > 0.05]
    out = geom.difference(unary_union(drop).difference(body)) if drop else geom
    parts = sorted(getattr(out, "geoms", [out]), key=lambda g: -g.area)
    keep = [p for p in parts if p.intersects(main)]
    kept = unary_union(keep)
    return kept, round(geom.area - kept.area, 1)


def finish_mask(board, opening, name=""):
    """من المتجه إلى قناع اللوحة: الفتحة تُفرغ (لا تدخلها زخرفة أكثر من حافتها)، ثم يُحذف المعلّق بعنق رقيق."""
    geom = board.solid.difference(opening.buffer(-1.2))
    geom, lost = sound(geom)
    print(f"     {name}: weak_parts_removed={lost} mm2", flush=True)
    m = mf.blank()
    v2.paint(m, geom)
    return m


# ---------------------------------------------------------------- أشكال الفتحات

def rounded(poly, r):
    return poly.buffer(-r, 64).buffer(r, 64)


def regular(n, r, turn=-90.0):
    return Polygon([tuple(u(turn + 360 * k / n) * r) for k in range(n)])


def heart(k, dy=0.0):
    t = np.linspace(0, 2 * math.pi, 400)
    x = 16 * np.sin(t) ** 3
    y = -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
    return Polygon(np.column_stack([x * k, y * k + dy])).buffer(0)


def superellipse(a, b, n=4.0):
    t = np.linspace(0, 2 * math.pi, 400, endpoint=False)
    c, s = np.cos(t), np.sin(t)
    return Polygon(np.column_stack([a * np.sign(c) * np.abs(c) ** (2 / n), b * np.sign(s) * np.abs(s) ** (2 / n)]))


def at(tr, x, y):
    return tr.near((x, y))


# ---------------------------------------------------------------- العشرون

def rose_oval_v():
    """بيضوي رأسي: باقة ثلاث ورود في الأسفل يصعد منها غصنان، ووردة ووردتان صغيرتان في القمة."""
    op = ellipse(30, 43)
    board, tr, _ = frame(op, 3.4)
    bot, top = at(tr, 0, 60), at(tr, 0, -60)
    bouquet(board, tr, bot, R=12, side=9, arms=62)
    tops = [(top - 14, 5.8, 0.5), (top + 14, 5.8, 0.5), (top, 9.5, 0.6)]
    for sg in (1, -1):
        garland(board, tr, top + sg * 16, top + sg * 44, L=12, W=6.6, first=3, curls=0, avoid=tops)
    roses_on(board, tr, tops)
    return finish_mask(board, op, "rose-oval-v")


def rose_oval_h():
    """بيضوي أفقي: باقتان عند طرفيه، وغصنان يلتقيان في منتصفي الأعلى والأسفل بوردة صغيرة."""
    op = ellipse(44, 29)
    board, tr, _ = frame(op, 3.4)
    left, right = at(tr, -60, 0), at(tr, 60, 0)
    for s in (left, right):
        bouquet(board, tr, s, R=10.5, side=7.6, arms=34, L=13, W=7.0)
    mids = [(at(tr, 0, -40), 6.4, 0.55), (at(tr, 0, 40), 6.4, 0.55)]
    roses_on(board, tr, mids)
    return finish_mask(board, op, "rose-oval-h")


def rose_circle_wreath():
    """دائرة بإكليل كامل: خمس ورود متساوية البعد بين كل اثنتين غصن."""
    op = circle(34, res=256)
    board, tr, _ = frame(op, 3.4)
    L = tr.L
    s0 = at(tr, 0, 60)
    roses = [(s0 + k * L / 5, 9.5 if k == 0 else 7.6, 0.55) for k in range(5)]
    for k in range(5):
        a, b = s0 + k * L / 5, s0 + (k + 1) * L / 5
        garland(board, tr, a + 9, b - 9, every=6.6, L=12.5, W=6.8, curls=0, taper=0.15, avoid=roses)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-circle-wreath")


def rose_circle_crescent():
    """دائرة بنصف إكليل: غصن كثيف يلتف على يسارها من باقة في أسفلها، ويمينها شريط بخرز."""
    op = circle(33, res=256)
    board, tr, _ = frame(op, 5.6)
    bl = at(tr, -40, 40)
    roses = [(bl, 11.5, 0.5), (bl + 16, 7.4, 0.45), (bl - 18, 8.2, 0.45)]
    garland(board, tr, bl - 26, bl - 26 - tr.L * 0.36, every=6.4, L=14, W=7.4, avoid=roses)
    garland(board, tr, bl + 24, bl + 24 + tr.L * 0.10, every=6.4, L=12, W=6.6, curls=0, avoid=roses)
    beads_on(board, tr, [(bl + 24 + tr.L * 0.13, bl + tr.L - 26 - tr.L * 0.38)], step=6.0, r=1.0)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-circle-crescent")


def rose_heart():
    """قلب: وردة في رأسه السفلي ووردة في التجويف العلوي، وغصنان يصعدان الجانبين."""
    op = heart(2.35, 2.0)
    board, tr, _ = frame(op, 3.4)
    tip, cleft = at(tr, 0, 60), at(tr, 0, -30)
    lows = [(tip, 9.5, 0.55)]
    tops = [(cleft, 7.4, 0.55)]
    for sg in (1, -1):
        garland(board, tr, tip + sg * 12, tip + sg * 70, every=6.6, L=13.5, W=7.2, avoid=lows)
    roses_on(board, tr, lows + tops)
    return finish_mask(board, op, "rose-heart")


def rose_rect_v():
    """مستطيل رأسي مستدير الزوايا: باقة على زاويته العليا اليسرى وأخرى على السفلى اليمنى."""

    op = rounded(box(-28, -41, 28, 41), 6)
    board, tr, _ = frame(op, 3.4)
    for x, y in ((-40, -55), (40, 55)):
        bouquet(board, tr, at(tr, x, y), R=10.5, side=7.2, arms=40, L=13, W=7.0)
    return finish_mask(board, op, "rose-rect-v")


def rose_rect_h():
    """مستطيل أفقي: وردة على كل زاوية من الأربع، وغصينات قصيرة تخرج منها على الضلعين."""

    op = rounded(box(-42, -28, 42, 28), 7)
    board, tr, _ = frame(op, 3.4)
    roses = [(at(tr, sx * 60, sy * 60), 8.4, 0.5) for sx in (-1, 1) for sy in (-1, 1)]
    for s, _, _ in roses:
        for sg in (1, -1):
            garland(board, tr, s + sg * 10, s + sg * 34, every=6.6, L=12, W=6.6, curls=0, avoid=roses)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-rect-h")


def rose_square():
    """مربّع مستدير الزوايا: باقة عريضة على ضلعه السفلي تصعد غصونها الجانبين، ووردتان صغيرتان في الزاويتين العلويتين."""

    op = rounded(box(-36, -36, 36, 36), 8)
    board, tr, _ = frame(op, 3.4)
    bouquet(board, tr, at(tr, 0, 60), R=11, side=8.6, arms=66)
    tops = [(at(tr, sx * 60, -60), 6.2, 0.5) for sx in (-1, 1)]
    for s, _, _ in tops:
        for sg in (1, -1):
            garland(board, tr, s + sg * 8, s + sg * 22, every=6.6, L=11, W=6.2, curls=0, avoid=tops)
    roses_on(board, tr, tops)
    return finish_mask(board, op, "rose-square")


def rose_arch():
    """قوس نصف دائري: تاج ورود على قمته تنحدر منه الغصون، ووردتان عند قاعدتيه."""

    op = box(-29, -10, 29, 44).union(circle(29, (0, -10), 256))
    op = rounded(op, 3)
    board, tr, _ = frame(op, 3.4)
    bouquet(board, tr, at(tr, 0, -60), R=10.5, side=7.6, arms=46, L=13, W=7.0)
    bases = [(at(tr, sx * 60, 60), 7.0, 0.5) for sx in (-1, 1)]
    for s, _, _ in bases:
        for sg in (1, -1):
            garland(board, tr, s + sg * 9, s + sg * 26, every=6.6, L=11.5, W=6.4, curls=0, avoid=bases)
    roses_on(board, tr, bases)
    return finish_mask(board, op, "rose-arch")


def rose_arch_pointed():
    """قوس مدبّب: وردة على رأسه، ووردتان عند مولدي القوس، وباقة صغيرة على ضلعه السفلي، وغصون بينها."""
    op = rounded(v2.ogee(58, -6, 44, 0.3), 2.5)
    board, tr, _ = frame(op, 3.4)
    apex_s = at(tr, 0, -70)
    springs = [at(tr, sx * 60, -6) for sx in (-1, 1)]
    roses = [(apex_s, 9.5, 0.6)] + [(s, 7.6, 0.5) for s in springs]
    for sg in (1, -1):
        garland(board, tr, apex_s + sg * 12, apex_s + sg * 42, every=6.6, L=12, W=6.6, curls=0, avoid=roses)
    for s in springs:
        for sg in (1, -1):
            garland(board, tr, s + sg * 10, s + sg * 30, every=6.6, L=12, W=6.6, curls=0, avoid=roses)
    roses_on(board, tr, roses)
    bouquet(board, tr, at(tr, 0, 70), R=8.6, side=6.4, arms=24, L=12, W=6.6, curls=0)
    return finish_mask(board, op, "rose-arch-pointed")


def rose_hexagon():
    """مسدّس مستدير الرؤوس: وردة على كل رأس من ثلاثة متناوبة، وغصنان من كل وردة على ضلعيها."""
    op = rounded(regular(6, 41, -90), 5)
    board, tr, _ = frame(op, 3.4)
    roses = [(at(tr, *(u(-90 + 120 * k) * 60)), 8.8, 0.55) for k in range(3)]
    for s, _, _ in roses:
        for sg in (1, -1):
            garland(board, tr, s + sg * 11, s + sg * 36, every=6.6, L=12.5, W=6.8, curls=0, avoid=roses)
    roses_on(board, tr, roses, petals=6)
    return finish_mask(board, op, "rose-hexagon")


def rose_octagon():
    """مثمّن: باقة على ضلعه السفلي وغصونها تلتف إلى منتصف الجانبين، ووردة مفردة في أعلاه."""
    op = rounded(regular(8, 40, -90 + 22.5), 4)
    board, tr, _ = frame(op, 3.4)
    bouquet(board, tr, at(tr, 0, 60), R=10.5, side=7.8, arms=52, L=13.5, W=7.2)
    top = [(at(tr, 0, -60), 8.0, 0.55)]
    for sg in (1, -1):
        garland(board, tr, top[0][0] + sg * 10, top[0][0] + sg * 28, every=6.6, L=11.5, W=6.4, curls=0, avoid=top)
    roses_on(board, tr, top)
    return finish_mask(board, op, "rose-octagon")


def rose_scallop():
    """دائرة مفصّصة الحافة: اثنا عشر فصًّا، ووردة على كل من الجهات الأربع وغصينان بينها."""
    op = unary_union([circle(29, res=256)] + [circle(6.2, tuple(u(15 + 30 * k) * 29), 64) for k in range(12)])
    board, tr, _ = frame(op, 3.4)
    roses = [(at(tr, *(u(90 * k) * 60)), 7.6, 0.55) for k in range(4)]
    for s, _, _ in roses:
        for sg in (1, -1):
            garland(board, tr, s + sg * 10, s + sg * 24, every=7.0, L=11.5, W=6.4, curls=0, avoid=roses)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-scallop")


def rose_quatrefoil():
    """رباعي الفصوص: وردة في كل التقاء فصّين (على القطرين)، وغصينات على الفصوص."""
    op = unary_union([circle(18.5, tuple(u(90 * k) * 17), 128) for k in range(4)] + [circle(19, res=128)])
    board, tr, _ = frame(op, 3.4)
    roses = [(at(tr, *(u(45 + 90 * k) * 40)), 7.4, 0.55) for k in range(4)]
    for s, _, _ in roses:
        for sg in (1, -1):
            garland(board, tr, s + sg * 10, s + sg * 24, every=6.8, L=11.5, W=6.4, curls=0, avoid=roses)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-quatrefoil")


def rose_diamond():
    """معيّن مستدير الرؤوس: وردة على كل رأس (كبراها في الأسفل وصغراها في الأعلى)، وغصون على الأضلاع."""
    from shapely.affinity import scale as sc
    op = rounded(sc(regular(4, 40, -90), 1.0, 1.22), 6)
    board, tr, _ = frame(op, 3.4)
    sides = [(at(tr, sx * 60, 0), 7.8, 0.55) for sx in (-1, 1)]
    bot = [(at(tr, 0, 70), 9.5, 0.6)]
    roses = sides + bot + [(at(tr, 0, -70), 6.4, 0.55)]
    for s, _, _ in roses:
        for sg in (1, -1):
            garland(board, tr, s + sg * 11, s + sg * 30, every=6.6, L=12, W=6.6, curls=0, avoid=roses)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-diamond")


def rose_teardrop():
    """قطرة رأسها إلى الأعلى: وردة صغيرة على الرأس، وباقة في القاع تصعد غصونها."""
    tip = Polygon([(-18.5, -7.0), (0.0, -47.0), (18.5, -7.0)])
    op = rounded(unary_union([circle(26.5, (0, 13), 256), tip.buffer(3.6, 32)]), 3)
    board, tr, _ = frame(op, 3.4)
    bouquet(board, tr, at(tr, 0, 60), R=11, side=8.2, arms=56)
    top = [(at(tr, 0, -70), 7.2, 0.6)]
    for sg in (1, -1):
        garland(board, tr, top[0][0] + sg * 9, top[0][0] + sg * 26, every=6.6, L=11, W=6.2, curls=0, avoid=top)
    roses_on(board, tr, top)
    return finish_mask(board, op, "rose-teardrop")


def rose_cartouche():
    """خرطوشة: مستطيل بزوايا مقعّرة، في كل زاوية مقعّرة وردة، وغصينات على الأضلاع."""

    body = box(-40, -30, 40, 30)
    bites = unary_union([circle(9, (sx * 40, sy * 30), 64) for sx in (-1, 1) for sy in (-1, 1)])
    op = rounded(body.difference(bites), 2.5)
    board, tr, _ = frame(op, 3.4)
    roses = [(at(tr, sx * 60, sy * 60), 8.0, 0.55) for sx in (-1, 1) for sy in (-1, 1)]
    for s, _, _ in roses:
        for sg in (1, -1):
            garland(board, tr, s + sg * 10, s + sg * 26, every=6.6, L=11.5, W=6.4, curls=0, avoid=roses)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-cartouche")


def rose_twin():
    """دائرتان متداخلتان لصورتين: وردة في كل التقاء (أعلى وأسفل) وعلى كل طرف، وغصون على الحلقتين."""
    op = unary_union([circle(24, (sx * 21, 0), 256) for sx in (-1, 1)])
    board, tr, _ = frame(op, 3.4)
    joins = [(at(tr, 0, -40), 8.0, 0.35), (at(tr, 0, 40), 9.0, 0.35)]
    ends = [(at(tr, sx * 70, 0), 7.2, 0.55) for sx in (-1, 1)]
    for s, _, _ in joins:
        for sg in (1, -1):
            garland(board, tr, s + sg * 12, s + sg * 38, every=6.6, L=12, W=6.6, curls=0, avoid=joins + ends)
    for s, _, _ in ends:
        for sg in (1, -1):
            garland(board, tr, s + sg * 10, s + sg * 28, every=6.6, L=11, W=6.2, curls=0, avoid=joins + ends)
    roses_on(board, tr, joins + ends)
    return finish_mask(board, op, "rose-twin")


def rose_stadium():
    """كبسولة أفقية: وردة على كل طرف مستدير، وغصنان يسيران على الضلعين الطويلين ويلتقيان بوردتين صغيرتين."""
    op = LineString([(-24, 0), (24, 0)]).buffer(24, 128)
    board, tr, _ = frame(op, 3.4)
    ends = [(at(tr, -60, 0), 9.0, 0.6), (at(tr, 60, 0), 9.0, 0.6)]
    mids = [(at(tr, 0, -40), 6.0, 0.5), (at(tr, 0, 40), 6.0, 0.5)]
    roses = ends + mids
    for s, _, _ in ends:
        for sg in (1, -1):
            garland(board, tr, s + sg * 12, s + sg * 40, every=6.6, L=12.5, W=6.8, curls=0, avoid=roses)
    roses_on(board, tr, roses)
    return finish_mask(board, op, "rose-stadium")


def rose_squircle():
    """مربّع منحني الأضلاع: غصن هلالي يلتف من باقة في الزاوية السفلى اليسرى إلى أعلى اليسار، ووردة صغيرة في الزاوية العليا اليمنى."""
    op = superellipse(37, 37, 4.5)
    board, tr, _ = frame(op, 3.4)
    bl = at(tr, -60, 60)
    roses = [(bl, 11.5, 0.55), (bl - 17, 7.6, 0.45), (bl + 17, 7.6, 0.45)]
    garland(board, tr, bl - 25, bl - 25 - tr.L * 0.30, every=6.4, L=14, W=7.4, avoid=roses)
    garland(board, tr, bl + 25, bl + 25 + tr.L * 0.18, every=6.4, L=12.5, W=6.8, curls=0, avoid=roses)
    tr_s = [(at(tr, 60, -60), 6.4, 0.5)]
    for sg in (1, -1):
        garland(board, tr, tr_s[0][0] + sg * 8, tr_s[0][0] + sg * 22, every=6.6, L=11, W=6.2, curls=0, avoid=tr_s)
    roses_on(board, tr, roses + tr_s)
    return finish_mask(board, op, "rose-squircle")


DESIGNS = {
    "rose-oval-v": rose_oval_v,
    "rose-oval-h": rose_oval_h,
    "rose-circle-wreath": rose_circle_wreath,
    "rose-circle-crescent": rose_circle_crescent,
    "rose-heart": rose_heart,
    "rose-rect-v": rose_rect_v,
    "rose-rect-h": rose_rect_h,
    "rose-square": rose_square,
    "rose-arch": rose_arch,
    "rose-arch-pointed": rose_arch_pointed,
    "rose-hexagon": rose_hexagon,
    "rose-octagon": rose_octagon,
    "rose-scallop": rose_scallop,
    "rose-quatrefoil": rose_quatrefoil,
    "rose-diamond": rose_diamond,
    "rose-teardrop": rose_teardrop,
    "rose-cartouche": rose_cartouche,
    "rose-twin": rose_twin,
    "rose-stadium": rose_stadium,
    "rose-squircle": rose_squircle,
}


def dropped(mask):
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
        mf.sheet(list(previews.values()), "frames-v4-contact-sheet.png", cols=5)
