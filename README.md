# PoE2 Build Importer

[![CI](https://github.com/berengo-dev/PoE2_Builder/actions/workflows/build-windows.yml/badge.svg?branch=main)](https://github.com/berengo-dev/PoE2_Builder/actions/workflows/build-windows.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3](https://img.shields.io/badge/python-3.x-blue.svg)](https://www.python.org/)
[![Plataformas](https://img.shields.io/badge/plataformas-Linux%20%7C%20Windows-lightgrey.svg)]()

De una guía de build a tu setup completo de **Path of Exile 2** en un solo
comando. Tú le das un archivo `.build` (el formato oficial del Build Planner,
exportado por MaxRoll, Mobalytics, poeplanner o poe.ninja) y la herramienta lo
reparte donde hace falta: **el juego**, **Path of Building 2** y tu **filtro
de objetos**.

100 % determinista: sin decisiones mágicas ni llamadas a servicios externos
no declarados. Cada paso imprime lo que hace y por qué.

## Qué hace

| Destino | Acción | Resultado |
|---------|--------|-----------|
| **Juego** (PoE 2) | Copia el `.build` a la carpeta `BuildPlanner` del cliente | La build aparece en el Build Planner in-game tras reiniciar el juego |
| **Path of Building 2** | Genera un XML de build completo en tu carpeta de PoB | Specs de árbol por etapa de nivel, Skill Sets por variante y Notes con la chuleta de equipo, skills y nodos puente |
| **Filtro de objetos** *(opcional)* | Instala tu `.filter` y lo selecciona en el ini del juego | Filtro activo sin tocar nada a mano (o descarga un tier de NeverSink por ti) |

El XML de PoB se puede re-exportar como código para **Exile Compass**
(Import/Export → Copy code), que es donde se consulta la build mientras juegas.

## Instalación

### Linux

```sh
git clone https://github.com/berengo-dev/PoE2_Builder.git
ln -s "$(pwd)/PoE2_Builder/poe2-import-build.py" ~/.local/bin/poe2-import-build
```

Requisitos: Python 3 estándar, **sin dependencias externas**. Para la interfaz
gráfica hace falta Tkinter (en Arch: `sudo pacman -S tk`; en la mayoría de
distros ya viene con `python3-tk`).

### Windows (`.exe`, sin instalar nada)

1. Entra en **Actions** → **build-windows-exe** → la ejecución más reciente
   (verde) → sección **Artifacts** al final de la página.
2. Descarga **PoE2BuildImporter-windows** y descomprímelo: dentro está
   `PoE2BuildImporter.exe`, autocontenido y portable. Doble clic y listo.

> **Nota SmartScreen**: los `.exe` generados con PyInstaller no llevan firma
> de código, así que Windows puede mostrar *"Windows protegió tu equipo"* la
> primera vez. Es el falso positivo típico de binarios sin firmar:
> *Más información* → *Ejecutar de todas formas*. Ejecuta solo binarios que
> vengan de este repo o de quien te lo haya pasado.

Cada `.exe` lleva grabado el commit con el que fue compilado: al abrir la GUI
comprueba en segundo plano si `main` del repo tiene algo más nuevo y, en ese
caso, lo indica en el log. Sin red, el aviso no aparece y todo funciona igual.
No hay auto-actualización: quien te entregó el exe te pasará el siguiente.

## Uso

```sh
# La guinda: un .build → juego + PoB
poe2-import-build ~/Downloads/mi-build.build

# Varias variantes de la MISMA guía → una sola build fusionada en PoB
poe2-import-build ~/Downloads/Infernal-Legion-*.build

# + filtro de objetos (tú entregas el .filter)
poe2-import-build mi-build.build --filter neverSink-regular.filter

# + NeverSink descargado directamente (tier 0-6 o nombre exacto)
poe2-import-build mi-build.build --neversink 1

# Solo el juego, sin PoB
poe2-import-build mi-build.build --no-pob

# Interfaz gráfica
poe2-import-build --gui
```

### Opciones

| Opción | Descripción |
|--------|-------------|
| `build_files ...` | Uno o varios `.build` (mismo comando = misma guía → fusión) |
| `--gui` | Abre la interfaz gráfica |
| `--filter FILE` | Instala un `.filter` de objetos (repetible; el último queda seleccionado en el juego) |
| `--neversink TIER` | Descarga un tier oficial de NeverSink PoE2 (`0`–`6`, p. ej. `1` o `1-REGULAR`) y lo instala como `--filter` (repetible) |
| `--no-filter-select` | Copia los filtros pero no toca el ini del juego |
| `--no-game` | No copia nada al juego (práctico para probar la generación de XML) |
| `--no-pob` | Solo juego: no genera el XML de PoB (automático si no detecta PoB instalado) |
| `--out-dir DIR` | Carpeta de salida alternativa para el XML |
| `--gamedir DIR` | Carpeta del juego explícita (dueña de `BuildPlanner` y del ini) |
| `--pob-root DIR` | Raíz de datos de Path of Building |
| `--buildplanner DIR` | Carpeta `BuildPlanner` explícita |
| `--tree-version V` | Versión de árbol de PoB concreta (p. ej. `1_0`) |
| `--refresh-data` | Refresca la tabla de IDs de pasivas (se auto-refresca si tiene >14 días) |
| `--dry-run` | Muestra lo que haría sin escribir nada |

## Modo fusión (multi-variante)

MaxRoll exporta **una variante por archivo** (`Campaign`, `Mapping`,
`Endgame`…). Si descargas varias variantes de la misma guía, pásaselas todas
en un mismo comando y obtienes **una sola build en PoB** con las variantes
ordenadas por nivel: cada una aporta su Spec (`Variante · Nivel lo-hi`) y su
Skill Set (`Variante · Nivel lo+`), y las Notes se deduplican.

```sh
poe2-import-build ~/Downloads/Infernal-Legion-*.build   # 6 specs ordenadas
```

Si las importas de una en una obtendrás builds separadas — normalmente no es
lo que quieres. Y ojo: solo junta variantes de la **misma** guía; fusionar
guías distintas mezcla árboles inconexos.

El modelo de etapas es de **cobertura por intervalo** (`level_interval`), no
acumulativo: soporta guías con *respecs* (nodos que se quitan en niveles
altos) sin ensuciar las specs de nivel bajo.

## Interfaz gráfica

`poe2-import-build --gui` (o doble clic en el `.exe` de Windows): elige uno o
varios `.build`, añade filtros o descarga un tier de NeverSink desde el
desplegable, revisa las carpetas autodetectadas y pulsa **Importar**.

- La ventana **no contiene lógica de importación**: lanza exactamente el
  mismo CLI que se prueba con los tests y muestra su salida en el log.
- **Recuerda tus carpetas y opciones** entre sesiones en un config portable
  (`PoE2BuildImporter.json`) junto al ejecutable; bórralo para volver a los
  valores por defecto.
- Cada importación escribe `PoE2BuildImporter.log` (con versión y fecha en la
  cabecera) y el botón **Copiar log** lo lleva entero al portapapeles — ideal
  para reportar un problema pegando el log.
- Sin PoB en la máquina, la casilla "Sin XML de PoB" viene marcada y todo
  funciona en modo juego.

## Path of Building: qué genera

Un XML de build en `RustyPathOfBuilding2/userdata/Path of Building (PoE2)/Builds`:

- **Specs por etapa de nivel** (`Nivel lo-hi`, o `Variante · Nivel lo-hi` en
  fusión), incluidos los **nodos puente** que la guía no lista pero el árbol
  necesita (detectados con BFS sobre los datos de árbol de PoB).
- **Skill Sets** por etapa con las gems y supports de la guía.
- **Notes**, la chuleta completa:
  - `EQUIPO POR NIVEL` — uniques fijados por el autor por variante y rango de
    nivel, y stats objetivo por slot (`Required:` / `Optional:`).
  - `SKILLS POR NIVEL` — gems y supports en orden de asignación.
  - Descripción de la guía, orden de nodos y nodos puente detectados.

Si una pasiva o gem no existe aún en los datos de PoB (parche nuevo), se omite
y se avisa en la salida; la build se genera igualmente.

## Filtros de objetos

- Los `.filter` van en la **raíz** de `My Games/Path of Exile 2` (junto a
  `BuildPlanner`), **no** en `OnlineFilters/` — error clásico que hace que el
  juego no los vea.
- El filtro seleccionado se guarda como `item_filter=` en
  `poe2_production_Config.ini`. El cliente relee el ini al arrancar y lo
  reescribe al salir, así que la herramienta **solo lo toca con el juego
  cerrado**; si detecta PoE2 en marcha, no lo escribe y te avisa.
- `--neversink` descarga del repo oficial [NeverSinkDev/NeverSink-Filter-for-PoE2]
  el tier exacto que pidas (todos los tiers se resuelven antes de descargar
  nada; sin red o sin tier válido, no se escribe un byte).
- Si el juego no muestra el filtro ya activo, se elige una vez en
  Options → Game → Item Filter.

## Requisitos y datos

- Python 3 estándar, sin dependencias externas.
- [Rusty Path of Building 2](https://github.com/meehl/rusty-path-of-building)
  con sus datos (`~/.local/share/RustyPathOfBuilding2`) para el XML; sin él,
  la importación se ajusta sola a modo juego.
- Caché `data/passives_default.json` (tabla de IDs de pasivas de GGG,
  extraída del export RePoE): se descarga sola la primera vez y se refresca
  con `--refresh-data` o al superar 14 días.
- Árboles nuevos de PoB que solo publican `tree.lua` se parsean
  directamente (soporte PoE 2 1.0 incluido).

## Tests

9 suites deterministas en `tests/` (`python3 tests/test_<x>.py`): fusión y
etapas, instalación y selección de filtros, lógica de la GUI (headless),
descarga NeverSink, packaging del exe, rutas por SO, grafo de árbol
(aristas colgantes incluidas) y aviso de versión.

Nota: el check "last wins" de `test_filter.py` se salta si PoE2 está en
marcha — es la guardia correcta: nunca se toca el ini del juego con el
cliente abierto.

## Limitaciones honestas

- Los `.build` solo guardan *pistas* de equipo (tipo de base, stats
  objetivo, nombre del unique). No hay afijos ni tiradas, así que el XML no
  genera `<Items>` en PoB: sin datos reales no habría cálculo, y el detalle
  completo vive en el Build Planner del juego y en las Notes.
- PoE 2 no permite importar builds al juego de otra forma: el `.build` es la
  vía oficial. El XML de PoB es para planificar y exportar a Exile Compass
  (que no muestra las Notes: por eso la chuleta también va en los nombres de
  Spec/Skill Set).
- La exportación de MaxRoll es client-side (un archivo por variante); no hay
  endpoint público para automatizar la descarga de guías.

## Agradecimientos

- [MaxRoll](https://maxroll.gg/poe2), [Mobalytics](https://mobalytics.gg/poe2)
  y [poe.ninja](https://poe.ninja/poe2/builds) — guías y formato `.build`.
- [PathOfBuildingCommunity/PathOfBuilding-PoE2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
  — datos de árbol y gems.
- [NeverSinkDev/NeverSink-Filter-for-PoE2](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2)
  — filtros de objetos.
- RePoE / chesler410 — tabla de IDs de pasivas de GGG.
- Probado con guías reales de MaxRoll (Martial Artist, Infernal Legion con 5
  variantes fusionadas) y Mobalytics (Ice Strike Storm Wave).

## Licencia

[MIT](LICENSE) — haz lo que quieras, sin garantías.
