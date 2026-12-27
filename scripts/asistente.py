#!/usr/bin/env python3
"""Ventana local que guía la instalación de Postiz y la creación de cada app, una cosa a la vez.

Corre en el equipo donde vivirá Postiz. Las claves quedan en un archivo privado de ese equipo.
"""
import argparse
import base64
import hmac
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import herramientas
from estado import Alto

PUERTO = 4017  # Fijo: Google exige que la dirección de retorno sea idéntica a la registrada.
POSTIZ_LOCAL = "http://127.0.0.1:4007"
ESPERA_TAILSCALE = 25
PERMISOS = {
    "YT_REFRESH_TOKEN": "https://www.googleapis.com/auth/yt-analytics.readonly https://www.googleapis.com/auth/youtube.readonly",
    "DRIVE_REFRESH_TOKEN": "https://www.googleapis.com/auth/drive",
}


# ---------- Archivo de claves ----------

def leer_env(ruta):
    if not Path(ruta).exists():
        return {}
    pares = (l.split("=", 1) for l in Path(ruta).read_text(encoding="utf-8").splitlines() if "=" in l)
    return {k: v.strip("'") for k, v in pares}


def escribir_env(ruta, cambios):
    for clave, valor in cambios.items():
        if re.search(r"['\r\n]", valor):
            raise Alto(f"El valor de {clave} trae un salto de línea o una comilla. Cópialo de nuevo.")
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    datos = {**leer_env(ruta), **cambios}
    temporal = ruta.with_suffix(".nuevo")
    temporal.unlink(missing_ok=True)
    with os.fdopen(os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.writelines(f"{k}='{v}'\n" for k, v in datos.items())
    os.replace(temporal, ruta)


# ---------- Postiz ----------

def fila(id_):
    return herramientas.buscar_fila(herramientas.leer(herramientas.RAIZ / "herramientas.json"), id_)


def carpeta_oficial():
    return herramientas.instalar(fila("postiz-compose"))


def preparar(carpeta, url):
    """Deja los archivos de Docker listos. Las claves internas se crean una sola vez: cambiarlas rompe la base de datos."""
    carpeta = Path(carpeta)
    shutil.copytree(carpeta_oficial(), carpeta, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", ".listo", "*.dev.yaml"))
    shutil.copy(herramientas.RAIZ / "infra/postiz/docker-compose.override.yml", carpeta)
    env = leer_env(carpeta / ".env")
    if not env.get("POSTGRES_PASSWORD") and salida("docker", "volume", "inspect", "postiz_postgres-volume") is not None:
        raise Alto(f"Ya hay una base de datos de Postiz, pero falta {carpeta / '.env'}, que tiene su clave. Recupéralo de tu respaldo antes de seguir.")
    escribir_env(carpeta / ".env", {
        "POSTIZ_URL": url,
        "POSTIZ_VERSION": fila("postiz")["version"],
        "DISABLE_REGISTRATION": env.get("DISABLE_REGISTRATION", "false"),
        "JWT_SECRET": env.get("JWT_SECRET") or secrets.token_hex(32),
        "POSTGRES_PASSWORD": env.get("POSTGRES_PASSWORD") or secrets.token_hex(24),
        "ENCRYPTION_KEY": env.get("ENCRYPTION_KEY") or base64.b64encode(secrets.token_bytes(32)).decode(),
    })


def salida(*orden):
    try:
        r = subprocess.run(orden, capture_output=True, encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def embudo(*args):
    """Publica una ruta en internet. La primera vez, Tailscale entrega un enlace para activarlo y se queda esperando."""
    try:
        r = subprocess.run(["tailscale", "funnel", "--bg", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", timeout=ESPERA_TAILSCALE)
        texto, codigo = r.stdout, r.returncode
    except subprocess.TimeoutExpired as espera:
        texto, codigo = espera.stdout or "", 1
        if isinstance(texto, bytes):  # Python entrega bytes en Linux y Mac, y texto en Windows.
            texto = texto.decode(errors="replace")
    except OSError as error:
        raise Alto(f"No pude ejecutar tailscale: ¿está instalado? ({error})") from error
    if permiso := re.search(r"https://login\.tailscale\.com/\S+", texto):
        raise Alto(f"Tailscale pide activar Funnel una vez. Abre {permiso.group()} y vuelve a pulsar el botón.")
    if codigo:
        raise Alto(f"Tailscale no pudo publicar la dirección: {texto.strip()[-300:]}")


def crear_usuario(correo, clave):
    """Registra a la persona desde este equipo, antes de que Postiz sea visible en internet."""
    datos = {"provider": "LOCAL", "email": correo.strip(), "password": clave, "company": "pipe-video"}
    pedido = urllib.request.Request(f"{POSTIZ_LOCAL}/api/auth/register", data=json.dumps(datos).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=30):
            pass
    except urllib.error.HTTPError as error:
        raise Alto(f"Postiz no creó el usuario: {error.read().decode(errors='replace')[:200]}") from error
    except OSError as error:
        raise Alto("Postiz todavía no responde. La primera vez tarda unos minutos en partir: espera y vuelve a intentarlo.") from error


def json_de(texto):
    try:
        return json.loads(texto or "")
    except ValueError:
        return {}


def direccion_tailscale():
    nombre = json_de(salida("tailscale", "status", "--json")).get("Self", {}).get("DNSName", "")
    return f"https://{nombre.rstrip('.')}" if nombre else ""


def limpiar_url(texto):
    texto = texto.strip().rstrip("/")
    if not re.fullmatch(r"https://[\w.-]+\.[a-z]{2,}(:\d+)?", texto):
        raise Alto("La dirección debe empezar con https:// y no llevar nada después del dominio.")
    return texto


# ---------- Prueba de claves ----------

def veredicto(respuesta):
    """Google responde invalid_grant cuando la clave es buena y el código no; invalid_client cuando la clave es mala."""
    error = respuesta.get("error")
    if respuesta.get("access_token") or error == "invalid_grant":
        return "confirmada"
    if error in ("invalid_client", "unauthorized_client") or (isinstance(error, dict) and "validating" in error.get("message", "")):
        return "rechazada"
    return "sin confirmar"


def llamar(url, campos=None):
    datos = urllib.parse.urlencode(campos).encode() if campos else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=datos), timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as error:
        return json_de(error.read().decode(errors="replace"))
    except OSError:
        return {}


def comprobar(red, claves):
    """Cada clave se prueba solo contra su propia red."""
    if red == "google":
        return veredicto(llamar("https://oauth2.googleapis.com/token", {
            "client_id": claves["YOUTUBE_CLIENT_ID"], "client_secret": claves["YOUTUBE_CLIENT_SECRET"],
            "grant_type": "authorization_code", "code": "prueba", "redirect_uri": f"http://127.0.0.1:{PUERTO}/google"}))
    if red == "meta":
        return veredicto(llamar("https://graph.facebook.com/oauth/access_token?" + urllib.parse.urlencode({
            "client_id": claves["FACEBOOK_APP_ID"], "client_secret": claves["FACEBOOK_APP_SECRET"], "grant_type": "client_credentials"})))
    if red == "tiktok":
        return veredicto(llamar("https://open.tiktokapis.com/v2/oauth/token/", {
            "client_key": claves["TIKTOK_CLIENT_ID"], "client_secret": claves["TIKTOK_CLIENT_SECRET"], "grant_type": "client_credentials"}))
    return "sin confirmar"  # X no ofrece una prueba simple: se confirma al conectar la cuenta.


def cuentas(url, clave):
    pedido = urllib.request.Request(f"{url}/api/public/v1/integrations", headers={"Authorization": clave})
    try:
        with urllib.request.urlopen(pedido, timeout=20) as r:
            return json.load(r)
    except (OSError, ValueError) as error:
        raise Alto(f"Postiz no aceptó la clave o no responde ({error}).") from error


def para_la_nube(env):
    """Variables que se pegan en el entorno de nube."""
    lineas = {"POSTIZ_API_URL": env["POSTIZ_URL"] + "/api"}
    if env.get("YT_REFRESH_TOKEN"):
        lineas |= {"YT_CLIENT_ID": env["YOUTUBE_CLIENT_ID"], "YT_CLIENT_SECRET": env["YOUTUBE_CLIENT_SECRET"], "YT_REFRESH_TOKEN": env["YT_REFRESH_TOKEN"]}
    if env.get("DRIVE_REFRESH_TOKEN"):
        # rclone renueva solo un permiso vencido.
        vencido = {"access_token": "vencido", "token_type": "Bearer", "refresh_token": env["DRIVE_REFRESH_TOKEN"], "expiry": "2020-01-01T00:00:00Z"}
        lineas |= {"RCLONE_CONFIG_DRIVE_TYPE": "drive", "RCLONE_CONFIG_DRIVE_CLIENT_ID": env["YOUTUBE_CLIENT_ID"],
                   "RCLONE_CONFIG_DRIVE_CLIENT_SECRET": env["YOUTUBE_CLIENT_SECRET"], "RCLONE_CONFIG_DRIVE_TOKEN": json.dumps(vencido, separators=(",", ":"))}
    return "\n".join(f"{k}={v}" for k, v in lineas.items())


# ---------- Páginas legales que pide TikTok ----------

def paginas_legales(carpeta, nombre, correo):
    if not nombre.strip() or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo.strip()):
        raise Alto("Escribe un nombre y un correo de contacto válidos.")
    n, c = html.escape(nombre.strip()), html.escape(correo.strip())
    textos = {
        "terminos": ("Términos de uso", f"<p>{n} usa esta aplicación para publicar sus propios videos en sus propias cuentas. No está abierta a otras personas.</p>"
                     f"<p>Cada video se publica solo con su aprobación. Contacto: {c}.</p>"),
        "privacidad": ("Política de privacidad", f"<p>La aplicación guarda, en un equipo de {n}, el permiso para publicar en sus cuentas y las estadísticas de sus videos.</p>"
                       f"<p>No reúne datos de otras personas ni los comparte. El permiso se puede retirar en los ajustes de cada red. Contacto: {c}.</p>"),
    }
    for archivo, (titulo, cuerpo) in textos.items():
        ruta = Path(carpeta) / f"{archivo}.html"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(f'<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                        f"<title>{titulo}</title><h1>{titulo}</h1>{cuerpo}</html>", encoding="utf-8")
        embudo("--set-path", f"/{archivo}", str(ruta))


# ---------- Contenido de cada paso ----------

def enlace(url, texto):
    return f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(texto)}</a>'


def copiar(valor):
    return f'<span class="copiar"><code>{html.escape(valor)}</code> <button type="button" data-copiar="{html.escape(valor)}">Copiar</button></span>'


def lista(*items):
    return "<ol>" + "".join(f"<li>{i}</li>" for i in items) + "</ol>"


def pasos(env, equipo):
    url = env.get("POSTIZ_URL", "")
    vuelta = f"{url}/integrations/social/"
    instalado = bool(env.get("JWT_SECRET"))
    cerrado = env.get("DISABLE_REGISTRATION") == "true"
    api = "https://console.cloud.google.com/apis/library/"
    return [
        {"id": "equipo", "titulo": "Revisar este equipo", "hecho": all(ok for ok, _ in equipo),
         "cuerpo": "<ul class='chequeo'>" + "".join(f"<li><strong>{'Listo' if ok else 'Falta'}</strong> {t}</li>" for ok, t in equipo) + "</ul>"},
        {"id": "direccion", "titulo": "Elegir la dirección pública", "hecho": bool(url),
         "cuerpo": "<p>Las redes necesitan una dirección con https para conectarse contigo. Tailscale te da una gratis.</p>",
         "campos": [("POSTIZ_URL", "Dirección", False, url or direccion_tailscale())]},
        {"id": "instalar", "titulo": "Instalar Postiz", "hecho": instalado,
         "cuerpo": "<p>La descarga es grande y tarda varios minutos.</p>",
         "acciones": [("instalar", "Instalar Postiz")]},
        {"id": "usuario", "titulo": "Crear tu usuario", "hecho": cerrado, "usuario": instalado and not cerrado,
         "cuerpo": "<p>Elige el correo y la clave para entrar a Postiz. Quedan solo en este equipo, y después nadie más podrá registrarse.</p>",
         "acciones": [("cerrar_registro", "Ya tengo usuario, cerrar el registro")] if instalado and not cerrado else []},
        {"id": "abrir", "titulo": "Publicar la dirección", "hecho": env.get("FUNNEL") == "true",
         "cuerpo": "<p>Hace visible Postiz en internet para que las redes puedan conectarse. Se activa después de cerrar el registro.</p>"
                   "<p>Si ya usas Tailscale Funnel con otra ruta, como <code>/webhook</code>, compruébala después con <code>tailscale funnel status</code>.</p>",
         "acciones": [("abrir", "Publicar la dirección")] if cerrado else []},
        {"id": "google", "titulo": "Google: YouTube y Drive", "hecho": bool(env.get("YT_REFRESH_TOKEN") and env.get("DRIVE_REFRESH_TOKEN")),
         "cuerpo": lista(
             f"{enlace('https://console.cloud.google.com/projectcreate', 'Crea un proyecto')} con el nombre que quieras.",
             "Activa estas cuatro: " + ", ".join(enlace(api + a, t) for a, t in (
                 ("youtube.googleapis.com", "YouTube Data"), ("youtubeanalytics.googleapis.com", "YouTube Analytics"),
                 ("youtubereporting.googleapis.com", "YouTube Reporting"), ("drive.googleapis.com", "Drive"))) + ".",
             f"En la {enlace('https://console.cloud.google.com/auth/audience', 'pantalla de consentimiento')} elige «Externo» y pulsa «Publicar app». "
             "Si la dejas en prueba, el permiso vence cada 7 días.",
             f"{enlace('https://console.cloud.google.com/auth/clients/create', 'Crea un cliente')} de tipo «Aplicación web» y agrega estas dos direcciones de retorno: "
             f"{copiar(vuelta + 'youtube')} {copiar(f'http://127.0.0.1:{PUERTO}/google')}",
             "Pega aquí el ID y el secreto que te muestra. Al dar cada permiso, Google avisará que la app no está verificada: es la tuya, puedes continuar."),
         "campos": [("YOUTUBE_CLIENT_ID", "ID de cliente", False, ""), ("YOUTUBE_CLIENT_SECRET", "Secreto del cliente", True, "")],
         "acciones": [("permiso:YT_REFRESH_TOKEN", "Permitir leer estadísticas de YouTube"), ("permiso:DRIVE_REFRESH_TOKEN", "Permitir usar Drive")]
                     if env.get("YOUTUBE_CLIENT_SECRET") else [],
         "nota": "El permiso de Drive alcanza a todo tu Drive. Hace falta para mover videos de más de 7 MB, que el conector de Claude no acepta."},
        {"id": "meta", "titulo": "Meta: Instagram y Facebook", "hecho": bool(env.get("FACEBOOK_APP_SECRET")),
         "cuerpo": lista(
             "Tu Instagram debe ser profesional y estar unido a una página de Facebook.",
             f"{enlace('https://developers.facebook.com/apps/creation/', 'Crea una app')}: elige «Otro» y luego «Negocios».",
             f"Agrega «Inicio de sesión con Facebook para empresas» y pega estas direcciones de retorno: {copiar(vuelta + 'facebook')} {copiar(vuelta + 'instagram')}",
             "Cambia la app de «Desarrollo» a «Activo». En desarrollo, lo que publiques solo lo ves tú.",
             "En Configuración, Básica, copia el identificador y la clave secreta."),
         "campos": [("FACEBOOK_APP_ID", "Identificador de la app", False, ""), ("FACEBOOK_APP_SECRET", "Clave secreta", True, "")]},
        {"id": "x", "titulo": "X", "hecho": bool(env.get("X_CLIENT_SECRET")),
         "cuerpo": lista(
             f"{enlace('https://developer.x.com/en/portal/dashboard', 'Entra al portal de X')} y crea una app. X cobra por uso: revisa el precio antes de cargar saldo.",
             "En la configuración de autenticación elige «Read and write» y «Web App».",
             f"Usa esta dirección de retorno: {copiar(vuelta + 'x')} Como sitio web, pon {copiar(url)}",
             "Copia el Client ID y el Client Secret de OAuth 2.0."),
         "campos": [("X_CLIENT_ID", "Client ID", False, ""), ("X_CLIENT_SECRET", "Client Secret", True, "")]},
        {"id": "tiktok", "titulo": "TikTok", "hecho": bool(env.get("TIKTOK_CLIENT_SECRET")),
         "cuerpo": lista(
             "TikTok pide dos páginas públicas: términos y privacidad. Escribe tu nombre y correo abajo y las publico en tu dirección.",
             f"{enlace('https://developers.tiktok.com/apps', 'Crea una app')} con plataforma «Web» y pega {copiar(url + '/terminos')} {copiar(url + '/privacidad')}",
             "Agrega los productos «Login Kit» y «Content Posting API», y activa «Direct Post».",
             "Agrega estos permisos: " + copiar("user.info.basic, user.info.profile, user.info.stats, video.list, video.publish, video.upload"),
             f"Como dirección de retorno usa {copiar(vuelta + 'tiktok')}",
             "Copia el Client key y el Client secret. Hasta que TikTok audite tu app, cada video llegará a tu bandeja y lo publicas desde la app."),
         "campos": [("TIKTOK_CLIENT_ID", "Client key", False, ""), ("TIKTOK_CLIENT_SECRET", "Client secret", True, "")],
         "legal": True},
        {"id": "cuentas", "titulo": "Conectar tus cuentas", "hecho": bool(env.get("POSTIZ_API_KEY")),
         "cuerpo": lista(
             f"{enlace(url, 'Abre Postiz')}, entra con tu usuario y agrega un canal por cada red.",
             "En Settings, Developers, Public API, copia la clave y pégala aquí. Te mostraré las cuentas que quedaron conectadas."),
         "campos": [("POSTIZ_API_KEY", "Clave de Postiz", True, "")]},
        {"id": "nube", "titulo": "Conectar la nube", "hecho": False,
         "cuerpo": "<p>Pega estas variables en tu entorno de nube personal. Quien pueda editar ese entorno podrá leerlas, así que no uses uno compartido.</p>"
                   "<p>La clave de Postiz no va ahí: en Claude, el agente la pide con un formulario seguro.</p>",
         "acciones": [("mostrar_nube", "Mostrar las variables")] if url else []},
    ]


# ---------- Servidor ----------

ESTILO = """
:root{color-scheme:light dark;--fondo:#f6f4ef;--tinta:#1f2421;--suave:#59615b;--linea:#cfcabd;--accion:#0b5d4b;--sobre:#fff;--papel:#fffdf8;--error:#a3220f}
@media (prefers-color-scheme:dark){:root{--fondo:#171a18;--tinta:#ecebe4;--suave:#a9b0a9;--linea:#3b423d;--accion:#7ed3b8;--sobre:#10201b;--papel:#1f2421;--error:#ffb4a3}}
*{box-sizing:border-box}
body{margin:0;background:var(--fondo);color:var(--tinta);font:1.0625rem/1.55 system-ui,sans-serif}
main{max-width:44rem;margin:0 auto;padding:2.5rem 1.25rem 5rem}
h1{font-size:1.75rem;line-height:1.2;margin:0 0 .5rem}
main>p{color:var(--suave);margin:0 0 2rem}
details{border-top:1px solid var(--linea);padding:1rem 0}
details:last-of-type{border-bottom:1px solid var(--linea)}
summary{cursor:pointer;display:flex;gap:1rem;justify-content:space-between;align-items:baseline;min-height:2.75rem;padding:.5rem 0}
summary::-webkit-details-marker{display:none}
h2{font-size:1.125rem;margin:0}
summary span{color:var(--suave);font-size:.9375rem;white-space:nowrap}
li{margin:.6rem 0}
.chequeo{list-style:none;padding:0}
.chequeo strong{display:inline-block;min-width:4rem}
label{display:block;margin:1rem 0 .3rem;font-weight:600}
input{width:100%;min-height:2.75rem;padding:.5rem .75rem;font:inherit;color:inherit;background:var(--papel);border:1px solid var(--suave);border-radius:4px}
button{min-height:2.75rem;padding:.5rem 1rem;font:inherit;cursor:pointer;color:var(--accion);background:none;border:1px solid currentColor;border-radius:4px}
button[type=submit].principal{color:var(--sobre);background:var(--accion);border-color:var(--accion);font-weight:600;margin-top:1rem}
.acciones{display:flex;flex-wrap:wrap;gap:.75rem;margin-top:1rem}
.copiar{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.4rem 0}
code,pre{font:.9375rem/1.45 ui-monospace,monospace;overflow-wrap:anywhere}
pre{white-space:pre-wrap;background:var(--papel);border:1px solid var(--linea);padding:1rem;max-height:20rem;overflow:auto}
.nota{color:var(--suave);font-size:.9375rem}
[role=alert],[role=status]{padding:.9rem 1rem;margin:0 0 1.5rem;background:var(--papel);border:1px solid var(--linea)}
[role=alert]{color:var(--error);border-color:currentColor}
a{color:var(--accion)}
:focus-visible{outline:3px solid var(--accion);outline-offset:2px}
"""
GUION = """
document.addEventListener('click',async e=>{const b=e.target.closest('[data-copiar]');if(!b)return;
await navigator.clipboard.writeText(b.dataset.copiar);b.textContent='Copiado';setTimeout(()=>b.textContent='Copiar',1500)})
"""


class Servidor(ThreadingHTTPServer):
    def __init__(self, carpeta, puerto):
        super().__init__(("127.0.0.1", puerto), Ventana)
        self.carpeta = Path(carpeta)
        self.llave, self.sesion, self.marca = (secrets.token_urlsafe(24) for _ in range(3))
        self.llave_usada = False
        self.pedidos = {}
        self.tarea = None
        self.mensaje = {}
        self.candado = threading.Lock()  # Un doble clic llega como dos pedidos a la vez.

    @property
    def env(self):
        return leer_env(self.carpeta / ".env")

    def guardar(self, **cambios):
        escribir_env(self.carpeta / ".env", cambios)

    def exigir_libre(self):
        """Antes de guardar algo que Postiz deba tomar: si no se puede aplicar, no se guarda."""
        if self.tarea and self.tarea.poll() is None:
            raise Alto("Todavía estoy aplicando el cambio anterior. Espera a que termine y vuelve a intentarlo.")

    def compose(self):
        """Levanta Postiz en segundo plano. El avance queda en un archivo."""
        self.exigir_libre()
        with open(self.carpeta / "avance.txt", "w", encoding="utf-8") as avance:
            try:
                self.tarea = subprocess.Popen(["docker", "compose", "up", "-d"], cwd=self.carpeta, stdout=avance, stderr=subprocess.STDOUT)
            except OSError as error:
                raise Alto(f"No pude ejecutar docker: ¿está instalado y abierto? ({error})") from error

    def cerrar_registro(self):
        self.exigir_libre()
        self.guardar(DISABLE_REGISTRATION="true")
        self.compose()


def revisar_equipo():
    docker = json_de(salida("docker", "info", "--format", "{{json .}}"))
    gigas = docker.get("MemTotal", 0) / 2**30
    return [
        (bool(docker), "Docker en marcha" if docker else enlace("https://docs.docker.com/get-started/get-docker/", "Instala Docker y ábrelo")),
        (salida("docker", "compose", "version") is not None, "Docker Compose"),
        (gigas >= 2, f"Memoria para Docker: {gigas:.1f} GB. Postiz necesita 2 y recomienda 8."),
        (bool(direccion_tailscale()), "Tailscale conectado" if direccion_tailscale() else enlace("https://tailscale.com/download", "Instala Tailscale e inicia sesión")),
    ]


class Ventana(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass  # Los pedidos llevan claves: no se registran.

    def responder(self, cuerpo, codigo=200, **cabeceras):
        datos = cuerpo.encode()
        self.send_response(codigo)
        for k, v in {"Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(datos)), "Cache-Control": "no-store",
                     "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", **{k.replace("_", "-"): v for k, v in cabeceras.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(datos)

    def permitido(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return False
        galleta = SimpleCookie(self.headers.get("Cookie", "")).get("pipe_video")
        return bool(galleta) and hmac.compare_digest(galleta.value, self.server.sesion)

    def cerrado(self):
        self.responder("<!doctype html><meta charset=utf-8><p>Esta ventana está cerrada. Vuelve a abrir el asistente.", 403)

    def do_GET(self):
        with self.server.candado:
            self.atender_get()

    def atender_get(self):
        ruta = urllib.parse.urlsplit(self.path)
        consulta = dict(urllib.parse.parse_qsl(ruta.query))
        if self.permitido():
            if ruta.path == "/google":
                return self.con_aviso(lambda: self.volver_de_google(consulta))
            if consulta or ruta.path != "/":
                return self.responder("", 303, Location="/")
            mensaje, self.server.mensaje = self.server.mensaje, {}
            return self.pagina(**mensaje)
        propio = self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
        if propio and not self.server.llave_usada and hmac.compare_digest(consulta.get("llave", "").encode(), self.server.llave.encode()):
            self.server.llave_usada = True
            return self.responder("", 303, Location="/", Set_Cookie=f"pipe_video={self.server.sesion}; HttpOnly; SameSite=Lax; Path=/")
        self.cerrado()

    def do_POST(self):
        largo = min(int(self.headers.get("Content-Length", 0)), 100_000)
        campos = dict(urllib.parse.parse_qsl(self.rfile.read(largo).decode(errors="replace"), keep_blank_values=True))
        with self.server.candado:
            self.atender_post(campos)

    def atender_post(self, campos):
        if not self.permitido() or not hmac.compare_digest(campos.get("marca", "").encode(), self.server.marca.encode()):
            return self.cerrado()
        if self.path == "/guardar":
            return self.con_aviso(lambda: self.guardar_paso(campos), campos.get("paso"))
        return self.con_aviso(lambda: self.hacer(campos), campos.get("paso"))

    def con_aviso(self, trabajo, paso=None):
        """Hace el trabajo y manda de vuelta a la página, para que recargar no lo repita."""
        try:
            resultado = trabajo()
        except Alto as alto:
            resultado = {"alerta": str(alto), "abrir": paso}
        if resultado is not False:
            self.server.mensaje = resultado if isinstance(resultado, dict) else {"aviso": resultado}
            self.responder("", 303, Location="/")

    def guardar_paso(self, campos):
        s = self.server
        paso = next((p for p in pasos(s.env, []) if p["id"] == campos.get("paso") and p.get("campos")), None)
        if paso is None:
            raise Alto("No conozco ese paso.")
        nuevos = {c: campos[c].strip() for c, *_ in paso["campos"] if campos.get(c, "").strip()}
        if paso["id"] == "direccion":
            s.guardar(POSTIZ_URL=limpiar_url(nuevos.get("POSTIZ_URL", "")))
            return "Dirección guardada."
        completo = {**s.env, **nuevos}
        if any(not completo.get(c) for c, *_ in paso["campos"]):
            raise Alto("Falta completar una casilla.")
        if paso["id"] == "cuentas":
            conectadas = cuentas(POSTIZ_LOCAL, completo["POSTIZ_API_KEY"])
            s.guardar(**nuevos)
            return "Cuentas conectadas: " + (", ".join(f"{c['name']} ({c['identifier']})" for c in conectadas) or "ninguna todavía") + "."
        for clave, valor in nuevos.items():
            if re.search(r"['\s]", valor):
                raise Alto(f"El valor de {clave} trae un espacio, un salto de línea o una comilla. Cópialo de nuevo.")
        s.exigir_libre()
        resultado = comprobar(paso["id"], completo)
        if resultado == "rechazada":
            raise Alto(f"{paso['titulo']} no reconoce esas claves. Cópialas de nuevo.")
        s.guardar(**nuevos)
        if s.env.get("JWT_SECRET"):
            s.compose()
        return "Claves guardadas y confirmadas." if resultado == "confirmada" else "Claves guardadas. Se confirman al conectar la cuenta."

    def hacer(self, campos):
        s, accion = self.server, campos.get("accion", "")
        if accion == "instalar":
            if not s.env.get("POSTIZ_URL"):
                raise Alto("Primero elige la dirección pública.")
            s.exigir_libre()
            preparar(s.carpeta, s.env["POSTIZ_URL"])
            s.compose()
            return "Instalando Postiz. Esta página se actualiza sola."
        if accion == "crear_usuario":
            s.exigir_libre()
            crear_usuario(campos.get("correo", ""), campos.get("clave", ""))
            s.cerrar_registro()
            return "Usuario creado y registro cerrado."
        if accion == "cerrar_registro":
            s.cerrar_registro()
            return "Registro cerrado."
        if accion == "abrir":
            if s.env.get("DISABLE_REGISTRATION") != "true":
                raise Alto("Primero crea tu usuario y cierra el registro. Si no, cualquiera podría crear una cuenta en tu Postiz.")
            embudo("4007")
            s.guardar(FUNNEL="true")
            return "Tu dirección ya está en internet."
        if accion == "legales":
            paginas_legales(s.carpeta, campos.get("nombre", ""), campos.get("correo", ""))
            return "Páginas publicadas en tu dirección."
        if accion == "mostrar_nube":
            return {"nube": para_la_nube(s.env)}
        if accion.removeprefix("permiso:") in PERMISOS and s.env.get("YOUTUBE_CLIENT_ID"):
            pedido = secrets.token_urlsafe(24)
            s.pedidos[pedido] = accion.removeprefix("permiso:")
            self.responder("", 303, Location="https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
                "client_id": s.env["YOUTUBE_CLIENT_ID"], "redirect_uri": f"http://127.0.0.1:{s.server_port}/google", "response_type": "code",
                "scope": PERMISOS[s.pedidos[pedido]], "access_type": "offline", "prompt": "consent", "state": pedido}))
            return False
        raise Alto("No conozco esa acción.")

    def volver_de_google(self, consulta):
        s = self.server
        destino = s.pedidos.pop(consulta.get("state", ""), None)
        if destino is None:
            raise Alto("Ese permiso no lo pidió el asistente. Pulsa el botón de nuevo.")
        if "code" not in consulta:
            raise Alto("Google no dio el permiso.")
        r = llamar("https://oauth2.googleapis.com/token", {
            "client_id": s.env["YOUTUBE_CLIENT_ID"], "client_secret": s.env["YOUTUBE_CLIENT_SECRET"], "code": consulta["code"],
            "grant_type": "authorization_code", "redirect_uri": f"http://127.0.0.1:{s.server_port}/google"})
        if not r.get("refresh_token"):
            raise Alto(f"Google no entregó el permiso: {r.get('error_description') or r.get('error') or 'sin detalle'}.")
        s.guardar(**{destino: r["refresh_token"]})
        return "Permiso de Google guardado."

    def pagina(self, aviso="", alerta="", nube="", abrir=None):
        s, e = self.server, html.escape
        env = s.env
        todos = pasos(env, revisar_equipo())
        actual = abrir or next((p["id"] for p in todos if not p["hecho"]), "nube")
        trabajando = s.tarea is not None and s.tarea.poll() is None
        partes = []
        if s.tarea is not None and not trabajando and s.tarea.returncode:
            alerta = alerta or "Docker no pudo terminar. Copia el detalle de abajo y pásaselo al agente."
        if alerta:
            partes.append(f'<p role="alert">{e(alerta)}</p>')
        if aviso:
            partes.append(f'<p role="status">{e(aviso)}</p>')
        if nube:
            partes.append(f"<pre>{e(nube)}</pre>{copiar(nube).replace('<code>' + e(nube) + '</code> ', '')}")
        if trabajando or (s.tarea is not None and s.tarea.returncode):
            partes.append(f"<pre>{e((s.carpeta / 'avance.txt').read_text(encoding='utf-8', errors='replace')[-3000:]) or 'Empezando…'}</pre>")
        for numero, p in enumerate(todos, 1):
            marca = f'<input type="hidden" name="marca" value="{s.marca}"><input type="hidden" name="paso" value="{p["id"]}">'
            cuerpo = p["cuerpo"]
            if p.get("usuario"):
                cuerpo += (f'<form method="post" action="/hacer">{marca}<label for="correo_postiz">Correo</label><input id="correo_postiz" name="correo" type="email" autocomplete="username">'
                           '<label for="clave_postiz">Clave</label><input id="clave_postiz" name="clave" type="password" minlength="3" maxlength="64" autocomplete="new-password">'
                           '<button type="submit" class="principal" name="accion" value="crear_usuario">Crear usuario</button></form>')
            if p.get("legal"):
                cuerpo += (f'<form method="post" action="/hacer">{marca}<label for="nombre">Tu nombre</label><input id="nombre" name="nombre" autocomplete="name">'
                           f'<label for="correo">Tu correo de contacto (quedará público)</label><input id="correo" name="correo" type="email" autocomplete="email">'
                           '<div class="acciones"><button name="accion" value="legales">Publicar términos y privacidad</button></div></form>')
            if p.get("campos"):
                casillas = "".join(
                    f'<label for="{c}">{e(t)}{" (guardada)" if env.get(c) and secreto else ""}</label>'
                    f'<input id="{c}" name="{c}" type="{"password" if secreto else "text"}" autocomplete="off" spellcheck="false" value="{"" if secreto else e(valor or env.get(c, ""))}">'
                    for c, t, secreto, valor in p["campos"])
                cuerpo += (f'<form method="post" action="/guardar">{marca}{casillas}'
                           '<button type="submit" class="principal">Guardar</button></form>')
            if p.get("acciones"):
                botones = "".join(f'<button type="submit" name="accion" value="{a}"{" class=principal" if p["id"] == actual and not p.get("campos") and i == 0 else ""}>{e(t)}</button>'
                                  for i, (a, t) in enumerate(p["acciones"]))
                cuerpo += f'<form method="post" action="/hacer" class="acciones">{marca}{botones}</form>'
            if p.get("nota"):
                cuerpo += f'<p class="nota">{e(p["nota"])}</p>'
            abierto = p["id"] == actual
            partes.append(f'<details{" open" if abierto else ""}><summary{" aria-current=step" if abierto else ""}><h2>{numero}. {e(p["titulo"])}</h2>'
                          f'<span>{"Listo" if p["hecho"] else "Te toca" if abierto else "Pendiente"}</span></summary>{cuerpo}</details>')
        self.responder(f'<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                       f'{"<meta http-equiv=refresh content=5>" if trabajando else ""}<title>Configurar pipe-video</title><style>{ESTILO}</style></head>'
                       f"<body><main><h1>Configurar pipe-video</h1><p>Puedes cerrar esta ventana y seguir otro día: lo hecho queda guardado en este equipo.</p>"
                       f'{"".join(partes)}</main><script>{GUION}</script></body></html>')


def crear(carpeta, puerto=PUERTO):
    return Servidor(carpeta, puerto)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sin-abrir", action="store_true", help="solo muestra la dirección")
    a = p.parse_args()
    try:
        servidor = crear(herramientas.CASA / "postiz")
    except OSError as error:
        raise Alto(f"El puerto {PUERTO} está ocupado. ¿Ya está abierto el asistente? ({error})") from error
    url = f"http://127.0.0.1:{PUERTO}/?llave={servidor.llave}"
    print(f"Asistente abierto en {url}\nCierra con Ctrl+C.", flush=True)
    if not a.sin_abrir:
        webbrowser.open(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        main()
    except Alto as alto:
        sys.exit(str(alto))
