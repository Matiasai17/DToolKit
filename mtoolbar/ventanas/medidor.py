# -*- coding: utf-8 -*-
"""
REGLA DE PANTALLA: mide sobre una foto del monitor donde esta el mouse.

  - Distancia: arrastrar.  Con Shift, la linea va derecha o a 45 grados.
  - Angulo: tres clicks (el vertice y un punto sobre cada lado).
  - Escala: se marca algo cuya medida se conoce, se escribe cuantos mm son y
    desde ahi todas las medidas salen en mm.
  - Click derecho o Ctrl+Z borra la ultima.  Ctrl+C copia las medidas.  Esc sale.

La escala NO se recuerda entre usos a proposito: depende del zoom con que se
este viendo el plano, y una escala vieja daria medidas mal sin que se note.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetricsF, QKeySequence, QPainter, QPen, QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from .. import tema
from ..nucleo import pantalla as pant
from ..nucleo.iconos import icono
from .editor import enderezar

_abierto: "Medidor | None" = None


# ---------------------------------------------------------------------------
# Cuentas
# ---------------------------------------------------------------------------
@dataclass
class Medida:
    """2 puntos = distancia; 3 puntos = angulo (el primero es el vertice)."""

    puntos: list[QPointF]

    @property
    def es_angulo(self) -> bool:
        return len(self.puntos) == 3


def largo(a: QPointF, b: QPointF) -> float:
    return math.hypot(b.x() - a.x(), b.y() - a.y())


def angulo(vertice: QPointF, a: QPointF, b: QPointF) -> float:
    """Angulo entre los dos lados, de 0 a 180 grados."""
    u = math.atan2(a.y() - vertice.y(), a.x() - vertice.x())
    v = math.atan2(b.y() - vertice.y(), b.x() - vertice.x())
    g = abs(math.degrees(u - v)) % 360
    return 360 - g if g > 180 else g


def inclinacion(a: QPointF, b: QPointF) -> float:
    """Inclinacion respecto de la horizontal, de 0 a 90 grados."""
    return math.degrees(math.atan2(abs(b.y() - a.y()), abs(b.x() - a.x())))


def leer_numero(texto: str) -> float | None:
    """Acepta coma o punto decimal. None si no es un numero mayor que cero."""
    try:
        valor = float(texto.strip().lower().removesuffix("mm").strip().replace(",", "."))
    except ValueError:
        return None
    return valor if math.isfinite(valor) and valor > 0 else None


def coma(valor: float, decimales: int) -> str:
    return f"{valor:.{decimales}f}".replace(".", ",")


# ---------------------------------------------------------------------------
# La ventana
# ---------------------------------------------------------------------------
class Medidor(QWidget):
    def __init__(self, ctx, foto: pant.PantallaCongelada) -> None:  # noqa: ANN001
        super().__init__(None)
        self._ctx = ctx
        self._foto = foto
        self._medidas: list[Medida] = []
        self._puntos: list[QPointF] = []       # la medida que se esta haciendo
        self._mouse = QPointF()
        self._modo = "distancia"
        self._mm_por_px: float | None = None
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                            | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setGeometry(foto.geometria)
        self._armar_panel()
        for tecla, accion in (("Ctrl+Z", self._borrar_ultima), ("Ctrl+C", self._copiar),
                              ("Escape", self._escape)):
            QShortcut(QKeySequence(tecla), self).activated.connect(accion)

    # ------------------------------------------------------------------ panel
    def _armar_panel(self) -> None:
        self._panel = QWidget(self)
        self._panel.setObjectName("panel")
        self._panel.setAttribute(Qt.WA_StyledBackground, True)
        self._panel.setCursor(Qt.ArrowCursor)
        columna = QVBoxLayout(self._panel)
        columna.setContentsMargins(12, 8, 12, 10)
        columna.setSpacing(6)
        fila = QHBoxLayout()
        fila.setSpacing(4)
        grupo = QButtonGroup(self)
        for modo, svg, pista in (("distancia", "distancia.svg", "Medir una distancia"),
                                 ("angulo", "angulo.svg", "Medir un ángulo")):
            b = QToolButton(self._panel)
            b.setObjectName("herramienta")
            b.setIcon(icono(svg))
            b.setIconSize(QSize(tema.TAMANO_ICONO, tema.TAMANO_ICONO))
            b.setFixedSize(tema.TAMANO_BOTON, tema.TAMANO_BOTON)
            b.setCheckable(True)
            b.setChecked(modo == self._modo)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(pista)
            b.clicked.connect(lambda _=False, m=modo: self._cambiar_modo(m))
            grupo.addButton(b)
            fila.addWidget(b)
        fila.addSpacing(8)
        fila.addWidget(QLabel("La última línea mide", self._panel))
        self._entrada = QLineEdit(self._panel)
        self._entrada.setFixedWidth(84)
        self._entrada.setFocusPolicy(Qt.ClickFocus)
        self._entrada.returnPressed.connect(self._fijar_escala)
        fila.addWidget(self._entrada)
        fila.addWidget(QLabel("mm", self._panel))
        for texto, accion, nombre in (("Fijar escala", self._fijar_escala, "principal"),
                                      ("Copiar", self._copiar, ""), ("Cerrar", self.close, "")):
            b = QPushButton(texto, self._panel)
            b.setObjectName(nombre)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(accion)
            fila.addSpacing(4)
            fila.addWidget(b)
        columna.addLayout(fila)
        self._ayuda = QLabel(self._panel)
        self._ayuda.setObjectName("suave")
        columna.addWidget(self._ayuda)
        self._actualizar_ayuda()

    def _ubicar_panel(self) -> None:
        self._panel.adjustSize()
        self._panel.move((self.width() - self._panel.width()) // 2, 16)

    def _actualizar_ayuda(self) -> None:
        if self._modo == "angulo":
            paso = ("Click en el vértice", "Click sobre un lado",
                    "Click sobre el otro lado")[len(self._puntos)]
        else:
            paso = "Arrastrá para medir (Shift: línea recta)"
        if self._mm_por_px is None:
            escala = "En píxeles: para tener mm, medí algo conocido y escribí cuánto es"
        else:
            escala = f"Escala: 1 px = {coma(self._mm_por_px, 4)} mm, válida para este zoom"
        self._ayuda.setText(f"{paso}   ·   Click derecho: borrar   ·   {escala}")
        self._ubicar_panel()

    # --------------------------------------------------------------- acciones
    def _cambiar_modo(self, modo: str) -> None:
        self._modo = modo
        self._puntos = []
        self._actualizar_ayuda()
        self.update()

    def _fijar_escala(self) -> None:
        mm = leer_numero(self._entrada.text())
        lineas = [m for m in self._medidas if not m.es_angulo]
        if not lineas:
            self._ctx.avisar("Primero marcá una línea de medida conocida")
            return
        if mm is None:
            self._ctx.avisar("Escribí cuántos milímetros mide la última línea")
            self._entrada.setFocus()
            return
        self._mm_por_px = mm / self._pixeles(lineas[-1])
        self._entrada.clear()
        self.setFocus()
        self._actualizar_ayuda()
        self.update()

    def _borrar_ultima(self) -> None:
        if self._puntos:
            self._puntos = []
        elif self._medidas:
            self._medidas.pop()
        self._actualizar_ayuda()
        self.update()

    def _copiar(self) -> None:
        if not self._medidas:
            self._ctx.avisar("Todavía no hay medidas")
            return
        self._ctx.copiar_texto("\n".join(self._texto(m) for m in self._medidas))
        self._ctx.avisar("Medidas copiadas")

    def _escape(self) -> None:
        if self._puntos:
            self._borrar_ultima()
        else:
            self.close()

    # ---------------------------------------------------------------- medidas
    def _pixeles(self, m: Medida) -> float:
        """Largo en pixeles reales del monitor."""
        return largo(*m.puntos) * self._foto.dpr

    def _texto(self, m: Medida) -> str:
        if m.es_angulo:
            return f"{coma(angulo(*m.puntos), 1)}°"
        px = self._pixeles(m)
        grados = f"{coma(inclinacion(*m.puntos), 1)}°"
        if self._mm_por_px is None:
            return f"{round(px)} px   {grados}"
        # Mostrar mas decimales que lo que vale un pixel seria mentir.
        decimales = min(3, max(0, math.ceil(-math.log10(self._mm_por_px))))
        return f"{coma(px * self._mm_por_px, decimales)} mm   {grados}"

    # ------------------------------------------------------------------ mouse
    def _punto(self, e) -> QPointF:  # noqa: ANN001
        punto = e.position()
        if self._puntos and e.modifiers() & Qt.ShiftModifier:
            punto = enderezar(self._puntos[0], punto)
        return punto

    def mousePressEvent(self, e) -> None:  # noqa: N802, ANN001
        self.setFocus()
        if e.button() == Qt.RightButton:
            self._borrar_ultima()
        elif e.button() == Qt.LeftButton:
            self._mouse = self._punto(e)
            if self._modo == "distancia":
                self._puntos = [self._mouse]
            elif not self._puntos or largo(self._puntos[0], self._mouse) >= 3:
                self._puntos.append(self._mouse)
                if len(self._puntos) == 3:
                    self._terminar()
                self._actualizar_ayuda()
            self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802, ANN001
        self._mouse = self._punto(e)
        self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802, ANN001
        if e.button() == Qt.LeftButton and self._modo == "distancia" and self._puntos:
            self._mouse = self._punto(e)
            if largo(self._puntos[0], self._mouse) >= 2:
                self._puntos.append(self._mouse)
                self._terminar()
            else:
                self._puntos = []
            self.update()

    def _terminar(self) -> None:
        self._medidas.append(Medida(self._puntos))
        self._puntos = []

    # ----------------------------------------------------------------- dibujo
    def paintEvent(self, evento) -> None:  # noqa: N802, ANN001
        p = QPainter(self)
        p.drawPixmap(self.rect(), self._foto.imagen)
        p.setRenderHint(QPainter.Antialiasing, True)
        for m in self._medidas:
            self._dibujar(p, m)
        if self._puntos:
            self._dibujar(p, Medida([*self._puntos, self._mouse]))
        if self.underMouse() and not self._panel.underMouse():
            self._dibujar_lupa(p)
        p.end()

    def _dibujar(self, p: QPainter, m: Medida) -> None:
        a = m.puntos[0]
        for color, extra in ((tema.COLOR_REGLA_CONTORNO, 2.0), (tema.COLOR_REGLA, 0.0)):
            p.setPen(QPen(QColor(color), tema.GROSOR_REGLA + extra))
            p.setBrush(Qt.NoBrush)
            for b in m.puntos[1:]:
                p.drawLine(a, b)
            if m.es_angulo:
                self._dibujar_arco(p, m)
            else:
                self._dibujar_topes(p, a, m.puntos[1])
        if m.es_angulo:
            lugar = a + QPointF(14, 14)
        else:
            lugar = (a + m.puntos[1]) / 2 + QPointF(12, 12)
        if len(m.puntos) == 2 and self._modo == "angulo" and m.puntos[1] is self._mouse:
            return                   # primer lado de un angulo: aun no hay valor
        self._cartel(p, lugar, self._texto(m))

    def _dibujar_topes(self, p: QPainter, a: QPointF, b: QPointF) -> None:
        d = largo(a, b)
        if d == 0:
            return
        n = QPointF(-(b.y() - a.y()) / d * 6, (b.x() - a.x()) / d * 6)
        p.drawLine(a - n, a + n)
        p.drawLine(b - n, b + n)

    def _dibujar_arco(self, p: QPainter, m: Medida) -> None:
        v, a, b = m.puntos
        # Qt mide los angulos al reves que la pantalla y en 1/16 de grado.
        ini = -math.degrees(math.atan2(a.y() - v.y(), a.x() - v.x()))
        fin = -math.degrees(math.atan2(b.y() - v.y(), b.x() - v.x()))
        giro = (fin - ini + 180) % 360 - 180
        r = min(34.0, largo(v, a), largo(v, b))
        p.drawArc(QRectF(v.x() - r, v.y() - r, 2 * r, 2 * r), round(ini * 16), round(giro * 16))

    def _cartel(self, p: QPainter, lugar: QPointF, texto: str) -> None:
        fuente = QFont(tema.FUENTE, tema.TAMANO_TEXTO)
        fuente.setWeight(QFont.DemiBold)
        medida = QFontMetricsF(fuente)
        ancho, alto = medida.horizontalAdvance(texto) + 18, medida.height() + 8
        x = min(max(lugar.x(), 4), self.width() - ancho - 4)
        y = min(max(lugar.y(), 4), self.height() - alto - 4)
        caja = QRectF(x, y, ancho, alto)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tema.COLOR_FONDO_AVISO))
        p.drawRoundedRect(caja, tema.RADIO_AVISO, tema.RADIO_AVISO)
        p.setFont(fuente)
        p.setPen(QColor(tema.COLOR_TEXTO_AVISO))
        p.drawText(caja, Qt.AlignCenter, texto)

    def _dibujar_lupa(self, p: QPainter) -> None:
        """Los pixeles alrededor del puntero, agrandados, para apuntar bien."""
        lado, dpr = tema.LADO_LUPA, self._foto.dpr
        n = lado // tema.AUMENTO_LUPA | 1             # impar: hay un pixel central
        cx, cy = math.floor(self._mouse.x() * dpr), math.floor(self._mouse.y() * dpr)
        x, y = self._mouse.x() + 28, self._mouse.y() - lado - 28
        if x + lado > self.width():
            x = self._mouse.x() - lado - 28
        if y < 0:
            y = self._mouse.y() + 44
        caja = QRectF(x, y, lado, lado)
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.fillRect(caja, QColor(tema.COLOR_FONDO_EDITOR))
        p.drawPixmap(caja, self._foto.imagen, QRectF(QRect(cx - n // 2, cy - n // 2, n, n)))
        celda = lado / n
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(tema.COLOR_REGLA), 1.5))
        p.drawRect(QRectF(x + n // 2 * celda, y + n // 2 * celda, celda, celda))
        p.setPen(QPen(QColor(tema.COLOR_FONDO_AVISO), 2))
        p.drawRect(caja)
        p.restore()

    # ---------------------------------------------------------------- ventana
    def leaveEvent(self, evento) -> None:  # noqa: N802, ANN001
        self.update()
        super().leaveEvent(evento)

    def closeEvent(self, evento) -> None:  # noqa: N802, ANN001
        global _abierto
        _abierto = None
        super().closeEvent(evento)

    @classmethod
    def abrir(cls, ctx) -> "Medidor | None":  # noqa: ANN001
        global _abierto
        if _abierto is not None:
            _abierto.close()
        foto = pant.congelar().pantalla_en(QCursor.pos())
        if foto is None:
            return None
        _abierto = cls(ctx, foto)
        _abierto.show()
        _abierto.raise_()
        _abierto.activateWindow()
        _abierto.setFocus()
        return _abierto
