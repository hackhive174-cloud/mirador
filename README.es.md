# mirador

> 🇬🇧 [English version](README.md)

Proxy de interceptación para bug bounty, inspirado en Burp Suite.
Todo en Python, en un solo proceso.

## Arquitectura

```
 Navegador ──► mitmproxy (puerto 8080) ──► Sitio web
                    │
                    │ el addon ve cada petición/respuesta
                    ▼
              SQLite (datos/mirador.db)
                    ▲
                    │ lee y muestra
                    │
              NiceGUI (http://localhost:8081)
```

| Pieza      | Tecnología        | Qué hace                                        |
|------------|-------------------|-------------------------------------------------|
| Motor      | mitmproxy 11.0.2  | Intercepta el tráfico HTTP/HTTPS                |
| Guardado   | SQLite            | Guarda todo en un solo archivo                  |
| Interfaz   | NiceGUI 3.18      | Pantalla web local para ver y trabajar el tráfico |

Reglas:
- Un solo proceso lógico. Sin FastAPI aparte, sin CORS.
- Windows + Python 3.10. Todo se corre con `py -m ...`.

> **Dos entornos separados.** mitmproxy y nicegui piden versiones
> incompatibles de la misma librería (`h11`), así que no pueden convivir en
> un mismo venv. Por eso el motor y la interfaz viven en entornos propios
> (`.venv-motor` y `.venv-interfaz`). No comparten librerías: se comunican
> solo a través del archivo SQLite en `datos/`.

## Estructura

```
mirador/
├── README.md
├── requirements-motor.txt      # dependencia del motor (mitmproxy)
├── requirements-interfaz.txt   # dependencia de la interfaz (nicegui)
├── .gitignore
├── datos/                  # acá se crea la base SQLite (no se sube a git)
└── mirador/                # el código
    ├── config.py           # puertos, ruta de la base, etc.
    ├── motor/              # entorno .venv-motor
    │   ├── __main__.py     # "py -m mirador.motor" arranca el proxy
    │   └── addon.py        # addon de mitmproxy (Pasos 1 y 2)
    ├── guardado/           # Python puro: lo usan los dos entornos
    │   ├── __main__.py     # "py -m mirador.guardado" lista lo guardado
    │   └── db.py           # SQLite: crear, guardar, leer (Paso 2)
    └── interfaz/           # entorno .venv-interfaz
        ├── __main__.py     # "py -m mirador.interfaz" arranca la web
        ├── historial.py    # tabla en vivo (Paso 3)
        ├── detalle.py      # petición + respuesta completas (Paso 4)
        ├── repetidor.py    # editar y reenviar (Paso 5)
        ├── fuzzer.py       # probar listas de valores (Paso 6)
        ├── http_crudo.py   # texto crudo <-> petición, y envío con httpx
        └── comun.py        # piezas visuales compartidas
```

Para usarlo, corrés el motor y la interfaz en dos terminales (ver `PRUEBAS.md`).

## Instalación

Se hace una sola vez. Creás los dos entornos e instalás cada dependencia en
el suyo (PowerShell, parado en la carpeta del proyecto):

```powershell
# 1) Crear los dos entornos
py -m venv .venv-motor
py -m venv .venv-interfaz

# 2) Instalar mitmproxy SOLO en el del motor
.\.venv-motor\Scripts\python.exe -m pip install -r requirements-motor.txt

# 3) Instalar nicegui SOLO en el de la interfaz
.\.venv-interfaz\Scripts\python.exe -m pip install -r requirements-interfaz.txt
```

## Cómo trabajar en cada parte

Abrí **una terminal para el motor** y **otra para la interfaz**. En cada una
activás su entorno:

```powershell
# Terminal del MOTOR
.\.venv-motor\Scripts\Activate.ps1

# Terminal de la INTERFAZ
.\.venv-interfaz\Scripts\Activate.ps1
```

Cuando el entorno está activado, el prompt arranca con `(.venv-motor)` o
`(.venv-interfaz)`. Para salir del entorno: `deactivate`.

Si PowerShell no deja activar por la política de ejecución, corré una vez:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Plan

0. Estructura ✅
1. Motor: addon que imprime peticiones y respuestas ✅
2. Guardado: cada petición va a SQLite ✅
3. Interfaz: tabla en vivo ✅ (falta probar en navegador)
4. Detalle: ver petición y respuesta completas ✅ (falta probar en navegador)
5. Reenviar (Repeater) ✅ (falta probar en navegador)
6. Fuzzing (Intruder) ✅ (falta probar en navegador)

> Usalo solo contra objetivos que estén dentro del alcance de un programa de bug bounty
> o sobre los que tengas autorización.
