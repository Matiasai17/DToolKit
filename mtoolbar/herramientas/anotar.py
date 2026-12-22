# -*- coding: utf-8 -*-
"""
HERRAMIENTA 4: Anotar una captura.

Se selecciona un area y se abre el editor para marcar flechas, recuadros,
numeros y texto, o tapar informacion. El editor esta en ventanas/editor.py.
"""

from __future__ import annotations

from PySide6.QtGui import QImage

from ..nucleo.herramienta import Herramienta, registrar


@registrar
class Anotar(Herramienta):
    id = "anotar"
    nombre = "Capturar y anotar"
    icono = "anotar.svg"
    atajo_local = "4"
    orden = 40

    def ejecutar(self, ctx) -> None:  # noqa: ANN001
        recorte = ctx.seleccionar_area()
        if recorte is not None:
            self._editar(ctx, recorte.toImage())

    def acciones_extra(self, ctx) -> list:  # noqa: ANN001
        return [
            ("Anotar la última imagen copiada", lambda: self._copiada(ctx)),
            ("Anotar una imagen...", lambda: self._desde_archivo(ctx)),
        ]

    # ------------------------------------------------------------------ interno
    def _copiada(self, ctx) -> None:  # noqa: ANN001
        imagen = ctx.imagen_del_portapapeles()
        if imagen is None:
            ctx.avisar("No hay ninguna imagen copiada")
            return
        self._editar(ctx, imagen)

    def _desde_archivo(self, ctx) -> None:  # noqa: ANN001
        imagen = ctx.abrir_archivo_imagen("Elegir una imagen para anotar")
        if imagen is not None:
            self._editar(ctx, imagen)

    def _editar(self, ctx, imagen: QImage) -> None:  # noqa: ANN001
        from ..ventanas.editor import Editor

        Editor.abrir(ctx, imagen)
