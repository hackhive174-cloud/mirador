# Configuración general de mirador.
# Este archivo lo usan los dos entornos (motor e interfaz), así que solo
# puede tener Python puro, sin importar mitmproxy ni nicegui.

from pathlib import Path

# Puerto donde escucha el proxy. El navegador se configura para usar
# 127.0.0.1:PUERTO_PROXY
PUERTO_PROXY = 8080

# Archivo SQLite donde se guarda todo el tráfico
RUTA_DB = Path(__file__).parent.parent / "datos" / "mirador.db"

# Puerto de la interfaz web: http://localhost:PUERTO_INTERFAZ
PUERTO_INTERFAZ = 8081
