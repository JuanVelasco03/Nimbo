# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

El código, los comentarios y la documentación de este repo están **en
español** (rioplatense, nombres de módulos/funciones/variables incluidos:
`motor.py`, `arrancar()`, `dir_estado`). Mantener ese idioma al escribir
código nuevo.

## Qué es

Nimbo es una aplicación de escritorio para Windows que graba streams de
stripchat/doppiocdn. No es una app web: `nimbo\app.py` levanta un servidor
HTTP en `127.0.0.1` y abre Edge en modo `--app` contra él, con perfil
propio (`perfil_ventana\`). La ventana es solo la interfaz; el trabajo real
lo hacen tres procesos hijos.

## Comandos

```bat
rem arrancar la app (lo que hace arrancar.bat / Nimbo.lnk)
C:\Python312\pythonw.exe nimbo\app.py

rem servidor solo, con consola y log visible (sin bandeja ni ventana)
python nimbo\servidor.py

rem dependencias de la app (opcionales: sin ellas cae a modo sin bandeja)
pip install -r requirements.txt

rem CSS (solo si se edita nimbo\web\tailwind.css; app.css ya viene compilado)
npm install
npm run build:css        rem o watch:css
```

Operaciones del motor de captura que la interfaz **no** cubre, a mano:

```bat
python nucleo\scripts\detectar_m3u8.py --listar
python nucleo\scripts\detectar_m3u8.py --unir [ID ...] [--forzar]
python nucleo\scripts\supervisor.py --login

rem diagnostico del camino directo (no toca grabar.txt ni estado\)
python nucleo\scripts\grabador_directo.py --una-vez <modelo> --minutos 5
```

Empaquetado para otra máquina (no hace falta para desarrollar — ver
"Empaquetado para otra máquina" más abajo y `empaquetado\LEEME.md`):

```bat
rem el comando de referencia: arma dist\Nimbo\ con todo adentro (Python,
rem mitmdump, ffmpeg), compila nimbo\ con Nuitka, minifica los .js y deja
rem dist\NimboSetup.exe listo para mandar
python empaquetado\construir.py --todo

rem variantes: paquete suelto, o abierto a proposito para depurarlo
python empaquetado\construir.py --descargar [--completo]
python empaquetado\construir.py --descargar --sin-compilar

rem el instalador a mano (--todo ya lo hace)
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" empaquetado\nimbo.iss

rem licencia: par de claves, y probar el cliente sin red ni backend
python empaquetado\licencia\claves.py --generar
python empaquetado\licencia\claves.py --probar

rem que cierra y que no al compilar (no compila, solo informa)
python empaquetado\compilar.py --comprobar
```

No hay suite de tests ni linter configurados en el repo. Lo más parecido es
`empaquetado\licencia\claves.py --probar` (camino completo de la licencia) y
los medidores de `pruebas\`.

### Al correr fuera de la instalación real

`NIMBO_BASE=<carpeta>` redirige la raíz entera (config, estado, datos) sin
tocar la instalación de verdad — ver `nimbo\ajustes.py`. `M3U8_BASE` hace
lo mismo para grabaciones/streams del lado del detector; `motor.py` lo fija
con `setdefault`, así que un valor propio del entorno no se pisa.

## Arquitectura

### Cinco procesos

1. **`nimbo\app.py`** (el que abre el usuario) — servidor HTTP + ventana de
   Edge + icono de bandeja (`pystray`). Instancia única vía
   `instancia.json`: si Nimbo ya corre, una segunda ejecución solo abre otra
   ventana contra ESE servidor y termina (si no, se pelearían por el puerto
   8080 del proxy y por el perfil de Chromium).
2. **El detector** — `mitmdump -s nucleo\scripts\detectar_m3u8.py -s nimbo\puente.py`.
   Es el que graba: intercepta el HLS/CMAF de doppiocdn, guarda init +
   segmentos y los une a `.mp4` con ffmpeg.
3. **El supervisor** — `python nimbo\lanzador_supervisor.py`, que importa
   `nucleo\scripts\supervisor.py`. Mantiene un Chromium de Playwright con
   una página por modelo para que el reproductor del sitio pida el stream.
   Durante mucho tiempo se creyó que esto hacía falta porque "las URLs
   vienen ofuscadas con `#EXT-X-MOUFLON` y solo ese reproductor sabe
   pedirlas" — **es falso** (verificado en `specs\grabador_directo.md` S1 y
   `pruebas\RESULTADOS.md`): el navegador no descifra nada localmente, solo
   le presenta al CDN una `pkey` que viaja en texto plano dentro del propio
   master playlist. El supervisor sigue en pie como **respaldo**: el camino
   directo (punto 4) depende de ingeniería inversa de un protocolo ajeno, y
   si stripchat rota la tabla de claves el supervisor es el único camino
   que sigue funcionando sin cambiar una línea.
4. **El camino directo** — `python nimbo\lanzador_directo.py`, que importa
   `nucleo\scripts\grabador_directo.py`. Graba sin navegador ni proxy:
   descifra el protocolo MOUFLON v2 con `nucleo\scripts\mouflon.py` (único
   módulo del núcleo que **sí** se puede importar sin peligro, ver "Los dos
   puentes") y baja init + segmentos con pedidos HTTP pelados, un hilo por
   modelo. Solo corre para las marcadas `@directo=1` en `grabar.txt` (menos
   las de `@navegador=`, opt-out); por eso el supervisor nunca les abre
   pestaña (`supervisor.Lista.directo`, filtrado en `supervisar()`). Si el
   descifrado falla 3 veces seguidas para una modelo (tabla de claves
   rotada, CDN cambiado) esa modelo queda **sin grabar** hasta que el
   usuario la pase a mano a `@navegador=` — no hay fallback automático
   editando `grabar.txt`, porque ese archivo lo escribe solo Nimbo
   (`lista.py`, ver "Quién escribe qué").
5. **Chaturbate** (SPEC 18) — `python nimbo\lanzador_chaturbate.py`, que
   importa `nucleo\scripts\grabador_chaturbate.py`. Segundo sitio de
   grabación, con alcance reducido: sin login/cuenta, sin selección de
   calidad, sin VPN (no pasa por el proxy de grabación). Es un **puerto**
   deliberado de la parte agnóstica del sitio de `grabador_directo.py`
   (mismo patrón de `Escritor`/`LectorGrabar`/cola de unión/dos eventos
   `_parar`/`_fin`), no una generalización de ese archivo — portar en vez
   de refactorizar porque `grabador_directo.py` graba 24/7 en producción y
   no se puede arriesgar. El protocolo (sin cifrado propio, a diferencia de
   MOUFLON: el master trae un JWT de corta vida, la chunklist las URLs en
   claro) vive en `nucleo\scripts\chaturbate.py`, igual de seguro de
   importar que `mouflon.py` (sin `addons = [...]`, sin estado de módulo
   mutable). Prendido por defecto (`chaturbate_activo` en `config.json`,
   apagable desde Ajustes; era `False` en SPEC 18). Solo corre para los nombres marcados `@chaturbate=` en
   `grabar.txt` (calco de `@vpn=`, ver `lista.marcar_sitio`); el
   supervisor nunca les abre pestaña (parcheado desde
   `lanzador_supervisor.py`, sin tocar `supervisor.py`) y el detector
   nunca los ve (su tráfico no pasa por el proxy de mitmdump). Chaturbate
   no tiene id numérico: la identidad estable es el username, y lo que
   hace de "id" en el nombre de carpeta/archivo es el token alfanumérico
   de 7 caracteres que da `/api/chatvideocontext/` (por eso
   `grabaciones.RE_NOMBRE` acepta `[A-Za-z0-9]+` en ese campo, no solo
   dígitos). En chaturbate **video y audio son dos streams HLS separados**
   (el origen está demuxado; no hay variante muxada que pedir, medido), así
   que cada modelo baja **dos** carpetas de sesión: la de video con el
   nombre de siempre y la de audio con `_audio` pegado al final. La
   descarga es doble y se queda así (es lo que mantiene la previa en vivo y
   el `Escritor` sin cambios), pero **la unión es una sola** desde SPEC 22:
   un único `--unir` saca un solo `.mp4` con las dos pistas adentro, porque
   `unir_sesion()` encuentra la carpeta hermana por esa convención de
   nombre (`_hermana_audio`) y la mete en el mismo ffmpeg. Tres cosas
   cuelgan de eso y no se pueden tocar por separado: con audio acompañante
   el reencadenado **no cierra huecos** (`Reencadenador(cerrar_huecos=False)`
   — cerrarlos en una pista y no en la otra es lo que adelantaba el sonido
   exactamente los segundos que le faltaban al video), la salida lleva
   `-copyts` (sin él ffmpeg normaliza cada input a su propio `start_time` y
   pierde el offset relativo, que es toda la sincronía) y **las dos
   carpetas reciben `unido.json` apuntando al mismo `.mp4`** (el marcador
   es la primera compuerta de `cosecha_streams._borrables()`: sin él los
   segmentos de audio no se barren nunca). Una carpeta `_audio` **no es una
   sesión unible por sí sola** mientras exista su hermana de video: ni
   `--unir` ni `recuperar_pendientes()` la toman (`SesionDisco.acompanante`).
   Y el orden de los segmentos de chaturbate sale de `(secuencia, parte)`,
   **no** del epoch del nombre como en stripchat
   (`_ordena_por_secuencia`): ese epoch es la hora de descarga local y las
   partes de LL-HLS se piden en paralelo, así que una reintentada queda
   detrás de una más nueva — medido, 32 "reinicios/huecos" inexistentes en
   una sesión de 368 fragmentos, y 0 ordenando por secuencia.

Las rutas de segmentos, grabaciones y el escenario de unión salen de la
sección "Carpetas y discos" de `config.json` (`dir_segmentos`,
`dir_grabaciones`, `union_modo`, `dir_union` — ver `specs\12-rutas_de_disco.md`):
`nimbo\ajustes.py:resolver_rutas()` las valida (y cae al defecto, con aviso,
si el disco pedido no responde) y `motor.py` las pasa a detector y camino
directo (y chaturbate) como `M3U8_STREAMS`/`M3U8_GRABACIONES`/`M3U8_ESCENARIO`.
Vacío o `"auto"` sigue siendo exactamente lo de antes de este spec:
`M3U8_BASE` (`<raíz>\datos`) queda como el defecto de las dos primeras, y
el escenario de unión sigue resolviéndose solo (`%TEMP%`) si no se pidió
nada distinto. Los dos sitios comparten la misma configuración de
"Carpetas y discos" — no hay una ruta aparte para chaturbate.

`nimbo\motor.py` los arranca y para. **El orden importa**: arranca detector
→ supervisor → directo → chaturbate; para chaturbate → directo →
supervisor → detector. La parada va por **stdin** (`"parar\n"`), nunca por
`kill`: los cuatro hijos se abren con `stdin=PIPE` y ese extremo se
mantiene abierto justo para esto. Matar el detector a lo bruto deja
grabaciones sin unir; matar el supervisor deja Chromium huérfano y el
perfil con cerrojos; matar el directo o chaturbate puede dejar una unión a
medias (delegan en `detectar_m3u8.py --unir` como subproceso). La parada
del detector puede tardar **minutos** (`ESPERA_CIERRE_DETECTOR = 960s`)
porque espera a que termine de unir; la del directo y la de chaturbate
también (`ESPERA_CIERRE_DIRECTO = 1260s`, reusada para los dos), por el
mismo motivo.

Si alguno se cae solo, `Motor._bucle_vigilancia` lo relanza sola: backoff
5s/15s/60s y, agotados esos tres intentos, "rendido" (aviso
`nivel="error"`, visible en la ventana y en el tooltip de la bandeja) pero
sin dejar de probar cada 15 minutos — una caída a las 3 de la mañana no
tiene que dejar la noche entera sin grabar. Si el que muere es el
detector se relanzan **detector y supervisor**, en el mismo orden de
siempre (cerrar páginas por stdin → detector → supervisor): las pestañas
viejas del supervisor no vuelven a pedir el stream solas, así que dejarlas
vivas deja dos procesos en pie y cero grabación. Si el que muere es el
supervisor alcanza con relanzar solo eso. **Si el que muere es el
directo o chaturbate, también alcanza con relanzar solo eso**: ninguno de
los dos depende del proxy ni abre páginas, así que una caída suya no se
lleva puestos a los otros tres (`Motor._reiniciar` con despacho explícito
por nombre — ya no un `else` catch-all que asumía "directo" para
cualquier valor no reconocido). El relanzado nunca actúa si el usuario no
pidió arrancar (`Motor._deseado`) ni mientras hay una parada en curso
(`_parando` / `_parada_pedida`) — eso es lo que distingue "se murió solo"
de "lo paramos nosotros", igual que ya hacía `parar()` antes de esto. Una
caída a lo bruto puede dejar sesiones a medias en `datos\streams\`; es
benigno, porque el detector las retoma solo con `recuperar_pendientes()`
al arrancar de nuevo (cubre tanto las suyas como las que dejó el directo a
medio unir, porque las dos comparten el mismo `datos\streams\`).

Hay un sexto proceso que nadie lanza a mano: `wireproxy.exe`, el túnel
de la VPN, hijo del detector (clase `_Tunel`). Sobrevive a su padre, y
entonces el detector siguiente lo **adopta** (`_Tunel.run()` ve el puerto
ocupado, se da por listo y termina) — un túnel con el `.conf` viejo que
ya nadie vigila ni cierra. Por eso `motor.py` trae un watchdog propio:
busca el proceso por nombre + dueño del puerto del túnel
(`CreateToolhelp32Snapshot` + `GetExtendedTcpTable` por `ctypes`, sin
psutil) y mata solo al que tiene el padre muerto — antes de arrancar el
detector, cada `INTERVALO_TUNEL`, y al detectar que el detector se cayó.
Si el adoptado estaba en uso, Nimbo relanza el túnel él mismo con
`tunel_wireproxy.conf` y lo cierra en la parada. Lo que el usuario corrió
a mano (padre vivo que no es el detector) no se toca: solo se avisa.

Dos interpretes de Python distintos, a propósito: el de la ventana solo
necesita stdlib + `pystray`/`Pillow`; el del supervisor necesita Playwright
y `ajustes.localizar_python()` lo busca entre varios instalados. El
detector corre con el Python empaquetado de mitmdump — por eso `puente.py`
usa **solo librería estándar**. El camino directo y chaturbate también
usan solo librería estándar (no les hace falta Playwright), pero
`motor.py` los arranca con el mismo intérprete que el supervisor
(`a["python"]`) en vez de inventar una tercera/cuarta forma de encontrar
un Python: no cuesta nada y simplifica `ajustes.py`.

### Los dos puentes (observar sin modificar)

El motor de captura no se toca: se lo mira desde fuera. Esto es la decisión
de diseño central del repo.

- **`nimbo\puente.py`** — addon de mitmproxy que se carga *junto* al
  detector (`-s detector -s puente`), nunca en su lugar. Alcanza la
  instancia viva con `ctx.master.addons.get("detector")` y publica
  `estado\detector.json` cada 2s. Escribe **siempre** aunque no cambie
  nada: su `mtime` es el latido que le dice a Nimbo que el puente vive.
- **`nimbo\lanzador_supervisor.py`** — importa `supervisor.py` y hace
  `supervisor.Emision = _EmisionVigilada` (subclase que se auto-registra)
  *antes* de llamar a `supervisor.supervisar()`; el dict de `Emision` es
  local a esa función y no se puede leer de otra forma. Publica
  `estado\supervisor.json` cada 5s.

Los dos reenvían además sus loggers (`"detector"` / `"supervisor"`) a
`estado\eventos_*.jsonl`. `motor.py` hace lo mismo con el stdout de sus
hijos y sus propios avisos, en `estado\eventos_motor.jsonl`. Todos rotan
por tamaño a los 8 MB (`MAX_EVENTOS`, duplicado a propósito en varios
módulos — mismo motivo que la duplicación de "Los dos puentes" más abajo)
con un único archivo viejo de sufijo `.1`; `registro.py` sabe cruzar del
actual al `.1` sin perder ni repetir filas.

**Nunca importar `detectar_m3u8.py` desde el proceso de Nimbo.** Ese módulo
termina en `else: addons = [Detector()]`, así que cualquier import que no
sea `__main__` construye un `Detector` entero vivo — con su `Escritor`, su
`_Tunel` y sus hilos — dentro de `app.py`. Por eso `nimbo\mp4.py` y
`nimbo\vivo.py` **portan deliberadamente** constantes y el recorrido de
cajas MP4 del detector en vez de importarlo; si se cambia algo allá, hay
que sincronizarlo acá a mano (los comentarios de esos módulos citan las
líneas originales). Por el mismo motivo, `nimbo\lanzador_directo.py` y
`nucleo\scripts\grabador_directo.py` invocan la unión como **subproceso**
(`python detectar_m3u8.py --unir <sesión>`), nunca como import. El filtro
que se le pasa va **completo**, `<modelo>_<id>/<variante>_<timestamp>`
(`Sesion.ref`, no `Sesion.etiqueta`): `--unir` trata un filtro con `/`
como coincidencia exacta y sin `/` como substring, y el nombre de sesión
suelto es el mismo para todas las modelos que arrancaron el mismo segundo
con la misma variante — `motor.py` las arranca todas juntas, así que el
substring se llevaba puestas las sesiones **vivas** de las otras y les
dejaba un `unido.json` con dos minutos encima de una grabación en curso.
Como red de seguridad, `--unir` con filtro laxo (o sin filtro) saltea
cualquier sesión que **siga creciendo** (dos huellas de la carpeta de
segmentos separadas por 3s, solo si el archivo más nuevo tiene menos de
30s); un filtro exacto no pasa por ahí, porque pedir esa sesión y nada
más ya significa que se acaba de cerrar. Y el `[UNIR] ... listo` del
directo se gana comparando el **mtime** del `unido.json` antes y después
de correr el hijo, no con un `os.path.isfile` pelado: `--unir` saltea sin
ruido una sesión que ya tenga marcador (`s.unida and not forzar`), así
que con uno viejo encima el `isfile` daba `True` y se logueaba "listo"
sin haber unido nada — y el resto de esa grabación no se une nunca más.
El resumen de lo que hizo el hijo sale de su **stderr** y su stdout
(`logging` escribe en stderr, leer solo stdout dejaba el resumen
siempre vacío).

**Ese subproceso `--unir` lee `estado\directo.json` +
`estado\detector.json` para decidir si frenar** (`DIR_ESTADO` en
`detectar_m3u8.py`: `NIMBO_ESTADO`, y si falta `<BASE>\..\estado`, que
da `<raíz>\estado` tanto por la CLI como lanzado por Nimbo). `_Freno`
(`RITMO_UNION`, más abajo) estaba escrito y conectado desde que se midió
el daño, pero `hay_grabaciones` era un global que rellenaba **solo**
`Detector.__init__` — o sea, solo el addon de mitmproxy. En el
subproceso quedaba en `None`, `paso()` nunca dormía y unir leía a fondo
del mismo disco en el que ocho modelos escribían segmentos: la noche del
2026-10-29, dos uniones (5,85 y 7,13 GB) agotaron el tope y cinco
sesiones perdieron entre 430 y 856 s de video. Desde SPEC 13 `main()`
engancha `_grabaciones_por_estado` al entrar en `--unir`/`--recuperar`, y
el addon pasa a `self._grabando_alguna() or _grabaciones_por_estado()`
porque con toda la lista en `@directo=1` el detector no graba nada y su
chequeo en memoria ve cero. `_grabaciones_por_estado()` recorre
`directo.json`, `detector.json` **y `chaturbate.json`** (SPEC 19: hasta
entonces faltaba el tercero, así que una unión de stripchat corría a fondo
aunque chaturbate estuviera grabando — el freno de SPEC 13 tenía un
agujero del tamaño del sitio nuevo). El criterio es el mismo de
`_grabando_alguna()` — `grabando` y `ultimo_segmento` a menos de 30s —
sobre un JSON de menos de 15s (`FRESCURA_ESTADO`, duplicado a mano de
`estado_captura.FRESCURA_S` porque el núcleo no importa nada de
`nimbo\`). El freno es **pegajoso**: con el JSON vencido o ausente
mantiene el último estado conocido, y solo lo suelta un JSON **fresco**
que diga que nadie graba — si el grabador se congela su latido
envejece, y soltar el freno justo ahí aceleraría la unión que causó el
congelamiento. Sin los JSON no frena nada, igual que antes. Cada
transición deja una línea de log con la fase (`copia` o `remux`: son dos
`_Freno` por unión, y sin la etiqueta serían indistinguibles). En la
**parada** el freno se suelta solo: el directo cierra las sesiones antes
de drenar `cola_union`, así que `directo.json` queda con `streams: []` y
las uniones pendientes corren a fondo, como siempre. El tope del hijo es
`ESPERA_UNION = 3600` en `grabador_directo.py` (era un `timeout=1200`
literal: 7 GB frenados no entran en 20 min).

**`_Freno` limita cuánto lee una unión; `nucleo\scripts\cerrojo_union.py`
(SPEC 19) limita cuántas uniones hay.** Antes de SPEC 19 había cuatro
productores de uniones (el detector al cerrar sesión, el detector al
recuperar pendientes al arrancar, el camino directo y chaturbate), cada uno
serial por su cuenta y ninguno enterado de los otros tres — hasta dos
corriendo dentro del mismo proceso del detector (`recuperador` y
`finalizador`, hilos separados). `cerrojo_union.turno()` es un mutex
nombrado de Windows (`Local\NimboUnion.<hash de STREAMS_DIR>`, por
`ctypes`) que los tres llamadores de `unir_sesion()` en `detectar_m3u8.py`,
`grabador_directo.py:_unir_en_fondo` y `grabador_chaturbate.py:_unir_doble`
toman **antes** de llamar a `unir_sesion()`/correr el subproceso, nunca
adentro: así el subproceso `--unir` no se traba con su propio padre. (Hasta
SPEC 22 tomarlo afuera cubría además el `_mezclar_audio` de chaturbate, que
era un ffmpeg aparte del de `--unir`; ese paso ya no existe.) Ese subproceso
hereda el turno por la variable de entorno `NIMBO_UNION_TURNO` (leída una
sola vez al importar, `_HEREDADO`) y no vuelve a pedirlo. Windows suelta el
mutex solo cuando el dueño muere (el que esperaba recibe `WAIT_ABANDONED` y
se queda con la propiedad igual), así que no hace falta heartbeat ni
limpieza al arrancar; `ESPERA_TURNO = 10800` (3 h) es solo la red contra un
turno filtrado, no el caso normal. Durante la **parada** no se espera
turno (nada está grabando, y esperar haría que la parada excediera
`ESPERA_CIERRE_DIRECTO`). Si `ctypes`/`CreateMutexW` falla (o no es
Windows), avisa una vez y degrada a sin turno — el comportamiento de antes
de este spec, nunca deja una sesión sin unir. Cada transición deja una
línea de log (`esperando` / `tomado` / `suelto`, con la espera en
segundos) por el logger de quien la llama, para que termine en el mismo
`eventos_*.jsonl` que el resto de esa unión.

**La unión intenta leer desde el disco de TEMP, no desde `streams\`
directo**, si eso de verdad cambia de disco
(`detectar_m3u8.py:_preparar_escenario`). Unir es leer miles de archivos
chicos de a uno (y, si `ffmpeg` se atasca, `MAX_REPARACIONES` los relee
hasta 6 veces desde cero), y eso es justo lo que `_Freno` ya frenaba
porque le compite el disco a las grabaciones en curso
(`RITMO_UNION`, más arriba). Si `streams\` vive en un HDD y `%TEMP%`
cae en el SSD del sistema (lo normal en Windows), copiar la sesión una
vez al SSD antes de unir saca esas relecturas del HDD sin mover
`streams\` ni el `.mp4` final, que siguen en `GRABACIONES_DIR` tal cual
— la copia en sí se hace con el mismo `_Freno` que ya protegía al
`_alimentar` original, porque sigue leyendo del HDD. Si TEMP está en el
mismo disco que la sesión, o no hay margen (`MARGEN_ESCENARIO = 1.15`,
más chico que `MARGEN_DISCO` porque es solo una copia transitoria, no el
tamaño del `.mp4` final), no copia nada y lee in situ como antes — el
escenario se borra siempre al terminar, con `try/finally`, sin acumular
nada entre uniones (una por vez: el turno único de `cerrojo_union.py`
--ver más abajo-- es lo que hoy garantiza eso; antes de SPEC 19 era falso
pese al comentario que lo daba por sentado, con cuatro productores de
uniones corriendo cada uno serial por su cuenta y ninguno enterado de los
otros tres). Probado en la instalación real (`F:` HDD, `%TEMP%` en `C:` SSD):
3.966 archivos, 512 MB, copiados y unidos sin tocar `streams\` ni el
destino final.

`nucleo\scripts\mouflon.py`, en cambio, **sí es importable sin peligro**
desde cualquier lado: es protocolo puro (descifrado MOUFLON v2, lectura
del master `.m3u8`, elección de la mejor rendición, HTTP mínimo), sin
ningún `addons = [...]` ni estado de módulo mutable — importarlo no
construye ni arranca nada. Por eso lo importan por igual `detectar_m3u8.py`
(que antes tenía `leer_master`/`Rendicion`/`mejor_rendicion`/`puntaje`
duplicados ahí mismo, y ahora los reexporta desde `mouflon.py`) y
`grabador_directo.py` (que además usa `descifrar_playlist`/
`extraer_segmentos`/`pedir`/`resolver_id`/`consultar_cam`). Desde SPEC 24
es también la **única tabla de estados** del lado Python
(`ESTADOS_PUBLICOS`/`ESTADOS_NO_PUBLICOS`/`ESTADOS_VIVOS`, con
`virtualPrivate` y `p2pVoice`): `grabador_directo.py` la importa y
`lanzador_supervisor.py` le pisa `supervisor.ESTADOS_VIVOS` antes de
`supervisar()`, mismo patrón que `Emision`. Su contraparte del frontend es
`nimbo\web\js\estados.js`; un estado nuevo va en las dos. Y trae
`show_oculto()` (pura, sin red), que `consultar_cam()` devuelve como
`"oculto"` — ver "Detalles con historia". El canario
sin red (`mouflon.verificar_canario()`) es la señal de que la tabla de
claves (`KEY_MAP`) sigue vigente; si deja de dar `True`, seguir
`pruebas\RESULTADOS.md` sección 1 para derivar una nueva sin esperar a
que alguien la publique.

`nucleo\scripts\cerrojo_union.py` (SPEC 19, ver más arriba) es el mismo
caso: protocolo puro, sin `addons = [...]` ni estado de módulo mutable
(solo un `threading.Lock` y un mutex del sistema operativo que se abre y
se cierra por llamada) — importarlo no toma ningún turno ni construye
nada. Por eso lo importan por igual `detectar_m3u8.py`,
`grabador_directo.py` y `grabador_chaturbate.py` sin que ninguno corra el
riesgo de levantar un `Detector` de más.

`nucleo\scripts\progreso_union.py` (SPEC 20) es el mismo caso otra vez:
protocolo puro, sin `addons = [...]` ni estado de módulo mutable que
importe (un `threading.Lock` por `Informe`, nada a nivel módulo) —
importarlo no escribe nada ni arranca nada. Publica el progreso de la
unión en curso (fase, bytes hechos de totales, ritmo, estado del freno) en
`estado\union.json` desde `unir_sesion()` en `detectar_m3u8.py`, el único
punto por el que pasan los tres caminos de unión. Las fases son `copia` y
`remux`: SPEC 22 retiró la tercera, `mezcla`, que publicaba aparte
`grabador_chaturbate.py` porque su ffmpeg de mezcla era el único que no
pasaba por `unir_sesion()` — ahora no hay mezcla, así que cada unión tiene
**un solo escritor**. Es telemetría, no parte de la unión: todos los `OSError` al escribir
se tragan, y sin `union.json` la interfaz se ve como antes de este spec.

### El núcleo copiado

`nucleo\` es el motor de captura copiado dentro de Nimbo: el proyecto no
lee nada de `F:\grabador` en runtime. El nombre **`nucleo\scripts\`** no es
cosmético: tanto `detectar_m3u8.py` como `supervisor.py` calculan su propia
base con `SUBCARPETAS_SCRIPT = {"scripts","script","bin","src"}` — si el
basename de su carpeta está en ese set, la base es el padre. Renombrar
`scripts\` rompe dónde buscan el perfil y las grabaciones.

En git van los `.py` y `grabar.template.txt`; **no** van `ffmpeg.exe`,
`wireproxy.exe`, los `.conf` del túnel, `activos.txt` ni `nucleo\perfil\`.
`grabar.txt` tampoco: tiene a quién se graba (datos de usuario), así que
está en `.gitignore` y lo crea solo el detector en el primer arranque si
no existe (`detectar_m3u8.py`, bloque de `Detector.__init__` que escribe
la plantilla mínima). `grabar.template.txt` es la versión documentada
completa, para copiar a mano si se quiere algo más rico que esa
plantilla mínima; nadie la lee en runtime.

SPEC 18 agrega `nucleo\scripts\chaturbate.py` y
`nucleo\scripts\grabador_chaturbate.py`. `chaturbate.py` es protocolo
puro del segundo sitio, con el mismo criterio que hace seguro a
`mouflon.py` (ver "Los dos puentes" más abajo): sin `addons = [...]`, sin
estado de módulo mutable, solo librería estándar — lo importan por igual
`grabador_chaturbate.py` y `nimbo\sitio_chaturbate.py`. A diferencia de
`mouflon.py`, nada fuera del binario compilado lo necesita (el tráfico de
chaturbate no pasa por el proxy, así que `detectar_m3u8.py` nunca lo
importa): en un paquete compilado queda fuera de disco, igual que
`grabador_directo.py`/`grabador_chaturbate.py` (ver "Empaquetado para
otra máquina").

### Quién escribe qué (invariantes de estado)

| Archivo | Lo escribe | Lo lee |
|---|---|---|
| `nucleo\scripts\grabar.txt` | solo Nimbo (`lista.py`) | detector (cada 2s), supervisor (cada 1s, acortado por `lanzador_supervisor.py` desde los 5s originales), camino directo (cada 2s, `LectorGrabar`), chaturbate (cada 2s, su propio `LectorGrabar`) |
| `nucleo\scripts\activos.txt` | solo el detector | supervisor y camino directo (traducen ID→nombre); nadie en Nimbo; chaturbate no lo usa (no tiene id numérico) |
| `estado\detector.json` | `puente.py` | Nimbo |
| `estado\supervisor.json` | `lanzador_supervisor.py` | Nimbo |
| `estado\directo.json` | `grabador_directo.py` — por modelo, `estado_cam` es `user.status` tal cual y `cam_oculta` (SPEC 24) el nombre del show con la cámara oculta o `null`; `esperando` es `true` también durante ese show | Nimbo (`estado_captura.fusionar()` lo junta con `detector.json` + `chaturbate.json`) |
| `estado\chaturbate.json` (SPEC 18) | `grabador_chaturbate.py` | Nimbo (`estado_captura.fusionar()`) |
| `estado\union.json` (SPEC 20) | quien corre `unir_sesion()`: el detector en proceso, o el subproceso `--unir` del directo o de chaturbate. **Un solo escritor por unión** desde SPEC 22 (antes el de chaturbate eran dos: el subproceso para los remux y el grabador para la fase `mezcla`), y **nunca dos a la vez**: el turno de `cerrojo_union.py` (SPEC 19) lo garantiza | `nimbo\grabaciones.py` (cruza el listado con la unión en curso) |
| `estado\ids.json` | `grabador_directo.py` | `grabador_directo.py` (cache propia id↔nombre, valores `int`) |
| `estado\ids_chaturbate.json` (SPEC 18) | `grabador_chaturbate.py` | `grabador_chaturbate.py` (cache propia nombre↔uid, valores `str` — aparte de `ids.json` porque el uid de chaturbate no es numérico) |
| `estado\eventos_motor.jsonl` | `motor.py` | Nimbo (`registro.py`) |
| `estado\eventos_directo.jsonl` | `lanzador_directo.py` | Nimbo (`registro.py`) |
| `estado\eventos_chaturbate.jsonl` (SPEC 18) | `lanzador_chaturbate.py` | Nimbo (`registro.py`) |
| `estado\siguiendo.json` | Nimbo (`sesion.py`) | Nimbo |
| `estado\sesion_chaturbate.json` (SPEC 21, cifrado DPAPI) | Nimbo (`sesion_chaturbate.py`) | Nimbo |
| `estado\siguiendo_chaturbate.json` (SPEC 21) | Nimbo (`sesion_chaturbate.py`) | Nimbo |
| `estado\captura_sesion.json` (SPEC 15, vida corta; campo `sitio` desde SPEC 21) | Nimbo (`login_sitio.py`) | `puente.py` |
| `estado\sesion_capturada.json` (SPEC 15, vida corta, cifrado DPAPI; campo `sitio` desde SPEC 21) | `puente.py` | Nimbo (`login_sitio.py`), que lo borra al leerlo |
| `estado\licencia.json` | Nimbo (`licencia.py`) — incluye `visto_max`, la marca de agua del reloj que solo crece (`specs\07-licencia_inviolable.md`) | Nimbo |
| `config.json`, `favoritas.json`, `sesion.json`, `estado\vivo_temporal.json` | solo Nimbo — `favoritas.json` es `[{"nombre","sitio"}, ...]` desde SPEC 18 (migra en silencio un array de strings viejo) | Nimbo |
| `datos\grabaciones\*.mp4` | el detector (stripchat) y `grabador_chaturbate.py` (chaturbate, vía `detectar_m3u8.py --unir` como subproceso) | Nimbo (lee / borra a papelera) |
| `datos\streams\` | el detector y `grabador_chaturbate.py` escriben y marcan con `unido.json`; Nimbo (`cosecha_streams.py`) borra lo ya unido con `shutil.rmtree`, **no** a la papelera (SPEC 14); Nimbo (`union_pendiente.py`, SPEC 23) reescribe el campo `salida` de `unido.json` cuando una re-unión manual renombra el `.mp4` | Nimbo |
| `datos\streams\<stream>\<sesion>\union_fallida.json` (SPEC 23) | solo Nimbo (`union_pendiente.py`), atómico, al fallar un intento manual de "Unir" (`intentos` suma 1); se borra al primer intento exitoso. Solo en la carpeta de video, nunca en la `_audio`; se va con la carpeta cuando la cosecha la borra | Nimbo (`union_pendiente.listar()`) |
| `datos\miniaturas\*.jpg`, `estado\miniaturas.json` | Nimbo (`miniaturas.py`, cache regenerable — borra con `os.remove`, no papelera) | Nimbo |
| `M3U8_STREAMS` / `M3U8_GRABACIONES` / `M3U8_ESCENARIO` (variables de entorno, no archivos) | `motor.py`, según "Carpetas y discos" en `config.json` (SPEC 12) — compartidas entre los dos sitios | `detectar_m3u8.py`, `grabador_directo.py`, `grabador_chaturbate.py` |

`grabar.txt` es la **única fuente de verdad** de a quién se graba, y Nimbo
es su único escritor — de ahí que no haga falta locking. El usuario lo
puede editar a mano, así que `lista.py` **edita in-place línea por línea** y
conserva byte a byte comentarios, orden y notas al final; nunca regenera el
archivo desde una plantilla, y ninguna clase cachea su contenido entre
llamadas.

`lista.quitar_modelo(nombre, sitio="")` **sí** toca `@chaturbate=` cuando
se le pasa `sitio="chaturbate"` (la saca, en la misma escritura que el
`pop` de la línea suelta) — a propósito distinto del criterio con
`@vpn=`, que `quitar_modelo` nunca toca: una `@vpn=` huérfana solo rutea
por el túnel sin que se haya pedido (molesto, pero el propio
detector/supervisor avisan solos que la marca no sirve sin la línea
suelta), mientras que una `@chaturbate=` huérfana es invisible en toda la
interfaz y, al re-agregar el nombre pensando en stripchat, lo deja
grabando contra el sitio equivocado en silencio (SPEC 20). Con
`sitio=""` (el default) ninguna de las dos directivas se toca — es lo que
mantiene intacto a `vivo_temporal.py`, que llama `quitar_modelo`/
`agregar_modelo` sin ningún concepto de sitio.

El `uniendo` que publican `estado\directo.json`, `estado\chaturbate.json`
y (desde SPEC 20) `estado\detector.json` ya no es `cola_union.qsize()` a
secas (eso no contaba la unión en vuelo, ya sacada de la cola con `get()`,
así que con una sola unión corriendo el contador decía `0`): ahora es la
en vuelo **más** las encoladas, mismo nombre de clave para no romper al
consumidor que ya existía.

Todo lo que Nimbo escribe va **atómico**: `.part` + `os.replace`. Los
lectores (`_leer_json`) tragan `OSError`/`ValueError` y devuelven `None`.

### Servidor y frontend

`nimbo\servidor.py` es un solo `asyncio.start_server` en `127.0.0.1`,
sin framework: una corutina por conexión (`_atender`) que lee el
preámbulo HTTP y demultiplexa. Si trae `Upgrade: websocket` y el destino
es `/ws`, esos mismos bytes crudos se re-alimentan a
`websockets.server.ServerProtocol` (la capa *sans-I/O* de la librería:
solo entiende bytes y eventos, no abre sockets) para el framing; si no,
se atiende como HTTP común (`_manejar_get`/`_manejar_post`). El HTTP es
propio a propósito: `websockets.asyncio.server.serve()` no sabe
transmitir un cuerpo en bloques, y `_servir_video` tiene que poder mandar
un `.mp4` de varios GB sin cargarlo entero en memoria. Exige `?t=<token>`
— un `secrets.token_urlsafe(24)` nuevo por arranque — en `/`, todo
`/api/*` y en la query del handshake de `/ws`. Los estáticos (`app.css`,
`js\*.js`) **no** llevan token a propósito: los imports del navegador
usan URLs relativas sin query y quedarían en 403.

No hay ningún hilo bloqueado por conexión (`ThreadingHTTPServer` lo
tenía: un hilo por SSE abierto, para siempre). Todo lo síncrono —
disco, subprocess, red saliente, los `threading.Lock` que ya tienen
`lista.py`/`sesion.py`/`sitio.py`/etc — pasa por
`Aplicacion.a_hilo()`, que lo corre en un `ThreadPoolExecutor` propio
(tope `EJECUTOR_HILOS`); nunca se llama un módulo de `nimbo\` directo
desde una corutina. `Motor` sigue avisando desde sus propios hilos (el
de vigilancia, los lectores de stdout) — `Aplicacion._en_evento` cruza
al loop con `loop.call_soon_threadsafe` antes de publicar nada, mismo
patrón que ya usa `lanzador_supervisor.py` con su hilo de stdin.

- `/ws` reemplaza al `/eventos` de SSE: un canal bidireccional por
  pestaña, con canales suscribibles (`estado`, `motor`, `sitio`) y una
  cola por conexión (`_Conexion.cola`) que descarta el mensaje más viejo
  si el cliente se cuelga — nunca bloquea a quien publica, nunca una
  pestaña colgada afecta a otra. Al conectar manda `estado_inicial` (la
  foto completa); de ahí en más solo manda **deltas** (`tipo: "estado"`,
  solo las secciones que cambiaron) — `servidor.py:_bucle_estado` es
  quien decide qué cambió, comparando firmas baratas (`Lista.firma()`
  para `grabar.txt`; el contenido ya parseado para la clave `"detector"`,
  que en realidad es `estado\detector.json` + `estado\directo.json`
  fusionados por `estado_captura.fusionar()` — los dos reescriben su JSON
  siempre, aunque no cambie nada, como latido). El
  ping/pong del WebSocket es manual (`_ws_escritor`): `ServerProtocol` es
  sans-I/O puro, no lo hace solo.
- El refresco de "Modelos" contra el sitio real (`sitio.buscar`,
  `sitio.estado_cacheado`) es una tarea del servidor
  (`servidor.py:_bucle_sitio`), no de cada pestaña: corre cada 15s
  mientras alguien esté suscrito al canal `sitio` y se apaga sola si no
  hay nadie. La pestaña se suscribe/desuscribe al entrar/salir de
  "Modelos" (`main.js`, mensajes `{tipo:"suscribir"}` /
  `{tipo:"cancelar"}`) — eso es lo que de verdad cancela el lote, no un
  `AbortController` del lado del cliente (no hay ninguno en el repo).
- Lo que tarda (`/api/motor/arrancar`, `/api/motor/parar`,
  `/api/sesion/actualizar`) sigue respondiendo **202** y lanzando una
  tarea (`_lanzar_tarea`, con dedupe: dos POST seguidos no duplican el
  trabajo); el progreso real llega por el canal `motor` del WebSocket.
  Nunca dejar colgada una respuesta HTTP esperando al motor.
- Tres formas distintas de servir bytes, no intercambiables:
  `_servir_estatico`, `_servir_video` (con `Range`/206, para saltar
  dentro de un `.mp4` de varios GB, en bloques de 1 MiB) y
  `_servir_bytes` (`Accept-Ranges: none` — un init o segmento CMAF se
  appendea entero a un `SourceBuffer` y una 206 parcial rompe
  `appendBuffer`). `_resolver_estatico` cierra el traversal por
  Windows (`\` o `:` en un componente se rechaza antes del `join`) con
  el mismo patrón que `grabaciones.py:_resolver`/`vivo.py:_resolver`
  (`realpath` + `commonpath`).
- `websockets` (sin dependencias propias) es la única dependencia
  **obligatoria** de `requirements.txt` — a diferencia de
  `pystray`/`Pillow`, que son opcionales (sin ellas Nimbo cae a modo sin
  bandeja). `app.py` envuelve su propio import en un `try/except
  ImportError` para fallar con un mensaje claro en vez de un traceback.
- Todo va con `Cache-Control: no-store` menos **una**:
  `/api/sitio/imagen`, que va `public, max-age=86400, immutable` porque
  su URL (`snapshot/<id>/<snapshotTimestamp>`) es contenido inmutable y
  el timestamp solo se renueva cuando el usuario aprieta Actualizar. Sin
  eso el navegador re-bajaba la misma imagen una vez por segundo **por
  modelo** — ver `specs\congelado_interfaz.md`.
- La red saliente tiene cupo: `CUPO_SITIO` (4) para `_bucle_sitio` y
  `CUPO_IMAGEN` (3) para `/api/sitio/imagen`, de los 12 hilos de
  `EJECUTOR_HILOS`. No es de más: una miniatura es un HTTPS al CDN, el
  navegador puede pedir una por tarjeta por segundo, y `getaddrinfo()`
  **no** respeta el `timeout=` de urllib (hay 2.391 `getaddrinfo failed`
  en `eventos_directo.jsonl`), así que sin tope duro se comen el pool
  entero y deja de responder todo lo demás. `sitio.py` además cachea las
  miniaturas en RAM (LRU acotada: el snapshot del modal arma una URL
  nueva por segundo a propósito).
- `_despachar_mensaje` **nunca** espera al pool: corre dentro de
  `_ws_lector`, y un `await` ahí deja de leer el socket, no se procesan
  los PONG y `_ws_escritor` cierra la conexión por "sin pong" —
  llevándose el canal de estado justo cuando más se lo necesita. El
  `latido` va por `create_task`.
- `/api/estado` se responde desde `app.estado` (la caché de
  `_bucle_estado`) sin tocar el pool: **no sirve como sonda** de si el
  servidor está saturado. Para eso, `/api/lista`.

El frontend son módulos ES nativos sin build (`nimbo\web\js\`): `main.js`
orquesta y cada `vista_*.js` se pinta sola. `api.js:conectarWS` reemplaza
al `EventSource` de antes — WebSocket no reconecta solo, así que el
backoff (0.5s → 5s tope) es a mano. `main.js` ya no tiene ningún
`setInterval` pidiendo `/api/estado`: `conMensaje()` mezcla cada delta
sobre `ultimoEstado` (`{...ultimoEstado, ...msg.datos}`) antes de
repintar, así los seis `render*` de `pintarEstado()` no sabían ni saben
que la mitad de las veces el objeto les llega incompleto a propósito.
`api.js:enviarWS` es el único canal de salida que un módulo lejano
(`vista_previa.js`, el latido de "ver en vivo" temporal) necesita sin
que `main.js` le pase el cliente WebSocket a mano por cada import. El
CSS sí pasa por Tailwind v4 configurado en el propio `tailwind.css`
(`@theme`, `@source`), compilado a `app.css`, que **se versiona** — el
runtime no necesita Node.

**Ningún `render*` reconstruye su contenedor con `innerHTML` en el
camino del delta**: las grillas se reconcilian por clave
(`vista_grabando.js`/`vista_modelos.js` guardan un `Map` nombre→elemento,
crean el nodo una vez y después solo escriben texto y clases; lo
opcional vive siempre en el DOM y se prende/apaga con `.oculta`; el
reorden es `appendChild`, que **mueve** el nodo en vez de recrearlo).
El motivo es el `<img>` de la miniatura: recrearlo lo vuelve a pedir, y
ese pedido es un HTTPS saliente del lado del servidor — con la grilla
reconstruida a 1 Hz eran N pedidos por segundo, hasta congelar la
ventana con 6-8 modelos (`specs\congelado_interfaz.md`). Por eso la
miniatura se pone al día con `sitio.js:sincronizarMiniatura()`, que solo
reemplaza el `<img>` si la URL cambió de verdad, y por eso al escribir
valores se saltea el control que tiene el foco (mismo criterio que ya
tenía `vista_ajustes.js:renderDirectivas`).

`pintarEstado(estado, secciones)` saltea los `render*` cuya sección no
vino en el delta, pero **eso solo no alcanzaba**: `detector` cambia en
cada tick (contadores de bytes) y de él dependen las tres vistas caras.
`localStorage.nimbo_tarjetas_in_place = "0"` vuelve al `innerHTML` de
antes para poder medir las dos variantes sobre la misma instalación —
no es un fallback, es el "antes" del experimento, igual que
`nimbo_append_por_grupo` en el reproductor. El helper que las lee es
`api.js:bandera`, uno solo para todos.

### Reproductor en vivo

El modal de previa muestra video real, no snapshots, sin hls.js y sin que
`vivo.py` tenga que tocar la ofuscación `#EXT-X-MOUFLON`: venga la sesión
del supervisor (el Chromium ya resolvió esas URIs) o del camino directo
(`mouflon.py` ya las descifró), los fMP4/CMAF quedan escritos igual en
`datos\streams\<modelo>_<id>\<variante>_<sesion>\` — mismo layout, mismo
`clave_segmento()`. La cadena es `puente.py`/`grabador_directo.py` (campo
`sesiones`/`streams` de `detector.json`/`directo.json`, unificados por
`nimbo\estado_captura.fusionar()`) → `nimbo\vivo.py` (listdir/open, dedup,
arranque en keyframe) + `nimbo\mp4.py` (codec string del init) →
`/api/vivo/*` → `reproductor_vivo.js` (MediaSource) manejado por
`vista_previa.js`.

Un segmento CMAF del camino directo trae varios `moof` pegados que
`grabador_directo.py` parte en `<nombre>_partN` (ver
`mouflon.partir_fragmentos`), así que **un "segmento" para el reproductor
son ~4 archivos**, y todo lo que cuenta de a cuántos tiene que contar por
grupo `(epoch, secuencia)`, no por archivo: `vivo.py:listar` nunca corta
un grupo a la mitad (solo la parte 0 arranca en IDR) y mide el backlog
del campo `salto` en grupos (`GRUPOS_BACKLOG_SALTO`), y
`reproductor_vivo.js:MAX_POR_TICK` tiene que cubrir `SEGMENTOS_ATRAS`
grupos **enteros**. Con los valores viejos (8 archivos por tick,
`pendientes > 0`) `salto` daba `True` en cada tick, el cliente pedía
`desde=None` siempre, `_arranque()` le devolvía la misma ventana y el
reproductor reappendeaba el mismo tramo cada 500 ms — en
`mode="sequence"` un duplicado no se detecta por timestamp, se pega atrás
del anterior, así que se veía como saltos y video repetido. El cliente
además deduplica por cursor (`ultimaClave`: nunca appendea hacia atrás,
sí salta hacia adelante), tiene guarda de reentrada en `_tick()` (el
worker tiquea cada 500 ms sin esperar al `await`) y ata cada tick a **su**
sesión, no a "cualquiera menos `null`" — si rota la calidad o reconecta
el encoder mientras un pedido está en vuelo, esos bytes no van al
`SourceBuffer` de la sesión nueva.

El cliente appendea **un grupo entero por `appendBuffer`**, no una parte
por vez: baja las ~4 partes del grupo, las concatena y hace un solo
append (`reproductor_vivo.js:_appendearGrupos`). El motivo es
`mode="sequence"`, que recalcula el `timestampOffset` en **cada** append
tomando el final de presentación más alto de las pistas de ese append —
y una parte de 0,5 s termina en 0,5000 s de video pero en 0,4907 ó
0,5120 s de audio (el AAC va en bloques de 1024 muestras), así que cada
append realinea sobre una pista y le deja a la otra unos ms de hueco o
solape. Appendear por grupo baja esas realineaciones de ~2/s a ~0,5/s y
deja que la compensación periódica del encoder (que vive en la línea de
tiempo absoluta, los `tfdt`) se cancele **adentro** del append. El
último grupo con partes de cada respuesta **no** se appendea: se espera
al tick siguiente, porque las 4 partes se escriben en ráfaga pero el
tick puede caer en el medio. Por eso el cursor del cliente avanza hasta
lo último **consumido** y no hasta el `cursor` que devolvió el servidor:
pasarlo por arriba perdería ese grupo para siempre. Medido en el
navegador (`pruebas\` + el diagnóstico de `localStorage.nimbo_diag_vivo`):
4,00 partes por append contra 1,00 de antes, mismo avance de la línea de
tiempo (0,5000 s exactos por parte) y cero huecos en `buffered`.

Una **rotación de sesión** (el encoder reconecta, el detector cierra la
carpeta y abre otra) ya no remonta nada si el `init` nuevo es byte a byte
igual al que está adentro del `SourceBuffer`: se sigue appendeando ahí
mismo y solo cambia de dónde salen los segmentos
(`reproductor_vivo.js:_empalmar`). Antes eso costaba un corte de varios
segundos — `MediaSource` nuevo, `init` nuevo, arranque `SEGMENTOS_ATRAS`
grupos atrás — y era el artefacto más visible de la previa. Se compara el
**contenido** del init y no el nombre (el nombre trae un id aleatorio del
CDN, siempre distinto): `pruebas\inits.py` mide eso sobre la instalación
real y dio 26 de 26 rotaciones de la misma variante con init idéntico. Si
el init difiere (otra calidad u otro codec) el remontaje es inevitable y
sigue siendo el camino.

Las mediciones del reproductor viven en `pruebas\` y solo leen (disco +
la API local, sacando puerto y token de `instancia.json`): `sondeo.py`
imita al cliente contra `/api/vivo/segmentos` y reporta duplicados y "lo
que quedó en disco y nunca se entregó" (las dos tienen que dar 0, en
`--modo grupo` y en `--modo parte`), `drift.py` mide discontinuidades de
`tfdt` y el desfasaje audio-video por fragmento, `huecos.py` la pérdida
real del grabador por sesión y `inits.py` lo de la rotación. Ver
`specs\reproductor_vivo_ticks.md`.

"Ver en vivo" de una modelo que no se está grabando agrega su nombre a
`grabar.txt` mientras el modal está abierto. `nimbo\vivo_temporal.py` es el
dueño de eso y su invariante es dura: **nunca quita de `grabar.txt` un
nombre que no haya agregado él mismo**, o una previa podría cortar una
grabación que el usuario sí quería. El modal manda latido cada 5s;
`cosechar()` (cada 10s) cierra las que quedaron sin latido y `purgar()`
limpia al arrancar lo que dejó una corrida anterior muerta.

Nada borraba nunca los segmentos crudos de `datos\streams\`: por cada
`.mp4` terminado quedaba para siempre una copia entera del mismo material
en fMP4. `nimbo\cosecha_streams.py` es quien lo barre, y vive en Nimbo, no
en el detector, porque hace falta cruzar dos señales que viven en lugares
distintos: el detector solo sabe "¿esta sesión ya está unida?"
(`unido.json`), y solo Nimbo sabe "¿alguien la está mirando en vivo ahora
mismo?" (`vivo.sesiones_vivas()`, que a su vez lee el dict fusionado de
`estado\detector.json` + `estado\directo.json`, no el disco). Una sesión
se borra solo si pasa las cuatro
compuertas: tiene `unido.json` (si no, es una grabación pendiente que
`recuperar_pendientes()` todavía puede rehacer, y es la única copia que
existe); no aparece en `vivo.sesiones_vivas()`; y pasaron tanto
`dias_segmentos` (config, defecto `1`; en esta instalación `0.25` = 6 h,
y acepta decimales porque `_borrables()` hace `dias * 86400` y nadie
coerciona el tipo) desde que se unió como
`GRACIA_MTIME_S` (5 min) desde el último archivo escrito en la carpeta —
ese margen por encima del `OLVIDAR_STREAM` del detector es la defensa
extra contra un escritor todavía activo; y (SPEC 23) su segmento más
nuevo **no** es más de `MARGEN_MARCADOR_S` (60 s) posterior a su
`unido.json` — un marcador prematuro (el bug del 2026-11-08:
`recuperar_pendientes()` unía sesiones vivas) deja todo lo grabado
después fuera de cualquier `.mp4`, `--unir` lo saltea como "ya unida", y
sin esta compuerta la cosecha borraba la única copia. Si la vieja es una
`_audio`, se protege también su hermana de video, sin la cual la
re-unión ya no se puede hacer. Corre sola cada 10 minutos desde
`servidor.py:_bucle_cosecha` y también a pedido (`POST
/api/streams/limpiar`, botón "Limpiar segmentos" en la pestaña
Grabaciones). No importa `detectar_m3u8.py` por el mismo motivo que
`vivo.py` no lo hace (ver "Los dos puentes" más abajo): porta sus propias
copias de `MARCADOR`/`CARPETA_SEGS`/`CARPETA_PLAYLISTS`.

Ese borrado **no va a la papelera** (`_borrar_definitivo`, SPEC 14), a
diferencia de todo lo que toca `grabaciones.py`. Un `.mp4` son horas de
grabación y la papelera es la red contra un click de más; un segmento ya
unido es regenerable mientras ese `.mp4` exista, y ya pasó las cuatro
compuertas. Con los segmentos en el SSD de sistema (`dir_segmentos` en
`C:`, SPEC 12) la papelera era además el problema entero: el espacio no
volvía hasta que Windows purgara por tope, así que `barrer()` informaba
bytes liberados que seguían ocupados. **`unido.json` se borra al final**,
y solo si todo el resto salió bien: si se fuera primero y algo quedara
trabado, esa carpeta no volvería a aparecer en `sesiones_unidas()` y
quedaría huérfana ocupando disco para siempre — mientras el marcador siga
ahí, la sesión queda en `errores` y el barrido siguiente la reintenta. El
botón "Limpiar segmentos" pide confirmación justo porque es el único lugar
donde una persona dispara esto a mano.

**Uniones pendientes (SPEC 23).** Una unión fallida (timeout, salida 0
sin `unido.json`, excepción) solo se loguea en los grabadores, y el único
reintento automático es `recuperar_pendientes()`, que corre solo al
construirse un `Detector`. `nimbo\union_pendiente.py` es quien las hace
visibles: `listar()` devuelve las `sin_unir` (segmentos sin `unido.json`)
y las `marcador_viejo` (la cuarta compuerta de arriba), excluyendo las
vivas (`vivo.sesiones_vivas()`) y las de último segmento con menos de
`GRACIA_PENDIENTE_S` (10 min). Una `_audio` con hermana de video nunca es
fila propia (se evalúa con su video), y las huérfanas quedan afuera.
`servidor.py:_bucle_cosecha` lo recalcula al arrancar y antes de cada
barrido, y lo publica como sección `pendientes` del delta (más
`union_manual`, la ref en curso). De ahí salen la alerta de salud
`uniones_pendientes` (`aviso`, o `error` si alguna ya falló un intento) y
la sección "Sin unir" de Grabaciones. **`POST /api/streams/unir`**
(`{"sesion": "<ref>"}` o `"todas"`; 202, 409 si ya corre una, 400 si la
ref no salió de `listar()`) es **el único lugar de `nimbo\` que lanza
`detectar_m3u8.py --unir`**, siempre como subproceso, con el entorno de
`motor.entorno_union()` (el mismo del directo) y nunca con un filtro
libre. Nada es automático: lo dispara el usuario. Éxito = cambió el mtime
de `unido.json`, igual que el directo. Una `marcador_viejo` se rehace
entera con `--forzar`; como `unir_sesion` no pisa un `.mp4` existente
(elige `base_2.mp4`), al terminar bien el viejo va a la Papelera y el
nuevo toma su nombre (si el renombre falla, queda `_N` y se avisa; el
nuevo nunca se borra). El turno global lo toma el propio subproceso.

### Detalles con historia

- **`sesion.py`** (cuenta real, pestaña "Siguiendo"). Automatizar el login
  con Playwright **no funciona** — Cloudflare detecta CDP (el protocolo de
  automatización, no la ventana) y corta con "Actividad automática
  detectada", probado tres veces. No reintentar ese camino. Desde SPEC 15
  el botón "Iniciar sesión" abre una ventana de Edge normal
  (`subprocess.Popen`, sin `--remote-debugging-port` y sin nadie del otro
  lado) ruteada por el proxy de grabación: el usuario se loguea a mano y
  `nimbo\puente.py` captura del propio tráfico las cookies + el
  `Authorization` del primer pedido autenticado a `/api/front/`
  (`login_sitio.py` orquesta precondiciones → pedido → ventana → recoger,
  y `servidor.py:_tarea_login` verifica el candidato con un pedido real
  antes de guardarlo — nunca a ciegas). El pegado manual de "Copiar como
  cURL/PowerShell" sigue andando igual, detrás de "otra forma": es la
  única salida si el sniffing falla (Cloudflare, un CDN nuevo, Edge sin
  CA). `sesion.json` equivale a la contraseña mientras la sesión viva:
  nunca loguear su contenido (ni el de `estado\sesion_capturada.json`,
  que es el mismo secreto de paso). Desde SPEC 09 vive cifrado con DPAPI
  (`CryptProtectData`/`CryptUnprotectData` por `ctypes`, atado al usuario
  + la máquina, encabezado `NIMBO-DPAPI-1`); `leer()` migra en silencio un
  archivo en claro de antes del cambio y, si DPAPI no está disponible,
  degrada a texto plano con un aviso en vez de fallar. `puente.py`
  duplica `_proteger()` (solo cifrar, no descifrar) por el mismo motivo
  que duplica constantes de `mp4.py`/`vivo.py`: corre en el Python
  empaquetado de mitmdump, no en el 3.12 de Nimbo. SPEC 21 agrega la misma
  cuenta para chaturbate: `sesion.py` se partió en `SesionBase` (todo lo
  agnóstico del sitio — el envoltorio DPAPI, la persistencia atómica, el
  bucle de paginación, los parsers de pegado) y `Sesion(SesionBase)`, que
  quedó con lo de stripchat y nada más — mismo criterio que SPEC 18 usó
  con `sitio.SitioBase`. `nimbo\sesion_chaturbate.py` (nuevo) tiene
  `SesionChaturbate(SesionBase)`: `EXIGE_AUTORIZACION = False` porque
  chaturbate no manda ningún header de autorización (su sesión es una
  cookie común, a diferencia del JWT de stripchat), y
  `estado()["expira"]` sale siempre `None` porque no hay JWT del que
  sacar un vencimiento. `nimbo\puente.py` generalizó su hook `request()`
  a una tabla `REGLAS_LOGIN` (una fila por sitio: sufijo de host, prefijo
  de path, header o cookie marcadora) que se evalúa recién después de
  leer el permiso — el camino caliente del detector sale en un acceso a
  atributo. La cookie marcadora de chaturbate en esa tabla **no está
  confirmada contra una cuenta real** (placeholder de convención Django);
  correr `pruebas\sonda_login_chaturbate.py` con un `--curl` de una
  sesión real es el paso pendiente antes de confiar en el botón "Iniciar
  sesión" de chaturbate en producción — ver el docstring de
  `sesion_chaturbate.py`. Archivo aparte (`estado\sesion_chaturbate.json`,
  bajo `estado\`, no en la raíz como `sesion.json`): un error en el
  formato nuevo no puede dejar sin sesión a stripchat, que es el sitio
  que graba 24/7.
- **`user.status` miente durante una cámara oculta** (SPEC 24). Con un
  show CrazyTicket / "Hidden Cam" el sitio sigue diciendo `public`; el
  directo pedía master y playlist, no llegaba video real y la interfaz
  pintaba SHOW PÚBLICO + SIN SEÑAL. `mouflon.show_oculto()` lo detecta
  con el resto del JSON de `/cam` (`isCamAvailable is False` + `cam.show`
  activo, sin `endedAt` — `cam.show` queda viejo después de terminar el
  show, así que solo no sirve) y el directo lo trata **igual que un
  privado**: `_publico()` da `False`, se congela la sesión y
  `@inactividad` la cierra si no vuelve. El criterio es **provisorio**: no
  hay todavía una muestra real del caso (`pruebas\RESULTADOS.md` §8,
  `pruebas\sonda_estados.py --vigilar` para cazarla). Ante cualquier clave
  faltante devuelve `None` → vuelve a lo de antes (intentar grabar), nunca
  a dejar de grabar. El estado se publica aparte (`cam_oculta`), nunca
  inyectado en `estado_cam`, y la interfaz lo muestra como CAM OCULTA
  (clase `privado`, sin REC, con su chip de filtro). No cubre al
  supervisor ni a modelos fuera de la lista (`sitio.py:estado()` sigue con
  `RE_ESTADO`).
- **`sitio.py`** sale por el proxy de grabación (para que las `@vpn=` usen
  el túnel) y **nunca** toca `nucleo\perfil\`, que es exclusivo del
  supervisor. `estado()` reusa el `RE_ESTADO` del propio `supervisor.py` en
  vez de copiarlo. `buscar()` usa un endpoint no oficial descubierto
  mirando el tráfico del sitio: si cambia, devuelve `[]` y todo lo demás
  sigue andando.
- **`tunel_lista.py`** (SPEC 25) es el transporte de todo lo que arma la
  lista de modelos: Siguiendo (`sesion.py`/`sesion_chaturbate.py`), estado
  online y búsqueda (`sitio.py`/`sitio_chaturbate.py`) y miniaturas
  (`SitioBase.imagen`), de los dos sitios. Con `vpn_lista` prendida
  (`config.json`, defecto `True`, conmutador en Ajustes) eso sale por el
  proxy HTTP de wireproxy (`M3U8_TUNEL`) **directo desde Nimbo**, no por
  mitmdump + `x-grab-tunel` como las `@vpn=`: ese camino solo tuneliza
  `TUNEL_HOSTS` (chaturbate saldría directo), cae a directo en silencio si
  el detector no tiene túnel (imposible avisar) y exige el detector vivo.
  Sin túnel (motor parado, wireproxy caído) cae a directo, publica
  `estado["vpn_lista"]` y `salud.py` levanta la alerta `vpn_lista`; tras un
  fallo del túnel **abierto** (acepta y después corta o se cuelga) va
  directo `COOLDOWN_FALLO_S` (60 s) sin reintentar; con el puerto cerrado no
  hay cooldown (la sonda a loopback es instantánea), si no el primer
  refresco tras arrancar el motor salía directo con el túnel ya arriba. Apagada,
  `sitio.py` vuelve exactamente a `_abridor(vpn)` de siempre. El núcleo
  solo ganó `chaturbate.py:pedir/consultar_estado(..., abrir=None)`: el
  grabador no lo pasa y con `None` es `urlopen` como antes.
- **`grabaciones.py`** borra siempre a la **Papelera** (`SHFileOperationW`
  vía ctypes), nunca `os.remove`: son horas de grabación. Las duraciones
  salen del nombre del archivo cuando se puede, y si no de un `ffmpeg -i`
  en segundo plano (máx. 2 a la vez) cacheado en `estado\duraciones.json`.
- **`miniaturas.py`** genera la portada (un fotograma real, no el avatar
  del sitio) de cada grupo de `grabaciones.py` para la pestaña
  Grabaciones. A diferencia de todo lo que toca `grabaciones.py`, esto es
  **cache regenerable**: los `.jpg` viven en `datos\miniaturas\` y se
  borran con `os.remove` (nunca a la papelera), con su índice de validez
  en `estado\miniaturas.json`. La genera `servidor.py:_bucle_miniaturas`
  de a `TOPE_MINIATURAS_POR_TICK` por vez, nunca en el camino de un
  pedido HTTP — un listado con cientos de `.mp4` sin portada no puede
  disparar cientos de `ffmpeg` de una.
- **`temporizador_previa.worker.js`** es un Web Worker a propósito:
  Chromium frena los timers del hilo principal cuando la ventana pierde el
  foco, y la previa tiene que seguir refrescando en segundo plano.
  `vista_registro.js` usa `setInterval` normal justo por lo contrario.
- **`registro.py`** nunca lee los `.jsonl` enteros: va al final del
  archivo actual y retrocede en bloques de 64 KB, cruzando al `.1` si
  hace falta; el `cursor` que devuelve es `"<idx>:<offset>"` (0 = actual,
  1 = el `.1`), opaco para quien lo pide — `servidor.py` y
  `vista_registro.js` solo lo mandan de vuelta tal cual.
- Nada está clavado a una letra de unidad: la raíz se calcula desde la
  ubicación de `ajustes.py`.

### Empaquetado para otra máquina

`empaquetado\` produce un instalador que lleva **todo adentro** (Python
embebido, `mitmdump.exe`, `ffmpeg.exe`, `wireproxy.exe` y opcionalmente
Chromium): el que lo recibe no instala nada aparte. No corre en el día a
día — ver `specs\distribucion_instalador.md` y `empaquetado\LEEME.md`.

Lo que hay que saber si se toca algo de ahí:

- **La copia de desarrollo no cambia en nada.** `ajustes.python_embarcado()`
  / `mitmdump_embarcado()` / `navegadores_embarcados()` devuelven `""` si no
  existe `runtime\`, y `licencia.activa()` devuelve `False` si el proceso no
  está compilado (ver `specs\07-licencia_inviolable.md`) — ya no depende de
  que exista `nimbo\licencia_publica.json`, que el usuario final podía
  borrar para apagar la licencia. Sin `runtime\` ni `nimbo\licencia_clave.py`
  (que el repo no trae: lo genera y borra `construir.py` alrededor de
  Nuitka, y está en `.gitignore`), todo se resuelve igual que antes.
- `construir.py` copia por **lista blanca** (`_ARBOL`), nunca por "el repo
  menos exclusiones", y antes de terminar `auditar()` **aborta** si en el
  paquete apareció un `.conf` (claves privadas de WireGuard), `sesion.json`,
  `grabar.txt` o `config.json`. Si se agrega una carpeta al runtime hay que
  sumarla a `_ARBOL` a mano — es a propósito: una lista negra olvidada es
  como se filtra una credencial.
- El Python *embeddable* trae un `._pth`, y eso **apaga el agregado
  automático de la carpeta del script a `sys.path`** — justo lo que hace
  funcionar los imports planos (abajo). `_habilitar_site()` agrega
  `..\..\nimbo` ahí; sin esa línea Nimbo no arranca en el paquete.
- La CA de mitmproxy **no** la instala el instalador: es un botón en el
  banner de puesta a punto (`preflight.instalar_certificado`, `certutil
  -user -addstore ROOT`, sin admin). Un instalador que agrega una CA raíz en
  silencio hace lo mismo que un malware.
- La licencia (`licencia.py` + `firma.py`, Ed25519 en stdlib pura) verifica
  un token **firmado** con `exp` adentro, y tolera estar sin red mientras el
  token viva: si exigiera red en cada arranque, un corte de internet dejaría
  la noche sin grabar. Si vence con grabaciones en curso, `_bucle_licencia`
  avisa y llama a `Motor.parar()` — nunca mata nada a lo bruto.
- Compilar con Nuitka (`empaquetado\compilar.py`) es el **default** de
  `--todo`, no un paso opcional: `construir.py` lo llama él mismo
  (`compilar_con_nuitka()`) y `--sin-compilar` es el escape para armar un
  paquete abierto a propósito. Cierra `nimbo\` + `grabador_directo.py` +
  `grabador_chaturbate.py` + `chaturbate.py` (SPEC 18: mismo criterio que
  el camino directo — nada fuera del binario los necesita). **No**
  cierra `detectar_m3u8.py`, `puente.py`, `supervisor.py`, `mouflon.py` ni
  `cerrojo_union.py` (SPEC 19): los dos primeros los carga mitmdump por
  ruta, `mouflon.py` lo importa el detector al correr (tabla de claves
  MOUFLON en disco igual — `specs\08-cobertura_codigo.md`, Decisiones:
  cerrarla es su propio spec), y `cerrojo_union.py` lo importa
  `detectar_m3u8.py` por el mismo motivo, además de ser quien usan los dos
  grabadores ya compilados.
- **Adentro del binario no se puede calcular una ruta desde uno mismo.**
  Nuitka deja `sys.executable` apuntando a un `python.exe` que **no
  existe**, y el `__file__` de cada módulo es nocional: cae en
  `<paquete>\nimbo\`, no donde vivía el `.py`. Lo que sí vale es
  `sys.argv[0]` y el marcador `__compiled__` (`sys.frozen` es de
  PyInstaller, Nuitka no lo define). De ahí salen cuatro cosas que no son
  opcionales, las tres primeras para que el camino directo grabe:
  `ajustes.ejecutable()` para relanzarse (`motor._cmd_directo`),
  `M3U8_GRABAR` al hijo directo (si no, `grabador_directo` busca
  `grabar.txt` al lado de un `__file__` que no existe y se queda sin lista
  en silencio), y `lanzador_directo._rutas_compilado()`, que le pisa
  `AQUI`/`DETECTAR_PY`/`PYTHON_EXE` para que `detectar_m3u8.py --unir`
  tenga con qué correr — parchear desde afuera, como
  `lanzador_supervisor.py`, para no tocar el núcleo. La cuarta es
  `ajustes.nucleo_requerido()`, que no pide `grabador_directo.py` en disco
  cuando está adentro del binario. Las cuatro fallaban **sin un solo error
  en el log** (`specs\08-cobertura_codigo.md`, "Lo que apareció al
  verificar").
- `auditar(salida, compilado)` es la red: con un build compilado **aborta**
  si quedó cualquier `nimbo\*.py` fuera de `_PY_EN_DISCO_COMPILADO`, si
  falta `nimbo\Nimbo.exe` o si se coló `grabador_directo.py`. Un
  `--compilado` que silenciosamente no se aplicó es el mismo tipo de fallo
  que un `.conf` que se cuela. `paquete.json` deja escrito
  `"compilado"`/`"js_minificado"` para poder contestar después "¿este
  `.exe` que mandé estaba cerrado?".
- Los `.js` del paquete se minifican con `esbuild` **sin bundlear** (los
  módulos se importan por nombre entre sí). Si no hay `npx`/`esbuild`,
  `minificar_js()` avisa y sigue: `runtime\` no lleva Node y un build sin
  Node tiene que seguir saliendo, igual que `app.css` va versionado por el
  mismo motivo.

### Imports planos

Los módulos de `nimbo\` se importan **sin paquete** (`import ajustes as
ajustes_mod`), porque `app.py` se ejecuta como script y su carpeta queda en
`sys.path`. No convertirlos en imports relativos sin cambiar también
`arrancar.bat`.
