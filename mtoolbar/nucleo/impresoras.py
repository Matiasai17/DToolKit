# -*- coding: utf-8 -*-
"""
COLA DE IMPRESION: leer los trabajos pendientes y cancelarlos.

Habla directo con el "spooler" de Windows (winspool.drv) a traves de ctypes,
igual que atajo.py habla con user32. No hace falta ninguna libreria extra.

Ojo: con impresoras de red apagadas o desconectadas, Windows puede tardar
varios segundos en responder. Por eso la ventana llama a estas funciones en
segundo plano y nunca desde el hilo de la interfaz.

Este modulo no sabe nada de Qt.
"""

from __future__ import annotations

import ctypes
import math
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime, timezone

_winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)

# --- constantes de la API -----------------------------------------------------
PRINTER_ENUM_LOCAL = 0x02
PRINTER_ENUM_CONNECTIONS = 0x04
JOB_CONTROL_RESTART = 4
JOB_CONTROL_DELETE = 5
PRINTER_ATTRIBUTE_KEEPPRINTEDJOBS = 0x100
PRINTER_CHANGE_TODO = 0x0000FFFF        # cambios de la impresora y de sus trabajos

# Cuanto tiempo se guardan los documentos ya impresos (para "Repetir").
# Pasado este tiempo, limpiar_historial() los borra para no llenar el disco.
HORAS_HISTORIAL = 24

# Estados de un trabajo que ya termino de imprimirse y quedo guardado.
_JOB_TERMINADO = 0x0080 | 0x1000 | 0x2000           # PRINTED | COMPLETE | RETAINED
_JOB_EN_CURSO = 0x0010 | 0x0008 | 0x0004 | 0x0100   # PRINTING | SPOOLING | DELETING | DELETED

# Puertos de impresoras virtuales (PDF, OneNote, XPS, fax): no gastan papel.
_PUERTOS_VIRTUALES = ("PORTPROMPT:", "NUL:", "FILE:", "XPSPORT:", "SHRFAX:")
DM_COPIES = 0x0100
DM_DUPLEX = 0x1000
DMDUP_SIMPLEX = 1
ERROR_INSUFFICIENT_BUFFER = 122
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_PARAMETER = 87

# Estado de un trabajo (JOB_STATUS_*), del mas importante al menos.
_ESTADOS_TRABAJO = [
    (0x0002, "Error"),
    (0x0040, "Sin papel"),
    (0x0020, "Impresora sin conexion"),
    (0x0400, "Requiere atencion"),
    (0x0200, "Bloqueado"),
    (0x0004, "Cancelando..."),
    (0x0100, "Cancelado"),
    (0x0001, "En pausa"),
    (0x0010, "Imprimiendo"),
    (0x0008, "Preparando"),
    (0x0800, "Reiniciando"),
    (0x0080, "Impreso"),
    (0x1000, "Completado"),
    (0x2000, "Retenido"),
]
# Los que conviene pintar como problema en la ventana.
_ESTADOS_PROBLEMA = 0x0002 | 0x0040 | 0x0020 | 0x0400 | 0x0200

# Estado de una impresora (PRINTER_STATUS_*), del mas importante al menos.
_ESTADOS_IMPRESORA = [
    (0x00000080, "Sin conexion"),
    (0x00001000, "No disponible"),
    (0x00000008, "Atasco de papel"),
    (0x00000010, "Sin papel"),
    (0x00040000, "Sin toner"),
    (0x00400000, "Puerta abierta"),
    (0x00100000, "Requiere atencion"),
    (0x00000002, "Error"),
    (0x00000040, "Problema de papel"),
    (0x00000800, "Bandeja de salida llena"),
    (0x00000001, "En pausa"),
    (0x00000400, "Imprimiendo"),
    (0x00010000, "Calentando"),
    (0x00020000, "Toner bajo"),
    (0x01000000, "Ahorro de energia"),
]
_IMPRESORA_PROBLEMA = (0x80 | 0x1000 | 0x08 | 0x10 | 0x40000 | 0x400000
                       | 0x100000 | 0x02 | 0x40 | 0x800)


# --- estructuras de la API (solo los campos que usamos de DEVMODE) ------------
class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [(n, wintypes.WORD) for n in (
        "wYear", "wMonth", "wDayOfWeek", "wDay",
        "wHour", "wMinute", "wSecond", "wMilliseconds")]


class _DEVMODEW(ctypes.Structure):
    # Es solo el principio de la estructura real: alcanza para leer copias y
    # doble faz, y nunca se reserva ni se escribe desde aca.
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
        ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmOrientation", ctypes.c_short), ("dmPaperSize", ctypes.c_short),
        ("dmPaperLength", ctypes.c_short), ("dmPaperWidth", ctypes.c_short),
        ("dmScale", ctypes.c_short), ("dmCopies", ctypes.c_short),
        ("dmDefaultSource", ctypes.c_short), ("dmPrintQuality", ctypes.c_short),
        ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
    ]


class _JOB_INFO_2W(ctypes.Structure):
    _fields_ = [
        ("JobId", wintypes.DWORD),
        ("pPrinterName", wintypes.LPWSTR), ("pMachineName", wintypes.LPWSTR),
        ("pUserName", wintypes.LPWSTR), ("pDocument", wintypes.LPWSTR),
        ("pNotifyName", wintypes.LPWSTR), ("pDatatype", wintypes.LPWSTR),
        ("pPrintProcessor", wintypes.LPWSTR), ("pParameters", wintypes.LPWSTR),
        ("pDriverName", wintypes.LPWSTR),
        ("pDevMode", ctypes.POINTER(_DEVMODEW)),
        ("pStatus", wintypes.LPWSTR),
        ("pSecurityDescriptor", ctypes.c_void_p),
        ("Status", wintypes.DWORD), ("Priority", wintypes.DWORD),
        ("Position", wintypes.DWORD), ("StartTime", wintypes.DWORD),
        ("UntilTime", wintypes.DWORD), ("TotalPages", wintypes.DWORD),
        ("Size", wintypes.DWORD), ("Submitted", _SYSTEMTIME),
        ("Time", wintypes.DWORD), ("PagesPrinted", wintypes.DWORD),
    ]


class _PRINTER_INFO_2W(ctypes.Structure):
    _fields_ = [
        ("pServerName", wintypes.LPWSTR), ("pPrinterName", wintypes.LPWSTR),
        ("pShareName", wintypes.LPWSTR), ("pPortName", wintypes.LPWSTR),
        ("pDriverName", wintypes.LPWSTR), ("pComment", wintypes.LPWSTR),
        ("pLocation", wintypes.LPWSTR), ("pDevMode", ctypes.c_void_p),
        ("pSepFile", wintypes.LPWSTR), ("pPrintProcessor", wintypes.LPWSTR),
        ("pDatatype", wintypes.LPWSTR), ("pParameters", wintypes.LPWSTR),
        ("pSecurityDescriptor", ctypes.c_void_p),
        ("Attributes", wintypes.DWORD), ("Priority", wintypes.DWORD),
        ("DefaultPriority", wintypes.DWORD), ("StartTime", wintypes.DWORD),
        ("UntilTime", wintypes.DWORD), ("Status", wintypes.DWORD),
        ("cJobs", wintypes.DWORD), ("AveragePPM", wintypes.DWORD),
    ]


_LPBYTE = ctypes.POINTER(ctypes.c_byte)
_winspool.EnumPrintersW.argtypes = [
    wintypes.DWORD, wintypes.LPWSTR, wintypes.DWORD, _LPBYTE, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
_winspool.EnumPrintersW.restype = wintypes.BOOL
_winspool.OpenPrinterW.argtypes = [
    wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
_winspool.OpenPrinterW.restype = wintypes.BOOL
_winspool.ClosePrinter.argtypes = [wintypes.HANDLE]
_winspool.ClosePrinter.restype = wintypes.BOOL
_winspool.EnumJobsW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, _LPBYTE,
    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
_winspool.EnumJobsW.restype = wintypes.BOOL
_winspool.SetJobW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_winspool.SetJobW.restype = wintypes.BOOL


# --- lo que devuelve este modulo ----------------------------------------------
class ErrorImpresora(Exception):
    """Algo salio mal; el mensaje esta listo para mostrarle al usuario."""


@dataclass(frozen=True)
class Trabajo:
    id: int
    impresora: str
    documento: str
    propietario: str
    estado: str                 # texto ya traducido ("Imprimiendo", "En pausa"...)
    con_problema: bool          # True si conviene pintarlo como alerta
    paginas: int                # 0 = Windows todavia no lo sabe (se esta preparando)
    paginas_impresas: int
    copias: int
    doble_faz: bool
    tamano: int                 # bytes
    enviado: datetime | None    # hora local
    posicion: int
    retenido: bool = False      # ya se imprimio y Windows lo guarda (historial)

    @property
    def hojas(self) -> int:
        """Hojas de papel estimadas: paginas (/2 si es doble faz) x copias."""
        if self.paginas <= 0:
            return 0
        por_copia = math.ceil(self.paginas / 2) if self.doble_faz else self.paginas
        return por_copia * max(1, self.copias)


@dataclass(frozen=True)
class Impresora:
    nombre: str
    estado: str                 # "" si esta todo bien
    con_problema: bool
    trabajos: tuple[Trabajo, ...] = field(default_factory=tuple)
    error: str = ""             # si no se pudo leer su cola
    conserva: bool = False      # "Conservar documentos impresos" activado
    fisica: bool = True         # False para PDF, OneNote, XPS...

    @property
    def en_cola(self) -> tuple[Trabajo, ...]:
        """Los trabajos que todavia no se imprimieron."""
        return tuple(t for t in self.trabajos if not t.retenido)

    @property
    def impresos(self) -> tuple[Trabajo, ...]:
        """Los ya impresos que Windows guarda (el historial)."""
        return tuple(t for t in self.trabajos if t.retenido)


# --- utilidades -----------------------------------------------------------------
def _texto_de_estado(codigo: int, tabla: list[tuple[int, str]]) -> str:
    for bit, texto in tabla:
        if codigo & bit:
            return texto
    return ""


def _fecha_local(st: _SYSTEMTIME) -> datetime | None:
    """El spooler guarda la hora en UTC; se pasa a la hora de la PC."""
    if not st.wYear:
        return None
    try:
        utc = datetime(st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute,
                       st.wSecond, tzinfo=timezone.utc)
    except ValueError:
        return None
    return utc.astimezone().replace(tzinfo=None)


def _error_windows(contexto: str) -> ErrorImpresora:
    codigo = ctypes.get_last_error()
    if codigo == ERROR_ACCESS_DENIED:
        return ErrorImpresora(
            f"{contexto}: Windows no da permiso (el trabajo es de otro usuario, "
            "hace falta ser administrador).")
    return ErrorImpresora(f"{contexto} (codigo de Windows {codigo}).")


class _Manija:
    """OpenPrinter/ClosePrinter como 'with', para no dejar manijas abiertas."""

    def __init__(self, nombre: str) -> None:
        self._nombre = nombre
        self.h = wintypes.HANDLE()

    def __enter__(self) -> wintypes.HANDLE:
        if not _winspool.OpenPrinterW(self._nombre, ctypes.byref(self.h), None):
            raise _error_windows(f"No se pudo abrir '{self._nombre}'")
        return self.h

    def __exit__(self, *_: object) -> None:
        _winspool.ClosePrinter(self.h)


# --- consultas ------------------------------------------------------------------
def _impresoras_crudas() -> list[tuple[str, int, int, str]]:
    """(nombre, estado, atributos, puerto) de todas las impresoras."""
    flags = PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    necesario, cuantos = wintypes.DWORD(), wintypes.DWORD()
    _winspool.EnumPrintersW(flags, None, 2, None, 0,
                            ctypes.byref(necesario), ctypes.byref(cuantos))
    if not necesario.value:
        return []
    buffer = (ctypes.c_byte * necesario.value)()
    if not _winspool.EnumPrintersW(flags, None, 2, buffer, necesario.value,
                                   ctypes.byref(necesario), ctypes.byref(cuantos)):
        raise _error_windows("No se pudo leer la lista de impresoras")
    lista = ctypes.cast(buffer, ctypes.POINTER(_PRINTER_INFO_2W * cuantos.value)).contents
    # Los textos apuntan adentro del buffer: se copian antes de soltarlo.
    return [(p.pPrinterName or "", p.Status, p.Attributes, p.pPortName or "")
            for p in lista]


def _trabajos_de(nombre: str) -> tuple[Trabajo, ...]:
    with _Manija(nombre) as h:
        necesario, cuantos = wintypes.DWORD(), wintypes.DWORD()
        _winspool.EnumJobsW(h, 0, 0xFFFFFFFF, 2, None, 0,
                            ctypes.byref(necesario), ctypes.byref(cuantos))
        if not necesario.value:
            return ()
        buffer = (ctypes.c_byte * necesario.value)()
        if not _winspool.EnumJobsW(h, 0, 0xFFFFFFFF, 2, buffer, necesario.value,
                                   ctypes.byref(necesario), ctypes.byref(cuantos)):
            raise _error_windows(f"No se pudo leer la cola de '{nombre}'")
        lista = ctypes.cast(buffer, ctypes.POINTER(_JOB_INFO_2W * cuantos.value)).contents

        trabajos = []
        for j in lista:
            copias, doble = 1, False
            if j.pDevMode:
                dm = j.pDevMode.contents
                if dm.dmFields & DM_COPIES and dm.dmCopies > 0:
                    copias = dm.dmCopies
                if dm.dmFields & DM_DUPLEX:
                    doble = dm.dmDuplex not in (0, DMDUP_SIMPLEX)
            # Si el driver manda su propio texto de estado, ese manda.
            retenido = bool(j.Status & _JOB_TERMINADO) and not (j.Status & _JOB_EN_CURSO)
            estado = "Impreso" if retenido else (
                (j.pStatus or "").strip()
                or _texto_de_estado(j.Status, _ESTADOS_TRABAJO) or "En cola")
            trabajos.append(Trabajo(
                id=j.JobId, impresora=nombre,
                documento=(j.pDocument or "(sin nombre)").strip(),
                propietario=j.pUserName or "",
                estado=estado, con_problema=bool(j.Status & _ESTADOS_PROBLEMA),
                paginas=j.TotalPages, paginas_impresas=j.PagesPrinted,
                copias=copias, doble_faz=doble, tamano=j.Size,
                enviado=_fecha_local(j.Submitted), posicion=j.Position,
                retenido=retenido,
            ))
        return tuple(sorted(trabajos, key=lambda t: t.posicion))


def leer_colas() -> list[Impresora]:
    """
    Todas las impresoras con sus trabajos pendientes.

    Primero las que tienen trabajos, despues el resto, en orden alfabetico.
    Si la cola de una impresora no se puede leer (red caida, sin permiso),
    esa impresora vuelve con `error` y las demas siguen normales.
    """
    impresoras = []
    for nombre, codigo, atributos, puerto in _impresoras_crudas():
        comun = dict(
            nombre=nombre,
            estado=_texto_de_estado(codigo, _ESTADOS_IMPRESORA),
            con_problema=bool(codigo & _IMPRESORA_PROBLEMA),
            conserva=bool(atributos & PRINTER_ATTRIBUTE_KEEPPRINTEDJOBS),
            fisica=puerto.upper() not in _PUERTOS_VIRTUALES,
        )
        try:
            impresoras.append(Impresora(trabajos=_trabajos_de(nombre), **comun))
        except ErrorImpresora as error:
            impresoras.append(Impresora(error=str(error), **comun))
    # Primero las que tienen algo en cola, despues las fisicas, despues el resto.
    return sorted(impresoras, key=lambda i: (not i.en_cola, not i.fisica, i.nombre.lower()))


def cancelar(impresora: str, trabajo_id: int) -> None:
    """Cancela un trabajo. Si ya no existe (termino de imprimir), no es error."""
    with _Manija(impresora) as h:
        if not _winspool.SetJobW(h, trabajo_id, 0, None, JOB_CONTROL_DELETE):
            if ctypes.get_last_error() == ERROR_INVALID_PARAMETER:
                return              # ya no estaba en la cola
            raise _error_windows("No se pudo cancelar")


def reimprimir(impresora: str, trabajo_id: int) -> None:
    """
    Vuelve a imprimir un documento del historial, igual que la primera vez
    (mismas copias, mismo doble faz). Solo funciona si la impresora conserva
    los documentos impresos.
    """
    with _Manija(impresora) as h:
        if not _winspool.SetJobW(h, trabajo_id, 0, None, JOB_CONTROL_RESTART):
            if ctypes.get_last_error() == ERROR_INVALID_PARAMETER:
                raise ErrorImpresora("Ese documento ya no esta guardado.")
            raise _error_windows("No se pudo volver a imprimir")


def limpiar_historial(horas: float = HORAS_HISTORIAL) -> int:
    """Borra los documentos impresos con mas de `horas`. Devuelve cuantos borro."""
    from datetime import timedelta

    limite = datetime.now() - timedelta(hours=horas)
    borrados = 0
    for i in leer_colas():
        for t in i.impresos:
            if t.enviado and t.enviado < limite:
                try:
                    cancelar(i.nombre, t.id)
                    borrados += 1
                except ErrorImpresora:
                    pass            # se reintenta en la proxima limpieza
    return borrados


class _PRINTER_DEFAULTSW(ctypes.Structure):
    _fields_ = [("pDatatype", wintypes.LPWSTR), ("pDevMode", ctypes.c_void_p),
                ("DesiredAccess", wintypes.DWORD)]


_PRINTER_ACCESS_ADMINISTER = 0x4
_PRINTER_ACCESS_USE = 0x8
_winspool.GetPrinterW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, _LPBYTE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_winspool.GetPrinterW.restype = wintypes.BOOL
_winspool.SetPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, _LPBYTE, wintypes.DWORD]
_winspool.SetPrinterW.restype = wintypes.BOOL


def cambiar_conservar(impresora: str, activar: bool) -> None:
    """
    Prende o apaga "Conservar documentos impresos" en una impresora, que es lo
    que permite el historial y "Repetir".

    Usa los permisos del propio usuario, sin pedir elevacion: alcanza si la
    impresora la instalo el (Windows le da "administrar esta impresora" a
    quien la instala). Si la administra otra cuenta, avisa con un mensaje claro.
    """
    defaults = _PRINTER_DEFAULTSW(None, None, _PRINTER_ACCESS_ADMINISTER | _PRINTER_ACCESS_USE)
    h = wintypes.HANDLE()
    if not _winspool.OpenPrinterW(impresora, ctypes.byref(h), ctypes.byref(defaults)):
        if ctypes.get_last_error() == ERROR_ACCESS_DENIED:
            raise ErrorImpresora(
                f"No tenes permiso para cambiar '{impresora}': la administra otra "
                "cuenta. Pedile a sistemas que active 'Conservar documentos impresos'.")
        raise _error_windows(f"No se pudo abrir '{impresora}'")
    try:
        necesario = wintypes.DWORD()
        _winspool.GetPrinterW(h, 2, None, 0, ctypes.byref(necesario))
        buffer = (ctypes.c_byte * necesario.value)()
        if not _winspool.GetPrinterW(h, 2, buffer, necesario.value, ctypes.byref(necesario)):
            raise _error_windows(f"No se pudo leer la configuracion de '{impresora}'")
        info = ctypes.cast(buffer, ctypes.POINTER(_PRINTER_INFO_2W)).contents
        # Sin descriptor de seguridad = "no tocar los permisos": asi solo se
        # cambia la opcion y no hace falta derecho a modificar permisos.
        info.pSecurityDescriptor = None
        if activar:
            info.Attributes |= PRINTER_ATTRIBUTE_KEEPPRINTEDJOBS
        else:
            info.Attributes &= ~PRINTER_ATTRIBUTE_KEEPPRINTEDJOBS
        if not _winspool.SetPrinterW(h, 2, buffer, 0):
            raise _error_windows(f"No se pudo cambiar la opcion de '{impresora}'")
    finally:
        _winspool.ClosePrinter(h)


def activar_conservar(impresora: str) -> None:
    """Atajo para el boton 'Activar historial'."""
    cambiar_conservar(impresora, True)
    if not any(i.conserva for i in leer_colas() if i.nombre == impresora):
        raise ErrorImpresora("La opcion no quedo activada.")


def puede_administrar(impresora: str) -> bool:
    """True si el usuario puede cambiar las opciones de esta impresora (no cambia nada)."""
    defaults = _PRINTER_DEFAULTSW(None, None, _PRINTER_ACCESS_ADMINISTER | _PRINTER_ACCESS_USE)
    h = wintypes.HANDLE()
    if not _winspool.OpenPrinterW(impresora, ctypes.byref(h), ctypes.byref(defaults)):
        return False
    _winspool.ClosePrinter(h)
    return True


# --- avisos instantaneos del spooler ---------------------------------------------
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.SetEvent.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.WaitForMultipleObjects.argtypes = [
    wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
_k32.WaitForMultipleObjects.restype = wintypes.DWORD
_winspool.FindFirstPrinterChangeNotification.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
_winspool.FindFirstPrinterChangeNotification.restype = wintypes.HANDLE
_winspool.FindNextPrinterChangeNotification.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p]
_winspool.FindNextPrinterChangeNotification.restype = wintypes.BOOL
_winspool.FindClosePrinterChangeNotification.argtypes = [wintypes.HANDLE]


class Vigia:
    """
    Avisa en el momento en que algo cambia en cualquier cola de impresion
    (un trabajo entra, avanza, termina o se cancela).

    Sin esto habria que preguntar cada tantos segundos, y los trabajos que
    pasan rapido por la cola (lo normal con impresoras de red, que reciben el
    documento en uno o dos segundos) no se llegarian a ver.

    `al_cambiar` se llama desde un hilo propio, no desde el de la interfaz.
    """

    def __init__(self, al_cambiar) -> None:  # noqa: ANN001
        self._al_cambiar = al_cambiar
        self._hilo = None
        self._parar = None

    def iniciar(self) -> None:
        import threading

        self.detener()
        self._parar = _k32.CreateEventW(None, True, False, None)
        self._hilo = threading.Thread(target=self._vigilar, daemon=True)
        self._hilo.start()

    def detener(self) -> None:
        if self._hilo is None:
            return
        _k32.SetEvent(self._parar)
        self._hilo.join(timeout=2)
        _k32.CloseHandle(self._parar)
        self._hilo = None

    def _vigilar(self) -> None:
        invalido = wintypes.HANDLE(-1).value
        manijas, avisos = [], []
        try:
            for nombre, *_ in _impresoras_crudas():
                h = wintypes.HANDLE()
                if not _winspool.OpenPrinterW(nombre, ctypes.byref(h), None):
                    continue
                aviso = _winspool.FindFirstPrinterChangeNotification(
                    h, PRINTER_CHANGE_TODO, 0, None)
                if not aviso or aviso == invalido:
                    _winspool.ClosePrinter(h)
                    continue
                manijas.append(h)
                avisos.append(aviso)
            # Windows espera hasta 64 cosas a la vez: la primera es "parar".
            esperar = [self._parar] + avisos[:63]
            arreglo = (wintypes.HANDLE * len(esperar))(*esperar)
            while True:
                r = _k32.WaitForMultipleObjects(len(esperar), arreglo, False, 0xFFFFFFFF)
                if r == 0 or r >= len(esperar):     # pidieron parar, o algo salio mal
                    break
                cambio = wintypes.DWORD()
                # Rearma el aviso para el proximo cambio.
                _winspool.FindNextPrinterChangeNotification(
                    esperar[r], ctypes.byref(cambio), None, None)
                try:
                    self._al_cambiar()
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            from . import registro
            registro.anotar_excepcion("El vigia de impresoras se detuvo")
        finally:
            for aviso in avisos:
                _winspool.FindClosePrinterChangeNotification(aviso)
            for h in manijas:
                _winspool.ClosePrinter(h)


def abrir_cola_de_windows(impresora: str) -> None:
    """Abre la ventana clasica de Windows con la cola de esa impresora."""
    import subprocess

    subprocess.Popen(["rundll32", "printui.dll,PrintUIEntry", "/o", "/n", impresora],
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
