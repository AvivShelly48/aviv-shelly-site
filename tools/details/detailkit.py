# -*- coding: utf-8 -*-
"""
detailkit — ‏מנוע לבניית פרטים אדריכליים בחתך מתוך תיאור מילולי.

‏כל פרט נכתב כסקריפט פייתון קצר שמתאר את החתך במילימטרים, ומופק
‏בשני פורמטים מאותה גאומטריה בדיוק:

  *.dxf  — ‏קובץ עבודה ליועצים. שכבות מופרדות, מילויי חומרים תקניים,
           ‏מידות ומידע טקסטואלי. נפתח ב-AutoCAD, ב-Revit (Import CAD)
           ‏וב-SketchUp (Import).
  *.svg  — ‏תצוגה מהירה לאישור מול הלקוח לפני שהקובץ יוצא ליועץ.

‏מוסכמות:
  •‏ הגאומטריה נכתבת במילימטרים בגודל אמיתי (1:1).
  •‏ ציר Y חיובי כלפי מעלה.
  •‏ גדלי טקסט, חיצים ועובי קווים נכתבים במ״מ על הנייר ומוכפלים
    ‏בקנה המידה, כך שפרט 1:5 ופרט 1:20 יוצאים קריאים באותה מידה.
"""

from __future__ import annotations

import datetime as _dt
import math
import os
from dataclasses import dataclass, field

import ezdxf
from ezdxf.enums import TextEntityAlignment

# ---------------------------------------------------------------- שכבות

@dataclass(frozen=True)
class Layer:
    name: str
    color: int          # ACI
    lw: float           # ‏עובי קו במ״מ על הנייר
    desc: str


LAYERS = {
    "BETON":  Layer("A-BETON",  8,  0.50, "בטון מזוין"),
    "BLOCK":  Layer("A-BLOCK",  9,  0.35, "בנייה / בלוקים"),
    "BIDUD":  Layer("A-BIDUD",  4,  0.25, "בידוד תרמי ואקוסטי"),
    "ITUM":   Layer("A-ITUM",   1,  0.50, "איטום"),
    "MEDA":   Layer("A-MEDA",   9,  0.18, "מדה ושכבות מילוי"),
    "GMR":    Layer("A-GMR",    32, 0.25, "גמר וריצוף"),
    "METL":   Layer("A-METL",   5,  0.35, "מתכת ואלומיניום"),
    "ZIYUN":  Layer("A-ZIYUN",  2,  0.50, "זיון"),
    "KARKA":  Layer("A-KARKA",  33, 0.18, "מילוי וקרקע"),
    "DIM":    Layer("A-DIM",    3,  0.18, "מידות"),
    "TEXT":   Layer("A-TEXT",   7,  0.18, "קריאות והערות"),
    "SYMB":   Layer("A-SYMB",   6,  0.25, "סמלי מפלס וסימונים"),
    "FRAME":  Layer("0-FRAME",  7,  0.35, "מסגרת וכותרת"),
}

# -------------------------------------------------------------- חומרים

@dataclass(frozen=True)
class Material:
    dxf_pattern: str
    dxf_scale: float        # ‏ביחס לקנה המידה
    dxf_angle: float
    svg: str                # ‏מזהה pattern או צבע מלא
    solid: bool = False


MATERIALS = {
    "concrete":   Material("AR-CONC",    0.30, 0,  "m-concrete"),
    "precast":    Material("CONC_PRECAST", 0.60, 0, "m-precast"),
    "block":      Material("V_MASONRY200x100", 0.10, 0, "m-block"),
    "insulation": Material("INSULATION", 0.35, 0,  "m-insulation"),
    "acoustic":   Material("CORK",       0.30, 0,  "m-acoustic"),
    "screed":     Material("SCREED",     0.30, 0,  "m-screed"),
    "sand":       Material("SAND",       0.25, 0,  "m-screed"),
    "gravel":     Material("GRAVEL",     0.30, 0,  "m-gravel"),
    "soil":       Material("EARTH",      0.50, 45, "m-soil"),
    "waterproof": Material("SOLID",      1.00, 0,  "#c0392b", solid=True),
    "metal":      Material("SOLID",      1.00, 0,  "#5b7c99", solid=True),
    "tile":       Material("SOLID",      1.00, 0,  "#8d8478", solid=True),
    "plaster":    Material("SOLID",      1.00, 0,  "#e8e2d8", solid=True),
    "glass":      Material("GLASS",      0.40, 0,  "#bcd7e0"),
    "wood":       Material("WOOD1",      0.30, 0,  "#b08c5a"),
    "sealant":    Material("SOLID",      1.00, 0,  "#3f3f3f", solid=True),
    "rebar":      Material("SOLID",      1.00, 0,  "#c9a227", solid=True),
    # ‏מילוי נייטרלי לסימון אזור בתנוחה (‏אזור מסמך, אזור יציקה)
    "hatch":      Material("ANSI31",     0.30, 0,  "m-hatch"),
}

ACI_RGB = {
    1: "#d33", 2: "#c9a227", 3: "#3a3", 4: "#2aa8b0", 5: "#36c",
    6: "#a3a", 7: "#1a1a1a", 8: "#6b6b6b", 9: "#9a9a9a",
    30: "#b96a2a", 32: "#8d5a2b", 33: "#8a7a4a",
}


def _rgb(aci: int) -> str:
    return ACI_RGB.get(aci, "#1a1a1a")


# --------------------------------------------------------------- רשומות

@dataclass
class _Shape:
    pts: list
    layer: str
    material: str | None
    closed: bool
    lw: float | None = None


@dataclass
class _Line:
    p1: tuple
    p2: tuple
    layer: str
    lw: float | None = None
    dashed: bool = False


@dataclass
class _Dim:
    p1: tuple
    p2: tuple
    base: float          # ‏קו המידה: y עבור אופקי, x עבור אנכי
    vertical: bool
    text: str | None


@dataclass
class _Leader:
    target: tuple
    text_pt: tuple
    text: str
    align_right: bool


@dataclass
class _Level:
    pt: tuple
    text: str
    to_right: bool


@dataclass
class _Key:
    target: tuple
    at: tuple            # ‏מרכז הבועה
    num: int
    text: str


@dataclass
class _Text:
    pt: tuple
    text: str
    height_mm: float
    bold: bool
    align: str           # left | right | center


# ------------------------------------------------------------ גיליונות

# ‏מידות נייר במ״מ, לרוחב
ISO_SHEETS = [("A4", 297, 210), ("A3", 420, 297), ("A2", 594, 420),
              ("A1", 841, 594), ("A0", 1189, 841)]


def fit_sheet(w_paper, h_paper):
    """‏הגיליון התקני הקטן ביותר שהשרטוט נכנס אליו, או ``None`` אם אין כזה."""
    for name, pw, ph in ISO_SHEETS:
        if w_paper <= pw and h_paper <= ph:
            return name, pw, ph
        if w_paper <= ph and h_paper <= pw:
            return name + " לאורך", ph, pw
    return None


def nice_bar_length(scale, target_paper_mm=55):
    """‏אורך עגול לסרגל קנה המידה, ביחידות מודל."""
    limit = target_paper_mm * scale
    best = 10
    for step in (10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000):
        if step <= limit:
            best = step
    return best


# ---------------------------------------------------------------- הפרט

class Detail:
    """‏בונה פרט אחד. הגאומטריה נצברת ואז נשמרת ל-DXF ול-SVG."""

    def __init__(self, *, title, number, project, scale=5,
                 drawn_by="Shelly Urban Group", date=None, notes=None,
                 subtitle="", paper=True):
        self.title = title
        self.subtitle = subtitle
        self.number = number
        self.project = project
        self.scale = scale
        self.drawn_by = drawn_by
        self.date = date or _dt.date.today().isoformat()
        self.notes = list(notes or [])
        self.paper = paper           # ‏להרחיב את המסגרת לגיליון ISO תקני
        self.sheet_name = None       # ‏מתמלא ב-_sheet()

        self.shapes: list[_Shape] = []
        self.lines: list[_Line] = []
        self.dims: list[_Dim] = []
        self.leaders: list[_Leader] = []
        self.levels: list[_Level] = []
        self.texts: list[_Text] = []
        self.keys: list[_Key] = []

    # ‏גדלים על הנייר, מומרים ליחידות המודל
    @property
    def ts(self) -> float:            # ‏גובה טקסט רגיל
        return 2.2 * self.scale

    @property
    def ts_small(self) -> float:
        return 1.8 * self.scale

    @property
    def bubble_r(self) -> float:
        return 3.4 * self.scale

    @property
    def _legend_cols(self) -> int:
        n = len(self.keys)
        return 3 if n > 12 else (2 if n > 6 else 1)

    def _legend_rows(self):
        """‏מחזיר את שורות המקרא לפי עמודות, מימין לשמאל."""
        n = len(self.keys)
        if not n:
            return []
        cols = self._legend_cols
        per = -(-n // cols)
        return [self.keys[c * per:(c + 1) * per] for c in range(cols)]

    def _lw(self, mm: float) -> float:
        return mm * self.scale

    # ---------------------------------------------------------- גאומטריה

    def poly(self, pts, *, layer, material=None, closed=True, lw=None):
        self.shapes.append(_Shape([tuple(p) for p in pts], layer, material, closed, lw))
        return self

    def rect(self, x, y, w, h, *, layer, material=None):
        return self.poly([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                         layer=layer, material=material)

    def band(self, x0, x1, y_bot, y_top_left, y_top_right=None, *, layer, material=None):
        """‏שכבה בעלת פנים עליונים משופעים — למדות שיפוע ולגגות."""
        y_top_right = y_top_left if y_top_right is None else y_top_right
        return self.poly([(x0, y_bot), (x1, y_bot), (x1, y_top_right), (x0, y_top_left)],
                         layer=layer, material=material)

    def line(self, p1, p2, *, layer, lw=None, dashed=False):
        self.lines.append(_Line(tuple(p1), tuple(p2), layer, lw, dashed))
        return self

    def bar(self, p1, p2, *, layer="ZIYUN"):
        """‏מוט זיון בחתך אורכי."""
        return self.line(p1, p2, layer=layer, lw=0.7)

    def bar_section(self, c, dia=12, *, layer="ZIYUN"):
        """‏מוט זיון בחתך רוחבי — עיגול מלא."""
        r = dia / 2.0
        pts = [(c[0] + r * math.cos(t), c[1] + r * math.sin(t))
               for t in [i * math.pi / 12 for i in range(24)]]
        return self.poly(pts, layer=layer, material="rebar")

    def section_mark(self, p1, p2, label, *, look=1):
        """‏סימון חתך בתנוחה.

        ‏מצייר זנב קצר בכל קצה של קו החתך, חץ לכיוון המבט ואות מזהה —
        ‏בלי למתוח קו על פני השרטוט. ``look`` ‏הוא 1± ובוחר את צד המבט.
        """
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        nx, ny = -uy * look, ux * look
        tail = 5 * self.ts
        arrow = 4 * self.ts
        head, half = 2.2 * self.scale, 0.8 * self.scale

        for end, ox, oy in ((p1, -ux, -uy), (p2, ux, uy)):
            base = (end[0] + ox * tail, end[1] + oy * tail)
            self.line(end, base, layer="SYMB", lw=0.7)
            tip = (base[0] + nx * arrow, base[1] + ny * arrow)
            self.line(base, tip, layer="SYMB", lw=0.7)
            back = (tip[0] - nx * head, tip[1] - ny * head)
            self.poly([tip,
                       (back[0] + ux * half, back[1] + uy * half),
                       (back[0] - ux * half, back[1] - uy * half)],
                      layer="SYMB", material="sealant")
            self.text((end[0] + ox * (tail + 3.5 * self.ts),
                       end[1] + oy * (tail + 3.5 * self.ts)),
                      label, height=self.ts * 1.3, bold=True, align="center")
        return self

    # ---------------------------------------------------------- הערות

    def dim_h(self, x1, x2, y, *, text=None, frm=None):
        """‏מידה אופקית. ``y`` הוא קו המידה, ``frm`` גובה הפריט הנמדד."""
        f = y if frm is None else frm
        self.dims.append(_Dim((x1, f), (x2, f), y, False, text))
        return self

    def dim_v(self, y1, y2, x, *, text=None, frm=None):
        """‏מידה אנכית. ``x`` הוא קו המידה, ``frm`` מיקום הפריט הנמדד."""
        f = x if frm is None else frm
        self.dims.append(_Dim((f, y1), (f, y2), x, True, text))
        return self

    def leader(self, target, text_pt, text):
        self.leaders.append(_Leader(tuple(target), tuple(text_pt), text,
                                    align_right=text_pt[0] < target[0]))
        return self

    def level(self, pt, text, *, to_right=True):
        self.levels.append(_Level(tuple(pt), text, to_right))
        return self

    def key(self, target, at, text):
        """‏בועה ממוספרת על השרטוט; הטקסט עובר למקרא שמתחת לפרט."""
        self.keys.append(_Key(tuple(target), tuple(at), len(self.keys) + 1, text))
        return self

    def text(self, pt, text, *, height=None, bold=False, align="left"):
        self.texts.append(_Text(tuple(pt), text, height or self.ts, bold, align))
        return self

    # ---------------------------------------------------------- גבולות

    def _content_bbox(self):
        xs, ys = [], []

        def add(p):
            xs.append(p[0]); ys.append(p[1])

        for s in self.shapes:
            for p in s.pts: add(p)
        for l in self.lines:
            add(l.p1); add(l.p2)
        for d in self.dims:
            add(d.p1); add(d.p2)
            if d.vertical:
                xs.append(d.base + 12 * self.scale)
                xs.append(d.base - 12 * self.scale)
            else:
                ys.append(d.base + 8 * self.scale)
                ys.append(d.base - 8 * self.scale)
        for ld in self.leaders:
            add(ld.target); add(ld.text_pt)
            w = len(ld.text) * 0.50 * self.ts
            xs.append(ld.text_pt[0] - w if ld.align_right else ld.text_pt[0] + w)
            ys.append(ld.text_pt[1] + self.ts)
        for lv in self.levels:
            add(lv.pt)
            xs.append(lv.pt[0] + (1 if lv.to_right else -1) * (len(lv.text) + 6) * 0.6 * self.ts)
            ys.append(lv.pt[1] + 4 * self.ts)
        for k in self.keys:
            add(k.target)
            xs.append(k.at[0] - self.bubble_r); xs.append(k.at[0] + self.bubble_r)
            ys.append(k.at[1] - self.bubble_r); ys.append(k.at[1] + self.bubble_r)
        for t in self.texts:
            add(t.pt)
            xs.append(t.pt[0] + len(t.text) * 0.6 * t.height_mm)
            xs.append(t.pt[0] - len(t.text) * 0.6 * t.height_mm)
            ys.append(t.pt[1] + t.height_mm)

        if not xs:
            raise ValueError("‏הפרט ריק — לא נוספה גאומטריה")
        return min(xs), min(ys), max(xs), max(ys)

    def _sheet(self):
        """‏מחזיר את מסגרת הגיליון ואת רצועת הכותרת."""
        x0, y0, x1, y1 = self._content_bbox()
        m = 14 * self.scale
        tb_h = (24 + 5.2 * max(0, len(self.notes))) * self.scale

        cols = self._legend_rows()
        lg_h = 0.0
        min_w = 210 * self.scale
        if cols:
            rows = max(len(c) for c in cols)
            lg_h = (rows * 5.4 + 11) * self.scale
            longest = max(len(k.text) for k in self.keys)
            col_w = longest * 0.55 * self.ts_small + 16 * self.scale
            min_w = max(min_w, len(cols) * col_w + 24 * self.scale)

        fx0, fy0 = x0 - m, y0 - m - tb_h - lg_h
        fx1, fy1 = x1 + m, y1 + m
        if fx1 - fx0 < min_w:
            pad = (min_w - (fx1 - fx0)) / 2
            fx0 -= pad; fx1 += pad

        # ‏הרחבה לגיליון תקני, כדי שהפלט יודפס כמו שהוא
        self.sheet_name = None
        if self.paper:
            fit = fit_sheet((fx1 - fx0) / self.scale, (fy1 - fy0) / self.scale)
            if fit:
                self.sheet_name, pw, ph = fit
                dx = (pw * self.scale - (fx1 - fx0)) / 2
                dy = (ph * self.scale - (fy1 - fy0)) / 2
                fx0 -= dx; fx1 += dx
                # ‏חצי מעל השרטוט וחצי מתחתיו, כדי שהפרט יישאר ממורכז
                # ‏במרחב שבין המסגרת העליונה לרצועת המקרא
                fy0 -= dy; fy1 += dy
        return (fx0, fy0, fx1, fy1), tb_h, lg_h

    # ---------------------------------------------------------- פלט DXF

    def _to_dxf(self, path):
        doc = ezdxf.new("R2010", setup=True)
        doc.header["$INSUNITS"] = 4          # ‏מילימטרים
        doc.header["$MEASUREMENT"] = 1
        msp = doc.modelspace()

        for key, ly in LAYERS.items():
            doc.layers.add(ly.name, color=ly.color,
                           lineweight=int(round(ly.lw * 100)))

        ds = doc.dimstyles.duplicate_entry("EZDXF", "DETAIL")
        ds.dxf.dimtxt = self.ts
        ds.dxf.dimasz = 1.6 * self.scale
        ds.dxf.dimexe = 1.2 * self.scale
        ds.dxf.dimexo = 1.2 * self.scale
        ds.dxf.dimgap = 0.7 * self.scale
        ds.dxf.dimdec = 0
        ds.dxf.dimtad = 1
        ds.dxf.dimscale = 1.0

        def L(key):
            return LAYERS[key].name

        for s in self.shapes:
            attribs = {"layer": L(s.layer)}
            if s.lw is not None:
                attribs["lineweight"] = int(round(self._lw(s.lw) / self.scale * 100))
            msp.add_lwpolyline(s.pts, close=s.closed, dxfattribs=attribs)
            if s.material:
                mat = MATERIALS[s.material]
                h = msp.add_hatch(color=LAYERS[s.layer].color,
                                  dxfattribs={"layer": L(s.layer)})
                h.paths.add_polyline_path(s.pts, is_closed=True)
                if mat.solid:
                    h.set_solid_fill(color=LAYERS[s.layer].color)
                else:
                    h.set_pattern_fill(mat.dxf_pattern,
                                       scale=mat.dxf_scale * self.scale,
                                       angle=mat.dxf_angle)

        for ln in self.lines:
            msp.add_line(ln.p1, ln.p2, dxfattribs={
                "layer": L(ln.layer),
                "linetype": "DASHED" if ln.dashed else "BYLAYER"})

        for d in self.dims:
            if d.vertical:
                dim = msp.add_linear_dim(base=(d.base, d.p1[1]), p1=d.p1, p2=d.p2,
                                         angle=90, dimstyle="DETAIL",
                                         text=d.text or "<>",
                                         dxfattribs={"layer": L("DIM")})
            else:
                dim = msp.add_linear_dim(base=(d.p1[0], d.base), p1=d.p1, p2=d.p2,
                                         dimstyle="DETAIL", text=d.text or "<>",
                                         dxfattribs={"layer": L("DIM")})
            dim.render()

        for ld in self.leaders:
            elbow = (ld.text_pt[0] + (6 * self.scale if ld.align_right else -6 * self.scale),
                     ld.text_pt[1])
            msp.add_lwpolyline([ld.target, elbow, ld.text_pt],
                               dxfattribs={"layer": L("TEXT")})
            msp.add_circle(ld.target, 0.7 * self.scale, dxfattribs={"layer": L("TEXT")})
            t = msp.add_text(ld.text, height=self.ts, dxfattribs={"layer": L("TEXT")})
            t.set_placement(
                (ld.text_pt[0] + (2 * self.scale if not ld.align_right else -2 * self.scale),
                 ld.text_pt[1] + 0.8 * self.scale),
                align=TextEntityAlignment.RIGHT if ld.align_right else TextEntityAlignment.LEFT)

        for lv in self.levels:
            s = 2.2 * self.scale
            d = 1 if lv.to_right else -1
            msp.add_lwpolyline([(lv.pt[0] - s, lv.pt[1] + s), (lv.pt[0], lv.pt[1]),
                                (lv.pt[0] + s, lv.pt[1] + s)],
                               dxfattribs={"layer": L("SYMB")})
            msp.add_line((lv.pt[0] - s, lv.pt[1] + s), (lv.pt[0] + s * 6 * d, lv.pt[1] + s),
                         dxfattribs={"layer": L("SYMB")})
            t = msp.add_text(lv.text, height=self.ts, dxfattribs={"layer": L("SYMB")})
            t.set_placement((lv.pt[0] + s * 6.5 * d, lv.pt[1] + s * 1.4),
                            align=TextEntityAlignment.LEFT if lv.to_right
                            else TextEntityAlignment.RIGHT)

        for tx in self.texts:
            t = msp.add_text(tx.text, height=tx.height_mm, dxfattribs={"layer": L("TEXT")})
            align = {"left": TextEntityAlignment.LEFT,
                     "right": TextEntityAlignment.RIGHT,
                     "center": TextEntityAlignment.MIDDLE_CENTER}[tx.align]
            t.set_placement(tx.pt, align=align)

        # ‏בועות ממוספרות
        r = self.bubble_r
        for k in self.keys:
            sx, sy = _toward(k.at, k.target, r)
            msp.add_line((sx, sy), k.target, dxfattribs={"layer": L("TEXT")})
            msp.add_circle(k.target, 0.8 * self.scale, dxfattribs={"layer": L("TEXT")})
            msp.add_circle(k.at, r, dxfattribs={"layer": L("TEXT")})
            t = msp.add_text(str(k.num), height=self.ts,
                             dxfattribs={"layer": L("TEXT")})
            t.set_placement(k.at, align=TextEntityAlignment.MIDDLE_CENTER)

        # ‏מסגרת, מקרא וכותרת
        (fx0, fy0, fx1, fy1), tb_h, lg_h = self._sheet()
        msp.add_lwpolyline([(fx0, fy0), (fx1, fy0), (fx1, fy1), (fx0, fy1)],
                           close=True, dxfattribs={"layer": L("FRAME")})
        msp.add_line((fx0, fy0 + tb_h), (fx1, fy0 + tb_h), dxfattribs={"layer": L("FRAME")})

        pad = 4 * self.scale
        if lg_h:
            top = fy0 + tb_h + lg_h
            msp.add_line((fx0, top), (fx1, top), dxfattribs={"layer": L("FRAME")})
            t = msp.add_text("מקרא", height=self.ts, dxfattribs={"layer": L("FRAME")})
            t.set_placement((fx1 - pad, top - pad - self.ts),
                            align=TextEntityAlignment.RIGHT)
            for cx_right, y, k in self._legend_layout(fx0, fx1, fy0 + tb_h, lg_h):
                lr = 2.3 * self.scale
                msp.add_circle((cx_right - lr, y + self.ts_small * 0.35), lr,
                               dxfattribs={"layer": L("FRAME")})
                t = msp.add_text(str(k.num), height=self.ts_small,
                                 dxfattribs={"layer": L("FRAME")})
                t.set_placement((cx_right - lr, y + self.ts_small * 0.35),
                                align=TextEntityAlignment.MIDDLE_CENTER)
                t = msp.add_text(k.text, height=self.ts_small,
                                 dxfattribs={"layer": L("FRAME")})
                t.set_placement((cx_right - 2 * lr - 1.5 * self.scale, y),
                                align=TextEntityAlignment.RIGHT)

        boxes, labels, caption = self._scalebar(fx0, fy0, tb_h)
        for bx, by, bw, bh, filled in boxes:
            pts = [(bx, by), (bx + bw, by), (bx + bw, by + bh), (bx, by + bh)]
            msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": L("FRAME")})
            if filled:
                hatch = msp.add_hatch(color=7, dxfattribs={"layer": L("FRAME")})
                hatch.paths.add_polyline_path(pts, is_closed=True)
                hatch.set_solid_fill(color=7)
        for lx, ly, txt in labels:
            t = msp.add_text(txt, height=self.ts_small, dxfattribs={"layer": L("FRAME")})
            t.set_placement((lx, ly - self.ts_small),
                            align=TextEntityAlignment.MIDDLE_CENTER)
        t = msp.add_text(caption[2], height=self.ts_small,
                         dxfattribs={"layer": L("FRAME")})
        t.set_placement((caption[0], caption[1]), align=TextEntityAlignment.LEFT)

        rows = self._titleblock_rows()
        y = fy0 + tb_h - pad - self.ts
        for txt, h, bold in rows:
            t = msp.add_text(txt, height=h, dxfattribs={"layer": L("FRAME")})
            t.set_placement((fx1 - pad, y), align=TextEntityAlignment.RIGHT)
            y -= h * 1.9

        doc.saveas(path)
        return path

    def _legend_layout(self, fx0, fx1, base_y, lg_h):
        """‏מניב (‏קצה ימני של העמודה, y של השורה, הרשומה) לכל פריט במקרא."""
        cols = self._legend_rows()
        if not cols:
            return
        pad = 6 * self.scale
        col_w = (fx1 - fx0 - 2 * pad) / len(cols)
        y_top = base_y + lg_h - pad - self.ts - 6 * self.scale
        for ci, col in enumerate(cols):
            right = fx1 - pad - ci * col_w
            for ri, k in enumerate(col):
                yield right, y_top - ri * 5.4 * self.scale, k

    def _scalebar(self, fx0, fy0, tb_h, segments=4):
        """‏סרגל קנה מידה: תיבות מתחלפות ותוויות, ביחידות המודל."""
        L = nice_bar_length(self.scale)
        seg = L / segments
        h = 2.0 * self.scale
        bx = fx0 + 7 * self.scale
        by = fy0 + tb_h * 0.52
        boxes = [(bx + i * seg, by, seg, h, i % 2 == 0) for i in range(segments)]
        labels = [(bx, by - 1.6 * self.scale, "0"),
                  (bx + L, by - 1.6 * self.scale, f"{L:g}")]
        caption = (bx, by + h + 1.4 * self.scale, f"קנ״מ 1:{self.scale} · מ״מ")
        return boxes, labels, caption

    def _titleblock_rows(self):
        rows = [(f"{self.title}", self.ts * 1.5, True)]
        if self.subtitle:
            rows.append((self.subtitle, self.ts, False))
        sheet = f"   |   גיליון {self.sheet_name}" if self.sheet_name else ""
        rows.append((f"פרויקט: {self.project}   |   פרט מס׳ {self.number}   |   "
                     f"קנ״מ 1:{self.scale}   |   מידות במ״מ{sheet}   |   {self.date}",
                     self.ts_small, False))
        rows.append((f"עורך: {self.drawn_by}", self.ts_small, False))
        for i, n in enumerate(self.notes, 1):
            rows.append((f"{i}. {n}", self.ts_small, False))
        return rows

    # ---------------------------------------------------------- פלט SVG

    def _to_svg(self, path):
        (fx0, fy0, fx1, fy1), tb_h, lg_h = self._sheet()
        W, H = fx1 - fx0, fy1 - fy0

        def P(p):
            """‏מודל -> מרחב SVG (‏היפוך ציר Y)."""
            return (p[0] - fx0, fy1 - p[1])

        o = []
        o.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.1f} {H:.1f}" '
                 f'width="100%" style="max-width:1100px;font-family:\'Noto Sans Hebrew\','
                 f'\'Arial Hebrew\',Arial,sans-serif">')
        o.append(self._svg_defs())
        o.append(f'<rect x="0" y="0" width="{W:.1f}" height="{H:.1f}" fill="#fbfaf7"/>')

        for s in self.shapes:
            pts = " ".join(f"{x:.2f},{y:.2f}" for x, y in (P(p) for p in s.pts))
            ly = LAYERS[s.layer]
            fill = "none"
            if s.material:
                mat = MATERIALS[s.material]
                fill = mat.svg if mat.solid else f"url(#{mat.svg})"
            lw = self._lw(s.lw if s.lw is not None else ly.lw)
            o.append(f'<polygon points="{pts}" fill="{fill}" stroke="{_rgb(ly.color)}" '
                     f'stroke-width="{lw:.2f}" stroke-linejoin="round"/>')

        for ln in self.lines:
            ly = LAYERS[ln.layer]
            (x1, y1), (x2, y2) = P(ln.p1), P(ln.p2)
            dash = f' stroke-dasharray="{3*self.scale},{2*self.scale}"' if ln.dashed else ""
            o.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                     f'stroke="{_rgb(ly.color)}" '
                     f'stroke-width="{self._lw(ln.lw if ln.lw is not None else ly.lw):.2f}"'
                     f'{dash} stroke-linecap="round"/>')

        o.extend(self._svg_dims(P))
        o.extend(self._svg_leaders(P))
        o.extend(self._svg_levels(P))
        o.extend(self._svg_keys(P))

        for tx in self.texts:
            x, y = P(tx.pt)
            anchor = _anchor(tx.align)
            weight = ' font-weight="700"' if tx.bold else ''
            o.append(f'<text x="{x:.2f}" y="{y:.2f}" font-size="{tx.height_mm:.2f}" '
                     f'text-anchor="{anchor}" direction="rtl" fill="#1a1a1a"'
                     f'{weight}>{_esc(tx.text)}</text>')

        # ‏מסגרת וכותרת
        fw = self._lw(LAYERS["FRAME"].lw)
        o.append(f'<rect x="{fw/2:.2f}" y="{fw/2:.2f}" width="{W-fw:.2f}" height="{H-fw:.2f}" '
                 f'fill="none" stroke="#1a1a1a" stroke-width="{fw:.2f}"/>')
        ty = H - tb_h
        o.append(f'<rect x="{fw:.2f}" y="{ty:.2f}" width="{W-2*fw:.2f}" '
                 f'height="{tb_h-fw:.2f}" fill="#f2efe8"/>')
        o.append(f'<line x1="0" y1="{ty:.2f}" x2="{W:.2f}" y2="{ty:.2f}" '
                 f'stroke="#1a1a1a" stroke-width="{fw:.2f}"/>')

        pad = 4 * self.scale
        if lg_h:
            lt = H - tb_h - lg_h
            o.append(f'<line x1="0" y1="{lt:.2f}" x2="{W:.2f}" y2="{lt:.2f}" '
                     f'stroke="#1a1a1a" stroke-width="{fw*0.6:.2f}"/>')
            o.append(f'<text x="{W-pad:.2f}" y="{lt+pad+self.ts:.2f}" '
                     f'font-size="{self.ts:.2f}" text-anchor="{_anchor("right")}" '
                     f'direction="rtl" fill="#1a1a1a" font-weight="700">מקרא</text>')
            for cx_right, my, k in self._legend_layout(fx0, fx1, fy0 + tb_h, lg_h):
                x, y = P((cx_right, my))
                lr = 2.3 * self.scale
                o.append(f'<circle cx="{x-lr:.2f}" cy="{y-self.ts_small*0.35:.2f}" '
                         f'r="{lr:.2f}" fill="#fff" stroke="#1a1a1a" '
                         f'stroke-width="{0.25*self.scale:.2f}"/>')
                o.append(f'<text x="{x-lr:.2f}" y="{y:.2f}" '
                         f'font-size="{self.ts_small:.2f}" text-anchor="middle" '
                         f'fill="#1a1a1a">{k.num}</text>')
                o.append(f'<text x="{x-2*lr-1.5*self.scale:.2f}" y="{y:.2f}" '
                         f'font-size="{self.ts_small:.2f}" text-anchor="{_anchor("right")}" '
                         f'direction="rtl" fill="#1a1a1a">{_esc(k.text)}</text>')

        boxes, labels, caption = self._scalebar(fx0, fy0, tb_h)
        for bx, by, bw, bh, filled in boxes:
            px, py = P((bx, by + bh))
            fill = "#1a1a1a" if filled else "#fbfaf7"
            o.append(f'<rect x="{px:.2f}" y="{py:.2f}" width="{bw:.2f}" '
                     f'height="{bh:.2f}" fill="{fill}" stroke="#1a1a1a" '
                     f'stroke-width="{0.25*self.scale:.2f}"/>')
        for lx, ly, txt in labels:
            px, py = P((lx, ly))
            o.append(f'<text x="{px:.2f}" y="{py:.2f}" font-size="{self.ts_small:.2f}" '
                     f'text-anchor="middle" fill="#1a1a1a">{_esc(txt)}</text>')
        px, py = P(caption[:2])
        o.append(f'<text x="{px:.2f}" y="{py:.2f}" font-size="{self.ts_small:.2f}" '
                 f'text-anchor="{_anchor("left")}" direction="rtl" '
                 f'fill="#1a1a1a">{_esc(caption[2])}</text>')

        y = ty + pad + self.ts * 1.4
        for txt, h, bold in self._titleblock_rows():
            weight = ' font-weight="700"' if bold else ''
            o.append(f'<text x="{W-pad:.2f}" y="{y:.2f}" font-size="{h:.2f}" '
                     f'text-anchor="{_anchor("right")}" direction="rtl" fill="#1a1a1a"'
                     f'{weight}>{_esc(txt)}</text>')
            y += h * 1.9
        o.append("</svg>")

        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(o))
        return path

    def _svg_defs(self):
        s = self.scale
        d = ['<defs>']
        d.append(f'<pattern id="m-concrete" width="{6*s}" height="{6*s}" '
                 f'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 f'<rect width="{6*s}" height="{6*s}" fill="#e6e3dd"/>'
                 f'<line x1="0" y1="0" x2="0" y2="{6*s}" stroke="#a8a49c" '
                 f'stroke-width="{0.35*s}"/>'
                 f'<circle cx="{3*s}" cy="{2*s}" r="{0.7*s}" fill="#b5b0a6"/></pattern>')
        d.append(f'<pattern id="m-precast" width="{6*s}" height="{6*s}" '
                 f'patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">'
                 f'<rect width="{6*s}" height="{6*s}" fill="#dfe5e8"/>'
                 f'<line x1="0" y1="0" x2="0" y2="{6*s}" stroke="#93a1a7" '
                 f'stroke-width="{0.35*s}"/>'
                 f'<circle cx="{3*s}" cy="{2*s}" r="{0.7*s}" fill="#a6b2b8"/></pattern>')
        d.append(f'<pattern id="m-block" width="{20*s}" height="{10*s}" '
                 f'patternUnits="userSpaceOnUse">'
                 f'<rect width="{20*s}" height="{10*s}" fill="#eeebe4" stroke="#b0aba1" '
                 f'stroke-width="{0.3*s}"/></pattern>')
        d.append(f'<pattern id="m-insulation" width="{5*s}" height="{5*s}" '
                 f'patternUnits="userSpaceOnUse">'
                 f'<rect width="{5*s}" height="{5*s}" fill="#dff1f2"/>'
                 f'<path d="M0 0 L{5*s} {5*s} M{5*s} 0 L0 {5*s}" stroke="#4bb3bb" '
                 f'stroke-width="{0.3*s}"/></pattern>')
        d.append(f'<pattern id="m-acoustic" width="{4*s}" height="{4*s}" '
                 f'patternUnits="userSpaceOnUse">'
                 f'<rect width="{4*s}" height="{4*s}" fill="#efe6d8"/>'
                 f'<circle cx="{1*s}" cy="{1*s}" r="{0.5*s}" fill="#c2ac86"/>'
                 f'<circle cx="{3*s}" cy="{3*s}" r="{0.5*s}" fill="#c2ac86"/></pattern>')
        d.append(f'<pattern id="m-screed" width="{4*s}" height="{4*s}" '
                 f'patternUnits="userSpaceOnUse">'
                 f'<rect width="{4*s}" height="{4*s}" fill="#f0eee9"/>'
                 f'<circle cx="{2*s}" cy="{2*s}" r="{0.4*s}" fill="#adaaa2"/></pattern>')
        d.append(f'<pattern id="m-gravel" width="{7*s}" height="{7*s}" '
                 f'patternUnits="userSpaceOnUse">'
                 f'<rect width="{7*s}" height="{7*s}" fill="#eceae4"/>'
                 f'<circle cx="{2*s}" cy="{2*s}" r="{1.1*s}" fill="none" stroke="#9c988e" '
                 f'stroke-width="{0.3*s}"/>'
                 f'<circle cx="{5*s}" cy="{5*s}" r="{1.4*s}" fill="none" stroke="#9c988e" '
                 f'stroke-width="{0.3*s}"/></pattern>')
        d.append(f'<pattern id="m-hatch" width="{5*s}" height="{5*s}" '
                 f'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 f'<rect width="{5*s}" height="{5*s}" fill="#f4f1ea"/>'
                 f'<line x1="0" y1="0" x2="0" y2="{5*s}" stroke="#b9b4a8" '
                 f'stroke-width="{0.3*s}"/></pattern>')
        d.append(f'<pattern id="m-soil" width="{6*s}" height="{6*s}" '
                 f'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
                 f'<rect width="{6*s}" height="{6*s}" fill="#eae2d2"/>'
                 f'<line x1="0" y1="0" x2="{6*s}" y2="0" stroke="#b6a482" '
                 f'stroke-width="{0.3*s}"/></pattern>')
        d.append('</defs>')
        return "".join(d)

    def _svg_dims(self, P):
        out = []
        col = _rgb(LAYERS["DIM"].color)
        lw = self._lw(LAYERS["DIM"].lw)
        tick = 1.6 * self.scale
        for d in self.dims:
            if d.vertical:
                y1, y2 = d.p1[1], d.p2[1]
                x = d.base
                a, b = P((x, y1)), P((x, y2))
                out.append(f'<line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" '
                           f'y2="{b[1]:.2f}" stroke="{col}" stroke-width="{lw:.2f}"/>')
                for p0, py in ((d.p1[0], y1), (d.p2[0], y2)):
                    e1, e2 = P((p0, py)), P((x, py))
                    out.append(f'<line x1="{e1[0]:.2f}" y1="{e1[1]:.2f}" x2="{e2[0]:.2f}" '
                               f'y2="{e2[1]:.2f}" stroke="{col}" stroke-width="{lw*0.7:.2f}"/>')
                    c = P((x, py))
                    out.append(f'<line x1="{c[0]-tick:.2f}" y1="{c[1]+tick:.2f}" '
                               f'x2="{c[0]+tick:.2f}" y2="{c[1]-tick:.2f}" stroke="{col}" '
                               f'stroke-width="{lw:.2f}"/>')
                txt = d.text or f"{abs(y2-y1):.0f}"
                mid = P((x, (y1 + y2) / 2))
                out.append(f'<text x="{mid[0]-1.2*self.scale:.2f}" y="{mid[1]:.2f}" '
                           f'font-size="{self.ts:.2f}" fill="{col}" text-anchor="middle" '
                           f'direction="rtl" transform="rotate(-90 '
                           f'{mid[0]-1.2*self.scale:.2f} {mid[1]:.2f})">{_esc(txt)}</text>')
            else:
                x1, x2 = d.p1[0], d.p2[0]
                y = d.base
                a, b = P((x1, y)), P((x2, y))
                out.append(f'<line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" '
                           f'y2="{b[1]:.2f}" stroke="{col}" stroke-width="{lw:.2f}"/>')
                for px, py in (d.p1, d.p2):
                    e1, e2 = P((px, py)), P((px, y))
                    out.append(f'<line x1="{e1[0]:.2f}" y1="{e1[1]:.2f}" x2="{e2[0]:.2f}" '
                               f'y2="{e2[1]:.2f}" stroke="{col}" stroke-width="{lw*0.7:.2f}"/>')
                    c = P((px, y))
                    out.append(f'<line x1="{c[0]-tick:.2f}" y1="{c[1]+tick:.2f}" '
                               f'x2="{c[0]+tick:.2f}" y2="{c[1]-tick:.2f}" stroke="{col}" '
                               f'stroke-width="{lw:.2f}"/>')
                txt = d.text or f"{abs(x2-x1):.0f}"
                mid = P(((x1 + x2) / 2, y))
                out.append(f'<text x="{mid[0]:.2f}" y="{mid[1]-1.4*self.scale:.2f}" '
                           f'font-size="{self.ts:.2f}" fill="{col}" text-anchor="middle" '
                           f'direction="rtl">{_esc(txt)}</text>')
        return out

    def _svg_leaders(self, P):
        out = []
        col = _rgb(LAYERS["TEXT"].color)
        lw = self._lw(LAYERS["TEXT"].lw)
        for ld in self.leaders:
            elbow = (ld.text_pt[0] + (6 * self.scale if ld.align_right else -6 * self.scale),
                     ld.text_pt[1])
            a, b, c = P(ld.target), P(elbow), P(ld.text_pt)
            out.append(f'<polyline points="{a[0]:.2f},{a[1]:.2f} {b[0]:.2f},{b[1]:.2f} '
                       f'{c[0]:.2f},{c[1]:.2f}" fill="none" stroke="{col}" '
                       f'stroke-width="{lw:.2f}"/>')
            out.append(f'<circle cx="{a[0]:.2f}" cy="{a[1]:.2f}" r="{0.9*self.scale:.2f}" '
                       f'fill="{col}"/>')
            tx = c[0] + (-2 * self.scale if ld.align_right else 2 * self.scale)
            anchor = _anchor("right" if ld.align_right else "left")
            out.append(f'<text x="{tx:.2f}" y="{c[1]-1.2*self.scale:.2f}" '
                       f'font-size="{self.ts:.2f}" fill="{col}" direction="rtl" '
                       f'text-anchor="{anchor}">'
                       f'{_esc(ld.text)}</text>')
        return out

    def _svg_keys(self, P):
        out = []
        col = _rgb(LAYERS["TEXT"].color)
        lw = self._lw(LAYERS["TEXT"].lw)
        r = self.bubble_r
        for k in self.keys:
            a = P(_toward(k.at, k.target, r))
            b = P(k.target)
            c = P(k.at)
            out.append(f'<line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" '
                       f'y2="{b[1]:.2f}" stroke="{col}" stroke-width="{lw:.2f}"/>')
            out.append(f'<circle cx="{b[0]:.2f}" cy="{b[1]:.2f}" '
                       f'r="{1.0*self.scale:.2f}" fill="{col}"/>')
            out.append(f'<circle cx="{c[0]:.2f}" cy="{c[1]:.2f}" r="{r:.2f}" '
                       f'fill="#fbfaf7" stroke="{col}" stroke-width="{lw*1.4:.2f}"/>')
            out.append(f'<text x="{c[0]:.2f}" y="{c[1]+self.ts*0.35:.2f}" '
                       f'font-size="{self.ts:.2f}" text-anchor="middle" '
                       f'fill="{col}">{k.num}</text>')
        return out

    def _svg_levels(self, P):
        out = []
        col = _rgb(LAYERS["SYMB"].color)
        lw = self._lw(LAYERS["SYMB"].lw)
        for lv in self.levels:
            s = 2.2 * self.scale
            d = 1 if lv.to_right else -1
            p = P(lv.pt)
            lv_anchor = _anchor("left" if lv.to_right else "right")
            out.append(f'<polyline points="{p[0]-s:.2f},{p[1]-s:.2f} {p[0]:.2f},{p[1]:.2f} '
                       f'{p[0]+s:.2f},{p[1]-s:.2f}" fill="none" stroke="{col}" '
                       f'stroke-width="{lw:.2f}"/>')
            out.append(f'<line x1="{p[0]-s:.2f}" y1="{p[1]-s:.2f}" '
                       f'x2="{p[0]+s*6*d:.2f}" y2="{p[1]-s:.2f}" stroke="{col}" '
                       f'stroke-width="{lw:.2f}"/>')
            out.append(f'<text x="{p[0]+s*6.5*d:.2f}" y="{p[1]-s*1.6:.2f}" '
                       f'font-size="{self.ts:.2f}" fill="{col}" direction="rtl" '
                       f'text-anchor="{lv_anchor}">'
                       f'{_esc(lv.text)}</text>')
        return out

    # ---------------------------------------------------------- שמירה

    def check_layout(self):
        """‏מחזיר אזהרות על בועות שנדחסות זו לזו בקנה המידה הנוכחי.

        ‏מיקומי הבועות נכתבים ביחידות מודל, ואילו קוטרן קבוע במ״מ נייר.
        ‏לכן פריסה שנראית טוב ב-1:5 נעשית צפופה ב-1:20, וצריך לכוונן מחדש.
        """
        warn = []
        gap = 2 * self.bubble_r + 1.5 * self.scale     # ‏1.5 מ״מ נייר בין השוליים
        for i, a in enumerate(self.keys):
            for b in self.keys[i + 1:]:
                dist = math.hypot(a.at[0] - b.at[0], a.at[1] - b.at[1])
                if dist < gap:
                    warn.append(f"‏בועות {a.num} ו-{b.num} במרחק "
                                f"{dist / self.scale:.1f} מ״מ נייר "
                                f"(‏מומלץ לפחות {gap / self.scale:.1f})")

        # ‏טקסט מפלס שנופל על גאומטריה — הקופסה קבועה במ״מ נייר ולכן
        # ‏מתפשטת על פני יותר יחידות מודל ככל שקנה המידה גס יותר
        polys = [sh.pts for sh in self.shapes]
        for lv in self.levels:
            sym = 2.2 * self.scale
            w = len(lv.text) * 0.50 * self.ts
            if lv.to_right:
                tx0, tx1 = lv.pt[0] + sym * 6, lv.pt[0] + sym * 6.5 + w
            else:
                tx0, tx1 = lv.pt[0] - sym * 6.5 - w, lv.pt[0] - sym * 6
            ty0 = lv.pt[1] + sym * 1.4
            ty1 = ty0 + self.ts
            if any(rect_hits_poly((tx0, ty0, tx1, ty1), poly) for poly in polys):
                warn.append(f"‏טקסט המפלס «{lv.text}» חופף גאומטריה — "
                            f"‏יש להזיז אותו או לקצר")
        return warn

    def save(self, stem):
        os.makedirs(os.path.dirname(stem) or ".", exist_ok=True)
        for w in self.check_layout():
            print(f"  ‏אזהרה 1:{self.scale} — {w}")
        dxf = self._to_dxf(stem + ".dxf")
        svg = self._to_svg(stem + ".svg")
        return dxf, svg


def _point_in_poly(pt, poly):
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xin = x0 + (y - y0) * (x1 - x0) / ((y1 - y0) or 1e-12)
            if x < xin:
                inside = not inside
    return inside


def _segments_cross(a, b, c, d):
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    d1, d2 = side(c, d, a), side(c, d, b)
    d3, d4 = side(a, b, c), side(a, b, d)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


def rect_hits_poly(rect, poly):
    """‏האם מלבן (x0, y0, x1, y1) ‏חופף מצולע. מדויק, לא לפי תיבה חוסמת."""
    x0, y0, x1, y1 = rect
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    if any(_point_in_poly(c, poly) for c in corners):
        return True
    if any(x0 <= px <= x1 and y0 <= py <= y1 for px, py in poly):
        return True
    for i in range(4):
        ra, rb = corners[i], corners[(i + 1) % 4]
        for j in range(len(poly)):
            if _segments_cross(ra, rb, poly[j], poly[(j + 1) % len(poly)]):
                return True
    return False


def _toward(frm, to, dist):
    """‏נקודה על מעגל ברדיוס ``dist`` סביב ``frm``, בכיוון ``to``."""
    dx, dy = to[0] - frm[0], to[1] - frm[1]
    n = math.hypot(dx, dy) or 1.0
    return frm[0] + dx / n * dist, frm[1] + dy / n * dist


def _anchor(side: str) -> str:
    """‏יישור לוגי -> ‏text-anchor ‏עבור טקסט RTL.

    ‏ב-SVG ‏עם ``direction="rtl"`` ‏העיגון נמדד בכיוון הזרימה, ולכן ``start``
    ‏מעגן את הקצה הימני ו-``end`` את השמאלי — הפוך מטקסט לטיני.
    """
    return {"right": "start", "left": "end", "center": "middle"}[side]


def _esc(t: str) -> str:
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))
