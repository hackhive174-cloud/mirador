# Wordlists incluidas

- `common.txt`: copiada sin cambios de SecLists
  (https://github.com/danielmiessler/SecLists, `Discovery/Web-Content/common.txt`),
  bajada el 2026-11-30. Licencia MIT, de Daniel Miessler y colaboradores.
  La usa la pestaña **Discovery** como lista por defecto.

- `ocultos.txt`: lista propia de mirador, chica (~90 entradas): archivos ocultos u olvidados
  que suelen filtrar algo (`.env`, `.git/HEAD`, backups, dumps, configs de editores).
  En Discovery aparece como **hidden-files.txt**.

- `api.txt`: lista propia de mirador, chica (~90 entradas): rutas típicas de una API
  (versiones, swagger/openapi, GraphQL, health/actuator, `.well-known`). La usa el
  **Batch from Scope** de Discovery para los hosts que parecen API.

Para usar otra lista (por ejemplo `raft-medium-directories.txt` de tu clon de SecLists),
elegí "Propia" en Discovery y cargá el archivo.
