# -*- coding: utf-8 -*-
"""
Una sola copia de la app a la vez.

Si se abre por segunda vez, la copia nueva le manda un mensaje a la que ya
estaba corriendo para que muestre la barra, y se cierra. Usa un mensaje de
Windows registrado con un nombre propio.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter

from .. import APP_NOMBRE

_HWND_BROADCAST = 0xFFFF
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
_user32.RegisterWindowMessageW.restype = wintypes.UINT
_user32.PostMessageW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_MENSAJE = _user32.RegisterWindowMessageW(f"{APP_NOMBRE}-mostrar-barra")


def despertar() -> None:
    """Le pide a la copia que ya esta corriendo que muestre la barra."""
    # Sin esto Windows no deja que la otra copia tome el foco.
    _user32.AllowSetForegroundWindow(wintypes.DWORD(0xFFFFFFFF))
    _user32.PostMessageW(_HWND_BROADCAST, _MENSAJE, 0, 0)


class Oyente(QAbstractNativeEventFilter):
    """Escucha el pedido de despertar()."""

    def __init__(self, al_despertar) -> None:  # noqa: ANN001
        super().__init__()
        self._al_despertar = al_despertar

    def nativeEventFilter(self, tipo, mensaje):  # noqa: N802, ANN001
        if tipo == "windows_generic_MSG":
            if wintypes.MSG.from_address(int(mensaje)).message == _MENSAJE:
                self._al_despertar()
        return False, 0
