"""حزمة إطارات «مسك» كلها: ZIP مرتّب بالمجموعات، وكتالوج PDF بمعاينة كل إطار ولوحه الخلفي ومقاس صورته.

لكل إطار في الحزمة: ملف قصّه (SVG وDXF، عادي ومعكوس)، ولوحه الخلفي، وقالب قصّ الصورة: حدّ الفتحة الظاهرة
موسّعًا PHOTO_OVERLAP مم، فتختفي حافة الصورة تحت شريط الإطار ولا تظهر من ثقوب زخرفته.
لا يعدّل المولّدات ولا مجلداتها: كل ما يبنيه (DXF، القوالب، لوح الزهري) في export/_build ثم يُضغط.

    python -B make_export.py [مسار خط عربي فيه أشكال العرض، الافتراضي Tahoma]
"""
import math
import re
import shutil
import sys
import zipfile
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from shapely.affinity import translate

import make_backings as mb

HERE = Path(__file__).resolve().parent
LASER = HERE.parent
BK = HERE / "backing"
OUT = HERE / "export"
BUILD = OUT / "_build"
FONT = sys.argv[1] if len(sys.argv) > 1 else "C:/Windows/Fonts/tahoma.ttf"
PHOTO_OVERLAP = 2.0  # ما تدخله الصورة تحت الإطار من كل جهة، بالمليمتر
# أصغر طباعة قياسية تغطي قالب الصورة (مم، العرض أصغر)
PRINTS = [((64, 89), "6.4×8.9 سم"), ((89, 127), "9×13 سم"), ((102, 152), "10×15 سم"), ((127, 178), "13×18 سم")]

GROUPS = [
    ("0-floral", "الإطار الزهري الدائري", LASER),
    ("1-original", "المجموعة الأولى: عشرة إطارات", HERE),
    ("2-v2", "المجموعة الثانية (v2): محراب وفانوس ومسجد وطبقات", HERE / "v2"),
    ("3-v3", "المجموعة الثالثة (v3): نقوش إسلامية وهندسية", HERE / "v3"),
    ("4-v4-roses", "المجموعة الرابعة (v4): ورود وأوراق بأشكال مختلفة", HERE / "v4"),
]

AR = {
    "floral-frame": "الإطار الزهري الدائري",
    "arch-floral": "قوس زهري", "arch-laurel": "قوس الغار", "arch-mashrabiya": "قوس المشربية",
    "circle-crescent": "دائرة الهلال", "circle-geometric": "دائرة هندسية", "circle-lattice": "دائرة شبكية",
    "circle-laurel": "إكليل الغار", "circle-rosette": "دائرة الوردة", "rect-mirror": "مرآة مستطيلة",
    "square-rococo": "مربّع روكوكو",
    "arch-mihrab": "قوس المحراب", "lantern": "الفانوس", "layered-mandala": "ماندالا بثلاث طبقات",
    "layered-rosette": "وردة بطبقتين", "mosque": "المسجد", "ring-rosette": "حلقة الوردة",
    "square-girih": "مربّع الگره",
    "crescent-lattice": "الهلال بالشبكة", "dallah": "الدلّة", "heart-girih": "القلب بنقش الگره",
    "hex-star": "النجمة السداسية", "ramadan-bauble": "زينة رمضان", "rect-mashrabiya": "المشربية المستطيلة",
    "rub-hizb": "ربع الحزب", "shamsa": "الشمسة", "stepped-octagon": "المثمن المدرّج",
    "twin-arch": "القوسان التوأمان",
    "rose-arch": "قوس الورود", "rose-arch-pointed": "القوس المدبّب", "rose-cartouche": "الخرطوشة",
    "rose-circle-crescent": "دائرة بنصف إكليل", "rose-circle-wreath": "دائرة بإكليل كامل",
    "rose-diamond": "المعيّن", "rose-heart": "القلب", "rose-hexagon": "السداسي", "rose-octagon": "الثماني",
    "rose-oval-h": "البيضوي الأفقي", "rose-oval-v": "البيضوي الرأسي", "rose-quatrefoil": "الرباعي",
    "rose-rect-h": "المستطيل الأفقي", "rose-rect-v": "المستطيل الرأسي", "rose-scallop": "المحار",
    "rose-square": "المربّع", "rose-squircle": "المربّع المنحني", "rose-stadium": "الكبسولة",
    "rose-teardrop": "القطرة", "rose-twin": "الدائرتان المتداخلتان",
}


# ---------------------------------------------------------------- الهندسة والملفات

def svg_size(p):
    t = p.read_text(encoding="utf-8")[:400]
    return tuple(float(re.search(rf'{k}="([\d.]+)mm"', t).group(1)) for k in ("width", "height"))


def svg_paths(p):
    """المسارات المغلقة كما في الملف (مم، y إلى الأسفل)."""
    d = re.search(r' d="([^"]+)"', p.read_text(encoding="utf-8")).group(1)
    out = []
    for sub in d.split("Z"):
        pts = [tuple(map(float, q.split(","))) for q in re.findall(r"-?[\d.]+,-?[\d.]+", sub)]
        if len(pts) >= 3:
            out.append(pts)
    return out


def write_dxf(path, paths, height):
    """DXF R12 بمضلّعات مغلقة بالمليمتر؛ يُقلب y لأن محور DXF إلى الأعلى فيبقى الشكل كما في SVG."""
    rows = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", "9", "$INSUNITS", "70", "4",
            "9", "$MEASUREMENT", "70", "1", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for pts in paths:
        rows += ["0", "POLYLINE", "8", "CUT", "62", "1", "66", "1", "10", "0.0", "20", "0.0", "30", "0.0", "70", "1"]
        for x, y in pts:
            rows += ["0", "VERTEX", "8", "CUT", "10", f"{x:.3f}", "20", f"{height - y:.3f}", "30", "0.0"]
        rows += ["0", "SEQEND", "8", "CUT"]
    rows += ["0", "ENDSEC", "0", "EOF"]
    path.write_text("\n".join(rows) + "\n", encoding="ascii")


def dxf_for(svg):
    out = BUILD / svg.with_suffix(".dxf").name
    write_dxf(out, svg_paths(svg), svg_size(svg)[1])
    return out


def opening_of(svg):
    """الفتحة: أكبر ثقب داخل جسم الإطار."""
    _, _, holes = mb.frame_shape(svg)
    return max(holes, key=lambda h: h.area)


def designs(folder):
    """(الاسم، طبقات الإطار من الأسفل، معاينة الإطار)."""
    out = []
    pat = "misk-floral-frame-*mm.svg" if folder == LASER else "misk-frame-*mm.svg"
    for svg in sorted(folder.glob(pat)):
        if svg.stem.endswith("-mirrored"):
            continue
        name = re.sub(r"^misk-(frame-)?|-\d+mm$", "", svg.stem)
        if "-layer" in name:
            if name.endswith("-layer1"):
                base = name[: -len("-layer1")]
                layers = sorted(p for p in folder.glob(f"misk-frame-{base}-layer*mm.svg") if "mirrored" not in p.stem)
                out.append((base, layers, folder / f"misk-frame-{base}-stack-preview.png"))
            continue
        out.append((name, [svg], svg.with_name(svg.stem + "-preview.png")))
    return out


def backing(name, layers):
    """ملفات اللوح الخلفي من backing/، وإلا (الزهري) تُبنى في _build بدوال make_backings نفسها."""
    found = [p for p in BK.glob(f"misk-backing-{name}-*mm.svg")
             if re.fullmatch(rf"misk-backing-{re.escape(name)}-\d+x\d+mm", p.stem)]
    if found:
        svg = found[0]
    else:
        body, outer, holes = mb.frame_shape(layers[0])
        plate = mb.backing_for(outer, holes, name in mb.HANG)
        bx0, by0, bx1, by1 = plate.bounds
        w, h = bx1 - bx0, by1 - by0
        tag = f"misk-backing-{name}-{w:.0f}x{h:.0f}mm"
        pn = translate(plate, -bx0, -by0)
        mb.write_svg(BUILD / f"{tag}.svg", pn, w, h, False)
        mb.write_svg(BUILD / f"{tag}-mirrored.svg", pn, w, h, True)
        mb.preview(plate, [body]).save(BUILD / f"{tag}-preview.png")
        svg = BUILD / f"{tag}.svg"
    return svg, svg.with_name(svg.stem + "-mirrored.svg"), svg.with_name(svg.stem + "-preview.png")


def photo(name, layers):
    """قالب الصورة من أضيق فتحة بين الطبقات (هي الظاهرة)، والطباعة القياسية التي تغطيه."""
    op = min((opening_of(p) for p in layers), key=lambda h: h.area)
    tpl = op.buffer(PHOTO_OVERLAP, 64)
    x0, y0, x1, y1 = tpl.bounds
    w, h = math.ceil(x1 - x0), math.ceil(y1 - y0)
    tag = f"misk-photo-{name}-{w}x{h}mm"
    svg = BUILD / f"{tag}.svg"
    mb.write_svg(svg, translate(tpl, -x0, -y0), x1 - x0, y1 - y0, False)
    ox0, oy0, ox1, oy1 = op.bounds
    short, long_ = sorted((w, h))
    std = next((label for (a, b), label in PRINTS if a >= short and b >= long_), "")
    return svg, (ox1 - ox0, oy1 - oy0), (w, h), std


# ---------------------------------------------------------------- الكتالوج

def ar(text):
    """نصّ عربي بترتيب العرض. علامة LRM حول «×» تُبقي «العرض×الارتفاع» بترتيبه، وإلا انقلب إلى «الارتفاع×العرض»."""
    lrm = "‎"
    shown = get_display(arabic_reshaper.reshape(text.replace("×", f"{lrm}×{lrm}")))
    return shown.replace(lrm, "")


def thumb(path, px=520):
    im = Image.open(path).convert("RGB")
    im.thumbnail((px, px), Image.LANCZOS)
    return ImageReader(im)


def catalog(pdf, items, total):
    c = canvas.Canvas(str(pdf), pagesize=A4)
    W, H = A4
    M = 36
    c.setTitle("Misk laser frames catalog")
    c.setFillColorRGB(0.42, 0.27, 0.2)
    c.setFont("AR", 30)
    c.drawCentredString(W / 2, H - 230, ar("إطارات «مسك» للقص بالليزر"))
    c.setFont("AR", 15)
    c.setFillColorRGB(0.25, 0.25, 0.25)
    lines = [f"{total} إطارًا في {len(items)} مجموعات، ولكل إطار لوح خلفي شفاف بهامش 3 مم وقالب لقصّ الصورة",
             "ملفات القص SVG وDXF بالمليمتر، ولكل منها نسخة معكوسة (mirrored)"]
    for i, ln in enumerate(lines):
        c.drawCentredString(W / 2, H - 285 - i * 26, ar(ln))
    y = H - 380
    c.setFont("AR", 13)
    for key, title, rows in items:
        c.drawRightString(W - 110, y, ar(f"{title} ({len(rows)})"))
        c.drawString(110, y, key)
        y -= 24
    c.setFont("AR", 10)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    notes = ["التجميع من الخلف إلى الأمام: اللوح الخلفي، ثم الصورة مقصوصة بقالبها، ثم الإطار (فطبقاته من الأولى صعودًا)",
             "ضع زاوية الإطار على بعد 3 مم من زاوية اللوح الخلفي في الاتجاهين، ووسّط الصورة تحت الفتحة",
             f"قالب الصورة = الفتحة الظاهرة موسّعة {PHOTO_OVERLAP:g} مم من كل جهة؛ الطباعة المذكورة أصغر مقاس قياسي يغطيه"]
    for i, ln in enumerate(notes):
        c.drawCentredString(W / 2, 110 - i * 18, ar(ln))
    c.showPage()

    cols, rws = 2, 3
    head = 54
    cw, ch = (W - 2 * M) / cols, (H - 2 * M - head) / rws
    page = 1
    for key, title, rows in items:
        for start in range(0, len(rows), cols * rws):
            page += 1
            c.setFillColorRGB(0.42, 0.27, 0.2)
            c.setFont("AR", 16)
            c.drawRightString(W - M, H - M - 18, ar(title))
            c.setFont("AR", 9)
            c.setFillColorRGB(0.5, 0.5, 0.5)
            c.drawString(M, H - M - 16, key)
            c.drawCentredString(W / 2, 22, str(page))
            for i, r in enumerate(rows[start:start + cols * rws]):
                col, row = (cols - 1 - i % cols), i // cols   # من اليمين إلى اليسار
                x0, y0 = M + col * cw, H - M - head - (row + 1) * ch
                c.setStrokeColorRGB(0.86, 0.82, 0.78)
                c.roundRect(x0 + 4, y0 + 4, cw - 8, ch - 8, 8, stroke=1, fill=0)
                img = (cw - 30) / 2
                iy = y0 + 80 + (ch - 88 - img) / 2
                c.drawImage(thumb(r["prev"]), x0 + cw / 2 + 3, iy, img, img, preserveAspectRatio=True)
                c.drawImage(thumb(r["b"][2]), x0 + 12, iy, img, img, preserveAspectRatio=True)
                c.setFont("AR", 7.5)
                c.setFillColorRGB(0.5, 0.5, 0.5)
                c.drawCentredString(x0 + cw * 0.75, iy - 10, ar("الإطار"))
                c.drawCentredString(x0 + cw * 0.25, iy - 10, ar("مع اللوح الخلفي"))
                c.setFillColorRGB(0.15, 0.15, 0.15)
                c.setFont("AR", 12.5)
                c.drawRightString(x0 + cw - 16, y0 + 48, ar(AR[r["name"]]))
                c.setFont("AR", 8.5)
                c.setFillColorRGB(0.35, 0.35, 0.35)
                c.drawString(x0 + 16, y0 + 48, r["name"])
                w, h = r["size"]
                bw, bh = r["bsize"]
                lay = {1: "", 2: "، طبقتان"}.get(len(r["layers"]), f"، {len(r['layers'])} طبقات")
                c.drawRightString(x0 + cw - 16, y0 + 31, ar(f"الإطار {w:.1f}×{h:.1f} مم، اللوح {bw:.0f}×{bh:.0f} مم{lay}"))
                (ow, oh), (pw, ph), std = r["opening"], r["photo"][1:], r["std"]
                std = f"، طباعة {std}" if std else ""
                c.drawRightString(x0 + cw - 16, y0 + 16, ar(f"الفتحة {ow:.0f}×{oh:.0f} مم، قالب الصورة {pw}×{ph} مم{std}"))
            c.showPage()
    c.save()
    return page


# ---------------------------------------------------------------- الحزمة

def main():
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir(parents=True)
    pdfmetrics.registerFont(TTFont("AR", FONT))
    items = []
    for key, title, folder in GROUPS:
        rows = []
        for name, layers, prev in designs(folder):
            assert name in AR, name
            b = backing(name, layers)
            p_svg, opening, p_size, std = photo(name, layers)
            for p in [*layers, prev, *b]:
                assert p.exists(), p
            rows.append({"name": name, "layers": layers, "prev": prev, "b": b, "size": svg_size(layers[0]),
                         "bsize": svg_size(b[0]), "opening": opening, "photo": (p_svg, *p_size), "std": std})
        items.append((key, title, rows))
    total = sum(len(r) for _, _, r in items)

    pdf = OUT / "misk-frames-catalog.pdf"
    pages = catalog(pdf, items, total)

    z = OUT / "misk-frames-all.zip"
    root = "misk-frames-all"
    n = 0
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(pdf, f"{root}/misk-frames-catalog.pdf")
        for key, _, rows in items:
            for r in rows:
                cut = []
                for p in r["layers"]:
                    cut += [p, p.with_name(p.stem + "-mirrored.svg")]
                cut += [r["b"][0], r["b"][1], r["photo"][0]]
                files = cut + [dxf_for(p) for p in cut]
                files += [p.with_name(p.stem + "-preview.png") for p in r["layers"]] + [r["b"][2]]
                if len(r["layers"]) > 1:
                    files.append(r["prev"])
                for p in files:
                    assert p.exists(), p
                    zf.write(p, f"{root}/{key}/{r['name']}/{p.name}")
                    n += 1
    shutil.rmtree(BUILD)
    print(f"designs={total} pages={pages} files={n} pdf={pdf.stat().st_size // 1024}KB zip={z.stat().st_size // 1024}KB")
    for _, _, rows in items:
        for r in rows:
            (ow, oh), (_, pw, ph) = r["opening"], r["photo"]
            print(f"  {r['name']:22s} opening={ow:5.1f}x{oh:5.1f} photo={pw}x{ph} print={r['std'] or '-'}")


if __name__ == "__main__":
    main()
