# -*- coding: utf-8 -*-
"""
Registro de errores.

La app corre sin consola (pythonw / .exe "windowed"), asi que cualquier error
inesperado desapareceria sin dejar rastro. Este modulo los anota en

    %LOCALAPPDATA%\\MToolBar\\registro.log

para poder ver que paso. El archivo se recorta solo cuando pasa de 1 MB.
"""

from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

from .. import APP_NOMBRE

TAMANO_MAXIMO = 1024 * 1024


def ruta() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / APP_NOMBRE / "registro.log"


def anotar(texto: str) -> None:
    """Agrega una linea con fecha y hora. Nunca levanta errores."""
    try:
        archivo = ruta()
        archivo.parent.mkdir(parents=True, exist_ok=True)
        if archivo.exists() and archivo.stat().st_size > TAMANO_MAXIMO:
            # Se queda con la segunda mitad: lo mas reciente.
            datos = archivo.read_bytes()
            archivo.write_bytes(datos[len(datos) // 2:])
        sello = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with archivo.open("a", encoding="utf-8") as f:
            f.write(f"[{sello}] {texto.rstrip()}\n")
    except Exception:  # noqa: BLE001
        pass


def anotar_excepcion(contexto: str) -> None:
    """Anota la excepcion que se esta manejando, con su traza completa."""
    anotar(f"{contexto}\n{traceback.format_exc()}")


def instalar() -> None:
    """Cualquier error no atrapado (tambien dentro de Qt) termina en el registro."""
    anterior = sys.excepthook

    def _gancho(tipo, valor, traza) -> None:  # noqa: ANN001
        anotar("Error no atrapado:\n" + "".join(traceback.format_exception(tipo, valor, traza)))
        if sys.stderr is not None:
            anterior(tipo, valor, traza)

    sys.excepthook = _gancho
