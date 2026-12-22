# -*- coding: utf-8 -*-
"""
ARRANQUE DE LA APP.

Levanta Qt, el icono de la bandeja, el atajo global y la barra flotante, y se
queda esperando en segundo plano. No abre ninguna ventana al iniciar.

Para ejecutar:  python -m mtoolbar     (o doble click en run.bat)
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QSharedMemory, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from . import APP_NOMBRE, tema
from .config import Config
from .nucleo import inicio_windows, instancia
from .nucleo.atajo import AtajoGlobal
from .nucleo.bandeja import Bandeja
from .nucleo.barra import Barra
from .nucleo.contexto import Contexto
from .nucleo.herramienta import Herramienta

# Importar el paquete de herramientas las registra en el REGISTRO.
from . import herramientas  # noqa: F401  (el import tiene efecto secundario)


class Aplicacion:
    """Une todas las piezas: bandeja + barra + atajo + preferencias."""

    def __init__(self, argv: list[str]) -> None:
        self.qapp = QApplication(argv)
        self.qapp.setApplicationName(APP_NOMBRE)
        self.qapp.setApplicationDisplayName(APP_NOMBRE)
        self.qapp.setOrganizationName(APP_NOMBRE)
        # Sin esto la app se cerraria al cerrar la ultima ventana.
        self.qapp.setQuitOnLastWindowClosed(False)
        self.qapp.setFont(QFont(tema.FUENTE, tema.TAMANO_TEXTO))
        self.qapp.setStyleSheet(tema.qss())

        self.config = Config()
        self.ctx = Contexto(self.config, self)
        self.barra = Barra(self.ctx)
        self.ventana_ajustes = None

        if not QSystemTrayIcon.isSystemTrayAvailable():
            QMessageBox.critical(
                None, APP_NOMBRE,
                "Windows no está mostrando la bandeja del sistema, así que la app "
                "no tendría dónde vivir."
            )
            raise SystemExit(1)

        self.bandeja = Bandeja(self)
        self.bandeja.show()

        self.atajo = AtajoGlobal(self.mostrar_barra)
        atajo_ok = self.aplicar_atajo()

        # Si alguien abre la app de nuevo (desde el menu Inicio, por ejemplo),
        # la segunda copia se cierra y le pide a esta que muestre la barra.
        self.barra.winId()
        self._oyente = instancia.Oyente(self.mostrar_barra)
        self.qapp.installNativeEventFilter(self._oyente)

        inicio_windows.reparar()
        QTimer.singleShot(400, lambda: self._presentarse(atajo_ok))

    def _presentarse(self, atajo_ok: bool) -> None:
        """La primera vez muestra la barra; siempre avisa si el atajo no anda."""
        atajo = self.config.atajo
        if not atajo_ok:
            self.ctx.avisar(f"Otro programa usa {atajo}. Elegí otro atajo en Ajustes")
        if self.config.primera_vez:
            self.config.primera_vez = False
            self.mostrar_barra()
            if atajo_ok and atajo:
                self.ctx.avisar(f"{APP_NOMBRE} vive al lado del reloj. Se abre con {atajo}")

    # ------------------------------------------------------------------- barra
    def mostrar_barra(self) -> None:
        self.barra.mostrar()

    def ocultar_barra(self) -> None:
        self.barra.hide()

    def alternar_barra(self) -> None:
        if self.barra.isVisible():
            self.barra.hide()
        else:
            self.barra.mostrar()

    def ejecutar_herramienta(self, herramienta: Herramienta) -> None:
        """Usado desde el menu de la bandeja."""
        self.barra.hide()
        QTimer.singleShot(90, lambda: herramienta.ejecutar(self.ctx))

    # ----------------------------------------------------------------- ajustes
    def abrir_ajustes(self) -> None:
        from .ventanas.ajustes import VentanaAjustes
        from .nucleo import pantalla as pant

        if self.ventana_ajustes is None:
            self.ventana_ajustes = VentanaAjustes(self)
            area = pant.pantalla_del_mouse().availableGeometry()
            self.ventana_ajustes.move(
                area.center().x() - self.ventana_ajustes.width() // 2,
                area.center().y() - self.ventana_ajustes.height() // 2,
            )
        self.ventana_ajustes.show()
        self.ventana_ajustes.raise_()
        self.ventana_ajustes.activateWindow()

    def aplicar_atajo(self) -> bool:
        """(Re)registra el atajo global. False si la combinacion esta ocupada."""
        return self.atajo.aplicar(self.config.atajo)

    # -------------------------------------------------------------------- salir
    def salir(self) -> None:
        self.atajo.quitar()
        self.bandeja.hide()
        self.qapp.quit()

    def correr(self) -> int:
        return self.qapp.exec()


def _ya_esta_abierta() -> QSharedMemory | None:
    """
    Evita que queden dos iconos en la bandeja.

    Reserva un pedacito de memoria con un nombre fijo: si ya estaba reservado,
    significa que otra copia de la app esta corriendo. Hay que conservar el
    objeto devuelto mientras la app vive, por eso se retorna.
    """
    memoria = QSharedMemory(f"{APP_NOMBRE}-instancia-unica")
    if memoria.attach():
        memoria.detach()
        return None
    return memoria if memoria.create(1) else None


def main() -> int:
    from .nucleo import registro

    registro.instalar()
    testigo = _ya_esta_abierta()
    if testigo is None:
        # Ya hay una copia andando: que muestre su barra.
        instancia.despertar()
        return 0
    app = Aplicacion(sys.argv)
    app.testigo = testigo
    return app.correr()


if __name__ == "__main__":
    raise SystemExit(main())
