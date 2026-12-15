# mirador — SPEC

Clon casero de Burp Suite para **bug bounty manual**. No busca ser Burp entero:
busca cubrir el flujo de trabajo de Burp para pentesting web manual.

Referencia de funcionalidades: documentación oficial de Burp
(https://portswigger.net/burp/documentation/desktop) — se consulta por módulo
al especificar cada fase.

> Este archivo es el **plan de producto** (qué y por qué). Las reglas operativas de
> *cómo* trabajar en el repo (comandos, convenciones de diseño, idioma, git) viven en
> [CLAUDE.md](CLAUDE.md).

---

## Arquitectura (ya decidida, no se discute)

- **Motor:** mitmproxy — entorno `.venv-motor`. Intercepta HTTP/HTTPS.
- **Interfaz:** NiceGUI — entorno `.venv-interfaz`.
- **Guardado:** SQLite, un archivo (`datos/mirador.db`).
- Motor e interfaz se comunican **solo por SQLite**. Sin FastAPI, sin CORS.
- Windows + Python 3.10. Se corre con los `.venv` (ver `mirador.bat`).
- **Navegador objetivo:** Firefox con perfil dedicado `mirador`
  (proxy `127.0.0.1:8080` + certificado importado en el almacén propio de Firefox).

---

## Reglas de trabajo

Las reglas operativas (una fase por vez, no tocar lo que anda, flujo de git, idioma,
convenciones de diseño SOLID, seguridad) están en [CLAUDE.md](CLAUDE.md). Resumen:
una fase/función por vez con tests en verde y `PRUEBAS.md` actualizado; no reconstruir
lo que ya anda; lo que toca el motor se explica antes; código simple y comentado en español.

---

## Estado actual (YA IMPLEMENTADO — no rehacer)

### Infraestructura
- Estructura del proyecto, `mirador.bat` de arranque (motor + interfaz).
- Motor/proxy (mitmproxy) que intercepta HTTP/HTTPS y guarda en SQLite.
- Git con `.gitignore` para `.venv-*/`, `datos/`, perfiles.

### Proxy
- **HTTP history** — tabla en vivo con filtro de texto, resaltado de fila seleccionada,
  columna Origen (proxy / repeater / intruder / discovery), marcar ★, filtro "Solo marcadas",
  "Solo scope", exportar revisión (JSON y .txt), borrar fila o todo.
- **HTTP history** — solo muestra peticiones HTTP; los frames WebSocket van en su propia
  sub-pestaña (como Burp).
- **WebSockets history** — sub-pestaña de Proxy; muestra solo frames WS (WS→ / WS←);
  clic en fila muestra el contenido del frame abajo.
- **Detalle** petición/respuesta lado a lado. Inspector para editar parámetros, cookies,
  headers. Acciones: Send to Repeater, Send to Intruder, Send to Comparer, Copy URL, notas y tags.
- **Intercept** — pausar/soltar (Forward)/descartar (Drop). **Sí edita** la petición
  (método, URL, headers, body) antes de soltarla. Sub-tabs **HTTP** y **WebSockets** que
  se auto-seleccionan según lo que está frenado. Botón **"Intercept is on/off"** estilo
  Burp (naranja/gris) en el action bar — reemplaza al switch externo. Vista Pretty (con
  colores) + Raw (editable). **Inspector** integrado (editar por categoría → reescribe Raw).
  Acción "Undo my edits". Comentario por petición. Soporte completo de frames WebSocket
  (editar contenido, Forward/Drop).
- **Options** — Match & Replace: reglas que modifican automáticamente peticiones que pasan
  (header, body, URL). Se guardan en la base. Activar/desactivar con interruptor.

### Target
- **Sitemap** — árbol de rutas por host con lo capturado; respeta "Solo scope".
- **Scope** — reglas explícitas de incluir/excluir con regex; aviso al enviar fuera de scope
  desde Repeater/Intruder. **Import CSV** del scope de HackerOne (WILDCARD/URL/DOMAIN → reglas;
  CIDR, IP, código fuente y apps móviles → cuadro "Outside mirador's reach", guardado en la base).
  Columna **Bounty** por regla (Pays / No bounty / no data).

### Repeater
- Editar y reenviar peticiones (método, URL, headers, body). Tiempos. Historial de envíos.
  Inspector. Send to Intruder / Comparer.

### Intruder
- Estructura estilo Burp con sub-pestañas **Positions / Payloads / Resource Pool / Options**.
- **Positions**: marcar con `§valor§`; botonera **Add §** (por selección de texto), **Clear §**,
  **Auto §** (marca todos los params), **Refresh**. Modos: sniper, battering ram, pitchfork, cluster bomb.
- **Payloads**: payload sets (uno por posición en pitchfork/cluster), tipos **Simple list** y
  **Numbers** (rango), contadores en vivo, **Load from file**, **Load bundled list**
  (hidden-files.txt / common.txt, las de Discovery), Clear, Deduplicate, Add item.
- **Resource Pool**: concurrencia (varias en paralelo) + límite por segundo.
- **Options**: **Grep - Match** (columna ✓ por término) y **Grep - Extract** (columna por regex).
- Tabla de resultados (con columnas dinámicas de grep), ver respuesta, aviso fuera de scope.

### Decoder
- Codificar/decodificar base64, URL, hex, JWT (ida y vuelta).

### Comparer
- Diff lado a lado de dos textos (petición o respuesta). Resaltado de líneas y caracteres
  cambiados. Cargar por número `#` del historial. **Cargar desde archivo** (ícono carpeta,
  file picker puro en JS, sin roundtrip WebSocket). Recibe texto directo desde Intercept,
  Repeater, Intruder, Detalle del historial.

### Discovery
- Sub-pestaña **Discover** — prueba `URL base + palabra` por cada línea de una wordlist
  (incluida `common.txt`). Recursión en directorios, profundidad máxima. Solo guarda
  hallazgos (origen `discovery`). Aviso fuera de scope.
  **Batch from Scope**: arma objetivos desde las reglas de incluir (hosts exactos; comodines
  = dominio raíz + subdominios ya vistos en el historial), les asigna perfil **Web** o **API**
  (por nombre de host, ruta de la regla o % de respuestas JSON) y los corre en tanda con la
  wordlist de cada perfil (`common.txt` / `api.txt`, + `hidden-files.txt`). Lógica en
  `discover_lote.py`.
- Sub-pestaña **Git Exposed** — dado que `/.git/` está expuesto, descarga y parsea objetos
  git (commits, trees, blobs) con `dulwich` (sin instalar git). Vista de **Commits**,
  **Files** (árbol del commit elegido), **Diff** (unidiff vs parent), **Scan** (detecta
  secretos en blobs: contraseñas, API keys, tokens). Todo adentro de mirador, sin consola.

### Notas/tags
- Cada petición puede llevar una nota y tags (se ven en el historial, se exportan).

---

## Fase 0 — Consolidación (HACER PRIMERO, antes de features nuevas)

Objetivo: tener red de seguridad antes de seguir agregando.

1. **git:** inicializar repo propio de `mirador` (fuera de OneDrive si sigue ahí),
   `.gitignore` con `.venv-*/`, `datos/`, perfiles. Primer commit del estado actual.
2. **Servidor objetivo local (Flask):** un `objetivo/` con endpoints de prueba:
   - login con formulario (usuario/clave)
   - endpoint que refleja parámetros de la URL
   - endpoint que refleja headers
   - endpoint que setea cookies
   Sirve para probar TODO sin tocar internet ni sitios reales.
3. **Backup:** script o paso en `PRUEBAS.md` para copiar `datos/mirador.db` antes
   de un "Limpiar todo".

✅ Verde: "Navego al objetivo local por HTTPS y aparece en el historial en < 1 s."

---

## Fases de desarrollo (cada una termina con tests en verde)

### Fase 1 — Match & Replace  *(toca el motor)*  ✅ COMPLETA
Reglas que modifican automáticamente las peticiones que pasan (header / body / URL).
Se guardan en la base. Activar/desactivar con interruptor. → Proxy > Options.

### Fase 2 — Intercept: editar  *(mejora de lo existente, toca el motor)*  ✅ COMPLETA
Editar la petición frenada (método, URL, headers, body) antes de soltarla.
Pretty/Raw, Inspector integrado, soporte WebSocket, botón on/off estilo Burp.

### Fase 3 — Scope incluir/excluir + Sitemap  ✅ COMPLETA
Reglas explícitas de incluir/excluir con regex. Sitemap con árbol de rutas por host.

### Fase 4 — Decoder / Comparer  ✅ COMPLETA
Decoder: base64, URL, hex, JWT. Comparer: diff resaltado, carga por número o desde archivo.

### Fase 5 — Intruder completo  *(antes se llamaba Fuzzer; renombrado a Intruder en la UI)*  ✅ COMPLETA
Varias posiciones (`§valor§`). Modos: sniper, battering ram, pitchfork, cluster bomb.

### Fase 6 — "Mejorado" (lo que Burp no tiene)
- ✅ **Notas / tags** por petición.
- ✅ **Aviso al enviar fuera de scope** desde Repeater/Intruder.
- ✅ **Exportar la revisión** (todas o solo ★) a JSON y a .txt legible.
- ✅ **WebSockets**: frames en su propia sub-pestaña "WebSockets history" (Proxy).
  Con Intercept prendido los frames se frenan, editan, sueltan o descartan. Sub-tabs
  HTTP/WebSockets en Intercept. Burp solo lo tiene en la edición paga.
- ⬜ **Exportar al asistente de bug bounty de HackerOne** (pendiente).
- ✅ **Importar scope de un programa de HackerOne**: desde el asistente, lista pegada o el
  **CSV de HackerOne** (botón **Import CSV** en Scope; assets no web se listan aparte).

### Fase 7 — Discovery  ✅ COMPLETA
Sub-pestaña **Discover**: wordlisting con `common.txt` (y wordlist propia), recursión,
códigos configurables, paralelo, aviso fuera de scope.
Sub-pestaña **Git Exposed** (extensión de Fase 7): dump de `.git/` expuesto con `dulwich`,
navegación de commits/files/diff/scan de secretos — sin consola git externa.
Wordlist chica incluida de archivos ocultos (`ocultos.txt`). Sub-pestaña **Technologies**:
fingerprint de tecnología por host desde lo capturado (headers, cookies, HTML).

---

## Fuera de alcance (por ahora)

- Scanner activo de vulnerabilidades.
- Collaborator (detección out-of-band / ciega).
- Sistema de extensiones (BApp).

---

## Decisiones abiertas (confirmar antes de empezar)

- ⬜ ¿`mirador` se mueve a un repo/carpeta fuera de OneDrive? **Recomendado SÍ.**
- ⬜ Exportar al asistente de HackerOne / importar scope (Fase 6 pendiente).

*(Decisiones resueltas: WebSockets captura + Intercept ✅; Match & Replace ✅; Fases 1–5 y 7 completas.)*
