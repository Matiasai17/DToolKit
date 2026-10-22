# -*- coding: utf-8 -*-
"""
Ventana de la cola de impresion.

Arriba, cada impresora con su estado (toner, papel, conexion) y debajo sus
trabajos pendientes, con "Cancelar". Abajo, el historial: lo impreso en las
ultimas horas en las impresoras que conservan los documentos, con "Repetir".

Se actualiza al instante: el spooler de Windows avisa cada vez que un trabajo
entra, avanza o sale (impresoras.Vigia). Igual se consulta cada
tema.REFRESCO_COLA_MS por las dudas. Cerrada, no consume nada.

Las consultas al spooler corren en segundo plano porque una impresora de red
apagada puede tardar varios segundos en contestar.
"""

from __future__ import annotations

import threading
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

from .. import tema
from ..nucleo import impresoras as imp

ANCHO = 580
ALTO_MAXIMO_LISTA = 470
SEGUNDOS_PARA_CONFIRMAR = 3

_abierta: list["VentanaCola"] = []


# ---------------------------------------------------------------- textos
def _plural(n: int, palabra: str) -> str:
    return f"{n} {palabra}{'s' if n != 1 else ''}"


def _hora(t: imp.Trabajo) -> str:
    if not t.enviado:
        return ""
    hoy = t.enviado.date() == datetime.now().date()
    return t.enviado.strftime("%H:%M" if hoy else "ayer %H:%M")


def _paginas_y_hojas(t: imp.Trabajo) -> list[str]:
    if not t.paginas:
        return ["contando paginas..."]
    partes = [_plural(t.paginas, "pagina")]
    extras = []
    if t.copias > 1:
        extras.append(f"{t.copias} copias")
    if t.doble_faz:
        extras.append("doble faz")
    hojas = _plural(t.hojas, "hoja")
    partes.append(f"{hojas} ({', '.join(extras)})" if extras else hojas)
    return partes


def _detalle_en_cola(t: imp.Trabajo) -> str:
    """'mmedrano  ·  12:43  ·  3 paginas  ·  3 hojas'"""
    partes = [p for p in (t.propietario, _hora(t)) if p]
    partes += _paginas_y_hojas(t)
    if 0 < t.paginas_impresas < t.paginas:
        partes.append(f"van {t.paginas_impresas}")
    return "  ·  ".join(partes)


def _detalle_impreso(t: imp.Trabajo) -> str:
    """'Of Diseno COLOR  ·  12:43  ·  3 paginas  ·  3 hojas'"""
    partes = [t.impresora] + ([_hora(t)] if _hora(t) else []) + _paginas_y_hojas(t)
    return "  ·  ".join(partes)


# ---------------------------------------------------------------- hilos
class _Trabajador(QObject):
    """Consulta y ejecuta acciones en segundo plano; avisa con senales."""

    colas = Signal(object)              # list[Impresora]
    error = Signal(str)
    hecho = Signal(str, str)            # (accion, mensaje de error o "")
    cambio_en_spooler = Signal()        # lo emite el Vigia desde su hilo

    def __init__(self) -> None:
        super().__init__()
        self.ocupado = False
        self.pendiente = False

    def leer(self) -> None:
        if self.ocupado:
            # Hay una consulta en camino: al terminar se hace otra, asi ningun
            # cambio queda sin mostrarse.
            self.pendiente = True
            return
        self.ocupado = True
        self.pendiente = False

        def _correr() -> None:
            try:
                self.colas.emit(imp.leer_colas())
            except Exception as e:  # noqa: BLE001
                self.error.emit(str(e))
            finally:
                self.ocupado = False
                if self.pendiente:
                    self.leer()

        threading.Thread(target=_correr, daemon=True).start()

    def ejecutar(self, accion: str, funcion, *args) -> None:  # noqa: ANN001
        def _correr() -> None:
            try:
                funcion(*args)
                self.hecho.emit(accion, "")
            except Exception as e:  # noqa: BLE001
                self.hecho.emit(accion, str(e))

        threading.Thread(target=_correr, daemon=True).start()


# ---------------------------------------------------------------- tarjetas
class _FilaTrabajo(QFrame):
    """
    Una tarjeta por trabajo. `acciones` es una lista de
    (clave, texto, texto_para_confirmar o None, estilo).
    Las que tienen texto de confirmacion piden un segundo click.
    """

    def __init__(self, t: imp.Trabajo, ventana: "VentanaCola", detalle: str,
                 acciones: list[tuple[str, str, str | None, str]],
                 mostrar_estado: bool = True) -> None:
        super().__init__()
        self.setObjectName("tarjeta")
        self._t = t
        self._ventana = ventana
        self.botones: dict[str, QPushButton] = {}
        self._textos: dict[str, tuple[str, str | None]] = {}

        fila = QHBoxLayout(self)
        fila.setContentsMargins(12, 9, 10, 9)
        fila.setSpacing(8)

        textos = QVBoxLayout()
        textos.setSpacing(2)
        nombre = QLabel(self)
        nombre.setStyleSheet("font-weight: 600;")
        nombre.setToolTip(t.documento)
        nombre.setText(nombre.fontMetrics().elidedText(t.documento, Qt.ElideMiddle, ANCHO - 300))
        nombre.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        textos.addWidget(nombre)
        sub = QLabel(detalle, self)
        sub.setObjectName("suave")
        sub.setToolTip(detalle)
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        textos.addWidget(sub)
        fila.addLayout(textos, 1)

        if mostrar_estado:
            estado = QLabel(t.estado, self)
            estado.setObjectName("chipAlerta" if t.con_problema else "chip")
            fila.addWidget(estado, 0, Qt.AlignVCenter)

        for clave, texto, confirmar, estilo in acciones:
            boton = QPushButton(texto, self)
            boton.setObjectName(estilo)
            boton.setCursor(Qt.PointingHandCursor)
            if estilo != "enlace":
                boton.setFixedWidth(88)
            boton.clicked.connect(lambda _=False, c=clave: self._click(c))
            fila.addWidget(boton, 0, Qt.AlignVCenter)
            self.botones[clave] = boton
            self._textos[clave] = (texto, confirmar)
            if t.estado.startswith("Cancelando"):
                boton.setEnabled(False)
            elif confirmar and ventana.esta_confirmando(t, clave):
                self._modo_confirmar(clave, True)

    def _modo_confirmar(self, clave: str, activo: bool) -> None:
        boton = self.botones[clave]
        texto, confirmar = self._textos[clave]
        boton.setProperty("confirmar", "true" if activo else "false")
        boton.setText(confirmar if activo else texto)
        boton.style().unpolish(boton)
        boton.style().polish(boton)

    def _click(self, clave: str) -> None:
        _, confirmar = self._textos[clave]
        if confirmar and not self._ventana.esta_confirmando(self._t, clave):
            self._ventana.empezar_confirmacion(self._t, clave)
            self._modo_confirmar(clave, True)
            return
        for boton in self.botones.values():
            boton.setEnabled(False)
        self.botones[clave].setText("...")
        self._ventana.accion(self._t, clave)


def _titulo_seccion(texto: str, nota: str = "") -> QWidget:
    caja = QWidget()
    fila = QHBoxLayout(caja)
    fila.setContentsMargins(2, 8, 0, 0)
    titulo = QLabel(texto)
    titulo.setStyleSheet(f"font-size: {tema.TAMANO_TEXTO_TITULO}pt; font-weight: 600;")
    fila.addWidget(titulo)
    fila.addStretch(1)
    if nota:
        n = QLabel(nota)
        n.setObjectName("suave")
        fila.addWidget(n)
    return caja


# ---------------------------------------------------------------- ventana
class VentanaCola(QWidget):
    def __init__(self, ctx) -> None:  # noqa: ANN001
        super().__init__(None)
        self._ctx = ctx
        self._ultimo: list[imp.Impresora] | None = None
        self._confirmando: dict[tuple[str, int, str], QTimer] = {}
        self._activando: set[str] = set()   # impresoras esperando el permiso de Windows

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        panel = QWidget(self)
        panel.setObjectName("panel")
        contenedor = QVBoxLayout(self)
        contenedor.setContentsMargins(0, 0, 0, 0)
        # La ventana toma siempre el tamano justo de su contenido: crece y se
        # achica sola cuando aparecen o desaparecen trabajos.
        contenedor.setSizeConstraint(QLayout.SetFixedSize)
        contenedor.addWidget(panel)

        caja = QVBoxLayout(panel)
        caja.setContentsMargins(
            tema.PADDING_VENTANA, tema.PADDING_VENTANA,
            tema.PADDING_VENTANA, tema.PADDING_VENTANA,
        )
        caja.setSpacing(10)

        cabecera = QHBoxLayout()
        titulo = QLabel("Cola de impresion", panel)
        titulo.setObjectName("titulo")
        cabecera.addWidget(titulo)
        cabecera.addStretch(1)
        self._resumen = QLabel("Leyendo impresoras...", panel)
        self._resumen.setObjectName("suave")
        cabecera.addWidget(self._resumen)
        caja.addLayout(cabecera)

        # Lista con scroll: se reconstruye cuando cambia algo en las colas.
        self._lista = QWidget()
        self._lista_caja = QVBoxLayout(self._lista)
        self._lista_caja.setContentsMargins(0, 0, 4, 0)
        self._lista_caja.setSpacing(6)
        self._scroll = QScrollArea(panel)
        self._scroll.setWidget(self._lista)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.setFixedWidth(ANCHO)
        self._scroll.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
        caja.addWidget(self._scroll)

        self._mensaje = QLabel("", panel)
        self._mensaje.setObjectName("alerta")
        self._mensaje.setWordWrap(True)
        self._mensaje.hide()
        caja.addWidget(self._mensaje)

        pie = QHBoxLayout()
        nota = QLabel("Se actualiza sola mientras esta abierta", panel)
        nota.setObjectName("suave")
        pie.addWidget(nota)
        pie.addStretch(1)
        cerrar = QPushButton("Cerrar", panel)
        cerrar.clicked.connect(self.close)
        pie.addWidget(cerrar)
        caja.addLayout(pie)

        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self.close)
        QShortcut(QKeySequence(Qt.Key_F5), self).activated.connect(self.actualizar)

        self._trabajador = _Trabajador()
        self._trabajador.colas.connect(self._mostrar)
        self._trabajador.error.connect(self._mostrar_mensaje)
        self._trabajador.hecho.connect(self._al_terminar_accion)
        self._trabajador.cambio_en_spooler.connect(self.actualizar)

        # Avisos instantaneos de Windows + una consulta de respaldo cada tanto.
        self._vigia = imp.Vigia(self._trabajador.cambio_en_spooler.emit)
        self._reloj = QTimer(self)
        self._reloj.setInterval(tema.REFRESCO_COLA_MS)
        self._reloj.timeout.connect(self.actualizar)

        self._scroll.setFixedHeight(60)

    # ------------------------------------------------------------ refresco
    def actualizar(self) -> None:
        self._trabajador.leer()

    def showEvent(self, evento) -> None:  # noqa: N802, ANN001
        super().showEvent(evento)
        self.actualizar()
        self._vigia.iniciar()
        self._reloj.start()

    def hideEvent(self, evento) -> None:  # noqa: N802, ANN001
        self._reloj.stop()          # cerrada no consume nada
        self._vigia.detener()
        super().hideEvent(evento)

    def _mostrar_mensaje(self, texto: str) -> None:
        self._mensaje.setText(texto)
        self._mensaje.setVisible(bool(texto))
        self.layout().activate()
        self._ubicar()

    def _mostrar(self, impresoras: list) -> None:  # noqa: ANN001
        if impresoras == self._ultimo:
            return                  # nada cambio: no se toca la pantalla
        try:
            self._armar_lista(impresoras)
        except Exception as error:  # noqa: BLE001
            # Si algo falla al dibujar, NO se marca como mostrado: en la proxima
            # vuelta se reintenta, en vez de quedar congelado para siempre.
            from ..nucleo import registro
            registro.anotar_excepcion("Error al dibujar la cola de impresion")
            self._ultimo = None
            self._mostrar_mensaje(f"No se pudo mostrar la cola: {error}")
            return
        self._ultimo = impresoras   # solo si se dibujo entera

    def _agregar(self, widget: QWidget) -> None:
        """
        Suma un elemento a la lista y lo muestra YA. Si no, cuando la ventana
        esta visible Qt lo muestra recien en el proximo ciclo, y mientras
        tanto no cuenta para calcular el alto de la lista.
        """
        self._lista_caja.addWidget(widget)
        widget.show()

    def _armar_lista(self, impresoras: list) -> None:  # noqa: ANN001
        en_cola = sum(len(i.en_cola) for i in impresoras)
        impresos = sorted((t for i in impresoras for t in i.impresos),
                          key=lambda t: t.enviado or datetime.min, reverse=True)
        self._resumen.setText(
            f"{_plural(en_cola, 'trabajo')} en cola  ·  {_plural(len(impresoras), 'impresora')}")

        while self._lista_caja.count():
            item = self._lista_caja.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # --- en cola, por impresora --------------------------------------
        if not impresoras:
            vacio = QLabel("No hay impresoras instaladas")
            vacio.setObjectName("vacio")
            self._agregar(vacio)
        elif en_cola == 0:
            vacio = QLabel("No hay impresiones en cola")
            vacio.setObjectName("vacio")
            vacio.setAlignment(Qt.AlignCenter)
            self._agregar(vacio)

        for i in impresoras:
            self._lista_caja.addSpacing(4)
            self._agregar(self._encabezado(i))
            if i.error:
                error = QLabel(i.error)
                error.setObjectName("alerta")
                error.setWordWrap(True)
                self._agregar(error)
            for t in i.en_cola:
                self._agregar(_FilaTrabajo(
                    t, self, _detalle_en_cola(t),
                    [("cancelar", "Cancelar", "¿Seguro?", "cancelar")]))

        # --- historial ---------------------------------------------------
        con_historial = [i for i in impresoras if i.conserva]
        horas = imp.HORAS_HISTORIAL
        periodo = "ultimas 24 h" if horas == 24 else f"ultimas {horas:g} h"
        self._agregar(_titulo_seccion("Historial", periodo if con_historial else ""))
        if not con_historial:
            ayuda = QLabel(
                "Para ver lo impreso y poder repetirlo, apreta 'Activar historial' "
                "en una impresora. Windows te va a pedir permiso una sola vez.")
            ayuda.setObjectName("suave")
            ayuda.setWordWrap(True)
            self._agregar(ayuda)
        elif not impresos:
            nada = QLabel("Todavia no se imprimio nada en las impresoras con historial.")
            nada.setObjectName("suave")
            self._agregar(nada)
        for t in impresos:
            self._agregar(_FilaTrabajo(
                t, self, _detalle_impreso(t),
                [("repetir", "Repetir", "¿Repetir?", "repetir"),
                 ("quitar", "Quitar", None, "enlace")],
                mostrar_estado=False))
        self._lista_caja.addStretch(1)

        # Alto: lo que ocupe el contenido, con un tope (despues, scroll).
        # activate() obliga al layout a acomodar los elementos nuevos ya, si
        # no el tamano que devuelve todavia es el de la lista vacia.
        self._lista_caja.activate()
        alto = min(self._lista_caja.sizeHint().height() + 4, ALTO_MAXIMO_LISTA)
        self._scroll.setFixedHeight(alto)
        self.layout().activate()
        self._ubicar()

    def _encabezado(self, i: imp.Impresora) -> QWidget:
        """Nombre, estado, cuantos en cola, historial y 'Ver en Windows'."""
        caja = QWidget()
        fila = QHBoxLayout(caja)
        fila.setContentsMargins(2, 0, 0, 0)
        fila.setSpacing(8)
        nombre = QLabel(i.nombre)
        nombre.setStyleSheet("font-weight: 600;")
        nombre.setToolTip(i.nombre)
        fila.addWidget(nombre)
        if i.estado:
            chip = QLabel(i.estado)
            chip.setObjectName("chipAlerta" if i.con_problema else "chip")
            fila.addWidget(chip)
        fila.addStretch(1)
        if i.en_cola:
            resumen = QLabel(f"{len(i.en_cola)} en cola")
            resumen.setObjectName("suave")
            fila.addWidget(resumen)
        if i.fisica and not i.conserva:
            activar = QPushButton(
                "Esperando permiso..." if i.nombre in self._activando else "Activar historial")
            activar.setObjectName("enlace")
            activar.setCursor(Qt.PointingHandCursor)
            activar.setEnabled(i.nombre not in self._activando)
            activar.setToolTip(
                "Activa 'Conservar documentos impresos' en Windows para tener "
                "historial y poder repetir impresiones. Pide permiso de administrador.")
            activar.clicked.connect(lambda: self._activar_historial(i.nombre))
            fila.addWidget(activar)
        enlace = QPushButton("Ver en Windows")
        enlace.setObjectName("enlace")
        enlace.setCursor(Qt.PointingHandCursor)
        enlace.setToolTip("Abre la cola clasica de Windows de esta impresora")
        enlace.clicked.connect(lambda: imp.abrir_cola_de_windows(i.nombre))
        fila.addWidget(enlace)
        return caja

    # ------------------------------------------------------------ acciones
    def esta_confirmando(self, t: imp.Trabajo, accion: str) -> bool:
        return (t.impresora, t.id, accion) in self._confirmando

    def empezar_confirmacion(self, t: imp.Trabajo, accion: str) -> None:
        """El primer click arma la confirmacion; se desarma sola a los 3 s."""
        clave = (t.impresora, t.id, accion)
        reloj = QTimer(self)
        reloj.setSingleShot(True)
        reloj.timeout.connect(lambda: self._desarmar(clave))
        reloj.start(SEGUNDOS_PARA_CONFIRMAR * 1000)
        self._confirmando[clave] = reloj

    def _desarmar(self, clave: tuple[str, int, str]) -> None:
        self._confirmando.pop(clave, None)
        self._ultimo = None         # fuerza a redibujar el boton normal
        self.actualizar()

    def accion(self, t: imp.Trabajo, accion: str) -> None:
        reloj = self._confirmando.pop((t.impresora, t.id, accion), None)
        if reloj:
            reloj.stop()
        funcion = {"cancelar": imp.cancelar, "quitar": imp.cancelar,
                   "repetir": imp.reimprimir}[accion]
        self._trabajador.ejecutar(accion, funcion, t.impresora, t.id)

    def _activar_historial(self, impresora: str) -> None:
        self._activando.add(impresora)
        self._ultimo = None
        self.actualizar()
        self._trabajador.ejecutar("activar:" + impresora, imp.activar_conservar, impresora)

    def _al_terminar_accion(self, accion: str, error: str) -> None:
        if accion.startswith("activar:"):
            self._activando.discard(accion.split(":", 1)[1])
        if error:
            self._mostrar_mensaje(error)
        else:
            self._mostrar_mensaje("")
            avisos = {"cancelar": "Impresion cancelada", "quitar": "Quitado del historial",
                      "repetir": "Enviado a imprimir de nuevo"}
            self._ctx.avisar(avisos.get(accion, "Historial activado"))
        self._ultimo = None
        self.actualizar()

    # ------------------------------------------------------------ ubicacion
    def _ubicar(self) -> None:
        """
        Aparece pegada a la barra, como un menu que se despliega de ella:
        si la barra esta abajo a la derecha, la ventana sale justo encima.
        """
        from ..nucleo import pantalla as pant

        area = pant.pantalla_del_mouse().availableGeometry()
        alto_barra = tema.TAMANO_BOTON + 2 * tema.PADDING_BARRA
        separacion = 10
        pos = tema.POSICION_BARRA
        mx, my = tema.MARGEN_PANTALLA_X, tema.MARGEN_PANTALLA_Y

        if pos.endswith("derecha"):
            x = area.right() - self.width() - mx + 1
        elif pos.endswith("izquierda"):
            x = area.left() + mx
        else:
            x = area.center().x() - self.width() // 2

        if pos.startswith("abajo"):
            y = area.bottom() - my - alto_barra - separacion - self.height() + 1
        elif pos.startswith("arriba"):
            y = area.top() + my + alto_barra + separacion
        else:
            y = area.center().y() - self.height() // 2

        x = max(area.left(), min(x, area.right() - self.width()))
        y = max(area.top(), min(y, area.bottom() - self.height()))
        self.move(x, y)

    def closeEvent(self, evento) -> None:  # noqa: N802, ANN001
        self._reloj.stop()
        self._vigia.detener()
        for reloj in self._confirmando.values():
            reloj.stop()
        if self in _abierta:
            _abierta.remove(self)
        super().closeEvent(evento)

    # ------------------------------------------------------------ publico
    @classmethod
    def abrir(cls, ctx) -> "VentanaCola":  # noqa: ANN001
        ventana = _abierta[0] if _abierta else cls(ctx)
        if ventana not in _abierta:
            _abierta.append(ventana)
        ventana._ubicar()
        ventana.show()
        ventana.raise_()
        ventana.activateWindow()
        return ventana
