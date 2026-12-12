"""Prueba sin pantalla de las herramientas de la 1.5: marcadores, marca de agua, encabezado y pie, Bates,
ocultar datos, limpieza, recortar, fondo, sellos, vínculos, medir, propiedades, adjuntos y comparar.

Uso: python tests/prueba_herramientas.py [carpeta_salida]
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf as fitz
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from editor_pdf import main_window as MW
from editor_pdf import pdftools, speech, tool_dialogs
from editor_pdf import view as V

out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()
os.makedirs(out, exist_ok=True)
ARIAL = r"C:\Windows\Fonts\arial.ttf"
ok_count = 0


def check(cond, what):
    global ok_count
    if not cond:
        raise AssertionError(what)
    ok_count += 1
    print("ok:", what)


# ---- muestra: 3 páginas, la 3.ª girada; datos personales inventados
d = fitz.open()
for k in range(3):
    p = d.new_page()
    p.insert_text((72, 100), f"Capítulo {k + 1}", fontsize=20, fontname="Earial", fontfile=ARIAL)
    p.insert_text((72, 140), "Cliente: DNI 12345678Z, correo ana.prueba@example.com", fontsize=11,
                  fontname="Earial", fontfile=ARIAL)
    p.insert_text((72, 160), "Teléfono 612 345 678 y cuenta ES91 2100 0418 4502 0005 1332", fontsize=11,
                  fontname="Earial", fontfile=ARIAL)
    p.insert_text((72, 180), "Texto común que no cambia entre versiones.", fontsize=11, fontname="Earial", fontfile=ARIAL)
d[2].set_rotation(90)
d.set_metadata({"author": "Persona Inventada", "creator": "Programa X", "title": "Muestra"})
d.embfile_add("nota.txt", b"hola", filename="nota.txt")
sample = os.path.join(out, "muestra_herr.pdf")
d.save(sample)
d2 = fitz.open(sample)
d2[1].add_redact_annot(d2[1].search_for("común")[0])
d2[1].apply_redactions()
d2[1].insert_text((72, 200), "Frase nueva añadida.", fontsize=11, fontname="Earial", fontfile=ARIAL)
other = os.path.join(out, "muestra_herr_v2.pdf")
d2.save(other)

app = QApplication([])
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.warning = staticmethod(lambda *a, **k: print("AVISO:", a[2] if len(a) > 2 else a))
QMessageBox.critical = staticmethod(lambda *a, **k: print("ERROR:", a[2] if len(a) > 2 else a))

# ajustes en un .ini temporal: la prueba no toca los ajustes reales
from PySide6.QtCore import QSettings  # noqa: E402

_ini = os.path.join(out, "ajustes_prueba.ini")
if os.path.exists(_ini):
    os.remove(_ini)
MW.QSettings = lambda *a: QSettings(_ini, QSettings.IniFormat)
win = MW.MainWindow()
win.resize(1400, 900)
win.show()
app.processEvents()
win.open_path(sample)
app.processEvents()
pdf, view = win.pdf, win.view
check(pdf.doc.page_count == 3, "abierto")


def patch(cls, setup):
    """Hace que el diálogo cls devuelva Aceptado tras configurar sus controles con setup(dlg)."""
    def exec_(self):
        setup(self)
        self.accept()
        return QDialog.Accepted if self.result() == QDialog.Accepted else QDialog.Rejected
    cls.exec = exec_


def visible_bbox(page, text):
    """Rectángulo, tal como se ve, de la primera aparición de text."""
    r = page.search_for(text)[0] * page.rotation_matrix
    r.normalize()
    return r


# ---- marcadores
bm = win.bookmarks
view.goto_page(0)
app.processEvents()
from PySide6.QtWidgets import QInputDialog  # noqa: E402

names = iter(["Capítulo uno", "Capítulo dos", "Dos renombrado"])
QInputDialog.getText = staticmethod(lambda *a, **k: (next(names), True))
bm.do("add")
view.goto_page(1)
app.processEvents()
bm.do("add")
bm.do("in")
bm.do("rename")
toc = pdf.doc.get_toc()
check(toc == [[1, "Capítulo uno", 1], [2, "Dos renombrado", 2]], f"marcadores guardados {toc}")
bm.do("out")
check([e[0] for e in pdf.doc.get_toc()] == [1, 1], "sacar un nivel")
win.undo()
check(pdf.doc.get_toc()[1][0] == 2 and bm.toc()[1][0] == 2, "deshacer marcadores y panel al día")
got = []
bm.pageActivated.connect(got.append)
bm._go(bm.tree.topLevelItem(0).child(0))
check(got == [1], "clic en marcador va a la página 2")

# ---- marca de agua (texto) en todas, también en la girada
patch(tool_dialogs.WatermarkDialog, lambda dl: (dl.text.setPlainText("BORRADOR"), dl.opacity.setValue(30)))
win.add_watermark()
for i in range(3):
    pg = pdf.doc[i]
    check("BORRADOR" in pg.get_text(), f"marca de agua en página {i + 1}")
r = visible_bbox(pdf.doc[2], "BORRADOR")
pr = pdf.doc[2].rect
check(abs((r.x0 + r.x1) / 2 - pr.width / 2) < 40 and abs((r.y0 + r.y1) / 2 - pr.height / 2) < 40,
      f"marca de agua centrada en la página girada {r}")
check(b"/ca 0.3" in pdf.doc.tobytes() or b"/ca .3" in pdf.doc.tobytes(), "marca de agua translúcida")
win.undo()
check("BORRADOR" not in pdf.doc[0].get_text(), "deshacer marca de agua")

# marca de agua de imagen
img = QImage(200, 100, QImage.Format_ARGB32)
img.fill(QColor(20, 90, 200))
img_path = os.path.join(out, "logo.png")
img.save(img_path)


def wm_img(dl):
    dl.tabs.setCurrentIndex(1)
    dl.image.setText(img_path)
    dl.chooser.r_sel.setChecked(True)


view.goto_page(0)
app.processEvents()
win.thumbs.clearSelection()
patch(tool_dialogs.WatermarkDialog, wm_img)
win.add_watermark()
check(len(pdf.doc[0].get_images()) == 1 and not pdf.doc[1].get_images(), "marca de agua de imagen solo en la actual")
win.undo()

# ---- encabezado, pie y Bates
def hf(dl):
    dl.preset.setCurrentIndex(0)
    for e in dl.boxes.values():
        e.setText("")
    dl.boxes["fr"].setText("Página {p} de {n}")
    dl.boxes["hl"].setText("{bates}")
    dl.prefix.setText("EXP-")
    dl.bstart.setValue(41)
    dl.digits.setValue(4)


patch(tool_dialogs.HeaderFooterDialog, hf)
win.add_header_footer()
t3 = pdf.doc[2].get_text()
check("Página 3 de 3" in t3 and "EXP-0043" in t3, "pie y Bates en la página 3")
r = visible_bbox(pdf.doc[2], "Página 3 de 3")
pr = pdf.doc[2].rect
check(r.y1 > pr.height - 60 and r.x1 > pr.width - 80 and r.width > r.height,
      f"pie abajo a la derecha y horizontal en la girada {r} de {pr}")
r = visible_bbox(pdf.doc[0], "EXP-0041")
check(r.y0 < 60 and r.x0 < 60, f"Bates arriba a la izquierda {r}")
win.undo()

# ---- buscar datos personales
found = pdftools.find_sensitive(pdf.doc, ["Capítulo 2"], ["dni", "email", "tel", "iban"])
texts = {t for _, _, t in found}
check(any("12345678Z" in t for t in texts), f"DNI encontrado {texts}")
check(any("@example.com" in t for t in texts), "correo encontrado")
check(any("612 345 678" in t for t in texts), "teléfono encontrado")
check(any(t.startswith("ES91") for t in texts), "IBAN encontrado")
check(any(i == 1 and t == "Capítulo 2" for i, _, t in found), "palabra literal encontrada")


def rd(dl):
    dl.pat["dni"].setChecked(True)
    dl.pat["email"].setChecked(True)
    dl.search()


patch(tool_dialogs.RedactDialog, rd)
win.redact_search()
alltext = "".join(pg.get_text() for pg in pdf.doc)
check("12345678Z" not in alltext and "example.com" not in alltext, "DNI y correo borrados del texto")
check("Cliente" in alltext and "Teléfono" in alltext, "el resto del texto sigue")
pix = pdf.doc[0].get_pixmap(dpi=72)
rr = pdf.doc[0].search_for("Cliente")[0]
check(pix.pixel(int(rr.x1 + 60), int((rr.y0 + rr.y1) / 2))[:3] == (0, 0, 0), "recuadro negro sobre el dato")
win.undo()

# herramienta de recuadro
view.goto_page(0)
app.processEvents()


class Ev:
    def __init__(self, sp, button=Qt.LeftButton):
        self.sp, self.b = sp, button

    def button(self):
        return self.b

    def buttons(self):
        return Qt.NoButton

    def position(self):
        return view.mapFromScene(self.sp).toPointF()


def sp_of(i, x, y):
    return view.to_scene_rect(i, fitz.Rect(x, y, x + 0.01, y + 0.01)).topLeft()


def drag(tool, i, a, b, moved=True):
    view.set_tool(tool)
    pa, pb = sp_of(i, *a), sp_of(i, *b)
    view.drag = {"i": i, "sp": pa, "p": view.to_page(i, pa), "moved": moved}
    view.mouseReleaseEvent(Ev(pb))


r = pdf.doc[0].search_for("Capítulo 1")[0]
drag(V.T.REDACT, 0, (r.x0 - 2, r.y0 - 2), (r.x1 + 2, r.y1 + 2))
check(not pdf.doc[0].search_for("Capítulo 1"), "herramienta Ocultar datos")
win.undo()

# ---- limpieza
patch(tool_dialogs.SanitizeDialog, lambda dl: None)
win.sanitize()
check(not (pdf.doc.metadata or {}).get("author") and pdf.doc.embfile_count() == 0, "metadatos y adjuntos quitados")
check("Cliente" in pdf.doc[0].get_text(), "la limpieza no toca el texto visible")
win.undo()
check(pdf.doc.embfile_count() == 1, "deshacer limpieza")

# ---- recortar
win.thumbs.clearSelection()
view.goto_page(0)
app.processEvents()


def crop_manual(dl):
    dl.r_manual.setChecked(True)
    for s in dl.m.values():
        s.setValue(20)


patch(tool_dialogs.CropDialog, crop_manual)
w0 = pdf.doc[0].rect.width
win.crop_pages()
check(abs(pdf.doc[0].rect.width - (w0 - 40 * pdftools.MM)) < 1, f"recorte manual {pdf.doc[0].rect}")
check(abs(pdf.doc[2].rect.height - (w0 - 40 * pdftools.MM)) < 1, "recorte en la girada")
win.undo()
patch(tool_dialogs.CropDialog, lambda dl: dl.r_auto.setChecked(True))
win.crop_pages()
check(pdf.doc[0].rect.width < w0 - 100 and "Cliente" in pdf.doc[0].get_text(), f"recorte automático {pdf.doc[0].rect}")
patch(tool_dialogs.CropDialog, lambda dl: dl.r_reset.setChecked(True))
win.crop_pages()
check(abs(pdf.doc[0].rect.width - w0) < 0.5, "quitar recorte")

# ---- fondo
pdftools.background(pdf.doc, [1], (1, 0.9, 0.6))
px = pdf.doc[1].get_pixmap(dpi=36).pixel(5, 5)
check(px[0] == 255 and 225 <= px[1] <= 235 and pdf.doc[1].search_for("Capítulo 2"), f"fondo detrás {px}")

# ---- sellos (también en la girada)
win.select_tool(V.T.STAMP)
win.stamp_box.setCurrentIndex(0)
drag(V.T.STAMP, 0, (300, 400), (300, 400), moved=False)
drag(V.T.STAMP, 2, (300, 400), (300, 400), moved=False)
pg0 = pdf.doc[0]
st = [a for a in pg0.annots() if a.type[0] == fitz.PDF_ANNOT_STAMP]
check(len(st) == 1, "sello puesto")
r = st[0].rect
check(abs(r.width - 170) < 2 and r.width > r.height, f"sello de 170 pt de ancho {r}")
pg2 = pdf.doc[2]
st2 = [a for a in pg2.annots() if a.type[0] == fitz.PDF_ANNOT_STAMP]
vr = st2[0].rect * pg2.rotation_matrix
vr.normalize()
check(abs(vr.width - 170) < 2 and vr.width > vr.height, f"sello apaisado en la página girada {vr}")

# ---- vínculos (PyMuPDF no ve el vínculo nuevo mientras haya referencias a la página)
del pg0, pg2, st, st2
tool_dialogs.LinkDialog.exec = lambda self: (self.r_page.setChecked(True), self.page.setValue(3), self.accept(),
                                             QDialog.Accepted)[-1]
drag(V.T.LINK, 0, (70, 85), (200, 105))
links = pdf.doc[0].get_links()
check(len(links) == 1 and links[0]["page"] == 2, f"vínculo a página 3 {links}")
view.set_tool(V.T.HAND)
view.goto_page(0)
app.processEvents()
spl = view.to_scene_rect(0, fitz.Rect(links[0]["from"]) * pdf.doc[0].derotation_matrix).center()
hit = view._link_at(spl)
check(hit is not None and hit[1]["page"] == 2, "vínculo detectado bajo el ratón")
view.follow_link(hit[1])
app.processEvents()
check(view.current_page() == 2, "al pulsar el vínculo va a la página 3")
urls = []
view.urlClicked.connect(urls.append)
view.follow_link({"kind": fitz.LINK_URI, "uri": "https://example.com"})
check(urls == ["https://example.com"], "vínculo web pide abrir la dirección")

# ---- medir
view.goto_page(0)
app.processEvents()
view.set_tool(V.T.MEASURE)
drag(V.T.MEASURE, 0, (100, 300), (100 + 72 * 2, 300))
check(abs(view.last_measure - 50.8) < 0.5, f"medida de 2 pulgadas = 50,8 mm ({view.last_measure:.2f})")

# ---- propiedades
patch(tool_dialogs.PropertiesDialog, lambda dl: dl.fields["title"].setText("Título nuevo"))
win.properties()
check(pdf.doc.metadata["title"] == "Título nuevo", "propiedades guardadas")
info = pdftools.doc_info(pdf.doc, sample)
check(info["Páginas"] == "3" and "A4" in info["Tamaño de página"], f"información {info['Tamaño de página']}")

# ---- adjuntos
win._doc_op(lambda: pdf.doc.embfile_add("otro.txt", b"x" * 10, filename="otro.txt"), None, [])
check(pdf.doc.embfile_count() == 2, "adjunto añadido")
win.undo()
check(pdf.doc.embfile_count() == 1, "deshacer adjunto")

# ---- comparar
cmp_doc, stats = pdftools.compare(fitz.open(sample), fitz.open(other))
check(stats["pages"] == [2] and stats["removed"] >= 1 and stats["added"] >= 3, f"comparación {stats}")
check(cmp_doc.page_count == 3, "PDF de comparación con 3 páginas")
cmp_doc.save(os.path.join(out, "comparacion.pdf"))

# ---- guardar y reabrir
outpdf = os.path.join(out, "resultado_herr.pdf")
check(win._save_to(outpdf), "guardado")
chk = fitz.open(outpdf)
check(chk.get_toc()[0][1] == "Capítulo uno" and chk[0].get_links(), "marcadores y vínculos tras guardar")
c0 = chk[0]
check(any(a.type[0] == fitz.PDF_ANNOT_STAMP for a in c0.annots()), "sello tras guardar")

# ---- 1.6: PDF a Word y a Excel
from editor_pdf import office  # noqa: E402
td = fitz.open()
tp = td.new_page()
tp.insert_text((72, 80), "Informe de ventas", fontsize=24, fontname="Earial", fontfile=ARIAL)
tp.insert_text((72, 110), "Resumen del trimestre con los importes en euros.", fontsize=11, fontname="Earial",
               fontfile=ARIAL)
rows_ = [("Mes", "Importe", "IVA"), ("Enero", "1.234,56 €", "21 %"), ("Febrero", "987,00 €", "10 %")]
x0s = [72, 222, 372, 522]
for ri, row in enumerate(rows_):
    y = 140 + ri * 24
    for ci, txt in enumerate(row):
        tp.draw_rect(fitz.Rect(x0s[ci], y, x0s[ci + 1], y + 24), color=(0, 0, 0), width=0.7)
        tp.insert_text((x0s[ci] + 4, y + 16), txt, fontsize=11, fontname="Earial", fontfile=ARIAL)
tdata = td.tobytes()
from docx import Document as _Docx  # noqa: E402
dx = _Docx(__import__("io").BytesIO(office.to_docx(tdata)))
check(dx.paragraphs and dx.paragraphs[0].text == "Informe de ventas" and dx.paragraphs[0].style.name == "Heading 1",
      "PDF a Word: título con estilo Título 1")
check(any("Resumen del trimestre" in p.text for p in dx.paragraphs), "PDF a Word: texto del párrafo")
check(len(dx.tables) == 1 and dx.tables[0].cell(1, 1).text == "1.234,56 €", "PDF a Word: tabla")
import openpyxl  # noqa: E402
xdata, ntab = office.to_xlsx(tdata)
xs = openpyxl.load_workbook(__import__("io").BytesIO(xdata)).worksheets[0]
check(ntab == 1 and xs["A1"].value == "Mes" and xs["B2"].value == 1234.56 and abs(xs["C3"].value - 0.10) < 1e-9
      and "%" in xs["C3"].number_format, "PDF a Excel: tabla con números de verdad")
blank = fitz.open()
blank.new_page()
try:
    office.to_docx(blank.tobytes())
    check(False, "PDF escaneado: avisa de pasar el OCR")
except office.NoTextError:
    check(True, "PDF escaneado: avisa de pasar el OCR")
tsample = os.path.join(out, "tabla.pdf")
td.save(tsample)
win.open_path(tsample)
MW.os.startfile = lambda p: None
for kind in ("docx", "xlsx"):
    dest = os.path.join(out, "convertido." + kind)
    if os.path.exists(dest):
        os.remove(dest)
    MW.QFileDialog.getSaveFileName = staticmethod(lambda *a, dest=dest, **k: (dest, ""))
    win.export_office(kind)
    check(os.path.exists(dest) and os.path.getsize(dest) > 3000, f"convertir a .{kind} desde el menú")

# ---- voz (no se reproduce nada)
v = speech.get()
check(v is not None and speech.voice_name(), f"voz de Windows: {speech.voice_name()}")

view.goto_page(0)
app.processEvents()
win.grab().save(os.path.join(out, "herramientas.png"))
print(f"{ok_count} comprobaciones")
print("TODO OK")
