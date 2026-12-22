# -*- coding: utf-8 -*-
"""
Ventana con el texto leido de la pantalla (OCR).

Muestra el recorte arriba y el texto abajo, editable: la lectura automatica
confunde caracteres parecidos, asi que tiene que ser facil comparar y corregir.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .. import tema
from ..nucleo import ocr
from ..nucleo import pantalla as pant

ANCHO_VISOR = 520
ALTO_IMAGEN = 200

# Se guarda la referencia para que Python no destruya la ventana.
_abiertas: list["VentanaTexto"] = []


class VentanaTexto(QWidget):
    def __init__(self, ctx, imagen: QImage, lineas: list) -> None:  # noqa: ANN001
        super().__init__(None)
        self._ctx = ctx
        self._lineas = lineas
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        panel = QWidget(self)
        panel.setObjectName("panel")
        contenedor = QVBoxLayout(self)
        contenedor.setContentsMargins(0, 0, 0, 0)
        contenedor.addWidget(panel)
        caja = QVBoxLayout(panel)
        caja.setContentsMargins(*[tema.PADDING_VENTANA] * 4)
        caja.setSpacing(10)

        titulo = QLabel("Texto copiado", panel)
        titulo.setObjectName("titulo")
        caja.addWidget(titulo)
        nota = QLabel("Compará números y códigos con la imagen: "
                      "puede confundir 5 con S, 0 con O o Ø, y perder comas.", panel)
        nota.setObjectName("suave")
        nota.setWordWrap(True)
        caja.addWidget(nota)

        foto = QLabel(panel)
        foto.setAlignment(Qt.AlignCenter)
        foto.setPixmap(self._miniatura(imagen))
        caja.addWidget(foto)

        self._visor = QPlainTextEdit(panel)
        self._visor.setPlainText(ocr.en_texto(lineas))
        self._visor.setMinimumWidth(ANCHO_VISOR)
        self._visor.setFixedHeight(190)
        caja.addWidget(self._visor)

        botones = QHBoxLayout()
        botones.setSpacing(8)
        if ocr.parece_tabla(lineas):
            self._boton_tabla = QPushButton("Ver como tabla (Excel)", panel)
            self._boton_tabla.clicked.connect(self._como_tabla)
            botones.addWidget(self._boton_tabla)
        botones.addStretch(1)
        copiar = QPushButton("Copiar y cerrar", panel)
        copiar.setObjectName("principal")
        copiar.clicked.connect(self._copiar)
        botones.addWidget(copiar)
        cerrar = QPushButton("Cerrar", panel)
        cerrar.clicked.connect(self.close)
        botones.addWidget(cerrar)
        caja.addLayout(botones)

        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self.close)
        QShortcut(QKeySequence("Ctrl+Return"), self).activated.connect(self._copiar)
        self.adjustSize()

    def _miniatura(self, imagen: QImage) -> QPixmap:
        dpr = self.devicePixelRatioF()
        maximo = QSize(ANCHO_VISOR, ALTO_IMAGEN) * dpr
        px = QPixmap.fromImage(imagen)
        px.setDevicePixelRatio(1)
        if px.width() > maximo.width() or px.height() > maximo.height():
            px = px.scaled(maximo, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        px.setDevicePixelRatio(dpr)
        return px

    def _como_tabla(self) -> None:
        """Pasa a columnas y lo deja copiado, listo para pegar en Excel."""
        texto = ocr.en_tabla(self._lineas)
        self._visor.setPlainText(texto)
        self._ctx.copiar_texto(texto)
        self._ctx.avisar("Tabla copiada: pegala en Excel")
        self._boton_tabla.setEnabled(False)

    def _copiar(self) -> None:
        self._ctx.copiar_texto(self._visor.toPlainText())
        self._ctx.avisar("Copiado")
        self.close()

    def closeEvent(self, evento) -> None:  # noqa: N802, ANN001
        if self in _abiertas:
            _abiertas.remove(self)
        super().closeEvent(evento)

    @classmethod
    def abrir(cls, ctx, imagen: QImage, lineas: list) -> "VentanaTexto":  # noqa: ANN001
        ventana = cls(ctx, imagen, lineas)
        area = pant.pantalla_del_mouse().availableGeometry()
        ventana.move(area.center() - ventana.rect().center())
        _abiertas.append(ventana)
        ventana.show()
        ventana.raise_()
        ventana.activateWindow()
        return ventana
