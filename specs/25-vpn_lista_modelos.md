# SPEC 25 — La lista de modelos siempre por la VPN

> **Estado:** Implementado
> **Depende de:** SPEC 16 (avisos de salud), SPEC 18 (segundo sitio, chaturbate),
> SPEC 21 (login chaturbate)
> **Fecha:** 2026-11-29
> **Objetivo:** Que todo pedido con el que Nimbo averigua qué modelos están en vivo
> (Siguiendo, refresco de "Modelos", búsqueda y sus miniaturas, de los dos sitios) salga
> por el túnel de la VPN, con una opción en Ajustes para prenderlo/apagarlo.

---

## Por qué

Hoy la VPN solo la usan las modelos marcadas `@vpn=`, y por un camino indirecto:
`sitio.py:_abridor(vpn=True)` manda el pedido al proxy de grabación (mitmdump, `:8080`)
con la cabecera `x-grab-tunel`, y el detector lo reenvía a wireproxy
(`detectar_m3u8.py:_enrutar`). Todo lo demás sale directo:

- `sesion.py:Sesion._pedir_pagina` y `sesion_chaturbate.py:_pedir_pagina` (Siguiendo) →
  `urllib.request.urlopen` pelado.
- `sitio.py:estado/buscar/imagen` → directo salvo `@vpn=`.
- `sitio_chaturbate.py:estado` → `nucleo\scripts\chaturbate.py:consultar_estado` → `pedir()`
  con `urlopen`; `buscar` → `urlopen`.

El camino del detector **no sirve** para esto:

1. Solo tuneliza hosts de `TUNEL_HOSTS` (`stripchat.com,xhamsterlive.com,xlivesex.com`):
   chaturbate saldría directo aunque lleve la cabecera.
2. Si no hay túnel (`self.tunel` None) reenvía directo **en silencio**: Nimbo no puede
   saber si el pedido salió por la VPN o no, así que no puede avisar.
3. Exige el detector vivo.

wireproxy ya expone un proxy HTTP con CONNECT en `M3U8_TUNEL` (defecto
`127.0.0.1:25345`, sección `[http] BindAddress` del `.conf` generado). Nimbo puede usarlo
directo: sirve para cualquier host, TLS de punta a punta con el certificado real (sin
mitmproxy en el medio) y "conexión rechazada" = túnel no disponible, detectable.

---

## Alcance

**Entra:**

1. Preferencia nueva `vpn_lista` en `config.json` (bool, **defecto `True`**), con su
   conmutador en Ajustes → preferencias. Se lee por pedido: cambiarla no requiere reiniciar.
2. Módulo nuevo `nimbo\tunel_lista.py`: el único transporte de los pedidos "de lista".
   Con `vpn_lista` prendida intenta por el proxy HTTP de wireproxy; si el túnel no está,
   **cae a directo** y lo registra como degradado.
3. Pasan por `tunel_lista` (los dos sitios):
   - Siguiendo: `Sesion._pedir_pagina`, `SesionChaturbate._pedir_pagina` (incluye la
     verificación del login en `servidor.py:_tarea_login`, que usa el mismo camino).
   - Refresco de "Modelos" y búsqueda: `Sitio.estado`, `Sitio.buscar`,
     `Chaturbate.estado`, `Chaturbate.buscar`.
   - Miniaturas: `SitioBase.imagen` (stripchat y chaturbate, `/api/sitio/imagen`).
4. Alerta de salud `vpn_lista` (nivel `aviso`) mientras la opción está prendida y el
   último pedido salió directo por falta de túnel — incluido el caso motor parado. Se
   apaga sola al volver a salir por el túnel. Más una línea por el logger de Nimbo
   **solo en cada transición** túnel↔directo.
5. `chaturbate.py:pedir()` y `consultar_estado()` aceptan un parámetro opcional
   `abrir=None` (callable `abrir(req, timeout)`); con `None` hacen exactamente lo de hoy.

**No entra:**

- Los grabadores: detector, supervisor, camino directo y chaturbate siguen como hoy
  (`grabador_chaturbate.py` sigue llamando `consultar_estado` sin `abrir`).
- La ventana de Edge del login (SPEC 15/21), actualizaciones, licencia: sin cambios.
- Levantar un wireproxy propio de Nimbo cuando el motor está parado: con el motor parado
  no hay túnel → directo + aviso.
- Tocar `TUNEL_HOSTS`, `_enrutar` ni nada de `detectar_m3u8.py`.
- Con `vpn_lista` apagada, nada cambia: `@vpn=` sigue por mitmdump + cabecera como hoy.

---

## Modelo de datos

**`config.json`** (`ajustes.py`, `DEFECTOS`):

```python
"vpn_lista": True,   # SPEC 25: lista/Siguiendo/busqueda/miniaturas por el tunel
```

**`nimbo\tunel_lista.py`** — estado de módulo (vive solo en el proceso de Nimbo; el
núcleo nunca lo importa):

```python
COOLDOWN_FALLO_S = 60      # tras un fallo del tunel, cuanto ir directo sin reintentarlo
TOPE_SONDA_S = 0.5         # connect TCP al puerto de wireproxy

def configurar(ajustes) -> None        # la llama Aplicacion.__init__ una vez
def abrir(req, timeout, contexto=None)  # -> respuesta de urllib (context manager)
def estado() -> dict
# {"activa": bool,          # vpn_lista prendida
#  "por_tunel": bool|None,  # como salio el ultimo pedido; None = ninguno todavia
#  "motivo": str|None,      # "motor parado" | "tunel caido" | "tunel desactivado"
#  "desde": float|None}     # epoch del ultimo cambio de por_tunel
```

Lógica de `abrir()`:

1. `vpn_lista` apagada → opener directo (con `contexto` si se pasó) → igual que hoy.
2. Destino = `M3U8_TUNEL` del entorno con el mismo parseo que
   `motor.py:_direccion_tunel` (vacío → `motivo="tunel desactivado"`, directo).
3. Si hubo un fallo hace menos de `COOLDOWN_FALLO_S` → directo.
4. Si no: `ProxyHandler({"http","https": "http://<destino>"})` + `HTTPSHandler(contexto)`.
   Si falla **a nivel transporte** (`URLError` cuyo `reason` es `OSError`/timeout, o
   `HTTPError` 502/503/504 que contesta wireproxy, no el sitio) → marca el fallo, reintenta
   **una vez directo** y devuelve eso. Un `HTTPError` del sitio (401/403/404…) se propaga
   tal cual: el túnel anduvo.
5. `motivo`: `"motor parado"` si el `connect` al puerto es rechazado y no hay detector
   vivo (`estado["motor"]` lo sabe; `tunel_lista` recibe esa señal de `servidor.py`), si
   no `"tunel caido"`.
6. La cabecera `x-grab-tunel` **no** se agrega por este camino (no pasa por mitmdump).

**`app.estado["vpn_lista"]`** = `tunel_lista.estado()`, publicado como sección del delta
por `_bucle_estado` (firma: la tupla del dict).

**Alerta** (`salud.py`):

```python
{"clave": "vpn_lista", "tipo": "vpn", "nivel": "aviso",
 "titulo": "La lista de modelos sale sin VPN",
 "texto": "<motivo>: se pide directo hasta que el tunel vuelva"}
```

Solo si `activa and por_tunel is False`.

---

## Plan de implementación

1. **`ajustes.py` + `servidor.py`**: `vpn_lista: True` en `DEFECTOS`; sumarla a la lista
   de claves bool que acepta `POST` de preferencias (`servidor.py:~1717`) y a lo que
   devuelve el `GET` (`~1460`). Sistema funciona igual (nadie la lee todavía).
2. **`nimbo\tunel_lista.py`** con `configurar/abrir/estado` según el modelo de datos.
   Sin llamadores todavía.
3. **Stripchat**: `SitioBase._abridor/_pedir/imagen` y `Sitio.estado/buscar` usan
   `tunel_lista.abrir(req, tope, contexto=_CONTEXTO_SSL)` cuando `vpn_lista` está
   prendida; apagada, siguen con `_abridor(vpn)` de hoy (mitmdump + cabecera para `@vpn=`).
   `Sesion._pedir_pagina` → `tunel_lista.abrir(req, TOPE_PAGINA_S)`.
4. **Núcleo, compatible hacia atrás**: `chaturbate.py:pedir(..., abrir=None)` y
   `consultar_estado(..., abrir=None)`; `None` = `urlopen` como hoy.
5. **Chaturbate en Nimbo**: `Chaturbate.estado` pasa `abrir=tunel_lista.abrir`;
   `Chaturbate.buscar` y `SesionChaturbate._pedir_pagina` usan `tunel_lista.abrir`.
   `imagen` ya queda cubierta por el paso 3 (`SitioBase`).
6. **`servidor.py`**: `tunel_lista.configurar(ajustes)` en `Aplicacion.__init__`; pasarle
   la señal "detector vivo" del motor; publicar `estado["vpn_lista"]` en `_bucle_estado`.
7. **`salud.py`**: `_alerta_vpn_lista(estado)` agregada en `evaluar()`.
8. **`vista_ajustes.js`**: entrada en `PREFERENCIAS`:
   `{ clave: "vpn_lista", etiqueta: "Pedir la lista de modelos por la VPN", ayuda: "Siguiendo,
   el estado online, la busqueda y las miniaturas de los dos sitios salen por el tunel de
   la VPN. Si el tunel no esta (motor parado o caido) se piden directo y aparece un aviso." }`.
9. **CLAUDE.md**: párrafo en "Detalles con historia" (por qué no se usa mitmdump +
   cabecera) y fila/mención de `tunel_lista.py` donde se describe `sitio.py`. Actualizar
   el comentario de `SitioBase._abridor` ("chaturbate nunca pasa vpn=True") que deja de ser
   cierto con la opción prendida.

---

## Criterios de aceptación

- [ ] `config.json` sin la clave → `ajustes["vpn_lista"]` es `True`.
- [ ] El conmutador aparece en Ajustes, persiste en `config.json` y el siguiente pedido
      ya respeta el valor nuevo sin reiniciar Nimbo.
- [ ] Motor arrancado con túnel, opción prendida: `netstat`/log de wireproxy muestra
      conexiones a `stripchat.com` y `chaturbate.com` al refrescar Siguiendo y "Modelos";
      `estado["vpn_lista"]["por_tunel"]` es `True`; no hay alerta `vpn_lista`.
- [ ] Mismo escenario, opción apagada: ningún pedido de lista pasa por el puerto de
      wireproxy (salvo `@vpn=` vía mitmdump, como hoy).
- [ ] Motor parado, opción prendida: Siguiendo y "Modelos" se siguen llenando; aparece la
      alerta `vpn_lista` con motivo "motor parado".
- [ ] Matar `wireproxy.exe` con el motor andando: la lista sigue llenándose (directo), la
      alerta aparece con "tunel caido"; al volver el túnel la alerta se va sola en ≤ 60 s +
      un ciclo de refresco.
- [ ] Una sola línea de log por transición túnel↔directo, no una por pedido.
- [ ] Un 401 del sitio por Siguiendo vía túnel sigue dando "sesion caducada" (no se
      reintenta directo).
- [ ] `grabador_chaturbate.py` sin cambios de comportamiento: `consultar_estado` sin
      `abrir` hace `urlopen` como antes (`git diff` del núcleo solo agrega el parámetro).
- [ ] Miniaturas de las dos grillas cargan con la opción prendida (por túnel) y con el
      motor parado (directo).

---

## Decisiones tomadas y descartadas

- **Directo a wireproxy, no mitmdump + `x-grab-tunel`.** El camino del detector no
  tuneliza chaturbate (`TUNEL_HOSTS`), cae a directo sin que nadie se entere y exige el
  detector vivo. Descartado agregar `chaturbate.com` a `TUNEL_HOSTS`: toca el núcleo y
  sigue sin permitir el aviso.
- **Sin túnel → directo + aviso**, no fallar. Una lista vacía por un túnel gratis caído
  es peor que una lista sin VPN avisada. Descartado el modo estricto.
- **Motor parado → directo + aviso**, sin levantar un wireproxy propio de Nimbo (otro
  dueño del puerto 25345 pelearía con el watchdog de `motor.py`).
- **Defecto prendido**, a pedido del usuario.
- **Miniaturas incluidas**, a pedido del usuario, pese a sumar tráfico al túnel (son
  imágenes chicas y ya están cacheadas en RAM por `SitioBase`).
- **Los dos sitios**, a pedido del usuario. Es una excepción acotada a "chaturbate sin
  VPN" de SPEC 18: solo la lista, el grabador de chaturbate sigue sin VPN.
- **Parámetro `abrir=None` en `chaturbate.py`** en vez de portar `consultar_estado` a
  Nimbo: una sola copia del protocolo; el defecto deja al grabador idéntico.
- **Fallback por pedido con cooldown de 60 s**, no sonda periódica: sin pedidos no hay
  nada que vigilar, y el cooldown evita pagar el timeout del túnel en cada pedido.
  **Corregido en la prueba real:** el cooldown aplica solo cuando el túnel acepta la
  conexión y después falla/se cuelga. Con el puerto cerrado (sonda rechazada) no hay
  cooldown: la sonda es instantánea y, con cooldown, el primer "Actualizar" de Siguiendo
  después de arrancar el motor salía directo con el túnel ya arriba (sin geobloqueadas).

---

## Riesgos identificados

- **Túnel gratis lento**: los pedidos de lista compiten con las `@vpn=` que graban por el
  mismo wireproxy. Son KB por pedido salvo miniaturas; `CUPO_SITIO`/`CUPO_IMAGEN` ya
  acotan la concurrencia. Si molesta, apagar la opción.
- **Cookies atadas a IP**: si el sitio invalida la sesión al cambiar de IP entre túnel y
  directo (fallback), Siguiendo puede dar "sesion caducada". Mitigación: el cooldown
  evita alternar en cada pedido; se observa en producción.
- **Timeout del túnel colgado** (puerto abierto pero el peer WireGuard muerto): el primer
  pedido paga el `timeout` completo antes de caer a directo; los siguientes 60 s van
  directo.
- **Editar `chaturbate.py` con Nimbo grabando**: no recarga en caliente (no lo carga
  mitmdump), pero aplicar el cambio con el motor parado igual, por regla del repo.
