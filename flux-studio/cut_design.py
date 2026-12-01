"""One-piece cut design: a perforated floral ring with a name tied into it. Units: millimetres.

The name is rendered by Windows (GDI+), which shapes Arabic with the installed fonts and needs no extra library.
"""
import base64
import io
import math
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

S = 30  # pixels per design millimetre
SIDE = int(136 * S)
C = SIDE // 2
IN, OUT = 45.0, 53.0
MID = (IN + OUT) / 2
NECK = 1.6
LOOSE = 0.5  # mm²: the smallest part, as the neck test leaves it, that is worth holding on to
GROW = 1.2  # mm added on every side of a thin joint that holds a part
WAY = 12  # mm: a thin joint longer than this is widened whole
REACH = 2.5  # how far the name's outermost strokes enter the ring
TOUCH = 0.6  # gap left between name parts before thickening, so dots touch yet stay readable
MARK = 0.25  # a part shorter than this share of the name's height is a dot or a mark, not a letter
THICKEN = 0.55  # mm the name is thickened by on every side once it is placed
CLOSE = 0.5  # mm: solidify closes slits narrower than this
RUN = 4.0  # mm: two letters touching along more than this run together into one block (straight stems side by side)
SLIT = 0.8  # mm left open between such letters, wider than CLOSE so it is cut
FOOT = 2.0  # mm: the bridge that ties such letters below their slit, taller than NECK so it holds
GRIP_BAND = 0.3  # mm of the ring's inner edge in which the name's joints with the ring are measured
FONTS = ('Sakkal Majalla', 'Aldhabi', 'DecoType Thuluth', 'Andalus', 'Traditional Arabic')  # the first is the default
SIZE_MM = (80, 280)  # longest side of the finished piece
MAX_NAME = 30
SYMBOLS = '+\u2665'  # plus and heart: common on gifts, and drawn by all five fonts

# Text and font travel as code points, so nothing the user types is read as PowerShell.
RENDER = r'''$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$word = -join ([char[]]@(__TEXT__))
$family = New-Object System.Drawing.FontFamily '__FONT__'
$style = [System.Drawing.FontStyle]::Regular
if ('__FONT__' -eq 'Sakkal Majalla') { $style = [System.Drawing.FontStyle]::Bold }
$format = New-Object System.Drawing.StringFormat
$format.FormatFlags = [System.Drawing.StringFormatFlags]__FLAGS__
$path = New-Object System.Drawing.Drawing2D.GraphicsPath
$path.FillMode = 'Winding'
$path.AddString($word, $family, [int]$style, 900, (New-Object System.Drawing.PointF 0, 0), $format)
$box = $path.GetBounds()
$bmp = New-Object System.Drawing.Bitmap ([int]$box.Width + 100), ([int]$box.Height + 100)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.Clear([System.Drawing.Color]::White)
$g.SmoothingMode = 'AntiAlias'
$g.TranslateTransform(50 - $box.X, 50 - $box.Y)
$g.FillPath([System.Drawing.Brushes]::Black, $path)
$bmp.Save('__OUT__')
'''


def clean_name(text):
    if not isinstance(text, str):
        raise ValueError('اكتب الاسم.')
    text = ' '.join(unicodedata.normalize('NFC', text).split())
    if not 0 < len(text) <= MAX_NAME:
        raise ValueError(f'الاسم من حرف إلى {MAX_NAME} حرفًا.')
    if any(unicodedata.category(c)[0] not in 'LMNPZ' and c not in SYMBOLS for c in text):
        raise ValueError('الاسم يقبل الحروف والأرقام وعلامات الترقيم و«+» و«♥» فقط.')
    # The tatweel only stretches a letter, so on its own it is not one.
    if not any(unicodedata.category(c)[0] in 'LN' and c != '\u0640' for c in text):
        raise ValueError('اكتب في الاسم حرفًا أو رقمًا واحدًا على الأقل.')
    return text


def runs_along(text):
    """Whether separate letters should slide along the line: Latin letters and digits sit on one line and are drawn
    apart, while Arabic non-joining letters sit at different heights and already move the shortest way."""
    return not any(unicodedata.bidirectional(c) in ('R', 'AL') for c in text)


def render_name(text, font):
    """Ink mask (255 = name) cropped to the glyphs."""
    if font not in FONTS:
        raise ValueError('الخط غير متاح.')
    if sys.platform != 'win32':
        raise ValueError('كتابة الاسم تعمل على Windows فقط.')
    rtl = any(unicodedata.bidirectional(c) in ('R', 'AL') for c in text)
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / 'name.png'
        script = (RENDER.replace('__TEXT__', ','.join(str(u) for u in memoryview(text.encode('utf-16-le')).cast('H')))
                  .replace('__FONT__', font).replace('__FLAGS__', '1' if rtl else '0')
                  .replace('__OUT__', str(out).replace("'", "''")))
        command = ['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand',
                   base64.b64encode(script.encode('utf-16-le')).decode()]
        done = subprocess.run(command, capture_output=True, timeout=60)
        if done.returncode or not out.is_file():
            raise ValueError('تعذرت كتابة الاسم بهذا الخط؛ تأكد أنه مثبَّت في Windows.')
        with Image.open(out) as image:
            ink = (np.array(image.convert('L')) < 128).astype(np.uint8) * 255
    ys, xs = np.nonzero(ink)
    if not len(xs):
        raise ValueError('هذا الخط لا يرسم هذه الحروف.')
    return ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def px(p):
    return int(round(C + p[0] * S)), int(round(C + p[1] * S))


def unit(angle):
    a = math.radians(angle)
    return np.array([math.cos(a), math.sin(a)])


def line(image, points, width, value=255):
    cv2.polylines(image, [np.array([px(p) for p in points])], False, value, int(width * S), cv2.LINE_AA)


def smooth(points, n=14):
    """Catmull-Rom through a closed list of points."""
    out = []
    m = len(points)
    for i in range(m):
        p0, p1, p2, p3 = (points[(i + k - 1) % m] for k in range(4))
        for t in np.linspace(0, 1, n, endpoint=False):
            out.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t ** 2
                              + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3))
    return np.array(out)


def fill(image, points):
    cv2.fillPoly(image, [np.array([px(p) for p in points])], 255, cv2.LINE_AA)


def leaf(mask, base, direction, length, width):
    along = unit(direction)
    across = np.array([-along[1], along[0]])
    t = np.linspace(0, 1, 80)
    half = width / 2 * np.sin(math.pi * t ** 0.8) ** 0.9
    spine = base + np.outer(t * length, along) + np.outer(np.sin(math.pi * t) * length * 0.06, across)
    outline = np.vstack([spine + np.outer(half, across), (spine - np.outer(half, across))[::-1]])
    # A thin cut around each leaf keeps overlapping leaves readable.
    for side in (outline[26:80], outline[80:134]):
        line(mask, side, 1.0, 0)
    fill(mask, outline)
    if length > 11:
        line(mask, spine[22:62], 0.7, 0)


def flower(mask, centre, radius, turn, tie):
    petals = []
    for k in range(5):
        u = unit(turn + 72 * k)
        v = np.array([-u[1], u[0]])
        petals.append(smooth(np.array([centre + u * r * radius + v * s * radius for r, s in (
            (0.15, 0.10), (0.45, 0.31), (0.72, 0.43), (0.93, 0.37), (1.02, 0.20), (0.92, 0.0),
            (1.02, -0.20), (0.93, -0.37), (0.72, -0.43), (0.45, -0.31), (0.15, -0.10))])))
    large = radius > 10
    # A clear cut all around the flower, then the stem is laid back across it as the tie.
    for shape in petals:
        cv2.polylines(mask, [np.array([px(p) for p in shape])], True, 0, int((2.2 if large else 1.6) * S), cv2.LINE_AA)
    line(mask, [unit(a) * MID for a in np.linspace(tie - 17, tie + 17, 60)], 3.0)
    for shape in petals:
        fill(mask, shape)
    cv2.circle(mask, px(centre), int(radius * 0.40 * S), 255, -1, cv2.LINE_AA)
    cv2.circle(mask, px(centre), int(radius * 0.20 * S), 0, -1, cv2.LINE_AA)
    for k in range(5 if large else 0):
        u = unit(turn + 72 * k + 36)
        line(mask, [centre + u * radius * 0.34, centre + u * radius * 0.80], 1.0, 0)
        v = unit(turn + 72 * k)
        line(mask, [centre + v * radius * 0.34, centre + v * radius * 0.62], 0.9, 0)


def floral_ring():
    mask = np.zeros((SIDE, SIDE), np.uint8)
    cv2.circle(mask, (C, C), int(OUT * S), 255, -1, cv2.LINE_AA)
    cv2.circle(mask, (C, C), int(IN * S), 0, -1, cv2.LINE_AA)
    for angle in np.arange(0, 360, 7.8):
        cv2.circle(mask, px(unit(angle) * MID), int(2.2 * S), 0, -1, cv2.LINE_AA)
    cv2.circle(mask, (C, C), int((IN + 1.2) * S), 255, int(2.4 * S), cv2.LINE_AA)
    for centre in (-112, 68):
        line(mask, [unit(a) * MID for a in np.linspace(centre - 40, centre + 40, 80)], 2.6)
    for centre in (-112, 68):
        for sweep in (-1, 1):
            # (offset from the flower in degrees, lean away from the band, length, width, radial start)
            for offset, lean, length, width, radius in (
                    (39, 14, 13, 6.2, MID), (30, -34, 11, 5.4, MID - 1), (23, 40, 15, 7.2, MID + 1),
                    (15, -22, 14, 6.8, MID - 2), (11, 58, 13, 6.4, MID + 2)):
                angle = centre + sweep * offset
                base = unit(angle) * radius
                direction = angle + sweep * 90 - sweep * lean
                excess = np.linalg.norm(base + unit(direction) * length) - 62
                leaf(mask, base, direction, length - max(excess, 0), width)
    for centre in (-112, 68):
        line(mask, [unit(a) * (MID - 0.6) for a in np.linspace(centre - 38, centre + 38, 90)], 3.2)
    flower(mask, unit(-80) * (MID + 1), 7.0, 20, -80)
    flower(mask, unit(101) * (MID + 1), 6.5, 50, 101)
    flower(mask, unit(-112) * (MID + 1.5), 13.5, -112, -112)
    flower(mask, unit(68) * (MID + 1.5), 12.5, 68, 68)
    return mask


def sideways(points, body, gap):
    """How far to move the part along its rows to stand `gap` pixels from the body on the nearer side, and that side
    (-1 left, 1 right); None if no row meets the body."""
    top, bottom = int(points[:, 0].min()), int(points[:, 0].max())
    band, width = body[top:bottom + 1] > 0, body.shape[1]
    cols = np.arange(width, dtype=np.int16)
    # For every pixel of the band: the nearest body column at or before it, and at or after it.
    before = np.maximum.accumulate(np.where(band, cols, np.int16(-1)), axis=1)
    after = np.minimum.accumulate(np.where(band, cols, np.int16(2 * width))[:, ::-1], axis=1)[:, ::-1]
    y, x = points[:, 0] - top, points[:, 1]
    left, right = before[y, x].astype(int), after[y, x].astype(int)
    shifts = []
    if (left >= 0).any():
        shifts.append((-max(int((x - left)[left >= 0].min()) - 1 - gap, 0), -1))
    if (right < width).any():
        shifts.append((max(int((right - x)[right < width].min()) - 1 - gap, 0), 1))
    if not shifts:
        return None
    return min(shifts, key=lambda shift: abs(shift[0]))


def parted(points, body, distance, side, scale):
    """A letter that runs along its neighbour, moved away from it by a slit and tied to it by a foot below the slit.

    `points` stand next to the body on `side`, `distance` holds every pixel's distance from the body, and `scale` turns
    these pixels into the placed name's. A letter that meets the body over a short stretch, such as a slanting stroke,
    or that has no room to move away, is returned as it is."""
    closing = (2 * THICKEN + CLOSE) * S / scale  # a gap narrower than this closes once the name is thickened
    meet = points[distance[points[:, 0], points[:, 1]] < closing]
    if not len(meet) or (np.ptp(meet[:, 0]) + 1) * scale < RUN * S:
        return points
    need = (2 * THICKEN + SLIT) * S / scale
    width = body.shape[1]
    for step in range(1, int(2 * need)):
        moved = points - np.array([0, side * step])
        if not ((moved[:, 1] >= 0) & (moved[:, 1] < width)).all():
            return points
        clear = distance[moved[:, 0], moved[:, 1]].min()
        if clear == 0:
            return points
        if clear >= need:
            break
    else:
        return points
    # The foot fills the slit along the rows where the two letters last meet, from the letter's edge to the body's.
    foot = []
    bottom = int(meet[:, 0].max())
    for row in range(bottom - int(FOOT * S / scale) + 1, bottom + 1):
        own = moved[moved[:, 0] == row, 1]
        ink = np.nonzero(body[row])[0]
        if not len(own):
            continue
        ink = ink[ink < own.min()] if side < 0 else ink[ink > own.max()]
        if not len(ink):
            continue
        start, end = (int(ink.max()) + 1, int(own.min())) if side < 0 else (int(own.max()) + 1, int(ink.min()))
        if end - start <= 2 * need:
            foot += [(row, x) for x in range(start, end)]
    if not foot:
        return points
    return np.vstack([moved, np.array(foot, moved.dtype)])


def gather(ink, overlap, along=False, scale=None):
    """Slide every loose part towards the rest of the name; negative overlap leaves a gap.

    With `along`, letters move along the line only, so they stay on it; dots and marks always take the shortest way.
    With `scale` as well (the placed name's pixels per pixel here), letters that would run together are parted."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats((ink > 127).astype(np.uint8), 8)
    if count <= 2:
        return ink
    main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    rows = np.nonzero((ink > 127).any(axis=1))[0]
    tall = MARK * (rows[-1] - rows[0] + 1)
    body = np.where(labels == main, 255, 0).astype(np.uint8)
    loose = {i: np.column_stack(np.nonzero(labels == i)) for i in range(1, count) if i != main}
    while loose:
        distance, nearest = cv2.distanceTransformWithLabels(255 - body, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        part = min(loose, key=lambda i: distance[loose[i][:, 0], loose[i][:, 1]].min())
        points = loose.pop(part)
        gaps = distance[points[:, 0], points[:, 1]]
        start = points[int(np.argmin(gaps))]
        targets = np.column_stack(np.nonzero(body))
        end = targets[nearest[start[0], start[1]] - 1]
        step = end - start
        length = float(np.hypot(*step))
        step = np.round(step * (1 + overlap / max(length, 1))).astype(int)
        moved = points + step
        if along and stats[part, cv2.CC_STAT_HEIGHT] >= tall:
            slide = sideways(points, body, int(-overlap))
            if slide is not None:
                moved = points + np.array([0, slide[0]])
                if scale:
                    moved = parted(moved, body, distance, slide[1], scale)
        moved = np.clip(moved, 0, np.array(body.shape) - 1)
        body[moved[:, 0], moved[:, 1]] = 255
    return body


def fit(word):
    """The centre and scale that bring the name's outermost strokes REACH into the ring once it is thickened."""
    ys, xs = np.nonzero(word > 127)
    (cx, cy), radius = cv2.minEnclosingCircle(cv2.convexHull(np.column_stack([xs, ys]).astype(np.int32)))
    return cx, cy, (IN + REACH - THICKEN) * S / radius


def place_name(word, along=False):
    """The name made one body, thickened, and sized so its outermost strokes enter the ring by themselves."""
    unit_px = 86 * S / word.shape[1] if word.shape[1] >= word.shape[0] else 86 * S / word.shape[0]
    size = max(1, int(word.shape[1] * unit_px)), max(1, int(word.shape[0] * unit_px))
    word = np.pad(cv2.resize(word, size, interpolation=cv2.INTER_AREA), 20 * S)
    # Slits are sized for the final scale, known only once the letters are in place. Gathering draws the name in, so
    # the scale before it is too small and the slits come out too wide; gathering again at the scale it gave leaves
    # them close to SLIT.
    gathered = gather(word, -TOUCH * S, along, fit(word)[2])
    if along:
        gathered = gather(word, -TOUCH * S, along, fit(gathered)[2])
    cx, cy, scale = fit(gathered)
    matrix = np.float32([[scale, 0, C - cx * scale], [0, scale, C - cy * scale]])
    layer = cv2.warpAffine(gathered, matrix, (SIDE, SIDE), flags=cv2.INTER_LINEAR)
    return cv2.dilate(layer, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(2 * THICKEN * S) | 1,) * 2))


def bridge(solid):
    """Join every loose part to the body; crumbs under 3×3 mm are dropped. Returns the number of struts."""
    added = 0
    while True:
        count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, 8)
        if count <= 2:
            return added
        main = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        loose = next(i for i in range(1, count) if i != main)
        if stats[loose, cv2.CC_STAT_AREA] < (3.0 * S) ** 2:
            solid[labels == loose] = 0
            continue
        distance, nearest = cv2.distanceTransformWithLabels((labels != main).astype(np.uint8), cv2.DIST_L2, 5,
                                                            labelType=cv2.DIST_LABEL_PIXEL)
        py, qx = np.nonzero(labels == loose)
        best = int(np.argmin(distance[py, qx]))
        start = (int(qx[best]), int(py[best]))
        zy, zx = np.nonzero(labels == main)
        index = nearest[start[1], start[0]] - 1
        end = (int(zx[index]), int(zy[index]))
        direction = np.subtract(end, start) / max(math.dist(start, end), 1)
        a = tuple(int(v) for v in np.subtract(start, direction * 1.4 * S))
        b = tuple(int(v) for v in np.add(end, direction * 1.4 * S))
        cv2.line(solid, a, b, 1, int(2.2 * S))
        added += 1


def disc(mm):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(mm * S) | 1,) * 2)


def reach(mm):
    """The radius of disc(mm) in pixels."""
    return (round(mm * S) | 1) // 2


# Wide discs are applied by distance rather than by kernel: the same shape, many times faster on the whole piece.
def grown(mask, mm):
    """`mask` (0/1) dilated by disc(mm)."""
    return (cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5) <= reach(mm)).astype(np.uint8)


def shrunk(mask, mm):
    """`mask` (0/1) eroded by disc(mm): what is left after the neck test of width mm."""
    return (cv2.distanceTransform(mask, cv2.DIST_L2, 5) > reach(mm)).astype(np.uint8)


def around(stats, i, pad, shape):
    """The box of component i, padded and kept inside the image."""
    x, y, w, h = (int(v) for v in stats[i, :4])
    return slice(max(y - pad, 0), min(y + h + pad, shape[0])), slice(max(x - pad, 0), min(x + w + pad, shape[1]))


def shortest(stroke, start, goal, limit):
    """Pixels of the shortest way through `stroke` from `start` to `goal` (all masks of one box), or None."""
    touch = np.ones((3, 3), np.uint8)
    step = np.full(stroke.shape, -1, np.int32)
    front = start & stroke
    step[front > 0] = 0
    for k in range(1, limit):
        if (front & goal).any():
            break
        front = cv2.dilate(front, touch) & stroke & (step < 0)
        if not front.any():
            return None
        step[front > 0] = k
    else:
        return None
    y, x = (int(v[0]) for v in np.nonzero(front & goal))
    way = np.zeros_like(stroke)
    while True:
        way[y, x] = 1
        if step[y, x] == 0:
            return way
        window = step[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2]
        dy, dx = (int(v[0]) for v in np.nonzero(window == step[y, x] - 1))
        y, x = max(y - 1, 0) + dy, max(x - 1, 0) + dx


def joints(solid, labels, stats, loose):
    """The material through which each loose part is held: the thin way to the rest, or the point where they meet."""
    touch, pad = np.ones((3, 3), np.uint8), int(NECK * S) + 2
    thin = solid & (1 - grown((labels > 0).astype(np.uint8), NECK))
    _, marks, marked, _ = cv2.connectedComponentsWithStats(thin, 8)
    found, chosen = np.zeros_like(solid), set()

    def held(area, keep):
        """Material in the box that belongs to the parts `keep` picks and is thick enough to pass the neck test."""
        return grown(keep(labels[area]).astype(np.uint8), NECK) & solid[area]

    for i in loose:
        area = around(stats, i, pad, solid.shape)
        rim = cv2.dilate(held(area, lambda part: part == i), touch)
        # A thin stroke that runs from this part to another is widened along its shortest way between them only;
        # a thin tip that leads nowhere is left alone.
        for t in set(np.unique(marks[area][(rim > 0) & (thin[area] > 0)]).tolist()) - {0} - chosen:
            near = around(marked, t, pad, solid.shape)
            stroke = (marks[near] == t).astype(np.uint8)
            start = cv2.dilate(held(near, lambda part: part == i), touch)
            goal = cv2.dilate(held(near, lambda part: (part > 0) & (part != i)), touch)
            if not (stroke & goal).any():
                continue
            way = shortest(stroke, start, goal, int(WAY * S))
            found[near] |= stroke if way is None else way
            chosen.add(t)
        # Thick material can meet the part at a single point with no thin material between them.
        found[area] |= rim & held(area, lambda part: (part > 0) & (part != i))
    return found


def reinforce(solid):
    """Widen, where they are, the thin joints that hold a part by less than NECK. Returns how many parts stay weak.

    The joint itself is thickened, so a part is never tied to the body by a new stroke across empty space."""
    for attempt in range(5):
        count, labels, stats, _ = cv2.connectedComponentsWithStats(shrunk(solid, NECK), 8)
        if count <= 2:
            return 0
        body = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        loose = [i for i in range(1, count) if i != body and stats[i, cv2.CC_STAT_AREA] > LOOSE * S ** 2]
        if not loose or attempt == 4:
            return len(loose)
        found = joints(solid, labels, stats, loose)
        if not found.any():
            return len(loose)
        ys, xs = np.nonzero(found)
        pad = int(GROW * S) + 2
        area = slice(max(ys.min() - pad, 0), ys.max() + pad + 1), slice(max(xs.min() - pad, 0), xs.max() + pad + 1)
        solid[area] |= grown(found[area], 2 * GROW)


def solidify(mask):
    """The drawing made one sound piece: (solid, struts added, parts still weak)."""
    solid = (cv2.GaussianBlur(mask, (9, 9), 0) > 127).astype(np.uint8)
    # Slits narrower than the cut can resolve are closed.
    solid = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, disc(CLOSE))
    struts = bridge(solid)
    fill_specks(solid)
    weak = reinforce(solid)
    fill_specks(solid)  # a widened joint can close off a small pocket
    return solid, struts, weak


def fill_specks(solid):
    """Fill the holes too small to cut cleanly (under 1.6×1.6 mm)."""
    found, hierarchy = cv2.findContours(solid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    for i, contour in enumerate(found):
        if hierarchy[0][i][3] >= 0 and cv2.contourArea(contour) < (1.6 * S) ** 2:
            cv2.drawContours(solid, [contour], -1, 1, -1)


def fine_strokes(layer):
    """How thin the name's thin strokes are: the 5th percentile of stroke width along their middle lines, in mm."""
    ys, xs = np.nonzero(layer > 127)
    name = (layer[ys.min():ys.max() + 1, xs.min():xs.max() + 1] > 127).astype(np.uint8)
    depth = cv2.distanceTransform(np.pad(name, 2), cv2.DIST_L2, 5)
    middle = (depth > 0) & (depth >= cv2.dilate(depth, np.ones((3, 3), np.uint8)) - 1e-3)
    return float(np.percentile(2 * depth[middle] / S, 5))


def grips(layer):
    """Where the name enters the ring: the width of each joint along the ring's inner edge, in design mm."""
    ys, xs = np.nonzero(layer > 127)
    radius = np.hypot(xs - C, ys - C) / S
    edge = (radius >= IN + 0.1) & (radius <= IN + 0.1 + GRIP_BAND)
    band = np.zeros(layer.shape, np.uint8)
    band[ys[edge], xs[edge]] = 1
    count, _, stats, _ = cv2.connectedComponentsWithStats(band, 8)
    areas = stats[1:, cv2.CC_STAT_AREA] / S ** 2
    return sorted(float(a) / GRIP_BAND for a in areas if a > 0.1)


def thinnest(solid):
    """The piece's thinnest neck in design mm, to 0.1: the widest neck test that every part still passes (up to 3)."""
    depth = cv2.distanceTransform(solid, cv2.DIST_L2, 5)

    def holds(tenths):
        core = (depth > reach(tenths / 10)).astype(np.uint8)  # the neck test of reinforce, at this width
        areas = np.sort(cv2.connectedComponentsWithStats(core, 8)[2][1:, cv2.CC_STAT_AREA])
        return len(areas) < 2 or areas[-2] <= LOOSE * S ** 2

    low, high = 0, 30  # holds(low) is taken as true; the answer lies in [low, high]
    if holds(high):
        return high / 10
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (middle, high) if holds(middle) else (low, middle)
    return low / 10


def compose(word, size_mm=120, along=False):
    """Build the piece from a name ink mask; `along` keeps separate letters on their line (see runs_along)."""
    layer = place_name(word, along)
    if fine_strokes(layer) < NECK:
        raise ValueError('الاسم أطول من أن يتسع لهذا الإطار: تصغر حروفه حتى تصير خطوطها أرفع من أن تُقص بأمان. '
                         'اختصره أو جرّب خطًّا آخر.')
    mask = floral_ring()
    np.maximum(mask, layer, out=mask)
    solid, struts, weak = solidify(mask)
    pieces = cv2.connectedComponents(solid, connectivity=8)[0] - 1

    contours, _ = cv2.findContours(solid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    shapes = [cv2.approxPolyDP(c, 1.2, True)[:, 0, :] / S for c in contours]
    every = np.vstack(shapes)
    low, size = every.min(axis=0), every.max(axis=0) - every.min(axis=0)
    scale = size_mm / size.max()
    shapes = [(shape - low) * scale for shape in shapes]
    width, height = size * scale

    def svg(mirror):
        parts = []
        for points in shapes:
            if mirror:
                points = np.column_stack([width - points[:, 0], points[:, 1]])
            parts.append('M' + ' L'.join(f'{x:.3f},{y:.3f}' for x, y in points) + ' Z')
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
                f'viewBox="0 0 {width:.3f} {height:.3f}"><path fill="none" stroke="#ff0000" stroke-width="0.1" '
                f'd="{" ".join(parts)}"/></svg>\n')

    preview = np.full((SIDE, SIDE, 3), (240, 236, 232), np.uint8)
    preview[np.roll(solid, (25, 25), axis=(0, 1)) > 0] = (200, 192, 185)
    shade = np.linspace(0, 1, SIDE)[:, None, None]
    rose = (np.array((232, 190, 165)) * (1 - shade) + np.array((170, 115, 90)) * shade).astype(np.uint8)
    preview = np.where(solid[:, :, None] > 0, np.broadcast_to(rose, preview.shape), preview).astype(np.uint8)
    png = io.BytesIO()
    Image.fromarray(cv2.resize(preview, (900, 900), interpolation=cv2.INTER_AREA)).save(png, 'PNG')
    return {'svg': svg(False), 'mirroredSvg': svg(True),
            'preview': 'data:image/png;base64,' + base64.b64encode(png.getvalue()).decode(),
            'widthMm': round(float(width), 1), 'heightMm': round(float(height), 1),
            'holes': len(shapes) - 1, 'pieces': int(pieces), 'weakParts': int(weak), 'struts': struts,
            'grips': [round(float(w * scale), 1) for w in grips(layer)], 'neckMm': round(thinnest(solid) * float(scale), 2)}


def design(data):
    """Validate a request from the page and build the piece."""
    name = clean_name(data.get('name'))
    size = data.get('sizeMm', 120)
    if isinstance(size, bool) or not isinstance(size, (int, float)) or not SIZE_MM[0] <= size <= SIZE_MM[1]:
        raise ValueError(f'المقاس من {SIZE_MM[0]} إلى {SIZE_MM[1]} مم.')
    return compose(render_name(name, data.get('font', FONTS[0])), float(size), runs_along(name))
