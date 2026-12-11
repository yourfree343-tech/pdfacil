"""Operaciones de documento sin interfaz: marca de agua, encabezado y pie, Bates, ocultar datos,
recortar, fondo, sellos, comparar y limpieza. Todas trabajan sobre un fitz.Document."""
import datetime
import math
import difflib
import os
import re

import pymupdf as fitz

from .document import free_fontname, insert_text, pick_font

MM = 72 / 25.4


# ---------------------------------------------------------------- texto en coordenadas de pantalla
def _font(bold=False):
    name, path = pick_font("sans", bold, False)
    return name, path


def text_width(text, size, bold=False):
    _, path = _font(bold)
    if path:
        return fitz.Font(fontfile=path).text_length(text, fontsize=size)
    return fitz.get_text_length(text, "hebo" if bold else "helv", size)


def put_text(page, vis_point, text, size, color, angle=0.0, opacity=1.0, bold=False, overlay=True):
    """Escribe text con la línea base en vis_point (coordenadas tal como se ve la página, girada o no)
    y con un ángulo visible en grados (antihorario)."""
    name, path = _font(bold)
    p = fitz.Point(vis_point) * page.derotation_matrix
    kw = dict(fontsize=size, color=color, fill_opacity=opacity, overlay=overlay)
    if path:
        kw.update(fontname=free_fontname(page, name), fontfile=path)
    else:
        kw["fontname"] = name
    ang = (page.rotation + angle) % 360
    if ang:
        kw["morph"] = (p, fitz.Matrix(ang))
    insert_text(page, p, text, **kw)


# ---------------------------------------------------------------- marca de agua
def watermark(doc, pages, text=None, image=None, size=60, color=(0.8, 0.1, 0.1), opacity=0.25, angle=45,
              behind=False, scale=0.5):
    """Marca de agua de texto (centrada y girada) o de imagen (ruta, centrada, a escala del ancho)."""
    img_bytes = None
    if image:
        img_bytes = _image_with_opacity(image, opacity)
    for i in pages:
        page = doc[i]
        vr = page.rect  # tal como se ve
        c = fitz.Point(vr.width / 2, vr.height / 2)
        if text:
            lines = text.split("\n")
            lh = size * 1.2
            total = lh * len(lines)
            a = math.radians(angle)
            # desplazamiento de cada línea perpendicular a la dirección del texto
            for k, line in enumerate(lines):
                w = text_width(line, size, True)
                off = -total / 2 + lh * k + size * 0.8
                # vector a lo largo del texto (pantalla, y hacia abajo) y perpendicular
                ux, uy = math.cos(a), -math.sin(a)
                vx, vy = math.sin(a), math.cos(a)
                x = c.x - ux * w / 2 + vx * off
                y = c.y - uy * w / 2 + vy * off
                put_text(page, (x, y), line, size, color, angle, opacity, True, overlay=not behind)
        elif img_bytes:
            iw = vr.width * scale
            pix = fitz.Pixmap(img_bytes)
            ih = iw * pix.height / max(pix.width, 1)
            box = fitz.Rect(c.x - iw / 2, c.y - ih / 2, c.x + iw / 2, c.y + ih / 2) * page.derotation_matrix
            box.normalize()
            page.insert_image(box, stream=img_bytes, keep_proportion=True, overlay=not behind,
                              rotate=(-page.rotation) % 360)


def _image_with_opacity(path, opacity):
    """PNG con la transparencia aplicada (insert_image no tiene opacidad propia)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage, QPainter
    src = QImage(path)
    if src.isNull():
        raise ValueError("No se pudo leer la imagen.")
    img = QImage(src.size(), QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    p.setOpacity(max(0.02, min(1.0, opacity)))
    p.drawImage(0, 0, src)
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


# ---------------------------------------------------------------- encabezado, pie y Bates
def expand_tokens(text, page_no, total, bates=None, file_name=""):
    today = datetime.date.today().strftime("%d/%m/%Y")
    return (text.replace("{p}", str(page_no)).replace("{n}", str(total)).replace("{fecha}", today)
            .replace("{bates}", bates or "").replace("{archivo}", file_name))


def header_footer(doc, pages, boxes, size=10, color=(0, 0, 0), margin_mm=12, first_number=1, bates_prefix="",
                  bates_start=1, bates_digits=6, bates_suffix="", file_name=""):
    """boxes: {"hl","hc","hr","fl","fc","fr"} -> texto con {p} {n} {fecha} {bates} {archivo}.

    {p} empieza en first_number en la primera página elegida; {n} es el total de páginas elegidas
    (más first_number - 1)."""
    m = margin_mm * MM
    total = len(pages) + first_number - 1
    for k, i in enumerate(pages):
        page = doc[i]
        vr = page.rect
        bates = f"{bates_prefix}{bates_start + k:0{bates_digits}d}{bates_suffix}"
        for key, raw in boxes.items():
            if not raw or not raw.strip():
                continue
            t = expand_tokens(raw, first_number + k, total, bates, file_name)
            w = text_width(t, size)
            y = m + size * 0.8 if key[0] == "h" else vr.height - m
            if key[1] == "l":
                x = m
            elif key[1] == "c":
                x = (vr.width - w) / 2
            else:
                x = vr.width - m - w
            put_text(page, (x, y), t, size, color)


# ---------------------------------------------------------------- ocultar datos (redactar)
PATTERNS = {
    "dni": ("DNI / NIE", r"\b[XYZxyz]?\d{7,8}[-\s]?[A-Za-z]\b"),
    "email": ("Correos electrónicos", r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),
    "tel": ("Teléfonos", r"(?<![\d.,])(?:\+34[\s.-]?)?[6789]\d{2}[\s.-]?\d{2,3}[\s.-]?\d{2,3}[\s.-]?\d{0,2}(?![\d.,])"),
    "iban": ("Cuentas bancarias (IBAN)", r"\b[A-Z]{2}\d{2}(?:[\s-]?[A-Z0-9]{4}){4,7}(?:[\s-]?[A-Z0-9]{1,4})?\b"),
    "tarjeta": ("Tarjetas bancarias", r"\b(?:\d{4}[\s-]?){3}\d{4}\b"),
}


def find_sensitive(doc, words=(), patterns=(), case=False):
    """Devuelve [(página, [rects], texto)] con lo que hay que ocultar.

    words: textos literales. patterns: claves de PATTERNS (se buscan en el texto de cada línea y se
    localizan con search_for)."""
    found = []
    for page in doc:
        hits = {}
        for w in words:
            w = w.strip()
            if not w:
                continue
            for r in page.search_for(w):
                if case:
                    got = page.get_textbox(r + (-1, -1, 1, 1)).strip()
                    if w not in got:
                        continue
                hits.setdefault(w, []).append(r)
        if patterns:
            text = page.get_text().replace("\xa0", " ").replace("\xad", "-")
            for key in patterns:
                rx = re.compile(PATTERNS[key][1])
                for m in rx.finditer(text):
                    s = m.group(0).strip()
                    if len(s) < 5:
                        continue
                    rects = page.search_for(s)
                    if rects:
                        hits.setdefault(s, []).extend(rects)
        for s, rects in hits.items():
            uniq = []
            for r in rects:
                if not any(abs(r.x0 - u.x0) < 0.5 and abs(r.y0 - u.y0) < 0.5 for u in uniq):
                    uniq.append(r)
            found.append((page.number, uniq, s))
    return found


def redact(doc, items, fill=(0, 0, 0), label=""):
    """items: [(página, [rects])]. Borra para siempre lo que hay debajo (texto, imágenes y dibujos)."""
    by_page = {}
    for i, rects in items:
        by_page.setdefault(i, []).extend(rects)
    for i, rects in by_page.items():
        page = doc[i]
        for r in rects:
            r = fitz.Rect(r)
            page.add_redact_annot(r, text=label or None, fill=fill, text_color=(1, 1, 1), fontsize=7)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
    return sorted(by_page)


def sanitize(doc, metadata=True, javascript=True, attachments=True, hidden_text=True, links=False,
             comments=False):
    """Quita información oculta. Devuelve la lista de cosas que se han limpiado."""
    done = []
    if comments:
        n = 0
        for page in doc:
            for a in list(page.annots()):
                if a.type[0] not in (fitz.PDF_ANNOT_WIDGET, fitz.PDF_ANNOT_LINK):
                    page.delete_annot(a)
                    n += 1
        if n:
            done.append(f"{n} comentarios y anotaciones")
    n_files = doc.embfile_count() if attachments else 0
    doc.scrub(attached_files=attachments, embedded_files=attachments, hidden_text=hidden_text,
              javascript=javascript, metadata=metadata, xml_metadata=metadata, remove_links=links,
              redactions=False, reset_fields=False, reset_responses=False, thumbnails=True, clean_pages=True)
    if metadata:
        done.append("metadatos (autor, programa, fechas…)")
    if javascript:
        done.append("código JavaScript")
    if n_files:
        done.append(f"{n_files} archivos adjuntos")
    if hidden_text:
        done.append("texto oculto")
    if links:
        done.append("vínculos")
    return done


# ---------------------------------------------------------------- recortar y fondo
def content_box(page, pad=6):
    """Rectángulo (sin girar) con todo lo que se ve en la página, más un margen."""
    pix = page.get_pixmap(dpi=50, alpha=False, colorspace=fitz.csGRAY)
    w, h = pix.width, pix.height
    data = pix.samples
    rows = [y for y in range(h) if min(data[y * pix.stride:y * pix.stride + w]) < 245]
    if not rows:
        return None
    cols = [x for x in range(w) if any(data[y * pix.stride + x] < 245 for y in range(rows[0], rows[-1] + 1))]
    sx, sy = page.rect.width / w, page.rect.height / h
    vis = fitz.Rect(cols[0] * sx - pad, rows[0] * sy - pad, (cols[-1] + 1) * sx + pad, (rows[-1] + 1) * sy + pad)
    vis &= page.rect
    r = vis * page.derotation_matrix
    r.normalize()
    return r


def crop(doc, pages, margins_mm=None, auto=False):
    """Recorta las páginas: margins_mm = (arriba, abajo, izquierda, derecha) tal como se ven."""
    changed = []
    for i in pages:
        page = doc[i]
        if auto:
            r = content_box(page)
            if r is None:
                continue
        else:
            t, b, left, right = (v * MM for v in margins_mm)
            vr = page.rect
            vis = fitz.Rect(left, t, vr.width - right, vr.height - b)
            if vis.width < 36 or vis.height < 36:
                raise ValueError("Los márgenes son demasiado grandes para el tamaño de la página.")
            r = vis * page.derotation_matrix
            r.normalize()
        # el recorte se expresa respecto a la caja actual (cropbox) sin girar
        cb = page.cropbox
        new = fitz.Rect(cb.x0 + r.x0, cb.y0 + r.y0, cb.x0 + r.x1, cb.y0 + r.y1) & page.mediabox
        page.set_cropbox(new)
        changed.append(i)
    return changed


def uncrop(doc, pages):
    for i in pages:
        page = doc[i]
        page.set_cropbox(page.mediabox)


def background(doc, pages, color):
    for i in pages:
        page = doc[i]
        r = page.rect * page.derotation_matrix
        r.normalize()
        page.draw_rect(r, color=None, fill=color, overlay=False)


# ---------------------------------------------------------------- sellos
STAMPS = [
    ("APROBADO", (0.10, 0.50, 0.22)),
    ("RECIBIDO", (0.13, 0.35, 0.75)),
    ("PAGADO", (0.10, 0.50, 0.22)),
    ("REVISADO", (0.13, 0.35, 0.75)),
    ("RECHAZADO", (0.78, 0.12, 0.12)),
    ("CONFIDENCIAL", (0.78, 0.12, 0.12)),
    ("URGENTE", (0.78, 0.12, 0.12)),
    ("BORRADOR", (0.45, 0.45, 0.50)),
    ("COPIA", (0.45, 0.45, 0.50)),
    ("ANULADO", (0.78, 0.12, 0.12)),
]


def stamp_png(text, color, subtitle="", rotate=0):
    """Sello con borde redondeado y texto, en PNG con fondo transparente: (bytes, ancho, alto).

    rotate: giro de la página, para que el sello se vea derecho en pantalla."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen, QTransform
    f1 = QFont("Arial", 64)
    f1.setBold(True)
    f2 = QFont("Arial", 26)
    f2.setBold(True)
    m1, m2 = QFontMetricsF(f1), QFontMetricsF(f2)
    w = max(m1.horizontalAdvance(text), m2.horizontalAdvance(subtitle) if subtitle else 0) + 90
    h = m1.height() + (m2.height() + 4 if subtitle else 0) + 50
    img = QImage(int(w), int(h), QImage.Format_ARGB32)
    img.fill(0)
    q = QColor.fromRgbF(*color)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setPen(QPen(q, 9))
    p.drawRoundedRect(QRectF(6, 6, w - 12, h - 12), 22, 22)
    p.setPen(QPen(q, 3))
    p.drawRoundedRect(QRectF(17, 17, w - 34, h - 34), 14, 14)
    p.setFont(f1)
    p.setPen(q)
    top = 25
    p.drawText(QRectF(0, top, w, m1.height()), Qt.AlignCenter, text)
    if subtitle:
        p.setFont(f2)
        p.drawText(QRectF(0, top + m1.height(), w, m2.height()), Qt.AlignCenter, subtitle)
    p.end()
    if rotate % 360:
        img = img.transformed(QTransform().rotate(-(rotate % 360)))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba), img.width(), img.height()


def add_stamp(page, rect, png):
    a = page.add_stamp_annot(rect, stamp=png)
    a.update()
    return a


# ---------------------------------------------------------------- comparar
def _page_words(page):
    return [(w[4], fitz.Rect(w[:4])) for w in page.get_text("words", sort=True)]


def compare(doc_a, doc_b, name_a="Anterior", name_b="Nuevo"):
    """Crea un PDF con las páginas de los dos documentos lado a lado y las diferencias de texto
    marcadas (rojo: quitado del primero; verde: añadido en el segundo). Devuelve (doc, resumen)."""
    out = fitz.open()
    n = max(doc_a.page_count, doc_b.page_count)
    stats = {"removed": 0, "added": 0, "pages": []}
    gap = 24
    for i in range(n):
        pa = doc_a[i] if i < doc_a.page_count else None
        pb = doc_b[i] if i < doc_b.page_count else None
        wa = _page_words(pa) if pa else []
        wb = _page_words(pb) if pb else []
        sm = difflib.SequenceMatcher(None, [w[0] for w in wa], [w[0] for w in wb], autojunk=False)
        rem, add = [], []
        for op, a0, a1, b0, b1 in sm.get_opcodes():
            if op in ("replace", "delete"):
                rem.extend(r for _, r in wa[a0:a1])
            if op in ("replace", "insert"):
                add.extend(r for _, r in wb[b0:b1])
        ra = pa.rect if pa else (pb.rect if pb else fitz.Rect(0, 0, 595, 842))
        rb = pb.rect if pb else ra
        head = 34
        W = ra.width + rb.width + gap * 3
        H = max(ra.height, rb.height) + head + gap
        np_ = out.new_page(width=W, height=H)
        np_.draw_rect(np_.rect, color=None, fill=(0.93, 0.94, 0.95))
        boxes = (fitz.Rect(gap, head, gap + ra.width, head + ra.height),
                 fitz.Rect(gap * 2 + ra.width, head, gap * 2 + ra.width + rb.width, head + rb.height))
        for k, (src, box, title) in enumerate(((pa, boxes[0], name_a), (pb, boxes[1], name_b))):
            np_.draw_rect(box, color=None, fill=(1, 1, 1))
            if src is not None:
                np_.show_pdf_page(box, src.parent, src.number)
            else:
                np_.insert_text((box.x0 + 20, box.y0 + 40), "(no hay esta página)", fontsize=14, color=(0.5, 0.5, 0.5))
            put_text(np_, (box.x0, 22), f"{title} · página {i + 1}", 11, (0.2, 0.2, 0.25), bold=True)
        for rects, box, src, col in ((rem, boxes[0], pa, (0.9, 0.15, 0.15)), (add, boxes[1], pb, (0.1, 0.65, 0.25))):
            if src is None:
                continue
            for r in rects:
                vr = r * src.rotation_matrix
                vr.normalize()
                rr = fitz.Rect(box.x0 + vr.x0, box.y0 + vr.y0, box.x0 + vr.x1, box.y0 + vr.y1)
                np_.draw_rect(rr, color=col, fill=col, fill_opacity=0.25, stroke_opacity=0.9, width=0.6)
        stats["removed"] += len(rem)
        stats["added"] += len(add)
        if rem or add or (pa is None) != (pb is None):
            stats["pages"].append(i + 1)
    return out, stats


# ---------------------------------------------------------------- propiedades
META_FIELDS = [("title", "Título"), ("author", "Autor"), ("subject", "Asunto"), ("keywords", "Palabras clave")]


def doc_info(doc, path=None):
    """Datos para la ventana de propiedades."""
    m = doc.metadata or {}
    p0 = doc[0] if doc.page_count else None
    size = ""
    if p0 is not None:
        w, h = p0.rect.width / MM, p0.rect.height / MM
        size = f"{w:.0f} × {h:.0f} mm"
        for name in ("A4", "A3", "A5", "Letter", "Legal"):
            pw, ph = fitz.paper_size(name.lower())
            if (abs(p0.rect.width - pw) < 3 and abs(p0.rect.height - ph) < 3) or \
                    (abs(p0.rect.width - ph) < 3 and abs(p0.rect.height - pw) < 3):
                size += f" ({name.replace('Letter', 'Carta')})"
                break
    fonts = set()
    for page in doc:
        for f in page.get_fonts():
            fonts.add(f[3].split("+")[-1])
        if len(fonts) > 60:
            break

    def date(s):
        s = (s or "").replace("D:", "")
        try:
            return datetime.datetime.strptime(s[:14], "%Y%m%d%H%M%S").strftime("%d/%m/%Y %H:%M")
        except ValueError:
            return s
    return {
        "Archivo": os.path.basename(path) if path else "(sin guardar)",
        "Tamaño del archivo": f"{os.path.getsize(path) / 1048576:.2f} MB" if path and os.path.exists(path) else "",
        "Páginas": str(doc.page_count),
        "Tamaño de página": size,
        "Versión de PDF": m.get("format", ""),
        "Creado con": m.get("creator", ""),
        "Convertido con": m.get("producer", ""),
        "Creado el": date(m.get("creationDate")),
        "Modificado el": date(m.get("modDate")),
        "Cifrado": m.get("encryption") or "No",
        "Archivos adjuntos": str(doc.embfile_count()),
        "Fuentes": ", ".join(sorted(fonts)[:40]) or "(ninguna)",
    }
