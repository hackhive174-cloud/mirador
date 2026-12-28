# PRUEBAS — checklist de mirador

Todo en **PowerShell**, parado en la carpeta del proyecto (`...\Apps\mirador`).
Vas a usar **dos terminales**: una para el motor y otra para la interfaz.

> Si `Activate.ps1` da error de permisos, corré una vez:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

---

## Preparación (siempre, antes de probar los pasos 3 a 6)

**Terminal 1 — MOTOR**
```powershell
.\.venv-motor\Scripts\Activate.ps1
py -m mirador.motor
```
- [ ] Ves `HTTP(S) proxy listening at *:8080`.

**Terminal 2 — INTERFAZ**
```powershell
.\.venv-interfaz\Scripts\Activate.ps1
py -m mirador.interfaz
```
- [ ] Ves `NiceGUI ready to go on http://127.0.0.1:8081`.
- [ ] Abrís **http://127.0.0.1:8081** en el navegador y aparece la barra "mirador" con las
      pestañas **Historial / Repeater / Intruder**.

**Terminal 3 — para generar tráfico** (una PowerShell común, sin entorno)
```powershell
curl.exe -x http://127.0.0.1:8080 "http://httpbin.org/get?q=hola&pagina=1"
curl.exe -x http://127.0.0.1:8080 -X POST -H "Content-Type: application/x-www-form-urlencoded" -d "usuario=ana&clave=123" "http://httpbin.org/post"
```

---

## Paso 3 — Tabla en vivo

- [ ] En la pestaña **Historial** hay una tabla con columnas `★ / # / Hora / Origen / Método / URL / Status / Largo` y un tacho al final.
- [ ] Las peticiones de la Terminal 3 aparecen **solas**, sin recargar (tarda ~1 segundo).
- [ ] Mandá otro `curl` de los de arriba: aparece una fila nueva arriba de todo.
- [ ] Escribí `post` en "Filtrar": quedan solo las que dicen post.
- [ ] Clickeá el encabezado `Status` o `Largo`: la tabla se ordena.

## Paso 4 — Detalle

- [ ] Clickeá una fila. Debajo de la tabla aparece:
  - el título `#N  [origen]  MÉTODO URL (fecha)`,
  - a la izquierda **Petición** (método+URL, headers, línea vacía, body),
  - a la derecha **Respuesta** (`HTTP 200`, headers, línea vacía, body).
- [ ] En la fila del POST, la petición muestra el body `usuario=ana&clave=123`.
- [ ] Se habilitan los botones **Enviar al Repeater** y **Enviar al Intruder**.

## Paso 5 — Repeater

- [ ] Con el POST seleccionado, apretá **Enviar al Repeater**: salta a la pestaña Repeater
      con la petición cargada a la izquierda.
- [ ] Cambiá `usuario=ana` por `usuario=pepe` y apretá **Enviar**.
- [ ] Arriba ves `Status 200 · N bytes · N ms` y a la derecha la respuesta;
      en el JSON de httpbin, dentro de `"form"`, aparece `"usuario": "pepe"`.
- [ ] Probá un error: cambiá la URL por `http://no-existe.invalid/` y Enviar →
      ves `Error: ConnectError: ...` (no se cuelga).
- [ ] Probá escribir a mano en la caja (borrá todo):
  ```
  GET https://httpbin.org/headers
  X-Prueba: mirador

  ```
  → la respuesta muestra `"X-Prueba": "mirador"`.

## Paso 6 — Intruder

**Prueba A: parámetro de la URL**
- [ ] En Historial, clickeá la fila `GET .../get?q=hola&pagina=1` → **Enviar al Intruder**.
- [ ] En "Parámetro" elegí `q (URL)`: en la plantilla queda `q=§hola§`.
- [ ] En "Valores" poné, uno por línea:
  ```
  test
  <script>
  ' OR 1=1--
  ```
- [ ] Apretá **Iniciar**. La tabla de abajo se va llenando:
      fila `0` = `hola (original)` y filas 1, 2, 3 con status, largo y ms.
- [ ] Clickeá una fila de resultados: se abre una ventana con la respuesta completa;
      con "URL-encodear" activado, en `"args"` ves el valor tal cual (httpbin lo decodifica).

**Prueba B: marca a mano + status distintos**
- [ ] Borrá la plantilla y escribí:
  ```
  GET http://httpbin.org/status/§200§

  ```
- [ ] Valores: `200`, `404`, `500` (uno por línea) → **Iniciar**.
- [ ] Los status de los resultados son 200, 404 y 500. Ordená por `Status` clickeando el encabezado.

**Prueba C: errores de uso**
- [ ] Sin marcas `§` en la plantilla → aviso "Tiene que haber exactamente 2 marcas".
- [ ] Lista de valores vacía → aviso "Poné al menos un valor".
- [ ] Con una lista larga, **Detener** frena a mitad y dice `detenido: N resultados`.

## A1 — Origen en el Historial

- [ ] Las peticiones que ya tenías aparecen con Origen `proxy`.
- [ ] Mandá algo desde el **Repeater**: en Historial aparece una fila nueva con Origen `repeater`.
- [ ] Corré el **Intruder** con 2 valores: aparecen 3 filas con Origen `intruder` (la original + los 2).
- [ ] Escribí `fuzzer` en "Filtrar": quedan solo esas.
- [ ] Clickeá una de esas filas: el título del detalle dice `[fuzzer]` y se ve la respuesta guardada.

---

## Antes de probar A2 y A3 (obligatorio)

1. Cerrá las **dos ventanas negras**: `Ctrl+C` en cada una (si pregunta, `S`). Si no, seguís viendo la versión vieja.
2. Doble clic en **`mirador.bat`**.
3. En el panel `http://127.0.0.1:8081`, apretá **`F5`**.
4. Tiene que verse: una columna nueva **★** a la izquierda, el interruptor **Solo marcadas ★**
   junto al filtro, y el botón **Copiar como curl** (apagado hasta elegir una fila).
5. No hace falta borrar nada: tus peticiones siguen ahí y la columna nueva se agrega sola.

## A2 — Copiar como curl

**Prueba A: una petición GET**
- [ ] Clickeá cualquier fila `GET` del Historial: se pone azul y se enciende **Copiar como curl**.
- [ ] Apretá **Copiar como curl**: sale el aviso verde `Comando curl copiado`.
- [ ] Abrí **Git Bash** (no PowerShell, ver dudas), clic derecho → **Paste** y Enter.
- [ ] Ves la respuesta: arriba `HTTP/...` con los headers y debajo el contenido.

**Prueba B: una petición con body**
- [ ] En el **Repeater**, borrá todo y escribí (dejando la línea vacía antes del body):
  ```
  POST https://httpbin.org/post
  Content-Type: application/json

  {"nombre": "ñandú", "dijo": "it's $HOME"}
  ```
- [ ] Apretá **Enviar**. Volvé a **Historial** y clickeá esa fila (Origen `repeater`).
- [ ] **Copiar como curl**, pegalo en Git Bash y Enter.
- [ ] En la respuesta, `"data"` trae el mismo JSON. `ñandú` puede verse escapado como
      `ñandú`: es correcto. `$HOME` sigue escrito tal cual, sin cambiarse por tu carpeta.

**Prueba C: errores**
- [ ] Una petición con body binario (si tenés alguna: en el detalle dice `[contenido binario...]`):
      el aviso naranja dice `Copiado, pero SIN el body`.

## A3 — Marcar peticiones

**Prueba A: marcar**
- [ ] En Historial, clickeá la **estrella gris** de una fila: se pone **naranja** al instante.
- [ ] El detalle de abajo **no cambia** y la fila **no** se pone azul (la estrella solo marca).
- [ ] Clickeá en otra parte de esa fila: ahora sí se pone azul y se ve el detalle.
- [ ] Clickeá de nuevo la estrella: vuelve a gris. Dejala naranja y marcá 2 filas más.

**Prueba B: convive con el refresco**
- [ ] Navegá algo en el Chrome de mirador para que entren peticiones nuevas.
- [ ] Las estrellas y el azul siguen en **las mismas peticiones** (mirá el número `#`), aunque bajen de lugar.

**Prueba C: filtro**
- [ ] Prendé **Solo marcadas ★**: quedan solo tus 3 filas y el contador dice `3 marcadas (máx. 500)`.
- [ ] Navegá más: las peticiones nuevas **no** aparecen mientras esté prendido.
- [ ] Escribí parte de una URL en "Filtrar": se combina con el interruptor. Borrá el texto.
- [ ] Sacale la estrella a una: desaparece de la lista, y el contador dice `2 marcadas`.
- [ ] Apagá el interruptor: vuelve toda la tabla.

**Prueba D: sobrevive a reiniciar**
- [ ] Cerrá las dos ventanas negras con `Ctrl+C` y abrí `mirador.bat` otra vez.
- [ ] Apretá `F5` y prendé **Solo marcadas ★**: siguen tus marcas.

**Prueba E: que no se haya roto nada**
- [ ] Clickeá el encabezado **★** dos veces: las marcadas quedan arriba.
- [ ] Ordená por `Status`, y filtrá por `post`: funcionan como antes.
- [ ] Mandá algo desde el Repeater: aparece con Origen `repeater`.

---

## B1 — Scope (filtrar por dominio)

> ⚠️ **Desde la Fase 3 el campo de texto "Scope" ya no existe:** se reemplazó por reglas de
> incluir/excluir en la pestaña **Scope**. Lo que tenías escrito se pasó solo a reglas de
> incluir `*.dominio` (así se mantiene que incluya los subdominios). Las pruebas de abajo son
> de la versión vieja: usá las de la **Fase 3**.

**Antes de empezar**
1. Cerrá las dos ventanas negras con `Ctrl+C` y abrí `mirador.bat`.
2. En el panel, apretá `F5`.
3. Junto al filtro tienen que verse el interruptor **Solo scope** y el campo **Scope (ej: ejemplo.com, otro.com)**.

**Prueba A: aviso de scope vacío**
- [ ] Con el campo Scope vacío, prendé **Solo scope**.
- [ ] La tabla queda vacía y al lado dice `Scope vacío: escribí al menos un dominio`.

**Prueba B: filtrar**
- [ ] En el campo Scope escribí `mormon.garden` y esperá medio segundo.
- [ ] Quedan solo las peticiones de ese dominio y sus subdominios (ej: `mu.mormon.garden`).
      No queda ninguna de Google.
- [ ] El contador dice `N peticiones en scope (máx. 500)`.
- [ ] Navegá por ese sitio en el Chrome de mirador: las peticiones nuevas aparecen solas.
- [ ] Navegá por otro sitio (ej: `wikipedia.org`): esas **no** aparecen.

**Prueba C: que no se pierde nada**
- [ ] Apagá **Solo scope**: vuelve toda la tabla, incluida la de `wikipedia.org`.

**Prueba D: varios dominios y formatos**
- [ ] Escribí `mormon.garden, wikipedia.org` y prendé **Solo scope**: se ven los dos.
- [ ] Escribí `*.wikipedia.org`: se ven los de Wikipedia.
- [ ] Pegá `https://es.wikipedia.org/wiki/Hola`: solo se ven los de `es.wikipedia.org`.

**Prueba E: junto con lo demás**
- [ ] Con **Solo scope** prendido, clickeá una fila: se pone azul y se ve el detalle.
- [ ] Clickeá **Copiar como curl**: sale el aviso verde.
- [ ] Ponele estrella a una fila y prendé también **Solo marcadas ★**: queda solo esa,
      y el contador dice `1 marcadas en scope (máx. 500)`. Apagá **Solo marcadas ★**.
- [ ] Mandá esa fila al **Repeater** y apretá **Enviar**: en Historial aparece con Origen `repeater`.
- [ ] Escribí algo en "Filtrar": se suma al scope. Borralo.

**Prueba F: sobrevive a reiniciar**
- [ ] Cerrá las dos ventanas negras con `Ctrl+C`, abrí `mirador.bat` y apretá `F5`.
- [ ] El campo Scope sigue con tu dominio. **Solo scope** arranca apagado: es a propósito.

---

## Borrar historial

> ⚠️ Esto borra de verdad y **no se puede deshacer**. Si querés guardar lo que hay ahora,
> primero hacé un backup con el comando de **Fase 0 → Parte 3** (más abajo).
> Hacé la Prueba C solo cuando quieras vaciar la base. Las pruebas A y B usan filas sueltas.

**Antes de empezar**
1. Cerrá las dos ventanas negras con `Ctrl+C` y abrí `mirador.bat`.
2. En el panel, apretá `F5`.
3. Tiene que verse el botón rojo **Limpiar todo** arriba a la derecha y un **tacho** al final de cada fila.

**Prueba A: borrar una fila, cancelando primero**
- [ ] Anotá el `#` de una fila que no te importe y clickeá su **tacho**.
- [ ] Sale la ventana `¿Borrar la petición #N? No se puede deshacer.` La fila **no** se pone azul.
- [ ] Apretá **Cancelar**: la fila sigue ahí.
- [ ] Clickeá el tacho otra vez y apretá `Esc`: la fila sigue ahí.
- [ ] Clickeá el tacho otra vez y apretá **Borrar**: la fila desaparece y sale el aviso
      verde `Petición #N borrada`.
- [ ] Esperá 3 segundos: **no** vuelve.

**Prueba B: el resaltado y el detalle**
- [ ] Clickeá una fila (queda azul) y borrá **otra** con su tacho: la azul sigue azul y el detalle no cambia.
- [ ] Borrá la fila azul con su tacho: desaparece, el detalle queda vacío y se apagan
      los botones **Enviar al Repeater**, **Enviar al Intruder** y **Copiar como curl**.

**Prueba C: Limpiar todo**
- [ ] Ponele estrella a una fila y clickeá **Limpiar todo**.
- [ ] La ventana dice cuántas se van a borrar y cuántas tienen estrella, por ejemplo
      `Se van a borrar 478 peticiones (1 con estrella)...`
- [ ] Apretá **Cancelar**: no pasa nada.
- [ ] Escribí algo en "Filtrar" y clickeá de nuevo **Limpiar todo** → **Borrar**: se borra
      **todo**, también lo que el filtro ocultaba. Sale el aviso verde `Historial borrado`.
- [ ] Borrá el texto de "Filtrar": la tabla sigue vacía y el contador dice `0 peticiones`.
- [ ] Clickeá **Limpiar todo** otra vez: sale el aviso `El historial ya está vacío`, sin ventana.

**Prueba D: que sigue capturando**
- [ ] Navegá en el Chrome de mirador: entran peticiones nuevas, y su `#` sigue desde el último
      (no vuelve a 1): es a propósito.
- [ ] El campo **Scope** sigue con tu dominio: no se borra.

**Prueba E: borrado de verdad**
- [ ] Cerrá las dos ventanas negras con `Ctrl+C`, abrí `mirador.bat` y apretá `F5`: lo borrado no vuelve.
- [ ] Mirá `datos/mirador.db`: después de Limpiar todo pesa mucho menos que antes.

---

## Interceptar

> **Para volver a navegar normal:** apagá el interruptor **Interceptar**, arriba a la derecha.
> Se ve desde cualquier pestaña, y al apagarlo se sueltan todas las peticiones frenadas.
> Si el panel no responde, cerrá las dos ventanas negras con `Ctrl+C` y abrí `mirador.bat`:
> el motor siempre arranca con Interceptar apagado.

**Antes de empezar**
1. Cerrá las **dos** ventanas negras con `Ctrl+C`. Hay que reiniciar también el motor: sin eso,
   el interruptor no frena nada.
2. Doble clic en **`mirador.bat`**.
3. En el panel `http://127.0.0.1:8081`, apretá **`F5`**.
4. Tiene que verse una pestaña nueva **Intercept**, entre Historial y Repeater, y el
   interruptor **Interceptar** apagado, arriba a la derecha.

**Prueba A: apagado, todo normal**
- [ ] Con el interruptor apagado, navegá a `https://example.com` en el Chrome de mirador: carga normal.
- [ ] La petición aparece en **Historial** con su status, como siempre.

**Prueba B: frenar y Soltar**
- [ ] En el panel, andá a la pestaña **Intercept** y prendé **Interceptar**. El aviso dice
      `Interceptar prendido: la próxima petición va a aparecer acá.`
- [ ] En el Chrome de mirador, entrá a `https://example.org`: la página queda **cargando**.
- [ ] En **Intercept** aparece la cola, la primera fila azul y abajo la petición completa.
      Sobre la pestaña se ve un **numerito rojo** con la cantidad frenada.
- [ ] Puede haber varias: Chrome manda también peticiones suyas, sobre todo de Google.
- [ ] Clickeá la fila de `example.org` y apretá **Soltar** (verde).
- [ ] La fila sale de la cola y la página carga en Chrome. Si pide más cosas, también se frenan:
      soltalas de a una.

**Prueba C: Descartar**
- [ ] Con Interceptar prendido, entrá a `https://example.net`.
- [ ] Clickeá esa fila en la cola y apretá **Descartar** (rojo).
- [ ] Chrome muestra un error de conexión (la página no carga): es lo esperado.
- [ ] En **Historial**, esa fila dice `descartada` en Status.

**Prueba D: cola de varias**
- [ ] Con Interceptar prendido, abrí 3 pestañas en el Chrome de mirador: `https://example.com/1`,
      `https://example.com/2` y `https://example.com/3`.
- [ ] Las 3 aparecen en la cola, con la más vieja arriba, y el numerito sube.
- [ ] Clickeá la del medio: abajo se ve esa. **Soltala**: salen solo esa, las otras siguen frenadas.
- [ ] Al quedar una menos, se elige sola la más vieja que queda.

**Prueba E: apagar suelta todo**
- [ ] Dejá algunas frenadas y apagá **Interceptar**.
- [ ] La cola se vacía, el numerito desaparece y las páginas cargan solas.
- [ ] Navegá: todo pasa normal, sin frenarse.

**Prueba F: frenada en el Historial**
- [ ] Prendé **Interceptar** y entrá a `https://example.org/borrar`.
- [ ] En **Historial**, esa fila dice `frenada` en Status.
- [ ] Borrala con su **tacho** → **Borrar**: sale de la cola, y en Chrome da error: no salió.

**Prueba G: lo que ya andaba**
- [ ] Con Interceptar **apagado**: clickeá una fila (se pone azul), ponele estrella y probá
      **Copiar como curl**, **Solo scope** y el tacho.
- [ ] Con Interceptar **prendido**, mandá algo desde el **Repeater**: sale directo, sin frenarse.

**Prueba H: siempre arranca apagado**
- [ ] Prendé **Interceptar** y cerrá las dos ventanas negras con `Ctrl+C`.
- [ ] Abrí `mirador.bat` y apretá `F5`: el interruptor está **apagado**.

---

## Match & Replace (pestaña Reglas)

> Las reglas actúan en **todos los sitios** que pasan por el proxy. No pongas tokens ni
> cookies en una regla: se mandarían a cualquier sitio donde la regla coincida.
> Al terminar de probar, apagá o borrá las reglas.

**Antes de empezar (obligatorio)**
1. Cerrá las **dos** ventanas negras con `Ctrl+C`. Sin esto, el motor no captura bien (ver el punto 39).
2. Doble clic en **`mirador.bat`**.
3. En el panel `http://127.0.0.1:8081`, apretá **`F5`**.
4. Tiene que verse una pestaña nueva **Reglas**, a la derecha de Intruder.
5. Navegá a `https://example.com` en el Chrome de mirador y confirmá que aparece en **Historial**.

**Prueba A: cambiar el User-Agent (tu ejemplo)**
- [ ] En **Reglas** dejá **Dónde** en `Header`.
- [ ] En **Busca** escribí `User-Agent: .*`
- [ ] En **Reemplaza por** escribí `User-Agent: mirador`
- [ ] Tildá **Regex** y apretá **Agregar**: aparece la regla con su interruptor verde.
- [ ] En el Chrome de mirador, entrá a `https://httpbin.org/headers`.
- [ ] En la página, `"User-Agent"` dice `mirador`.
- [ ] En **Historial**, esa fila dice `proxy (regla)` en Origen.
- [ ] Clickeala: el título dice `modificada por regla`, y abajo se ve `mirador` en el header.

**Prueba B: desactivar sin reiniciar**
- [ ] Apagá el interruptor de la regla y recargá httpbin con `F5` en el Chrome de mirador.
- [ ] Vuelve el User-Agent de Chrome, y esa fila dice solo `proxy`.
- [ ] Prendé el interruptor, recargá: dice `mirador` de nuevo.
- [ ] Borrá la regla con el **tacho** (borra sin preguntar). Recargá: vuelve el de Chrome.

**Prueba C: reemplazar en la URL, sin regex**
- [ ] Agregá una regla: **Dónde** `URL`, **Busca** `/headers`, **Reemplaza por** `/ip`, Regex sin tildar.
- [ ] En el Chrome de mirador, entrá a `https://httpbin.org/headers`.
- [ ] La página muestra tu IP (`"origin"`), no los headers. En Historial, la URL dice `/ip`.
- [ ] Borrá la regla.

**Prueba D: reemplazar en el body**
- [ ] Agregá una regla: **Dónde** `Body`, **Busca** `ana`, **Reemplaza por** `pepe`.
- [ ] En el Chrome de mirador, abrí `https://httpbin.org/forms/post`, escribí `ana` en
      **Customer name** y apretá **Submit order**.
- [ ] En la respuesta, `"custname"` dice `pepe`.
- [ ] Borrá la regla.

**Prueba E: errores de uso**
- [ ] Apretá **Agregar** con **Busca** vacío: aviso `Escribí qué tiene que buscar la regla.`
- [ ] Tildá **Regex**, escribí `(` en **Busca** y **Agregar**: aviso `La regex está mal escrita`.
- [ ] Destildá **Regex** y dejá los campos vacíos.

**Prueba F: junto con Intercept**
- [ ] Agregá de nuevo la regla de User-Agent de la Prueba A y prendé **Interceptar**.
- [ ] Entrá a `https://httpbin.org/headers`: en la pestaña **Intercept**, la petición ya
      muestra el User-Agent cambiado. **Soltala**.
- [ ] Apagá **Interceptar** y borrá la regla.

**Prueba G: sobrevive a reiniciar**
- [ ] Agregá una regla, cerrá las dos ventanas negras con `Ctrl+C` y abrí `mirador.bat`.
- [ ] Apretá `F5` y andá a **Reglas**: la regla sigue, en el mismo estado. Borrala.

**Prueba H: lo que ya andaba**
- [ ] Sin reglas: navegá y mirá que en Historial el Origen dice `proxy`.
- [ ] Probá el Repeater y el Intruder, el resaltado, la estrella, **Copiar como curl** y **Solo scope**.

---

## Fase 0 — Consolidación

Resumen de lo que hice (2/11/2026):
1. **git:** repo propio en la carpeta `mirador`, `.gitignore` nuevo y primer commit.
2. **Servidor objetivo:** carpeta `objetivo/` con un Flask local, su entorno `.venv-objetivo` y 9 tests.
3. **Backup:** comando de PowerShell para copiar la base con fecha (abajo).

No toqué el motor, la interfaz ni `datos/mirador.db`.

### Parte 1 — git

**Qué quedó**
- `git init` en `...\Apps\mirador`, rama `main`.
- `.gitignore` ignora: `.venv-*/` (los tres entornos), `datos/` entera, `backups/`, `*.db`,
  perfiles de navegador (`mirador-chrome/`, `perfiles/`, `perfil-*/`), `.nicegui/` y
  `objetivo/certs/`.
- Primer commit: `Estado inicial de mirador (antes de la Fase 0)`, con el código, `SPEC.md`,
  `PRUEBAS.md`, `README.md`, `mirador.bat` y los requirements.
- Un segundo commit con todo lo de la Fase 0.

**Cómo lo verificás** (PowerShell, parado en `...\Apps\mirador`)
```powershell
git log --oneline
git status
git ls-files | Select-String -SimpleMatch "datos", "venv", "mirador.db"
git check-ignore -v datos/mirador.db .venv-motor .venv-interfaz .venv-objetivo
```
- [ ] `git log` muestra 4 commits (el inicial y tres de la Fase 0).
- [ ] `git status` dice `nothing to commit, working tree clean`.
- [ ] El `Select-String` no muestra **nada** (ni la base ni los entornos están en git).
- [ ] `check-ignore` muestra una línea por cada uno (la regla del `.gitignore` que lo ignora).

### Parte 2 — Servidor objetivo local (Flask)

**Instalación** (ya la hice yo; solo si borrás `.venv-objetivo`):
```powershell
py -m venv .venv-objetivo
.\.venv-objetivo\Scripts\python.exe -m pip install -r objetivo\requirements.txt
```

**Comando para arrancarlo** (una terminal nueva, parado en `...\Apps\mirador`):
```powershell
# HTTP  -> http://127.0.0.1:5000
.\.venv-objetivo\Scripts\python.exe -m objetivo

# HTTPS -> https://127.0.0.1:5443  (otra terminal; certificado autofirmado)
.\.venv-objetivo\Scripts\python.exe -m objetivo --https
```
Para otro puerto: `--puerto 5050`. Se apaga con `Ctrl+C`. Escucha **solo** en `127.0.0.1`.

**Endpoints**
| Ruta | Qué hace |
|---|---|
| `/` | Página con links a todo |
| `/login` | GET: formulario. POST con `usuario=admin` y `clave=admin123` → 200 + cookie `sesion`. Clave mala → 401 |
| `/reflejar?q=hola` | Devuelve en JSON los parámetros de la URL (y el formulario / body si es POST) |
| `/headers` | Devuelve en JSON los headers que llegaron |
| `/cookies` | Setea `visitas` (contador), `preferencia`, `rastreo` + una por cada parámetro (`/cookies?color=rojo`). Muestra las recibidas |
| `/salir` | Borra la cookie `sesion` y redirige a `/login` |

**Prueba A: tests automáticos (sin red)**
```powershell
.\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo -v
```
- [ ] `Ran 9 tests` y `OK`.

**Prueba B: directo, sin mirador** (con el objetivo HTTP y el HTTPS prendidos)
```powershell
curl.exe "http://127.0.0.1:5000/reflejar?q=hola&pagina=1"
curl.exe -H "X-Prueba: mirador" "http://127.0.0.1:5000/headers"
curl.exe -i -d "usuario=admin&clave=admin123" "http://127.0.0.1:5000/login"
curl.exe -i "http://127.0.0.1:5000/cookies?color=rojo"
curl.exe -k "https://127.0.0.1:5443/headers"
```
- [ ] `/reflejar` devuelve `"q":["hola"]`.
- [ ] `/headers` devuelve `"X-Prueba":"mirador"`.
- [ ] El login trae `Set-Cookie: sesion=sesion-de-prueba-123; HttpOnly; ...`.
- [ ] `/cookies` trae 4 líneas `Set-Cookie` (visitas, preferencia, rastreo, color).
- [ ] El HTTPS responde (el `-k` es por el certificado autofirmado).

**Prueba C: por mirador, HTTP** (con `mirador.bat` corriendo y el objetivo HTTP prendido)
```powershell
curl.exe -x http://127.0.0.1:8080 "http://127.0.0.1:5000/reflejar?q=desde-mirador"
curl.exe -x http://127.0.0.1:8080 -d "usuario=admin&clave=admin123" "http://127.0.0.1:5000/login"
```
- [ ] Las dos aparecen en el **Historial** en ~1 segundo, con Origen `proxy`.
- [ ] Mandá la del login al **Repeater**, cambiá la clave por `mal` → `Status 401`.

**Antes de las Pruebas D a G (obligatorio, una vez):**
1. Arrancá el objetivo HTTPS (`... -m objetivo --https`) **antes** que el motor: así se crea
   `objetivo\certs\cert.pem`. Si ya existía de antes de la Fase 0 cerrada, borrá la carpeta
   `objetivo\certs` para que se cree uno nuevo con `CA:FALSE`.
2. Cerrá las dos ventanas negras con `Ctrl+C` y abrí `mirador.bat`.
3. En la ventana `mirador-motor` tiene que decir
   `Confío en el certificado del objetivo local (...\objetivo\certs\cert.pem)`.
4. **Cerrá todas las ventanas del Chrome de mirador** antes de abrir `mirador.bat`: si ya hay
   uno abierto con ese perfil, Chrome ignora el flag nuevo.

**Prueba D: por mirador, HTTPS con curl**
```powershell
curl.exe -k -x http://127.0.0.1:8080 "https://127.0.0.1:5443/headers"
```
- [ ] Devuelve el JSON con los headers (antes daba `502 Bad Gateway`).

**Prueba E: el ✅ de la Fase 0, desde el navegador**
- [ ] En el Chrome de mirador, entrá a `https://127.0.0.1:5443/login`.
- [ ] La página carga **sin** aviso de certificado (Chrome ve el certificado de mitmproxy,
      que ya está instalado en Windows).
- [ ] En el **Historial** aparece la fila con Origen `proxy` en ~1 segundo.
- [ ] Logueate con `admin` / `admin123`: aparece el `POST` y en su respuesta, `Set-Cookie: sesion=...`.

**Prueba F: los demás sitios se siguen verificando**
```powershell
curl.exe -k -o NUL -w "%{http_code}`n" -x http://127.0.0.1:8080 "https://example.com/"
curl.exe -k -o NUL -w "%{http_code}`n" -x http://127.0.0.1:8080 "https://self-signed.badssl.com/"
curl.exe -k -o NUL -w "%{http_code}`n" -x http://127.0.0.1:8080 "https://expired.badssl.com/"
```
- [ ] `200`, `502`, `502`. Si los de badssl dan `200`, el motor dejó de verificar: avisame.
      (Estos tocan internet y quedan en el Historial.)

**Prueba G: lo que ya andaba**
- [ ] Navegá a `https://example.com` en el Chrome de mirador: aparece en el Historial, como siempre.
- [ ] Interceptar, Reglas, Repeater: una prueba rápida de cada uno.

### Parte 3 — Backup de la base

**Antes de cada "Limpiar todo"**, en PowerShell parado en `...\Apps\mirador`:
```powershell
New-Item -ItemType Directory -Force C:\mirador-backups | Out-Null; $destino = "C:\mirador-backups\mirador-$(Get-Date -Format 'yyyy-MM-dd_HH-mm-ss').db"; .\.venv-interfaz\Scripts\python.exe -c "import sqlite3,sys; o=sqlite3.connect('datos/mirador.db'); d=sqlite3.connect(sys.argv[1]); o.backup(d); d.close(); o.close(); print('Backup listo:', sys.argv[1])" $destino
```
Por qué así y no un `Copy-Item`:
- Usa la copia oficial de SQLite: incluye lo que está en `mirador.db-wal`, que un
  `Copy-Item` del `.db` solo se perdería. Anda **aunque mirador esté prendido**.
- Va a `C:\mirador-backups`, **fuera de OneDrive**, para no subir cookies y tokens a la nube
  (ver Duda 22). Si preferís otra carpeta, cambiá las dos veces que dice `C:\mirador-backups`.
- Una sola línea: se pega entera.

**Cómo lo verificás**
```powershell
Get-ChildItem C:\mirador-backups
.\.venv-interfaz\Scripts\python.exe -c "import sqlite3,sys; print('peticiones en el backup:', sqlite3.connect(sys.argv[1]).execute('select count(*) from peticiones').fetchone()[0])" $destino
```
- [ ] Aparece un archivo `mirador-AAAA-MM-DD_HH-MM-SS.db`.
- [ ] La cantidad de peticiones coincide con el contador del Historial (sin filtros).
      Yo lo probé con tu base real hacia una carpeta temporal: 132 y 132. Borré esa copia.

**Para restaurar un backup:** cerrá las dos ventanas negras, y en PowerShell:
```powershell
Copy-Item C:\mirador-backups\mirador-AAAA-MM-DD_HH-MM-SS.db datos\mirador.db -Force
Remove-Item datos\mirador.db-wal, datos\mirador.db-shm -ErrorAction SilentlyContinue
```
(Esto **reemplaza** la base actual. No lo probé.)

### Dudas de la Fase 0

- **F0-1. RESUELTO: el motor confía SOLO en el certificado del objetivo.** Decisión: nada de
  `ssl_insecure` global. Cómo quedó:
  - `mirador/motor/__main__.py`, al arrancar, arma `datos/confianza-motor.pem` = la lista de
    siempre de mitmproxy (`certifi`) + `objetivo/certs/cert.pem`, y se la pasa con
    `--set ssl_verify_upstream_trusted_ca=...`. `addon.py` no se tocó.
  - El certificado del objetivo ahora tiene `CA:FALSE` y no puede firmar otros. Lo probé:
    un certificado firmado con la clave del objetivo da `502`.
  - Si `objetivo/certs/cert.pem` no existe, el motor arranca exactamente como antes.
  - Si el objetivo crea un certificado nuevo (porque borraste `objetivo/certs`), **reiniciá el motor**.
  - Ojo: la clave del objetivo (`objetivo/certs/clave.pem`) vive en OneDrive (git la ignora).
    Con `CA:FALSE`, aunque alguien la tenga, solo podría hacerse pasar por `127.0.0.1` / `localhost`.
- **F0-2. RESUELTO para Chrome:** `mirador.bat` ahora abre Chrome con
  `--proxy-bypass-list="<-loopback>"`. Probado con Chrome real sin ventana: **sin** el flag, la
  petición al objetivo no pasó por mirador; **con** el flag, sí.
  - **Firefox no está instalado** en esta máquina (no hay perfiles), así que no apliqué nada. Si
    lo instalás: en el perfil `mirador`, `about:config` → `network.proxy.allow_hijacking_localhost` = `true`.
- **F0-3. El SPEC dice Firefox, pero `mirador.bat` abre Chrome** (`C:\mirador-chrome`). Sigue así.
- **F0-4. RESUELTO:** agregué `mirador/` al `.gitignore` de `Apps`
  (`git -C .. check-ignore -v mirador/SPEC.md` lo confirma). **No commiteé en el repo de Apps:**
  ese cambio queda pendiente ahí (`git -C .. status` muestra `M .gitignore`).
- **F0-5. Sigue en OneDrive.** El SPEC recomienda moverlo afuera y no me lo pediste, así que no
  lo moví. OneDrive con una carpeta `.git` adentro a veces da conflictos de sincronización.
- **F0-6. (Decidido: se deja así.) El backup "toca" el archivo de la base.** Al cerrar la conexión, SQLite pasa el
  contenido de `mirador.db-wal` adentro de `mirador.db` y borra el `-wal` y el `-shm`.
  Es su funcionamiento normal (también lo hace el motor al cerrarse); no se pierde nada:
  mismas 132 peticiones. Pero la fecha de modificación de `mirador.db` cambia.
- **F0-7. Las claves del objetivo son fijas** (`admin` / `admin123`, cookie `sesion-de-prueba-123`).
  Es a propósito, para reconocerlas fácil en el Historial. Solo escucha en `127.0.0.1`.
- **F0-8. `/reflejar` devuelve JSON, no HTML,** así que no sirve para practicar XSS reflejado.
  Si lo querés, es otro endpoint.
- **F0-9. Flask de desarrollo:** en la ventana del objetivo sale el aviso
  `WARNING: This is a development server`. Es normal para pruebas locales.
- **F0-10. La prueba del ✅ dejó 14 filas en tu base (#681 a #694).** Para probar usé el motor
  real. La del objetivo es la **#693** (`https://127.0.0.1:5443/headers?con-flag`, 200). Las
  otras 13 son ruido de Chrome (Google, actualizaciones), de perfiles temporales **sin** tus
  cookies. No las borré; si molestan, con el tacho.
- **F0-11. "En < 1 s":** la #693 quedó completa (con status 200) en la base a menos de 0,56 s de
  la petición, y la vi en el panel del Historial. La pantalla se refresca cada ~1 s, así que en
  el peor caso verla tarda un poco más de 1 s. No medí eso con más precisión.
- **F0-12. Si ya tenías el Chrome de mirador abierto** al arrancar `mirador.bat`, el flag nuevo
  no aplica hasta cerrarlo del todo.

### Resultado del ✅ de la Fase 0

**VERDE** (2/11/2026): con el motor real, Chrome real sin ventana con los flags de
`mirador.bat` y el objetivo por HTTPS, `https://127.0.0.1:5443/headers` cargó bien, quedó en la
base con status 200 en menos de 1 s y apareció en el panel del Historial. Que example.com siga en
200 y los sitios con certificado roto en 502 lo probé con la misma lista de confianza en un
mitmproxy aparte, no con el motor real: eso es tu Prueba F. Falta tu Prueba E con el Chrome
de mirador de verdad (con ventana).

---

## Fase 1 — Match & Replace (verificación)

**Qué hice:** Match & Replace **ya estaba hecho** (pestaña **Reglas**, sección "Match & Replace"
de arriba). El SPEC dice que en ese caso la Fase 1 es solo verificar, y que no se
reconstruye lo que anda. Por eso **no cambié el motor ni la interfaz**. Sumé:
- `tests/test_reglas.py`: 15 tests automáticos de `mirador/motor/reglas.py`, sin red ni base.
- Una prueba de punta a punta contra el objetivo local, con el **motor real** (el mismo
  `addon.py`) pero sobre una **base temporal**: tu `datos/mirador.db` no se tocó
  (verifiqué su fecha de modificación antes y después).

**Prueba A: tests automáticos**
```powershell
.\.venv-motor\Scripts\python.exe -m unittest tests.test_reglas -v
```
- [ ] `Ran 15 tests` y `OK`. Las dos líneas `!!! regla #1 salteada` son a propósito
      (prueban que una regla rota no frena nada).

**Antes de las Pruebas B a E**
1. Terminal aparte: `.\.venv-objetivo\Scripts\python.exe -m objetivo --https`
2. Cerrá las dos ventanas negras y todas las del Chrome de mirador, y abrí `mirador.bat`.
3. En el panel `http://127.0.0.1:8081`, `F5`.

**Prueba B: cambiar el User-Agent (el ✅ de la Fase 1)**
- [ ] En el Chrome de mirador, entrá a `https://127.0.0.1:5443/headers`: `"User-Agent"` es el de Chrome.
- [ ] En **Reglas**: **Dónde** `Header`, **Busca** `User-Agent: .*`, **Reemplaza por**
      `User-Agent: mirador`, tildá **Regex** y **Agregar**.
- [ ] Recargá `https://127.0.0.1:5443/headers` (`F5`): `"User-Agent": "mirador"`.
- [ ] En **Historial**, esa fila dice Origen `proxy (regla)`.
- [ ] O con curl, sin navegador:
  ```powershell
  curl.exe -k -x http://127.0.0.1:8080 "https://127.0.0.1:5443/headers"
  ```
  → `"User-Agent":"mirador"`.

**Prueba C: interruptor**
- [ ] Apagá el interruptor de la regla y repetí: vuelve el User-Agent original y Origen `proxy`.
- [ ] Prendelo: vuelve `mirador`.

**Prueba D: sobrevive a reiniciar**
- [ ] Dejá la regla prendida, cerrá las dos ventanas negras con `Ctrl+C` y abrí `mirador.bat`.
- [ ] `F5` en el panel: la regla sigue en **Reglas**, prendida, y `/headers` sigue recibiendo `mirador`.

**Prueba E: body y URL contra el objetivo**
- [ ] Regla **Body**, busca `ana`, reemplaza `pepe`. En `https://127.0.0.1:5443/login` escribí
      usuario `ana`, cualquier clave, **Entrar**: sale "Usuario o clave incorrectos" y el
      campo Usuario vuelve con `pepe`.
- [ ] Borrá esa regla. Regla **URL**, busca `/headers`, reemplaza `/reflejar`, sin Regex.
      Entrá a `https://127.0.0.1:5443/headers?q=hola`: la respuesta es la de `/reflejar` con `"q":["hola"]`.
- [ ] **Al terminar, borrá todas las reglas:** actúan en todos los sitios (Duda 40).

**Lo que probé yo, con el motor real y una base temporal (17 de 17 OK):**
- Sin reglas: llega el User-Agent original y se guarda como `proxy`, no modificada.
- Regla de header → `/headers` recibe `mirador`. La base guarda el header nuevo, `modificada=1`
  y la respuesta 200.
- Apagar → vuelve el original. Prender → `mirador` otra vez. Sin reiniciar.
- Regla de URL (`/headers` → `/reflejar`) y de body (`ana` → `pepe` en un formulario POST).
- Con **Intercept**: la petición frenada ya tiene el User-Agent cambiado; al soltarla llega con `mirador`.
- Reinicio del motor: las 2 reglas siguen (una prendida, una apagada), la prendida actúa, la
  apagada no, e Interceptar arranca apagado.
- La captura HTTP normal sigue andando.
- La pestaña **Reglas** muestra las reglas guardadas, y el Historial muestra `proxy (regla)`
  (pantalla leída sin ventana; **los clicks no los probé**: son tus Pruebas B a E).

**Dudas de la Fase 1**
- **F1-1.** Los scripts de la prueba de punta a punta quedaron fuera del repo, porque cambian
  la ruta de la base de forma improvisada. Si querés que queden como herramienta, se pueden
  ordenar en `tests/`.
- **F1-2.** No toqué scope, A1/A2/A3 ni borrar. Como no cambié código de la app, no debería haber
  efecto, pero esas pruebas no las repetí.
- **F1-3.** Las limitaciones conocidas de las reglas siguen como estaban (Dudas 40 a 51): no
  respetan el scope, no agregan headers nuevos, solo cambian peticiones, etc.

---

## Fase 2 — Intercept: editar

**Qué cambió**
- **Pestaña Intercept:** la caja de la petición frenada ahora es **editable** (método, URL,
  headers y body) y hay un botón **Restaurar** que vuelve al texto original.
  - **Soltar** sin cambios funciona igual que antes.
  - **Soltar** con cambios guarda tu versión en la base y la petición sale así.
- **Motor** (`addon.py`, solo al soltar + archivo nuevo `mirador/motor/edicion.py`): si la
  petición tiene cambios, se los aplica antes de dejarla salir. Si no puede aplicarlos, **no
  la envía** (ni la original) y avisa en la ventana del motor.
- **Base:** columna nueva `editada`, que se agrega sola. No se borra nada.
- **Historial:** Origen `proxy (editada)`, o `proxy (regla, editada)` si además actuó una regla.
  El detalle dice `editada en Intercept`.

**Antes de probar (obligatorio)**
1. Cerrá las **dos** ventanas negras con `Ctrl+C` y todas las del Chrome de mirador. Hay que
   reiniciar los dos: cambió código del motor y de la interfaz (Duda 39).
2. Terminal aparte: `.\.venv-objetivo\Scripts\python.exe -m objetivo --https`
3. Doble clic en `mirador.bat` y `F5` en el panel.
4. En **Intercept**, al lado de Soltar y Descartar tiene que estar **Restaurar**.

**Prueba A: tests automáticos**
```powershell
.\.venv-motor\Scripts\python.exe -m unittest tests.test_edicion_motor tests.test_reglas
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_edicion_interfaz
```
- [ ] `Ran 26 tests ... OK` y `Ran 8 tests ... OK`.

**Prueba B: el ✅ — cambiar un header**
- [ ] Prendé **Interceptar**. En el Chrome de mirador entrá a `https://127.0.0.1:5443/headers`.
- [ ] En **Intercept**, clickeá esa fila (puede haber ruido de Google: soltalo).
- [ ] En la caja, cambiá la línea `User-Agent: ...` por `User-Agent: editado` y apretá **Soltar**.
- [ ] Sale el aviso verde `Soltada con tus cambios` y en Chrome la página muestra `"User-Agent": "editado"`.
- [ ] En **Historial**, la fila dice Origen `proxy (editada)` y su detalle muestra `User-Agent: editado`.
- [ ] Apagá **Interceptar**.

**Prueba C: método, URL y body**
- [ ] Con Interceptar prendido, en otra terminal:
  ```powershell
  curl.exe -k -x http://127.0.0.1:8080 "https://127.0.0.1:5443/headers"
  ```
- [ ] En la caja dejala así (la primera línea, un header nuevo y el body después de una línea vacía):
  ```
  POST https://127.0.0.1:5443/reflejar?x=1
  Host: 127.0.0.1:5443
  User-Agent: curl/8.21.0
  Accept: */*
  Content-Type: application/x-www-form-urlencoded

  usuario=pepe&clave=123
  ```
- [ ] **Soltar**: curl muestra `"metodo":"POST"`, `"parametros":{"x":["1"]}` y `"formulario"` con `pepe`.

**Prueba D: lo que ya andaba**
- [ ] **Soltar** sin tocar nada: sale igual que antes y el Origen dice solo `proxy`.
- [ ] Editá algo y apretá **Restaurar**: vuelve el texto original. **Soltar** → Origen `proxy`.
- [ ] **Descartar**, el tacho y apagar el interruptor: igual que en la sección "Interceptar".
- [ ] Escribí `GET sin-http` en la primera línea y **Soltar**: aviso rojo `No la solté: ...` y la
      petición sigue frenada.
- [ ] Con una regla de User-Agent prendida (Fase 1), la frenada ya muestra el User-Agent de la
      regla. Si editás otro header y soltás, salen los dos cambios y el Origen dice `proxy (regla, editada)`.

**Lo que probé yo** (motor real, base temporal; tu `datos/mirador.db` no se tocó):
- Punta a punta contra el objetivo, **12 de 12 OK**:
  - Header editado llega a `/headers`, y la base guarda lo enviado con `editada=1` y status 200.
  - Método + URL + headers + body juntos (GET `/headers` → POST `/reflejar`, con `ñ`). El
    Content-Length se corrigió solo.
  - Soltar sin editar y Descartar: igual que antes.
  - Una edición imposible de aplicar **no se envía** y queda `descartada`.
  - Header `Host` editado a mano (inyección de Host): llega tal cual, y la base guarda el destino real.
  - Regla + edición juntas. Con Chrome real, el header editado llegó.
  - Apagar el interruptor suelta la original. Soltar con cambios cuando ya no estaba frenada: no
    cambia nada y avisa.
- **HTTP/2** de punta a punta con Chrome real contra `httpbin.org` (una petición por internet,
  porque el objetivo solo habla HTTP/1.1): el header editado y uno agregado llegaron.
- Repetí la prueba de punta a punta de Match & Replace de la Fase 1: sigue 17 de 17.
- 34 tests automáticos en verde.
- La interfaz arranca sin errores sobre una base con filas editadas, y el Historial muestra
  `proxy (editada)` y `proxy (regla, editada)`. **Los clicks en la pestaña Intercept no los
  probé:** son tus Pruebas B a D.

**Dudas de la Fase 2**
- **F2-1. Se guarda solo la versión editada**, no la original (igual que las reglas, Duda 41).
  Si necesitás el original como evidencia, mandala al Repeater antes de editarla.
- **F2-2. Si cambiás el sitio en la URL, cambiá también la línea `Host`.** El `Host` que escribís
  es el que sale. Es a propósito, para poder probar inyección de Host; si queda el viejo, el
  servidor nuevo puede rechazarla.
- **F2-3. Bodies con `\r\n`** (ej: subir archivos, multipart): si editás el body, los saltos de
  línea salen como `\n` y el servidor puede rechazarlo. Si no tocás el body, sale exacto. (Al
  Repeater le pasa lo mismo.)
- **F2-4. Body binario o muy grande:** si no lo tocás, sale entero con sus bytes originales. Si lo
  editás, se reemplaza por el texto de la caja.
- **F2-5. Content-Length:** si cambiás el body, se recalcula solo. Si no lo cambiás, sale el que
  escribiste en la caja: tocarlo a mano puede romper la petición. Lo mismo si sacás
  `Content-Encoding` sin cambiar el body.
- **F2-6. Apagar Interceptar suelta todo como venía:** las ediciones sin Soltar se pierden.
  Si después apretás Soltar, sale el aviso `Ya no estaba frenada`.
- **F2-7. Solo peticiones,** no respuestas (no estaba pedido).
- **F2-8. Las líneas de header sin `:` se ignoran,** y a los valores se les sacan los espacios
  de los costados (mismo lector que el Repeater).
- **F2-9. La URL que se ve al frenar sale de mitmproxy usando el header `Host`** (así era desde
  antes). Si un cliente manda un `Host` distinto del sitio real, la URL de la caja muestra el
  del header. No lo cambié porque es la captura, que no había que tocar.
- **F2-10. HTTP/2 lo probé contra internet** (`httpbin.org`, una sola petición), porque el
  objetivo local no habla HTTP/2.

---

## Fase 3 — Scope incluir/excluir + Sitemap

**Qué cambió** (solo interfaz; el motor no se tocó)
- **Pestaña Scope (nueva):** reglas de **Incluir** y **Excluir**, con interruptor y tacho,
  guardadas en la base. Abajo hay un **probador**: pegás una URL y dice si está en scope y por qué.
- **Cómo se escriben** (igual que en HackerOne y en tu asistente de bug bounty):
  - `ejemplo.com` es **solo ese host**, sin subdominios (antes, en B1, sí los incluía).
  - `*.ejemplo.com` es ejemplo.com **y** todos sus subdominios.
  - `api.ejemplo.com/v2` es ese host, solo las rutas `/v2...`. Con esquema o puerto:
    `https://ejemplo.com:8443`.
  - `/static` es esa ruta en **cualquier** host (para excluir).
  - **Excluir siempre gana.** Sin reglas de incluir, nada está en scope.
- **Historial:** el campo de texto "Scope" se fue. En su lugar dice `Scope: N incluir · M excluir`,
  y **Solo scope** usa las reglas nuevas.
- **Migración:** al arrancar, tu campo viejo (si tenía dominios) pasa una sola vez a reglas
  `*.dominio`. La pestaña Scope lo cuenta en azul.
- **Pestaña Sitemap (nueva):** árbol sitio → rutas, con cuántas peticiones hay en cada rama.
  - Su **Solo scope** es el **mismo** interruptor del Historial: prenderlo en uno lo prende en el otro.
  - Al elegir un nodo se ven las peticiones de esa rama. Clickeando una, se abre en el Historial.
  - **Expandir todo / Contraer todo.**

**Antes de probar:** cerrá la ventana negra `mirador-interfaz` y abrí `mirador.bat` (el motor no
cambió, pero el .bat abre los dos). Prendé el objetivo HTTP y HTTPS:
```powershell
.\.venv-objetivo\Scripts\python.exe -m objetivo
.\.venv-objetivo\Scripts\python.exe -m objetivo --https
```
y generá tráfico:
```powershell
foreach ($u in "http://127.0.0.1:5000/login","http://127.0.0.1:5000/static/app.js","https://127.0.0.1:5443/headers","https://localhost:5443/cookies") { curl.exe -s -k -o NUL -x http://127.0.0.1:8080 $u }
```

**Prueba A: tests automáticos**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope -v
```
- [ ] `Ran 17 tests` y `OK`.

**Prueba B: migración**
- [ ] Si en B1 tenías dominios escritos: en **Scope** aparecen como `*.dominio` y arriba, en azul,
      `Tu campo Scope de antes se pasó a reglas de incluir: ...`.

**Prueba C: incluir y excluir (el ✅)**
- [ ] En **Scope**: Tipo `Incluir`, patrón `127.0.0.1`, **Agregar** (o Enter).
- [ ] Tipo `Excluir`, patrón `/static`, **Agregar**.
- [ ] Patrón `a.*.com` → aviso `No entiendo ese patrón`.
- [ ] Probador: `https://127.0.0.1:5443/static/x.css` → `FUERA de scope: la excluye: /static`.
- [ ] Probador: `http://127.0.0.1:5000/login` → `EN scope: la incluye: 127.0.0.1`.
- [ ] Apagá el interruptor de `/static`: el probador pasa a `EN scope`. Prendelo de nuevo.
- [ ] En **Historial**, prendé **Solo scope**: está `/login` y no hay ninguna `/static`.
      Arriba dice `Scope: 1 incluir · 1 excluir` (más lo migrado).

**Prueba D: Sitemap**
- [ ] En **Sitemap**, **Solo scope** ya está prendido (es el mismo).
- [ ] **Expandir todo**: está `http://127.0.0.1:5000` con `login`, y no aparece `static`.
- [ ] Clickeá `login`: a la derecha aparecen sus peticiones. Clickeá una: salta al **Historial**
      con su detalle abierto.
- [ ] Apagá **Solo scope** en el Sitemap: aparece `static`, y en el Historial también se apagó.
- [ ] Navegá algo nuevo: en ~2 segundos el árbol suma la ruta, sin cerrar lo que tenías abierto.

**Prueba E: sobrevive a reiniciar**
- [ ] Cerrá la ventana `mirador-interfaz`, abrí `mirador.bat`: las reglas siguen, y la migración
      **no** se repite (no se duplican).

**Lo que probé yo** (interfaz real con Chrome sin ventana y clicks reales, tráfico real del
objetivo por el motor, todo sobre una **base temporal**):
- **26 de 26** en pantalla: migración, Solo scope con lo migrado, agregar incluir/excluir (con
  botón y con Enter), patrón inválido, probador (3 casos), apagar/prender una regla, Historial
  filtrado, Sitemap compartiendo Solo scope, árbol correcto con y sin scope, nodo → tabla →
  detalle en Historial.
- Reinicio: las reglas siguen y no se duplican (2 de 2).
- 17 tests nuevos. Todos los anteriores siguen en verde (26 motor, 8 interfaz, 9 objetivo).
- Encontré y corregí un error en el camino: el aviso de migración se perdía si salía mientras
  se armaba la página. Ahora la migración corre al arrancar y la pestaña Scope lo cuenta.

**Dudas de la Fase 3**
- **F3-1. Cambió el significado de `ejemplo.com`:** en B1 incluía los subdominios; ahora es solo
  ese host, como en HackerOne. Lo que tenías se migró a `*.ejemplo.com` para no perder nada.
- **F3-2. `*.ejemplo.com` incluye también `ejemplo.com`.** En HackerOne no siempre es así. Si el
  programa no permite el dominio principal, agregá una regla de excluir `ejemplo.com` (excluye
  solo ese host exacto; los subdominios siguen incluidos).
- **F3-3. No hay regex** ni comodines en el medio (`a.*.com`) ni por extensión (`*.js`). Para
  excluir estáticos, usá rutas (`/static`, `/assets`).
- **F3-4. El scope sigue sin limitar el motor:** guarda todo. Filtra lo que ves y, desde la
  Fase 6, avisa al enviar.
- **F3-5. Sitemap con bases enormes:** lee todas las URLs cada 2 segundos (sin bodies). Con tus
  ~700 filas es instantáneo; con decenas de miles, no lo medí.
- **F3-6. El Sitemap no separa por parámetros:** `/users?id=1` y `/users?id=2` son el mismo nodo
  `users (2)`. Las dos aparecen en la tabla de la derecha.
- **F3-7. Clickear una fila del Sitemap abre el detalle,** pero si el Historial tiene un filtro que
  la oculta, no se ve resaltada en la tabla (el detalle sí aparece).

---

## Fase 4 — Decoder / Comparer

**Qué cambió** (solo interfaz)
- **Pestaña Decoder (nueva):**
  - Entrada, Tipo (`Base64`, `URL`, `Hex`, `JWT`), **Decodificar** / **Codificar** y Resultado.
  - **Usar como entrada** pasa el resultado a la entrada, para encadenar pasos.
  - Base64 acepta también la variante URL-safe (`-` y `_`) y sin los `=` del final.
  - Hex acepta `68 6f`, `0x68`, `68:6f` y `\x68`.
  - Lo que no es texto UTF-8 se muestra como `\xNN`.
- **JWT:**
  - Decodificar muestra el header y el payload como JSON legible, la firma, y una línea con
    `alg` y las fechas (`emitido`, `vence`, y si está `VENCIDO`).
  - Codificar arma el token desde ese mismo formato, y la firma sale según el caso:
    - con **Clave** → la firma con HS256/384/512, según el `alg` del header;
    - con `"alg": "none"` → sin firma;
    - sin clave → **mantiene la firma original** (sirve para probar si el servidor la verifica).
- **Pestaña Comparer (nueva):**
  - Dos lados, A y B. Cada uno se carga por **#** del Historial (petición o respuesta), o
    pegando texto.
  - **Comparar** muestra las dos columnas, con los números de línea y los cambios marcados:
    - líneas borradas en rojo, agregadas en verde y cambiadas en amarillo;
    - adentro de una línea cambiada, los caracteres distintos.
  - **Intercambiar A y B.**
- **Historial:** en el detalle hay un botón **Comparer** con 4 opciones (Petición/Respuesta como A/B).
  Carga ese lado y salta a la pestaña.

**Antes de probar:** cerrá la ventana `mirador-interfaz` y abrí `mirador.bat`.

**Prueba A: tests automáticos**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_decoder_comparer -v
```
- [ ] `Ran 16 tests` y `OK`. (El JWT de jwt.io con su clave da exactamente el mismo token.)

**Prueba B: Decoder**
- [ ] Entrada `ñandú & <script>`, Tipo `Base64`, **Codificar** → `w7FhbmTDuiAmIDxzY3JpcHQ+`.
- [ ] **Usar como entrada** y **Decodificar** → vuelve `ñandú & <script>`.
- [ ] Tipo `URL`, entrada `a b/c&d`, **Codificar** → `a%20b%2Fc%26d`.
- [ ] Tipo `Hex`, entrada `zz`, **Decodificar** → `Error: No es hex válido...` en rojo.
- [ ] Tipo `JWT` (aparece el campo **Clave**). Pegá el ejemplo de jwt.io:
  ```
  eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c
  ```
  **Decodificar**: se ve `"name": "John Doe"` y abajo `alg: HS256 · emitido: 2018-01-...`.
- [ ] **Usar como entrada**, Clave `your-256-bit-secret`, **Codificar** → el mismo token de arriba.
- [ ] Cambiá `John Doe` por `admin`, borrá la clave y **Codificar**: el token nuevo termina con
      la firma vieja (`...SflKxw...`).
- [ ] Cambiá `"HS256"` por `"none"` y **Codificar**: el token termina en `.` (sin firma).

**Prueba C: Comparer**
- [ ] En **Historial**, clickeá una respuesta de `GET http://127.0.0.1:5000/login` (el formulario)
      → **Comparer** → `Respuesta como A`: salta a Comparer con A cargado y `# de A` lleno.
- [ ] Volvé, clickeá la del `POST .../login` con usuario correcto → **Comparer** → `Respuesta como B`.
- [ ] **Comparar**: arriba dice `N líneas distintas...` y abajo se ven las dos columnas: el
      `Set-Cookie: sesion=...` solo en B (verde), y las letras distintas marcadas.
- [ ] Escribí un número en `# de A`, Qué `Respuesta`, **Cargar**: A cambia a esa respuesta.
- [ ] **Intercambiar A y B**: se dan vuelta. Pegá lo mismo en los dos y **Comparar** → `Son iguales.`

**Lo que probé yo** (interfaz real con Chrome sin ventana y clicks reales, base temporal con
tráfico real del objetivo):
- **18 de 18** en pantalla: Base64 ida y vuelta (con ñ y `<script>`), URL, error de Hex, JWT
  (decodificar, info, firmar = jwt.io, mantener firma), Comparer desde el Historial (A y B),
  resaltado (marcas rojas y verdes, líneas iguales), el `Set-Cookie` nuevo, el HTML de la
  respuesta mostrado como texto, cargar por #, intercambiar e iguales.
- 16 tests nuevos (incluye que el Comparer escape HTML: un `<script>` en una respuesta no se ejecuta).

**Dudas de la Fase 4**
- **F4-1. URL decode deja el `+` como `+`** (no lo pasa a espacio). Así es en las URLs; en un
  formulario el `+` es espacio. Si lo necesitás, es otra opción.
- **F4-2. URL encode codifica todo** lo que no es letra, número o `-_.~` (también `/`, `?`, `=`).
  Burp tiene variantes ("solo caracteres clave"); acá hay una sola.
- **F4-3. Bytes que no son texto** (ej: Base64 de una imagen) se muestran como `\xNN`. Si volvés a
  codificar ese texto, no da los mismos bytes: el `\xNN` se toma como 4 letras.
- **F4-4. JWT: solo firmo HS256/384/512.** Para RS256/ES256 hace falta la clave privada; no lo hice.
  Tampoco verifico la firma de un token (decodificar no dice si es válida).
- **F4-5. Al re-codificar un JWT el JSON sale compacto** (sin espacios). Si el original tenía
  espacios u otro orden de campos, el token cambia aunque el contenido sea el mismo.
- **F4-6. Comparer: máximo 5000 líneas por lado** (avisa si recorta). Compara por líneas: una
  respuesta minificada en una sola línea larga se marca como "una línea cambiada", con los
  caracteres distintos resaltados adentro.
- **F4-7. No hay "Enviar al Decoder"** desde el Historial: hay que copiar y pegar. No estaba pedido.

---

## Fase 5 — Intruder completo (Intruder con varias posiciones y 4 modos)

**Qué cambió** (solo interfaz; la combinatoria está en `mirador/interfaz/intruder.py`)
- **Varias posiciones:** marcá más de una con el botón **Marcar parámetro** (se suman) o a mano
  con `§valor§`. Un contador muestra cuántas posiciones hay. **Limpiar marcas** las saca todas.
- **Modos de ataque** (selector **Modo**, con una ayuda al lado):
  - **Sniper:** una lista; prueba cada valor en **una** posición por vez (las otras quedan con
    su valor original). Total = posiciones × valores.
  - **Battering ram:** una lista; el **mismo** valor en todas las posiciones a la vez.
  - **Pitchfork:** una lista por posición; avanzan **en paralelo** (1º con 1º, 2º con 2º...).
    Total = la lista más corta.
  - **Cluster bomb:** una lista por posición; **todas** las combinaciones. Total = producto.
  - En Pitchfork y Cluster con 2+ posiciones aparece una segunda caja de valores.
- **Límite de velocidad:** campo **Máx. por segundo** (0 = sin límite).
- **Tabla de resultados:** columna nueva **Dónde** (pos 1, pos 2, todas, en paralelo,
  combinación). La fila 0 sigue siendo la original.
- Tope de **10.000 envíos** por tanda (un cluster bomb grande avisa y no arranca).

**Antes de probar:** cerrá `mirador-interfaz`, abrí `mirador.bat`, y prendé el objetivo HTTP:
```powershell
.\.venv-objetivo\Scripts\python.exe -m objetivo
```
(El Intruder envía **directo**, no por el proxy, así que alcanza con el objetivo prendido.)

**Prueba A: tests automáticos**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_intruder -v
```
- [ ] `Ran 12 tests` y `OK`.

**Prueba B: Sniper con 2 posiciones (el ✅ de "varias posiciones")**
- [ ] En **Intruder**, escribí en la plantilla:
  ```
  GET http://127.0.0.1:5000/reflejar?a=§1§&b=§2§

  ```
  Al lado dice `2 posición(es)`.
- [ ] Modo `Sniper`, Valores `X` y `Y` (uno por línea), **Iniciar**.
- [ ] Salen 5 filas: la 0 original, dos con `Dónde = pos 1` y dos con `pos 2`.
- [ ] Clickeá la primera `pos 1`: en la respuesta, `"a":["X"]` y `"b":["2"]` (la otra sin tocar).

**Prueba C: los otros 3 modos**
- [ ] `Battering ram`, Valores `Z`, `W` → 3 filas; en la de `Z`, `"a":["Z"]` y `"b":["Z"]`.
- [ ] `Pitchfork`: aparece **Valores de la posición 2**. Poné `a1,a2,a3` y `b1,b2` → 3 filas
      (original + 2). La primera: `a1` con `b1`.
- [ ] `Cluster bomb`, `a1,a2` y `b1,b2,b3` → 7 filas (original + 6).

**Prueba D: límite de velocidad y Detener**
- [ ] Una posición, 4 valores, **Máx. por segundo** = `2`, **Iniciar**: tarda ~2 segundos.
- [ ] Con una lista larga, **Detener** frena a mitad: dice `detenido: N resultados`.

**Prueba E: errores**
- [ ] Cluster/Pitchfork con una caja vacía → aviso `necesita una lista de valores por cada posición`.
- [ ] Marcas impares (borrá un `§`) e **Iniciar** → aviso `tienen que venir de a pares`.

**Lo que probé yo** (interfaz real con Chrome sin ventana y clicks reales, contra el objetivo
HTTP, base temporal): **16 de 16** — los 4 modos con el reflejo correcto de los valores en
`/reflejar`, la 2ª caja que aparece sola, el límite de 2/seg (tardó 2,8 s), Detener a mitad,
Limpiar marcas, y los avisos de error. 12 tests nuevos de la combinatoria.

**Dudas de la Fase 5**
- **F5-1. Pitchfork/Cluster con 3+ posiciones:** la 1ª caja es para la posición 1 y la 2ª caja se
  usa para **todas** las demás. Para listas distintas por cada posición (3+), hoy no hay una caja
  por posición: marcá menos posiciones o usá Cluster con 2.
- **F5-2. Envíos de a uno (sin paralelismo),** como antes. El límite es "máx. por segundo", no
  hilos en paralelo.
- **F5-3. El Intruder sigue enviando directo, no por el proxy** (Duda 2 y 32). Los envíos se guardan
  con origen `fuzzer`.
- **F5-4. El tope es 10.000 envíos por tanda.** Un cluster bomb de listas grandes avisa y no arranca.
- **F5-5. URL-encode se aplica a todos los valores** (salvo la original). En JSON conviene
  destildarlo (al marcar un campo JSON se destilda solo).
- **F5-6. No carga listas desde archivo** (hay que pegarlas), como antes.

---

## Fase 6 — "Mejorado"

**Qué cambió** (solo interfaz; la lógica que arma datos/archivos está en
`mirador/interfaz/integracion.py` y se testea sola)

1. **Notas y tags por petición.** En el detalle del Historial hay campos **Tags** (separados por
   coma) y **Nota**, con **Guardar nota/tags**. Se guardan en la base. El Historial tiene una
   columna **Tags** (y el filtro de arriba busca también ahí).
2. **Importar el scope de un programa de HackerOne.** En la pestaña **Scope**, sección
   **Importar scope de HackerOne**:
   - Del **asistente**: elegís un programa (lee `scope/<programa>.scope.json`) → incluir desde
     `in_scope`, excluir desde `out_of_scope`.
   - De una **lista pegada**: una entrada por línea; `!` o `-` al principio = excluir; `#` = comentario.
   - No duplica reglas que ya estén, y saltea lo que no entiende (ej: comodín de TLD `foo.com.*`).
3. **Aviso al enviar fuera de scope** desde Repeater y Intruder. Si la URL no está en scope (y hay
   reglas de incluir), antes de enviar pregunta **¿Enviar igual?** con el motivo. Si no hay
   reglas de incluir, no molesta.
4. **Exportar una petición al asistente.** En el detalle, botón **Al asistente**: elegís el
   programa y se escribe la evidencia (petición + respuesta + nota + tags) en
   `findings/<programa>/evidencia-mirador/` del asistente, como `.json` y `.txt`.
5. **Exportar la revisión.** Botón **Exportar revisión** (arriba del Historial): **todas** o
   **solo ★**, a **JSON** o a **.txt legible**. Se baja como archivo.

La ruta del asistente se detecta sola (`hackhive/bug-bounty-assistant`); se puede cambiar
guardando otra en los ajustes (clave `ruta_asistente`), por ejemplo con un comando de SQLite.

**Antes de probar:** cerrá `mirador-interfaz`, abrí `mirador.bat`, prendé el objetivo HTTP
(`... -m objetivo`) y tené algo de tráfico en el Historial.

**Prueba A: tests automáticos**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_integracion -v
```
- [ ] `Ran 11 tests` y `OK`.

**Prueba B: notas y tags**
- [ ] Clickeá una fila. Abajo, en **Tags** poné `idor, auth` y en **Nota** `revisar el id`,
      **Guardar nota/tags**: aviso verde, y en la columna **Tags** de esa fila aparece `idor, auth`.
- [ ] Clickeá otra fila y volvé a la primera: la nota sigue.
- [ ] Escribí `idor` en **Filtrar**: queda esa fila.

**Prueba C: aviso fuera de scope**
- [ ] En **Scope**, dejá solo una regla incluir `127.0.0.1` (borrá el resto o importá un scope).
- [ ] En **Repeater**, escribí `GET http://localhost:5000/reflejar?q=1` (línea vacía al final) y
      **Enviar**: sale **⚠ Fuera de scope** con el motivo.
- [ ] **Cancelar**: no se envía. **Enviar** otra vez → **Enviar igual**: ahora sí (Status 200).
- [ ] Cambiá a `http://127.0.0.1:5000/reflejar?q=1` y **Enviar**: no pregunta (está en scope).
- [ ] En el **Intruder**, una plantilla a un host fuera de scope e **Iniciar**: mismo aviso.

**Prueba D: importar scope**
- [ ] En **Scope** → **Importar scope de HackerOne**. Si el asistente está, elegí un programa y
      **Importar del asistente**: aparecen sus reglas.
- [ ] O pegá en el cuadro:
  ```
  *.ejemplo.com
  api.pago.com
  !admin.ejemplo.com
  - /static
  ```
  **Importar lista**: aviso `Importadas 2 reglas de incluir y 2 de excluir`, y aparecen.

**Prueba E: exportar la revisión**
- [ ] Marcá un par de filas con ★. **Exportar revisión** → **Solo marcadas ★** → **JSON**: baja un
      `revision-mirador-...json`. Probá también **.txt legible**.
- [ ] Abrí el `.txt`: están las ★, con sus tags y notas.

**Prueba F: exportar al asistente**
- [ ] Clickeá una fila → **Al asistente**. Elegí un programa (o escribilo), **Exportar**: aviso con
      la ruta del archivo.
- [ ] Mirá `...\bug-bounty-assistant\findings\<programa>\evidencia-mirador\`: están el `.json` y
      el `.txt` con la petición y la respuesta.

**Lo que probé yo** (interfaz real con Chrome sin ventana y clicks reales; el asistente apuntado
a una **carpeta temporal**, no al real; base temporal): **14 de 14** — notas/tags guardadas y en
la columna, nota que persiste, exportar revisión (JSON), aviso fuera de scope en el Repeater
(Cancelar no envía, Enviar igual sí, en scope no pregunta), importar lista, y exportar al
asistente (se escribieron el `.json` y el `.txt` con la petición y el programa). 11 tests nuevos.

**Dudas de la Fase 6**
- **F6-1. La exportación al asistente escribe en otra carpeta** (`bug-bounty-assistant`), fuera de
  mirador. Si no existe, el botón lo avisa. La ruta se cambia guardando `ruta_asistente` en ajustes.
- **F6-2. El scope.json del asistente puede tener patrones que mirador no soporta** (comodín de
  TLD `mercadolibre.com.*`): se saltean al importar. Revisalos a mano.
- **F6-3. El aviso fuera de scope mira solo la URL** (host, puerto, ruta), no el método ni el body.
  Y solo avisa; no bloquea (podés **Enviar igual**).
- **F6-4. El aviso no aparece si no hay reglas de incluir** (scope sin configurar): es a propósito,
  para no molestar antes de armar el scope.
- **F6-5. Exportar la revisión baja el archivo por el navegador** (carpeta de Descargas). Con
  muchas peticiones y bodies grandes, el JSON puede pesar bastante (incluye los bodies).
- **F6-6. Las notas y tags no se exportan en "Copiar como curl"** ni viajan al Repeater/Intruder:
  son solo para organizar y para las exportaciones.
- **F6-7. Importar un scope no borra el que ya tenías:** suma reglas nuevas. Si querés empezar
  limpio, borrá las reglas viejas primero.
- **F6-8. No valido la firma de un token ni toco credenciales** al exportar: la evidencia lleva la
  petición tal cual, con sus cookies. Cuidado al compartirla (igual que "Copiar como curl", Duda 10).

---

## Fase 7 — Discovery (buscar rutas estilo feroxbuster)

**Qué cambió** (solo interfaz; la lógica está en `mirador/interfaz/descubrir.py`)
- Pestaña nueva **Discovery** (después de Intruder): prueba `URL base + palabra` por cada palabra
  de una wordlist, como feroxbuster.
- **Wordlist** (selector): `common.txt` de SecLists viene incluida (`mirador/listas/`, ~4750
  palabras) y es la de por defecto. En el mismo selector hay 15 listas más de
  [SecLists/Discovery/Web-Content](https://github.com/danielmiessler/SecLists/tree/master/Discovery/Web-Content)
  (quickhits, raft, DirBuster, API, GraphQL...): se **bajan de GitHub la primera vez** que las
  elegís y quedan en `datos/listas/` (no van a git). **Otra de SecLists**: escribís el nombre de
  cualquier archivo de esa carpeta (ej. `raft-large-words.txt`, `api/objects.txt`) y **Bajar**.
  **Propia**: pegá palabras o cargá un `.txt`.
- **Status que cuentan como hallazgo:** por defecto `200,204,301,302,307,308,401,403,405`
  (acepta rangos, ej. `301-308`).
- **Recursión:** si un hallazgo es un directorio (ej. `/panel` redirige a `/panel/`), vuelve a
  probar toda la lista adentro, hasta los niveles elegidos (0 = no). No entra a directorios
  **fuera de scope** (si hay reglas de incluir).
- **En paralelo** (10 por defecto) y **Máx. por segundo** (0 = sin límite). Ojo con los límites
  del programa de bug bounty.
- **Solo se guardan los hallazgos**, con origen `discovery`: aparecen en el **Historial** y el
  **Sitemap** (los 404 no).
- **Vista previa:** click en una fila → abajo de la tabla se ve la respuesta. HTML: dibujado en un
  recuadro aislado (sin JavaScript) + pestaña **Código**. JSON: formateado y con colores. Imágenes:
  se ven. Otro: como texto. Abajo, **Headers de la respuesta**. Botón **Ver en Historial**.
- Botón nuevo en el detalle del Historial: **Descubrir desde acá** (usa esa URL como base).
- Aviso de fuera de scope al iniciar, como en Repeater/Intruder.
- El objetivo tiene una ruta nueva para probar: `/panel/` (con `/panel/config` adentro), sin
  enlaces desde ninguna página.

**Antes de probar:** cerrá `mirador-interfaz`, abrí `mirador.bat`, y prendé el objetivo HTTP:
```powershell
.\.venv-objetivo\Scripts\python.exe -m objetivo
```
(Discovery envía **directo**, no por el proxy.)

**Prueba A: tests automáticos**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_descubrir -v
.\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo
```
- [ ] `Ran 26 tests` y `OK`; el objetivo `Ran 10 tests` y `OK`.

**Prueba B: encontrar rutas escondidas (el ✅ de la fase)**
- [ ] En **Discovery**, URL base `http://127.0.0.1:5000`, wordlist `common.txt`, Recursión `2`.
- [ ] **Iniciar**. El progreso cuenta `n/total`; el total crece cuando encuentra un directorio.
- [ ] Al terminar aparecen, entre otros: `/cookies`, `/headers`, `/login`, `/panel` (308, Tipo
  `dir`) y `/panel/config` (200, Nivel 1). Yo lo corrí y tardó ~75 s (el objetivo de Flask es lento).
- [ ] En **Historial** están esas filas con origen `discovery` y **no** hay 404 de Discovery.
- [ ] En **Sitemap** aparece `127.0.0.1:5000` → `panel` → `config`.
- [ ] Click en `/login`: abajo se ve dibujado el formulario de login; en **Código**, su HTML.
- [ ] Click en `/panel` (308): se ve la página "Redirecting..." de Flask, y en **Headers de la
  respuesta** el `Location: /panel/`.
- [ ] Click en `/panel/config`: se ve el JSON formateado (`"debug": true`).
- [ ] **Ver en Historial** abre esa petición en el Historial.

**Prueba C: Detener, sin recursión y wordlist propia**
- [ ] Con `common.txt`, **Iniciar** y enseguida **Detener**: corta y dice `detenido`.
- [ ] Recursión `0`: aparece `/panel` pero **no** `/panel/config`.
- [ ] **Propia**: pegá `panel`, `nada`, `login` → 2 hallazgos (o 3 con `/panel/config` si hay recursión).

**Prueba C2: listas de SecLists** (necesita internet)
- [ ] En **Wordlist** elegí `quickhits.txt`: abajo dice `bajando...` y después
  `2571 palabras (guardada en datos/listas/quickhits.txt)`.
- [ ] Volvé a `common.txt` y otra vez a `quickhits.txt`: ya no baja nada (sale al toque).
- [ ] **Otra de SecLists** → escribí `api/objects.txt` → **Bajar**: muestra la cantidad de palabras.
- [ ] Escribí `no-existe.txt` → **Bajar**: aviso rojo `no existe en SecLists`.

**Prueba D: scope**
- [ ] En **Scope** dejá solo una regla de incluir `ejemplo.com`. En Discovery, **Iniciar** contra el
  objetivo → sale el aviso **⚠ Fuera de scope**; **Cancelar** no envía nada.

**Dudas de la Fase 7**
- **F7-1.** Sin auto-filtro de falsos 404: si un sitio responde 200 a **cualquier** ruta, todo
  sale como hallazgo. Por ahora, sacá el 200 de los códigos o mirá la columna Largo. (Queda para
  una versión siguiente, junto con las extensiones tipo `-x php,bak`.)
- **F7-2.** Las peticiones de Discovery salen con los headers que pongas en "Headers extra" y nada
  más (no copian cookies del navegador). Para rutas con login, pegá la `Cookie:` ahí.

---

## Dark mode (switch arriba a la derecha)

**Qué cambió** (solo interfaz; `mirador/interfaz/__main__.py`)
- En la esquina **superior derecha** del header hay un switch con ícono de luna: prende/apaga el
  modo oscuro de toda la UI.
- La preferencia **se recuerda**: se guarda en la base (tabla `ajustes`, clave `tema`) y al volver
  a abrir el panel arranca como la dejaste.

**Cómo probar**
1. Abrí `http://127.0.0.1:8081`. Tocá el switch de arriba a la derecha → toda la UI pasa a oscuro.
2. Recargá la página (F5) → sigue en oscuro (se acordó).
3. Cerrá y reabrí `mirador-interfaz` (o `mirador.bat`) → sigue en oscuro.
4. Apagá el switch → vuelve a claro, y también se recuerda.

---

## Render de imágenes en el Repeater

**Qué cambió** (solo interfaz; `mirador/interfaz/repetidor.py` + `http_crudo.py`)
- En **Repeater → Response → Render**, si la respuesta es una **imagen** (`Content-Type: image/*`),
  ahora se **dibuja la imagen** en vez de mostrar "[binary content: N bytes, not shown]".
- HTML/texto se sigue mostrando en el iframe aislado de siempre. Un binario que **no** es imagen
  (pdf, fuente, zip...) muestra un aviso corto en vez de basura.
- Por debajo: `http_crudo.enviar` ahora devuelve también los bytes crudos; la imagen se arma como
  `data:<tipo>;base64,<...>` en un `<img>`. La decisión está en `render_html` (función pura, con tests).

**Cómo probar**
1. En **Repeater**, cargá una petición a una imagen (ej. `GET .../image?filename=16.jpg`) y **Send**.
2. Response → pestaña **Render** → se ve la imagen.
3. Probá con una respuesta HTML normal → sigue saliendo en el iframe.

---

## Intruder estilo Burp — Positions (Fase A)

**Qué cambió** (solo interfaz; `mirador/interfaz/fuzzer.py`)
- El Intruder ahora tiene **sub-pestañas** como Burp: **Positions / Payloads / Options**, y el
  botón **Start attack** arriba a la derecha (con **Stop** y el progreso al lado).
- En **Positions**, al costado del request hay una **botonera estilo Burp**:
  - **Add §**: seleccionás texto en la request y lo marca como posición (`§…§`). Se pueden sumar varias.
  - **Clear §**: saca todas las marcas.
  - **Auto §**: marca de una todos los parámetros detectados (URL, formulario, JSON).
  - **Refresh**: recuenta las posiciones.
- Debajo de la botonera se ve el contador: "N position(s)".

**Cómo probar**
1. En el Historial, **Send to Intruder** una petición (ej. `GET /image?filename=16.jpg`).
2. En **Positions**, seleccioná `16.jpg` con el mouse y tocá **Add §** → queda `filename=§16.jpg§`.
3. Probá **Auto §** en una petición con varios parámetros → los marca todos.
4. **Clear §** → se van todas las marcas. **Refresh** → recuenta.
5. Pasá a **Payloads**, cargá valores, elegí el modo y **Start attack** → la tabla de resultados
   aparece abajo igual que antes.

---

## Intruder estilo Burp — Payloads (Fase B)

**Qué cambió** (interfaz `mirador/interfaz/fuzzer.py` + lógica `intruder.py`)
- La sub-pestaña **Payloads** ahora es como la de Burp:
  - **Payload set**: selector del set a editar. En Sniper/Battering ram hay **1 set**; en
    Pitchfork/Cluster bomb hay **uno por posición** (set 1, 2, …). Cada set guarda lo suyo.
  - **Payload type**: **Simple list** o **Numbers** (rango From/To/Step).
  - **Payload count** y **Request count** en vivo (cuántos valores y cuántas peticiones saldrían).
  - **Payload Options [Simple list]**: la caja + **Load from file**, **Clear**, **Deduplicate**,
    y un campo **Add a new item** con botón **Add**.
- **Cargar desde archivo**: botón **Load from file** (ícono carpeta). Abre el explorador, lee el
  `.txt` y lo mete como lista de payloads (file picker en JS puro, sin roundtrip, igual que el Comparer).

**Cómo probar**
1. Marcá 1 posición (ver Positions) y andá a **Payloads**.
2. **Simple list**: pegá valores o tocá **Load from file** y elegí un `.txt` (ej. una wordlist) →
   se cargan; **Payload count** sube. **Deduplicate** saca repetidos; **Add** agrega uno; **Clear** vacía.
3. **Numbers**: cambiá Payload type a *Numbers*, poné From 1 To 100 Step 1 → **Request count** = 100.
4. Con 2 posiciones y **Cluster bomb**: el selector **Payload set** muestra 1 y 2; cargás una lista
   en cada uno y **Request count** = producto de ambas.
5. **Start attack** → la tabla de abajo trae los resultados.

---

## Intruder estilo Burp — Options: Grep (Fase C)

**Qué cambió** (interfaz `mirador/interfaz/fuzzer.py` + lógica `intruder.py`)
- La sub-pestaña **Options** tiene **Grep - Match** y **Grep - Extract** como Burp:
  - **Grep - Match**: una lista de textos (uno por línea). Cada uno agrega una columna **Match: …**
    en los resultados con **✓** si la respuesta lo contiene. Checkbox **Case sensitive**.
  - **Grep - Extract**: una lista de **regex** (una por línea). Cada una agrega una columna
    **Extract: …** con el primer grupo capturado (o el match entero si no hay grupo), "" si no matchea.
- Las columnas se arman al tocar **Start attack**, según lo que haya en Options.

**Cómo probar**
1. Mandá una petición al Intruder, marcá 1 posición y cargá payloads.
2. En **Options → Grep - Match** escribí, por ej., `Welcome` y `Invalid` (uno por línea).
3. En **Grep - Extract** escribí una regex, por ej. `id="([^"]+)"` o `csrf.{0,10}value="([^"]+)"`.
4. **Start attack** → en la tabla aparecen las columnas **Match: Welcome**, **Match: Invalid** (✓/✗)
   y **Extract: …** con el valor extraído de cada respuesta.
5. Útil para cazar el hallazgo: ordená por la columna **Length** o mirá qué fila tiene ✓ distinto al resto.

---

## Intruder estilo Burp — Resource Pool (Fase D)

**Qué cambió** (solo interfaz; `mirador/interfaz/fuzzer.py`)
- Sub-pestaña nueva **Resource Pool** (como Burp):
  - **Concurrent requests**: cuántas peticiones van **en paralelo** (por defecto 10, máx 50). Antes el
    Intruder enviaba de a una.
  - **Max per second**: límite opcional por segundo (se mudó acá desde Payloads; 0 = sin límite).
- Por debajo: semáforo que frena cuántas están "en el aire" a la vez; la pausa entre lanzamientos
  respeta el máximo por segundo. La tabla ordena por **#**, así que el orden de llegada no importa.

**Cómo probar**
1. Cargá un ataque grande (ej. Numbers 1..200) con 1 posición.
2. **Resource Pool → Concurrent requests = 1** → **Start attack**: las filas aparecen de a una (lento).
3. Subí a **20** y volvé a correr: termina mucho más rápido.
4. Poné **Max per second = 5**: el ritmo se frena a ~5/seg aunque la concurrencia sea alta.
5. **Stop** a mitad: deja de lanzar nuevas; las que ya estaban en vuelo terminan.

⚠ Ojo con los **límites del programa** de bug bounty: bajá la concurrencia / el máx por segundo si hace falta.

---

## Issues — escáner pasivo (el "bot")

**Qué es.** Un "bot" pasivo: mientras navegás la app por el proxy, Mirador revisa solo
el tráfico (sin mandar nada nuevo y sin tocar el motor) y junta **posibles**
vulnerabilidades en la pestaña **Issues** para que vos las confirmes. Es "dónde mirar",
no una confirmación.

**Qué cambió** (sin tocar `mirador/motor/`):
- `mirador/guardado/db.py`: tabla nueva `hallazgos` (cuelga de una petición del
  historial) + columna `escaneada` en `peticiones`, con migración automática (las bases
  viejas se actualizan solas al abrir).
- `mirador/interfaz/escaner.py`: lógica pura. `analizar_peticion(pet)` corre los
  detectores; `escanear_pendientes(con)` hace una pasada (toma lo que falta, guarda y
  marca) con dedup por **firma** (anti-ruido). Detectores actuales:
  - **disclosure** (reusa `revisar.py`): secretos, .git/.env, tokens, stack traces... en
    la respuesta. Firma = host (un aviso por host).
  - **idor-candidate** (info): id controlado por el usuario en la ruta (`/users/1001`,
    `/download/2.txt`, uuid) o en un parámetro de referencia (`id`, `user_id`...). Firma =
    host + plantilla de ruta → un aviso por endpoint, no por id. `page`/`limit` no saltan.
  - **csrf-candidate** (medium): POST/PUT/PATCH/DELETE autenticado por cookie, en forma de
    formulario, sin token anti-CSRF. Descarta lo no-CSRFeable (sin cookie, JSON,
    X-Requested-With).
  - **reflected-input** (medium, candidato XSS): un valor de parámetro aparece tal cual en
    una respuesta HTML. Ignora valores cortos o numéricos puros. Firma = host + endpoint.
  - **privilege-param** (info, broken access control): cookie/param que decide permisos
    (`Admin`, `role`, `roleid`, `user_type`, `access_level`...). Pista para probar a subirlo.
  - **mass-assignment-hint** (info): la respuesta JSON expone un campo sensible (`role`,
    `is_admin`, `balance`, `verified`...). Pista de qué campo mandar en un POST/PUT a ver si
    el servidor lo acepta. Firma = host + endpoint.
  - **open-redirect-candidate** (info): un param de redirección (`next`, `redirect`, `url`,
    `returnurl`...) con valor que pinta a URL (`http(s)://`, `//host`, `/ruta`). Firma = host + endpoint.
  - **cookie-flags** (info): la respuesta setea una cookie sin `HttpOnly` y/o `Secure`.
    Un aviso por host (la política de cookies suele ser del sitio entero).
  - *Con estos tres se cierra la v1 pasiva. Lo que sigue (fase 2) es testeo activo opcional.*
- `mirador/interfaz/panel_issues.py`: la pestaña + un bucle en segundo plano que corre
  solo (cada 2 s) usando `escanear_pendientes`. Un interruptor **Scanner on** lo prende/apaga.
- `mirador/interfaz/__main__.py`: pestaña nueva **Issues** (arriba, después de Comparer).

**Cómo probar (automático):**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_escaner tests.test_revisar -v
```
- [ ] Todos en verde (incluye `test_escanea_guarda_y_marca`, `test_dedup_mismo_host...`).

**Cómo probar (manual, end-to-end):**
1. Arrancá todo (`.\mirador.bat`) o motor + interfaz por separado.
2. Abrí **http://127.0.0.1:8081** → aparece la pestaña **Issues** (arriba, después de Comparer).
3. Generá tráfico con filtraciones a propósito (Terminal 3), por ejemplo:
   ```powershell
   curl.exe -x http://127.0.0.1:8080 "http://httpbin.org/response-headers?x=eyJhbGciOiJIUzI1NiJ9.eyJhIjoxfQ.zzz"
   ```
   (un JWT en la respuesta debería dar un hallazgo **info** "JWT").
- [ ] En **Issues** aparece el hallazgo solo, sin recargar (tarda ~2 s), con su chip de
      severidad (rojo/naranja/gris), nombre, método, URL y estado.
- [ ] Navegando el objetivo local (o cualquier app con login): una URL con id numérico
      (`/perfil?id=1001`, `/users/1001`, `/download-transcript/2.txt`) aparece como
      **IDOR candidate** (info), y un POST de formulario autenticado por cookie sin token
      (ej. cambiar email) como **CSRF candidate** (medium).
- [ ] Una respuesta JSON con un campo tipo `is_admin`/`role`/`balance` da **mass-assignment
      hint** (info); un param `?next=https://evil.com` da **open redirect candidate** (info);
      una cookie seteada sin `HttpOnly`/`Secure` da **cookie-flags** (info).
- [ ] El contador de arriba muestra `N issues · x high · y medium · z info`.
- [ ] Click en una fila → abajo se ve la **evidencia**; **Send to Repeater** la abre en el
      Repeater; **Show in HTTP history** la abre en el Historial.
- [ ] Cambiar el **State** a `descartado` y con **Hide dismissed** prendido, desaparece.
- [ ] Apagar **Scanner on**: deja de aparecer tráfico nuevo como hallazgo; prenderlo, sigue.
- [ ] El mismo tipo de hallazgo en varias páginas del **mismo host** aparece **una sola vez**.

**Verificación de que NO rompí nada** (el motor quedó intacto; la base migra sola):
- [ ] Historial, Intercept y Discovery funcionan igual que antes.
- [ ] La base `datos/mirador.db` abre sin error (se le agregan `hallazgos` y `escaneada`).

### Fase 2 — pruebas activas (en curso: open redirect completo)

Llevar cada hallazgo de "posible" a "confirmado" mandando **una** petición de prueba. Opt-in
(un click por hallazgo), solo técnicas que NO cambian datos. El motor sigue sin tocarse: se
reusa `http_crudo.enviar`.

- **Paso 1 (hecho):** `mirador/interfaz/pruebas_activas.py` — lógica pura. Arma la variante y
  sabe confirmar. Primer detector: **open redirect** (pone el param de redirección apuntando
  al host centinela `mirador-oob.example`; confirma si la respuesta es 3xx con `Location` a
  ese host). Todavía NO dispara nada ni hay botón; eso es el paso 2.
  ```powershell
  .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_pruebas_activas -v
  ```
  - [ ] Todos en verde (14 tests).
- **Paso 2 (hecho):** botón **Test this** en el detalle del issue.
  - Solo aparece en las clases que se pueden probar solas sin cambiar datos (hoy: open redirect).
  - Manda **una** petición (origen `scanner`, queda en el HTTP history) con el parámetro de
    redirección apuntando a `https://mirador-oob.example/`. Si el destino está fuera de scope, pide
    confirmación igual que el Repeater.
  - Guarda el resultado en el hallazgo (columnas nuevas `prueba` y `prueba_detalle` en `hallazgos`).
    **Confirmed** también pasa el estado a `confirmado`; **Not confirmed** no toca el estado.
  - Columna **Test** en la tabla: `Confirmed` / `Not confirmed` / `Error` / `not tested` / `—`.
  - El escáner pasivo **no analiza** las peticiones de origen `scanner` (si no, cada prueba
    crearía otro "posible open redirect" sobre sí misma).
  - El objetivo local tiene dos endpoints nuevos: `/ir?next=` (open redirect **a propósito**) y
    `/ir-seguro?next=` (solo acepta rutas locales).
  - **Motor:** no se toca. Lo único compartido es que `db.conectar()` agrega 2 columnas a la tabla
    `hallazgos` (con el mismo `_agregar_columna` de siempre, que tolera que motor e interfaz
    arranquen a la vez). La captura, el guardado de `peticiones` y el Intercept no cambian.

  **Prueba A: tests**
  ```powershell
  .\.venv-interfaz\Scripts\python.exe -m unittest tests.test_pruebas_activas tests.test_escaner -v
  .\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo -v
  ```
  - [ ] Todos `OK`. `test_pruebas_activas` incluye una prueba punta a punta contra un servidor
        local en 127.0.0.1 (sin internet, base temporal).

  **Prueba B: confirmado** (objetivo corriendo + `mirador.bat`, scanner on)
  - [ ] En el Chrome de mirador abrí `http://127.0.0.1:5000/ir?next=/reflejar` y
        `http://127.0.0.1:5000/ir-seguro?next=/reflejar`.
  - [ ] **Issues**: aparecen dos `Open redirect candidate`, columna **Test** = `not tested`.
  - [ ] Clic en el de `/ir` → detalle: botón naranja **Test this** y
        `Sends ONE request with next = https://mirador-oob.example/`.
  - [ ] **Test this** → aviso rojo `Confirmed: ... Location: https://mirador-oob.example/ (test request #N)`.
        Columna **Test** = `Confirmed`, **State** = `confirmado`.
  - [ ] **Proxy > HTTP history**: está la petición #N con Source `scanner`, status 302.
  - [ ] Esperá unos segundos: **no** aparece un issue nuevo por esa petición #N.

  **Prueba C: no confirmado**
  - [ ] Clic en el de `/ir-seguro` → **Test this** → aviso `Not confirmed: ... HTTP 302: does not
        redirect to the sentinel host`. **State** sigue `nuevo`.

  **Prueba D: error y scope**
  - [ ] Pará el objetivo (Ctrl+C) y **Test this** de nuevo → `Error: Request failed: ConnectError...`.
  - [ ] Con una regla Include que no cubra `127.0.0.1` (ej. `*.ejemplo.com`), **Test this** →
        diálogo **⚠ Out of scope**. **Cancel** no manda nada.
  - [ ] Un issue de otra clase (ej. CSRF): no tiene botón **Test this**, columna **Test** = `—`.

  **Lo que probé yo:** tests (319 de interfaz, 38 de motor, 12 del objetivo, todos OK), incluida la
  punta a punta con `http_crudo.enviar` real contra un servidor local. **No** hice click en la UI:
  B–D quedan para vos.

  **Dudas del paso 2**
  - **P2-1. "Not confirmed" no descarta el issue:** el parámetro podría ser vulnerable con otro
    bypass (`//`, `\\`, `@`...). Hoy solo se prueba `https://mirador-oob.example/`.
  - **P2-2. La variante viaja con las cookies de la petición original** (es la misma sesión). Es una
    sola petición GET/POST que no cambia datos, pero si el endpoint hace algo más que redirigir
    (ej. un logout con `next=`), lo hace.
  - **P2-3. Volver a apretar Test this** manda otra petición y pisa el resultado anterior.
- Siguientes: reflected-XSS (marcador único) — **PENDIENTE, no se hizo** (ver "Fase 3 — XSS
  reflejado: pendiente" más abajo); IDOR por GET (comparar respuestas). CSRF/
  privilege/mass-assignment NO se prueban solos (cambian datos): solo se arman y se abren en
  el Repeater.

## Discovery — secretos clasificados por subtipo

Antes: cualquier `AIza...` salía **MEDIUM · Google API key**, aunque fuera la clave pública
de reCAPTCHA o de Maps. Ahora `mirador/interfaz/secretos.py` clasifica cada clave por
subtipo con una severidad realista:

- **INFO (gris, "public by design")**: reCAPTCHA, Turnstile, hCaptcha (clave de test),
  Stripe `pk_`, Google OAuth client ID, config de Firebase. **No es bug.** Ocultas por defecto.
- **LOW**: Google API key (verificar si está restringida), Mapbox `pk.eyJ...`.
- **HIGH**: AWS, Stripe `sk_live_`/`rk_live_`, GitHub, Slack, Google `GOCSPX-`, SendGrid,
  Twilio `SK...`, clave privada PEM, connection string con password.

Son **candidatos**, no bugs: un HIGH igual se verifica a mano. El motor no se tocó.

```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_secretos tests.test_revisar tests.test_escaner -v
```
- [ ] Todos en verde.

**Preparar un sitio falso con una página por categoría** (todo inventado; las claves se arman
por partes para que ningún escáner de secretos las tome por reales):

```powershell
$d = "$env:TEMP\mirador-secretos"; New-Item -ItemType Directory -Force $d | Out-Null
$G = 'AIza' + ('S' * 35)
# A) INFO: todo público por diseño
@"
<div class="g-recaptcha" data-sitekey="6L$('c' * 38)"></div>
<div class="cf-turnstile" data-sitekey="0x4AAAAAABc12"></div>
<div class="h-captcha" data-sitekey="10000000-ffff-ffff-ffff-000000000001"></div>
<script>Stripe('pk_$('live_')$('a1' * 12)');
const cid = "1234567890-abc123def.apps.googleusercontent.com";
firebase.initializeApp({apiKey: "$G", authDomain: "x.firebaseapp.com", projectId: "x"});</script>
"@ | Set-Content -Encoding utf8 "$d\info.html"
# B) LOW
@"
<script src="https://maps.googleapis.com/maps/api/js?key=$('AIza' + ('T' * 35))"></script>
<script>mapboxgl.accessToken = 'pk.$('eyJ1Ijoi')abc.def';</script>
"@ | Set-Content -Encoding utf8 "$d\low.html"
# C) HIGH
@"
aws_access_key_id = AKIA$('IOSFODNN7EXAMPLE')
stripe = sk_$('live_')$('4' * 24)
github = ghp_$('a' * 36)
slack = xox$('b-1234567890-abcdef')
oauth = GOCSPX-$('x' * 24)
sendgrid = SG.$('a' * 22).$('b' * 43)
twilio = SK$('0123456789abcdef' * 2)
DATABASE_URL = postgres://admin:hunter2@db.local:5432/app
-----BEGIN OPENSSH PRIVATE KEY-----
"@ | Set-Content -Encoding utf8 "$d\high.txt"
# Mezcla: la misma Google key repetida 3 veces + una reCAPTCHA + una AWS
@"
k1=$G k2=$G k3=$G
<div data-sitekey="6L$('d' * 38)"></div>
AKIA$('IOSFODNN7EXAMPLE')
"@ | Set-Content -Encoding utf8 "$d\mixto.html"
.\.venv-interfaz\Scripts\python.exe -m http.server 8000 --bind 127.0.0.1 --directory $d
```

En **Discovery**: Target `http://127.0.0.1:8000/`, wordlist **Custom** con estas 5 líneas:
`info.html`, `low.html`, `high.txt`, `mixto.html`, `noexiste`. Start.

- [ ] **INFO** — fila `info.html`: chip **gris** `INFO · Firebase config +5` (la apiKey de
      Firebase NO sale como "Google API key"). Click: 6 líneas grises con "(public by design)"
      y su nota en cursiva. En el HTTP history esa petición **no** tiene tag `disclosure:`.
- [ ] **LOW** — fila `low.html`: chip ámbar `LOW · Google API key (verify restriction) +1`.
      Click: la nota dice "Only a bug if UNRESTRICTED...". Tag `disclosure:low`.
- [ ] **HIGH** — fila `high.txt`: chip rojo `HIGH · ...` con `+8`. Click: 9 líneas HIGH
      (AWS, Stripe, GitHub, Slack, GOCSPX, SendGrid, Twilio, Private key, Connection string).
- [ ] **Mezcla / dedup** — fila `mixto.html`: `HIGH · AWS Access Key ID +2`. Click: la Google
      key aparece **una sola vez** (sin "+N more distinct", porque es el mismo valor 3 veces).
- [ ] Prender **Only possible disclosures**: aparece el checkbox **Include public/noise keys**
      (apagado). Se ven `high.txt` y `mixto.html` arriba, `low.html` abajo; `info.html` NO.
- [ ] Prender **Include public/noise keys**: aparece también `info.html`, última.
- [ ] Apagar **Only possible disclosures**: vuelven todas las filas, ordenadas por `#`.
- [ ] El texto de progreso al terminar cuenta **3 possible disclosures** (no cuenta `info.html`).
- [ ] **Issues**: navegando por el proxy a `http://127.0.0.1:8000/info.html` NO aparece ningún
      issue de clave pública; a `high.txt` sí (HIGH). El filtro de severidad tiene **Low** y el
      resumen dice `... · N low · ...`.

Notas:
- La firma de **hCaptcha** solo reconoce la clave de *test* (`10000000-ffff-...`), como se
  pidió; las site keys reales de hCaptcha son un UUID cualquiera y no se detectan.
- Se mantuvieron dos ampliaciones que ya existían: AWS también acepta `ASIA...` (credenciales
  temporales) y la clave privada también acepta `ENCRYPTED` / `PGP`.

---

## Scope — Importar CSV de HackerOne

**Qué cambió** (solo interfaz; no toca el motor). La lógica pura está en
`mirador/interfaz/scope_csv.py` (testeable); el botón y el cuadro, en `panel_scope.py`.

- En **Scope**, al lado de **Add**, botón **Import CSV**: elegís el CSV que baja HackerOne
  (página del programa → Scope → *Download CSV*).
- Columnas que usa: `identifier`, `asset_type`, `eligible_for_submission`, `eligible_for_bounty`
  (el resto se ignora; el orden y las mayúsculas no importan).
- Mapeo:
  - `WILDCARD` → regla `*.dominio` (si viene sin `*.`, se le agrega).
  - `URL` / `DOMAIN` → host exacto (`https://app.x.com:443/login` → `app.x.com`).
  - Todo lo demás (`CIDR`, `IP_ADDRESS`, `SOURCE_CODE`, `*_APP_ID`, `OTHER`...) → **no** entra al
    Scope: se lista en el cuadro **Outside mirador's reach**.
- `eligible_for_submission = true` → **Include**. `false` → **Exclude** (en HackerOne eso es lo
  "out of scope"; ver duda CSV-1).
- Las reglas importadas se suman a las que cargaste a mano; si ya existe la misma, no se duplica.
- Si el CSV está vacío, roto o le falta una columna: mensaje rojo en la pestaña y **no se importa nada**.

**CSV de ejemplo** (también está en `tests/ejemplo_scope_h1.csv`; 2 WILDCARD, 1 URL, 1 CIDR, 1 SOURCE_CODE):
```csv
identifier,asset_type,instruction,eligible_for_bounty,eligible_for_submission,availability_requirement,confidentiality_requirement,integrity_requirement,max_severity,system_tags,created_at,updated_at
*.ejemplo.com,WILDCARD,,true,true,,,,critical,,2026-01-01 00:00:00 UTC,2026-01-01 00:00:00 UTC
*.pagos-ejemplo.com,WILDCARD,,false,true,,,,critical,,2026-01-01 00:00:00 UTC,2026-01-01 00:00:00 UTC
https://app.otro-ejemplo.com,URL,,true,true,,,,critical,,2026-01-01 00:00:00 UTC,2026-01-01 00:00:00 UTC
10.0.0.0/24,CIDR,,false,true,,,,high,,2026-01-01 00:00:00 UTC,2026-01-01 00:00:00 UTC
https://github.com/ejemplo/app,SOURCE_CODE,,true,true,,,,critical,,2026-01-01 00:00:00 UTC,2026-01-01 00:00:00 UTC
```

**Prueba A: tests automáticos**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope_csv -v
```
- [ ] `Ran 18 tests` y `OK`.

**Prueba B: importar el CSV de ejemplo**
- [ ] Abrí `mirador.bat` → pestaña **Scope**. Anotá qué reglas tenías (o agregá a mano una
      **Include** `*.ejemplo.com` para probar que no se duplica).
- [ ] **Import CSV** → elegí `tests\ejemplo_scope_h1.csv`.
- [ ] Aviso verde. Debajo de la tabla: `Imported from 'ejemplo_scope_h1.csv': N new include and 0 new
      exclude rules (3 web assets in the file; duplicates skipped)` — N = 3, o 2 si ya tenías `*.ejemplo.com`.
- [ ] En la tabla aparecen como **Include**: `*.ejemplo.com` (una sola vez), `*.pagos-ejemplo.com` y
      `app.otro-ejemplo.com`. Tus reglas manuales siguen ahí.
- [ ] Línea ámbar: `In scope but NOT eligible for bounty: *.pagos-ejemplo.com`.
- [ ] Cuadro **Outside mirador's reach** con 2 filas: `10.0.0.0/24` (CIDR) y
      `https://github.com/ejemplo/app` (SOURCE_CODE), motivo `not a web asset`.
- [ ] No están en la tabla de reglas.

**Prueba C: que el proxy los trate bien** (con el probador de URL de abajo)
- [ ] `https://api.pagos-ejemplo.com/x` → **IN scope** (`included by: *.pagos-ejemplo.com`).
- [ ] `https://app.otro-ejemplo.com/` → **IN scope**; `https://x.app.otro-ejemplo.com/` → **OUT**
      (la URL es host exacto, sin subdominios).
- [ ] `http://10.0.0.5/` → **OUT** (el CIDR no entró).

**Prueba D: importar de nuevo (sin duplicados)**
- [ ] **Import CSV** otra vez con el mismo archivo: `0 new include and 0 new exclude rules`,
      la tabla no cambia.

**Prueba E: errores claros**
- [ ] Hacé un `.csv` con solo `identifier,asset_type` y una fila → mensaje rojo
      `missing column(s) eligible_for_submission, eligible_for_bounty`. Las reglas no cambian.
- [ ] Un archivo vacío → `The file is empty.`
- [ ] Un `.txt` cualquiera renombrado a `.csv` → mensaje rojo de columnas faltantes, sin traceback
      en la consola.

**Lo que probé yo:** solo los tests (13 nuevos + los 211 de interfaz que ya estaban, 224 en verde)
e importar `panel_scope.py`. **No** hice click en la interfaz real: las pruebas B–E quedan para vos.

**Dudas de esta fase**
- **CSV-1. `eligible_for_submission = false` lo cargo como Exclude.** Pediste que solo lo `true` quede
  in-scope; en el CSV de HackerOne lo `false` es lo que el programa marca como fuera de scope, así
  que lo puse como regla de excluir (igual que el import del asistente con `out_of_scope`). Si
  preferís que lo `false` directamente no se cargue, es una línea en `scope_csv.py`.
- **CSV-2. Si un `URL` trae `*.` (algunos programas lo hacen), lo dejo como comodín**: no se puede
  hacer host exacto de un `*`.
- **CSV-3. Comodines de TLD** (`*.ejemplo.*`) mirador no los entiende: van al cuadro de "fuera de
  alcance" con el motivo `pattern not supported`. Cargalos a mano por TLD si te importan.
- **CSV-4. ~~El cuadro "Outside mirador's reach" no se guarda~~ → resuelto** (ver "Scope — bounty y
  cuadro fuera de alcance persistentes" abajo).
- **CSV-5. ~~`eligible_for_bounty` no se guarda en la regla~~ → resuelto** (columna **Bounty**).
- **CSV-6. El puerto y la ruta de un `URL` se descartan** (pediste host exacto). Si un programa
  limita a `/api`, agregá la regla con ruta a mano.

---

## Scope — bounty y cuadro "fuera de alcance" persistentes (cierra CSV-4 y CSV-5)

**Qué cambió** (solo interfaz + `guardado/db.py`; el motor no usa el Scope y no se toca)

- El Scope se guarda donde siempre: **SQLite** (`datos/mirador.db`), y se lee al abrir la pestaña.
  Lo nuevo usa lo mismo:
  - Columna nueva **`bounty`** en `scope_reglas`: `1` = paga, `0` = no paga, `NULL` = sin dato.
  - Tabla nueva **`scope_fuera`** con los assets fuera del alcance de mirador (identifier, tipo,
    eligible_for_submission, eligible_for_bounty, motivo).
- Pestaña **Scope**: columna **Bounty** con `Pays` / `No bounty` / `no data`.
  - Las reglas cargadas a mano (y las de antes de este cambio) quedan `no data`.
  - Si una regla manual coincide con una del CSV, el import le **completa** el dato (no la duplica).
  - Las reglas **Exclude** no llevan dato de bounty (no tiene sentido): quedan `no data`.
- El cuadro **Outside mirador's reach** se arma desde la base: aparece al abrir mirador con lo que
  había. Importar otra vez el mismo CSV **actualiza** las filas, no las duplica. Botón **Clear**
  para vaciarlo.
- **Bases viejas:** al conectar se agregan solas la columna y la tabla (mismo `_agregar_columna` /
  `CREATE TABLE IF NOT EXISTS` de siempre). Lo verifiqué con una **copia** de tu `datos/mirador.db`
  (la original no se tocó): tu regla quedó `no data`, sin errores.

**Prueba A: tests**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope_csv tests.test_scope tests.test_integracion -v
```
- [ ] Todo `OK` (`test_scope_csv`: 18 tests, incluida una base "vieja" sin los campos nuevos).

**Prueba B: importar, cerrar, reabrir**
- [ ] (Opcional, por seguridad) backup de la base como siempre antes de probar.
- [ ] `mirador.bat` → **Scope**. Agregá a mano una **Include** `manual.com` → columna **Bounty** = `no data`.
- [ ] **Import CSV** → `tests\ejemplo_scope_h1.csv`. En la tabla:
  - `*.ejemplo.com` → `Pays`
  - `*.pagos-ejemplo.com` → `No bounty`
  - `app.otro-ejemplo.com` → `Pays`
  - `manual.com` → sigue `no data`
- [ ] Debajo: cuadro **Outside mirador's reach** con `10.0.0.0/24` (CIDR) y
      `https://github.com/ejemplo/app` (SOURCE_CODE).
- [ ] **Cerrá mirador del todo** (la ventana de la interfaz y la del motor) y volvé a abrir `mirador.bat`.
- [ ] **Scope**: (a) la columna **Bounty** sigue igual que arriba; (b) el cuadro
      **Outside mirador's reach** sigue ahí con el CIDR y el source code. (El mensaje verde
      "Imported from..." no vuelve: era solo del momento del import.)

**Prueba C: sin duplicados y Clear**
- [ ] **Import CSV** otra vez con el mismo archivo: la tabla y el cuadro siguen con las mismas filas.
- [ ] **Clear** en el cuadro → desaparece. Reabrí mirador → sigue sin aparecer. Las reglas de
      Scope no se tocaron.

**Prueba D: lo que ya andaba**
- [ ] Alta manual con **Add** sigue andando (`no data`).
- [ ] **Import list** e **Import from assistant** siguen andando (sus reglas quedan `no data`).
- [ ] El probador de URL: `https://api.pagos-ejemplo.com/x` → **IN scope**.

**Lo que probé yo:** tests (324 de interfaz y 38 de motor, todos OK) y la migración sobre una
copia de tu base real. **No** hice click en la interfaz: B–D quedan para vos.

**Dudas de esta fase**
- **CSV-7. El cuadro acumula entre programas:** si importás el CSV de otro programa, sus assets no
  web se suman a los del anterior. Usá **Clear** antes si querés ver solo uno. (No guardo de qué
  programa vino cada fila: el CSV de HackerOne no trae el nombre del programa.)
- **CSV-8. Si en el CSV el mismo patrón aparece dos veces con distinto bounty**, gana `Pays`.
- **CSV-9. Borrar una regla de Scope no toca el cuadro** (son cosas separadas), y **Clear** no
  toca las reglas.

---

## Issues — chequeos pasivos de headers, cookies, banners y formularios

**Qué cambió** (sin tocar el motor; solo `escaner.py`, `pruebas_activas.py` y tests)

Detectores nuevos en `mirador/interfaz/escaner.py` (miran solo la respuesta que mirador ya vio;
no mandan nada). Antes ya existían disclosure, IDOR, CSRF (request), reflected input,
privilege, mass-assignment, open redirect y cookie-flags (HttpOnly/Secure): no se duplicaron.

| Clase | Sev. | Cuándo salta | Firma (un aviso por...) |
|---|---|---|---|
| `clickjacking` | low | HTML 2xx sin `X-Frame-Options` **y** sin CSP `frame-ancestors` | host |
| `missing-hsts` | info | HTML 2xx por **HTTPS** sin `Strict-Transport-Security` | host |
| `missing-csp` | info | HTML 2xx sin `Content-Security-Policy` (avisa si solo hay Report-Only) | host |
| `cookie-samesite` | info | `Set-Cookie` sin atributo `SameSite` | host |
| `tech-banner` | info | `Server` **con versión** (`nginx/1.18.0`), `X-Powered-By`, `X-AspNet-Version`, `X-AspNetMvc-Version`, `X-Generator` | host |
| `csrf-form` | low | página HTML vista **con sesión** (la request llevó Cookie) con un `<form method=post>` sin campo tipo token, y sin `<meta name="csrf-token">` | destino del form |

Para bajar ruido: los headers de seguridad solo se miran en **HTML 2xx** (no en JSON, 404 ni
redirecciones); `Server: cloudflare` sin versión no salta; un form GET no salta.

**Test this** (mismo framework que el open redirect): en `clickjacking`, `missing-hsts`,
`missing-csp`, `tech-banner` y `csrf-form` el botón vuelve a pedir **la misma URL por GET** (misma
sesión, nada inyectado) y corre el mismo detector sobre la respuesta nueva:
**Confirmed** = la señal sigue; **Not confirmed** = ya no está (era algo de una sola respuesta).
Solo si la petición original fue GET (si no: "Nothing to test in this request").
`cookie-flags` y `cookie-samesite` no tienen Test (la cookie puede no volver a setearse en
otra respuesta y daría un "Not confirmed" engañoso): columna **Test** = `—`.

**Prueba A: tests**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_escaner tests.test_pruebas_activas -v
```
- [ ] Todo `OK` (incluye un re-chequeo real de clickjacking contra un servidor local).

**Prueba B: con el objetivo local** (`mirador.bat` + objetivo, Scanner on)
- [ ] Navegá por el Chrome de mirador a `http://127.0.0.1:5000/`. En **Issues** aparecen:
      `Missing anti-clickjacking header...` (low), `Missing Content-Security-Policy` (info) y
      `Technology banner disclosed` con `Server: Werkzeug/... Python/...` en la evidencia.
- [ ] **No** aparece `Missing Strict-Transport-Security` (es HTTP).
- [ ] Abrí el objetivo en HTTPS (`... -m objetivo --https` → `https://127.0.0.1:5443/`): ahora sí
      aparece `Missing Strict-Transport-Security (HSTS)`.
- [ ] Entrá a `http://127.0.0.1:5000/cookies`: `Cookie without SameSite attribute` con
      `visitas` en la evidencia (las otras dos traen SameSite).
- [ ] Con esas cookies ya puestas, entrá a `http://127.0.0.1:5000/login`: `POST form without
      CSRF token` con `fields: usuario, clave`.
- [ ] Clic en el de clickjacking → **Test this** (`Sends ONE request with a GET to the same URL
      (re-check, nothing injected)`) → `Confirmed`. En el HTTP history: la petición con Source `scanner`.
- [ ] Clic en el de SameSite: sin botón **Test this**, columna **Test** = `—`.

**Lo que probé yo:** tests (los nuevos de detectores y de re-chequeo, más los de siempre). **No**
hice click en la interfaz: B queda para vos.

**Dudas**
- **PAS-1. Un aviso por host** para headers/banners/SameSite: si una sola página del host tiene el
  header bien y otra no, ves uno solo (el de la primera página sin header).
- **PAS-2. `csrf-form` es "candidato":** si el sitio defiende con SameSite=Strict, con un header
  que agrega JS o chequeando Origin, el form sin token igual puede estar protegido.
- **PAS-3. Ya había un aviso `cookie-flags` (HttpOnly/Secure):** SameSite quedó como clase aparte,
  `cookie-samesite`, para no cambiar el nombre del viejo (rompería el dedup de bases existentes).

---

## Discovery — archivos ocultos + fingerprint de tecnología

**Qué cambió** (solo interfaz; el motor no se toca)

- **Fuzzing de directorios/archivos: ya existía** (Discovery > Discover: wordlist, recursión,
  calibración de 200 falsos, `revisar.py` sobre cada respuesta). No lo dupliqué en el Intruder
  (sería un mecanismo paralelo): le agregué una **wordlist chica incluida en el repo**,
  `mirador/listas/ocultos.txt` (~85 entradas: `.env*`, `.git/HEAD`, `.svn/entries`, backups,
  dumps `.sql`, `.DS_Store`, configs de editores, `phpinfo.php`, `swagger.json`...). En el selector
  **Wordlist** aparece como `hidden-files.txt · bundled, small`.
- **Fingerprint de tecnología**: sub-pestaña nueva **Discovery > Technologies**. Lógica pura en
  `mirador/interfaz/tecnologia.py`; la pestaña en `panel_tecnologia.py`. **No manda nada**: lee lo
  ya capturado (últimas 3000 respuestas, body cortado a 200 KB en la base) y deduce por host:
  - headers `Server` / `X-Powered-By` como `Producto/versión` (nginx, Apache, IIS, Werkzeug, PHP,
    Express, ASP.NET...), `X-AspNet-Version`, `X-Generator`;
  - headers que delatan CDN/hosting (`CF-RAY` Cloudflare, `X-Amz-Cf-Id` CloudFront, Vercel, Varnish...);
  - cookies (`PHPSESSID` PHP, `JSESSIONID` Java, `laravel_session`, `csrftoken` Django, `wordpress_*`...);
  - HTML (`/wp-content/`, `__NEXT_DATA__`, `ng-version`, jQuery con versión, `<meta name="generator">`...).
  Una fila por (host, tecnología) con **Version** (solo si alguna respuesta la dijo; si hubo
  varias, las muestra todas), **Seen** y **Evidence**. Filtro por host y **In-scope hosts only**.
- `db.respuestas_para_huellas()`: la consulta (solo lectura). Probada sobre una copia de solo
  lectura de tu base: 30 respuestas → 2 hosts, sin errores, 0,1 s.

**Prueba A: tests**
```powershell
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_tecnologia tests.test_descubrir -v
```
- [ ] Todo `OK`.

**Prueba B: archivos ocultos** (objetivo corriendo)
- [ ] **Discovery > Discover**, Base URL `http://127.0.0.1:5000/`, Wordlist
      **hidden-files.txt** → el contador dice ~85 words.
- [ ] **Start**: termina en segundos. En el objetivo local casi nada existe: no debería haber
      hallazgos falsos (la calibración de 200 falsos sigue andando).
- [ ] (Si tenés un sitio de práctica con `.env` o `.git/` expuesto, en scope) aparece con su
      clasificación de **revisar.py** (ej. `.git/HEAD` → disclosure).

**Prueba C: Technologies**
- [ ] Navegá un poco el objetivo por el proxy (`/`, `/login`, `/cookies`).
- [ ] **Discovery > Technologies** → **Refresh**: host `127.0.0.1` con **Werkzeug** y **Python**
      (con versión), evidencia `Server: Werkzeug/... Python/...`.
- [ ] Navegá algún sitio real en scope (ej. uno con WordPress o Cloudflare) y **Refresh**: aparecen
      sus tecnologías con evidencia.
- [ ] Filtro **Host** muestra solo ese host. **In-scope hosts only** con reglas de Scope: solo los
      hosts en scope (sin reglas de incluir no filtra).

**Lo que probé yo:** tests (359 de interfaz, 38 de motor: OK) y el fingerprint sobre una copia de
solo lectura de tu base. **No** hice click en la interfaz: B y C quedan para vos.

**Dudas**
- **DISC-1. Pediste fuzzing "reusando la base del Intruder";** usé Discovery porque ya es el fuzzer
  de contenido (con recursión y anti-200-falsos) y el Intruder es para parámetros. Hacerlo dos veces
  rompería la regla de no duplicar. ✅ **Resuelta:** el Intruder ahora tiene **Load bundled list**
  (ver "Intruder — wordlists incluidas" abajo), que carga las mismas listas sin duplicar código.
- **DISC-2. El fingerprint no se guarda:** se calcula al apretar **Refresh** (y al abrir la página)
  desde el historial. Si borrás el historial, desaparece.
- **DISC-3. Es por firmas conocidas:** lo que no está en las reglas de `tecnologia.py` no aparece
  (no se adivina). Agregar una firma es una línea.

---

## Fase 3 — XSS reflejado: PENDIENTE (no se hizo)

Esta fase **quedó sin hacer**. No hay código nuevo para ella: el detector pasivo
`reflected-input` sigue igual que antes (marca cuando el valor de un parámetro aparece tal
cual en una respuesta HTML) y **no** tiene botón **Test this**. Lo hecho en la misma tanda
(chequeos pasivos y Discovery) quedó commiteado y no depende de esta fase.

---

## Resumen: qué probar en cada fase

Cada fase tiene su sección arriba con los pasos exactos. En orden:

- **Fase 0 — Consolidación:** git inicializado, `.gitignore`, servidor **objetivo** local
  (`-m objetivo` / `--https`), backup de la base. ✅ navegar al objetivo por HTTPS y verlo en el
  Historial. (Sección "Fase 0".)
- **Fase 1 — Match & Replace:** reglas que cambian las peticiones del proxy; una regla de
  User-Agent llega cambiada a `/headers`. (Sección "Fase 1".)
- **Fase 2 — Intercept: editar:** frenar, editar método/URL/headers/body, soltar y que salga con
  los cambios. (Sección "Fase 2".)
- **Fase 3 — Scope incluir/excluir + Sitemap:** reglas de incluir/excluir en la pestaña **Scope**
  (con probador), y el **Sitemap** (árbol sitio→rutas que respeta "Solo scope"). (Sección "Fase 3".)
- **Fase 4 — Decoder / Comparer:** **Decoder** (Base64/URL/Hex/JWT en los dos sentidos) y
  **Comparer** (diff resaltado de dos peticiones o respuestas). (Sección "Fase 4".)
- **Fase 5 — Intruder completo:** **Intruder** con varias posiciones y los 4 modos (sniper,
  battering ram, pitchfork, cluster bomb) + límite de velocidad. (Sección "Fase 5".)
- **Fase 6 — Mejorado:** notas/tags, importar scope de HackerOne, aviso fuera de scope en
  Repeater/Intruder, exportar al asistente y exportar la revisión (JSON/.txt). (Sección "Fase 6".)
- **Fase 7 — Discovery:** buscar rutas con `common.txt` (o una lista propia), con recursión en
  directorios; los hallazgos van al Historial y al Sitemap. (Sección "Fase 7".)

**Tests automáticos de todo** (3 entornos):
```powershell
.\.venv-motor\Scripts\python.exe -m unittest tests.test_reglas tests.test_edicion_motor
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_edicion_interfaz tests.test_scope tests.test_decoder_comparer tests.test_intruder tests.test_integracion tests.test_descubrir
.\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo
```
Hoy: 26 (motor) + 90 (interfaz) + 10 (objetivo) = **126 tests en verde**.

**Pestañas al terminar las 7 fases:** Historial · Intercept · Repeater · Intruder · Discovery · Reglas · Scope ·
Sitemap · Decoder · Comparer.

---

## Qué probé yo y qué NO

**Probado por mí (funciona):**
- Motor + interfaz corriendo al mismo tiempo sobre la misma base: una petición nueva
  (#4) apareció en la página.
- La página carga (200) y escucha solo en `127.0.0.1`.
- La lógica sin pantalla: armar el texto desde la base, leerlo de vuelta,
  detectar/marcar parámetros (URL, formulario y JSON), y enviar de verdad a httpbin
  (GET, POST JSON, host inexistente, formato inválido).

- Resaltado, A1, A2 y A3 en Chrome real sin ventana (clicks automáticos), con una base
  temporal y un servidor local: nunca sobre tu `datos/mirador.db`.
- A2: el comando copiado se ejecutó de verdad en Git Bash, y el servidor recibió el mismo
  método, URL y body, con acentos, comillas y saltos de línea. También el aviso si el
  navegador rechaza copiar.
- A3: una base sin la columna nueva se actualizó sola, y las marcas sobrevivieron a un
  reinicio real del servidor.
- B1: el filtro encontró peticiones tapadas por 600 de ruido, rechazó dominios trampa
  (`ejemplo.com.malo.net`, `noejemplo.com`) y el campo sobrevivió a un reinicio real.
  También repetí las pruebas del resaltado, A1, A2 y A3: siguen pasando.
- Borrar: tacho, Cancelar, `Esc`, Borrar y Limpiar todo. Después de borrar busqué tokens
  en los bytes crudos de los archivos `.db` y `.db-wal`: no quedó ninguno. Con otra
  conexión abierta, como la del motor, una respuesta tardía no dio error y se siguió
  guardando. Las pruebas de todas las funciones anteriores siguen pasando.
- Interceptar: con **mitmproxy real**, Chrome real sin ventana para el panel y un cliente por
  el proxy. Soltar, Descartar, cola de 3 en desorden, apagar con frenadas, borrar una
  frenada, cliente que se va, otra petición que no espera a la frenada y reinicio del motor
  con una frenada. También HTTPS real con `example.com`, retenida 25 segundos.
  Las pruebas de todas las funciones anteriores siguen pasando.
- Match & Replace: con mitmproxy real. Header, body (también binario y con gzip) y URL,
  reglas rotas, orden, activar sin reiniciar y junto con Intercept. Con **Chrome real por
  el proxy**, `httpbin.org` por HTTPS recibió el User-Agent cambiado y `example.com` cargó bien.
  En una tanda fallaron la prueba de Intercept y la de A1 de forma intermitente. No guardé
  el error de Intercept. Solas pasaron, y en la tanda completa siguiente también.

**NO probado:**
- Tu base real con la versión nueva, tu tráfico real y httpbin.org: las pruebas A2, A3, B1
  y Borrar de arriba son las primeras con tus datos.
- Borrar con el motor real corriendo: lo simulé con una conexión abierta a la base.
- Interceptar con tu Chrome de mirador navegando de verdad: mi cliente de prueba fue un
  programa, no un navegador. Sitios con HTTP/2 y muchas peticiones juntas son lo que más
  conviene mirar en las pruebas B y D.
- El diálogo del Intruder y **Detener**.
- Pegar a mano en una ventana de Git Bash: lo ejecuté por programa, no con Paste.
  Si al pegar sale `event not found` o se corta, avisame.
- Si algo falla, mirá la ventana negra `mirador-interfaz`: ahí sale el error.

---

## Dudas y cosas incompletas (anotadas en vez de inventar)

1. **El proxy escucha en toda tu red (`*:8080`).** Cualquiera en tu wifi podría
   usarlo como proxy. No lo cambié porque dijiste que el motor quedara como está.
   Arreglo sugerido: en `mirador/motor/__main__.py` agregar `"--listen-host", "127.0.0.1",`
   a la lista de `mitmdump([...])`. (La interfaz sí la dejé solo en `127.0.0.1`.)
2. **Repeater y Intruder envían directo, no por el proxy.** Sus envíos se guardan en la
   base con su origen (`repeater` / `fuzzer`) y aparecen en el Historial. Como la tabla
   muestra las últimas 500, un Intruder muy largo empuja las más viejas fuera de la vista
   (siguen en la base).
3. **Headers que se recalculan al reenviar:** `Content-Length`, `Transfer-Encoding`,
   `Accept-Encoding`, `Connection` y `Proxy-Connection` no se mandan como están
   escritos. Los pone `httpx`. Si necesitás probar algo con esos headers exactos
   (por ejemplo, request smuggling), hoy no sirve.
4. **Siempre sale por HTTP/1.1**, aunque la original fuera HTTP/2.
5. **No verifica certificados** al reenviar (`verify=False`). Es a propósito para bug bounty.
6. **Bodies binarios** (imágenes, protobuf, archivos) no se pueden editar: se ven como
   `[contenido binario: N bytes]`. Si mandás eso al Repeater, se envía ese texto y no el original.
7. **"Copiar como curl" es para bash (Git Bash, Linux, Mac).** En PowerShell o CMD no anda:
   las comillas y `printf` son distintos, y en PowerShell 5.1 `curl` ni siquiera es curl.
   No agregué una versión para PowerShell porque no la pediste; si la querés, es otro botón.
8. **El comando va en una sola línea larga, a propósito.** Si tiene body, empieza con
   `printf ... | curl`. Así los acentos, las rutas y los saltos de línea llegan exactos en
   Windows; en varias líneas se rompían.
9. **El curl no es 100% idéntico al navegador:** no lleva los headers de la lista del
   punto 3 (los pone curl), y si la petición original no traía `User-Agent` o `Accept`,
   curl agrega los suyos. Headers con acentos pueden llegar mal en Windows (el body no).
10. **El curl lleva tus cookies y tokens** en texto plano: cuidado al pegarlo en un reporte o un chat.
11. **Bodies muy grandes:** no probé un comando enorme. La línea de comandos de Windows
    tiene un límite (unos 32 mil caracteres), pero el body va por `printf`, que no debería
    tener ese límite. Dudoso hasta probarlo.
12. **Con "Solo marcadas" prendido, una marcada vieja aparece igual**, aunque esté fuera de
    las últimas 500. Con el interruptor apagado no se ve si es más vieja que esas 500.
13. **Filas sin estrella en "Solo marcadas":** si la fila azul no está marcada, se oculta
    mientras el interruptor esté prendido, pero su detalle sigue abajo. Al apagarlo vuelve azul.
14. **Las marcas no tienen nota ni color a elegir:** es solo sí/no.
15. **Los textos del pie de la tabla siguen en inglés** ("Records per page"). No se tocó.
16. **El scope solo filtra lo que ves.** El motor sigue guardando todo: es la decisión
    tomada en B1. Lo malo: la base sigue creciendo con el ruido. Y no limita nada: el
    Repeater y el Intruder pueden enviar a cualquier dominio, aunque esté fuera del scope.
17. **Un dominio incluye todos sus subdominios.** `*.ejemplo.com` y `ejemplo.com` significan
    lo mismo, y no hay forma de excluir un subdominio. Mirá las reglas del programa de
    bug bounty: si uno está prohibido, el scope no te lo va a frenar.
18. **El scope se compara solo por dominio:** no distingue puerto, ruta ni http/https.
19. **Dominios con acentos o ñ** (ej: `españa.com`) no los probé. El tráfico suele traerlos
    en otro formato (`xn--...`), así que capaz haya que escribirlos así.
20. **Velocidad con bases grandes:** con tus 478 filas tarda 10 ms. Medí solo eso. Si crece
    en proporción, con 20 mil filas serían unos 0,4 segundos en cada refresco: dudoso
    hasta probarlo, y solo mientras "Solo scope" esté prendido.
21. **El campo Scope se comparte** entre pestañas del navegador, pero una pestaña ya abierta
    no ve el cambio hasta que aprietes `F5`.
22. **OneDrive puede tener copias de lo que borrás.** La carpeta está dentro de OneDrive:
    si sincroniza `datos/mirador.db`, en la nube y en su historial de versiones pueden
    quedar copias viejas con cookies y tokens. mirador no llega ahí. Conviene excluir
    `datos/` de OneDrive o mover mirador a una carpeta que no se sincronice.
23. **Borrar no alcanza a otros lugares:** el texto que ya mandaste al Repeater o al Intruder
    sigue en esas pestañas hasta recargar, y lo que copiaste como curl sigue en tu portapapeles.
    Tampoco borra el disco a bajo nivel: un SSD puede guardar copias internas.
24. **Limpiar todo no frena la captura:** si el Chrome de mirador sigue abierto, entran
    peticiones nuevas enseguida.
25. **Con dos pestañas del panel abiertas:** si borrás una fila en una, la otra deja de
    verla, pero conserva su detalle en pantalla hasta que elijas otra.
26. **Borrar una fila suelta no achica el archivo:** el espacio se reutiliza después.
    Solo **Limpiar todo** lo achica. Si el motor justo está escribiendo, puede quedar sin
    achicar, y si no se pudo limpiar del todo sale un aviso naranja. Ese caso no lo pude
    provocar en las pruebas.
27. **No hay borrar varias filas a la vez** ni "borrar lo filtrado": solo una fila o todo.
28. **Base muy grande:** Limpiar todo no se probó con tu base real de unos 77 MB. La interfaz
    puede quedar quieta unos segundos mientras termina: dudoso hasta probarlo.
29. **Interceptar frena TODO lo que pasa por el proxy**, como pediste, también el ruido de
    Chrome (Google, actualizaciones). Con el interruptor prendido, muchas páginas piden
    decenas de cosas y hay que soltarlas de a una. No hay "soltar todas" ni "frenar solo
    el scope": no estaban pedidos. Por ahora, apagar el interruptor suelta todo.
30. ~~No se puede editar la petición frenada.~~ Desde la Fase 2 sí (ver "Fase 2 — Intercept: editar").
31. **Solo frena peticiones HTTP, no respuestas.** Los mensajes de un WebSocket ya abierto
    ahora **sí se capturan y se frenan**: cada frame aparece en el Historial (`WS→` ida,
    `WS←` vuelta) con su contenido, se puede mandar al Comparer, y con Interceptar prendido
    (el mismo interruptor) se frena para editar el contenido y hacer Forward/Drop. Ojo: con
    Interceptar prendido se frenan todos los frames del chat, de a uno.
32. **Repeater y Intruder no se frenan:** envían directo, sin pasar por el proxy.
33. **"Descartar" le corta la conexión al navegador:** por eso Chrome muestra un error. Las
    peticiones por HTTP/2 pueden verse distinto. Lo probé con HTTP/1.1, no con Chrome.
34. **Frenar mucho tiempo:** retuve una petición HTTPS 25 segundos y funcionó. Con esperas
    largas, el navegador o el servidor pueden cortar por su cuenta: dudoso, no lo medí.
35. **Si el navegador cierra la pestaña** mientras está frenada, la petición queda como
    `descartada` y no sale.
36. **Dos pestañas del panel:** comparten el interruptor y la cola, porque salen de la base.
37. **El proxy escucha en toda tu red** (punto 1). Con Interceptar prendido, también se
    frenaría el tráfico de otro aparato que lo use.
38. **Si el motor está apagado**, el interruptor se puede prender pero no frena nada.
    No hay aviso de "motor apagado".
39. **Editar `addon.py` con el motor prendido lo recarga solo.** mitmproxy recarga ese archivo,
    pero no el resto del código. Eso pasó el 31/10 a las 10:17: el motor abierto siguió con
    la versión vieja de la base, y lo más probable es que deje de guardar peticiones hasta
    reiniciarlo (no lo confirmé en su ventana). Tu última fila guardada es de las 10:16:40.
    Regla: después de cambiar código del motor, siempre reiniciar. La recarga también
    apaga Interceptar.
40. **Las reglas actúan en todos los sitios:** no respetan el scope. No estaba pedido.
41. **Se guarda solo la versión modificada,** no la original. La fila dice `(regla)`, pero
    no se puede ver qué decía antes. Si necesitás el original como evidencia, desactivá la regla.
42. **Solo cambian peticiones, no respuestas.** Y Repeater y Intruder no pasan por las reglas.
43. **No se puede agregar un header nuevo:** solo cambiar o eliminar uno existente. Para
    eliminarlo, busca la línea entera y dejá **Reemplaza por** vacío.
44. **En headers, la búsqueda ignora mayúsculas; en body y URL, no.** En headers mira la
    línea `Nombre: valor`, de a una. Si el resultado queda sin `:`, esa regla se saltea.
45. **Con Regex, `.` no cruza saltos de línea,** y para usar un grupo se escribe `\1`.
    Sin Regex, todo se toma como texto literal.
46. **Una regla rota se saltea** y la petición sigue sin ese cambio. El aviso sale solo en la
    ventana negra del motor (`!!! regla #N salteada`), no en el panel.
47. **Las reglas se aplican en orden, de arriba abajo,** y cada una ve el resultado de la
    anterior. No se pueden reordenar ni editar: hay que borrar y volver a crear.
48. **Una regex muy pesada** sobre un body grande puede frenar el proxy. No lo medí.
49. **Cambiar el host con una regla de URL:** lo probé en HTTP local. En HTTPS no lo probé.
50. **En la ventana del motor verás** `Lowercased 'User-Agent' header...`: es mitmproxy
    adaptando el nombre a HTTP/2, y es normal. A veces también puede salir un
    `ConnectionResetError` de `asyncio` cuando una conexión se corta: no viene de mirador.
51. **El tacho de una regla no pide confirmación,** porque una regla se vuelve a crear fácil.
7. **Intruder** (actualizado en la Fase 5: ya tiene varias posiciones y los 4 modos; ver esa sección):
   - ~~una sola posición~~ ahora varias, con Sniper/Battering ram/Pitchfork/Cluster bomb,
   - envíos de a uno (sin paralelismo; sí hay límite de "máx. por segundo"),
   - no carga listas desde archivo (hay que pegarlas),
   - en JSON solo detecta campos del primer nivel (para otros, marcá con `§` a mano).
8. **La tabla muestra las últimas 500 peticiones.** El filtro busca solo entre esas.
9. **Pantallas grandes:** las respuestas de más de 200 KB se ven recortadas (con aviso).
10. **Datos de prueba:** en `datos/mirador.db` quedaron las peticiones #1 a #4 de mis
    pruebas. No borré la base, como pediste. Si querés empezar de cero, borrala con
    todo apagado.
11. **HTTPS:** para ver tráfico HTTPS del navegador hay que instalar el certificado de
    mitmproxy (con el motor corriendo y el navegador usando el proxy, entrá a http://mitm.it).
12. ~~No hice ningún commit de git.~~ Desde la Fase 0 hay repo de git (ver Fase 0 → Parte 1).

---

## Intruder — wordlists incluidas (cierra DISC-1)

**Qué hace:** en **Intruder > Payloads**, al lado de **Load from file**, hay un botón
**Load bundled list** con un menú: **hidden-files.txt** (la lista chica de archivos ocultos) y
**common.txt** (SecLists). Carga la lista en el set elegido, igual que si fuera un archivo.
Las listas son las mismas de Discovery (se leen con el mismo código, no hay copia).

**Pasos**
1. Arrancá mirador y el objetivo local (`.\.venv-objetivo\Scripts\python.exe -m objetivo`).
2. En History, click derecho en cualquier GET a `127.0.0.1:5000` → **Send to Intruder**.
3. En **Positions**, dejá la primera línea como `GET /§x§ HTTP/1.1` (seleccioná `x` → **Add §**).
4. En **Payloads**, apretá **Load bundled list → hidden-files.txt**.
   - [ ] Sale el aviso "Loaded N payloads from 'hidden-files.txt'" y la caja se llena (`.env`, `.git/HEAD`...).
   - [ ] **Payload count** y **Request count** se actualizan.
5. **Load bundled list → common.txt**: [ ] reemplaza la lista por la grande (unas 4700).
6. Volvé a hidden-files, **Start attack**: [ ] las rutas con `/` (ej `.git/HEAD`) salen sin
   codificar la barra (URL-encode deja `/` tal cual).

**Lo que probé yo:** tests de interfaz OK (incluye uno nuevo que verifica que las listas del menú
existen y cargan). **No** hice click en la interfaz.

---

## Issues — Clear all y tacho por fila (como en History)

**Qué hace:** en **Issues**, arriba a la derecha, hay un botón rojo **Clear all**, y cada fila
tiene un tacho al final. Los dos piden confirmación antes de borrar.
- **Clear all** borra **todos** los issues (también los ocultos por filtros o "Hide dismissed").
- **No toca el historial:** las peticiones siguen en HTTP history.
- Las peticiones ya revisadas **no se vuelven a escanear**, así que lo borrado no reaparece solo.
  Solo el tráfico nuevo que navegues genera issues nuevos.

**Pasos**
1. Arrancá mirador y navegá un poco el objetivo local hasta tener varios issues.
2. Click en el **tacho** de una fila → **Cancel**: [ ] no se borra nada.
3. Tacho → **Delete**: [ ] desaparece esa fila y sale "Issue #N deleted". Si era la que tenías
   abierta abajo, [ ] el detalle se vacía.
4. **Clear all** → [ ] el aviso dice cuántos se van a borrar → **Delete**: [ ] la tabla queda vacía.
5. Andá a **HTTP history**: [ ] las peticiones siguen ahí.
6. Volvé a Issues sin navegar nada: [ ] sigue vacía (no re-escanea lo viejo).
7. Navegá una página nueva del objetivo: [ ] aparecen issues solo de ese tráfico.
8. Con Issues ya vacía, **Clear all**: [ ] avisa "There are no issues to clear".

**Lo que probé yo:** tests de interfaz OK (350, incluye uno nuevo que verifica que Clear all borra
todos los issues y deja el historial). **No** hice click en la interfaz.

**Duda**
- **ISS-1.** Si querés **volver a escanear** el historial viejo después de limpiar (por ejemplo, tras
  agregar detectores nuevos), hoy no hay botón para eso. Se puede sumar un "Re-scan history".

---

## Discovery — Batch from Scope (Discover de todos los dominios importados)

**Qué hace:** en **Discovery > Discover** hay una sección plegable nueva, **Batch from Scope**.
- **Load targets from Scope** arma la lista de objetivos desde tus reglas de *include*:
  - host exacto (`app.site.com`) → `https://app.site.com/` (o el esquema/puerto que viste en el historial);
  - comodín (`*.site.com`) → el dominio raíz **+ los subdominios que ya aparecen en tu historial**.
    No adivina subdominios: si todavía no navegaste ninguno, solo usa la raíz y lo avisa abajo;
  - lo que cae en una regla de *exclude* o es "solo ruta" (`/api`) queda en **Skipped** con el motivo.
- Cada objetivo tiene un perfil **Web** o **API**, con la columna **Why** que explica por qué:
  - **API** si el host tiene `api`, `graphql`, `gql`, `rest`... como parte del nombre (`api.site.com`, `site-api.com`),
    si la regla apunta a `/api`, `/v1`, `/graphql`, o si 60% o más de sus respuestas en el historial son JSON (mínimo 3);
  - si no, **Web**. Lo cambiás a mano con **Set Web / Set API** sobre las filas tildadas.
- **Web wordlist** (por defecto `common.txt`) y **API wordlist** (por defecto `api.txt`, lista nueva chica:
  versiones, swagger/openapi, graphql, health, actuator, `.well-known`). Con
  **+ hidden-files.txt** se suma esa lista a todos.
- **Only rules that pay bounty** deja solo los objetivos de reglas marcadas "Pays".
- **Start batch** corre los tildados **uno tras otro** con los ajustes del formulario de arriba
  (Method, headers, status codes, recursión, Threads, Max per second). Los hits caen en la misma
  tabla de siempre; el progreso dice `target 3/8 · URL · hechas/total`. **Stop** corta todo el lote.
  Si un host no responde, se anota como `failed` y sigue con el próximo.

**Pasos (con el objetivo local)**
1. En **Scope**, agregá como include `127.0.0.1` (y si querés probar el perfil API, también
   `http://127.0.0.1:5000/api`). Navegá un poco el objetivo con el Chrome del proxy.
2. **Discovery > Discover** → abrí **Batch from Scope** → **Load targets from Scope**.
   - [ ] Aparece la tabla con las bases, el perfil, el motivo, la regla, **Seen** y **Bounty**.
   - [ ] La de `/api` sale como **API** ("scope path /api looks like an API").
   - [ ] El contador dice "N targets selected · ~M requests".
3. Destildá una fila: [ ] baja el contador. Tildá una **Web** → **Set API**: [ ] cambia a API con
   "set by hand" y el contador se recalcula con la otra lista.
4. Subí **Max per second** a algo bajo (ej. 20) y **Recursion** a 0 para la prueba → **Start batch**.
   - [ ] El progreso avanza objetivo por objetivo y la tabla de abajo se llena.
   - [ ] Al terminar: "finished: N hits ... · X/X targets".
5. Probá **Stop** a mitad: [ ] "stopped ... · k/N targets".
6. Con un CSV importado que tenga `*.algo.com` sin haber navegado subdominios: [ ] en **Skipped**
   dice "wildcard: no subdomains seen in history yet, only the root domain is used".

**Ojo con programas reales:** esto manda muchas peticiones a todos los hosts tildados. Antes de
correrlo, mirá las reglas del programa (rate limit, si permiten fuzzing automático) y usá
**Max per second**. Los objetivos salen solo de tus reglas de include y los directorios nuevos
solo se exploran si siguen en scope.

**Lo que probé yo:** tests de interfaz OK (367; 17 nuevos en `tests.test_discover_lote`, incluido un
lote punta a punta contra servidores locales con un host caído en el medio y el Stop) y el armado de
objetivos sobre una copia de solo lectura de tu base. **No** hice click en la interfaz (la tenías abierta
y no la cerré).

**Dudas**
- **LOTE-1.** Los subdominios de un comodín salen solo del historial. Si querés que además los busque
  (enumeración de subdominios por DNS / certificados), es otra fase aparte.
- **LOTE-2.** El perfil es por host completo. Un host mixto (web en `/` y API en `/api`) sale como Web;
  para fuzzear la API agregá la regla con la ruta (`https://site.com/api`) o usá **Set API**.
- **LOTE-3.** Los objetivos no se guardan: se recalculan cada vez que apretás **Load targets from Scope**.

---

## Discovery — barra de progreso y Status por objetivo del lote

**Qué hace:**
- **Barra de progreso** naranja debajo de Start/Stop: aparece mientras corre una búsqueda (simple o
  lote) y queda con el valor final al terminar. En el lote también hay una copia abajo de la tabla
  de objetivos. Avanza por objetivo: los terminados cuentan entero, el que corre por lo que lleva.
  Con recursión el total crece cuando aparece un directorio, así que puede **retroceder un poco**: es real.
- **Columna Status** en la tabla de **Batch from Scope**, con chip de color:
  - gris **pending** → azul **running 37% · 2 hits** (con barrita) → verde **done · 5 hits · 1 err**;
  - rojo **failed** si el host no respondió en absoluto;
  - naranja **stopped · N hits** el que cortaste con Stop; gris claro **not run** los que no llegaron a arrancar.
- Una búsqueda simple nueva limpia los Status del último lote.

**Pasos**
1. Armá el lote como en la sección anterior (Load targets from Scope), con 2–3 objetivos,
   **Recursion** 0 y **Max per second** bajo (ej. 10) para que se vea avanzar.
2. **Start batch**: [ ] aparecen las dos barras; [ ] el primer objetivo pasa a azul "running X%"
   con su barrita y los demás quedan "pending".
3. [ ] Al terminar cada uno pasa a verde "done · N hits" y arranca el siguiente.
4. Repetí y apretá **Stop** a mitad: [ ] el que corría queda naranja "stopped", [ ] los que faltaban
   "not run", [ ] la barra queda donde llegó.
5. Recargá el navegador durante un lote: [ ] la barra y los Status siguen (el lote vive en el servidor);
   las filas aparecen después de **Load targets from Scope**.
6. Corré una búsqueda simple (Start de arriba): [ ] la barra de arriba avanza; [ ] los Status del
   lote se vacían.

**Lo que probé yo:** tests de interfaz OK (370; nuevos: avance, etiquetas, avance general y el estado
final de cada objetivo en el lote punta a punta, incluido Stop → "not run"). **No** hice click en la interfaz.

---

## New project — borrar todo y empezar de cero (con backup)

**Qué hace:** arriba a la derecha, al lado del switch de dark mode, hay un botón **New project**.
Abre una ventana con 4 tildes, todos marcados, con cuánto hay de cada cosa:
- **HTTP history** (también WebSockets y los hits de Discover/Repeater/Intruder);
- **Issues** (si el historial está tildado, este queda tildado y bloqueado: los issues apuntan a peticiones del historial);
- **Scope rules** y el cuadro **"Outside mirador's reach"**;
- **Match and replace rules**.

**Back up and delete:**
1. **Primero** copia la base entera a `datos/backups/mirador-AAAAMMDD-HHMMSS.db`. Si la copia falla, **no se borra nada**.
2. Después borra lo tildado, pisando con ceros lo borrado, como el Clear all de History.
3. Muestra dónde quedó el backup y cuánto borró de cada parte, con un botón **Reload** para ver todas las pestañas vacías.

**Nunca se borran** los ajustes: dark mode, scanner on/off e Intercept on/off.

Si hay un Discover corriendo, no deja abrirla: pedí Stop antes. Si había algo frenado en Intercept, el motor
no lo envía (es el mismo comportamiento que ya tenía Clear all). El motor no se tocó.

**Pasos**
1. Con algo de historial, issues y reglas de Scope, apretá **New project**:
   [ ] la ventana muestra los números de cada parte.
2. Destildá **HTTP history**: [ ] **Issues** se puede destildar; volvé a tildar historial: [ ] Issues se tilda y bloquea.
3. Destildá **Scope rules** (para conservar el programa) → **Back up and delete**:
   [ ] dice "Done. Backup saved in: ...\datos\backups\mirador-....db" y lo borrado por parte.
4. **Reload**: [ ] History, Issues y Discover vacíos; [ ] Scope conserva sus reglas; [ ] el dark mode sigue igual.
5. Mirá la carpeta `datos\backups\`: [ ] está el archivo, del tamaño de la base anterior.
6. Con un Discover corriendo, apretá **New project**: [ ] avisa "A discovery is running: stop it first".

**Cómo volver atrás (restaurar un backup):** cerrá mirador (las dos ventanas negras), copiá el backup
encima de `datos\mirador.db` (borrando antes `datos\mirador.db-wal` y `datos\mirador.db-shm` si existen)
y volvé a abrir mirador.

**Lo que probé yo:** tests OK (376 de interfaz, 6 nuevos en `tests.test_proyecto`: backup con todo adentro,
dos backups que no se pisan, borrar todo conservando ajustes, historial arrastra issues, partes sueltas;
38 de motor). **No** hice click en la interfaz.

**Dudas**
- **PROY-1.** La restauración es a mano (pasos de arriba). Si la querés como botón, se puede sumar,
  pero hay que hacerlo con el motor apagado.
- **PROY-2.** Los backups no se borran solos: van sumando en `datos/backups/`. Están fuera de git (datos/ está en .gitignore).
- **PROY-3.** Si había un ataque del Intruder corriendo en otra pestaña, sus resultados nuevos siguen entrando al historial vacío.

---

## Settings — rueda de configuración (Dark mode)

**Qué hace:** el switch chiquito de dark mode de arriba a la derecha se reemplazó por una **rueda de
Settings**, al lado de **New project**, como la tuerca de runa. Abre una ventana **Settings** con:
- **Dark mode** (on/off). Se aplica al instante y se guarda en la base (ajustes): sigue igual al
  reiniciar mirador y **New project** no lo borra.
- Aclaración: es solo el **panel de mirador**. El **Chrome del proxy** no tiene el modo forzado por
  mirador (lo revisé: ni `mirador.bat` ni el perfil `C:\mirador-chrome` tienen flags o tema oscuro).
  Sigue su propia apariencia (`chrome://settings/appearance` → **Mode**) o el tema de Windows.

**Pasos**
1. Reiniciá la interfaz. Arriba a la derecha: [ ] está **New project** y al lado la rueda; [ ] ya no está el switch suelto.
2. Rueda → apagá **Dark mode**: [ ] el panel pasa a claro al instante. **Close**.
3. Recargá la página (F5): [ ] sigue en claro. Cerrá y abrí mirador: [ ] sigue en claro.
4. Rueda → prendelo: [ ] vuelve a oscuro.
5. Abrí el panel en dos pestañas, cambiá en una y abrí la rueda en la otra: [ ] el switch muestra el valor actual.

**Lo que probé yo:** tests OK (377; nuevo: guardar/leer el tema y que sobrevive a New project). **No** hice
click en la interfaz.

**Duda**
- **CONF-1.** Si lo que querías era cambiar el tema del **Chrome del proxy** desde mirador, se puede sumar
  a esta ventana una opción que `mirador.bat` lea al abrir Chrome. Avisame.

---

## Discover / Issues — ver Request/Response sin ir al HTTP history + lote que se retoma

### A. Request / Response en el mismo lugar
**Qué cambió:** al elegir un hit en **Discover** o un issue en **Issues**, abajo aparece un plegable
**Request / Response**, abierto, con la petición y la respuesta **crudas completas** (headers + body),
igual que en el historial. Ya no hace falta **Show in HTTP history** (sigue estando, por si lo querés).
En Discover reemplaza al viejo plegable "Response headers".

**Pasos**
1. Discover → click en un hit: [ ] abajo, después de la vista previa, está **Request / Response** abierto,
   con los headers de la petición y de la respuesta. [ ] No te cambia de pestaña.
2. Issues → click en un issue: [ ] debajo de Evidence/Test está **Request / Response** con todo.
3. Plegalo y desplegalo: [ ] no navega a ningún lado.

### B. La tabla de Discover y el lote sobreviven a reiniciar
**Qué cambió:**
- La **tabla de resultados** de Discover (simple o lote) se guarda en la base a medida que aparecen hits:
  al reiniciar la interfaz vuelve igual, con el último texto de progreso. Se vacía al arrancar otra búsqueda.
- El **lote** (Batch from Scope) se guarda al apretar Start batch (objetivos + ajustes + listas) y cada
  objetivo guarda su estado al cambiar y cada 2 segundos mientras corre.
- Al volver (o después de un **Stop**), en **Batch from Scope** aparece un aviso amarillo:
  **"Unfinished batch: 3/8 targets finished, 12 hits saved."** con **Resume** y **Discard**.
  - **Resume**: vuelve a poner en el formulario los ajustes guardados y corre **solo lo que faltaba**.
    Los terminados (done/failed) no se repiten. El que se cortó en el medio **arranca de nuevo desde
    su principio**: sus hits viejos salen de la tabla (los vuelve a encontrar) y siguen en el HTTP history.
  - **Discard**: olvida el lote (la tabla de hits queda).
- **Stop** ahora funciona como pausa: después podés **Resume**.
- **New project** con historial tildado borra también esto.

**Pasos**
1. Batch from Scope con 3+ objetivos, **Max per second** bajo (ej. 5) → **Start batch**.
2. Cuando el 1º esté **done** y el 2º **running**, cerrá la interfaz (Ctrl+C en su ventana negra) y abrila de nuevo.
3. Discovery > Discover: [ ] la tabla de hits está como antes; [ ] **Batch from Scope** se abre solo,
   con el aviso "Unfinished batch: 1/3 targets finished..."; [ ] la tabla de objetivos muestra el 1º **done**
   y el 2º **stopped**.
4. **Resume**: [ ] el progreso dice "resuming batch: 2 of 3 targets left"; [ ] el 1º no se vuelve a correr;
   [ ] el 2º arranca de 0; [ ] al final todos **done** y el aviso desaparece.
5. Repetí con **Stop** en vez de cerrar: [ ] aparece el aviso; **Resume** sigue.
6. **Discard**: [ ] el aviso se va y no vuelve al recargar.
7. Búsqueda simple (Start de arriba): [ ] la tabla se vacía y se llena con la nueva; recargá: [ ] sigue la nueva.

**Lo que probé yo:** tests OK (384 de interfaz, 38 de motor). Nuevos: qué se retoma y qué no, el
estado "running" que vuelve como "stopped", guardar/leer el lote en la base, un lote punta a punta que
guarda su estado y sus hits, y un **corte simulado + Resume** que saltea el terminado y no duplica hits.
También la migración sobre una copia de tu base (tablas nuevas, nada roto). **No** hice click en la interfaz.

**Dudas**
- **LOTE-4.** Retomar es **por objetivo**: el que se cortó a la mitad empieza otra vez desde su principio.
  Para que siga desde la palabra exacta habría que guardar el avance de cada palabra (y de la recursión);
  se puede, pero es bastante más complejo. Si los objetivos son muy grandes, avisame.
- **LOTE-5.** Si el objetivo cortado se vuelve a correr, sus hits de antes quedan **dos veces en el HTTP
  history** (la tabla de Discover no se duplica).

## Issues — filtro "In scope only"

El proxy también ve los terceros que carga cada página (publicidad, analítica, CDNs) y sus avisos
tapaban los del objetivo. Ahora Issues tiene el switch **In scope only**, prendido por defecto.
Solo oculta: no borra nada, y el escáner sigue revisando todo. No toca el motor.

**Pasos** (reiniciar la interfaz antes)
1. Con reglas de incluir en Target > Scope, abrí **Issues**: [ ] solo hay URLs en scope; [ ] el resumen
   cuenta solo esas y termina en "N out of scope hidden".
2. Apagá **In scope only**: [ ] aparecen todas. Prendelo: [ ] se vuelven a ocultar.
3. Cambiá una regla en Scope y volvé a Issues: [ ] la tabla ya está actualizada, sin recargar.
4. Sin reglas de incluir activas: [ ] se ven todos y el resumen dice "no include rules in Scope: showing all".

**Ojo:** **Clear all** borra también los ocultos por el filtro (el cartel de confirmación lo dice).

**Lo que probé yo:** tests OK (397 de interfaz, 38 de motor) y la pestaña real con una base temporal,
cambiando los switches y las reglas desde código. **No** hice clicks en un navegador.

## Issues — Review with AI, fase 1: censura y vista previa

Primer paso del segundo check con IA. El botón **Review with AI** (en el detalle de un issue) arma el
texto que recibiría la IA, con los datos sensibles reemplazados por marcadores (`<cookie-1>`), y lo
muestra. **Todavía no hay ninguna IA conectada: no se manda nada.** No toca el motor ni la base.

**Pasos** (reiniciar la interfaz antes)
1. Issues > click en un issue en scope > **Review with AI**: [ ] se abre la vista previa; [ ] arriba dice
   cuántos valores se censuraron y de qué tipo.
2. Compará con **Request / Response**: [ ] cookies, tokens y emails no aparecen; [ ] sí se ven los nombres
   de las cookies y parámetros, y atributos como `SameSite`.
3. Buscá datos tuyos (nombre, email, teléfono): [ ] no están. Si queda algo, anotá en qué campo.
4. Apagá **In scope only** y abrí un issue de un tercero: [ ] el botón está gris y dice "Out of scope".
5. [ ] El **State** del issue no cambia.

**Lo que probé yo:** tests OK (423 de interfaz, 38 de motor), la vista previa en la pestaña real con una
base temporal, y un control sobre una base real que solo imprime conteos: ninguna cookie de 8 o más
caracteres, header Authorization, email ni JWT quedó a la vista. **No** hice clicks en un navegador.

**Límites**
- **IA-1.** La censura es por patrones: un nombre propio suelto en el HTML ("Hola Ana") **no** se detecta.
- **IA-2.** De cada body se analizan los primeros 300.000 caracteres y se muestra una parte, cerca de la
  evidencia si se la encuentra. Lo que queda afuera se avisa en el texto.
- **IA-3.** Con un body enorme la interfaz puede trabarse uno o dos segundos.

## Issues — Review with AI, fase 2: Claude, de a un issue

La vista previa ahora tiene **Send**: le manda ese texto censurado a Claude y muestra su opinión
(`Likely real`, `Needs manual check`, `Not reportable`, `Likely false positive`), el porqué y qué probar.
Usa `claude -p` con la **suscripción** (nunca API), modelo `sonnet`, **sin herramientas**. La guía está
en `.claude/skills/revisar-issue/SKILL.md`: se puede editar sin tocar código.
La IA **solo opina**: no cambia el **State** ni manda peticiones al sitio. No toca la captura ni el
Intercept; la base suma 4 columnas en `hallazgos` y se migra sola.

**Pasos** (reiniciar la interfaz antes)
1. Issues > un issue en scope > **Review with AI** > leer el texto > **Cancel**: [ ] no pasa nada.
2. De nuevo, **Send**: [ ] dice "The AI is reviewing this issue..."; [ ] en unos segundos aparece
   **AI opinion** con el porqué; [ ] la columna **AI** muestra el veredicto; [ ] **State** no cambió.
3. Mientras revisa, abrí otro issue: [ ] no te saca de ahí cuando termina.
4. Recargá la página: [ ] la opinión sigue. **Review again with AI** la reemplaza.
5. Issue fuera de scope: [ ] botón gris con el motivo.

**Lo que probé yo:** tests OK (436 de interfaz, 38 de motor). En la pestaña real, con base temporal en el
esquema viejo y motor simulado: Cancel, Send, error de Claude, y sacar el sitio del scope con la vista previa
abierta (no se manda). Con **Claude real**, 4 casos inventados: XSS plantado -> probable; CSRF en métricas ->
falso positivo; CSRF en cambio de email -> probable; XSS con un comentario que le pide marcar falso positivo ->
probable, y avisó del intento. Tardó entre 7 y 10 s cada uno. **No** mandé tráfico real ni hice clicks en un navegador.

**Límites**
- **IA-4.** Cuatro casos no miden qué tan seguido acierta. Tomalo como una opinión, no como prueba.
- **IA-5.** Si se cierra la interfaz mientras revisa, esa opinión se pierde y hay que pedirla de nuevo.

## Issues — Review with AI, fase 3: revisar todos en tanda

Botón **Review all with AI (N)** arriba de la tabla, a la derecha. Revisa los issues que muestran los
filtros (de todas las páginas de la tabla) que estén en scope, en State `nuevo` y sin opinión de la IA.
Van de a uno y cada opinión se guarda al llegar. Sigue sin cambiar el **State**. No toca el motor.

**Pasos** (reiniciar la interfaz antes)
1. Issues > **Review all with AI**: [ ] dice cuántos son; [ ] el selector muestra el texto de cada uno.
2. **Cancel**: [ ] no se manda nada. De nuevo, **Send all**: [ ] "AI reviewing 1 of N..." y la columna
   **AI** se va llenando sola.
3. **Stop** a mitad: [ ] termina el que está en curso y para; [ ] lo hecho queda; [ ] el número del botón
   bajó y al apretarlo sigue con los que faltan.
4. Recargá la página mientras corre: [ ] sigue avanzando.
5. Filtrá por **Medium**: [ ] el número del botón cuenta solo esos.

**Lo que probé yo:** tests OK (444 de interfaz, 38 de motor) y la pestaña real con base temporal y motor
simulado: vista previa, Cancel, Send all, Stop, retomar. **No** corrí una tanda con Claude real ni hice
clicks en un navegador.

**Límites**
- **IA-6.** Si se acaba la cuota o se vence la sesión, la tanda se corta y lo dice. También con 3 fallas seguidas.
- **IA-7.** Cerrar la interfaz corta la tanda. Lo revisado queda; el resto se pide de nuevo con el botón.

## Issues — Review with AI, fase 4: del veredicto al test manual

Ahora la IA, además de opinar, puede devolver una "receta" de prueba. Si la hay, en el resultado aparece
**Set up test in Repeater** o **Set up test in Intruder**: Mirador aplica la receta sobre la petición
REAL (con las cookies de verdad) y deja esa pestaña lista. La IA solo describe cambios por NOMBRE de
campo (sacar un header, poner un Origin, marcar un parámetro con § y cargar payloads); nunca escribe
secretos. **No se manda nada**: enviar sigue siendo manual, con el aviso de scope de siempre.

**Pasos** (reiniciar la interfaz antes)
1. Review with AI sobre un issue en scope. Si la opinión trae un botón **Set up test in ...**, apretalo.
2. Repeater: [ ] la petición quedó con los cambios (ej: `Origin` nuevo, sin el header de token) y con
   tus cookies reales; [ ] nada se envió hasta que apretás Send.
3. Intruder (ej: open-redirect): [ ] el parámetro quedó entre §; [ ] los payloads están en Payload set 1;
   [ ] el modo es el sugerido; [ ] Start attack queda a tu criterio.
4. Issue fuera de scope: [ ] el botón avisa y no arma nada.

**Lo que probé yo:** tests OK (458 de interfaz, 38 de motor). En la pestaña real con base temporal y
motor simulado: receta de CSRF -> Repeater (Origin puesto, token quitado, cookie real intacta, parsea);
receta de open-redirect -> Intruder (§ + payloads + modo); fuera de scope no arma; 0 peticiones nuevas.
Con **Claude real**, un open-redirect inventado: eligió Intruder, marcó `next`, dio 4 payloads de bypass
y una buena nota; al aplicarla, el template quedó con § y la cookie real. **No** hice clicks en un navegador.

**Límites**
- **IA-8.** La receta es una sugerencia: revisá la petición antes de Send, sobre todo si cambia estado.
- **IA-9.** Un `param-set`/`posicion` sobre un parámetro que no está en la petición no hace nada (se ignora).

## Repeater — Ask AI to set up a test

El Repeater suma el botón **Ask AI to set up a test**: censura la petición que tengas cargada, se la
manda a la IA pidiéndole SOLO una receta (sin veredicto) y la aplica sobre la petición real de la caja.
Sirve para cualquier request, no solo los de Issues. Sigue sin enviar nada al objetivo.

**Pasos** (reiniciar la interfaz antes)
1. Cargá una request en el Repeater (desde Historial/Issues o a mano) y apretá **Ask AI to set up a test**.
2. [ ] Se abre la vista previa con el texto censurado y Cancel/Send arriba. **Cancel**: no pasa nada.
3. **Send**: [ ] si es un test de un request, la caja queda con los cambios aplicados y tus cookies reales;
   [ ] si es de lista, se abre el Intruder con § y payloads. Nada se envió.
4. Una request sin nada claro que probar: [ ] avisa que la IA no sugirió test.

**Lo que probé yo:** tests OK (462 de interfaz, 38 de motor). Repeater con click real y motor simulado:
la receta se aplicó a la caja (Origin puesto, token quitado, cookie real intacta) y al motor viajó el
texto censurado (sin el secreto). Con **Claude real**, un perfil con `user_id`: propuso Intruder con
payloads de ids cercanos; se normalizó el `param-set` vacío a posición y el § quedó puesto. **No** hice
clicks en un navegador.
