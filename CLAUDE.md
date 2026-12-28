# CLAUDE.md — instrucciones para trabajar en mirador

> Este archivo es para el agente (Claude). Dice **cómo** se trabaja en este repo.
> El **qué** y el **por qué** del producto están en [SPEC.md](SPEC.md). El detalle de
> features de cara al usuario está en [README.md](README.md), y los pasos de prueba
> manual en [PRUEBAS.md](PRUEBAS.md).

## Qué es

Clon casero de Burp Suite para **bug bounty manual**, en Python. Intercepta HTTP/HTTPS,
guarda todo en SQLite y da una UI web local para inspeccionar, interceptar, modificar,
reenviar y fuzzear tráfico. No busca ser Burp entero: cubre el flujo manual.

## Arquitectura (ya decidida, no se discute)

```
 Navegador ──► mitmproxy (8080) ──► Sitio
                   │
                   ▼
             SQLite (datos/mirador.db)
                   ▲
                   │
             NiceGUI (127.0.0.1:8081)
```

- **Motor** (`mirador/motor/`): addon de mitmproxy. Corre en `.venv-motor`.
- **Guardado** (`mirador/guardado/`): capa SQLite, Python puro. La usan ambos entornos.
- **Interfaz** (`mirador/interfaz/`): UI NiceGUI, un módulo por pestaña. Corre en `.venv-interfaz`.
- **Config** (`mirador/config.py`): puertos y ruta de la base. Python puro, lo usan ambos.
- Motor e interfaz **se comunican SOLO por SQLite**. Sin FastAPI, sin CORS, sin HTTP entre ellos.
- Dos venv separados porque motor e interfaz necesitan versiones incompatibles de `h11`.
- Windows + Python 3.10.

## Convenciones y reglas de diseño

Derivadas de SOLID, dichas en concreto para este proyecto (sin sobre-ingeniería):

1. **Lógica pura separada de la UI.** Si algo tiene lógica testeable, va en su propio
   módulo sin NiceGUI, y la UI lo consume. Ejemplo bueno: `git_dump.py` (lógica, testeable)
   vs `git_expuesto.py` (UI). Seguir ese patrón al agregar features.
2. **Una responsabilidad por módulo.** Un archivo por pestaña / por tema (`decoder.py`,
   `scope.py`, `fuzzer.py`...). No mezclar temas sin relación en un mismo archivo.
3. **No cruzar capas.** La interfaz no importa del motor ni al revés. El único puente es
   la base (`mirador/guardado/`). Lo compartible y sin dependencias va en `config.py` o `guardado/`.
4. **Estado compartido con el patrón `version`/`cambio()` + `ui.timer`** (ver `discovery.py`,
   `git_dump.py`): un singleton con contador de versión que la UI sondea. No inventar otro mecanismo.
5. **Código simple y comentado en español. Primero que funcione.** Si algo queda dudoso,
   anotarlo en `PRUEBAS.md`, no inventar.

## Idioma (regla dura)

- **Texto visible en la UI: en inglés, con terminología de Burp** (History, Intercept,
  Repeater, Match and replace, Scope, Send to Repeater...).
- **Código, comentarios, nombres de variables, mensajes de commit: en español.**

## Comandos

```powershell
# Arrancar todo (motor + interfaz + Chrome con proxy)
.\mirador.bat

# Modo desarrollo (la interfaz se reinicia sola al guardar un .py de mirador/)
.\mirador-dev.bat

# Manual, en dos terminales:
.\.venv-motor\Scripts\python.exe -m mirador.motor         # proxy en 127.0.0.1:8080
.\.venv-interfaz\Scripts\python.exe -m mirador.interfaz   # UI en 127.0.0.1:8081

# Objetivo local de pruebas (login admin/admin123)
.\.venv-objetivo\Scripts\python.exe -m objetivo           # http://127.0.0.1:5000
```

**Tests** — cada módulo corre en el entorno del que depende:

```powershell
# Lógica de la interfaz
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope tests.test_decoder_comparer tests.test_intruder tests.test_integracion tests.test_edicion_interfaz tests.test_inspector tests.test_panel_reglas tests.test_descubrir tests.test_pretty tests.test_revisar tests.test_git_expuesto tests.test_repetidor tests.test_secretos tests.test_scope_csv tests.test_pruebas_activas tests.test_escaner tests.test_tecnologia tests.test_discover_lote tests.test_proyecto tests.test_censurar tests.test_revision_ia tests.test_tanda_ia tests.test_prueba_manual -v

# Motor
.\.venv-motor\Scripts\python.exe -m unittest tests.test_reglas tests.test_edicion_motor tests.test_websocket_motor -v

# Objetivo local
.\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo -v
```

Los tests no necesitan red ni navegador.

## Flujo de trabajo (obligatorio)

- **Una fase/función por vez, en orden.** Al terminar cada una: tests en verde, explicación
  en español simple, `PRUEBAS.md` actualizado con los pasos exactos, y **PARAR** hasta el "siguiente".
- Lo que **toca el motor**: antes de programar, explicar qué cambia y cómo **no rompe la
  captura, el guardado ni el Intercept**.
- **No reconstruir** lo que ya anda (ver "Estado actual" en SPEC.md).
- Commits de git están **autorizados y recomendados**; yo armo los commits y pusheo.

## Seguridad y git (reglas duras)

- **NUNCA commitear** `NOTAS-TUTORIAL.md` ni la carpeta `datos/` (tráfico real: cookies,
  tokens). Están en `.gitignore` y deben seguir afuera.
- **No borrar** `datos/mirador.db`. Backup antes de cualquier borrado masivo.
- Repo público: `hackhive174-cloud/mirador` (= `origin`). Las notas privadas quedan solo
  locales. Al remoto `publico` se publica solo con foto limpia.
- **Nunca** mandar el email ni datos personales del usuario a servicios externos.
