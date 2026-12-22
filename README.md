# MToolBar

Cinco herramientas rápidas al lado del reloj de Windows:

| Tecla | Herramienta | Qué hace |
|---|---|---|
| `1` | **Captura de pantalla** | Seleccionás un área: se copia al portapapeles y se guarda como PNG. |
| `2` | **Lector de QR y códigos de barras** | Seleccionás un código en pantalla (o cargás una imagen) y te muestra el contenido, con Copiar y Abrir. |
| `3` | **Copiar texto (OCR)** | Seleccionás un área y copia el texto, aunque sea una imagen o un plano escaneado. Las tablas se pueden pegar en Excel. |
| `4` | **Capturar y anotar** | Flechas, recuadros, números, texto y pixelado para tapar información. |
| `5` | **Regla de pantalla** | Mide distancias y ángulos. Con una medida conocida, pasa todo a milímetros. |

No se conecta a internet: todo pasa en tu PC.

---

## 1. Instalar

Funciona en **Windows 10 (versión 1809 o posterior) y Windows 11, de 64 bits**.
No hace falta tener Python ni ser administrador.

- **Instalador** — `MToolBar-Setup-1.1.0.exe`. Crea el acceso en el menú Inicio y,
  si querés, arranca con Windows. Para actualizar, se corre el instalador nuevo
  encima. Se desinstala desde *Configuración → Aplicaciones*; las capturas guardadas
  no se borran.
- **Portable** — `MToolBar-Portable.exe`. Un solo archivo, sin instalar. Tarda 1 o 2
  segundos más en abrir.

La primera vez, Windows puede mostrar **"Windows protegió tu PC"**, porque el
programa no tiene firma digital: *Más información → Ejecutar de todas formas*. En PCs
de empresa, sistemas puede tenerlo bloqueado.

## 2. Usar

- **Click en el ícono** al lado del reloj, o **`Ctrl + Shift + Espacio`** → abre la
  barra. Si no ves el ícono, está en la flechita `^`; arrastralo afuera para fijarlo.
- **`1`** a **`5`** → elige la herramienta. **`Esc`** o click afuera → cierra.
- **Click derecho en un botón** → más opciones: capturar el monitor completo, abrir la
  carpeta de capturas, leer un código o un texto desde una imagen, anotar la última
  imagen copiada.

Al seleccionar un área: **arrastrar** para elegirla, **Enter** o **doble click** para
el monitor completo, **Esc** o **click derecho** para cancelar.

**Copiar texto.** Usa el lector de Windows, sin internet. Confunde caracteres parecidos
(`5`/`S`, `0`/`O`/`Ø`) y puede perder comas: **compará siempre números y códigos** con la
imagen que aparece al lado. Cuanto más grande se vea el texto en pantalla, mejor lee.

**Anotar.** Teclas `F` flecha, `R` recuadro, `N` número, `T` texto, `P` tapar. `Shift`
endereza la flecha, `Ctrl+Z` deshace, `Ctrl+C` copia y cierra, `Ctrl+S` guarda.

**Regla.** Arrastrá para medir (`Shift`: línea recta); el ángulo son tres clicks, empezando
por el vértice. Para tener milímetros, medí algo conocido, escribí cuánto es y tocá *Fijar
escala*. La escala vale solo para ese zoom, por eso se borra al cerrar. Click derecho borra
la última medida. Son medidas aproximadas: no reemplazan una cota.

En **Ajustes** (el último botón) se cambian la carpeta de capturas, el guardado
automático, el atajo y el inicio con Windows.

| Problema | Solución |
|---|---|
| El atajo no abre la barra | Lo usa otro programa. La app avisa al arrancar; elegí otro en Ajustes. |
| "No se encontró ningún código" | Seleccioná con un poco de margen alrededor, o agrandá el código en pantalla. |
| "Windows no tiene instalado el reconocimiento de texto" | *Configuración → Hora e idioma → Idioma*: agregá español con sus funciones opcionales. |
| Algo falla | Los errores quedan en `%LOCALAPPDATA%\MToolBar\registro.log`. |

---

## 3. Cambiar el diseño

**`run.bat`** abre la app desde el código (la primera vez prepara el entorno; necesita
[Python](https://www.python.org/downloads/)). Cerrá antes la versión instalada: solo
puede haber una copia abierta.

Todo lo visual está en [`mtoolbar/tema.py`](mtoolbar/tema.py): se edita, se guarda y se
vuelve a abrir la app. Los colores son `"#RRGGBB"` o `"#AARRGGBB"` (`AA` es la
transparencia: `00` invisible, `FF` opaco).

| Constante | Qué afecta |
|---|---|
| `COLOR_FONDO_BARRA` / `COLOR_BORDE_BARRA` | Fondo y borde de la barra |
| `COLOR_ICONO` / `COLOR_ICONO_HOVER` | Color de los íconos |
| `COLOR_ACENTO` | Rectángulo de selección y botón principal |
| `RADIO_BARRA`, `TAMANO_BOTON`, `TAMANO_ICONO` | Formas y tamaños |
| `POSICION_BARRA` | Dónde aparece: `"abajo-derecha"`, `"arriba-centro"`, `"mouse"`… |
| `FUENTE` / `TAMANO_TEXTO` | Tipografía |
| `COLOR_OSCURECER` | Cuánto se oscurece la pantalla al seleccionar |

Los íconos son SVG de 24×24 en [`mtoolbar/recursos/iconos`](mtoolbar/recursos/iconos).
Reemplazá el archivo conservando el nombre; el color no importa, lo pone el tema.

## 4. Agregar una herramienta

1. Creá `mtoolbar/herramientas/color.py`:

   ```python
   from ..nucleo.herramienta import Herramienta, registrar


   @registrar
   class Cuentagotas(Herramienta):
       id = "color"
       nombre = "Copiar un color"
       icono = "color.svg"
       atajo_local = "6"
       orden = 60

       def ejecutar(self, ctx):
           imagen = ctx.seleccionar_area()      # None si se canceló
           if imagen is None:
               return
           color = imagen.toImage().pixelColor(0, 0).name().upper()
           ctx.copiar_texto(color)
           ctx.avisar(f"Copiado {color}")
   ```

2. Poné `color.svg` en `mtoolbar/recursos/iconos/`.
3. Agregá `from . import color   # noqa: F401` en `mtoolbar/herramientas/__init__.py`.

Lo que ofrece `ctx` está en [`mtoolbar/nucleo/contexto.py`](mtoolbar/nucleo/contexto.py).

## 5. Generar el instalador

1. Una sola vez: `winget install JRSoftware.InnoSetup --scope user`
2. Subí `APP_VERSION` en [`mtoolbar/__init__.py`](mtoolbar/__init__.py) (es el único
   lugar donde va la versión).
3. Doble click en **`build.bat`**.

Deja en `dist` el instalador y el portable, después de probar los dos ejecutables. La
misma prueba se puede correr en otra PC con `MToolBar.exe --autoprueba`: el resultado
queda en `autoprueba.txt`, al lado del `.exe`.

[`MToolBar.spec`](MToolBar.spec) decide qué partes de Qt entran en el paquete e
[`instalador.iss`](instalador.iss) qué hace el instalador.
