# -*- coding: utf-8 -*-
"""
Las herramientas de la barra.

Para AGREGAR UNA HERRAMIENTA NUEVA:
  1. Crea un archivo en esta carpeta (por ejemplo  color.py ).
  2. Pone su icono SVG en  mtoolbar/recursos/iconos/ .
  3. Agrega una linea de import aca abajo.
La barra se arma sola con lo que encuentre registrado.
"""

from . import captura     # noqa: F401
from . import codigos     # noqa: F401
from . import texto       # noqa: F401
from . import anotar      # noqa: F401
from . import regla       # noqa: F401
