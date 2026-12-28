# mirador

> 🇪🇸 [Versión en español](README.es.md)

**mirador** is an HTTP/HTTPS interception proxy for web security testing and bug bounty work,
inspired by Burp Suite and written entirely in Python. It captures the traffic of a browser
configured to use it, stores every request and response in SQLite, and gives you a local web
UI to inspect, intercept, modify, replay and fuzz that traffic.

> ⚠️ **Ethical use only.** mirador is a tool for testing systems **you own** or systems you
> have **explicit written authorization** to test (for example, assets that are in scope of a
> bug bounty program). Intercepting or attacking third-party systems without permission is
> illegal in most jurisdictions. You are solely responsible for how you use this software.

## Features

All of these live in the web UI (`http://127.0.0.1:8081`), laid out in Burp-style nested
tabs (**Target**, **Proxy**, **Repeater**, **Intruder**, **Decoder**, **Comparer**,
**Discovery**), with English, Burp-like labels:

- **History** – live table of every captured request/response, with text filter, ★ marking, per-request **tags and notes**, "only marked" and "only in scope"
  filters, delete one row or clear everything. The detail view shows the full raw request and
  response and can:
  - send the request to **Repeater**, **Intruder** or **Comparer**,
  - **copy it as a `curl` command** (bash syntax),
  - export it as evidence (JSON + readable `.txt`) to a companion bug bounty assistant folder
    (see [Assistant integration](#assistant-integration)).
- **Export review** – download all requests, or only the ★ ones, as JSON or readable `.txt`.
- **Intercept** – toggle interception on/off; held requests queue up (with a counter badge
  visible from any tab) and you can **edit** method, URL, headers and body before forwarding
  or dropping them, either in the raw text (Pretty/Raw views) or from the **Inspector**:
  click a cookie, query/body parameter or header and change it in a small dialog (values are
  decoded for editing and re-encoded on apply), like Burp.
- **Repeater** – edit a raw HTTP request and resend it (via `httpx`), viewing the response.
- **Intruder** – fuzzing with one or more `§payload§` positions and the four
  attack modes: **Sniper**, **Battering ram**, **Pitchfork** and **Cluster bomb**
  (capped at 10,000 requests).
- **Match and replace** (under **Proxy ▸ Options**) – rules applied by the proxy to outgoing
  requests, on headers, body or URL, with plain text or regex. A Burp-style panel with
  **Add / Edit / Remove / Up / Down**, a per-rule comment and top-to-bottom ordering; each rule
  is toggleable. An empty *Match* on a header **adds** a new header, and an empty *Replace*
  **removes** the matched header (e.g. always set `Cookie: session=…`, or drop `If-None-Match`).
- **Scope** – include/exclude rules, Burp-style (exclude always wins): exact host or `*.`
  wildcard, optional scheme/port and path prefix, or a path alone (e.g. `/static`).
  Rules can be imported from a pasted list (`!` or `-` prefix = exclude) or from a
  HackerOne-style `*.scope.json`. Repeater and Intruder warn before sending to an out-of-scope URL.
- **Sitemap** – domain → path tree of everything captured (respects "only in scope");
  clicking a node lists its requests, and a request opens in History.
- **Decoder** – encode/decode Base64, URL, Hex and JWT (decode, and sign with HS256/384/512),
  chainable.
- **Comparer** – line and character-level diff of two requests or responses.
- **Discovery** – content discovery à la feroxbuster: try a wordlist of paths against a base
  URL, with recursion, a requests-per-second cap and a live **response preview** (rendered HTML
  / formatted JSON). Bundled with SecLists' `common.txt`; other SecLists wordlists download on
  first use. Findings can be opened in History, starred, tagged and sent to Repeater.

Also included:

- **`objetivo/`** – a tiny local Flask target server (HTTP on `127.0.0.1:5000`, optional HTTPS
  on `5443` with an auto-generated self-signed certificate) with a test login
  (`admin` / `admin123`), reflection and cookie endpoints, so you can try mirador without
  touching anyone else's system.
- **Issues: Review with AI** – optional second opinion on a passive-scanner issue from Claude Code
  (`claude -p`, your subscription, never an API key, no tools). In-scope issues only; you see the
  redacted text before it is sent. It only gives an opinion: it never changes the issue state. One issue at a time or all
  the visible ones in a batch, with progress and Stop. When it suggests a test, a button sets it up in
  the Repeater or Intruder on the real request (nothing is sent).
- **`mirador.bat`** – one-click launcher for Windows (engine + UI + a dedicated Chrome profile
  using the proxy).
- **`mirador-dev.bat` / `dev.py`** – development mode: the UI restarts itself whenever you save
  a `.py` under `mirador/`, so you don't have to stop and start it by hand.

## Architecture

```
 Browser ──► mitmproxy (port 8080) ──► Website
                  │
                  │ the addon sees every request/response
                  ▼
            SQLite (datos/mirador.db)
                  ▲
                  │ reads and displays
                  │
            NiceGUI (http://127.0.0.1:8081)
```

| Part          | Technology       | Role                                              |
|---------------|------------------|---------------------------------------------------|
| Engine        | mitmproxy 11.0.2 | Intercepts HTTP/HTTPS, applies rules, holds requests |
| Storage       | SQLite           | Single-file database shared by engine and UI      |
| UI            | NiceGUI 3.18     | Local web interface                               |
| Test target   | Flask 3.1        | Optional local server to practice against          |

The engine and the UI need **incompatible versions of the same library** (`h11`), so they run
in **two separate virtual environments** (`.venv-motor` and `.venv-interfaz`). They share no
code dependencies and talk to each other only through the SQLite file in `datos/` (created
automatically on first start, and git-ignored because it contains real traffic: cookies, tokens…).

```
mirador/
├── mirador/
│   ├── config.py          # ports and database path (pure Python, used by both envs)
│   ├── motor/             # engine – runs in .venv-motor (mitmproxy addon, rules, intercept edits)
│   ├── guardado/          # SQLite layer – pure Python, used by both envs
│   └── interfaz/          # NiceGUI UI – runs in .venv-interfaz (one module per tab)
├── objetivo/              # local Flask test target – runs in .venv-objetivo
├── tests/                 # unit tests
├── requirements-motor.txt
├── requirements-interfaz.txt
├── mirador.bat            # Windows launcher
├── mirador-dev.bat / dev.py  # development mode (UI auto-reload on save)
├── PRUEBAS.md             # detailed manual test guide (Spanish)
└── SPEC.md                # original spec (Spanish)
```

## Requirements

- Windows (the launcher and instructions target Windows; the Python code itself is portable)
- Python 3.10 (via the `py` launcher)
- Google Chrome (optional, used by `mirador.bat` for a dedicated proxied profile)

## Installation (Windows, PowerShell)

From the project folder, create the two environments and install each one's dependencies
**only in its own venv**:

```powershell
# 1) Create the environments
py -m venv .venv-motor
py -m venv .venv-interfaz

# 2) mitmproxy ONLY in the engine env
.\.venv-motor\Scripts\python.exe -m pip install -r requirements-motor.txt

# 3) NiceGUI ONLY in the UI env
.\.venv-interfaz\Scripts\python.exe -m pip install -r requirements-interfaz.txt

# 4) (Optional) the local test target
py -m venv .venv-objetivo
.\.venv-objetivo\Scripts\python.exe -m pip install -r objetivo\requirements.txt
```

To intercept HTTPS, the browser must trust mitmproxy's CA: with the engine running and the
browser using the proxy, open <http://mitm.it> and follow the instructions.

## Running

**One click:** double-click `mirador.bat`. It starts the engine and the UI in two console
windows, opens the UI, and launches Chrome with a separate profile that uses the proxy.
(For development, `mirador-dev.bat` does the same but auto-reloads the UI on save.)

**Manually**, in two terminals:

```powershell
# Terminal 1 – engine (proxy on 127.0.0.1:8080)
.\.venv-motor\Scripts\python.exe -m mirador.motor

# Terminal 2 – UI (http://127.0.0.1:8081)
.\.venv-interfaz\Scripts\python.exe -m mirador.interfaz
```

Then point your browser's proxy to `127.0.0.1:8080` and open `http://127.0.0.1:8081`.
Stop each process with `Ctrl+C`.

Optional local target:

```powershell
.\.venv-objetivo\Scripts\python.exe -m objetivo           # http://127.0.0.1:5000
.\.venv-objetivo\Scripts\python.exe -m objetivo --https   # https://127.0.0.1:5443
```

The UI listens only on `127.0.0.1`, since the database holds sensitive traffic.

## Running the tests

Each test module runs in the environment it depends on:

```powershell
# UI logic (scope, sitemap, decoder/comparer, intruder modes, integration, intercept edits,
#           Inspector editing, Match & Replace panel, Discovery, pretty view)
.\.venv-interfaz\Scripts\python.exe -m unittest tests.test_scope tests.test_decoder_comparer tests.test_intruder tests.test_integracion tests.test_edicion_interfaz tests.test_inspector tests.test_panel_reglas tests.test_descubrir tests.test_pretty tests.test_revisar -v

# Engine (Match & Replace rules, applying intercept edits)
.\.venv-motor\Scripts\python.exe -m unittest tests.test_reglas tests.test_edicion_motor -v

# Local test target
.\.venv-objetivo\Scripts\python.exe -m unittest objetivo.test_objetivo -v
```

The tests need no network access and no browser.

## Assistant integration

mirador can read program scopes from, and export evidence to, a companion bug bounty
assistant folder (`scope/<program>.scope.json` and `findings/<program>/evidencia-mirador/`).
By default it looks for a sibling folder named `bug-bounty-assistant` next to the project
folder. You can override it with an environment variable:

```powershell
$env:MIRADOR_RUTA_ASISTENTE = "D:\path\to\bug-bounty-assistant"
```

A path saved in the database settings (key `ruta_asistente`) takes precedence over both.
If the folder doesn't exist, the related buttons simply tell you so.

## License

[MIT](LICENSE) © 2026 Rodrigo Berón
