"""Donde esta todo y como se configura Nimbo.

Nada esta clavado a una letra de unidad: la raiz se calcula desde la
ubicacion de este archivo. Se puede redirigir todo con NIMBO_BASE, que es
como se prueba sin tocar la instalacion de verdad.

Nimbo es un proyecto totalmente independiente de F:\\grabador: no lo lee en
ningun momento del runtime. El motor de captura (detectar_m3u8.py +
supervisor.py, mas ffmpeg.exe/wireproxy.exe y sus datos operativos) vive
copiado dentro de nucleo\\ (ver CLAUDE.md, seccion "El nucleo copiado", para
por que la copia tiene que respetar el nombre scripts\\ -- ambos scripts
calculan su propia base a partir de esa carpeta).

Las grabaciones y los streams a medio unir se guardan en <raiz>\\datos:
motor.py arranca el detector con M3U8_BASE=<raiz>\\datos, mecanismo que
detectar_m3u8.py ya trae para redirigir streams\\ y grabaciones\\ sin
tocarlo. grabar.txt y activos.txt siguen junto al script, en
nucleo\\scripts\\ (M3U8_BASE no los mueve: son operativos del detector, no
datos de usuario; ver ajustes.dir_datos).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

import licencia as licencia_mod
import rutas as rutas_mod

# -- raiz del proyecto -----------------------------------------------------

# ajustes.py vive en <raiz>\nimbo\, asi que la raiz es dos niveles arriba.
_AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.environ.get("NIMBO_BASE") or os.path.dirname(_AQUI)

CONFIG = os.path.join(RAIZ, "config.json")
DIR_ESTADO = os.path.join(RAIZ, "estado")
DIR_REGISTRO = os.path.join(RAIZ, "registro")
DIR_WEB = os.path.join(_AQUI, "web")
# El motor de captura, copiado (ver docstring del modulo y CLAUDE.md,
# "El nucleo copiado"). El nombre de la subcarpeta scripts\ no es
# cosmetico: supervisor.py y detectar_m3u8.py la reconocen por nombre
# (SUBCARPETAS_SCRIPT) para calcular su propia base.
DIR_NUCLEO = os.path.join(RAIZ, "nucleo")
# Lo que trae el instalador para no depender de nada instalado en la
# maquina: Python embebido, mitmdump standalone y (si se armo el paquete
# completo) los navegadores de Playwright. En la copia de desarrollo esta
# carpeta no existe y todo cae a lo que haya en el sistema, como siempre
# -- ver localizar_python / localizar_mitmdump y
# specs\distribucion_instalador.md S4.
DIR_RUNTIME = os.path.join(RAIZ, "runtime")
# Grabaciones y streams: viven en Nimbo (ver M3U8_BASE en
# _arrancar_detector, nimbo\motor.py). Nunca se sube a git -- son .mp4
# y segmentos crudos, no codigo.
DIR_DATOS = os.path.join(RAIZ, "datos")

# Los JSON de estado los escriben los procesos hijos (el addon puente, el
# lanzador del supervisor y grabador_directo.py); Nimbo solo los lee.
ESTADO_DETECTOR = os.path.join(DIR_ESTADO, "detector.json")
ESTADO_SUPERVISOR = os.path.join(DIR_ESTADO, "supervisor.json")
ESTADO_DIRECTO = os.path.join(DIR_ESTADO, "directo.json")
# SPEC 18: lo escribe nucleo\scripts\grabador_chaturbate.py, mismo schema
# de fila que directo.json (ver estado_captura.fusionar).
ESTADO_CHATURBATE = os.path.join(DIR_ESTADO, "chaturbate.json")
# Este lo escribe el propio Nimbo (ver sesion.py / servidor.py), no un
# hijo -- la llamada a "favoritas en linea" de la cuenta real es un
# pedido HTTP comun, no hace falta un proceso aparte para eso.
ESTADO_SIGUIENDO = os.path.join(DIR_ESTADO, "siguiendo.json")
# SPEC 15: permiso (lo escribe Nimbo) y entrega (la escribe puente.py) de
# una captura de sesion por el proxy -- los dos de vida corta, nunca mas
# de 5 minutos (ver login_sitio.py). Desde SPEC 21 los dos llevan un
# campo "sitio" (stripchat/chaturbate); los nombres de archivo no
# cambian, son compartidos por los dos sitios porque solo hay un login
# a la vez (un perfil_login\, una tarea sesion_login).
ESTADO_CAPTURA_SESION = os.path.join(DIR_ESTADO, "captura_sesion.json")
ESTADO_SESION_CAPTURADA = os.path.join(DIR_ESTADO, "sesion_capturada.json")
# SPEC 21: la cuenta de chaturbate. Archivo aparte de sesion.json (que
# sigue en la raiz, sin tocar) -- ver CLAUDE.md / Decisiones del spec:
# un error en el formato nuevo no puede dejar sin sesion a stripchat.
ESTADO_SESION_CHATURBATE = os.path.join(DIR_ESTADO, "sesion_chaturbate.json")
ESTADO_SIGUIENDO_CHATURBATE = os.path.join(DIR_ESTADO, "siguiendo_chaturbate.json")

PUENTE = os.path.join(_AQUI, "puente.py")
LANZADOR_SUPERVISOR = os.path.join(_AQUI, "lanzador_supervisor.py")
# Perfil propio de la ventana de login (SPEC 15): queda logueado entre
# reinicios, asi que renovar la sesion vencida es apretar el mismo boton
# con la ventana ya autenticada. No es nucleo\\perfil (exclusivo del
# supervisor) ni perfil_ventana\\ (la ventana de la app).
DIR_PERFIL_LOGIN = os.path.join(RAIZ, "perfil_login")

# -- valores por defecto ---------------------------------------------------

# proxy: el puerto de mitmdump. 8080 es el de la instalacion por defecto y es
# el que espera supervisor.py en su GRAB_PROXY.
DEFECTOS = {
    "python": "",
    "mitmdump": "",
    "proxy": "127.0.0.1:8080",
    "sitio": "https://es.stripchat.com",
    "arrancar_al_abrir": True,
    "bandeja": True,
    "ver_navegador": False,
    "dias_segmentos": 1,
    # Carpetas y discos (SPEC 12): vacio/"auto" = exactamente lo de hoy
    # (<raiz>\datos\...). Ver Ajustes.resolver_rutas().
    "dir_segmentos": "",
    "dir_grabaciones": "",
    "union_modo": "auto",    # "auto" | "carpeta" | "apagado"
    "dir_union": "",         # solo se usa con union_modo == "carpeta"
    # Avisos de salud (SPEC 16): umbrales por unidad, evaluados sobre lo
    # que ya publica _disco(). Ver nimbo\salud.py.
    "min_libre_gb": 20,            # umbral de aviso, por unidad
    "min_libre_critico_gb": 8,     # umbral critico: ademas para el motor
    "parar_por_disco": True,       # si el critico para el motor o solo avisa
    "notif_rendido": True,
    "notif_degradado": True,
    "notif_disco": True,
    "notif_licencia": True,
    # Acceso LAN (SPEC 17, C10): apagado por defecto, nunca implicito. Ver
    # nimbo\lan.py para el hash/cookie y servidor.py para el login.
    "acceso_lan": False,
    "puerto_lan": 8787,            # fijo mientras acceso_lan este prendido
    "lan_pass_hash": "",           # PBKDF2-HMAC-SHA256, hex
    "lan_pass_sal": "",            # sal aleatoria, hex
    "lan_cookie_clave": "",        # secreto HMAC de las cookies de sesion;
                                    # se regenera al activar y al "cerrar
                                    # sesiones"
    # Aviso de actualizacion (SPEC 17, C12): prendido por defecto pero
    # visible y apagable. Ver nimbo\actualizaciones.py.
    "buscar_actualizaciones": True,
    # Segundo sitio (SPEC 18): chaturbate_activo prendido por defecto (era
    # False en SPEC 18; se cambio a pedido del usuario) -- el quinto proceso
    # (nimbo\lanzador_chaturbate.py) arranca con el motor salvo que se lo
    # apague desde Ajustes. sitio_chaturbate es la URL base, analoga a
    # "sitio".
    "sitio_chaturbate": "https://chaturbate.com",
    "chaturbate_activo": True,
    # SPEC 25: Siguiendo, estado online, busqueda y miniaturas de los dos
    # sitios salen por el proxy HTTP de wireproxy (M3U8_TUNEL), no por
    # mitmdump. Sin tunel caen a directo + aviso. Ver nimbo	unel_lista.py.
    "vpn_lista": True,
}

# Los archivos que tienen que estar en nucleo\scripts\ para poder arrancar
# el motor de captura. mouflon.py y grabador_directo.py son el camino
# directo (ver specs\grabador_directo.md); ffmpeg.exe no esta en la lista:
# su falta se degrada sola (el detector deja el pegote .raw.mp4 sin
# remuxear), no impide arrancar.
_NUCLEO_REQUERIDO = ("detectar_m3u8.py", "supervisor.py", "mouflon.py",
                     "grabador_directo.py")


def compilado() -> bool:
    """Si esto corre dentro del binario compilado con Nuitka.

    Cambia una sola cosa: como se arranca el camino directo. Compilado no
    hay un lanzador_directo.py suelto que pasarle a un interprete, asi
    que motor.py relanza el propio binario con --modo directo (ver
    nimbo\\modos.py y specs\\distribucion_instalador.md S5.2). El
    supervisor y la union siguen yendo por el Python embebido en los dos
    casos: supervisor.py y detectar_m3u8.py viven en disco de todas
    formas (mitmdump los carga por ruta).
    """
    return "__compiled__" in globals() or getattr(sys, "frozen", False)


def ejecutable() -> str:
    """El programa a relanzar para abrir un proceso hijo de Nimbo.

    **Compilado NO sirve `sys.executable`.** Nuitka standalone lo deja
    apuntando a un `python.exe` dentro de la carpeta del binario que no
    existe (medido con Nuitka 4.3.1: `sys.executable` ->
    `<dist>\\python.exe`, `os.path.isfile()` -> False, mientras
    `sys.argv[0]` es el .exe de verdad). Pasarselo a subprocess.Popen
    tira FileNotFoundError, y eso es lo que dejaba al camino directo
    relanzandose cada 2s sin grabar nunca en el paquete compilado.

    Tampoco sirve `sys.frozen`: Nuitka no lo define (es de PyInstaller).
    El marcador bueno es `__compiled__`, que es el que usa compilado().
    """
    if not compilado():
        return sys.executable
    for cand in (sys.argv[0], os.path.join(_AQUI, "Nimbo.exe")):
        if cand and os.path.isfile(cand):
            return os.path.abspath(cand)
    return sys.executable    # no deberia pasar; que falle diciendo que es


def nucleo_requerido() -> tuple:
    """Lo que de verdad tiene que estar en disco en esta instalacion.

    Compilado, grabador_directo.py **no tiene que estar**: vive adentro
    del binario y se arranca con --modo directo (ver compilado() arriba y
    empaquetado\\construir.py:_NUCLEO_FUERA_COMPILADO, que es quien lo
    saca del paquete a proposito). Sin esta excepcion el paquete
    compilado abre con el banner de puesta a punto en rojo diciendo
    "Reinstala Nimbo" por un archivo que falta porque asi se armo --
    encontrado corriendo el paquete, no leyendo codigo.
    """
    if not compilado():
        return _NUCLEO_REQUERIDO
    return tuple(n for n in _NUCLEO_REQUERIDO if n != "grabador_directo.py")


def nucleo_incompleto(ruta_scripts: str) -> list:
    """Que archivos imprescindibles faltan en nucleo\\scripts\\."""
    return [n for n in nucleo_requerido()
            if not os.path.isfile(os.path.join(ruta_scripts, n))]


def mitmdump_embarcado() -> str:
    """El mitmdump que trae el instalador, o "" si esta es una copia de
    desarrollo.

    Va primero que todo: si Nimbo se instalo con su runtime adentro no
    tiene por que depender de lo que el usuario tenga instalado aparte,
    ni heredar su version. Es el zip standalone de mitmproxy copiado tal
    cual, con su _internal\\ al lado (ver
    specs\\distribucion_instalador.md S2.1).
    """
    ruta = os.path.join(DIR_RUNTIME, "mitmproxy", "mitmdump.exe")
    return ruta if os.path.isfile(ruta) else ""


def python_embarcado() -> str:
    """El Python embebido que trae el instalador, o "" si no esta.

    Es el zip "embeddable" de python.org con las dependencias ya puestas
    adentro (ver empaquetado\\construir.py). Trae pythonw.exe al lado de
    python.exe, asi que _sin_consola sigue funcionando sin tocarlo.
    """
    ruta = os.path.join(DIR_RUNTIME, "python", "python.exe")
    return ruta if os.path.isfile(ruta) else ""


def navegadores_embarcados() -> str:
    """La carpeta de navegadores de Playwright del paquete completo, o ""
    si se armo el liviano (sin respaldo de navegador).

    Playwright la busca por PLAYWRIGHT_BROWSERS_PATH, que cargar() mete
    en el entorno de este proceso -- motor.py le pasa a sus hijos una
    copia de os.environ, asi que el supervisor la hereda sin que motor.py
    tenga que saber nada de esto.
    """
    ruta = os.path.join(DIR_RUNTIME, "navegadores")
    return ruta if os.path.isdir(ruta) else ""


def localizar_mitmdump() -> str:
    """mitmdump.exe. El instalador de mitmproxy no lo pone en el PATH de
    todas las consolas, asi que tambien se mira donde lo deja por defecto."""
    propio = mitmdump_embarcado()
    if propio:
        return propio
    hallado = shutil.which("mitmdump")
    if hallado:
        return hallado
    for ruta in (r"C:\Program Files\mitmproxy\bin\mitmdump.exe",
                 r"C:\Program Files (x86)\mitmproxy\bin\mitmdump.exe"):
        if os.path.isfile(ruta):
            return ruta
    return ""


def _tiene_playwright(python: str) -> bool:
    try:
        r = subprocess.run([python, "-c", "import playwright"],
                           capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def localizar_python() -> str:
    """El interprete que corre supervisor.py: tiene que ser uno con
    Playwright instalado. Ojo, no vale cualquiera: en este PC hay tres
    (3.10, 3.12 y 3.13) y Playwright solo esta en el 3.12, que es justo el
    que NO es el de 'py' por defecto.
    """
    # Si el paquete trae su propio Python, ese manda y se corta aca --
    # sin preguntar por Playwright. Es a proposito: en el paquete liviano
    # el embebido NO tiene Playwright, y preguntar hacia que la busqueda
    # lo descartara y se fuera a buscar un Python del sistema, que puede
    # ser cualquier cosa (otra version, otro juego de dependencias) o no
    # existir. Que falte el respaldo de navegador ya lo dice preflight.py;
    # no es motivo para salirse de la instalacion.
    propio = python_embarcado()
    if propio:
        return propio

    candidatos = [sys.executable]
    for nombre in ("python", "python3"):
        hallado = shutil.which(nombre)
        if hallado:
            candidatos.append(hallado)
    candidatos += [r"C:\Python312\python.exe", r"C:\Python311\python.exe",
                   r"C:\Python313\python.exe"]
    for python in candidatos:
        if python and os.path.isfile(python) and _tiene_playwright(python):
            return python
    return sys.executable


def localizar_edge() -> str:
    """msedge.exe, o "" si no esta instalado.

    Movido de app.py:_localizar_edge (SPEC 15) para que login_sitio.py lo
    use igual que la ventana principal, sin duplicar la busqueda."""
    hallado = shutil.which("msedge")
    if hallado:
        return hallado
    for ruta in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                 r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if os.path.isfile(ruta):
            return ruta
    return ""


def _sin_consola(python: str) -> str:
    """pythonw.exe al lado de python.exe: igual pero sin ventana negra.

    Los hijos se lanzan con CREATE_NO_WINDOW, pero pythonw evita tambien el
    parpadeo de la consola en el arranque.
    """
    # Sobre el basename y sin mirar mayusculas: shutil.which() devuelve lo
    # que diga el PATHEXT del sistema y en esta maquina da "python.EXE",
    # con lo que un replace("python.exe", ...) no cambiaba nada y se
    # seguia usando el exe con consola.
    carpeta, nombre = os.path.split(python)
    if nombre.lower() == "python.exe":
        alterno = os.path.join(carpeta, "pythonw.exe")
        if os.path.isfile(alterno):
            return alterno
    return python


# -- la configuracion ------------------------------------------------------

class Ajustes:
    """config.json, con sus rutas derivadas ya resueltas."""

    def __init__(self, datos=None):
        self.datos = dict(DEFECTOS)
        if datos:
            self.datos.update({k: v for k, v in datos.items() if k in DEFECTOS})
        # Rutas resueltas (ver resolver_rutas); vacio es "no se resolvio
        # todavia", y streams/grabaciones caen solas a <raiz>\datos\... --
        # el comportamiento de siempre para quien construye Ajustes() sin
        # pasar por cargar().
        self._rutas = {}
        self.rutas_caidas = []

    # -- acceso ------------------------------------------------------------

    def __getitem__(self, clave):
        return self.datos[clave]

    def __setitem__(self, clave, valor):
        if clave not in DEFECTOS:
            raise KeyError(clave)
        self.datos[clave] = valor

    # -- rutas del nucleo (motor de captura copiado) ------------------------

    @property
    def dir_estado(self) -> str:
        return DIR_ESTADO

    @property
    def estado_detector(self) -> str:
        return ESTADO_DETECTOR

    @property
    def estado_supervisor(self) -> str:
        return ESTADO_SUPERVISOR

    @property
    def estado_chaturbate(self) -> str:
        return ESTADO_CHATURBATE

    @property
    def estado_directo(self) -> str:
        return ESTADO_DIRECTO

    @property
    def estado_siguiendo(self) -> str:
        return ESTADO_SIGUIENDO

    @property
    def estado_captura_sesion(self) -> str:
        return ESTADO_CAPTURA_SESION

    @property
    def estado_sesion_capturada(self) -> str:
        return ESTADO_SESION_CAPTURADA

    @property
    def estado_sesion_chaturbate(self) -> str:
        return ESTADO_SESION_CHATURBATE

    @property
    def estado_siguiendo_chaturbate(self) -> str:
        return ESTADO_SIGUIENDO_CHATURBATE

    @property
    def dir_perfil_login(self) -> str:
        return DIR_PERFIL_LOGIN

    @property
    def scripts(self) -> str:
        return os.path.join(DIR_NUCLEO, "scripts")

    @property
    def grabar_txt(self) -> str:
        return os.path.join(self.scripts, "grabar.txt")

    @property
    def activos_txt(self) -> str:
        return os.path.join(self.scripts, "activos.txt")

    @property
    def dir_datos(self) -> str:
        return DIR_DATOS

    @property
    def streams(self) -> str:
        return self._rutas.get("segmentos") or os.path.join(self.dir_datos, "streams")

    @property
    def grabaciones(self) -> str:
        return self._rutas.get("grabaciones") or os.path.join(self.dir_datos, "grabaciones")

    @property
    def dir_union(self) -> str:
        """Carpeta efectiva del escenario de union, ya resuelta por
        resolver_rutas(); "" significa que esta apagado (union_modo ==
        "apagado"). motor.py le pasa esto a M3U8_ESCENARIO tal cual,
        traduciendo "" a la palabra "apagado" que entiende el nucleo."""
        return self._rutas.get("union", "")

    @property
    def dir_miniaturas(self) -> str:
        # cache regenerable (ver nimbo\miniaturas.py) -- a diferencia de
        # streams/grabaciones, nunca pasa por la papelera.
        return os.path.join(self.dir_datos, "miniaturas")

    @property
    def ffmpeg(self) -> str:
        return os.path.join(self.scripts, "ffmpeg.exe")

    @property
    def perfil(self) -> str:
        return os.path.join(DIR_NUCLEO, "perfil")

    @property
    def detector_log(self) -> str:
        # REGISTRO en detectar_m3u8.py se calcula siempre como
        # os.path.join(BASE, "detector.log"): sigue a M3U8_BASE.
        return os.path.join(self.dir_datos, "detector.log")

    @property
    def supervisor_log(self) -> str:
        return os.path.join(DIR_NUCLEO, "supervisor.log")

    @property
    def detector_py(self) -> str:
        return os.path.join(self.scripts, "detectar_m3u8.py")

    @property
    def supervisor_py(self) -> str:
        return os.path.join(self.scripts, "supervisor.py")

    @property
    def python_sin_consola(self) -> str:
        return _sin_consola(self.datos["python"])

    # -- persistencia ------------------------------------------------------

    def guardar(self) -> None:
        os.makedirs(RAIZ, exist_ok=True)
        tmp = CONFIG + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.datos, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, CONFIG)      # atomico: nunca se lee a medias

    def completar(self) -> bool:
        """Rellena lo que falte buscandolo. True si algo cambio."""
        cambio = False
        if not os.path.isfile(self.datos["mitmdump"]):
            self.datos["mitmdump"] = localizar_mitmdump()
            cambio = True
        if not os.path.isfile(self.datos["python"]):
            self.datos["python"] = localizar_python()
            cambio = True
        return cambio

    def resolver_rutas(self) -> None:
        """Recalcula las rutas efectivas de segmentos, grabaciones y
        escenario de union probando cada carpeta configurada con
        rutas.validar(). Se llama una sola vez al cargar() y de nuevo al
        arrancar el motor (un disco puede haberse conectado desde que abrio
        Nimbo) -- nunca desde una property: streams/grabaciones se piden en
        cada tick de _bucle_estado y una escritura de prueba por tick seria
        absurdo.

        Vacio o "auto" en dir_segmentos/dir_grabaciones es "lo de hoy":
        <raiz>\\datos\\streams y <raiz>\\datos\\grabaciones. Si la ruta
        configurada no pasa rutas.validar() (unidad desconectada, sin
        permiso), cae al defecto y queda anotada en self.rutas_caidas --
        config.json NO se reescribe: el usuario pidio ese disco, y cuando
        vuelva tiene que volver sola."""
        caidas = []

        def _resolver(clave, defecto):
            pedida = (self.datos.get(clave) or "").strip()
            if not pedida or pedida.lower() == "auto":
                return defecto
            r = rutas_mod.validar(pedida)
            if r["ok"]:
                return pedida
            caidas.append({"clave": clave, "pedida": pedida, "usada": defecto,
                            "motivo": r["motivo"]})
            return defecto

        segmentos = _resolver("dir_segmentos", os.path.join(self.dir_datos, "streams"))
        grabaciones = _resolver("dir_grabaciones", os.path.join(self.dir_datos, "grabaciones"))

        modo = (self.datos.get("union_modo") or "auto").strip().lower()
        defecto_union = tempfile.gettempdir()
        if modo == "apagado":
            union = ""
        elif modo == "carpeta":
            pedida = (self.datos.get("dir_union") or "").strip()
            if not pedida:
                union = defecto_union
            else:
                r = rutas_mod.validar(pedida)
                if r["ok"]:
                    union = pedida
                else:
                    caidas.append({"clave": "dir_union", "pedida": pedida,
                                    "usada": defecto_union, "motivo": r["motivo"]})
                    union = defecto_union
        else:   # "auto" o cualquier valor no reconocido
            union = defecto_union

        self._rutas = {"segmentos": segmentos, "grabaciones": grabaciones,
                        "union": union}
        self.rutas_caidas = caidas


def cargar(completar: bool = True) -> Ajustes:
    """Lee config.json; si no existe o esta incompleto, lo deja listo."""
    datos = {}
    try:
        with open(CONFIG, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        pass                          # primera vez, o archivo roto: defectos
    # Antes que nada: si el paquete trae navegadores propios, dejarlo
    # dicho en el entorno de este proceso. setdefault y no asignacion --
    # un valor puesto a mano afuera manda, mismo criterio que M3U8_BASE
    # en motor.py.
    navegadores = navegadores_embarcados()
    if navegadores:
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", navegadores)

    a = Ajustes(datos)
    if completar and a.completar():
        try:
            a.guardar()
        except OSError:
            pass                      # sin disco se sigue con lo de memoria
    a.resolver_rutas()
    for d in (DIR_ESTADO, DIR_REGISTRO, DIR_DATOS, a.dir_miniaturas, os.path.join(DIR_NUCLEO, "scripts")):
        try:
            os.makedirs(d, exist_ok=True)
        except OSError:
            pass

    # La puerta unica de licencia (specs\07-licencia_inviolable.md): los
    # tres entrypoints llaman a cargar() antes de hacer cualquier otra
    # cosa, asi que exigir() aca cubre a todos sin que cada uno tenga que
    # acordarse. Sin parametro para saltearlo a proposito -- no hay un
    # cargar(exigir_licencia=False) que un parche de una linea pueda
    # forzar. DIR_ESTADO ya existe por el bucle de arriba.
    licencia_mod.exigir(DIR_ESTADO)
    return a
