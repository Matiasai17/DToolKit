# -*- coding: utf-8 -*-
"""
EDITOR DE ANOTACIONES.

  Lienzo -> muestra la imagen y dibuja las marcas encima
  Editor -> la ventana: botones, colores, grosor, copiar y guardar

Las marcas se guardan en una lista y la imagen final se arma redibujandolas en
orden. Por eso deshacer es, simplemente, sacar la ultima de la lista.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetricsF, QIcon, QImage, QKeySequence, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF, QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QToolButton,
    QVBoxLayout, QWidget,
)

from .. import APP_NOMBRE, tema
from ..nucleo import pantalla as pant
from ..nucleo.iconos import icono

# (tipo, icono, nombre, tecla)
TIPOS = [
    ("flecha", "flecha.svg", "Flecha", "F"),
    ("recuadro", "recuadro.svg", "Recuadro", "R"),
    ("numero", "numero.svg", "Número", "N"),
    ("texto", "letra.svg", "Texto", "T"),
    ("pixelar", "pixelar.svg", "Tapar información", "P"),
]

# Se guarda la referencia para que Python no destruya la ventana.
_abiertos: list["Editor"] = []


@dataclass
class Marca:
    """Una anotacion. Las coordenadas son pixeles de la imagen."""

    tipo: str
    inicio: QPointF
    fin: QPointF
    color: str
    nivel: int             # 0 fino, 1 mediano, 2 grueso
    texto: str = ""


# ---------------------------------------------------------------------------
# Dibujo de las marcas
# ---------------------------------------------------------------------------
def _contraste(color: str) -> QColor:
    """Blanco o negro, lo que mejor se lea junto a ese color."""
    c = QColor(color)
    luz = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
    return QColor("#111111" if luz > 160 else "#FFFFFF")


def _fuente(nivel: int, escala: float) -> QFont:
    f = QFont(tema.FUENTE)
    f.setPixelSize(max(1, round(tema.LETRAS_ANOTAR[nivel] * escala)))
    f.setWeight(QFont.DemiBold)
    return f


def _pixelar(imagen: QImage, zona: QRect, escala: float) -> None:
    """Reemplaza la zona por cuadrados de color promedio (no se puede revertir)."""
    zona = zona.intersected(imagen.rect())
    if zona.width() < 2 or zona.height() < 2:
        return
    # Cuadrados grandes tambien en zonas chicas: con cuadraditos se adivina.
    lado = max(tema.LADO_PIXELADO * escala, min(zona.width(), zona.height()) / 4)
    chica = imagen.copy(zona).scaled(
        max(1, round(zona.width() / lado)), max(1, round(zona.height() / lado)),
        Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    p = QPainter(imagen)
    p.setCompositionMode(QPainter.CompositionMode_Source)
    p.drawImage(zona, chica)          # sin suavizado: quedan los cuadrados
    p.end()


def dibujar(imagen: QImage, marca: Marca, escala: float) -> None:
    """Dibuja una marca sobre la imagen. `escala` es el zoom de Windows (1.25...)."""
    zona = QRectF(marca.inicio, marca.fin).normalized()
    if marca.tipo == "pixelar":
        _pixelar(imagen, zona.toAlignedRect(), escala)
        return

    ancho = tema.GROSORES_ANOTAR[marca.nivel] * escala
    color = QColor(marca.color)
    p = QPainter(imagen)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing, True)

    if marca.tipo == "recuadro":
        lapiz = QPen(color, ancho)
        lapiz.setJoinStyle(Qt.MiterJoin)
        p.setPen(lapiz)
        p.drawRect(zona)

    elif marca.tipo == "flecha":
        dx, dy = marca.fin.x() - marca.inicio.x(), marca.fin.y() - marca.inicio.y()
        largo = math.hypot(dx, dy)
        if largo > 0:
            ux, uy = dx / largo, dy / largo
            punta = min(ancho * 3 + 8 * escala, largo)
            base = QPointF(marca.fin.x() - ux * punta, marca.fin.y() - uy * punta)
            medio = punta * 0.48
            p.setPen(QPen(color, ancho, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(marca.inicio, base)
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawPolygon(QPolygonF([
                marca.fin,
                QPointF(base.x() - uy * medio, base.y() + ux * medio),
                QPointF(base.x() + uy * medio, base.y() - ux * medio),
            ]))

    elif marca.tipo == "numero":
        fuente = _fuente(marca.nivel, escala)
        radio = fuente.pixelSize() * (0.85 if len(marca.texto) < 3 else 1.1)
        p.setPen(QPen(_contraste(marca.color), 1.5 * escala))
        p.setBrush(color)
        p.drawEllipse(marca.fin, radio, radio)
        p.setFont(fuente)
        p.drawText(QRectF(marca.fin.x() - radio, marca.fin.y() - radio, 2 * radio, 2 * radio),
                   Qt.AlignCenter, marca.texto)

    elif marca.tipo == "texto":
        fuente = _fuente(marca.nivel, escala)
        camino = QPainterPath()
        camino.addText(marca.inicio.x(),
                       marca.inicio.y() + QFontMetricsF(fuente).ascent(), fuente, marca.texto)
        # Contorno para que se lea sobre cualquier fondo.
        borde = QPen(_contraste(marca.color), 3 * escala)
        borde.setJoinStyle(Qt.RoundJoin)
        p.strokePath(camino, borde)
        p.fillPath(camino, color)
    p.end()


# ---------------------------------------------------------------------------
# El lienzo
# ---------------------------------------------------------------------------
class Lienzo(QWidget):
    cambio = Signal()

    def __init__(self, imagen: QImage) -> None:
        super().__init__()
        self.escala = imagen.devicePixelRatio()
        self._base = imagen.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        self._base.setDevicePixelRatio(1)
        self._armada = self._base.copy()
        self.marcas: list[Marca] = []
        self._deshechas: list[Marca] = []
        self._actual: Marca | None = None
        self.tipo = "flecha"
        self.color = tema.COLORES_ANOTAR[0]
        self.nivel = 1
        self.setCursor(Qt.CrossCursor)
        self.setMinimumSize(240, 160)

        self._entrada = QLineEdit(self)
        self._entrada.setPlaceholderText("Escribí y Enter")
        self._entrada.hide()
        self._entrada.editingFinished.connect(self.confirmar_texto)
        self._lugar_texto = QPointF()

    # ------------------------------------------------------------ coordenadas
    def _marco(self) -> QRectF:
        """Donde se ve la imagen: centrada, entera y sin agrandarla."""
        ancho, alto = self._base.width() / self.escala, self._base.height() / self.escala
        f = min(1.0, self.width() / ancho, self.height() / alto)
        ancho, alto = ancho * f, alto * f
        return QRectF(round((self.width() - ancho) / 2), round((self.height() - alto) / 2),
                      ancho, alto)

    def _a_imagen(self, punto: QPointF) -> QPointF:
        m = self._marco()
        x = (punto.x() - m.x()) / m.width() * self._base.width()
        y = (punto.y() - m.y()) / m.height() * self._base.height()
        return QPointF(min(max(x, 0), self._base.width()), min(max(y, 0), self._base.height()))

    # ----------------------------------------------------------------- estado
    def _rearmar(self) -> None:
        self._armada = self._base.copy()
        for marca in self.marcas:
            dibujar(self._armada, marca, self.escala)
        self.update()
        self.cambio.emit()

    def _agregar(self, marca: Marca) -> None:
        self.marcas.append(marca)
        self._deshechas.clear()
        dibujar(self._armada, marca, self.escala)
        self.update()
        self.cambio.emit()

    def deshacer(self) -> None:
        if self.marcas:
            self._deshechas.append(self.marcas.pop())
            self._rearmar()

    def rehacer(self) -> None:
        if self._deshechas:
            self.marcas.append(self._deshechas.pop())
            self._rearmar()

    def resultado(self) -> QPixmap:
        self.confirmar_texto()
        px = QPixmap.fromImage(self._armada)
        px.setDevicePixelRatio(self.escala)
        return px

    # ------------------------------------------------------------------ texto
    @property
    def escribiendo(self) -> bool:
        return self._entrada.isVisible()

    def _pedir_texto(self, punto: QPointF) -> None:
        self._lugar_texto = self._a_imagen(punto)
        self._entrada.clear()
        self._entrada.setFixedWidth(220)
        self._entrada.adjustSize()
        x = min(round(punto.x()), self.width() - self._entrada.width())
        y = min(round(punto.y()), self.height() - self._entrada.height())
        self._entrada.move(max(0, x), max(0, y))
        self._entrada.show()
        self._entrada.setFocus()

    def confirmar_texto(self) -> None:
        if not self.escribiendo:
            return
        texto = self._entrada.text().strip()
        self._entrada.hide()
        if texto:
            self._agregar(Marca("texto", self._lugar_texto, self._lugar_texto,
                                self.color, self.nivel, texto))

    def cancelar_texto(self) -> None:
        self._entrada.clear()
        self._entrada.hide()

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, e) -> None:  # noqa: N802, ANN001
        if e.button() != Qt.LeftButton:
            return
        if self.escribiendo:           # un click afuera termina el texto
            self.confirmar_texto()
            return
        if self.tipo == "texto":
            self._pedir_texto(e.position())
            return
        punto = self._a_imagen(e.position())
        numero = 1 + sum(m.tipo == "numero" for m in self.marcas)
        self._actual = Marca(self.tipo, punto, punto, self.color, self.nivel,
                             str(numero) if self.tipo == "numero" else "")
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802, ANN001
        if self._actual is None:
            return
        punto = self._a_imagen(e.position())
        if self._actual.tipo == "flecha" and e.modifiers() & Qt.ShiftModifier:
            punto = enderezar(self._actual.inicio, punto)
        self._actual.fin = punto
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802, ANN001
        if e.button() != Qt.LeftButton or self._actual is None:
            return
        marca, self._actual = self._actual, None
        recorrido = marca.fin - marca.inicio
        # Un click sin arrastrar solo vale para los numeros.
        if marca.tipo == "numero" or math.hypot(recorrido.x(), recorrido.y()) >= 4:
            self._agregar(marca)
        self.update()

    # ----------------------------------------------------------------- dibujo
    def paintEvent(self, evento) -> None:  # noqa: N802, ANN001
        imagen = self._armada
        if self._actual is not None:
            imagen = imagen.copy()
            dibujar(imagen, self._actual, self.escala)
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawImage(self._marco(), imagen, QRectF(imagen.rect()))
        p.end()


def enderezar(desde: QPointF, hasta: QPointF) -> QPointF:
    """Lleva la linea al multiplo de 45 grados mas cercano (tecla Shift)."""
    dx, dy = hasta.x() - desde.x(), hasta.y() - desde.y()
    angulo = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
    # Se proyecta sobre esa direccion para que la punta siga al mouse.
    largo = dx * math.cos(angulo) + dy * math.sin(angulo)
    return QPointF(desde.x() + largo * math.cos(angulo), desde.y() + largo * math.sin(angulo))


# ---------------------------------------------------------------------------
# La ventana
# ---------------------------------------------------------------------------
def _muestra(color: str) -> QIcon:
    """Redondel de color para los botones de la paleta."""
    px = QPixmap(40, 40)
    px.setDevicePixelRatio(2)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(QColor("#66FFFFFF"), 1))
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(2, 2, 16, 16))
    p.end()
    return QIcon(px)


def _linea(grosor: int) -> QIcon:
    px = QPixmap(40, 40)
    px.setDevicePixelRatio(2)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(QColor(tema.COLOR_ICONO), grosor, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(5, 10), QPointF(15, 10))
    p.end()
    return QIcon(px)


class Editor(QWidget):
    def __init__(self, ctx, imagen: QImage) -> None:  # noqa: ANN001
        super().__init__(None)
        self._ctx = ctx
        self._entregada = True      # False = hay marcas sin copiar ni guardar
        self.setObjectName("editor")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowTitle(f"Anotar captura - {APP_NOMBRE}")

        self.lienzo = Lienzo(imagen)
        self.lienzo.cambio.connect(self._al_cambiar)

        barra = QHBoxLayout()
        barra.setSpacing(2)
        self._grupo_tipos = self._grupo(barra, [
            (icono(svg), f"{nombre}  ({tecla})", lambda t=tipo: self._elegir("tipo", t))
            for tipo, svg, nombre, tecla in TIPOS])
        for i, (_, _, _, tecla) in enumerate(TIPOS):
            self._atajo(tecla, self._grupo_tipos.button(i).click)
        self._separador(barra)
        self._grupo_colores = self._grupo(barra, [
            (_muestra(c), "Color", lambda c=c: self._elegir("color", c))
            for c in tema.COLORES_ANOTAR])
        self._separador(barra)
        self._grupo_niveles = self._grupo(barra, [
            (_linea(g), nombre, lambda n=n: self._elegir("nivel", n))
            for n, (g, nombre) in enumerate(zip(tema.GROSORES_ANOTAR,
                                                ("Chico", "Mediano", "Grande")))])
        self._grupo_niveles.button(1).setChecked(True)
        self._separador(barra)
        self._boton_deshacer = self._boton(icono("deshacer.svg"), "Deshacer  (Ctrl+Z)")
        self._boton_deshacer.clicked.connect(self.lienzo.deshacer)
        self._boton_deshacer.setEnabled(False)
        barra.addWidget(self._boton_deshacer)
        barra.addSpacing(16)
        barra.addStretch(1)
        guardar = QPushButton("Guardar", self)
        guardar.setToolTip("Copia y guarda el PNG en la carpeta de capturas  (Ctrl+S)")
        guardar.clicked.connect(self._guardar)
        copiar = QPushButton("Copiar", self)
        copiar.setObjectName("principal")
        copiar.setToolTip("Copia la imagen y cierra  (Ctrl+C)")
        copiar.clicked.connect(self._copiar)
        for b in (guardar, copiar):
            b.setFocusPolicy(Qt.NoFocus)
            barra.addWidget(b)
            barra.addSpacing(6)

        caja = QVBoxLayout(self)
        caja.setContentsMargins(12, 8, 12, 12)
        caja.setSpacing(8)
        caja.addLayout(barra)
        caja.addWidget(self.lienzo, 1)

        self._atajo("Ctrl+Z", self.lienzo.deshacer)
        self._atajo("Ctrl+Y", self.lienzo.rehacer)
        self._atajo("Ctrl+C", self._copiar)
        self._atajo("Ctrl+S", self._guardar)
        # Esc funciona siempre, incluso mientras se escribe.
        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self._escape)

    # ----------------------------------------------------------- construccion
    def _boton(self, ico: QIcon, pista: str) -> QToolButton:
        b = QToolButton(self)
        b.setObjectName("herramienta")
        b.setIcon(ico)
        b.setIconSize(QSize(tema.TAMANO_ICONO, tema.TAMANO_ICONO))
        b.setFixedSize(tema.TAMANO_BOTON, tema.TAMANO_BOTON)
        b.setFocusPolicy(Qt.NoFocus)
        b.setToolTip(pista)
        return b

    def _grupo(self, barra: QHBoxLayout, opciones: list) -> QButtonGroup:
        """Botones de los que solo uno puede estar marcado."""
        grupo = QButtonGroup(self)
        for i, (ico, pista, accion) in enumerate(opciones):
            b = self._boton(ico, pista)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _=False, a=accion: a())
            grupo.addButton(b, i)
            barra.addWidget(b)
        return grupo

    def _separador(self, barra: QHBoxLayout) -> None:
        s = QFrame(self)
        s.setObjectName("separador")
        s.setFixedSize(tema.ANCHO_SEPARADOR, tema.TAMANO_BOTON - 12)
        barra.addSpacing(6)
        barra.addWidget(s)
        barra.addSpacing(6)

    def _atajo(self, tecla: str, accion) -> None:  # noqa: ANN001
        """Atajo que no molesta mientras se esta escribiendo un texto."""
        atajo = QShortcut(QKeySequence(tecla), self.lienzo)
        atajo.setContext(Qt.WindowShortcut)
        atajo.activated.connect(lambda: None if self.lienzo.escribiendo else accion())

    # --------------------------------------------------------------- acciones
    def _elegir(self, que: str, valor) -> None:  # noqa: ANN001
        self.lienzo.confirmar_texto()
        setattr(self.lienzo, que, valor)

    def _al_cambiar(self) -> None:
        self._entregada = not self.lienzo.marcas
        self._boton_deshacer.setEnabled(bool(self.lienzo.marcas))

    def _copiar(self) -> None:
        self._ctx.copiar_imagen(self.lienzo.resultado())
        self._entregada = True
        self._ctx.avisar("Copiado")
        self.close()

    def _guardar(self) -> None:
        imagen = self.lienzo.resultado()
        self._ctx.copiar_imagen(imagen)
        if self._ctx.guardar_png(imagen, "Anotada") is None:
            # La ventana queda abierta: no se pierde el trabajo.
            self._ctx.avisar("Copiado, pero no se pudo guardar")
            return
        self._entregada = True
        self._ctx.avisar("Copiado y guardado")
        self.close()

    def _escape(self) -> None:
        if self.lienzo.escribiendo:
            self.lienzo.cancelar_texto()
        else:
            self.close()

    def closeEvent(self, evento) -> None:  # noqa: N802, ANN001
        self.lienzo.confirmar_texto()
        if not self._entregada:
            caja = QMessageBox(self)
            caja.setWindowTitle(APP_NOMBRE)
            caja.setText("¿Cerrar sin copiar las anotaciones?")
            descartar = caja.addButton("Cerrar igual", QMessageBox.DestructiveRole)
            seguir = caja.addButton("Seguir editando", QMessageBox.RejectRole)
            caja.setDefaultButton(seguir)
            caja.exec()
            if caja.clickedButton() is not descartar:
                evento.ignore()
                return
        if self in _abiertos:
            _abiertos.remove(self)
        super().closeEvent(evento)

    @classmethod
    def abrir(cls, ctx, imagen: QImage) -> "Editor":  # noqa: ANN001
        editor = cls(ctx, imagen)
        area = pant.pantalla_del_mouse().availableGeometry()
        dpr = imagen.devicePixelRatio()
        minimo = editor.minimumSizeHint()
        ancho = max(minimo.width(), min(round(imagen.width() / dpr) + 24, area.width() * 9 // 10))
        alto = max(420, min(round(imagen.height() / dpr) + 72, area.height() * 85 // 100))
        editor.resize(ancho, alto)
        editor.move(area.center().x() - ancho // 2, area.center().y() - alto // 2)
        _abiertos.append(editor)
        editor.show()
        editor.raise_()
        editor.activateWindow()
        editor.lienzo.setFocus()
        return editor
