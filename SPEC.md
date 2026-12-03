# mirador — SPEC

Clon casero de Burp Suite para **bug bounty manual**. No busca ser Burp entero:
busca cubrir el flujo de trabajo de Burp para pentesting web manual.

Referencia de funcionalidades: documentación oficial de Burp
(https://portswigger.net/burp/documentation/desktop) — se consulta por módulo
al especificar cada fase.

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

## Reglas de trabajo para Claude Code (obligatorias)

- **Una fase/función por vez, en orden.** Al terminar cada una: tests en verde,
  explicación en español simple, `PRUEBAS.md` actualizado con los pasos exactos,
  y **PARAR** hasta el "siguiente".
- Lo que **toca el motor**: antes de programar, explicar qué cambia y cómo no
  rompe la captura, el guardado ni el Intercept.
- **No reconstruir** lo que ya anda (ver "Estado actual").
- **No borrar** `datos/mirador.db`. Hacer un backup antes de cualquier borrado masivo.
- Commits de git permitidos y recomendados (ver Fase 0).
- Código simple y comentado en español. Primero que funcione.
- Si algo queda dudoso, anotarlo en `PRUEBAS.md`, no inventar.

---

## Estado actual (YA IMPLEMENTADO — no rehacer)

- Estructura del proyecto, `mirador.bat` de arranque.
- Motor/proxy que intercepta y guarda en SQLite.
- Historial en vivo (tabla que se actualiza sola), con filtro de texto.
- Detalle petición/respuesta lado a lado.
- Repeater (editar y reenviar, con tiempos).
- Fuzzer / Intruder — **solo una posición** (estilo sniper básico).
- Resaltado de fila seleccionada.
- Columna **Origen** (proxy / repeater / fuzzer).
- **Copiar como curl** (para Git Bash).
- **Marcar ★** peticiones + filtro "Solo marcadas".
- **Scope** — filtro de vista por dominio (incluye subdominios).
- **Borrar** historial (fila suelta + "Limpiar todo", con confirmación).
- **Intercept** — pausar, soltar (forward), descartar (drop). **No edita** la petición.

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

### Fase 1 — Match & Replace  *(toca el motor)*
Reglas que modifican automáticamente las peticiones que pasan (header / body / URL):
qué busca, por qué lo reemplaza. Agregar, activar/desactivar con interruptor.
Se guardan en la base. Ej.: cambiar User-Agent.
✅ "Agrego una regla que cambia un header y el objetivo local recibe el valor nuevo."

### Fase 2 — Intercept: editar  *(mejora de lo existente, toca el motor)*
Sumar al Intercept actual la posibilidad de **editar** la petición frenada antes
de soltarla (hoy solo soltar/descartar).
✅ "Intercepto, cambio un header, y el objetivo recibe el header modificado."

### Fase 3 — Scope incluir/excluir + Sitemap
- Scope: reglas explícitas de incluir/excluir (hoy es solo filtro de vista).
- Sitemap: árbol de rutas por host con lo capturado. Respeta "Solo scope".
Ref: Burp docs → Target / Scope.
✅ "Defino incluir ejemplo.com y excluir /static; el sitemap muestra el árbol correcto."

### Fase 4 — Decoder / Comparer
- Decoder: codificar/decodificar base64, URL, hex, JWT (en los dos sentidos).
- Comparer: elegir dos peticiones o respuestas y ver el diff resaltado.
Ref: Burp docs → Decoder, Comparer.
✅ "Decodifico un JWT y veo su contenido; comparo dos respuestas y veo las diferencias."

### Fase 5 — Intruder completo  *(mejora del Fuzzer actual)*
- Marcar **varias** posiciones de payload (`§valor§`).
- Modos: **sniper, battering ram, pitchfork, cluster bomb**.
- Límite de velocidad (peticiones por segundo).
Ref: Burp docs → Intruder → attack types.
✅ "Corro un cluster bomb con 2 posiciones y veo la grilla de resultados."

### Fase 6 — "Mejorado" (lo que Burp no tiene)
- **Exportar una petición al asistente de bug bounty de HackerOne** (proyecto propio).
- **Importar el scope de un programa de HackerOne.**
- **Notas / tags** por petición.
- **Aviso al enviar fuera de scope** desde Repeater/Fuzzer (seguridad).
- **Exportar la revisión** (todas o solo ★) a JSON y a .txt legible, como evidencia.
- **WebSockets**: cada frame del chat (ida `WS→` y vuelta `WS←`) aparece en el Historial con
  su contenido y se puede mandar al Comparer. Con **Interceptar** prendido (el mismo
  interruptor que las peticiones HTTP) los frames también se frenan: se edita el contenido en
  la pestaña Intercept y se suelta (**Forward**) o se descarta (**Drop**, no llega al otro
  lado). Burp solo lo tiene en la edición paga.

### Fase 7 — Discovery (estilo feroxbuster)
- Pestaña **Discovery**: prueba `URL base + palabra` por cada palabra de una wordlist.
- Wordlist incluida: `mirador/listas/common.txt` (SecLists, MIT). También propia (pegar/cargar).
- Códigos que cuentan como hallazgo, en paralelo, máx. por segundo.
- **Recursión** en directorios (`/admin` → `/admin/`), con profundidad máxima; no entra a
  directorios fuera de scope.
- Solo se guardan los hallazgos (origen `discovery`): aparecen en Historial y Sitemap.
- Pendiente para más adelante: extensiones (`-x`), auto-filtro de falsos 404 (wildcard).
✅ "Corro Discovery contra el objetivo y encuentra `/panel` y, por recursión, `/panel/config`."

---

## Fuera de alcance (por ahora)

- Scanner activo de vulnerabilidades.
- Collaborator (detección out-of-band / ciega).
- Sistema de extensiones (BApp).

---

## Decisiones abiertas (confirmar antes de empezar)

- WebSockets: **captura e Intercept implementados** (ver, frenar, editar, descartar frames
  con el mismo interruptor). Nota: si dejás Interceptar prendido, los frames del chat se
  frenan de a uno y hay que soltarlos a mano.
- ¿`mirador` se mueve a un repo/carpeta fuera de OneDrive? **Recomendado SÍ.**
- Match & Replace: ¿ya lo terminó Claude Code? Si sí, la Fase 1 es solo verificar.
