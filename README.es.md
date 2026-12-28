# mirador

> 🇬🇧 [English version](README.md)

**mirador** es un proxy de interceptación HTTP/HTTPS para testing de seguridad web y bug
bounty, inspirado en Burp Suite y escrito todo en Python. Captura el tráfico de un navegador
configurado para usarlo, guarda cada petición y respuesta en SQLite, y te da una interfaz web
local para ver, interceptar, editar, reenviar y fuzzear ese tráfico.

> ⚠️ **Solo uso ético.** mirador es una herramienta para probar sistemas **tuyos** o sistemas
> sobre los que tenés **autorización escrita explícita** (por ejemplo, assets dentro del alcance
> de un programa de bug bounty). Interceptar o atacar sistemas de terceros sin permiso es ilegal
> en la mayoría de las jurisdicciones. Sos el único responsable de cómo usás este software.

## Funciones

Todo vive en la interfaz web (`http://127.0.0.1:8081`), en pestañas anidadas al estilo Burp
(**Target**, **Proxy**, **Repeater**, **Intruder**, **Decoder**, **Comparer**, **Discovery**),
con etiquetas en inglés como las de Burp:

- **History** (HTTP history) – tabla en vivo de cada petición/respuesta capturada, con filtro de
  texto, marcar con ★, **notas y tags** por petición, filtros "solo marcadas" y "solo en scope",
  borrar una fila o todo. El detalle muestra la petición y la respuesta crudas completas y permite:
  - mandar la petición a **Repeater**, **Intruder** o **Comparer**,
  - **copiarla como comando `curl`** (sintaxis bash),
  - exportarla como evidencia (JSON + `.txt` legible) a la carpeta de un asistente de bug bounty
    (ver [Integración con el asistente](#integración-con-el-asistente)).
- **Export review** – descargar todas las peticiones, o solo las ★, como JSON o `.txt` legible.
- **Intercept** – prender/apagar la interceptación; las peticiones frenadas se encolan (con un
  contador visible desde cualquier pestaña) y podés **editar** método, URL, headers y body antes
  de reenviarlas (Forward) o descartarlas (Drop), en el texto crudo (vistas Pretty/Raw) o desde
  el **Inspector**: clic en una cookie, parámetro (query/body) o header y lo cambiás en un cuadro
  (los valores se muestran decodificados y se vuelven a codificar al aplicar), como en Burp.
- **Repeater** – editar una petición HTTP cruda y reenviarla (con `httpx`), viendo la respuesta.
- **Intruder** – fuzzing con una o varias posiciones `§payload§` y los cuatro
  modos: **Sniper**, **Battering ram**, **Pitchfork** y **Cluster bomb** (tope de 10.000 peticiones).
- **Match and replace** (en **Proxy ▸ Options**) – reglas que el proxy aplica a las peticiones
  salientes, sobre headers, body o URL, con texto literal o regex. Panel estilo Burp con
  **Add / Edit / Remove / Up / Down**, un comentario por regla y orden de aplicación de arriba
  hacia abajo; cada regla se puede prender/apagar. Un *Match* vacío en un header **agrega** un
  header nuevo, y un *Replace* vacío **borra** el header que coincide (ej: fijar siempre
  `Cookie: session=…`, o sacar `If-None-Match`).
- **Scope** – reglas de incluir/excluir estilo Burp (excluir siempre gana): host exacto o
  comodín `*.`, esquema/puerto y prefijo de path opcionales, o un path solo (ej: `/static`).
  Se pueden importar de una lista pegada (prefijo `!` o `-` = excluir) o de un `*.scope.json`
  estilo HackerOne. Repeater e Intruder avisan antes de mandar a una URL fuera de scope.
- **Sitemap** (Site map) – árbol dominio → path de todo lo capturado (respeta "solo en scope");
  al hacer clic en un nodo lista sus peticiones, y una petición se abre en History.
- **Decoder** – codificar/decodificar Base64, URL, Hex y JWT (decodificar, y firmar con
  HS256/384/512), encadenables.
- **Comparer** – diff a nivel de línea y de carácter entre dos peticiones o respuestas.
- **Discovery** – content discovery al estilo feroxbuster: probar una wordlist de rutas contra
  una URL base, con recursión, tope de peticiones por segundo y **vista previa** de la respuesta
  (HTML dibujado / JSON formateado). Incluye `common.txt` de SecLists; otras wordlists de SecLists
  se descargan la primera vez. Los hallazgos se abren en History, se marcan con ★, tags y se
  mandan al Repeater.

También incluye:

- **`objetivo/`** – un servidor Flask local chiquito (HTTP en `127.0.0.1:5000`, HTTPS opcional en
  `5443` con un certificado autofirmado que se genera solo) con login de prueba
  (`admin` / `admin123`) y endpoints de reflexión y cookies, para practicar sin tocar el sistema
  de nadie.
- **Issues: Review with AI** – segunda opinión opcional sobre un issue del escáner pasivo, con Claude
  Code (`claude -p`, tu suscripción, nunca una API key, sin herramientas). Solo issues en scope; ves
  el texto censurado antes de mandarlo. Solo opina: nunca cambia el estado del issue. De a
  uno o todos los visibles en tanda, con progreso y Stop. Si propone un test, un botón lo deja armado
  en el Repeater o el Intruder sobre la petición real (no manda nada).
- **`mirador.bat`** – lanzador de un clic para Windows (motor + interfaz + un perfil de Chrome
  dedicado que usa el proxy).
- **`mirador-dev.bat` / `dev.py`** – modo desarrollo: la interfaz se reinicia sola cada vez que
  guardás un `.py` de `mirador/`, así no hay que bajarla y subirla a mano.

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
             NiceGUI (http://127.0.0.1:8081)
```

| Pieza          | Tecnología       | Qué hace                                             |
|----------------|------------------|------------------------------------------------------|
| Motor          | mitmproxy 11.0.2 | Intercepta HTTP/HTTPS, aplica reglas, frena peticiones |
| Guardado       | SQLite           | Base en un solo archivo, compartida por motor e interfaz |
| Interfaz       | NiceGUI 3.18     | Interfaz web local                                   |
| Objetivo       | Flask 3.1        | Servidor local opcional para practicar               |

El motor y la interfaz necesitan **versiones incompatibles de la misma librería** (`h11`), así
que corren en **dos entornos virtuales separados** (`.venv-motor` y `.venv-interfaz`). No
comparten dependencias de código y se hablan solo a través del archivo SQLite en `datos/` (se
crea solo al arrancar, y está en `.gitignore` porque contiene tráfico real: cookies, tokens…).

```
mirador/
├── mirador/
│   ├── config.py          # puertos y ruta de la base (Python puro, lo usan los dos entornos)
│   ├── motor/             # motor – corre en .venv-motor (addon de mitmproxy, reglas, edición)
│   ├── guardado/          # capa SQLite – Python puro, lo usan los dos entornos
│   └── interfaz/          # interfaz NiceGUI – corre en .venv-interfaz (un módulo por pestaña)
├── objetivo/              # servidor Flask de prueba – corre en .venv-objetivo
├── tests/                 # tests unitarios
├── requirements-motor.txt
├── requirements-interfaz.txt
├── mirador.bat            # lanzador de Windows
├── mirador-dev.bat / dev.py  # modo desarrollo (la interfaz se reinicia sola al guardar)
├── PRUEBAS.md             # guía detallada de pruebas manuales
└── SPEC.md                # spec original
```

## Requisitos

- Windows (el lanzador y las instrucciones apuntan a Windows; el código Python es portable)
- Python 3.10 (con el lanzador `py`)
- Google Chrome (opcional, lo usa `mirador.bat` para un perfil dedicado con proxy)

## Instalación (Windows, PowerShell)

Parado en la carpeta del proyecto, creás los dos entornos e instalás la dependencia de cada uno
**solo en su propio venv**:

```powershell
# 1) Crear los entornos
py -m venv .venv-motor
py -m venv .venv-interfaz

# 2) mitmproxy SOLO en el del motor
.\.venv-motor\Scripts\python.exe -m pip install -r requirements-motor.txt

# 3) NiceGUI SOLO en el de la interfaz
.\.venv-interfaz\Scripts\python.exe -m pip install -r requirements-interfaz.txt

# 4) (Opcional) el servidor de prueba local
py -m venv .venv-objetivo
.\.venv-objetivo\Scripts\python.exe -m pip install -r objetivo\requirements.txt
```

Para interceptar HTTPS, el navegador tiene que confiar en la CA de mitmproxy: con el motor
corriendo y el navegador usando el proxy, abrí <http://mitm.it> y seguí las instrucciones.

## Cómo correrlo

**Un clic:** doble clic en `mirador.bat`. Arranca el motor y la interfaz en dos ventanas, abre la
interfaz y lanza Chrome con un perfil aparte que usa el proxy. (Para desarrollar, `mirador-dev.bat`
hace lo mismo pero reinicia la interfaz sola al guardar.)

**A mano**, en dos terminales:

```powershell
# Terminal 1 – motor (proxy en 127.0.0.1:8080)
.\.venv-motor\Scripts\python.exe -m mirador.motor

# Terminal 2 – interfaz (http://127.0.0.1:8081)
.\.venv-interfaz\Scripts\python.exe -m mirador.interfaz
```

Después apuntá el proxy del navegador a `127.0.0.1:8080` y abrí `http://127.0.0.1:8081`.
Cada proceso se corta con `Ctrl+C`.

Objetivo local opcional:

```powershell
.\.venv-objetivo\Scripts\python.exe -m objetivo           # http://127.0.0.1:5000
.\.venv-objetivo\Scripts\python.exe -m objetivo --https   # https://127.0.0.1:5443
```

La interfaz escucha solo en `127.0.0.1`, porque la base guarda tráfico sensible.

## Correr los tests

Cada módulo de tests corre en el entorno del que depende:

```powershell
# Lógica de la interfaz (scope, sitemap, decoder/comparer, modos de Intruder, integración,
#   edición en intercept, edición del Inspector, panel Match & Replace, Discovery, vista pretty)
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope tests.test_decoder_comparer tests.test_intruder tests.test_integracion tests.test_edicion_interfaz tests.test_inspector tests.test_panel_reglas tests.test_descubrir tests.test_pretty tests.test_revisar -v

# Motor (reglas de Match & Replace, aplicar las ediciones de intercept)
.\.venv-motor\Scripts\python.exe -m unittest tests.test_reglas tests.test_edicion_motor -v

# Servidor de prueba local
.\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo -v
```

Los tests no necesitan red ni navegador.

## Integración con el asistente

mirador puede leer scopes de programas y exportar evidencia a la carpeta de un asistente de bug
bounty (`scope/<programa>.scope.json` y `findings/<programa>/evidencia-mirador/`). Por defecto
busca una carpeta hermana llamada `bug-bounty-assistant` al lado de la del proyecto. Se puede
cambiar con una variable de entorno:

```powershell
$env:MIRADOR_RUTA_ASISTENTE = "D:\ruta\a\bug-bounty-assistant"
```

Una ruta guardada en los ajustes de la base (clave `ruta_asistente`) tiene prioridad sobre las
dos. Si la carpeta no existe, los botones relacionados simplemente te lo avisan.

## Licencia

[MIT](LICENSE) © 2026 Rodrigo Berón
