"""Diálogos de las herramientas de documento (1.5): marca de agua, encabezado y pie, ocultar datos,
recortar, vínculos, propiedades, adjuntos y limpieza."""
import os

import pymupdf as fitz
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
    QRadioButton, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from . import pdftools
from .dialogs import ColorButton, _buttons
from .document import IMAGE_FILTER, parse_ranges


class PagesChooser(QGroupBox):
    """Todas las páginas / las seleccionadas / un rango."""

    def __init__(self, n, selected, title="Páginas"):
        super().__init__(title)
        self.n = n
        self.selected = selected
        lay = QHBoxLayout(self)
        self.r_all = QRadioButton("Todas")
        sel_txt = (f"Página actual ({selected[0] + 1})" if len(selected) == 1
                   else f"Las {len(selected)} seleccionadas")
        self.r_sel = QRadioButton(sel_txt)
        self.r_range = QRadioButton("Rango:")
        self.range = QLineEdit()
        self.range.setPlaceholderText("p. ej. 1-3, 5, 8-")
        self.range.textEdited.connect(lambda _: self.r_range.setChecked(True))
        g = QButtonGroup(self)
        for b in (self.r_all, self.r_sel, self.r_range):
            g.addButton(b)
            lay.addWidget(b)
        lay.addWidget(self.range, 1)
        self.r_all.setChecked(True)

    def pages(self):
        if self.r_all.isChecked():
            return list(range(self.n))
        if self.r_sel.isChecked():
            return list(self.selected)
        return [i for g in parse_ranges(self.range.text(), self.n) for i in g]


def _ask_pages(dlg):
    try:
        return dlg.chooser.pages()
    except ValueError as e:
        QMessageBox.warning(dlg, dlg.windowTitle(), str(e))
        return None


class _PagesDialog(QDialog):
    def accept(self):
        pages = _ask_pages(self)
        if pages:
            self.result_pages = pages
            super().accept()


# ---------------------------------------------------------------- marca de agua
class WatermarkDialog(_PagesDialog):
    def __init__(self, parent, n, selected, last=None):
        super().__init__(parent)
        self.setWindowTitle("Marca de agua")
        last = last or {}
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        tw = QWidget()
        tf = QFormLayout(tw)
        self.text = QPlainTextEdit(last.get("text", "CONFIDENCIAL"))
        self.text.setFixedHeight(64)
        tf.addRow("Texto:", self.text)
        self.size = QSpinBox()
        self.size.setRange(8, 300)
        self.size.setValue(int(last.get("size", 72)))
        self.size.setSuffix(" pt")
        self.color = ColorButton(tuple(last.get("color", (0.8, 0.1, 0.1))))
        row = QHBoxLayout()
        row.addWidget(self.size)
        row.addWidget(QLabel("Color:"))
        row.addWidget(self.color)
        row.addStretch()
        tf.addRow("Tamaño:", row)
        self.tabs.addTab(tw, "Texto")
        iw = QWidget()
        il = QFormLayout(iw)
        self.image = QLineEdit(last.get("image", ""))
        b = QPushButton("Elegir…")
        b.clicked.connect(self._pick)
        row = QHBoxLayout()
        row.addWidget(self.image, 1)
        row.addWidget(b)
        il.addRow("Imagen:", row)
        self.scale = QSpinBox()
        self.scale.setRange(5, 100)
        self.scale.setSuffix(" % del ancho")
        self.scale.setValue(int(last.get("scale", 50)))
        il.addRow("Tamaño:", self.scale)
        self.tabs.addTab(iw, "Imagen")
        if last.get("mode") == "image":
            self.tabs.setCurrentIndex(1)
        lay.addWidget(self.tabs)
        f = QFormLayout()
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(5, 100)
        self.opacity.setValue(int(last.get("opacity", 25)))
        self.op_label = QLabel()
        self.opacity.valueChanged.connect(lambda v: self.op_label.setText(f"{v} %"))
        self.op_label.setText(f"{self.opacity.value()} %")
        row = QHBoxLayout()
        row.addWidget(self.opacity, 1)
        row.addWidget(self.op_label)
        f.addRow("Opacidad:", row)
        self.angle = QComboBox()
        for a, t in ((45, "Diagonal (45°)"), (0, "Horizontal"), (90, "Vertical"), (-45, "Diagonal inversa")):
            self.angle.addItem(t, a)
        self.angle.setCurrentIndex(max(0, self.angle.findData(last.get("angle", 45))))
        f.addRow("Orientación (texto):", self.angle)
        self.behind = QCheckBox("Detrás del contenido (no tapa el texto)")
        self.behind.setChecked(bool(last.get("behind", False)))
        f.addRow("", self.behind)
        lay.addLayout(f)
        self.chooser = PagesChooser(n, selected)
        lay.addWidget(self.chooser)
        lay.addWidget(_buttons(self, "Poner marca de agua"))

    def _pick(self):
        p, _ = QFileDialog.getOpenFileName(self, "Imagen para la marca de agua", "", IMAGE_FILTER)
        if p:
            self.image.setText(p)

    def accept(self):
        if self.tabs.currentIndex() == 0 and not self.text.toPlainText().strip():
            QMessageBox.warning(self, self.windowTitle(), "Escribe el texto de la marca de agua.")
            return
        if self.tabs.currentIndex() == 1 and not os.path.exists(self.image.text()):
            QMessageBox.warning(self, self.windowTitle(), "Elige una imagen.")
            return
        super().accept()

    def values(self):
        return dict(mode="image" if self.tabs.currentIndex() == 1 else "text", text=self.text.toPlainText().strip(),
                    size=self.size.value(), color=list(self.color.color), image=self.image.text(),
                    scale=self.scale.value(), opacity=self.opacity.value(), angle=self.angle.currentData(),
                    behind=self.behind.isChecked())


# ---------------------------------------------------------------- encabezado y pie
class HeaderFooterDialog(_PagesDialog):
    KEYS = (("hl", "Encabezado izquierda"), ("hc", "Encabezado centro"), ("hr", "Encabezado derecha"),
            ("fl", "Pie izquierda"), ("fc", "Pie centro"), ("fr", "Pie derecha"))
    PRESETS = [
        ("Personalizado", {}),
        ("Número de página (abajo, centro)", {"fc": "{p}"}),
        ("Página X de Y (abajo, derecha)", {"fr": "Página {p} de {n}"}),
        ("Numeración Bates (abajo, derecha)", {"fr": "{bates}"}),
        ("Fecha arriba y página abajo", {"hr": "{fecha}", "fc": "{p} / {n}"}),
    ]

    def __init__(self, parent, n, selected, file_name="", last=None):
        super().__init__(parent)
        self.setWindowTitle("Encabezado, pie y numeración")
        self.file_name = file_name
        last = last or {}
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Plantilla:"))
        self.preset = QComboBox()
        for name, _ in self.PRESETS:
            self.preset.addItem(name)
        self.preset.currentIndexChanged.connect(self._preset)
        top.addWidget(self.preset, 1)
        lay.addLayout(top)
        grid = QGridLayout()
        self.boxes = {}
        for k, (key, label) in enumerate(self.KEYS):
            e = QLineEdit(last.get("boxes", {}).get(key, ""))
            e.setPlaceholderText(label)
            e.textEdited.connect(lambda _: self.preset.setCurrentIndex(0))
            e.textChanged.connect(self._preview)
            grid.addWidget(e, k // 3, k % 3)
            self.boxes[key] = e
        lay.addLayout(grid)
        hint = QLabel("Puedes usar: {p} número de página · {n} total · {fecha} hoy · {bates} número Bates · "
                      "{archivo} nombre del archivo")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        f = QFormLayout()
        row = QHBoxLayout()
        self.size = QDoubleSpinBox()
        self.size.setRange(5, 48)
        self.size.setValue(float(last.get("size", 10)))
        self.size.setSuffix(" pt")
        self.color = ColorButton(tuple(last.get("color", (0, 0, 0))))
        self.margin = QSpinBox()
        self.margin.setRange(3, 60)
        self.margin.setValue(int(last.get("margin", 12)))
        self.margin.setSuffix(" mm")
        row.addWidget(self.size)
        row.addWidget(QLabel("Color:"))
        row.addWidget(self.color)
        row.addWidget(QLabel("Margen:"))
        row.addWidget(self.margin)
        row.addStretch()
        f.addRow("Letra:", row)
        self.first = QSpinBox()
        self.first.setRange(0, 99999)
        self.first.setValue(int(last.get("first", 1)))
        self.first.setMaximumWidth(120)
        f.addRow("Primer número de página:", self.first)
        bates = QHBoxLayout()
        self.prefix = QLineEdit(last.get("prefix", ""))
        self.prefix.setPlaceholderText("Prefijo")
        self.bstart = QSpinBox()
        self.bstart.setRange(0, 99999999)
        self.bstart.setValue(int(last.get("bstart", 1)))
        self.digits = QSpinBox()
        self.digits.setRange(1, 12)
        self.digits.setValue(int(last.get("digits", 6)))
        self.digits.setSuffix(" cifras")
        self.suffix = QLineEdit(last.get("suffix", ""))
        self.suffix.setPlaceholderText("Sufijo")
        for w_ in (self.prefix, self.bstart, self.digits, self.suffix):
            bates.addWidget(w_)
            if hasattr(w_, "textChanged"):
                w_.textChanged.connect(self._preview)
            else:
                w_.valueChanged.connect(self._preview)
        f.addRow("Bates:", bates)
        self.first.valueChanged.connect(self._preview)
        lay.addLayout(f)
        self.preview = QLabel()
        self.preview.setObjectName("muted")
        self.preview.setWordWrap(True)
        lay.addWidget(self.preview)
        self.chooser = PagesChooser(n, selected)
        lay.addWidget(self.chooser)
        lay.addWidget(_buttons(self, "Añadir"))
        self.resize(640, 0)
        if not any(e.text() for e in self.boxes.values()):
            self.preset.setCurrentIndex(1)
        self._preview()

    def _preset(self, k):
        if k <= 0:
            return
        vals = self.PRESETS[k][1]
        for key, e in self.boxes.items():
            e.setText(vals.get(key, ""))

    def _preview(self, *_):
        bates = f"{self.prefix.text()}{self.bstart.value():0{self.digits.value()}d}{self.suffix.text()}"
        parts = [pdftools.expand_tokens(e.text(), self.first.value(), self.first.value() + 9, bates, self.file_name)
                 for e in self.boxes.values() if e.text().strip()]
        self.preview.setText("Primera página: " + (" · ".join(parts) if parts else "(vacío)"))

    def accept(self):
        if not any(e.text().strip() for e in self.boxes.values()):
            QMessageBox.warning(self, self.windowTitle(), "Escribe algo en alguna de las casillas.")
            return
        super().accept()

    def values(self):
        return dict(boxes={k: e.text() for k, e in self.boxes.items()}, size=self.size.value(),
                    color=list(self.color.color), margin=self.margin.value(), first=self.first.value(),
                    prefix=self.prefix.text(), bstart=self.bstart.value(), digits=self.digits.value(),
                    suffix=self.suffix.text())


# ---------------------------------------------------------------- ocultar datos
class RedactDialog(QDialog):
    """Busca textos y datos personales para taparlos en negro (se borran de verdad)."""

    def __init__(self, parent, doc):
        super().__init__(parent)
        self.doc = doc
        self.found = []
        self.setWindowTitle("Ocultar datos")
        self.resize(560, 520)
        lay = QVBoxLayout(self)
        info = QLabel("Lo que marques se tapará con un recuadro negro y el texto de debajo se borrará del PDF: "
                      "no se podrá copiar ni recuperar.")
        info.setWordWrap(True)
        lay.addWidget(info)
        lay.addWidget(QLabel("Palabras o frases (una por línea):"))
        self.words = QPlainTextEdit()
        self.words.setFixedHeight(70)
        lay.addWidget(self.words)
        box = QGroupBox("Buscar también")
        bl = QVBoxLayout(box)
        self.pat = {}
        for key, (label, _rx) in pdftools.PATTERNS.items():
            c = QCheckBox(label)
            bl.addWidget(c)
            self.pat[key] = c
        lay.addWidget(box)
        b = QPushButton("Buscar")
        b.clicked.connect(self.search)
        row = QHBoxLayout()
        row.addWidget(b)
        self.count = QLabel("")
        row.addWidget(self.count, 1)
        lay.addLayout(row)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        self.label = QLineEdit()
        self.label.setPlaceholderText("Texto opcional sobre el recuadro, p. ej. «Dato protegido»")
        lay.addWidget(self.label)
        self.bb = _buttons(self, "Ocultar lo marcado")
        lay.addWidget(self.bb)

    def search(self):
        words = [w for w in self.words.toPlainText().splitlines() if w.strip()]
        pats = [k for k, c in self.pat.items() if c.isChecked()]
        if not words and not pats:
            QMessageBox.information(self, self.windowTitle(), "Escribe algo o marca qué datos buscar.")
            return
        self.found = pdftools.find_sensitive(self.doc, words, pats)
        self.list.clear()
        total = 0
        for i, rects, text in self.found:
            it = QListWidgetItem(f"Página {i + 1}: {text}" + (f"  (×{len(rects)})" if len(rects) > 1 else ""))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            self.list.addItem(it)
            total += len(rects)
        self.count.setText(f"{total} coincidencias" if total else "No se ha encontrado nada.")

    def items(self):
        return [(i, rects) for k, (i, rects, _t) in enumerate(self.found)
                if self.list.item(k).checkState() == Qt.Checked]

    def accept(self):
        if not self.found:
            self.search()
            if not self.found:
                return
        if not self.items():
            QMessageBox.information(self, self.windowTitle(), "No hay nada marcado.")
            return
        super().accept()


# ---------------------------------------------------------------- recortar
class CropDialog(_PagesDialog):
    def __init__(self, parent, n, selected):
        super().__init__(parent)
        self.setWindowTitle("Recortar páginas")
        lay = QVBoxLayout(self)
        self.r_auto = QRadioButton("Quitar los márgenes en blanco automáticamente")
        self.r_manual = QRadioButton("Recortar estos márgenes:")
        self.r_reset = QRadioButton("Quitar el recorte (volver al tamaño original)")
        g = QButtonGroup(self)
        for b in (self.r_auto, self.r_manual, self.r_reset):
            g.addButton(b)
        self.r_auto.setChecked(True)
        lay.addWidget(self.r_auto)
        lay.addWidget(self.r_manual)
        grid = QGridLayout()
        self.m = {}
        for k, (key, label) in enumerate((("t", "Arriba"), ("b", "Abajo"), ("l", "Izquierda"), ("r", "Derecha"))):
            s = QDoubleSpinBox()
            s.setRange(0, 300)
            s.setSuffix(" mm")
            s.setValue(10)
            s.valueChanged.connect(lambda _: self.r_manual.setChecked(True))
            grid.addWidget(QLabel(label + ":"), k // 2, (k % 2) * 2)
            grid.addWidget(s, k // 2, (k % 2) * 2 + 1)
            self.m[key] = s
        lay.addLayout(grid)
        lay.addWidget(self.r_reset)
        note = QLabel("El recorte solo oculta los bordes: el contenido sigue en el archivo. "
                      "Para borrar datos de verdad usa «Ocultar datos».")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.chooser = PagesChooser(n, selected)
        lay.addWidget(self.chooser)
        lay.addWidget(_buttons(self, "Recortar"))

    def mode(self):
        return "auto" if self.r_auto.isChecked() else ("reset" if self.r_reset.isChecked() else "manual")

    def margins(self):
        return tuple(self.m[k].value() for k in ("t", "b", "l", "r"))


# ---------------------------------------------------------------- vínculos
class LinkDialog(QDialog):
    def __init__(self, parent, n, current, uri="", page=None):
        super().__init__(parent)
        self.setWindowTitle("Vínculo")
        lay = QVBoxLayout(self)
        self.r_page = QRadioButton("Ir a la página:")
        self.page = QSpinBox()
        self.page.setRange(1, max(1, n))
        self.page.setValue((page if page is not None else current) + 1)
        self.r_web = QRadioButton("Abrir la dirección web:")
        self.web = QLineEdit(uri)
        self.web.setPlaceholderText("https://…")
        g = QButtonGroup(self)
        g.addButton(self.r_page)
        g.addButton(self.r_web)
        row = QHBoxLayout()
        row.addWidget(self.r_page)
        row.addWidget(self.page)
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(self.r_web)
        lay.addWidget(self.web)
        (self.r_web if uri else self.r_page).setChecked(True)
        self.web.textEdited.connect(lambda _: self.r_web.setChecked(True))
        self.page.valueChanged.connect(lambda _: self.r_page.setChecked(True))
        lay.addWidget(_buttons(self, "Aceptar"))

    def accept(self):
        if self.r_web.isChecked():
            u = self.web.text().strip()
            if not u:
                QMessageBox.warning(self, self.windowTitle(), "Escribe la dirección.")
                return
            if "://" not in u and not u.lower().startswith("mailto:"):
                self.web.setText("https://" + u)
        super().accept()

    def value(self):
        if self.r_web.isChecked():
            return {"kind": fitz.LINK_URI, "uri": self.web.text().strip()}
        return {"kind": fitz.LINK_GOTO, "page": self.page.value() - 1}


# ---------------------------------------------------------------- propiedades
class PropertiesDialog(QDialog):
    def __init__(self, parent, doc, path):
        super().__init__(parent)
        self.setWindowTitle("Propiedades del documento")
        self.resize(560, 0)
        lay = QVBoxLayout(self)
        box = QGroupBox("Descripción")
        f = QFormLayout(box)
        m = doc.metadata or {}
        self.fields = {}
        for key, label in pdftools.META_FIELDS:
            e = QLineEdit(m.get(key, "") or "")
            f.addRow(label + ":", e)
            self.fields[key] = e
        lay.addWidget(box)
        box = QGroupBox("Información")
        f = QFormLayout(box)
        for k, v in pdftools.doc_info(doc, path).items():
            lab = QLabel(v or "—")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            f.addRow(k + ":", lab)
        lay.addWidget(box)
        lay.addWidget(_buttons(self, "Guardar cambios"))

    def values(self):
        return {k: e.text().strip() for k, e in self.fields.items()}


# ---------------------------------------------------------------- limpieza
class SanitizeDialog(QDialog):
    OPTIONS = (("metadata", "Metadatos: autor, programa, fechas y descripción", True),
               ("javascript", "Código JavaScript (acciones automáticas)", True),
               ("attachments", "Archivos adjuntos", True),
               ("hidden_text", "Texto oculto o invisible (salvo el del OCR)", False),
               ("comments", "Comentarios, notas y anotaciones", False),
               ("links", "Vínculos", False))

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Quitar información oculta")
        lay = QVBoxLayout(self)
        lab = QLabel("Antes de enviar un PDF a otra persona, quita lo que no se ve pero va dentro del archivo:")
        lab.setWordWrap(True)
        lay.addWidget(lab)
        self.checks = {}
        for key, text, on in self.OPTIONS:
            c = QCheckBox(text)
            c.setChecked(on)
            lay.addWidget(c)
            self.checks[key] = c
        note = QLabel("«Texto oculto» también borra la capa invisible del OCR: si la quitas, el PDF dejará de "
                      "poder buscarse.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addWidget(_buttons(self, "Quitar"))

    def values(self):
        return {k: c.isChecked() for k, c in self.checks.items()}


# ---------------------------------------------------------------- adjuntos
class AttachmentsDialog(QDialog):
    """Lista los archivos adjuntos; permite añadir, guardar y quitar. Llama a on_change(func) para
    hacer cada cambio dentro del deshacer de la ventana."""

    def __init__(self, parent, get_doc, on_change, last_dir):
        super().__init__(parent)
        self.get_doc = get_doc
        self.on_change = on_change
        self.last_dir = last_dir
        self.setWindowTitle("Archivos adjuntos")
        self.resize(520, 360)
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, slot in (("Añadir…", self.add), ("Guardar en…", self.save), ("Abrir", self.open_),
                           ("Quitar", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch()
        close = QPushButton("Cerrar")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        self.list.clear()
        doc = self.get_doc()
        for name in doc.embfile_names():
            info = doc.embfile_info(name)
            size = info.get("size") or info.get("length") or 0
            it = QListWidgetItem(f"{info.get('filename') or name}   ({size / 1024:.0f} KB)")
            it.setData(Qt.UserRole, name)
            self.list.addItem(it)
        if not self.list.count():
            it = QListWidgetItem("Este PDF no tiene archivos adjuntos.")
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)

    def _current(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Adjuntar archivos", self.last_dir)
        if not paths:
            return

        def fn(doc):
            names = set(doc.embfile_names())
            for p in paths:
                base = name = os.path.basename(p)
                k = 2
                while name in names:
                    root, ext = os.path.splitext(base)
                    name = f"{root} ({k}){ext}"
                    k += 1
                with open(p, "rb") as fh:
                    doc.embfile_add(name, fh.read(), filename=name)
                names.add(name)
        self.on_change(fn)
        self.refresh()

    def _data(self, name):
        return self.get_doc().embfile_get(name)

    def save(self):
        name = self._current()
        if not name:
            return
        info = self.get_doc().embfile_info(name)
        path, _ = QFileDialog.getSaveFileName(self, "Guardar adjunto",
                                              os.path.join(self.last_dir, info.get("filename") or name))
        if path:
            with open(path, "wb") as fh:
                fh.write(self._data(name))

    def open_(self):
        name = self._current()
        if not name:
            return
        info = self.get_doc().embfile_info(name)
        fname = os.path.basename(info.get("filename") or name)
        ext = os.path.splitext(fname)[1].lower()
        risky = {".exe", ".bat", ".cmd", ".com", ".scr", ".js", ".vbs", ".ps1", ".msi", ".lnk", ".hta", ".jar",
                 ".wsf", ".reg", ".dll", ".cpl"}
        if ext in risky or not ext:
            QMessageBox.warning(self, self.windowTitle(), "Por seguridad, este tipo de archivo no se abre desde "
                                "aquí. Guárdalo y revísalo antes con el antivirus.")
            return
        import tempfile
        folder = tempfile.mkdtemp(prefix="pdfacil_adjunto_")
        path = os.path.join(folder, fname)
        with open(path, "wb") as fh:
            fh.write(self._data(name))
        os.startfile(path)

    def remove(self):
        name = self._current()
        if not name:
            return
        if QMessageBox.question(self, self.windowTitle(), f"¿Quitar «{name}» del PDF?") != QMessageBox.Yes:
            return
        self.on_change(lambda doc: doc.embfile_del(name))
        self.refresh()
