"""طبقة خلفية شفافة (أكريليك) لكل إطار: ظلّ الإطار الخارجي مصمتًا، موسَّعًا OFFSET مم، ومنعَّمًا.

تُبنى من ملفات القص المولَّدة نفسها (بالمليمتر)، فتطابق الإطار تمامًا، ولا تعدّل المولّدين.
الإطارات متعددة الطبقات تأخذ خلفيتها من layer1 (أسفل الطبقات)، والبقية تُلصق فوقها.
الملف الخلفي يحمل الإطار بإزاحة OFFSET: ضع زاوية الإطار عند (OFFSET، OFFSET) من زاوية اللوح.
"""
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from shapely.affinity import translate
from shapely.geometry import Polygon

HERE = Path(__file__).resolve().parent
OUT = HERE / "backing"
OFFSET = 3.0  # هامش اللوح حول الإطار من كل جهة، بالمليمتر
CLOSE = 4.0   # نصف قطر التنعيم: يملأ الفجوات الأضيق من ضعفه فيستقيم الحدّ
# ثقوب التعليق تُفتح في الخلفية أيضًا كي لا يسدّها اللوح: أعلى ثقب في الإطار
HANG = {"lantern", "ramadan-bauble"}


def rings(svg_path):
    d = re.search(r' d="([^"]+)"', svg_path.read_text(encoding="utf-8")).group(1)
    out = []
    for sub in d.split("Z"):
        pts = [tuple(map(float, p.split(","))) for p in re.findall(r"-?[\d.]+,-?[\d.]+", sub)]
        if len(pts) >= 3:
            out.append(Polygon(pts).buffer(0))
    return out


def frame_shape(svg_path):
    """الإطار بثقوبه: الحلقة الكبرى جسم، وما بداخلها ثقوب (pieces=1 مضمون من المولّد)."""
    rs = sorted(rings(svg_path), key=lambda p: p.area, reverse=True)
    body = rs[0]
    for h in rs[1:]:
        body = body.difference(h)
    return body, rs[0], rs[1:]


def backing_for(outer, holes, hang):
    plate = outer.buffer(OFFSET + CLOSE, join_style=1).buffer(-CLOSE, join_style=1)
    if hang and holes:
        top = min(holes, key=lambda h: h.bounds[1])
        plate = plate.difference(top)
    return plate


def path_d(geom, width, mirror):
    parts = []
    polys = getattr(geom, "geoms", [geom])
    for poly in polys:
        for ring in [poly.exterior, *poly.interiors]:
            xs, ys = ring.coords.xy
            pts = [((width - x) if mirror else x, y) for x, y in zip(xs, ys)][:-1]
            parts.append("M" + " L".join(f"{x:.3f},{y:.3f}" for x, y in pts) + " Z")
    return " ".join(parts)


def write_svg(path, geom, width, height, mirror):
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.3f}mm" height="{height:.3f}mm" '
        f'viewBox="0 0 {width:.3f} {height:.3f}"><path fill="none" stroke="#ff0000" stroke-width="0.1" '
        f'd="{path_d(geom, width, mirror)}"/></svg>\n', encoding="utf-8")


def fill(canvas, geom, k, ox, oy):
    for poly in getattr(geom, "geoms", [geom]):
        ext = np.round((np.array(poly.exterior.coords) * k + (ox, oy)) * 16).astype(np.int32)
        cv2.fillPoly(canvas, [ext], 255, cv2.LINE_AA, shift=4)
        for r in poly.interiors:
            hole = np.round((np.array(r.coords) * k + (ox, oy)) * 16).astype(np.int32)
            cv2.fillPoly(canvas, [hole], 0, cv2.LINE_AA, shift=4)


def preview(plate, layers, size=900, margin=40):
    """اللوح الشفاف تحت الإطار: زجاجي فاتح بحافة، وظلّ الإطار عليه."""
    x0, y0, x1, y1 = plate.bounds
    k = (size - 2 * margin) / max(x1 - x0, y1 - y0)
    ox, oy = (size - (x1 - x0) * k) / 2 - x0 * k, (size - (y1 - y0) * k) / 2 - y0 * k
    img = np.full((size, size, 3), (240, 236, 232), np.float32)
    a = np.zeros((size, size), np.uint8)
    fill(a, plate, k, ox, oy)
    a = a / 255.0
    drop = np.roll(a, (7, 7), axis=(0, 1))
    img = img * (1 - 0.18 * drop[..., None])
    glass = np.array((222, 232, 238), np.float32)
    img = img * (1 - 0.55 * a[..., None]) + glass * (0.55 * a[..., None])
    edge = cv2.morphologyEx((a > 0.5).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).astype(np.float32)
    img = img * (1 - 0.6 * edge[..., None]) + np.array((150, 170, 182)) * (0.6 * edge[..., None])
    shade = np.linspace(0, 1, size)[:, None, None]
    tones = [((232, 190, 165), (170, 115, 90)), ((240, 205, 182), (190, 135, 108)), ((250, 224, 205), (214, 166, 136))]
    for i, g in enumerate(layers):
        m = np.zeros((size, size), np.uint8)
        fill(m, g, k, ox, oy)
        m = m / 255.0
        img = img * (1 - 0.35 * np.roll(m, (5, 5), axis=(0, 1))[..., None])
        top, bottom = tones[min(i, 2)]
        tone = np.array(top) * (1 - shade) + np.array(bottom) * shade
        img = img * (1 - m[..., None]) + tone * m[..., None]
    return Image.fromarray(img.clip(0, 255).astype(np.uint8))


def centred(geom, ref):
    """يضع الطبقة العليا في وسط الطبقة السفلى (للمعاينة فقط؛ الطبقات متناظرة)."""
    gx0, gy0, gx1, gy1 = geom.bounds
    rx0, ry0, rx1, ry1 = ref.bounds
    return translate(geom, (rx0 + rx1 - gx0 - gx1) / 2, (ry0 + ry1 - gy0 - gy1) / 2)


def jobs():
    """(الاسم، ملفات الطبقات من الأسفل إلى الأعلى)."""
    out = []
    for folder in (HERE, HERE / "v2", HERE / "v3", HERE / "v4"):
        for svg in sorted(folder.glob("misk-frame-*mm.svg")):
            name = re.sub(r"^misk-frame-|-\d+mm$", "", svg.stem)
            if "-layer" in name:
                if name.endswith("-layer1"):
                    base = name[: -len("-layer1")]
                    layers = sorted(folder.glob(f"misk-frame-{base}-layer*mm.svg"))
                    out.append((base, layers))
                continue
            out.append((name, [svg]))
    return out


def main(only, sheet_name=None):
    """only: أسماء بعينها (فارغة = الكل). sheet_name: اسم لوحة منفصلة لما بُني (الافتراضي للكل وحده)."""
    OUT.mkdir(exist_ok=True)
    previews, bad = [], 0
    for name, files in jobs():
        if only and name not in only:
            continue
        body, outer, holes = frame_shape(files[0])
        plate = backing_for(outer, holes, name in HANG)
        bx0, by0, bx1, by1 = plate.bounds
        plate_n = translate(plate, -bx0, -by0)
        w, h = bx1 - bx0, by1 - by0
        tag = f"misk-backing-{name}-{w:.0f}x{h:.0f}mm"
        write_svg(OUT / f"{tag}.svg", plate_n, w, h, False)
        write_svg(OUT / f"{tag}-mirrored.svg", plate_n, w, h, True)
        layers = [body] + [centred(frame_shape(f)[0], body) for f in files[1:]]
        img = preview(plate, layers)
        img.save(OUT / f"{tag}-preview.png")
        previews.append(img)
        # الشرط: الإطار داخل اللوح بهامش لا يقل عن OFFSET في كل نقطة، واللوح قطعة واحدة
        margin = plate.exterior.distance(outer.exterior) if plate.geom_type == "Polygon" else 0.0
        inside = plate.buffer(1e-6).contains(body)
        ok = plate.geom_type == "Polygon" and margin >= OFFSET - 0.05 and inside
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {name}: {w:.1f}x{h:.1f} mm, frame offset=({-bx0:.2f},{-by0:.2f}) mm, "
              f"min_margin={margin:.2f} mm, layers={len(files)}, hang_hole={name in HANG}", flush=True)
    if only and not sheet_name:
        return bad
    if previews:
        cols, cell = (5 if sheet_name else 6), 500
        rows = -(-len(previews) // cols)
        sheet = Image.new("RGB", (cell * cols, cell * rows), (240, 236, 232))
        for i, p in enumerate(previews):
            sheet.paste(p.resize((cell, cell), Image.LANCZOS), ((i % cols) * cell, (i // cols) * cell))
        sheet.save(OUT / (sheet_name or "backings-contact-sheet.png"))
    return bad


if __name__ == "__main__":
    args = sys.argv[1:]
    sheet = next((a.split("=", 1)[1] for a in args if a.startswith("--sheet=")), None)
    names = {a for a in args if not a.startswith("--")}
    sys.exit(1 if main(names, sheet) else 0)
