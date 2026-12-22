# -*- coding: utf-8 -*-
"""
HERRAMIENTA 3: Copiar texto de la pantalla (OCR).

Se selecciona un area y el texto queda copiado. La ventana que aparece permite
compararlo con la imagen y corregirlo antes de pegarlo.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from ..nucleo import ocr, registro
from ..nucleo.herramienta import Herramienta, registrar


@registrar
class CopiarTexto(Herramienta):
    id = "texto"
    nombre = "Copiar texto de la pantalla"
    icono = "texto.svg"
    atajo_local = "3"
    orden = 30

    def ejecutar(self, ctx) -> None:  # noqa: ANN001
        recorte = ctx.seleccionar_area()
        if recorte is not None:
            self._leer(ctx, recorte.toImage())

    def acciones_extra(self, ctx) -> list:  # noqa: ANN001
        return [("Leer desde una imagen...", lambda: self._desde_archivo(ctx))]

    # ------------------------------------------------------------------ interno
    def _desde_archivo(self, ctx) -> None:  # noqa: ANN001
        imagen = ctx.abrir_archivo_imagen("Elegir una imagen con texto")
        if imagen is not None:
            self._leer(ctx, imagen)

    def _leer(self, ctx, imagen: QImage) -> None:  # noqa: ANN001
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            lineas = ocr.leer(imagen)
        except ocr.ErrorOcr as error:
            ctx.avisar(str(error))
            return
        except OSError:
            registro.anotar_excepcion("Fallo la lectura de texto")
            ctx.avisar("Windows no pudo leer el texto")
            return
        finally:
            QApplication.restoreOverrideCursor()
        if not lineas:
            ctx.avisar("No se encontró texto")
            return

        from ..ventanas.texto import VentanaTexto

        ctx.copiar_texto(ocr.en_texto(lineas))
        VentanaTexto.abrir(ctx, imagen, lineas)
