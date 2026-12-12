# PDFácil (antes «Editor PDF»)

Programa de escritorio para Windows para ver y editar PDF, al estilo de Acrobat. Editor: Agencia Daga (no poner nombres de personas en la app).
Python 3.11 + PySide6 (Qt) + PyMuPDF; firma digital con pyHanko; OCR y corrector con los motores de Windows.
Toda la interfaz y los mensajes van en español.

## Comandos
- Ejecutar: `.venv\Scripts\python main.py [archivo.pdf]`
- Compilar el .exe: `.venv\Scripts\python build.py`. Genera las imágenes (`tools/generar_imagenes.py`),
  `dist\PDFacil\PDFacil.exe` y `dist\PDFacil-<versión>-instalador.exe`.
- Diagnóstico del .exe (OCR, firma con el certificado real, ortografía):
  `dist\PDFacil\PDFacil.exe --diagnostico salida.txt`. Es una app sin consola: escribe en el archivo.
- Pruebas (sin pantalla, `QT_QPA_PLATFORM=offscreen`; usa `PYTHONIOENCODING=utf-8` para ver la salida):
  - `tests\prueba_auto.py <carpeta>`: anotaciones, editar texto, formularios, páginas, deshacer, OCR,
    guardar, comprimir y contraseña. Debe terminar con `TODO OK`.
  - `tests\prueba_herramientas.py <carpeta>`: lo de la 1.5 (marcadores, marca de agua, pie y Bates, ocultar datos,
    limpieza, recortar, fondo, sellos, vínculos, medir, propiedades, adjuntos, comparar). Usa un .ini temporal para
    no tocar los ajustes reales. Debe terminar con `TODO OK`.
  - `tests\prueba_ortografia.py <carpeta>`: revisión y corrección ortográfica.
  - `tests\prueba_actualizacion.py`: botón «Buscar actualizaciones» contra GitHub; los avisos deben salir en el hilo principal.
  - `tests\prueba_firma.py <muestra.pdf> <carpeta>`: firma desde la interfaz con el certificado real de
    la FNMT; necesita internet. Los PDF firmados llevan el nombre y el DNI del usuario: escríbelos en el
    scratchpad, bórralos después y no muestres el DNI en la salida.
  - Las capturas en modo offscreen salen sin letras (cuadraditos): es normal. Para ver la interfaz real,
    abre la ventana y usa `grab()`.

## Versión
`editor_pdf/__init__.py` (`__version__`, `__publisher__`, `GITHUB_REPO`). Sube la versión con cada cambio que se
entregue: se muestra en Ayuda > Acerca de y `build.py` la copia a las propiedades del .exe.
Historial en `NOVEDADES.md`.

## Estructura (`editor_pdf/`)
- `document.py`: `PdfDoc`, el PDF en memoria (se abre desde bytes para no bloquear el archivo).
  Deshacer y rehacer por instantáneas (`with pdf.change(): ...`), guardado y operaciones con páginas.
- `view.py`: `PageView`, el visor continuo, con todas las herramientas (`T.*`) y `replace_word`.
- `main_window.py`: menús, barras, abrir y guardar, páginas, OCR, conversión, firma digital y verificación.
- `thumbs.py` (miniaturas), `forms.py` (formularios), `dialogs.py`, `icon.py`.
- `pdftools.py`: operaciones sin interfaz (marca de agua, encabezado y pie, Bates, ocultar datos, limpieza, recortar,
  fondo, sellos, comparar, propiedades). `put_text` escribe en coordenadas de pantalla (sirve en páginas giradas).
- `tool_dialogs.py` (sus diálogos), `bookmarks.py` (panel de marcadores) y `speech.py` (voz de Windows, SAPI por COM).
- `office.py`: PDF a Word (python-docx) y tablas a Excel (openpyxl) con `find_tables` de PyMuPDF. El texto de
  las celdas se lee por su recuadro (`get_text(clip=…)`): `Table.extract()` desordena las letras en PDF de Word.
  «12,500» se lee como 12,5 (coma decimal) salvo que sea claramente inglés (1,234.56).
- `ocr.py`: OCR de Windows (winrt) que añade una capa de texto invisible.
- `wincert.py`: certificados del almacén de Windows y firma con CNG (ctypes). La clave no sale de Windows.
- `signing.py`: firma PAdES (pyHanko) y verificación.
- `spell.py` (COM ISpellChecker, con comtypes) y `spell_ui.py` (subrayado al escribir y revisión del documento).
- `theme.py` (paletas claro/oscuro, QSS, barra de título y traducción de Qt al español) e `icons.py` (iconos SVG).
- `settings_dialog.py` (Ajustes y valores por defecto), `fileassoc.py` (registro .pdf en HKCU) y `updater.py`.

## Trampas conocidas (no las repitas)
- **PyMuPDF se cuelga** si usas una anotación cuya página ya se ha liberado:
  `doc[i].load_annot(x).rect` en una sola expresión rompe. Guarda antes la página: `pg = doc[i]; a = pg.load_annot(x)`.
- **Coordenadas:** las anotaciones, `get_text` y `search_for` usan coordenadas de la página *sin girar*.
  Visor → página: `÷ zoom × page.derotation_matrix`. Página → visor: `× page.rotation_matrix`.
  pyHanko usa coordenadas PDF con el origen abajo: `rect × page.transformation_matrix`.
- Las anotaciones de tinta y de línea no se mueven con `set_rect`: se recrean desplazadas (`_move_annot`).
- **Redacción parcial de una línea:** con fuentes que incrusta PyMuPDF (texto de «Editar texto», del OCR o de
  PDF creados con PyMuPDF), MuPDF calcula mal el hueco y corre el resto de la línea. Con PDF normales
  (Word, Qt) no pasa. `replace_word` lo detecta y vuelve a escribir esas palabras en su posición original.
- **asn1crypto + pyHanko:** pyHanko registra `qc_statements` en `ExtensionId._map`, pero no en el índice
  inverso. Si antes se han leído certificados, la validación de certificados cualificados (FNMT) falla.
  `signing.py` reconstruye `_reverse_map` al importarse: no lo quites.
- Un PDF firmado no se puede reescribir con PyMuPDF sin romper la firma. Si se guarda sin cambios se copia
  `pdf.source_bytes`, y con cambios se avisa antes. La firma se hace siempre sobre un archivo nuevo.
- La fuente Helvetica básica pierde el «€»: para texto nuevo usa Arial (`pick_font`); `subset_fonts()` al guardar.
- **Cuadraditos al editar un PDF ya guardado:** `subset_fonts()` deja la fuente «Earial» solo con las letras usadas; si
  se vuelve a insertar texto con ese mismo `fontname`, PyMuPDF reutiliza la fuente recortada. Usa siempre
  `free_fontname(page, nombre)` al insertar texto con `fontfile`.
- `fullcopy_page(i, i+1)` falla en la última página: usa `-1`.
- **Guiones perdidos al copiar:** al incrustar Arial (y Times, Courier…) MuPDF apunta el espacio a U+00A0 y el guion a
  U+00AD en la tabla ToUnicode. Inserta siempre texto con `document.insert_text(page, …)`, que lo corrige
  (`fix_tounicode`); el OCR también lo corrige. Los PDF editados con versiones anteriores siguen igual.
- **Vínculos:** `insert_link` usa coordenadas sin girar y `get_links` las devuelve como se ven (giradas). Un vínculo
  nuevo no aparece en `get_links()` mientras quede alguna referencia viva a esa página (`reload_page` falla si hay
  varias): no guardes objetos Page. Un vínculo de página necesita `to`.
- `add_stamp_annot` admite una imagen PNG (los sellos propios); se gira la imagen según la página.
- **Hilos de Qt:** nunca crees ventanas o avisos fuera del hilo principal. Una señal de un QThread conectada a una
  función suelta se ejecuta en ese hilo (así se colgaba la 1.3.1): recibe el resultado en un QObject del hilo principal.
- Actualizaciones: la comprobación va en un hilo de Python daemon y el resultado llega por una señal a un QObject
  del hilo principal (`updater._Receiver`). Con un QThread, cerrar mientras buscaba hacía que Windows matara el
  proceso con 0xC0000409 (arreglado en 1.4.3).
- Las conexiones HTTPS van con `truststore` (certificados de Windows); con el `ssl` de Python fallaba la cadena de GitHub.
- En Git Bash, los heredocs largos con comillas fallan a veces («unexpected EOF»): escribe el script en un
  archivo y ejecútalo.

## Publicación y actualizaciones
- Repositorio público: https://github.com/yourfree343-tech/pdfacil (cuenta `yourfree343-tech`; antes se llamaba
  `editor-pdf` y GitHub redirige esa dirección, que es la que consultan las versiones 1.3.x).
- Nombres internos que NO hay que cambiar (para no romper actualizaciones ni ajustes): el AppId del instalador,
  `QSettings("EditorPDF", "EditorPDF")`, el ProgId `EditorPDF.Document` y `Software\EditorPDF\Capabilities`.
- Instalador: Inno Setup (`installer/PDFacil.iss`, en UTF-8 con BOM), por usuario y sin administrador; lo genera `build.py`.
  En modo silencioso vuelve a abrir el programa (lo usan las actualizaciones).
- Actualización automática (`updater.py`): consulta `releases/latest` de GitHub, descarga el adjunto
  `*instalador.exe` y lo ejecuta con `/SILENT`. Solo funciona en el .exe instalado; desde el código abre la página.
- Para publicar: subir la versión, añadir la sección en `NOVEDADES.md` (su texto sale como «Novedades»),
  ejecutar `build.py`, hacer commit y push, y después `publicar.py`.
- Los commits se firman como «Agencia Daga» con el correo noreply de GitHub (configuración local del repo).
  No publiques datos personales del usuario (nombre, DNI, correo).

## Entorno
- Venv con Python 3.11 (`py -3.11`); el Python del sistema es el 3.14.
- El OCR y el corrector usan el idioma es-ES instalado en Windows.
- Sello de tiempo por defecto: `http://timestamp.digicert.com`. Para la LTV se consulta el OCSP de la FNMT.
