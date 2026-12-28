# Motor "Claude" de Review with AI: corre Claude Code en modo no interactivo (claude -p) con
# la SUSCRIPCIÓN del usuario, NUNCA por API. Adaptado de runa (runa/ia.py).
#
# Va lo más cerrado posible, porque lee tráfico de sitios ajenos:
#   --tools ""                 sin herramientas: ni archivos, ni comandos, ni web
#   --strict-mcp-config        sin servidores MCP
#   --safe-mode                sin CLAUDE.md, skills, plugins ni hooks del usuario
#   --no-session-persistence   no guarda la conversación en disco
# El tráfico va por stdin: así no queda en la lista de procesos ni choca con el largo máximo
# de una línea de comandos.

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from mirador.interfaz.revision_ia import ErrorIA

MODELO = "sonnet"
NOMBRE = f"Claude ({MODELO})"
TIMEOUT = 180   # segundos por issue

# Variables que harían que Claude Code use la API (y cobre por token) en vez de la suscripción
VARIABLES_API = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_PROFILE",
                 "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY")
METODOS_SUSCRIPCION = ("claude.ai", "oauth_token")


def ruta_claude():
    """El ejecutable de Claude Code, o None. En Windows npm deja un claude.cmd: se usa el .exe
    de adentro, porque pasarle argumentos a un .cmd los hace interpretar por cmd.exe."""
    encontrado = shutil.which("claude")
    if not encontrado:
        return None
    ruta = Path(encontrado)
    if os.name == "nt" and ruta.suffix.lower() != ".exe":
        exe = ruta.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        return str(exe) if exe.is_file() else None
    return encontrado


def entorno_suscripcion(base=None) -> dict:
    """Copia del entorno sin las variables que harían usar la API."""
    return {k: v for k, v in (os.environ if base is None else base).items()
            if k.upper() not in VARIABLES_API}


def _correr(comando, entrada, entorno, timeout):
    # cwd en la carpeta temporal: que no tome nada del proyecto
    return subprocess.run(comando, input=entrada, env=entorno, cwd=tempfile.gettempdir(),
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def chequear_suscripcion(claude, entorno, correr=_correr) -> None:
    """ErrorIA si no hay sesión o si usaría algo que no es la suscripción. No llama a la IA.
    La salida trae el email de la cuenta: no se muestra ni se guarda."""
    try:
        datos = json.loads(correr([claude, "auth", "status", "--json"], "", entorno, 60).stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise ErrorIA("Could not check the Claude Code session", corta=True) from error
    if not datos.get("loggedIn"):
        raise ErrorIA("Claude Code is not logged in: run `claude` in a terminal and use /login",
                      corta=True)
    if datos.get("authMethod") not in METODOS_SUSCRIPCION:
        raise ErrorIA("Claude Code would not use your subscription. Nothing was sent", corta=True)


def armar_comando(claude, sistema, schema) -> list:
    return [claude, "-p", "--tools", "", "--strict-mcp-config", "--safe-mode",
            "--no-session-persistence", "--output-format", "json", "--model", MODELO,
            "--system-prompt", sistema, "--json-schema", json.dumps(schema)]


def leer_salida(salida):
    """La respuesta estructurada de la salida JSON de claude -p."""
    try:
        datos = json.loads(salida)
    except ValueError as error:
        raise ErrorIA("Claude Code did not return a result") from error
    if not isinstance(datos, dict):
        raise ErrorIA("Claude Code did not return a result")
    if datos.get("is_error"):
        # Acá llegan, por ejemplo, la cuota agotada o la sesión vencida
        detalle = str(datos.get("result") or datos.get("subtype") or "unknown error")
        raise ErrorIA(f"Claude: {detalle[:300]}", corta=True)
    return datos.get("structured_output") or datos.get("result") or ""


def preguntar(sistema, usuario, schema, correr=_correr):
    """Una pregunta a Claude. Bloquea hasta que contesta: llamarla en un hilo."""
    claude = ruta_claude()
    if not claude:
        raise ErrorIA("Claude Code was not found on this PC", corta=True)
    entorno = entorno_suscripcion()
    chequear_suscripcion(claude, entorno, correr)
    try:
        proceso = correr(armar_comando(claude, sistema, schema), usuario, entorno, TIMEOUT)
    except subprocess.TimeoutExpired as error:
        raise ErrorIA(f"Claude did not answer in {TIMEOUT} seconds") from error
    except OSError as error:
        raise ErrorIA("Could not start Claude Code", corta=True) from error
    if not proceso.stdout.strip():
        raise ErrorIA(f"Claude Code failed (exit code {proceso.returncode})")
    return leer_salida(proceso.stdout)
