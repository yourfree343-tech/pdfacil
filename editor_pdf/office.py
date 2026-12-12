"""Convertir un PDF a Word (.docx) y sus tablas a Excel (.xlsx).

Word: cada bloque de texto del PDF pasa a un párrafo con su letra, tamaño, negrita, cursiva y color; los títulos
(letra bastante más grande que la del texto) van con los estilos «Título 1» y «Título 2» de Word; las tablas que
detecta PyMuPDF pasan a tablas de Word y las imágenes se colocan en su sitio. Cada página empieza en una página nueva.
Excel: cada tabla del PDF va a una hoja; si una página no tiene tablas, sus líneas se reparten en columnas por los
huecos entre palabras. Los números con formato español («1.234,56», «21 %», «12,50 €») se guardan como números.
Un PDF escaneado no tiene texto: hay que pasar antes el OCR.
"""
import io
import re
from collections import Counter

import pymupdf as fitz

PT_PER_MM = 72 / 25.4


class NoTextError(Exception):
    pass


# ================================================================ utilidades
_FIX = str.maketrans({"\u00a0": " ", "\u00ad": "-"})


def _t(s):
    """MuPDF lee a veces el espacio como U+00A0 y el guion como U+00AD (Arial incrustada): se corrigen."""
    return (s or "").translate(_FIX)


def _has_text(doc):
    return any(page.get_text("text").strip() for page in doc)


def _tables(page):
    try:
        return list(page.find_tables().tables)
    except Exception:
        return []


def _table_rows(page, t):
    """Texto de cada celda de una tabla, leído por su recuadro (extract() desordena las letras en PDF de Word)."""
    rows = []
    for row in t.rows:
        cells = []
        for cell in row.cells:
            if cell is None:
                cells.append("")
                continue
            txt = _t(page.get_text("text", clip=fitz.Rect(cell), sort=True))
            cells.append(re.sub(r"[ \t]*\n[ \t]*", "\n", txt).strip())
        rows.append(cells)
    return [r for r in rows if any(c for c in r)]


def _inside(b, r, tol=2):
    return b[0] >= r[0] - tol and b[1] >= r[1] - tol and b[2] <= r[2] + tol and b[3] <= r[3] + tol


def _color(c):
    return ((c >> 16) & 255, (c >> 8) & 255, c & 255)


def _font_name(font):
    """«ABCDEF+Calibri-Bold» → «Calibri»."""
    name = font.split("+", 1)[-1]
    name = re.sub(r"[-,](Bold|Italic|Oblique|BoldItalic|BoldOblique|Regular|Roman|Light|Medium|Semibold|"
                  r"SemiBold|Black|MT|PS|PSMT)+$", "", name, flags=re.I)
    name = re.sub(r"(MT|PS|PSMT)$", "", name)
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name) if " " not in name and len(name) > 12 else name
    return {"Arial": "Arial", "Helvetica": "Arial", "Times": "Times New Roman", "TimesNewRoman": "Times New Roman",
            "Times New Roman": "Times New Roman", "Courier": "Courier New"}.get(name, name) or "Calibri"


def _body_size(doc):
    sizes = Counter()
    for page in doc:
        for b in page.get_text("dict")["blocks"]:
            for line in b.get("lines", []):
                for sp in line["spans"]:
                    if sp["text"].strip():
                        sizes[round(sp["size"])] += len(sp["text"])
    return sizes.most_common(1)[0][0] if sizes else 11


def parse_number(text):
    """«1.234,56» → 1234.56, «21 %» → (0.21, «0%»), «12,50 €» → (12.5, moneda). Devuelve (valor, formato) o None."""
    t = text.strip().replace(" ", " ")
    if not t or len(t) > 30:
        return None
    fmt = None
    pct = t.endswith("%")
    eur = t.endswith("€") or t.startswith("€")
    t = t.strip("%€ ").strip()
    neg = t.startswith("-") or (t.startswith("(") and t.endswith(")"))
    t = t.strip("-()").strip()
    if not re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?|\d+(,\d+)?|\d{1,3}(,\d{3})+(\.\d+)?|\d+\.\d+", t):
        return None
    # coma de miles al estilo inglés solo si no hay duda (1,234.56 o 1,234,567); «12,500» es 12,5 en español
    english = bool(re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+|\d{1,3}(,\d{3}){2,}", t))
    if english:
        v = float(t.replace(",", ""))
    elif re.fullmatch(r"\d+\.\d+", t) and not re.fullmatch(r"\d{1,3}\.\d{3}", t):
        v = float(t)                                               # 3.5 (punto decimal)
    else:
        v = float(t.replace(".", "").replace(",", "."))
    if english:
        dec = len(t.split(".")[1]) if "." in t else 0
    else:
        dec = len(t.split(",")[1]) if "," in t else 0
    if neg:
        v = -v
    if pct:
        v /= 100
        fmt = "0" + ("." + "0" * dec if dec else "") + "%"
    elif eur:
        fmt = '#,##0.00 "€"'
    elif ("." in t and "," in t) or english or re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        fmt = "#,##0" + ("." + "0" * dec if dec else "")
    elif dec:
        fmt = "0." + "0" * dec
    return v, fmt


# ================================================================ Word
def to_docx(pdf_bytes, progress=None):
    """bytes del PDF → bytes del .docx."""
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from docx.shared import Pt, RGBColor

    src = fitz.open("pdf", pdf_bytes)
    if not _has_text(src):
        raise NoTextError("Este PDF no tiene texto (parece escaneado). Pasa antes el OCR: Convertir › Reconocer "
                          "texto (OCR) en todo el documento.")
    body = _body_size(src)
    d = Document()
    st = d.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(body)
    st.paragraph_format.space_after = Pt(4)
    for p in list(d.paragraphs):
        p._p.getparent().remove(p._p)
    first_page = src[0]
    sec = d.sections[0]
    w, h = first_page.rect.width, first_page.rect.height
    sec.page_width, sec.page_height = Pt(w), Pt(h)
    if w > h:
        sec.orientation = WD_ORIENT.LANDSCAPE
    # márgenes: los del contenido de la primera página (entre 10 y 30 mm)
    boxes = [b["bbox"] for b in first_page.get_text("dict")["blocks"]]
    left = min((b[0] for b in boxes), default=72)
    right = w - max((b[2] for b in boxes), default=w - 72)
    clamp = lambda v: Pt(max(10 * PT_PER_MM, min(30 * PT_PER_MM, v)))  # noqa: E731
    sec.left_margin, sec.right_margin = clamp(left), clamp(right)
    sec.top_margin, sec.bottom_margin = clamp(56), clamp(56)
    usable = w - max(10 * PT_PER_MM, min(30 * PT_PER_MM, left)) - max(10 * PT_PER_MM, min(30 * PT_PER_MM, right))

    for pno, page in enumerate(src):
        if progress and progress(pno, src.page_count) is False:
            break
        if pno:
            d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        tables = _tables(page)
        items = []
        for t in tables:
            items.append((t.bbox[1], t.bbox[0], "table", t))
        info = page.get_text("dict", sort=True)
        for b in info["blocks"]:
            if any(_inside(b["bbox"], t.bbox) for t in tables):
                continue
            items.append((b["bbox"][1], b["bbox"][0], "image" if b["type"] == 1 else "text", b))
        items.sort(key=lambda x: (round(x[0] / 3), x[1]))
        pw = page.rect.width
        for _y, _x, kind, obj in items:
            if kind == "table":
                _docx_table(d, page, obj, usable)
            elif kind == "image":
                _docx_image(d, obj, usable, pw)
            else:
                _docx_block(d, obj, body, pw, Pt, RGBColor, WD_ALIGN_PARAGRAPH)
    out = io.BytesIO()
    d.core_properties.author = ""
    d.core_properties.comments = ""
    d.core_properties.last_modified_by = ""
    meta = src.metadata or {}
    if meta.get("title"):
        d.core_properties.title = meta["title"]
    d.save(out)
    return out.getvalue()


def _docx_block(d, b, body, pw, Pt, RGBColor, ALIGN):
    lines = [ln for ln in b.get("lines", []) if any(sp["text"].strip() for sp in ln["spans"])]
    if not lines:
        return
    spans = [sp for ln in lines for sp in ln["spans"] if sp["text"].strip()]
    size = max(sp["size"] for sp in spans)
    bold = all(sp["flags"] & 16 or "bold" in sp["font"].lower() for sp in spans)
    style = None
    text_len = sum(len(sp["text"]) for sp in spans)
    if text_len < 150:
        if size >= body * 1.6:
            style = "Heading 1"
        elif size >= body * 1.25 or (bold and size >= body * 1.15):
            style = "Heading 2"
    p = d.add_paragraph()
    if style:
        try:
            p.style = d.styles[style]
        except KeyError:
            pass
    x0, _y0, x1, _y1 = b["bbox"]
    mid = (x0 + x1) / 2
    if abs(mid - pw / 2) < pw * 0.04 and (x1 - x0) < pw * 0.7:
        p.alignment = ALIGN.CENTER
    elif x0 > pw * 0.55:
        p.alignment = ALIGN.RIGHT
    prev_end = None
    for li, ln in enumerate(lines):
        # cada línea del PDF sigue en el mismo párrafo; un guion al final une la palabra partida
        if li:
            if prev_end is not None and prev_end.endswith("-") and len(prev_end) > 1 and prev_end[-2].isalpha():
                last = p.runs[-1]
                last.text = last.text[:-1]
            else:
                gap = ln["bbox"][1] - lines[li - 1]["bbox"][3]
                if gap > size * 0.9:
                    p.add_run().add_break()
                else:
                    p.add_run(" ")
        for sp in ln["spans"]:
            t = _t(sp["text"])
            if not t:
                continue
            r = p.add_run(t)
            f = r.font
            if not style:
                f.name = _font_name(sp["font"])
            f.size = Pt(round(sp["size"] * 2) / 2)       # los títulos conservan su tamaño y su color
            if sp["flags"] & 16 or re.search(r"bold|black|heavy", sp["font"], re.I):
                f.bold = True
            if sp["flags"] & 2 or re.search(r"italic|oblique", sp["font"], re.I):
                f.italic = True
            if sp["flags"] & 1:
                f.superscript = True
            col = _color(sp["color"])
            if col != (0, 0, 0) or style:
                f.color.rgb = RGBColor(*col)
        prev_end = _t("".join(sp["text"] for sp in ln["spans"])).rstrip()


def _docx_image(d, b, usable, pw):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    data = b.get("image")
    if not data:
        return
    x0, y0, x1, y1 = b["bbox"]
    w = min(x1 - x0, usable)
    if w < 4 or (y1 - y0) < 4:
        return
    try:
        p = d.add_paragraph()
        if abs((x0 + x1) / 2 - pw / 2) < pw * 0.05:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(io.BytesIO(data), width=Pt(w))
    except Exception:
        # formatos que Word no admite (JPX, máscaras…): se pasa a PNG
        try:
            pix = fitz.Pixmap(data)
            if pix.alpha or pix.n > 3:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            p.add_run().add_picture(io.BytesIO(pix.tobytes("png")), width=Pt(w))
        except Exception:
            pass


def _docx_table(d, page, t, usable):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt
    try:
        rows = _table_rows(page, t)
    except Exception:
        return
    if not rows:
        return
    ncols = max(len(r) for r in rows)
    tbl = d.add_table(rows=len(rows), cols=ncols)
    try:
        tbl.style = d.styles["Table Grid"]
    except KeyError:
        pass
    # anchos de columna proporcionales a los del PDF
    try:
        xs = [c for c in t.header.cells] if t.header and t.header.cells else None
        cols = [(c[2] - c[0]) for c in xs if c] if xs else None
        if cols and len(cols) == ncols:
            tot = sum(cols) or 1
            for i, cw in enumerate(cols):
                for cell in tbl.columns[i].cells:
                    cell.width = Pt(usable * cw / tot)
    except Exception:
        pass
    for ri, r in enumerate(rows):
        for ci in range(ncols):
            txt = (r[ci] if ci < len(r) else "") or ""
            cell = tbl.cell(ri, ci)
            cell.text = txt.strip()
            if ri == 0 and getattr(t.header, "external", False) is False:
                for run in cell.paragraphs[0].runs:
                    run.font.bold = True
    # la primera fila se repite arriba si la tabla pasa de página
    tr = tbl.rows[0]._tr
    trpr = tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trpr.append(el)
    d.add_paragraph()


# ================================================================ Excel
def to_xlsx(pdf_bytes, progress=None):
    """bytes del PDF → (bytes del .xlsx, nº de tablas encontradas)."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    src = fitz.open("pdf", pdf_bytes)
    if not _has_text(src):
        raise NoTextError("Este PDF no tiene texto (parece escaneado). Pasa antes el OCR: Convertir › Reconocer "
                          "texto (OCR) en todo el documento.")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    n_tables = 0
    thin = Side(style="thin", color="FF9AA0A6")
    border = Border(top=thin, bottom=thin, left=thin, right=thin)
    head_fill = PatternFill("solid", fgColor="FFDDEBF7")
    loose = []                     # (página, filas) de las páginas sin tablas
    for pno, page in enumerate(src):
        if progress and progress(pno, src.page_count) is False:
            break
        tables = _tables(page)
        if not tables:
            rows = _text_rows(page)
            if rows:
                loose.append((pno, rows))
            continue
        for k, t in enumerate(tables):
            try:
                rows = _table_rows(page, t)
            except Exception:
                continue
            if not rows:
                continue
            n_tables += 1
            name = f"Pág {pno + 1}" + (f" ({k + 1})" if len(tables) > 1 else "")
            ws = wb.create_sheet(name[:31])
            _fill(ws, rows, border, head_fill, Font, Alignment, get_column_letter, header=True)
    if loose:
        ws = wb.create_sheet("Texto" if n_tables else "Hoja1")
        r0 = 1
        for pno, rows in loose:
            if len(loose) > 1 or n_tables:
                ws.cell(row=r0, column=1, value=f"Página {pno + 1}").font = Font(bold=True, color="FF5A6270")
                r0 += 1
            _fill(ws, rows, None, None, Font, Alignment, get_column_letter, header=False, start=r0)
            r0 += len(rows) + 1
    if not wb.worksheets:
        wb.create_sheet("Hoja1")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), n_tables


def _fill(ws, rows, border, head_fill, Font, Alignment, get_column_letter, header, start=1):
    widths = {}
    for ri, r in enumerate(rows):
        for ci, txt in enumerate(r):
            txt = (txt or "").replace("\n", " ").strip()
            cell = ws.cell(row=start + ri, column=ci + 1)
            num = None if (header and ri == 0) else parse_number(txt)
            if num is not None:
                cell.value = num[0]
                if num[1]:
                    cell.number_format = num[1]
            elif txt:
                cell.value = txt
            if border is not None:
                cell.border = border
            if header and ri == 0:
                cell.font = Font(bold=True)
                if head_fill is not None:
                    cell.fill = head_fill
                cell.alignment = Alignment(vertical="center", wrap_text=True)
            widths[ci] = max(widths.get(ci, 0), min(60, len(txt)))
    for ci, wdt in widths.items():
        col = ws.column_dimensions[get_column_letter(ci + 1)]
        col.width = max(col.width or 0, max(8, wdt + 2))
    if header and len(rows) > 1:
        ws.freeze_panes = ws.cell(row=start + 1, column=1)


def _text_rows(page):
    """Líneas de una página sin tablas, partidas en columnas por los huecos grandes entre palabras."""
    words = page.get_text("words", sort=True)      # x0, y0, x1, y1, texto, bloque, línea, nº
    if not words:
        return []
    lines = []
    for w in words:
        yc = (w[1] + w[3]) / 2
        h = w[3] - w[1]
        if lines and abs(lines[-1]["y"] - yc) < h * 0.5:
            lines[-1]["w"].append(w)
        else:
            lines.append({"y": yc, "w": [w]})
    rows = []
    for ln in lines:
        ws = sorted(ln["w"], key=lambda w: w[0])
        cells, cur = [], [ws[0]]
        for prev, w in zip(ws, ws[1:]):
            gap = w[0] - prev[2]
            h = prev[3] - prev[1]
            if gap > h * 1.2:
                cells.append(cur)
                cur = [w]
            else:
                cur.append(w)
        cells.append(cur)
        rows.append([_t(" ".join(x[4] for x in c)) for c in cells])
    return rows
