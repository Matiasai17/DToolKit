# -*- coding: utf-8 -*-
"""
LECTURA DE TEXTO (OCR) con el motor que ya trae Windows 10 y 11.

No usa internet ni librerias extra: le habla directo a Windows.Media.Ocr con
ctypes. Por eso hay numeros raros aca adentro: cada objeto de Windows es una
tabla de funciones, y a cada funcion se la llama por su posicion en la tabla.

Lo unico que usa el resto de la app:

    lineas = leer(imagen)          -> list[Linea], de arriba hacia abajo
    en_texto(lineas)               -> texto comun
    en_tabla(lineas)               -> columnas separadas con tabulador (Excel)
"""

from __future__ import annotations

import ctypes
import time
import uuid
from ctypes import POINTER, byref, c_float, c_int32, c_ubyte, c_uint32, c_void_p
from dataclasses import dataclass

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter

ESPERA_MAXIMA_S = 20
# Margen que se agrega alrededor: Windows lee mal el texto pegado al borde.
MARGEN = 24


class ErrorOcr(RuntimeError):
    """El mensaje esta pensado para mostrarselo a la persona."""


@dataclass
class Linea:
    texto: str
    zona: QRectF          # donde esta, en pixeles de la imagen original


# ---------------------------------------------------------------------------
# Lo minimo para hablar con Windows
# ---------------------------------------------------------------------------
class _Guid(ctypes.Structure):
    _fields_ = [("datos", c_ubyte * 16)]

    def __init__(self, texto: str) -> None:
        super().__init__((c_ubyte * 16)(*uuid.UUID(texto).bytes_le))


class _Rect(ctypes.Structure):
    _fields_ = [("x", c_float), ("y", c_float), ("ancho", c_float), ("alto", c_float)]


_IID_MOTOR = "5BFFA85A-3384-3540-9940-699120D428A8"      # IOcrEngineStatics
_IID_BITMAP = "DF0385DB-672F-4A9D-806E-C2442F343E86"     # ISoftwareBitmapStatics
_IID_BUFFER = "320B7E22-3CB0-4CDF-8663-1D28910065EB"     # ICryptographicBufferStatics
_IID_ASYNC = "00000036-0000-0000-C000-000000000046"      # IAsyncInfo
_FORMATO_GRIS8 = 62                                      # BitmapPixelFormat.Gray8

_dll = None


def _windows():  # noqa: ANN202
    """Carga combase.dll y declara los tipos (una sola vez)."""
    global _dll
    if _dll is None:
        d = ctypes.WinDLL("combase")
        d.WindowsCreateString.argtypes = [ctypes.c_wchar_p, c_uint32, POINTER(c_void_p)]
        d.WindowsDeleteString.argtypes = [c_void_p]
        d.WindowsGetStringRawBuffer.argtypes = [c_void_p, POINTER(c_uint32)]
        d.WindowsGetStringRawBuffer.restype = c_void_p
        d.RoGetActivationFactory.argtypes = [c_void_p, c_void_p, POINTER(c_void_p)]
        # Qt ya lo hizo en el hilo principal; repetirlo no molesta.
        d.RoInitialize(0)
        _dll = d
    return _dll


class _Objeto:
    """Un objeto de Windows. Se libera solo cuando Python lo descarta."""

    def __init__(self, puntero: c_void_p) -> None:
        self.p = puntero

    def __bool__(self) -> bool:
        return bool(self.p.value)

    def llamar(self, posicion: int, tipos: list, *args) -> None:  # noqa: ANN002
        tabla = ctypes.cast(self.p, POINTER(POINTER(c_void_p)))[0]
        funcion = ctypes.WINFUNCTYPE(c_int32, c_void_p, *tipos)(tabla[posicion])
        hr = funcion(self.p, *args)
        if hr < 0:
            raise OSError(f"Windows devolvio 0x{hr & 0xFFFFFFFF:08X} (funcion {posicion})")

    def objeto(self, posicion: int, tipos: list = (), *args) -> "_Objeto":  # noqa: ANN002
        """Llama a una funcion cuyo resultado es otro objeto."""
        salida = c_void_p()
        self.llamar(posicion, [*tipos, POINTER(c_void_p)], *args, byref(salida))
        return _Objeto(salida)

    def entero(self, posicion: int) -> int:
        salida = c_uint32()
        self.llamar(posicion, [POINTER(c_uint32)], byref(salida))
        return salida.value

    def texto(self, posicion: int) -> str:
        cadena = c_void_p()
        self.llamar(posicion, [POINTER(c_void_p)], byref(cadena))
        largo = c_uint32()
        inicio = _windows().WindowsGetStringRawBuffer(cadena, byref(largo))
        valor = ctypes.wstring_at(inicio, largo.value) if largo.value else ""
        _windows().WindowsDeleteString(cadena)
        return valor

    def elementos(self) -> list["_Objeto"]:
        """Para las listas de Windows (IVectorView): 6 = GetAt, 7 = Size."""
        return [self.objeto(6, [c_uint32], i) for i in range(self.entero(7))]

    def __del__(self) -> None:
        try:
            if self.p.value:
                self.llamar(2, [])          # Release
                self.p = c_void_p()
        except Exception:  # noqa: BLE001
            pass


def _fabrica(clase: str, iid: str) -> _Objeto:
    d = _windows()
    nombre, salida = c_void_p(), c_void_p()
    d.WindowsCreateString(clase, len(clase), byref(nombre))
    hr = d.RoGetActivationFactory(nombre, byref(_Guid(iid)), byref(salida))
    d.WindowsDeleteString(nombre)
    if hr < 0:
        raise OSError(f"{clase}: 0x{hr & 0xFFFFFFFF:08X}")
    return _Objeto(salida)


# ---------------------------------------------------------------------------
# El motor
# ---------------------------------------------------------------------------
def _crear_motor() -> _Objeto:
    fabrica = _fabrica("Windows.Media.Ocr.OcrEngine", _IID_MOTOR)
    motor = fabrica.objeto(10)              # segun los idiomas del usuario
    if motor:
        return motor
    for idioma in fabrica.objeto(7).elementos():       # cualquiera instalado
        motor = fabrica.objeto(9, [c_void_p], idioma.p)
        if motor:
            return motor
    raise ErrorOcr("Windows no tiene instalado el reconocimiento de texto")


def _escalas(imagen: QImage) -> list[float]:
    """
    A que tamanos leer la imagen.

    Windows lee mejor el texto agrandado, pero a veces se saltea numeros
    sueltos. Una segunda lectura a la mitad de escala recupera casi todos.
    """
    lado = max(imagen.width(), imagen.height())
    if lado <= 1000:
        return [3, 1.5]
    if lado <= 2500:
        return [2, 1]
    # Windows no acepta mas de 10000 px por lado.
    return [min(1.0, (10000 - 2 * MARGEN) / lado)]


def _preparar(imagen: QImage, escala: float) -> QImage:
    """Cambia el tamano, agrega margen y pasa a grises."""
    ancho = max(1, round(imagen.width() * escala))
    alto = max(1, round(imagen.height() * escala))
    lienzo = QImage(ancho + 2 * MARGEN, alto + 2 * MARGEN, QImage.Format_RGB32)
    lienzo.fill(imagen.pixelColor(0, 0))
    p = QPainter(lienzo)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.drawImage(QRectF(MARGEN, MARGEN, ancho, alto), imagen, QRectF(imagen.rect()))
    p.end()
    return lienzo.convertToFormat(QImage.Format_Grayscale8)


def _a_bitmap(gris: QImage) -> _Objeto:
    ancho, alto, paso = gris.width(), gris.height(), gris.bytesPerLine()
    crudo = bytes(gris.constBits())
    # Qt rellena cada fila hasta un multiplo de 4 bytes; Windows no lo espera.
    datos = b"".join(crudo[y * paso:y * paso + ancho] for y in range(alto))
    memoria = (c_ubyte * len(datos)).from_buffer_copy(datos)
    buffer = _fabrica("Windows.Security.Cryptography.CryptographicBuffer", _IID_BUFFER).objeto(
        9, [c_uint32, c_void_p], len(datos), ctypes.cast(memoria, c_void_p))
    return _fabrica("Windows.Graphics.Imaging.SoftwareBitmap", _IID_BITMAP).objeto(
        9, [c_void_p, c_int32, c_int32, c_int32], buffer.p, _FORMATO_GRIS8, ancho, alto)


def _esperar(operacion: _Objeto) -> _Objeto:
    """Windows lee en segundo plano: espera a que termine y da el resultado."""
    salida = c_void_p()
    operacion.llamar(0, [c_void_p, POINTER(c_void_p)], byref(_Guid(_IID_ASYNC)), byref(salida))
    info = _Objeto(salida)
    limite = time.monotonic() + ESPERA_MAXIMA_S
    while (estado := info.entero(7)) == 0:             # 0 = en curso
        if time.monotonic() > limite:
            info.llamar(9, [])                         # cancelar
            raise ErrorOcr("Windows tardó demasiado en leer el texto")
        time.sleep(0.01)
    if estado != 1:                                    # 1 = terminado bien
        raise OSError(f"la lectura termino con estado {estado}")
    return operacion.objeto(8)


def _zona(linea: _Objeto, escala: float) -> QRectF:
    """El rectangulo que ocupa la linea, en pixeles de la imagen original."""
    zona = QRectF()
    for palabra in linea.objeto(6).elementos():
        r = _Rect()
        palabra.llamar(6, [POINTER(_Rect)], byref(r))
        zona = zona.united(QRectF(r.x, r.y, r.ancho, r.alto))
    return QRectF((zona.x() - MARGEN) / escala, (zona.y() - MARGEN) / escala,
                  zona.width() / escala, zona.height() / escala)


def leer(imagen: QImage) -> list[Linea]:
    """Devuelve las lineas de texto encontradas (lista vacia si no hay)."""
    if imagen.isNull():
        return []
    imagen = QImage(imagen)
    imagen.setDevicePixelRatio(1)
    motor = _crear_motor()
    lineas: list[Linea] = []
    for escala in _escalas(imagen):
        # `bitmap` tiene que seguir vivo hasta que Windows termine de leerlo.
        bitmap = _a_bitmap(_preparar(imagen, escala))
        resultado = _esperar(motor.objeto(6, [c_void_p], bitmap.p))
        nuevas = [Linea(l.texto(7), _zona(l, escala)) for l in resultado.objeto(6).elementos()]
        # De la segunda lectura solo entra lo que la primera no habia visto.
        lineas += [n for n in nuevas if not any(n.zona.intersects(v.zona) for v in lineas)]
    return lineas


# ---------------------------------------------------------------------------
# De lineas sueltas a texto
# ---------------------------------------------------------------------------
def en_texto(lineas: list[Linea]) -> str:
    return "\n".join(l.texto for l in lineas)


def _filas(lineas: list[Linea]) -> list[list[Linea]]:
    """Junta las lineas que estan a la misma altura."""
    filas: list[list[Linea]] = []
    for linea in sorted(lineas, key=lambda l: l.zona.center().y()):
        if filas:
            ref = filas[-1][0].zona
            distancia = abs(linea.zona.center().y() - ref.center().y())
            if distancia < 0.5 * max(ref.height(), linea.zona.height()):
                filas[-1].append(linea)
                continue
        filas.append([linea])
    return [sorted(f, key=lambda l: l.zona.left()) for f in filas]


def _columnas(lineas: list[Linea]) -> list[float]:
    """Junta las lineas que se pisan en horizontal; da donde empieza cada columna."""
    tramos: list[list[float]] = []
    for linea in sorted(lineas, key=lambda l: l.zona.left()):
        izq, der = linea.zona.left(), linea.zona.right()
        if tramos and izq < tramos[-1][1]:
            tramos[-1][1] = max(tramos[-1][1], der)
        else:
            tramos.append([izq, der])
    return [t[0] for t in tramos]


def parece_tabla(lineas: list[Linea]) -> bool:
    """True si al menos dos renglones tienen mas de una columna."""
    return sum(len(f) > 1 for f in _filas(lineas)) >= 2


def en_tabla(lineas: list[Linea]) -> str:
    """Cada renglon en una fila y cada columna en su celda (tabulador)."""
    inicios = _columnas(lineas)
    salida = []
    for fila in _filas(lineas):
        celdas = [""] * len(inicios)
        for linea in fila:
            i = max(n for n, x in enumerate(inicios) if x <= linea.zona.left() + 0.5)
            celdas[i] = f"{celdas[i]} {linea.texto}".strip()
        salida.append("\t".join(celdas).rstrip())
    return "\n".join(salida)
