# -*- coding: utf-8 -*-
"""
HERRAMIENTA 5: Regla de pantalla.

Congela el monitor donde esta el mouse y mide distancias y angulos encima.
La ventana de medicion esta en ventanas/medidor.py.
"""

from __future__ import annotations

from ..nucleo.herramienta import Herramienta, registrar


@registrar
class Regla(Herramienta):
    id = "regla"
    nombre = "Regla: medir en pantalla"
    icono = "regla.svg"
    atajo_local = "5"
    orden = 50

    def ejecutar(self, ctx) -> None:  # noqa: ANN001
        from ..ventanas.medidor import Medidor

        Medidor.abrir(ctx)
