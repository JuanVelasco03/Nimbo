"""Transporte de los pedidos "de lista" por el tunel de la VPN (SPEC 25).

Siguiendo (sesion.py / sesion_chaturbate.py), el estado online y la
busqueda (sitio.py / sitio_chaturbate.py) y las miniaturas
(SitioBase.imagen) de los dos sitios pasan por abrir(). Con la
preferencia vpn_lista prendida, el pedido sale por el proxy HTTP que
expone wireproxy en M3U8_TUNEL (la seccion [http] BindAddress del .conf
generado por el detector), directo desde Nimbo -- NO por mitmdump con la
cabecera x-grab-tunel, que es el camino de las @vpn=:

- el detector solo tuneliza los hosts de TUNEL_HOSTS (stripchat y sus
  espejos): chaturbate saldria directo aunque llevara la cabecera;
- si el detector no tiene tunel reenvia directo EN SILENCIO, y Nimbo no
  podria saber si el pedido salio por la VPN para avisar;
- exige el detector vivo.

Por wireproxy el TLS va de punta a punta con el certificado real, sirve
para cualquier host, y "conexion rechazada" en el puerto del tunel es una
senal clara de que no esta.

Sin tunel (motor parado, wireproxy caido, M3U8_TUNEL vacio) el pedido
cae a directo: una lista vacia por un tunel gratis caido es peor que una
lista sin VPN avisada. Ese estado se publica (estado()) y salud.py lo
convierte en la alerta "vpn_lista". Tras un fallo se va directo
COOLDOWN_FALLO_S sin reintentar el tunel, para no pagar su timeout en cada
pedido ni alternar de IP a cada rato.

Estado de modulo a proposito: vive solo en el proceso de Nimbo (el nucleo
nunca importa esto) y lo comparten las cuatro clases que piden, que
servidor.py construye por separado. Solo libreria estandar.
"""

import os
import socket
import threading
import time
import urllib.error
import urllib.request

COOLDOWN_FALLO_S = 60      # tras un fallo del tunel ABIERTO, cuanto ir directo sin reintentarlo
TOPE_SONDA_S = 0.5         # connect TCP al puerto de wireproxy

# Mismo defecto y mismo parseo que motor.py (TUNEL_DEFECTO /
# Motor._direccion_tunel) y detectar_m3u8.py (TUNEL): las tres puntas leen
# M3U8_TUNEL del mismo entorno, asi que coinciden siempre.
TUNEL_DEFECTO = "127.0.0.1:25345"

# Lo que contesta wireproxy cuando no pudo llegar al destino por el tunel.
_HTTP_DEL_TUNEL = (502, 503, 504)

_lock = threading.Lock()
_ajustes = None
_detector_vivo = None      # callable -> bool, o None
_registrar = None          # callable(nivel, mensaje), o None
_estado = {"activa": False, "por_tunel": None, "motivo": None, "desde": None}
_fallo_hasta = 0.0
_motivo_fallo = None


def configurar(ajustes, detector_vivo=None, registrar=None) -> None:
    """La llama Aplicacion.__init__ una vez. detector_vivo distingue
    "motor parado" de "tunel caido" en el motivo; registrar deja una linea
    en el log por cada transicion tunel<->directo (nunca una por pedido)."""
    global _ajustes, _detector_vivo, _registrar
    _ajustes = ajustes
    _detector_vivo = detector_vivo
    _registrar = registrar


def _activa() -> bool:
    if _ajustes is None:
        return False
    try:
        return bool(_ajustes["vpn_lista"])
    except KeyError:
        return False


def _destino():
    """(host, puerto) del tunel, o None si M3U8_TUNEL esta vacio o roto."""
    destino = os.environ.get("M3U8_TUNEL", TUNEL_DEFECTO).strip()
    if not destino:
        return None
    host, _, puerto = destino.rpartition(":")
    if not puerto.isdigit():
        return None
    return (host or "127.0.0.1"), int(puerto)


def _motivo_sin_tunel() -> str:
    vivo = None
    if _detector_vivo is not None:
        try:
            vivo = bool(_detector_vivo())
        except Exception:
            vivo = None
    return "motor parado" if vivo is False else "tunel caido"


def _anotar(activa, por_tunel, motivo=None) -> None:
    """Actualiza el estado publicado y registra SOLO las transiciones."""
    with _lock:
        previo = dict(_estado)
        motivo = motivo if por_tunel is False else None
        cambio = previo["por_tunel"] != por_tunel or previo["motivo"] != motivo
        _estado["activa"] = activa
        _estado["por_tunel"] = por_tunel
        _estado["motivo"] = motivo
        if cambio:
            _estado["desde"] = time.time() if por_tunel is not None else None
    if not cambio or _registrar is None or por_tunel is None:
        return
    try:
        if por_tunel:
            _registrar("INFO", "lista de modelos: sale por el tunel de la VPN")
        else:
            _registrar("WARNING", "lista de modelos: sin tunel (%s), se pide directo"
                       % motivo)
    except Exception:
        pass


def _abridor_directo(contexto):
    if contexto is None:
        return urllib.request.build_opener()
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=contexto))


def _abridor_tunel(destino, contexto):
    url_proxy = "http://%s:%d" % destino
    handlers = [urllib.request.ProxyHandler({"http": url_proxy, "https": url_proxy})]
    if contexto is not None:
        handlers.append(urllib.request.HTTPSHandler(context=contexto))
    return urllib.request.build_opener(*handlers)


def _sonda(destino) -> bool:
    try:
        with socket.create_connection(destino, timeout=TOPE_SONDA_S):
            return True
    except OSError:
        return False


def _marcar_fallo(motivo) -> None:
    global _fallo_hasta, _motivo_fallo
    with _lock:
        _fallo_hasta = time.monotonic() + COOLDOWN_FALLO_S
        _motivo_fallo = motivo


def _es_fallo_de_transporte(exc) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in _HTTP_DEL_TUNEL
    if isinstance(exc, urllib.error.URLError):
        return isinstance(exc.reason, (OSError, socket.timeout, str))
    return isinstance(exc, (OSError, TimeoutError))


def _copia(req):
    """ProxyHandler MUTA el Request (set_proxy: host y selector pasan a ser
    los del proxy), asi que reintentar directo con el mismo objeto volveria
    a pegarle al tunel caido. El intento por tunel va con una copia."""
    copia = urllib.request.Request(req.full_url, data=req.data,
                                   headers=dict(req.headers), method=req.get_method())
    for k, v in req.unredirected_hdrs.items():
        copia.add_unredirected_header(k, v)
    return copia


def abrir(req, timeout, contexto=None):
    """-> respuesta de urllib (context manager), como opener.open().

    Lanza lo mismo que urlopen: los llamadores ya tragan HTTPError/
    URLError/OSError. Un HTTPError del sitio (401/403/404...) por el tunel
    se propaga tal cual -- el tunel anduvo, no se reintenta directo."""
    if not _activa():
        _anotar(False, None)
        return _abridor_directo(contexto).open(req, timeout=timeout)

    destino = _destino()
    if destino is None:
        _anotar(True, False, "tunel desactivado")
        return _abridor_directo(contexto).open(req, timeout=timeout)

    with _lock:
        en_cooldown = time.monotonic() < _fallo_hasta
        motivo_previo = _motivo_fallo
    if en_cooldown:
        _anotar(True, False, motivo_previo or _motivo_sin_tunel())
        return _abridor_directo(contexto).open(req, timeout=timeout)

    if not _sonda(destino):
        # Puerto cerrado: SIN cooldown. La sonda es un connect a loopback
        # (rechazo instantaneo, tope TOPE_SONDA_S), asi que repetirla en
        # cada pedido no cuesta nada -- y con cooldown, el primer refresco
        # despues de arrancar el motor salia directo aunque el tunel ya
        # estuviera arriba (las geobloqueadas no aparecian en Siguiendo).
        # El cooldown queda solo para el tunel que acepta y despues falla
        # o se cuelga, que es el que cuesta un timeout entero.
        motivo = _motivo_sin_tunel()
        _anotar(True, False, motivo)
        return _abridor_directo(contexto).open(req, timeout=timeout)

    try:
        respuesta = _abridor_tunel(destino, contexto).open(_copia(req), timeout=timeout)
    except Exception as exc:
        if not _es_fallo_de_transporte(exc):
            _anotar(True, True)   # contesto el sitio: el tunel anduvo
            raise
        _marcar_fallo("tunel caido")
        _anotar(True, False, "tunel caido")
        return _abridor_directo(contexto).open(req, timeout=timeout)
    _anotar(True, True)
    return respuesta


def estado() -> dict:
    """{"activa", "por_tunel", "motivo", "desde"} -- ver el spec. activa
    se recalcula aca (la preferencia puede cambiar sin ningun pedido de
    por medio) y, apagada, el resto se informa en None."""
    activa = _activa()
    with _lock:
        if not activa:
            return {"activa": False, "por_tunel": None, "motivo": None, "desde": None}
        return dict(_estado, activa=True)
