# poe2-import-build

Importa un archivo `.build` (formato Build Planner oficial de PoE 2, exportado
por MaxRoll, Mobalytics, poeplanner, etc.) en tu setup local de una sola pasada:

1. **Juego**: lo copia a la carpeta `BuildPlanner` del prefijo de Steam/Proton
   de Path of Exile 2 (aparece en el Build Planner del juego tras reiniciar el
   cliente).
2. **Path of Building 2**: genera un XML de build en
   `RustyPathOfBuilding2/userdata/Path of Building (PoE2)/Builds` con:
   - una Spec de árbol acumulativa por etapa de nivel (`level_interval`),
   - un Skill Set por etapa con las gems y supports de la guía,
   - sección `EQUIPO POR NIVEL` en Notes: uniques fijados por el autor
     (`unique_name`) por variante y rango de nivel, más los stats objetivo de
     los rares (`Required:` / `Optional:` de `inventory_slots`),
   - chuleta en Notes: skills+supports por nivel, orden de asignación de
     pasivas, descripción de la guía y nodos puente detectados.
3. Imprime el resumen y el tip para Exile Compass (Import/Export → Copy code).

Opcionalmente, con `--filter` instala también el **filtro de objetos** de la
build en el juego (tú entregas el `.filter`; la herramienta solo lo coloca):

- Copia cada `.filter` a la raíz de `My Games/Path of Exile 2` (junto a
  `BuildPlanner`, **no** dentro de `OnlineFilters`, donde el juego no los ve).
- Selecciona el último `--filter` pasado escribiendo `item_filter=` en
  `poe2_production_Config.ini` (solo con el juego cerrado: el cliente relee
  el ini al arrancar y lo reescribe al salir; si detecta PoE2 en marcha, no lo
  toca y te avisa). Con `--no-filter-select` copia pero no toca el ini.
- Añade una sección `FILTRO DE OBJETOS` a las Notes del XML de PoB con los
  filtros instalados y cuál queda seleccionado.

## Uso

```sh
poe2-import-build ~/Downloads/mi-build.build
poe2-import-build mi-build.build --no-game --out-dir /tmp/prueba
poe2-import-build mi-build.build --refresh-data   # actualizar tabla de IDs
poe2-import-build builds/*.build --filter neverSink-regular.filter
poe2-import-build mi-build.build --neversink 1
                   # descarga NeverSink tier 1-REGULAR del repo oficial y lo
                   # instala como --filter (también 0-6 o el nombre exacto)
poe2-import-build mi-build.build --filter lvl.filter --filter endgame.filter
                   # los dos se instalan; 'endgame' queda seleccionado
poe2-import-build mi-build.build --no-pob
                   # solo juego: copia el .build (+ filtros) y NO genera XML
poe2-import-build --gui
                   # interfaz gráfica sencilla (ver más abajo)
poe2-import-build --help
```

### Interfaz gráfica (`--gui`)

`poe2-import-build --gui` abre una ventana sencilla: elige uno o varios
`.build`, añade filtros `.filter` si quieres, revisa las carpetas
autodetectadas y pulsa **Importar**. El log de la consola aparece en la
propia ventana. La ventana no contiene lógica de importación: lanza
exactamente el mismo CLI probado (mismas funciones, mismos tests) y muestra
su salida. Sin PoB en la máquina, la casilla "Sin XML de PoB" viene ya
marcada. Requiere un Python con Tkinter (el `.exe` de Windows lo incluye;
en Arch Linux: `sudo pacman -S tk`).

Sin Path of Building en la máquina (o sin sus datos en `--pob-root`), la
importación **se ajusta sola**: copia el `.build` al BuildPlanner del juego,
instala los filtros si los hay, y omite el XML de PoB con un aviso — mismo
comportamiento que `--no-pob`. El exit code es 0.

Para el filtro de objetos, la GUI ofrece además **Descargar NeverSink**: un
desplegable con los 7 tiers oficiales (0-SOFT … 6-UBER-PLUS-STRICT); el
tier elegido se descarga del repo oficial y se instala como un `--filter`
más (repite o combina con filtros propios; el último queda seleccionado).
Sin red, el error es limpio y no se escribe nada.

La GUI recuerda tus carpetas y opciones entre sesiones en un config
portátil (`PoE2BuildImporter.json`) junto al ejecutable — junto al `.exe`
en Windows, junto al script en Linux — y se puede borrar para volver a los
defectos. Cada importación escribe además `PoE2BuildImporter.log` (se
sobreescribe por ejecución) con la versión y fecha en la primera línea, y
el botón **Copiar log** lleva todo el log al portapapeles para compartirlo
con quien te dé soporte. La versión de la herramienta se muestra en el
título de la ventana.

### Modo fusión (multi-variante)

MaxRoll exporta una variante por archivo (`Hollow Palm Campaign`, `Mapping`,
`Endgame`...). **REGLA: si descargas varios `.build` de la misma guía,
pásaselos TODOS en un mismo comando para obtener la build final completa** —
un solo XML con las variantes ordenadas por nivel:

```sh
poe2-import-build ~/Downloads/Infernal-Legion-*.build
```

Cada variante aporta sus Specs (`Variante · Nivel lo-hi`) y un Skill Set
(`Variante · Nivel lo+`), y las notas se deduplican (fuentes y descripciones
repetidas). Si pasas los archivos de uno en uno obtendrás builds separadas
en PoB — normalmente no es lo que quieres.

Con un solo archivo se comporta igual que siempre (Specs/SkillSets por etapa
de nivel de ese archivo).

Nota: solo junta en un mismo comando archivos de la MISMA guía; fusionar
builds de guías distintas mezclaría árboles inconexos.

## Para tu amigo: el `.exe` de Windows

Un `.exe` de Windows no se puede compilar desde Linux; lo genera **GitHub
Actions** en una máquina virtual Windows (repo privado, gratuito):

1. Sube este repo a tu GitHub y empuja la rama (p. ej.
   `git push -u origin feature/poe2-import-gui`).
2. En GitHub → **Actions** → **build-windows-exe** se dispara solo con el push
   (o usa *Run workflow*).
3. En ~2-3 min la ejecución termina y publica el artefacto
   **PoE2BuildImporter-windows**; descárgalo y descomprime: dentro está
   `PoE2BuildImporter.exe`.
4. Mándale el `.exe` a tu amigo. Doble clic → se abre la ventana del
   importador. Es autocontenido (no instala nada).

Notas honestas para la primera vez:

- **SmartScreen / antivirus**: los `.exe` de PyInstaller suelen disparar un
  aviso la primera vez (falso positivo típico). Tu amigo verá *Windows
  protegió tu equipo* → *Más información* → *Ejecutar de todas formas*. No
  hay firma de código; si el aviso le preocupa, es la señal correcta de que
  solo debe ejecutar binarios que tú le pasas.
- **Primera importación**: si marca "Sin XML de PoB" (su caso, sin PoB) no
  necesita internet; con PoB activo, la primera vez descarga la tabla de IDs
  de pasivas.
- Si cambias la herramienta más adelante: empuja → Actions → descarga el
  nuevo artefacto. Mismo enlace siempre.
- **Aviso de versión**: cada `.exe` lleva grabado el commit con el que fue
  compilado; al abrir la GUI comprueba (en segundo plano, solo con red) si
  la rama del repo tiene algo más nuevo y, en ese caso, muestra en el log
  que existe una versión nueva y que debe pedirte el `.exe` actualizado.
  Sin internet o en builds locales el aviso no aparece y todo funciona
  igual. No hay auto-actualización.

## Requisitos y datos

- Ejecutable: `~/.local/bin/poe2-import-build` (symlink a `poe2-import-build.py`).
- Rusty Path of Building 2 con sus datos (`~/.local/share/RustyPathOfBuilding2`).
- Caché: `data/passives_default.json` (tabla de IDs `PassiveSkills` de GGG,
  extraída del export RePoE repoe-fork/poe2 `data/passive_skill_trees/Default.json`
  y reducida a los 6 campos del caché). Se descarga automáticamente la
  primera vez y se refresca con `--refresh-data` o si tiene más de 14 días.
- Árboles: PoB2 dejó de publicar `tree.json` en versiones nuevas (p. ej.
  `TreeData/1_0` solo trae `tree.lua`); la herramienta parsea ese dialecto
  Lua directamente (unos segundos más por corrida).
- Python 3 estándar (sin dependencias externas).

## Notas

- Los nodos puente que la guía no lista pero el árbol necesita se detectan y
  añaden automáticamente (BFS sobre los datos de árbol de PoB).
- Si alguna pasiva o gem no existe en los datos de PoB (parche nuevo), se
  omite y se avisa en la salida; la build se genera igualmente.
- Los `.build` solo guardan *pistas* de equipo: tipo de base, prioridades de
  stats y, cuando aplica, el nombre de un unique. No hay afijos ni tiradas, así
  que el XML no genera `<Items>` en PoB (no aportarían cálculo) y esa sección
  queda vacía a propósito; el detalle completo sigue en el hover del slot del
  Build Planner del juego.
- Los `.build` solo llegan al juego; el XML de PoB es para planificar y para
  exportar el código a Exile Compass (que no muestra las Notes).
- Los `.filter` también los entrega el usuario (p. ej. NeverSink para PoE2 o el
  de la propia guía); la herramienta no descarga nada. El nombre seleccionado
  en el ini es el nombre del archivo sin extensión; si el juego no lo mostrara
  ya activo, se elige una vez en Options → Game → Item Filter.
- Probado con guías de MaxRoll (Manni, Whirling Assault Martial Artist;
  Shayd, Infernal Legion Acolyte of Chayula con 5 variantes fusionadas) y de
  Mobalytics (DEADRABB1T, Ice Strike Storm Wave).
- Tests: `python3 tests/test_filter.py` valida la instalación del filtro, la
  selección en el ini, `--no-filter-select`, `--no-game` y que sin `--filter`
  nada cambia (usa una carpeta temporal aislada como juego).
  `python3 tests/test_tree_graph.py` valida que las aristas colgantes del
  tree.json de PoB (conexiones a ids que no existen como nodos, p. ej.
  0_5: 44683 → 5162) se ignoran en vez de romper el auto-bridge, con una
  regresión end-to-end contra un `.build` real de poe.ninja. Nota: el check
  "last wins" de test_filter se salta de facto si PoE2 está en marcha (la
  guardia del ini es correcta y no lo toca con el juego abierto).
