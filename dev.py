# Modo desarrollo de la interfaz: ".venv-interfaz\Scripts\python.exe dev.py" (o mirador-dev.bat)
#
# Levanta la interfaz igual que "py -m mirador.interfaz" y se queda mirando los .py de
# mirador/. Cuando guardás uno, cierra la interfaz y la vuelve a levantar sola; el
# navegador se reconecta y se refresca. No hace falta bajar y subir nada a mano.
#
# Por qué no usamos el reload de NiceGUI: no anda con "py -m", y en Windows su
# reinicio (manda un Ctrl+C al proceso) se queda trabado con este venv.

import subprocess
import sys
from pathlib import Path

from watchfiles import PythonFilter, watch

RAIZ = Path(__file__).resolve().parent
COMANDO = [sys.executable, "-m", "mirador.interfaz"]


def levantar():
    return subprocess.Popen(COMANDO, cwd=RAIZ)


def bajar(proceso):
    if proceso.poll() is None:
        # /T: también cierra los procesos hijos que haya abierto la interfaz
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proceso.pid)], capture_output=True)
        proceso.wait()


if __name__ == "__main__":
    proceso = levantar()
    try:
        # Solo mira el código de mirador/ (no datos/, ni los venv, ni los tests)
        for cambios in watch(RAIZ / "mirador", watch_filter=PythonFilter()):
            nombres = ", ".join(sorted(Path(ruta).name for _, ruta in cambios))
            print(f"\n[dev] Cambió {nombres}: reiniciando la interfaz...\n", flush=True)
            bajar(proceso)
            proceso = levantar()
    except KeyboardInterrupt:
        pass
    finally:
        bajar(proceso)
