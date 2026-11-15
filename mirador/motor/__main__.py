# Arranca el motor: "python -m mirador.motor"
# Lanza mitmdump (la versión de consola de mitmproxy) con nuestro addon.

from pathlib import Path

import certifi
from mitmproxy.tools.main import mitmdump

from mirador.config import PUERTO_PROXY, RUTA_DB

# Ruta absoluta al addon, para que funcione desde cualquier carpeta
ADDON = Path(__file__).parent / "addon.py"

# Certificado autofirmado del servidor objetivo local (lo crea "python -m objetivo --https")
CERT_OBJETIVO = Path(__file__).parent.parent.parent / "objetivo" / "certs" / "cert.pem"
# Lista de confianza que arma el motor: la de siempre (certifi) + el certificado del objetivo
RUTA_CONFIANZA = RUTA_DB.parent / "confianza-motor.pem"


def opciones_confianza():
    """Hace que el motor confíe en el objetivo local SIN dejar de verificar los demás sitios.

    mitmproxy verifica cada sitio contra certifi. Acá se arma una copia de esa lista
    con el certificado del objetivo agregado. Ese certificado tiene CA=False, así que
    no puede firmar otros: la confianza extra alcanza solo al objetivo.
    Si el certificado no existe o algo falla, el motor arranca como siempre."""
    if not CERT_OBJETIVO.exists():
        return []
    try:
        texto = Path(certifi.where()).read_text(encoding="utf-8")
        texto += "\n# Servidor objetivo local de mirador\n"
        texto += CERT_OBJETIVO.read_text(encoding="utf-8")
        RUTA_CONFIANZA.parent.mkdir(parents=True, exist_ok=True)
        RUTA_CONFIANZA.write_text(texto, encoding="utf-8")
    except Exception as e:
        print(f"!!! no pude armar la confianza del objetivo ({e}): HTTPS al objetivo va a dar 502")
        return []
    print(f"Confío en el certificado del objetivo local ({CERT_OBJETIVO})")
    return ["--set", f"ssl_verify_upstream_trusted_ca={RUTA_CONFIANZA}"]


if __name__ == "__main__":
    mitmdump([
        "-s", str(ADDON),             # cargar nuestro addon
        "-p", str(PUERTO_PROXY),      # puerto del proxy
        "--set", "flow_detail=0",     # que mitmdump no imprima lo suyo, solo lo nuestro
        *opciones_confianza(),        # confiar también en el objetivo local (si existe)
    ])
