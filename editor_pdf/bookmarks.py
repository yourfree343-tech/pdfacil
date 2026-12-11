"""Panel de marcadores (índice del PDF): ver, ir, añadir, renombrar, ordenar y borrar."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QInputDialog, QLabel, QMenu, QToolButton, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

ROLE = Qt.UserRole


class BookmarkPanel(QWidget):
    pageActivated = Signal(int)
    tocChanged = Signal(list)       # nueva tabla [[nivel, título, página(1..), (destino)]]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_page = lambda: 0
        self.page_count = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        bar = QHBoxLayout()
        bar.setSpacing(2)
        self.buttons = {}
        for key, text, tip in (("add", "+", "Añadir un marcador a la página actual"),
                               ("rename", "Aa", "Cambiar el nombre"),
                               ("up", "↑", "Subir"), ("down", "↓", "Bajar"),
                               ("in", "→", "Meter dentro del anterior"), ("out", "←", "Sacar un nivel"),
                               ("del", "✕", "Borrar el marcador (y los de dentro)")):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(lambda _=False, k=key: self.do(k))
            bar.addWidget(b)
            self.buttons[key] = b
        bar.addStretch()
        lay.addLayout(bar)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.itemClicked.connect(self._go)
        self.tree.itemActivated.connect(self._go)
        self.tree.itemDoubleClicked.connect(lambda *_: self.do("rename"))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        self.empty = QLabel("Este PDF no tiene marcadores.\nPulsa + para crear uno en la página actual.")
        self.empty.setObjectName("muted")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.empty)
        self._update_empty()

    # ---------------------------------------------------------------- datos
    def set_toc(self, toc, page_count):
        self.page_count = page_count
        self.tree.clear()
        stack = [(0, self.tree.invisibleRootItem())]
        for entry in toc:
            lvl, title, page = entry[0], entry[1], entry[2]
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            parent = stack[-1][1] if stack else self.tree.invisibleRootItem()
            it = QTreeWidgetItem([title])
            it.setData(0, ROLE, (page, entry[3] if len(entry) > 3 else None))
            it.setToolTip(0, f"{title} — página {page}" if page > 0 else title)
            parent.addChild(it)
            stack.append((lvl, it))
        self.tree.expandToDepth(0)
        self._update_empty()

    def toc(self):
        out = []

        def walk(item, lvl):
            for k in range(item.childCount()):
                ch = item.child(k)
                page, dest = ch.data(0, ROLE)
                e = [lvl, ch.text(0), page]
                if isinstance(dest, dict):
                    e.append(dest)
                out.append(e)
                walk(ch, lvl + 1)
        walk(self.tree.invisibleRootItem(), 1)
        return out

    def count(self):
        return len(self.toc())

    def _update_empty(self):
        has = self.tree.topLevelItemCount() > 0
        self.empty.setVisible(not has)
        for k in ("rename", "up", "down", "in", "out", "del"):
            self.buttons[k].setEnabled(has)

    # ---------------------------------------------------------------- acciones
    def _go(self, item, *_):
        page, _dest = item.data(0, ROLE)
        if page and page > 0:
            self.pageActivated.emit(page - 1)

    def _menu(self, pos):
        m = QMenu(self)
        for key, text in (("add", "Añadir marcador aquí (página actual)"), ("rename", "Cambiar nombre…"),
                          ("setpage", "Apuntar a la página actual"), (None, None), ("up", "Subir"),
                          ("down", "Bajar"), ("in", "Meter dentro del anterior"), ("out", "Sacar un nivel"),
                          (None, None), ("del", "Borrar")):
            if key is None:
                m.addSeparator()
            else:
                a = m.addAction(text)
                a.triggered.connect(lambda _=False, k=key: self.do(k))
                if key != "add" and self.tree.currentItem() is None:
                    a.setEnabled(False)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def do(self, key):
        it = self.tree.currentItem()
        root = self.tree.invisibleRootItem()
        if key == "add":
            page = self.current_page() + 1
            title, ok = QInputDialog.getText(self, "Nuevo marcador", "Nombre del marcador:", text=f"Página {page}")
            if not ok or not title.strip():
                return
            new = QTreeWidgetItem([title.strip()])
            new.setData(0, ROLE, (page, None))
            # se coloca en orden de página entre los hermanos del nivel superior (o tras el elegido)
            if it is not None:
                parent = it.parent() or root
                parent.insertChild(parent.indexOfChild(it) + 1, new)
            else:
                pos = root.childCount()
                for k in range(root.childCount()):
                    if root.child(k).data(0, ROLE)[0] > page:
                        pos = k
                        break
                root.insertChild(pos, new)
            self.tree.setCurrentItem(new)
        elif it is None:
            return
        elif key == "rename":
            title, ok = QInputDialog.getText(self, "Cambiar nombre", "Nombre del marcador:", text=it.text(0))
            if not ok or not title.strip():
                return
            it.setText(0, title.strip())
        elif key == "setpage":
            it.setData(0, ROLE, (self.current_page() + 1, None))
        elif key == "del":
            (it.parent() or root).removeChild(it)
        elif key in ("up", "down"):
            parent = it.parent() or root
            k = parent.indexOfChild(it)
            j = k - 1 if key == "up" else k + 1
            if not 0 <= j < parent.childCount():
                return
            exp = it.isExpanded()
            parent.takeChild(k)
            parent.insertChild(j, it)
            it.setExpanded(exp)
            self.tree.setCurrentItem(it)
        elif key == "in":
            parent = it.parent() or root
            k = parent.indexOfChild(it)
            if k == 0:
                return
            prev = parent.child(k - 1)
            parent.takeChild(k)
            prev.addChild(it)
            prev.setExpanded(True)
            self.tree.setCurrentItem(it)
        elif key == "out":
            parent = it.parent()
            if parent is None:
                return
            grand = parent.parent() or root
            parent.removeChild(it)
            grand.insertChild(grand.indexOfChild(parent) + 1, it)
            self.tree.setCurrentItem(it)
        self._update_empty()
        self.tocChanged.emit(self.toc())
