# Clasificador de secretos por SUBTIPO, con una severidad realista.
#
# Problema que resuelve: antes cualquier "AIza..." salía MEDIUM, aunque fuera la clave
# pública de reCAPTCHA o de Google Maps que TODO sitio manda al navegador. Eso es ruido.
# Acá cada firma dice qué es, qué tan grave suele ser y si es pública por diseño.
#
#   info  + publico=True  -> pública por diseño (va en el frontend a propósito). NO es bug.
#   low                   -> hay que verificar si está restringida; casi siempre low / N/A.
#   high                  -> secreto real de servidor. Esto sí merece mirarse ya.
#
# OJO: esto da CANDIDATOS clasificados, NO bugs confirmados. Un "high" igual necesita
# verificación manual (¿la clave es real? ¿está activa? ¿es de este programa? ¿es de test?).
# Antes de reportar, probar el alcance de la clave sin hacer daño.
#
# Lógica pura (sin NiceGUI): la usa revisar.py, que a su vez usan Discovery e Issues.

import re

# Cuánto se mira alrededor del match para las reglas con "contexto" (ej: Firebase)
VENTANA_CONTEXTO = 500

ORDEN = {"high": 3, "low": 2, "info": 1}


def _regla(nombre, patron, severidad, publico=False, nota="", contexto=()):
    """Una regla de secreto. Si el patrón tiene un grupo con nombre "v", el valor es ese
    grupo (si no, el match entero). "contexto": patrones que además tienen que aparecer
    cerca del match. "nota" se muestra en la UI, por eso va en inglés."""
    return {
        "nombre": nombre,
        "patron": re.compile(patron),
        "severidad": severidad,
        "publico": publico,
        "nota": nota,
        "contexto": [re.compile(c) for c in contexto],
    }


# El ORDEN de la lista importa: si un valor ya lo reclamó una regla, las siguientes no lo
# vuelven a contar. Por eso Firebase va antes que "Google API key" (su apiKey es un AIza...).
REGLAS = [
    # ----- A) INFO: público por diseño, NO es bug -----
    _regla("Firebase config", r"""["']?apiKey["']?\s*[:=]\s*["'](?P<v>AIza[0-9A-Za-z_-]{35})["']""",
           "info", publico=True,
           nota="Firebase web config is public by design. Check the Firestore/RTDB/Storage rules instead.",
           contexto=[r"\bauthDomain\b", r"\bprojectId\b"]),
    _regla("reCAPTCHA site key", r"\b6L[0-9A-Za-z_-]{38}\b", "info", publico=True,
           nota="Public by design (sent to every browser). Not a bug."),
    _regla("Cloudflare Turnstile site key", r"\b0x4AAAAAA[0-9A-Za-z_-]+\b", "info", publico=True,
           nota="Public by design. Not a bug."),
    _regla("hCaptcha site key", r"\b10000000-ffff-ffff-ffff-000000000001\b", "info", publico=True,
           nota="hCaptcha test site key. Public by design. Not a bug."),
    _regla("Stripe publishable key", r"\bpk_(live|test)_[0-9A-Za-z]{20,}\b", "info", publico=True,
           nota="Publishable keys are meant for the frontend. Not a bug."),
    _regla("Google OAuth client ID", r"\b[0-9]+-[0-9a-z]+\.apps\.googleusercontent\.com\b", "info",
           publico=True, nota="OAuth client IDs are public. Not a bug (the client secret would be)."),

    # ----- B) LOW: verificar restricción -----
    _regla("Google API key (verify restriction)", r"\bAIza[0-9A-Za-z_-]{35}\b", "low",
           nota="Only a bug if UNRESTRICTED (billing abuse). Verify which APIs it can call "
                "and its referrer restrictions before reporting."),
    _regla("Mapbox public token", r"\bpk\.eyJ[0-9A-Za-z._-]+\b", "low",
           nota="Public tokens are meant for the frontend. Check URL restrictions and scopes."),

    # ----- C) HIGH: secreto real de servidor -----
    # ASIA = credenciales temporales de AWS (STS); se mantiene de la versión anterior.
    _regla("AWS Access Key ID", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b", "high",
           nota="Look for the matching secret key nearby. Verify with sts get-caller-identity only."),
    _regla("Stripe secret key", r"\b(sk|rk)_live_[0-9A-Za-z]{20,}\b", "high",
           nota="Live server-side Stripe key. Verify read-only, never create charges."),
    _regla("GitHub token",
           r"\b(ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{36}\b|\bgithub_pat_[0-9A-Za-z_]{22,}\b", "high",
           nota="Verify with GET /user only and check its scopes."),
    _regla("Slack token", r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b", "high",
           nota="Verify with auth.test only."),
    _regla("Google OAuth client secret", r"\bGOCSPX-[0-9A-Za-z_-]{20,}\b", "high",
           nota="Server-side OAuth secret. Find the matching client ID."),
    _regla("SendGrid API key", r"\bSG\.[0-9A-Za-z_-]{22}\.[0-9A-Za-z_-]{43}\b", "high",
           nota="Verify scopes read-only; never send mail."),
    _regla("Twilio API key SID", r"\bSK[0-9a-f]{32}\b", "high",
           nota="Useless without its secret; look for it nearby."),
    # Más amplio que el pedido (ENCRYPTED, PGP): ya lo detectaba la versión anterior.
    _regla("Private key (PEM)",
           r"-----BEGIN (RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY( BLOCK)?-----", "high",
           nota="Check it is not a well-known example key."),
    _regla("Connection string with password",
           r"\b(mongodb(\+srv)?|postgres(ql)?|mysql|redis)://[^:/\s]+:[^@/\s]+@", "high",
           nota="Credentials in a DB URL. Check whether the host is reachable from the internet."),
]


def _valor(regla, m):
    return m.group("v") if "v" in regla["patron"].groupindex else m.group(0)


def _contexto_ok(regla, texto, inicio, fin):
    if not regla["contexto"]:
        return True
    zona = texto[max(0, inicio - VENTANA_CONTEXTO):fin + VENTANA_CONTEXTO]
    return all(c.search(zona) for c in regla["contexto"])


def clasificar(texto):
    """Busca secretos en el texto. Devuelve una lista de candidatos:
        [{"nombre", "severidad", "publico", "nota", "valor", "inicio", "fin"}, ...]
    de la más grave a la menos grave. El mismo valor repetido en el texto cuenta UNA vez
    (y lo reclama la primera regla de REGLAS que lo matchea). Son candidatos, no bugs."""
    if not texto:
        return []
    resultado, vistos = [], set()
    for regla in REGLAS:
        for m in regla["patron"].finditer(texto):
            valor = _valor(regla, m)
            if valor in vistos or not _contexto_ok(regla, texto, m.start(), m.end()):
                continue
            vistos.add(valor)
            resultado.append({
                "nombre": regla["nombre"],
                "severidad": regla["severidad"],
                "publico": regla["publico"],
                "nota": regla["nota"],
                "valor": valor,
                "inicio": m.start(),
                "fin": m.end(),
            })
    # sort estable: dentro de la misma severidad queda el orden de REGLAS
    resultado.sort(key=lambda r: -ORDEN[r["severidad"]])
    return resultado


def etiqueta(candidato):
    """Texto corto para la UI, ej: "LOW · Google API key (verify restriction)"."""
    return f"{candidato['severidad'].upper()} · {candidato['nombre']}"
