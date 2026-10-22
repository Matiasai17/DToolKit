# -*- coding: utf-8 -*-
"""
HERRAMIENTA 4: Cola de impresion.

Muestra que se esta imprimiendo o esperando en cada impresora (documento,
paginas, hojas, estado) y permite cancelar trabajos. Tambien avisa el estado
de cada impresora: sin papel, toner bajo, sin conexion...

En las impresoras con "Conservar documentos impresos" activado muestra
ademas un historial de las ultimas horas con el boton "Repetir". Los
documentos guardados se borran solos pasado impresoras.HORAS_HISTORIAL.

La comunicacion con Windows esta en nucleo/impresoras.py.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QTimer

from ..nucleo import impresoras as imp
from ..nucleo.herramienta import Herramienta, registrar
from ..ventanas.cola_impresion import VentanaCola

# Cada cuanto se revisa si hay documentos viejos para borrar.
LIMPIEZA_CADA_MS = 60 * 60 * 1000       # una hora

_reloj_limpieza: QTimer | None = None


def _limpiar_en_segundo_plano() -> None:
    def _correr() -> None:
        try:
            imp.limpiar_historial()
        except Exception:  # noqa: BLE001
            from ..nucleo import registro
            registro.anotar_excepcion("Fallo la limpieza del historial de impresion")

    threading.Thread(target=_correr, daemon=True).start()


@registrar
class ColaImpresion(Herramienta):
    id = "impresion"
    nombre = "Cola de impresion"
    icono = "impresora.svg"
    atajo_local = "4"
    orden = 40

    def ejecutar(self, ctx) -> None:  # noqa: ANN001
        VentanaCola.abrir(ctx)

    def al_iniciar(self, ctx) -> None:  # noqa: ANN001
        """Borra los documentos impresos viejos al arrancar y despues cada hora."""
        global _reloj_limpieza
        if _reloj_limpieza is not None:
            return
        _reloj_limpieza = QTimer()
        _reloj_limpieza.setInterval(LIMPIEZA_CADA_MS)
        _reloj_limpieza.timeout.connect(_limpiar_en_segundo_plano)
        _reloj_limpieza.start()
        # La primera, un rato despues de arrancar para no demorar el inicio.
        QTimer.singleShot(15_000, _limpiar_en_segundo_plano)
